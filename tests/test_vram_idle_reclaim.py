"""Unit tests for server-side model idle tracking & client VRAM idle reclaim coordination."""

import ast
import os
import threading
import time
import unittest
from typing import Any, Dict, Optional
from unittest import mock

from windows_app.viewmodel import OmniHubViewModel

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_PY_PATH = os.path.join(REPO_ROOT, "app.py")


def _load_app_idle_helpers():
    with open(APP_PY_PATH, "r", encoding="utf-8") as f:
        source = f.read()
    tree = ast.parse(source, filename=APP_PY_PATH)
    wanted = {
        "touch_activity",
        "touch_model_activity",
        "_is_model_runtime_busy",
        "get_model_idle_seconds",
        "_maybe_reclaim_idle_vram_once",
    }
    selected = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in wanted
    ]
    mod = ast.Module(body=selected, type_ignores=[])
    ast.fix_missing_locations(mod)
    unload_calls = []

    def _fake_unload(model_id=None):
        unload_calls.append(model_id)
        ns["LOADED_RUNTIMES"].clear()
        return True, "ok"

    ns: Dict[str, Any] = {
        "time": time,
        "Optional": Optional,
        "Dict": Dict,
        "Any": Any,
        "LAST_ACTIVE_TIME": 0.0,
        "LAST_MODEL_ACTIVITY_TIME": 0.0,
        "VRAM_POLICY": "exclusive",
        "IDLE_RECLAIM_MINUTES": 15,
        "LOADED_RUNTIMES": {},
        "PIPELINE": None,
        "LLM_BUNDLE": None,
        "MODEL_DOWNLOAD_STATE": {"is_loading_vram": False, "is_downloading": False},
        "GPU_LOCK": threading.Lock(),
        "_ACTIVE_API_STREAMS": 0,
        "JOBS": {},
        "_ping_local_colab_jupyter": lambda force=False: None,
        "unload_model_from_vram_core": _fake_unload,
        "_unload_calls": unload_calls,
    }
    exec(compile(mod, APP_PY_PATH, "exec"), ns)
    return ns


class ServerModelIdleTrackingTest(unittest.TestCase):
    def test_touch_activity_is_isolated_from_model_activity(self) -> None:
        ns = _load_app_idle_helpers()
        ns["LAST_MODEL_ACTIVITY_TIME"] = time.time() - 600.0
        ns["touch_activity"]()
        self.assertGreaterEqual(ns["get_model_idle_seconds"](), 599)

        ns["touch_model_activity"]()
        self.assertLessEqual(ns["get_model_idle_seconds"](), 1)

    def test_busy_states_pin_model_idle_seconds_to_zero(self) -> None:
        ns = _load_app_idle_helpers()
        ns["LAST_MODEL_ACTIVITY_TIME"] = time.time() - 3600.0

        ns["MODEL_DOWNLOAD_STATE"]["is_loading_vram"] = True
        self.assertEqual(ns["get_model_idle_seconds"](), 0)
        ns["MODEL_DOWNLOAD_STATE"]["is_loading_vram"] = False

        ns["_ACTIVE_API_STREAMS"] = 1
        self.assertEqual(ns["get_model_idle_seconds"](), 0)
        ns["_ACTIVE_API_STREAMS"] = 0

        ns["JOBS"]["j1"] = {"status": "running"}
        self.assertEqual(ns["get_model_idle_seconds"](), 0)
        ns["JOBS"]["j1"]["status"] = "completed"

        with ns["GPU_LOCK"]:
            self.assertEqual(ns["get_model_idle_seconds"](), 0)

        self.assertGreaterEqual(ns["get_model_idle_seconds"](), 3599)

    def test_server_reclaim_respects_policy_busy_and_timeout(self) -> None:
        ns = _load_app_idle_helpers()
        ns["LOADED_RUNTIMES"]["minimax_h3"] = {"name": "MiniMax-H3"}
        ns["IDLE_RECLAIM_MINUTES"] = 3
        ns["LAST_MODEL_ACTIVITY_TIME"] = time.time() - 300.0

        # Policy is exclusive -> never reclaim
        ns["VRAM_POLICY"] = "exclusive"
        self.assertFalse(ns["_maybe_reclaim_idle_vram_once"]())

        # Policy is idle_reclaim, but still loading -> never reclaim
        ns["VRAM_POLICY"] = "idle_reclaim"
        ns["MODEL_DOWNLOAD_STATE"]["is_loading_vram"] = True
        self.assertFalse(ns["_maybe_reclaim_idle_vram_once"]())
        ns["MODEL_DOWNLOAD_STATE"]["is_loading_vram"] = False

        # Just finished loading -> touch_model_activity() resets timer -> no reclaim
        ns["touch_model_activity"]()
        self.assertFalse(ns["_maybe_reclaim_idle_vram_once"]())

        # Actually idle past 3 minutes -> reclaims once and resets timer
        ns["LAST_MODEL_ACTIVITY_TIME"] = time.time() - 200.0
        self.assertTrue(ns["_maybe_reclaim_idle_vram_once"]())
        self.assertEqual(ns["_unload_calls"], ["all"])
        self.assertFalse(ns["_maybe_reclaim_idle_vram_once"]())


