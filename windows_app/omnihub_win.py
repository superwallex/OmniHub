#!/usr/bin/env python3
"""
OmniHub Windows Desktop Client — Main Entry Point.

Execution modes:
  1. Modern Edge WebView2 Desktop UI (Default): `OmniHub.exe` or `python windows_app/omnihub_win.py`
  2. Legacy Qt6 Fallback UI: `python windows_app/omnihub_win.py --qt`
  3. Headless Bridge CLI mode: `OmniHub.exe --bridge-cli <auth_status|auth_url|auth_code|auth_logout|wake|keepalive|stop_all> ...`
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _ensure_gui_stdio() -> None:
    """In Windows SUBSYSTEM:WINDOWS GUI mode, stdout/stderr are None unless piped."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


_IGNORED_WEBVIEW_NAV_ERRORS = {"ConnectionAborted", "OperationCanceled"}


def _should_ignore_webview_error(err_status: object) -> bool:
    """Return True for benign WebView2 navigation errors caused by redirects/cancellations."""
    return str(err_status or "").strip() in _IGNORED_WEBVIEW_NAV_ERRORS


def _resolve_shared_webview_env(form: object, sibling_webviews: list[object]) -> object | None:
    """Find an initialized CoreWebView2.Environment from the main form or a sibling WebView2."""
    try:
        browser = getattr(form, "browser", None)
        main_wv = getattr(browser, "webview", None) if browser is not None else None
        main_core = getattr(main_wv, "CoreWebView2", None) if main_wv is not None else None
        if main_core is not None and getattr(main_core, "Environment", None) is not None:
            return main_core.Environment
    except Exception:
        pass
    for wv in sibling_webviews:
        try:
            if wv is None or getattr(wv, "IsDisposed", False):
                continue
            core = getattr(wv, "CoreWebView2", None)
            if core is not None and getattr(core, "Environment", None) is not None:
                return core.Environment
        except Exception:
            continue
    return None


def _setup_import_paths() -> None:
    internal_path: Path | None = None

    env_internal = os.environ.get("OMNIHUB_INTERNAL_DIR", "").strip()
    if env_internal and Path(env_internal).is_dir():
        internal_path = Path(env_internal).resolve()

    if internal_path is None:
        script_dir = Path(__file__).resolve().parent
        if (script_dir / "runtime").is_dir() and (script_dir / "site-packages").is_dir():
            internal_path = script_dir
        else:
            exe_dir = Path(sys.executable).resolve().parent
            if (exe_dir / "_internal" / "runtime").is_dir():
                internal_path = (exe_dir / "_internal").resolve()

    if internal_path is not None:
        if not getattr(sys, "frozen", False):
            sys.frozen = True  # type: ignore[attr-defined]
        if not hasattr(sys, "_MEIPASS"):
            sys._MEIPASS = str(internal_path)  # type: ignore[attr-defined]
        if hasattr(os, "add_dll_directory"):
            for dll_dir in (
                internal_path / "runtime",
                internal_path / "site-packages" / "PySide6",
                internal_path / "site-packages" / "shiboken6",
            ):
                if dll_dir.is_dir():
                    try:
                        os.add_dll_directory(str(dll_dir))
                    except Exception:
                        pass

    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        for p in (
            exe_dir,
            exe_dir / "_internal",
            exe_dir / "_internal" / "site-packages",
            internal_path,
            (internal_path / "site-packages") if internal_path else None,
            getattr(sys, "_MEIPASS", None),
        ):
            if p and Path(p).exists() and str(p) not in sys.path:
                sys.path.insert(0, str(p))
    else:
        repo_root = Path(__file__).resolve().parent.parent
        if str(repo_root) not in sys.path:
            sys.path.insert(0, str(repo_root))


_ensure_gui_stdio()
_setup_import_paths()

# Fast-path headless bridge mode (skips GUI initialization completely)
if len(sys.argv) >= 2 and sys.argv[1] == "--bridge-cli":
    import colab_bridge

    colab_bridge.run_cli(sys.argv[2:])


def _apply_windows_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("app.omnihub.studio.windows")
    except Exception:
        pass


def _sync_windows_titlebar_dark_mode(hwnd: int, dark: bool) -> None:
    """Enable native Windows 10/11 immersive dark/light titlebar via DWM."""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        import ctypes

        DWMWA_USE_IMMERSIVE_DARK_MODE = 20
        val = ctypes.c_int(1 if dark else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.wintypes.HWND(hwnd),
            DWMWA_USE_IMMERSIVE_DARK_MODE,
            ctypes.byref(val),
            ctypes.sizeof(val),
        )
    except Exception:
        pass


