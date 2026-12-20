"""
Windows-friendly helpers for detecting Claude Code CLI / Claude Desktop, writing or restoring
`~/.claude/settings.json` safely with backup, launching an isolated pre-configured terminal,
and running end-to-end connectivity probes against the OmniHub local gateway.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

from windows_app.models import get_app_config_dir, tr

WIN_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
WIN_NEW_CONSOLE = subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0


def normalize_anthropic_base_url(url: str) -> str:
    raw = (url or "").strip().rstrip("/")
    if raw.lower().endswith("/v1"):
        raw = raw[:-3].rstrip("/")
    return raw


def build_claude_env_vars(local_gateway_url: str, api_key: str, model_id: str) -> Dict[str, str]:
    """Build Anthropic/Claude Code env vars targeting OmniHub's gateway."""
    base = normalize_anthropic_base_url(local_gateway_url)
    eff_model = (model_id or "").strip() or "unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF"
    eff_key = (api_key or "").strip() or "sk-omnihub-local"
    return {
        "ANTHROPIC_BASE_URL": base,
        "ANTHROPIC_AUTH_TOKEN": eff_key,
        "CLAUDE_CODE_ATTRIBUTION_HEADER": "0",
        "ANTHROPIC_MODEL": eff_model,
        "ANTHROPIC_DEFAULT_SONNET_MODEL": eff_model,
        "ANTHROPIC_DEFAULT_OPUS_MODEL": eff_model,
        "ANTHROPIC_DEFAULT_HAIKU_MODEL": eff_model,
        "CLAUDE_CODE_SUBAGENT_MODEL": eff_model,
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "DISABLE_TELEMETRY": "1",
        "DISABLE_AUTOUPDATER": "1",
    }


def detect_claude_cli() -> Dict[str, Any]:
    """Detect locally installed `claude` CLI executable and its version without flashing consoles."""
    candidates: List[str] = []
    for name in ("claude.exe", "claude.cmd", "claude"):
        found = shutil.which(name)
        if found and found not in candidates:
            candidates.append(found)

    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA", "")
        localappdata = os.environ.get("LOCALAPPDATA", "")
        home = str(Path.home())
        nvm_symlink = os.environ.get("NVM_SYMLINK", "")
        extra_paths = [
            os.path.join(appdata, "npm", "claude.cmd"),
            os.path.join(localappdata, "Programs", "claude", "claude.exe"),
            os.path.join(home, ".local", "bin", "claude.exe"),
            os.path.join(home, ".claude", "bin", "claude.exe"),
            os.path.join(nvm_symlink, "claude.cmd") if nvm_symlink else "",
            r"C:\Program Files\nvm4w\nodejs\claude.cmd",
        ]
        for p in extra_paths:
            if p and os.path.isfile(p) and p not in candidates:
                candidates.append(p)

    # Prefer .exe or .cmd over .ps1 when both exist in the same directory
    resolved_path = ""
    for cand in candidates:
        low = cand.lower()
        if low.endswith(".ps1"):
            cmd_sibling = cand[:-4] + ".cmd"
            exe_sibling = cand[:-4] + ".exe"
            if os.path.isfile(exe_sibling):
                resolved_path = exe_sibling
                break
            if os.path.isfile(cmd_sibling):
                resolved_path = cmd_sibling
                break
        resolved_path = cand
        break

    if not resolved_path:
        return {"installed": False, "version": "", "path": ""}

    version = ""
    try:
        low = resolved_path.lower()
        if sys.platform == "win32" and low.endswith(".ps1"):
            cmd = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", resolved_path, "--version"]
        else:
            cmd = [resolved_path, "--version"]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            creationflags=WIN_NO_WINDOW,
        )
        out = (proc.stdout or proc.stderr or "").strip()
        if proc.returncode == 0 and out:
            version = out.splitlines()[0].strip()
    except Exception:
        version = ""

    return {"installed": True, "version": version or "installed", "path": resolved_path}


