#!/usr/bin/env python3
"""
Local Headless Google Colab Bridge for OmniHub macOS App.
Powered by google-colab-cli (inspired by FireTable/comfy-colab-kit).
Supports:
  - auth_status : Check OAuth login state, real CU balance, hourly burn rate, and active VMs
  - auth_url    : Generate Google OAuth2 authorization URL for 1-click browser login
  - auth_code   : Exchange Google authorization code and save ~/.config/colab-cli/token.json
  - wake        : Provision/reuse Colab GPU VM (G4/H100/A100/L4/T4), deploy app.py, and return gradio.live URL
  - keepalive   : Refresh Colab runtime proxy & kernel activity while active
  - stop_all    : Unassign and terminate all active Colab VMs on the account (verify 0 CU/hr burn)
"""
from __future__ import annotations

import os
import re
import sys
import json
import time
import uuid
import signal
import shutil
import zipfile
import argparse
import platform
import tempfile
import threading
import contextlib
import subprocess
import configparser
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from importlib import resources

import requests
import websocket
from websocket import ABNF
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow


def _ensure_utf8_stdio():
    """确保 Windows / macOS 子进程管道输出始终采用 UTF-8 编码，避免 emoji 在 GBK 代码页下抛出 UnicodeEncodeError"""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


_ensure_utf8_stdio()


def _sync_macos_system_proxies_to_env():
    """
    macOS / Linux 原生 GUI 应用启动子进程时默认可能不包含终端的 HTTP_PROXY / HTTPS_PROXY 环境变量，
    而 websocket-client (Jupyter 内核 WebSocket 通道) 仅从 os.environ 读取代理配置。
    此处自动读取 macOS / Windows / Linux 系统级代理 (scutil --proxy / Internet Settings / gsettings / urllib.request.getproxies) 并注入环境变量。
    """
    try:
        proxies = urllib.request.getproxies()
        for k in ("http", "https"):
            if k in proxies and proxies[k]:
                os.environ.setdefault(f"{k}_proxy", proxies[k])
                os.environ.setdefault(f"{k.upper()}_PROXY", proxies[k])
        if sys.platform.startswith("linux") and not (os.environ.get("http_proxy") or os.environ.get("HTTP_PROXY")):
            import subprocess
            mode = subprocess.run(
                ["gsettings", "get", "org.gnome.system.proxy", "mode"],
                capture_output=True, text=True, timeout=2
            ).stdout.strip().strip("'")
            if mode == "manual":
                for k in ("http", "https"):
                    host = subprocess.run(
                        ["gsettings", "get", f"org.gnome.system.proxy.{k}", "host"],
                        capture_output=True, text=True, timeout=2
                    ).stdout.strip().strip("'")
                    port_raw = subprocess.run(
                        ["gsettings", "get", f"org.gnome.system.proxy.{k}", "port"],
                        capture_output=True, text=True, timeout=2
                    ).stdout.strip()
                    port = port_raw.split()[-1].strip("'") if port_raw else ""
                    if host and port and port.isdigit() and int(port) > 0:
                        proxy_url = f"http://{host}:{port}"
                        os.environ.setdefault(f"{k}_proxy", proxy_url)
                        os.environ.setdefault(f"{k.upper()}_PROXY", proxy_url)
    except Exception:
        pass


_sync_macos_system_proxies_to_env()
os.environ.setdefault("COLAB_CLI_REQUEST_TIMEOUT", "75")

try:
    import keyring
except Exception:  # pragma: no cover - optional in stripped environments
    keyring = None  # type: ignore[assignment]

from colab_cli import auth as _colab_auth

PUBLIC_SCOPES = _colab_auth.PUBLIC_SCOPES
REMOTE_REDIRECT_URI = _colab_auth.REMOTE_REDIRECT_URI
TOKEN_CONFIG_PATH = getattr(
    _colab_auth,
    "TOKEN_CONFIG_PATH",
    getattr(_colab_auth, "LEGACY_TOKEN_PATH", os.path.expanduser("~/.config/colab-cli/token.json")),
)
KEYRING_SERVICE_NAME = getattr(_colab_auth, "KEYRING_SERVICE_NAME", "google-colab-cli")
KEYRING_USERNAME = getattr(_colab_auth, "KEYRING_USERNAME", "oauth_token")
from colab_cli.common import state
from colab_cli.client import (
    Accelerator,
    Variant,
    Shape,
    resolve_assign_shape,
    PostAssignmentResponse,
    ColabRequestError,
    TooManyAssignmentsError,
)
from colab_cli.utils import get_status_code
from colab_cli.state import SessionState
from colab_cli.runtime import ColabRuntime
from colab_cli.contents import ContentsClient


def _load_client_config() -> dict:
    cfg_path = os.path.expanduser("~/.colab-cli-oauth-config.json")
    if os.path.exists(cfg_path):
        with open(cfg_path, "r", encoding="utf-8") as f:
            return json.load(f)
    res = resources.files("colab_cli").joinpath("oauth_config.json")
    return json.loads(res.read_text(encoding="utf-8"))


def _is_default_token_path(token_path: str) -> bool:
    return os.path.abspath(os.path.expanduser(token_path)) == os.path.abspath(os.path.expanduser(TOKEN_CONFIG_PATH))


def _read_token_raw_json(token_path: str = TOKEN_CONFIG_PATH) -> str:
    """优先从指定 token 文件读取，若使用默认路径且文件已被迁移删除，则回退读取 OS keyring。"""
    if os.path.exists(token_path):
        with open(token_path, "r", encoding="utf-8") as f:
            return f.read()
    if _is_default_token_path(token_path) and keyring is not None:
        try:
            raw = keyring.get_password(KEYRING_SERVICE_NAME, KEYRING_USERNAME)
            if raw:
                return str(raw)
        except Exception:
            pass
    return ""


def _write_token_raw_json(token_json: str, token_path: str = TOKEN_CONFIG_PATH) -> None:
    """将凭证写入 token 文件；若为默认路径则同步写入 OS keyring（兼容 google-colab-cli >= 0.8.0）。"""
    parent_dir = os.path.dirname(token_path)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)
    with open(token_path, "w", encoding="utf-8") as f:
        f.write(token_json)
    if _is_default_token_path(token_path) and keyring is not None:
        try:
            keyring.set_password(KEYRING_SERVICE_NAME, KEYRING_USERNAME, token_json)
        except Exception:
            pass


