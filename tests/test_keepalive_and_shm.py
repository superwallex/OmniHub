"""Unit tests for Colab keepalive daemon, RFC 6455 WS framing, and /dev/shm Cgroup RAM guard."""

import ast
from collections import namedtuple
import io
import os
import socket
import subprocess
import sys
import threading
import time
from typing import Optional, Tuple
import unittest
from unittest import mock

import colab_bridge
from colab_cli.state import SessionState

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_PY_PATH = os.path.join(REPO_ROOT, "app.py")


def _load_app_helpers():
    with open(APP_PY_PATH, "r", encoding="utf-8") as f:
        source = f.read()
    tree = ast.parse(source, filename=APP_PY_PATH)
    wanted = {
        "_build_ws_masked_text_frame",
        "_build_ws_masked_pong_frame",
        "_recv_ws_exact",
        "_recv_ws_frame",
        "_drain_local_ws_frames",
        "_safe_shm_available_bytes",
    }
    selected = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in wanted
    ]
    mod = ast.Module(body=selected, type_ignores=[])
    ast.fix_missing_locations(mod)
    ns = {
        "os": os,
        "socket": socket,
        "shutil": mock.MagicMock(),
        "Optional": Optional,
        "Tuple": Tuple,
        "LOADED_RUNTIMES": {},
        "_get_system_ram_gb": lambda: (0.0, 0.0),
    }
    exec(compile(mod, APP_PY_PATH, "exec"), ns)
    return ns


class WebSocketFramingTest(unittest.TestCase):
    def test_fragmented_payload_with_0x08_and_0x09_nibbles_not_misread_as_close(self):
        ns = _load_app_helpers()
        s_client, s_server = socket.socketpair()
        self.addCleanup(s_client.close)
        self.addCleanup(s_server.close)

        # Construct a 260-byte unmasked server text frame (opcode=0x1, len=126 extended)
        # whose payload contains 'h' (0x68 & 0x0F == 0x08) and 'i' (0x69 & 0x0F == 0x09) at chunk boundaries.
        payload = b"A" * 50 + b"h" + b"B" * 80 + b"i" + b"C" * 128
        header = bytes([0x81, 126]) + len(payload).to_bytes(2, "big")
        wire = header + payload

        def _trickle():
            s_server.sendall(wire[:54])  # First chunk ends right before 'h' (0x68)
            time.sleep(0.02)
            s_server.sendall(wire[54:135])  # Second chunk starts with 'h' (low nibble 0x08!)
            time.sleep(0.02)
            s_server.sendall(wire[135:])  # Third chunk starts with 'i' (low nibble 0x09!)

        t = threading.Thread(target=_trickle, daemon=True)
        t.start()
        self.assertTrue(ns["_drain_local_ws_frames"](s_client, max_frames=8, poll_timeout=0.5))
        t.join(timeout=1.0)

    def test_ping_echoes_masked_pong_with_payload_and_close_returns_false(self):
        ns = _load_app_helpers()
        s_client, s_server = socket.socketpair()
        self.addCleanup(s_client.close)
        self.addCleanup(s_server.close)

        ping_payload = b"colab-ping-42"
        ping_frame = bytes([0x89, len(ping_payload)]) + ping_payload
        s_server.sendall(ping_frame)

        self.assertTrue(ns["_drain_local_ws_frames"](s_client, max_frames=4, poll_timeout=0.3))

        pong = ns["_recv_ws_frame"](s_server, poll_timeout=0.5)
        self.assertIsNotNone(pong)
        opcode, echoed = pong
        self.assertEqual(opcode, 0x0A)
        self.assertEqual(echoed, ping_payload)

        # Now send an actual RFC 6455 Close frame (0x88)
        s_server.sendall(bytes([0x88, 0x02, 0x03, 0xE8]))
        self.assertFalse(ns["_drain_local_ws_frames"](s_client, max_frames=4, poll_timeout=0.3))


class SafeShmCgroupGuardTest(unittest.TestCase):
    def test_blocks_shm_staging_when_cgroup_ram_is_pinned_by_hot_standby(self):
        ns = _load_app_helpers()
        DiskUsage = namedtuple("DiskUsage", ["total", "used", "free"])
        ns["shutil"].disk_usage.return_value = DiskUsage(88 * 1024**3, 0, 88 * 1024**3)
        # Simulate G4 (176GB total) with MiniMax-H3 Tier-1 pinning ~146GB, leaving only 30GB MemAvailable
        ns["_get_system_ram_gb"] = lambda: (176.0, 30.0)
        ns["LOADED_RUNTIMES"] = {"minimax_h3": {"mode_label": "MiniMax-H3 · 双主干内存热备"}}

        with mock.patch("os.path.exists", return_value=True):
            self.assertEqual(ns["_safe_shm_available_bytes"](reserve_ram_gb=34.0), 0)

    def test_allows_shm_staging_when_system_ram_is_plentiful(self):
        ns = _load_app_helpers()
        DiskUsage = namedtuple("DiskUsage", ["total", "used", "free"])
        ns["shutil"].disk_usage.return_value = DiskUsage(88 * 1024**3, 8 * 1024**3, 80 * 1024**3)
        ns["_get_system_ram_gb"] = lambda: (176.0, 150.0)
        ns["LOADED_RUNTIMES"] = {}

        with mock.patch("os.path.exists", return_value=True):
            avail = ns["_safe_shm_available_bytes"](reserve_ram_gb=34.0)
            self.assertEqual(avail, 80 * 1024**3)


