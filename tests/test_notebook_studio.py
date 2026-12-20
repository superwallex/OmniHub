import io
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import requests

from windows_app.viewmodel import OmniHubViewModel
from windows_app.web_server import WebStudioServer


class NotebookStudioTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg_dir = Path(self.tmp.name) / "config"
        self.media_dir = Path(self.tmp.name) / "media"
        self.research_dir = Path(self.tmp.name) / "research"
        self.cfg_dir.mkdir(parents=True, exist_ok=True)
        self.media_dir.mkdir(parents=True, exist_ok=True)
        self.research_dir.mkdir(parents=True, exist_ok=True)

        self.patch_cfg = patch("windows_app.viewmodel.get_app_config_dir", return_value=self.cfg_dir)
        self.patch_cfg.start()

        self.opened_urls: list[str] = []
        self.embed_syncs: list[dict] = []
        self.vm = OmniHubViewModel()
        self.vm.set_local_media_dir(str(self.media_dir))
        self.vm.set_local_research_dir(str(self.research_dir))
        self.server = WebStudioServer(
            self.vm,
            host="127.0.0.1",
            port=0,
            notebooklm_window_opener=lambda u: self.opened_urls.append(u) or True,
            embedded_notebooklm_handler=lambda p: self.embed_syncs.append(dict(p)) or {"ok": True, "supported": True},
        )
        self.base = self.server.start()

    def tearDown(self) -> None:
        try:
            self.vm.shutdown()
        finally:
            self.server.stop()
            self.patch_cfg.stop()
            self.tmp.cleanup()

    def _get_state(self) -> dict:
        r = requests.get(f"{self.base}/api/state", timeout=5)
        self.assertEqual(r.status_code, 200)
        return r.json()

    def _post_action(self, action: str, payload: dict | None = None) -> tuple[dict, dict]:
        r = requests.post(
            f"{self.base}/api/action",
            json={"action": action, "payload": payload or {}},
            timeout=5,
        )
        self.assertEqual(r.status_code, 200)
        return r.json(), self._get_state()

    def test_set_local_research_dir_custom_and_reset(self) -> None:
        custom_dir = Path(self.tmp.name) / "custom_research"
        res, st = self._post_action("set_local_research_dir", {"path": str(custom_dir)})
        self.assertTrue(res["ok"])
        self.assertEqual(Path(st["local_research_dir"]).resolve(), custom_dir.resolve())

        res_reset, st_reset = self._post_action("set_local_research_dir", {"path": ""})
        self.assertTrue(res_reset["ok"])
        self.assertEqual(
            Path(st_reset["local_research_dir"]).resolve(),
            Path(st_reset["default_local_research_dir"]).resolve(),
        )

    def test_privacy_masking_masks_serialized_account_email(self) -> None:
        self.vm.cli_logged_in = True
        self.vm.account_email = "demo.user@example.com"
        self.vm.mask_server_url = True
        st = self._get_state()
        self.assertNotIn("demo.user@example.com", st["account_email"])
        self.assertNotIn("demo.user@example.com", st["display_account_label"])
        self.assertNotIn("demo.user@example.com", st["gmail_config"]["effective_sender"])

    def test_open_notebooklm_window_uses_persistent_opener(self) -> None:
        res, _ = self._post_action("open_notebooklm_window", {"url": "https://notebooklm.google.com"})
        self.assertTrue(res["ok"])
        self.assertEqual(self.opened_urls, ["https://notebooklm.google.com"])

    def test_notebook_engine_setting_and_embedded_sync(self) -> None:
        st0 = self._get_state()
        self.assertEqual(st0["research_notebook_engine"], "google_notebooklm")
        _, st1 = self._post_action("set_research_notebook_engine", {"engine": "omnihub_notebook"})
        self.assertEqual(st1["research_notebook_engine"], "omnihub_notebook")
        _, st2 = self._post_action("set_research_notebook_engine", {"engine": "google_notebooklm"})
        self.assertEqual(st2["research_notebook_engine"], "google_notebooklm")

        sync_res, _ = self._post_action(
            "embedded_notebooklm_sync",
            {"visible": True, "x_ratio": 0.15, "y_ratio": 0.1, "w_ratio": 0.84, "h_ratio": 0.85},
        )
        self.assertTrue(sync_res["ok"])
        self.assertEqual(len(self.embed_syncs), 1)
        self.assertTrue(self.embed_syncs[0]["visible"])

    def test_notebook_crud_sources_and_toggle(self) -> None:
        res, st = self._post_action("notebook_create", {"title": "短剧分镜资料本"})
        self.assertTrue(res["ok"])
        nb_id = res["notebook"]["id"]
        self.assertEqual(st["notebooks"]["active_notebook_id"], nb_id)

        add_res, st2 = self._post_action(
            "notebook_add_text_source",
            {
                "notebook_id": nb_id,
                "title": "剧本大纲",
                "content": "第一场：雨夜咖啡馆，主角林夕翻开旧笔记本。",
                "kind": "text",
            },
        )
        self.assertTrue(add_res["ok"])
        src_id = add_res["source"]["id"]
        cur_nb = next(n for n in st2["notebooks"]["notebooks"] if n["id"] == nb_id)
        self.assertEqual(len(cur_nb["sources"]), 1)
        self.assertTrue(cur_nb["sources"][0]["selected"])

        _, st3 = self._post_action("notebook_toggle_source", {"notebook_id": nb_id, "source_id": src_id, "selected": False})
        cur_nb3 = next(n for n in st3["notebooks"]["notebooks"] if n["id"] == nb_id)
        self.assertFalse(cur_nb3["sources"][0]["selected"])

        _, st4 = self._post_action("notebook_rename", {"notebook_id": nb_id, "title": "新命名笔记本"})
        cur_nb4 = next(n for n in st4["notebooks"]["notebooks"] if n["id"] == nb_id)
        self.assertEqual(cur_nb4["title"], "新命名笔记本")

        del_res, st5 = self._post_action("notebook_delete", {"notebook_id": nb_id})
        self.assertTrue(del_res["ok"])
        self.assertTrue(all(n["id"] != nb_id for n in st5["notebooks"]["notebooks"]))

    def test_notebook_studio_audio_overview_and_media_handoff(self) -> None:
        self._post_action("set_ai_studio_api_key", {"api_key": "AIzaSyTestFakeKey123456"})
        nb_id = self._get_state()["notebooks"]["active_notebook_id"]
        self._post_action(
            "notebook_add_text_source",
            {
                "notebook_id": nb_id,
                "title": "分镜资料",
                "content": "雨夜街头霓虹闪烁，镜头从俯拍推进至人物特写。",
                "kind": "text",
            },
        )

        def fake_tts(api_key: str, dialogue_script: str, output_wav_path: Path, timeout: int = 120):
            output_wav_path.parent.mkdir(parents=True, exist_ok=True)
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(24000)
                wf.writeframes(b"\x00\x00" * 240)
            output_wav_path.write_bytes(buf.getvalue())
            return True, str(output_wav_path)

        with patch(
            "windows_app.ai_studio_client.generate_studio_artifact",
            return_value={
                "title": "雨夜分镜播客",
                "markdown": "**主播A**：开场聊一下雨夜镜头。",
                "structured": {"title": "雨夜分镜播客", "turns": [{"speaker": "主播A", "text": "开场聊一下雨夜镜头。"}]},
                "dialogue_script": "主播A: 开场聊一下雨夜镜头。",
            },
        ), patch("windows_app.ai_studio_client.synthesize_audio_overview_wav", side_effect=fake_tts):
            gen_res, _ = self._post_action(
                "notebook_generate_studio",
                {"notebook_id": nb_id, "studio_type": "audio_overview"},
            )
            self.assertTrue(gen_res["ok"])
            out_id = gen_res["output"]["id"]

            # Wait briefly for background worker thread
            audio_url = ""
            for _ in range(30):
                st = self._get_state()
                nb = next(n for n in st["notebooks"]["notebooks"] if n["id"] == nb_id)
                out = next((o for o in nb["studio_outputs"] if o["id"] == out_id), None)
                if out and out["status"] == "completed":
                    audio_url = out.get("audio_url") or ""
                    break
                import time
                time.sleep(0.05)

            self.assertTrue(audio_url.startswith("/api/research/file?path="))
            audio_resp = requests.get(f"{self.base}{audio_url}", timeout=5)
            self.assertEqual(audio_resp.status_code, 200)
            self.assertEqual(audio_resp.content[:4], b"RIFF")

        # Video overview handoff to Media Studio
        with patch(
            "windows_app.ai_studio_client.generate_studio_artifact",
            return_value={
                "title": "短片分镜概览",
                "markdown": "# 短片分镜概览",
                "structured": {
                    "title": "短片分镜概览",
                    "scenes": [{"index": 1, "duration": "5s", "visual_prompt": "雨夜霓虹街道", "narration": "夜幕降临"}],
                    "merged_visual_prompt": "赛博雨夜街头霓虹倒影，缓缓推近主角特写，电影级光影",
                    "merged_soundscape": "细雨声与远处车流",
                    "merged_music": "低沉氛围电子乐",
                },
                "dialogue_script": "",
            },
        ):
            vid_res, _ = self._post_action(
                "notebook_generate_studio",
                {"notebook_id": nb_id, "studio_type": "video_overview"},
            )
            self.assertTrue(vid_res["ok"])
            vid_id = vid_res["output"]["id"]
            for _ in range(30):
                st = self._get_state()
                nb = next(n for n in st["notebooks"]["notebooks"] if n["id"] == nb_id)
                out = next((o for o in nb["studio_outputs"] if o["id"] == vid_id), None)
                if out and out["status"] == "completed":
                    break
                import time
                time.sleep(0.05)

            handoff, st_after = self._post_action(
                "notebook_send_video_to_media_studio",
                {"notebook_id": nb_id, "output_id": vid_id},
            )
            self.assertTrue(handoff["ok"])
            self.assertEqual(st_after["active_nav_page"], "media_studio")
            self.assertIn("赛博雨夜街头", st_after["visual_prompt"])

    def test_agent_workbench_mode_and_aistudio_actions(self):
        init = self._get_state()
        self.assertEqual(init["agent_workbench_mode"], "claude_code")
        self.assertIn("embedded_aistudio_supported", init)

        _, st_ai = self._post_action("set_agent_workbench_mode", {"mode": "google_aistudio"})
        self.assertEqual(st_ai["agent_workbench_mode"], "google_aistudio")

        # Invalid mode must be ignored cleanly
        _, st_invalid = self._post_action("set_agent_workbench_mode", {"mode": "bogus_mode"})
        self.assertEqual(st_invalid["agent_workbench_mode"], "google_aistudio")

        sync_res, _ = self._post_action("embedded_aistudio_sync", {"visible": False, "seq": 1})
        self.assertFalse(sync_res.get("supported", True))

        with patch("windows_app.web_server.webbrowser.open", return_value=True) as mock_open:
            pop_res, _ = self._post_action("open_aistudio_window", {"url": "javascript:alert(1)"})
            self.assertTrue(pop_res["ok"])
            self.assertEqual(pop_res["url"], "https://aistudio.google.com")
            mock_open.assert_called_once_with("https://aistudio.google.com")

    def test_omnihub_win_webview_hardening_helpers(self):
        from types import SimpleNamespace
        from windows_app.omnihub_win import (
            _resolve_shared_webview_env,
            _should_ignore_webview_error,
        )

        # Benign redirect cancellations are filtered; real network errors remain logged.
        self.assertTrue(_should_ignore_webview_error("ConnectionAborted"))
        self.assertTrue(_should_ignore_webview_error("OperationCanceled"))
        self.assertFalse(_should_ignore_webview_error("Timeout"))
        self.assertFalse(_should_ignore_webview_error("Disconnected"))

        # Returns None if neither main form nor sibling is ready (so caller queues instead of racing 0x8007139F).
        form_unready = SimpleNamespace(browser=SimpleNamespace(webview=SimpleNamespace(CoreWebView2=None)))
        self.assertIsNone(_resolve_shared_webview_env(form_unready, []))

        # Falls back to sibling WebView2 Environment when main form CoreWebView2 isn't ready yet.
        env_obj = object()
        sib_ready = SimpleNamespace(IsDisposed=False, CoreWebView2=SimpleNamespace(Environment=env_obj))
        self.assertIs(_resolve_shared_webview_env(form_unready, [sib_ready]), env_obj)


if __name__ == "__main__":
    unittest.main()
