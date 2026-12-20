"""
Core ViewModel (OmniHubViewModel) for the OmniHub Windows Client.
Handles settings persistence, asynchronous HTTP calls to Colab (/minimax_api/*),
headless colab_bridge.py subprocess orchestration (with CREATE_NO_WINDOW on Windows),
2.5s telemetry & keepalive watchdog loop, job polling, and local media management.
"""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import json
import os
import queue
import re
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
    TrashMediaItem,
    build_default_comfy_preset_packs,
    format_duration,
    get_app_config_dir,
    get_default_local_save_dir,
    get_lang,
    get_legacy_media_dirs,
    get_local_save_dir,
    is_en,
    localize_server_text,
    mask_email_display,
    mask_url_display,
    open_path_in_os,
    resolve_resource_path,
    set_custom_local_save_dir,
    set_lang,
    snap_video_frames,
    strip_emoji,
    tr,
)
from .i18n import VALID_LANG_CODES, _lookup_exact, normalize_lang

WIN_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
IMAGE_MEDIA_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_MEDIA_EXTS = {".mp4", ".mov", ".webm"}
AUDIO_MEDIA_EXTS = {".wav", ".mp3", ".flac", ".m4a", ".ogg"}
ALL_MEDIA_EXTS = IMAGE_MEDIA_EXTS | VIDEO_MEDIA_EXTS | AUDIO_MEDIA_EXTS


from windows_app.claude_setup import (
    apply_claude_user_settings,
    build_claude_env_vars,
    detect_claude_cli,
    detect_claude_desktop,
    has_claude_settings_backup,
    launch_claude_code_terminal,
    open_claude_desktop_app,
    probe_local_gateway_e2e,
    restore_claude_user_settings,
)
from windows_app.agent_workbench import AgentWorkbenchManager
from windows_app import ai_studio_client
from windows_app.comfy_proxy import LocalComfyProxyServer, OpenToolsProxyPool
from windows_app.flow_archive import FlowArchiveManager
from windows_app.local_gateway import LocalGatewayServer
from windows_app.notebook_store import NotebookStore
from windows_app.security import (
    check_windows_hello_available,
    hash_app_passcode,
    is_dpapi_protected,
    protect_secret_text,
    unprotect_secret_text,
    verify_app_passcode,
    verify_with_windows_hello,
)
from windows_app.scheduler import (
    GmailConfig,
    PollingConfig,
    TaskCenterEngine,
    WavePollingController,
    send_gmail_message,
)
from windows_app.viewmodel_services import ViewModelServicesMixin


class _AdminSession(requests.Session):
    """Validate the prepared destination before each send, including redirects."""

    def __init__(self, base_url: str):
        super().__init__()
        self.origin = self._https_origin(requests.Request("GET", base_url).prepare().url)

    @staticmethod
    def _https_origin(url: str):
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username is not None:
            raise requests.exceptions.InvalidURL("Management requests require an HTTPS origin")
        return parsed.hostname, 443 if parsed.port is None else parsed.port

    def send(self, request, **kwargs):
        if self._https_origin(request.url) != self.origin:
            raise requests.exceptions.InvalidURL("Management request left the connected HTTPS origin")
        return super().send(request, **kwargs)


THEME_CHOICES = ("sky-light", "midnight-dark", "vercel-mono", "warm-paper")