class ClientVramIdleReclaimTest(unittest.TestCase):
    def setUp(self) -> None:
        self.vm = OmniHubViewModel()
        self.orig_policy = self.vm.vram_policy
        self.orig_minutes = self.vm.idle_reclaim_minutes
        self.vm._bg_timer.stop()

    def tearDown(self) -> None:
        self.vm.vram_policy = self.orig_policy
        self.vm.idle_reclaim_minutes = self.orig_minutes
        self.vm._save_setting("vramPolicy", self.orig_policy)
        self.vm._save_setting("idleReclaimMinutes", self.orig_minutes)
        self.vm.shutdown()

    def test_fallback_does_not_unload_during_or_right_after_model_load(self) -> None:
        self.vm.vram_policy = "idle_reclaim"
        self.vm.idle_reclaim_minutes = 3
        self.vm.is_connected = True
        self.vm.selected_model_id = "minimax_h3"
        self.vm.all_downloaded = True
        self.vm.colab_server_url = "https://mock.gradio.live"
        self.vm._last_model_activity_ts = time.time() - 1800.0

        # Case 1: Model just finished loading on legacy server (no model_idle_seconds)
        self.vm.is_loading_model = True
        self.vm.loaded_model_ids = []
        with mock.patch.object(self.vm, "unload_model_from_vram") as m_unload:
            self.vm.task_engine.evaluate_tick()
            m_unload.assert_not_called()

            # Server status transitions from loading -> loaded
            self.vm._apply_status_response(
                {
                    "gpu_name": "G4",
                    "is_loading_vram": False,
                    "loaded_model_ids": ["minimax_h3"],
                    "context_length": self.vm.context_length_tokens,
                    "idle_timeout_minutes": self.vm.idle_timeout_minutes,
                    "api_key_configured": True,
                }
            )
            self.assertFalse(self.vm._remote_supports_model_idle)
            self.assertLess(time.time() - self.vm._last_model_activity_ts, 5.0)
            self.vm.task_engine.evaluate_tick()
            m_unload.assert_not_called()

            # Case 2: Actually idle past threshold -> legacy fallback triggers unload once
            self.vm._last_model_activity_ts = time.time() - 300.0
            self.vm.task_engine.evaluate_tick()
            m_unload.assert_called_once_with("all")

    def test_server_managed_model_idle_skips_client_duplicate_unload_and_syncs_policy(self) -> None:
        self.vm.vram_policy = "idle_reclaim"
        self.vm.idle_reclaim_minutes = 5
        self.vm.colab_server_url = "https://mock.gradio.live"
        self.vm._last_model_activity_ts = time.time() - 1800.0

        with mock.patch.object(self.vm, "sync_vram_policy_to_colab") as m_sync, \
             mock.patch.object(self.vm, "unload_model_from_vram") as m_unload:
            self.vm._apply_status_response(
                {
                    "gpu_name": "G4",
                    "is_loading_vram": False,
                    "loaded_model_ids": ["minimax_h3"],
                    "model_idle_seconds": 1200,
                    "vram_policy": "exclusive",
                    "idle_reclaim_minutes": 15,
                    "context_length": self.vm.context_length_tokens,
                    "idle_timeout_minutes": self.vm.idle_timeout_minutes,
                    "api_key_configured": True,
                }
            )
            self.assertTrue(self.vm._remote_supports_model_idle)
            self.assertEqual(self.vm._remote_model_idle_seconds, 1200)
            m_sync.assert_called_once()

            self.vm.task_engine.evaluate_tick()
            m_unload.assert_not_called()

        self.vm.reset_stale_remote_runtime_state("disconnected")
        self.assertFalse(self.vm._remote_vram_policy_synced)
        self.assertFalse(self.vm._remote_supports_model_idle)
        self.assertIsNone(self.vm._remote_model_idle_seconds)


if __name__ == "__main__":
    unittest.main()