def _load_token_credentials(token_path: str = TOKEN_CONFIG_PATH) -> tuple[Credentials | None, dict | None]:
    """加载凭证并在过期时自动刷新及同步回写。"""
    raw_str = _read_token_raw_json(token_path)
    if not raw_str:
        return None, None
    raw_dict = json.loads(raw_str)
    creds = Credentials.from_authorized_user_info(raw_dict, PUBLIC_SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        refreshed_str = creds.to_json()
        _write_token_raw_json(refreshed_str, token_path)
        raw_dict = json.loads(refreshed_str)
    return creds, raw_dict


def _has_valid_token() -> bool:
    try:
        creds, _ = _load_token_credentials(TOKEN_CONFIG_PATH)
        if creds and creds.valid:
            return True
    except Exception:
        return False
    return False


PKCE_VERIFIER_PATH = os.path.expanduser("~/.config/colab-cli/pkce_verifier.txt")
ACCOUNT_PROFILE_CACHE_PATH = os.path.expanduser("~/.config/colab-cli/account_profile.json")


def _clear_local_session_store():
    """切换或退出 Google 账号时，清理本地缓存的旧账号 Colab 会话记录"""
    try:
        existing = state.store.list()
        if isinstance(existing, dict):
            for name in list(existing.keys()):
                state.store.remove(name)
    except Exception:
        pass
    state._client = None
    state._sessions = None


def _get_account_email() -> str:
    """获取当前绑定 Google 账号邮箱（按 refresh_token 指纹本地缓存，避免重复请求）"""
    try:
        creds, _ = _load_token_credentials(TOKEN_CONFIG_PATH)
        if not creds:
            return ""
        tok_fp = (creds.refresh_token or creds.token or "")[-20:]
        if tok_fp and os.path.exists(ACCOUNT_PROFILE_CACHE_PATH):
            try:
                with open(ACCOUNT_PROFILE_CACHE_PATH, "r", encoding="utf-8") as cf:
                    cached = json.load(cf)
                if cached.get("fp") == tok_fp and cached.get("email"):
                    return str(cached["email"])
            except Exception:
                pass
        if creds.token:
            r = requests.get(
                "https://www.googleapis.com/oauth2/v2/userinfo",
                headers={"Authorization": f"Bearer {creds.token}"},
                timeout=5,
            )
            if r.status_code == 200:
                email = str(r.json().get("email") or "").strip()
                if email and tok_fp:
                    os.makedirs(os.path.dirname(ACCOUNT_PROFILE_CACHE_PATH), exist_ok=True)
                    with open(ACCOUNT_PROFILE_CACHE_PATH, "w", encoding="utf-8") as cf:
                        json.dump({"fp": tok_fp, "email": email}, cf)
                return email
    except Exception:
        pass
    return ""


def cmd_auth_url():
    client_config = _load_client_config()
    flow = InstalledAppFlow.from_client_config(client_config, PUBLIC_SCOPES)
    flow.redirect_uri = REMOTE_REDIRECT_URI
    # 显式传入 select_account consent，强制弹出 Google 多账号选择器以支持自由切换账号
    auth_url, _ = flow.authorization_url(prompt="select_account consent", token_usage="remote")
    os.makedirs(os.path.dirname(PKCE_VERIFIER_PATH), exist_ok=True)
    if getattr(flow, "code_verifier", None):
        with open(PKCE_VERIFIER_PATH, "w", encoding="utf-8") as f:
            f.write(flow.code_verifier)
    print(json.dumps({"ok": True, "auth_url": auth_url}))


def cmd_auth_code(code: str):
    try:
        client_config = _load_client_config()
        flow = InstalledAppFlow.from_client_config(client_config, PUBLIC_SCOPES)
        flow.redirect_uri = REMOTE_REDIRECT_URI
        if os.path.exists(PKCE_VERIFIER_PATH):
            with open(PKCE_VERIFIER_PATH, "r", encoding="utf-8") as f:
                flow.code_verifier = f.read().strip()
        flow.fetch_token(code=code.strip())
        creds = flow.credentials
        _clear_local_session_store()
        for p in (ACCOUNT_PROFILE_CACHE_PATH, PKCE_VERIFIER_PATH):
            if os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass
        _write_token_raw_json(creds.to_json(), TOKEN_CONFIG_PATH)
        return cmd_auth_status()
    except Exception as e:
        print(json.dumps({"ok": False, "logged_in": False, "error": str(e)}))


def cmd_auth_logout():
    _clear_local_session_store()
    for p in (TOKEN_CONFIG_PATH, PKCE_VERIFIER_PATH, ACCOUNT_PROFILE_CACHE_PATH):
        if os.path.exists(p):
            try:
                os.remove(p)
            except Exception:
                pass
    if keyring is not None:
        try:
            keyring.delete_password(KEYRING_SERVICE_NAME, KEYRING_USERNAME)
        except Exception:
            pass
    print(json.dumps({"ok": True, "logged_in": False, "email": ""}))


@contextlib.contextmanager
def _quiet_colab_cli():
    """将 colab_cli 内部 typer.echo (如 Pruned stale local session) 重定向至 stderr，保持 stdout 纯净 JSON 输出"""
    with contextlib.redirect_stdout(sys.stderr):
        yield


def _safe_sync_sessions():
    for attempt in range(3):
        try:
            with _quiet_colab_cli():
                # 重置 colab_cli 进程内缓存，确保每次都重新读取 sessions.json 并对比云端最新分配
                state._sessions = None
                return state.sync_sessions()
        except Exception:
            if attempt == 2:
                try:
                    with _quiet_colab_cli():
                        listed = state.store.list()
                except Exception:
                    listed = []
                if isinstance(listed, dict):
                    cached = dict(listed)
                else:
                    cached = {s.name: s for s in listed if getattr(s, "name", None)}
                return cached, []
            time.sleep(1.2)


def _serialize_assignments(local_sessions, assignments) -> list[dict]:
    name_by_ep = {s.endpoint: s.name for s in local_sessions.values()}
    sess_list = []
    for a in assignments:
        sess_list.append({
            "name": name_by_ep.get(a.endpoint, "colab-vm"),
            "endpoint": a.endpoint,
            "accelerator": a.accelerator.value,
            "variant": a.variant.name,
            "shape": a.machine_shape.name,
        })
    return sess_list


def cmd_auth_status():
    if not _has_valid_token():
        print(json.dumps({"ok": True, "logged_in": False}))
        return

    try:
        info = state.client.get_consumption_user_info()
        local_sessions, assignments = _safe_sync_sessions()
        sess_list = _serialize_assignments(local_sessions, assignments)

        email = _get_account_email()
        print(json.dumps({
            "ok": True,
            "logged_in": True,
            "email": email,
            "paid_balance": round(float(info.paid_compute_units_balance), 2),
            "burn_rate_hourly": round(float(info.consumption_rate_hourly), 2),
            "active_assignments": int(info.assignments_count),
            "sessions": sess_list,
        }))
    except Exception as e:
        print(json.dumps({
            "ok": False,
            "logged_in": True,
            "email": _get_account_email(),
            "error": str(e),
        }))


ADC_PUBLIC_CLIENT_PREFIX = "764086051850-"
DRIVE_RCLONE_CONF_PATH = os.path.expanduser("~/.config/omnihub/drive_rclone.conf")
DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive"]


def _mask_client_id(cid: str) -> str:
    s = (cid or "").strip()
    if not s:
        return ""
    if len(s) <= 16:
        return s[:4] + "..." + s[-4:]
    return s[:8] + "..." + s[-18:]


def _extract_first_json_object(text: str) -> dict | None:
    dec = json.JSONDecoder()
    for idx, ch in enumerate(text):
        if ch == "{":
            try:
                obj, _ = dec.raw_decode(text, idx)
                if isinstance(obj, dict):
                    return obj
            except Exception:
                continue
    return None


def _format_rclone_ini(
    token_obj: dict,
    client_id: str = "",
    client_secret: str = "",
    scope: str = "drive",
    root_folder_id: str = "",
) -> str:
    lines = [
        "[omnihub_gdrive]",
        "type = drive",
    ]
    if client_id:
        lines.append(f"client_id = {client_id}")
    if client_secret:
        lines.append(f"client_secret = {client_secret}")
    if scope:
        lines.append(f"scope = {scope}")
    if root_folder_id:
        lines.append(f"root_folder_id = {root_folder_id}")
    lines.append(f"token = {json.dumps(token_obj, separators=(',', ':'))}")
    lines.append("")
    return "\n".join(lines)


def _parse_and_build_drive_rclone_conf(
    raw_text: str,
    client_id: str = "",
    client_secret: str = "",
) -> tuple[str, str]:
    """
    解析并校验用户提供的独立 Google Drive rclone 配置或令牌：
    1. 完整 INI 格式 rclone.conf（包含 [节名] 与 type = drive）
    2. 裸 JSON token 或 `rclone authorize "drive"` 终端整段输出（含 ---> ... <---）
    拒绝内置公共 ADC Client (764086051850-*)，确保不会触发 403 SERVICE_DISABLED。
    返回 (标准 [omnihub_gdrive] 配置文本, 模式 'custom_oauth' | 'rclone_token')。
    """
    raw = (raw_text or "").strip()
    cid_override = (client_id or "").strip()
    csec_override = (client_secret or "").strip()

    if cid_override.startswith(ADC_PUBLIC_CLIENT_PREFIX):
        raise ValueError("不支持 Colab 内置公共 OAuth Client (764086051850-*)，该 Client 已被 Google 禁用 Drive API。")

    if not raw:
        raise ValueError("请先粘贴 rclone 授权令牌或 rclone.conf 配置内容。")

    # 1. 尝试按 INI 格式解析完整 rclone.conf
    if "[" in raw and "]" in raw and "type" in raw.lower():
        cp = configparser.ConfigParser(interpolation=None)
        try:
            cp.read_string(raw)
        except Exception:
            cp = None
        if cp is not None and cp.sections():
            target_sec = None
            for sec in cp.sections():
                if cp.get(sec, "type", fallback="").strip().lower() == "drive":
                    target_sec = sec
                    break
            if target_sec is None:
                raise ValueError("配置中未找到 type = drive 的 Google Drive 节。")
            sec_cid = cid_override or cp.get(target_sec, "client_id", fallback="").strip()
            sec_csec = csec_override or cp.get(target_sec, "client_secret", fallback="").strip()
            if sec_cid.startswith(ADC_PUBLIC_CLIENT_PREFIX):
                raise ValueError("该 rclone 配置使用的是公共 ADC Client (764086051850-*)，会被 Google Drive API 拒绝。")
            tok_str = cp.get(target_sec, "token", fallback="").strip()
            if not tok_str:
                raise ValueError("rclone 配置节中缺少 token 字段。")
            try:
                tok_obj = json.loads(tok_str)
            except Exception as exc:
                raise ValueError(f"rclone 配置中的 token 不是有效 JSON：{exc}") from exc
            if not isinstance(tok_obj, dict) or (not tok_obj.get("refresh_token") and not tok_obj.get("access_token")):
                raise ValueError("token 中缺少有效的 refresh_token 或 access_token。")
            scope = cp.get(target_sec, "scope", fallback="drive").strip() or "drive"
            root_fid = cp.get(target_sec, "root_folder_id", fallback="").strip()
            mode = "custom_oauth" if sec_cid else "rclone_token"
            return _format_rclone_ini(tok_obj, sec_cid, sec_csec, scope=scope, root_folder_id=root_fid), mode

    # 2. 尝试提取裸 JSON token 或 `rclone authorize "drive"` 输出中的 JSON 对象
    tok_obj = _extract_first_json_object(raw)
    if tok_obj is None:
        raise ValueError("未能识别有效配置，请粘贴完整的 `rclone authorize \"drive\"` 令牌 JSON 或 `rclone.conf` 内容。")
    if not tok_obj.get("refresh_token") and not tok_obj.get("access_token"):
        raise ValueError("令牌 JSON 中缺少 refresh_token 或 access_token，请确认粘贴完整。")

    mode = "custom_oauth" if cid_override else "rclone_token"
    return _format_rclone_ini(tok_obj, cid_override, csec_override, scope="drive"), mode


def _write_drive_rclone_conf(conf_text: str, drive_conf_path: str = DRIVE_RCLONE_CONF_PATH) -> None:
    parent_dir = os.path.dirname(drive_conf_path)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)
    with open(drive_conf_path, "w", encoding="utf-8") as f:
        f.write(conf_text)
    if os.name != "nt":
        try:
            os.chmod(drive_conf_path, 0o600)
        except Exception:
            pass


def _get_drive_status_dict(drive_conf_path: str = DRIVE_RCLONE_CONF_PATH) -> dict:
    base = {
        "ok": True,
        "configured": False,
        "mode": "unconfigured",
        "client_id_masked": "",
        "target_root": "MyDrive/OmniHub",
        "conf_path": drive_conf_path,
    }
    if not os.path.exists(drive_conf_path):
        return base
    try:
        with open(drive_conf_path, "r", encoding="utf-8", errors="ignore") as f:
            txt = f.read()
        if "[omnihub_gdrive]" not in txt:
            return base
        cp = configparser.ConfigParser(interpolation=None)
        cp.read_string(txt)
        if "omnihub_gdrive" not in cp:
            return base
        cid = cp.get("omnihub_gdrive", "client_id", fallback="").strip()
        tok = cp.get("omnihub_gdrive", "token", fallback="").strip()
        if cid.startswith(ADC_PUBLIC_CLIENT_PREFIX) or not tok:
            return base
        base["configured"] = True
        base["mode"] = "custom_oauth" if cid else "rclone_token"
        base["client_id_masked"] = _mask_client_id(cid)
        return base
    except Exception:
        return base


def _build_rclone_drive_conf(
    token_path: str = TOKEN_CONFIG_PATH,
    drive_conf_path: str = DRIVE_RCLONE_CONF_PATH,
) -> str:
    """
    优先读取独立解耦的 Google Drive rclone 配置 (~/.config/omnihub/drive_rclone.conf)；
    若未单独配置且用户配置了自有 Google Cloud OAuth Client（或显式携带 quota_project_id），
    则回退使用 token.json 生成云端 rclone Google Drive 配置。
    注：colab-cli 内置的公共 ADC Client (764086051850-*) 未绑定 quota_project 时访问
    drive.googleapis.com 会被 Google 直接返回 403 SERVICE_DISABLED，此时跳过 rclone 配置。
    """
    if drive_conf_path and os.path.exists(drive_conf_path):
        try:
            with open(drive_conf_path, "r", encoding="utf-8", errors="ignore") as f:
                drive_txt = f.read()
            if "[omnihub_gdrive]" in drive_txt and f"client_id = {ADC_PUBLIC_CLIENT_PREFIX}" not in drive_txt:
                return drive_txt
        except Exception:
            pass

    raw_str = _read_token_raw_json(token_path)
    if not raw_str:
        return ""
    try:
        pre_raw = json.loads(raw_str)
        pre_cid = str(pre_raw.get("client_id") or "").strip()
        pre_qp = str(pre_raw.get("quota_project_id") or "").strip()
        if pre_cid.startswith(ADC_PUBLIC_CLIENT_PREFIX) and not pre_qp:
            return ""

        creds, raw = _load_token_credentials(token_path)
        if not creds or not raw:
            return ""
        client_id = str(raw.get("client_id") or "").strip()
        quota_project = str(raw.get("quota_project_id") or "").strip()
        if client_id.startswith(ADC_PUBLIC_CLIENT_PREFIX) and not quota_project:
            return ""
        scopes = raw.get("scopes") or []
        drive_scope = "drive" if any(s.endswith("/drive") for s in scopes) else (
            "drive.file" if any("drive.file" in s for s in scopes) else ""
        )
        if not drive_scope or not raw.get("token") or not raw.get("refresh_token"):
            return ""
        tok_obj = {
            "access_token": raw["token"],
            "token_type": "Bearer",
            "refresh_token": raw["refresh_token"],
        }
        if raw.get("expiry"):
            tok_obj["expiry"] = raw["expiry"]
        lines = [
            "[omnihub_gdrive]",
            "type = drive",
            f"client_id = {client_id}",
            f"client_secret = {raw.get('client_secret', '')}",
            f"scope = {drive_scope}",
            f"token = {json.dumps(tok_obj, separators=(',', ':'))}",
            "",
        ]
        return "\n".join(lines)
    except Exception:
        return ""