class PureSignal:
    """Thread-safe pure-Python signal compatible with .connect/.disconnect/.emit."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._listeners: List[Callable[..., Any]] = []

    def connect(self, fn: Callable[..., Any]) -> None:
        with self._lock:
            if fn not in self._listeners:
                self._listeners.append(fn)

    def disconnect(self, fn: Callable[..., Any]) -> None:
        with self._lock:
            self._listeners = [cb for cb in self._listeners if cb is not fn]

    def emit(self, *args: Any) -> None:
        with self._lock:
            cbs = list(self._listeners)
        for cb in cbs:
            try:
                cb(*args)
            except Exception:
                pass


class PureIntervalTimer:
    """Daemon thread interval timer matching QTimer.setInterval/timeout.connect/start/stop."""

    def __init__(self, interval_ms: int = 1000) -> None:
        self._interval_s = max(0.05, interval_ms / 1000.0)
        self.timeout = PureSignal()
        self._stop_ev = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._dispatch: Optional[Callable[[Callable[[], None]], None]] = None

    def setInterval(self, ms: int) -> None:
        self._interval_s = max(0.05, ms / 1000.0)

    def set_dispatcher(self, fn: Callable[[Callable[[], None]], None]) -> None:
        self._dispatch = fn

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_ev.clear()
            t = threading.Thread(target=self._run, daemon=True)
            self._thread = t
            t.start()

    def stop(self) -> None:
        with self._lock:
            self._stop_ev.set()

    def _run(self) -> None:
        while not self._stop_ev.wait(self._interval_s):
            if self._dispatch is not None:
                self._dispatch(self.timeout.emit)
            else:
                self.timeout.emit()


def _maybe_create_qt_dispatcher():
    """Return a Qt main-thread callback helper only when a QApplication is active."""
    try:
        from PySide6.QtCore import QObject, Signal
        from PySide6.QtWidgets import QApplication

        if QApplication.instance() is None:
            return None

        class _QtBridge(QObject):
            _sig = Signal(object)

            def __init__(self):
                super().__init__()
                self._sig.connect(self._run)

            def _run(self, fn: object) -> None:
                if callable(fn):
                    fn()

            def dispatch(self, fn: Callable[[], None]) -> None:
                self._sig.emit(fn)

        return _QtBridge()
    except Exception:
        return None


class OmniHubViewModel(ViewModelServicesMixin):
    """Central state & async controller (pure Python, optionally bridged to Qt when active)."""

    def __init__(self, parent: Optional[Any] = None):
        super().__init__()
        self._state_lock = threading.RLock()
        self._qt_bridge = _maybe_create_qt_dispatcher()
        self._ui_queue: "queue.Queue[Optional[Callable[[], None]]]" = queue.Queue()
        self._ui_stop = threading.Event()
        self._ui_worker: Optional[threading.Thread] = None
        if self._qt_bridge is None:
            self._ui_worker = threading.Thread(target=self._ui_dispatch_loop, daemon=True)
            self._ui_worker.start()

        self.state_changed = PureSignal()
        self.telemetry_changed = PureSignal()
        self.console_changed = PureSignal()
        self.chat_changed = PureSignal()
        self.media_list_changed = PureSignal()
        self.media_selected = PureSignal()  # (Path | None, elapsed: float | None, auto_play: bool)
        self.theme_changed = PureSignal()
        self.language_changed = PureSignal()

        self._config_path = get_app_config_dir() / "settings.json"
        self._settings = self._load_settings_file()

        saved_media_dir = str(self._settings.get("localMediaDir", "") or "").strip()
        set_custom_local_save_dir(saved_media_dir or None)

        # ── Language Setting (Default: Simplified Chinese "zh", supports 7 languages) ──
        from windows_app.i18n import normalize_lang

        self.language: str = normalize_lang(self._settings.get("language", "zh"))
        set_lang(self.language)

        # ── Persisted Theme & Settings (Default: Fresh Sky Blue "sky-light") ──
        raw_theme = str(self._settings.get("themeId", "")).strip()
        if raw_theme in THEME_CHOICES:
            self.theme_id: str = raw_theme
        else:
            self.theme_id = "midnight-dark" if bool(self._settings.get("darkMode", False)) else "sky-light"
        self.dark_mode: bool = self.theme_id == "midnight-dark"
        self.mask_server_url: bool = bool(self._settings.get("maskServerURL", False))
        self.colab_server_url: str = str(self._settings.get("colabServerURL", ""))
        self.wake_gpu_choice: str = str(self._settings.get("wakeGPUChoiceV2", "G4"))
        if self.wake_gpu_choice not in {"G4", "H100", "A100", "L4", "T4"}:
            self.wake_gpu_choice = "G4"
        self.total_budget_cu: float = float(self._settings.get("totalBudgetCU", 2000.0))
        self.idle_timeout_minutes: int = int(self._settings.get("idleTimeoutMinutes", 30))
        if self.idle_timeout_minutes not in {0, 15, 30, 60}:
            self.idle_timeout_minutes = 30
        raw_ctx_map = self._settings.get("contextLengthKByModel") or {}
        self.context_length_k_by_model: Dict[str, int] = {
            str(k): int(v)
            for k, v in raw_ctx_map.items()
            if isinstance(v, (int, float))
        }
        self.context_length_k: int = max(4, min(256, int(self._settings.get("qwenContextLengthK", 32))))
        self.reasoning_effort: str = str(self._settings.get("reasoningEffort", "medium"))
        if self.reasoning_effort not in {"low", "medium", "high", "xhigh"}:
            self.reasoning_effort = "medium"
        self.api_key_enabled = True
        self.api_access_key: str = str(self._settings.get("apiAccessKey", "")).strip()
        if not self.api_access_key:
            self.api_access_key = "sk-colab-" + secrets.token_hex(10)
            self._save_setting("apiAccessKey", self.api_access_key)
        self.media_elapsed_map: Dict[str, float] = {
            str(k): float(v)
            for k, v in (self._settings.get("mediaElapsedSecondsMap") or {}).items()
            if isinstance(v, (int, float))
        }
        self.media_sort_order: List[str] = [
            str(x) for x in (self._settings.get("mediaSortOrder") or []) if isinstance(x, str) and x.strip()
        ]
        raw_trash = self._settings.get("mediaTrashMeta") or {}
        self.trash_meta_map: Dict[str, Dict[str, Any]] = {
            str(k): dict(v)
            for k, v in raw_trash.items()
            if isinstance(v, dict)
        }
        raw_lib_meta = self._settings.get("mediaLibraryMeta") or {}
        self.media_meta_map: Dict[str, Dict[str, Any]] = {
            str(k): dict(v)
            for k, v in raw_lib_meta.items()
            if isinstance(v, dict)
        }
        raw_cols = self._settings.get("mediaLibraryCollections") or []
        self.media_collections: List[Dict[str, Any]] = [
            {
                "id": str(c.get("id") or ""),
                "name": str(c.get("name") or ""),
                "created_ts": float(c.get("created_ts") or 0.0),
            }
            for c in raw_cols
            if isinstance(c, dict) and str(c.get("id") or "").strip() and str(c.get("name") or "").strip()
        ]
        raw_projs = self._settings.get("mediaProjects") or []
        self.media_projects: List[Dict[str, Any]] = [
            {
                "id": str(p.get("id") or ""),
                "name": str(p.get("name") or ""),
                "archive_dir": str(p.get("archive_dir") or "").strip(),
                "created_ts": float(p.get("created_ts") or 0.0),
                "updated_ts": float(p.get("updated_ts") or p.get("created_ts") or 0.0),
            }
            for p in raw_projs
            if isinstance(p, dict) and str(p.get("id") or "").strip() and str(p.get("name") or "").strip()
        ]
        if not any(p["id"] == "proj_default" for p in self.media_projects):
            now_ts = time.time()
            self.media_projects.insert(
                0,
                {
                    "id": "proj_default",
                    "name": tr("默认创作项目", "Default Project"),
                    "archive_dir": "",
                    "created_ts": now_ts,
                    "updated_ts": now_ts,
                },
            )
        saved_proj_id = str(self._settings.get("activeMediaProjectId") or "proj_default").strip()
        valid_proj_ids = {p["id"] for p in self.media_projects}
        self.active_media_project_id: str = saved_proj_id if saved_proj_id in valid_proj_ids else "proj_default"
        raw_ai_key = str(self._settings.get("aiStudioApiKey") or "").strip()
        self.ai_studio_api_key: str = unprotect_secret_text(raw_ai_key).strip()
        if raw_ai_key and not is_dpapi_protected(raw_ai_key) and sys.platform == "win32":
            self._save_setting("aiStudioApiKey", protect_secret_text(self.ai_studio_api_key))
        self.ai_studio_test_busy: bool = False
        self.ai_studio_test_ok: Optional[bool] = None
        self.ai_studio_test_message: str = ""
        self._research_cancel_flags: Dict[str, bool] = {}
        self.notebook_store = NotebookStore(
            self.get_local_research_dir(),
            on_change=lambda: self.state_changed.emit(),
            on_log=lambda m: self.append_console_line(m),
        )
        raw_research = self._settings.get("researchTasks") or []
        self.research_tasks: List[Dict[str, Any]] = []
        for rt in raw_research:
            if not isinstance(rt, dict) or not str(rt.get("id") or "").strip():
                continue
            item = dict(rt)
            if item.get("status") == "running":
                item["status"] = "failed"
                item["step_text"] = tr("应用重启前任务已中断", "Interrupted on restart")
                item["error"] = item.get("error") or tr("上次退出前任务未完成", "Task interrupted before app exit")
            self.research_tasks.append(item)
        self.research_tasks = self.research_tasks[:40]
        raw_tools = self._settings.get("customOpenTools") or []
        self.custom_open_tools: List[Dict[str, Any]] = [
            {
                "id": str(t.get("id") or ""),
                "name": str(t.get("name") or ""),
                "template_id": str(t.get("template_id") or "custom"),
                "command": str(t.get("command") or ""),
                "port": int(t.get("port") or 7861),
                "workdir": str(t.get("workdir") or ""),
                "drive_dir": str(t.get("drive_dir") or ""),
                "repo_url": str(t.get("repo_url") or "").strip(),
            }
            for t in raw_tools
            if isinstance(t, dict) and str(t.get("id") or "").strip() and str(t.get("name") or "").strip()
        ]
        self.has_seen_onboarding: bool = bool(self._settings.get("hasSeenOnboardingGuide_v1", False))
        self.combined_chart_mode: bool = bool(self._settings.get("combinedTelemetryChartMode", False))
        raw_hf_token = str(self._settings.get("hfToken", ""))
        self.hf_token: str = unprotect_secret_text(raw_hf_token).strip()
        if raw_hf_token and not is_dpapi_protected(raw_hf_token) and sys.platform == "win32":
            self._save_setting("hfToken", protect_secret_text(self.hf_token))

        # ── Local Fixed-Port Gateway & Claude Code Integration ──
        self.local_gateway_enabled: bool = bool(self._settings.get("localGatewayEnabled", True))
        self.local_gateway_port: int = max(1024, min(65535, int(self._settings.get("localGatewayPort", 18090))))
        self.sse_keepalive_enabled: bool = bool(self._settings.get("sseKeepaliveEnabled", True))
        self.sse_keepalive_interval_sec: int = max(
            5, min(60, int(self._settings.get("sseKeepaliveIntervalSec", 10)))
        )
        saved_proj = str(self._settings.get("claudeProjectDir", "")).strip()
        self.claude_project_dir: str = saved_proj if (saved_proj and os.path.isdir(saved_proj)) else os.getcwd()
        self.model_category_filter: str = "all"
        raw_nb_engine = str(self._settings.get("researchNotebookEngine") or "google_notebooklm").strip()
        self.research_notebook_engine: str = (
            raw_nb_engine if raw_nb_engine in ("google_notebooklm", "omnihub_notebook") else "google_notebooklm"
        )
        self.embedded_notebooklm_supported: bool = False
        raw_agent_mode = str(self._settings.get("agentWorkbenchMode") or "claude_code").strip()
        self.agent_workbench_mode: str = (
            raw_agent_mode if raw_agent_mode in ("claude_code", "google_aistudio") else "claude_code"
        )
        self.embedded_aistudio_supported: bool = False
        self.embedded_flow_supported: bool = False
        self.flow_auto_capture_video: bool = bool(self._settings.get("flowAutoCaptureVideo", True))
        self.flow_intercept_downloads: bool = bool(self._settings.get("flowInterceptDownloads", True))
        self.flow_download_threads: int = max(1, min(8, int(self._settings.get("flowDownloadThreads", 4) or 4)))
        self.flow_archive_dir: str = str(self._settings.get("flowArchiveDir", "") or "").strip()
        self.flow_archive_manager = FlowArchiveManager(
            resolve_target_dir=lambda pid: self.resolve_flow_archive_dir(pid, create=True),
            get_active_project_id=lambda: self.active_media_project_id or "proj_default",
            get_config=lambda: {
                "auto_capture_video": self.flow_auto_capture_video,
                "intercept_downloads": self.flow_intercept_downloads,
                "download_threads": self.flow_download_threads,
            },
            on_archived=self.register_flow_archived_media,
            on_status_changed=lambda: self.state_changed.emit(),
            log_fn=self.append_console_line,
        )
        self.active_nav_page: str = "cloud_models"  # "cloud_models" | "task_center" | "media_studio" | "comfyui"

        # ── Polling, Gmail Notification & Task Center ──
        self.polling_config: PollingConfig = PollingConfig.from_dict(
            self._settings.get("pollingConfig") or {}
        )
        raw_gmail_cfg = dict(self._settings.get("gmailConfig") or {})
        raw_gmail_pwd = str(raw_gmail_cfg.get("app_password") or "")
        if raw_gmail_pwd:
            dec_pwd = unprotect_secret_text(raw_gmail_pwd)
            raw_gmail_cfg["app_password"] = dec_pwd
            if not is_dpapi_protected(raw_gmail_pwd) and sys.platform == "win32":
                migrated_gmail = dict(raw_gmail_cfg)
                migrated_gmail["app_password"] = protect_secret_text(dec_pwd)
                self._save_setting("gmailConfig", migrated_gmail)
        self.gmail_config: GmailConfig = GmailConfig.from_dict(raw_gmail_cfg)

        # ── App Lock & Local Access Protection ──
        self.app_lock_enabled: bool = bool(self._settings.get("appLockEnabled", False))
        self.app_lock_pass_hash: str = str(self._settings.get("appLockPassHash") or "").strip()
        raw_unlock_method = str(self._settings.get("appLockUnlockMethod") or "passcode").strip()
        self.app_lock_unlock_method: str = (
            raw_unlock_method if raw_unlock_method in ("passcode", "windows_hello") else "passcode"
        )
        raw_auto_lock = int(self._settings.get("appLockAutoLockMinutes", 15) or 0)
        self.app_lock_auto_lock_minutes: int = raw_auto_lock if raw_auto_lock in (0, 5, 15, 30, 60) else 15
        self.app_locked: bool = self._compute_app_lock_active()
        self._app_lock_hide_callback: Optional[Callable[[], None]] = None
        self._webview_wipe_callback: Optional[Callable[[], None]] = None
        raw_vp = str(self._settings.get("vramPolicy") or "exclusive")
        self.vram_policy: str = raw_vp if raw_vp in {"exclusive", "coexist", "idle_reclaim"} else "exclusive"
        self.idle_reclaim_minutes: int = max(3, min(180, int(self._settings.get("idleReclaimMinutes", 15))))
        self._last_model_activity_ts: float = time.time()
        self.polling_controller = WavePollingController(self)
        self.task_engine = TaskCenterEngine(self)
        self.desktop_notify_enabled: bool = bool(self._settings.get("desktopNotifyEnabled", True))
        self.drive_backup_models: bool = bool(self._settings.get("driveBackupModels", True))
        self.manual_auth_required: bool = False
        self.last_connection_event: Dict[str, Any] = {}

        self.claude_cli_installed: bool = False
        self.claude_cli_version: str = ""
        self.claude_cli_path: str = ""
        self.claude_desktop_installed: bool = False
        self.claude_desktop_path: str = ""
        self.claude_settings_has_backup: bool = has_claude_settings_backup()

        self.local_gateway_running: bool = False
        self.local_gateway_error: str = ""
        self.local_gateway_forwarded: int = 0
        self.gateway_probe_busy: bool = False
        self.gateway_probe_ok: Optional[bool] = None
        self.gateway_probe_message_zh: str = ""
        self.gateway_probe_message_en: str = ""
        self._local_gateway = LocalGatewayServer(
            state_provider=self._get_local_gateway_state,
            on_activity=self._on_local_gateway_activity,
            on_upstream_disconnect=self._on_gateway_upstream_disconnect,
        )
        self._comfy_proxy = LocalComfyProxyServer(state_provider=self._get_comfy_proxy_state)
        self._open_tools_proxy = OpenToolsProxyPool(state_provider=self._get_comfy_proxy_state, start_port=18190)
        self.open_tools_runtime: Dict[str, Dict[str, Any]] = {}
        self.agent_workbench = AgentWorkbenchManager(vm=self)

        # ── Account & Headless Colab Bridge State ──
        self.cli_logged_in: bool = False
        self.account_email: str = ""
        self.official_cu_balance: Optional[float] = None
        self.official_burn_rate: Optional[float] = None
        self.active_vm_count: int = 0
        self.active_sessions: List[Dict[str, str]] = []
        self.show_oauth_code_input: bool = False
        self.is_waking_colab: bool = False
        self.is_releasing_colab: bool = False
        self._auth_busy: bool = False
        self.keepalive_proxy_ws_connected: bool = False
        self._keepalive_daemon_lock = threading.RLock()
        self._keepalive_daemon_proc: Optional[subprocess.Popen[str]] = None
        self._keepalive_daemon_starting: bool = False
        self.orphan_guard_active: bool = False
        self.orphan_guard_deadline_ts: float = 0.0
        self.orphan_guard_gpu: str = ""
        self.orphan_guard_reason: str = ""
        self.orphan_guard_event_ts: float = 0.0
        self._orphan_guard_suppressed_until: float = 0.0

        # ── Remote Runtime & Telemetry State ──
        self.is_connected: bool = False
        self.gpu_name: str = tr("尚未连接云端 GPU", "Cloud GPU Not Connected")
        self.vram_used_gb: float = 0.0
        self.vram_total_gb: float = 0.0
        self.vram_free_gb: float = 0.0
        self.ram_used_gb: float = 0.0
        self.ram_total_gb: float = 0.0
        self.ram_free_gb: float = 0.0
        self.disk_used_gb: float = 0.0
        self.disk_total_gb: float = 0.0
        self.disk_free_gb: float = 0.0
        self.shm_total_gb: float = 0.0
        self.shm_free_gb: float = 0.0
        self.drive_total_gb: float = 0.0
        self.drive_free_gb: float = 0.0
        self.drive_persisted: bool = False
        self.drive_backup_pending_count: int = 0
        self.drive_backup_completed_count: int = 0
        self.drive_backup_total_count: int = 0
        self.drive_backup_current_file: str = ""
        self.drive_backup_paused_reason: str = ""
        self.drive_config_ready: bool = False
        self.drive_config_mode: str = "unconfigured"
        self.drive_client_id_masked: str = ""
        self.drive_auth_busy: bool = False
        self.drive_auth_message: str = ""
        self.drive_auth_error: str = ""

        self.vram_history_pct: List[float] = []
        self.ram_history_pct: List[float] = []
        self.disk_history_pct: List[float] = []
        self._last_telemetry_sample_ts: float = 0.0

        self.uptime_seconds: int = 0
        self.cu_burn_rate_per_hour: float = 0.0
        self.session_cu_used: float = 0.0
        self.idle_remaining_seconds: int = 1800
        self.api_request_count: int = 0

        self._consecutive_status_failures: int = 0
        self._status_check_inflight: bool = False
        self._runtime_epoch: int = 0
        self._remote_context_synced: bool = False
        self._remote_idle_synced: bool = False
        self._remote_vram_policy_synced: bool = False
        self._remote_storage_policy_synced: bool = False
        self._remote_api_key_synced: bool = False
        self._remote_supports_model_idle: bool = False
        self._remote_model_idle_seconds: Optional[int] = None
        self._auto_synced_custom_models: set[str] = set()

        # ── Model Selection, Weights & VRAM State ──
        self.custom_models: List[OpenModelSpec] = []
        self._load_persisted_custom_models()
        self.selected_model_id: str = "minimax_h3"
        self.task_mode_id: str = "fl2va"
        self.selected_precision: str = "bf16"
        self.selected_offload: str = "disk"

        self.model_files: List[ModelFileItem] = [f.clone() for f in MODEL_SPEC_MAP["minimax_h3"].default_files]
        self.downloaded_count: int = 0
        self.total_count: int = len(self.model_files)
        self.all_downloaded: bool = False
        self.total_size_gb: float = 0.0
        self.is_downloading_weights: bool = False
        self.is_verifying_weights: bool = False
        self.is_loading_model: bool = False
        self.downloading_model_id: str = ""
        self.loading_model_id: str = ""
        self.model_task_progress: float = 0.0
        self.model_action_error: str = ""
        self._model_files_cache: Dict[str, Dict[str, Any]] = {}

        self.loaded_model_ids: List[str] = []
        self.loaded_models_detail: List[LoadedModelSummary] = []
        self.loaded_context_length: int = 32768
        self.current_model_name: str = ""

        # ── Generation & Sampling State ──
        self.visual_prompt: str = ""
        self.soundscape_prompt: str = ""
        self.music_prompt: str = ""
        self.negative_prompt: str = ""

        self.selected_video_res: ResolutionOption = VIDEO_RESOLUTIONS[0]
        self.selected_image_res: ResolutionOption = IMAGE_RESOLUTIONS[0]
        self.num_frames: int = 124
        self.inference_steps: int = 35
        self.seed: int = 42
        self.randomize_seed: bool = True
        self.batch_count: int = 1
        self.denoising_strength: float = 0.70

        self.enable_thinking: bool = True
        self.max_new_tokens: int = 16384
        self.temperature: float = 1.0
        self.top_p: float = 0.95
        self.presence_penalty: float = 0.0

        # ── Audio Generation State ──
        self.audio_duration: float = 15.0
        self.audio_lyrics: str = ""
        self.audio_voice: str = "Vivian"
        self.audio_gemini_model: str = self._load_audio_gemini_model()
        self.gemini_tts_usage: Dict[str, Any] = self._load_gemini_tts_usage()
        self.audio_gemini_voice: str = "Kore"
        self.active_gemini_custom_voice_id: str = ""
        self.gemini_custom_voices: List[Dict[str, str]] = self._load_gemini_custom_voices()
        self.audio_language: str = "Auto"
        self.audio_instruct: str = ""
        self.audio_ref_text: str = ""
        self.audio_cfg_scale: float = 4.5
        self.audio_exaggeration: float = 0.5
        self.audio_pace_cfg: float = 0.5
        self.clone_voice_presets: List[Dict[str, Any]] = self._load_clone_voice_presets()
        self.active_clone_voice_id: str = self._load_active_clone_voice_id()

        self.is_generating: bool = False
        self.progress_value: float = 0.0
        self.current_job_elapsed: float = 0.0
        self._job_start_local_ts: float = 0.0
        self._active_generation_token: str = ""

        # ── ComfyUI State ──
        self.comfy_running: bool = False
        self.comfy_starting: bool = False
        self.comfy_syncing_drive: bool = False
        self.comfy_downloading_weight: bool = False
        self.comfy_installing_pack_id: str = ""
        self.comfy_progress: float = 0.0
        self.comfy_status_message: str = tr("云端 ComfyUI 尚未启动", "Cloud ComfyUI not started")
        self.comfy_public_url: str = ""
        self.comfy_queue_running: int = 0
        self.comfy_queue_pending: int = 0
        self.comfy_persistence_label: str = tr("Google Drive 自动软链持久化", "Google Drive Auto-Symlink Persistence")
        self.comfy_custom_nodes_count: int = 0
        self.comfy_models_count: int = 0
        self.comfy_workflows_count: int = 0
        self.comfy_unload_others_on_start: bool = False
        self.comfy_recent_outputs: List[ComfyOutputMediaItem] = []
        self.comfy_preset_packs: List[ComfyPresetPackItem] = build_default_comfy_preset_packs()

        # ── Chat, Logs & Local Gallery ──
        self.chat_history: List[ChatTurnItem] = []
        self.status_message: str = tr(
            "就绪：请先绑定 Google 账号并唤醒 G4 实例，或粘贴已有隧道链接连接。",
            "Ready: Bind your Google account and wake a G4 runtime, or paste an existing tunnel URL.",
        )
        _plat_label = "Windows" if sys.platform == "win32" else ("macOS" if sys.platform == "darwin" else "Linux")
        self.live_console_lines: List[str] = [
            self._format_console_line(
                tr(f"OmniHub {_plat_label} 工作台已就绪。", f"OmniHub {_plat_label} Studio is ready.")
            ),
            self._format_console_line(
                tr(
                    f"本地成片自动保存目录: {get_local_save_dir()}",
                    f"Local media auto-save folder: {get_local_save_dir()}",
                )
            ),
        ]
        self._remote_progress_lines: List[str] = []
        self._last_remote_history_raw: List[str] = []
        self.local_media_items: List[LocalMediaItem] = []
        self.trash_media_items: List[TrashMediaItem] = []
        self.current_media_path: Optional[Path] = None

        # ── Window Close Confirmation State ──
        self.close_prompt_open: bool = False
        self.close_prompt_blocked: bool = False
        self.close_prompt_gpu_items: List[str] = []
        self.close_prompt_task_items: List[str] = []
        self._window_closer: Optional[Callable[[], None]] = None
        self._window_minimizer: Optional[Callable[[], None]] = None
        self._window_hwnd_provider: Optional[Callable[[], int]] = None

        # ── Timers ──
        self._tick_counter: int = 0
        self._bg_timer = PureIntervalTimer(2500)
        self._bg_timer.set_dispatcher(self._dispatch_ui)
        self._bg_timer.timeout.connect(self._on_background_tick)

        self._elapsed_timer = PureIntervalTimer(200)
        self._elapsed_timer.set_dispatcher(self._dispatch_ui)
        self._elapsed_timer.timeout.connect(self._on_elapsed_tick)

    # ─── Initialization & Lifecycle ──────────────────────────────────────────

    def start(self) -> None:
        self._comfy_proxy.start(preferred_port=18188)
        if self.local_gateway_enabled:
            self.start_local_gateway(silent=True)
        self.refresh_claude_environment()
        self.refresh_local_media_gallery(auto_select_first=True)
        self.refresh_official_colab_account_usage()
        self.refresh_drive_config_status()
        if self.normalized_base_url:
            self.check_colab_status(silent=True)
        self._bg_timer.start()

    def shutdown(self) -> None:
        try:
            self.polling_controller.stop()
        except Exception:
            pass
        try:
            self.stop_keepalive_daemon()
        except Exception:
            pass
        try:
            self.agent_workbench.shutdown()
        except Exception:
            pass
        try:
            self.flow_archive_manager.shutdown()
        except Exception:
            pass
        try:
            self._bg_timer.stop()
        except Exception:
            pass
        try:
            self._elapsed_timer.stop()
        except Exception:
            pass
        self._ui_stop.set()
        try:
            self._ui_queue.put_nowait(None)
        except Exception:
            pass
        self._local_gateway.stop()
        self.local_gateway_running = False
        self._comfy_proxy.stop()
        self._open_tools_proxy.stop_all()

    def set_window_control_callbacks(
        self,
        closer: Optional[Callable[[], None]] = None,
        minimizer: Optional[Callable[[], None]] = None,
        hwnd_provider: Optional[Callable[[], int]] = None,
    ) -> None:
        self._window_closer = closer
        self._window_minimizer = minimizer
        if hwnd_provider is not None:
            self._window_hwnd_provider = hwnd_provider

    def _resolve_window_hwnd(self) -> int:
        provider = self._window_hwnd_provider
        if provider is None:
            return 0
        try:
            return int(provider() or 0)
        except Exception:
            return 0

    def inspect_close_blockers(self) -> Dict[str, Any]:
        """Collect any active cloud GPU connections/VMs and running tasks before closing."""
        gpu_items: List[str] = []
        task_items: List[str] = []

        if self.is_connected:
            gpu_items.append(
                tr(
                    f"云端 GPU 实例仍在线（{self.gpu_name}）",
                    f"Cloud GPU runtime is still connected ({self.gpu_name})",
                )
            )
        elif self.active_vm_count > 0 or self.active_sessions:
            vm_cnt = max(self.active_vm_count, len(self.active_sessions))
            gpu_items.append(
                tr(
                    f"Google 账号下仍有 {vm_cnt} 台活跃云端实例正在计费",
                    f"{vm_cnt} active cloud VM(s) still billing under your account",
                )
            )

        if self.is_waking_colab:
            gpu_items.append(tr("正在唤醒并部署云端 GPU 实例", "Waking & deploying cloud GPU runtime"))
        if self.polling_controller.active:
            gpu_items.append(tr("智能抢卡轮询仍在运行中", "Smart GPU polling is still running"))
        if self.is_releasing_colab:
            gpu_items.append(tr("正在释放云端 GPU 实例", "Releasing cloud GPU runtime"))

        if self.is_downloading_weights:
            action = tr("校验", "Verifying") if self.is_verifying_weights else tr("下载", "Downloading")
            task_items.append(
                tr(
                    f"正在{action}模型权重（{self.active_model_spec.name}）",
                    f"{action} model weights ({self.active_model_spec.name})",
                )
            )
        if self.is_loading_model:
            task_items.append(
                tr(
                    f"正在加载模型至 GPU 显存（{self.active_model_spec.name}）",
                    f"Loading model to GPU VRAM ({self.active_model_spec.name})",
                )
            )
        if self.is_generating:
            task_items.append(tr("正在执行云端生成 / 推理任务", "Cloud generation / inference task is running"))
        if self.drive_backup_pending_count > 0:
            task_items.append(
                tr(
                    f"仍有 {self.drive_backup_pending_count} 个模型分片正在后台同步至 Google Drive",
                    f"{self.drive_backup_pending_count} model shard(s) syncing to Google Drive",
                )
            )
        if self.comfy_starting:
            task_items.append(tr("ComfyUI 服务正在启动中", "ComfyUI is starting up"))
        elif self.comfy_running:
            task_items.append(tr("ComfyUI 云端服务仍在运行", "ComfyUI cloud service is running"))
        if self.comfy_downloading_weight:
            task_items.append(tr("ComfyUI 正在下载模型或扩展包", "ComfyUI weight/pack download in progress"))
        comfy_jobs = max(0, int(self.comfy_queue_running or 0)) + max(0, int(self.comfy_queue_pending or 0))
        if comfy_jobs > 0:
            task_items.append(
                tr(
                    f"ComfyUI 队列仍有 {comfy_jobs} 个正在执行/排队的任务",
                    f"{comfy_jobs} ComfyUI workflow job(s) running/queued",
                )
            )
        if getattr(self.task_engine, "_running_task_id", None):
            task_items.append(tr("任务中心有自动化任务正在执行", "Task Center job is currently running"))
        try:
            agent_snap = self.agent_workbench.snapshot()
            agent_active = int(agent_snap.get("running_count") or 0) + int(
                agent_snap.get("waiting_approval_count") or 0
            )
            if agent_active > 0:
                task_items.append(
                    tr(
                        f"AI 编程工作台仍有 {agent_active} 个运行中或待审批会话",
                        f"{agent_active} AI Agent session(s) running or awaiting approval",
                    )
                )
        except Exception:
            pass

        return {
            "blocked": bool(gpu_items or task_items),
            "gpu_items": gpu_items,
            "task_items": task_items,
        }

    def request_app_close(self) -> Dict[str, Any]:
        info = self.inspect_close_blockers()
        self.close_prompt_gpu_items = list(info["gpu_items"])
        self.close_prompt_task_items = list(info["task_items"])
        self.close_prompt_blocked = bool(info["blocked"])
        self.close_prompt_open = True
        if info["blocked"]:
            joined = "；".join(info["gpu_items"] + info["task_items"])
            self.append_console_line(
                tr(
                    f"[本机][关闭拦截] 检测到仍有任务或 GPU 连接未关闭：{joined}",
                    f"[Local][Close Blocked] Active tasks or GPU connections detected: {joined}",
                )
            )
        else:
            self.append_console_line(
                tr(
                    "[本机][关闭确认] 当前无运行中任务或 GPU 连接，等待选择关闭或最小化。",
                    "[Local][Close Prompt] No active tasks or GPU connections; awaiting close or minimize.",
                )
            )
        self.state_changed.emit()
        return info

    def dismiss_close_prompt(self) -> None:
        if not self.close_prompt_open:
            return
        self.close_prompt_open = False
        self.state_changed.emit()

    def confirm_app_close(self) -> Dict[str, Any]:
        info = self.inspect_close_blockers()
        if info["blocked"]:
            self.close_prompt_gpu_items = list(info["gpu_items"])
            self.close_prompt_task_items = list(info["task_items"])
            self.close_prompt_blocked = True
            self.close_prompt_open = True
            self.state_changed.emit()
            return {"ok": False, **info}
        self.close_prompt_open = False
        self.state_changed.emit()
        closer = self._window_closer
        if callable(closer):
            threading.Thread(target=closer, daemon=True).start()
        return {"ok": True, **info}

    def minimize_app_window(self) -> None:
        self.close_prompt_open = False
        self.state_changed.emit()
        minimizer = self._window_minimizer
        if callable(minimizer):
            minimizer()

    def _ui_dispatch_loop(self) -> None:
        while not self._ui_stop.is_set():
            try:
                fn = self._ui_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if fn is None:
                break
            try:
                with self._state_lock:
                    fn()
            except Exception:
                pass

    def _dispatch_ui(self, fn: Callable[[], None]) -> None:
        if self._qt_bridge is not None:
            self._qt_bridge.dispatch(fn)
        else:
            self._ui_queue.put(fn)

    # ─── Settings Helpers ────────────────────────────────────────────────────

    def _load_settings_file(self) -> dict:
        if self._config_path.exists():
            try:
                return json.loads(self._config_path.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    def _save_setting(self, key: str, value: Any) -> None:
        self._settings[key] = value
        try:
            self._config_path.parent.mkdir(parents=True, exist_ok=True)
            self._config_path.write_text(
                json.dumps(self._settings, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def set_theme_id(self, theme_id: str) -> None:
        target = theme_id if theme_id in THEME_CHOICES else "sky-light"
        if target == self.theme_id:
            return
        self.theme_id = target
        self.dark_mode = target == "midnight-dark"
        self._save_setting("themeId", self.theme_id)
        self._save_setting("darkMode", self.dark_mode)
        self.theme_changed.emit()

    def toggle_dark_mode(self) -> None:
        self.set_theme_id("sky-light" if self.dark_mode else "midnight-dark")

    def set_language(self, lang: str) -> None:
        from windows_app.i18n import normalize_lang

        target = normalize_lang(lang)
        if target == self.language and get_lang() == target:
            return
        self.language = target
        set_lang(self.language)
        self._save_setting("language", self.language)
        self._translate_default_runtime_strings()
        self.language_changed.emit()
        self.state_changed.emit()

    def toggle_language(self) -> None:
        self.set_language("zh" if self.language == "en" else "en")

    def _translate_default_runtime_strings(self) -> None:
        target_lang = normalize_lang(self.language)

        def swap(val: str, pairs: List[tuple[str, str]]) -> str:
            if not val:
                return val
            for zh_txt, en_txt in pairs:
                candidates = {zh_txt, en_txt}
                for code in VALID_LANG_CODES:
                    if code == "zh":
                        continue
                    hit = _lookup_exact(code, zh_txt, en_txt)
                    if hit:
                        candidates.add(hit)
                if val in candidates:
                    return tr(zh_txt, en_txt)
            return localize_server_text(val) if target_lang != "zh" else val

        self.gpu_name = swap(
            self.gpu_name,
            [("尚未连接云端 GPU", "Cloud GPU Not Connected")],
        )
        self.comfy_status_message = swap(
            self.comfy_status_message,
            [
                ("云端 ComfyUI 尚未启动", "Cloud ComfyUI not started"),
                (
                    "尚未启动（支持一键拉起 ComfyUI + Google Drive 自动软链持久化）",
                    "Not started (1-click ComfyUI + Google Drive symlink persistence)",
                ),
            ],
        )
        self.comfy_persistence_label = swap(
            self.comfy_persistence_label,
            [
                ("Google Drive 自动软链持久化", "Google Drive Auto-Symlink Persistence"),
                ("Google Drive 实时软链挂载", "Google Drive Live Symlink Mounted"),
                ("Google Drive 云盘自动持久化", "Google Drive Cloud Auto-Persistence"),
                ("实例本地高速存储", "Instance Local High-Speed Storage"),
            ],
        )
        self.status_message = swap(
            self.status_message,
            [
                (
                    "就绪：请先绑定 Google 账号并唤醒 G4 实例，或粘贴已有隧道链接连接。",
                    "Ready: Bind your Google account and wake a G4 runtime, or paste an existing tunnel URL.",
                ),
                (
                    "请先输入 https://xxxx.gradio.live 服务地址，或点击「唤醒实例并部署」。",
                    "Please enter a https://xxxx.gradio.live server URL or click 'Wake & Deploy'.",
                ),
                ("请先连接或唤醒 Colab 云端实例。", "Please connect or wake a Colab cloud runtime first."),
                (
                    "尚未连接云端 Colab 服务，请先唤醒或连接实例。",
                    "Not connected to Colab server. Please wake or connect a runtime first.",
                ),
                ("已退出当前 Google 账号。", "Signed out of Google account."),
                ("已释放全部云端实例。", "All cloud runtimes released."),
                ("云端实例已释放，本地状态已同步归零。", "Cloud runtime released; local state reset."),
                ("已生成新的随机 API Key。", "Generated a new random API Key."),
                ("请先输入提示词或对话内容。", "Please enter a prompt or message first."),
            ],
        )

        save_dir = get_local_save_dir()
        _plat_label = "Windows" if sys.platform == "win32" else ("macOS" if sys.platform == "darwin" else "Linux")
        line_pairs = [
            (f"OmniHub {_plat_label} 工作台已就绪。", f"OmniHub {_plat_label} Studio is ready."),
            ("OmniHub Windows 工作台已就绪。", "OmniHub Windows Studio is ready."),
            (f"本地成片自动保存目录: {save_dir}", f"Local media auto-save folder: {save_dir}"),
            ("已清空历史输出，正在监听云端实时日志...", "Console cleared. Listening for live cloud logs..."),
        ]
        def _swap_console_line(ln: str) -> str:
            m = self._CONSOLE_TS_PREFIX_RE.match(ln)
            if m:
                prefix, body = m.group(1), ln[m.end() :]
                return prefix + swap(body, line_pairs)
            return swap(ln, line_pairs)

        self.live_console_lines = [_swap_console_line(ln) for ln in self.live_console_lines]

        for d in self.loaded_models_detail:
            if d.id in MODEL_SPEC_MAP:
                d.name = MODEL_SPEC_MAP[d.id].name

        for tpl in PRESET_TEMPLATES:
            if tpl.visual_en and tpl.visual_en != tpl.visual_zh:
                tpl_candidates = {tpl.visual_zh, tpl.visual_en}
                for code in VALID_LANG_CODES:
                    if code == "zh":
                        continue
                    hit = _lookup_exact(code, tpl.visual_zh, tpl.visual_en)
                    if hit:
                        tpl_candidates.add(hit)
                if self.visual_prompt in tpl_candidates:
                    self.visual_prompt = tr(tpl.visual_zh, tpl.visual_en)
                    break

    def set_mask_server_url(self, enabled: bool) -> None:
        self.mask_server_url = bool(enabled)
        self._save_setting("maskServerURL", self.mask_server_url)
        self.state_changed.emit()
        self.console_changed.emit()

    def set_colab_server_url(self, url: str) -> None:
        cleaned = (url or "").strip()
        if cleaned != self.colab_server_url:
            with self._state_lock:
                self._runtime_epoch += 1
                self._remote_api_key_synced = False
                self.colab_server_url = cleaned
            self._save_setting("colabServerURL", cleaned)
            self.state_changed.emit()

    def set_wake_gpu_choice(self, gpu: str) -> None:
        if gpu in {"G4", "H100", "A100", "L4", "T4"}:
            self.wake_gpu_choice = gpu
            self._save_setting("wakeGPUChoiceV2", gpu)
            self.state_changed.emit()

    def set_combined_chart_mode(self, combined: bool) -> None:
        self.combined_chart_mode = bool(combined)
        self._save_setting("combinedTelemetryChartMode", self.combined_chart_mode)
        self.telemetry_changed.emit()

    def mark_onboarding_seen(self) -> None:
        if not self.has_seen_onboarding:
            self.has_seen_onboarding = True
            self._save_setting("hasSeenOnboardingGuide_v1", True)

    def set_enable_thinking(self, enabled: bool) -> None:
        self.enable_thinking = bool(enabled)
        if self.enable_thinking:
            self.temperature = 1.0
            self.top_p = 0.95
            self.presence_penalty = 0.0
        else:
            self.temperature = 0.7
            self.top_p = 0.80
            self.presence_penalty = 1.5
        self.state_changed.emit()

    def set_reasoning_effort(self, effort: str) -> None:
        if effort in {"low", "medium", "high", "xhigh"}:
            self.reasoning_effort = effort
            self._save_setting("reasoningEffort", effort)
            self.state_changed.emit()

    def _resolve_model_spec(self, model_id: str) -> Optional[OpenModelSpec]:
        if model_id in MODEL_SPEC_MAP:
            return MODEL_SPEC_MAP[model_id]
        for m in self.custom_models:
            if m.id == model_id:
                return m
        return None

    def set_context_length_k(self, k_val: int, sync_remote: bool = True) -> None:
        spec = self.active_model_spec
        min_k = max(1, int(getattr(spec, "min_ctx_k", 4) or 4))
        max_k = max(min_k, int(getattr(spec, "max_ctx_k", 256) or 256))
        clamped = max(min_k, min(max_k, int(k_val)))
        self.context_length_k = clamped
        if spec.modality == ModelModality.LLM_VLM:
            self.context_length_k_by_model[spec.id] = clamped
            self._save_setting("contextLengthKByModel", self.context_length_k_by_model)
        self._save_setting("qwenContextLengthK", clamped)
        self.state_changed.emit()
        if sync_remote and self.is_connected:
            self.sync_context_length_to_colab()

    # ─── Computed Properties ─────────────────────────────────────────────────

    @property
    def admin_password(self) -> str:
        return self._settings.get("adminPasswordsByURL", {}).get(self.normalized_base_url, "")

    def set_admin_password(self, password: str) -> None:
        address = self.normalized_base_url
        if not address:
            return
        passwords = dict(self._settings.get("adminPasswordsByURL", {}))
        if password:
            passwords[address] = password
        else:
            passwords.pop(address, None)
        self._save_setting("adminPasswordsByURL", passwords)

    def _admin_request(self, method: str, url: str, **kwargs):
        address = self.normalized_base_url
        password = self._settings.get("adminPasswordsByURL", {}).get(address, "")
        if not password:
            raise ValueError("Enter the management password or use Wake & Deploy")
        with _AdminSession(address) as session:
            return session.request(method, url, auth=("omnihub", password), **kwargs)

    @property
    def normalized_base_url(self) -> str:
        raw = self.colab_server_url.strip()
        while raw.endswith("/"):
            raw = raw[:-1]
        return raw

    @property
    def all_available_models(self) -> List[OpenModelSpec]:
        return OPEN_MODEL_CATALOG + self.custom_models

    @property
    def active_model_spec(self) -> OpenModelSpec:
        return self._resolve_model_spec(self.selected_model_id) or OPEN_MODEL_CATALOG[0]

    @property
    def context_length_tokens(self) -> int:
        return self.context_length_k * 1024

    @property
    def is_selected_model_loaded_in_vram(self) -> bool:
        return self.selected_model_id in self.loaded_model_ids

    @property
    def is_any_llm_loaded_in_vram(self) -> bool:
        for mid in self.loaded_model_ids:
            sp = MODEL_SPEC_MAP.get(mid)
            if sp is not None and sp.modality == ModelModality.LLM_VLM:
                return True
        return False

    @property
    def active_loaded_llm_spec(self) -> Optional[OpenModelSpec]:
        sel = self.active_model_spec
        if sel.modality == ModelModality.LLM_VLM and sel.id in self.loaded_model_ids:
            return sel
        for mid in self.loaded_model_ids:
            sp = MODEL_SPEC_MAP.get(mid)
            if sp is not None and sp.modality == ModelModality.LLM_VLM:
                return sp
        return None

    @property
    def is_qwen_loaded_in_vram(self) -> bool:
        return self.is_any_llm_loaded_in_vram

    @property
    def local_gateway_url(self) -> str:
        port = self._local_gateway.port if self._local_gateway.is_running else self.local_gateway_port
        return f"http://127.0.0.1:{port}"

    @property
    def comfy_proxy_port(self) -> int:
        return self._comfy_proxy.port if self._comfy_proxy.is_running else 0

    @property
    def comfy_proxy_legacy_fallback(self) -> bool:
        return self._comfy_proxy.is_legacy_fallback

    @property
    def comfy_local_url(self) -> str:
        if not self.is_connected or not self._comfy_proxy.is_running:
            return ""
        return self._comfy_proxy.base_url

    def ensure_comfy_proxy_started(self) -> str:
        if not self._comfy_proxy.is_running:
            self._comfy_proxy.start(preferred_port=18188)
        return self.comfy_local_url

    def _get_comfy_proxy_state(self) -> Dict[str, Any]:
        return {
            "base_url": self.normalized_base_url,
            "admin_password": self.admin_password,
            "comfy_public_url": self.comfy_public_url,
            "is_connected": self.is_connected,
            "comfy_running": self.comfy_running,
        }

    @property
    def gateway_probe_message(self) -> str:
        return tr(self.gateway_probe_message_zh, self.gateway_probe_message_en)

    def _get_local_gateway_state(self) -> Dict[str, Any]:
        loaded_llm = self.active_loaded_llm_spec
        active_spec = loaded_llm or (
            self.active_model_spec if self.active_model_spec.modality == ModelModality.LLM_VLM else None
        )
        return {
            "base_url": self.normalized_base_url,
            "api_key": self.api_access_key,
            "is_connected": self.is_connected,
            "is_llm_loaded": self.is_any_llm_loaded_in_vram,
            "active_model_repo": active_spec.repo_id if active_spec else "",
            "active_model_name": active_spec.name if active_spec else "",
            "loaded_model_ids": list(self.loaded_model_ids),
            "sse_keepalive_enabled": self.sse_keepalive_enabled,
            "sse_keepalive_interval_sec": self.sse_keepalive_interval_sec,
        }

    def _on_local_gateway_activity(self) -> None:
        self._dispatch_ui(self._sync_local_gateway_stats)

    def _on_gateway_upstream_disconnect(self, reason: str = "") -> None:
        def _probe_now() -> None:
            self.local_gateway_error = self._local_gateway.last_error or reason
            if self.is_connected and not self.is_waking_colab and not self.is_releasing_colab:
                self.check_colab_status(silent=False)
            self.state_changed.emit()

        self._dispatch_ui(_probe_now)

    def _sync_local_gateway_stats(self) -> None:
        self._last_model_activity_ts = time.time()
        self.local_gateway_running = self._local_gateway.is_running
        self.local_gateway_forwarded = self._local_gateway.forwarded_requests
        self.local_gateway_error = self._local_gateway.last_error
        self.state_changed.emit()

    def start_local_gateway(self, silent: bool = False) -> bool:
        ok, err = self._local_gateway.start(self.local_gateway_port)
        self.local_gateway_running = self._local_gateway.is_running
        self.local_gateway_error = "" if ok else err
        if ok:
            self.local_gateway_port = self._local_gateway.port
            self._save_setting("localGatewayEnabled", True)
            self.local_gateway_enabled = True
            if not silent:
                self._set_status_and_log(
                    tr(
                        f"本地固定网关已启动：{self.local_gateway_url}（Colab 换隧道无需重配客户端）",
                        f"Local fixed gateway started at {self.local_gateway_url}",
                    )
                )
        else:
            if not silent:
                self._set_status_and_log(
                    tr(
                        f"本地固定网关端口 {self.local_gateway_port} 启动失败：{err}",
                        f"Failed to start local gateway on port {self.local_gateway_port}: {err}",
                    )
                )
        self.state_changed.emit()
        return ok

    def stop_local_gateway(self) -> None:
        self._local_gateway.stop()
        self.local_gateway_running = False
        self._comfy_proxy.stop()
        self._open_tools_proxy.stop_all()
        self.local_gateway_enabled = False
        self._save_setting("localGatewayEnabled", False)
        self._set_status_and_log(tr("本地固定端口网关已停止。", "Local fixed-port gateway stopped."))
        self.state_changed.emit()

    def set_local_gateway_port(self, port: int) -> None:
        clamped = max(1024, min(65535, int(port)))
        if clamped == self.local_gateway_port and self.local_gateway_running:
            return
        self.local_gateway_port = clamped
        self._save_setting("localGatewayPort", clamped)
        if self.local_gateway_enabled or self.local_gateway_running:
            self.start_local_gateway(silent=False)
        else:
            self.state_changed.emit()

    def set_sse_keepalive_enabled(self, enabled: bool) -> None:
        val = bool(enabled)
        if val == self.sse_keepalive_enabled:
            return
        self.sse_keepalive_enabled = val
        self._save_setting("sseKeepaliveEnabled", val)
        self._set_status_and_log(
            tr(
                f"SSE 流式心跳保活已{'开启' if val else '关闭'}（间隔 {self.sse_keepalive_interval_sec}s）。",
                f"SSE streaming keepalive {'enabled' if val else 'disabled'} ({self.sse_keepalive_interval_sec}s).",
            )
        )
        self.state_changed.emit()

    def set_sse_keepalive_interval(self, seconds: int) -> None:
        clamped = max(5, min(60, int(seconds)))
        if clamped == self.sse_keepalive_interval_sec:
            return
        self.sse_keepalive_interval_sec = clamped
        self._save_setting("sseKeepaliveIntervalSec", clamped)
        self._set_status_and_log(
            tr(
                f"SSE 流式心跳间隔已设为 {clamped} 秒。",
                f"SSE streaming keepalive interval set to {clamped}s.",
            )
        )
        self.state_changed.emit()

    def set_model_category_filter(self, cat: str) -> None:
        if cat in ("all", "coding", "chat", "llm", "media", "image_video", "audio", "comfy"):
            self.model_category_filter = cat
            self.state_changed.emit()

    def set_research_notebook_engine(self, engine: str) -> None:
        cleaned = str(engine or "").strip()
        if cleaned not in ("google_notebooklm", "omnihub_notebook"):
            return
        with self._state_lock:
            if cleaned == self.research_notebook_engine:
                return
            self.research_notebook_engine = cleaned
            self._save_setting("researchNotebookEngine", cleaned)
            self.status_message = tr(
                f"研究与笔记已切换为 {'Google NotebookLM' if cleaned == 'google_notebooklm' else 'OmniHub 笔记本'}。",
                f"Notebook engine switched to {'Google NotebookLM' if cleaned == 'google_notebooklm' else 'OmniHub Notebook'}.",
            )
        self.state_changed.emit()

    def set_agent_workbench_mode(self, mode: str) -> None:
        cleaned = str(mode or "").strip()
        if cleaned not in ("claude_code", "google_aistudio"):
            return
        with self._state_lock:
            if cleaned == self.agent_workbench_mode:
                return
            self.agent_workbench_mode = cleaned
            self._save_setting("agentWorkbenchMode", cleaned)
            self.status_message = tr(
                f"AI 编程工作区已切换为 {'Google AI Studio' if cleaned == 'google_aistudio' else '本地编程代理'}。",
                f"AI Coding workspace switched to {'Google AI Studio' if cleaned == 'google_aistudio' else 'Local Coding Agent'}.",
            )
        self.state_changed.emit()

    def set_active_nav_page(self, page_id: str) -> None:
        with self._state_lock:
            if (
                page_id
                in (
                    "research",
                    "media_studio",
                    "comfyui",
                    "agent_workbench",
                    "task_center",
                    "cloud_models",
                    "ai_services",
                    "settings",
                )
                and page_id != self.active_nav_page
            ):
                self.active_nav_page = page_id
                self.state_changed.emit()

    def navigate_to_model_workspace(self, model_id: Optional[str] = None) -> None:
        """Switch directly to the focused workspace page for the given (or currently selected) model."""
        if model_id and model_id in MODEL_SPEC_MAP and model_id != self.selected_model_id:
            self.select_model(model_id)
        spec = self.active_model_spec
        if spec.modality == ModelModality.COMFY_UI:
            self.active_nav_page = "comfyui"
        elif spec.modality == ModelModality.LLM_VLM:
            self.active_nav_page = "agent_workbench"
        else:
            self.active_nav_page = "media_studio"
        self.state_changed.emit()

    def update_polling_config(self, cfg_dict: Dict[str, Any]) -> None:
        merged = {
            "gpu_pool": self.polling_config.gpu_pool,
            "interval_sec": self.polling_config.interval_sec,
            "max_attempts_per_wave": self.polling_config.max_attempts_per_wave,
            "max_wave_minutes": self.polling_config.max_wave_minutes,
            "cooldown_minutes": self.polling_config.cooldown_minutes,
            "max_waves": self.polling_config.max_waves,
            **cfg_dict,
        }
        self.polling_config = PollingConfig.from_dict(merged)
        self._save_setting(
            "pollingConfig",
            {
                "gpu_pool": self.polling_config.gpu_pool,
                "interval_sec": self.polling_config.interval_sec,
                "max_attempts_per_wave": self.polling_config.max_attempts_per_wave,
                "max_wave_minutes": self.polling_config.max_wave_minutes,
                "cooldown_minutes": self.polling_config.cooldown_minutes,
                "max_waves": self.polling_config.max_waves,
            },
        )
        self.state_changed.emit()

    def update_gmail_config(self, cfg_dict: Dict[str, Any]) -> None:
        merged = {
            "enabled": self.gmail_config.enabled,
            "smtp_host": self.gmail_config.smtp_host,
            "smtp_port": self.gmail_config.smtp_port,
            "sender_email": self.gmail_config.sender_email,
            "app_password": self.gmail_config.app_password,
            "recipient_email": self.gmail_config.recipient_email,
            **cfg_dict,
        }
        self.gmail_config = GmailConfig.from_dict(merged)
        self._save_setting(
            "gmailConfig",
            {
                "enabled": self.gmail_config.enabled,
                "smtp_host": self.gmail_config.smtp_host,
                "smtp_port": self.gmail_config.smtp_port,
                "sender_email": self.gmail_config.sender_email,
                "app_password": protect_secret_text(self.gmail_config.app_password),
                "recipient_email": self.gmail_config.recipient_email,
            },
        )
        self.state_changed.emit()

    def send_test_gmail(self) -> tuple[bool, str]:
        ok, msg = send_gmail_message(
            self.gmail_config,
            fallback_recipient=self.account_email,
            subject=tr("OmniHub 邮件通知测试成功", "OmniHub Test Notification"),
            body_text=tr(
                f"你好！这是一封来自 OmniHub 客户端的测试通知。\n当前关联账户：{self.account_email or '未登录'}",
                f"Hello! This is a test notification from OmniHub.\nAccount: {self.account_email or 'N/A'}",
            ),
        )
        self._set_status_and_log(msg)
        return ok, msg

    def _notify_connection_success(self, gpu: str, url: str, via_polling: bool = False) -> None:
        self._last_model_activity_ts = time.time()
        self.manual_auth_required = False
        self._clear_orphan_burn_guard()
        self.last_connection_event = {
            "ts": time.time(),
            "gpu": gpu,
            "url": url,
            "via_polling": via_polling,
        }
        self.state_changed.emit()
        if not self.gmail_config.enabled:
            return
        mode_lbl = tr("智能轮询抢占", "Wave Polling") if via_polling else tr("单次唤醒", "Direct Wake")

        def worker() -> None:
            ok, msg = send_gmail_message(
                self.gmail_config,
                fallback_recipient=self.account_email,
                subject=tr(f"[OmniHub] 成功连接 {gpu} 实例", f"[OmniHub] Connected to {gpu}"),
                body_text=tr(
                    f"OmniHub 已通过「{mode_lbl}」成功连接云端 GPU 实例。\n"
                    f"目标显卡: {gpu}\n"
                    f"隧道地址: {url}\n"
                    f"账号: {self.account_email or '本地'}\n",
                    f"OmniHub connected to a Colab GPU runtime via {mode_lbl}.\n"
                    f"GPU: {gpu}\nURL: {url}\nAccount: {self.account_email or 'Local'}\n",
                ),
            )
            self._dispatch_ui(lambda: self.append_console_line(f"[Gmail] {msg}"))

        threading.Thread(target=worker, daemon=True).start()

    def set_vram_policy(self, policy: str) -> None:
        if policy in {"exclusive", "coexist", "idle_reclaim"}:
            self.vram_policy = policy
            self._save_setting("vramPolicy", policy)
            self.state_changed.emit()
            if self.is_connected:
                self.sync_vram_policy_to_colab()

    def set_idle_reclaim_minutes(self, minutes: int) -> None:
        self.idle_reclaim_minutes = max(3, min(180, int(minutes)))
        self._save_setting("idleReclaimMinutes", self.idle_reclaim_minutes)
        self.state_changed.emit()
        if self.is_connected:
            self.sync_vram_policy_to_colab()

    def arm_orphan_burn_guard(self, gpu: str = "", reason: str = "", timeout_sec: int = 90) -> None:
        if self.is_connected or self.is_releasing_colab:
            return
        now = time.time()
        gpu_lbl = (gpu or "").strip() or "GPU"
        reason_txt = (reason or "").strip()
        if not self.orphan_guard_active:
            self.orphan_guard_deadline_ts = now + max(15, int(timeout_sec))
            self.orphan_guard_event_ts = now
            self.append_console_line(
                tr(
                    f"⚠️ 云端实例 ({gpu_lbl}) 已开机计费但未连接服务，将在 {max(15, int(timeout_sec))} 秒后无人操作时自动释放停表！",
                    f"⚠️ Cloud runtime ({gpu_lbl}) is running and billing without connection; auto-releasing in {max(15, int(timeout_sec))}s unless cancelled!",
                )
            )
        self.orphan_guard_active = True
        self.orphan_guard_gpu = gpu_lbl
        if reason_txt:
            self.orphan_guard_reason = reason_txt
        self._orphan_guard_suppressed_until = 0.0
        self.status_message = tr(
            f"⚠️ 检测到未连接的云端 {gpu_lbl} 实例正在计费，将在 {max(0, int(round(self.orphan_guard_deadline_ts - now)))}s 后自动释放停表",
            f"⚠️ Active unconnected {gpu_lbl} runtime billing; auto-release in {max(0, int(round(self.orphan_guard_deadline_ts - now)))}s",
        )
        self.state_changed.emit()

    def cancel_orphan_burn_guard(self, suppress_minutes: int = 30) -> None:
        was_active = self.orphan_guard_active
        self.orphan_guard_active = False
        self.orphan_guard_deadline_ts = 0.0
        self._orphan_guard_suppressed_until = time.time() + max(1, int(suppress_minutes)) * 60
        if was_active:
            self.append_console_line(
                tr(
                    "已取消自动释放倒计时，保留当前云端实例（可点击「原地恢复」重连或手动释放）。",
                    "Cancelled auto-release countdown; keeping active cloud VM (recover or release manually).",
                )
            )
        self.state_changed.emit()

    def _clear_orphan_burn_guard(self) -> None:
        if self.orphan_guard_active or self.orphan_guard_deadline_ts:
            self.orphan_guard_active = False
            self.orphan_guard_deadline_ts = 0.0
            self.orphan_guard_reason = ""
            self.state_changed.emit()

    def _evaluate_orphan_burn_guard(self) -> None:
        if not self.orphan_guard_active:
            return
        if self.is_connected or self.is_releasing_colab:
            self._clear_orphan_burn_guard()
            return
        if self.is_waking_colab or self.polling_controller.active:
            return
        if time.time() >= self.orphan_guard_deadline_ts:
            gpu_lbl = self.orphan_guard_gpu or "GPU"
            self.orphan_guard_active = False
            self.orphan_guard_deadline_ts = 0.0
            self.append_console_line(
                tr(
                    f"🛑 止损倒计时结束，正在自动释放未连接的云端实例 ({gpu_lbl}) 以停止计费...",
                    f"🛑 Auto-release countdown elapsed; terminating unconnected runtime ({gpu_lbl}) to stop billing...",
                )
            )
            self.disconnect_remote_colab()
            return
        self.state_changed.emit()

    def set_desktop_notify_enabled(self, enabled: bool) -> None:
        self.desktop_notify_enabled = bool(enabled)
        self._save_setting("desktopNotifyEnabled", self.desktop_notify_enabled)
        self.state_changed.emit()

    def set_drive_backup_models(self, enabled: bool) -> None:
        self.drive_backup_models = bool(enabled)
        self._save_setting("driveBackupModels", self.drive_backup_models)
        self.state_changed.emit()
        if self.is_connected:
            self.sync_storage_policy_to_colab()

    def set_claude_project_dir(self, path_str: str) -> None:
        cleaned = (path_str or "").strip()
        if cleaned and os.path.isdir(cleaned):
            self.claude_project_dir = cleaned
            self._save_setting("claudeProjectDir", cleaned)
            self.state_changed.emit()

    def set_local_media_dir(self, path_str: Optional[str]) -> Tuple[bool, str]:
        """Set or reset the local media download/output directory and refresh gallery."""
        cleaned = str(path_str or "").strip()
        ok, err, resolved = set_custom_local_save_dir(cleaned or None)
        if not ok:
            self.status_message = err
            self.state_changed.emit()
            return False, err

        default_dir = get_default_local_save_dir(create=False)
        try:
            is_default = not cleaned or resolved.resolve() == default_dir.resolve()
        except Exception:
            is_default = not cleaned

        if is_default:
            set_custom_local_save_dir(None)
            resolved = get_default_local_save_dir(create=True)
            self._save_setting("localMediaDir", "")
            self.status_message = tr(
                f"本地作品保存目录已恢复默认：{resolved}",
                f"Local output folder reset to default: {resolved}",
            )
        else:
            self._save_setting("localMediaDir", str(resolved))
            self.status_message = tr(
                f"本地作品保存目录已更新：{resolved}",
                f"Local output folder updated: {resolved}",
            )

        self.refresh_local_media_gallery()
        self.state_changed.emit()
        return True, str(resolved)

    def current_claude_model_repo(self) -> str:
        loaded_llm = self.active_loaded_llm_spec
        if loaded_llm is not None:
            return loaded_llm.repo_id
        if self.active_model_spec.modality == ModelModality.LLM_VLM:
            return self.active_model_spec.repo_id
        return "unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF"

    def current_claude_env_vars(self, use_local_gateway: bool = True) -> Dict[str, str]:
        if use_local_gateway and self.local_gateway_running:
            return build_claude_env_vars(
                self.local_gateway_url,
                "sk-omnihub-local",
                self.current_claude_model_repo(),
            )
        return build_claude_env_vars(
            self.normalized_base_url or self.local_gateway_url,
            self.api_access_key,
            self.current_claude_model_repo(),
        )

    def refresh_claude_environment(self) -> None:
        def worker() -> None:
            cli = detect_claude_cli()
            desk = detect_claude_desktop()
            has_bak = has_claude_settings_backup()

            def apply_ui() -> None:
                self.claude_cli_installed = bool(cli.get("installed"))
                self.claude_cli_version = str(cli.get("version") or "")
                self.claude_cli_path = str(cli.get("path") or "")
                self.claude_desktop_installed = bool(desk.get("installed"))
                self.claude_desktop_path = str(desk.get("path") or "")
                self.claude_settings_has_backup = has_bak
                self.state_changed.emit()

            self._dispatch_ui(apply_ui)

        threading.Thread(target=worker, daemon=True).start()

    def test_local_gateway_connection(self, test_inference: bool = True) -> None:
        if self.gateway_probe_busy:
            return
        if not self.local_gateway_running:
            self.start_local_gateway(silent=True)
        self.gateway_probe_busy = True
        self.gateway_probe_ok = None
        self.gateway_probe_message_zh = "正在检测本地网关 -> Colab 隧道 -> 模型推理全链路..."
        self.gateway_probe_message_en = "Probing local gateway -> Colab tunnel -> model inference..."
        self.state_changed.emit()

        gw_url = self.local_gateway_url
        model_repo = self.current_claude_model_repo()

        def worker() -> None:
            res = probe_local_gateway_e2e(gw_url, model_repo, test_inference=test_inference)

            def apply_ui() -> None:
                self.gateway_probe_busy = False
                self.gateway_probe_ok = bool(res.get("ok"))
                self.gateway_probe_message_zh = str(res.get("detail_zh") or "")
                self.gateway_probe_message_en = str(res.get("detail_en") or "")
                self._set_status_and_log(self.gateway_probe_message)

            self._dispatch_ui(apply_ui)

        threading.Thread(target=worker, daemon=True).start()

    def launch_claude_terminal(self) -> None:
        if not self.local_gateway_running:
            self.start_local_gateway(silent=True)
        env_vars = self.current_claude_env_vars(use_local_gateway=True)
        ok, msg = launch_claude_code_terminal(self.claude_project_dir, env_vars)
        self._set_status_and_log(msg)
        if ok:
            self.refresh_claude_environment()

    def apply_claude_settings_json(self) -> None:
        if not self.local_gateway_running:
            self.start_local_gateway(silent=True)
        env_vars = self.current_claude_env_vars(use_local_gateway=True)
        ok, msg, _ = apply_claude_user_settings(env_vars)
        self.claude_settings_has_backup = has_claude_settings_backup()
        self._set_status_and_log(msg)
        self.state_changed.emit()

    def restore_claude_settings_json(self) -> None:
        _, msg = restore_claude_user_settings()
        self.claude_settings_has_backup = has_claude_settings_backup()
        self._set_status_and_log(msg)
        self.state_changed.emit()

    def launch_claude_desktop_client(self) -> None:
        if not self.local_gateway_running:
            self.start_local_gateway(silent=True)
        _, msg = open_claude_desktop_app()
        self._set_status_and_log(msg)

    @property
    def display_account_label(self) -> str:
        if not self.cli_logged_in:
            return tr("未绑定", "Not bound")
        if self.account_email:
            return mask_email_display(self.account_email, self.mask_server_url)
        return tr("已连接", "Connected")

    @property
    def display_remaining_cu(self) -> float:
        if self.official_cu_balance is not None:
            return max(0.0, self.official_cu_balance)
        return max(0.0, self.total_budget_cu - self.session_cu_used)

    @property
    def display_burn_rate(self) -> float:
        if self.official_burn_rate is not None:
            return max(0.0, self.official_burn_rate)
        return max(0.0, self.cu_burn_rate_per_hour)

    def masked_url(self, text: str) -> str:
        return mask_url_display(text, self.mask_server_url)

    _CONSOLE_TS_PREFIX_RE = re.compile(
        r"^(\[(?:(?P<date>\d{4}-\d{2}-\d{2})\s+)?(?P<time>\d{2}:\d{2}:\d{2})(?P<utc>Z)?\]\s*)"
    )

    def _format_console_line(self, line: str) -> str:
        clean = strip_emoji(self.masked_url(str(line or ""))).strip()
        if not clean:
            return ""
        if self._CONSOLE_TS_PREFIX_RE.match(clean):
            return clean
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return f"[{stamp}] {clean}"

    def _format_remote_ts_to_local(
        self,
        match: re.Match[str],
        now_utc: Optional[datetime] = None,
    ) -> str:
        """Convert a remote cloud UTC timestamp prefix (full or HH:MM:SS) to local [YYYY-MM-DD HH:MM:SS]."""
        date_str = match.group("date")
        time_str = match.group("time")
        try:
            if date_str:
                utc_dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M:%S").replace(
                    tzinfo=timezone.utc
                )
            else:
                ref_utc = now_utc or datetime.now(timezone.utc)
                parsed_time = datetime.strptime(time_str, "%H:%M:%S").time()
                utc_dt = datetime.combine(ref_utc.date(), parsed_time, tzinfo=timezone.utc)
                if utc_dt - ref_utc > timedelta(hours=1):
                    utc_dt -= timedelta(days=1)
            local_dt = utc_dt.astimezone()
            return f"[{local_dt.strftime('%Y-%m-%d %H:%M:%S')}] "
        except Exception:
            return f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "

    def _strip_progress_tail(self, lines: List[str]) -> List[str]:
        """Return permanent log history excluding any trailing live progress-bar block."""
        for i, ln in enumerate(lines):
            if "实时下载/采样进度流" in ln:
                return list(lines[:i])
        return list(lines)

    def _rebuild_console_lines(self, history: List[str]) -> None:
        trimmed = history[-350:]
        self.live_console_lines = trimmed + list(self._remote_progress_lines)

    def append_console_line(self, line: str) -> None:
        history = self._strip_progress_tail(self.live_console_lines)
        added = False
        for raw_part in str(line or "").splitlines():
            formatted = self._format_console_line(raw_part)
            if formatted:
                history.append(formatted)
                added = True
        if not added:
            return
        self._rebuild_console_lines(history)
        self.console_changed.emit()

    def _is_remote_noise_line(self, body: str) -> bool:
        return (
            body == "warnings.warn("
            or "DeprecationWarning:" in body
            or body.startswith('"date": datetime.datetime.utcnow()')
            or body.startswith("* To create a public link, set")
        )

    def _format_remote_console_line(self, line: str) -> str:
        clean = strip_emoji(self.masked_url(str(line or ""))).strip()
        if not clean:
            return ""
        m = self._CONSOLE_TS_PREFIX_RE.match(clean)
        ts_prefix = (
            self._format_remote_ts_to_local(m)
            if m
            else f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
        )
        body = clean[m.end() :].strip() if m else clean
        if not body or self._is_remote_noise_line(body):
            return ""
        if body.startswith("* Running on local URL:"):
            url_part = body.split(":", 1)[-1].strip()
            body = tr(f"本地 Web 服务已启动: {url_part}", f"Local web service listening: {url_part}")
        elif body.startswith("OmniHub URL:"):
            url_part = body.split(":", 1)[-1].strip()
            body = tr(f"公网隧道已就绪: {url_part}", f"Cloud tunnel ready: {url_part}")
        if body.startswith("[云端]") or body.startswith("[Cloud]"):
            return f"{ts_prefix}{body}"
        cloud_tag = "[Cloud]" if is_en() else "[云端]"
        return f"{ts_prefix}{cloud_tag} {body}"

    def _apply_remote_console_lines(self, lines: List[Any]) -> None:
        raw_strs = [str(ln or "").strip() for ln in lines if str(ln or "").strip()]
        split_idx = next((i for i, s in enumerate(raw_strs) if "实时下载/采样进度流" in s), len(raw_strs))
        raw_hist = [
            f for ln in raw_strs[:split_idx] if (f := self._format_remote_console_line(ln))
        ]
        raw_bars = raw_strs[split_idx:]

        prev = self._last_remote_history_raw
        overlap = 0
        max_k = min(len(prev), len(raw_hist))
        for k in range(max_k, 0, -1):
            if prev[-k:] == raw_hist[:k]:
                overlap = k
                break
        new_lines = raw_hist[overlap:]
        self._last_remote_history_raw = raw_hist

        history = self._strip_progress_tail(self.live_console_lines)
        changed = False
        if new_lines:
            history.extend(new_lines)
            changed = True

        new_bars = [
            f for ln in raw_bars if (f := self._format_console_line(ln))
        ]
        if new_bars != self._remote_progress_lines:
            self._remote_progress_lines = new_bars
            changed = True

        if changed:
            self._rebuild_console_lines(history)
            self.console_changed.emit()

    def clear_console_lines(self) -> None:
        self._remote_progress_lines = []
        self.live_console_lines = [
            self._format_console_line(
                tr("已清空历史输出，正在监听云端实时日志...", "Console cleared. Listening for live cloud logs...")
            )
        ]
        self.console_changed.emit()

    # ─── Local Media Gallery Management ──────────────────────────────────────

    def _get_trash_dir(self) -> Path:
        trash_dir = get_local_save_dir() / ".trash"
        trash_dir.mkdir(parents=True, exist_ok=True)
        return trash_dir

    def _get_assets_dir(self) -> Path:
        assets_dir = get_local_save_dir() / "assets"
        assets_dir.mkdir(parents=True, exist_ok=True)
        return assets_dir

    def _get_registered_archive_dirs(self) -> List[Tuple[Path, Optional[str]]]:
        """Return existing (dir_path, owner_project_id) pairs for Flow global & project archive dirs."""
        pairs: List[Tuple[Path, Optional[str]]] = []
        seen: set[str] = set()
        for p in self.media_projects:
            raw = str(p.get("archive_dir") or "").strip()
            if not raw:
                continue
            try:
                d = Path(raw).expanduser()
                if d.exists() and d.is_dir():
                    key = str(d.resolve()).lower()
                    if key not in seen:
                        seen.add(key)
                        pairs.append((d, str(p.get("id") or "")))
            except Exception:
                continue
        if self.flow_archive_dir:
            try:
                d = Path(self.flow_archive_dir).expanduser()
                if d.exists() and d.is_dir():
                    key = str(d.resolve()).lower()
                    if key not in seen:
                        seen.add(key)
                        pairs.append((d, None))
            except Exception:
                pass
        return pairs

    def resolve_flow_archive_dir(self, project_id: Optional[str] = None, create: bool = True) -> Path:
        """Precedence: project archive_dir > global flow_archive_dir > local save dir."""
        pid = (project_id or self.active_media_project_id or "proj_default").strip()
        proj = next((p for p in self.media_projects if p["id"] == pid), None)
        candidates: List[str] = []
        if proj and str(proj.get("archive_dir") or "").strip():
            candidates.append(str(proj.get("archive_dir") or "").strip())
        if self.flow_archive_dir:
            candidates.append(self.flow_archive_dir)
        for raw in candidates:
            try:
                d = Path(raw).expanduser()
                if create:
                    d.mkdir(parents=True, exist_ok=True)
                    return d.resolve()
                return d.resolve() if d.exists() else d
            except Exception as exc:
                if create:
                    self.append_console_line(f"[Google Flow] 归档目录不可用，已回退默认目录 ({raw}): {exc}")
        return get_local_save_dir()

    def _validate_archive_dir_input(self, path_str: Optional[str]) -> Tuple[bool, str, str]:
        cleaned = str(path_str or "").strip()
        if not cleaned:
            return True, "", ""
        try:
            target = Path(cleaned).expanduser()
        except Exception as exc:
            return False, tr(f"目录路径无效：{exc}", f"Invalid directory path: {exc}"), ""
        if target.exists() and not target.is_dir():
            return False, tr("目标路径已存在且不是文件夹。", "Target path exists and is not a folder."), ""
        try:
            target.mkdir(parents=True, exist_ok=True)
            resolved = str(target.resolve())
            return True, "", resolved
        except Exception as exc:
            return False, tr(f"无法创建或访问该目录：{exc}", f"Cannot create or access folder: {exc}"), ""

    def set_flow_settings(
        self,
        *,
        auto_capture_video: Optional[bool] = None,
        intercept_downloads: Optional[bool] = None,
        download_threads: Optional[int] = None,
        archive_dir: Optional[str] = None,
    ) -> Tuple[bool, str]:
        dir_changed = False
        with self._state_lock:
            if auto_capture_video is not None:
                self.flow_auto_capture_video = bool(auto_capture_video)
                self._save_setting("flowAutoCaptureVideo", self.flow_auto_capture_video)
            if intercept_downloads is not None:
                self.flow_intercept_downloads = bool(intercept_downloads)
                self._save_setting("flowInterceptDownloads", self.flow_intercept_downloads)
            if download_threads is not None:
                try:
                    t_val = int(download_threads)
                except Exception:
                    t_val = 4
                self.flow_download_threads = max(1, min(8, t_val))
                self._save_setting("flowDownloadThreads", self.flow_download_threads)
            if archive_dir is not None:
                ok, err, resolved = self._validate_archive_dir_input(archive_dir)
                if not ok:
                    return False, err
                if resolved != self.flow_archive_dir:
                    self.flow_archive_dir = resolved
                    self._save_setting("flowArchiveDir", self.flow_archive_dir)
                    dir_changed = True
            self.status_message = tr("已更新 Google Flow 设置。", "Updated Google Flow settings.")
        if dir_changed:
            self.refresh_local_media_gallery(auto_select_first=False)
        self.state_changed.emit()
        return True, self.status_message

    def set_media_project_archive_dir(self, project_id: str, path_str: Optional[str]) -> Tuple[bool, str]:
        pid = (project_id or "").strip()
        ok, err, resolved = self._validate_archive_dir_input(path_str)
        if not ok:
            return False, err
        with self._state_lock:
            target = next((p for p in self.media_projects if p["id"] == pid), None)
            if target is None:
                return False, tr("未找到目标项目。", "Project not found.")
            target["archive_dir"] = resolved
            target["updated_ts"] = time.time()
            self._save_setting("mediaProjects", self.media_projects)
            self.status_message = (
                tr(f"已绑定归档目录：{resolved}", f"Linked archive folder: {resolved}")
                if resolved
                else tr("已恢复跟随默认归档目录。", "Reset project archive folder to default.")
            )
        self.refresh_local_media_gallery(auto_select_first=False)
        self.state_changed.emit()
        return True, self.status_message

    def ensure_collection_by_name(self, name: str) -> str:
        cleaned = (name or "").strip()
        if not cleaned:
            return ""
        with self._state_lock:
            existing = next((c for c in self.media_collections if c["name"].lower() == cleaned.lower()), None)
            if existing is not None:
                return str(existing["id"])
            col = {
                "id": f"col_{uuid.uuid4().hex[:8]}",
                "name": cleaned,
                "created_ts": time.time(),
            }
            self.media_collections.append(col)
            self._save_setting("mediaLibraryCollections", self.media_collections)
            return str(col["id"])

    def register_flow_archived_media(
        self,
        file_path: Path,
        project_id: str,
        media_type: str,
        source_key: str = "",
    ) -> None:
        resolved_str = str(file_path)
        try:
            if file_path.exists():
                resolved_str = str(file_path.resolve())
        except Exception:
            pass
        col_id = self.ensure_collection_by_name("Google Flow")
        with self._state_lock:
            valid_pids = {p["id"] for p in self.media_projects} | {"shared"}
            pid = project_id if project_id in valid_pids else (self.active_media_project_id or "proj_default")
            meta = dict(self.media_meta_map.get(resolved_str) or self.media_meta_map.get(str(file_path)) or {})
            cols = [str(c) for c in (meta.get("collections") or []) if isinstance(c, str)]
            if col_id and col_id not in cols:
                cols.append(col_id)
            meta.update(
                {
                    "project_id": pid,
                    "collections": cols,
                    "is_uploaded": bool(meta.get("is_uploaded", False)),
                    "source": "google_flow",
                    "flow_media_type": media_type,
                }
            )
            if source_key:
                meta["flow_source_key"] = source_key
            self.media_meta_map[resolved_str] = meta
            if str(file_path) != resolved_str:
                self.media_meta_map.pop(str(file_path), None)
            now_ts = time.time()
            for p in self.media_projects:
                if p["id"] == pid:
                    p["updated_ts"] = now_ts
                    self._save_setting("mediaProjects", self.media_projects)
                    break
            self._save_setting("mediaLibraryMeta", self.media_meta_map)
        self.refresh_local_media_gallery(auto_select_first=False)
        self.state_changed.emit()

    def _is_allowed_local_media_file(self, target: Path) -> bool:
        try:
            resolved = target.resolve()
        except Exception:
            return False
        if not resolved.is_file():
            return False
        trash_root = self._get_trash_dir().resolve()
        if resolved == trash_root or trash_root in resolved.parents:
            return False
        for root in get_legacy_media_dirs():
            try:
                r = root.resolve()
                if resolved.parent == r or r in resolved.parents:
                    return True
            except Exception:
                continue
        for arc_root, _owner_pid in self._get_registered_archive_dirs():
            try:
                r = arc_root.resolve()
                if resolved.parent == r or r in resolved.parents:
                    return True
            except Exception:
                continue
        try:
            cv_root = self._get_clone_voices_dir().resolve()
            if resolved.parent == cv_root or cv_root in resolved.parents:
                return True
        except Exception:
            pass
        return False

    def refresh_local_media_gallery(self, auto_select_first: bool = False) -> None:
        image_exts = IMAGE_MEDIA_EXTS
        audio_exts = AUDIO_MEDIA_EXTS
        exts = ALL_MEDIA_EXTS
        assets_dir = self._get_assets_dir()
        try:
            assets_resolved = assets_dir.resolve()
        except Exception:
            assets_resolved = assets_dir
        valid_col_ids = {c["id"] for c in self.media_collections}
        valid_proj_ids = {p["id"] for p in self.media_projects} | {"shared"}

        scan_folders: List[Path] = []
        folder_owner_project: Dict[str, str] = {}
        seen_folders: set[str] = set()
        for folder in list(get_legacy_media_dirs()) + [assets_dir]:
            try:
                key = str(folder.resolve())
            except Exception:
                key = str(folder)
            if key not in seen_folders:
                seen_folders.add(key)
                scan_folders.append(folder)
        for arc_folder, owner_pid in self._get_registered_archive_dirs():
            try:
                key = str(arc_folder.resolve())
            except Exception:
                key = str(arc_folder)
            if owner_pid and key not in folder_owner_project:
                folder_owner_project[key] = owner_pid
            if key not in seen_folders:
                seen_folders.add(key)
                scan_folders.append(arc_folder)

        seen_files: set[str] = set()
        found: List[LocalMediaItem] = []

        for folder in scan_folders:
            if not folder.exists():
                continue
            try:
                for entry in folder.iterdir():
                    if not entry.is_file() or entry.suffix.lower() not in exts:
                        continue
                    try:
                        resolved_key = str(entry.resolve())
                    except Exception:
                        resolved_key = str(entry)
                    if resolved_key in seen_files:
                        continue
                    seen_files.add(resolved_key)
                    try:
                        stat = entry.stat()
                        ctime = stat.st_mtime
                        size_mb = stat.st_size / (1024.0 * 1024.0)
                    except Exception:
                        ctime = 0.0
                        size_mb = 0.0
                    meta = self.media_meta_map.get(str(entry)) or self.media_meta_map.get(resolved_key) or {}
                    try:
                        in_assets = entry.parent.resolve() == assets_resolved
                    except Exception:
                        in_assets = False
                    raw_cat = str(meta.get("category") or "none")
                    category = raw_cat if raw_cat in {"none", "character", "scene"} else "none"
                    is_uploaded = bool(meta.get("is_uploaded", in_assets))
                    cols = [
                        str(cid)
                        for cid in (meta.get("collections") or [])
                        if isinstance(cid, str) and cid in valid_col_ids
                    ]
                    inferred_owner = ""
                    try:
                        inferred_owner = folder_owner_project.get(str(entry.parent.resolve()), "")
                    except Exception:
                        inferred_owner = ""
                    raw_pid = str(meta.get("project_id") or inferred_owner or "proj_default").strip()
                    project_id = raw_pid if raw_pid in valid_proj_ids else "proj_default"
                    found.append(
                        LocalMediaItem(
                            path=entry,
                            filename=entry.name,
                            is_image=(entry.suffix.lower() in image_exts),
                            is_audio=(entry.suffix.lower() in audio_exts),
                            created_ts=ctime,
                            elapsed_seconds=self.media_elapsed_map.get(entry.name),
                            size_mb=size_mb,
                            category=category,
                            is_uploaded=is_uploaded,
                            collections=cols,
                            project_id=project_id,
                        )
                    )
            except Exception:
                pass

        order_index = {p: idx for idx, p in enumerate(self.media_sort_order)}
        found.sort(key=lambda x: x.created_ts, reverse=True)
        if order_index:
            unlisted = [it for it in found if str(it.path) not in order_index]
            listed = [it for it in found if str(it.path) in order_index]
            listed.sort(key=lambda it: order_index[str(it.path)])
            found = unlisted + listed

        # Scan trash directory
        trash_dir = self._get_trash_dir()
        trash_items: List[TrashMediaItem] = []
        valid_trash_ids: set[str] = set()
        try:
            for entry in trash_dir.iterdir():
                if not entry.is_file() or entry.suffix.lower() not in exts:
                    continue
                tid = entry.name
                valid_trash_ids.add(tid)
                meta = self.trash_meta_map.get(tid) or {}
                try:
                    stat = entry.stat()
                    mtime = stat.st_mtime
                    size_mb = stat.st_size / (1024.0 * 1024.0)
                except Exception:
                    mtime = 0.0
                    size_mb = 0.0
                orig_name = str(meta.get("filename") or tid)
                if not meta.get("filename") and "_" in tid:
                    parts = tid.split("_", 2)
                    if len(parts) == 3 and parts[0].isdigit():
                        orig_name = parts[2]
                trash_items.append(
                    TrashMediaItem(
                        trash_id=tid,
                        filename=orig_name,
                        path=entry,
                        original_dir=str(meta.get("original_dir") or get_local_save_dir()),
                        is_image=(entry.suffix.lower() in image_exts),
                        is_audio=(entry.suffix.lower() in audio_exts),
                        deleted_ts=float(meta.get("deleted_ts") or mtime),
                        elapsed_seconds=(
                            float(meta["elapsed_seconds"])
                            if meta.get("elapsed_seconds") is not None
                            else None
                        ),
                        size_mb=size_mb,
                    )
                )
        except Exception:
            pass
        trash_items.sort(key=lambda x: x.deleted_ts, reverse=True)

        with self._state_lock:
            self.local_media_items = found
            self.trash_media_items = trash_items
            if self.current_media_path is not None and not self.current_media_path.exists():
                self.current_media_path = found[0].path if found else None
        self.media_list_changed.emit()

        if auto_select_first and self.current_media_path is None and found:
            self.select_local_media(found[0].path, auto_play=False)

    def rename_local_media(self, path_str: str, new_name: str) -> tuple[bool, str]:
        src = Path(path_str)
        if not path_str or not self._is_allowed_local_media_file(src):
            return False, tr("目标文件不存在或不可操作。", "Target media file not found.")
        cleaned = (new_name or "").strip()
        for bad in '<>:"/\\|?*':
            cleaned = cleaned.replace(bad, "")
        cleaned = cleaned.strip(". ")
        if not cleaned:
            return False, tr("请输入有效的文件名。", "Please enter a valid filename.")
        orig_ext = src.suffix
        if orig_ext and not cleaned.lower().endswith(orig_ext.lower()):
            cleaned = f"{cleaned}{orig_ext}"
        dst = src.with_name(cleaned)
        if dst == src:
            return True, tr("文件名未变化。", "Filename unchanged.")
        if dst.exists():
            return False, tr(f"已存在同名文件：{cleaned}", f"File already exists: {cleaned}")
        try:
            src.rename(dst)
        except Exception as exc:
            return False, tr(f"重命名失败：{exc}", f"Rename failed: {exc}")

        with self._state_lock:
            if src.name in self.media_elapsed_map:
                self.media_elapsed_map[dst.name] = self.media_elapsed_map.pop(src.name)
                self._save_setting("mediaElapsedSecondsMap", self.media_elapsed_map)
            old_str, new_str = str(src), str(dst)
            if old_str in self.media_meta_map:
                self.media_meta_map[new_str] = self.media_meta_map.pop(old_str)
                self._save_setting("mediaLibraryMeta", self.media_meta_map)
            if old_str in self.media_sort_order:
                self.media_sort_order = [new_str if p == old_str else p for p in self.media_sort_order]
                self._save_setting("mediaSortOrder", self.media_sort_order)
            if self.current_media_path == src:
                self.current_media_path = dst
            self.status_message = tr(f"已重命名为 {dst.name}", f"Renamed to {dst.name}")
        self.refresh_local_media_gallery(auto_select_first=False)
        self.state_changed.emit()
        return True, self.status_message

    def reorder_local_media(self, ordered_paths: List[str]) -> None:
        cleaned = [str(p) for p in ordered_paths if isinstance(p, str) and p.strip()]
        with self._state_lock:
            self.media_sort_order = cleaned
            self._save_setting("mediaSortOrder", self.media_sort_order)
        self.refresh_local_media_gallery(auto_select_first=False)
        self.state_changed.emit()

    def trash_local_media(self, paths: List[str]) -> tuple[bool, str, int]:
        trash_dir = self._get_trash_dir()
        moved = 0
        removed_paths: set[str] = set()
        now_ts = time.time()

        with self._state_lock:
            for p_str in paths:
                if not p_str:
                    continue
                src = Path(p_str)
                if not self._is_allowed_local_media_file(src):
                    continue
                tid = f"{int(now_ts)}_{uuid.uuid4().hex[:6]}_{src.name}"
                dst = trash_dir / tid
                try:
                    shutil.move(str(src), str(dst))
                except Exception:
                    continue
                lib_meta = self.media_meta_map.pop(str(src), None)
                self.trash_meta_map[tid] = {
                    "filename": src.name,
                    "original_dir": str(src.parent),
                    "deleted_ts": now_ts,
                    "elapsed_seconds": self.media_elapsed_map.get(src.name),
                    "library_meta": lib_meta,
                }
                removed_paths.add(str(src))
                moved += 1

            if moved > 0:
                self._save_setting("mediaTrashMeta", self.trash_meta_map)
                self._save_setting("mediaLibraryMeta", self.media_meta_map)
                if self.media_sort_order:
                    self.media_sort_order = [p for p in self.media_sort_order if p not in removed_paths]
                    self._save_setting("mediaSortOrder", self.media_sort_order)
                if self.current_media_path and str(self.current_media_path) in removed_paths:
                    self.current_media_path = None
                self.status_message = tr(
                    f"已将 {moved} 项移入回收站。",
                    f"Moved {moved} item(s) to Trash.",
                )

        if moved > 0:
            self.refresh_local_media_gallery(auto_select_first=False)
            self.state_changed.emit()
            return True, self.status_message, moved
        return False, tr("未找到可删除的媒体文件。", "No valid media files to move to Trash."), 0

    def restore_trash_media(self, trash_ids: List[str]) -> tuple[bool, str, int]:
        trash_dir = self._get_trash_dir()
        restored = 0
        restored_paths: List[str] = []

        with self._state_lock:
            for tid in trash_ids:
                safe_tid = Path(tid).name
                src = trash_dir / safe_tid
                if not src.is_file():
                    continue
                meta = self.trash_meta_map.get(safe_tid) or {}
                orig_dir = Path(str(meta.get("original_dir") or get_local_save_dir()))
                try:
                    orig_dir.mkdir(parents=True, exist_ok=True)
                except Exception:
                    orig_dir = get_local_save_dir()
                orig_name = str(meta.get("filename") or safe_tid)
                dst = orig_dir / orig_name
                if dst.exists():
                    stem, ext = dst.stem, dst.suffix
                    n = 1
                    while (orig_dir / f"{stem}_restored{n}{ext}").exists():
                        n += 1
                    dst = orig_dir / f"{stem}_restored{n}{ext}"
                try:
                    shutil.move(str(src), str(dst))
                except Exception:
                    continue
                if meta.get("elapsed_seconds") is not None:
                    self.media_elapsed_map[dst.name] = float(meta["elapsed_seconds"])
                if isinstance(meta.get("library_meta"), dict):
                    self.media_meta_map[str(dst)] = dict(meta["library_meta"])
                self.trash_meta_map.pop(safe_tid, None)
                restored_paths.append(str(dst))
                restored += 1

            if restored > 0:
                self._save_setting("mediaTrashMeta", self.trash_meta_map)
                self._save_setting("mediaLibraryMeta", self.media_meta_map)
                self._save_setting("mediaElapsedSecondsMap", self.media_elapsed_map)
                self.media_sort_order = restored_paths + [
                    p for p in self.media_sort_order if p not in restored_paths
                ]
                self._save_setting("mediaSortOrder", self.media_sort_order)
                self.status_message = tr(
                    f"已从回收站还原 {restored} 项媒体。",
                    f"Restored {restored} item(s) from Trash.",
                )

        if restored > 0:
            self.refresh_local_media_gallery(auto_select_first=False)
            self.state_changed.emit()
            return True, self.status_message, restored
        return False, tr("回收站中未找到对应项目。", "No matching items found in Trash."), 0

    def delete_trash_permanently(self, trash_ids: List[str]) -> tuple[bool, str, int]:
        trash_dir = self._get_trash_dir()
        deleted = 0

        with self._state_lock:
            for tid in trash_ids:
                safe_tid = Path(tid).name
                target = trash_dir / safe_tid
                if not target.is_file():
                    continue
                try:
                    target.unlink()
                    self.trash_meta_map.pop(safe_tid, None)
                    deleted += 1
                except Exception:
                    continue
            if deleted > 0:
                self._save_setting("mediaTrashMeta", self.trash_meta_map)
                self.status_message = tr(
                    f"已彻底删除 {deleted} 项媒体。",
                    f"Permanently deleted {deleted} item(s).",
                )

        if deleted > 0:
            self.refresh_local_media_gallery(auto_select_first=False)
            self.state_changed.emit()
            return True, self.status_message, deleted
        return False, tr("未找到可彻底删除的文件。", "No files found to delete permanently."), 0

    def empty_trash(self) -> tuple[bool, str, int]:
        with self._state_lock:
            ids = [it.trash_id for it in self.trash_media_items]
        if not ids:
            return False, tr("回收站已经是空的。", "Trash is already empty."), 0
        ok, msg, cnt = self.delete_trash_permanently(ids)
        if ok:
            with self._state_lock:
                self.trash_meta_map.clear()
                self._save_setting("mediaTrashMeta", self.trash_meta_map)
                self.status_message = tr(f"已清空回收站（共 {cnt} 项）。", f"Emptied Trash ({cnt} items).")
            self.state_changed.emit()
            return True, self.status_message, cnt
        return ok, msg, cnt

    def select_local_media(self, path: Optional[Path], auto_play: bool = True) -> None:
        self.current_media_path = path
        elapsed = self.media_elapsed_map.get(path.name) if path else None
        self.media_selected.emit(path, elapsed, auto_play)

    def import_uploaded_media(
        self,
        filename: str,
        content: bytes,
        category: str = "none",
        collection_id: str = "",
        project_id: str = "",
    ) -> tuple[bool, str, Optional[Dict[str, Any]]]:
        image_exts = IMAGE_MEDIA_EXTS
        audio_exts = AUDIO_MEDIA_EXTS
        allowed_exts = ALL_MEDIA_EXTS
        raw_name = Path(str(filename or "").strip()).name
        for bad in '<>:"/\\|?*':
            raw_name = raw_name.replace(bad, "_")
        raw_name = raw_name.strip(". ")
        if not raw_name:
            return False, tr("文件名无效。", "Invalid filename."), None
        ext = Path(raw_name).suffix.lower()
        if ext not in allowed_exts:
            return (
                False,
                tr(
                    "仅支持 PNG/JPG/WEBP 图片、MP4/MOV/WEBM 视频或 WAV/MP3/FLAC/M4A/OGG 音频。",
                    "Only PNG/JPG/WEBP images, MP4/MOV/WEBM videos, or WAV/MP3/FLAC/M4A/OGG audio files are supported.",
                ),
                None,
            )
        if not content:
            return False, tr("上传的文件为空。", "Uploaded file is empty."), None
        if len(content) > 150 * 1024 * 1024:
            return False, tr("单个素材文件不能超过 150 MB。", "File size must not exceed 150 MB."), None

        assets_dir = self._get_assets_dir()
        dst = assets_dir / raw_name
        if dst.exists():
            stem, suf = dst.stem, dst.suffix
            idx = 1
            while (assets_dir / f"{stem}_{idx}{suf}").exists():
                idx += 1
            dst = assets_dir / f"{stem}_{idx}{suf}"

        try:
            dst.write_bytes(content)
        except Exception as exc:
            return False, tr(f"写入素材失败：{exc}", f"Failed to save asset: {exc}"), None

        cat = category if category in {"none", "character", "scene"} else "none"
        with self._state_lock:
            valid_col_ids = {c["id"] for c in self.media_collections}
            valid_proj_ids = {p["id"] for p in self.media_projects} | {"shared"}
            cols = [collection_id] if (collection_id and collection_id in valid_col_ids) else []
            raw_pid = (project_id or self.active_media_project_id or "proj_default").strip()
            pid = raw_pid if raw_pid in valid_proj_ids else "proj_default"
            self.media_meta_map[str(dst)] = {
                "category": cat,
                "is_uploaded": True,
                "collections": cols,
                "project_id": pid,
            }
            for p in self.media_projects:
                if p["id"] == pid:
                    p["updated_ts"] = time.time()
                    self._save_setting("mediaProjects", self.media_projects)
                    break
            self._save_setting("mediaLibraryMeta", self.media_meta_map)
            self.status_message = tr(f"已导入素材：{dst.name}", f"Imported asset: {dst.name}")

        self.refresh_local_media_gallery(auto_select_first=False)
        self.state_changed.emit()

        try:
            stat = dst.stat()
            ctime = stat.st_mtime
            size_mb = round(stat.st_size / (1024.0 * 1024.0), 2)
        except Exception:
            ctime = time.time()
            size_mb = round(len(content) / (1024.0 * 1024.0), 2)

        item_dict: Dict[str, Any] = {
            "filename": dst.name,
            "path": str(dst),
            "is_image": (ext in image_exts),
            "is_audio": (ext in audio_exts),
            "size_mb": size_mb,
            "created_ts": ctime,
            "elapsed_seconds": None,
            "category": cat,
            "is_uploaded": True,
            "collections": cols,
            "project_id": pid,
        }
        return True, self.status_message, item_dict

    def update_media_meta(
        self,
        paths: List[str],
        category: Optional[str] = None,
        add_collection_id: Optional[str] = None,
        remove_collection_id: Optional[str] = None,
        project_id: Optional[str] = None,
    ) -> tuple[bool, str, int]:
        if category is not None and category not in {"none", "character", "scene"}:
            return False, tr("无效的素材分类。", "Invalid asset category."), 0
        updated = 0
        with self._state_lock:
            valid_col_ids = {c["id"] for c in self.media_collections}
            valid_proj_ids = {p["id"] for p in self.media_projects} | {"shared"}
            if project_id is not None and project_id not in valid_proj_ids:
                return False, tr("无效的创作项目 ID。", "Invalid project id."), 0
            assets_dir = self._get_assets_dir()
            try:
                assets_resolved = assets_dir.resolve()
            except Exception:
                assets_resolved = assets_dir
            for p_str in paths:
                if not p_str:
                    continue
                target = Path(p_str)
                if not self._is_allowed_local_media_file(target):
                    continue
                key = str(target)
                cur = dict(self.media_meta_map.get(key) or {})
                try:
                    in_assets = target.parent.resolve() == assets_resolved
                except Exception:
                    in_assets = False
                if "is_uploaded" not in cur:
                    cur["is_uploaded"] = in_assets
                if category is not None:
                    cur["category"] = category
                elif "category" not in cur:
                    cur["category"] = "none"
                cols = [
                    str(cid)
                    for cid in (cur.get("collections") or [])
                    if isinstance(cid, str) and cid in valid_col_ids
                ]
                if add_collection_id and add_collection_id in valid_col_ids and add_collection_id not in cols:
                    cols.append(add_collection_id)
                if remove_collection_id and remove_collection_id in cols:
                    cols = [c for c in cols if c != remove_collection_id]
                cur["collections"] = cols
                if project_id is not None:
                    cur["project_id"] = project_id
                self.media_meta_map[key] = cur
                updated += 1
            if updated > 0:
                self._save_setting("mediaLibraryMeta", self.media_meta_map)
                self.status_message = tr(f"已更新 {updated} 项素材标签。", f"Updated metadata for {updated} asset(s).")

        if updated > 0:
            self.refresh_local_media_gallery(auto_select_first=False)
            self.state_changed.emit()
            return True, self.status_message, updated
        return False, tr("未找到可更新的素材文件。", "No valid media files to update."), 0

    def create_media_collection(self, name: str) -> tuple[bool, str, Optional[Dict[str, Any]]]:
        cleaned = (name or "").strip()
        if not cleaned or len(cleaned) > 40:
            return False, tr("库名称不能为空且不超过 40 个字符。", "Collection name must be 1–40 characters."), None
        with self._state_lock:
            if any(c["name"].lower() == cleaned.lower() for c in self.media_collections):
                return False, tr(f"已存在同名库：{cleaned}", f"Collection already exists: {cleaned}"), None
            col = {
                "id": f"col_{uuid.uuid4().hex[:8]}",
                "name": cleaned,
                "created_ts": time.time(),
            }
            self.media_collections.append(col)
            self._save_setting("mediaLibraryCollections", self.media_collections)
            self.status_message = tr(f"已创建素材库「{cleaned}」。", f"Created collection '{cleaned}'.")
        self.state_changed.emit()
        return True, self.status_message, dict(col)

    def rename_media_collection(self, col_id: str, new_name: str) -> tuple[bool, str]:
        cleaned = (new_name or "").strip()
        if not cleaned or len(cleaned) > 40:
            return False, tr("库名称不能为空且不超过 40 个字符。", "Collection name must be 1–40 characters.")
        with self._state_lock:
            target = next((c for c in self.media_collections if c["id"] == col_id), None)
            if target is None:
                return False, tr("未找到目标库。", "Collection not found.")
            if any(c["id"] != col_id and c["name"].lower() == cleaned.lower() for c in self.media_collections):
                return False, tr(f"已存在同名库：{cleaned}", f"Collection already exists: {cleaned}")
            target["name"] = cleaned
            self._save_setting("mediaLibraryCollections", self.media_collections)
            self.status_message = tr(f"已重命名为「{cleaned}」。", f"Renamed collection to '{cleaned}'.")
        self.state_changed.emit()
        return True, self.status_message

    def delete_media_collection(self, col_id: str) -> tuple[bool, str]:
        with self._state_lock:
            before = len(self.media_collections)
            self.media_collections = [c for c in self.media_collections if c["id"] != col_id]
            if len(self.media_collections) == before:
                return False, tr("未找到目标库。", "Collection not found.")
            for meta in self.media_meta_map.values():
                cols = meta.get("collections")
                if isinstance(cols, list) and col_id in cols:
                    meta["collections"] = [c for c in cols if c != col_id]
            self._save_setting("mediaLibraryCollections", self.media_collections)
            self._save_setting("mediaLibraryMeta", self.media_meta_map)
            self.status_message = tr("已删除该素材库（媒体文件本身已保留）。", "Collection deleted (media files preserved).")
        self.refresh_local_media_gallery(auto_select_first=False)
        self.state_changed.emit()
        return True, self.status_message

    def select_media_project(self, project_id: str) -> tuple[bool, str]:
        pid = (project_id or "").strip()
        with self._state_lock:
            if not any(p["id"] == pid for p in self.media_projects):
                return False, tr("未找到创作项目。", "Project not found.")
            self.active_media_project_id = pid
            self._save_setting("activeMediaProjectId", pid)
        self.state_changed.emit()
        return True, ""

    def create_media_project(self, name: str) -> tuple[bool, str, Optional[Dict[str, Any]]]:
        cleaned = (name or "").strip()
        if not cleaned or len(cleaned) > 40:
            return False, tr("项目名称不能为空且不超过 40 个字符。", "Project name must be 1–40 characters."), None
        with self._state_lock:
            if any(p["name"].lower() == cleaned.lower() for p in self.media_projects):
                return False, tr(f"已存在同名项目：{cleaned}", f"Project already exists: {cleaned}"), None
            now_ts = time.time()
            proj = {
                "id": f"proj_{uuid.uuid4().hex[:8]}",
                "name": cleaned,
                "created_ts": now_ts,
                "updated_ts": now_ts,
            }
            self.media_projects.append(proj)
            self.active_media_project_id = proj["id"]
            self._save_setting("mediaProjects", self.media_projects)
            self._save_setting("activeMediaProjectId", proj["id"])
            self.status_message = tr(f"已创建创作项目「{cleaned}」。", f"Created project '{cleaned}'.")
        self.state_changed.emit()
        return True, self.status_message, dict(proj)

    def rename_media_project(self, project_id: str, new_name: str) -> tuple[bool, str]:
        cleaned = (new_name or "").strip()
        if not cleaned or len(cleaned) > 40:
            return False, tr("项目名称不能为空且不超过 40 个字符。", "Project name must be 1–40 characters.")
        with self._state_lock:
            target = next((p for p in self.media_projects if p["id"] == project_id), None)
            if target is None:
                return False, tr("未找到目标项目。", "Project not found.")
            if any(p["id"] != project_id and p["name"].lower() == cleaned.lower() for p in self.media_projects):
                return False, tr(f"已存在同名项目：{cleaned}", f"Project already exists: {cleaned}")
            target["name"] = cleaned
            target["updated_ts"] = time.time()
            self._save_setting("mediaProjects", self.media_projects)
            self.status_message = tr(f"已重命名为「{cleaned}」。", f"Renamed project to '{cleaned}'.")
        self.state_changed.emit()
        return True, self.status_message

    def delete_media_project(self, project_id: str) -> tuple[bool, str]:
        if project_id == "proj_default":
            return False, tr("默认创作项目不可删除。", "Default project cannot be deleted.")
        with self._state_lock:
            before = len(self.media_projects)
            self.media_projects = [p for p in self.media_projects if p["id"] != project_id]
            if len(self.media_projects) == before:
                return False, tr("未找到目标项目。", "Project not found.")
            for meta in self.media_meta_map.values():
                if meta.get("project_id") == project_id:
                    meta["project_id"] = "proj_default"
            if self.active_media_project_id == project_id:
                self.active_media_project_id = "proj_default"
                self._save_setting("activeMediaProjectId", "proj_default")
            self._save_setting("mediaProjects", self.media_projects)
            self._save_setting("mediaLibraryMeta", self.media_meta_map)
            self.status_message = tr("已删除项目（原素材已保留并归入默认项目）。", "Project deleted (assets preserved in Default).")
        self.refresh_local_media_gallery(auto_select_first=False)
        self.state_changed.emit()
        return True, self.status_message

    def _current_pt_day_month() -> tuple[str, str]:
        try:
            from zoneinfo import ZoneInfo

            now_pt = datetime.now(ZoneInfo("America/Los_Angeles"))
        except Exception:
            now_pt = datetime.now(timezone(timedelta(hours=-8)))
        return now_pt.strftime("%Y-%m-%d"), now_pt.strftime("%Y-%m")

    def _default_gemini_tts_usage(self) -> Dict[str, Any]:
        cur_day, cur_month = OmniHubViewModel._current_pt_day_month()
        return {
            "day_pt": cur_day,
            "day_requests": 0,
            "day_cost_usd": 0.0,
            "month_pt": cur_month,
            "month_requests": 0,
            "month_cost_usd": 0.0,
            "last_cost_usd": 0.0,
            "last_prompt_tokens": 0,
            "last_output_tokens": 0,
            "last_model_id": "",
            "rate_limit_reset_ts": 0.0,
            "rate_limit_daily_cap": 0,
            "rate_limit_model_id": "",
        }

    def _load_gemini_tts_usage(self) -> Dict[str, Any]:
        base = self._default_gemini_tts_usage()
        raw = self._settings.get("geminiTtsUsage")
        if not isinstance(raw, dict):
            return base
        for k in base:
            if k in raw:
                try:
                    if isinstance(base[k], int):
                        base[k] = max(0, int(raw[k] or 0))
                    elif isinstance(base[k], float):
                        base[k] = max(0.0, float(raw[k] or 0.0))
                    else:
                        base[k] = str(raw[k] or "")
                except Exception:
                    pass
        return base

    def get_gemini_tts_usage_snapshot(self) -> Dict[str, Any]:
        cur_day, cur_month = OmniHubViewModel._current_pt_day_month()
        now_ts = time.time()
        with self._state_lock:
            snap = dict(self.gemini_tts_usage)
        if snap.get("day_pt") != cur_day:
            snap["day_pt"] = cur_day
            snap["day_requests"] = 0
            snap["day_cost_usd"] = 0.0
        if snap.get("month_pt") != cur_month:
            snap["month_pt"] = cur_month
            snap["month_requests"] = 0
            snap["month_cost_usd"] = 0.0
        if float(snap.get("rate_limit_reset_ts") or 0.0) <= now_ts:
            snap["rate_limit_reset_ts"] = 0.0
            snap["rate_limit_daily_cap"] = 0
            snap["rate_limit_model_id"] = ""
        return snap

    def record_gemini_tts_result(self, meta: Dict[str, Any]) -> None:
        if not isinstance(meta, dict) or not meta or meta.get("cached"):
            return
        cur_day, cur_month = OmniHubViewModel._current_pt_day_month()
        now_ts = time.time()
        changed = False
        with self._state_lock:
            u = self.gemini_tts_usage
            if u.get("day_pt") != cur_day:
                u["day_pt"] = cur_day
                u["day_requests"] = 0
                u["day_cost_usd"] = 0.0
            if u.get("month_pt") != cur_month:
                u["month_pt"] = cur_month
                u["month_requests"] = 0
                u["month_cost_usd"] = 0.0

            if meta.get("rate_limited"):
                retry_sec = float(meta.get("retry_after_sec") or 0.0)
                if retry_sec > 0:
                    u["rate_limit_reset_ts"] = now_ts + retry_sec
                    u["rate_limit_daily_cap"] = max(0, int(meta.get("limit") or 0))
                    u["rate_limit_model_id"] = str(meta.get("model_id") or "")
                    changed = True
            else:
                cost = max(0.0, float(meta.get("cost_usd") or 0.0))
                u["day_requests"] = int(u.get("day_requests") or 0) + 1
                u["month_requests"] = int(u.get("month_requests") or 0) + 1
                u["day_cost_usd"] = round(float(u.get("day_cost_usd") or 0.0) + cost, 6)
                u["month_cost_usd"] = round(float(u.get("month_cost_usd") or 0.0) + cost, 6)
                u["last_cost_usd"] = round(cost, 6)
                u["last_prompt_tokens"] = max(0, int(meta.get("prompt_tokens") or 0))
                u["last_output_tokens"] = max(0, int(meta.get("output_tokens") or 0))
                u["last_model_id"] = str(meta.get("model_id") or "")
                cur_lock_model = str(u.get("rate_limit_model_id") or "")
                if not cur_lock_model or cur_lock_model == u["last_model_id"]:
                    u["rate_limit_reset_ts"] = 0.0
                    u["rate_limit_daily_cap"] = 0
                    u["rate_limit_model_id"] = ""
                changed = True

            if changed:
                self._save_setting("geminiTtsUsage", self.gemini_tts_usage)
        if changed:
            self.state_changed.emit()

    def _load_audio_gemini_model(self) -> str:
        from windows_app import ai_studio_client as _asc

        return _asc.normalize_gemini_tts_model(str(self._settings.get("audioGeminiModel") or ""))

    def set_audio_gemini_model(self, model_id: str) -> None:
        from windows_app import ai_studio_client as _asc

        resolved = _asc.normalize_gemini_tts_model(model_id)
        with self._state_lock:
            self.audio_gemini_model = resolved
            self._save_setting("audioGeminiModel", resolved)
        self.state_changed.emit()

    def _load_gemini_custom_voices(self) -> List[Dict[str, str]]:
        from windows_app import ai_studio_client as _asc

        valid_base_ids = {v["id"] for v in _asc.GEMINI_TTS_VOICES}
        raw = self._settings.get("geminiCustomVoices")
        out: List[Dict[str, str]] = []
        if not isinstance(raw, list):
            return out
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            pid = str(entry.get("id") or "").strip()
            name = str(entry.get("name") or "").strip()[:48]
            base_voice = str(entry.get("base_voice") or "Kore").strip()
            if base_voice not in valid_base_ids:
                base_voice = "Kore"
            style_instruct = str(entry.get("style_instruct") or "").strip()[:2000]
            cloud_voice_id = str(entry.get("cloud_voice_id") or "").strip()
            if not pid or not name:
                continue
            item: Dict[str, str] = {
                "id": pid,
                "name": name,
                "base_voice": base_voice,
                "style_instruct": style_instruct,
            }
            if cloud_voice_id:
                item["cloud_voice_id"] = cloud_voice_id
            out.append(item)
        return out

    def save_gemini_custom_voice(
        self,
        name: str,
        base_voice: str,
        style_instruct: str = "",
        preset_id: str = "",
        cloud_voice_id: Optional[str] = None,
    ) -> tuple[bool, str, Optional[Dict[str, str]]]:
        from windows_app import ai_studio_client as _asc

        cleaned_name = (name or "").strip()
        if not cleaned_name or len(cleaned_name) > 48:
            return False, tr("预设名称不能为空且不超过 48 个字符。", "Preset name must be 1-48 characters."), None
        valid_base_ids = {v["id"] for v in _asc.GEMINI_TTS_VOICES}
        resolved_base = (base_voice or "Kore").strip()
        if resolved_base not in valid_base_ids:
            resolved_base = "Kore"
        cleaned_style = (style_instruct or "").strip()[:2000]
        target_id = (preset_id or "").strip()

        with self._state_lock:
            preset: Optional[Dict[str, str]] = None
            if target_id:
                for item in self.gemini_custom_voices:
                    if item.get("id") == target_id:
                        item["name"] = cleaned_name
                        item["base_voice"] = resolved_base
                        item["style_instruct"] = cleaned_style
                        if cloud_voice_id is not None:
                            cleaned_cvid = str(cloud_voice_id or "").strip()
                            if cleaned_cvid:
                                item["cloud_voice_id"] = cleaned_cvid
                            else:
                                item.pop("cloud_voice_id", None)
                        preset = dict(item)
                        break
            if preset is None:
                preset = {
                    "id": f"gvoice_{uuid.uuid4().hex[:8]}",
                    "name": cleaned_name,
                    "base_voice": resolved_base,
                    "style_instruct": cleaned_style,
                }
                cleaned_cvid = str(cloud_voice_id or "").strip() if cloud_voice_id is not None else ""
                if cleaned_cvid:
                    preset["cloud_voice_id"] = cleaned_cvid
                self.gemini_custom_voices.insert(0, preset)
            self._save_setting("geminiCustomVoices", self.gemini_custom_voices)
            self.active_gemini_custom_voice_id = preset["id"]
            self.audio_gemini_voice = resolved_base
            self.audio_instruct = cleaned_style
            msg = tr(f"已保存自定义音色「{cleaned_name}」。", f"Saved custom voice '{cleaned_name}'.")
        self.state_changed.emit()
        return True, msg, preset

    def design_gemini_cloud_voice(
        self,
        name: str,
        base_voice: str,
        style_instruct: str,
        preset_id: str = "",
        model_id: str = "",
    ) -> tuple[bool, str, Optional[Dict[str, str]], str]:
        from windows_app import ai_studio_client as _asc

        ok, res = _asc.create_cloud_designed_voice(
            api_key=str(getattr(self, "ai_studio_api_key", "") or ""),
            display_name=name,
            description=style_instruct,
            base_voice=base_voice,
            model_id=model_id or self.audio_gemini_model or _asc.DEFAULT_GEMINI_TTS_MODEL,
            language=getattr(self, "language", "zh"),
        )
        if not ok:
            err_msg = str(res.get("error") or tr("云端声音设计失败。", "Cloud voice design failed."))
            self.append_console_line(f"[Gemini Voice Design] {err_msg}")
            return False, err_msg, None, ""
        cloud_vid = str(res.get("cloud_voice_id") or "").strip()
        sample_url = str(res.get("sample_audio_data_url") or "")
        saved_ok, saved_msg, preset = self.save_gemini_custom_voice(
            name=name,
            base_voice=base_voice,
            style_instruct=style_instruct,
            preset_id=preset_id,
            cloud_voice_id=cloud_vid,
        )
        if not saved_ok:
            return False, saved_msg, None, ""
        return (
            True,
            tr(
                f"已生成并绑定云端专属音色「{name}」。",
                f"Created and bound cloud voice '{name}'.",
            ),
            preset,
            sample_url,
        )

    def _resolve_active_cloud_voice_id(self, voice_name: str) -> str:
        active_id = (self.active_gemini_custom_voice_id or "").strip()
        if not active_id:
            return ""
        for item in self.gemini_custom_voices:
            if item.get("id") == active_id:
                cvid = str(item.get("cloud_voice_id") or "").strip()
                if cvid and str(item.get("base_voice") or "") == voice_name:
                    return cvid
                return ""
        return ""

    def delete_gemini_custom_voice(self, preset_id: str) -> tuple[bool, str]:
        target_id = (preset_id or "").strip()
        if not target_id:
            return False, tr("未指定要删除的音色预设。", "Missing preset id.")
        removed_cloud_vid = ""
        with self._state_lock:
            kept: List[Dict[str, str]] = []
            for it in self.gemini_custom_voices:
                if it.get("id") == target_id:
                    removed_cloud_vid = str(it.get("cloud_voice_id") or "").strip()
                else:
                    kept.append(it)
            if len(kept) == len(self.gemini_custom_voices):
                return False, tr("未找到该自定义音色预设。", "Custom voice preset not found.")
            self.gemini_custom_voices = kept
            if self.active_gemini_custom_voice_id == target_id:
                self.active_gemini_custom_voice_id = ""
            self._save_setting("geminiCustomVoices", self.gemini_custom_voices)
            msg = tr("已删除自定义音色预设。", "Deleted custom voice preset.")
        api_key = str(getattr(self, "ai_studio_api_key", "") or "").strip()
        if removed_cloud_vid and api_key:
            def _cleanup_cloud_voice() -> None:
                from windows_app import ai_studio_client as _asc

                _asc.delete_cloud_designed_voice(api_key=api_key, cloud_voice_id=removed_cloud_vid)

            threading.Thread(target=_cleanup_cloud_voice, daemon=True).start()
        self.state_changed.emit()
        return True, msg

    def _get_clone_voices_dir(self) -> Path:
        cv_dir = get_app_config_dir() / "clone_voices"
        cv_dir.mkdir(parents=True, exist_ok=True)
        return cv_dir

    def _load_clone_voice_presets(self) -> List[Dict[str, Any]]:
        raw = self._settings.get("cloneVoicePresets")
        out: List[Dict[str, Any]] = []
        if not isinstance(raw, list):
            return out
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            pid = str(entry.get("id") or "").strip()
            name = str(entry.get("name") or "").strip()[:48]
            ref_path = str(entry.get("ref_audio_path") or "").strip()
            if not pid or not name or not ref_path:
                continue
            if not Path(ref_path).is_file():
                continue
            ref_filename = str(entry.get("ref_filename") or Path(ref_path).name).strip()[:120]
            ref_text = str(entry.get("ref_text") or "").strip()[:1000]
            notes = str(entry.get("notes") or "").strip()[:200]
            try:
                exag = round(max(0.0, min(1.5, float(entry.get("exaggeration", 0.5)))), 2)
            except Exception:
                exag = 0.5
            try:
                pace = round(max(0.1, min(1.0, float(entry.get("pace_cfg", 0.4)))), 2)
            except Exception:
                pace = 0.4
            out.append(
                {
                    "id": pid,
                    "name": name,
                    "ref_audio_path": ref_path,
                    "ref_filename": ref_filename,
                    "ref_text": ref_text,
                    "exaggeration": exag,
                    "pace_cfg": pace,
                    "notes": notes,
                    "created_at": str(entry.get("created_at") or ""),
                }
            )
        return out

    def _load_active_clone_voice_id(self) -> str:
        raw_id = str(self._settings.get("activeCloneVoiceId") or "").strip()
        if not raw_id:
            return ""
        for item in self.clone_voice_presets:
            if item.get("id") == raw_id:
                self.audio_exaggeration = float(item.get("exaggeration", 0.5))
                self.audio_pace_cfg = float(item.get("pace_cfg", 0.4))
                if item.get("ref_text"):
                    self.audio_ref_text = str(item["ref_text"])
                return raw_id
        return ""

    def import_clone_voice_audio(
        self,
        filename: str,
        content: bytes,
    ) -> Tuple[bool, str, Optional[Dict[str, str]]]:
        if not content:
            return False, tr("上传文件为空。", "Uploaded file is empty."), None
        orig_name = Path(str(filename or "voice_sample.wav")).name
        safe_stem = re.sub(r'[\\/:*?"<>|]+', "_", Path(orig_name).stem).strip("._ ") or "voice_sample"
        ext = Path(orig_name).suffix.lower()
        if ext not in (AUDIO_MEDIA_EXTS | VIDEO_MEDIA_EXTS):
            return (
                False,
                tr("仅支持 WAV / MP3 / FLAC / M4A / OGG 音频或 MP4 / MOV / WEBM 视频。", "Unsupported audio/video format."),
                None,
            )

        cv_dir = self._get_clone_voices_dir()
        token = uuid.uuid4().hex[:10]
        raw_path = cv_dir / f"_staging_{token}{ext}"
        try:
            raw_path.write_bytes(content)
        except Exception as exc:
            return False, tr(f"保存样音失败：{exc}", f"Failed to save sample: {exc}"), None

        if ext in VIDEO_MEDIA_EXTS:
            ffmpeg_bin = shutil.which("ffmpeg")
            if not ffmpeg_bin:
                try:
                    raw_path.unlink(missing_ok=True)
                except Exception:
                    pass
                return (
                    False,
                    tr("未检测到 ffmpeg，请先转换为 WAV/MP3 音频后再上传。", "ffmpeg not found; please upload an audio file instead."),
                    None,
                )
            wav_path = cv_dir / f"_staging_{token}.wav"
            try:
                proc = subprocess.run(
                    [
                        ffmpeg_bin,
                        "-y",
                        "-i",
                        str(raw_path),
                        "-vn",
                        "-af",
                        "highpass=f=70,loudnorm=I=-16:TP=-1.5:LRA=11",
                        "-ac",
                        "1",
                        "-ar",
                        "24000",
                        "-c:a",
                        "pcm_s16le",
                        str(wav_path),
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    timeout=60,
                    check=False,
                )
            except Exception as exc:
                raw_path.unlink(missing_ok=True)
                wav_path.unlink(missing_ok=True)
                return False, tr(f"提取视频人声失败：{exc}", f"Audio extraction failed: {exc}"), None
            raw_path.unlink(missing_ok=True)
            if proc.returncode != 0 or not wav_path.is_file() or wav_path.stat().st_size <= 44:
                wav_path.unlink(missing_ok=True)
                return False, tr("视频中未提取到有效音轨，请换一个文件。", "No valid audio track found in video."), None
            display_name = f"{safe_stem}.wav"
            final_path = wav_path
        else:
            display_name = f"{safe_stem}{ext}"
            final_path = raw_path

        return (
            True,
            tr("样音已就绪。", "Sample audio ready."),
            {
                "path": str(final_path),
                "filename": display_name,
                "staging": final_path.name,
            },
        )

    def save_clone_voice_preset(
        self,
        name: str,
        source_audio_path: str = "",
        ref_text: str = "",
        exaggeration: float = 0.5,
        pace_cfg: float = 0.4,
        notes: str = "",
        preset_id: str = "",
        source_filename: str = "",
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        cleaned_name = (name or "").strip()[:48]
        if not cleaned_name:
            return False, tr("请输入音色名称（不超过 48 个字符）。", "Please enter a voice name (max 48 chars)."), None
        try:
            exag = round(max(0.0, min(1.5, float(exaggeration))), 2)
        except Exception:
            exag = 0.5
        try:
            pace = round(max(0.1, min(1.0, float(pace_cfg))), 2)
        except Exception:
            pace = 0.4
        cleaned_ref_text = (ref_text or "").strip()[:1000]
        cleaned_notes = (notes or "").strip()[:200]
        target_id = (preset_id or "").strip()
        src_str = (source_audio_path or "").strip()
        cv_dir = self._get_clone_voices_dir()
        cv_root = cv_dir.resolve()

        def _copy_audio_into_store(src_path: Path, voice_id: str) -> Tuple[bool, str, Optional[Path]]:
            if not self._is_allowed_local_media_file(src_path):
                return False, tr("所选样音文件不存在或不可访问。", "Selected sample file not found."), None
            ext = src_path.suffix.lower()
            if ext not in AUDIO_MEDIA_EXTS:
                return False, tr("请选择有效的音频文件（WAV/MP3/FLAC/M4A/OGG）。", "Please select a valid audio file."), None
            dst = cv_dir / f"{voice_id}{ext}"
            try:
                if src_path.resolve() != dst.resolve():
                    shutil.copy2(str(src_path), str(dst))
                    if (
                        src_path.resolve().parent == cv_root
                        and src_path.name.startswith("_staging_")
                    ):
                        src_path.unlink(missing_ok=True)
            except Exception as exc:
                return False, tr(f"保存样音副本失败：{exc}", f"Failed to copy sample audio: {exc}"), None
            return True, "", dst

        with self._state_lock:
            preset: Optional[Dict[str, Any]] = None
            if target_id:
                for item in self.clone_voice_presets:
                    if item.get("id") == target_id:
                        old_path_str = str(item.get("ref_audio_path") or "")
                        if src_str and Path(src_str).resolve() != Path(old_path_str).resolve():
                            ok_cp, err_cp, new_dst = _copy_audio_into_store(Path(src_str), target_id)
                            if not ok_cp or new_dst is None:
                                return False, err_cp, None
                            item["ref_audio_path"] = str(new_dst)
                            item["ref_filename"] = (source_filename or Path(src_str).name).strip()[:120]
                            if old_path_str:
                                old_p = Path(old_path_str)
                                try:
                                    if old_p.resolve() != new_dst.resolve() and old_p.resolve().parent == cv_root:
                                        old_p.unlink(missing_ok=True)
                                except Exception:
                                    pass
                        item["name"] = cleaned_name
                        item["ref_text"] = cleaned_ref_text
                        item["exaggeration"] = exag
                        item["pace_cfg"] = pace
                        item["notes"] = cleaned_notes
                        preset = dict(item)
                        break
            if preset is None:
                if not src_str:
                    return False, tr("请先选择或上传一段参考样音。", "Please pick or upload a reference audio clip first."), None
                new_id = f"cv_{uuid.uuid4().hex[:8]}"
                ok_cp, err_cp, dst_path = _copy_audio_into_store(Path(src_str), new_id)
                if not ok_cp or dst_path is None:
                    return False, err_cp, None
                preset = {
                    "id": new_id,
                    "name": cleaned_name,
                    "ref_audio_path": str(dst_path),
                    "ref_filename": (source_filename or Path(src_str).name).strip()[:120],
                    "ref_text": cleaned_ref_text,
                    "exaggeration": exag,
                    "pace_cfg": pace,
                    "notes": cleaned_notes,
                    "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                }
                self.clone_voice_presets.insert(0, preset)
                preset = dict(preset)
            self._save_setting("cloneVoicePresets", self.clone_voice_presets)
            if self.active_clone_voice_id == preset["id"]:
                self.audio_exaggeration = float(preset["exaggeration"])
                self.audio_pace_cfg = float(preset["pace_cfg"])
                if preset.get("ref_text"):
                    self.audio_ref_text = str(preset["ref_text"])
        self.state_changed.emit()
        return True, tr(f"已保存克隆音色「{cleaned_name}」。", f"Saved clone voice '{cleaned_name}'."), preset

    def select_clone_voice_preset(self, preset_id: str) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        pid = (preset_id or "").strip()
        with self._state_lock:
            if not pid:
                self.active_clone_voice_id = ""
                self._save_setting("activeCloneVoiceId", "")
                self.state_changed.emit()
                return True, tr("已取消选中克隆音色。", "Cleared active clone voice."), None
            found: Optional[Dict[str, Any]] = None
            for item in self.clone_voice_presets:
                if item.get("id") == pid:
                    found = dict(item)
                    break
            if found is None:
                return False, tr("未找到该克隆音色。", "Clone voice preset not found."), None
            if not Path(str(found.get("ref_audio_path") or "")).is_file():
                return False, tr("该音色绑定的样音文件已丢失，请重新上传。", "Reference audio file is missing."), None
            self.active_clone_voice_id = pid
            self.audio_exaggeration = float(found.get("exaggeration", 0.5))
            self.audio_pace_cfg = float(found.get("pace_cfg", 0.4))
            if found.get("ref_text"):
                self.audio_ref_text = str(found["ref_text"])
            self._save_setting("activeCloneVoiceId", pid)
        self.state_changed.emit()
        return True, tr(f"已切换至克隆音色「{found['name']}」。", f"Selected clone voice '{found['name']}'."), found

    def delete_clone_voice_preset(self, preset_id: str) -> Tuple[bool, str]:
        target_id = (preset_id or "").strip()
        if not target_id:
            return False, tr("未指定要删除的克隆音色。", "Missing clone voice id.")
        cv_root = self._get_clone_voices_dir().resolve()
        removed_path = ""
        with self._state_lock:
            kept: List[Dict[str, Any]] = []
            for it in self.clone_voice_presets:
                if it.get("id") == target_id:
                    removed_path = str(it.get("ref_audio_path") or "")
                else:
                    kept.append(it)
            if len(kept) == len(self.clone_voice_presets):
                return False, tr("未找到该克隆音色。", "Clone voice preset not found.")
            self.clone_voice_presets = kept
            self._save_setting("cloneVoicePresets", self.clone_voice_presets)
            if self.active_clone_voice_id == target_id:
                self.active_clone_voice_id = ""
                self._save_setting("activeCloneVoiceId", "")
        if removed_path:
            try:
                p = Path(removed_path)
                if p.resolve().parent == cv_root:
                    p.unlink(missing_ok=True)
            except Exception:
                pass
        self.state_changed.emit()
        return True, tr("已删除克隆音色。", "Deleted clone voice.")

    def set_ai_studio_api_key(self, api_key: str) -> None:
        cleaned = (api_key or "").strip()
        with self._state_lock:
            self.ai_studio_api_key = cleaned
            self.ai_studio_test_ok = None
            self.ai_studio_test_message = ""
            self._save_setting("aiStudioApiKey", protect_secret_text(cleaned))
            self.status_message = tr("已保存 Google AI Studio API Key。", "Saved Google AI Studio API Key.")
        self.state_changed.emit()

    def set_hf_token(self, token: str) -> None:
        cleaned = (token or "").strip()
        with self._state_lock:
            self.hf_token = cleaned
            self._save_setting("hfToken", protect_secret_text(cleaned))
        self.state_changed.emit()

    def _compute_app_lock_active(self) -> bool:
        if not self.app_lock_enabled:
            return False
        if self.app_lock_pass_hash:
            return True
        if self.app_lock_unlock_method == "windows_hello":
            hello_ok, _ = check_windows_hello_available()
            return bool(hello_ok)
        return False

    def set_security_callbacks(
        self,
        *,
        hide_embeds: Optional[Callable[[], None]] = None,
        wipe_webviews: Optional[Callable[[], None]] = None,
    ) -> None:
        self._app_lock_hide_callback = hide_embeds
        self._webview_wipe_callback = wipe_webviews

    def configure_app_lock(
        self,
        *,
        enabled: Optional[bool] = None,
        new_passcode: Optional[str] = None,
        current_passcode: Optional[str] = None,
        unlock_method: Optional[str] = None,
        auto_lock_minutes: Optional[int] = None,
    ) -> Tuple[bool, str]:
        with self._state_lock:
            target_method = (
                unlock_method
                if (unlock_method is not None and unlock_method in ("passcode", "windows_hello"))
                else self.app_lock_unlock_method
            )
            needs_auth = bool(self.app_lock_pass_hash and (new_passcode or enabled is False))
            if needs_auth:
                if not verify_app_passcode(str(current_passcode or ""), self.app_lock_pass_hash):
                    return False, tr("当前应用密码验证失败。", "Current passcode is incorrect.")

            if new_passcode is not None and new_passcode != "":
                cleaned_pin = str(new_passcode)
                if len(cleaned_pin) < 4:
                    return False, tr("应用密码至少需要 4 位字符。", "Passcode must be at least 4 characters.")
                self.app_lock_pass_hash = hash_app_passcode(cleaned_pin)
                self._save_setting("appLockPassHash", self.app_lock_pass_hash)

            if unlock_method is not None and unlock_method in ("passcode", "windows_hello"):
                if unlock_method == "windows_hello":
                    hello_ok, hello_msg = check_windows_hello_available()
                    if not hello_ok:
                        return False, tr(f"本机暂未就绪 Windows Hello：{hello_msg}", f"Windows Hello unavailable: {hello_msg}")
                self.app_lock_unlock_method = unlock_method
                self._save_setting("appLockUnlockMethod", unlock_method)

            if enabled is not None:
                if enabled:
                    if target_method == "windows_hello":
                        hello_ok, hello_msg = check_windows_hello_available()
                        if not hello_ok and not self.app_lock_pass_hash:
                            return False, tr(
                                f"本机暂未就绪 Windows Hello（{hello_msg}），请先设置应用密码或系统 PIN。",
                                f"Windows Hello unavailable ({hello_msg}). Set an app passcode instead.",
                            )
                    elif not self.app_lock_pass_hash:
                        return False, tr("请先设置应用密码后再开启启动锁。", "Please set an app passcode first.")
                self.app_lock_enabled = bool(enabled)
                self._save_setting("appLockEnabled", self.app_lock_enabled)
                if not self.app_lock_enabled:
                    self.app_locked = False

            if auto_lock_minutes is not None:
                mins = int(auto_lock_minutes)
                if mins in (0, 5, 15, 30, 60):
                    self.app_lock_auto_lock_minutes = mins
                    self._save_setting("appLockAutoLockMinutes", mins)

            self.status_message = tr("已更新应用安全锁设置。", "App lock settings updated.")
        self.state_changed.emit()
        return True, self.status_message

    def reset_app_lock_with_hello(
        self,
        *,
        new_passcode: Optional[str] = None,
        disable_lock: bool = False,
    ) -> Tuple[bool, str]:
        hello_ok, hello_msg = check_windows_hello_available()
        if not hello_ok:
            return False, tr(f"本机 Windows Hello 不可用：{hello_msg}", f"Windows Hello unavailable: {hello_msg}")

        prompt = (
            tr("请验证身份以关闭 OmniHub 安全锁", "Verify identity to disable OmniHub app lock")
            if disable_lock
            else tr("请验证身份以重设 OmniHub 自定义密码", "Verify identity to reset OmniHub passcode")
        )
        owner_hwnd = self._resolve_window_hwnd()
        ok, msg = (
            verify_with_windows_hello(prompt, hwnd=owner_hwnd)
            if owner_hwnd
            else verify_with_windows_hello(prompt)
        )
        if not ok:
            return False, msg

        with self._state_lock:
            if disable_lock:
                self.app_lock_enabled = False
                self.app_locked = False
                self._save_setting("appLockEnabled", False)
                self.status_message = tr("已通过 Windows Hello 验证并关闭安全锁。", "App lock disabled via Windows Hello.")
            elif new_passcode is not None and str(new_passcode) != "":
                cleaned_pin = str(new_passcode)
                if len(cleaned_pin) < 4:
                    return False, tr("应用密码至少需要 4 位字符。", "Passcode must be at least 4 characters.")
                self.app_lock_pass_hash = hash_app_passcode(cleaned_pin)
                self.app_lock_enabled = True
                self.app_locked = False
                self._save_setting("appLockPassHash", self.app_lock_pass_hash)
                self._save_setting("appLockEnabled", True)
                self.status_message = tr("已通过 Windows Hello 验证并重设应用密码。", "Passcode reset via Windows Hello.")
            else:
                self.app_lock_pass_hash = ""
                self.app_lock_unlock_method = "windows_hello"
                self.app_lock_enabled = True
                self.app_locked = False
                self._save_setting("appLockPassHash", "")
                self._save_setting("appLockUnlockMethod", "windows_hello")
                self._save_setting("appLockEnabled", True)
                self.status_message = tr("已清除原密码，并保持 Windows Hello 安全锁保护。", "Passcode cleared; Windows Hello lock active.")
        self.state_changed.emit()
        return True, self.status_message

    def forgot_passcode_wipe_and_reset(self) -> Tuple[bool, str]:
        with self._state_lock:
            self.app_lock_enabled = False
            self.app_lock_pass_hash = ""
            self.app_lock_unlock_method = "passcode"
            self.app_locked = False
            self._save_setting("appLockEnabled", False)
            self._save_setting("appLockPassHash", "")
            self._save_setting("appLockUnlockMethod", "passcode")
        self.logout_google_account(clear_local_data=True)
        with self._state_lock:
            self.status_message = tr(
                "已清空本机账号与敏感密钥并解除应用安全锁。",
                "Cleared local account/keys and removed app lock.",
            )
        self.state_changed.emit()
        return True, self.status_message

    def lock_app(self) -> Tuple[bool, str]:
        with self._state_lock:
            if not self._compute_app_lock_active():
                return False, tr("尚未启用应用安全锁。", "App lock is not enabled.")
            self.app_locked = True
            self.status_message = tr("应用已锁定。", "App locked.")
        if self._app_lock_hide_callback is not None:
            try:
                self._app_lock_hide_callback()
            except Exception:
                pass
        self.state_changed.emit()
        return True, self.status_message

    def unlock_with_passcode(self, passcode: str) -> Tuple[bool, str]:
        with self._state_lock:
            if not self.app_locked:
                return True, tr("已解锁。", "Unlocked.")
            if not self.app_lock_pass_hash:
                return False, tr("当前未配置自设应用密码，请使用 Windows Hello 解锁。", "No app passcode configured; use Windows Hello.")
            if not verify_app_passcode(str(passcode or ""), self.app_lock_pass_hash):
                return False, tr("应用密码不正确，请重试。", "Incorrect passcode.")
            self.app_locked = False
            self.status_message = tr("验证通过，欢迎回来。", "Welcome back.")
        self.state_changed.emit()
        return True, self.status_message

    def unlock_with_windows_hello(self) -> Tuple[bool, str]:
        if not self.app_locked:
            return True, tr("已解锁。", "Unlocked.")
        prompt = tr("请验证身份以解锁 OmniHub", "Verify identity to unlock OmniHub")
        owner_hwnd = self._resolve_window_hwnd()
        ok, msg = (
            verify_with_windows_hello(prompt, hwnd=owner_hwnd)
            if owner_hwnd
            else verify_with_windows_hello(prompt)
        )
        if ok:
            with self._state_lock:
                self.app_locked = False
                self.status_message = tr("Windows Hello 验证通过，已解锁。", "Unlocked via Windows Hello.")
            self.state_changed.emit()
            return True, self.status_message
        return False, msg

    def app_lock_snapshot(self) -> Dict[str, Any]:
        hello_ok, hello_msg = check_windows_hello_available()
        enabled_effective = bool(
            self.app_lock_enabled
            and (self.app_lock_pass_hash or (self.app_lock_unlock_method == "windows_hello" and hello_ok))
        )
        return {
            "enabled": enabled_effective,
            "has_passcode": bool(self.app_lock_pass_hash),
            "locked": bool(self.app_locked),
            "unlock_method": self.app_lock_unlock_method,
            "auto_lock_minutes": self.app_lock_auto_lock_minutes,
            "windows_hello_available": hello_ok,
            "windows_hello_status": hello_msg,
            "dpapi_supported": sys.platform == "win32",
        }

    def get_default_local_research_dir(self) -> Path:
        return get_default_local_save_dir(create=False).parent / "Research"

    def get_local_research_dir(self) -> Path:
        custom = str(self._settings.get("localResearchDir") or "").strip()
        if custom:
            p = Path(custom)
        else:
            p = self.get_default_local_research_dir()
        p.mkdir(parents=True, exist_ok=True)
        return p

    def set_local_research_dir(self, path_str: Optional[str]) -> Tuple[bool, str]:
        """Set or reset the local research & notebook storage directory."""
        cleaned = str(path_str or "").strip()
        default_dir = self.get_default_local_research_dir()
        if cleaned:
            try:
                resolved = Path(cleaned).expanduser().resolve()
                resolved.mkdir(parents=True, exist_ok=True)
                probe = resolved / f".omnihub_write_probe_{int(time.time() * 1000)}"
                probe.write_text("ok", encoding="utf-8")
                probe.unlink(missing_ok=True)
            except Exception as exc:
                err = tr(f"目录不可用或无写入权限：{exc}", f"Invalid or unwritable folder: {exc}")
                self.status_message = err
                self.state_changed.emit()
                return False, err
            try:
                is_default = resolved.resolve() == default_dir.resolve()
            except Exception:
                is_default = False
        else:
            is_default = True
            resolved = default_dir

        if is_default:
            default_dir.mkdir(parents=True, exist_ok=True)
            self._save_setting("localResearchDir", "")
            resolved = default_dir
            self.status_message = tr(
                f"研究与笔记归档目录已恢复默认：{resolved}",
                f"Research folder reset to default: {resolved}",
            )
        else:
            self._save_setting("localResearchDir", str(resolved))
            self.status_message = tr(
                f"研究与笔记归档目录已更新：{resolved}",
                f"Research folder updated: {resolved}",
            )

        if hasattr(self, "notebook_store"):
            self.notebook_store.set_root_dir(resolved)
        self.state_changed.emit()
        return True, str(resolved)

    def _is_allowed_research_file(self, target: Path) -> bool:
        try:
            resolved = target.resolve()
        except Exception:
            return False
        if not resolved.exists() or not resolved.is_file():
            return False
        research_root = self.get_local_research_dir().resolve()
        if resolved == research_root or research_root in resolved.parents:
            return True
        return self._is_allowed_local_media_file(resolved)

    def _persist_research_tasks(self) -> None:
        with self._state_lock:
            self.research_tasks = self.research_tasks[:40]
            self._save_setting("researchTasks", self.research_tasks)

    def _update_research_task(self, task_id: str, **updates: Any) -> Optional[Dict[str, Any]]:
        target_copy: Optional[Dict[str, Any]] = None
        with self._state_lock:
            for idx, t in enumerate(self.research_tasks):
                if t.get("id") == task_id:
                    updated = {**t, **updates, "updated_ts": time.time()}
                    self.research_tasks[idx] = updated
                    target_copy = dict(updated)
                    break
            if target_copy is not None:
                self._save_setting("researchTasks", self.research_tasks[:40])
        self.state_changed.emit()
        return target_copy

    def test_ai_studio_key(self, override_key: str = "") -> None:
        if self.ai_studio_test_busy:
            return
        key = (override_key or "").strip() or self.ai_studio_api_key
        self.ai_studio_test_busy = True
        self.ai_studio_test_ok = None
        self.ai_studio_test_message = tr("正在测试 Google AI Studio API 连通性...", "Testing Google AI Studio API...")
        self.state_changed.emit()

        def worker() -> None:
            ok, msg = ai_studio_client.test_api_key(key)

            def apply_ui() -> None:
                self.ai_studio_test_busy = False
                self.ai_studio_test_ok = ok
                self.ai_studio_test_message = msg
                self.status_message = msg
                self.append_console_line(f"[AI Studio] {msg}")
                self.state_changed.emit()

            self._dispatch_ui(apply_ui)

        threading.Thread(target=worker, daemon=True).start()

    def start_research_task(
        self,
        prompt: str,
        mode: str = "deep_research",
        title: str = "",
        attachment_paths: Optional[List[str]] = None,
        auto_sync_drive: bool = False,
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        clean_prompt = (prompt or "").strip()
        if not clean_prompt:
            return False, tr("请输入研究课题或提问内容。", "Please enter a research topic."), None
        if not self.ai_studio_api_key:
            return False, tr("请先前往「AI 服务 & 外部接入」配置 Google AI Studio API Key。", "Configure Google AI Studio API Key first."), None

        norm_mode = "gemini_search" if mode == "gemini_search" else "deep_research"
        now_ts = time.time()
        task_id = f"res_{int(now_ts)}_{uuid.uuid4().hex[:6]}"
        clean_title = (title or "").strip()[:80] or clean_prompt.splitlines()[0][:48]
        task_obj: Dict[str, Any] = {
            "id": task_id,
            "kind": norm_mode,
            "title": clean_title,
            "prompt": clean_prompt,
            "status": "running",
            "step_text": (
                tr("正在提交 Deep Research 后台研究队列...", "Submitting Deep Research interaction...")
                if norm_mode == "deep_research"
                else tr("正在调用 Gemini 搜索研究...", "Running Gemini Search research...")
            ),
            "interaction_id": "",
            "report_markdown": "",
            "output_path": "",
            "source_media_path": "",
            "drive_synced": False,
            "drive_file_id": "",
            "drive_web_link": "",
            "drive_error": "",
            "error": "",
            "created_ts": now_ts,
            "updated_ts": now_ts,
        }
        with self._state_lock:
            self._research_cancel_flags[task_id] = False
            self.research_tasks.insert(0, task_obj)
            self.research_tasks = self.research_tasks[:40]
            self._save_setting("researchTasks", self.research_tasks)
        self.append_console_line(f"[AI Research] 启动任务: {clean_title} ({norm_mode})")
        self.state_changed.emit()

        safe_attachments = [str(p).strip() for p in (attachment_paths or []) if str(p).strip()]
        api_key = self.ai_studio_api_key

        def worker() -> None:
            try:
                # Read allowed local text attachments as context
                att_chunks: List[str] = []
                for raw_att in safe_attachments[:5]:
                    att_path = Path(raw_att)
                    if not self._is_allowed_research_file(att_path):
                        continue
                    ext = att_path.suffix.lower()
                    if ext in {".md", ".txt", ".csv", ".json", ".srt", ".py", ".ts", ".tsx"}:
                        txt = att_path.read_text(encoding="utf-8", errors="ignore")[:30000]
                        att_chunks.append(f"### 附件：{att_path.name}\n\n{txt}")
                    elif ext == ".pdf":
                        self._update_research_task(
                            task_id,
                            step_text=tr(f"正在解析 PDF 底稿：{att_path.name}...", f"Reading PDF attachment: {att_path.name}..."),
                        )
                        try:
                            extracted = ai_studio_client.analyze_media_file(
                                api_key,
                                att_path,
                                analysis_mode="storyboard_analysis",
                                extra_prompt="请完整提取这份文档的核心要点、数据与结论摘要，用于后续深度研究。",
                            )
                            att_chunks.append(f"### 附件文档：{att_path.name}\n\n{extracted}")
                        except Exception as pdf_exc:
                            att_chunks.append(f"### 附件文档：{att_path.name}\n\n（提取失败：{pdf_exc}）")

                att_context = "\n\n---\n\n".join(att_chunks)
                report_md = ""
                if norm_mode == "gemini_search":
                    report_md = ai_studio_client.run_gemini_search_research(
                        api_key,
                        clean_prompt,
                        attachment_context=att_context,
                    )
                else:
                    created = ai_studio_client.start_deep_research_interaction(
                        api_key,
                        clean_prompt,
                        attachment_context=att_context,
                    )
                    inter_id = str(created.get("id") or "")
                    self._update_research_task(
                        task_id,
                        interaction_id=inter_id,
                        step_text=tr("Deep Research 已受理，正在检索交叉核验资料...", "Deep Research queued, researching sources..."),
                    )
                    deadline = time.time() + 1500
                    while time.time() < deadline:
                        if self._research_cancel_flags.get(task_id):
                            self._update_research_task(
                                task_id,
                                status="cancelled",
                                step_text=tr("已手动停止研究任务", "Cancelled by user"),
                            )
                            return
                        status_data = ai_studio_client.get_interaction(api_key, inter_id)
                        st, step_sum, out_text = ai_studio_client.extract_interaction_result(status_data)
                        if st == "completed":
                            report_md = out_text or tr("研究已完成，但返回正文为空。", "Completed with empty text.")
                            break
                        if st in {"failed", "cancelled", "error"}:
                            err_obj = status_data.get("error") or {}
                            err_msg = err_obj.get("message") if isinstance(err_obj, dict) else str(err_obj or st)
                            raise RuntimeError(f"Deep Research 状态异常：{err_msg}")
                        if step_sum:
                            self._update_research_task(task_id, step_text=step_sum)
                        time.sleep(6)
                    if not report_md:
                        raise RuntimeError("Deep Research 等待结果超时")

                if self._research_cancel_flags.get(task_id):
                    self._update_research_task(
                        task_id,
                        status="cancelled",
                        step_text=tr("已取消研究任务", "Cancelled"),
                    )
                    return

                research_dir = self.get_local_research_dir()
                safe_slug = re.sub(r'[\\/:*?"<>|\s]+', "_", clean_title).strip("_")[:48] or "research"
                ts_tag = time.strftime("%Y%m%d_%H%M%S")
                out_file = research_dir / f"{safe_slug}_{ts_tag}.md"
                header = f"# {clean_title}\n\n> 生成时间：{time.strftime('%Y-%m-%d %H:%M:%S')} · 模式：{norm_mode}\n\n"
                out_file.write_text(header + report_md, encoding="utf-8")

                drive_updates: Dict[str, Any] = {}
                if auto_sync_drive:
                    self._update_research_task(
                        task_id,
                        step_text=tr("正在自动同步报告至 Google Drive...", "Syncing report to Google Drive..."),
                    )
                    dr = ai_studio_client.upload_research_to_drive(out_file)
                    if dr.get("ok"):
                        drive_updates = {
                            "drive_synced": True,
                            "drive_file_id": str(dr.get("file_id") or ""),
                            "drive_web_link": str(dr.get("web_view_link") or ""),
                            "drive_error": "",
                        }
                    else:
                        drive_updates = {"drive_error": str(dr.get("error") or "同步失败")}

                self._update_research_task(
                    task_id,
                    status="completed",
                    step_text=tr(f"已完成并归档至 {out_file.name}", f"Saved {out_file.name}"),
                    report_markdown=header + report_md,
                    output_path=str(out_file),
                    **drive_updates,
                )
                self.append_console_line(f"[AI Research] 完成：{out_file.name}")
            except Exception as exc:
                self._update_research_task(
                    task_id,
                    status="failed",
                    step_text=tr("研究执行失败", "Research failed"),
                    error=str(exc),
                )
                self.append_console_line(f"[AI Research] 失败：{exc}")

        threading.Thread(target=worker, daemon=True).start()
        return True, tr("研究任务已在后台启动", "Research task started"), task_obj

    def start_media_analysis_task(
        self,
        media_paths: List[str],
        analysis_mode: str = "srt_bilingual",
        extra_prompt: str = "",
        auto_sync_drive: bool = False,
    ) -> Tuple[bool, str, List[Dict[str, Any]]]:
        if not self.ai_studio_api_key:
            return False, tr("请先前往「AI 服务 & 外部接入」配置 Google AI Studio API Key。", "Configure Google AI Studio API Key first."), []
        valid_paths: List[Path] = []
        for raw in media_paths or []:
            p = Path(str(raw).strip())
            if self._is_allowed_local_media_file(p):
                valid_paths.append(p)
        if not valid_paths:
            return False, tr("请先勾选至少 1 个本地视频、音频或图片素材。", "Select at least 1 media file."), []

        norm_mode = "storyboard_analysis" if analysis_mode == "storyboard_analysis" else "srt_bilingual"
        kind = "media_storyboard" if norm_mode == "storyboard_analysis" else "media_srt"
        created_tasks: List[Dict[str, Any]] = []
        api_key = self.ai_studio_api_key

        for media_file in valid_paths[:10]:
            now_ts = time.time()
            task_id = f"ana_{int(now_ts)}_{uuid.uuid4().hex[:6]}"
            title = (
                f"双语字幕 · {media_file.name}"
                if norm_mode == "srt_bilingual"
                else f"分镜解析 · {media_file.name}"
            )
            task_obj: Dict[str, Any] = {
                "id": task_id,
                "kind": kind,
                "title": title,
                "prompt": extra_prompt.strip() or title,
                "status": "running",
                "step_text": tr("准备上传媒体至 Gemini 进行解析...", "Preparing media analysis..."),
                "interaction_id": "",
                "report_markdown": "",
                "output_path": "",
                "source_media_path": str(media_file),
                "drive_synced": False,
                "drive_file_id": "",
                "drive_web_link": "",
                "drive_error": "",
                "error": "",
                "created_ts": now_ts,
                "updated_ts": now_ts,
            }
            created_tasks.append(task_obj)
            with self._state_lock:
                self._research_cancel_flags[task_id] = False
                self.research_tasks.insert(0, task_obj)

        self._persist_research_tasks()
        self.state_changed.emit()

        def batch_worker() -> None:
            research_dir = self.get_local_research_dir()
            for t_obj in created_tasks:
                tid = t_obj["id"]
                if self._research_cancel_flags.get(tid):
                    self._update_research_task(tid, status="cancelled", step_text=tr("已取消", "Cancelled"))
                    continue
                src_path = Path(t_obj["source_media_path"])
                try:
                    result_text = ai_studio_client.analyze_media_file(
                        api_key,
                        src_path,
                        analysis_mode=norm_mode,
                        extra_prompt=extra_prompt,
                        on_step=lambda step_msg, _tid=tid: self._update_research_task(_tid, step_text=step_msg),
                    )
                    if norm_mode == "srt_bilingual":
                        # Write sidecar .srt next to video AND archive copy in Research/
                        sidecar_srt = src_path.with_suffix(".srt")
                        sidecar_srt.write_text(result_text, encoding="utf-8")
                        archive_file = research_dir / f"{src_path.stem}_{time.strftime('%Y%m%d_%H%M%S')}.srt"
                        archive_file.write_text(result_text, encoding="utf-8")
                        out_path = sidecar_srt
                    else:
                        out_path = research_dir / f"{src_path.stem}_storyboard_{time.strftime('%Y%m%d_%H%M%S')}.md"
                        out_path.write_text(f"# {t_obj['title']}\n\n{result_text}", encoding="utf-8")

                    drive_updates: Dict[str, Any] = {}
                    if auto_sync_drive:
                        sync_target = archive_file if norm_mode == "srt_bilingual" else out_path
                        dr = ai_studio_client.upload_research_to_drive(sync_target)
                        if dr.get("ok"):
                            drive_updates = {
                                "drive_synced": True,
                                "drive_file_id": str(dr.get("file_id") or ""),
                                "drive_web_link": str(dr.get("web_view_link") or ""),
                                "drive_error": "",
                            }
                        else:
                            drive_updates = {"drive_error": str(dr.get("error") or "同步失败")}

                    self._update_research_task(
                        tid,
                        status="completed",
                        step_text=tr(f"已完成：{out_path.name}", f"Saved {out_path.name}"),
                        report_markdown=result_text,
                        output_path=str(out_path),
                        **drive_updates,
                    )
                    self.append_console_line(f"[AI Media Analysis] 完成：{out_path.name}")
                except Exception as exc:
                    self._update_research_task(
                        tid,
                        status="failed",
                        step_text=tr("解析失败", "Analysis failed"),
                        error=str(exc),
                    )
                    self.append_console_line(f"[AI Media Analysis] 失败 ({src_path.name})：{exc}")

        threading.Thread(target=batch_worker, daemon=True).start()
        return True, tr(f"已提交 {len(created_tasks)} 项媒体解析任务", f"Queued {len(created_tasks)} analysis task(s)"), created_tasks

    def cancel_research_task(self, task_id: str) -> None:
        self._research_cancel_flags[task_id] = True
        self._update_research_task(task_id, status="cancelled", step_text=tr("已停止", "Stopped"))

    def delete_research_task(self, task_id: str) -> None:
        with self._state_lock:
            self.research_tasks = [t for t in self.research_tasks if t.get("id") != task_id]
            self._save_setting("researchTasks", self.research_tasks)
        self.state_changed.emit()

    def sync_research_task_to_drive(self, task_id: str) -> Tuple[bool, str]:
        target_task = next((t for t in self.research_tasks if t.get("id") == task_id), None)
        if not target_task:
            return False, tr("未找到对应研究任务", "Task not found")
        out_str = str(target_task.get("output_path") or "").strip()
        report_md = str(target_task.get("report_markdown") or "").strip()
        out_path = Path(out_str) if out_str else None
        if not out_path or not out_path.exists():
            if not report_md:
                return False, tr("报告正文尚未生成，无法同步", "No report content yet")
            safe_slug = re.sub(r'[\\/:*?"<>|\s]+', "_", str(target_task.get("title") or "research")).strip("_")[:48]
            out_path = self.get_local_research_dir() / f"{safe_slug}_{task_id[-6:]}.md"
            out_path.write_text(report_md, encoding="utf-8")
            self._update_research_task(task_id, output_path=str(out_path))

        res = ai_studio_client.upload_research_to_drive(out_path)
        if res.get("ok"):
            self._update_research_task(
                task_id,
                drive_synced=True,
                drive_file_id=str(res.get("file_id") or ""),
                drive_web_link=str(res.get("web_view_link") or ""),
                drive_error="",
            )
            msg = tr(f"已同步到 {res.get('drive_path')}", f"Synced to {res.get('drive_path')}")
            self.status_message = msg
            self.append_console_line(f"[Notebook Bridge] {msg}")
            self.state_changed.emit()
            return True, msg
        err = str(res.get("error") or tr("同步 Google Drive 失败", "Drive upload failed"))
        self._update_research_task(task_id, drive_error=err)
        self.status_message = err
        self.state_changed.emit()
        return False, err

    def send_research_to_media_studio(self, task_id: str) -> Tuple[bool, str, Dict[str, str]]:
        target_task = next((t for t in self.research_tasks if t.get("id") == task_id), None)
        if not target_task:
            return False, tr("未找到对应研究任务", "Task not found"), {}
        report_md = str(target_task.get("report_markdown") or "").strip()
        if not report_md:
            return False, tr("报告内容为空", "Empty report"), {}

        prompts = ai_studio_client.extract_storyboard_prompts(
            self.ai_studio_api_key,
            report_md,
            title=str(target_task.get("title") or ""),
        )
        with self._state_lock:
            self.visual_prompt = prompts.get("visual") or ""
            if prompts.get("soundscape"):
                self.soundscape_prompt = prompts["soundscape"]
            if prompts.get("music"):
                self.music_prompt = prompts["music"]
            self.active_nav_page = "media_studio"
            self.status_message = tr("已提取分镜提示词并送入「音视频创作」。", "Storyboard prompt sent to Media Studio.")
        self.state_changed.emit()
        return True, self.status_message, prompts

    def send_studio_video_to_media_studio(self, nb_id: str, output_id: str) -> Tuple[bool, str]:
        out = self.notebook_store.get_studio_output(nb_id, output_id)
        if not out:
            return False, tr("未找到视频概览产物", "Studio output not found")
        structured = out.get("structured")
        visual = ""
        soundscape = ""
        music = ""
        if isinstance(structured, dict):
            visual = str(structured.get("merged_visual_prompt") or "").strip()
            soundscape = str(structured.get("merged_soundscape") or "").strip()
            music = str(structured.get("merged_music") or "").strip()
        if not visual:
            prompts = ai_studio_client.extract_storyboard_prompts(
                self.ai_studio_api_key,
                str(out.get("markdown") or ""),
                title=str(out.get("title") or ""),
            )
            visual = prompts.get("visual") or ""
            soundscape = soundscape or prompts.get("soundscape") or ""
            music = music or prompts.get("music") or ""
        with self._state_lock:
            if visual:
                self.visual_prompt = visual
            if soundscape:
                self.soundscape_prompt = soundscape
            if music:
                self.music_prompt = music
            self.active_nav_page = "media_studio"
            self.status_message = tr("已将视频概览送入「音视频创作」。", "Video overview sent to Media Studio.")
        self.state_changed.emit()
        return True, self.status_message

    def sync_notebook_studio_to_drive(self, nb_id: str, output_id: str) -> Tuple[bool, str]:
        out = self.notebook_store.get_studio_output(nb_id, output_id)
        if not out:
            return False, tr("未找到产物记录", "Output not found")
        out_str = str(out.get("output_path") or "").strip()
        md_text = str(out.get("markdown") or "").strip()
        out_path = Path(out_str) if out_str else None
        if not out_path or not out_path.exists():
            if not md_text:
                return False, tr("产物内容为空，无法同步", "Empty output")
            out_path = self.get_local_research_dir() / f"{output_id}.md"
            out_path.write_text(md_text, encoding="utf-8")
            self.notebook_store._update_studio_output(nb_id, output_id, output_path=str(out_path))

        res = ai_studio_client.upload_research_to_drive(out_path)
        if res.get("ok"):
            self.notebook_store._update_studio_output(
                nb_id,
                output_id,
                drive_synced=True,
                drive_web_link=str(res.get("web_view_link") or ""),
                drive_error="",
            )
            msg = tr(f"已同步至 {res.get('drive_path')}", f"Synced to {res.get('drive_path')}")
            self.status_message = msg
            self.state_changed.emit()
            return True, msg
        err = str(res.get("error") or tr("同步云盘失败", "Drive upload failed"))
        self.notebook_store._update_studio_output(nb_id, output_id, drive_error=err)
        return False, err

    def add_media_asset_to_notebook(self, nb_id: str, media_path_str: str) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        p = Path(str(media_path_str or "").strip())
        if not self._is_allowed_local_media_file(p):
            return False, tr("无效或不在媒体目录内的文件", "Invalid media file path"), None
        return self.notebook_store.add_source_file(nb_id, p, api_key=self.ai_studio_api_key)

    def save_custom_open_tools(self, tools: List[Dict[str, Any]]) -> None:
        sanitized: List[Dict[str, Any]] = []
        for item in tools:
            if not isinstance(item, dict):
                continue
            tid = str(item.get("id") or "").strip() or f"tool_{uuid.uuid4().hex[:6]}"
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            try:
                port = max(1024, min(65535, int(item.get("port") or 7861)))
            except Exception:
                port = 7861
            sanitized.append(
                {
                    "id": tid,
                    "name": name[:40],
                    "template_id": str(item.get("template_id") or "custom"),
                    "command": str(item.get("command") or "").strip(),
                    "port": port,
                    "workdir": str(item.get("workdir") or "").strip(),
                    "drive_dir": str(item.get("drive_dir") or "").strip(),
                    "repo_url": str(item.get("repo_url") or "").strip(),
                }
            )
        with self._state_lock:
            self.custom_open_tools = sanitized
            self._save_setting("customOpenTools", sanitized)
            self.status_message = tr("已更新自定义开源工具配置。", "Updated custom open-source tools.")
        self.state_changed.emit()

    def export_or_reveal_notebook(self) -> None:
        nb_src = resolve_resource_path("OmniHub_Server.ipynb")
        if not nb_src.exists():
            self.status_message = tr(
                "未找到内置 OmniHub_Server.ipynb 文件。",
                "Built-in OmniHub_Server.ipynb file not found.",
            )
            self.state_changed.emit()
            return
        # If running inside a frozen bundle (_internal), copy to Downloads so user can easily drag into browser
        if getattr(sys, "frozen", False):
            dl_dir = Path.home() / "Downloads"
            dl_dir.mkdir(parents=True, exist_ok=True)
            dst = dl_dir / "OmniHub_Server.ipynb"
            try:
                shutil.copy2(nb_src, dst)
                nb_src = dst
            except Exception:
                pass
        self.status_message = tr(f"已定位笔记本文件：{nb_src}", f"Located notebook file: {nb_src}")
        self.state_changed.emit()
        open_path_in_os(nb_src, reveal=True)


    # ─── Background 2.5s Telemetry & Watchdog Loop ───────────────────────────

    def _on_elapsed_tick(self) -> None:
        if self.is_generating and self._job_start_local_ts > 0:
            local_el = time.time() - self._job_start_local_ts
            if local_el > self.current_job_elapsed:
                self.current_job_elapsed = local_el
                self.state_changed.emit()
        elif not self.is_generating:
            self._elapsed_timer.stop()

    def _on_background_tick(self) -> None:
        self._tick_counter += 1
        tick = self._tick_counter

        if self.is_connected:
            if not self.is_generating:
                self.check_colab_status(silent=True)
            elif tick % 6 == 0:
                self.check_colab_status(silent=True)
            if self.cli_logged_in and not self.is_waking_colab and not self.is_releasing_colab:
                self.ensure_keepalive_daemon_running()
        else:
            if self.is_keepalive_daemon_running():
                self.stop_keepalive_daemon()
            if self.normalized_base_url and (tick % 4 == 0):
                self.check_colab_status(silent=True)

        # Smart Keepalive & Official CU Ledger Sync
        daemon_alive = self.is_keepalive_daemon_running()
        if tick % 20 == 0 and self.cli_logged_in and not self.is_waking_colab:
            should_keepalive = self.is_connected and (
                self.is_generating
                or self.is_downloading_weights
                or self.is_loading_model
                or self.comfy_running
                or self.comfy_starting
                or self.comfy_downloading_weight
                or self.comfy_queue_running > 0
                or self.idle_timeout_minutes <= 0
                or self.idle_remaining_seconds > 75
            )
            if should_keepalive:
                if not daemon_alive:
                    self.keepalive_colab_runtime()
            else:
                self.refresh_official_colab_account_usage()
        elif tick % 16 == 0 and self.cli_logged_in and not self.is_connected:
            self.refresh_official_colab_account_usage()

        # Advance Task Center (scheduled triggers, server-linked auto-execution, idle VRAM reclaim)
        try:
            self.task_engine.evaluate_tick()
        except Exception:
            pass
        try:
            self._evaluate_orphan_burn_guard()
        except Exception:
            pass

    # ─── Remote Status & Telemetry Handling ──────────────────────────────────

    def _is_stale_runtime_callback(
        self,
        expected_epoch: Optional[int] = None,
        expected_base: Optional[str] = None,
    ) -> bool:
        with self._state_lock:
            if self.is_releasing_colab:
                return True
            if expected_epoch is not None and expected_epoch != self._runtime_epoch:
                return True
            if expected_base is not None and expected_base != self.normalized_base_url:
                return True
            return False

    def reset_stale_remote_runtime_state(self, message: str = "") -> None:
        self.stop_keepalive_daemon()
        with self._state_lock:
            self._runtime_epoch += 1
            self.is_connected = False
            self.manual_auth_required = False
            self._consecutive_status_failures = 0
            self.gpu_name = tr("尚未连接云端 GPU", "Cloud GPU Not Connected")
            self.vram_used_gb = 0.0
            self.vram_total_gb = 0.0
            self.vram_free_gb = 0.0
            self.ram_used_gb = 0.0
            self.ram_total_gb = 0.0
            self.ram_free_gb = 0.0
            self.disk_used_gb = 0.0
            self.disk_total_gb = 0.0
            self.disk_free_gb = 0.0
            self.shm_total_gb = 0.0
            self.shm_free_gb = 0.0
            self.drive_total_gb = 0.0
            self.drive_free_gb = 0.0
            self.drive_persisted = False
            self.drive_backup_pending_count = 0
            self.drive_backup_completed_count = 0
            self.drive_backup_total_count = 0
            self.drive_backup_current_file = ""
            self.drive_backup_paused_reason = ""
            self.vram_history_pct.clear()
            self.ram_history_pct.clear()
            self.disk_history_pct.clear()
            self.uptime_seconds = 0
            self.session_cu_used = 0.0
            self.idle_remaining_seconds = self.idle_timeout_minutes * 60 if self.idle_timeout_minutes > 0 else 0
            self.api_request_count = 0
            self.current_model_name = ""
            self.model_task_progress = 0.0
            self.loaded_model_ids.clear()
            self.loaded_models_detail.clear()
            self.is_downloading_weights = False
            self.is_verifying_weights = False
            self.is_loading_model = False
            self.downloading_model_id = ""
            self.loading_model_id = ""
            self._model_files_cache.clear()
            self.is_generating = False
            self.comfy_running = False
            self.comfy_starting = False
            self.comfy_syncing_drive = False
            self.comfy_downloading_weight = False
            self.comfy_installing_pack_id = ""
            self.comfy_progress = 0.0
            self.comfy_queue_running = 0
            self.comfy_queue_pending = 0
            self.comfy_public_url = ""
            self.open_tools_runtime.clear()
            self._open_tools_proxy.stop_all()
            self.cu_burn_rate_per_hour = 0.0
            self._remote_context_synced = False
            self._remote_idle_synced = False
            self._remote_vram_policy_synced = False
            self._remote_storage_policy_synced = False
            self._remote_api_key_synced = False
            self._remote_supports_model_idle = False
            self._remote_model_idle_seconds = None
            self._auto_synced_custom_models.clear()
            self.model_action_error = ""
            if message:
                self.status_message = strip_emoji(self.masked_url(message))
        self.state_changed.emit()
        self.telemetry_changed.emit()

    def _record_telemetry_sample(self, force: bool = False) -> None:
        now = time.time()
        if not force and (now - self._last_telemetry_sample_ts) < 0.85:
            return
        self._last_telemetry_sample_ts = now

        def push(arr: List[float], used: float, total: float) -> None:
            if total <= 0:
                return
            pct = max(0.0, min(1.0, used / total))
            if not arr:
                arr.extend([pct] * 14)
            else:
                arr.append(pct)
                if len(arr) > 48:
                    del arr[: len(arr) - 48]

        push(self.vram_history_pct, self.vram_used_gb, self.vram_total_gb)
        push(self.ram_history_pct, self.ram_used_gb, self.ram_total_gb)
        push(self.disk_history_pct, self.disk_used_gb, self.disk_total_gb)

    def _apply_live_telemetry_snapshot(
        self,
        tel: dict,
        expected_epoch: Optional[int] = None,
        expected_base: Optional[str] = None,
    ) -> None:
        if not isinstance(tel, dict):
            return
        if self._is_stale_runtime_callback(expected_epoch, expected_base):
            return
        if tel.get("gpu_name"):
            self.gpu_name = strip_emoji(str(tel["gpu_name"]))
        for attr, key in (
            ("vram_free_gb", "vram_free_gb"),
            ("vram_total_gb", "vram_total_gb"),
            ("vram_used_gb", "vram_used_gb"),
            ("ram_total_gb", "ram_total_gb"),
            ("ram_used_gb", "ram_used_gb"),
            ("ram_free_gb", "ram_free_gb"),
            ("disk_total_gb", "disk_total_gb"),
            ("disk_used_gb", "disk_used_gb"),
            ("disk_free_gb", "disk_free_gb"),
            ("shm_total_gb", "shm_total_gb"),
            ("shm_free_gb", "shm_free_gb"),
            ("drive_total_gb", "drive_total_gb"),
            ("drive_free_gb", "drive_free_gb"),
            ("cu_burn_rate_per_hour", "cu_burn_rate_per_hour"),
        ):
            if tel.get(key) is not None:
                setattr(self, attr, float(tel[key]))
        self._record_telemetry_sample(force=False)
        self.telemetry_changed.emit()

    def _apply_status_response(
        self,
        d: dict,
        update_status_msg: bool = False,
        expected_epoch: Optional[int] = None,
        expected_base: Optional[str] = None,
    ) -> None:
        if self._is_stale_runtime_callback(expected_epoch, expected_base):
            return
        self._consecutive_status_failures = 0
        was_connected = self.is_connected
        self.is_connected = True
        self.manual_auth_required = False
        if self.cli_logged_in and not self.is_waking_colab and not self.is_releasing_colab:
            self.ensure_keepalive_daemon_running()

        if d.get("gpu_name"):
            self.gpu_name = strip_emoji(str(d["gpu_name"]))
        for attr in (
            "vram_free_gb",
            "vram_total_gb",
            "vram_used_gb",
            "ram_total_gb",
            "ram_used_gb",
            "ram_free_gb",
            "disk_total_gb",
            "disk_used_gb",
            "disk_free_gb",
            "shm_total_gb",
            "shm_free_gb",
            "drive_total_gb",
            "drive_free_gb",
            "cu_burn_rate_per_hour",
            "session_cu_used",
            "task_progress",
        ):
            if d.get(attr) is not None:
                val = float(d[attr])
                if attr == "task_progress":
                    self.model_task_progress = val
                else:
                    setattr(self, attr, val)

        if d.get("uptime_seconds") is not None:
            self.uptime_seconds = int(d["uptime_seconds"])
        if d.get("idle_remaining_seconds") is not None:
            self.idle_remaining_seconds = int(d["idle_remaining_seconds"])
        if d.get("api_request_count") is not None:
            self.api_request_count = int(d["api_request_count"])
        if d.get("drive_persisted") is not None:
            self.drive_persisted = bool(d["drive_persisted"])
        if "drive_backup_pending_count" in d:
            self.drive_backup_pending_count = max(0, int(d.get("drive_backup_pending_count") or 0))
            self.drive_backup_completed_count = max(0, int(d.get("drive_backup_completed_count") or 0))
            self.drive_backup_total_count = max(0, int(d.get("drive_backup_total_count") or 0))
            self.drive_backup_current_file = str(d.get("drive_backup_current_file") or "")
            self.drive_backup_paused_reason = str(d.get("drive_backup_paused_reason") or "")
        if d.get("loaded_context_length") is not None:
            self.loaded_context_length = int(d["loaded_context_length"])

        if isinstance(d.get("custom_models"), list):
            self._merge_remote_custom_models(d["custom_models"])

        prev_loaded_ids = list(self.loaded_model_ids)
        prev_is_loading = self.is_loading_model

        if isinstance(d.get("loaded_model_ids"), list):
            self.loaded_model_ids = [str(x) for x in d["loaded_model_ids"]]
        elif d.get("loaded_model_id"):
            self.loaded_model_ids = [str(d["loaded_model_id"])]
        elif d.get("any_model_loaded") is False:
            self.loaded_model_ids = []

        if isinstance(d.get("loaded_models_detail"), list):
            self.loaded_models_detail = [LoadedModelSummary.from_dict(x) for x in d["loaded_models_detail"]]

        if d.get("current_model"):
            self.current_model_name = strip_emoji(str(d["current_model"]))

        # Update files list & size only if response matches currently selected model
        resp_model = d.get("selected_model_id")
        if isinstance(d.get("files"), list):
            cache_mid = str(resp_model or self.selected_model_id or "")
            parsed_files = [ModelFileItem.from_dict(x) for x in d["files"]]
            dl_cnt = int(d.get("downloaded_count", sum(1 for f in parsed_files if f.exists)))
            tot_cnt = int(d.get("total_count", len(parsed_files)))
            all_dl = bool(d.get("all_downloaded", tot_cnt > 0 and dl_cnt >= tot_cnt))
            tot_gb = float(d["total_size_gb"]) if d.get("total_size_gb") is not None else round(sum(f.size_gb for f in parsed_files), 2)
            if cache_mid:
                self._model_files_cache[cache_mid] = {
                    "files": [f.clone() for f in parsed_files],
                    "downloaded_count": dl_cnt,
                    "total_count": tot_cnt,
                    "all_downloaded": all_dl,
                    "total_size_gb": tot_gb,
                }
            if not resp_model or resp_model == self.selected_model_id:
                self.model_files = parsed_files
                self.downloaded_count = dl_cnt
                self.total_count = tot_cnt
                self.all_downloaded = all_dl
                self.total_size_gb = tot_gb
        elif (not resp_model or resp_model == self.selected_model_id) and d.get("total_size_gb") is not None:
            self.total_size_gb = float(d["total_size_gb"])

        if d.get("is_downloading") is not None:
            self.is_downloading_weights = bool(d["is_downloading"])
        if d.get("is_loading_vram") is not None:
            self.is_loading_model = bool(d["is_loading_vram"])

        if not self.is_downloading_weights:
            self.downloading_model_id = ""
            self.is_verifying_weights = False
        elif "downloading_model_id" in d:
            self.downloading_model_id = str(d.get("downloading_model_id") or "")
        elif not self.downloading_model_id and resp_model:
            self.downloading_model_id = str(resp_model)

        if not self.is_loading_model:
            self.loading_model_id = ""
        elif "loading_model_id" in d:
            self.loading_model_id = str(d.get("loading_model_id") or "")
        elif not self.loading_model_id and resp_model:
            self.loading_model_id = str(resp_model)

        if d.get("model_idle_seconds") is not None:
            self._remote_supports_model_idle = True
            self._remote_model_idle_seconds = max(0, int(d["model_idle_seconds"]))
            self._last_model_activity_ts = max(
                self._last_model_activity_ts,
                time.time() - float(self._remote_model_idle_seconds),
            )
        elif self.is_loading_model or (
            self.loaded_model_ids and (not prev_loaded_ids or (prev_is_loading and not self.is_loading_model))
        ):
            self._last_model_activity_ts = time.time()

        # Console lines from server
        if isinstance(d.get("console_lines"), list) and d["console_lines"]:
            self._apply_remote_console_lines(d["console_lines"])

        # ComfyUI status object
        comfy = d.get("comfyui")
        if isinstance(comfy, dict):
            self.comfy_running = bool(comfy.get("is_running", False))
            self.comfy_starting = bool(comfy.get("is_starting", False))
            self.comfy_syncing_drive = bool(comfy.get("is_syncing_drive", False))
            self.comfy_downloading_weight = bool(comfy.get("is_downloading_weight", False))
            self.comfy_installing_pack_id = str(comfy.get("installing_pack_id") or "")
            self.comfy_progress = float(comfy.get("progress") or 0.0)
            if comfy.get("status_message"):
                self.comfy_status_message = localize_server_text(
                    strip_emoji(self.masked_url(str(comfy["status_message"])))
                )
            if comfy.get("public_url") is not None:
                self.comfy_public_url = str(comfy.get("public_url") or "")
            self.comfy_queue_running = int(comfy.get("queue_running") or 0)
            self.comfy_queue_pending = int(comfy.get("queue_pending") or 0)
            if comfy.get("persistence_label"):
                self.comfy_persistence_label = localize_server_text(strip_emoji(str(comfy["persistence_label"])))
            self.comfy_custom_nodes_count = int(comfy.get("custom_nodes_count") or 0)
            self.comfy_models_count = int(comfy.get("models_count") or 0)
            self.comfy_workflows_count = int(comfy.get("workflows_count") or 0)
            if isinstance(comfy.get("recent_outputs"), list):
                self.comfy_recent_outputs = [ComfyOutputMediaItem.from_dict(x) for x in comfy["recent_outputs"]]
            if isinstance(comfy.get("preset_packs"), list) and comfy["preset_packs"]:
                self.comfy_preset_packs = [ComfyPresetPackItem.from_dict(x) for x in comfy["preset_packs"]]

        # Open-Source Tools runtime table
        raw_open_tools = d.get("open_tools")
        if isinstance(raw_open_tools, dict):
            next_rt: Dict[str, Dict[str, Any]] = {}
            for tid, info in raw_open_tools.items():
                if not isinstance(info, dict):
                    continue
                st_str = str(info.get("status") or "stopped")
                local_url = ""
                if st_str == "running" and self.is_connected:
                    local_url = self._open_tools_proxy.ensure_started(str(tid))
                elif st_str in ("stopped", "error"):
                    self._open_tools_proxy.stop_tool(str(tid))
                next_rt[str(tid)] = {
                    **info,
                    "local_url": local_url,
                }
            # Preserve any optimistic local starting entry not yet reflected by remote
            for old_tid, old_info in self.open_tools_runtime.items():
                if old_tid not in next_rt and old_info.get("status") == "starting":
                    next_rt[old_tid] = dict(old_info)
            self.open_tools_runtime = next_rt

        if d.get("action_message"):
            self.status_message = localize_server_text(strip_emoji(self.masked_url(str(d["action_message"]))))
        elif d.get("task_message") and (self.is_downloading_weights or self.is_loading_model):
            self.status_message = localize_server_text(strip_emoji(self.masked_url(str(d["task_message"]))))
        elif update_status_msg and d.get("message"):
            self.status_message = localize_server_text(strip_emoji(self.masked_url(str(d["message"]))))
        elif not was_connected:
            self.status_message = tr(f"已连接云端 {self.gpu_name}！", f"Connected to cloud {self.gpu_name}!")

        # One-time per-connection remote config syncs
        if not self._remote_context_synced:
            self._remote_context_synced = True
            if d.get("context_length") != self.context_length_tokens:
                self.sync_context_length_to_colab()
        if not self._remote_idle_synced:
            self._remote_idle_synced = True
            if d.get("idle_timeout_minutes") != self.idle_timeout_minutes:
                self.update_idle_timeout_config(self.idle_timeout_minutes)
        if not self._remote_vram_policy_synced:
            self._remote_vram_policy_synced = True
            if (
                d.get("vram_policy") != self.vram_policy
                or d.get("idle_reclaim_minutes") != self.idle_reclaim_minutes
            ):
                self.sync_vram_policy_to_colab()
        if not self._remote_storage_policy_synced:
            self._remote_storage_policy_synced = True
            if bool(d.get("drive_backup_models", True)) != self.drive_backup_models:
                self.sync_storage_policy_to_colab()
        if not d.get("api_key_configured", False) and not self._remote_api_key_synced:
            self._remote_api_key_synced = True
            self.sync_api_key_to_colab(initialize_only=True)

        # If currently selected model was registered offline before Colab connected, sync it once automatically
        cur_spec = self._resolve_model_spec(self.selected_model_id)
        if (
            cur_spec is not None
            and cur_spec.is_custom
            and cur_spec.modality != ModelModality.COMFY_UI
            and isinstance(d.get("custom_models"), list)
            and self.selected_model_id not in self._auto_synced_custom_models
            and not self.is_downloading_weights
            and not self.is_loading_model
        ):
            remote_custom_ids = {
                str(item.get("id") or "")
                for item in d["custom_models"]
                if isinstance(item, dict)
            }
            if self.selected_model_id not in remote_custom_ids:
                self._auto_synced_custom_models.add(self.selected_model_id)
                self._sync_custom_model_to_remote(cur_spec)

        self._record_telemetry_sample(force=not was_connected)
        self.state_changed.emit()
        self.telemetry_changed.emit()

    def _handle_remote_status_drop(self, message: str) -> None:
        was_connected = self.is_connected
        self.reset_stale_remote_runtime_state(message)
        if (
            (was_connected or self.active_vm_count > 0 or self.active_sessions)
            and self.cli_logged_in
            and not self.is_releasing_colab
            and not self.is_waking_colab
        ):
            self.refresh_official_colab_account_usage()

    def check_colab_status(self, silent: bool = False) -> None:
        with self._state_lock:
            if self.is_releasing_colab:
                return
            base = self.normalized_base_url
            if not base:
                if not silent:
                    self.status_message = tr(
                        "请先输入 https://xxxx.gradio.live 服务地址，或点击「唤醒实例并部署」。",
                        "Please enter a https://xxxx.gradio.live server URL or click 'Wake & Deploy'.",
                    )
                    self.state_changed.emit()
                return

            if silent and self._status_check_inflight:
                return
            self._status_check_inflight = True
            req_epoch = self._runtime_epoch
            req_base = base
            target_model = self.selected_model_id
            timeout_s = 28 if self.is_generating else (20 if silent else 22)

        def worker() -> None:
            try:
                r = self._admin_request("GET",
                    f"{req_base}/minimax_api/status",
                    params={"model_id": target_model},
                    timeout=timeout_s,
                )
                if r.status_code == 200:
                    payload = r.json()
                    self._dispatch_ui(
                        lambda p=payload, ep=req_epoch, rb=req_base: self._apply_status_response(
                            p, update_status_msg=not silent, expected_epoch=ep, expected_base=rb
                        )
                    )
                elif r.status_code == 404:

                    def on_404(ep: int = req_epoch, rb: str = req_base) -> None:
                        if self._is_stale_runtime_callback(ep, rb):
                            return
                        self._consecutive_status_failures += 1 if self.is_generating else 2
                        if not silent or self._consecutive_status_failures >= 6:
                            self._handle_remote_status_drop(
                                tr(
                                    "云端隧道地址已失效或实例已释放，请重新唤醒部署。",
                                    "Cloud tunnel expired or runtime terminated. Please wake & deploy again.",
                                )
                            )

                    self._dispatch_ui(on_404)
                else:
                    code = r.status_code

                    def on_http_err(ep: int = req_epoch, rb: str = req_base) -> None:
                        if self._is_stale_runtime_callback(ep, rb):
                            return
                        self._consecutive_status_failures += 1
                        if code in (401, 403):
                            self.manual_auth_required = True
                        limit = 8 if self.is_generating else 5
                        if not silent or self._consecutive_status_failures >= limit or code in (401, 403):
                            self._handle_remote_status_drop(
                                tr(f"连接云端服务异常 (HTTP {code})。", f"Cloud server error (HTTP {code}).")
                            )

                    self._dispatch_ui(on_http_err)
            except Exception as exc:
                err_str = str(exc)

                def on_net_err(ep: int = req_epoch, rb: str = req_base) -> None:
                    if self._is_stale_runtime_callback(ep, rb):
                        return
                    self._consecutive_status_failures += 1
                    limit = 8 if self.is_generating else 5
                    if not silent or self._consecutive_status_failures >= limit:
                        self._handle_remote_status_drop(
                            tr(f"无法连接云端隧道：{err_str[:120]}", f"Cannot reach cloud tunnel: {err_str[:120]}")
                        )

                self._dispatch_ui(on_net_err)
            finally:
                self._status_check_inflight = False

        threading.Thread(target=worker, daemon=True).start()


    # ─── Model Selection, Weight Download, Load & Unload ─────────────────────

    def _build_model_request_payload(
        self, model_id: str, extra: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Build remote API payload including custom repo metadata so offline models auto-register."""
        spec = self._resolve_model_spec(model_id)
        payload: Dict[str, Any] = {
            "model_id": model_id,
            "hf_token": self.hf_token.strip(),
        }
        if spec is not None and spec.is_custom:
            payload.update(
                {
                    "repo_id": spec.repo_id,
                    "include_pattern": spec.include_pattern,
                    "custom_name": spec.name_zh,
                    "modality": spec.modality.value,
                }
            )
        if extra:
            payload.update(extra)
        return payload

    def _report_model_action_error(self, message: str) -> None:
        clean = localize_server_text(strip_emoji(self.masked_url(str(message or "")))).strip()
        if not clean:
            return
        self.model_action_error = clean
        self.status_message = clean
        tag = "[Local][Error]" if is_en() else "[本机][错误]"
        self.append_console_line(f"{tag} {clean}")
        self.state_changed.emit()

    def _sync_custom_model_to_remote(self, spec: OpenModelSpec) -> None:
        base = self.normalized_base_url
        if not self.is_connected or not base or not spec.is_custom or self.is_releasing_colab:
            return
        req_epoch = self._runtime_epoch
        self.append_console_line(
            tr(
                f"[本机][同步] 正在向云端同步离线自定义模型「{spec.name}」({spec.repo_id})...",
                f"[Local][Sync] Syncing offline custom model '{spec.name}' ({spec.repo_id}) to cloud...",
            )
        )
        payload = self._build_model_request_payload(spec.id)

        def worker() -> None:
            try:
                r = self._admin_request(
                    "POST",
                    f"{base}/minimax_api/select_model",
                    json=payload,
                    timeout=35,
                )
                if r.status_code == 200:
                    data = r.json()
                    if data.get("action_ok") is False:
                        err = str(data.get("action_message") or tr("同步自定义模型失败。", "Failed to sync custom model."))
                        self._dispatch_ui(lambda e=err: None if self._is_stale_runtime_callback(req_epoch, base) else self._report_model_action_error(e))
                        return
                    tot_cnt = int(data.get("total_count") or 0)
                    self._dispatch_ui(
                        lambda d=data, tc=tot_cnt, ep=req_epoch, rb=base: None if self._is_stale_runtime_callback(ep, rb) else (
                            setattr(self, "model_action_error", ""),
                            self.append_console_line(
                                tr(
                                    f"[本机][完成] 自定义模型「{spec.name}」已同步至云端（共 {tc} 个文件）。",
                                    f"[Local][Done] Custom model '{spec.name}' synced to cloud ({tc} file(s)).",
                                )
                            ),
                            self._apply_status_response(d, update_status_msg=True, expected_epoch=ep, expected_base=rb),
                        )
                    )
                else:
                    err = tr(
                        f"同步自定义模型「{spec.name}」失败 (HTTP {r.status_code})",
                        f"Failed to sync custom model '{spec.name}' (HTTP {r.status_code})",
                    )
                    self._dispatch_ui(lambda e=err: None if self._is_stale_runtime_callback(req_epoch, base) else self._report_model_action_error(e))
            except Exception as exc:
                err = tr(
                    f"同步自定义模型「{spec.name}」请求异常：{exc}",
                    f"Custom model sync request error for '{spec.name}': {exc}",
                )
                self._dispatch_ui(lambda e=err: None if self._is_stale_runtime_callback(req_epoch, base) else self._report_model_action_error(e))

        threading.Thread(target=worker, daemon=True).start()

    def select_model(self, model_id: str) -> None:
        spec = self._resolve_model_spec(model_id)
        if spec is None:
            return
        same_model = model_id == self.selected_model_id
        needs_remote_file_refresh = same_model and self.is_connected and self.total_count == 0 and spec.modality != ModelModality.COMFY_UI
        if same_model and not needs_remote_file_refresh:
            return
        self.model_action_error = ""
        self.selected_model_id = model_id
        if spec.modes:
            self.task_mode_id = spec.modes[0].id
        self.inference_steps = spec.default_steps
        if spec.modality == ModelModality.LLM_VLM:
            min_k = max(1, int(getattr(spec, "min_ctx_k", 4) or 4))
            max_k = max(min_k, int(getattr(spec, "max_ctx_k", 256) or 256))
            raw_k = self.context_length_k_by_model.get(model_id, spec.default_ctx_k)
            self.context_length_k = max(min_k, min(max_k, int(raw_k)))
            self._save_setting("qwenContextLengthK", self.context_length_k)
        cached = self._model_files_cache.get(model_id)
        if cached:
            self.model_files = [f.clone() for f in cached["files"]]
            self.downloaded_count = int(cached["downloaded_count"])
            self.total_count = int(cached["total_count"])
            self.total_size_gb = float(cached["total_size_gb"])
            self.all_downloaded = bool(cached["all_downloaded"])
        else:
            self.model_files = [f.clone() for f in spec.default_files]
            self.downloaded_count = sum(1 for f in self.model_files if f.exists)
            self.total_count = len(self.model_files)
            self.total_size_gb = round(sum(f.size_gb for f in self.model_files), 2)
            self.all_downloaded = False
        self.state_changed.emit()

        base = self.normalized_base_url
        if self.is_connected and base and not self.is_releasing_colab and spec.modality != ModelModality.COMFY_UI:
            req_epoch = self._runtime_epoch
            payload = self._build_model_request_payload(model_id)

            def worker() -> None:
                try:
                    r = self._admin_request("POST",
                        f"{base}/minimax_api/select_model",
                        json=payload,
                        timeout=30,
                    )
                    if r.status_code == 200:
                        data = r.json()
                        if data.get("action_ok") is False:
                            err = str(data.get("action_message") or tr("切换/同步模型失败。", "Failed to select/sync model."))
                            self._dispatch_ui(lambda e=err: None if self._is_stale_runtime_callback(req_epoch, base) else self._report_model_action_error(e))
                            return
                        self._dispatch_ui(
                            lambda d=data, ep=req_epoch, rb=base: self._apply_status_response(
                                d, update_status_msg=True, expected_epoch=ep, expected_base=rb
                            )
                        )
                except Exception as exc:
                    if spec.is_custom:
                        err = tr(f"同步模型「{spec.name}」异常：{exc}", f"Sync error for '{spec.name}': {exc}")
                        self._dispatch_ui(lambda e=err: None if self._is_stale_runtime_callback(req_epoch, base) else self._report_model_action_error(e))

            threading.Thread(target=worker, daemon=True).start()
        elif self.is_connected and base and not self.is_releasing_colab:
            self.check_colab_status(silent=True)

    def set_task_mode(self, mode_id: str) -> None:
        self.task_mode_id = mode_id
        self.state_changed.emit()

    def download_model_weights(self) -> None:
        base = self.normalized_base_url
        if not self.is_connected or not base:
            self._report_model_action_error(
                tr("请先连接或唤醒 Colab 云端实例。", "Please connect or wake a Colab cloud runtime first.")
            )
            return

        target_model = self.selected_model_id
        spec = self.active_model_spec
        model_name = spec.name
        verifying = bool(self.all_downloaded)
        self.model_action_error = ""
        self.is_downloading_weights = True
        self.is_verifying_weights = verifying
        self.downloading_model_id = target_model
        self.model_task_progress = 0.01
        self.status_message = (
            tr(
                f"正在校验 {model_name} 权重完整性并同步云盘备份...",
                f"Verifying {model_name} files & syncing Drive backup...",
            )
            if verifying
            else tr(
                f"正在云端启动 8 线程极速下载 {model_name} 模型...",
                f"Starting 8-thread cloud download for {model_name} model...",
            )
        )
        self.append_console_line(
            tr(
                f"[本机][{'校验' if verifying else '下载'}] 请求云端{'校验' if verifying else '下载'}「{model_name}」({spec.repo_id})...",
                f"[Local][{'Verify' if verifying else 'Download'}] Requesting cloud {'verification' if verifying else 'download'} for '{model_name}' ({spec.repo_id})...",
            )
        )
        self.state_changed.emit()

        req_epoch = self._runtime_epoch
        payload = self._build_model_request_payload(target_model)

        def worker() -> None:
            try:
                r = self._admin_request("POST",
                    f"{base}/minimax_api/download_model",
                    json=payload,
                    timeout=60,
                )
                if self._is_stale_runtime_callback(req_epoch, base):
                    return
                if r.status_code != 200:
                    err_msg = tr(
                        f"下载请求被云端拒绝 (HTTP {r.status_code})：{r.text[:160]}",
                        f"Cloud download request failed (HTTP {r.status_code}): {r.text[:160]}",
                    )
                    self._dispatch_ui(lambda m=err_msg: None if self._is_stale_runtime_callback(req_epoch, base) else self._report_model_action_error(m))
                    return
                data = r.json()
                resp_mid = str(data.get("selected_model_id") or "")
                if data.get("ok") is False or (resp_mid and resp_mid != target_model):
                    err_msg = str(
                        data.get("action_message")
                        or tr(
                            f"当前云端服务版本较旧，尚未支持「{model_name}」。请点击左侧「安全热更新云端服务（不释放实例）」同步最新代码后再下载。",
                            f"Cloud server is outdated and does not support '{model_name}'. Click 'Safe Hot-Update Cloud Server' first.",
                        )
                    )
                    self._dispatch_ui(lambda m=err_msg: None if self._is_stale_runtime_callback(req_epoch, base) else self._report_model_action_error(m))
                    return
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
                        params={"model_id": self.selected_model_id or target_model},
                        timeout=25,
                    )
                    if self._is_stale_runtime_callback(req_epoch, base):
                        break
                    if sr.status_code != 200:
                        err_msg = tr(
                            f"轮询下载进度失败 (HTTP {sr.status_code})。",
                            f"Download status polling failed (HTTP {sr.status_code}).",
                        )
                        self._dispatch_ui(lambda m=err_msg: None if self._is_stale_runtime_callback(req_epoch, base) else self._report_model_action_error(m))
                        break
                    sdata = sr.json()
                    self._dispatch_ui(
                        lambda sd=sdata, ep=req_epoch, rb=base: self._apply_status_response(
                            sd, update_status_msg=True, expected_epoch=ep, expected_base=rb
                        )
                    )
                    if not sdata.get("is_downloading", False):
                        tmsg = str(sdata.get("task_message") or "")
                        if any(k in tmsg for k in ("出错", "失败", "Error", "Failed", "异常")):
                            self._dispatch_ui(lambda m=tmsg: None if self._is_stale_runtime_callback(req_epoch, base) else self._report_model_action_error(m))
                        else:
                            dl_c = int(sdata.get("downloaded_count") or 0)
                            tot_c = int(sdata.get("total_count") or 0)
                            self._dispatch_ui(
                                lambda ep=req_epoch, rb=base, dc=dl_c, tc=tot_c: None if self._is_stale_runtime_callback(ep, rb) else self.append_console_line(
                                    tr(
                                        f"[本机][完成] 「{model_name}」模型文件已就绪 ({dc}/{tc})。",
                                        f"[Local][Done] '{model_name}' files ready ({dc}/{tc}).",
                                    )
                                )
                            )
                        break
            except Exception as exc:
                msg = tr(f"下载模型请求异常：{exc}", f"Model download request error: {exc}")
                self._dispatch_ui(lambda m=msg: None if self._is_stale_runtime_callback(req_epoch, base) else self._report_model_action_error(m))
            finally:

                def done() -> None:
                    self.is_downloading_weights = False
                    self.is_verifying_weights = False
                    self.downloading_model_id = ""
                    self.state_changed.emit()

                self._dispatch_ui(done)

        threading.Thread(target=worker, daemon=True).start()

    def load_model_to_vram(self) -> None:
        base = self.normalized_base_url
        if not self.is_connected or not base:
            self._report_model_action_error(
                tr("请先连接或唤醒 Colab 云端实例。", "Please connect or wake a Colab cloud runtime first.")
            )
            return
        if not self.all_downloaded:
            self._report_model_action_error(
                tr(
                    "请先点击「下载模型」将模型文件拉取到云盘/实例磁盘。",
                    "Please click 'Download Model' to fetch model files first.",
                )
            )
            return

        target_model = self.selected_model_id
        model_name = self.active_model_spec.name
        self.model_action_error = ""
        self.is_loading_model = True
        self.loading_model_id = target_model
        self._last_model_activity_ts = time.time()
        self.model_task_progress = 0.05
        self.status_message = tr(
            f"正在将 {model_name} 加载到云端 GPU...",
            f"Loading {model_name} onto cloud GPU...",
        )
        self.append_console_line(
            tr(
                f"[本机][加载] 开始将「{model_name}」装载至云端 GPU 显存（上下文 {self.context_length_k}K）...",
                f"[Local][Load] Loading '{model_name}' into cloud GPU VRAM (context {self.context_length_k}K)...",
            )
        )
        self.state_changed.emit()

        req_epoch = self._runtime_epoch
        payload = self._build_model_request_payload(
            target_model,
            {
                "precision_mode": self.selected_precision,
                "offload_mode": self.selected_offload,
                "context_length": self.context_length_tokens,
            },
        )

        def worker() -> None:
            try:
                r = self._admin_request("POST", f"{base}/minimax_api/load_model", json=payload, timeout=60)
                if self._is_stale_runtime_callback(req_epoch, base):
                    return
                if r.status_code != 200:
                    err_msg = tr(
                        f"加载模型请求被云端拒绝 (HTTP {r.status_code})：{r.text[:160]}",
                        f"Cloud load request failed (HTTP {r.status_code}): {r.text[:160]}",
                    )
                    self._dispatch_ui(lambda m=err_msg: None if self._is_stale_runtime_callback(req_epoch, base) else self._report_model_action_error(m))
                    return
                data = r.json()
                if data.get("ok") is False:
                    err_msg = str(data.get("action_message") or tr("云端加载模型失败。", "Cloud model load failed."))
                    self._dispatch_ui(lambda m=err_msg: None if self._is_stale_runtime_callback(req_epoch, base) else self._report_model_action_error(m))
                    return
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
                        params={"model_id": self.selected_model_id or target_model},
                        timeout=25,
                    )
                    if self._is_stale_runtime_callback(req_epoch, base):
                        break
                    if sr.status_code != 200:
                        err_msg = tr(
                            f"轮询模型加载状态失败 (HTTP {sr.status_code})。",
                            f"Model load status polling failed (HTTP {sr.status_code}).",
                        )
                        self._dispatch_ui(lambda m=err_msg: None if self._is_stale_runtime_callback(req_epoch, base) else self._report_model_action_error(m))
                        break
                    sdata = sr.json()
                    self._dispatch_ui(
                        lambda sd=sdata, ep=req_epoch, rb=base: self._apply_status_response(
                            sd, update_status_msg=True, expected_epoch=ep, expected_base=rb
                        )
                    )
                    if not sdata.get("is_loading_vram", False):
                        tmsg = str(sdata.get("task_message") or "")
                        loaded_ids = [str(x) for x in (sdata.get("loaded_model_ids") or [])]
                        if target_model not in loaded_ids and any(k in tmsg for k in ("出错", "失败", "Error", "Failed", "异常", "不足")):
                            self._dispatch_ui(lambda m=tmsg: None if self._is_stale_runtime_callback(req_epoch, base) else self._report_model_action_error(m))
                        elif target_model in loaded_ids:
                            self._dispatch_ui(
                                lambda ep=req_epoch, rb=base: None if self._is_stale_runtime_callback(ep, rb) else self.append_console_line(
                                    tr(
                                        f"[本机][完成] 「{model_name}」已成功加载至云端 GPU。",
                                        f"[Local][Done] '{model_name}' loaded onto cloud GPU.",
                                    )
                                )
                            )
                        break
            except Exception as exc:
                msg = tr(f"加载模型请求异常：{exc}", f"Load to GPU request error: {exc}")
                self._dispatch_ui(lambda m=msg: None if self._is_stale_runtime_callback(req_epoch, base) else self._report_model_action_error(m))
            finally:

                def done() -> None:
                    self.is_loading_model = False
                    self.loading_model_id = ""
                    self.state_changed.emit()

                self._dispatch_ui(done)

        threading.Thread(target=worker, daemon=True).start()

    def _clear_local_loaded_record(self, model_id: str) -> None:
        if model_id == "all":
            self.loaded_model_ids.clear()
            self.loaded_models_detail.clear()
        else:
            self.loaded_model_ids = [m for m in self.loaded_model_ids if m != model_id]
            self.loaded_models_detail = [m for m in self.loaded_models_detail if m.id != model_id]

    def unload_model_from_vram(self, model_id: Optional[str] = None) -> None:
        target = model_id or self.selected_model_id
        base = self.normalized_base_url
        if not base:
            self._clear_local_loaded_record(target)
            self.state_changed.emit()
            return

        req_epoch = self._runtime_epoch
        self.status_message = tr("正在从 GPU 卸载模型并回收显存缓存...", "Unloading model from GPU & freeing VRAM cache...")
        self.state_changed.emit()

        def worker() -> None:
            try:
                r = self._admin_request("POST",
                    f"{base}/minimax_api/unload_model",
                    json={"model_id": target},
                    timeout=20,
                )
                if r.status_code == 200:
                    data = r.json()
                    self._dispatch_ui(
                        lambda d=data, ep=req_epoch, rb=base: self._apply_status_response(
                            d, update_status_msg=True, expected_epoch=ep, expected_base=rb
                        )
                    )
                    return
            except Exception:
                pass

            def fallback() -> None:
                if self._is_stale_runtime_callback(req_epoch, base):
                    return
                self._clear_local_loaded_record(target)
                self.status_message = tr("已清除本地 GPU 模型加载记录。", "Cleared local GPU model record.")
                self.state_changed.emit()

            self._dispatch_ui(fallback)

        threading.Thread(target=worker, daemon=True).start()


    # ─── Generation & Job Polling State Machine ──────────────────────────────

    def start_generation(
        self,
        first_frame_b64: Optional[str] = None,
        last_frame_b64: Optional[str] = None,
        reference_media_paths: Optional[List[str]] = None,
        audio_engine_override: Optional[str] = None,
        project_id: Optional[str] = None,
    ) -> bool:
        if self.is_generating:
            return False

        valid_pids = {p["id"] for p in self.media_projects} | {"shared"}
        resolved_pid = str(project_id or "").strip()
        if not resolved_pid or resolved_pid not in valid_pids:
            resolved_pid = self.active_media_project_id or "proj_default"

        prompt = self.visual_prompt.strip()
        if not prompt:
            self.status_message = tr("请先输入提示词或对话内容。", "Please enter a prompt or message first.")
            self.state_changed.emit()
            return False

        # ── 免开 GPU 快捷通道：Gemini TTS 配音 ──
        if (audio_engine_override or "").strip().lower() == "gemini_tts":
            api_key = str(getattr(self, "ai_studio_api_key", "") or "").strip()
            if not api_key:
                self.status_message = tr(
                    "请先在「设置 -> 密钥与工具」填写 Gemini API Key 后再使用免卡配音。",
                    "Please configure your Gemini API Key in Settings -> Keys & Tools first.",
                )
                self.state_changed.emit()
                return False

            token = str(uuid.uuid4())
            self._active_generation_token = token
            self.model_action_error = ""
            self.is_generating = True
            self.progress_value = 0.08
            self.current_job_elapsed = 0.0
            self._job_start_local_ts = time.time()
            self._elapsed_timer.start()

            voice_name = (self.audio_gemini_voice or "Kore").strip() or "Kore"
            gemini_model = (self.audio_gemini_model or "gemini-3.8-flash-tts").strip() or "gemini-3.8-flash-tts"
            style_instruct = (self.audio_instruct or "").strip()
            self.visual_prompt = ""
            self.status_message = tr(
                f"正在使用 {gemini_model}（{voice_name}）生成语音配音...",
                f"Synthesizing speech via {gemini_model} ({voice_name})...",
            )
            self.state_changed.emit()

            def _tts_worker() -> None:
                from windows_app import ai_studio_client as _asc

                t0 = time.time()
                ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
                save_dir = get_local_save_dir()
                out_path = save_dir / f"gemini_tts_{voice_name.lower()}_{ts_tag}.wav"
                active_cloud_vid = self._resolve_active_cloud_voice_id(voice_name)
                tts_meta: Dict[str, Any] = {}
                ok, res_or_err = _asc.synthesize_tts_wav(
                    api_key=api_key,
                    text=prompt,
                    output_wav_path=out_path,
                    voice_name=voice_name,
                    style_instruct=style_instruct,
                    language=getattr(self, "language", "zh"),
                    model_id=gemini_model,
                    meta_out=tts_meta,
                    cloud_voice_id=active_cloud_vid,
                )
                elapsed = round(max(0.1, time.time() - t0), 1)

                def _finish() -> None:
                    self.record_gemini_tts_result(tts_meta)
                    if self._active_generation_token != token:
                        return
                    self.is_generating = False
                    self._elapsed_timer.stop()
                    if ok:
                        self.progress_value = 1.0
                        self.current_job_elapsed = elapsed
                        self.media_elapsed_map[out_path.name] = float(elapsed)
                        self._save_setting("mediaElapsedSecondsMap", self.media_elapsed_map)
                        pid = resolved_pid
                        cur_meta = dict(self.media_meta_map.get(str(out_path)) or {})
                        cur_meta["project_id"] = pid
                        self.media_meta_map[str(out_path)] = cur_meta
                        self._save_setting("mediaLibraryMeta", self.media_meta_map)
                        for p in self.media_projects:
                            if p["id"] == pid:
                                p["updated_ts"] = time.time()
                                self._save_setting("mediaProjects", self.media_projects)
                                break
                        self.refresh_local_media_gallery(auto_select_first=False)
                        self.select_local_media(out_path, auto_play=True)
                        cost_val = float(tts_meta.get("cost_usd") or 0.0)
                        if cost_val > 0:
                            cost_str = "<$0.001" if cost_val < 0.001 else f"${cost_val:.3f}"
                            self.status_message = tr(
                                f"配音生成完成（耗时 {elapsed}s · 本次约 {cost_str}），已保存至项目媒体库。",
                                f"Voiceover generated in {elapsed}s (~{cost_str}) and saved to project library.",
                            )
                        else:
                            self.status_message = tr(
                                f"配音生成完成（耗时 {elapsed}s），已保存至项目媒体库。",
                                f"Voiceover generated in {elapsed}s and saved to project library.",
                            )
                        mode_used = str(tts_meta.get("style_mode_used") or "")
                        if mode_used == "plain_fallback":
                            self.status_message = tr(
                                f"配音完成（耗时 {elapsed}s）· 当前 3.8 接口未接受纯文本风格参数，已按原声生成；可尝试「云端重塑音色」或切至 3.1 / 2.5 Pro。",
                                f"Done in {elapsed}s · Style parameter fell back to plain voice; try Cloud Voice Design or switch to 3.1 / 2.5 Pro.",
                            )
                        self.append_console_line(
                            tr(
                                f"[Gemini TTS 完成] {out_path.name} ({elapsed}s, mode={mode_used or 'default'})",
                                f"[Gemini TTS Complete] {out_path.name} ({elapsed}s, mode={mode_used or 'default'})",
                            )
                        )
                    else:
                        self.progress_value = 0.0
                        self._report_model_action_error(
                            tr(f"Gemini TTS 生成失败：{res_or_err}", f"Gemini TTS failed: {res_or_err}")
                        )
                    self.state_changed.emit()

                self._dispatch_ui(_finish)

            threading.Thread(target=_tts_worker, daemon=True).start()
            return True

        spec = self.active_model_spec
        modality = spec.modality

        effective_task_mode = self.task_mode_id
        target_model_id = self.selected_model_id
        ref_paths: List[str] = []
        if modality in (ModelModality.VIDEO_AUDIO, ModelModality.VIDEO):
            if self.task_mode_id in {"fl2va", "t2va"}:
                effective_task_mode = "fl2va" if (first_frame_b64 or last_frame_b64) else "t2va"
            elif self.task_mode_id == "ref2va":
                ref_paths = [
                    p
                    for p in (reference_media_paths or [])
                    if isinstance(p, str) and p.strip() and self._is_allowed_local_media_file(Path(p))
                ][:9]
                if not ref_paths:
                    self.status_message = tr(
                        "「素材」模式请先点击输入框左侧「+」从素材库选择至少 1 个参考素材。",
                        "Ingredients mode requires at least 1 reference asset from your library.",
                    )
                    self.state_changed.emit()
                    return False
                if target_model_id != "minimax_h3_ref2va":
                    if "minimax_h3_ref2va" in self.loaded_model_ids:
                        target_model_id = "minimax_h3_ref2va"
                    else:
                        self.status_message = tr(
                            "「素材」模式需要加载「MiniMax-H3 Ref2VA (33B · 多素材)」（与 MiniMax-H3 共享编码器，仅增量下载 ~62 GB），请先在「算力与模型」页下载并加载到 GPU。",
                            "Ingredients mode requires 'MiniMax-H3 Ref2VA (33B · Ingredients)' (shares encoder/VAE, +62 GB delta). Please download & load it in Cloud & Models.",
                        )
                        self.state_changed.emit()
                        return False
        elif modality == ModelModality.AUDIO:
            if self.task_mode_id in {"tts_clone", "v2a"}:
                ref_paths = [
                    p
                    for p in (reference_media_paths or [])
                    if isinstance(p, str) and p.strip() and self._is_allowed_local_media_file(Path(p))
                ][:3]
                if self.task_mode_id == "tts_clone" and not ref_paths:
                    active_cid = (getattr(self, "active_clone_voice_id", "") or "").strip()
                    if active_cid:
                        for cv in (getattr(self, "clone_voice_presets", []) or []):
                            if cv.get("id") == active_cid:
                                cand_ref = str(cv.get("ref_audio_path") or "").strip()
                                if cand_ref and self._is_allowed_local_media_file(Path(cand_ref)):
                                    ref_paths = [cand_ref]
                                break
                if self.task_mode_id == "tts_clone" and not ref_paths:
                    self.status_message = tr(
                        "音色克隆模式请先从素材库或本地选择 1 段参考音频。",
                        "Voice Clone mode requires 1 reference audio clip.",
                    )
                    self.state_changed.emit()
                    return False
                if self.task_mode_id == "v2a" and not ref_paths:
                    self.status_message = tr(
                        "视频配音模式请先从素材库选择 1 个参考视频。",
                        "Video-to-SFX mode requires 1 reference video.",
                    )
                    self.state_changed.emit()
                    return False
        if self.task_mode_id == "i2i_edit" and not first_frame_b64 and not last_frame_b64:
            self.status_message = tr(
                "指令修图/重绘模式请至少上传一张参考原图。",
                "Instruction Edit / Img2Img mode requires at least one reference image.",
            )
            self.state_changed.emit()
            return False

        base = self.normalized_base_url
        if not self.is_connected or not base:
            self.status_message = tr(
                "尚未连接云端 Colab 服务，请先唤醒或连接实例。",
                "Not connected to Colab server. Please wake or connect a runtime first.",
            )
            self.state_changed.emit()
            return False
        target_spec = self._resolve_model_spec(target_model_id) or spec
        target_loaded = (
            target_model_id in self.loaded_model_ids
            or (target_model_id == self.selected_model_id and self.is_selected_model_loaded_in_vram)
        )
        if not target_loaded:
            self.status_message = tr(
                f"请先在算力与模型页点击「加载到 GPU」加载 {target_spec.name}。",
                f"Please click 'Load to GPU' in Cloud & Models to load {target_spec.name} first.",
            )
            self.state_changed.emit()
            return False

        token = str(uuid.uuid4())
        self._active_generation_token = token
        self.model_action_error = ""
        self.is_generating = True
        self._last_model_activity_ts = time.time()
        self.progress_value = 0.01
        self.current_job_elapsed = 0.0
        self._job_start_local_ts = time.time()
        self._elapsed_timer.start()

        width, height = (
            (self.selected_image_res.width, self.selected_image_res.height)
            if modality == ModelModality.IMAGE
            else (self.selected_video_res.width, self.selected_video_res.height)
        )

        assistant_idx: Optional[int] = None
        chat_messages_payload: Optional[List[Dict[str, str]]] = None
        if modality == ModelModality.LLM_VLM:
            has_img = bool(first_frame_b64 or last_frame_b64) and self.task_mode_id == "vlm"
            self.chat_history.append(ChatTurnItem(role="user", content=prompt, has_image=has_img))
            chat_messages_payload = [{"role": t.role, "content": t.content} for t in self.chat_history]
            self.chat_history.append(ChatTurnItem(role="assistant", content="", thinking=""))
            assistant_idx = len(self.chat_history) - 1
            self.visual_prompt = ""
            self.chat_changed.emit()

        payload: Dict[str, Any] = {
            "model_id": target_model_id,
            "task_mode": effective_task_mode,
            "visual_prompt": prompt,
            "negative_prompt": self.negative_prompt,
            "soundscape_prompt": self.soundscape_prompt,
            "music_prompt": self.music_prompt,
            "width": width,
            "height": height,
            "num_frames": snap_video_frames(self.num_frames),
            "num_inference_steps": int(self.inference_steps),
            "fps": 24,
            "seed": int(self.seed),
            "randomize_seed": bool(self.randomize_seed),
            "batch_count": 1 if modality == ModelModality.LLM_VLM else int(self.batch_count),
            "denoising_strength": float(self.denoising_strength),
            "enable_thinking": bool(self.enable_thinking),
            "max_new_tokens": int(self.max_new_tokens),
            "context_length": self.context_length_tokens,
            "temperature": float(self.temperature),
            "top_p": float(self.top_p),
            "top_k": 20,
            "min_p": 0.0,
            "presence_penalty": float(self.presence_penalty),
            "repeat_penalty": 1.0,
            "reasoning_effort": self.reasoning_effort,
            "audio_duration": float(self.audio_duration),
            "audio_lyrics": str(self.audio_lyrics or ""),
            "audio_voice": str(self.audio_voice or "Vivian"),
            "audio_language": str(self.audio_language or "Auto"),
            "audio_instruct": str(self.audio_instruct or ""),
            "audio_ref_text": str(self.audio_ref_text or ""),
            "audio_cfg_scale": float(self.audio_cfg_scale),
            "audio_exaggeration": float(self.audio_exaggeration),
            "audio_pace_cfg": float(self.audio_pace_cfg),
        }
        if chat_messages_payload is not None:
            payload["chat_messages"] = chat_messages_payload
        if self.task_mode_id in {"fl2va", "i2v", "i2i_edit", "vlm"}:
            if first_frame_b64:
                payload["first_frame_base64"] = first_frame_b64
            if last_frame_b64:
                payload["last_frame_base64"] = last_frame_b64

        self.visual_prompt = ""
        self.soundscape_prompt = ""
        self.music_prompt = ""

        self.status_message = tr(
            f"正在向云端提交 {target_spec.name} 推理任务...",
            f"Submitting {target_spec.name} inference job to cloud...",
        )
        self.state_changed.emit()

        def worker() -> None:
            try:
                if effective_task_mode in ("ref2va", "tts_clone", "v2a") and ref_paths:
                    image_exts = IMAGE_MEDIA_EXTS
                    audio_exts = AUDIO_MEDIA_EXTS
                    uploaded_refs: List[Dict[str, Any]] = []
                    total_refs = len(ref_paths)
                    for idx, rp_str in enumerate(ref_paths, start=1):
                        rp = Path(rp_str)
                        raw_bytes = rp.read_bytes()
                        is_img = rp.suffix.lower() in image_exts
                        is_aud = rp.suffix.lower() in audio_exts

                        def _set_up_msg(i: int = idx, fn: str = rp.name) -> None:
                            if self._active_generation_token == token:
                                self.status_message = tr(
                                    f"正在上传参考素材 ({i}/{total_refs}): {fn}...",
                                    f"Uploading reference asset ({i}/{total_refs}): {fn}...",
                                )
                                self.state_changed.emit()

                        self._dispatch_ui(_set_up_msg)
                        up_r = self._admin_request(
                            "POST",
                            f"{base}/minimax_api/upload_ref",
                            params={"filename": rp.name},
                            data=raw_bytes,
                            headers={"Content-Type": "application/octet-stream"},
                            timeout=120,
                        )
                        if up_r.status_code == 200:
                            up_data = up_r.json()
                            ref_id = str(up_data.get("ref_id") or "")
                            if not ref_id:
                                raise RuntimeError(tr("云端未返回素材 ID", "Server returned empty ref_id"))
                            uploaded_refs.append({
                                "type": "audio" if is_aud else ("image" if is_img else "video"),
                                "ref_id": ref_id,
                                "name": rp.name,
                            })
                        elif up_r.status_code == 404 and is_img and len(raw_bytes) <= 10 * 1024 * 1024:
                            uploaded_refs.append({
                                "type": "image",
                                "base64": base64.b64encode(raw_bytes).decode("ascii"),
                                "name": rp.name,
                            })
                        else:
                            raise RuntimeError(
                                tr(
                                    f"云端参考素材上传失败 (HTTP {up_r.status_code})，请先在算力页热更新云端服务。",
                                    f"Reference upload failed (HTTP {up_r.status_code}). Please hot-redeploy cloud server.",
                                )
                            )
                    payload["reference_items"] = uploaded_refs

                r = self._admin_request("POST", f"{base}/minimax_api/generate", json=payload, timeout=30)
                if r.status_code != 200:
                    err_txt = r.text[:200]
                    raise RuntimeError(f"HTTP {r.status_code}: {err_txt}")
                job = r.json()
                if job.get("status") == "failed":
                    msg = localize_server_text(
                        strip_emoji(str(job.get("message") or tr("任务提交失败", "Failed to submit job")))
                    )

                    def on_fail() -> None:
                        if self._active_generation_token != token:
                            return
                        if assistant_idx is not None and assistant_idx < len(self.chat_history):
                            self.chat_history[assistant_idx].content = msg
                            self.chat_changed.emit()
                        self.is_generating = False
                        self.progress_value = 0.0
                        self._report_model_action_error(msg)

                    self._dispatch_ui(on_fail)
                    return

                job_id = str(job.get("job_id") or "")
                self._poll_colab_job(base, job_id, token, assistant_idx, project_id=resolved_pid)
            except Exception as exc:
                err_msg = tr(f"提交推理任务失败：{exc}", f"Failed to submit inference job: {exc}")

                def on_exc() -> None:
                    if self._active_generation_token != token:
                        return
                    if assistant_idx is not None and assistant_idx < len(self.chat_history):
                        self.chat_history[assistant_idx].content = err_msg
                        self.chat_changed.emit()
                    self.is_generating = False
                    self.progress_value = 0.0
                    self._report_model_action_error(err_msg)

                self._dispatch_ui(on_exc)

        threading.Thread(target=worker, daemon=True).start()
        return True

    def _download_media_to_local(
        self,
        base_url: str,
        rel_or_abs_url: str,
        filename: str,
        elapsed: Optional[float],
        project_id: Optional[str] = None,
    ) -> Optional[Path]:
        full_url = rel_or_abs_url if rel_or_abs_url.startswith("http") else f"{base_url}{rel_or_abs_url}"
        save_dir = get_local_save_dir()
        safe_name = Path(filename).name
        dst = save_dir / safe_name
        tmp_dst = save_dir / f".{safe_name}.{uuid.uuid4().hex[:8]}.part"
        try:
            with self._admin_request("GET", full_url, stream=True, timeout=(15, 45)) as r:
                if r.status_code != 200:
                    raise RuntimeError(f"HTTP {r.status_code}")
                total_bytes = 0
                with tmp_dst.open("wb") as fp:
                    for chunk in r.iter_content(chunk_size=262144):
                        if chunk:
                            fp.write(chunk)
                            total_bytes += len(chunk)
                if total_bytes < 256:
                    raise RuntimeError("Empty media payload")
            os.replace(tmp_dst, dst)
        except Exception:
            try:
                tmp_dst.unlink(missing_ok=True)
            except Exception:
                pass
            raise

        def _persist_elapsed() -> None:
            if elapsed is not None and elapsed > 0:
                self.media_elapsed_map[safe_name] = float(elapsed)
                self._save_setting("mediaElapsedSecondsMap", self.media_elapsed_map)
            pid = project_id or self.active_media_project_id or "proj_default"
            cur_meta = dict(self.media_meta_map.get(str(dst)) or {})
            if "project_id" not in cur_meta:
                cur_meta["project_id"] = pid
                self.media_meta_map[str(dst)] = cur_meta
                self._save_setting("mediaLibraryMeta", self.media_meta_map)
                for p in self.media_projects:
                    if p["id"] == pid:
                        p["updated_ts"] = time.time()
                        self._save_setting("mediaProjects", self.media_projects)
                        break

        self._dispatch_ui(_persist_elapsed)
        return dst

    def _poll_colab_job(
        self,
        base: str,
        job_id: str,
        token: str,
        assistant_idx: Optional[int],
        project_id: Optional[str] = None,
    ) -> None:
        req_epoch = self._runtime_epoch
        poll_interval = 0.6 if assistant_idx is not None else 1.0
        consecutive_404 = 0
        consecutive_errors = 0
        dl_lock = threading.Lock()
        scheduled_files: set[str] = set()
        downloaded_files: set[str] = set()
        failed_files: Dict[str, str] = {}
        inflight_threads: List[threading.Thread] = []

        def _enqueue_download(fname: str, vurl: str, el: Optional[float]) -> None:
            if not fname or not vurl:
                return
            with dl_lock:
                if fname in scheduled_files:
                    return
                scheduled_files.add(fname)

            def _dl_worker() -> None:
                last_err = ""
                for attempt in range(3):
                    if self._active_generation_token != token:
                        return
                    try:
                        if project_id is not None:
                            saved = self._download_media_to_local(
                                base, vurl, fname, el, project_id=project_id
                            )
                        else:
                            saved = self._download_media_to_local(base, vurl, fname, el)
                        if saved is not None:
                            with dl_lock:
                                downloaded_files.add(fname)

                            def _on_saved(p: Path = saved, name: str = fname) -> None:
                                if self._active_generation_token != token:
                                    return
                                self.refresh_local_media_gallery(auto_select_first=False)
                                self.select_local_media(p, auto_play=True)
                                self.append_console_line(
                                    tr(
                                        f"[回传完成] {name} 已保存至本地作品库。",
                                        f"[Transfer Complete] Saved {name} locally.",
                                    )
                                )
                                self.state_changed.emit()

                            self._dispatch_ui(_on_saved)
                            return
                    except Exception as exc:
                        last_err = str(exc)
                    if attempt < 2 and self._active_generation_token == token:
                        time.sleep(1.5 * (attempt + 1))

                with dl_lock:
                    failed_files[fname] = last_err or "download failed"
                self._dispatch_ui(
                    lambda name=fname, err=last_err: self.append_console_line(
                        tr(
                            f"[回传失败] {name}: {err}",
                            f"[Transfer Failed] {name}: {err}",
                        )
                    )
                )

            t = threading.Thread(target=_dl_worker, daemon=True)
            with dl_lock:
                inflight_threads.append(t)
            t.start()

        while self._active_generation_token == token:
            time.sleep(poll_interval)
            if self._active_generation_token != token:
                return

            try:
                r = self._admin_request("GET", f"{base}/minimax_api/job/{job_id}", timeout=30)
                if r.status_code == 404:
                    consecutive_404 += 1
                    if consecutive_404 >= 5:
                        self._dispatch_ui(
                            lambda ep=req_epoch: None if self._is_stale_runtime_callback(ep) else self.reset_stale_remote_runtime_state(
                                tr(
                                    "云端推理进程已中断（可能因显存溢出或实例释放），请重新唤醒实例。",
                                    "Cloud inference process interrupted (possible OOM or runtime release). Please wake the runtime again.",
                                )
                            )
                        )
                        return
                    continue
                if r.status_code != 200:
                    consecutive_errors += 1
                    if consecutive_errors >= 12:

                        def on_abort() -> None:
                            if self._active_generation_token == token:
                                self.is_generating = False
                                self.progress_value = 0.0
                                self._report_model_action_error(
                                    tr(
                                        "轮询云端任务多次失败，请检查网络连接。",
                                        "Polling cloud job failed repeatedly. Please check your network connection.",
                                    )
                                )

                        self._dispatch_ui(on_abort)
                        return
                    continue

                consecutive_404 = 0
                consecutive_errors = 0
                job = r.json()
            except Exception:
                consecutive_errors += 1
                if consecutive_errors >= 12:

                    def on_net_abort() -> None:
                        if self._active_generation_token == token:
                            self.is_generating = False
                            self.progress_value = 0.0
                            self._report_model_action_error(
                                tr(
                                    "网络连接连续超时，已停止轮询。",
                                    "Network connection timed out repeatedly. Stopped polling.",
                                )
                            )

                    self._dispatch_ui(on_net_abort)
                    return
                continue

            # Dispatch non-blocking background downloads immediately without stalling UI progress
            for item in job.get("completed_videos") or []:
                fname = str(item.get("filename") or "")
                vurl = str(item.get("video_url") or "")
                el = float(item["elapsed"]) if item.get("elapsed") is not None else None
                _enqueue_download(fname, vurl, el)

            status = str(job.get("status") or "")
            if status == "completed":
                fname = str(job.get("filename") or "")
                vurl = str(job.get("video_url") or "")
                el = float(job["elapsed"]) if job.get("elapsed") is not None else None
                _enqueue_download(fname, vurl, el)

            with dl_lock:
                has_pending_dl = any(t.is_alive() for t in inflight_threads)

            def update_ui(
                j: dict = job,
                st: str = status,
                pending_dl: bool = has_pending_dl,
            ) -> None:
                if self._active_generation_token != token or self._is_stale_runtime_callback(req_epoch):
                    return

                if isinstance(j.get("telemetry"), dict):
                    self._apply_live_telemetry_snapshot(j["telemetry"], expected_epoch=req_epoch)

                raw_prog = float(j.get("progress") or 0.0)
                if st != "completed":
                    self.progress_value = min(0.98, max(0.0, raw_prog))
                elif pending_dl:
                    self.progress_value = max(self.progress_value, 0.99)

                if st == "completed" and pending_dl:
                    self.status_message = tr(
                        "云端渲染已完成，正在高速回传结果文件至本地预览 (99%)...",
                        "Cloud rendering complete. Transferring output locally (99%)...",
                    )
                elif j.get("message"):
                    self.status_message = localize_server_text(strip_emoji(self.masked_url(str(j["message"]))))
                if j.get("elapsed") is not None:
                    self.current_job_elapsed = max(self.current_job_elapsed, float(j["elapsed"]))
                if j.get("seed") is not None:
                    self.seed = int(j["seed"])

                if isinstance(j.get("console_lines"), list) and j["console_lines"]:
                    self._apply_remote_console_lines(j["console_lines"])

                if assistant_idx is not None and assistant_idx < len(self.chat_history):
                    turn = self.chat_history[assistant_idx]
                    if j.get("thinking_output") is not None:
                        turn.thinking = str(j["thinking_output"])
                    if j.get("text_output") is not None:
                        turn.content = str(j["text_output"])
                    self.chat_changed.emit()

                if st == "completed" and not pending_dl:
                    self.is_generating = False
                    self._last_model_activity_ts = time.time()
                    self.progress_value = 1.0
                    self.state_changed.emit()
                    self.check_colab_status(silent=True)
                elif st == "failed":
                    raw_msg = str(j.get("message") or tr("云端推理失败", "Cloud inference failed"))
                    msg = localize_server_text(strip_emoji(raw_msg))
                    if assistant_idx is not None and assistant_idx < len(self.chat_history):
                        if not self.chat_history[assistant_idx].content:
                            self.chat_history[assistant_idx].content = msg
                            self.chat_changed.emit()
                    self.is_generating = False
                    self.progress_value = 0.0
                    is_manual_abort = ("已手动停止" in raw_msg) or ("Manually stopped" in raw_msg)
                    if is_manual_abort:
                        self.status_message = msg
                        self.state_changed.emit()
                    else:
                        self._report_model_action_error(msg)
                else:
                    self.state_changed.emit()

            self._dispatch_ui(update_ui)

            if status == "completed":
                while self._active_generation_token == token:
                    with dl_lock:
                        alive = [t for t in inflight_threads if t.is_alive()]
                    if not alive:
                        break
                    alive[0].join(timeout=0.3)

                if self._active_generation_token != token:
                    return

                with dl_lock:
                    dl_count = len(downloaded_files)
                    errs = dict(failed_files)

                def finalize_completed(j: dict = job, ok_cnt: int = dl_count, err_map: Dict[str, str] = errs) -> None:
                    if self._active_generation_token != token:
                        return
                    self.is_generating = False
                    self._last_model_activity_ts = time.time()
                    self.progress_value = 1.0
                    b_cnt = int(j.get("batch_count") or 1)
                    if err_map:
                        bad_names = ", ".join(err_map.keys())
                        self.status_message = tr(
                            f"云端生成完成，但部分文件回传失败（{bad_names}），可在云盘/输出目录重试。",
                            f"Cloud generation finished, but some downloads failed ({bad_names}).",
                        )
                    elif b_cnt > 1 and ok_cnt > 0:
                        self.status_message = tr(
                            f"批量生成全部完成（共 {b_cnt} 项），已自动回传保存至本地目录！",
                            f"Batch generation complete ({b_cnt} items) and auto-saved locally!",
                        )
                    self.state_changed.emit()
                    self.check_colab_status(silent=True)

                if has_pending_dl or errs:
                    self._dispatch_ui(finalize_completed)
                return

            if status == "failed":
                return

    def cancel_current_generation(self) -> None:
        self._active_generation_token = str(uuid.uuid4())
        self.model_action_error = ""
        self.is_generating = False
        self.progress_value = 0.0
        self.status_message = tr(
            "已发送停止信号，正在中断云端 GPU 当前采样任务...",
            "Stop signal sent. Interrupting active cloud GPU sampling job...",
        )
        self._remote_progress_lines = []
        self.live_console_lines = [
            ln for ln in self.live_console_lines if "实时下载/采样进度流" not in ln
        ]
        self.state_changed.emit()
        self.console_changed.emit()

        base = self.normalized_base_url
        if base:
            threading.Thread(
                target=lambda: self._safe_post_empty(f"{base}/minimax_api/cancel", timeout=12),
                daemon=True,
            ).start()

    def _safe_post_empty(self, url: str, timeout: int = 12) -> None:
        try:
            self._admin_request("POST", url, json={}, timeout=timeout)
        except Exception:
            pass