class ColabBridgeKeepaliveTest(unittest.TestCase):
    def test_quiet_colab_cli_keeps_stdout_clean(self):
        fake_out = io.StringIO()
        fake_err = io.StringIO()
        with mock.patch.object(sys, "stdout", fake_out), mock.patch.object(sys, "stderr", fake_err):
            with colab_bridge._quiet_colab_cli():
                print("[colab] Pruned 1 stale local session(s).")
            print('{"ok": true}')
        self.assertEqual(fake_out.getvalue().strip(), '{"ok": true}')
        self.assertIn("Pruned 1 stale", fake_err.getvalue())

    def test_resolve_remote_kernel_never_deletes_other_kernels_and_detects_401(self):
        sess = SessionState(
            name="omnihub",
            token="tok_abc",
            url="https://8080-gpu-test.prod.r.colab.dev",
            endpoint="m-s-test",
            kernel_id="kid-main",
            session_id="sid-fixed",
        )
        fake_resp = mock.MagicMock()
        fake_resp.status_code = 200
        fake_resp.text = '[{"id":"kid-other"},{"id":"kid-main"}]'
        fake_resp.json.return_value = [{"id": "kid-other"}, {"id": "kid-main"}]

        with mock.patch("colab_bridge.requests.get", return_value=fake_resp) as m_get, \
             mock.patch("colab_bridge.requests.delete") as m_del, \
             mock.patch.object(colab_bridge.state.store, "add"):
            kid = colab_bridge._resolve_or_start_remote_kernel(sess)
            self.assertEqual(kid, "kid-main")
            m_del.assert_not_called()
            _, kwargs = m_get.call_args
            self.assertEqual(kwargs["params"]["colab-runtime-proxy-token"], "tok_abc")
            self.assertEqual(kwargs["params"]["authuser"], "0")

        expired_resp = mock.MagicMock(status_code=401, text="")
        with mock.patch("colab_bridge.requests.get", return_value=expired_resp):
            with self.assertRaises(colab_bridge._ProxyAuthExpiredError):
                colab_bridge._resolve_or_start_remote_kernel(sess)

    def test_open_colab_proxy_ws_includes_token_query_and_headers(self):
        sess = SessionState(
            name="omnihub",
            token="proxy_tok_123",
            url="https://8080-gpu-test.prod.r.colab.dev/",
            endpoint="m-s-test",
            kernel_id="kid-1",
            session_id="sid-1",
        )
        with mock.patch("colab_bridge.websocket.create_connection") as m_ws:
            colab_bridge._open_colab_proxy_ws(sess, "kid-1", timeout_s=9.0)
            args, kwargs = m_ws.call_args
            ws_url = args[0]
            self.assertTrue(ws_url.startswith("wss://8080-gpu-test.prod.r.colab.dev/api/kernels/kid-1/channels?"))
            self.assertIn("colab-runtime-proxy-token=proxy_tok_123", ws_url)
            self.assertIn("token=proxy_tok_123", ws_url)
            self.assertIn("authuser=0", ws_url)
            self.assertIn("session_id=sid-1", ws_url)
            self.assertIn("X-Colab-Runtime-Proxy-Token: proxy_tok_123", kwargs["header"])

    def test_keepalive_daemon_exits_promptly_when_parent_stdin_closes(self):
        code = (
            "import time, unittest.mock as m, colab_bridge;"
            "m.patch('colab_bridge._has_valid_token', return_value=True).start();"
            "m.patch('colab_bridge._sync_and_adopt_sessions', return_value=({}, [])).start();"
            "info = type('I', (), {'paid_compute_units_balance': 100.0, 'consumption_rate_hourly': 0.0, 'assignments_count': 0})();"
            "m.patch.object(colab_bridge.state, '_client', type('C', (), {'get_consumption_user_info': lambda self: info})());"
            "colab_bridge.cmd_keepalive_daemon()"
        )
        proc = subprocess.Popen(
            [sys.executable, "-c", code],
            cwd=REPO_ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        first_line = proc.stdout.readline().strip()
        self.assertTrue(first_line.startswith("KEEPALIVE_JSON:"), msg=first_line)
        # Close parent stdin pipe -> daemon must exit immediately without hanging for 6s+
        t0 = time.time()
        proc.stdin.close()
        rc = proc.wait(timeout=2.5)
        proc.stdout.close()
        proc.stderr.close()
        self.assertEqual(rc, 0)
        self.assertLess(time.time() - t0, 2.0)


def _fake_assignment(endpoint: str, accel, shape=None, token: str = "tok_x", url: str = "https://8080-gpu.prod.r.colab.dev"):
    from datetime import datetime, timedelta, timezone
    from colab_cli.client import Shape
    sh = shape if shape is not None else Shape.STANDARD
    proxy = mock.MagicMock()
    proxy.token = token
    proxy.url = url
    proxy.expires_at.return_value = datetime.now(timezone.utc) + timedelta(seconds=3600)
    a = mock.MagicMock()
    a.endpoint = endpoint
    a.accelerator = accel
    a.machine_shape = sh
    a.runtime_proxy_info = proxy
    return a


class HighTierAllocationReconciliationTest(unittest.TestCase):
    def test_allocate_recovers_background_g4_when_post_assign_times_out(self):
        import requests as req_pkg
        from colab_cli.client import Accelerator, Shape

        bg_g4 = _fake_assignment("gpu-g4-s-use5a1-orphan1", Accelerator.G4, Shape.STANDARD, token="tok_g4")
        fake_client = mock.MagicMock()
        fake_client.assign.side_effect = req_pkg.exceptions.ReadTimeout("Gateway read timed out")
        fake_client.list_assignments.return_value = [bg_g4]

        with mock.patch.object(colab_bridge.state, "_client", fake_client), \
             mock.patch.object(colab_bridge.state.store, "add") as m_add:
            sess = colab_bridge._allocate_fresh_session("omnihub", "G4")
            self.assertEqual(sess.endpoint, "gpu-g4-s-use5a1-orphan1")
            self.assertEqual(sess.accelerator, "G4")
            self.assertEqual(sess.token, "tok_g4")
            self.assertEqual(fake_client.assign.call_count, 1)
            m_add.assert_called_once()

    def test_allocate_switches_shape_on_503_and_reports_clear_capacity_message(self):
        from colab_cli.client import Accelerator, ColabRequestError, Shape

        resp_503 = mock.MagicMock(status_code=503, reason="Service Unavailable")
        err_503 = ColabRequestError("503 Service Unavailable", None, resp_503)

        fake_client = mock.MagicMock()
        fake_client.assign.side_effect = [err_503, err_503, err_503]
        fake_client.list_assignments.return_value = []

        with mock.patch.object(colab_bridge.state, "_client", fake_client), \
             mock.patch("colab_bridge.time.sleep"):
            with self.assertRaises(RuntimeError) as ctx:
                colab_bridge._allocate_fresh_session("omnihub", "H100")

        self.assertIn("算力池库存不足", str(ctx.exception))
        self.assertIn("HTTP 503", str(ctx.exception))
        shapes_tried = [call.kwargs.get("shape") for call in fake_client.assign.call_args_list]
        self.assertEqual(shapes_tried, [None, Shape.HIGH_RAM, None])

    def test_allocate_single_attempt_rotates_shape_by_offset_and_falls_back_on_400(self):
        from colab_cli.client import ColabRequestError, Shape

        resp_503 = mock.MagicMock(status_code=503, reason="Service Unavailable")
        err_503 = ColabRequestError("503 Service Unavailable", None, resp_503)
        resp_400 = mock.MagicMock(status_code=400, reason="Bad Request")
        err_400 = ColabRequestError("400 Bad Request", None, resp_400)

        fake_client = mock.MagicMock()
        fake_client.assign.side_effect = [err_503, err_400, err_503]
        fake_client.list_assignments.return_value = []

        with mock.patch.object(colab_bridge.state, "_client", fake_client), \
             mock.patch("colab_bridge.time.sleep"):
            with self.assertRaises(RuntimeError) as ctx1:
                colab_bridge._allocate_fresh_session("omnihub", "G4", max_attempts=1, shape_offset=1)
            self.assertIn("本轮申请未分到机器", str(ctx1.exception))

            with self.assertRaises(RuntimeError):
                colab_bridge._allocate_fresh_session("omnihub", "H100", max_attempts=1, shape_offset=1)

        shapes_tried = [call.kwargs.get("shape") for call in fake_client.assign.call_args_list]
        self.assertEqual(shapes_tried, [Shape.HIGH_RAM, Shape.HIGH_RAM, None])

    def test_cmd_wake_adopts_untracked_g4_and_unassigns_old_a100(self):
        from colab_cli.client import Accelerator, Shape

        s_a100 = SessionState(
            name="omnihub",
            token="tok_a100",
            url="https://8080-a100.prod.r.colab.dev",
            endpoint="gpu-a100-hm-1",
            accelerator="A100",
        )
        a_a100 = _fake_assignment("gpu-a100-hm-1", Accelerator.A100, Shape.HIGH_RAM, token="tok_a100")
        a_g4_orphan = _fake_assignment("gpu-g4-s-orphan", Accelerator.G4, Shape.STANDARD, token="tok_g4")

        fake_client = mock.MagicMock()
        fake_client.list_assignments.return_value = [a_g4_orphan]
        stop_after_reconcile = RuntimeError("STOP_BEFORE_UPLOAD")

        with mock.patch("colab_bridge._has_valid_token", return_value=True), \
             mock.patch.dict(os.environ, {"OMNIHUB_ADMIN_PASSWORD": "pw_" + "x" * 28}), \
             mock.patch("colab_bridge._safe_sync_sessions", return_value=({"omnihub": s_a100}, [a_a100, a_g4_orphan])), \
             mock.patch("colab_bridge._wait_for_runtime_ready", return_value=True), \
             mock.patch("colab_bridge._allocate_fresh_session") as m_alloc, \
             mock.patch("colab_bridge.ContentsClient", side_effect=stop_after_reconcile), \
             mock.patch.object(colab_bridge.state, "_client", fake_client), \
             mock.patch.object(colab_bridge.state.store, "add") as m_add:
            out_buf = io.StringIO()
            with mock.patch.object(sys, "stdout", out_buf):
                colab_bridge.cmd_wake("G4", APP_PY_PATH)

        m_alloc.assert_not_called()
        fake_client.unassign.assert_called_once_with("gpu-a100-hm-1")
        saved_sess = m_add.call_args[0][0]
        self.assertEqual(saved_sess.endpoint, "gpu-g4-s-orphan")
        self.assertEqual(saved_sess.accelerator, "G4")

    def test_cmd_wake_unassigns_all_orphans_before_allocating_g4(self):
        from colab_cli.client import Accelerator, Shape

        s_a100 = SessionState(
            name="omnihub",
            token="tok_a100",
            url="https://8080-a100.prod.r.colab.dev",
            endpoint="gpu-a100-hm-1",
            accelerator="A100",
        )
        a_a100 = _fake_assignment("gpu-a100-hm-1", Accelerator.A100, Shape.HIGH_RAM)
        a_l4_orphan = _fake_assignment("gpu-l4-s-orphan", Accelerator.L4, Shape.STANDARD)

        fake_client = mock.MagicMock()
        fake_client.list_assignments.return_value = []
        stop_at_alloc = RuntimeError("REACHED_FRESH_ALLOC")

        with mock.patch("colab_bridge._has_valid_token", return_value=True), \
             mock.patch.dict(os.environ, {"OMNIHUB_ADMIN_PASSWORD": "pw_" + "x" * 28}), \
             mock.patch("colab_bridge._safe_sync_sessions", return_value=({"omnihub": s_a100}, [a_a100, a_l4_orphan])), \
             mock.patch("colab_bridge._allocate_fresh_session", side_effect=stop_at_alloc) as m_alloc, \
             mock.patch.object(colab_bridge.state, "prune_session"), \
             mock.patch.object(colab_bridge.state, "_client", fake_client):
            out_buf = io.StringIO()
            with mock.patch.object(sys, "stdout", out_buf):
                colab_bridge.cmd_wake("G4", APP_PY_PATH)

        m_alloc.assert_called_once_with("omnihub", "G4")
        unassigned = [c.args[0] for c in fake_client.unassign.call_args_list]
        self.assertEqual(set(unassigned), {"gpu-a100-hm-1", "gpu-l4-s-orphan"})
        self.assertEqual(len(unassigned), 2)

    def test_boot_code_tolerates_apt_update_exit_100_when_installing_nginx(self):
        import inspect

        src = inspect.getsource(colab_bridge._deploy_and_boot_on_session)
        self.assertNotIn('subprocess.run(["apt-get", "update", "-qq"], check=True)', src)
        self.assertIn("DPkg::Lock::Timeout=60", src)
        self.assertIn("--allow-releaseinfo-change", src)
        ast.parse(src.lstrip())


def _load_minimax_h3_image_helpers(tmp_root: str):
    import json
    import re
    import shutil
    from typing import Any, Dict, List, Optional, Tuple

    with open(APP_PY_PATH, "r", encoding="utf-8") as f:
        source = f.read()
    tree = ast.parse(source, filename=APP_PY_PATH)
    wanted_assigns = {
        "MINIMAX_H3_BF16_FILES",
        "MINIMAX_H3_REF2VA_BF16_FILES",
        "MODEL_CATALOG",
        "MINIMAX_H3_IMAGE_FILES",
        "BUILTIN_MODEL_IDS",
        "MINIMAX_H3_IMAGE_CONFIG_PATTERNS",
        "MINIMAX_H3_IMAGE_REQUIRED_CONFIG_MARKERS",
    }
    wanted_funcs = {
        "_normalize_builtin_model_alias",
        "_normalize_hf_repo_and_pattern",
        "inspect_and_resolve_hf_repo",
        "_get_model_dirs",
        "_find_existing_model_file",
        "prepare_minimax_h3_image_assembled_dir",
        "run_minimax_h3_image_inference",
    }
    selected = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id in wanted_assigns for t in node.targets):
                selected.append(node)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id in wanted_assigns:
            selected.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name in wanted_funcs:
            selected.append(node)

    mod = ast.Module(body=selected, type_ignores=[])
    ast.fix_missing_locations(mod)

    class _FakeOOMError(RuntimeError):
        pass

    class _FakeGenerator:
        def __init__(self, device="cpu"):
            self.device = device
            self.seed = None

        def manual_seed(self, s):
            self.seed = s
            return self

    fake_torch = mock.MagicMock()
    fake_torch.Generator = _FakeGenerator
    fake_torch.cuda.OutOfMemoryError = _FakeOOMError

    ns = {
        "os": os,
        "re": re,
        "json": json,
        "shutil": shutil,
        "Any": Any,
        "Dict": Dict,
        "List": List,
        "Optional": Optional,
        "Tuple": Tuple,
        "torch": fake_torch,
        "DRIVE_MOUNTED": False,
        "MODEL_BASE_ROOT": os.path.join(tmp_root, "drive_models"),
        "LEGACY_DRIVE_MODEL_ROOTS": [],
        "_safe_shm_available_bytes": lambda reserve_ram_gb=34.0: 0,
        "_stage_model_files_to_local_nvme": lambda mid, paths, rels, lbl: paths,
        "_reclaim_transient_gpu_memory": mock.MagicMock(),
    }
    exec(compile(mod, APP_PY_PATH, "exec"), ns)
    return ns, _FakeOOMError