def resolve_claude_command() -> Tuple[bool, List[str], str]:
    """Resolve an invocation command list for headless `claude` CLI without extra console flash."""
    cli = detect_claude_cli()
    if not cli.get("installed"):
        return False, [], ""
    resolved = str(cli.get("path") or "")
    version = str(cli.get("version") or "installed")
    if not resolved:
        return False, [], ""

    low = resolved.lower()
    if sys.platform == "win32" and (low.endswith(".cmd") or low.endswith(".ps1")):
        base_dir = Path(resolved).resolve().parent
        for rel in (
            Path("node_modules/@anthropic-ai/claude-code/bin/claude.exe"),
            Path("../node_modules/@anthropic-ai/claude-code/bin/claude.exe"),
        ):
            cand_exe = (base_dir / rel).resolve()
            if cand_exe.is_file():
                return True, [str(cand_exe)], version
        if low.endswith(".ps1"):
            return True, ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", resolved], version
        return True, ["cmd.exe", "/c", resolved], version

    return True, [resolved], version


def _find_claude_msix_app_id() -> str:
    if sys.platform != "win32":
        return ""
    try:
        proc = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-Command",
                "(Get-StartApps | Where-Object { $_.Name -eq 'Claude' } | Select-Object -First 1 -ExpandProperty AppID)",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=6,
            creationflags=WIN_NO_WINDOW,
        )
        aid = (proc.stdout or "").strip()
        if aid and "!" in aid:
            return aid
    except Exception:
        pass
    localappdata = os.environ.get("LOCALAPPDATA", "")
    pkgs_dir = os.path.join(localappdata, "Packages")
    if os.path.isdir(pkgs_dir):
        try:
            for entry in os.listdir(pkgs_dir):
                if entry.startswith("Claude_"):
                    return f"{entry}!Claude"
        except Exception:
            pass
    return ""


def detect_claude_desktop() -> Dict[str, Any]:
    """Detect whether Anthropic Claude Desktop is installed on Windows or macOS."""
    if sys.platform == "win32":
        localappdata = os.environ.get("LOCALAPPDATA", "")
        appdata = os.environ.get("APPDATA", "")
        candidates = [
            os.path.join(localappdata, "AnthropicClaude", "claude.exe"),
            os.path.join(localappdata, "Programs", "Claude", "Claude.exe"),
            os.path.join(localappdata, "Programs", "AnthropicClaude", "Claude.exe"),
        ]
        for p in candidates:
            if p and os.path.isfile(p):
                return {"installed": True, "path": p, "app_id": ""}
        app_id = _find_claude_msix_app_id()
        if app_id:
            return {"installed": True, "path": "", "app_id": app_id}
        if appdata and os.path.isdir(os.path.join(appdata, "Claude")):
            return {"installed": True, "path": os.path.join(appdata, "Claude"), "app_id": ""}
        if localappdata and os.path.isdir(os.path.join(localappdata, "Claude-3p")):
            return {"installed": True, "path": os.path.join(localappdata, "Claude-3p"), "app_id": ""}
    elif sys.platform == "darwin":
        app_p = "/Applications/Claude.app"
        if os.path.isdir(app_p):
            return {"installed": True, "path": app_p, "app_id": ""}
    return {"installed": False, "path": "", "app_id": ""}


def open_claude_desktop_app() -> Tuple[bool, str]:
    info = detect_claude_desktop()
    path = str(info.get("path") or "")
    app_id = str(info.get("app_id") or "")
    if info.get("installed") and app_id and sys.platform == "win32":
        try:
            subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"])
            return True, tr("已启动官方 Claude Desktop。", "Launched Claude Desktop.")
        except Exception as exc:
            return False, tr(f"启动 Claude Desktop 失败: {exc}", f"Failed to launch Claude Desktop: {exc}")
    if not info.get("installed") or not path or not os.path.isfile(path):
        return False, tr(
            "未检测到官方 Claude Desktop 可执行文件，请先从 claude.ai/download 安装。",
            "Claude Desktop executable not found. Please install it from claude.ai/download first.",
        )
    try:
        subprocess.Popen([path])
        return True, tr("已启动官方 Claude Desktop。", "Launched Claude Desktop.")
    except Exception as exc:
        return False, tr(f"启动 Claude Desktop 失败: {exc}", f"Failed to launch Claude Desktop: {exc}")


