import ast
import io
import json
import os
import shutil
import subprocess
import tempfile
import time
import types
import unittest
import zipfile
from contextlib import redirect_stdout
from typing import Any, Dict
from unittest import mock

import colab_bridge

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_PY_PATH = os.path.join(REPO_ROOT, "app.py")


def _load_app_drive_helpers(tmp_root: str):
    with open(APP_PY_PATH, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=APP_PY_PATH)

    wanted_funcs = {
        "_is_drive_mounted_live",
        "_has_rclone_drive_remote",
        "_refresh_drive_mount_state",
        "_flush_drive_file",
        "_persist_generated_output_to_drive",
    }
    selected = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in wanted_funcs:
            selected.append(node)

    mod = ast.Module(body=selected, type_ignores=[])
    ast.fix_missing_locations(mod)

    ns: Dict[str, Any] = {
        "os": os,
        "shutil": shutil,
        "subprocess": subprocess,
        "time": time,
        "Any": Any,
        "Dict": Dict,
        "DRIVE_MOUNTED": False,
        "MODEL_BASE_ROOT": os.path.join(tmp_root, "models"),
        "DEFAULT_OUTPUT_DIR": os.path.join(tmp_root, "outputs"),
        "_RCLONE_DRIVE_PROBE_CACHE": {"mtime": -1.0, "ts": 0.0, "ok": False},
    }
    exec(compile(mod, APP_PY_PATH, "exec"), ns)
    return ns