def cmd_drive_status(drive_conf_path: str = DRIVE_RCLONE_CONF_PATH):
    print(json.dumps(_get_drive_status_dict(drive_conf_path), ensure_ascii=False))


def cmd_drive_save_token(drive_conf_path: str = DRIVE_RCLONE_CONF_PATH):
    try:
        raw_stdin = sys.stdin.read()
        payload = json.loads(raw_stdin) if raw_stdin.strip() else {}
        conf_text, mode = _parse_and_build_drive_rclone_conf(
            str(payload.get("raw") or ""),
            client_id=str(payload.get("client_id") or ""),
            client_secret=str(payload.get("client_secret") or ""),
        )
        _write_drive_rclone_conf(conf_text, drive_conf_path)
        status = _get_drive_status_dict(drive_conf_path)
        status["message"] = (
            "Google Drive 独立云盘配置已保存（下次唤醒或热更新后自动挂载到 MyDrive/OmniHub）。"
            if mode == "custom_oauth"
            else "rclone 云盘令牌已保存（下次唤醒或热更新后自动挂载到 MyDrive/OmniHub）。"
        )
        print(json.dumps(status, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"ok": False, "configured": False, "error": str(e)}, ensure_ascii=False))


def cmd_drive_oauth_authorize(drive_conf_path: str = DRIVE_RCLONE_CONF_PATH):
    try:
        raw_stdin = sys.stdin.read()
        payload = json.loads(raw_stdin) if raw_stdin.strip() else {}
        oauth_json_str = str(payload.get("oauth_json") or "").strip()
        cid = str(payload.get("client_id") or "").strip()
        csec = str(payload.get("client_secret") or "").strip()

        if oauth_json_str:
            parsed = json.loads(oauth_json_str)
            block = parsed.get("installed") or parsed.get("web") or parsed
            if isinstance(block, dict):
                cid = cid or str(block.get("client_id") or "").strip()
                csec = csec or str(block.get("client_secret") or "").strip()

        if not cid or not csec:
            raise ValueError("请填写完整的 Google Cloud OAuth Client ID 与 Client Secret（或直接粘贴 JSON）。")
        if cid.startswith(ADC_PUBLIC_CLIENT_PREFIX):
            raise ValueError("不支持公共 ADC Client (764086051850-*)，请使用自己在 Google Cloud Console 创建的 OAuth 客户端。")

        client_config = {
            "installed": {
                "client_id": cid,
                "client_secret": csec,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": ["http://localhost"],
            }
        }
        flow = InstalledAppFlow.from_client_config(client_config, DRIVE_SCOPES)
        creds = flow.run_local_server(
            host="127.0.0.1",
            port=0,
            open_browser=True,
            authorization_prompt_message="",
            success_message="OmniHub Google Drive 授权成功！您可以关闭此页面返回软件。",
            prompt="select_account consent",
            access_type="offline",
            timeout_seconds=180,
        )
        if not creds or not creds.token:
            raise RuntimeError("未能获取到有效的 Google Drive 访问令牌。")

        tok_obj = {
            "access_token": creds.token,
            "token_type": "Bearer",
            "refresh_token": creds.refresh_token or "",
        }
        if getattr(creds, "expiry", None) is not None:
            exp_dt = creds.expiry
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            tok_obj["expiry"] = exp_dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

        conf_text = _format_rclone_ini(tok_obj, cid, csec, scope="drive")
        _write_drive_rclone_conf(conf_text, drive_conf_path)
        status = _get_drive_status_dict(drive_conf_path)
        status["message"] = "Google Drive OAuth 授权成功并已绑定！唤醒或热更新实例后将自动挂载 20TB 云盘。"
        print(json.dumps(status, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"ok": False, "configured": False, "error": str(e)}, ensure_ascii=False))


def cmd_drive_clear(drive_conf_path: str = DRIVE_RCLONE_CONF_PATH):
    try:
        if os.path.exists(drive_conf_path):
            os.remove(drive_conf_path)
        status = _get_drive_status_dict(drive_conf_path)
        status["message"] = "已解除本机 Google Drive 云盘绑定。"
        print(json.dumps(status, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"ok": False, "configured": False, "error": str(e)}, ensure_ascii=False))


OMNIHUB_BIN_DIR = os.path.expanduser("~/.config/omnihub/bin")


def _resolve_rclone_zip_name() -> tuple[str, str, str, str]:
    arch_raw = platform.machine().lower()
    arch_tag = "arm64" if ("arm64" in arch_raw or "aarch64" in arch_raw) else "amd64"
    if sys.platform == "win32":
        os_tag, exe_name = "windows", "rclone.exe"
    elif sys.platform == "darwin":
        os_tag, exe_name = "osx", "rclone"
    else:
        os_tag, exe_name = "linux", "rclone"
    return f"rclone-current-{os_tag}-{arch_tag}.zip", exe_name, os_tag, arch_tag


def _ensure_local_rclone_binary(bin_dir: str = OMNIHUB_BIN_DIR) -> str:
    sys_bin = shutil.which("rclone")
    if sys_bin:
        return sys_bin

    zip_name, exe_name, os_tag, arch_tag = _resolve_rclone_zip_name()
    local_bin = os.path.join(bin_dir, exe_name)
    if os.path.isfile(local_bin) and os.path.getsize(local_bin) > 1024 * 1024:
        return local_bin

    os.makedirs(bin_dir, exist_ok=True)
    headers = {"User-Agent": "Mozilla/5.0 OmniHub/2.0"}
    candidate_urls = [f"https://downloads.rclone.org/{zip_name}"]

    resp = None
    last_err: Exception | None = None
    for url in candidate_urls:
        try:
            r = requests.get(url, headers=headers, timeout=60, stream=True)
            if r.status_code == 200:
                resp = r
                break
            last_err = RuntimeError(f"HTTP {r.status_code} ({url})")
        except Exception as exc:
            last_err = exc

    if resp is None:
        try:
            rel = requests.get(
                "https://api.github.com/repos/rclone/rclone/releases/latest",
                headers=headers,
                timeout=15,
            )
            if rel.status_code == 200:
                suffix = f"-{os_tag}-{arch_tag}.zip"
                for asset in rel.json().get("assets", []):
                    dl_url = str(asset.get("browser_download_url") or "")
                    if dl_url.endswith(suffix):
                        r = requests.get(dl_url, headers=headers, timeout=60, stream=True)
                        if r.status_code == 200:
                            resp = r
                            break
        except Exception as exc:
            last_err = exc

    if resp is None:
        raise RuntimeError(f"自动下载 rclone 授权组件失败：{last_err or '网络不可达'}")

    with tempfile.TemporaryDirectory(prefix="omnihub_rclone_") as tmp_dir:
        zip_path = os.path.join(tmp_dir, zip_name)
        with open(zip_path, "wb") as zf_out:
            for chunk in resp.iter_content(chunk_size=1024 * 256):
                if chunk:
                    zf_out.write(chunk)
        with zipfile.ZipFile(zip_path, "r") as zf:
            target_member = next(
                (m for m in zf.namelist() if m.endswith("/" + exe_name) or m == exe_name),
                None,
            )
            if not target_member:
                raise RuntimeError(f"下载的 rclone 压缩包中未找到 {exe_name}")
            tmp_exe = os.path.join(bin_dir, f".{exe_name}.{uuid.uuid4().hex}.tmp")
            with zf.open(target_member) as src, open(tmp_exe, "wb") as dst:
                shutil.copyfileobj(src, dst)
            if os.name != "nt":
                os.chmod(tmp_exe, 0o755)
            os.replace(tmp_exe, local_bin)
    return local_bin


def cmd_drive_quick_authorize(
    drive_conf_path: str = DRIVE_RCLONE_CONF_PATH,
    bin_dir: str = OMNIHUB_BIN_DIR,
):
    proc: subprocess.Popen | None = None
    try:
        rclone_bin = _ensure_local_rclone_binary(bin_dir=bin_dir)
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        proc = subprocess.Popen(
            [rclone_bin, "authorize", "drive"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        stdout_txt, stderr_txt = proc.communicate(timeout=180)
        if proc.returncode != 0:
            err_tail = (stderr_txt or stdout_txt or "").strip()[-260:]
            raise RuntimeError(f"Google Drive 授权未完成：{err_tail or f'退出码 {proc.returncode}'}")

        combined = (stdout_txt or "").strip() or (stderr_txt or "").strip()
        conf_text, _ = _parse_and_build_drive_rclone_conf(combined)
        _write_drive_rclone_conf(conf_text, drive_conf_path)
        status = _get_drive_status_dict(drive_conf_path)
        status["message"] = "Google Drive 一键授权成功并已绑定！"
        print(json.dumps(status, ensure_ascii=False))
    except subprocess.TimeoutExpired:
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        print(json.dumps({"ok": False, "configured": False, "error": "浏览器授权超时（3 分钟未完成），请重新点击一键授权。"}, ensure_ascii=False))
    except Exception as e:
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.kill()
            except Exception:
                pass
        print(json.dumps({"ok": False, "configured": False, "error": str(e)}, ensure_ascii=False))


def _unassign_endpoints_and_wait_quota_release(endpoints: list[str], wait_s: float = 8.0) -> int:
    """
    去重释放指定云端 endpoint 列表，并轮询 list_assignments 等待 Google 配额账本真正注销这些实例。
    避免前脚刚调 unassign、后脚立刻调 assign 时因 Google 后端秒级延迟导致 G4/H100 配额仍显示占用而报 503/412。
    """
    unique_eps = []
    seen = set()
    for ep in endpoints:
        if ep and ep not in seen:
            seen.add(ep)
            unique_eps.append(ep)
    if not unique_eps:
        return 0

    stopped_count = 0
    for ep in unique_eps:
        try:
            state.client.unassign(ep)
            stopped_count += 1
        except Exception:
            pass

    if wait_s > 0:
        deadline = time.time() + wait_s
        target_set = set(unique_eps)
        while time.time() < deadline:
            try:
                remaining = {a.endpoint for a in state.client.list_assignments()}
                if not (remaining & target_set):
                    break
            except Exception:
                break
            time.sleep(1.5)
    return stopped_count


def cmd_stop_all():
    if not _has_valid_token():
        print(json.dumps({"ok": False, "error": "尚未登录 Google Colab CLI"}))
        return

    try:
        local_sessions, assignments = _safe_sync_sessions()
        endpoints_to_release: list[str] = []
        for s in list(local_sessions.values()):
            try:
                with _quiet_colab_cli():
                    rt = ColabRuntime(s.url, s.token, kernel_id=s.kernel_id)
                    try:
                        rt.execute_code(
                            "import os, urllib.request\n"
                            "try:\n"
                            "    urllib.request.urlopen(urllib.request.Request("
                            "'http://127.0.0.1:27860/minimax_api/comfyui/sync_drive', "
                            "data=b'{}', headers={'Content-Type':'application/json'}, method='POST'), timeout=18)\n"
                            "except Exception:\n"
                            "    pass\n"
                            "try:\n"
                            "    os.sync()\n"
                            "except Exception:\n"
                            "    pass\n"
                            "try:\n"
                            "    if os.path.isdir('/content/drive/MyDrive'):\n"
                            "        try:\n"
                            "            from google.colab import drive\n"
                            "            drive.flush_and_unmount()\n"
                            "        except Exception:\n"
                            "            pass\n"
                            "        if os.path.ismount('/content/drive/MyDrive'):\n"
                            "            import shutil, subprocess\n"
                            "            umount_bin = shutil.which('fusermount3') or shutil.which('fusermount')\n"
                            "            if umount_bin:\n"
                            "                subprocess.run([umount_bin, '-u', '/content/drive/MyDrive'], timeout=15, check=False)\n"
                            "except Exception:\n"
                            "    pass\n",
                            allow_stdin=False,
                            timeout=30,
                        )
                    except Exception:
                        pass
                    rt.stop(shutdown_kernel=True)
            except Exception:
                pass
            if getattr(s, "endpoint", None):
                endpoints_to_release.append(s.endpoint)
            with _quiet_colab_cli():
                state.store.remove(s.name)

        # 同时清理所有未在本地登记的云端孤儿实例 (Orphan VMs)，去重并等待配额归零
        for a in assignments:
            if getattr(a, "endpoint", None):
                endpoints_to_release.append(a.endpoint)

        stopped_count = _unassign_endpoints_and_wait_quota_release(endpoints_to_release, wait_s=8.0)

        info = state.client.get_consumption_user_info()
        active_cnt = int(info.assignments_count)
        if active_cnt == 0:
            rem_sessions = []
        else:
            rem_local, rem_assignments = _safe_sync_sessions()
            rem_sessions = _serialize_assignments(rem_local, rem_assignments)
        print(json.dumps({
            "ok": True,
            "stopped_count": stopped_count,
            "paid_balance": round(float(info.paid_compute_units_balance), 2),
            "burn_rate_hourly": round(float(info.consumption_rate_hourly), 2),
            "active_assignments": active_cnt,
            "sessions": rem_sessions,
            "message": f"🛑 已彻底释放全部云端实例！当前计费速率: {info.consumption_rate_hourly:.2f} CU/小时",
        }))
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}))


