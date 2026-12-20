"""
Core ViewModel (OmniHubViewModel) for the OmniHub Windows Client.
Handles settings persistence, asynchronous HTTP calls to Colab (/minimax_api/*),
headless colab_bridge.py subprocess orchestration (with CREATE_NO_WINDOW on Windows),
2.5s telemetry & keepalive watchdog loop, job polling, and local media management.
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import uuid
import webbrowser
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests
from PySide6.QtCore import QObject, QTimer, Signal

from windows_app.models import (
    IMAGE_RESOLUTIONS,
    MODEL_SPEC_MAP,
    OPEN_MODEL_CATALOG,
    PRESET_TEMPLATES,
    VIDEO_RESOLUTIONS,
    ChatTurnItem,
    ComfyOutputMediaItem,
    ComfyPresetPackItem,
    LoadedModelSummary,
    LocalMediaItem,
    ModelFileItem,
    ModelModality,
    OpenModelSpec,
    ResolutionOption,
    build_default_comfy_preset_packs,
    evaluate_colab_gpu_compatibility,
    format_duration,
    get_app_config_dir,
    get_lang,
    get_legacy_media_dirs,
    get_local_save_dir,
    is_en,
    localize_server_text,
    mask_email_display,
    mask_url_display,
    open_path_in_os,
    resolve_resource_path,
    set_lang,
    snap_video_frames,
    strip_emoji,
    tr,
)

WIN_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0




class ViewModelServicesMixin:
    # ─── Headless colab_bridge.py Execution ──────────────────────────────────

    def _resolve_python_for_bridge(self, install_if_missing: bool = False) -> List[str]:
        """
        Return base command prefix to execute colab_bridge CLI:
        - Portable Windows bundle: `[_internal/runtime/python.exe, "-X", "utf8", colab_bridge.py]`
        - PyInstaller Windows .exe: `[OmniHub.exe, "--bridge-cli"]`
        - Dev Python source: `[python, colab_bridge.py]` (with automatic managed venv fallback if needed).
        """
        bridge_py = resolve_resource_path("colab_bridge.py")

        # 1. Direct filesystem check for bundled embeddable runtime (works regardless of sys.frozen)
        exe_dir = Path(sys.executable).resolve().parent
        pkg_parent = Path(__file__).resolve().parent.parent
        env_internal = os.environ.get("OMNIHUB_INTERNAL_DIR", "").strip()
        embedded_candidates = [
            pkg_parent / "runtime" / "python.exe",
            exe_dir / "_internal" / "runtime" / "python.exe",
            exe_dir / "runtime" / "python.exe",
        ]
        if env_internal:
            embedded_candidates.insert(0, Path(env_internal) / "runtime" / "python.exe")

        for emb_py in embedded_candidates:
            if emb_py.exists() and bridge_py.exists():
                return [str(emb_py), "-X", "utf8", str(bridge_py)]

        # 2. PyInstaller frozen executable fallback
        if getattr(sys, "frozen", False):
            return [sys.executable, "--bridge-cli"]

        # 3. Dev Python source mode (never treat a non-Python GUI .exe as a Python interpreter)
        candidates: List[Path] = []
        cur_exe = Path(sys.executable)
        if cur_exe.stem.lower().startswith("python"):
            candidates.append(cur_exe)
        repo_root = Path(__file__).resolve().parent.parent
        if sys.platform == "win32":
            candidates.append(repo_root / ".venv" / "Scripts" / "python.exe")
            managed_dir = get_app_config_dir() / "venv"
            managed_py = managed_dir / "Scripts" / "python.exe"
        else:
            candidates.append(repo_root / ".venv" / "bin" / "python")
            managed_dir = get_app_config_dir() / "venv"
            managed_py = managed_dir / "bin" / "python"
        candidates.append(managed_py)

        for py in candidates:
            if py.exists():
                try:
                    chk = subprocess.run(
                        [str(py), "-c", "import colab_cli, google.auth, websocket"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=8,
                        creationflags=WIN_NO_WINDOW,
                    )
                    if chk.returncode == 0:
                        return [str(py), str(bridge_py)]
                except Exception:
                    pass

        if install_if_missing:
            self._dispatch_ui(
                lambda: self._set_status_and_log(
                    tr(
                        "首次使用正在初始化本地 Colab 连接组件 (约需 15~30 秒)...",
                        "First-run setup: initializing local Colab bridge components (~15-30s)...",
                    )
                )
            )
            if not managed_py.exists():
                subprocess.run(
                    [sys.executable, "-m", "venv", str(managed_dir)],
                    check=True,
                    creationflags=WIN_NO_WINDOW,
                )
            subprocess.run(
                [
                    str(managed_py),
                    "-m",
                    "pip",
                    "install",
                    "-q",
                    "google-colab-cli>=0.7.5",
                    "google-auth>=2.28.0",
                    "google-auth-oauthlib>=1.2.0",
                    "requests>=2.31.0",
                    "requests-oauthlib>=1.3.1",
                    "websocket-client>=1.7.0",
                ],
                check=True,
                creationflags=WIN_NO_WINDOW,
            )
            return [str(managed_py), str(bridge_py)]

        if not cur_exe.stem.lower().startswith("python"):
            return [sys.executable, "--bridge-cli"]
        return [sys.executable, str(bridge_py)]

    def _set_status_and_log(self, msg: str) -> None:
        self.status_message = strip_emoji(self.masked_url(msg))
        self.append_console_line(msg)
        self.state_changed.emit()

    def _bridge_env(self) -> Dict[str, str]:
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        return env

    def _run_bridge_json_with_stdin(
        self,
        subargs: List[str],
        stdin_payload: Optional[Dict[str, Any]] = None,
        install_if_missing: bool = False,
        timeout: int = 45,
    ) -> dict:
        cmd = self._resolve_python_for_bridge(install_if_missing=install_if_missing) + subargs
        stdin_text = json.dumps(stdin_payload, ensure_ascii=False) if stdin_payload is not None else None
        proc = subprocess.run(
            cmd,
            input=stdin_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=self._bridge_env(),
            timeout=timeout,
            creationflags=WIN_NO_WINDOW,
        )
        out = (proc.stdout or "").strip()
        for line in reversed(out.splitlines()):
            line = line.strip()
            if line.startswith("{") and line.endswith("}"):
                return json.loads(line)
        if proc.stderr:
            return {"ok": False, "error": proc.stderr.strip()[-300:]}
        return {"ok": False, "error": out or tr("空响应", "Empty response")}

    def _run_bridge_json(self, subargs: List[str], install_if_missing: bool = False, timeout: int = 45) -> dict:
        return self._run_bridge_json_with_stdin(
            subargs,
            stdin_payload=None,
            install_if_missing=install_if_missing,
            timeout=timeout,
        )

    # ─── Google OAuth & Headless Wake / Keepalive / Stop ─────────────────────

    def _apply_official_account_payload(self, data: Dict[str, Any], persist_budget: bool = True) -> None:
        if not isinstance(data, dict):
            return
        if data.get("paid_balance") is not None:
            bal = float(data["paid_balance"])
            self.official_cu_balance = bal
            self.total_budget_cu = bal
            if persist_budget:
                self._save_setting("totalBudgetCU", bal)
        if data.get("burn_rate_hourly") is not None:
            self.official_burn_rate = float(data["burn_rate_hourly"])
        if data.get("active_assignments") is not None:
            self.active_vm_count = int(data["active_assignments"])
        if isinstance(data.get("sessions"), list):
            cleaned: List[Dict[str, str]] = []
            for sess in data["sessions"]:
                if not isinstance(sess, dict):
                    continue
                cleaned.append({
                    "name": str(sess.get("name") or "colab-vm"),
                    "endpoint": str(sess.get("endpoint") or ""),
                    "accelerator": str(sess.get("accelerator") or ""),
                    "variant": str(sess.get("variant") or ""),
                    "shape": str(sess.get("shape") or ""),
                })
            self.active_sessions = cleaned
        elif data.get("active_assignments") is not None and self.active_vm_count == 0:
            self.active_sessions = []

    def refresh_official_colab_account_usage(self) -> None:
        if self._auth_busy or self.is_releasing_colab:
            return
        self._auth_busy = True
        req_epoch = self._runtime_epoch

        def worker() -> None:
            try:
                data = self._run_bridge_json(["auth_status"], install_if_missing=False, timeout=25)
            except Exception as exc:
                data = {"ok": False, "error": str(exc)}

            def apply_ui() -> None:
                self._auth_busy = False
                if self.is_releasing_colab or req_epoch != self._runtime_epoch:
                    return
                logged = bool(data.get("logged_in", False))
                self.cli_logged_in = logged
                if logged:
                    if data.get("email"):
                        self.account_email = str(data["email"])
                    self._apply_official_account_payload(data, persist_budget=True)
                    if self.active_vm_count == 0 and not self.is_connected:
                        self._clear_orphan_burn_guard()
                        if self.loaded_model_ids:
                            self.reset_stale_remote_runtime_state(
                                tr("云端实例已释放，本地状态已同步归零。", "Cloud runtime released; local state reset.")
                            )
                    elif (
                        self.active_vm_count > 0
                        and not self.is_connected
                        and not self.normalized_base_url
                        and not self.is_waking_colab
                        and not self.is_releasing_colab
                        and not self.polling_controller.active
                        and not self.orphan_guard_active
                        and time.time() > self._orphan_guard_suppressed_until
                    ):
                        gpu_lbl = ", ".join(
                            s.get("accelerator") or "GPU" for s in self.active_sessions if s.get("accelerator")
                        ) or "GPU"
                        self.arm_orphan_burn_guard(
                            gpu=gpu_lbl,
                            reason=tr("检测到云端存在未连接的活跃实例", "Detected active unconnected cloud runtime"),
                            timeout_sec=90,
                        )
                self.state_changed.emit()

            self._dispatch_ui(apply_ui)

        threading.Thread(target=worker, daemon=True).start()

    def start_google_oauth_login(self, switching_account: bool = False) -> None:
        self.status_message = tr("正在生成 Google OAuth 安全授权链接...", "Generating Google OAuth authorization URL...")
        self.state_changed.emit()

        def worker() -> None:
            try:
                data = self._run_bridge_json(["auth_url"], install_if_missing=True, timeout=120)
            except Exception as exc:
                data = {"ok": False, "error": str(exc)}

            def apply_ui() -> None:
                auth_url = str(data.get("auth_url") or "").strip()
                if auth_url:
                    self.show_oauth_code_input = True
                    tip = (
                        tr(
                            "请在弹出的浏览器中选择要切换的 Google 账号，并将授权码粘贴回下方输入框。",
                            "Select the Google account in your browser and paste the authorization code below.",
                        )
                        if switching_account
                        else tr(
                            "已在浏览器打开 Google 授权页，请登录并复制授权码粘贴至下方输入框。",
                            "Opened Google sign-in in browser. Authorize and paste the code below.",
                        )
                    )
                    self.status_message = tip
                    self.append_console_line(tip)
                    webbrowser.open(auth_url)
                else:
                    err = str(data.get("error") or tr("无法生成授权链接", "Failed to generate OAuth URL"))
                    self.status_message = tr(f"获取授权链接失败：{err}", f"Failed to get OAuth URL: {err}")
                    self.append_console_line(self.status_message)
                self.state_changed.emit()

            self._dispatch_ui(apply_ui)

        threading.Thread(target=worker, daemon=True).start()

    def submit_google_oauth_code(self, code: str) -> None:
        trimmed = (code or "").strip()
        if not trimmed:
            self.status_message = tr(
                "请先粘贴浏览器中显示的 Google 授权码。",
                "Please paste the Google authorization code from your browser first.",
            )
            self.state_changed.emit()
            return

        was_logged_in = self.cli_logged_in
        prev_email = self.account_email
        self.status_message = tr(
            "正在验证授权码并同步 Google Colab 算力账户...",
            "Verifying authorization code & syncing Google Colab account...",
        )
        self.state_changed.emit()

        def worker() -> None:
            try:
                data = self._run_bridge_json(["auth_code", trimmed], install_if_missing=True, timeout=45)
            except Exception as exc:
                data = {"ok": False, "error": str(exc)}

            def apply_ui() -> None:
                if data.get("logged_in"):
                    new_email = str(data.get("email") or "")
                    if was_logged_in and (new_email != prev_email or self.colab_server_url):
                        self.set_colab_server_url("")
                        self.reset_stale_remote_runtime_state(
                            tr(
                                "已切换 Google 账号，请点击「唤醒实例并部署」启动新实例。",
                                "Switched Google account. Click 'Wake & Deploy' to launch a new runtime.",
                            )
                        )
                    self.cli_logged_in = True
                    self.account_email = new_email
                    self.show_oauth_code_input = False
                    self._apply_official_account_payload(data, persist_budget=True)
                    self.status_message = tr(
                        f"Google 账号绑定成功 ({self.display_account_label})！现在可一键唤醒 {self.wake_gpu_choice} 实例。",
                        f"Google account bound ({self.display_account_label})! Ready to wake {self.wake_gpu_choice} runtime in 1 click.",
                    )
                    self.append_console_line(self.status_message)
                else:
                    err = str(data.get("error") or tr("授权码无效或已过期", "Invalid or expired authorization code"))
                    self.status_message = tr(f"绑定失败：{err}", f"Account binding failed: {err}")
                    self.append_console_line(self.status_message)
                self.state_changed.emit()

            self._dispatch_ui(apply_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_drive_config_payload(self, data: Dict[str, Any], clear_messages: bool = False) -> None:
        if not isinstance(data, dict):
            return
        if data.get("ok") is not False:
            self.drive_config_ready = bool(data.get("configured", False))
            self.drive_config_mode = str(data.get("mode") or ("custom_oauth" if self.drive_config_ready else "unconfigured"))
            self.drive_client_id_masked = str(data.get("client_id_masked") or "")
        if clear_messages:
            self.drive_auth_message = ""
            self.drive_auth_error = ""
        if data.get("ok") is False:
            self.drive_auth_error = str(data.get("error") or tr("Google Drive 配置失败", "Google Drive configuration failed"))
            self.drive_auth_message = ""
        elif data.get("message"):
            self.drive_auth_message = str(data["message"])
            self.drive_auth_error = ""

    def refresh_drive_config_status(self) -> None:
        def worker() -> None:
            try:
                data = self._run_bridge_json(["drive_status"], install_if_missing=False, timeout=20)
            except Exception as exc:
                data = {"ok": False, "error": str(exc)}

            def apply_ui() -> None:
                if data.get("ok"):
                    self._apply_drive_config_payload(data, clear_messages=False)
                self.state_changed.emit()

            self._dispatch_ui(apply_ui)

        threading.Thread(target=worker, daemon=True).start()

    def save_drive_rclone_token(self, raw_text: str, client_id: str = "", client_secret: str = "") -> None:
        if self.drive_auth_busy:
            return
        self.drive_auth_busy = True
        self.drive_auth_error = ""
        self.drive_auth_message = tr("正在校验并保存 Google Drive 云盘配置...", "Validating & saving Google Drive config...")
        self.state_changed.emit()

        def worker() -> None:
            try:
                data = self._run_bridge_json_with_stdin(
                    ["drive_save_token"],
                    stdin_payload={
                        "raw": raw_text,
                        "client_id": client_id,
                        "client_secret": client_secret,
                    },
                    install_if_missing=False,
                    timeout=30,
                )
            except Exception as exc:
                data = {"ok": False, "error": str(exc)}

            def apply_ui() -> None:
                self.drive_auth_busy = False
                self._apply_drive_config_payload(data)
                if data.get("ok"):
                    if self.is_connected and not self.drive_persisted:
                        self.drive_auth_message = tr(
                            "云盘配置已保存！请点击下方「热更新到当前实例立即挂载」使当前机器生效，或下次唤醒自动挂载。",
                            "Drive config saved! Click Hot Redeploy below to mount on the active VM, or it will mount automatically next wake.",
                        )
                    self.append_console_line(self.drive_auth_message)
                elif self.drive_auth_error:
                    self.append_console_line(self.drive_auth_error)
                self.state_changed.emit()

            self._dispatch_ui(apply_ui)

        threading.Thread(target=worker, daemon=True).start()

    def start_drive_oauth_authorize(self, client_id: str = "", client_secret: str = "", oauth_json: str = "") -> None:
        if self.drive_auth_busy:
            return
        self.drive_auth_busy = True
        self.drive_auth_error = ""
        self.drive_auth_message = tr(
            "已在浏览器打开 Google Drive 授权页，请在 3 分钟内完成授权...",
            "Opened Google Drive OAuth page in browser. Please complete authorization within 3 minutes...",
        )
        self.state_changed.emit()

        def worker() -> None:
            try:
                data = self._run_bridge_json_with_stdin(
                    ["drive_oauth_authorize"],
                    stdin_payload={
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "oauth_json": oauth_json,
                    },
                    install_if_missing=True,
                    timeout=200,
                )
            except Exception as exc:
                data = {"ok": False, "error": str(exc)}

            def apply_ui() -> None:
                self.drive_auth_busy = False
                self._apply_drive_config_payload(data)
                if data.get("ok"):
                    if self.is_connected and not self.is_waking_colab:
                        self.drive_auth_message = tr(
                            "自有 Google Cloud OAuth 授权成功！正在自动热更新并重新挂载 20TB 云盘（不释放 GPU）...",
                            "Custom Google Cloud OAuth authorized! Auto hot-redeploying to remount 20TB Drive...",
                        )
                        self.append_console_line(self.drive_auth_message)
                        self.state_changed.emit()
                        self.hot_redeploy_colab()
                        return
                    self.append_console_line(self.drive_auth_message)
                elif self.drive_auth_error:
                    self.append_console_line(self.drive_auth_error)
                self.state_changed.emit()

            self._dispatch_ui(apply_ui)

        threading.Thread(target=worker, daemon=True).start()

    def start_drive_quick_authorize(self) -> None:
        if self.drive_auth_busy:
            return
        self.drive_auth_busy = True
        self.drive_auth_error = ""
        self.drive_auth_message = tr(
            "正在准备云盘授权组件并打开浏览器进行 Google Drive 授权，请在浏览器中点击允许...",
            "Preparing Drive helper and opening browser for Google Drive authorization...",
        )
        self.state_changed.emit()

        def worker() -> None:
            try:
                data = self._run_bridge_json(["drive_quick_authorize"], install_if_missing=False, timeout=220)
            except Exception as exc:
                data = {"ok": False, "error": str(exc)}

            def apply_ui() -> None:
                self.drive_auth_busy = False
                self._apply_drive_config_payload(data)
                if data.get("ok"):
                    if self.is_connected and not self.drive_persisted and not self.is_waking_colab:
                        self.drive_auth_message = tr(
                            "Google Drive 授权成功！正在自动热更新挂载到当前云端实例（不释放 GPU）...",
                            "Google Drive authorized! Auto hot-redeploying to mount on the active VM...",
                        )
                        self.append_console_line(self.drive_auth_message)
                        self.state_changed.emit()
                        self.hot_redeploy_colab()
                        return
                    self.append_console_line(self.drive_auth_message)
                elif self.drive_auth_error:
                    self.append_console_line(self.drive_auth_error)
                self.state_changed.emit()

            self._dispatch_ui(apply_ui)

        threading.Thread(target=worker, daemon=True).start()

    def clear_drive_config(self) -> None:
        if self.drive_auth_busy:
            return
        self.drive_auth_busy = True
        self.state_changed.emit()

        def worker() -> None:
            try:
                data = self._run_bridge_json(["drive_clear"], install_if_missing=False, timeout=20)
            except Exception as exc:
                data = {"ok": False, "error": str(exc)}

            def apply_ui() -> None:
                self.drive_auth_busy = False
                self._apply_drive_config_payload(data)
                self.state_changed.emit()

            self._dispatch_ui(apply_ui)

        threading.Thread(target=worker, daemon=True).start()

    def logout_google_account(self, clear_local_data: bool = False) -> None:
        def worker() -> None:
            try:
                self._run_bridge_json(["auth_logout"], install_if_missing=False, timeout=20)
            except Exception:
                pass

            if clear_local_data:
                wipe_cb = getattr(self, "_webview_wipe_callback", None)
                if wipe_cb is not None:
                    try:
                        wipe_cb()
                    except Exception:
                        pass

            def apply_ui() -> None:
                self.cli_logged_in = False
                self.account_email = ""
                self.official_cu_balance = None
                self.official_burn_rate = None
                self.active_vm_count = 0
                self.active_sessions = []
                self.show_oauth_code_input = False
                self.set_colab_server_url("")
                if clear_local_data:
                    self.ai_studio_api_key = ""
                    self.ai_studio_test_ok = None
                    self.ai_studio_test_message = ""
                    self.hf_token = ""
                    self._save_setting("aiStudioApiKey", "")
                    self._save_setting("hfToken", "")
                    if self.gmail_config.app_password:
                        self.gmail_config.app_password = ""
                        self.gmail_config.enabled = False
                        self._save_setting("gmailConfig", self.gmail_config.to_dict())
                    self.clear_drive_config()
                    self.reset_stale_remote_runtime_state(
                        tr("已彻底退出 Google 账号并清空本机网页登录态与密钥。", "Signed out and cleared local web sessions & keys.")
                    )
                else:
                    self.reset_stale_remote_runtime_state(tr("已退出当前 Google 账号。", "Signed out of Google account."))
                self.state_changed.emit()

            self._dispatch_ui(apply_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _run_deploy_bridge_stream(
        self,
        subargs: List[str],
        start_status: str,
        start_log: str,
        password: str,
    ) -> None:
        self.is_waking_colab = True
        self.status_message = start_status
        self.append_console_line(start_log)
        self.state_changed.emit()

        def worker() -> None:
            try:
                cmd = self._resolve_python_for_bridge(install_if_missing=True) + subargs
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    env={**self._bridge_env(), "OMNIHUB_ADMIN_PASSWORD": password},
                    creationflags=WIN_NO_WINDOW,
                )
                assert proc.stdout is not None
                for raw_line in proc.stdout:
                    line = raw_line.strip()
                    if not line:
                        continue
                    if line.startswith("WAKE_URL:"):
                        url = line[len("WAKE_URL:") :].strip()

                        def on_url(u: str = url) -> None:
                            self.set_colab_server_url(u)
                            self.set_admin_password(password)
                            self.append_console_line(
                                tr(
                                    f"成功获取云端隧道地址: {self.masked_url(u)}",
                                    f"Tunnel URL acquired: {self.masked_url(u)}",
                                )
                            )
                            self.status_message = tr(
                                "云端服务端已就绪，正在同步模型状态...",
                                "Cloud runtime is online! Syncing model status...",
                            )
                            self.state_changed.emit()
                            self.check_colab_status(silent=False)

                        self._dispatch_ui(on_url)
                    elif line.startswith("WAKE_ERROR:"):
                        err_txt = strip_emoji(line[len("WAKE_ERROR:") :].strip())

                        def on_err(e: str = err_txt) -> None:
                            loc_e = localize_server_text(e)
                            msg_e = tr(f"部署失败: {loc_e}", f"Deploy failed: {loc_e}")
                            self.append_console_line(msg_e)
                            self.status_message = msg_e
                            self.state_changed.emit()

                        self._dispatch_ui(on_err)
                    else:
                        clean = strip_emoji(line.replace("WAKE_LOG:", "").strip())
                        if clean:

                            def on_log(c: str = clean) -> None:
                                loc_c = localize_server_text(c)
                                self.append_console_line(loc_c)
                                self.status_message = loc_c
                                self.state_changed.emit()

                            self._dispatch_ui(on_log)
                proc.wait(timeout=30)
            except Exception as exc:
                err_msg = str(exc)
                self._dispatch_ui(
                    lambda: self._set_status_and_log(tr(f"部署进程异常: {err_msg}", f"Deploy process error: {err_msg}"))
                )

            def finish_ui() -> None:
                self.is_waking_colab = False
                self.state_changed.emit()
                self.refresh_official_colab_account_usage()
                if self.normalized_base_url:
                    self.check_colab_status(silent=False)

            self._dispatch_ui(finish_ui)

        threading.Thread(target=worker, daemon=True).start()

    def hot_redeploy_colab(self) -> None:
        """原地热更新当前在线实例的 app.py 与 runtime_auth.py（绝不释放或重申实例）。"""
        if self.is_waking_colab or self.is_releasing_colab:
            return
        if not self.cli_logged_in:
            self.status_message = tr(
                "请先绑定 Google 账号。",
                "Please sign in with your Google account first.",
            )
            self.state_changed.emit()
            return

        app_py = resolve_resource_path("app.py")
        if not app_py.exists():
            self.status_message = tr(f"未找到服务端脚本 app.py ({app_py})", f"Server script app.py not found ({app_py})")
            self.state_changed.emit()
            return

        password = secrets.token_urlsafe(32)
        self._clear_orphan_burn_guard()
        self._run_deploy_bridge_stream(
            subargs=["hot_redeploy", "--app-py", str(app_py)],
            start_status=tr(
                "正在安全原地热更新当前云端实例（绝不释放当前 GPU 实例）...",
                "Safely hot-updating active cloud runtime (never releases VM)...",
            ),
            start_log=tr(
                "─── 开始安全原地热更新云端服务端（保活当前实例） ───",
                "─── Starting Safe In-Place Cloud Hot-Update ───",
            ),
            password=password,
        )

    def wake_colab_headless(self) -> None:
        if self.is_waking_colab or self.is_releasing_colab:
            return
        if not self.cli_logged_in:
            self.status_message = tr(
                "请先点击「绑定」授权登录 Google 账号。",
                "Please click 'Bind' to sign in with your Google account first.",
            )
            self.state_changed.emit()
            return

        app_py = resolve_resource_path("app.py")
        if not app_py.exists():
            self.status_message = tr(f"未找到服务端脚本 app.py ({app_py})", f"Server script app.py not found ({app_py})")
            self.state_changed.emit()
            return

        password = secrets.token_urlsafe(32)
        gpu = self.wake_gpu_choice
        self._clear_orphan_burn_guard()
        self._run_deploy_bridge_stream(
            subargs=["wake", "--gpu", gpu, "--app-py", str(app_py)],
            start_status=tr(
                f"正在唤醒 Google Colab {gpu} 实例并自动部署多模型服务端...",
                f"Waking Google Colab {gpu} runtime & deploying multi-model server...",
            ),
            start_log=tr(
                f"─── 开始无网页唤醒 Colab {gpu} 实例 ───",
                f"─── Starting Headless Wake for Colab {gpu} Runtime ───",
            ),
            password=password,
        )

    def is_keepalive_daemon_running(self) -> bool:
        with self._keepalive_daemon_lock:
            proc = self._keepalive_daemon_proc
            return proc is not None and proc.poll() is None

    def _handle_keepalive_daemon_payload(self, payload: Dict[str, Any]) -> None:
        if not isinstance(payload, dict):
            return
        if payload.get("logged_in") is not None:
            self.cli_logged_in = bool(payload["logged_in"])
        if payload.get("ws_connected") is not None:
            self.keepalive_proxy_ws_connected = bool(payload["ws_connected"])
        self._apply_official_account_payload(payload, persist_budget=False)
        self.state_changed.emit()

    def stop_keepalive_daemon(self) -> None:
        with self._keepalive_daemon_lock:
            proc = self._keepalive_daemon_proc
            self._keepalive_daemon_proc = None
            self._keepalive_daemon_starting = False
        self.keepalive_proxy_ws_connected = False
        if proc is None:
            return
        try:
            if proc.stdin is not None:
                proc.stdin.close()
        except Exception:
            pass

        def _reap() -> None:
            try:
                proc.wait(timeout=1.5)
                return
            except Exception:
                pass
            try:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=1.5)
            except Exception:
                try:
                    if proc.poll() is None:
                        proc.kill()
                except Exception:
                    pass

        threading.Thread(target=_reap, daemon=True).start()

    def ensure_keepalive_daemon_running(self) -> None:
        if not self.cli_logged_in or not self.is_connected or self.is_waking_colab or self.is_releasing_colab:
            return
        with self._keepalive_daemon_lock:
            if self._keepalive_daemon_proc is not None and self._keepalive_daemon_proc.poll() is None:
                return
            if self._keepalive_daemon_starting:
                return
            self._keepalive_daemon_starting = True

        def worker() -> None:
            proc: Optional[subprocess.Popen[str]] = None
            try:
                if not self.cli_logged_in or not self.is_connected or self.is_waking_colab or self.is_releasing_colab:
                    return
                cmd = self._resolve_python_for_bridge(install_if_missing=False) + ["keepalive_daemon"]
                proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    env=self._bridge_env(),
                    creationflags=WIN_NO_WINDOW,
                )
                with self._keepalive_daemon_lock:
                    if (
                        not self.cli_logged_in
                        or not self.is_connected
                        or self.is_waking_colab
                        or self.is_releasing_colab
                        or self._keepalive_daemon_proc is not None
                    ):
                        abort_spawn = True
                    else:
                        self._keepalive_daemon_proc = proc
                        self._keepalive_daemon_starting = False
                        abort_spawn = False
                if abort_spawn:
                    try:
                        if proc.stdin is not None:
                            proc.stdin.close()
                    except Exception:
                        pass
                    try:
                        proc.terminate()
                    except Exception:
                        pass
                    return

                if proc.stdout is not None:
                    for raw_line in proc.stdout:
                        line = raw_line.strip()
                        if not line.startswith("KEEPALIVE_JSON:"):
                            continue
                        raw_json = line[len("KEEPALIVE_JSON:"):].strip()
                        try:
                            parsed = json.loads(raw_json)
                        except Exception:
                            continue
                        if isinstance(parsed, dict):
                            self._dispatch_ui(lambda p=parsed: self._handle_keepalive_daemon_payload(p))
            except Exception:
                pass
            finally:
                with self._keepalive_daemon_lock:
                    self._keepalive_daemon_starting = False
                    if proc is not None and self._keepalive_daemon_proc is proc:
                        self._keepalive_daemon_proc = None
                if proc is not None:
                    try:
                        if proc.stdin is not None:
                            proc.stdin.close()
                    except Exception:
                        pass
                    try:
                        if proc.stdout is not None:
                            proc.stdout.close()
                    except Exception:
                        pass
                    try:
                        if proc.poll() is None:
                            proc.terminate()
                    except Exception:
                        pass

                def _reset_ws_flag() -> None:
                    if not self.is_keepalive_daemon_running():
                        self.keepalive_proxy_ws_connected = False
                        self.state_changed.emit()

                self._dispatch_ui(_reset_ws_flag)

        threading.Thread(target=worker, daemon=True).start()

    def keepalive_colab_runtime(self) -> None:
        if self.cli_logged_in and self.is_connected and not self.is_waking_colab and not self.is_releasing_colab:
            self.ensure_keepalive_daemon_running()
            if self.is_keepalive_daemon_running():
                return

        def worker() -> None:
            try:
                data = self._run_bridge_json(["keepalive"], install_if_missing=False, timeout=35)
            except Exception:
                return

            def apply_ui() -> None:
                self._apply_official_account_payload(data, persist_budget=False)
                self.state_changed.emit()

            self._dispatch_ui(apply_ui)

        threading.Thread(target=worker, daemon=True).start()

    def disconnect_remote_colab(self) -> None:
        with self._state_lock:
            if self.is_releasing_colab:
                return
            self._runtime_epoch += 1
            self.is_releasing_colab = True
            self._active_generation_token = str(uuid.uuid4())
            self.is_generating = False
            base = self.normalized_base_url
        self.stop_keepalive_daemon()
        self._clear_orphan_burn_guard()
        self.status_message = tr(
            "正在同步云盘数据并彻底销毁所有运行中的 Colab GPU 实例...",
            "Syncing Google Drive & terminating all active Colab GPU runtimes...",
        )
        self.append_console_line(
            tr(
                "─── 正在断开并释放全部云端 GPU 实例 ───",
                "─── Disconnecting & Releasing All Cloud GPU Runtimes ───",
            )
        )
        self.state_changed.emit()

        def worker() -> None:
            if base:
                try:
                    self._admin_request("POST", f"{base}/minimax_api/disconnect", json={}, timeout=8)
                except Exception:
                    pass
            try:
                data = self._run_bridge_json(["stop_all"], install_if_missing=False, timeout=60)
            except Exception as exc:
                data = {"ok": False, "error": str(exc)}

            def apply_ui() -> None:
                self.set_colab_server_url("")
                raw_msg = str(data.get("message") or data.get("error") or tr("已释放全部云端实例。", "All cloud runtimes released."))
                msg = localize_server_text(strip_emoji(raw_msg))
                self.reset_stale_remote_runtime_state(msg)
                self._apply_official_account_payload(data, persist_budget=True)
                if "active_assignments" not in data:
                    self.active_vm_count = 0
                if "sessions" not in data and self.active_vm_count == 0:
                    self.active_sessions = []
                if "burn_rate_hourly" not in data:
                    self.official_burn_rate = 0.0
                self.append_console_line(msg)
                self.is_releasing_colab = False
                self.state_changed.emit()

            self._dispatch_ui(apply_ui)

        threading.Thread(target=worker, daemon=True).start()


    # ─── Model Selection, Weight Download, Load & Unload ─────────────────────

    def _load_persisted_custom_models(self) -> None:
        raw_list = self._settings.get("customModels")
        if not isinstance(raw_list, list):
            return
        loaded: List[OpenModelSpec] = []
        for item in raw_list:
            if isinstance(item, dict) and item.get("id") and item.get("repo_id"):
                spec = OpenModelSpec.from_custom_dict(item)
                loaded.append(spec)
                MODEL_SPEC_MAP[spec.id] = spec
        self.custom_models = loaded

    def _save_persisted_custom_models(self) -> None:
        serialized = [
            {
                "id": s.id,
                "name": s.name_zh,
                "repo_id": s.repo_id,
                "include_pattern": s.include_pattern,
                "modality": s.modality.value,
                "category": s.summary_zh,
                "approx_size_gb": s.approx_size_gb,
                "is_custom": True,
            }
            for s in self.custom_models
        ]
        self._save_setting("customModels", serialized)

    def _merge_remote_custom_models(self, remote_list: list) -> None:
        by_id: Dict[str, OpenModelSpec] = {s.id: s for s in self.custom_models}
        remote_ids: List[str] = []
        for item in remote_list:
            if isinstance(item, dict) and item.get("id") and item.get("repo_id"):
                spec = OpenModelSpec.from_custom_dict(item)
                by_id[spec.id] = spec
                MODEL_SPEC_MAP[spec.id] = spec
                remote_ids.append(spec.id)
        ordered = remote_ids + [s.id for s in self.custom_models if s.id not in remote_ids]
        self.custom_models = [by_id[mid] for mid in ordered if mid in by_id]
        self._save_persisted_custom_models()

    _UNSUPPORTED_HF_PIPELINE_TAGS = {
        "image-to-3d", "text-to-3d", "image-segmentation", "object-detection",
        "depth-estimation", "mask-generation", "keypoint-detection", "robotics",
        "reinforcement-learning", "tabular-classification", "tabular-regression",
        "time-series-forecasting", "audio-classification", "automatic-speech-recognition",
        "audio-to-audio", "feature-extraction", "sentence-similarity",
        "token-classification", "text-classification", "zero-shot-image-classification",
        "zero-shot-classification", "fill-mask", "question-answering",
        "table-question-answering", "video-classification",
    }

    _SUPPORTED_TRENDING_PIPELINE_TAGS = {
        "text-generation", "image-text-to-text", "visual-question-answering",
        "any-to-any", "text-to-image", "image-to-image", "text-to-video", "image-to-video",
        "text-to-speech", "text-to-audio",
    }

    _OFFICIAL_HF_ORGS = {
        "qwen", "deepseek-ai", "meta-llama", "google", "mistralai", "microsoft",
        "nvidia", "black-forest-labs", "zai-org", "thudm", "tencent", "hunyuanvideo",
        "bytedance", "minimaxai", "stepfun-ai", "moonshotai", "allenai", "baai",
        "internlm", "01-ai", "lightricks", "stabilityai", "comfy-org", "openbmb",
        "inclusionai", "sensenova", "krea", "alibaba", "facebook",
    }

    _TRUSTED_QUANT_ORGS = {
        "unsloth", "bartowski", "maziyarpanahi", "lmstudio-community",
        "mlx-community", "ggml-org", "quantfactory", "mradermacher",
    }

    @staticmethod
    def _extract_params_from_repo_id(repo_id: str) -> int:
        import re as _re

        rid = (repo_id or "").strip()
        if not rid:
            return 0
        # 优先匹配主模型参数量（排除 A3B / A22B 等 MoE 激活参数前缀）
        candidates: List[Tuple[bool, int]] = []
        for m in _re.finditer(r"(?:^|[-_/.])([aA]?)(\d+(?:\.\d+)?)\s*([bBmMtT])(?=$|[-_/.])", rid):
            prefix_a = (m.group(1) or "").lower() == "a"
            val = float(m.group(2))
            unit = m.group(3).upper()
            if unit == "T":
                cnt = int(val * 1e12)
            elif unit == "B":
                cnt = int(val * 1e9)
            else:
                cnt = int(val * 1e6)
            if cnt > 0:
                candidates.append((prefix_a, cnt))
        if not candidates:
            return 0
        non_active = [c for is_act, c in candidates if not is_act]
        if non_active:
            return max(non_active)
        return max(c for _, c in candidates)

    @staticmethod
    def _is_unsupported_runtime_repo(repo_id: str, tags: List[str], search_query: str = "") -> bool:
        rid_low = (repo_id or "").strip().lower()
        owner_low = rid_low.split("/", 1)[0] if "/" in rid_low else ""
        tags_set = {str(t).lower() for t in (tags or []) if isinstance(t, str)}
        sq_low = (search_query or "").strip().lower()
        # Apple MLX / ONNX / OpenVINO / CoreML 等非 Colab CUDA 推理格式默认过滤，除非用户在搜索框显式检索该格式
        checks = (
            ("mlx", owner_low == "mlx-community" or "-mlx" in rid_low or "_mlx" in rid_low or "mlx" in tags_set),
            ("onnx", "-onnx" in rid_low or "_onnx" in rid_low or "onnx" in tags_set),
            ("openvino", "-openvino" in rid_low or "openvino" in tags_set),
            ("coreml", "-coreml" in rid_low or "coreml" in tags_set),
            ("tfjs", "-tfjs" in rid_low or "tfjs" in tags_set),
            ("rknn", "-rknn" in rid_low or "-rkllm" in rid_low),
        )
        for kw, hit in checks:
            if hit and kw not in sq_low:
                return True
        return False

    @staticmethod
    def _dedup_model_key(repo_id: str, is_gguf: bool, is_lora: bool) -> str:
        import re as _re

        rid = (repo_id or "").strip().lower()
        name = rid.split("/", 1)[-1] if "/" in rid else rid
        name = _re.sub(r"-(old|legacy|deprecated|archive|backup|test)$", "", name)
        if is_lora:
            return f"{name}::lora"
        if is_gguf:
            base = _re.sub(r"[-_](ud[-_])?gguf$", "", name)
            return f"{base}::gguf"
        return f"{name}::weights"

    @staticmethod
    def _classify_hf_variant(repo_id: str, tags: List[str], is_gguf: bool) -> Dict[str, Any]:
        import re as _re

        rid = (repo_id or "").strip()
        rid_low = rid.lower()
        owner_low = rid_low.split("/", 1)[0] if "/" in rid_low else ""
        name_low = rid_low.split("/", 1)[-1] if "/" in rid_low else rid_low
        tags_set = {str(t).lower() for t in (tags or []) if isinstance(t, str)}

        is_deprecated = bool(_re.search(r"-(old|legacy|deprecated|archive|backup)$", name_low))
        is_lora = (
            "lora" in rid_low
            or "lora" in tags_set
            or "lycoris" in rid_low
            or "adapter" in rid_low
        )
        is_uncensored = any(
            k in rid_low or k in tags_set
            for k in ("uncensored", "abliterated", "obliterated", "heretic")
        )
        is_fp8 = ("fp8" in rid_low) or ("fp8" in tags_set)
        is_quant_other = any(
            k in rid_low or k in tags_set
            for k in ("awq", "gptq", "4bit", "int4", "bnb", "exl2")
        )

        if is_lora:
            return {
                "variant_kind": "lora",
                "variant_label_zh": "LoRA 配件",
                "variant_label_en": "LoRA Adapter",
                "is_mainstream": False,
                "is_lora": True,
                "sort_tier": 5,
            }
        if is_deprecated:
            return {
                "variant_kind": "community",
                "variant_label_zh": "旧版归档",
                "variant_label_en": "Legacy",
                "is_mainstream": False,
                "is_lora": False,
                "sort_tier": 5,
            }
        if is_uncensored:
            return {
                "variant_kind": "uncensored",
                "variant_label_zh": "去限制微调",
                "variant_label_en": "Uncensored",
                "is_mainstream": False,
                "is_lora": False,
                "sort_tier": 3,
            }
        if owner_low in ViewModelServicesMixin._OFFICIAL_HF_ORGS:
            if is_gguf:
                return {
                    "variant_kind": "official_quant",
                    "variant_label_zh": "官方 GGUF",
                    "variant_label_en": "Official GGUF",
                    "is_mainstream": True,
                    "is_lora": False,
                    "sort_tier": 1,
                }
            if is_fp8 or is_quant_other:
                return {
                    "variant_kind": "official_quant",
                    "variant_label_zh": "官方量化",
                    "variant_label_en": "Official Quant",
                    "is_mainstream": True,
                    "is_lora": False,
                    "sort_tier": 1,
                }
            return {
                "variant_kind": "official",
                "variant_label_zh": "官方原版",
                "variant_label_en": "Official",
                "is_mainstream": True,
                "is_lora": False,
                "sort_tier": 0,
            }
        if owner_low in ViewModelServicesMixin._TRUSTED_QUANT_ORGS and (is_gguf or is_fp8 or is_quant_other):
            return {
                "variant_kind": "trusted_quant",
                "variant_label_zh": "推荐量化",
                "variant_label_en": "Trusted Quant",
                "is_mainstream": True,
                "is_lora": False,
                "sort_tier": 2,
            }
        return {
            "variant_kind": "community",
            "variant_label_zh": "社区衍生",
            "variant_label_en": "Community",
            "is_mainstream": False,
            "is_lora": False,
            "sort_tier": 4,
        }

    @staticmethod
    def _build_hf_gpu_fit(
        est_vram_gb: float,
        modality: str,
        repo_id: str,
        is_gguf: bool,
        is_lora: bool = False,
    ) -> Dict[str, Any]:
        en = is_en()
        if is_lora:
            return {
                "min_vram_gb": 0.0,
                "recommended_gpus": [],
                "gpu_advice": "LoRA weights require a matching base model" if en else "LoRA 配件需搭配对应底模使用",
                "gpu_matrix": [],
            }
        overhead = 2.2 if is_gguf else 3.0
        approx_size_gb = max(0.0, round(est_vram_gb - overhead, 1)) if est_vram_gb > 0 else 0.0
        fit = evaluate_colab_gpu_compatibility(
            approx_size_gb,
            modality or "llm_vlm",
            repo_id=repo_id,
            is_gguf=is_gguf,
        )
        return {
            "min_vram_gb": fit["min_vram_gb"],
            "recommended_gpus": fit["recommended_gpus"],
            "gpu_advice": fit["gpu_advice_en"] if en else fit["gpu_advice_zh"],
            "gpu_matrix": fit["gpu_matrix"],
        }

    @staticmethod
    def _aggregate_gguf_quant_options(weight_files: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        import os as _os
        import re as _re

        quant_re = _re.compile(
            r"(?:^|[-_.])((?:UD-)?(?:IQ[1-4]_[A-Z0-9]+|Q[1-8]_(?:K_[A-Z]+|K|0|1)|BF16|F16|FP16))(?:[-_. ]|$)",
            _re.IGNORECASE,
        )
        shard_re = _re.compile(r"-\d{5}-of-\d{5}$", _re.IGNORECASE)

        groups: Dict[str, Dict[str, Any]] = {}
        for wf in weight_files or []:
            fname = str(wf.get("filename") or "").strip()
            flow = fname.lower()
            if not flow.endswith(".gguf"):
                continue
            if "mmproj" in flow or "imatrix" in flow or "/mtp" in flow or "-mtp" in flow:
                continue
            base = _os.path.basename(fname)
            stem = base[:-5] if base.lower().endswith(".gguf") else base
            stem_no_shard = shard_re.sub("", stem)
            qm = quant_re.search(stem_no_shard)
            quant_tag = qm.group(1).upper() if qm else stem_no_shard
            group_key = f"{quant_tag}::{stem_no_shard.lower()}"
            sz = float(wf.get("size_gb") or 0.0)
            if group_key not in groups:
                groups[group_key] = {
                    "quant": quant_tag,
                    "stem": stem_no_shard,
                    "file_pattern": f"*{stem_no_shard}*.gguf",
                    "size_gb": 0.0,
                    "shard_count": 0,
                }
            groups[group_key]["size_gb"] = round(groups[group_key]["size_gb"] + sz, 2)
            groups[group_key]["shard_count"] += 1

        rank_order = [
            "UD-Q4_K_XL", "Q4_K_M", "Q4_K_S", "IQ4_XS", "IQ4_NL",
            "Q5_K_M", "Q5_K_S", "Q6_K", "Q8_0", "Q3_K_M", "Q3_K_L",
            "UD-Q2_K_XL", "Q2_K", "Q2_K_L",
        ]

        def _quant_rank(q: str) -> Tuple[int, float]:
            qu = q.upper()
            if qu in rank_order:
                return (rank_order.index(qu), 0.0)
            for idx, key in enumerate(rank_order):
                if key in qu:
                    return (idx, 0.5)
            return (len(rank_order), 0.0)

        out: List[Dict[str, Any]] = []
        for g in groups.values():
            size_gb = float(g["size_gb"] or 0.0)
            vram_need = round(size_gb + 2.2, 1) if size_gb > 0 else 0.0
            fit = evaluate_colab_gpu_compatibility(
                size_gb,
                "llm_vlm",
                repo_id=g["stem"],
                is_gguf=True,
            )
            q_up = g["quant"].upper()
            if "Q4_K_M" in q_up or "UD-Q4_K_XL" in q_up:
                tier_zh, tier_en, recommended = "均衡推荐", "Balanced", True
            elif "Q5_K" in q_up or "Q6_K" in q_up:
                tier_zh, tier_en, recommended = "高精画质", "High Precision", False
            elif "Q8_0" in q_up or "BF16" in q_up or "F16" in q_up:
                tier_zh, tier_en, recommended = "近无损", "Near Lossless", False
            elif "Q2" in q_up or "Q3" in q_up or "IQ3" in q_up:
                tier_zh, tier_en, recommended = "轻量省显存", "Compact", False
            else:
                tier_zh, tier_en, recommended = "可选档位", "Variant", False

            out.append({
                "quant": g["quant"],
                "file_pattern": g["file_pattern"],
                "size_gb": size_gb,
                "shard_count": g["shard_count"],
                "est_vram_gb": vram_need,
                "recommended": recommended,
                "tier_zh": tier_zh,
                "tier_en": tier_en,
                "gpu_fit": {
                    "min_vram_gb": fit["min_vram_gb"],
                    "recommended_gpus": fit["recommended_gpus"],
                    "gpu_advice": fit["gpu_advice_en"] if is_en() else fit["gpu_advice_zh"],
                    "gpu_matrix": fit["gpu_matrix"],
                },
            })
        out.sort(key=lambda x: (_quant_rank(x["quant"]), x["size_gb"] if x["size_gb"] > 0 else 9999.0))
        return out

    @staticmethod
    def _build_hf_model_summary(
        repo_id: str,
        ptag: str,
        tags: List[str],
        is_gguf: bool,
        is_gated: bool,
        sizing: Dict[str, Any],
    ) -> Tuple[str, str]:
        rid_low = (repo_id or "").lower()
        tags_set = {str(t).lower() for t in (tags or []) if isinstance(t, str)}

        vendor_map = [
            ("black-forest-labs", "BFL"),
            ("deepseek", "DeepSeek"),
            ("minimax", "MiniMax"),
            ("comfy-org", "Comfy 官方适配"),
            ("qwen", "通义"),
            ("alibaba", "阿里通义"),
            ("nvidia", "NVIDIA"),
            ("unsloth", "Unsloth 量化"),
            ("bartowski", "Bartowski 量化"),
            ("lightricks", "Lightricks"),
            ("krea", "Krea"),
            ("inclusionai", "inclusionAI"),
            ("sensenova", "商汤"),
            ("zai-org", "智谱"),
            ("thudm", "智谱"),
            ("meta-llama", "Meta"),
            ("mistral", "Mistral"),
            ("google", "Google"),
            ("microsoft", "Microsoft"),
            ("bytedance", "字节跳动"),
            ("tencent", "腾讯混元"),
            ("hunyuan", "腾讯混元"),
            ("stepfun", "阶跃星辰"),
            ("moonshot", "月之暗面"),
        ]
        vendor_zh = "开源"
        vendor_en = "Open-source"
        for key, label in vendor_map:
            if key in rid_low:
                vendor_zh = label
                vendor_en = label
                break

        is_lora = "lora" in rid_low or "lora" in tags_set or "lycoris" in rid_low
        if is_lora:
            task_zh = "微调 LoRA 配件"
            task_en = "Fine-tuned LoRA adapter"
        elif "text-to-speech" in ptag or "text-to-speech" in tags_set or any(k in rid_low for k in ("qwen3-tts", "cosyvoice", "indextts", "parler-tts", "kokoro", "bark")):
            task_zh = "语音合成与配音模型"
            task_en = "Text-to-speech & voice synthesis model"
        elif "text-to-audio" in ptag or "text-to-audio" in tags_set or any(k in rid_low for k in ("acestep", "ace-step", "musicgen", "stable-audio", "audioldm", "mmaudio", "audiogen", "tangoflux")):
            if any(k in rid_low for k in ("acestep", "ace-step", "music")):
                task_zh = "音乐与歌曲生成模型"
                task_en = "Music & song generation model"
            else:
                task_zh = "音频与音效生成模型"
                task_en = "Audio & SFX generation model"
        elif "image-to-video" in ptag or "image-to-video" in tags_set:
            task_zh = "图生视频动态生成模型"
            task_en = "Image-to-video generation model"
        elif "text-to-video" in ptag or "video" in ptag or "text-to-video" in tags_set:
            task_zh = "视频生成模型"
            task_en = "Video generation model"
        elif "image-to-image" in ptag:
            task_zh = "图像编辑与风格重绘模型"
            task_en = "Image editing & restyling model"
        elif "text-to-image" in ptag or ("diffusers" in tags_set and not is_gguf):
            if "design" in rid_low or "edit" in rid_low:
                task_zh = "文生图与图像设计编辑模型"
                task_en = "Text-to-image & design editing model"
            else:
                task_zh = "文生图视觉生成模型"
                task_en = "Text-to-image generation model"
        elif "image-text-to-text" in ptag or "visual-question-answering" in ptag or "any-to-any" in ptag:
            task_zh = "图文多模态理解大模型"
            task_en = "Vision-language multimodal model"
        elif any(k in rid_low for k in ("coder", "-code", "codestral", "devstral", "starcoder")):
            task_zh = "代码生成与编程辅助大模型"
            task_en = "Code generation & programming LLM"
        elif any(k in rid_low for k in ("reason", "thinking", "-r1")):
            task_zh = "深度推理与思维链大模型"
            task_en = "Reasoning & chain-of-thought LLM"
        else:
            task_zh = "对话与文本生成大语言模型"
            task_en = "Chat & text generation LLM"

        traits_zh: List[str] = []
        traits_en: List[str] = []
        if is_gguf:
            traits_zh.append("GGUF 量化")
            traits_en.append("GGUF quantized")
        elif any(k in rid_low or k in tags_set for k in ("fp8", "awq", "gptq", "quantized", "bnb")):
            traits_zh.append("低精度量化")
            traits_en.append("Quantized")
        if "moe" in rid_low or "-a3b" in rid_low or "-a22b" in rid_low or "-a35b" in rid_low:
            traits_zh.append("MoE 混合专家")
            traits_en.append("MoE")
        if any(k in rid_low for k in ("turbo", "schnell", "lightning", "lcm")):
            traits_zh.append("高速少步推理")
            traits_en.append("Fast distillation")
        if any(k in rid_low for k in ("uncensored", "abliterated")):
            traits_zh.append("无审查微调")
            traits_en.append("Uncensored")

        desc_zh = f"{vendor_zh} {task_zh}" if vendor_zh != "开源" else f"开源{task_zh}"
        desc_en = f"{vendor_en} {task_en}"
        if traits_zh:
            desc_zh += f"（{' · '.join(traits_zh[:2])}）"
            desc_en += f" ({', '.join(traits_en[:2])})"

        deploy_zh = str(sizing.get("deploy_label_zh") or "").strip()
        deploy_en = str(sizing.get("deploy_label_en") or "").strip()
        if deploy_zh and "待探测" not in deploy_zh:
            desc_zh += f"，{deploy_zh}"
            desc_en += f", {deploy_en}"
        elif is_lora:
            desc_zh += "，需搭配对应底模使用"
            desc_en += ", requires compatible base model"

        if is_gated:
            desc_zh += "（需 HF Token 授权）"
            desc_en += " (Gated: HF Token required)"
        return desc_zh, desc_en

    @staticmethod
    def _analyze_hf_model_sizing(item: dict, is_gguf: bool, tags: Optional[List[str]] = None) -> dict:
        rid = str(item.get("id") or item.get("modelId") or "")
        rid_low = rid.lower()
        ptag = str(item.get("pipeline_tag") or "").strip().lower()
        tags_set = {str(t).lower() for t in (tags if tags is not None else (item.get("tags") or [])) if isinstance(t, str)}
        is_lora = "lora" in rid_low or "lora" in tags_set or "lycoris" in rid_low

        st = item.get("safetensors") if isinstance(item.get("safetensors"), dict) else {}
        gg = item.get("gguf") if isinstance(item.get("gguf"), dict) else {}
        meta_params = int(st.get("total") or gg.get("total") or 0)
        name_params = ViewModelServicesMixin._extract_params_from_repo_id(rid)

        if is_lora:
            total_params = meta_params if (0 < meta_params < 1_000_000_000) else 0
        elif name_params > 0:
            # GGUF 多量化仓库或 MoE 仓库的 gguf.total / safetensors.total 常出现偏离，优先相信仓库声明的主参数量
            if meta_params <= 0:
                total_params = name_params
            elif is_gguf and (meta_params < name_params * 0.45 or meta_params > name_params * 1.35):
                total_params = name_params
            elif meta_params < name_params * 0.45 or meta_params > name_params * 1.45:
                total_params = name_params
            else:
                total_params = meta_params
        else:
            total_params = meta_params

        if total_params >= 1e12:
            param_label = f"{total_params / 1e12:.1f}T"
        elif total_params >= 1e9:
            b = total_params / 1e9
            param_label = f"{b:.0f}B" if b >= 20 else f"{b:.1f}B".replace(".0B", "B")
        elif total_params >= 1e6:
            param_label = f"{total_params / 1e6:.0f}M"
        else:
            param_label = ""

        params_b = total_params / 1e9 if total_params > 0 else 0.0
        is_fp8 = ("fp8" in rid_low) or ("fp8" in tags_set)
        is_4bit = any(k in rid_low or k in tags_set for k in ("awq", "gptq", "4bit", "int4", "bnb"))

        if is_lora:
            est_vram_gb = 0.0
        elif is_gguf:
            # GGUF 仓库通常含多档位，以最常用的 Q4_K_M 估算默认显存参考
            est_vram_gb = round(params_b * 0.62 + 1.5, 1) if params_b > 0 else 0.0
        elif is_fp8 and params_b > 0:
            est_vram_gb = round(params_b * 1.15 + 1.5, 1)
        elif is_4bit and params_b > 0:
            est_vram_gb = round(params_b * 0.68 + 1.5, 1)
        else:
            pmap = st.get("parameters") if isinstance(st.get("parameters"), dict) else {}
            pmap_total = sum(float(v or 0) for v in pmap.values()) if pmap else 0.0
            if pmap and (name_params <= 0 or (name_params * 0.45 <= pmap_total <= name_params * 1.45)):
                bytes_total = 0.0
                for dtype, cnt in pmap.items():
                    dt = str(dtype).upper()
                    c = float(cnt or 0)
                    if "32" in dt:
                        bytes_total += c * 4.0
                    elif "16" in dt:
                        bytes_total += c * 2.0
                    elif "8" in dt:
                        bytes_total += c * 1.0
                    elif "4" in dt:
                        bytes_total += c * 0.55
                    else:
                        bytes_total += c * 2.0
                est_vram_gb = round((bytes_total / 1e9) * 1.12 + 1.5, 1)
            elif params_b > 0:
                est_vram_gb = round(params_b * 2.1 + 1.5, 1)
            else:
                est_vram_gb = 0.0

        vram_disp = max(1, int(round(est_vram_gb)))
        if is_lora:
            status = "lora"
            zh = "LoRA 配件 · 需搭配底模"
            en = "LoRA Adapter · Needs Base"
        elif not is_gguf and ptag in ViewModelServicesMixin._UNSUPPORTED_HF_PIPELINE_TAGS:
            status = "too_large"
            zh = f"非内置管线 ({ptag} · 需专用SDK)"
            en = f"Custom Pipeline ({ptag})"
        elif est_vram_gb <= 0:
            status = "unknown"
            zh = "显存待探测"
            en = "VRAM TBD"
        elif est_vram_gb <= 14.2:
            status = "great"
            zh = f"适合 · T4(15G)可跑 (~{vram_disp}G)"
            en = f"Fit: T4 15G (~{vram_disp}G)"
        elif est_vram_gb <= 22.5:
            status = "good"
            zh = f"适合 · 需L4(24G) (~{vram_disp}G)"
            en = f"Fit: L4 24G (~{vram_disp}G)"
        elif est_vram_gb <= 39.0:
            status = "a100"
            zh = f"可部署 · 需A100(40G) (~{vram_disp}G)"
            en = f"Fit: A100 40G (~{vram_disp}G)"
        elif est_vram_gb <= 78.0:
            status = "heavy"
            zh = f"需A100(80G) (~{vram_disp}G)"
            en = f"Needs A100 80G (~{vram_disp}G)"
        elif is_gguf and params_b <= 240:
            status = "heavy"
            zh = f"需A100(80G)+CPU卸载 (~{vram_disp}G)"
            en = f"A100 80G + Offload (~{vram_disp}G)"
        else:
            status = "too_large"
            zh = f"超单卡上限 (~{vram_disp}G · 建议搜GGUF)"
            en = f"Too Large (~{vram_disp}G · Try GGUF)"

        return {
            "param_count": total_params,
            "param_label": param_label,
            "est_vram_gb": est_vram_gb,
            "deploy_status": status,
            "deploy_label_zh": zh,
            "deploy_label_en": en,
        }

    def fetch_trending_hf_models(
        self,
        category: str = "all",
        force_refresh: bool = False,
        on_loaded=None,
        search_query: str = "",
    ) -> None:
        cat = (category or "all").strip().lower()
        sq = (search_query or "").strip()
        base = self.normalized_base_url
        tok = self.hf_token.strip()

        def worker() -> None:
            import urllib.parse as _up

            results: list = []
            if self.is_connected and base:
                try:
                    r = self._admin_request(
                        "GET",
                        f"{base}/minimax_api/hf_trending",
                        params={
                            "category": cat,
                            "limit": 36,
                            "hf_token": tok,
                            "force_refresh": "true" if force_refresh else "false",
                            "search_query": sq,
                        },
                        timeout=12,
                    )
                    if r.status_code == 200:
                        data = r.json()
                        if isinstance(data.get("models"), list) and data["models"]:
                            results = data["models"]
                except Exception:
                    pass

            if not results:
                expand_qs = (
                    "&expand[]=safetensors&expand[]=gguf&expand[]=likes"
                    "&expand[]=downloads&expand[]=pipeline_tag&expand[]=tags&expand[]=gated"
                )
                search_qs = f"&search={_up.quote(sq)}" if sq else ""
                if cat == "gguf":
                    qpaths = [f"/api/models?sort=trendingScore&direction=-1&filter=gguf&limit=36{search_qs}{expand_qs}"]
                elif cat == "llm":
                    qpaths = [
                        f"/api/models?sort=trendingScore&direction=-1&pipeline_tag=text-generation&limit=32{search_qs}{expand_qs}",
                    ]
                    if not sq:
                        qpaths.append(
                            f"/api/models?sort=trendingScore&direction=-1&pipeline_tag=image-text-to-text&limit=16{expand_qs}"
                        )
                elif cat == "image_video":
                    qpaths = [
                        f"/api/models?sort=trendingScore&direction=-1&pipeline_tag=text-to-image&limit=20{search_qs}{expand_qs}",
                        f"/api/models?sort=trendingScore&direction=-1&pipeline_tag=image-to-video&limit=16{search_qs}{expand_qs}",
                    ]
                elif cat == "audio":
                    qpaths = [
                        f"/api/models?sort=trendingScore&direction=-1&pipeline_tag=text-to-speech&limit=20{search_qs}{expand_qs}",
                        f"/api/models?sort=trendingScore&direction=-1&pipeline_tag=text-to-audio&limit=20{search_qs}{expand_qs}",
                    ]
                else:
                    qpaths = [f"/api/models?sort=trendingScore&direction=-1&limit=36{search_qs}{expand_qs}"]

                headers = {"User-Agent": "OmniHub-Windows/2.0", "Accept": "application/json"}
                if tok:
                    headers["Authorization"] = f"Bearer {tok}"

                seen = set()
                for qpath in qpaths:
                    raw_arr = None
                    for host in ("https://huggingface.co", "https://hf-mirror.com"):
                        try:
                            resp = requests.get(f"{host}{qpath}", headers=headers, timeout=10)
                            if resp.status_code == 200 and isinstance(resp.json(), list):
                                raw_arr = resp.json()
                                break
                        except Exception:
                            continue
                    if not raw_arr:
                        continue
                    for item in raw_arr:
                        if not isinstance(item, dict):
                            continue
                        rid = str(item.get("id") or item.get("modelId") or "").strip()
                        if "/" not in rid or rid in seen:
                            continue
                        seen.add(rid)
                        rid_low = rid.lower()
                        ptag = str(item.get("pipeline_tag") or "").strip().lower()
                        tags = [str(t).lower() for t in (item.get("tags") or []) if isinstance(t, str)]
                        if self._is_unsupported_runtime_repo(rid, tags, sq):
                            continue
                        is_gguf = ("gguf" in rid_low) or ("gguf" in tags)
                        gated_raw = item.get("gated")
                        is_gated = bool(gated_raw) and str(gated_raw).lower() not in ("false", "0", "none")
                        if not sq and cat == "all" and not is_gguf:
                            if ptag in self._UNSUPPORTED_HF_PIPELINE_TAGS:
                                continue
                            if ptag and ptag not in self._SUPPORTED_TRENDING_PIPELINE_TAGS:
                                continue
                            if not ptag and not any(t in tags for t in ("transformers", "diffusers", "text-generation")):
                                continue
                        if ptag in ("text-to-speech", "text-to-audio") or "text-to-speech" in tags or "text-to-audio" in tags or (
                            not is_gguf and any(k in rid_low for k in ("qwen3-tts", "acestep", "ace-step", "mmaudio", "audioldm", "stable-audio", "musicgen", "parler-tts", "bark", "kokoro", "cosyvoice", "indextts", "tangoflux"))
                        ):
                            mod_str = "audio"
                        elif "video" in ptag or "text-to-video" in tags or "image-to-video" in tags:
                            mod_str = "video_audio"
                        elif "text-to-image" in ptag or "image-to-image" in ptag or ("diffusers" in tags and not is_gguf):
                            mod_str = "image"
                        else:
                            mod_str = "llm_vlm"
                        sizing = self._analyze_hf_model_sizing(item, is_gguf, tags=tags)
                        variant = self._classify_hf_variant(rid, tags, is_gguf)
                        eff_ptag = ptag or ("gguf" if is_gguf else "text-generation")
                        sum_zh, sum_en = self._build_hf_model_summary(rid, eff_ptag, tags, is_gguf, is_gated, sizing)
                        results.append(
                            {
                                "repo_id": rid,
                                "name": rid.split("/")[-1],
                                "pipeline_tag": eff_ptag,
                                "modality": mod_str,
                                "is_gguf": is_gguf,
                                "is_gated": is_gated,
                                "suggested_pattern": "",
                                "summary_zh": sum_zh,
                                "summary_en": sum_en,
                                "likes": int(item.get("likes") or 0),
                                "downloads": int(item.get("downloads") or 0),
                                **sizing,
                                **variant,
                                "gpu_fit": self._build_hf_gpu_fit(
                                    float(sizing.get("est_vram_gb") or 0.0),
                                    mod_str,
                                    rid,
                                    is_gguf,
                                    is_lora=bool(variant.get("is_lora", False)),
                                ),
                            }
                        )
                        if len(results) >= 40:
                            break
                    if len(results) >= 40:
                        break

            enriched: list = []
            for entry in results:
                if not isinstance(entry, dict):
                    continue
                rid = str(entry.get("repo_id") or "").strip()
                if not rid:
                    continue
                is_gguf = bool(entry.get("is_gguf", False))
                if self._is_unsupported_runtime_repo(rid, [], sq):
                    continue
                mod_str = str(entry.get("modality") or "llm_vlm")
                if "variant_kind" not in entry:
                    vinfo = self._classify_hf_variant(rid, [], is_gguf)
                    entry.update(vinfo)
                if not isinstance(entry.get("gpu_fit"), dict) or not entry["gpu_fit"].get("gpu_matrix"):
                    entry["gpu_fit"] = self._build_hf_gpu_fit(
                        float(entry.get("est_vram_gb") or 0.0),
                        mod_str,
                        rid,
                        is_gguf,
                        is_lora=bool(entry.get("is_lora", False)),
                    )
                if not str(entry.get("summary_zh") or "").strip():
                    ezh, een = self._build_hf_model_summary(
                        rid,
                        str(entry.get("pipeline_tag") or ""),
                        [],
                        is_gguf,
                        bool(entry.get("is_gated", False)),
                        entry,
                    )
                    entry["summary_zh"] = ezh
                    if not str(entry.get("summary_en") or "").strip():
                        entry["summary_en"] = een
                enriched.append(entry)

            enriched.sort(
                key=lambda x: (
                    int(x.get("sort_tier", 4)),
                    -(int(x.get("likes") or 0) * 2 + int((max(0, int(x.get("downloads") or 0))) ** 0.5)),
                )
            )
            seen_dedup: Dict[str, Dict[str, Any]] = {}
            for entry in enriched:
                dkey = self._dedup_model_key(
                    str(entry.get("repo_id") or ""),
                    bool(entry.get("is_gguf", False)),
                    bool(entry.get("is_lora", False)),
                )
                if dkey not in seen_dedup:
                    entry["is_dedup_duplicate"] = False
                    entry["alt_count"] = 0
                    seen_dedup[dkey] = entry
                else:
                    entry["is_dedup_duplicate"] = True
                    seen_dedup[dkey]["alt_count"] = int(seen_dedup[dkey].get("alt_count") or 0) + 1
            results = enriched[:24]

            if callable(on_loaded):
                self._dispatch_ui(lambda r=results: on_loaded(r))

        threading.Thread(target=worker, daemon=True).start()

    def fetch_hf_model_detail(self, repo_id: str, on_loaded=None) -> None:
        raw_repo = (repo_id or "").strip()
        for prefix in (
            "https://huggingface.co/",
            "http://huggingface.co/",
            "https://hf.co/",
            "http://hf.co/",
            "huggingface.co/",
            "hf.co/",
        ):
            if raw_repo.lower().startswith(prefix):
                raw_repo = raw_repo[len(prefix) :]
                break
        parts = [p for p in raw_repo.strip("/").split("/") if p]
        if len(parts) < 2:
            if callable(on_loaded):
                on_loaded({"ok": False, "error": "Invalid Repo ID"})
            return
        clean_id = f"{parts[0]}/{parts[1]}"
        base = self.normalized_base_url
        tok = self.hf_token.strip()

        def worker() -> None:
            if self.is_connected and base:
                try:
                    r = self._admin_request(
                        "GET",
                        f"{base}/minimax_api/hf_model_detail",
                        params={"repo_id": clean_id, "hf_token": tok},
                        timeout=14,
                    )
                    if r.status_code == 200:
                        data = r.json()
                        if isinstance(data, dict) and data.get("ok"):
                            if "quant_options" not in data:
                                data["quant_options"] = self._aggregate_gguf_quant_options(
                                    data.get("weight_files") or []
                                )
                            if callable(on_loaded):
                                self._dispatch_ui(lambda d=data: on_loaded(d))
                            return
                except Exception:
                    pass

            headers = {"User-Agent": "OmniHub-Windows/2.0", "Accept": "application/json"}
            if tok:
                headers["Authorization"] = f"Bearer {tok}"

            meta = None
            for host in ("https://huggingface.co", "https://hf-mirror.com"):
                try:
                    resp = requests.get(f"{host}/api/models/{clean_id}?blobs=true", headers=headers, timeout=12)
                    if resp.status_code == 200 and isinstance(resp.json(), dict):
                        meta = resp.json()
                        break
                except Exception:
                    continue

            if not meta:
                if callable(on_loaded):
                    self._dispatch_ui(lambda: on_loaded({"ok": False, "repo_id": clean_id}))
                return

            rid = str(meta.get("id") or meta.get("modelId") or clean_id).strip()
            rid_low = rid.lower()
            ptag = str(meta.get("pipeline_tag") or "").strip().lower()
            tags = [str(t) for t in (meta.get("tags") or []) if isinstance(t, str)]
            tags_low = [t.lower() for t in tags]
            is_gguf = ("gguf" in rid_low) or ("gguf" in tags_low) or bool(meta.get("gguf"))
            gated_raw = meta.get("gated")
            is_gated = bool(gated_raw) and str(gated_raw).lower() not in ("false", "0", "none")

            if ptag in ("text-to-speech", "text-to-audio") or "text-to-speech" in tags_low or "text-to-audio" in tags_low or (
                not is_gguf and any(k in rid_low for k in ("qwen3-tts", "acestep", "ace-step", "mmaudio", "audioldm", "stable-audio", "musicgen", "parler-tts", "bark", "kokoro", "cosyvoice", "indextts", "tangoflux"))
            ):
                mod_str = "audio"
            elif "video" in ptag or "text-to-video" in tags_low or "image-to-video" in tags_low:
                mod_str = "video_audio"
            elif "text-to-image" in ptag or "image-to-image" in ptag or ("diffusers" in tags_low and not is_gguf):
                mod_str = "image"
            else:
                mod_str = "llm_vlm"

            sizing = self._analyze_hf_model_sizing(meta, is_gguf, tags=tags_low)
            variant = self._classify_hf_variant(rid, tags_low, is_gguf)
            card_data = meta.get("cardData") if isinstance(meta.get("cardData"), dict) else {}
            config_data = meta.get("config") if isinstance(meta.get("config"), dict) else {}
            gguf_data = meta.get("gguf") if isinstance(meta.get("gguf"), dict) else {}

            lic = card_data.get("license") or ""
            if isinstance(lic, list):
                lic = ", ".join(str(x) for x in lic)
            lic = str(lic).strip() or "Unspecified"

            base_model = card_data.get("base_model") or ""
            if isinstance(base_model, list):
                base_model = ", ".join(str(x) for x in base_model[:2])
            base_model = str(base_model).strip()

            archs = config_data.get("architectures")
            arch_str = ""
            if isinstance(archs, list) and archs:
                arch_str = str(archs[0])
            elif gguf_data.get("architecture"):
                arch_str = str(gguf_data.get("architecture"))
            elif config_data.get("model_type"):
                arch_str = str(config_data.get("model_type"))

            ctx_len = int(gguf_data.get("context_length") or 0)
            used_storage_gb = round(float(meta.get("usedStorage") or 0.0) / (1024.0**3), 2)

            weight_files = []
            for sib in meta.get("siblings") or []:
                if not isinstance(sib, dict):
                    continue
                fname = str(sib.get("rfilename") or "").strip()
                if not fname.lower().endswith((".gguf", ".safetensors", ".bin", ".pth")):
                    continue
                lfs = sib.get("lfs") if isinstance(sib.get("lfs"), dict) else {}
                f_bytes = float(sib.get("size") or lfs.get("size") or 0.0)
                size_gb = round(f_bytes / (1024.0**3), 2) if f_bytes > 0 else 0.0
                vram_need = round(size_gb * 1.12 + 1.0, 1) if size_gb > 0 else 0.0
                if vram_need <= 0:
                    f_status, f_zh, f_en = "unknown", "体积未知", "Size TBD"
                elif vram_need <= 14.5:
                    f_status, f_zh, f_en = "great", "T4(15G)可跑", "T4 15G Ready"
                elif vram_need <= 22.5:
                    f_status, f_zh, f_en = "good", "L4(24G)可跑", "L4 24G Ready"
                elif vram_need <= 39.0:
                    f_status, f_zh, f_en = "a100", "需A100(40G)", "A100 40G"
                elif vram_need <= 78.0:
                    f_status, f_zh, f_en = "heavy", "需A100(80G)", "A100 80G"
                else:
                    f_status, f_zh, f_en = "too_large", "超单卡显存", ">80G VRAM"
                weight_files.append(
                    {
                        "filename": fname,
                        "size_gb": size_gb,
                        "fit_status": f_status,
                        "fit_zh": f_zh,
                        "fit_en": f_en,
                    }
                )
                if len(weight_files) >= 160:
                    break

            import re as _re

            readme_excerpt = ""
            for host in ("https://huggingface.co", "https://hf-mirror.com"):
                try:
                    r_resp = requests.get(f"{host}/{rid}/raw/main/README.md", headers=headers, timeout=6)
                    if r_resp.status_code == 200:
                        raw_md = r_resp.text[:32768]
                        if raw_md.startswith("---"):
                            end_idx = raw_md.find("\n---", 3)
                            if end_idx != -1:
                                raw_md = raw_md[end_idx + 4 :]
                        raw_md = _re.sub(r"<!--[\s\S]*?-->", "", raw_md)
                        raw_md = _re.sub(r"<a[^>]*>\s*<img[^>]*>\s*</a>", "", raw_md, flags=_re.IGNORECASE)
                        raw_md = _re.sub(r"<img[^>]*>", "", raw_md, flags=_re.IGNORECASE)
                        raw_md = _re.sub(
                            r"<h[1-4][^>]*>(.*?)</h[1-4]>",
                            r"\n### \1\n",
                            raw_md,
                            flags=_re.IGNORECASE | _re.DOTALL,
                        )
                        raw_md = _re.sub(r"<[^>]+>", "", raw_md)
                        raw_md = _re.sub(r"\[!\[[^\]]*\]\([^\)]*\)\]\([^\)]*\)", "", raw_md)
                        raw_md = _re.sub(r"!\[[^\]]*\]\([^\)]*\)", "", raw_md)
                        clean_lines = [
                            ln.strip()
                            for ln in raw_md.splitlines()
                            if ln.strip()
                            and not ln.strip().startswith(("```", "|---", "| ---"))
                        ]
                        joined_md = "\n".join(clean_lines)[:1400].strip()
                        readme_excerpt = _re.sub(r"\[([^\]]+)\]\([^\)\n]*$", r"\1", joined_md)
                        if readme_excerpt:
                            break
                except Exception:
                    continue

            quant_options = self._aggregate_gguf_quant_options(weight_files) if is_gguf else []
            detail = {
                "ok": True,
                "repo_id": rid,
                "name": rid.split("/")[-1],
                "author": str(meta.get("author") or rid.split("/")[0]),
                "pipeline_tag": ptag or ("gguf" if is_gguf else "text-generation"),
                "modality": mod_str,
                "is_gguf": is_gguf,
                "is_gated": is_gated,
                "license": lic,
                "base_model": base_model,
                "architecture": arch_str,
                "context_length": ctx_len,
                "likes": int(meta.get("likes") or 0),
                "downloads": int(meta.get("downloads") or 0),
                "last_modified": str(meta.get("lastModified") or "")[:10],
                "used_storage_gb": used_storage_gb,
                **sizing,
                **variant,
                "gpu_fit": self._build_hf_gpu_fit(
                    float(sizing.get("est_vram_gb") or 0.0),
                    mod_str,
                    rid,
                    is_gguf,
                    is_lora=bool(variant.get("is_lora", False)),
                ),
                "quant_options": quant_options,
                "weight_files": weight_files[:60],
                "readme_excerpt": readme_excerpt,
            }
            if callable(on_loaded):
                self._dispatch_ui(lambda d=detail: on_loaded(d))

        threading.Thread(target=worker, daemon=True).start()

    def register_custom_hf_model(
        self,
        repo_id: str,
        include_pattern: str = "",
        display_name: str = "",
        modality: str = "auto",
        auto_download: bool = False,
    ) -> None:
        raw_repo = (repo_id or "").strip()
        for prefix in (
            "https://huggingface.co/",
            "http://huggingface.co/",
            "https://hf.co/",
            "http://hf.co/",
            "huggingface.co/",
            "hf.co/",
        ):
            if raw_repo.lower().startswith(prefix):
                raw_repo = raw_repo[len(prefix) :]
                break
        parts = [p for p in raw_repo.strip("/").split("/") if p]
        if len(parts) < 2:
            self.status_message = tr(
                "请输入合法的 HuggingFace 仓库地址（格式：作者/仓库名，如 unsloth/Qwen3.8-27B-GGUF）",
                "Please enter a valid HuggingFace Repo ID (format: owner/repo, e.g. unsloth/Qwen3.8-27B-GGUF)",
            )
            self.state_changed.emit()
            return
        clean_repo = f"{parts[0]}/{parts[1]}"
        inc = (include_pattern or "").strip()
        disp = (display_name or "").strip()
        mod_pref = (modality or "auto").strip()
        base = self.normalized_base_url

        if self.is_connected and base and not self.is_releasing_colab:
            req_epoch = self._runtime_epoch
            self.status_message = tr(
                f"正在解析 HuggingFace 仓库 {clean_repo} 并同步至云端模型中心...",
                f"Resolving HuggingFace repo {clean_repo} & syncing to cloud Model Center...",
            )
            self.append_console_line(
                tr(
                    f"[本机][自定义模型] 正在云端注册「{disp or clean_repo}」({clean_repo}"
                    f"{f'，匹配: {inc}' if inc else '，自动选量化'})...",
                    f"[Local][Custom] Registering '{disp or clean_repo}' ({clean_repo}"
                    f"{f', pattern: {inc}' if inc else ', auto quant'}) on cloud...",
                )
            )
            self.state_changed.emit()

            def worker() -> None:
                err_detail = ""
                try:
                    r = self._admin_request(
                        "POST",
                        f"{base}/minimax_api/custom_model/register",
                        json={
                            "repo_id": clean_repo,
                            "include_pattern": inc,
                            "custom_name": disp,
                            "display_name": disp,
                            "modality": mod_pref,
                            "modality_hint": mod_pref,
                            "hf_token": self.hf_token.strip(),
                        },
                        timeout=35,
                    )
                    if r.status_code == 200:
                        data = r.json()
                        if data.get("action_ok") is False:
                            err_detail = str(data.get("action_message") or tr("云端注册自定义模型失败。", "Cloud custom model registration failed."))
                        else:
                            def on_ok() -> None:
                                if self._is_stale_runtime_callback(req_epoch, base):
                                    return
                                self._apply_status_response(
                                    data, update_status_msg=True, expected_epoch=req_epoch, expected_base=base
                                )
                                reg = data.get("registered_model")
                                if isinstance(reg, dict) and reg.get("id"):
                                    spec = OpenModelSpec.from_custom_dict(reg)
                                    MODEL_SPEC_MAP[spec.id] = spec
                                    idx = next((i for i, s in enumerate(self.custom_models) if s.id == spec.id), -1)
                                    if idx >= 0:
                                        self.custom_models[idx] = spec
                                    else:
                                        self.custom_models.append(spec)
                                    self._save_persisted_custom_models()
                                    self.select_model(spec.id)
                                    if auto_download:
                                        self.download_model_weights()

                            self._dispatch_ui(on_ok)
                            return
                    else:
                        err_detail = f"HTTP {r.status_code}: {r.text[:160]}"
                except Exception as exc:
                    err_detail = str(exc)
                if err_detail:
                    self._dispatch_ui(
                        lambda e=err_detail: self.append_console_line(
                            tr(
                                f"[本机][警告] 云端在线注册「{clean_repo}」未成功（{e}），已先保存至本机离线列表。",
                                f"[Local][Warn] Cloud registration failed for '{clean_repo}' ({e}); saved locally instead.",
                            )
                        )
                    )
                self._dispatch_ui(
                    lambda: self._register_custom_hf_model_offline(clean_repo, inc, disp, mod_pref)
                )

            threading.Thread(target=worker, daemon=True).start()
        else:
            self._register_custom_hf_model_offline(clean_repo, inc, disp, mod_pref)

    def _register_custom_hf_model_offline(
        self, clean_repo: str, inc: str, disp: str, mod_pref: str
    ) -> None:
        import re as _re

        slug = _re.sub(r"[^a-z0-9]+", "_", (clean_repo + (f"_{inc}" if inc else "")).lower()).strip("_")
        model_id = f"custom_{slug[:40]}"
        if mod_pref == "auto":
            lower = f"{clean_repo} {inc}".lower()
            if any(k in lower for k in ("video", "wan", "ltx", "minimax", "hunyuan")):
                resolved_mod = "video_audio"
            elif any(k in lower for k in ("flux", "image", "sdxl", "z-image")):
                resolved_mod = "image"
            else:
                resolved_mod = "llm_vlm"
        else:
            resolved_mod = mod_pref
        short_name = clean_repo.split("/")[-1]
        final_name = disp or (f"{short_name} ({inc})" if inc else short_name)
        arch_guess = (
            "gguf"
            if ("gguf" in clean_repo.lower() or ".gguf" in inc.lower())
            else ("diffusers_image" if resolved_mod == "image" else "transformers")
        )
        spec = OpenModelSpec.from_custom_dict(
            {
                "id": model_id,
                "name": final_name,
                "repo_id": clean_repo,
                "include_pattern": inc,
                "modality": resolved_mod,
                "pipeline_arch": arch_guess,
                "category": f"自定义 HuggingFace 仓库 ({clean_repo})",
                "approx_size_gb": 0.0,
                "is_custom": True,
            }
        )
        MODEL_SPEC_MAP[spec.id] = spec
        idx = next((i for i, s in enumerate(self.custom_models) if s.id == spec.id), -1)
        if idx >= 0:
            self.custom_models[idx] = spec
        else:
            self.custom_models.append(spec)
        self._save_persisted_custom_models()
        self.select_model(spec.id)
        msg = tr(
            f"已添加自定义模型「{final_name}」({clean_repo})，连接 Colab 后即可并发拉取至 Google Drive。",
            f"Added custom model '{final_name}' ({clean_repo}). Connect to Colab to download weights to Google Drive.",
        )
        self.status_message = msg
        self.append_console_line(
            tr(
                f"[本机][自定义模型] 已离线保存「{final_name}」({clean_repo}"
                f"{f'，匹配: {inc}' if inc else ''})，连上云端后将自动同步。",
                f"[Local][Custom] Saved '{final_name}' ({clean_repo}"
                f"{f', pattern: {inc}' if inc else ''}) offline; will auto-sync once connected.",
            )
        )
        self.state_changed.emit()

    def remove_custom_hf_model(self, model_id: str) -> None:
        spec = MODEL_SPEC_MAP.get(model_id)
        if not spec or not spec.is_custom:
            return
        self.custom_models = [s for s in self.custom_models if s.id != model_id]
        MODEL_SPEC_MAP.pop(model_id, None)
        self._save_persisted_custom_models()
        if self.selected_model_id == model_id:
            self.select_model(OPEN_MODEL_CATALOG[0].id)
        else:
            self.state_changed.emit()

        base = self.normalized_base_url
        if self.is_connected and base and not self.is_releasing_colab:
            req_epoch = self._runtime_epoch

            def worker() -> None:
                try:
                    r = self._admin_request(
                        "POST",
                        f"{base}/minimax_api/custom_model/remove",
                        json={"model_id": model_id, "delete_weights": False},
                        timeout=20,
                    )
                    if r.status_code == 200:
                        data = r.json()
                        self._dispatch_ui(
                            lambda d=data, ep=req_epoch, rb=base: self._apply_status_response(
                                d, update_status_msg=True, expected_epoch=ep, expected_base=rb
                            )
                        )
                except Exception:
                    pass

            threading.Thread(target=worker, daemon=True).start()


    # ─── Remote Config Endpoints (Idle, API Key, Context) ────────────────────

    def update_idle_timeout_config(self, minutes: int) -> None:
        self.idle_timeout_minutes = minutes
        self._save_setting("idleTimeoutMinutes", minutes)
        self.state_changed.emit()

        base = self.normalized_base_url
        if not self.is_connected or not base or self.is_releasing_colab:
            return
        req_epoch = self._runtime_epoch

        def worker() -> None:
            try:
                r = self._admin_request("POST",
                    f"{base}/minimax_api/config_idle",
                    json={"idle_timeout_minutes": minutes},
                    timeout=20,
                )
                if r.status_code == 200:
                    data = r.json()
                    self._dispatch_ui(
                        lambda d=data, ep=req_epoch, rb=base: self._apply_status_response(
                            d, update_status_msg=False, expected_epoch=ep, expected_base=rb
                        )
                    )
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def regenerate_api_key(self) -> None:
        self.api_access_key = "sk-colab-" + secrets.token_hex(10)
        self._save_setting("apiAccessKey", self.api_access_key)
        self.status_message = tr("已生成新的随机 API Key。", "Generated a new random API Key.")
        self.state_changed.emit()
        if self.is_connected:
            self.sync_api_key_to_colab()

    def sync_api_key_to_colab(self, custom_key: Optional[str] = None, initialize_only: bool = False) -> None:
        if custom_key is not None:
            if not custom_key.strip():
                return
            self.api_access_key = custom_key.strip()
            self._save_setting("apiAccessKey", self.api_access_key)
        base = self.normalized_base_url
        if not self.is_connected or not base or self.is_releasing_colab:
            return
        req_epoch = self._runtime_epoch
        payload_key = self.api_access_key.strip()

        def worker() -> None:
            try:
                r = self._admin_request("POST",
                    f"{base}/minimax_api/config_api_key",
                    json={"api_key": payload_key, "initialize_only": initialize_only},
                    timeout=20,
                )
                if r.status_code == 200:
                    data = r.json()
                    self._dispatch_ui(
                        lambda d=data, ep=req_epoch, rb=base: self._apply_status_response(
                            d, update_status_msg=False, expected_epoch=ep, expected_base=rb
                        )
                    )
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def sync_context_length_to_colab(self) -> None:
        base = self.normalized_base_url
        if not self.is_connected or not base or self.is_releasing_colab:
            return
        req_epoch = self._runtime_epoch
        ctx_tokens = self.context_length_tokens

        def worker() -> None:
            try:
                r = self._admin_request("POST",
                    f"{base}/minimax_api/config_context",
                    json={"context_length": ctx_tokens},
                    timeout=20,
                )
                if r.status_code == 200:
                    data = r.json()
                    self._dispatch_ui(
                        lambda d=data, ep=req_epoch, rb=base: self._apply_status_response(
                            d, update_status_msg=False, expected_epoch=ep, expected_base=rb
                        )
                    )
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def sync_vram_policy_to_colab(self) -> None:
        base = self.normalized_base_url
        if not self.is_connected or not base or self.is_releasing_colab:
            return
        req_epoch = self._runtime_epoch
        policy = self.vram_policy
        minutes = self.idle_reclaim_minutes

        def worker() -> None:
            try:
                r = self._admin_request(
                    "POST",
                    f"{base}/minimax_api/config_vram_policy",
                    json={"vram_policy": policy, "idle_reclaim_minutes": minutes},
                    timeout=20,
                )
                if r.status_code == 200:
                    data = r.json()
                    self._dispatch_ui(
                        lambda d=data, ep=req_epoch, rb=base: self._apply_status_response(
                            d, update_status_msg=False, expected_epoch=ep, expected_base=rb
                        )
                    )
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def sync_storage_policy_to_colab(self) -> None:
        base = self.normalized_base_url
        if not self.is_connected or not base or self.is_releasing_colab:
            return
        req_epoch = self._runtime_epoch
        backup_models = bool(self.drive_backup_models)

        def worker() -> None:
            try:
                r = self._admin_request(
                    "POST",
                    f"{base}/minimax_api/config_storage_policy",
                    json={"drive_backup_models": backup_models},
                    timeout=20,
                )
                if r.status_code == 200:
                    data = r.json()
                    self._dispatch_ui(
                        lambda d=data, ep=req_epoch, rb=base: self._apply_status_response(
                            d, update_status_msg=False, expected_epoch=ep, expected_base=rb
                        )
                    )
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()


    # ─── ComfyUI Studio Actions ──────────────────────────────────────────────

    def start_comfyui(self, force_restart: bool = False, auto_open_browser: bool = True) -> None:
        base = self.normalized_base_url
        if not self.is_connected or not base or self.is_releasing_colab:
            self.status_message = tr(
                "请先连接或唤醒 Colab 云端实例。",
                "Please connect or wake a Colab cloud runtime first.",
            )
            self.state_changed.emit()
            return

        req_epoch = self._runtime_epoch
        self.comfy_starting = True
        self.status_message = tr(
            "正在云端部署启动 ComfyUI 节点画布与 Cloudflare 加密隧道...",
            "Deploying ComfyUI node canvas & Cloudflare HTTPS tunnel on cloud...",
        )
        self.state_changed.emit()

        payload = {
            "unload_existing": bool(self.comfy_unload_others_on_start),
            "force_restart": bool(force_restart),
        }

        def worker() -> None:
            try:
                r = self._admin_request("POST", f"{base}/minimax_api/comfyui/start", json=payload, timeout=30)
                if self._is_stale_runtime_callback(req_epoch, base):
                    return
                if r.status_code == 200:
                    data = r.json()
                    self._dispatch_ui(
                        lambda d=data, ep=req_epoch, rb=base: self._apply_status_response(
                            d, update_status_msg=True, expected_epoch=ep, expected_base=rb
                        )
                    )
                for _ in range(180):
                    time.sleep(1.5)
                    if self._is_stale_runtime_callback(req_epoch, base):
                        break
                    sr = self._admin_request("GET",
                        f"{base}/minimax_api/status",
                        params={"model_id": self.selected_model_id},
                        timeout=22,
                    )
                    if self._is_stale_runtime_callback(req_epoch, base) or sr.status_code != 200:
                        break
                    sdata = sr.json()
                    self._dispatch_ui(
                        lambda sd=sdata, ep=req_epoch, rb=base: self._apply_status_response(
                            sd, update_status_msg=False, expected_epoch=ep, expected_base=rb
                        )
                    )
                    comfy = sdata.get("comfyui") or {}
                    pub_url = str(comfy.get("public_url") or "")
                    if comfy.get("is_running") and pub_url and not comfy.get("is_starting"):
                        if auto_open_browser:
                            webbrowser.open(pub_url)
                        break
            except Exception as exc:
                msg = tr(f"启动 ComfyUI 异常：{exc}", f"Error starting ComfyUI: {exc}")
                self._dispatch_ui(lambda: None if self._is_stale_runtime_callback(req_epoch, base) else self._set_status_and_log(msg))
            finally:

                def done() -> None:
                    self.comfy_starting = False
                    self.state_changed.emit()

                self._dispatch_ui(done)

        threading.Thread(target=worker, daemon=True).start()

    def stop_comfyui(self) -> None:
        base = self.normalized_base_url
        if not base or self.is_releasing_colab:
            return
        req_epoch = self._runtime_epoch
        self.status_message = tr(
            "正在同步工作流至云盘并停止 ComfyUI 服务...",
            "Syncing workflows to Google Drive and stopping ComfyUI...",
        )
        self.state_changed.emit()

        def worker() -> None:
            try:
                r = self._admin_request("POST", f"{base}/minimax_api/comfyui/stop", json={}, timeout=35)
                if r.status_code == 200:
                    data = r.json()
                    self._dispatch_ui(
                        lambda d=data, ep=req_epoch, rb=base: self._apply_status_response(
                            d, update_status_msg=True, expected_epoch=ep, expected_base=rb
                        )
                    )
            except Exception as exc:
                self._dispatch_ui(
                    lambda: None if self._is_stale_runtime_callback(req_epoch, base) else self._set_status_and_log(
                        tr(f"停止 ComfyUI 异常：{exc}", f"Error stopping ComfyUI: {exc}")
                    )
                )

        threading.Thread(target=worker, daemon=True).start()

    def free_comfy_vram(self) -> None:
        base = self.normalized_base_url
        if not base or self.is_releasing_colab:
            return
        req_epoch = self._runtime_epoch

        def worker() -> None:
            try:
                r = self._admin_request("POST", f"{base}/minimax_api/comfyui/free_vram", json={}, timeout=20)
                if r.status_code == 200:
                    data = r.json()
                    self._dispatch_ui(
                        lambda d=data, ep=req_epoch, rb=base: self._apply_status_response(
                            d, update_status_msg=True, expected_epoch=ep, expected_base=rb
                        )
                    )
            except Exception as exc:
                self._dispatch_ui(
                    lambda: None if self._is_stale_runtime_callback(req_epoch, base) else self._set_status_and_log(
                        tr(f"清理显存异常：{exc}", f"Error freeing VRAM: {exc}")
                    )
                )

        threading.Thread(target=worker, daemon=True).start()

    def sync_comfy_drive(self) -> None:
        base = self.normalized_base_url
        if not base or self.is_releasing_colab:
            return
        req_epoch = self._runtime_epoch
        self.comfy_syncing_drive = True
        self.status_message = tr(
            "正在将 ComfyUI 自定义节点、模型与工作流双向同步至 Google Drive...",
            "Syncing ComfyUI custom nodes, models & workflows to Google Drive...",
        )
        self.state_changed.emit()

        def worker() -> None:
            try:
                r = self._admin_request("POST", f"{base}/minimax_api/comfyui/sync_drive", json={}, timeout=90)
                if r.status_code == 200:
                    data = r.json()
                    self._dispatch_ui(
                        lambda d=data, ep=req_epoch, rb=base: self._apply_status_response(
                            d, update_status_msg=True, expected_epoch=ep, expected_base=rb
                        )
                    )
            except Exception as exc:
                self._dispatch_ui(
                    lambda: None if self._is_stale_runtime_callback(req_epoch, base) else self._set_status_and_log(
                        tr(f"同步云盘异常：{exc}", f"Error syncing to Google Drive: {exc}")
                    )
                )
            finally:

                def done() -> None:
                    self.comfy_syncing_drive = False
                    self.state_changed.emit()

                self._dispatch_ui(done)

        threading.Thread(target=worker, daemon=True).start()

    def download_comfy_weight(self, url_or_repo: str, filename: str, subfolder: str) -> None:
        src = (url_or_repo or "").strip()
        if not src:
            self.status_message = tr(
                "请先填写模型直链 URL 或 HuggingFace Repo ID。",
                "Please enter a direct model URL or Hugging Face Repo ID first.",
            )
            self.state_changed.emit()
            return
        base = self.normalized_base_url
        if not self.is_connected or not base or self.is_releasing_colab:
            self.status_message = tr(
                "请先连接或唤醒 Colab 云端实例。",
                "Please connect or wake a Colab cloud runtime first.",
            )
            self.state_changed.emit()
            return

        req_epoch = self._runtime_epoch
        self.comfy_downloading_weight = True
        self.status_message = tr(
            f"正在 8 线程极速下载权重至 ComfyUI/models/{subfolder}...",
            f"8-thread downloading weights to ComfyUI/models/{subfolder}...",
        )
        self.state_changed.emit()

        payload = {
            "url_or_repo": src,
            "filename": (filename or "").strip(),
            "subfolder": subfolder,
            "hf_token": self.hf_token.strip(),
        }

        def worker() -> None:
            try:
                r = self._admin_request("POST", f"{base}/minimax_api/comfyui/download_weight", json=payload, timeout=25)
                if self._is_stale_runtime_callback(req_epoch, base):
                    return
                if r.status_code == 200:
                    data = r.json()
                    self._dispatch_ui(
                        lambda d=data, ep=req_epoch, rb=base: self._apply_status_response(
                            d, update_status_msg=True, expected_epoch=ep, expected_base=rb
                        )
                    )
                while True:
                    time.sleep(1.5)
                    if self._is_stale_runtime_callback(req_epoch, base):
                        break
                    sr = self._admin_request("GET",
                        f"{base}/minimax_api/status",
                        params={"model_id": self.selected_model_id},
                        timeout=22,
                    )
                    if self._is_stale_runtime_callback(req_epoch, base) or sr.status_code != 200:
                        break
                    sdata = sr.json()
                    self._dispatch_ui(
                        lambda sd=sdata, ep=req_epoch, rb=base: self._apply_status_response(
                            sd, update_status_msg=False, expected_epoch=ep, expected_base=rb
                        )
                    )
                    comfy = sdata.get("comfyui") or {}
                    if not comfy.get("is_downloading_weight", False):
                        break
            except Exception as exc:
                self._dispatch_ui(
                    lambda: None if self._is_stale_runtime_callback(req_epoch, base) else self._set_status_and_log(
                        tr(f"下载 ComfyUI 权重异常：{exc}", f"Error downloading ComfyUI weight: {exc}")
                    )
                )
            finally:

                def done() -> None:
                    self.comfy_downloading_weight = False
                    self.state_changed.emit()

                self._dispatch_ui(done)

        threading.Thread(target=worker, daemon=True).start()

    def install_comfy_pack(self, pack_id: str, open_when_ready: bool = True) -> None:
        base = self.normalized_base_url
        if not self.is_connected or not base or self.is_releasing_colab:
            self.status_message = tr(
                "请先连接或唤醒 Colab 云端实例。",
                "Please connect or wake a Colab cloud runtime first.",
            )
            self.state_changed.emit()
            return

        req_epoch = self._runtime_epoch
        self.comfy_installing_pack_id = pack_id
        self.status_message = tr(
            "正在云端一键配齐预置工作流模型包并写入全中文节点模板...",
            "Installing preset workflow pack & generating guided node templates on cloud...",
        )
        self.state_changed.emit()

        payload = {
            "pack_id": pack_id,
            "auto_start": True,
            "hf_token": self.hf_token.strip(),
        }

        def worker() -> None:
            try:
                r = self._admin_request("POST", f"{base}/minimax_api/comfyui/install_pack", json=payload, timeout=30)
                if self._is_stale_runtime_callback(req_epoch, base):
                    return
                if r.status_code == 404:
                    self._dispatch_ui(
                        lambda: None if self._is_stale_runtime_callback(req_epoch, base) else self._set_status_and_log(
                            tr(
                                "当前云端服务端版本较旧，请点击左侧「唤醒实例并部署」热更新服务端代码。",
                                "Cloud server version is outdated. Click 'Wake & Deploy' on the left to hot-update the server.",
                            )
                        )
                    )
                    return
                if r.status_code == 200:
                    data = r.json()
                    self._dispatch_ui(
                        lambda d=data, ep=req_epoch, rb=base: self._apply_status_response(
                            d, update_status_msg=True, expected_epoch=ep, expected_base=rb
                        )
                    )
                for _ in range(600):
                    time.sleep(1.5)
                    if self._is_stale_runtime_callback(req_epoch, base):
                        break
                    sr = self._admin_request("GET",
                        f"{base}/minimax_api/status",
                        params={"model_id": self.selected_model_id},
                        timeout=22,
                    )
                    if self._is_stale_runtime_callback(req_epoch, base) or sr.status_code != 200:
                        break
                    sdata = sr.json()
                    self._dispatch_ui(
                        lambda sd=sdata, ep=req_epoch, rb=base: self._apply_status_response(
                            sd, update_status_msg=False, expected_epoch=ep, expected_base=rb
                        )
                    )
                    comfy = sdata.get("comfyui") or {}
                    busy = (
                        bool(comfy.get("is_downloading_weight"))
                        or bool(comfy.get("installing_pack_id"))
                        or bool(comfy.get("is_starting"))
                    )
                    if not busy:
                        pub_url = str(comfy.get("public_url") or "")
                        if open_when_ready and comfy.get("is_running") and pub_url:
                            webbrowser.open(pub_url)
                        break
            except Exception as exc:
                self._dispatch_ui(
                    lambda: None if self._is_stale_runtime_callback(req_epoch, base) else self._set_status_and_log(
                        tr(f"安装预置工作流包异常：{exc}", f"Error installing preset workflow pack: {exc}")
                    )
                )
            finally:

                def done() -> None:
                    self.comfy_installing_pack_id = ""
                    self.state_changed.emit()

                self._dispatch_ui(done)

        threading.Thread(target=worker, daemon=True).start()

    def pull_comfy_output_media(self, item: ComfyOutputMediaItem) -> None:
        base = self.normalized_base_url
        if not base:
            return
        encoded_rel = "/".join(urllib.parse.quote(seg, safe="") for seg in item.rel_path.split("/"))
        url = f"{base}/minimax_api/comfyui/output_media/{encoded_rel}"
        save_name = "comfy_" + Path(item.filename).name
        dst = get_local_save_dir() / save_name
        self.status_message = tr(
            f"正在从云端 ComfyUI 回传成片 {item.filename}...",
            f"Pulling output media {item.filename} from cloud ComfyUI...",
        )
        self.state_changed.emit()

        def worker() -> None:
            try:
                r = self._admin_request("GET", url, timeout=180)
                if r.status_code == 200 and r.content:
                    dst.write_bytes(r.content)

                    def on_saved() -> None:
                        self.status_message = tr(
                            f"已回传保存至本地：{dst.name}",
                            f"Saved locally: {dst.name}",
                        )
                        self.refresh_local_media_gallery(auto_select_first=False)
                        self.select_local_media(dst, auto_play=True)
                        self.state_changed.emit()

                    self._dispatch_ui(on_saved)
                else:
                    code = r.status_code
                    self._dispatch_ui(
                        lambda: self._set_status_and_log(
                            tr(f"回传成片失败 (HTTP {code})", f"Failed to pull output media (HTTP {code})")
                        )
                    )
            except Exception as exc:
                self._dispatch_ui(
                    lambda: self._set_status_and_log(
                        tr(f"回传成片异常：{exc}", f"Error pulling output media: {exc}")
                    )
                )

        threading.Thread(target=worker, daemon=True).start()

    def start_open_tool(self, tool_id: str, force_restart: bool = False) -> Tuple[bool, str]:
        base = self.normalized_base_url
        if not self.is_connected or not base or self.is_releasing_colab:
            msg = tr("请先连接或唤醒 Colab 云端实例。", "Please connect or wake a Colab cloud runtime first.")
            self.status_message = msg
            self.state_changed.emit()
            return False, msg

        req_epoch = self._runtime_epoch
        spec = next((t for t in self.custom_open_tools if t.get("id") == tool_id), None)
        if not spec:
            return False, tr("未找到对应工具配置", "Open tool config not found")

        with self._state_lock:
            self.open_tools_runtime[tool_id] = {
                "id": tool_id,
                "name": spec.get("name") or tool_id,
                "template_id": spec.get("template_id") or "custom",
                "status": "starting",
                "message": tr("正在向云端发送启动指令...", "Sending launch request to cloud..."),
                "local_url": "",
                "logs": [],
            }
            self.status_message = tr(
                f"正在云端启动开源工具「{spec.get('name')}」...",
                f"Starting open tool '{spec.get('name')}' on cloud...",
            )
        self.state_changed.emit()

        payload = {
            "id": tool_id,
            "name": str(spec.get("name") or tool_id),
            "template_id": str(spec.get("template_id") or "custom"),
            "command": str(spec.get("command") or ""),
            "port": int(spec.get("port") or 7860),
            "workdir": str(spec.get("workdir") or ""),
            "drive_dir": str(spec.get("drive_dir") or ""),
            "repo_url": str(spec.get("repo_url") or ""),
            "force_restart": bool(force_restart),
        }

        def worker() -> None:
            try:
                r = self._admin_request("POST", f"{base}/minimax_api/tools/start", json=payload, timeout=30)
                if self._is_stale_runtime_callback(req_epoch, base):
                    return
                if r.status_code == 200:
                    data = r.json()
                    self._dispatch_ui(
                        lambda d=data, ep=req_epoch, rb=base: self._apply_status_response(
                            d, update_status_msg=True, expected_epoch=ep, expected_base=rb
                        )
                    )
                for _ in range(120):
                    time.sleep(1.5)
                    if self._is_stale_runtime_callback(req_epoch, base):
                        break
                    sr = self._admin_request(
                        "GET",
                        f"{base}/minimax_api/status",
                        params={"model_id": self.selected_model_id},
                        timeout=22,
                    )
                    if self._is_stale_runtime_callback(req_epoch, base) or sr.status_code != 200:
                        break
                    sdata = sr.json()
                    self._dispatch_ui(
                        lambda sd=sdata, ep=req_epoch, rb=base: self._apply_status_response(
                            sd, update_status_msg=False, expected_epoch=ep, expected_base=rb
                        )
                    )
                    tool_rt = (sdata.get("open_tools") or {}).get(tool_id) or {}
                    st_val = str(tool_rt.get("status") or "")
                    if st_val in ("running", "error", "stopped"):
                        break
            except Exception as exc:
                err_msg = tr(f"启动工具 {spec.get('name')} 异常：{exc}", f"Error starting {spec.get('name')}: {exc}")

                def on_err() -> None:
                    if self._is_stale_runtime_callback(req_epoch, base):
                        return
                    cur = dict(self.open_tools_runtime.get(tool_id) or {})
                    cur.update({"id": tool_id, "status": "error", "message": err_msg})
                    self.open_tools_runtime[tool_id] = cur
                    self._set_status_and_log(err_msg)

                self._dispatch_ui(on_err)

        threading.Thread(target=worker, daemon=True).start()
        return True, tr("已发送启动指令", "Launch requested")

    def stop_open_tool(self, tool_id: str) -> None:
        base = self.normalized_base_url
        if not base or self.is_releasing_colab:
            return
        req_epoch = self._runtime_epoch
        self._open_tools_proxy.stop_tool(tool_id)
        self.status_message = tr("正在停止云端工具进程...", "Stopping open tool on cloud...")
        self.state_changed.emit()

        def worker() -> None:
            try:
                r = self._admin_request("POST", f"{base}/minimax_api/tools/stop", json={"id": tool_id}, timeout=25)
                if r.status_code == 200:
                    data = r.json()
                    self._dispatch_ui(
                        lambda d=data, ep=req_epoch, rb=base: self._apply_status_response(
                            d, update_status_msg=True, expected_epoch=ep, expected_base=rb
                        )
                    )
            except Exception as exc:
                self._dispatch_ui(
                    lambda: None if self._is_stale_runtime_callback(req_epoch, base) else self._set_status_and_log(
                        tr(f"停止工具异常：{exc}", f"Error stopping open tool: {exc}")
                    )
                )

        threading.Thread(target=worker, daemon=True).start()

    def fetch_open_tools(self, category: str = "all", query: str = "") -> List[Dict[str, Any]]:
        """Retrieve curated open-source tools and live HuggingFace Spaces matching query."""
        from windows_app.open_tools_catalog import search_open_tools

        return search_open_tools(query=query, category=category, hf_token=self.hf_token.strip())

    def inspect_open_tool(self, source: str) -> Optional[Dict[str, Any]]:
        """Inspect a HuggingFace Space or GitHub repository URL into an open-tool spec."""
        from windows_app.open_tools_catalog import inspect_open_tool_source

        return inspect_open_tool_source(source=source, hf_token=self.hf_token.strip())
