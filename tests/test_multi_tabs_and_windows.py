import ast
import base64
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any, Dict, Tuple
from unittest.mock import MagicMock, patch

import requests

from windows_app.viewmodel import OmniHubViewModel
from windows_app.web_server import WebStudioServer

REPO_ROOT = Path(__file__).resolve().parent.parent
OMNIHUB_WIN_PATH = REPO_ROOT / "windows_app" / "omnihub_win.py"


class MultiTabsAndWindowsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg_dir = Path(self.tmp.name) / "config"
        self.media_dir = Path(self.tmp.name) / "media"
        self.cfg_dir.mkdir(parents=True, exist_ok=True)
        self.media_dir.mkdir(parents=True, exist_ok=True)

        self.patch_cfg = patch("windows_app.viewmodel.get_app_config_dir", return_value=self.cfg_dir)
        self.patch_cfg.start()

        self.vm = OmniHubViewModel()
        self.vm.set_local_media_dir(str(self.media_dir))
        self.captured_windows: list[Tuple[str, str, str]] = []

        def _fake_opener(win_key: str, title_text: str, target_url: str) -> bool:
            self.captured_windows.append((win_key, title_text, target_url))
            return True

        self.server = WebStudioServer(
            self.vm,
            host="127.0.0.1",
            port=0,
            workspace_window_opener=_fake_opener,
        )
        self.base_url = self.server.start()

    def tearDown(self) -> None:
        try:
            self.server.stop()
        except Exception:
            pass
        try:
            self.vm.shutdown()
        except Exception:
            pass
        self.patch_cfg.stop()
        self.tmp.cleanup()

    def _post_action(self, action: str, payload: Dict[str, Any] | None = None) -> Dict[str, Any]:
        r = requests.post(
            f"{self.base_url}/api/action",
            json={"action": action, "payload": payload or {}},
            timeout=5,
        )
        r.raise_for_status()
        return r.json()

    def _get_state(self) -> Dict[str, Any]:
        r = requests.get(f"{self.base_url}/api/state", timeout=5)
        r.raise_for_status()
        return r.json()

    def test_open_workspace_window_with_opener_and_project(self) -> None:
        c_res = self._post_action("create_media_project", {"name": "短剧分镜 EP02"})
        proj_id = c_res["project"]["id"]

        res = self._post_action(
            "open_workspace_window",
            {"page": "media_studio", "project_id": proj_id},
        )
        self.assertTrue(res["ok"])
        self.assertIn("?standalone=media_studio", res["url"])
        self.assertIn(f"project_id={proj_id}", res["url"])

        self.assertEqual(len(self.captured_windows), 1)
        win_key, title_text, target_url = self.captured_windows[0]
        self.assertEqual(win_key, f"ws_media_studio_{proj_id}")
        self.assertIn("短剧分镜 EP02", title_text)
        self.assertEqual(target_url, res["url"])

        res_research = self._post_action("open_workspace_window", {"page": "research"})
        self.assertTrue(res_research["ok"])
        self.assertEqual(self.captured_windows[1][0], "ws_research")
        self.assertTrue(self.captured_windows[1][2].endswith("?standalone=research"))

    def test_open_workspace_window_whitelist_and_no_opener_fallback(self) -> None:
        server_no_opener = WebStudioServer(self.vm, host="127.0.0.1", port=0)
        url2 = server_no_opener.start()
        try:
            r = requests.post(
                f"{url2}/api/action",
                json={"action": "open_workspace_window", "payload": {"page": "unknown_evil_page"}},
                timeout=5,
            )
            r.raise_for_status()
            data = r.json()
            self.assertTrue(data["ok"])
            self.assertTrue(data.get("fallback"))
            self.assertIn("?standalone=media_studio", data["url"])
        finally:
            server_no_opener.stop()

    def test_start_generation_explicit_project_id_isolation(self) -> None:
        proj_a = self._post_action("create_media_project", {"name": "项目 A"})["project"]["id"]
        proj_b = self._post_action("create_media_project", {"name": "项目 B"})["project"]["id"]
        # Global active project points to B, while generation explicitly targets A
        self._post_action("select_media_project", {"project_id": proj_b})
        self._post_action("set_ai_studio_api_key", {"api_key": "AIzaSyMockKeyMultiTab123"})

        fake_pcm = b"\x02\x00" * 800
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.content = b"{}"
        fake_resp.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{"inlineData": {"mimeType": "audio/L16;rate=24000", "data": base64.b64encode(fake_pcm).decode()}}]
                }
            }]
        }

        real_post = requests.post

        def _selective_post(url: str, *args, **kwargs):
            if "generativelanguage.googleapis.com" in str(url):
                return fake_resp
            return real_post(url, *args, **kwargs)

        with patch("windows_app.ai_studio_client.requests.post", side_effect=_selective_post):
            res = self._post_action("start_generation", {
                "visual_prompt": "针对项目A的专属旁白",
                "audio_engine_override": "gemini_tts",
                "project_id": proj_a,
            })
            self.assertTrue(res["started"])

            deadline = time.time() + 5.0
            st = self._get_state()
            while st["is_generating"] and time.time() < deadline:
                time.sleep(0.05)
                st = self._get_state()

        self.assertFalse(st["is_generating"])
        wav_items = [it for it in st["local_media_items"] if it["filename"].startswith("gemini_tts_")]
        self.assertEqual(len(wav_items), 1)
        self.assertEqual(wav_items[0]["project_id"], proj_a)

    def test_download_media_to_local_respects_explicit_project_id(self) -> None:
        proj_a = self.vm.create_media_project("归档目标 A")[2]["id"]
        proj_b = self.vm.create_media_project("当前激活 B")[2]["id"]
        self.vm.select_media_project(proj_b)

        fake_mp4 = b"\x00\x00\x00\x20ftypisom" + b"\x00" * 512
        fake_dl = MagicMock()
        fake_dl.status_code = 200
        fake_dl.iter_content.return_value = [fake_mp4]
        fake_dl.__enter__ = MagicMock(return_value=fake_dl)
        fake_dl.__exit__ = MagicMock(return_value=False)

        with patch.object(self.vm, "_admin_request", return_value=fake_dl):
            dst = self.vm._download_media_to_local(
                "https://example.invalid",
                "/files/clip_a.mp4",
                "clip_a.mp4",
                elapsed=3.2,
                project_id=proj_a,
            )

        self.assertIsNotNone(dst)
        assert dst is not None
        deadline = time.time() + 2.0
        while str(dst) not in self.vm.media_meta_map and time.time() < deadline:
            time.sleep(0.02)
        meta = self.vm.media_meta_map.get(str(dst)) or {}
        self.assertEqual(meta.get("project_id"), proj_a)

    def test_omnihub_win_syntax_and_workspace_opener(self) -> None:
        source = OMNIHUB_WIN_PATH.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(OMNIHUB_WIN_PATH))
        self.assertIsInstance(tree, ast.Module)
        self.assertIn("_open_workspace_window", source)
        self.assertIn("reload_existing=False", source)