def _wait_for_runtime_ready(session: SessionState, timeout_s: int = 45) -> bool:
    """
    等待新分配的 Colab 容器内部 Jupyter Server (/api/kernels) 完成启动。
    规避容器刚启动前几秒出现的 SSLEOFError / ConnectionReset / 502 / 503。
    若检测到 404 (实例如已被销毁)，立即返回 False 以便重新分配新实例。
    """
    base_url = session.url.rstrip("/")
    probe_url = f"{base_url}/api/kernels"
    headers = {
        "Accept": "application/json",
        "X-Colab-Client-Agent": "colab-cli",
        "X-Colab-Runtime-Proxy-Token": session.token,
        "Authorization": f"Bearer {session.token}",
    }
    params = {"authuser": "0", "colab-runtime-proxy-token": session.token}
    deadline = time.time() + timeout_s
    not_found_count = 0

    while time.time() < deadline:
        try:
            r = requests.get(probe_url, headers=headers, params=params, timeout=8)
            if r.status_code == 200:
                return True
            if r.status_code in (404, 410):
                not_found_count += 1
                if not_found_count >= 2:
                    return False
        except requests.exceptions.RequestException:
            pass
        time.sleep(2.0)
    return False


GPU_ACCEL_MAP = {
    "h100": Accelerator.H100,
    "g4": Accelerator.G4,
    "a100": Accelerator.A100,
    "l4": Accelerator.L4,
    "t4": Accelerator.T4,
}


def _resolve_gpu_accel(gpu_type: str) -> Accelerator:
    return GPU_ACCEL_MAP.get((gpu_type or "g4").strip().lower(), Accelerator.G4)


def _gpu_display_label(accel: Accelerator) -> str:
    if accel == Accelerator.G4:
        return "G4 (RTX PRO 6000 · 96GB)"
    return accel.value


def _candidate_shapes_for_accel(accel: Accelerator) -> list:
    """
    为各型号 GPU 提供主备机器内存规格 (Shape) 候选序列：
    - G4 / H100：首选不传 shape (默认大内存标准池，避免部分区域对 shape=hm 报 400)，若遇 503 库存不足自动尝试 HIGH_RAM 池；
    - A100 / T4：首选 HIGH_RAM 大内存池，若遇 400/503 自动降级尝试标准内存池；
    - L4：官方固定单规格 (HIGH_MEM_ONLY_ACCELERATORS)，仅使用 None。
    """
    if accel == Accelerator.L4:
        return [None]
    if accel in (Accelerator.G4, Accelerator.H100):
        return [None, Shape.HIGH_RAM]
    primary = resolve_assign_shape(accel, high_mem=True)
    return [primary, None] if primary is not None else [None]


def _session_from_listed_assignment(a, session_name: str = "omnihub", existing: SessionState | None = None) -> SessionState:
    return SessionState(
        name=existing.name if existing and getattr(existing, "name", None) else session_name,
        token=a.runtime_proxy_info.token,
        url=a.runtime_proxy_info.url,
        endpoint=a.endpoint,
        token_expires_at=a.runtime_proxy_info.expires_at(),
        kernel_id=getattr(existing, "kernel_id", None) if existing and existing.endpoint == a.endpoint else None,
        session_id=(
            getattr(existing, "session_id", None)
            if existing and existing.endpoint == a.endpoint and getattr(existing, "session_id", None)
            else uuid.uuid4().hex
        ),
        variant=Variant.GPU.value,
        accelerator=a.accelerator.value,
        machine_shape=Shape.HIGH_RAM.name if a.machine_shape == Shape.HIGH_RAM else Shape.STANDARD.name,
    )


def _try_adopt_matching_cloud_assignment(accel: Accelerator, session_name: str = "omnihub") -> SessionState | None:
    """
    当 POST /tun/m/assign 出现网关 504 / ReadTimeout / 503 重试时，立即核对云端真实 list_assignments()：
    若 Google 后端实际上已在后台完成该型号机器分配，直接纳管返回，杜绝产生孤儿机器占满高配 GPU 名额。
    """
    try:
        assignments = state.client.list_assignments()
    except Exception:
        return None
    for a in assignments:
        if a.accelerator == accel:
            s = _session_from_listed_assignment(a, session_name=session_name)
            with _quiet_colab_cli():
                state.store.add(s)
            return s
    return None


@contextlib.contextmanager
def _single_shot_colab_assign():
    """禁用 colab_cli 内部静默阻塞 70 秒的英文重试循环，交由 OmniHub 透明重试并实时对账云端分配"""
    prev_retries = os.environ.get("COLAB_CLI_ASSIGN_RETRIES")
    os.environ["COLAB_CLI_ASSIGN_RETRIES"] = "0"
    try:
        yield
    finally:
        if prev_retries is None:
            os.environ.pop("COLAB_CLI_ASSIGN_RETRIES", None)
        else:
            os.environ["COLAB_CLI_ASSIGN_RETRIES"] = prev_retries


def _allocate_fresh_session(
    session_name: str,
    gpu_type: str,
    max_attempts: int = 3,
    shape_offset: int = 0,
) -> SessionState:
    accel = _resolve_gpu_accel(gpu_type)
    gpu_desc = _gpu_display_label(accel)
    shape_candidates = list(_candidate_shapes_for_accel(accel))
    rejected_400_shapes = set()
    nbh_by_shape = {sh: uuid.uuid4() for sh in shape_candidates}

    print(f"WAKE_LOG: 🚀 正在向 Google Colab 申请分配 {gpu_desc} 实例...", flush=True)

    max_attempts = max(1, min(10, int(max_attempts)))
    retry_delays = [6.0, 10.0]
    attempt = 0
    shape_idx = max(0, int(shape_offset))
    cleaned_412_orphans = False
    last_err_tag = "HTTP 503"
    res = None
    chosen_shape = shape_candidates[shape_idx % len(shape_candidates)]

    while attempt < max_attempts:
        valid_shapes = [sh for sh in shape_candidates if sh not in rejected_400_shapes] or [None]
        chosen_shape = valid_shapes[shape_idx % len(valid_shapes)]
        nbh = nbh_by_shape.setdefault(chosen_shape, uuid.uuid4())
        if max_attempts == 1 and len(valid_shapes) > 1:
            shape_label = "High-RAM" if chosen_shape == Shape.HIGH_RAM else "默认规格"
            print(f"WAKE_LOG: 📐 探测机器规格: {shape_label}", flush=True)

        try:
            with _quiet_colab_cli(), _single_shot_colab_assign():
                res = state.client.assign(nbh, variant=Variant.GPU, accelerator=accel, shape=chosen_shape)
            break
        except TooManyAssignmentsError as quota_err:
            adopted = _try_adopt_matching_cloud_assignment(accel, session_name=session_name)
            if adopted is not None:
                print(f"WAKE_LOG: ✅ 检测到云端已在后台完成 {accel.value} 实例分配，直接接管！", flush=True)
                return adopted
            if not cleaned_412_orphans:
                cleaned_412_orphans = True
                try:
                    lingering = [a.endpoint for a in state.client.list_assignments() if a.endpoint]
                except Exception:
                    lingering = []
                if lingering:
                    print("WAKE_LOG: 🧹 检测到账号下残留未释放实例占用并发名额，正在自动清理后重试...", flush=True)
                    _unassign_endpoints_and_wait_quota_release(lingering, wait_s=8.0)
                    continue
            raise RuntimeError(
                f"Google Colab 拒绝分配 {gpu_desc} (HTTP 412)：当前账号并发实例数已达上限，或该时段高配机型触发临时配额限制。"
                f"请确认未在其他浏览器标签页占用实例，稍后重试或临时切换为 A100 / L4。"
            ) from quota_err
        except (ColabRequestError, requests.exceptions.RequestException) as req_err:
            status = get_status_code(req_err) if isinstance(req_err, ColabRequestError) else None

            # 1) 无论报 504/503/ReadTimeout，第一时间检查云端是否其实已经分配成功
            adopted = _try_adopt_matching_cloud_assignment(accel, session_name=session_name)
            if adopted is not None:
                print(f"WAKE_LOG: ✅ 检测到云端已在后台完成 {accel.value} 实例分配，直接接管！", flush=True)
                return adopted

            # 2) 若当前机器规格报 400 Bad Request（如部分池不支持 shape=hm），立即切换候选规格且不消耗重试次数
            if status == 400 and chosen_shape is not None and None not in rejected_400_shapes:
                rejected_400_shapes.add(chosen_shape)
                shape_idx = 0
                continue
            if status == 400:
                raise RuntimeError(
                    f"Google Colab 后端拒绝分配 {gpu_desc} (HTTP 400)：当前账号订阅等级可能暂不支持该机型或可用计算单元不足，"
                    f"建议切换为其他可用机型。"
                ) from req_err

            retryable = isinstance(req_err, requests.exceptions.RequestException) or status in (429, 500, 502, 503, 504)
            if not retryable:
                raise

            last_err_tag = f"HTTP {status}" if status else type(req_err).__name__
            attempt += 1
            shape_idx += 1
            if attempt >= max_attempts:
                break

            delay = retry_delays[min(attempt - 1, len(retry_delays) - 1)]
            print(
                f"WAKE_LOG: ⏳ Google Colab 当前区域 {gpu_desc} 算力池繁忙 ({last_err_tag})，"
                f"{delay:.0f} 秒后进行第 {attempt + 1}/{max_attempts} 次申请...",
                flush=True,
            )
            time.sleep(delay)
            adopted_after_wait = _try_adopt_matching_cloud_assignment(accel, session_name=session_name)
            if adopted_after_wait is not None:
                print(f"WAKE_LOG: ✅ 检测到云端已完成 {accel.value} 实例分配，直接接管！", flush=True)
                return adopted_after_wait

    if res is None:
        if max_attempts == 1:
            raise RuntimeError(
                f"Google Colab 云端当前时段 {gpu_desc} 算力池库存不足 ({last_err_tag})，本轮申请未分到机器"
                f"（属于 Colab 官方算力池时段性缺货，非本地客户端故障）。"
            )
        raise RuntimeError(
            f"Google Colab 云端当前时段 {gpu_desc} 算力池库存不足 ({last_err_tag})，连续 {max_attempts} 次申请均未分到机器"
            f"（属于 Colab 官方算力池时段性缺货，非本地客户端故障）。建议稍等几分钟再试，或开启智能轮询多卡自动切卡。"
        )

    if isinstance(res, PostAssignmentResponse):
        token = res.runtime_proxy_info.token
        url = res.runtime_proxy_info.url
        endpoint = res.endpoint
        exp = res.runtime_proxy_info.expires_at()
    else:
        token = res.runtime_proxy_info.token if hasattr(res, "runtime_proxy_info") else getattr(res, "runtime_proxy_token", "")
        url = res.runtime_proxy_info.url if hasattr(res, "runtime_proxy_info") else ""
        endpoint = res.endpoint
        exp = res.runtime_proxy_info.expires_at() if hasattr(res, "runtime_proxy_info") else None

    s = SessionState(
        name=session_name,
        token=token,
        url=url,
        endpoint=endpoint,
        token_expires_at=exp,
        session_id=uuid.uuid4().hex,
        variant=Variant.GPU.value,
        accelerator=accel.value,
        machine_shape=Shape.HIGH_RAM.name if chosen_shape == Shape.HIGH_RAM else Shape.STANDARD.name,
    )
    with _quiet_colab_cli():
        state.store.add(s)
    print(f"WAKE_LOG: ✅ 成功分配 {accel.value} 云端虚拟机！正在等待容器内核就绪...", flush=True)
    return s


