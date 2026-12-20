import codecs
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from windows_app.comfy_proxy import LocalComfyProxyServer
from windows_app.models import get_local_save_dir
from windows_app.scheduler import GmailConfig, PollingConfig, is_retryable_wake_error, send_gmail_message
from windows_app.viewmodel import OmniHubViewModel
from windows_app.web_server import WebStudioServer


class WebStudioServerTest(unittest.TestCase):
    def setUp(self) -> None:
        self._isolated_cfg_tmp = tempfile.TemporaryDirectory()
        self._isolated_cfg_dir = Path(self._isolated_cfg_tmp.name) / "config"
        self._isolated_cfg_dir.mkdir(parents=True, exist_ok=True)
        self._patch_cfg_dir = patch("windows_app.viewmodel.get_app_config_dir", return_value=self._isolated_cfg_dir)
        self._patch_cfg_dir.start()

        self.vm = OmniHubViewModel()
        self.orig_theme = self.vm.theme_id
        self.orig_lang = self.vm.language
        self.orig_page = self.vm.active_nav_page
        self.orig_model = self.vm.selected_model_id
        self.orig_poll = {
            "gpu_pool": list(self.vm.polling_config.gpu_pool),
            "interval_sec": self.vm.polling_config.interval_sec,
            "max_attempts_per_wave": self.vm.polling_config.max_attempts_per_wave,
            "max_wave_minutes": self.vm.polling_config.max_wave_minutes,
            "cooldown_minutes": self.vm.polling_config.cooldown_minutes,
            "max_waves": self.vm.polling_config.max_waves,
        }
        self.orig_vp = self.vm.vram_policy
        self.orig_local_media_dir = str(self.vm._settings.get("localMediaDir", "") or "")
        self.orig_media_meta = dict(self.vm.media_meta_map)
        self.orig_media_cols = list(self.vm.media_collections)
        self.orig_mask_url = self.vm.mask_server_url
        self.server = WebStudioServer(self.vm, host="127.0.0.1", port=0)
        self.base = self.server.start()

    def tearDown(self) -> None:
        self.vm.set_theme_id(self.orig_theme)
        self.vm.set_language(self.orig_lang)
        self.vm.set_active_nav_page(self.orig_page)
        self.vm.select_model(self.orig_model)
        self.vm.update_polling_config(self.orig_poll)
        self.vm.set_vram_policy(self.orig_vp)
        self.vm.set_local_media_dir(self.orig_local_media_dir)
        self.vm.media_meta_map = self.orig_media_meta
        self.vm.media_collections = self.orig_media_cols
        self.vm._save_setting("mediaLibraryMeta", self.orig_media_meta)
        self.vm._save_setting("mediaLibraryCollections", self.orig_media_cols)
        self.vm.set_mask_server_url(self.orig_mask_url)
        self.vm.shutdown()
        self.server.stop()
        self._patch_cfg_dir.stop()
        self._isolated_cfg_tmp.cleanup()

    def test_serves_built_spa_index_html(self) -> None:
        r = requests.get(f"{self.base}/", timeout=5)
        self.assertEqual(r.status_code, 200)
        self.assertIn("OmniHub", r.text)
        self.assertIn('data-theme="sky-light"', r.text)

    def test_initial_state_includes_sky_light_and_t4_coding_model(self) -> None:
        r = requests.get(f"{self.base}/api/state", timeout=5)
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertIn(data["theme_id"], ("sky-light", "midnight-dark", "vercel-mono", "warm-paper"))
        coding_ids = [m["id"] for m in data["all_models"] if m["category_tag"] == "coding"]
        self.assertEqual(
            coding_ids,
            ["qwen3_14b_gguf", "devstral_small_2_24b_gguf", "qwen3_coder_30b_gguf", "qwen3_coder_next_gguf"],
        )

    def test_state_exposes_active_sessions_and_official_burn_rate(self) -> None:
        self.vm._apply_official_account_payload(
            {
                "paid_balance": 120.5,
                "burn_rate_hourly": 16.5,
                "active_assignments": 2,
                "sessions": [
                    {
                        "name": "g4-node",
                        "endpoint": "m-s-abc12345",
                        "accelerator": "G4",
                        "variant": "GPU",
                        "shape": "HIGHMEM",
                    },
                    {
                        "name": "a100-node",
                        "endpoint": "m-s-xyz98765",
                        "accelerator": "A100",
                        "variant": "GPU",
                        "shape": "HIGHMEM",
                    },
                ],
            },
            persist_budget=False,
        )
        data = requests.get(f"{self.base}/api/state", timeout=5).json()
        self.assertEqual(data["active_vm_count"], 2)
        self.assertAlmostEqual(data["official_burn_rate"], 16.5)
        self.assertAlmostEqual(data["display_burn_rate"], 16.5)
        self.assertEqual(len(data["active_sessions"]), 2)
        self.assertEqual(data["active_sessions"][0]["accelerator"], "G4")
        self.assertEqual(data["active_sessions"][1]["accelerator"], "A100")

    def test_theme_and_language_and_nav_actions(self) -> None:
        r = requests.post(
            f"{self.base}/api/action",
            json={"action": "set_theme", "payload": {"theme_id": "vercel-mono"}},
            timeout=5,
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.vm.theme_id, "vercel-mono")
        self.assertFalse(self.vm.dark_mode)

        r2 = requests.post(
            f"{self.base}/api/action",
            json={"action": "set_theme", "payload": {"theme_id": "midnight-dark"}},
            timeout=5,
        )
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(self.vm.dark_mode)

        requests.post(
            f"{self.base}/api/action",
            json={"action": "set_nav_page", "payload": {"page": "media_studio"}},
            timeout=5,
        )
        self.assertEqual(self.vm.active_nav_page, "media_studio")

    def test_media_endpoint_blocks_path_traversal(self) -> None:
        secret_like = Path(__file__).resolve()
        r = requests.get(f"{self.base}/api/media", params={"path": str(secret_like)}, timeout=5)
        self.assertEqual(r.status_code, 404)

    def test_media_endpoint_serves_range_inside_save_dir(self) -> None:
        save_dir = get_local_save_dir()
        save_dir.mkdir(parents=True, exist_ok=True)
        probe = save_dir / "_unit_probe_range.txt"
        probe.write_bytes(b"0123456789abcdef")
        try:
            r = requests.get(
                f"{self.base}/api/media",
                params={"path": str(probe)},
                headers={"Range": "bytes=4-9"},
                timeout=5,
            )
            self.assertEqual(r.status_code, 206)
            self.assertEqual(r.content, b"456789")
        finally:
            probe.unlink(missing_ok=True)

    def test_polling_risk_warnings_and_retryable_classifier(self) -> None:
        from unittest import mock
        from windows_app.scheduler import WavePollingController

        safe = PollingConfig()
        self.assertEqual(safe.interval_sec, 30)
        self.assertEqual(safe.max_attempts_per_wave, 80)
        self.assertEqual(safe.risk_warnings(), [])
        safe_80 = PollingConfig(max_attempts_per_wave=80)
        self.assertEqual(safe_80.risk_warnings(), [])
        risky = PollingConfig(interval_sec=15, max_attempts_per_wave=120, cooldown_minutes=5)
        self.assertEqual(len(risky.risk_warnings()), 3)

        self.assertTrue(is_retryable_wake_error("Google Colab 算力池库存不足 HTTP 503"))
        self.assertFalse(is_retryable_wake_error("HTTP 400 订阅等级不足"))
        self.assertFalse(is_retryable_wake_error("HTTP 412 并发实例数已达上限"))

        fake_vm = mock.MagicMock()
        fake_vm.is_connected = False
        fake_vm.polling_config = PollingConfig(gpu_pool=["G4", "H100"], max_attempts_per_wave=4, max_waves=1)
        ctrl = WavePollingController(fake_vm)
        calls = []

        def _fake_wake(gpu, app_py, max_attempts=1, shape_offset=0):
            calls.append((gpu, max_attempts, shape_offset))
            return False, "", "", "HTTP 503"

        with mock.patch("windows_app.scheduler.resolve_resource_path", return_value=Path(__file__)), \
             mock.patch.object(ctrl, "_attempt_single_wake", side_effect=_fake_wake), \
             mock.patch.object(ctrl._stop_ev, "wait", side_effect=lambda _s=0: False):
            orig_time = time.time
            tick = [orig_time()]

            def _fast_time() -> float:
                tick[0] += 30.0
                return tick[0]

            with mock.patch("windows_app.scheduler.time.time", side_effect=_fast_time):
                ctrl.gpu_pool = ["G4", "H100"]
                ctrl.active = True
                ctrl._run_loop()

        self.assertEqual(
            calls,
            [
                ("G4", 1, 0),
                ("H100", 1, 0),
                ("G4", 1, 1),
                ("H100", 1, 1),
            ],
        )
        fake_vm._dispatch_ui.assert_any_call(fake_vm.refresh_official_colab_account_usage)

    def test_task_center_crud_and_vram_policy_and_gmail_validation(self) -> None:
        r = requests.post(
            f"{self.base}/api/action",
            json={
                "action": "add_task",
                "payload": {
                    "name": "Test Task",
                    "task_type": "coding_ready",
                    "target_gpus": ["A100", "L4"],
                    "auto_poll_if_offline": False,
                    "vram_policy": "coexist",
                    "model_id": "qwen3_coder_30b_gguf",
                },
            },
            timeout=5,
        )
        self.assertEqual(r.status_code, 200)
        tid = r.json()["task_id"]
        st = requests.get(f"{self.base}/api/state", timeout=5).json()
        self.assertTrue(any(t["id"] == tid and t["target_gpus"] == ["A100", "L4"] for t in st["tasks"]))

        requests.post(f"{self.base}/api/action", json={"action": "cancel_task", "payload": {"task_id": tid}}, timeout=5)
        requests.post(f"{self.base}/api/action", json={"action": "delete_task", "payload": {"task_id": tid}}, timeout=5)
        st2 = requests.get(f"{self.base}/api/state", timeout=5).json()
        self.assertFalse(any(t["id"] == tid for t in st2["tasks"]))

        ok, _ = send_gmail_message(GmailConfig(), "", "sub", "body")
        self.assertFalse(ok)
        ok2, msg2 = send_gmail_message(GmailConfig(app_password=""), "user@gmail.com", "sub", "body")
        self.assertFalse(ok2)
        self.assertTrue(("App Password" in msg2) or ("应用专用密码" in msg2), msg2)

        r_dn = requests.post(
            f"{self.base}/api/action",
            json={"action": "set_desktop_notify", "payload": {"enabled": False}},
            timeout=5,
        )
        self.assertEqual(r_dn.status_code, 200)
        self.assertFalse(self.vm.desktop_notify_enabled)
        requests.post(
            f"{self.base}/api/action",
            json={"action": "set_desktop_notify", "payload": {"enabled": True}},
            timeout=5,
        )

    def test_per_model_context_bounds_and_clamping(self) -> None:
        st = requests.get(f"{self.base}/api/state", timeout=5).json()
        q14 = next(m for m in st["all_models"] if m["id"] == "qwen3_14b_gguf")
        self.assertEqual(q14["min_ctx_k"], 4)
        self.assertEqual(q14["default_ctx_k"], 32)
        self.assertEqual(q14["max_ctx_k"], 128)

        dev = next(m for m in st["all_models"] if m["id"] == "devstral_small_2_24b_gguf")
        self.assertEqual(dev["default_ctx_k"], 64)
        self.assertEqual(dev["max_ctx_k"], 256)

        requests.post(
            f"{self.base}/api/action",
            json={"action": "select_model", "payload": {"model_id": "qwen3_14b_gguf"}},
            timeout=5,
        )
        requests.post(
            f"{self.base}/api/action",
            json={"action": "set_context_length_k", "payload": {"k": 256, "sync_remote": False}},
            timeout=5,
        )
        self.assertEqual(self.vm.context_length_k, 128)
        requests.post(
            f"{self.base}/api/action",
            json={"action": "set_context_length_k", "payload": {"k": 1, "sync_remote": False}},
            timeout=5,
        )
        self.assertEqual(self.vm.context_length_k, 4)

        requests.post(
            f"{self.base}/api/action",
            json={"action": "select_model", "payload": {"model_id": "devstral_small_2_24b_gguf"}},
            timeout=5,
        )
        self.assertEqual(self.vm.context_length_k, 64)

    def test_local_media_serialization_and_sse_nav_switch(self) -> None:
        save_dir = get_local_save_dir()
        save_dir.mkdir(parents=True, exist_ok=True)
        media_file = save_dir / "_unit_probe_video.mp4"
        media_file.write_bytes(b"0" * 1024 * 512)
        try:
            self.vm.refresh_local_media_gallery(auto_select_first=False)
            st = requests.get(f"{self.base}/api/state", timeout=5).json()
            matched = [it for it in st["local_media_items"] if it["filename"] == media_file.name]
            self.assertEqual(len(matched), 1)
            self.assertAlmostEqual(matched[0]["size_mb"], 0.5, places=2)

            with requests.get(f"{self.base}/api/events", stream=True, timeout=5) as sse:
                self.assertEqual(sse.status_code, 200)
                dec = codecs.getincrementaldecoder("utf-8")()
                buf = ""
                while "\n\n" not in buf:
                    chunk = sse.raw.read1(65536)
                    if not chunk:
                        break
                    buf += dec.decode(chunk)
                self.assertIn("data: ", buf)

                requests.post(
                    f"{self.base}/api/action",
                    json={"action": "set_nav_page", "payload": {"page": "task_center"}},
                    timeout=5,
                )
                switched = False
                buf = ""
                deadline = time.time() + 4.0
                while time.time() < deadline and not switched:
                    chunk = sse.raw.read1(65536)
                    if not chunk:
                        break
                    buf += dec.decode(chunk)
                    while "\n\n" in buf:
                        frame, buf = buf.split("\n\n", 1)
                        for ln in frame.splitlines():
                            if ln.startswith("data: "):
                                payload = json.loads(ln[6:])
                                if payload.get("active_nav_page") == "task_center":
                                    switched = True
                self.assertTrue(switched)
        finally:
            media_file.unlink(missing_ok=True)
            self.vm.refresh_local_media_gallery(auto_select_first=False)

    def test_async_job_poll_does_not_block_on_slow_download(self) -> None:
        save_dir = get_local_save_dir()
        save_dir.mkdir(parents=True, exist_ok=True)
        fname1 = "_unit_poll_1.mp4"
        fname2 = "_unit_poll_2.mp4"
        p1 = save_dir / fname1
        p2 = save_dir / fname2
        dl_gate = threading.Event()
        dl_started = threading.Event()
        poll_count = 0

        class _FakeResp:
            def __init__(self, status_code: int, data: dict):
                self.status_code = status_code
                self._data = data

            def json(self) -> dict:
                return self._data

        def fake_admin_request(_method: str, url: str, **_kwargs):
            nonlocal poll_count
            if "/minimax_api/job/" in url:
                poll_count += 1
                if poll_count == 1:
                    return _FakeResp(
                        200,
                        {
                            "status": "running",
                            "progress": 0.58,
                            "message": "[2/2] 正在采样 4/35 步",
                            "completed_videos": [
                                {"filename": fname1, "video_url": f"/minimax_api/video/{fname1}", "elapsed": 10.0}
                            ],
                        },
                    )
                return _FakeResp(
                    200,
                    {
                        "status": "completed",
                        "progress": 1.0,
                        "batch_count": 2,
                        "filename": fname2,
                        "video_url": f"/minimax_api/video/{fname2}",
                        "elapsed": 25.0,
                        "completed_videos": [
                            {"filename": fname1, "video_url": f"/minimax_api/video/{fname1}", "elapsed": 10.0},
                            {"filename": fname2, "video_url": f"/minimax_api/video/{fname2}", "elapsed": 15.0},
                        ],
                    },
                )
            return _FakeResp(200, {"ok": True})

        def fake_download(_base: str, _url: str, filename: str, _el):
            if filename == fname1:
                dl_started.set()
                dl_gate.wait(timeout=5.0)
            target = save_dir / filename
            target.write_bytes(b"video-bytes" * 64)
            return target

        orig_req = self.vm._admin_request
        orig_dl = self.vm._download_media_to_local
        orig_chk = self.vm.check_colab_status
        try:
            self.vm._admin_request = fake_admin_request  # type: ignore[method-assign]
            self.vm._download_media_to_local = fake_download  # type: ignore[method-assign]
            self.vm.check_colab_status = lambda silent=False: None  # type: ignore[method-assign]

            token = "unit-poll-token"
            self.vm._active_generation_token = token
            self.vm.is_generating = True
            self.vm.progress_value = 0.43

            t = threading.Thread(
                target=self.vm._poll_colab_job,
                args=("https://example.gradio.live", "job123", token, None),
                daemon=True,
            )
            t.start()
            self.assertTrue(dl_started.wait(timeout=4.0))

            # Progress must advance to 0.58 while download #1 is still blocked on dl_gate
            deadline = time.time() + 3.0
            while time.time() < deadline and self.vm.progress_value < 0.57:
                time.sleep(0.05)
            self.assertGreaterEqual(self.vm.progress_value, 0.58)
            self.assertTrue(self.vm.is_generating)

            dl_gate.set()
            t.join(timeout=5.0)
            time.sleep(0.1)
            self.assertFalse(self.vm.is_generating)
            self.assertEqual(self.vm.progress_value, 1.0)
            self.assertTrue(p1.exists() and p2.exists())
        finally:
            dl_gate.set()
            self.vm._active_generation_token = "reset"
            self.vm.is_generating = False
            self.vm._admin_request = orig_req  # type: ignore[method-assign]
            self.vm._download_media_to_local = orig_dl  # type: ignore[method-assign]
            self.vm.check_colab_status = orig_chk  # type: ignore[method-assign]
            p1.unlink(missing_ok=True)
            p2.unlink(missing_ok=True)
            self.vm.refresh_local_media_gallery(auto_select_first=False)

    def test_failed_generation_job_reports_error_and_logs(self) -> None:
        class _FakeResp:
            def __init__(self, status_code: int, data: dict):
                self.status_code = status_code
                self._data = data

            def json(self) -> dict:
                return self._data

        orig_req = self.vm._admin_request
        orig_err = self.vm.model_action_error
        try:
            self.vm._admin_request = lambda *_a, **_kw: _FakeResp(  # type: ignore[method-assign]
                200,
                {"status": "failed", "progress": 0.0, "message": "生成出错: 模拟远端推理异常"},
            )
            token = "unit-fail-token"
            self.vm._active_generation_token = token
            self.vm.is_generating = True
            self.vm.progress_value = 0.01
            self.vm.model_action_error = ""

            self.vm._poll_colab_job("https://example.gradio.live", "job_fail", token, None)
            time.sleep(0.15)

            self.assertFalse(self.vm.is_generating)
            self.assertEqual(self.vm.progress_value, 0.0)
            self.assertIn("模拟远端推理异常", self.vm.model_action_error)
            self.assertTrue(
                any("模拟远端推理异常" in ln for ln in self.vm.live_console_lines),
                f"Expected error in console logs, got tail={self.vm.live_console_lines[-3:]}",
            )
        finally:
            self.vm._active_generation_token = "reset"
            self.vm.is_generating = False
            self.vm.model_action_error = orig_err
            self.vm._admin_request = orig_req  # type: ignore[method-assign]

    def test_default_prompts_empty_and_gallery_rename_reorder_trash_restore_empty(self) -> None:
        st0 = requests.get(f"{self.base}/api/state", timeout=5).json()
        self.assertEqual(st0["visual_prompt"], "")
        self.assertEqual(st0["soundscape_prompt"], "")
        self.assertEqual(st0["music_prompt"], "")

        save_dir = get_local_save_dir()
        save_dir.mkdir(parents=True, exist_ok=True)
        f1 = save_dir / "_unit_gallery_a.mp4"
        f2 = save_dir / "_unit_gallery_b.png"
        f1.write_bytes(b"mp4bytes" * 64)
        f2.write_bytes(b"pngbytes" * 64)
        renamed_f1 = save_dir / "_unit_gallery_a_renamed.mp4"
        try:
            self.vm.refresh_local_media_gallery(auto_select_first=False)

            # Reorder: put f1 before f2
            requests.post(
                f"{self.base}/api/action",
                json={"action": "reorder_local_media", "payload": {"ordered_paths": [str(f1), str(f2)]}},
                timeout=5,
            )
            st_reordered = requests.get(f"{self.base}/api/state", timeout=5).json()
            names = [it["filename"] for it in st_reordered["local_media_items"] if it["filename"].startswith("_unit_gallery_")]
            self.assertEqual(names, [f1.name, f2.name])

            # Rename f1
            r_ren = requests.post(
                f"{self.base}/api/action",
                json={"action": "rename_local_media", "payload": {"path": str(f1), "new_name": "_unit_gallery_a_renamed"}},
                timeout=5,
            ).json()
            self.assertTrue(r_ren["ok"], r_ren)
            self.assertTrue(renamed_f1.exists())
            self.assertFalse(f1.exists())

            # Multi-select trash both
            r_tr = requests.post(
                f"{self.base}/api/action",
                json={"action": "trash_local_media", "payload": {"paths": [str(renamed_f1), str(f2)]}},
                timeout=5,
            ).json()
            self.assertTrue(r_tr["ok"])
            self.assertEqual(r_tr["count"], 2)
            self.assertFalse(renamed_f1.exists())
            self.assertFalse(f2.exists())

            st_trash = requests.get(f"{self.base}/api/state", timeout=5).json()
            t_items = [t for t in st_trash["trash_media_items"] if t["filename"].startswith("_unit_gallery_")]
            self.assertEqual(len(t_items), 2)

            # Restore first item, permanently delete / empty remaining
            tid_restore = next(t["trash_id"] for t in t_items if t["filename"] == renamed_f1.name)
            r_res = requests.post(
                f"{self.base}/api/action",
                json={"action": "restore_trash_media", "payload": {"trash_ids": [tid_restore]}},
                timeout=5,
            ).json()
            self.assertTrue(r_res["ok"])
            self.assertTrue(renamed_f1.exists())

            r_empty = requests.post(
                f"{self.base}/api/action",
                json={"action": "empty_trash", "payload": {}},
                timeout=5,
            ).json()
            self.assertTrue(r_empty["ok"])
            st_after = requests.get(f"{self.base}/api/state", timeout=5).json()
            self.assertEqual(len(st_after["trash_media_items"]), 0)
        finally:
            f1.unlink(missing_ok=True)
            f2.unlink(missing_ok=True)
            renamed_f1.unlink(missing_ok=True)
            for leftover in list(self.vm.trash_media_items):
                if leftover.filename.startswith("_unit_gallery_"):
                    self.vm.delete_trash_permanently([leftover.trash_id])
            self.vm.refresh_local_media_gallery(auto_select_first=False)

    def test_download_task_model_id_and_size_isolated_across_model_switches(self) -> None:
        try:
            self.vm.select_model("qwen38_27b")
            self.vm._apply_status_response(
                {
                    "selected_model_id": "qwen38_27b",
                    "is_downloading": True,
                    "downloading_model_id": "qwen38_27b",
                    "is_loading_vram": False,
                    "loading_model_id": "",
                    "task_progress": 0.35,
                    "total_size_gb": 14.6,
                    "files": [
                        {"name": "model-00001.safetensors", "desc": "shard", "exists": True, "size_gb": 14.6}
                    ],
                },
                update_status_msg=False,
            )

            # Switch UI selection to minimax_h3 while qwen38_27b continues downloading
            self.vm.select_model("minimax_h3")
            # Simulate a stale status payload arriving for qwen38_27b
            self.vm._apply_status_response(
                {
                    "selected_model_id": "qwen38_27b",
                    "is_downloading": True,
                    "downloading_model_id": "qwen38_27b",
                    "is_loading_vram": False,
                    "task_progress": 0.42,
                    "total_size_gb": 18.2,
                    "files": [
                        {"name": "model-00001.safetensors", "desc": "shard", "exists": True, "size_gb": 18.2}
                    ],
                },
                update_status_msg=False,
            )

            st = requests.get(f"{self.base}/api/state", timeout=5).json()
            self.assertEqual(st["selected_model_id"], "minimax_h3")
            self.assertTrue(st["is_downloading_weights"])
            self.assertEqual(st["downloading_model_id"], "qwen38_27b")
            self.assertAlmostEqual(st["total_size_gb"], 0.0)
            self.assertEqual(st["downloaded_count"], 0)

            # Finish download and verify downloading_model_id clears
            self.vm._apply_status_response(
                {
                    "selected_model_id": "minimax_h3",
                    "is_downloading": False,
                    "downloading_model_id": "",
                    "is_loading_vram": False,
                    "loading_model_id": "",
                    "task_progress": 1.0,
                    "total_size_gb": 0.0,
                },
                update_status_msg=False,
            )
            st_done = requests.get(f"{self.base}/api/state", timeout=5).json()
            self.assertFalse(st_done["is_downloading_weights"])
            self.assertEqual(st_done["downloading_model_id"], "")
        finally:
            self.vm.reset_stale_remote_runtime_state()

    def test_model_gpu_fit_curated_hub_and_claude_project_dir(self) -> None:
        st = requests.get(f"{self.base}/api/state", timeout=5).json()
        self.assertGreater(len(st["all_models"]), 0)
        for m in st["all_models"]:
            self.assertTrue(m.get("source_channel"))
            fit = m.get("gpu_fit") or {}
            self.assertIn("min_vram_gb", fit)
            self.assertIn("recommended_gpus", fit)
            self.assertTrue(fit.get("gpu_advice"))
            self.assertEqual(len(fit.get("gpu_matrix") or []), 5)

        curated = st.get("curated_hub_models") or []
        self.assertGreaterEqual(len(curated), 8)
        for item in curated:
            self.assertIn("repo_id", item)
            self.assertIn("source_channel", item)
            self.assertIn("summary", item)
            self.assertEqual(len((item.get("gpu_fit") or {}).get("gpu_matrix") or []), 5)

        orig_dir = self.vm.claude_project_dir
        repo_dir = str(Path(__file__).resolve().parents[1])
        try:
            r = requests.post(
                f"{self.base}/api/action",
                json={"action": "set_claude_project_dir", "payload": {"path": repo_dir}},
                timeout=5,
            )
            self.assertEqual(r.status_code, 200)
            st2 = requests.get(f"{self.base}/api/state", timeout=5).json()
            self.assertEqual(Path(st2["claude_project_dir"]).resolve(), Path(repo_dir).resolve())
        finally:
            self.vm.set_claude_project_dir(orig_dir)

    def test_set_local_media_dir_custom_and_reset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            custom_dir = Path(tmp) / "custom_outputs"
            r = requests.post(
                f"{self.base}/api/action",
                json={"action": "set_local_media_dir", "payload": {"path": str(custom_dir)}},
                timeout=5,
            )
            self.assertEqual(r.status_code, 200)
            body = r.json()
            self.assertTrue(body["ok"])
            self.assertTrue(custom_dir.is_dir())
            self.assertEqual(Path(body["path"]).resolve(), custom_dir.resolve())

            st = requests.get(f"{self.base}/api/state", timeout=5).json()
            self.assertEqual(Path(st["local_media_dir"]).resolve(), custom_dir.resolve())

            probe = custom_dir / "clip.mp4"
            probe.write_bytes(b"mp4bytes")
            media_resp = requests.get(f"{self.base}/api/media", params={"path": str(probe)}, timeout=5)
            self.assertEqual(media_resp.status_code, 200)
            self.assertEqual(media_resp.content, b"mp4bytes")

            bad_resp = requests.post(
                f"{self.base}/api/action",
                json={"action": "set_local_media_dir", "payload": {"path": str(probe)}},
                timeout=5,
            ).json()
            self.assertFalse(bad_resp["ok"])

            reset_resp = requests.post(
                f"{self.base}/api/action",
                json={"action": "set_local_media_dir", "payload": {"path": ""}},
                timeout=5,
            ).json()
            self.assertTrue(reset_resp["ok"])
            st_reset = requests.get(f"{self.base}/api/state", timeout=5).json()
            self.assertEqual(
                Path(st_reset["local_media_dir"]).resolve(),
                Path(st_reset["default_local_media_dir"]).resolve(),
            )

    def test_privacy_masking_covers_email_comfy_logs_and_sessions(self) -> None:
        self.vm.cli_logged_in = True
        self.vm.account_email = "demo@example.com"
        self.vm.comfy_public_url = "https://secret-demo.trycloudflare.com"
        self.vm.status_message = "Connected https://abc123.gradio.live for demo@example.com"
        self.vm.live_console_lines.append("Gateway key sk-colab-1234567890 synced")
        self.vm.active_sessions = [
            {
                "name": "g4-node",
                "endpoint": "m-s-abcdef1234",
                "accelerator": "G4",
                "variant": "GPU",
                "shape": "HIGHMEM",
            }
        ]

        self.vm.set_mask_server_url(False)
        st_daily = requests.get(f"{self.base}/api/state", timeout=5).json()
        self.assertEqual(st_daily["display_account_label"], "d••••@example.com")

        self.vm.set_mask_server_url(True)
        st_masked = requests.get(f"{self.base}/api/state", timeout=5).json()
        self.assertEqual(st_masked["display_account_label"], "••••••@••••")
        self.assertEqual(st_masked["masked_comfy_public_url"], "https://••••••••••••.trycloudflare.com")
        self.assertEqual(st_masked["comfy_public_url"], "https://secret-demo.trycloudflare.com")
        self.assertNotIn("abc123", st_masked["status_message"])
        self.assertNotIn("demo", st_masked["status_message"])
        joined_logs = "\n".join(st_masked["live_console_lines"])
        self.assertNotIn("1234567890", joined_logs)
        self.assertNotIn("abcdef1234", st_masked["active_sessions"][0]["endpoint"])

    def test_console_lines_include_datetime_prefix_without_double_stamping(self) -> None:
        import re

        self.vm.clear_console_lines()
        self.assertRegex(self.vm.live_console_lines[0], r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] ")

        self.vm.append_console_line("Polling started\nSecond line")
        self.assertRegex(self.vm.live_console_lines[-2], r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] Polling started$")
        self.assertRegex(self.vm.live_console_lines[-1], r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] Second line$")

        # Pre-stamped lines must not get a second timestamp
        self.vm.append_console_line("[2026-11-30 12:34:56] Already stamped")
        self.assertEqual(self.vm.live_console_lines[-1], "[2026-11-30 12:34:56] Already stamped")
        self.vm.append_console_line("[12:34:56] Server short stamp")
        self.assertEqual(self.vm.live_console_lines[-1], "[12:34:56] Server short stamp")

        # Switching language preserves timestamp prefix while translating built-in lines
        self.vm.clear_console_lines()
        orig_prefix = self.vm.live_console_lines[0][:21]
        self.vm.set_language("en")
        self.assertTrue(self.vm.live_console_lines[0].startswith(orig_prefix))
        self.assertIn("Console cleared", self.vm.live_console_lines[0])

    def test_remote_console_lines_convert_utc_and_short_stamps_to_local_datetime(self) -> None:
        from datetime import datetime, timezone

        self.vm.clear_console_lines()
        self.vm._last_remote_history_raw = []

        utc_full = datetime(2026, 12, 2, 3, 9, 55, tzinfo=timezone.utc)
        expected_full_local = utc_full.astimezone().strftime("%Y-%m-%d %H:%M:%S")

        batch1 = [
            "[2026-12-02 03:09:55Z] 视频生成完成",
            "[03:10:00] Legacy short cloud line",
            "Unstamped cloud line",
        ]
        self.vm._apply_remote_console_lines(batch1)

        self.assertIn(f"[{expected_full_local}] [云端] 视频生成完成", self.vm.live_console_lines)
        self.assertRegex(
            self.vm.live_console_lines[-2],
            r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] \[云端\] Legacy short cloud line$",
        )
        self.assertRegex(
            self.vm.live_console_lines[-1],
            r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] \[云端\] Unstamped cloud line$",
        )

        # Polling again with overlapping lines must not duplicate existing remote entries
        count_before = len(self.vm.live_console_lines)
        self.vm._apply_remote_console_lines(batch1 + ["[2026-12-02 03:10:12Z] 增量云端日志"])
        self.assertEqual(len(self.vm.live_console_lines), count_before + 1)
        expected_inc_local = datetime(2026, 12, 2, 3, 10, 12, tzinfo=timezone.utc).astimezone().strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        self.assertEqual(
            self.vm.live_console_lines[-1],
            f"[{expected_inc_local}] [云端] 增量云端日志",
        )

        # Verify midnight rollover for legacy short [HH:MM:SS] stamps
        m_roll = self.vm._CONSOLE_TS_PREFIX_RE.match("[23:55:00] rollover")
        self.assertIsNotNone(m_roll)
        ref_utc = datetime(2026, 12, 3, 0, 5, 0, tzinfo=timezone.utc)
        expected_roll = datetime(2026, 12, 2, 23, 55, 0, tzinfo=timezone.utc).astimezone().strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        self.assertEqual(self.vm._format_remote_ts_to_local(m_roll, now_utc=ref_utc), f"[{expected_roll}] ")

    def test_polling_auto_rescues_allocated_vm_or_arms_orphan_burn_guard(self) -> None:
        from unittest import mock
        from windows_app.scheduler import WavePollingController

        fake_vm = mock.MagicMock()
        fake_vm.is_connected = False
        fake_vm._dispatch_ui.side_effect = lambda fn: fn()
        fake_vm.polling_config = PollingConfig(gpu_pool=["G4"], max_attempts_per_wave=2, max_waves=1)

        # Case 1: wake allocated G4 but boot failed -> hot_redeploy rescues and connects
        ctrl1 = WavePollingController(fake_vm)

        def _wake_alloc_fail(*args, **kwargs):
            ctrl1._last_attempt_allocated_vm = True
            return False, "", "", "boot error"

        with mock.patch("windows_app.scheduler.resolve_resource_path", return_value=Path(__file__)), \
             mock.patch.object(ctrl1, "_attempt_single_wake", side_effect=_wake_alloc_fail), \
             mock.patch.object(ctrl1, "_attempt_hot_redeploy", return_value=(True, "https://ok.gradio.live", "pw", "")) as m_rescue:
            ctrl1.gpu_pool = ["G4"]
            ctrl1.active = True
            ctrl1._run_loop()

        m_rescue.assert_called_once()
        fake_vm.set_colab_server_url.assert_called_once_with("https://ok.gradio.live")
        fake_vm.arm_orphan_burn_guard.assert_not_called()

        # Case 2: wake allocated G4, boot failed AND hot_redeploy failed -> arms 90s orphan guard
        fake_vm2 = mock.MagicMock()
        fake_vm2.is_connected = False
        fake_vm2._dispatch_ui.side_effect = lambda fn: fn()
        fake_vm2.polling_config = PollingConfig(gpu_pool=["G4"], max_attempts_per_wave=2, max_waves=1)
        ctrl2 = WavePollingController(fake_vm2)

        def _wake_alloc_fail2(*args, **kwargs):
            ctrl2._last_attempt_allocated_vm = True
            return False, "", "", "apt error"

        with mock.patch("windows_app.scheduler.resolve_resource_path", return_value=Path(__file__)), \
             mock.patch.object(ctrl2, "_attempt_single_wake", side_effect=_wake_alloc_fail2), \
             mock.patch.object(ctrl2, "_attempt_hot_redeploy", return_value=(False, "", "", "still down")):
            ctrl2.gpu_pool = ["G4"]
            ctrl2.active = True
            ctrl2._run_loop()

        fake_vm2.arm_orphan_burn_guard.assert_called_once_with(gpu="G4", reason="still down", timeout_sec=90)

    def test_orphan_burn_guard_api_cancel_and_timeout_auto_release(self) -> None:
        from unittest import mock

        self.vm.arm_orphan_burn_guard(gpu="G4", reason="boot timeout", timeout_sec=90)
        st = requests.get(f"{self.base}/api/state", timeout=5).json()
        self.assertTrue(st["orphan_guard"]["active"])
        self.assertEqual(st["orphan_guard"]["gpu"], "G4")
        self.assertGreater(st["orphan_guard"]["remaining_sec"], 0)

        r = requests.post(f"{self.base}/api/action", json={"action": "cancel_orphan_guard", "payload": {}}, timeout=5)
        self.assertEqual(r.status_code, 200)
        st2 = requests.get(f"{self.base}/api/state", timeout=5).json()
        self.assertFalse(st2["orphan_guard"]["active"])

        self.vm.arm_orphan_burn_guard(gpu="H100", reason="boot timeout", timeout_sec=15)
        self.vm.orphan_guard_deadline_ts = time.time() - 1.0
        with mock.patch.object(self.vm, "disconnect_remote_colab") as m_release:
            self.vm._evaluate_orphan_burn_guard()
        m_release.assert_called_once()
        self.assertFalse(self.vm.orphan_guard_active)

    def test_comfy_proxy_injects_auth_routes_primary_and_falls_back(self) -> None:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        received: list[dict] = []
        mode = {"primary_404": False}

        class _UpstreamHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                received.append(
                    {
                        "path": self.path,
                        "auth": self.headers.get("Authorization", ""),
                        "origin": self.headers.get("Origin", ""),
                    }
                )
                if mode["primary_404"] and self.path.startswith("/comfyui/"):
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                payload = b'{"ok":true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        upstream = ThreadingHTTPServer(("127.0.0.1", 0), _UpstreamHandler)
        up_port = upstream.server_address[1]
        threading.Thread(target=upstream.serve_forever, daemon=True).start()
        proxy = LocalComfyProxyServer(
            lambda: {
                "base_url": f"http://127.0.0.1:{up_port}",
                "comfy_public_url": f"http://127.0.0.1:{up_port}/legacy",
                "admin_password": "secret-pass-24-chars-long",
                "is_connected": True,
                "comfy_running": True,
            }
        )
        try:
            ok, err = proxy.start(preferred_port=0)
            self.assertTrue(ok, err)
            r1 = requests.get(
                f"{proxy.base_url}/system_stats",
                headers={"Origin": proxy.base_url},
                timeout=5,
            )
            self.assertEqual(r1.status_code, 200)
            self.assertNotIn("X-Frame-Options", r1.headers)
            self.assertEqual(received[-1]["path"], "/comfyui/system_stats")
            self.assertTrue(received[-1]["auth"].startswith("Basic "))
            self.assertEqual(received[-1]["origin"], f"http://127.0.0.1:{up_port}")

            # When primary returns 404 (older runtime_auth), proxy falls back to comfy_public_url
            mode["primary_404"] = True
            r2 = requests.get(f"{proxy.base_url}/system_stats", timeout=5)
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(received[-1]["path"], "/legacy/system_stats")
        finally:
            proxy.stop()
            upstream.shutdown()
            upstream.server_close()

    def test_open_comfy_window_action_uses_opener_callback(self) -> None:
        opened_urls: list[str] = []
        srv2 = WebStudioServer(
            self.vm,
            host="127.0.0.1",
            port=0,
            comfy_window_opener=lambda u: opened_urls.append(u) or True,
        )
        base2 = srv2.start()
        orig_conn = self.vm.is_connected
        try:
            self.vm.is_connected = True
            self.vm.ensure_comfy_proxy_started()
            resp = requests.post(
                f"{base2}/api/action",
                json={"action": "open_comfy_window", "payload": {}},
                timeout=5,
            ).json()
            self.assertTrue(resp["ok"], resp)
            self.assertEqual(len(opened_urls), 1)
            self.assertTrue(opened_urls[0].startswith("http://127.0.0.1:"))
        finally:
            self.vm.is_connected = orig_conn
            srv2.stop()

    def test_hot_redeploy_never_unassigns_or_assigns_and_routes_action(self) -> None:
        import os
        from unittest.mock import patch
        import colab_bridge

        called = {"redeploy": 0}
        orig_fn = self.vm.hot_redeploy_colab
        try:
            self.vm.hot_redeploy_colab = lambda: called.__setitem__("redeploy", called["redeploy"] + 1)  # type: ignore[method-assign]
            r = requests.post(
                f"{self.base}/api/action",
                json={"action": "hot_redeploy_colab", "payload": {}},
                timeout=5,
            )
            self.assertEqual(r.status_code, 200)
            self.assertEqual(called["redeploy"], 1)
        finally:
            self.vm.hot_redeploy_colab = orig_fn  # type: ignore[method-assign]

        # Even when runtime is unreachable, cmd_hot_redeploy must never call unassign/assign
        with (
            patch.object(colab_bridge, "_has_valid_token", return_value=True),
            patch.object(colab_bridge, "_sync_and_adopt_sessions", return_value=({}, [])),
            patch.object(colab_bridge.state.client, "unassign", side_effect=AssertionError("unassign must not be called")),
            patch.object(colab_bridge.state.client, "assign", side_effect=AssertionError("assign must not be called")),
            patch.dict(os.environ, {"OMNIHUB_ADMIN_PASSWORD": "x" * 32}),
        ):
            colab_bridge.cmd_hot_redeploy("app.py")

    def test_asset_library_upload_collections_meta_and_base64(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            custom_dir = Path(td)
            r_dir = requests.post(
                f"{self.base}/api/action",
                json={"action": "set_local_media_dir", "payload": {"path": str(custom_dir)}},
                timeout=5,
            ).json()
            self.assertTrue(r_dir["ok"], r_dir)

            # 1. Create & rename collection
            col_resp = requests.post(
                f"{self.base}/api/action",
                json={"action": "create_media_collection", "payload": {"name": "Garfield Project"}},
                timeout=5,
            ).json()
            self.assertTrue(col_resp["ok"], col_resp)
            col_id = col_resp["collection"]["id"]

            ren_col = requests.post(
                f"{self.base}/api/action",
                json={
                    "action": "rename_media_collection",
                    "payload": {"collection_id": col_id, "new_name": "Cat & Husky"},
                },
                timeout=5,
            ).json()
            self.assertTrue(ren_col["ok"], ren_col)

            # 2. Upload image & video via /api/media/upload
            png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
            up_img = requests.post(
                f"{self.base}/api/media/upload?filename=cat.png&category=character&collection_id={col_id}",
                data=png_bytes,
                timeout=5,
            )
            self.assertEqual(up_img.status_code, 200, up_img.text)
            up_img_json = up_img.json()
            self.assertTrue(up_img_json["ok"])
            img_path = up_img_json["item"]["path"]
            self.assertTrue(Path(img_path).exists())
            self.assertIn("assets", Path(img_path).parts)

            mp4_bytes = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32
            up_vid = requests.post(
                f"{self.base}/api/media/upload?filename=clip.mp4&category=scene",
                data=mp4_bytes,
                timeout=5,
            )
            self.assertEqual(up_vid.status_code, 200, up_vid.text)
            vid_path = up_vid.json()["item"]["path"]

            st = requests.get(f"{self.base}/api/state", timeout=5).json()
            self.assertEqual(len(st["media_collections"]), 1)
            self.assertEqual(st["media_collections"][0]["name"], "Cat & Husky")
            img_item = next(it for it in st["local_media_items"] if it["path"] == img_path)
            vid_item = next(it for it in st["local_media_items"] if it["path"] == vid_path)
            self.assertEqual(img_item["category"], "character")
            self.assertTrue(img_item["is_uploaded"])
            self.assertEqual(img_item["collections"], [col_id])
            self.assertEqual(vid_item["category"], "scene")
            self.assertFalse(vid_item["is_image"])

            # 3. read_media_base64 works for allowed image & rejects outside path
            b64_ok = requests.post(
                f"{self.base}/api/action",
                json={"action": "read_media_base64", "payload": {"path": img_path}},
                timeout=5,
            ).json()
            self.assertTrue(b64_ok["ok"])
            self.assertTrue(b64_ok["data_url"].startswith("data:image/png;base64,"))

            b64_bad = requests.post(
                f"{self.base}/api/action",
                json={"action": "read_media_base64", "payload": {"path": str(Path(__file__).resolve())}},
                timeout=5,
            ).json()
            self.assertFalse(b64_bad["ok"])

            # 4. Rename + Trash + Restore preserves metadata
            ren_media = requests.post(
                f"{self.base}/api/action",
                json={"action": "rename_local_media", "payload": {"path": img_path, "new_name": "garfield"}},
                timeout=5,
            ).json()
            self.assertTrue(ren_media["ok"], ren_media)
            renamed_path = str(Path(img_path).with_name("garfield.png"))

            requests.post(
                f"{self.base}/api/action",
                json={"action": "trash_local_media", "payload": {"paths": [renamed_path]}},
                timeout=5,
            )
            st_trash = requests.get(f"{self.base}/api/state", timeout=5).json()
            tid = st_trash["trash_media_items"][0]["trash_id"]
            requests.post(
                f"{self.base}/api/action",
                json={"action": "restore_trash_media", "payload": {"trash_ids": [tid]}},
                timeout=5,
            )
            st_restored = requests.get(f"{self.base}/api/state", timeout=5).json()
            restored_item = next(it for it in st_restored["local_media_items"] if it["filename"] == "garfield.png")
            self.assertEqual(restored_item["category"], "character")
            self.assertEqual(restored_item["collections"], [col_id])

            # 5. Delete collection removes tag without deleting file
            del_col = requests.post(
                f"{self.base}/api/action",
                json={"action": "delete_media_collection", "payload": {"collection_id": col_id}},
                timeout=5,
            ).json()
            self.assertTrue(del_col["ok"])
            st_after = requests.get(f"{self.base}/api/state", timeout=5).json()
            self.assertEqual(st_after["media_collections"], [])
            restored_after = next(it for it in st_after["local_media_items"] if it["filename"] == "garfield.png")
            self.assertEqual(restored_after["collections"], [])

    def test_video_frames_fallback_and_ingredients_validation(self) -> None:
        from unittest.mock import MagicMock, patch

        orig_conn = self.vm.is_connected
        orig_url = self.vm.colab_server_url
        orig_loaded = list(self.vm.loaded_model_ids)
        try:
            self.vm.select_model("minimax_h3")
            self.vm.is_connected = True
            self.vm.colab_server_url = "https://mock-colab.example.com"
            self.vm.loaded_model_ids = ["minimax_h3"]
            self.vm.visual_prompt = "A cat walking in rain"

            # 1. Frames mode (fl2va) without frames sends task_mode=t2va
            captured_payloads = []

            class _FakeResp:
                status_code = 200
                text = "{}"

                def json(self):
                    return {"status": "failed", "message": "stop_mock"}

            def fake_admin_req(method, url, **kwargs):
                if url.endswith("/minimax_api/generate"):
                    captured_payloads.append(kwargs.get("json"))
                return _FakeResp()

            with patch.object(self.vm, "_admin_request", side_effect=fake_admin_req):
                started = self.vm.start_generation()
                self.assertTrue(started)
                time.sleep(0.15)
            self.assertEqual(len(captured_payloads), 1)
            self.assertEqual(captured_payloads[0]["task_mode"], "t2va")

            # 2. Ingredients mode (ref2va) without reference assets blocks clearly
            self.vm.is_generating = False
            self.vm.set_task_mode("ref2va")
            self.vm.visual_prompt = "Garfield and Husky"
            started_empty = self.vm.start_generation(reference_media_paths=[])
            self.assertFalse(started_empty)
            self.assertTrue(
                ("+" in self.vm.status_message) or ("Ingredients" in self.vm.status_message),
                self.vm.status_message,
            )

            # 3. Ingredients mode (ref2va) with loaded minimax_h3_ref2va uploads assets & sends reference_items
            with tempfile.TemporaryDirectory() as td:
                self.vm.set_local_media_dir(td)
                ok1, _, img_it = self.vm.import_uploaded_media("hero.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
                ok2, _, vid_it = self.vm.import_uploaded_media("motion.mp4", b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 16)
                self.assertTrue(ok1 and ok2)
                self.vm.select_model("minimax_h3_ref2va")
                self.vm.loaded_model_ids = ["minimax_h3_ref2va"]
                self.vm.visual_prompt = "Hero dancing"

                ref_calls = []
                gen_calls = []

                class _FakeResp2:
                    def __init__(self, payload_obj):
                        self.status_code = 200
                        self.text = "{}"
                        self._obj = payload_obj

                    def json(self):
                        return self._obj

                def fake_ref_req(method, url, **kwargs):
                    if url.endswith("/minimax_api/upload_ref"):
                        ref_calls.append((url, kwargs.get("params"), len(kwargs.get("data") or b"")))
                        return _FakeResp2({"ok": True, "ref_id": f"rid_{len(ref_calls)}", "filename": "x"})
                    if url.endswith("/minimax_api/generate"):
                        gen_calls.append(kwargs.get("json"))
                        return _FakeResp2({"status": "failed", "message": "stop_mock"})
                    return _FakeResp2({})

                with patch.object(self.vm, "_admin_request", side_effect=fake_ref_req):
                    started_ref = self.vm.start_generation(
                        reference_media_paths=[img_it["path"], vid_it["path"]]
                    )
                    self.assertTrue(started_ref)
                    time.sleep(0.2)

                self.assertEqual(len(ref_calls), 2)
                self.assertEqual(len(gen_calls), 1)
                self.assertEqual(gen_calls[0]["model_id"], "minimax_h3_ref2va")
                self.assertEqual(gen_calls[0]["task_mode"], "ref2va")
                self.assertEqual(
                    gen_calls[0]["reference_items"],
                    [
                        {"type": "image", "ref_id": "rid_1", "name": "hero.png"},
                        {"type": "video", "ref_id": "rid_2", "name": "motion.mp4"},
                    ],
                )
        finally:
            self.vm.is_generating = False
            self.vm.is_connected = orig_conn
            self.vm.colab_server_url = orig_url
            self.vm.loaded_model_ids = orig_loaded

    def test_reveal_file_opens_containing_directory_and_rejects_disallowed_paths(self) -> None:
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as td:
            self.vm.set_local_media_dir(td)
            ok, _, vid_it = self.vm.import_uploaded_media("clip.mp4", b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 16)
            self.assertTrue(ok)
            target_path = vid_it["path"]

            with patch("windows_app.web_server.open_path_in_os") as mock_open:
                r = requests.post(
                    f"{self.base}/api/action",
                    json={"action": "reveal_file", "payload": {"path": target_path}},
                    timeout=5,
                )
                self.assertEqual(r.status_code, 200)
                self.assertTrue(r.json().get("ok"))
                mock_open.assert_called_once()
                call_args, call_kwargs = mock_open.call_args
                self.assertEqual(Path(call_args[0]).resolve(), Path(target_path).resolve())
                self.assertTrue(call_kwargs.get("reveal"))

                mock_open.reset_mock()
                bad = requests.post(
                    f"{self.base}/api/action",
                    json={"action": "reveal_file", "payload": {"path": str(Path("C:/Windows/System32/cmd.exe"))}},
                    timeout=5,
                )
                self.assertEqual(bad.status_code, 200)
                self.assertFalse(bad.json().get("ok"))
                mock_open.assert_not_called()

    def test_fetch_hf_trending_populating_chinese_summaries(self) -> None:
        from unittest.mock import patch

        class _FakeResp:
            def __init__(self, payload: object, status_code: int = 200) -> None:
                self._payload = payload
                self.status_code = status_code

            def json(self) -> object:
                return self._payload

        fake_hf_items = [
            {
                "id": "black-forest-labs/FLUX.1-schnell",
                "pipeline_tag": "text-to-image",
                "tags": ["diffusers"],
                "likes": 6974,
                "downloads": 500000,
                "safetensors": {"total": 11900000000},
            },
            {
                "id": "Ashmotv/H3-Style-Transfer-LoRA",
                "pipeline_tag": "text-to-image",
                "tags": ["lora", "diffusers"],
                "likes": 280,
                "downloads": 1200,
            },
        ]
        orig_conn = self.vm.is_connected
        try:
            self.vm.is_connected = False
            with patch("windows_app.viewmodel_services.requests.get", return_value=_FakeResp(fake_hf_items)):
                res = requests.post(
                    f"{self.base}/api/action",
                    json={"action": "fetch_hf_trending", "payload": {"category": "image_video"}},
                    timeout=5,
                ).json()
            self.assertTrue(res["ok"])
            items = res["items"]
            self.assertEqual(len(items), 2)
            self.assertIn("文生图", items[0]["summary_zh"])
            self.assertIn("高速少步", items[0]["summary_zh"])
            self.assertIn("LoRA", items[1]["summary_zh"])
        finally:
            self.vm.is_connected = orig_conn


if __name__ == "__main__":
    unittest.main()
