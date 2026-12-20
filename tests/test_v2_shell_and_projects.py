import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from windows_app.viewmodel import OmniHubViewModel
from windows_app.web_server import WebStudioServer


class V2ShellAndProjectsTest(unittest.TestCase):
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

    def test_nav_pages_and_default_project_seed(self) -> None:
        state = self._get_state()
        self.assertEqual(state["active_media_project_id"], "proj_default")
        self.assertTrue(any(p["id"] == "proj_default" for p in state["media_projects"]))

        for page in ("research", "media_studio", "comfyui", "agent_workbench", "task_center", "cloud_models", "ai_services"):
            _, st = self._post_action("set_nav_page", {"page": page})
            self.assertEqual(st["active_nav_page"], page)

    def test_media_project_crud_and_delete_fallback(self) -> None:
        created, st = self._post_action("create_media_project", {"name": "校园青春短剧"})
        self.assertTrue(created["ok"])
        proj_id = created["project"]["id"]
        self.assertEqual(st["active_media_project_id"], proj_id)

        # Upload a valid 1x1 PNG into this project
        png_bytes = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\x00\x00"
            b"\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        up = requests.post(
            f"{self.base}/api/media/upload?filename=hero.png&project_id={proj_id}&category=character",
            data=png_bytes,
            headers={"Content-Type": "image/png"},
            timeout=5,
        )
        self.assertEqual(up.status_code, 200)
        up_data = up.json()
        self.assertTrue(up_data["ok"])
        uploaded_path = up_data["item"]["path"]
        self.assertEqual(up_data["item"]["project_id"], proj_id)

        # Rename project
        renamed, st = self._post_action("rename_media_project", {"project_id": proj_id, "new_name": "校园短剧 EP01"})
        self.assertTrue(renamed["ok"])
        self.assertTrue(any(p["id"] == proj_id and p["name"] == "校园短剧 EP01" for p in st["media_projects"]))

        # Default project cannot be deleted
        del_def, _ = self._post_action("delete_media_project", {"project_id": "proj_default"})
        self.assertFalse(del_def["ok"])

        # Delete custom project moves media back to proj_default
        deleted, st = self._post_action("delete_media_project", {"project_id": proj_id})
        self.assertTrue(deleted["ok"])
        self.assertEqual(st["active_media_project_id"], "proj_default")
        moved_item = next(it for it in st["local_media_items"] if it["path"] == uploaded_path)
        self.assertEqual(moved_item["project_id"], "proj_default")

    def test_media_shared_library_promotion(self) -> None:
        png_bytes = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\x00\x00"
            b"\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        up = requests.post(
            f"{self.base}/api/media/upload?filename=shared_prop.png&project_id=proj_default",
            data=png_bytes,
            headers={"Content-Type": "image/png"},
            timeout=5,
        ).json()
        path = up["item"]["path"]

        updated, st = self._post_action("update_media_meta", {"paths": [path], "project_id": "shared"})
        self.assertTrue(updated["ok"])
        item = next(it for it in st["local_media_items"] if it["path"] == path)
        self.assertEqual(item["project_id"], "shared")

    def test_ai_studio_api_key_masked_in_state(self) -> None:
        secret = "AIzaSyTestExampleSecretKey1234567890"
        res, st = self._post_action("set_ai_studio_api_key", {"api_key": secret})
        self.assertTrue(res["ok"])
        self.assertTrue(st["ai_studio_key_configured"])
        self.assertNotIn(secret, st["ai_studio_api_key_masked"])
        self.assertNotIn("ai_studio_api_key", st)

        _, cleared_st = self._post_action("set_ai_studio_api_key", {"api_key": ""})
        self.assertFalse(cleared_st["ai_studio_key_configured"])

    def test_custom_open_tools_persistence(self) -> None:
        tools = [
            {
                "id": "sd_webui_forge",
                "name": "SD WebUI Forge",
                "template_id": "sd_webui_forge",
                "command": "python launch.py --listen --port 7860",
                "port": 7860,
                "drive_dir": "MyDrive/OmniHub/Tools/SD-WebUI-Forge",
            }
        ]
        res, st = self._post_action("save_custom_open_tools", {"tools": tools})
        self.assertTrue(res["ok"])
        self.assertEqual(len(st["custom_open_tools"]), 1)
        self.assertEqual(st["custom_open_tools"][0]["id"], "sd_webui_forge")

    def test_built_spa_served_with_sky_light_theme(self) -> None:
        r = requests.get(f"{self.base}/", timeout=5)
        self.assertEqual(r.status_code, 200)
        self.assertIn('data-theme="sky-light"', r.text)
        self.assertIn("assets/index-", r.text)


if __name__ == "__main__":
    unittest.main()