def _read_deploy_secret_and_idle() -> tuple[str, int | None]:
    import getpass

    password = os.environ.pop("OMNIHUB_ADMIN_PASSWORD", "")
    raw_idle_min = os.environ.get("OMNIHUB_IDLE_TIMEOUT_MINUTES", "").strip()
    try:
        initial_idle_minutes = int(raw_idle_min) if raw_idle_min != "" else None
    except ValueError:
        initial_idle_minutes = None
    if not password and sys.stdin.isatty():
        password = getpass.getpass("Management password (24+ URL-safe characters): ")
    return password, initial_idle_minutes


def cmd_hot_redeploy(app_py_path: str):
    """
    安全原地热更新当前在线 Colab 实例的 app.py 与 runtime_auth.py：
    - 绝不调用 unassign/assign，绝不释放或切换当前 GPU 实例；
    - 保留已下载模型与运行中的 ComfyUI 28188 进程，重启服务端后自动无缝接管。
    """
    if not _has_valid_token():
        print("WAKE_ERROR: 尚未授权登录 Google 账号，请先点击「🔑 绑定账号」", flush=True)
        return

    password, initial_idle_minutes = _read_deploy_secret_and_idle()
    if not password:
        print("WAKE_ERROR: Set a management password before deploying", flush=True)
        return

    try:
        print("WAKE_LOG: 🔍 正在定位当前在线实例（安全热更新模式，绝不释放实例）...", flush=True)
        local_sessions, assignments = _sync_and_adopt_sessions()
        ep_to_local = {
            s.endpoint: s for s in local_sessions.values() if getattr(s, "endpoint", None)
        }

        candidates: list[SessionState] = []
        seen_eps: set[str] = set()
        for a in assignments:
            existing_local = ep_to_local.get(a.endpoint)
            cand = _session_from_listed_assignment(
                a,
                session_name=(existing_local.name if existing_local else "omnihub"),
                existing=existing_local,
            )
            candidates.append(cand)
            if a.endpoint:
                seen_eps.add(a.endpoint)
        for s in local_sessions.values():
            if getattr(s, "endpoint", None) not in seen_eps and getattr(s, "url", None) and getattr(s, "token", None):
                candidates.append(s)

        if not candidates:
            print("WAKE_ERROR: 未检测到在线 Colab 实例，已取消热更新（未操作任何实例）", flush=True)
            return

        target_session: SessionState | None = None
        for cand in candidates:
            print(
                f"WAKE_LOG: 🔒 正在安全连通当前实例 [{cand.name}] ({getattr(cand, 'accelerator', 'GPU')})...",
                flush=True,
            )
            if _wait_for_runtime_ready(cand, timeout_s=30):
                target_session = cand
                with _quiet_colab_cli():
                    state.store.add(target_session)
                break

        if target_session is None:
            print(
                "WAKE_ERROR: 暂未能连上当前实例内核（已保护现场，未释放任何实例），请稍后再试",
                flush=True,
            )
            return

        _deploy_and_boot_on_session(target_session, app_py_path, password, initial_idle_minutes)
    except Exception as e:
        print(f"WAKE_ERROR: {str(e)}", flush=True)


def cmd_wake(gpu_type: str, app_py_path: str, max_attempts: int = 3, shape_offset: int = 0):
    """
    无浏览器一键唤醒 Colab GPU 并自动部署 OmniHub 多模型服务端：
    1. 全量云端分配对账：遍历账号下全部云端 assignments（含未在本地登记的孤儿实例），优先复用同型号健康实例，
       并彻底释放异构/残留孤儿实例且等待配额归零，杜绝孤儿机器占满 G4/H100 单实例配额导致 503/412
    2. 等待容器 Jupyter 端点 (/api/kernels) TLS/HTTP 握手就绪，规避 SSLEOFError
    3. 上传本地最新 app.py 到 /content/app.py
    4. 在远端内核安装依赖并后台拉起 app.py，提取 https://xxxx.gradio.live 隧道链接返回给 Mac 客户端
    """
    if not _has_valid_token():
        print("WAKE_ERROR: 尚未授权登录 Google 账号，请先点击「🔑 绑定账号」", flush=True)
        return

    password, initial_idle_minutes = _read_deploy_secret_and_idle()
    if not password:
        print("WAKE_ERROR: Set a management password before deploying", flush=True)
        return

    try:
        session_name = "omnihub"
        requested_accel = _resolve_gpu_accel(gpu_type)
        print("WAKE_LOG: 🔍 正在检查账号下已有的 Colab 实例...", flush=True)
        local_sessions, assignments = _safe_sync_sessions()
        ep_to_local = {
            s.endpoint: s for s in local_sessions.values() if getattr(s, "endpoint", None)
        }

        preferred_local = (
            local_sessions.get(session_name)
            or (list(local_sessions.values())[0] if local_sessions else None)
        )
        if preferred_local and getattr(preferred_local, "name", None):
            session_name = preferred_local.name

        target_session: SessionState | None = None
        matching_assignments = [a for a in assignments if a.accelerator == requested_accel]
        other_assignments = [a for a in assignments if a.accelerator != requested_accel]
        dead_matching_eps: list[str] = []

        # 1) 优先在账号全部云端活跃分配中查找与目标 GPU 型号一致的健康实例（包含此前超时遗留但实际已创建成功的孤儿实例）
        for a in matching_assignments:
            existing_local = ep_to_local.get(a.endpoint)
            candidate = _session_from_listed_assignment(a, session_name=session_name, existing=existing_local)
            print(
                f"WAKE_LOG: ♻️ 正在检查已有实例 [{candidate.name}] ({a.accelerator.value}) 连通性...",
                flush=True,
            )
            if _wait_for_runtime_ready(candidate, timeout_s=18):
                target_session = candidate
                with _quiet_colab_cli():
                    state.store.add(target_session)
                break
            else:
                print(f"WAKE_LOG: ⚠️ 旧实例 ({a.endpoint[:18]}...) 已失效或正在销毁，准备清理...", flush=True)
                dead_matching_eps.append(a.endpoint)

        if target_session is not None:
            # 已复用目标型号实例：顺带释放重复同型号孤儿实例及本地记录过的旧异构实例，防止双倍扣费
            extra_eps = list(dead_matching_eps)
            for a in matching_assignments:
                if a.endpoint != target_session.endpoint:
                    extra_eps.append(a.endpoint)
            for s in list(local_sessions.values()):
                if s.endpoint and s.endpoint != target_session.endpoint:
                    extra_eps.append(s.endpoint)
                if s.name != target_session.name:
                    with _quiet_colab_cli():
                        state.prune_session(s.name)
            if extra_eps:
                _unassign_endpoints_and_wait_quota_release(extra_eps, wait_s=5.0)
        else:
            # 2) 未找到可复用的目标型号实例：释放账号下占用的旧型号/失效孤儿实例并等待配额账本归零，再申请新机器
            release_eps = list(dead_matching_eps) + [a.endpoint for a in other_assignments if a.endpoint]
            for s in list(local_sessions.values()):
                if getattr(s, "endpoint", None):
                    release_eps.append(s.endpoint)
                with _quiet_colab_cli():
                    state.prune_session(s.name)

            if release_eps:
                old_labels = sorted({a.accelerator.value for a in other_assignments} | (
                    {requested_accel.value} if dead_matching_eps else set()
                ))
                label_str = " / ".join(old_labels) if old_labels else "旧实例"
                print(
                    f"WAKE_LOG: 🔄 当前已占用实例 [{label_str}]，正在彻底释放并等待配额就绪以切换为 [{requested_accel.value}]...",
                    flush=True,
                )
                _unassign_endpoints_and_wait_quota_release(release_eps, wait_s=8.0)

            if max_attempts == 3 and shape_offset == 0:
                target_session = _allocate_fresh_session(session_name, gpu_type)
            else:
                target_session = _allocate_fresh_session(
                    session_name,
                    gpu_type,
                    max_attempts=max_attempts,
                    shape_offset=shape_offset,
                )
            if not _wait_for_runtime_ready(target_session, timeout_s=50):
                print("WAKE_LOG: ⏳ 容器仍在初始化，继续尝试连接内核...", flush=True)

        _deploy_and_boot_on_session(target_session, app_py_path, password, initial_idle_minutes)

    except Exception as e:
        print(f"WAKE_ERROR: {str(e)}", flush=True)


