"""Unit and integration tests for Google Flow auto-capture, multi-threaded download, and project archive dirs."""

from __future__ import annotations

import json
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, List

import pytest

from windows_app.flow_archive import (
    FlowArchiveManager,
    is_signed_direct_media_url,
    normalize_media_url_key,
    parse_content_range_total,
    sanitize_filename,
    validate_downloaded_media,
)


def _make_fake_mp4(size: int) -> bytes:
    """Create a synthetic byte payload with a valid MP4 ftyp header."""
    header = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2mp41"
    pattern = bytes((i % 251 for i in range(4096)))
    body_len = max(0, size - len(header))
    repeats, rem = divmod(body_len, len(pattern))
    return header + (pattern * repeats) + pattern[:rem]


class _RangeMediaServer:
    def __init__(self, payload: bytes, *, support_range: bool = True, content_type: str = "video/mp4") -> None:
        self.payload = payload
        self.support_range = support_range
        self.content_type = content_type
        self.range_requests = 0
        self.lock = threading.Lock()
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args) -> None:  # noqa: A002
                return

            def do_HEAD(self) -> None:
                self.send_response(200)
                self.send_header("Content-Type", parent.content_type)
                self.send_header("Content-Length", str(len(parent.payload)))
                if parent.support_range:
                    self.send_header("Accept-Ranges", "bytes")
                self.end_headers()

            def do_GET(self) -> None:
                rng = self.headers.get("Range")
                if parent.support_range and rng and rng.startswith("bytes="):
                    with parent.lock:
                        parent.range_requests += 1
                    spec = rng[6:].split(",", 1)[0].strip()
                    s_str, e_str = spec.split("-", 1)
                    start = int(s_str) if s_str else 0
                    end = int(e_str) if e_str else len(parent.payload) - 1
                    end = min(end, len(parent.payload) - 1)
                    chunk = parent.payload[start : end + 1]
                    self.send_response(206)
                    self.send_header("Content-Type", parent.content_type)
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Range", f"bytes {start}-{end}/{len(parent.payload)}")
                    self.send_header("Content-Length", str(len(chunk)))
                    self.end_headers()
                    self.wfile.write(chunk)
                    return

                self.send_response(200)
                self.send_header("Content-Type", parent.content_type)
                self.send_header("Content-Length", str(len(parent.payload)))
                self.end_headers()
                self.wfile.write(parent.payload)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self) -> "_RangeMediaServer":
        self.thread.start()
        return self

    def __exit__(self, *args) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    def url(self, name: str = "scene.mp4") -> str:
        return f"http://127.0.0.1:{self.port}/{name}"