def _find_window_hwnd_by_title(title: str) -> int:
    if sys.platform != "win32":
        return 0
    try:
        import ctypes

        return int(ctypes.windll.user32.FindWindowW(None, title) or 0)
    except Exception:
        return 0


def _run_qt_fallback() -> int:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    from windows_app import __version__
    from windows_app.main_window import OmniHubMainWindow
    from windows_app.theme import build_app_icon
    from windows_app.viewmodel import OmniHubViewModel

    app = QApplication(sys.argv)
    app.setApplicationName("OmniHub")
    app.setApplicationVersion(__version__)
    app.setOrganizationName("OmniHub")
    app.setWindowIcon(build_app_icon())

    vm = OmniHubViewModel()
    win = OmniHubMainWindow(vm)
    vm.set_window_control_callbacks(hwnd_provider=lambda: int(win.winId()))
    win.showMaximized()

    _sync_windows_titlebar_dark_mode(int(win.winId()), vm.dark_mode)
    vm.theme_changed.connect(lambda: _sync_windows_titlebar_dark_mode(int(win.winId()), vm.dark_mode))
    app.aboutToQuit.connect(vm.shutdown)

    vm.start()
    return app.exec()


def _run_webview_studio() -> int:
    import webview
    from windows_app.models import get_app_config_dir
    from windows_app.viewmodel import OmniHubViewModel
    from windows_app.web_server import WebStudioServer

    vm = OmniHubViewModel()
    vm.embedded_notebooklm_supported = sys.platform == "win32"
    vm.embedded_aistudio_supported = sys.platform == "win32"
    vm.embedded_flow_supported = sys.platform == "win32"
    win_ref: dict[str, object] = {
        "win": None,
        "comfy_win": None,
        "notebooklm_win": None,
        "aistudio_win": None,
        "flow_win": None,
    }
    main_hwnd_ref: dict[str, int] = {"hwnd": 0}
    storage_dir = get_app_config_dir() / "webview_storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    title = "OmniHub"

    embedded_hosts: list["_EmbeddedWebHost"] = []
    pending_hosts: list["_EmbeddedWebHost"] = []
    main_core_hook = {"hooked": False}

    def _ensure_main_core_hook(form) -> None:
        if main_core_hook["hooked"]:
            return
        try:
            browser = getattr(form, "browser", None)
            main_wv = getattr(browser, "webview", None) if browser is not None else None
            if main_wv is None:
                return
            main_core_hook["hooked"] = True

            def _on_main_ready(_sender, _args) -> None:
                hosts_to_init = list(pending_hosts)
                pending_hosts.clear()
                for host in hosts_to_init:
                    try:
                        host.resume_after_main_ready(form)
                    except Exception:
                        pass

            main_wv.CoreWebView2InitializationCompleted += _on_main_ready
        except Exception:
            pass

    class _EmbeddedWebHost:
        """Native WinForms child WebView2 embedded inside an OmniHub workspace canvas."""

        def __init__(
            self,
            display_name: str,
            target_url: str,
            *,
            on_download_starting=None,
            on_web_resource_response=None,
            on_source_changed=None,
        ) -> None:
            self._display_name = display_name
            self._wv = None
            self._initialized = False
            self._desired_visible = False
            self._last_seq = 0
            self._last_ratios = (0.15, 0.08, 0.84, 0.87)
            self._target_url = target_url
            self._on_download_starting = on_download_starting
            self._on_web_resource_response = on_web_resource_response
            self._on_source_changed = on_source_changed
            self._lock = __import__("threading").RLock()

        def hide_immediately_on_ui(self) -> None:
            with self._lock:
                self._desired_visible = False
                if self._wv is not None:
                    try:
                        if not self._wv.IsDisposed:
                            self._wv.Visible = False
                    except Exception:
                        pass

        def _on_new_window(self, sender, args) -> None:
            try:
                args.Handled = True
                uri = str(args.Uri or "").strip()
                if uri.startswith(("http://", "https://")) and sender is not None:
                    sender.Navigate(uri)
            except Exception:
                pass

        def _on_nav_completed(self, sender, args) -> None:
            try:
                if not args.IsSuccess:
                    err_status = str(getattr(args, "WebErrorStatus", "Unknown"))
                    if _should_ignore_webview_error(err_status):
                        return
                    vm.append_console_line(f"[{self._display_name}] 页面加载异常: {err_status}")
            except Exception:
                pass

        def _on_core_ready(self, sender, args) -> None:
            try:
                if not args.IsSuccess:
                    vm.append_console_line(
                        f"[{self._display_name}] 浏览器内核初始化失败: {getattr(args, 'InitializationException', '')}"
                    )
                    with self._lock:
                        if self._wv is sender:
                            self._wv = None
                        self._initialized = False
                    try:
                        if not getattr(sender, "IsDisposed", True):
                            sender.Dispose()
                    except Exception:
                        pass
                    return
                core = sender.CoreWebView2
                if core is None:
                    return
                settings = core.Settings
                settings.IsScriptEnabled = True
                settings.AreDefaultScriptDialogsEnabled = True
                settings.IsZoomControlEnabled = True
                settings.IsStatusBarEnabled = False
                settings.AreDevToolsEnabled = False
                core.NewWindowRequested += self._on_new_window
                core.NavigationCompleted += self._on_nav_completed
                if self._on_download_starting is not None:
                    core.DownloadStarting += self._on_download_starting
                if self._on_web_resource_response is not None:
                    core.WebResourceResponseReceived += self._on_web_resource_response
                if self._on_source_changed is not None:
                    core.SourceChanged += self._on_source_changed
                core.Navigate(self._target_url)
                self._initialized = True
                if self._desired_visible and not getattr(sender, "IsDisposed", False):
                    sender.Visible = True
                    sender.BringToFront()
            except Exception as exc:
                vm.append_console_line(f"[{self._display_name}] 初始化异常: {exc}")

        def _ensure_created_on_ui(self, form) -> object | None:
            from Microsoft.Web.WebView2.WinForms import WebView2  # type: ignore

            if self._wv is not None and not getattr(self._wv, "IsDisposed", False):
                return self._wv

            siblings = [h._wv for h in embedded_hosts if h is not self and h._wv is not None]
            env = _resolve_shared_webview_env(form, siblings)
            if env is None:
                # Never race CoreWebView2 creation against the main window on the same UserDataFolder
                # (concurrent CreationProperties causes 0x8007139F ERROR_INVALID_STATE).
                if self not in pending_hosts:
                    pending_hosts.append(self)
                _ensure_main_core_hook(form)
                return None

            wv = WebView2()
            wv.Visible = False
            wv.CoreWebView2InitializationCompleted += self._on_core_ready
            form.Controls.Add(wv)
            wv.EnsureCoreWebView2Async(env)
            self._wv = wv
            return self._wv

        def _apply_geometry_on_ui(self, form, wv) -> None:
            from System.Drawing import Point, Size  # type: ignore

            x_ratio_eff, y_ratio_eff, w_ratio_eff, h_ratio_eff = self._last_ratios
            cw = max(1, int(form.ClientSize.Width))
            ch = max(1, int(form.ClientSize.Height))
            px = max(0, int(round(x_ratio_eff * cw)))
            py = max(0, int(round(y_ratio_eff * ch)))
            pw = max(1, int(round(w_ratio_eff * cw)))
            ph = max(1, int(round(h_ratio_eff * ch)))
            if pw < 40 or ph < 40:
                wv.Visible = False
            else:
                wv.Location = Point(px, py)
                wv.Size = Size(pw, ph)
                wv.Visible = True
                wv.BringToFront()

        def resume_after_main_ready(self, form) -> None:
            with self._lock:
                wv = self._ensure_created_on_ui(form)
                if wv is not None and self._desired_visible:
                    self._apply_geometry_on_ui(form, wv)

        def preload(self) -> None:
            if sys.platform != "win32":
                return
            w = win_ref.get("win")
            form = getattr(w, "native", None) if w is not None else None
            if form is None:
                return
            try:
                if form.IsDisposed:
                    return
                from System import Action  # type: ignore

                def _pre() -> None:
                    with self._lock:
                        self._ensure_created_on_ui(form)

                if form.InvokeRequired:
                    form.Invoke(Action(_pre))
                else:
                    _pre()
            except Exception:
                pass

        def sync(self, payload: dict) -> dict:
            if sys.platform != "win32":
                return {"ok": False, "supported": False}
            w = win_ref.get("win")
            form = getattr(w, "native", None) if w is not None else None
            if form is None:
                return {"ok": False, "supported": False}
            try:
                if form.IsDisposed:
                    return {"ok": False, "supported": False}
            except Exception:
                return {"ok": False, "supported": False}

            visible = False if getattr(vm, "app_locked", False) else bool(payload.get("visible", False))
            command = str(payload.get("command") or "").strip().lower()
            seq = int(payload.get("seq") or 0)
            has_bounds = "w_ratio" in payload and "h_ratio" in payload
            x_ratio = float(payload.get("x_ratio", 0.0) or 0.0)
            y_ratio = float(payload.get("y_ratio", 0.0) or 0.0)
            w_ratio = float(payload.get("w_ratio", 0.0) or 0.0)
            h_ratio = float(payload.get("h_ratio", 0.0) or 0.0)

            try:
                from System import Action  # type: ignore

                def _apply_on_ui() -> None:
                    with self._lock:
                        if seq > 0 and command not in ("reload", "home"):
                            if seq < self._last_seq:
                                return
                            self._last_seq = seq

                        if has_bounds and w_ratio > 0.05 and h_ratio > 0.05:
                            self._last_ratios = (x_ratio, y_ratio, w_ratio, h_ratio)

                        self._desired_visible = visible
                        if not visible:
                            if self._wv is not None:
                                try:
                                    if not self._wv.IsDisposed:
                                        self._wv.Visible = False
                                except Exception:
                                    pass
                            return

                        # Ensure no sibling native embed stays visible above or alongside us
                        for other in embedded_hosts:
                            if other is not self:
                                other.hide_immediately_on_ui()

                        wv = self._ensure_created_on_ui(form)
                        if wv is None:
                            return

                        self._apply_geometry_on_ui(form, wv)

                        if command == "reload":
                            if wv.CoreWebView2 is not None:
                                cur_src = str(getattr(wv, "Source", "") or "")
                                if cur_src.startswith("http"):
                                    wv.Reload()
                                else:
                                    wv.CoreWebView2.Navigate(self._target_url)
                        elif command == "home":
                            if wv.CoreWebView2 is not None:
                                wv.CoreWebView2.Navigate(self._target_url)

                if form.InvokeRequired:
                    form.Invoke(Action(_apply_on_ui))
                else:
                    _apply_on_ui()
                return {"ok": True, "supported": True}
            except Exception as exc:
                vm.append_console_line(f"[{self._display_name}] 同步视图失败: {exc}")
                return {"ok": False, "supported": True, "error": str(exc)}

        def dispose(self) -> None:
            w = win_ref.get("win")
            form = getattr(w, "native", None) if w is not None else None
            wv = self._wv
            if wv is None:
                return

            def _do_dispose() -> None:
                try:
                    if not getattr(wv, "IsDisposed", True):
                        wv.Visible = False
                        wv.Dispose()
                except Exception:
                    pass

            try:
                if form is not None and not getattr(form, "IsDisposed", True) and form.InvokeRequired:
                    from System import Action  # type: ignore

                    form.Invoke(Action(_do_dispose))
                else:
                    _do_dispose()
            except Exception:
                _do_dispose()
            self._wv = None

    def _safe_wv_header(headers_obj, name: str) -> str:
        if headers_obj is None:
            return ""
        try:
            if hasattr(headers_obj, "Contains") and not headers_obj.Contains(name):
                return ""
            return str(headers_obj.GetHeader(name) or "")
        except Exception:
            return ""

    def _flow_on_source_changed(sender, _args) -> None:
        try:
            cur_url = str(getattr(sender, "Source", "") or "")
            vm.flow_archive_manager.on_page_changed(cur_url)
        except Exception:
            pass

    def _flow_on_web_resource_response(sender, args) -> None:
        try:
            if not getattr(vm, "flow_auto_capture_video", True):
                return
            req = getattr(args, "Request", None)
            resp = getattr(args, "Response", None)
            if req is None or resp is None:
                return
            status_code = int(getattr(resp, "StatusCode", 0) or 0)
            if status_code not in (200, 206):
                return
            uri = str(getattr(req, "Uri", "") or "").strip()
            if not uri.lower().startswith("https://"):
                return
            headers = getattr(resp, "Headers", None)
            ct = _safe_wv_header(headers, "Content-Type")
            cl_raw = _safe_wv_header(headers, "Content-Length")
            cr = _safe_wv_header(headers, "Content-Range")
            cl = int(cl_raw) if cl_raw.strip().isdigit() else 0
            # Fast pre-filter before calling manager.
            ct_main = ct.split(";", 1)[0].strip().lower()
            uri_l = uri.lower()
            if not (ct_main.startswith("video/") or ".mp4" in uri_l or ".webm" in uri_l or ".mov" in uri_l):
                return
            req_headers = {}
            req_hdrs_obj = getattr(req, "Headers", None)
            for hname in ("Referer", "Origin"):
                hv = _safe_wv_header(req_hdrs_obj, hname)
                if hv:
                    req_headers[hname] = hv
            page_url = str(getattr(sender, "Source", "") or "")
            vm.flow_archive_manager.observe_video_response(
                url=uri,
                content_type=ct,
                content_length=cl,
                content_range=cr,
                page_url=page_url,
                request_headers=req_headers,
            )
        except Exception:
            pass

    def _flow_on_download_starting(_sender, args) -> None:
        try:
            if not getattr(vm, "flow_intercept_downloads", True):
                return
            from windows_app.flow_archive import (
                infer_extension,
                infer_media_type_from_url_or_mime,
                is_signed_direct_media_url,
                make_unique_path,
                sanitize_filename,
            )

            op = getattr(args, "DownloadOperation", None)
            if op is None:
                return
            uri = str(getattr(op, "Uri", "") or "").strip()
            raw_result_path = str(getattr(args, "ResultFilePath", "") or "")
            suggested = Path(raw_result_path).name if raw_result_path else ""
            mime_type = str(getattr(op, "MimeType", "") or "")
            media_type = infer_media_type_from_url_or_mime(url=suggested or uri, content_type=mime_type)
            project_id = vm.active_media_project_id or "proj_default"
            target_dir = vm.resolve_flow_archive_dir(project_id, create=True)

            if is_signed_direct_media_url(uri) and int(getattr(vm, "flow_download_threads", 4) or 4) > 1:
                args.Cancel = True
                args.Handled = True
                vm.flow_archive_manager.submit_download(
                    url=uri,
                    suggested_name=suggested,
                    media_type=media_type,
                    project_id=project_id,
                    force=True,
                )
                return

            default_ext = infer_extension(url=suggested or uri, content_type=mime_type, media_type=media_type)
            final_path = make_unique_path(target_dir, sanitize_filename(suggested, default_ext=default_ext))
            args.ResultFilePath = str(final_path)
            args.Handled = True

            handled_done = {"fired": False}

            def _on_dl_state(dl_sender, _dl_args) -> None:
                try:
                    if handled_done["fired"]:
                        return
                    state_str = str(getattr(dl_sender, "State", "") or "")
                    if state_str.endswith("Completed"):
                        handled_done["fired"] = True
                        vm.flow_archive_manager.register_external_download_completed(
                            final_path,
                            project_id=project_id,
                            media_type=media_type,
                            url=uri,
                        )
                    elif state_str.endswith("Interrupted"):
                        handled_done["fired"] = True
                except Exception:
                    pass

            op.StateChanged += _on_dl_state
        except Exception as exc:
            vm.append_console_line(f"[Google Flow] 下载拦截异常: {exc}")

    notebooklm_host = _EmbeddedWebHost("Google NotebookLM", "https://notebooklm.google.com")
    aistudio_host = _EmbeddedWebHost("Google AI Studio", "https://aistudio.google.com")
    flow_host = _EmbeddedWebHost(
        "Google Flow",
        "https://flow.google.com/",
        on_download_starting=_flow_on_download_starting,
        on_web_resource_response=_flow_on_web_resource_response,
        on_source_changed=_flow_on_source_changed,
    )
    embedded_hosts.extend([notebooklm_host, aistudio_host, flow_host])

    def _pick_directory() -> str | None:
        w = win_ref.get("win")
        if w is None:
            return None
        try:
            dlg_type = getattr(webview, "FileDialog", None)
            mode = dlg_type.FOLDER if dlg_type is not None else webview.FOLDER_DIALOG
            res = w.create_file_dialog(mode, directory=vm.claude_project_dir)  # type: ignore[attr-defined]
            if res and len(res) > 0:
                return str(res[0])
        except Exception:
            pass
        return None

    def _open_child_webview_window(
        win_key: str,
        title_text: str,
        target_url: str,
        default_url: str = "",
        width: int = 1360,
        height: int = 860,
        min_size: tuple[int, int] = (960, 640),
        js_api: object | None = None,
        reload_existing: bool = True,
    ) -> bool:
        resolved_url = target_url or default_url
        existing = win_ref.get(win_key)
        if existing is not None:
            try:
                existing.show()  # type: ignore[attr-defined]
                if reload_existing and resolved_url:
                    existing.load_url(resolved_url)  # type: ignore[attr-defined]
                return True
            except Exception:
                win_ref[win_key] = None
        try:
            sub_win = webview.create_window(
                title=title_text,
                url=resolved_url,
                width=width,
                height=height,
                min_size=min_size,
                js_api=js_api,
                text_select=True,
            )
            win_ref[win_key] = sub_win

            def _on_sub_closed() -> None:
                win_ref[win_key] = None

            sub_win.events.closed += _on_sub_closed
            return True
        except Exception:
            return False

    def _open_comfy_window(target_url: str) -> bool:
        return _open_child_webview_window(
            "comfy_win", "OmniHub — ComfyUI", target_url, width=1360, height=840, min_size=(960, 640)
        )

    def _open_notebooklm_window(target_url: str = "https://notebooklm.google.com") -> bool:
        return _open_child_webview_window(
            "notebooklm_win",
            "OmniHub — NotebookLM",
            target_url,
            default_url="https://notebooklm.google.com",
            width=1360,
            height=860,
            min_size=(1024, 680),
        )

    def _open_aistudio_window(target_url: str = "https://aistudio.google.com") -> bool:
        return _open_child_webview_window(
            "aistudio_win",
            "OmniHub — Google AI Studio",
            target_url,
            default_url="https://aistudio.google.com",
            width=1360,
            height=860,
            min_size=(1024, 680),
        )

    def _open_flow_window(target_url: str = "https://flow.google.com/") -> bool:
        return _open_child_webview_window(
            "flow_win",
            "OmniHub — Google Flow",
            target_url,
            default_url="https://flow.google.com/",
            width=1360,
            height=860,
            min_size=(1024, 680),
        )

    class _JsApi:
        def pick_directory(self) -> str | None:
            return _pick_directory()

    def _open_workspace_window(win_key: str, title_text: str, target_url: str) -> bool:
        return _open_child_webview_window(
            win_key,
            title_text,
            target_url,
            width=1280,
            height=820,
            min_size=(960, 620),
            js_api=_JsApi(),
            reload_existing=False,
        )

    server = WebStudioServer(
        vm=vm,
        directory_picker=_pick_directory,
        comfy_window_opener=_open_comfy_window,
        notebooklm_window_opener=_open_notebooklm_window,
        embedded_notebooklm_handler=notebooklm_host.sync,
        aistudio_window_opener=_open_aistudio_window,
        embedded_aistudio_handler=aistudio_host.sync,
        flow_window_opener=_open_flow_window,
        embedded_flow_handler=flow_host.sync,
        workspace_window_opener=_open_workspace_window,
    )
    url = server.start()

    window = webview.create_window(
        title=title,
        url=url,
        width=1440,
        height=880,
        min_size=(1100, 720),
        maximized=True,
        js_api=_JsApi(),
        text_select=True,
    )
    win_ref["win"] = window
    allow_close = {"value": False}
    tray_ref: dict[str, object] = {"icon": None, "open_item": None, "exit_item": None, "tip_shown": False}

    def _run_on_ui(fn) -> bool:
        w = win_ref.get("win")
        form = getattr(w, "native", None) if w is not None else None
        if form is None:
            return False
        try:
            if getattr(form, "IsDisposed", True):
                return False
            from System import Action  # type: ignore

            if form.InvokeRequired:
                form.Invoke(Action(fn))
            else:
                fn()
            return True
        except Exception:
            return False

    def _sync_tray_texts_on_ui() -> None:
        open_item = tray_ref.get("open_item")
        exit_item = tray_ref.get("exit_item")
        en = getattr(vm, "language", "zh") == "en"
        try:
            if open_item is not None:
                open_item.Text = "Open OmniHub" if en else "显示主界面"  # type: ignore[attr-defined]
            if exit_item is not None:
                exit_item.Text = "Exit OmniHub" if en else "退出 OmniHub"  # type: ignore[attr-defined]
        except Exception:
            pass

    def _restore_main_window() -> None:
        def _do_restore() -> None:
            w = win_ref.get("win")
            form = getattr(w, "native", None) if w is not None else None
            if form is None or getattr(form, "IsDisposed", True):
                return
            try:
                from System.Windows.Forms import FormWindowState  # type: ignore

                form.ShowInTaskbar = True
                if not form.Visible:
                    form.Show()
                if form.WindowState == FormWindowState.Minimized:
                    form.WindowState = FormWindowState.Normal
                form.Activate()
                form.BringToFront()
                vm.state_changed.emit()
            except Exception:
                pass

        if not _run_on_ui(_do_restore):
            try:
                window.show()
            except Exception:
                pass

    def _ensure_tray_on_ui() -> None:
        if sys.platform != "win32" or tray_ref.get("icon") is not None:
            return
        w = win_ref.get("win")
        form = getattr(w, "native", None) if w is not None else None
        if form is None or getattr(form, "IsDisposed", True):
            return
        try:
            from System.Drawing import Icon, SystemIcons  # type: ignore
            from System.Windows.Forms import (  # type: ignore
                ContextMenuStrip,
                MouseButtons,
                NotifyIcon,
                ToolStripMenuItem,
            )
            from windows_app.models import resolve_resource_path

            tray = NotifyIcon()
            ico_path = resolve_resource_path("AppIcon.ico")
            if ico_path.exists():
                tray.Icon = Icon(str(ico_path))
            elif getattr(form, "Icon", None) is not None:
                tray.Icon = form.Icon
            else:
                tray.Icon = SystemIcons.Application
            tray.Text = "OmniHub"

            menu = ContextMenuStrip()
            open_item = ToolStripMenuItem()
            exit_item = ToolStripMenuItem()
            tray_ref["open_item"] = open_item
            tray_ref["exit_item"] = exit_item
            _sync_tray_texts_on_ui()

            def _on_open_click(_sender, _args) -> None:
                _restore_main_window()

            def _on_exit_click(_sender, _args) -> None:
                _restore_main_window()
                vm.request_app_close()

            open_item.Click += _on_open_click
            exit_item.Click += _on_exit_click
            menu.Items.Add(open_item)
            menu.Items.Add(exit_item)
            tray.ContextMenuStrip = menu

            def _on_tray_mouse_click(_sender, args) -> None:
                try:
                    if args.Button == MouseButtons.Left:
                        _restore_main_window()
                except Exception:
                    pass

            def _on_tray_double_click(_sender, _args) -> None:
                _restore_main_window()

            tray.MouseClick += _on_tray_mouse_click
            tray.DoubleClick += _on_tray_double_click
            tray.Visible = True
            tray_ref["icon"] = tray
        except Exception:
            pass

    def _dispose_tray_icon() -> None:
        def _do_dispose() -> None:
            tray = tray_ref.get("icon")
            tray_ref["icon"] = None
            tray_ref["open_item"] = None
            tray_ref["exit_item"] = None
            if tray is not None:
                try:
                    tray.Visible = False  # type: ignore[attr-defined]
                    tray.Dispose()  # type: ignore[attr-defined]
                except Exception:
                    pass

        if not _run_on_ui(_do_dispose):
            _do_dispose()

    def _cleanup_children() -> None:
        _dispose_tray_icon()
        for host in embedded_hosts:
            host.dispose()
        child_keys = [
            k
            for k in list(win_ref.keys())
            if k in ("comfy_win", "notebooklm_win", "aistudio_win", "flow_win") or k.startswith("ws_")
        ]
        for key in child_keys:
            sub_w = win_ref.get(key)
            if sub_w is not None:
                try:
                    sub_w.destroy()  # type: ignore[attr-defined]
                except Exception:
                    pass
                win_ref[key] = None

    def _close_main_window() -> None:
        allow_close["value"] = True
        _cleanup_children()
        try:
            window.destroy()
        except Exception:
            pass

    def _minimize_main_window() -> None:
        def _do_hide_to_tray() -> None:
            w = win_ref.get("win")
            form = getattr(w, "native", None) if w is not None else None
            if form is None or getattr(form, "IsDisposed", True):
                return
            for host in embedded_hosts:
                host.hide_immediately_on_ui()
            _ensure_tray_on_ui()
            tray = tray_ref.get("icon")
            if tray is not None:
                try:
                    tray.Visible = True  # type: ignore[attr-defined]
                except Exception:
                    pass
            form.ShowInTaskbar = False
            form.Hide()
            if tray is not None and not tray_ref.get("tip_shown"):
                tray_ref["tip_shown"] = True
                try:
                    en = getattr(vm, "language", "zh") == "en"
                    msg = (
                        "OmniHub is minimized to the system tray. Click the tray icon to restore."
                        if en
                        else "OmniHub 已最小化到系统托盘，点击右下角图标可随时恢复。"
                    )
                    tray.ShowBalloonTip(2200, "OmniHub", msg)  # type: ignore[attr-defined]
                except Exception:
                    pass

        if not _run_on_ui(_do_hide_to_tray):
            try:
                window.hide()
            except Exception:
                try:
                    window.minimize()
                except Exception:
                    pass

    def _resolve_main_hwnd() -> int:
        if main_hwnd_ref["hwnd"]:
            return main_hwnd_ref["hwnd"]
        hwnd = _find_window_hwnd_by_title(title)
        if hwnd:
            main_hwnd_ref["hwnd"] = hwnd
        return hwnd

    vm.set_window_control_callbacks(
        closer=_close_main_window,
        minimizer=_minimize_main_window,
        hwnd_provider=_resolve_main_hwnd,
    )

    def _hide_all_embeds() -> None:
        w = win_ref.get("win")
        form = getattr(w, "native", None) if w is not None else None
        if form is None:
            return
        try:
            if form.IsDisposed:
                return
            from System import Action  # type: ignore

            def _do_hide() -> None:
                for host in embedded_hosts:
                    host.hide_immediately_on_ui()

            if form.InvokeRequired:
                form.Invoke(Action(_do_hide))
            else:
                _do_hide()
        except Exception:
            pass

    def _wipe_webview_sessions() -> None:
        w = win_ref.get("win")
        form = getattr(w, "native", None) if w is not None else None
        child_keys = [
            k
            for k in list(win_ref.keys())
            if k in ("comfy_win", "notebooklm_win", "aistudio_win", "flow_win") or k.startswith("ws_")
        ]
        for key in child_keys:
            sub_w = win_ref.get(key)
            if sub_w is not None:
                try:
                    sub_w.destroy()  # type: ignore[attr-defined]
                except Exception:
                    pass
                win_ref[key] = None
        if form is None:
            return
        try:
            if form.IsDisposed:
                return
            from System import Action  # type: ignore

            def _do_wipe() -> None:
                try:
                    browser = getattr(form, "browser", None)
                    main_wv = getattr(browser, "webview", None) if browser is not None else None
                    main_core = getattr(main_wv, "CoreWebView2", None) if main_wv is not None else None
                    if main_core is not None and getattr(main_core, "CookieManager", None) is not None:
                        main_core.CookieManager.DeleteAllCookies()
                except Exception:
                    pass
                for host in embedded_hosts:
                    try:
                        if host._wv is not None and not getattr(host._wv, "IsDisposed", True):
                            core = getattr(host._wv, "CoreWebView2", None)
                            if core is not None:
                                if getattr(core, "CookieManager", None) is not None:
                                    core.CookieManager.DeleteAllCookies()
                                core.Navigate(host._target_url)
                    except Exception:
                        pass

            if form.InvokeRequired:
                form.Invoke(Action(_do_wipe))
            else:
                _do_wipe()
        except Exception:
            pass

    vm.set_security_callbacks(hide_embeds=_hide_all_embeds, wipe_webviews=_wipe_webview_sessions)

    def _sync_titlebar() -> None:
        hwnd = _find_window_hwnd_by_title(title)
        if hwnd:
            _sync_windows_titlebar_dark_mode(hwnd, vm.dark_mode)

    vm.theme_changed.connect(_sync_titlebar)
    vm.language_changed.connect(lambda: _run_on_ui(_sync_tray_texts_on_ui))

    def _on_started() -> None:
        try:
            form = getattr(window, "native", None)
            handle = getattr(form, "Handle", None) if form is not None else None
            if handle is not None:
                main_hwnd_ref["hwnd"] = int(handle.ToInt64())
        except Exception:
            pass
        _sync_titlebar()
        _run_on_ui(_ensure_tray_on_ui)
        vm.start()
        if not getattr(vm, "app_locked", False):
            if getattr(vm, "research_notebook_engine", "google_notebooklm") == "google_notebooklm":
                notebooklm_host.preload()
            if getattr(vm, "agent_workbench_mode", "claude_code") == "google_aistudio":
                aistudio_host.preload()

    def _on_closing() -> bool:
        if allow_close["value"]:
            return True
        vm.request_app_close()
        return False

    def _on_closed() -> None:
        _cleanup_children()
        vm.shutdown()
        server.stop()

    window.events.closing += _on_closing
    window.events.closed += _on_closed
    try:
        try:
            webview.start(
                _on_started,
                gui="edgechromium" if sys.platform == "win32" else None,
                debug=False,
                private_mode=False,
                storage_path=str(storage_dir),
            )
        except TypeError:
            webview.start(
                _on_started,
                gui="edgechromium" if sys.platform == "win32" else None,
                debug=False,
            )
    finally:
        _dispose_tray_icon()
        vm.shutdown()
        server.stop()
    return 0


def main() -> int:
    _apply_windows_app_id()
    if "--qt" in sys.argv:
        return _run_qt_fallback()
    try:
        import webview  # noqa: F401
    except ImportError:
        return _run_qt_fallback()
    return _run_webview_studio()


if __name__ == "__main__":
    raise SystemExit(main())