class ColabBridgeDriveMountTest(unittest.TestCase):
    def test_build_rclone_conf_rejects_public_adc_without_quota_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            tok_file = os.path.join(tmp, "token.json")
            adc_payload = {
                "token": "ya29.test",
                "refresh_token": "1//refresh",
                "token_uri": "https://oauth2.googleapis.com/token",
                "client_id": "764086051850-6qr4p6gpi6hn506pt8ejuq83di341hur.apps.googleusercontent.com",
                "client_secret": "d-secret",
                "scopes": list(colab_bridge.PUBLIC_SCOPES),
                "expiry": "2099-01-01T00:00:00Z",
            }
            with open(tok_file, "w", encoding="utf-8") as f:
                json.dump(adc_payload, f)

            missing_drive_conf = os.path.join(tmp, "missing_drive_rclone.conf")
            self.assertEqual(colab_bridge._build_rclone_drive_conf(tok_file, missing_drive_conf), "")

            custom_payload = {
                **adc_payload,
                "client_id": "1234567890-customapp.apps.googleusercontent.com",
            }
            with open(tok_file, "w", encoding="utf-8") as f:
                json.dump(custom_payload, f)

            conf = colab_bridge._build_rclone_drive_conf(tok_file, missing_drive_conf)
            self.assertIn("[omnihub_gdrive]", conf)
            self.assertIn("1234567890-customapp.apps.googleusercontent.com", conf)

    def test_keyring_fallback_and_logout_cleanup_for_default_token_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            default_tok = os.path.join(tmp, "token.json")
            missing_drive_conf = os.path.join(tmp, "missing_drive_rclone.conf")
            pkce_file = os.path.join(tmp, "pkce_verifier.txt")
            profile_file = os.path.join(tmp, "account_profile.json")
            custom_payload = {
                "token": "ya29.keyring_tok",
                "refresh_token": "1//refresh_kr",
                "token_uri": "https://oauth2.googleapis.com/token",
                "client_id": "1234567890-customapp.apps.googleusercontent.com",
                "client_secret": "d-secret",
                "scopes": list(colab_bridge.PUBLIC_SCOPES),
                "expiry": "2099-01-01T00:00:00Z",
            }
            fake_kr = mock.MagicMock()
            fake_kr.get_password.return_value = json.dumps(custom_payload)

            with (
                mock.patch.object(colab_bridge, "TOKEN_CONFIG_PATH", default_tok),
                mock.patch.object(colab_bridge, "PKCE_VERIFIER_PATH", pkce_file),
                mock.patch.object(colab_bridge, "ACCOUNT_PROFILE_CACHE_PATH", profile_file),
                mock.patch.object(colab_bridge, "keyring", fake_kr),
                mock.patch.object(colab_bridge, "_clear_local_session_store"),
            ):
                # Default token file missing -> falls back to OS keyring
                self.assertTrue(colab_bridge._has_valid_token())
                conf = colab_bridge._build_rclone_drive_conf(default_tok, missing_drive_conf)
                self.assertIn("[omnihub_gdrive]", conf)
                self.assertIn("1//refresh_kr", conf)

                # Logout deletes both files and keyring entry
                with redirect_stdout(io.StringIO()):
                    colab_bridge.cmd_auth_logout()
                fake_kr.delete_password.assert_called_once_with(
                    colab_bridge.KEYRING_SERVICE_NAME,
                    colab_bridge.KEYRING_USERNAME,
                )

    def test_parse_and_build_drive_rclone_conf_formats_and_guards(self):
        # 1. Bare JSON token
        bare_json = json.dumps({"access_token": "ya29.abc", "refresh_token": "1//ref_bare"})
        conf1, mode1 = colab_bridge._parse_and_build_drive_rclone_conf(bare_json)
        self.assertEqual(mode1, "rclone_token")
        self.assertIn("[omnihub_gdrive]", conf1)
        self.assertIn("1//ref_bare", conf1)

        # 2. Full `rclone authorize "drive"` terminal output with arrows
        rclone_cli_out = (
            "Paste the following into your remote machine --->\n"
            '{"access_token":"ya29.cli","token_type":"Bearer","refresh_token":"1//ref_cli"}\n'
            "<---End paste\n"
        )
        conf2, mode2 = colab_bridge._parse_and_build_drive_rclone_conf(
            rclone_cli_out,
            client_id="123456-myclient.apps.googleusercontent.com",
            client_secret="GOCSPX-secret",
        )
        self.assertEqual(mode2, "custom_oauth")
        self.assertIn("client_id = 123456-myclient.apps.googleusercontent.com", conf2)
        self.assertIn("1//ref_cli", conf2)

        # 3. INI rclone.conf with custom section name
        ini_text = (
            "[my_20tb_drive]\n"
            "type = drive\n"
            "client_id = 999888-custom.apps.googleusercontent.com\n"
            "client_secret = sec123\n"
            "scope = drive\n"
            'token = {"access_token":"ya29.ini","refresh_token":"1//ref_ini"}\n'
        )
        conf3, mode3 = colab_bridge._parse_and_build_drive_rclone_conf(ini_text)
        self.assertEqual(mode3, "custom_oauth")
        self.assertIn("[omnihub_gdrive]", conf3)
        self.assertIn("1//ref_ini", conf3)

        # 4. Rejects public ADC client_id and invalid empty input
        with self.assertRaises(ValueError):
            colab_bridge._parse_and_build_drive_rclone_conf(
                bare_json,
                client_id="764086051850-abc.apps.googleusercontent.com",
            )
        with self.assertRaises(ValueError):
            colab_bridge._parse_and_build_drive_rclone_conf("not-a-valid-token")

    def test_decoupled_drive_conf_priority_status_and_clear(self):
        with tempfile.TemporaryDirectory() as tmp:
            drive_conf = os.path.join(tmp, "drive_rclone.conf")
            tok_file = os.path.join(tmp, "token.json")
            with open(tok_file, "w", encoding="utf-8") as f:
                json.dump({"client_id": "764086051850-pub.apps.googleusercontent.com"}, f)

            # Without drive_rclone.conf and with public ADC token -> empty
            self.assertEqual(colab_bridge._build_rclone_drive_conf(tok_file, drive_conf), "")

            # Save decoupled drive_rclone.conf -> takes priority over public ADC token.json
            conf_text, _ = colab_bridge._parse_and_build_drive_rclone_conf(
                json.dumps({"access_token": "ya29.x", "refresh_token": "1//secret_refresh_token"}),
                client_id="5544332211-myoauthapp.apps.googleusercontent.com",
                client_secret="GOCSPX-very-secret",
            )
            colab_bridge._write_drive_rclone_conf(conf_text, drive_conf)

            built = colab_bridge._build_rclone_drive_conf(tok_file, drive_conf)
            self.assertIn("5544332211-myoauthapp.apps.googleusercontent.com", built)

            status = colab_bridge._get_drive_status_dict(drive_conf)
            self.assertTrue(status["configured"])
            self.assertEqual(status["mode"], "custom_oauth")
            self.assertEqual(status["target_root"], "MyDrive/OmniHub")
            serialized = json.dumps(status)
            self.assertNotIn("1//secret_refresh_token", serialized)
            self.assertNotIn("GOCSPX-very-secret", serialized)

            with redirect_stdout(io.StringIO()):
                colab_bridge.cmd_drive_clear(drive_conf)
            self.assertFalse(os.path.exists(drive_conf))
            self.assertFalse(colab_bridge._get_drive_status_dict(drive_conf)["configured"])

    def test_ensure_local_rclone_binary_extracts_from_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = os.path.join(tmp, "bin")
            zip_buf = io.BytesIO()
            _, exe_name, _, _ = colab_bridge._resolve_rclone_zip_name()
            with zipfile.ZipFile(zip_buf, "w") as zf:
                zf.writestr(f"rclone-v1.76.0-test/{exe_name}", b"FAKE_RCLONE_BIN" * 10)
            zip_bytes = zip_buf.getvalue()

            class FakeResp:
                status_code = 200

                def iter_content(self, chunk_size=1024):
                    yield zip_bytes

            with (
                mock.patch("shutil.which", return_value=None),
                mock.patch("requests.get", return_value=FakeResp()),
            ):
                exe_path = colab_bridge._ensure_local_rclone_binary(bin_dir=bin_dir)

            self.assertTrue(os.path.isfile(exe_path))
            self.assertEqual(os.path.basename(exe_path), exe_name)
            with open(exe_path, "rb") as rf:
                self.assertTrue(rf.read().startswith(b"FAKE_RCLONE_BIN"))

    def test_cmd_drive_quick_authorize_captures_stdout_and_saves_conf(self):
        with tempfile.TemporaryDirectory() as tmp:
            drive_conf = os.path.join(tmp, "drive_rclone.conf")
            bin_dir = os.path.join(tmp, "bin")
            fake_out = (
                "Paste the following into your remote machine --->\n"
                '{"access_token":"ya29.quick","token_type":"Bearer","refresh_token":"1//quick_refresh_secret"}\n'
                "<---End paste\n"
            )
            fake_proc = mock.MagicMock()
            fake_proc.returncode = 0
            fake_proc.communicate.return_value = (fake_out, "")

            stdout_capture = io.StringIO()
            with (
                mock.patch.object(colab_bridge, "_ensure_local_rclone_binary", return_value="/tmp/rclone"),
                mock.patch("subprocess.Popen", return_value=fake_proc),
                redirect_stdout(stdout_capture),
            ):
                colab_bridge.cmd_drive_quick_authorize(drive_conf_path=drive_conf, bin_dir=bin_dir)

            resp = json.loads(stdout_capture.getvalue().strip())
            self.assertTrue(resp["ok"])
            self.assertTrue(resp["configured"])
            self.assertEqual(resp["mode"], "rclone_token")
            self.assertNotIn("1//quick_refresh_secret", stdout_capture.getvalue())

            with open(drive_conf, "r", encoding="utf-8") as cf:
                saved = cf.read()
            self.assertIn("[omnihub_gdrive]", saved)
            self.assertIn("1//quick_refresh_secret", saved)

    def test_hot_redeploy_boot_code_cleans_ingress_nginx_before_remount_and_checks_early_exit(self):
        import inspect

        src = inspect.getsource(colab_bridge._deploy_and_boot_on_session)
        self.assertIn('["pkill", "-TERM", "-f", "nginx.*omnihub-auth-"]', src)
        self.assertIn('["pkill", "-KILL", "-f", "nginx.*omnihub-auth-"]', src)
        self.assertIn("app_proc.poll() is not None", src)

        clean_pos = src.index('["pkill", "-TERM", "-f", "nginx.*omnihub-auth-"]')
        remount_pos = src.index('"rclone", "mount", "omnihub_gdrive:"')
        self.assertLess(clean_pos, remount_pos)


