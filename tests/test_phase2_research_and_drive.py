import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from windows_app import ai_studio_client
from windows_app.viewmodel import OmniHubViewModel
from windows_app.web_server import WebStudioServer


class Phase2ResearchAndDriveTest(unittest.TestCase):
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
        self.server = WebStudioServer(self.vm, host="127.0.0.1", port=0)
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

    def _wait_task_done(self, task_id: str, timeout: float = 5.0) -> dict:
        deadline = time.time() + timeout
        while time.time() < deadline:
            st = self._get_state()
            task = next((t for t in st["research_tasks"] if t["id"] == task_id), None)
            if task and task["status"] != "running":
                return task
            time.sleep(0.05)
        self.fail(f"Research task {task_id} did not finish in {timeout}s")

    def test_extract_helpers_contract(self) -> None:
        status, step_sum, out_text = ai_studio_client.extract_interaction_result(
            {
                "status": "completed",
                "steps": [{"type": "search", "content": [{"text": "step1"}]}],
                "outputs": [{"text": "# TPU Evolution\n\nSummary text."}],
            }
        )
        self.assertEqual(status, "completed")
        self.assertIn("1 个研究阶段", step_sum)
        self.assertIn("# TPU Evolution", out_text)

        md_text, sources = ai_studio_client.extract_generate_content_text(
            {
                "candidates": [
                    {
                        "content": {"parts": [{"text": "Hello Research"}]},
                        "groundingMetadata": {
                            "groundingChunks": [
                                {"web": {"uri": "https://ai.google.dev/docs", "title": "Google AI Docs"}}
                            ]
                        },
                    }
                ]
            }
        )
        self.assertIn("Hello Research", md_text)
        self.assertIn("https://ai.google.dev/docs", md_text)
        self.assertEqual(len(sources), 1)

    def test_ai_studio_key_probe_and_missing_key_guard(self) -> None:
        res, _ = self._post_action("start_research_task", {"prompt": "Test topic"})
        self.assertFalse(res["ok"])

        self._post_action("set_ai_studio_api_key", {"api_key": "AIzaSyFakeTestKey123456"})
        with patch.object(ai_studio_client, "test_api_key", return_value=(True, "连通成功 (42ms) · 支持 Gemini 2.5")):
            self._post_action("test_ai_studio_key")
            deadline = time.time() + 3.0
            while time.time() < deadline:
                st = self._get_state()
                if not st["ai_studio_test_busy"] and st["ai_studio_test_ok"] is True:
                    break
                time.sleep(0.05)
            self.assertTrue(st["ai_studio_test_ok"])
            self.assertIn("42ms", st["ai_studio_test_message"])

    def test_research_upload_deep_research_drive_sync_and_storyboard(self) -> None:
        self._post_action("set_ai_studio_api_key", {"api_key": "AIzaSyFakeTestKey123456"})

        # Upload a local markdown attachment
        up = requests.post(
            f"{self.base}/api/research/upload?filename=notes.md",
            data=b"# Notes\nImportant baseline context.",
            headers={"Content-Type": "text/markdown"},
            timeout=5,
        )
        self.assertEqual(up.status_code, 200)
        up_json = up.json()
        self.assertTrue(up_json["ok"])
        att_path = up_json["path"]

        poll_seq = [
            {"status": "in_progress", "steps": [{"type": "planning"}]},
            {"status": "completed", "output_text": "## 关键结论\n\n校园天台黄昏镜头对比研究完成。"},
        ]

        with (
            patch.object(ai_studio_client, "start_deep_research_interaction", return_value={"id": "inter_001"}) as mock_start,
            patch.object(ai_studio_client, "get_interaction", side_effect=poll_seq),
            patch("windows_app.viewmodel.time.sleep", return_value=None),
            patch.object(
                ai_studio_client,
                "upload_research_to_drive",
                return_value={
                    "ok": True,
                    "file_id": "drv_123",
                    "web_view_link": "https://drive.google.com/file/d/drv_123/view",
                    "drive_path": "MyDrive/OmniHub/Research/demo.md",
                },
            ),
        ):
            res, _ = self._post_action(
                "start_research_task",
                {
                    "title": "校园黄昏运镜调研",
                    "prompt": "对比新海诚式天台逆光镜头参数",
                    "mode": "deep_research",
                    "attachment_paths": [att_path],
                    "auto_sync_drive": True,
                },
            )
            self.assertTrue(res["ok"])
            tid = res["task"]["id"]
            done_task = self._wait_task_done(tid)
            self.assertEqual(done_task["status"], "completed")
            self.assertTrue(done_task["drive_synced"])
            self.assertEqual(done_task["drive_file_id"], "drv_123")
            self.assertTrue(Path(done_task["output_path"]).exists())
            self.assertIn("Important baseline context", mock_start.call_args.kwargs["attachment_context"])

        # Send report to Media Studio
        with patch.object(
            ai_studio_client,
            "extract_storyboard_prompts",
            return_value={
                "visual": "黄昏天台逆光长镜头，角色发丝被晚风吹起，暖橙色晚霞",
                "soundscape": "校园下课铃声与微风",
                "music": "温柔钢琴独奏",
            },
        ):
            sb_res, st_after = self._post_action("send_research_to_media_studio", {"task_id": tid})
            self.assertTrue(sb_res["ok"])
            self.assertEqual(st_after["active_nav_page"], "media_studio")
            self.assertIn("黄昏天台逆光长镜头", st_after["visual_prompt"])

    def test_batch_media_srt_analysis_writes_sidecar_srt(self) -> None:
        self._post_action("set_ai_studio_api_key", {"api_key": "AIzaSyFakeTestKey123456"})
        png_bytes = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\x00\x00"
            b"\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        up = requests.post(
            f"{self.base}/api/media/upload?filename=clip_scene.png&project_id=proj_default",
            data=png_bytes,
            headers={"Content-Type": "image/png"},
            timeout=5,
        ).json()
        media_path = up["item"]["path"]

        srt_sample = "1\n00:00:00,000 --> 00:00:02,500\n你喜欢我吗\nDo you like me?\n"
        with patch.object(ai_studio_client, "analyze_media_file", return_value=srt_sample):
            res, _ = self._post_action(
                "start_media_analysis_task",
                {"media_paths": [media_path], "analysis_mode": "srt_bilingual"},
            )
            self.assertTrue(res["ok"])
            tid = res["tasks"][0]["id"]
            done_task = self._wait_task_done(tid)
            self.assertEqual(done_task["status"], "completed")
            sidecar = Path(media_path).with_suffix(".srt")
            self.assertTrue(sidecar.exists())
            self.assertIn("Do you like me?", sidecar.read_text(encoding="utf-8"))

    def test_reveal_research_file_blocks_disallowed_paths(self) -> None:
        res, _ = self._post_action("reveal_research_file", {"path": r"C:\Windows\System32\drivers\etc\hosts"})
        self.assertFalse(res.get("ok"))


if __name__ == "__main__":
    unittest.main()
