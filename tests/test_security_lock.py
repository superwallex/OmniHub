import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from windows_app.security import (
    hash_app_passcode,
    is_dpapi_protected,
    protect_secret_text,
    unprotect_secret_text,
    verify_app_passcode,
    wipe_directory_contents_best_effort,
)
from windows_app.viewmodel import OmniHubViewModel
from windows_app.web_server import WebStudioServer


class SecurityLockTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg_dir = Path(self.tmp.name) / "config"
        self.cfg_dir.mkdir(parents=True, exist_ok=True)
        self.patch_cfg_vm = patch("windows_app.viewmodel.get_app_config_dir", return_value=self.cfg_dir)
        self.patch_cfg_svc = patch("windows_app.viewmodel_services.get_app_config_dir", return_value=self.cfg_dir)
        self.patch_hello_vm = patch(
            "windows_app.viewmodel.check_windows_hello_available",
            return_value=(True, "已就绪（支持本机 PIN / 指纹 / 人脸）"),
        )
        self.patch_cfg_vm.start()
        self.patch_cfg_svc.start()
        self.patch_hello_vm.start()

        self.vm = OmniHubViewModel()
        self.server = WebStudioServer(self.vm, host="127.0.0.1", port=0)
        self.base = self.server.start()

    def tearDown(self) -> None:
        try:
            self.vm.shutdown()
        finally:
            self.server.stop()
            self.patch_hello_vm.stop()
            self.patch_cfg_svc.stop()
            self.patch_cfg_vm.stop()
            self.tmp.cleanup()

    def _get_state(self) -> dict:
        r = requests.get(f"{self.base}/api/state", timeout=5)
        self.assertEqual(r.status_code, 200)
        return r.json()

    def _post_action(self, action: str, payload: dict | None = None) -> tuple[int, dict]:
        r = requests.post(
            f"{self.base}/api/action",
            json={"action": action, "payload": payload or {}},
            timeout=5,
        )
        return r.status_code, r.json()

    def test_dpapi_and_passcode_hashing(self) -> None:
        secret = "AIzaSy_TestSecret_123456"
        protected = protect_secret_text(secret)
        self.assertTrue(is_dpapi_protected(protected))
        self.assertNotIn(secret, protected)
        self.assertEqual(unprotect_secret_text(protected), secret)

        digest = hash_app_passcode("9527")
        self.assertTrue(verify_app_passcode("9527", digest))
        self.assertFalse(verify_app_passcode("0000", digest))
        self.assertFalse(verify_app_passcode("", digest))

        wipe_dir = Path(self.tmp.name) / "webview_cache"
        (wipe_dir / "nested").mkdir(parents=True, exist_ok=True)
        (wipe_dir / "cookies.db").write_text("cookie", encoding="utf-8")
        (wipe_dir / "nested" / "session.txt").write_text("sess", encoding="utf-8")
        wipe_directory_contents_best_effort(wipe_dir)
        self.assertTrue(wipe_dir.exists())
        self.assertEqual(list(wipe_dir.iterdir()), [])

    def test_legacy_plaintext_secret_migrated_to_dpapi(self) -> None:
        self.vm.shutdown()
        self.server.stop()

        settings_file = self.cfg_dir / "settings.json"
        settings_file.write_text(
            json.dumps(
                {
                    "aiStudioApiKey": "AIzaSy_LegacyPlain_9999",
                    "hfToken": "hf_legacy_plain_token",
                    "gmailConfig": {
                        "enabled": True,
                        "smtp_host": "smtp.gmail.com",
                        "smtp_port": 465,
                        "sender_email": "user@example.com",
                        "app_password": "plain-app-password",
                        "recipient_email": "user@example.com",
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        self.vm = OmniHubViewModel()
        self.server = WebStudioServer(self.vm, host="127.0.0.1", port=0)
        self.base = self.server.start()

        self.assertEqual(self.vm.ai_studio_api_key, "AIzaSy_LegacyPlain_9999")
        self.assertEqual(self.vm.hf_token, "hf_legacy_plain_token")
        self.assertEqual(self.vm.gmail_config.app_password, "plain-app-password")

        raw_saved = settings_file.read_text(encoding="utf-8")
        self.assertNotIn("AIzaSy_LegacyPlain_9999", raw_saved)
        self.assertNotIn("hf_legacy_plain_token", raw_saved)
        self.assertNotIn("plain-app-password", raw_saved)
        saved_json = json.loads(raw_saved)
        self.assertTrue(is_dpapi_protected(saved_json["aiStudioApiKey"]))
        self.assertTrue(is_dpapi_protected(saved_json["hfToken"]))
        self.assertTrue(is_dpapi_protected(saved_json["gmailConfig"]["app_password"]))

    def test_default_unlock_method_is_passcode(self) -> None:
        st = self._get_state()
        lock = st["app_lock"]
        self.assertFalse(lock["enabled"])
        self.assertFalse(lock["has_passcode"])
        self.assertFalse(lock["locked"])
        self.assertEqual(lock["unlock_method"], "passcode")
        self.assertEqual(lock["auto_lock_minutes"], 15)

    def test_enable_lock_server_gate_redaction_and_passcode_unlock(self) -> None:
        # Prepare sensitive data first
        self._post_action("set_hf_token", {"token": "hf_secret_abc123"})
        self._post_action("set_ai_studio_api_key", {"api_key": "AIzaSy_MySecretKey_987654"})
        self._post_action(
            "update_gmail_config",
            {
                "enabled": True,
                "sender_email": "me@example.com",
                "app_password": "secret-gmail-pass",
                "recipient_email": "me@example.com",
            },
        )

        hide_calls: list[bool] = []
        self.vm.set_security_callbacks(hide_embeds=lambda: hide_calls.append(True))

        # Enable app lock with passcode
        code, res = self._post_action("configure_app_lock", {"enabled": True, "new_passcode": "4321"})
        self.assertEqual(code, 200)
        self.assertTrue(res["ok"])
        self.assertTrue(res["app_lock"]["enabled"])
        self.assertTrue(res["app_lock"]["has_passcode"])
        self.assertEqual(res["app_lock"]["unlock_method"], "passcode")

        # Lock now
        code, res = self._post_action("lock_app")
        self.assertEqual(code, 200)
        self.assertTrue(res["ok"])
        self.assertTrue(res["app_lock"]["locked"])
        self.assertEqual(len(hide_calls), 1)

        # Verify GET /api/state redacts sensitive fields when locked
        locked_state = self._get_state()
        self.assertTrue(locked_state["app_lock"]["locked"])
        self.assertEqual(locked_state["hf_token"], "")
        self.assertEqual(locked_state["ai_studio_api_key_masked"], "")
        self.assertEqual(locked_state["gmail_config"]["app_password"], "")
        self.assertEqual(locked_state["live_console_lines"], [])
        self.assertEqual(locked_state["colab_server_url"], "")

        # Verify blocked endpoints and actions while locked
        for action_name, payload in (
            ("set_hf_token", {"token": "hacked"}),
            ("add_task", {"name": "hack"}),
            ("set_nav_page", {"page": "settings"}),
        ):
            c, body = self._post_action(action_name, payload)
            self.assertEqual(c, 403, f"{action_name} should return 403 when locked")
            self.assertFalse(body["ok"])

        media_res = requests.get(f"{self.base}/api/media?path=test.png", timeout=5)
        self.assertEqual(media_res.status_code, 403)

        # Wrong passcode fails and stays locked
        code, bad_unlock = self._post_action("unlock_app_passcode", {"passcode": "9999"})
        self.assertEqual(code, 200)
        self.assertFalse(bad_unlock["ok"])
        self.assertTrue(bad_unlock["app_lock"]["locked"])

        # Right passcode unlocks and restores state visibility
        code, good_unlock = self._post_action("unlock_app_passcode", {"passcode": "4321"})
        self.assertEqual(code, 200)
        self.assertTrue(good_unlock["ok"])
        self.assertFalse(good_unlock["app_lock"]["locked"])

        unlocked_state = self._get_state()
        self.assertEqual(unlocked_state["hf_token"], "hf_secret_abc123")
        self.assertEqual(unlocked_state["gmail_config"]["app_password"], "secret-gmail-pass")

    def test_change_and_disable_passcode_requires_current(self) -> None:
        self._post_action("configure_app_lock", {"enabled": True, "new_passcode": "1111"})

        # Change passcode with wrong current fails
        code, res = self._post_action(
            "configure_app_lock",
            {"current_passcode": "wrong", "new_passcode": "2222"},
        )
        self.assertEqual(code, 200)
        self.assertFalse(res["ok"])

        # Change passcode with right current succeeds
        code, res = self._post_action(
            "configure_app_lock",
            {"current_passcode": "1111", "new_passcode": "2222"},
        )
        self.assertEqual(code, 200)
        self.assertTrue(res["ok"])

        # Disable with wrong passcode fails
        code, res = self._post_action("configure_app_lock", {"enabled": False, "current_passcode": "1111"})
        self.assertEqual(code, 200)
        self.assertFalse(res["ok"])

        # Disable with new passcode succeeds
        code, res = self._post_action("configure_app_lock", {"enabled": False, "current_passcode": "2222"})
        self.assertEqual(code, 200)
        self.assertTrue(res["ok"])
        self.assertFalse(res["app_lock"]["enabled"])

    def test_windows_hello_unlock_flow(self) -> None:
        self._post_action(
            "configure_app_lock",
            {"enabled": True, "new_passcode": "5566", "unlock_method": "windows_hello"},
        )
        st = self._get_state()
        self.assertEqual(st["app_lock"]["unlock_method"], "windows_hello")

        self._post_action("lock_app")
        with patch("windows_app.viewmodel.verify_with_windows_hello", return_value=(False, "用户已取消验证。")):
            c, res = self._post_action("unlock_app_hello")
            self.assertEqual(c, 200)
            self.assertFalse(res["ok"])
            self.assertTrue(res["app_lock"]["locked"])

        with patch("windows_app.viewmodel.verify_with_windows_hello", return_value=(True, "Windows Hello 验证通过。")):
            c, res = self._post_action("unlock_app_hello")
            self.assertEqual(c, 200)
            self.assertTrue(res["ok"])
            self.assertFalse(res["app_lock"]["locked"])

    def test_clean_wipe_logout_clears_secrets_and_calls_webview_wipe(self) -> None:
        self._post_action("set_hf_token", {"token": "hf_will_be_wiped"})
        self._post_action("set_ai_studio_api_key", {"api_key": "AIzaSy_WillBeWiped_123"})

        wipe_calls: list[bool] = []
        self.vm.set_security_callbacks(wipe_webviews=lambda: wipe_calls.append(True))

        with patch.object(self.vm, "_run_bridge_json", return_value=(True, {})):
            code, res = self._post_action("logout_account", {"clear_local_data": True})
            self.assertEqual(code, 200)
            self.assertTrue(res["ok"])
            deadline = time.time() + 3.0
            while time.time() < deadline:
                if wipe_calls and self.vm.hf_token == "" and self.vm.ai_studio_api_key == "":
                    break
                time.sleep(0.05)

        self.assertEqual(len(wipe_calls), 1)
        self.assertEqual(self.vm.hf_token, "")
        self.assertEqual(self.vm.ai_studio_api_key, "")
        self.assertFalse(self.vm.cli_logged_in)

    def test_pure_windows_hello_without_passcode(self) -> None:
        code, res = self._post_action(
            "configure_app_lock",
            {"enabled": True, "unlock_method": "windows_hello"},
        )
        self.assertEqual(code, 200)
        self.assertTrue(res["ok"])
        self.assertTrue(res["app_lock"]["enabled"])
        self.assertFalse(res["app_lock"]["has_passcode"])
        self.assertEqual(res["app_lock"]["unlock_method"], "windows_hello")

        code, res = self._post_action("lock_app")
        self.assertEqual(code, 200)
        self.assertTrue(res["app_lock"]["locked"])

        with patch("windows_app.viewmodel.verify_with_windows_hello", return_value=(True, "OK")):
            c, r = self._post_action("unlock_app_hello")
            self.assertEqual(c, 200)
            self.assertTrue(r["ok"])
            self.assertFalse(r["app_lock"]["locked"])

    def test_reset_passcode_via_hello(self) -> None:
        self._post_action("configure_app_lock", {"enabled": True, "new_passcode": "1234"})

        with patch("windows_app.viewmodel.verify_with_windows_hello", return_value=(False, "已取消")):
            c, res = self._post_action("reset_passcode_via_hello", {"new_passcode": "7788"})
            self.assertEqual(c, 200)
            self.assertFalse(res["ok"])

        with patch("windows_app.viewmodel.verify_with_windows_hello", return_value=(True, "已验证")):
            c, res = self._post_action("reset_passcode_via_hello", {"new_passcode": "7788"})
            self.assertEqual(c, 200)
            self.assertTrue(res["ok"])

        self._post_action("lock_app")
        c_old, r_old = self._post_action("unlock_app_passcode", {"passcode": "1234"})
        self.assertEqual(c_old, 200)
        self.assertFalse(r_old["ok"])
        c_new, r_new = self._post_action("unlock_app_passcode", {"passcode": "7788"})
        self.assertEqual(c_new, 200)
        self.assertTrue(r_new["ok"])

    def test_forgot_passcode_wipe_reset_from_lock_screen(self) -> None:
        self._post_action("set_hf_token", {"token": "hf_forgot_secret"})
        self._post_action("set_ai_studio_api_key", {"api_key": "AIzaSy_Forgot_9999"})
        self._post_action(
            "update_gmail_config",
            {"enabled": True, "app_password": "gmail_secret_forgot", "sender_email": "u@example.com"},
        )
        self._post_action("configure_app_lock", {"enabled": True, "new_passcode": "9876"})
        self._post_action("lock_app")

        wipe_calls: list[bool] = []
        self.vm.set_security_callbacks(wipe_webviews=lambda: wipe_calls.append(True))

        with patch.object(self.vm, "_run_bridge_json", return_value=(True, {})):
            code, res = self._post_action("forgot_passcode_wipe_reset")
            self.assertEqual(code, 200)
            self.assertTrue(res["ok"])
            self.assertFalse(res["app_lock"]["locked"])
            self.assertFalse(res["app_lock"]["enabled"])
            self.assertFalse(res["app_lock"]["has_passcode"])
            deadline = time.time() + 3.0
            while time.time() < deadline:
                if wipe_calls and self.vm.hf_token == "" and self.vm.gmail_config.app_password == "":
                    break
                time.sleep(0.05)

        self.assertEqual(len(wipe_calls), 1)
        self.assertEqual(self.vm.hf_token, "")
        self.assertEqual(self.vm.ai_studio_api_key, "")
        self.assertEqual(self.vm.gmail_config.app_password, "")

    def test_disable_app_lock_via_hello_passes_owner_hwnd(self) -> None:
        self._post_action("configure_app_lock", {"enabled": True, "unlock_method": "windows_hello"})
        self.vm.set_window_control_callbacks(hwnd_provider=lambda: 0x123456)

        with patch("windows_app.viewmodel.verify_with_windows_hello", return_value=(True, "Windows Hello 验证通过")) as m_hello:
            code, res = self._post_action("reset_passcode_via_hello", {"disable_lock": True})
            self.assertEqual(code, 200)
            self.assertTrue(res["ok"])
            self.assertFalse(res["app_lock"]["enabled"])
            self.assertFalse(res["app_lock"]["locked"])
            m_hello.assert_called_once()
            self.assertEqual(m_hello.call_args.kwargs.get("hwnd"), 0x123456)

        saved = json.loads((self.cfg_dir / "settings.json").read_text(encoding="utf-8"))
        self.assertFalse(saved["appLockEnabled"])


if __name__ == "__main__":
    unittest.main()