def _wait_until(predicate, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def test_normalize_url_strips_volatile_signature_params() -> None:
    u1 = (
        "https://storage.googleapis.com/flow-bucket/clips/abc.mp4"
        "?X-Goog-Signature=sig111&X-Goog-Expires=3600&authuser=0&version=2"
    )
    u2 = (
        "https://storage.googleapis.com/flow-bucket/clips/abc.mp4"
        "?version=2&X-Goog-Expires=7200&X-Goog-Signature=sig222&Expires=99999"
    )
    u3 = "https://storage.googleapis.com/flow-bucket/clips/def.mp4?version=2"

    assert normalize_media_url_key(u1) == normalize_media_url_key(u2)
    assert normalize_media_url_key(u1) != normalize_media_url_key(u3)
    assert is_signed_direct_media_url(u1) is True
    assert is_signed_direct_media_url("https://example.com/clips/abc.mp4?X-Goog-Signature=sig") is False
    assert parse_content_range_total("bytes 0-1048575/5242880") == 5242880
    assert sanitize_filename("../../evil:clip?.mp4") == "evil_clip_.mp4"


def test_baseline_window_skips_history_videos_and_captures_new(tmp_path: Path) -> None:
    submitted: List[str] = []
    mgr = FlowArchiveManager(
        resolve_target_dir=lambda _pid: tmp_path,
        get_active_project_id=lambda: "proj_default",
        get_config=lambda: {"auto_capture_video": True, "intercept_downloads": True, "download_threads": 4},
        on_archived=lambda *_args: None,
        baseline_window_sec=0.25,
    )
    try:
        orig_submit = mgr.submit_download

        def _spy_submit(**kwargs):
            submitted.append(kwargs["url"])
            return {"ok": True, "accepted": True, "task_id": "t1", "key": "k1"}

        mgr.submit_download = _spy_submit  # type: ignore[method-assign]
        mgr.on_page_changed("https://flow.google.com/project/123")

        r_hist = mgr.observe_video_response(
            url="https://storage.googleapis.com/b/old.mp4",
            content_type="video/mp4",
            content_length=2 * 1024 * 1024,
            page_url="https://flow.google.com/project/123",
        )
        assert r_hist["accepted"] is False
        assert r_hist["reason"] == "baseline"
        assert submitted == []

        time.sleep(0.32)

        # Known baseline video stays skipped even after baseline window expires.
        r_hist_again = mgr.observe_video_response(
            url="https://storage.googleapis.com/b/old.mp4",
            content_type="video/mp4",
            content_length=2 * 1024 * 1024,
            page_url="https://flow.google.com/project/123",
        )
        assert r_hist_again["accepted"] is False
        assert r_hist_again["reason"] == "baseline_known"

        # Newly generated video after baseline window triggers auto download.
        r_new = mgr.observe_video_response(
            url="https://storage.googleapis.com/b/new.mp4",
            content_type="video/mp4",
            content_length=2 * 1024 * 1024,
            page_url="https://flow.google.com/project/123",
        )
        assert r_new["accepted"] is True
        assert submitted == ["https://storage.googleapis.com/b/new.mp4"]

        mgr.submit_download = orig_submit  # type: ignore[method-assign]
    finally:
        mgr.shutdown()


def test_multithread_range_download_and_mp4_validation(tmp_path: Path) -> None:
    payload = _make_fake_mp4(2 * 1024 * 1024 + 137)
    archived: List[tuple] = []
    mgr = FlowArchiveManager(
        resolve_target_dir=lambda _pid: tmp_path,
        get_active_project_id=lambda: "proj_demo",
        get_config=lambda: {"auto_capture_video": True, "intercept_downloads": True, "download_threads": 4},
        on_archived=lambda fp, pid, mtype, key: archived.append((fp, pid, mtype, key)),
    )
    try:
        with _RangeMediaServer(payload, support_range=True) as srv:
            res = mgr.submit_download(url=srv.url("shot01.mp4"), suggested_name="shot01.mp4", media_type="video")
            assert res["accepted"] is True
            assert _wait_until(lambda: len(archived) == 1, timeout=15.0)
            assert srv.range_requests >= 4

        out_path, pid, mtype, _key = archived[0]
        assert pid == "proj_demo"
        assert mtype == "video"
        assert out_path.read_bytes() == payload
        ok, err = validate_downloaded_media(out_path, "video")
        assert ok is True, err
    finally:
        mgr.shutdown()


def test_fallback_to_single_stream_when_range_unsupported(tmp_path: Path) -> None:
    payload = _make_fake_mp4(1500 * 1024)
    archived: List[Path] = []
    mgr = FlowArchiveManager(
        resolve_target_dir=lambda _pid: tmp_path,
        get_active_project_id=lambda: "proj_default",
        get_config=lambda: {"auto_capture_video": True, "intercept_downloads": True, "download_threads": 4},
        on_archived=lambda fp, *_args: archived.append(fp),
    )
    try:
        with _RangeMediaServer(payload, support_range=False) as srv:
            mgr.submit_download(url=srv.url("single.mp4"), suggested_name="single.mp4", media_type="video")
            assert _wait_until(lambda: len(archived) == 1, timeout=15.0)
        assert archived[0].read_bytes() == payload
    finally:
        mgr.shutdown()


def test_rejects_corrupt_html_disguised_as_mp4(tmp_path: Path) -> None:
    html_bytes = b"<!DOCTYPE html><html><body>403 Forbidden</body></html>" * 100
    archived: List[Path] = []
    mgr = FlowArchiveManager(
        resolve_target_dir=lambda _pid: tmp_path,
        get_active_project_id=lambda: "proj_default",
        get_config=lambda: {"auto_capture_video": True, "intercept_downloads": True, "download_threads": 4},
        on_archived=lambda fp, *_args: archived.append(fp),
    )
    try:
        with _RangeMediaServer(html_bytes, support_range=False, content_type="text/html") as srv:
            mgr.submit_download(url=srv.url("bad.mp4"), suggested_name="bad.mp4", media_type="video")
            assert _wait_until(lambda: mgr.snapshot()["active_count"] == 0, timeout=10.0)
        assert archived == []
        assert list(tmp_path.glob("*.mp4")) == []
        det = mgr.snapshot()["recent_detected"]
        assert det and det[0]["status"] == "failed"
    finally:
        mgr.shutdown()


def test_project_archive_dir_precedence_and_security_whitelist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from windows_app import models
    from windows_app.viewmodel import OmniHubViewModel

    cfg_dir = tmp_path / "cfg"
    default_media = tmp_path / "default_media"
    global_flow = tmp_path / "global_flow"
    proj_clips = tmp_path / "antigravity_proj" / "clips"
    unregistered = tmp_path / "secret_dir"
    for d in (cfg_dir, default_media, global_flow, proj_clips, unregistered):
        d.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(models, "get_app_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("windows_app.viewmodel.get_app_config_dir", lambda: cfg_dir)
    monkeypatch.setattr(models, "get_default_local_save_dir", lambda create=False: default_media)
    monkeypatch.setattr("windows_app.viewmodel.get_default_local_save_dir", lambda create=False: default_media)
    models.set_custom_local_save_dir(str(default_media))

    vm = OmniHubViewModel()
    try:
        ok, msg = vm.set_flow_settings(archive_dir=str(global_flow), download_threads=6)
        assert ok is True, msg
        assert vm.resolve_flow_archive_dir("proj_default", create=False) == global_flow.resolve()

        ok_c, _msg_c, proj = vm.create_media_project("EP01")
        assert ok_c and proj is not None
        pid = proj["id"]

        ok_p, msg_p = vm.set_media_project_archive_dir(pid, str(proj_clips))
        assert ok_p is True, msg_p
        assert vm.resolve_flow_archive_dir(pid, create=False) == proj_clips.resolve()
        assert vm.resolve_flow_archive_dir("proj_default", create=False) == global_flow.resolve()

        # Drop a clip directly into Antigravity project clips folder and verify auto-scan & attribution.
        clip_file = proj_clips / "ag_clip_01.mp4"
        clip_file.write_bytes(_make_fake_mp4(4096))
        secret_file = unregistered / "private.mp4"
        secret_file.write_bytes(_make_fake_mp4(4096))

        vm.refresh_local_media_gallery(auto_select_first=False)
        found = [it for it in vm.local_media_items if it.filename == "ag_clip_01.mp4"]
        assert len(found) == 1
        assert found[0].project_id == pid

        assert vm._is_allowed_local_media_file(clip_file) is True
        assert vm._is_allowed_local_media_file(secret_file) is False
    finally:
        vm.shutdown()


def test_web_server_flow_settings_and_lock_hides_embed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from windows_app import models
    from windows_app.viewmodel import OmniHubViewModel
    from windows_app.web_server import WebStudioServer

    cfg_dir = tmp_path / "cfg"
    media_dir = tmp_path / "media"
    flow_dir = tmp_path / "flow_dir"
    for d in (cfg_dir, media_dir, flow_dir):
        d.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(models, "get_app_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("windows_app.viewmodel.get_app_config_dir", lambda: cfg_dir)
    monkeypatch.setattr(models, "get_default_local_save_dir", lambda create=False: media_dir)
    monkeypatch.setattr("windows_app.viewmodel.get_default_local_save_dir", lambda create=False: media_dir)
    models.set_custom_local_save_dir(str(media_dir))

    received_sync: List[Dict] = []
    vm = OmniHubViewModel()
    vm.embedded_flow_supported = True
    server = WebStudioServer(
        vm=vm,
        embedded_flow_handler=lambda payload: (received_sync.append(dict(payload)) or {"ok": True}),
    )
    base_url = server.start()
    try:
        # Update flow settings via HTTP action.
        req = urllib.request.Request(
            f"{base_url}/api/action",
            data=json.dumps(
                {
                    "action": "set_flow_settings",
                    "payload": {
                        "auto_capture_video": False,
                        "intercept_downloads": True,
                        "download_threads": 6,
                        "archive_dir": str(flow_dir),
                    },
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        assert data["ok"] is True
        assert vm.flow_auto_capture_video is False
        assert vm.flow_download_threads == 6
        assert Path(data["effective_flow_archive_dir"]).resolve() == flow_dir.resolve()

        # Verify locked state forces embedded_flow_sync visible=False.
        vm.app_locked = True
        sync_req = urllib.request.Request(
            f"{base_url}/api/action",
            data=json.dumps({"action": "embedded_flow_sync", "payload": {"visible": True, "seq": 100}}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(sync_req, timeout=5) as resp:
            sync_data = json.loads(resp.read().decode("utf-8"))
        assert sync_data["ok"] is True
        assert received_sync[-1]["visible"] is False
    finally:
        server.stop()
        vm.shutdown()


def test_cancel_download_and_phase_snapshot(tmp_path: Path) -> None:
    started = threading.Event()
    release = threading.Event()

    class SlowHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

        def do_HEAD(self) -> None:
            started.set()
            release.wait(timeout=5.0)
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(2 * 1024 * 1024))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()

        def do_GET(self) -> None:
            self.send_response(404)
            self.end_headers()

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), SlowHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()

    mgr = FlowArchiveManager(
        resolve_target_dir=lambda _pid: tmp_path,
        get_active_project_id=lambda: "proj_default",
        get_config=lambda: {"auto_capture_video": True, "intercept_downloads": True, "download_threads": 4},
        on_archived=lambda *_args: None,
    )
    try:
        res = mgr.submit_download(
            url=f"http://127.0.0.1:{port}/slow.mp4",
            suggested_name="slow.mp4",
            media_type="video",
        )
        assert res["accepted"] is True
        assert started.wait(timeout=5.0)
        snap = mgr.snapshot()
        assert snap["active_count"] == 1
        assert snap["active_downloads"][0]["phase"] == "probing"

        cancel_res = mgr.cancel_download(res["task_id"])
        assert cancel_res["ok"] is True
        assert mgr.snapshot()["active_count"] == 0
    finally:
        release.set()
        mgr.shutdown()
        httpd.shutdown()
        httpd.server_close()