def _deploy_and_boot_on_session(
    target_session: SessionState,
    app_py_path: str,
    password: str,
    initial_idle_minutes: int | None,
) -> None:
    print("WAKE_LOG: 正在上传最新多模型开源服务端代码 (app.py)...", flush=True)
    contents = ContentsClient(target_session)
    for up_attempt in range(4):
        try:
            contents.upload(app_py_path, "content/app.py")
            break
        except Exception as up_err:
            if up_attempt == 3:
                raise up_err
            time.sleep(2.5)

    contents.upload(os.path.join(os.path.dirname(app_py_path), "runtime_auth.py"), "content/runtime_auth.py")
    rclone_conf_text = _build_rclone_drive_conf()
    if rclone_conf_text:
        tmp_rc_fd, tmp_rc_path = tempfile.mkstemp(prefix="omnihub_rc_", suffix=".conf")
        try:
            with os.fdopen(tmp_rc_fd, "w", encoding="utf-8") as rcf:
                rcf.write(rclone_conf_text)
            os.chmod(tmp_rc_path, 0o600)
            contents.upload(tmp_rc_path, "content/.omnihub_rclone.conf")
        except Exception:
            pass
        finally:
            if os.path.exists(tmp_rc_path):
                try:
                    os.remove(tmp_rc_path)
                except Exception:
                    pass

    print("WAKE_LOG: 正在云端配置 Google Drive 持久化、多模型引擎并启动隧道 (约需 40~90 秒)...", flush=True)
    boot_code = r"""
import os, sys, time, re, shutil, subprocess

with open(ADMIN_STAGE, encoding="ascii") as stream:
    admin_password = stream.read()
os.unlink(ADMIN_STAGE)

if not shutil.which("nginx"):
    _apt_env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
    _apt_opts = ["-o", "DPkg::Lock::Timeout=60"]
    subprocess.run(["apt-get", "update", "-qq", *_apt_opts], env=_apt_env, check=False)
    _ngx = subprocess.run(
        ["apt-get", "install", "-y", "-qq", *_apt_opts, "nginx-light"],
        env=_apt_env,
        capture_output=True,
        text=True,
        check=False,
    )
    if _ngx.returncode != 0 or not shutil.which("nginx"):
        subprocess.run(
            ["apt-get", "update", "-qq", *_apt_opts, "--allow-releaseinfo-change"],
            env=_apt_env,
            check=False,
        )
        _ngx2 = subprocess.run(
            ["apt-get", "install", "-y", "-qq", *_apt_opts, "nginx-light"],
            env=_apt_env,
            capture_output=True,
            text=True,
            check=False,
        )
        if _ngx2.returncode != 0 or not shutil.which("nginx"):
            _err_detail = ((_ngx2.stderr or _ngx2.stdout or _ngx.stderr or _ngx.stdout) or "").strip()[-300:]
            raise RuntimeError(f"安装 nginx-light 失败 (exit={_ngx2.returncode}): {_err_detail}")
    # apt may start the distribution's default site.
    subprocess.run(["service", "nginx", "stop"], check=False)

# 0. 先停止旧 app.py / nginx ingress / llama-server，避免残留 nginx 占用 7860/8188 或占住 FUSE 挂载点
subprocess.run(["pkill", "-TERM", "-f", "python.*/content/app.py"], check=False)
subprocess.run(["pkill", "-TERM", "-f", "nginx.*omnihub-auth-"], check=False)
subprocess.run(["pkill", "-TERM", "-f", "llama-server"], check=False)
for _ in range(10):
    _alive = subprocess.run(
        ["pgrep", "-f", "python.*/content/app.py|nginx.*omnihub-auth-"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if _alive.returncode != 0:
        break
    time.sleep(0.5)
subprocess.run(["pkill", "-KILL", "-f", "python.*/content/app.py"], check=False)
subprocess.run(["pkill", "-KILL", "-f", "nginx.*omnihub-auth-"], check=False)
subprocess.run(["pkill", "-KILL", "-f", "llama-server"], check=False)
if subprocess.run(["pgrep", "-f", "python.*/content/app.py"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
    # 若旧 app.py 卡在 FUSE 不可中断睡眠 (D 状态)，强制懒卸载 FUSE 并结束 rclone 即可立刻解除阻塞
    _um = shutil.which("fusermount3") or shutil.which("fusermount")
    if _um:
        subprocess.run([_um, "-uz", "/content/drive/MyDrive"], check=False)
    subprocess.run(["pkill", "-KILL", "-f", "rclone mount omnihub_gdrive:"], check=False)
    time.sleep(1.0)
time.sleep(0.5)

# 0.5 清理旧实例可能残留的公共 ADC 失效 rclone 配置；若未通过原生 DriveFS 挂载且用户配置了自有 OAuth rclone，则启用备用挂载
rc_existing = os.path.expanduser("~/.config/rclone/rclone.conf")
rc_stage = "/content/.omnihub_rclone.conf"
rc_updated = os.path.exists(rc_stage)
if rc_updated:
    rc_dir = os.path.expanduser("~/.config/rclone")
    os.makedirs(rc_dir, mode=0o700, exist_ok=True)
    shutil.move(rc_stage, rc_existing)
    os.chmod(rc_existing, 0o600)
elif os.path.exists(rc_existing):
    try:
        rc_txt = open(rc_existing, "r", encoding="utf-8", errors="ignore").read()
        if "client_id = 764086051850-" in rc_txt:
            os.remove(rc_existing)
    except Exception:
        pass

_is_rclone_mounted = False
try:
    with open("/proc/mounts", "r", encoding="utf-8", errors="ignore") as _mf:
        for _ln in _mf:
            if "/content/drive/MyDrive" in _ln and ("fuse.rclone" in _ln or "omnihub_gdrive" in _ln):
                _is_rclone_mounted = True
                break
except Exception:
    pass

_native_drive_ok = (
    os.path.isdir("/content/drive/MyDrive")
    and os.path.exists("/content")
    and os.stat("/content/drive/MyDrive").st_dev != os.stat("/content").st_dev
    and not _is_rclone_mounted
)
if not _native_drive_ok and os.path.exists(rc_existing):
    if _is_rclone_mounted and rc_updated:
        _umount = shutil.which("fusermount3") or shutil.which("fusermount")
        if _umount:
            subprocess.run([_umount, "-uz", "/content/drive/MyDrive"], check=False)
        subprocess.run(["pkill", "-f", "rclone mount omnihub_gdrive:"], check=False)
        time.sleep(1.5)
    if not shutil.which("rclone"):
        subprocess.run(
            ["bash", "-lc", "curl -fsSL https://downloads.rclone.org/rclone-current-linux-amd64.zip -o /tmp/rclone.zip && unzip -q -o /tmp/rclone.zip -d /tmp && cp /tmp/rclone-*-linux-amd64/rclone /usr/local/bin/rclone && chmod +x /usr/local/bin/rclone && rm -rf /tmp/rclone*"],
            check=False,
        )
    if shutil.which("rclone") and not os.path.ismount("/content/drive/MyDrive"):
        if not shutil.which("fusermount3"):
            subprocess.run(["apt-get", "update", "-qq"], check=False)
            subprocess.run(["apt-get", "install", "-y", "-qq", "fuse3"], check=False)
        mk_res = subprocess.run(["rclone", "mkdir", "omnihub_gdrive:OmniHub"], check=False)
        if mk_res.returncode == 0 and os.path.exists("/dev/fuse") and shutil.which("fusermount3"):
            os.makedirs("/content/drive/MyDrive", exist_ok=True)
            rc_log_f = open("/tmp/rclone_mount.log", "w", encoding="utf-8")
            mount_proc = subprocess.Popen(
                [
                    "rclone", "mount", "omnihub_gdrive:", "/content/drive/MyDrive",
                    "--vfs-cache-mode", "full",
                    "--vfs-write-back", "5s",
                    "--vfs-cache-max-size", "40G",
                    "--vfs-cache-max-age", "5m",
                    "--vfs-read-chunk-size", "128M",
                    "--vfs-read-chunk-size-limit", "512M",
                    "--vfs-read-ahead", "128M",
                    "--dir-cache-time", "60s",
                    "--drive-chunk-size", "128M",
                    "--buffer-size", "64M",
                    "--transfers", "4",
                    "--tpslimit", "8",
                    "--tpslimit-burst", "12",
                    "--allow-non-empty",
                ],
                stdin=subprocess.DEVNULL,
                stdout=rc_log_f,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            rc_log_f.close()
            for _ in range(24):
                if os.path.ismount("/content/drive/MyDrive"):
                    for _sub in ("Models", "Outputs", "ComfyUI"):
                        os.makedirs(f"/content/drive/MyDrive/OmniHub/{_sub}", exist_ok=True)
                    print("✅ 已自动挂载 Google Drive (/content/drive/MyDrive/OmniHub)！", flush=True)
                    break
                if mount_proc.poll() is not None:
                    break
                time.sleep(0.5)
            else:
                pass
            if not os.path.ismount("/content/drive/MyDrive"):
                err_tail = ""
                try:
                    err_tail = open("/tmp/rclone_mount.log", "r", encoding="utf-8", errors="replace").read().strip()[-300:]
                except Exception:
                    pass
                print(f"⚠️ Google Drive FUSE 挂载未就绪: {err_tail or 'timeout'}", flush=True)
                try:
                    if not os.listdir("/content/drive/MyDrive"):
                        os.rmdir("/content/drive/MyDrive")
                except Exception:
                    pass

# 1. 如果尚未安装 DiffSynth-Studio，自动快速安装 (含最新 transformers 以支持 Qwen3.8-27B)
if not os.path.exists("/content/DiffSynth-Studio"):
    print("正在克隆 DiffSynth-Studio...", flush=True)
    subprocess.run(["git", "clone", "--depth", "1", "https://github.com/modelscope/DiffSynth-Studio.git", "/content/DiffSynth-Studio"], check=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "transformers", "accelerate", "bitsandbytes", "huggingface_hub", "hf_transfer", "qwen-vl-utils", "einops", "kernels>=0.17.2,<0.18.0", "av", "gradio", "modelscope", "imageio", "imageio-ffmpeg", "scipy", "soundfile", "librosa"], check=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "fla-core", "flash-linear-attention"], check=False)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "--only-binary=:all:", "causal-conv1d"], check=False)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-e", "/content/DiffSynth-Studio"], check=True)
else:
    try:
        from fla.ops.gated_delta_rule import chunk_gated_delta_rule  # noqa: F401
        import kernels  # noqa: F401
    except Exception:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "einops", "kernels>=0.17.2,<0.18.0"], check=False)
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "--force-reinstall", "fla-core", "flash-linear-attention"], check=False)

# 2. 旧 app.py / nginx / llama-server 已在挂载前彻底清理，这里仅作二次轻量收尾
subprocess.run(["pkill", "-f", "llama-server"], check=False)

# 3. 后台启动 /content/app.py 并等待 gradio.live 链接生成
log_path = "/content/omnihub_server.log"
if os.path.exists(log_path):
    os.remove(log_path)

with open(log_path, "w") as out_f:
    child_env = {**os.environ, "OMNIHUB_ADMIN_PASSWORD": admin_password}
    if INITIAL_IDLE_MINUTES is not None:
        child_env["OMNIHUB_IDLE_TIMEOUT_MINUTES"] = str(INITIAL_IDLE_MINUTES)
    app_proc = subprocess.Popen([sys.executable, "-u", "/content/app.py"], cwd="/content", env=child_env, stdout=out_f, stderr=subprocess.STDOUT)

url_re = re.compile(r"^OmniHub URL: (https://[a-zA-Z0-9-]+\.gradio\.live)$", re.MULTILINE)
found_url = None
for _ in range(90):
    time.sleep(2)
    if os.path.exists(log_path):
        txt = open(log_path, "r", errors="replace").read()
        m = url_re.search(txt)
        if m:
            found_url = m.group(1)
            break
    if app_proc.poll() is not None:
        break

if found_url:
    print("WAKE_URL:" + found_url, flush=True)
else:
    tail = open(log_path, "r", errors="replace").read()[-600:] if os.path.exists(log_path) else "no log"
    print("WAKE_ERROR: 启动超时，日志尾部: " + tail, flush=True)
"""

    def _on_kid(kid):
        target_session.kernel_id = kid
        state.store.add(target_session)

    def _on_sid(sid):
        target_session.session_id = sid
        state.store.add(target_session)

    def _run_boot_on_runtime(use_saved_kernel: bool):
        rt = ColabRuntime(
            target_session.url,
            target_session.token,
            session_name=target_session.name,
            history=state.history,
            kernel_id=target_session.kernel_id if use_saved_kernel else None,
            session_id=target_session.session_id if use_saved_kernel else None,
            on_kernel_started=_on_kid,
            on_session_started=_on_sid,
        )
        try:
            # Each retry gets its own single-use file. The password never
            # enters the execute_request source or the streamed wake log.
            stage = ".omnihub-management-" + uuid.uuid4().hex
            with tempfile.TemporaryDirectory() as directory:
                password_file = os.path.join(directory, "management")
                with open(password_file, "w", encoding="ascii") as stream:
                    stream.write(password)
                contents.upload(password_file, "content/" + stage)
            code = (
                "ADMIN_STAGE = " + repr("/content/" + stage) + "\n"
                + "INITIAL_IDLE_MINUTES = " + repr(initial_idle_minutes) + "\n"
                + boot_code
            )
            return rt.execute_code(code, allow_stdin=False, timeout=300)
        finally:
            try:
                rt.stop()
            except Exception:
                pass

    try:
        outputs = _run_boot_on_runtime(use_saved_kernel=True)
    except Exception:
        target_session.kernel_id = None
        target_session.session_id = None
        outputs = _run_boot_on_runtime(use_saved_kernel=False)

    for out in outputs:
        if "text" in out:
            for line in out["text"].splitlines():
                print(line, flush=True)
        elif out.get("output_type") == "error":
            print("WAKE_ERROR: " + out.get("evalue", "Execution error"), flush=True)