def _claude_user_settings_paths() -> Tuple[Path, Path, Path]:
    claude_dir = Path.home() / ".claude"
    return (
        claude_dir / "settings.json",
        claude_dir / "settings.omnihub.bak.json",
        claude_dir / "settings.omnihub.meta.json",
    )


def has_claude_settings_backup() -> bool:
    _, bak_p, meta_p = _claude_user_settings_paths()
    return bak_p.exists() or meta_p.exists()


def apply_claude_user_settings(
    env_vars: Dict[str, str],
    settings_path: Optional[Path] = None,
) -> Tuple[bool, str, Path]:
    """
    Merge OmniHub env vars into `~/.claude/settings.json`, creating a one-time backup
    (`settings.omnihub.bak.json`) so users can restore cleanly with 1 click.
    """
    target = Path(settings_path) if settings_path else _claude_user_settings_paths()[0]
    bak_p = target.parent / "settings.omnihub.bak.json"
    meta_p = target.parent / "settings.omnihub.meta.json"
    target.parent.mkdir(parents=True, exist_ok=True)

    had_existing = target.exists()
    existing_raw = ""
    data: Dict[str, Any] = {}
    if had_existing:
        try:
            existing_raw = target.read_text(encoding="utf-8")
            parsed = json.loads(existing_raw) if existing_raw.strip() else {}
            if not isinstance(parsed, dict):
                return False, tr(
                    "~/.claude/settings.json 根节点不是 JSON 对象，已跳过覆盖以保护原文件。",
                    "~/.claude/settings.json root is not a JSON object; skipped to avoid corrupting it.",
                ), target
            data = parsed
        except Exception as exc:
            return False, tr(
                f"解析现有 settings.json 失败 ({exc})，已中止写入以保护原配置。",
                f"Failed to parse existing settings.json ({exc}); aborted to protect your config.",
            ), target

        if not bak_p.exists():
            bak_p.write_text(existing_raw, encoding="utf-8")

    env_obj = data.get("env")
    if not isinstance(env_obj, dict):
        env_obj = {}
    env_obj = dict(env_obj)
    env_obj.pop("ANTHROPIC_API_KEY", None)
    for k, v in env_vars.items():
        env_obj[k] = v
    data["env"] = env_obj

    target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    meta_p.write_text(
        json.dumps(
            {
                "had_existing": had_existing,
                "injected_keys": list(env_vars.keys()),
                "updated_at": int(time.time()),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return True, tr(
        f"已写入 Claude Code 全局配置：{target}",
        f"Saved Claude Code global settings: {target}",
    ), target


def restore_claude_user_settings(settings_path: Optional[Path] = None) -> Tuple[bool, str]:
    """Restore `~/.claude/settings.json` from OmniHub backup or strip injected env keys."""
    target = Path(settings_path) if settings_path else _claude_user_settings_paths()[0]
    bak_p = target.parent / "settings.omnihub.bak.json"
    meta_p = target.parent / "settings.omnihub.meta.json"

    if bak_p.exists():
        raw = bak_p.read_text(encoding="utf-8")
        target.write_text(raw, encoding="utf-8")
        try:
            bak_p.unlink()
        except Exception:
            pass
        try:
            if meta_p.exists():
                meta_p.unlink()
        except Exception:
            pass
        return True, tr(
            "已从备份完整恢复原 ~/.claude/settings.json 配置。",
            "Restored original ~/.claude/settings.json from backup.",
        )

    if meta_p.exists() and target.exists():
        try:
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
            injected_keys = set(meta.get("injected_keys") or [])
            had_existing = bool(meta.get("had_existing", True))
            if not had_existing:
                target.unlink()
            else:
                data = json.loads(target.read_text(encoding="utf-8"))
                if isinstance(data, dict) and isinstance(data.get("env"), dict):
                    for k in injected_keys:
                        data["env"].pop(k, None)
                    if not data["env"]:
                        data.pop("env", None)
                    target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        finally:
            try:
                meta_p.unlink()
            except Exception:
                pass
        return True, tr(
            "已移除 OmniHub 注入的环境变量配置。",
            "Removed OmniHub-injected environment variables from settings.json.",
        )

    return False, tr(
        "未找到 OmniHub 写入的配置备份记录。",
        "No OmniHub settings backup found.",
    )


def build_powershell_launch_script(
    project_dir: str,
    env_vars: Dict[str, str],
    cli_path: str = "",
) -> str:
    """Generate a UTF-8 PowerShell script that starts Claude Code in `project_dir` with isolated env."""
    def _ps_quote(val: str) -> str:
        return "'" + str(val).replace("'", "''") + "'"

    target_dir = (project_dir or "").strip() or str(Path.home())
    lines = [
        "$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()",
        "Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue",
    ]
    for k, v in env_vars.items():
        lines.append(f"$env:{k} = {_ps_quote(v)}")
    lines.extend([
        f"$targetDir = {_ps_quote(target_dir)}",
        "if (Test-Path -LiteralPath $targetDir) { Set-Location -LiteralPath $targetDir }",
        "Write-Host ''",
        "Write-Host '=== OmniHub -> Claude Code ===' -ForegroundColor Cyan",
        f"Write-Host ('Gateway : ' + $env:ANTHROPIC_BASE_URL) -ForegroundColor Green",
        f"Write-Host ('Model   : ' + $env:ANTHROPIC_MODEL) -ForegroundColor Green",
        "Write-Host ('WorkDir : ' + (Get-Location).Path) -ForegroundColor DarkGray",
        "Write-Host ''",
    ])
    if cli_path and os.path.isfile(cli_path):
        lines.append(f"& {_ps_quote(cli_path)}")
    else:
        lines.append("claude")
    return "\r\n".join(lines) + "\r\n"


def launch_claude_code_terminal(project_dir: str, env_vars: Dict[str, str]) -> Tuple[bool, str]:
    """Open an interactive terminal window in `project_dir` and launch `claude` with isolated env."""
    cli = detect_claude_cli()
    if not cli.get("installed"):
        return False, tr(
            "未检测到本机 claude CLI，请先安装：npm install -g @anthropic-ai/claude-code",
            "Claude Code CLI not found. Install it first: npm install -g @anthropic-ai/claude-code",
        )

    target_dir = (project_dir or "").strip() or str(Path.home())
    if not os.path.isdir(target_dir):
        target_dir = str(Path.home())

    if sys.platform == "win32":
        script_path = get_app_config_dir() / "launch_claude_omnihub.ps1"
        script_content = build_powershell_launch_script(target_dir, env_vars, str(cli.get("path") or ""))
        script_path.write_text(script_content, encoding="utf-8-sig")

        wt_exe = shutil.which("wt.exe")
        try:
            if wt_exe:
                subprocess.Popen(
                    [
                        wt_exe,
                        "-d",
                        target_dir,
                        "powershell.exe",
                        "-NoExit",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-File",
                        str(script_path),
                    ]
                )
            else:
                subprocess.Popen(
                    [
                        "powershell.exe",
                        "-NoExit",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-File",
                        str(script_path),
                    ],
                    cwd=target_dir,
                    creationflags=WIN_NEW_CONSOLE,
                )
            return True, tr(
                f"已在项目目录启动 Claude Code 终端 ({Path(target_dir).name})。",
                f"Launched Claude Code terminal in {Path(target_dir).name}.",
            )
        except Exception as exc:
            return False, tr(f"启动终端失败: {exc}", f"Failed to open terminal: {exc}")

    return False, tr(
        "当前一键终端启动器仅适配 Windows；macOS/Linux 请点击「复制启动命令」。",
        "1-click terminal launcher is Windows-only; use 'Copy Launch Command' on macOS/Linux.",
    )


def probe_local_gateway_e2e(
    local_gateway_url: str,
    model_id: str,
    test_inference: bool = True,
) -> Dict[str, Any]:
    """
    Run an end-to-end diagnostic probe against the local fixed-port gateway:
      1) Local loopback `/health`
      2) Cloud `/v1/messages/count_tokens` round-trip
      3) Optional tiny `/v1/messages` (`max_tokens=4`) verification
    """
    base = normalize_anthropic_base_url(local_gateway_url)
    t0 = time.time()
    try:
        hr = requests.get(f"{base}/health", timeout=4.0)
        if hr.status_code != 200:
            return {
                "ok": False,
                "latency_ms": int((time.time() - t0) * 1000),
                "stage": "local_gateway",
                "detail_zh": f"本地网关返回 HTTP {hr.status_code}，请确认本地网关已开启。",
                "detail_en": f"Local gateway returned HTTP {hr.status_code}. Ensure it is running.",
            }
        hdata = hr.json()
    except Exception as exc:
        return {
            "ok": False,
            "latency_ms": 0,
            "stage": "local_gateway",
            "detail_zh": f"本地固定网关 ({base}) 未启动或无法访问: {exc}",
            "detail_en": f"Local gateway ({base}) is unreachable: {exc}",
        }

    if not hdata.get("cloud_connected"):
        return {
            "ok": False,
            "latency_ms": int((time.time() - t0) * 1000),
            "stage": "cloud_runtime",
            "detail_zh": "本地网关已就绪，但尚未连接 Colab 云端实例。请先在左侧唤醒或连接实例。",
            "detail_en": "Local gateway is up, but Colab runtime is offline. Wake or connect a runtime first.",
        }

    if not hdata.get("llm_loaded"):
        return {
            "ok": False,
            "latency_ms": int((time.time() - t0) * 1000),
            "stage": "model_vram",
            "detail_zh": "Colab 实例已连接，但尚未将开源编程/大语言模型加载到 GPU。请在算力与模型页点击「下载模型 → 加载到 GPU」。",
            "detail_en": "Colab connected, but no LLM/coding model is loaded on GPU yet. Download Model & Load to GPU first.",
        }

    headers = {
        "Content-Type": "application/json",
        "x-api-key": "sk-omnihub-local",
        "anthropic-version": "2023-06-01",
    }
    eff_model = str(hdata.get("active_model") or model_id or "local-model")
    t1 = time.time()
    try:
        cr = requests.post(
            f"{base}/v1/messages/count_tokens",
            headers=headers,
            json={"model": eff_model, "messages": [{"role": "user", "content": "ping"}]},
            timeout=15.0,
        )
        if cr.status_code != 200:
            return {
                "ok": False,
                "latency_ms": int((time.time() - t1) * 1000),
                "stage": "count_tokens",
                "detail_zh": f"云端鉴权或路由异常 (HTTP {cr.status_code}): {cr.text[:160]}",
                "detail_en": f"Cloud auth/routing failed (HTTP {cr.status_code}): {cr.text[:160]}",
            }
        if test_inference:
            mr = requests.post(
                f"{base}/v1/messages",
                headers=headers,
                json={
                    "model": eff_model,
                    "max_tokens": 4,
                    "stream": False,
                    "messages": [{"role": "user", "content": "Reply with OK"}],
                },
                timeout=35.0,
            )
            if mr.status_code != 200:
                return {
                    "ok": False,
                    "latency_ms": int((time.time() - t1) * 1000),
                    "stage": "messages",
                    "detail_zh": f"/v1/messages 测试失败 (HTTP {mr.status_code}): {mr.text[:160]}",
                    "detail_en": f"/v1/messages probe failed (HTTP {mr.status_code}): {mr.text[:160]}",
                }
        lat_ms = int((time.time() - t1) * 1000)
        disp_m = str(hdata.get("active_model_name") or eff_model)
        return {
            "ok": True,
            "latency_ms": lat_ms,
            "stage": "ready",
            "detail_zh": f"全链路畅通 · 当前模型: {disp_m} · 延迟 {lat_ms} ms",
            "detail_en": f"Gateway Ready · Active Model: {disp_m} · Latency {lat_ms} ms",
        }
    except Exception as exc:
        return {
            "ok": False,
            "latency_ms": int((time.time() - t1) * 1000),
            "stage": "network",
            "detail_zh": f"请求云端隧道超时或中断: {exc}",
            "detail_en": f"Cloud tunnel request failed: {exc}",
        }