class AppDrivePersistenceHelpersTest(unittest.TestCase):
    def test_is_drive_mounted_live_distinguishes_mount_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            ns = _load_app_drive_helpers(tmp)

            def fake_isdir(p):
                return p == "/content/drive/MyDrive"

            def fake_exists(p):
                return p in ("/content", "/content/drive/MyDrive")

            # Same st_dev -> unmounted local overlay directory -> False
            with (
                mock.patch("os.path.isdir", side_effect=fake_isdir),
                mock.patch("os.path.exists", side_effect=fake_exists),
                mock.patch("os.stat", side_effect=lambda p: types.SimpleNamespace(st_dev=100)),
            ):
                self.assertFalse(ns["_is_drive_mounted_live"]())

            # Different st_dev -> real FUSE DriveFS mount -> True
            def fake_stat_mounted(p):
                return types.SimpleNamespace(st_dev=200 if p == "/content/drive/MyDrive" else 100)

            with (
                mock.patch("os.path.isdir", side_effect=fake_isdir),
                mock.patch("os.path.exists", side_effect=fake_exists),
                mock.patch("os.stat", side_effect=fake_stat_mounted),
            ):
                self.assertTrue(ns["_is_drive_mounted_live"]())

    def test_rclone_remote_rejects_broken_adc_client_and_syncs_when_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            ns = _load_app_drive_helpers(tmp)
            rc_file = os.path.join(tmp, "rclone.conf")
            with open(rc_file, "w", encoding="utf-8") as f:
                f.write("[omnihub_gdrive]\ntype = drive\nclient_id = 764086051850-abc.apps.googleusercontent.com\n")

            with (
                mock.patch("os.path.expanduser", return_value=rc_file),
                mock.patch("shutil.which", return_value="/usr/local/bin/rclone"),
            ):
                self.assertFalse(ns["_has_rclone_drive_remote"]())

            # Write a custom OAuth client config and verify rclone probe + output copy
            with open(rc_file, "w", encoding="utf-8") as f:
                f.write("[omnihub_gdrive]\ntype = drive\nclient_id = 998877-custom.apps.googleusercontent.com\n")

            local_img = os.path.join(tmp, "outputs", "sample.png")
            os.makedirs(os.path.dirname(local_img), exist_ok=True)
            with open(local_img, "wb") as wf:
                wf.write(b"PNGDATA" * 100)

            ran_cmds = []

            def fake_run(cmd, **kwargs):
                ran_cmds.append(cmd)
                return types.SimpleNamespace(returncode=0, stdout="{}", stderr="")

            with (
                mock.patch("os.path.expanduser", return_value=rc_file),
                mock.patch("shutil.which", return_value="/usr/local/bin/rclone"),
                mock.patch("subprocess.run", side_effect=fake_run),
                mock.patch.dict(ns, {"_is_drive_mounted_live": lambda: False}),
            ):
                self.assertTrue(ns["_has_rclone_drive_remote"]())
                saved = ns["_persist_generated_output_to_drive"](local_img)
                self.assertEqual(saved, local_img)

            self.assertTrue(
                any(
                    cmd[:2] == ["rclone", "copy"]
                    and "omnihub_gdrive:OmniHub/Outputs" in cmd
                    for cmd in ran_cmds
                )
            )

    def test_refresh_drive_mount_state_upgrades_output_dir_and_flushes(self):
        with tempfile.TemporaryDirectory() as tmp:
            ns = _load_app_drive_helpers(tmp)
            fake_drive_outputs = os.path.join(tmp, "mounted_drive_outputs")
            local_video = os.path.join(tmp, "outputs", "clip.mp4")
            os.makedirs(os.path.dirname(local_video), exist_ok=True)
            with open(local_video, "wb") as wf:
                wf.write(b"MP4DATA" * 128)

            flushed = []
            with (
                mock.patch.dict(ns, {"_is_drive_mounted_live": lambda: True}),
                mock.patch("os.makedirs"),
            ):
                self.assertTrue(ns["_refresh_drive_mount_state"]())
                self.assertEqual(ns["DEFAULT_OUTPUT_DIR"], "/content/drive/MyDrive/OmniHub/Outputs")
                self.assertEqual(ns["MODEL_BASE_ROOT"], "/content/drive/MyDrive/OmniHub/Models")

            drive_file = os.path.join(fake_drive_outputs, "clip.mp4")
            os.makedirs(fake_drive_outputs, exist_ok=True)
            shutil.copy2(local_video, drive_file)
            with mock.patch("os.fsync", side_effect=lambda fd: flushed.append(fd)):
                ns["_flush_drive_file"](drive_file)
            self.assertEqual(len(flushed), 1)

    def test_download_model_weights_detects_outdated_remote_fallback(self):
        from windows_app.viewmodel import OmniHubViewModel

        vm = OmniHubViewModel()
        orig_model = vm.selected_model_id
        try:
            vm.is_connected = True
            vm.colab_server_url = "https://mock.gradio.live"
            with mock.patch.object(vm, "_save_setting"):
                vm.select_model("minimax_h3_ref2va")

                fake_resp = types.SimpleNamespace(
                    status_code=200,
                    json=lambda: {"ok": True, "selected_model_id": "minimax_h3"},
                )
                with mock.patch.object(vm, "_admin_request", return_value=fake_resp) as req_mock:
                    vm.download_model_weights()
                    deadline = time.time() + 3.0
                    while vm.is_downloading_weights and time.time() < deadline:
                        time.sleep(0.05)

            self.assertEqual(req_mock.call_count, 1)
            self.assertFalse(vm.is_downloading_weights)
            self.assertIn("安全热更新", vm.status_message)
        finally:
            vm.selected_model_id = orig_model
            vm.shutdown()

    def test_select_same_model_preserves_downloaded_state_and_verify_flag(self):
        from windows_app.viewmodel import OmniHubViewModel

        vm = OmniHubViewModel()
        orig_model = vm.selected_model_id
        try:
            vm.is_connected = True
            vm.colab_server_url = "https://mock.gradio.live"
            with mock.patch.object(vm, "_save_setting"):
                vm.select_model("minimax_h3_ref2va")
                vm._apply_status_response(
                    {
                        "selected_model_id": "minimax_h3_ref2va",
                        "downloaded_count": 29,
                        "total_count": 29,
                        "all_downloaded": True,
                        "total_size_gb": 134.11,
                        "files": [
                            {"name": f"f_{i}.safetensors", "desc": "shard", "exists": True, "size_gb": 4.6}
                            for i in range(29)
                        ],
                    }
                )
                self.assertTrue(vm.all_downloaded)
                self.assertEqual(vm.downloaded_count, 29)

                # Re-selecting the same model must not clear downloaded state
                vm.select_model("minimax_h3_ref2va")
                self.assertTrue(vm.all_downloaded)
                self.assertEqual(vm.downloaded_count, 29)

                # Switching away and back restores cached 29/29 immediately without flashing 0/29
                vm.select_model("qwen3_14b_gguf")
                vm.select_model("minimax_h3_ref2va")
                self.assertTrue(vm.all_downloaded)
                self.assertEqual(vm.downloaded_count, 29)

                # Clicking verify when already downloaded sets is_verifying_weights=True and verify message
                import threading as py_threading

                enter_ev = py_threading.Event()
                release_ev = py_threading.Event()
                fake_done_resp = types.SimpleNamespace(
                    status_code=200,
                    json=lambda: {
                        "ok": True,
                        "selected_model_id": "minimax_h3_ref2va",
                        "is_downloading": False,
                        "all_downloaded": True,
                        "downloaded_count": 29,
                        "total_count": 29,
                    },
                )

                def _slow_admin(*args, **kwargs):
                    enter_ev.set()
                    release_ev.wait(timeout=2.0)
                    return fake_done_resp

                with mock.patch.object(vm, "_admin_request", side_effect=_slow_admin):
                    vm.download_model_weights()
                    self.assertTrue(enter_ev.wait(timeout=1.0))
                    self.assertTrue(vm.is_verifying_weights)
                    self.assertIn("校验", vm.status_message)
                    release_ev.set()
                    deadline = time.time() + 3.0
                    while vm.is_downloading_weights and time.time() < deadline:
                        time.sleep(0.05)
                self.assertFalse(vm.is_verifying_weights)
        finally:
            vm.selected_model_id = orig_model
            vm.shutdown()

    def test_drive_backup_queue_dedups_yields_during_vram_load_and_guards_low_disk(self):
        import queue as py_queue
        import threading as py_threading

        with open(APP_PY_PATH, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=APP_PY_PATH)
        wanted = {"_drive_backup_worker_loop", "_enqueue_drive_backup"}
        nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
        mod = ast.Module(body=nodes, type_ignores=[])
        ast.fix_missing_locations(mod)

        copied = []
        ns = {
            "os": os,
            "shutil": shutil,
            "time": time,
            "queue": py_queue,
            "threading": py_threading,
            "MODEL_DOWNLOAD_STATE": {"is_loading_vram": True, "is_downloading": False},
            "_DRIVE_BACKUP_QUEUE": py_queue.Queue(),
            "_DRIVE_BACKUP_LOCK": py_threading.Lock(),
            "_DRIVE_BACKUP_PENDING": set(),
            "_DRIVE_BACKUP_WORKER_STARTED": False,
            "_DRIVE_BACKUP_CURRENT_FILE": "",
            "_DRIVE_BACKUP_PAUSED_REASON": "",
            "_DRIVE_BACKUP_COMPLETED_COUNT": 0,
            "_DRIVE_BACKUP_TOTAL_COUNT": 0,
            "touch_activity": lambda: None,
            "_async_backup_to_drive": lambda src, dst, fn: copied.append((src, dst, fn)),
        }
        exec(compile(mod, APP_PY_PATH, "exec"), ns)

        with tempfile.TemporaryDirectory() as tmp:
            # Duplicate target should be deduplicated
            ns["_enqueue_drive_backup"]("/tmp/a.bin", tmp, "shard1.safetensors")
            ns["_enqueue_drive_backup"]("/tmp/a.bin", tmp, "shard1.safetensors")
            self.assertEqual(len(ns["_DRIVE_BACKUP_PENDING"]), 1)

            # While is_loading_vram=True, backup yields and does not run
            time.sleep(0.15)
            self.assertEqual(copied, [])

            # Release load lock with plenty of disk -> executes once
            with mock.patch("shutil.disk_usage", return_value=types.SimpleNamespace(free=100 * (1024 ** 3))):
                ns["MODEL_DOWNLOAD_STATE"]["is_loading_vram"] = False
                ns["_DRIVE_BACKUP_QUEUE"].join()
            self.assertEqual(copied, [("/tmp/a.bin", tmp, "shard1.safetensors")])

            # Low disk (<25 GB) skips backup after wait deadline without copying
            copied.clear()
            fake_clock = iter([0.0, 91.0])
            with (
                mock.patch("shutil.disk_usage", return_value=types.SimpleNamespace(free=10 * (1024 ** 3))),
                mock.patch("time.time", side_effect=lambda: next(fake_clock, 95.0)),
            ):
                ns["_enqueue_drive_backup"]("/tmp/b.bin", tmp, "shard2.safetensors")
                ns["_DRIVE_BACKUP_QUEUE"].join()
            self.assertEqual(copied, [])

    def test_colab_bridge_boot_code_contains_rclone_throttling_and_hot_remount(self):
        bridge_path = os.path.join(REPO_ROOT, "colab_bridge.py")
        with open(bridge_path, "r", encoding="utf-8") as bf:
            src = bf.read()
        for expected in (
            "--vfs-read-chunk-size",
            "--tpslimit",
            '"--vfs-cache-mode", "full"',
            '"--vfs-cache-max-size", "40G"',
            "fuse.rclone",
            "rc_updated",
            '"-uz", "/content/drive/MyDrive"',
        ):
            self.assertIn(expected, src)

    def test_find_existing_model_file_prefers_peer_local_nvme_over_self_drive(self):
        from typing import List, Optional, Tuple

        with open(APP_PY_PATH, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=APP_PY_PATH)
        nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_find_existing_model_file"]
        mod = ast.Module(body=nodes, type_ignores=[])
        ast.fix_missing_locations(mod)

        with tempfile.TemporaryDirectory() as tmp:
            nvme_root = os.path.join(tmp, "nvme")
            drive_root = os.path.join(tmp, "drive")
            fl2va_te = os.path.join(nvme_root, "MiniMaxAI", "MiniMax-H3", "FL2VA", "text_encoder", "model-00001-of-00014.safetensors")
            ref2va_drive_te = os.path.join(drive_root, "MiniMaxAI", "MiniMax-H3", "Ref2VA", "text_encoder", "model-00001-of-00014.safetensors")
            for path in (fl2va_te, ref2va_drive_te):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as wf:
                    wf.write(b"X" * (80 * 1024))

            def fake_dirs(mid: str):
                repo_sub = "MiniMaxAI/MiniMax-H3"
                return (
                    "",
                    os.path.join(nvme_root, repo_sub),
                    os.path.join(drive_root, repo_sub),
                )

            ns = {
                "os": os,
                "List": List,
                "Optional": Optional,
                "Tuple": Tuple,
                "MODEL_CATALOG": {
                    "minimax_h3": {"repo_id": "MiniMaxAI/MiniMax-H3", "pipeline_arch": "minimax_h3"},
                    "minimax_h3_ref2va": {"repo_id": "MiniMaxAI/MiniMax-H3", "pipeline_arch": "minimax_h3_ref2va"},
                },
                "_get_model_dirs": fake_dirs,
            }
            exec(compile(mod, APP_PY_PATH, "exec"), ns)
            hit = ns["_find_existing_model_file"]("minimax_h3_ref2va", "Ref2VA/text_encoder/model-00001-of-00014.safetensors")
            self.assertEqual(os.path.normpath(hit), os.path.normpath(fl2va_te))

    def test_stage_model_files_to_local_nvme_supports_hf_fast_fill_and_rclone_parallel_fallback(self):
        from typing import List, Tuple

        with open(APP_PY_PATH, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=APP_PY_PATH)
        wanted = {"_rclone_parallel_stage_from_drive", "_stage_model_files_to_local_nvme"}
        nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
        mod = ast.Module(body=nodes, type_ignores=[])
        ast.fix_missing_locations(mod)

        with tempfile.TemporaryDirectory() as tmp:
            nvme_root = os.path.join(tmp, "nvme", "MiniMaxAI", "MiniMax-H3")
            rel = "Ref2VA/transformer/model-00001-of-00013.safetensors"
            drive_src = "/content/drive/MyDrive/OmniHub/Models/MiniMaxAI/MiniMax-H3/" + rel
            payload = b"WEIGHTS_OK" * 8000
            rclone_cmds = []

            class FakeProc:
                def __init__(self, cmd):
                    rclone_cmds.append(cmd)
                    self.stdout = iter([
                        json.dumps({"stats": {"bytes": len(payload) // 2, "speed": 120 * 1024 * 1024}}) + "\n",
                        json.dumps({"stats": {"bytes": len(payload), "speed": 150 * 1024 * 1024}}) + "\n",
                    ])
                    dst_p = os.path.join(nvme_root, rel)
                    os.makedirs(os.path.dirname(dst_p), exist_ok=True)
                    with open(dst_p, "wb") as wf:
                        wf.write(payload)

                def wait(self):
                    return 0

            # 1) Case A: public HF model succeeds via 8-stream fast_parallel_hf_download and emits real progress_cb
            hf_calls = []

            def fake_hf_dl(repo_id, filename, dest_dir, hf_token="", num_connections=8, progress_cb=None):
                hf_calls.append((repo_id, filename, num_connections))
                if progress_cb:
                    progress_cb(len(payload) // 2, len(payload), 220.0)
                    progress_cb(len(payload), len(payload), 240.0)
                out_f = os.path.join(dest_dir, filename)
                os.makedirs(os.path.dirname(out_f), exist_ok=True)
                with open(out_f, "wb") as wf:
                    wf.write(payload)
                return out_f

            state = {"progress": 0.6, "message": ""}
            ns = {
                "os": os,
                "json": json,
                "shutil": shutil,
                "subprocess": subprocess,
                "time": time,
                "List": List,
                "Tuple": Tuple,
                "MODEL_CATALOG": {"minimax_h3_ref2va": {"repo_id": "MiniMaxAI/MiniMax-H3"}},
                "MODEL_DOWNLOAD_STATE": state,
                "_get_model_dirs": lambda mid: ("", nvme_root, "/content/drive/MyDrive/OmniHub/Models/MiniMaxAI/MiniMax-H3"),
                "_has_rclone_drive_remote": lambda: True,
                "fast_parallel_hf_download": fake_hf_dl,
            }
            exec(compile(mod, APP_PY_PATH, "exec"), ns)
            orig_exists = os.path.exists
            orig_getsize = os.path.getsize
            with (
                mock.patch("shutil.disk_usage", return_value=types.SimpleNamespace(free=120 * (1024 ** 3))),
                mock.patch("os.path.exists", side_effect=lambda p: True if p == drive_src else orig_exists(p)),
                mock.patch("os.path.getsize", side_effect=lambda p: len(payload) if p == drive_src else orig_getsize(p)),
            ):
                out_hf = ns["_stage_model_files_to_local_nvme"](
                    "minimax_h3_ref2va",
                    [drive_src],
                    [rel],
                    "MiniMax-H3 33B DiT 主干",
                    progress_start=0.66,
                    progress_end=0.76,
                )
            self.assertEqual(len(hf_calls), 1)
            self.assertEqual(hf_calls[0], ("MiniMaxAI/MiniMax-H3", rel, 8))
            self.assertEqual(os.path.normpath(out_hf[0]), os.path.normpath(os.path.join(nvme_root, rel)))
            self.assertEqual(state["progress"], 0.76)

            # 2) Case B: when HF is unavailable/private (prefer_hf=False), uses single-batch rclone copy --transfers 4 --files-from
            os.remove(os.path.join(nvme_root, rel))
            state2 = {"progress": 0.6, "message": ""}
            ns["MODEL_DOWNLOAD_STATE"] = state2
            with (
                mock.patch("shutil.disk_usage", return_value=types.SimpleNamespace(free=120 * (1024 ** 3))),
                mock.patch("shutil.which", return_value="/usr/local/bin/rclone"),
                mock.patch("subprocess.Popen", side_effect=lambda cmd, **kw: FakeProc(cmd)),
                mock.patch("os.path.exists", side_effect=lambda p: True if p == drive_src else orig_exists(p)),
                mock.patch("os.path.getsize", side_effect=lambda p: len(payload) if p == drive_src else orig_getsize(p)),
            ):
                out_rc = ns["_stage_model_files_to_local_nvme"](
                    "minimax_h3_ref2va",
                    [drive_src],
                    [rel],
                    "MiniMax-H3 33B DiT 主干",
                    progress_start=0.66,
                    progress_end=0.76,
                    prefer_hf=False,
                )
            self.assertEqual(len(rclone_cmds), 1)
            self.assertEqual(rclone_cmds[0][:3], ["rclone", "copy", "omnihub_gdrive:OmniHub/Models/MiniMaxAI/MiniMax-H3"])
            self.assertIn("--transfers", rclone_cmds[0])
            self.assertEqual(rclone_cmds[0][rclone_cmds[0].index("--transfers") + 1], "4")
            self.assertIn("--files-from", rclone_cmds[0])
            self.assertEqual(os.path.normpath(out_rc[0]), os.path.normpath(os.path.join(nvme_root, rel)))
            self.assertEqual(state2["progress"], 0.76)

    def test_download_prefers_local_nvme_and_respects_drive_backup_toggle(self):
        import queue as py_queue
        import threading
        from windows_app.viewmodel import OmniHubViewModel

        with open(APP_PY_PATH, "r", encoding="utf-8") as f:
            app_src = f.read()
        self.assertIn("DRIVE_BACKUP_MODELS: bool = True", app_src)
        self.assertIn("primary_dl_dir = ram_dir if ram_dir else nvme_dir", app_src)
        self.assertIn("/minimax_api/config_storage_policy", app_src)
        self.assertIn("get_drive_backup_status_dict()", app_src)

        # Verify backend backup queue status dict tracks pending/total/paused/current_file
        tree = ast.parse(app_src, filename=APP_PY_PATH)
        wanted = {"get_drive_backup_status_dict", "_enqueue_drive_backup"}
        nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
        mod = ast.Module(body=nodes, type_ignores=[])
        ast.fix_missing_locations(mod)
        bns: Dict[str, Any] = {
            "os": os,
            "threading": threading,
            "Dict": Dict,
            "Any": Any,
            "_DRIVE_BACKUP_QUEUE": py_queue.Queue(),
            "_DRIVE_BACKUP_LOCK": threading.Lock(),
            "_DRIVE_BACKUP_PENDING": set(),
            "_DRIVE_BACKUP_WORKER_STARTED": True,  # Prevent spawning background worker in unit test
            "_DRIVE_BACKUP_CURRENT_FILE": "",
            "_DRIVE_BACKUP_PAUSED_REASON": "",
            "_DRIVE_BACKUP_COMPLETED_COUNT": 0,
            "_DRIVE_BACKUP_TOTAL_COUNT": 0,
            "_drive_backup_worker_loop": lambda: None,
        }
        exec(compile(mod, APP_PY_PATH, "exec"), bns)
        self.assertEqual(bns["get_drive_backup_status_dict"]()["drive_backup_pending_count"], 0)
        bns["_enqueue_drive_backup"]("/tmp/a.safetensors", "/drive/m", "Ref2VA/transformer/a.safetensors")
        bns["_enqueue_drive_backup"]("/tmp/a.safetensors", "/drive/m", "Ref2VA/transformer/a.safetensors")  # dedup
        bns["_enqueue_drive_backup"]("/tmp/b.safetensors", "/drive/m", "Ref2VA/transformer/b.safetensors")
        st_q = bns["get_drive_backup_status_dict"]()
        self.assertEqual(st_q["drive_backup_pending_count"], 2)
        self.assertEqual(st_q["drive_backup_total_count"], 2)

        vm = OmniHubViewModel()
        orig_backup = vm.drive_backup_models
        try:
            # Verify default when setting absent is True
            with mock.patch.dict(vm._settings, {}, clear=True):
                self.assertTrue(bool(vm._settings.get("driveBackupModels", True)))

            vm.is_connected = True
            vm.colab_server_url = "https://mock.gradio.live"
            with (
                mock.patch.object(vm, "_save_setting") as save_mock,
                mock.patch.object(vm, "sync_storage_policy_to_colab") as sync_mock,
            ):
                vm.set_drive_backup_models(False)
                self.assertFalse(vm.drive_backup_models)
                save_mock.assert_called_with("driveBackupModels", False)
                vm.set_drive_backup_models(True)
                self.assertTrue(vm.drive_backup_models)
                save_mock.assert_called_with("driveBackupModels", True)
                self.assertEqual(sync_mock.call_count, 2)

            vm._apply_status_response(
                {
                    "drive_backup_pending_count": 3,
                    "drive_backup_completed_count": 1,
                    "drive_backup_total_count": 4,
                    "drive_backup_current_file": "Ref2VA/transformer/model-00002-of-00013.safetensors",
                    "drive_backup_paused_reason": "waiting_load",
                },
                update_status_msg=False,
            )
            self.assertEqual(vm.drive_backup_pending_count, 3)
            self.assertEqual(vm.drive_backup_total_count, 4)
            self.assertEqual(vm.drive_backup_paused_reason, "waiting_load")

            vm.reset_stale_remote_runtime_state()
            self.assertEqual(vm.drive_backup_pending_count, 0)
            self.assertEqual(vm.drive_backup_current_file, "")
        finally:
            vm.drive_backup_models = orig_backup
            vm.shutdown()

    def test_disconnect_and_zero_assignments_immediately_clear_active_sessions(self):
        from windows_app.viewmodel import OmniHubViewModel

        vm = OmniHubViewModel()
        try:
            vm.cli_logged_in = True
            vm.is_connected = True
            vm.active_vm_count = 1
            vm.active_sessions = [{"name": "omnihub", "endpoint": "m-s-abc", "accelerator": "G4", "variant": "GPU", "shape": "STANDARD"}]

            # 1) When payload reports active_assignments=0 even without explicit sessions key, active_sessions clears immediately
            vm._apply_official_account_payload({"paid_balance": 679.0, "burn_rate_hourly": 0.0, "active_assignments": 0})
            self.assertEqual(vm.active_vm_count, 0)
            self.assertEqual(vm.active_sessions, [])

            # 2) disconnect_remote_colab clears active_sessions and refreshes immediately when tunnel drops
            vm.active_vm_count = 1
            vm.active_sessions = [{"name": "omnihub", "endpoint": "m-s-abc", "accelerator": "G4", "variant": "GPU", "shape": "STANDARD"}]
            with (
                mock.patch.object(
                    vm,
                    "_run_bridge_json",
                    return_value={"ok": True, "paid_balance": 679.0, "burn_rate_hourly": 0.0, "active_assignments": 0, "sessions": []},
                ),
                mock.patch.object(vm, "set_colab_server_url"),
            ):
                vm.disconnect_remote_colab()
                deadline = time.time() + 3.0
                while vm.is_releasing_colab and time.time() < deadline:
                    time.sleep(0.05)
            self.assertFalse(vm.is_releasing_colab)
            self.assertEqual(vm.active_vm_count, 0)
            self.assertEqual(vm.active_sessions, [])

            # 3) Tunnel drop triggers immediate account usage refresh instead of waiting for periodic tick
            vm.is_connected = True
            vm.active_vm_count = 1
            with mock.patch.object(vm, "refresh_official_colab_account_usage") as ref_mock:
                vm._handle_remote_status_drop("Cloud tunnel expired")
                ref_mock.assert_called_once()
        finally:
            vm.shutdown()

    def test_release_gpu_ignores_inflight_status_and_usage_callbacks(self):
        import threading as py_threading
        from windows_app.viewmodel import OmniHubViewModel

        vm = OmniHubViewModel()
        try:
            with mock.patch.object(vm, "_save_setting"):
                vm.cli_logged_in = True
                vm.set_colab_server_url("https://old-tunnel.gradio.live")
                vm._apply_status_response(
                    {
                        "gpu_name": "NVIDIA A100-SXM4-40GB",
                        "vram_total_gb": 39.0,
                        "ram_total_gb": 89.0,
                        "disk_total_gb": 236.0,
                        "uptime_seconds": 1187,
                    }
                )
                self.assertTrue(vm.is_connected)
                self.assertEqual(vm.uptime_seconds, 1187)

                status_entered = py_threading.Event()
                status_release = py_threading.Event()
                usage_entered = py_threading.Event()
                usage_release = py_threading.Event()

                def _fake_admin(method, url, **kwargs):
                    if url.endswith("/minimax_api/status"):
                        status_entered.set()
                        status_release.wait(timeout=3.0)
                        return types.SimpleNamespace(
                            status_code=200,
                            json=lambda: {
                                "gpu_name": "NVIDIA A100-SXM4-40GB",
                                "vram_total_gb": 39.0,
                                "ram_total_gb": 89.0,
                                "disk_total_gb": 236.0,
                                "uptime_seconds": 1190,
                            },
                        )
                    return types.SimpleNamespace(status_code=200, json=lambda: {"ok": True})

                def _fake_bridge(args, **kwargs):
                    if args == ["auth_status"]:
                        usage_entered.set()
                        usage_release.wait(timeout=3.0)
                        return {
                            "ok": True,
                            "logged_in": True,
                            "paid_balance": 1409.7,
                            "burn_rate_hourly": 11.2,
                            "active_assignments": 1,
                            "sessions": [{"name": "omnihub", "accelerator": "A100"}],
                        }
                    if args == ["stop_all"]:
                        return {
                            "ok": True,
                            "paid_balance": 1409.7,
                            "burn_rate_hourly": 0.0,
                            "active_assignments": 0,
                            "sessions": [],
                            "message": "已彻底释放全部云端实例！当前计费速率: 0.00 CU/小时",
                        }
                    return {"ok": True}

                with (
                    mock.patch.object(vm, "_admin_request", side_effect=_fake_admin) as admin_mock,
                    mock.patch.object(vm, "_run_bridge_json", side_effect=_fake_bridge),
                ):
                    vm.check_colab_status(silent=True)
                    vm.refresh_official_colab_account_usage()
                    self.assertTrue(status_entered.wait(timeout=1.5))
                    self.assertTrue(usage_entered.wait(timeout=1.5))

                    vm.disconnect_remote_colab()
                    # New silent status polls during release must be skipped
                    status_calls_before = sum(
                        1 for c in admin_mock.call_args_list if "/minimax_api/status" in str(c.args[1])
                    )
                    vm.check_colab_status(silent=True)
                    status_calls_after = sum(
                        1 for c in admin_mock.call_args_list if "/minimax_api/status" in str(c.args[1])
                    )
                    self.assertEqual(status_calls_before, status_calls_after)

                    deadline = time.time() + 3.0
                    while vm.is_releasing_colab and time.time() < deadline:
                        time.sleep(0.05)

                    # Release inflight stale callbacks after disconnect already finished
                    status_release.set()
                    usage_release.set()
                    time.sleep(0.2)

                self.assertFalse(vm.is_releasing_colab)
                self.assertFalse(vm.is_connected)
                self.assertEqual(vm.colab_server_url, "")
                self.assertEqual(vm.vram_total_gb, 0.0)
                self.assertEqual(vm.ram_total_gb, 0.0)
                self.assertEqual(vm.disk_total_gb, 0.0)
                self.assertEqual(vm.uptime_seconds, 0)
                self.assertEqual(vm.active_vm_count, 0)
                self.assertEqual(vm.official_burn_rate, 0.0)
                self.assertNotIn("A100", vm.gpu_name)

                # Subsequent fresh connection with a new URL works normally
                vm.set_colab_server_url("https://new-tunnel.gradio.live")
                fresh_resp = types.SimpleNamespace(
                    status_code=200,
                    json=lambda: {"gpu_name": "NVIDIA L4", "vram_total_gb": 24.0, "uptime_seconds": 12},
                )
                with mock.patch.object(vm, "_admin_request", return_value=fresh_resp):
                    vm.check_colab_status(silent=False)
                    deadline = time.time() + 2.0
                    while not vm.is_connected and time.time() < deadline:
                        time.sleep(0.05)
                self.assertTrue(vm.is_connected)
                self.assertEqual(vm.gpu_name, "NVIDIA L4")
                self.assertEqual(vm.uptime_seconds, 12)
        finally:
            vm.shutdown()


if __name__ == "__main__":
    unittest.main()