class MiniMaxH3ImageEngineTest(unittest.TestCase):
    def test_catalog_and_custom_import_resolution_excludes_sglang_duplicates(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            ns, _ = _load_minimax_h3_image_helpers(tmp)
            spec = ns["MODEL_CATALOG"]["minimax_h3_image"]
            files = [fn for fn, _ in spec["files"]]
            self.assertEqual(len(files), 27)
            self.assertTrue(all(not fn.startswith("transformer/model-") for fn in files))
            self.assertNotIn("vae/diffusion_pytorch_model.safetensors", files)
            self.assertIn("transformer_diffusers/diffusion_pytorch_model-00001-of-00012.safetensors", files)
            self.assertIn("vae_diffusers/diffusion_pytorch_model.safetensors", files)

            resolved_img = ns["inspect_and_resolve_hf_repo"]("https://huggingface.co/MiniMaxAI/MiniMax-H3-Image")
            self.assertEqual(resolved_img["modality"], "image")
            self.assertEqual(resolved_img["pipeline_arch"], "minimax_h3_image")
            self.assertEqual(len(resolved_img["files"]), 27)

            resolved_vid = ns["inspect_and_resolve_hf_repo"]("https://huggingface.co/MiniMaxAI/MiniMax-H3")
            self.assertEqual(resolved_vid["modality"], "video_audio")
            self.assertEqual(resolved_vid["pipeline_arch"], "minimax_h3")

            self.assertEqual(
                ns["_normalize_builtin_model_alias"]("custom_minimaxai_minimax_h3_image"),
                "minimax_h3_image",
            )

    def test_shared_text_encoder_zero_copy_and_local_symlink_assembly(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            ns, _ = _load_minimax_h3_image_helpers(tmp)
            with mock.patch("os.getcwd", return_value=tmp):
                # Populate 14 text_encoder shards ONLY under MiniMax-H3's FL2VA/text_encoder
                h3_drive = os.path.join(tmp, "drive_models", "MiniMaxAI/MiniMax-H3")
                for i in range(1, 15):
                    p = os.path.join(h3_drive, f"FL2VA/text_encoder/model-{i:05d}-of-00014.safetensors")
                    os.makedirs(os.path.dirname(p), exist_ok=True)
                    with open(p, "wb") as wf:
                        wf.write(b"T" * (80 * 1024))

                # Populate 12 transformer_diffusers + 1 vae_diffusers under MiniMax-H3-Image
                img_drive = os.path.join(tmp, "drive_models", "MiniMaxAI/MiniMax-H3-Image")
                for i in range(1, 13):
                    p = os.path.join(
                        img_drive,
                        f"transformer_diffusers/diffusion_pytorch_model-{i:05d}-of-00012.safetensors",
                    )
                    os.makedirs(os.path.dirname(p), exist_ok=True)
                    with open(p, "wb") as wf:
                        wf.write(b"D" * (80 * 1024))
                vae_p = os.path.join(img_drive, "vae_diffusers/diffusion_pytorch_model.safetensors")
                os.makedirs(os.path.dirname(vae_p), exist_ok=True)
                with open(vae_p, "wb") as wf:
                    wf.write(b"V" * (80 * 1024))

                # Pre-populate lightweight config markers so no network call is needed
                assembled_expected = os.path.join(tmp, "models", "_assembled", "minimax_h3_image")
                for marker in ns["MINIMAX_H3_IMAGE_REQUIRED_CONFIG_MARKERS"]:
                    mp = os.path.join(assembled_expected, marker)
                    os.makedirs(os.path.dirname(mp), exist_ok=True)
                    with open(mp, "w", encoding="utf-8") as mf:
                        mf.write("{}")

                # Verify cross-model lookup finds MiniMax-H3's FL2VA/text_encoder shards
                shared_hit = ns["_find_existing_model_file"](
                    "minimax_h3_image", "text_encoder/model-00001-of-00014.safetensors"
                )
                self.assertIsNotNone(shared_hit)
                self.assertIn("MiniMax-H3/FL2VA/text_encoder", shared_hit.replace("\\", "/"))

                def _can_create_symlink() -> bool:
                    probe_src = os.path.join(tmp, "_sym_probe_src")
                    probe_dst = os.path.join(tmp, "_sym_probe_dst")
                    with open(probe_src, "w", encoding="utf-8") as pf:
                        pf.write("ok")
                    try:
                        os.symlink(probe_src, probe_dst)
                        return True
                    except OSError:
                        return False
                    finally:
                        for p in (probe_dst, probe_src):
                            if os.path.lexists(p):
                                os.unlink(p)

                if _can_create_symlink():
                    out_dir = ns["prepare_minimax_h3_image_assembled_dir"](
                        target_id="minimax_h3_image",
                        repo_id="MiniMaxAI/MiniMax-H3-Image",
                        link_weights=True,
                    )
                    self.assertEqual(out_dir, assembled_expected)
                    for fn, _ in ns["MINIMAX_H3_IMAGE_FILES"]:
                        linked = os.path.join(out_dir, fn)
                        self.assertTrue(os.path.islink(linked), f"Expected symlink for {fn}")
                        self.assertTrue(os.path.exists(linked), f"Broken symlink for {fn}")
                else:
                    # Windows without Developer Mode lacks SeCreateSymbolicLinkPrivilege (WinError 1314);
                    # verify exact os.symlink(src, dst) calls while staging hardlinks for existence checks.
                    symlink_calls = {}

                    def _fake_symlink(src, dst):
                        symlink_calls[os.path.normpath(dst)] = os.path.normpath(src)
                        os.link(src, dst)

                    with mock.patch("os.symlink", side_effect=_fake_symlink):
                        out_dir = ns["prepare_minimax_h3_image_assembled_dir"](
                            target_id="minimax_h3_image",
                            repo_id="MiniMaxAI/MiniMax-H3-Image",
                            link_weights=True,
                        )
                    self.assertEqual(out_dir, assembled_expected)
                    for fn, _ in ns["MINIMAX_H3_IMAGE_FILES"]:
                        linked = os.path.normpath(os.path.join(out_dir, fn))
                        self.assertIn(linked, symlink_calls, f"Expected os.symlink call for {fn}")
                        self.assertTrue(os.path.exists(linked), f"Missing staged file for {fn}")

    def test_inference_signature_and_oom_tiling_retry(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            ns, FakeOOM = _load_minimax_h3_image_helpers(tmp)
            calls = []

            class _FakeImg:
                def convert(self, mode):
                    return f"RGB({mode})"

            fake_vae = mock.MagicMock()

            def _pipe_side_effect(**kwargs):
                calls.append(kwargs)
                if len(calls) == 1:
                    raise FakeOOM("CUDA out of memory during 4K decode")
                return ["FINAL_4K_PIL_IMAGE"]

            fake_pipe = mock.MagicMock(side_effect=_pipe_side_effect)
            fake_pipe.vae = fake_vae

            res = ns["run_minimax_h3_image_inference"](
                active_pipe=fake_pipe,
                prompt="Put the cat from <Picture 1> onto <Picture 2>",
                width=4096,
                height=3072,
                seed=12345,
                ref_images=[_FakeImg(), _FakeImg()],
            )
            self.assertEqual(res, "FINAL_4K_PIL_IMAGE")
            self.assertEqual(len(calls), 2)
            fake_vae.enable_tiling.assert_called_once()
            ns["_reclaim_transient_gpu_memory"].assert_called_once()

            first_kw = calls[0]
            self.assertEqual(first_kw["output"], "images")
            self.assertEqual(first_kw["width"], 4096)
            self.assertEqual(first_kw["height"], 3072)
            self.assertEqual(first_kw["generator"].device, "cpu")
            self.assertEqual(first_kw["generator"].seed, 12345)
            self.assertEqual(len(first_kw["image"]), 2)
            self.assertNotIn("num_inference_steps", first_kw)
            self.assertNotIn("guidance_scale", first_kw)
            self.assertNotIn("negative_prompt", first_kw)

    def test_minimax_h3_ref2va_catalog_and_three_way_zero_copy_sharing(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            ns, _ = _load_minimax_h3_image_helpers(tmp)
            self.assertIn("minimax_h3_ref2va", ns["MODEL_CATALOG"])
            spec = ns["MODEL_CATALOG"]["minimax_h3_ref2va"]
            files = [fn for fn, _ in spec["files"]]
            self.assertEqual(len(files), 29)
            self.assertIn("Ref2VA/transformer/model-00001-of-00013.safetensors", files)
            self.assertIn("Ref2VA/video_vae/source/model.safetensors", files)
            self.assertIn("Ref2VA/audio_vae/model.safetensors", files)

            with mock.patch("os.getcwd", return_value=tmp):
                h3_drive = os.path.join(tmp, "drive_models", "MiniMaxAI/MiniMax-H3")
                for rel in (
                    "FL2VA/text_encoder/model-00001-of-00014.safetensors",
                    "FL2VA/video_vae/source/model.safetensors",
                    "FL2VA/audio_vae/model.safetensors",
                ):
                    p = os.path.join(h3_drive, rel)
                    os.makedirs(os.path.dirname(p), exist_ok=True)
                    with open(p, "wb") as wf:
                        wf.write(b"S" * (80 * 1024))

                te_hit = ns["_find_existing_model_file"](
                    "minimax_h3_ref2va", "Ref2VA/text_encoder/model-00001-of-00014.safetensors"
                )
                vvae_hit = ns["_find_existing_model_file"](
                    "minimax_h3_ref2va", "Ref2VA/video_vae/source/model.safetensors"
                )
                avae_hit = ns["_find_existing_model_file"](
                    "minimax_h3_ref2va", "Ref2VA/audio_vae/model.safetensors"
                )
                self.assertIsNotNone(te_hit)
                self.assertIsNotNone(vvae_hit)
                self.assertIsNotNone(avae_hit)
                self.assertIn("FL2VA/text_encoder", te_hit.replace("\\", "/"))
                self.assertIn("FL2VA/video_vae", vvae_hit.replace("\\", "/"))
                self.assertIn("FL2VA/audio_vae", avae_hit.replace("\\", "/"))

            # Verify upload_ref helper extraction from app.py and notebook JSON validity
            import json
            import re
            from pathlib import Path

            tree = ast.parse(Path(APP_PY_PATH).read_text(encoding="utf-8"), filename=APP_PY_PATH)
            wanted = {"_cleanup_old_ref_uploads", "_save_uploaded_ref_bytes", "_resolve_uploaded_ref_path"}
            picked = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
            ref_dir = os.path.join(tmp, "refs")
            ref_ns = {"os": os, "re": re, "time": time, "uuid": __import__("uuid"), "Tuple": Tuple, "Optional": Optional, "REF_UPLOAD_DIR": ref_dir}
            exec(compile(ast.Module(body=picked, type_ignores=[]), APP_PY_PATH, "exec"), ref_ns)
            rid, sname = ref_ns["_save_uploaded_ref_bytes"]("../cat.png", b"\x89PNG\r\n\x1a\n" + b"0" * 16)
            self.assertEqual(sname, "cat.png")
            resolved = ref_ns["_resolve_uploaded_ref_path"](rid)
            self.assertIsNotNone(resolved)
            self.assertIsNone(ref_ns["_resolve_uploaded_ref_path"]("../../etc/passwd"))

            nb_path = Path(REPO_ROOT) / "OmniHub_Server.ipynb"
            nb = json.loads(nb_path.read_text(encoding="utf-8"))
            nb_src = "\n".join("".join(c["source"]) for c in nb["cells"] if c.get("cell_type") == "code")
            self.assertIn("minimax_h3_ref2va", nb_src)
            self.assertIn("/minimax_api/upload_ref", nb_src)


class WindowsKeepaliveDaemonLifecycleTest(unittest.TestCase):
    def test_viewmodel_starts_parses_and_stops_keepalive_daemon(self):
        import json
        from windows_app.viewmodel import OmniHubViewModel

        vm = OmniHubViewModel()
        self.addCleanup(vm.shutdown)
        vm.cli_logged_in = True
        vm.is_connected = True

        gate = threading.Event()
        first_payload = (
            "KEEPALIVE_JSON:"
            + json.dumps({
                "ok": True,
                "logged_in": True,
                "ws_connected": True,
                "paid_balance": 612.5,
                "burn_rate_hourly": 10.05,
                "active_assignments": 1,
            })
            + "\n"
        )

        class _FakeStdout:
            def __init__(self) -> None:
                self._sent = False

            def __iter__(self):
                return self

            def __next__(self) -> str:
                if not self._sent:
                    self._sent = True
                    return first_payload
                gate.wait(timeout=5.0)
                raise StopIteration

            def close(self) -> None:
                gate.set()

        class _FakeStdin:
            def __init__(self) -> None:
                self.closed = False

            def close(self) -> None:
                self.closed = True
                gate.set()

        class _FakeProc:
            def __init__(self) -> None:
                self.stdin = _FakeStdin()
                self.stdout = _FakeStdout()
                self._terminated = False

            def poll(self):
                return 0 if (gate.is_set() or self._terminated) else None

            def wait(self, timeout=None):
                gate.wait(timeout=timeout)
                return 0

            def terminate(self):
                self._terminated = True
                gate.set()

            def kill(self):
                self._terminated = True
                gate.set()

        fake_proc = _FakeProc()

        # Synchronous UI dispatch for deterministic test assertions
        vm._dispatch_ui = lambda fn: fn()

        def _fake_popen(cmd, **kwargs):
            self.assertEqual(cmd[-1], "keepalive_daemon")
            self.assertEqual(kwargs.get("stdin"), subprocess.PIPE)
            self.assertEqual(kwargs.get("stdout"), subprocess.PIPE)
            return fake_proc

        with (
            mock.patch.object(vm, "_resolve_python_for_bridge", return_value=[sys.executable, "colab_bridge.py"]),
            mock.patch("windows_app.viewmodel_services.subprocess.Popen", side_effect=_fake_popen),
        ):
            vm.ensure_keepalive_daemon_running()
            deadline = time.time() + 2.0
            while not vm.keepalive_proxy_ws_connected and time.time() < deadline:
                time.sleep(0.02)

            self.assertTrue(vm.keepalive_proxy_ws_connected)
            self.assertAlmostEqual(vm.official_cu_balance or 0.0, 612.5, places=1)
            self.assertEqual(vm.active_vm_count, 1)

            vm.reset_stale_remote_runtime_state("disconnected")
            self.assertTrue(fake_proc.stdin.closed)
            self.assertFalse(vm.keepalive_proxy_ws_connected)


class PromptEmbedderPatchTest(unittest.TestCase):
    def test_cached_prompt_process_accepts_codecopsd_and_extra_kwargs(self):
        with open(APP_PY_PATH, "r", encoding="utf-8") as f:
            source = f.read()
        tree = ast.parse(source, filename=APP_PY_PATH)
        selected = [
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_enable_high_vram_optimizations"
        ]
        self.assertEqual(len(selected), 1)
        mod = ast.Module(body=selected, type_ignores=[])
        ast.fix_missing_locations(mod)

        class _FakeTensor:
            def __init__(self, data, dtype="bf16", device="cuda"):
                self.data = data
                self.dtype = dtype
                self.device = device

            def is_floating_point(self):
                return self.dtype == "bf16"

            def detach(self):
                return self

            def clone(self):
                return _FakeTensor(self.data, dtype=self.dtype, device=self.device)

            def to(self, device, dtype=None):
                return _FakeTensor(self.data, dtype=dtype or self.dtype, device=device)

        fake_torch = mock.MagicMock()
        fake_torch.long = "long"
        fake_torch.is_tensor = lambda obj: isinstance(obj, _FakeTensor)
        ns = {"time": time, "gc": __import__("gc"), "torch": fake_torch, "Tuple": Tuple}
        exec(compile(mod, APP_PY_PATH, "exec"), ns)

        class MiniMaxH3Unit_PromptEmbedder:
            onload_model_names = ("text_encoder",)

            def __init__(self):
                self.calls = []

            def process(
                self,
                pipe,
                prompt,
                keyframes=None,
                ref_blocks=None,
                height=None,
                width=None,
                text_embedding=None,
                codecopsd_visual_blocks=None,
            ):
                self.calls.append((prompt, ref_blocks, codecopsd_visual_blocks))
                return {
                    "prompt_embeds": _FakeTensor([1.0], dtype="bf16"),
                    "text_token_tags": _FakeTensor([1], dtype="long"),
                    "codecopsd_text_keep": None,
                }

        class MiniMaxH3Pipeline:
            def __init__(self):
                self.device = "cuda"
                self.torch_dtype = "bf16"
                self.vram_management_enabled = False
                self.units = [MiniMaxH3Unit_PromptEmbedder()]
                self.loaded = []

            def load_models_to_device(self, names):
                self.loaded.append(tuple(names))

        pipe = MiniMaxH3Pipeline()
        ns["_enable_high_vram_optimizations"](pipe, total_vram_gb=24.0, preload_vram=False)
        unit = pipe.units[0]

        # 1) Standard prompt + codecopsd_visual_blocks=None (first call computes & caches)
        out1 = unit.process(
            pipe,
            prompt="waterfall",
            keyframes=None,
            ref_blocks=None,
            height=736,
            width=1280,
            text_embedding=None,
            codecopsd_visual_blocks=None,
        )
        self.assertIn("codecopsd_text_keep", out1)
        self.assertEqual(len(unit.calls), 1)

        # 2) Same prompt hits cache without invoking _orig_process again
        out2 = unit.process(
            pipe,
            prompt="waterfall",
            keyframes=None,
            ref_blocks=None,
            height=736,
            width=1280,
            text_embedding=None,
            codecopsd_visual_blocks=None,
        )
        self.assertIn("codecopsd_text_keep", out2)
        self.assertEqual(len(unit.calls), 1)

        # 3) Ref2VA mode passes ref_blocks + codecopsd_visual_blocks=None without TypeError
        out3 = unit.process(
            pipe,
            prompt="waterfall",
            keyframes=None,
            ref_blocks=[{"kind": "image"}],
            height=736,
            width=1280,
            text_embedding=None,
            codecopsd_visual_blocks=None,
        )
        self.assertIn("prompt_embeds", out3)
        self.assertEqual(len(unit.calls), 2)
        self.assertEqual(unit.calls[1][1], [{"kind": "image"}])


if __name__ == "__main__":
    unittest.main()
