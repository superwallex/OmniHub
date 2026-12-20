import io
import json
import tempfile
import threading
import time
import unittest
from collections import deque
from pathlib import Path
from unittest import mock

import windows_app.viewmodel as vm_mod
from windows_app.models import MODEL_SPEC_MAP, OpenModelSpec


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text or json.dumps(payload, ensure_ascii=False)

    def json(self) -> dict:
        return self._payload


class CustomModelSyncAndLogsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self._orig_specs = dict(MODEL_SPEC_MAP)
        self._cfg_patch = mock.patch.object(
            vm_mod, "get_app_config_dir", return_value=Path(self._tmpdir.name)
        )
        self._cfg_patch.start()
        self.vm = vm_mod.OmniHubViewModel()
        # Run UI dispatches synchronously in tests for deterministic assertions
        self.vm._dispatch_ui = lambda fn: fn()

    def tearDown(self) -> None:
        self.vm.shutdown()
        self._cfg_patch.stop()
        MODEL_SPEC_MAP.clear()
        MODEL_SPEC_MAP.update(self._orig_specs)
        self._tmpdir.cleanup()

    def _register_offline_deepseek(self, pattern: str = "*Q4_K_M*.gguf") -> OpenModelSpec:
        self.vm.is_connected = False
        self.vm.register_custom_hf_model(
            repo_id="huihui-ai/Huihui-DeepSeek-V4-Flash-0731-abliterated-GGUF",
            include_pattern=pattern,
            display_name="Huihui-DeepSeek-V4-Flash-0731-abliterated-GGUF",
            modality="llm_vlm",
        )
        spec = self.vm.active_model_spec
        self.assertTrue(spec.is_custom)
        return spec

    def test_build_model_request_payload_includes_custom_metadata(self) -> None:
        spec = self._register_offline_deepseek("*Q4_K*.gguf")
        custom_payload = self.vm._build_model_request_payload(spec.id)
        self.assertEqual(custom_payload["model_id"], spec.id)
        self.assertEqual(
            custom_payload["repo_id"],
            "huihui-ai/Huihui-DeepSeek-V4-Flash-0731-abliterated-GGUF",
        )
        self.assertEqual(custom_payload["include_pattern"], "*Q4_K*.gguf")
        self.assertEqual(custom_payload["custom_name"], "Huihui-DeepSeek-V4-Flash-0731-abliterated-GGUF")
        self.assertEqual(custom_payload["modality"], "llm_vlm")

        builtin_payload = self.vm._build_model_request_payload("qwen3_14b_gguf")
        self.assertEqual(builtin_payload["model_id"], "qwen3_14b_gguf")
        self.assertNotIn("repo_id", builtin_payload)

    def test_download_sends_custom_repo_metadata_and_surfaces_server_error(self) -> None:
        spec = self._register_offline_deepseek("*Q4_K_M*.gguf")
        self.vm.is_connected = True
        self.vm.colab_server_url = "https://demo-colab.gradio.live"
        captured: list[tuple[str, str, dict]] = []
        done_ev = threading.Event()

        def fake_admin(method: str, url: str, **kwargs):
            captured.append((method, url, kwargs.get("json") or {}))
            done_ev.set()
            return _FakeResponse(
                200,
                {
                    "ok": False,
                    "selected_model_id": "z_image_turbo",
                    "action_message": "在仓库中未找到匹配 '*Q4_K_M*.gguf' 的权重文件",
                },
            )

        with mock.patch.object(self.vm, "_admin_request", side_effect=fake_admin):
            self.vm.download_model_weights()
            self.assertTrue(done_ev.wait(timeout=3.0))
            time.sleep(0.05)

        self.assertEqual(len(captured), 1)
        _, url, body = captured[0]
        self.assertTrue(url.endswith("/minimax_api/download_model"))
        self.assertEqual(body["repo_id"], spec.repo_id)
        self.assertEqual(body["include_pattern"], "*Q4_K_M*.gguf")
        self.assertIn("未找到匹配 '*Q4_K_M*.gguf'", self.vm.model_action_error)
        self.assertTrue(
            any("[本机][错误]" in ln and "*Q4_K_M*.gguf" in ln for ln in self.vm.live_console_lines)
        )

    def test_status_response_auto_syncs_offline_custom_model_once(self) -> None:
        spec = self._register_offline_deepseek("")
        self.vm.is_connected = True
        self.vm.colab_server_url = "https://demo-colab.gradio.live"
        synced_calls: list[dict] = []
        done_ev = threading.Event()

        def fake_admin(method: str, url: str, **kwargs):
            if url.endswith("/minimax_api/select_model"):
                synced_calls.append(kwargs.get("json") or {})
                done_ev.set()
                return _FakeResponse(
                    200,
                    {
                        "ok": True,
                        "selected_model_id": spec.id,
                        "custom_models": [
                            {
                                "id": spec.id,
                                "name": spec.name_zh,
                                "repo_id": spec.repo_id,
                                "modality": "llm_vlm",
                            }
                        ],
                        "files": [{"name": "DeepSeek-V4-Flash-Q4_K-0731.gguf", "desc": "GGUF", "exists": False, "size_gb": 100.0}],
                        "downloaded_count": 0,
                        "total_count": 1,
                        "all_downloaded": False,
                    },
                )
            return _FakeResponse(200, {"ok": True})

        with mock.patch.object(self.vm, "_admin_request", side_effect=fake_admin):
            self.vm._apply_status_response(
                {
                    "gpu_name": "NVIDIA RTX PRO 6000",
                    "custom_models": [],
                    "selected_model_id": "z_image_turbo",
                }
            )
            self.assertTrue(done_ev.wait(timeout=3.0))
            time.sleep(0.05)

        self.assertEqual(len(synced_calls), 1)
        self.assertEqual(synced_calls[0]["model_id"], spec.id)
        self.assertEqual(synced_calls[0]["repo_id"], spec.repo_id)
        self.assertEqual(self.vm.total_count, 1)

    def test_remote_console_merges_without_wiping_local_logs_and_filters_noise(self) -> None:
        self.vm.append_console_line("[本机][下载] 本地触发下载请求")
        self.vm._apply_remote_console_lines(
            [
                "[12:20:02] warnings.warn(",
                "[12:20:04] [RAMDisk 内存盘加速已开启] /dev/shm 可用空间 88.0 GB",
                "[12:20:05] /content/app.py:3891: DeprecationWarning: datetime.datetime.utcnow() is deprecated",
                '[12:20:05] "date": datetime.datetime.utcnow().isoformat() + "Z",',
                "[12:20:11] * To create a public link, set `share=True` in `launch()`.",
                "[12:20:11] OmniHub URL: https://demo123.gradio.live",
                "─── 实时下载/采样进度流 ───",
                "weights.gguf: 45%|████ | 4.5G/10G [00:10<00:12, 450MB/s]",
            ]
        )
        # Local log is preserved alongside filtered & tagged remote logs (formatted to local full datetime)
        joined = "\n".join(self.vm.live_console_lines)
        self.assertIn("[本机][下载] 本地触发下载请求", joined)
        self.assertRegex(joined, r"\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] \[云端\] \[RAMDisk 内存盘加速已开启\]")
        self.assertRegex(joined, r"\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] \[云端\] 公网隧道已就绪:")
        self.assertNotIn("DeprecationWarning", joined)
        self.assertNotIn("warnings.warn(", joined)
        self.assertNotIn("datetime.datetime.utcnow()", joined)

        # Second poll with overlapping history + 1 new line does not duplicate or wipe local logs
        self.vm.append_console_line("[本机][错误] 本地报错必须保留")
        self.vm._apply_remote_console_lines(
            [
                "[12:20:04] [RAMDisk 内存盘加速已开启] /dev/shm 可用空间 88.0 GB",
                "[12:20:11] OmniHub URL: https://demo123.gradio.live",
                "[12:20:20] [自定义模型] 已成功导入",
            ]
        )
        joined2 = "\n".join(self.vm.live_console_lines)
        self.assertIn("[本机][错误] 本地报错必须保留", joined2)
        self.assertRegex(joined2, r"\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] \[云端\] \[自定义模型\] 已成功导入")
        self.assertEqual(joined2.count("[RAMDisk 内存盘加速已开启]"), 1)

    def test_app_terminal_mirror_filters_deprecation_warning_echo(self) -> None:
        # Import TerminalProgressMirror definition without executing full Colab boot
        import ast

        src = Path("app.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        cls_node = next(
            n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "TerminalProgressMirror"
        )
        dt_mod = __import__("datetime")
        ns = {
            "re": __import__("re"),
            "threading": threading,
            "deque": deque,
            "datetime": dt_mod.datetime,
            "timezone": dt_mod.timezone,
            "CURRENT_STAGE_BAR_LABEL": None,
        }
        exec(compile(ast.Module(body=[cls_node], type_ignores=[]), "app.py", "exec"), ns)
        mirror = ns["TerminalProgressMirror"](io.StringIO(), deque(maxlen=50), {}, threading.Lock())
        mirror.write(
            'warnings.warn(\n'
            '/content/app.py:3091: DeprecationWarning: datetime.datetime.utcnow() is deprecated\n'
            '"date": datetime.datetime.utcnow().isoformat() + "Z",\n'
            '[上下文配置] 目标最大上下文长度已设为 256K\n'
        )
        lines = list(mirror.buffer_deque)
        self.assertEqual(len(lines), 1)
        self.assertIn("[上下文配置]", lines[0])

    def test_close_blockers_allow_idle_even_with_local_gateway_and_block_active_gpu_or_tasks(self) -> None:
        closer_ev = threading.Event()
        minimizer_ev = threading.Event()
        self.vm.set_window_control_callbacks(
            closer=closer_ev.set,
            minimizer=minimizer_ev.set,
        )

        # Idle + local gateway running -> NOT blocked
        self.vm.local_gateway_running = True
        idle_info = self.vm.request_app_close()
        self.assertFalse(idle_info["blocked"])
        self.assertTrue(self.vm.close_prompt_open)
        self.assertFalse(self.vm.close_prompt_blocked)

        self.vm.minimize_app_window()
        self.assertTrue(minimizer_ev.is_set())
        self.assertFalse(self.vm.close_prompt_open)

        # Connected GPU + downloading + comfy running -> blocked, confirm_app_close must NOT close
        self.vm.is_connected = True
        self.vm.gpu_name = "NVIDIA RTX PRO 6000"
        self.vm.is_downloading_weights = True
        self.vm.comfy_running = True
        blocked_info = self.vm.request_app_close()
        self.assertTrue(blocked_info["blocked"])
        self.assertTrue(len(blocked_info["gpu_items"]) >= 1)
        self.assertTrue(len(blocked_info["task_items"]) >= 2)
        res_blocked = self.vm.confirm_app_close()
        self.assertFalse(res_blocked["ok"])
        self.assertFalse(closer_ev.is_set())

        # Clear GPU and tasks -> confirm_app_close invokes closer
        self.vm.is_connected = False
        self.vm.is_downloading_weights = False
        self.vm.comfy_running = False
        self.vm.request_app_close()
        res_ok = self.vm.confirm_app_close()
        self.assertTrue(res_ok["ok"])
        self.assertTrue(closer_ev.wait(timeout=2.0))
        self.assertFalse(self.vm.close_prompt_open)

    def test_web_server_exposes_close_prompt_state_and_actions(self) -> None:
        import requests
        from windows_app.web_server import WebStudioServer

        closer_ev = threading.Event()
        minimizer_ev = threading.Event()
        self.vm.set_window_control_callbacks(closer=closer_ev.set, minimizer=minimizer_ev.set)
        srv = WebStudioServer(self.vm, host="127.0.0.1", port=0)
        base = srv.start()
        try:
            self.vm.is_generating = True
            r1 = requests.post(f"{base}/api/action", json={"action": "request_app_close", "payload": {}}, timeout=5)
            self.assertEqual(r1.status_code, 200)
            st = requests.get(f"{base}/api/state", timeout=5).json()
            self.assertTrue(st["close_prompt"]["open"])
            self.assertTrue(st["close_prompt"]["blocked"])
            self.assertTrue(len(st["close_prompt"]["task_items"]) >= 1)

            requests.post(f"{base}/api/action", json={"action": "dismiss_close_prompt", "payload": {}}, timeout=5)
            st2 = requests.get(f"{base}/api/state", timeout=5).json()
            self.assertFalse(st2["close_prompt"]["open"])

            self.vm.is_generating = False
            requests.post(f"{base}/api/action", json={"action": "request_app_close", "payload": {}}, timeout=5)
            requests.post(f"{base}/api/action", json={"action": "minimize_app_window", "payload": {}}, timeout=5)
            self.assertTrue(minimizer_ev.is_set())

            requests.post(f"{base}/api/action", json={"action": "request_app_close", "payload": {}}, timeout=5)
            r_close = requests.post(f"{base}/api/action", json={"action": "confirm_app_close", "payload": {}}, timeout=5)
            self.assertTrue(r_close.json()["ok"])
            self.assertTrue(closer_ev.wait(timeout=2.0))
        finally:
            srv.stop()

    def test_hf_model_sizing_fixes_moe_and_gguf_anomalies(self) -> None:
        # 即使 HF 元数据误报 56B 或 27M，应以仓库声明的主参数量 35B（忽略激活参数 A3B）为准
        gguf_sizing = self.vm._analyze_hf_model_sizing(
            {
                "id": "unsloth/Qwen4-35B-A3B-GGUF",
                "pipeline_tag": "image-text-to-text",
                "gguf": {"total": 56_000_000_000},
                "tags": ["gguf"],
            },
            is_gguf=True,
        )
        self.assertEqual(gguf_sizing["param_label"], "35B")
        self.assertGreater(gguf_sizing["est_vram_gb"], 20.0)
        self.assertLess(gguf_sizing["est_vram_gb"], 26.0)

        fp8_sizing = self.vm._analyze_hf_model_sizing(
            {
                "id": "Qwen/Qwen4-35B-A3B-FP8",
                "pipeline_tag": "image-text-to-text",
                "safetensors": {"total": 57_000_000_000},
                "tags": ["fp8"],
            },
            is_gguf=False,
        )
        self.assertEqual(fp8_sizing["param_label"], "35B")
        self.assertGreater(fp8_sizing["est_vram_gb"], 38.0)
        self.assertLess(fp8_sizing["est_vram_gb"], 46.0)

        lora_sizing = self.vm._analyze_hf_model_sizing(
            {
                "id": "SC117/Qwen4-35B-A3B-abliterated-UD-GGUF",
                "pipeline_tag": "text-generation",
                "tags": ["lora", "gguf"],
            },
            is_gguf=True,
        )
        self.assertEqual(lora_sizing["deploy_status"], "lora")
        self.assertEqual(lora_sizing["est_vram_gb"], 0.0)

    def test_hf_variant_classification_and_quant_aggregation(self) -> None:
        v_official = self.vm._classify_hf_variant("Qwen/Qwen4-35B-A3B", [], False)
        v_trusted = self.vm._classify_hf_variant("unsloth/Qwen4-35B-A3B-GGUF", ["gguf"], True)
        v_uncensored = self.vm._classify_hf_variant("Atomicchat/Qwen4-35B-A3B-Uncensored-GGUF", ["gguf"], True)
        v_lora = self.vm._classify_hf_variant("someuser/Qwen4-35B-Lora", ["lora"], False)

        self.assertTrue(v_official["is_mainstream"])
        self.assertTrue(v_trusted["is_mainstream"])
        self.assertFalse(v_uncensored["is_mainstream"])
        self.assertTrue(v_lora["is_lora"])
        self.assertLess(v_official["sort_tier"], v_trusted["sort_tier"])
        self.assertLess(v_trusted["sort_tier"], v_uncensored["sort_tier"])

        # 验证 MLX 排除、-old 过时仓降权、以及同名多机构 GGUF 去重
        self.assertTrue(self.vm._is_unsupported_runtime_repo("unsloth/Qwen4-35B-A3B-MLX-4bit", ["mlx"], "Qwen4-35B"))
        self.assertFalse(self.vm._is_unsupported_runtime_repo("unsloth/Qwen4-35B-A3B-GGUF", ["gguf"], "Qwen4-35B"))
        v_old = self.vm._classify_hf_variant("ggml-org/Qwen4-35B-A3B-GGUF-old", ["gguf"], True)
        self.assertFalse(v_old["is_mainstream"])

        k1 = self.vm._dedup_model_key("unsloth/Qwen4-35B-A3B-GGUF", True, False)
        k2 = self.vm._dedup_model_key("ggml-org/Qwen4-35B-A3B-GGUF", True, False)
        k3 = self.vm._dedup_model_key("bartowski/Qwen4-35B-A3B-GGUF", True, False)
        k4 = self.vm._dedup_model_key("Qwen/Qwen4-35B-A3B-FP8", False, False)
        self.assertEqual(k1, k2)
        self.assertEqual(k2, k3)
        self.assertNotEqual(k1, k4)

        qopts = self.vm._aggregate_gguf_quant_options(
            [
                {"filename": "mmproj-F16.gguf", "size_gb": 1.2},
                {"filename": "Qwen4-35B-A3B-Q4_K_M-00001-of-00002.gguf", "size_gb": 11.4},
                {"filename": "Qwen4-35B-A3B-Q4_K_M-00002-of-00002.gguf", "size_gb": 9.6},
                {"filename": "Qwen4-35B-A3B-Q8_0.gguf", "size_gb": 36.5},
            ]
        )
        self.assertEqual([q["quant"] for q in qopts], ["Q4_K_M", "Q8_0"])
        self.assertAlmostEqual(qopts[0]["size_gb"], 21.0, places=1)
        self.assertEqual(qopts[0]["shard_count"], 2)
        self.assertTrue(qopts[0]["recommended"])
        self.assertEqual(qopts[0]["file_pattern"], "*Qwen4-35B-A3B-Q4_K_M*.gguf")

    def test_web_server_fetch_hf_model_detail_action(self) -> None:
        import requests
        from windows_app.web_server import WebStudioServer

        fake_detail = {
            "ok": True,
            "repo_id": "unsloth/Qwen4-35B-A3B-GGUF",
            "quant_options": [{"quant": "Q4_K_M", "file_pattern": "*Q4_K_M*.gguf", "size_gb": 21.0}],
        }

        def fake_fetch_detail(repo_id: str, on_loaded=None):
            self.assertEqual(repo_id, "unsloth/Qwen4-35B-A3B-GGUF")
            if callable(on_loaded):
                on_loaded(fake_detail)

        srv = WebStudioServer(self.vm, host="127.0.0.1", port=0)
        base = srv.start()
        try:
            with mock.patch.object(self.vm, "fetch_hf_model_detail", side_effect=fake_fetch_detail):
                resp = requests.post(
                    f"{base}/api/action",
                    json={"action": "fetch_hf_model_detail", "payload": {"repo_id": "unsloth/Qwen4-35B-A3B-GGUF"}},
                    timeout=5,
                )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertTrue(data["ok"])
            self.assertEqual(data["quant_options"][0]["quant"], "Q4_K_M")
        finally:
            srv.stop()


if __name__ == "__main__":
    unittest.main()