class _ProxyAuthExpiredError(RuntimeError):
    """Runtime Proxy Token 已过期或失效 (HTTP 401/403)，需立即通过 list_assignments 刷新"""


def _session_token_ttl_seconds(s: SessionState) -> float:
    exp = getattr(s, "token_expires_at", None)
    if exp is None:
        return 3600.0
    try:
        if isinstance(exp, (int, float)):
            return float(exp) - time.time()
        if hasattr(exp, "timestamp"):
            return float(exp.timestamp()) - time.time()
        if isinstance(exp, str) and exp.strip():
            dt = datetime.fromisoformat(exp.strip().replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp() - time.time()
    except Exception:
        pass
    return 3600.0


def _sync_and_adopt_sessions():
    local_sessions, assignments = _safe_sync_sessions()
    ep_map = {a.endpoint: a for a in assignments}

    if not local_sessions and assignments:
        a0 = assignments[0]
        s_auto = SessionState(
            name="omnihub",
            token=a0.runtime_proxy_info.token,
            url=a0.runtime_proxy_info.url,
            endpoint=a0.endpoint,
            token_expires_at=a0.runtime_proxy_info.expires_at(),
            session_id=uuid.uuid4().hex,
            variant=Variant.GPU.value,
            accelerator=a0.accelerator.value,
            machine_shape=Shape.HIGH_RAM.name if a0.machine_shape == Shape.HIGH_RAM else Shape.STANDARD.name,
        )
        with _quiet_colab_cli():
            state.store.add(s_auto)
        local_sessions = {"omnihub": s_auto}

    for s in list(local_sessions.values()):
        changed = False
        if s.endpoint in ep_map:
            info_proxy = ep_map[s.endpoint].runtime_proxy_info
            if s.token != info_proxy.token or s.url != info_proxy.url:
                changed = True
            s.token = info_proxy.token
            s.url = info_proxy.url
            s.token_expires_at = info_proxy.expires_at()
        if not getattr(s, "session_id", None):
            s.session_id = uuid.uuid4().hex
            changed = True
        if changed:
            with _quiet_colab_cli():
                state.store.add(s)

    return local_sessions, assignments


def _touch_colab_tunnel_keepalive(endpoint: str) -> bool:
    if not endpoint:
        return False
    try:
        keepalive_url = f"{state.client.colab_domain.rstrip('/')}/tun/m/{endpoint}/keep-alive/"
        state.client._issue_request(
            keepalive_url,
            method="GET",
            headers={"X-Colab-Tunnel": "Google"},
        )
        return True
    except Exception:
        return False


def _resolve_or_start_remote_kernel(s: SessionState, timeout_s: float = 12.0) -> str:
    """
    通过 Colab 官方 Runtime Proxy 查询或启动远端 Jupyter 内核。
    严禁删除其他已有内核，避免误杀并发调试或子任务内核。
    """
    base_url = (s.url or "").rstrip("/")
    if not base_url or not s.token:
        raise RuntimeError("Session missing runtime proxy URL or token")

    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "X-Colab-Client-Agent": "vscode",
        "X-Colab-Runtime-Proxy-Token": s.token,
        "Authorization": f"Bearer {s.token}",
    }
    params = {"authuser": "0", "colab-runtime-proxy-token": s.token}

    r = requests.get(f"{base_url}/api/kernels", headers=headers, params=params, timeout=timeout_s)
    if r.status_code in (401, 403):
        raise _ProxyAuthExpiredError(f"Runtime proxy HTTP {r.status_code}")
    if r.status_code != 200:
        raise RuntimeError(f"GET /api/kernels returned HTTP {r.status_code}")

    kernels = r.json() if r.text else []
    active_kid = None
    if isinstance(kernels, list) and kernels:
        known_ids = [str(k.get("id")) for k in kernels if isinstance(k, dict) and k.get("id")]
        if known_ids:
            active_kid = s.kernel_id if (s.kernel_id in known_ids) else known_ids[0]

    if not active_kid:
        pr = requests.post(
            f"{base_url}/api/kernels",
            headers=headers,
            params=params,
            json={"name": "python3"},
            timeout=timeout_s,
        )
        if pr.status_code in (401, 403):
            raise _ProxyAuthExpiredError(f"POST /api/kernels HTTP {pr.status_code}")
        if pr.status_code not in (200, 201):
            raise RuntimeError(f"POST /api/kernels returned HTTP {pr.status_code}")
        pdata = pr.json() if pr.text else {}
        active_kid = str(pdata.get("id") or "")

    if not active_kid:
        raise RuntimeError("Unable to obtain remote Jupyter kernel_id")

    changed = False
    if s.kernel_id != active_kid:
        s.kernel_id = active_kid
        changed = True
    if not s.session_id:
        s.session_id = uuid.uuid4().hex
        changed = True
    if changed:
        with _quiet_colab_cli():
            state.store.add(s)
    return active_kid


def _open_colab_proxy_ws(s: SessionState, kernel_id: str, timeout_s: float = 15.0) -> websocket.WebSocket:
    """
    建立直连 Google Colab 官方外部 Runtime Proxy (*.prod.r.colab.dev) 的常驻 WebSocket 通道，
    显式携带 colab-runtime-proxy-token、token、authuser=0 查询参数与认证请求头，
    确保 Google 外部代理层始终观测到活跃 WebSocket 连接 (connections >= 1)。
    """
    base_url = (s.url or "").rstrip("/")
    if base_url.startswith("https://"):
        ws_base = "wss://" + base_url[len("https://"):]
    elif base_url.startswith("http://"):
        ws_base = "ws://" + base_url[len("http://"):]
    else:
        ws_base = "wss://" + base_url

    sid = s.session_id or uuid.uuid4().hex
    qs = urllib.parse.urlencode({
        "session_id": sid,
        "token": s.token,
        "colab-runtime-proxy-token": s.token,
        "authuser": "0",
    })
    ws_url = f"{ws_base}/api/kernels/{kernel_id}/channels?{qs}"
    headers = [
        f"X-Colab-Runtime-Proxy-Token: {s.token}",
        f"Authorization: Bearer {s.token}",
        "X-Colab-Client-Agent: vscode",
        "User-Agent: OmniHub/2.0",
    ]
    return websocket.create_connection(
        ws_url,
        timeout=timeout_s,
        origin=base_url,
        header=headers,
        enable_multithread=True,
    )


def _drain_proxy_ws_frames(ws: websocket.WebSocket, wait_s: float = 1.0, stop_on_msg_id: str = "") -> bool:
    """排空服务端下发的 Jupyter 消息与控制帧（自动回复 Ping -> Pong，遇到 Close 立即返回 False）"""
    deadline = time.time() + max(0.05, wait_s)
    while True:
        rem = deadline - time.time()
        if rem <= 0:
            return True
        try:
            ws.settimeout(min(rem, 1.0))
            opcode, frame = ws.recv_data(control_frame=True)
            if opcode == ABNF.OPCODE_CLOSE:
                return False
            if stop_on_msg_id and opcode == ABNF.OPCODE_TEXT and frame:
                raw_txt = frame.decode("utf-8", errors="replace") if isinstance(frame, (bytes, bytearray)) else str(frame)
                if stop_on_msg_id in raw_txt and '"execute_reply"' in raw_txt:
                    return True
        except websocket.WebSocketTimeoutException:
            return True
        except Exception:
            return False


def _send_proxy_ws_heartbeat(ws: websocket.WebSocket, session_id: str, touch_client_hb: bool = False) -> bool:
    """在已打开的外部 Runtime Proxy WebSocket 上发送 Ping 与 Jupyter execute_request，刷新代理与内核活跃度"""
    msg_id = uuid.uuid4().hex
    hb_file = "/tmp/.omnihub_client_hb" if touch_client_hb else "/tmp/.omnihub_proxy_hb"
    code = f"import pathlib; pathlib.Path('{hb_file}').touch(); _omnihub_hb = 1"
    msg = {
        "channel": "shell",
        "header": {
            "msg_id": msg_id,
            "username": "omnihub",
            "session": session_id,
            "date": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "msg_type": "execute_request",
            "version": "5.3",
        },
        "parent_header": {},
        "metadata": {},
        "content": {
            "code": code,
            "silent": False,
            "store_history": False,
            "user_expressions": {},
            "allow_stdin": False,
            "stop_on_error": False,
        },
    }
    try:
        ws.settimeout(10.0)
        ws.ping("omnihub")
        ws.send(json.dumps(msg))
        return _drain_proxy_ws_frames(ws, wait_s=2.0, stop_on_msg_id=msg_id)
    except Exception:
        return False


def cmd_keepalive():
    """
    单次向活跃的 Colab Headless 实例发送官方 Runtime Proxy 探活与轻量 Jupyter 内核脉冲（兼容 CLI / Windows / Linux 调用）。
    macOS 客户端优先使用长连接常驻子进程 keepalive_daemon。
    """
    if not _has_valid_token():
        print(json.dumps({"ok": True, "logged_in": False}))
        return

    try:
        local_sessions, assignments = _sync_and_adopt_sessions()
        touched = 0
        warnings = []

        for s in list(local_sessions.values()):
            _touch_colab_tunnel_keepalive(s.endpoint)
            if not s.url or not s.token:
                continue

            ws = None
            try:
                active_kid = _resolve_or_start_remote_kernel(s, timeout_s=12.0)
                ws = _open_colab_proxy_ws(s, active_kid, timeout_s=15.0)
                if _send_proxy_ws_heartbeat(ws, s.session_id or uuid.uuid4().hex, touch_client_hb=True):
                    touched += 1
                else:
                    warnings.append(f"{s.name}: heartbeat closed")
            except Exception as touch_err:
                warnings.append(f"{s.name}: {touch_err}")
            finally:
                if ws is not None:
                    try:
                        ws.close(timeout=1)
                    except Exception:
                        pass

        info = state.client.get_consumption_user_info()
        payload = {
            "ok": True,
            "logged_in": True,
            "touched_kernels": touched,
            "paid_balance": round(float(info.paid_compute_units_balance), 2),
            "burn_rate_hourly": round(float(info.consumption_rate_hourly), 2),
            "active_assignments": int(info.assignments_count),
            "sessions": _serialize_assignments(local_sessions, assignments),
        }
        if warnings:
            payload["warning"] = "; ".join(warnings)
        print(json.dumps(payload))
    except Exception as e:
        print(json.dumps({"ok": False, "logged_in": True, "error": str(e)}))


def cmd_keepalive_daemon():
    """
    macOS 原生客户端专属常驻保活守护进程：
    - 始终保持一条直连 Google Colab 官方外部 Runtime Proxy (wss://*.prod.r.colab.dev/api/kernels/<id>/channels)
      的真实 WebSocket 长连接，使代理层与 Jupyter 内核的 connections 持续 >= 1（杜绝无浏览器模式下 ~20 分钟孤儿实例强杀）；
    - 每 25 秒在长连接上发送一次 WebSocket Ping + Jupyter execute_request 脉冲；
    - 每 45 秒调用 /tun/m/<endpoint>/keep-alive/ 并拉取实时 CU 余额/速率，通过 KEEPALIVE_JSON: 行流式推送给客户端；
    - 在代理 Token 临近过期 (<10 分钟) 或连接断开时自动刷新 runtimeProxyInfo 并无缝重连；
    - 监听父进程 stdin 管道 EOF 与进程生命周期：一旦 OmniHub.app 断开实例或退出，立即关闭 WebSocket 并零残留退出。
    """
    stop_event = threading.Event()
    initial_ppid = os.getppid()

    def _handle_sig(_signum, _frame):
        stop_event.set()

    for sig_name in ("SIGTERM", "SIGINT"):
        sig_obj = getattr(signal, sig_name, None)
        if sig_obj is not None:
            try:
                signal.signal(sig_obj, _handle_sig)
            except Exception:
                pass

    if sys.stdin is not None and not sys.stdin.isatty():
        def _watch_stdin_eof():
            try:
                while not stop_event.is_set():
                    data = sys.stdin.read(1)
                    if data == "":
                        stop_event.set()
                        break
            except Exception:
                stop_event.set()

        threading.Thread(target=_watch_stdin_eof, daemon=True).start()

    def _emit(obj: dict):
        try:
            print("KEEPALIVE_JSON:" + json.dumps(obj, ensure_ascii=False), flush=True)
        except Exception:
            stop_event.set()

    if not _has_valid_token():
        _emit({"ok": True, "logged_in": False, "ws_connected": False})
        return

    ws_map: dict[str, tuple[websocket.WebSocket, str, str]] = {}  # endpoint -> (ws, url, token)

    def _close_ws(ep: str):
        entry = ws_map.pop(ep, None)
        if entry is not None:
            try:
                entry[0].close(timeout=1)
            except Exception:
                pass

    def _close_all_ws():
        for ep in list(ws_map.keys()):
            _close_ws(ep)

    last_sync_ts = 0.0
    last_hb_ts = 0.0
    last_usage_ts = 0.0
    force_resync = True
    local_sessions: dict[str, SessionState] = {}

    try:
        while not stop_event.is_set():
            if os.name != "nt" and os.getppid() != initial_ppid:
                stop_event.set()
                break

            now = time.time()
            min_ttl = min((_session_token_ttl_seconds(s) for s in local_sessions.values()), default=3600.0)
            if force_resync or (now - last_sync_ts) >= 480.0 or min_ttl < 600.0:
                try:
                    local_sessions, _ = _sync_and_adopt_sessions()
                    last_sync_ts = time.time()
                    force_resync = False
                    active_eps = {s.endpoint for s in local_sessions.values() if s.endpoint}
                    for stale_ep in list(ws_map.keys()):
                        if stale_ep not in active_eps:
                            _close_ws(stale_ep)
                except Exception as sync_err:
                    _emit({"ok": False, "logged_in": True, "ws_connected": bool(ws_map), "warning": f"sync: {sync_err}"})

            if not local_sessions:
                if (now - last_usage_ts) >= 30.0:
                    try:
                        info = state.client.get_consumption_user_info()
                        last_usage_ts = time.time()
                        _emit({
                            "ok": True,
                            "logged_in": True,
                            "ws_connected": False,
                            "paid_balance": round(float(info.paid_compute_units_balance), 2),
                            "burn_rate_hourly": round(float(info.consumption_rate_hourly), 2),
                            "active_assignments": int(info.assignments_count),
                        })
                    except Exception:
                        pass
                stop_event.wait(6.0)
                force_resync = True
                continue

            # 确保每个活跃会话都持有常驻外部 Runtime Proxy WebSocket
            need_hb = (time.time() - last_hb_ts) >= 25.0
            any_ws_ok = False
            last_warn = ""

            for s in list(local_sessions.values()):
                if stop_event.is_set():
                    break
                ep = s.endpoint or s.name
                existing = ws_map.get(ep)
                if existing is not None:
                    old_ws, old_url, old_tok = existing
                    if not getattr(old_ws, "connected", False) or old_url != s.url or old_tok != s.token:
                        _close_ws(ep)
                        existing = None

                if existing is None:
                    try:
                        kid = _resolve_or_start_remote_kernel(s, timeout_s=12.0)
                        new_ws = _open_colab_proxy_ws(s, kid, timeout_s=15.0)
                        if _send_proxy_ws_heartbeat(new_ws, s.session_id or uuid.uuid4().hex, touch_client_hb=False):
                            ws_map[ep] = (new_ws, s.url, s.token)
                            any_ws_ok = True
                            last_hb_ts = time.time()
                        else:
                            try:
                                new_ws.close(timeout=1)
                            except Exception:
                                pass
                            force_resync = True
                    except _ProxyAuthExpiredError as auth_err:
                        last_warn = str(auth_err)
                        force_resync = True
                    except Exception as conn_err:
                        last_warn = str(conn_err)
                        force_resync = True
                else:
                    cur_ws = existing[0]
                    if need_hb:
                        if _send_proxy_ws_heartbeat(cur_ws, s.session_id or uuid.uuid4().hex, touch_client_hb=False):
                            any_ws_ok = True
                        else:
                            _close_ws(ep)
                            force_resync = True
                            last_warn = "ws heartbeat lost, reconnecting"
                    else:
                        if _drain_proxy_ws_frames(cur_ws, wait_s=1.0):
                            any_ws_ok = True
                        else:
                            _close_ws(ep)
                            force_resync = True
                            last_warn = "ws closed by peer, reconnecting"

            if need_hb and any_ws_ok:
                last_hb_ts = time.time()

            now2 = time.time()
            if (now2 - last_usage_ts) >= 45.0 or (last_usage_ts == 0.0):
                for s in list(local_sessions.values()):
                    _touch_colab_tunnel_keepalive(s.endpoint)
                try:
                    info = state.client.get_consumption_user_info()
                    last_usage_ts = now2
                    payload = {
                        "ok": True,
                        "logged_in": True,
                        "ws_connected": any_ws_ok,
                        "paid_balance": round(float(info.paid_compute_units_balance), 2),
                        "burn_rate_hourly": round(float(info.consumption_rate_hourly), 2),
                        "active_assignments": int(info.assignments_count),
                    }
                    if last_warn:
                        payload["warning"] = last_warn
                    _emit(payload)
                except Exception as usage_err:
                    last_usage_ts = now2
                    _emit({"ok": False, "logged_in": True, "ws_connected": any_ws_ok, "warning": str(usage_err)})

            if not any_ws_ok and not stop_event.is_set():
                stop_event.wait(3.0)
            elif need_hb and not stop_event.is_set():
                stop_event.wait(1.0)
    finally:
        _close_all_ws()


def main(argv=None):
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("auth_status")
    sub.add_parser("auth_url")
    sub.add_parser("auth_logout")

    p_code = sub.add_parser("auth_code")
    p_code.add_argument("code", type=str)

    p_wake = sub.add_parser("wake")
    p_wake.add_argument("--gpu", type=str, default="G4")
    p_wake.add_argument(
        "--app-py",
        type=str,
        default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py"),
    )
    p_wake.add_argument("--max-attempts", type=int, default=3)
    p_wake.add_argument("--shape-offset", type=int, default=0)

    p_redeploy = sub.add_parser("hot_redeploy")
    p_redeploy.add_argument(
        "--app-py",
        type=str,
        default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py"),
    )

    sub.add_parser("keepalive")
    sub.add_parser("keepalive_daemon")
    sub.add_parser("stop_all")
    sub.add_parser("drive_status")
    sub.add_parser("drive_save_token")
    sub.add_parser("drive_oauth_authorize")
    sub.add_parser("drive_quick_authorize")
    sub.add_parser("drive_clear")

    args = parser.parse_args(argv)
    if args.cmd == "auth_status":
        cmd_auth_status()
    elif args.cmd == "auth_url":
        cmd_auth_url()
    elif args.cmd == "auth_logout":
        cmd_auth_logout()
    elif args.cmd == "auth_code":
        cmd_auth_code(args.code)
    elif args.cmd == "wake":
        cmd_wake(
            args.gpu,
            args.app_py,
            max_attempts=args.max_attempts,
            shape_offset=args.shape_offset,
        )
    elif args.cmd == "hot_redeploy":
        cmd_hot_redeploy(args.app_py)
    elif args.cmd == "keepalive":
        cmd_keepalive()
    elif args.cmd == "keepalive_daemon":
        cmd_keepalive_daemon()
    elif args.cmd == "stop_all":
        cmd_stop_all()
    elif args.cmd == "drive_status":
        cmd_drive_status()
    elif args.cmd == "drive_save_token":
        cmd_drive_save_token()
    elif args.cmd == "drive_oauth_authorize":
        cmd_drive_oauth_authorize()
    elif args.cmd == "drive_quick_authorize":
        cmd_drive_quick_authorize()
    elif args.cmd == "drive_clear":
        cmd_drive_clear()


def run_cli(argv=None):
    """供独立 CLI 或打包后的 Windows exe (--bridge-cli) 子进程模式统一调用"""
    try:
        main(argv)
    finally:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)


if __name__ == "__main__":
    run_cli()
