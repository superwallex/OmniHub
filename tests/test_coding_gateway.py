import ast
import asyncio
import gc
import json
import os
import queue
import re
import secrets
import socket
import threading
import time
import types
import unittest
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_PY_PATH = os.path.join(REPO_ROOT, "app.py")


class _StubJSONResponse:
    def __init__(self, status_code: int = 200, content: Any = None):
        self.status_code = status_code
        self.content = content


class _StubStreamingResponse:
    def __init__(self, content_iter, media_type: str = "text/event-stream", headers: Optional[dict] = None):
        self.body_iterator = content_iter
        self.media_type = media_type
        self.headers = headers or {}


class _StubRequest:
    def __init__(self, body: dict, headers: Optional[dict] = None):
        self._body = body
        self.headers = headers or {}

    async def json(self):
        return self._body


class _StubFastAPI:
    def __init__(self):
        self.routes: Dict[Tuple[str, str], Any] = {}

    def _reg(self, method: str, path: str):
        def deco(fn):
            self.routes[(method, path)] = fn
            return fn
        return deco

    def get(self, path: str):
        return self._reg("GET", path)

    def post(self, path: str):
        return self._reg("POST", path)

    def api_route(self, path: str, methods=None):
        return self._reg("ANY", path)

    def websocket(self, path: str):
        return self._reg("WS", path)


def _load_app_coding_gateway_ns() -> Dict[str, Any]:
    with open(APP_PY_PATH, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=APP_PY_PATH)

    wanted_funcs = {
        "_is_llm_model_id",
        "_is_bundle_alive",
        "_get_qwen_llm_bundle",
        "_count_bundle_tokens",
        "_extract_qwen_tool_calls",
        "_clean_tool_schema",
        "_normalize_hf_tools",
        "_normalize_tool_choice",
        "_normalize_to_hf_messages_and_images",
        "_hf_messages_to_gguf_openai_messages",
        "_prepare_gguf_streamer_generation",
        "_prepare_qwen_streamer_generation",
        "_verify_external_api_auth",
        "attach_macos_api_routes",
    }
    wanted_classes = {
        "_IncrementalQwenStreamParser",
        "_GGUFStreamIterator",
    }
    wanted_assigns = {"MINIMAX_H3_BF16_FILES", "MINIMAX_H3_REF2VA_BF16_FILES", "MODEL_CATALOG"}

    selected = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names = {t.id for t in node.targets if isinstance(t, ast.Name)}
            if names & wanted_assigns:
                selected.append(node)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id in wanted_assigns:
                selected.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name in wanted_funcs:
            selected.append(node)
        elif isinstance(node, ast.ClassDef) and node.name in wanted_classes:
            selected.append(node)

    mod = ast.Module(body=selected, type_ignores=[])
    ast.fix_missing_locations(mod)

    class _DummyCtx:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class _DummyImageModule:
        Image = object

    class _DummyReq:
        pass

    ns: Dict[str, Any] = {
        "asyncio": asyncio,
        "base64": __import__("base64"),
        "struct": __import__("struct"),
        "gc": gc,
        "os": os,
        "re": re,
        "json": json,
        "time": time,
        "uuid": uuid,
        "queue": queue,
        "secrets": secrets,
        "socket": socket,
        "threading": threading,
        "urllib": urllib,
        "Any": Any,
        "Dict": Dict,
        "List": List,
        "Optional": Optional,
        "Tuple": Tuple,
        "Image": _DummyImageModule,
        "FastAPI": _StubFastAPI,
        "Request": _StubRequest,
        "WebSocket": _DummyReq,
        "JSONResponse": _StubJSONResponse,
        "StreamingResponse": _StubStreamingResponse,
        "Response": _DummyReq,
        "HTTPException": RuntimeError,
        "SelectModelRequest": _DummyReq,
        "GenerateVideoRequest": _DummyReq,
        "DownloadModelRequest": _DummyReq,
        "LoadModelRequest": _DummyReq,
        "UnloadModelRequest": _DummyReq,
        "RegisterCustomModelRequest": _DummyReq,
        "RemoveCustomModelRequest": _DummyReq,
        "IdleConfigRequest": _DummyReq,
        "VramPolicyConfigRequest": _DummyReq,
        "StoragePolicyConfigRequest": _DummyReq,
        "ContextConfigRequest": _DummyReq,
        "ApiKeyConfigRequest": _DummyReq,
        "ComfyStartRequest": _DummyReq,
        "ComfyWeightDownloadRequest": _DummyReq,
        "ComfyInstallPackRequest": _DummyReq,
        "OpenToolStartRequest": _DummyReq,
        "OpenToolStopRequest": _DummyReq,
        "GPU_LOCK": _DummyCtx(),
        "API_KEY_LOCK": _DummyCtx(),
        "ABORT_GENERATION_EVENT": threading.Event(),
        "LOADED_RUNTIMES": {},
        "LLM_BUNDLE": None,
        "SELECTED_MODEL_ID": "devstral_small_2_24b_gguf",
        "QWEN_CONTEXT_LENGTH": 65536,
        "API_AUTH_KEY": "sk-test-gateway",
        "INITIAL_API_KEY": "sk-init",
        "API_REQUEST_COUNT": 0,
        "PIPELINE": None,
        "LOADED_MODEL_ID": None,
        "torch": types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda: False)),
        "touch_activity": lambda: None,
        "touch_model_activity": lambda: None,
        "_make_noproxy_opener": lambda: urllib.request.build_opener(),
        "_ActiveApiStreamGuard": _DummyCtx,
        "_get_custom_models_public_list": lambda: [],
        "_normalize_builtin_model_alias": lambda mid, repo="": mid,
        "get_gpu_status_dict": lambda model_id=None: {},
        "decode_base64_image": lambda s: None,
        "_load_pil_from_url_or_b64": lambda s: None,
        "MODEL_BASE_ROOT": "/tmp",
        "JOBS": {},
        "_JOB_CANCEL_EVENTS": {},
        "CURRENT_STAGE_BAR_LABEL": None,
        "CONSOLE_LOCK": _DummyCtx(),
        "ACTIVE_TQDM_BARS": {},
    }
    exec(compile(mod, APP_PY_PATH, "exec"), ns)
    return ns


class _MockLlamaServer:
    def __init__(self, handler_fn):
        self.captured_requests: List[Tuple[str, dict]] = []
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or "0")
                raw = self.rfile.read(length) if length > 0 else b"{}"
                body = json.loads(raw.decode("utf-8"))
                parent.captured_requests.append((self.path, body))
                handler_fn(self, self.path, body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class CodingModelsAndAnthropicGatewayTest(unittest.TestCase):
    def test_coding_models_registered_in_catalog(self):
        ns = _load_app_coding_gateway_ns()
        catalog = ns["MODEL_CATALOG"]
        for mid in ("devstral_small_2_24b_gguf", "qwen3_coder_30b_gguf", "qwen3_coder_next_gguf"):
            self.assertIn(mid, catalog)
            spec = catalog[mid]
            self.assertEqual(spec["modality"], "llm_vlm")
            self.assertEqual(spec["pipeline_arch"], "gguf")
            self.assertTrue(spec["is_coding_model"])
            self.assertFalse(spec["supports_thinking"])
            self.assertGreaterEqual(len(spec["files"]), 1)
            self.assertIn("temperature", spec["sampling_defaults"])

    def test_bundle_routing_matches_coding_models_and_claude_aliases(self):
        ns = _load_app_coding_gateway_ns()
        fake_proc = types.SimpleNamespace(poll=lambda: None)
        coder_bundle = {
            "backend": "gguf",
            "model_id": "qwen3_coder_30b_gguf",
            "model_name": "Qwen3-Coder 30B-A3B",
            "server_proc": fake_proc,
        }
        ns["LOADED_RUNTIMES"]["qwen3_coder_30b_gguf"] = {"llm_bundle": coder_bundle}
        ns["SELECTED_MODEL_ID"] = "qwen3_coder_30b_gguf"

        # Exact repo match and Claude model alias fallback both route to loaded coding bundle
        self.assertIs(ns["_get_qwen_llm_bundle"]("unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF"), coder_bundle)
        self.assertIs(ns["_get_qwen_llm_bundle"]("claude-sonnet-4-5-20250929"), coder_bundle)

    def test_multiturn_tool_use_and_tool_result_preserves_ids_and_order(self):
        ns = _load_app_coding_gateway_ns()
        raw_messages = [
            {"role": "user", "content": "Read app.py"},
            {
                "role": "assistant",
                "content": [
                    {"type": "thinking", "thinking": "internal thought should not leak"},
                    {"type": "text", "text": "Let me inspect two files."},
                    {"type": "tool_use", "id": "toolu_read_1", "name": "Read", "input": {"path": "a.py"}},
                    {"type": "tool_use", "id": "toolu_read_2", "name": "Read", "input": {"path": "b.py"}},
                ],
            },
            {
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": "toolu_read_1", "content": "print(1)"},
                    {"type": "tool_result", "tool_use_id": "toolu_read_2", "is_error": True, "content": [{"type": "text", "text": "File not found"}]},
                    {"type": "text", "text": "Continue please."},
                ],
            },
        ]
        hf_msgs, _ = ns["_normalize_to_hf_messages_and_images"](raw_messages, system_prompt="You are a coder.", protocol="anthropic")
        oai_msgs, _ = ns["_hf_messages_to_gguf_openai_messages"](hf_msgs, supports_vision=False)

        roles = [m["role"] for m in oai_msgs]
        self.assertEqual(roles, ["system", "user", "assistant", "tool", "tool", "user"])
        asst = oai_msgs[2]
        self.assertEqual(asst["content"], "Let me inspect two files.")
        self.assertEqual([tc["id"] for tc in asst["tool_calls"]], ["toolu_read_1", "toolu_read_2"])
        self.assertEqual(oai_msgs[3]["tool_call_id"], "toolu_read_1")
        self.assertEqual(oai_msgs[4]["tool_call_id"], "toolu_read_2")
        self.assertTrue(oai_msgs[4]["content"].startswith("[Tool Error]"))
        self.assertEqual(oai_msgs[5]["content"], "Continue please.")

    def test_normalize_tools_strips_cache_control_and_maps_tool_choice(self):
        ns = _load_app_coding_gateway_ns()
        tools = ns["_normalize_hf_tools"](
            [
                {
                    "name": "Edit",
                    "description": "Edit file",
                    "cache_control": {"type": "ephemeral"},
                    "input_schema": {
                        "type": "object",
                        "cache_control": {"type": "ephemeral"},
                        "properties": {"file_path": {"type": "string"}},
                    },
                }
            ],
            protocol="anthropic",
        )
        self.assertEqual(len(tools), 1)
        self.assertNotIn("cache_control", tools[0]["function"]["parameters"])
        self.assertEqual(ns["_normalize_tool_choice"]({"type": "any"}, "anthropic"), "required")
        self.assertEqual(
            ns["_normalize_tool_choice"]({"type": "tool", "name": "Edit"}, "anthropic"),
            {"type": "function", "function": {"name": "Edit"}},
        )

    def test_gguf_stream_preserves_literal_end_tool_call_and_streams_json_deltas(self):
        ns = _load_app_coding_gateway_ns()
        payload_with_literal_tag = json.dumps({
            "file_path": "app.py",
            "content": "if '</tool_call>' in text:\n    print('<think>ok</think>')",
        })
        mid = len(payload_with_literal_tag) // 2

        def handler(req_h, path, body):
            if path == "/v1/chat/completions":
                req_h.send_response(200)
                req_h.send_header("Content-Type", "text/event-stream")
                req_h.end_headers()
                chunks = [
                    {"choices": [{"index": 0, "delta": {"content": "Writing file now..."}, "finish_reason": None}]},
                    {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "id": "call_edit_99", "type": "function", "function": {"name": "Write", "arguments": payload_with_literal_tag[:mid]}}]}, "finish_reason": None}]},
                    {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "function": {"arguments": payload_with_literal_tag[mid:]}}]}, "finish_reason": None}]},
                    {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 120, "completion_tokens": 25}, "timings": {"cache_n": 96, "predicted_per_second": 88.0}},
                ]
                for c in chunks:
                    req_h.wfile.write(f"data: {json.dumps(c)}\n\n".encode("utf-8"))
                    req_h.wfile.flush()
                req_h.wfile.write(b"data: [DONE]\n\n")
                req_h.wfile.flush()

        mock_srv = _MockLlamaServer(handler)
        self.addCleanup(mock_srv.close)

        app = _StubFastAPI()
        ns["attach_macos_api_routes"](app)
        fake_proc = types.SimpleNamespace(poll=lambda: None)
        ns["LOADED_RUNTIMES"]["devstral_small_2_24b_gguf"] = {
            "llm_bundle": {
                "backend": "gguf",
                "model_id": "devstral_small_2_24b_gguf",
                "model_name": "Devstral Small 2 (24B)",
                "supports_thinking": False,
                "supports_vision": True,
                "sampling_defaults": ns["MODEL_CATALOG"]["devstral_small_2_24b_gguf"]["sampling_defaults"],
                "base_url": f"http://127.0.0.1:{mock_srv.port}",
                "server_proc": fake_proc,
                "context_length": 65536,
            }
        }

        req = _StubRequest(
            body={
                "model": "claude-sonnet-4-5",
                "stream": True,
                "max_tokens": 1024,
                "tools": [{"name": "Write", "input_schema": {"type": "object"}}],
                "messages": [{"role": "user", "content": "Write app.py"}],
            },
            headers={"x-api-key": "sk-test-gateway"},
        )
        resp = asyncio.run(app.routes[("POST", "/v1/messages")](req))
        sse_raw = "".join(resp.body_iterator)

        # Verify request sent to llama-server uses coding defaults & omits chat_template_kwargs
        self.assertEqual(len(mock_srv.captured_requests), 1)
        sent_body = mock_srv.captured_requests[0][1]
        self.assertNotIn("chat_template_kwargs", sent_body)
        self.assertAlmostEqual(sent_body["temperature"], 0.15)

        # Parse Anthropic SSE events
        events = []
        for frame in sse_raw.strip().split("\n\n"):
            lines = frame.splitlines()
            ev_name = lines[0].replace("event:", "").strip()
            ev_data = json.loads(lines[1].replace("data:", "", 1).strip())
            events.append((ev_name, ev_data))

        tool_starts = [d for e, d in events if e == "content_block_start" and d["content_block"]["type"] == "tool_use"]
        self.assertEqual(len(tool_starts), 1)
        self.assertEqual(tool_starts[0]["content_block"]["id"], "call_edit_99")
        self.assertEqual(tool_starts[0]["content_block"]["name"], "Write")

        json_deltas = [
            d["delta"]["partial_json"]
            for e, d in events
            if e == "content_block_delta" and d["delta"]["type"] == "input_json_delta"
        ]
        reconstructed = json.loads("".join(json_deltas))
        self.assertEqual(reconstructed["content"], "if '</tool_call>' in text:\n    print('<think>ok</think>')")

        msg_delta = [d for e, d in events if e == "message_delta"][0]
        self.assertEqual(msg_delta["delta"]["stop_reason"], "tool_use")
        self.assertEqual(msg_delta["usage"]["cache_read_input_tokens"], 96)

    def test_anthropic_count_tokens_includes_system_and_tools(self):
        ns = _load_app_coding_gateway_ns()

        def handler(req_h, path, body):
            if path == "/tokenize":
                content = body.get("content", "")
                # Return 1 token per word so we can assert system & tools were counted
                toks = list(range(len(content.split())))
                out = json.dumps({"tokens": toks}).encode("utf-8")
                req_h.send_response(200)
                req_h.send_header("Content-Type", "application/json")
                req_h.send_header("Content-Length", str(len(out)))
                req_h.end_headers()
                req_h.wfile.write(out)

        mock_srv = _MockLlamaServer(handler)
        self.addCleanup(mock_srv.close)

        app = _StubFastAPI()
        ns["attach_macos_api_routes"](app)
        fake_proc = types.SimpleNamespace(poll=lambda: None)
        ns["LOADED_RUNTIMES"]["qwen3_coder_30b_gguf"] = {
            "llm_bundle": {
                "backend": "gguf",
                "model_id": "qwen3_coder_30b_gguf",
                "base_url": f"http://127.0.0.1:{mock_srv.port}",
                "server_proc": fake_proc,
            }
        }
        req = _StubRequest(
            body={
                "model": "qwen3_coder_30b_gguf",
                "system": "System instructions with ten distinct words for testing count",
                "tools": [{"name": "Bash", "description": "Run shell command", "input_schema": {"type": "object"}}],
                "messages": [{"role": "user", "content": "hi"}],
            },
            headers={"x-api-key": "sk-test-gateway"},
        )
        res = asyncio.run(app.routes[("POST", "/v1/messages/count_tokens")](req))
        self.assertGreater(res["input_tokens"], 10)
        tokenized_str = mock_srv.captured_requests[0][1]["content"]
        self.assertIn("System instructions", tokenized_str)
        self.assertIn("Run shell command", tokenized_str)

    def test_anthropic_messages_stream_emits_error_event_on_upstream_400(self):
        ns = _load_app_coding_gateway_ns()

        def handler(req_h, path, body):
            req_h.send_response(400)
            req_h.send_header("Content-Type", "application/json")
            err = json.dumps({"error": {"message": "request exceeds the available context size"}}).encode("utf-8")
            req_h.send_header("Content-Length", str(len(err)))
            req_h.end_headers()
            req_h.wfile.write(err)

        mock_srv = _MockLlamaServer(handler)
        self.addCleanup(mock_srv.close)

        app = _StubFastAPI()
        ns["attach_macos_api_routes"](app)
        fake_proc = types.SimpleNamespace(poll=lambda: None)
        ns["LOADED_RUNTIMES"]["qwen3_coder_30b_gguf"] = {
            "llm_bundle": {
                "backend": "gguf",
                "model_id": "qwen3_coder_30b_gguf",
                "supports_thinking": False,
                "base_url": f"http://127.0.0.1:{mock_srv.port}",
                "server_proc": fake_proc,
                "context_length": 32768,
            }
        }
        req = _StubRequest(
            body={"model": "qwen3_coder_30b_gguf", "stream": True, "messages": [{"role": "user", "content": "hi"}]},
            headers={"x-api-key": "sk-test-gateway"},
        )
        resp = asyncio.run(app.routes[("POST", "/v1/messages")](req))
        sse_raw = "".join(resp.body_iterator)
        self.assertIn("event: error", sse_raw)
        self.assertIn("invalid_request_error", sse_raw)

    def test_sse_keepalive_emits_ping_and_comment_when_slow_and_respects_disable_header(self):
        ns = _load_app_coding_gateway_ns()

        def handler(req_h, path, body):
            if path == "/v1/chat/completions":
                req_h.send_response(200)
                req_h.send_header("Content-Type", "text/event-stream")
                req_h.end_headers()
                time.sleep(0.55)
                chunks = [
                    {"choices": [{"index": 0, "delta": {"content": "hello"}, "finish_reason": None}]},
                    {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 5, "completion_tokens": 1}},
                ]
                for c in chunks:
                    req_h.wfile.write(f"data: {json.dumps(c)}\n\n".encode("utf-8"))
                    req_h.wfile.flush()
                req_h.wfile.write(b"data: [DONE]\n\n")
                req_h.wfile.flush()

        mock_srv = _MockLlamaServer(handler)
        self.addCleanup(mock_srv.close)

        app = _StubFastAPI()
        ns["attach_macos_api_routes"](app)
        fake_proc = types.SimpleNamespace(poll=lambda: None)
        ns["LOADED_RUNTIMES"]["qwen3_coder_30b_gguf"] = {
            "llm_bundle": {
                "backend": "gguf",
                "model_id": "qwen3_coder_30b_gguf",
                "supports_thinking": False,
                "base_url": f"http://127.0.0.1:{mock_srv.port}",
                "server_proc": fake_proc,
                "context_length": 32768,
            }
        }

        # 1. Anthropic /v1/messages emits event: ping while waiting
        req_anth = _StubRequest(
            body={"model": "qwen3_coder_30b_gguf", "stream": True, "messages": [{"role": "user", "content": "hi"}]},
            headers={
                "x-api-key": "sk-test-gateway",
                "x-omnihub-sse-keepalive": "1",
                "x-omnihub-sse-keepalive-interval": "0.2",
            },
        )
        resp_anth = asyncio.run(app.routes[("POST", "/v1/messages")](req_anth))
        sse_anth = "".join(resp_anth.body_iterator)
        self.assertIn('event: ping\ndata: {"type": "ping"}', sse_anth)
        self.assertIn('"text": "hello"', sse_anth)

        # 2. Explicit disable suppresses ping frames
        req_off = _StubRequest(
            body={"model": "qwen3_coder_30b_gguf", "stream": True, "messages": [{"role": "user", "content": "hi"}]},
            headers={
                "x-api-key": "sk-test-gateway",
                "x-omnihub-sse-keepalive": "0",
                "x-omnihub-sse-keepalive-interval": "0.2",
            },
        )
        resp_off = asyncio.run(app.routes[("POST", "/v1/messages")](req_off))
        sse_off = "".join(resp_off.body_iterator)
        self.assertNotIn("event: ping", sse_off)
        self.assertIn('"text": "hello"', sse_off)

        # 3. OpenAI /v1/chat/completions emits SSE comment keepalive
        req_oai = _StubRequest(
            body={"model": "qwen3_coder_30b_gguf", "stream": True, "messages": [{"role": "user", "content": "hi"}]},
            headers={
                "x-api-key": "sk-test-gateway",
                "x-omnihub-sse-keepalive": "1",
                "x-omnihub-sse-keepalive-interval": "0.2",
            },
        )
        resp_oai = asyncio.run(app.routes[("POST", "/v1/chat/completions")](req_oai))
        sse_oai = "".join(resp_oai.body_iterator)
        self.assertIn(": keepalive\n\n", sse_oai)
        self.assertIn('"content": "hello"', sse_oai)
        self.assertIn("data: [DONE]", sse_oai)

    def test_transformers_backend_passes_repetition_penalty_guard(self):
        ns = _load_app_coding_gateway_ns()
        captured_kwargs = []

        class _FakeTensor:
            def __init__(self, shape):
                self.shape = shape

        class _FakeInputs(dict):
            def to(self, device):
                return self

        class _FakeModel:
            device = "cpu"

            def generate(self, **kwargs):
                captured_kwargs.append(dict(kwargs))

        class _FakeTokenizer:
            def encode(self, txt):
                return [1, 2, 3]

        class _FakeProcessor:
            tokenizer = _FakeTokenizer()

            def apply_chat_template(self, msgs, **kwargs):
                return "<think>\nhello"

            def __call__(self, **kwargs):
                return _FakeInputs({"input_ids": _FakeTensor((1, 3))})

        class _FakeStreamer:
            prompt_tokens = 3

            def end(self):
                pass

        class _NoOpCtx:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        ns["torch"] = types.SimpleNamespace(
            cuda=types.SimpleNamespace(is_available=lambda: False, OutOfMemoryError=MemoryError),
            inference_mode=lambda: _NoOpCtx(),
        )
        ns["_make_timed_token_streamer"] = lambda tok, timeout=180.0: _FakeStreamer()
        ns["_make_abort_stopping_criteria"] = lambda ev: []
        ns["LOADED_RUNTIMES"]["qwen38_27b"] = {
            "llm_bundle": {
                "backend": "transformers",
                "model_id": "qwen38_27b",
                "model_name": "Qwen3.8-27B",
                "model": _FakeModel(),
                "processor": _FakeProcessor(),
                "context_length": 32768,
            }
        }

        _, _, _, gen_thread, err_box, _ = ns["_prepare_qwen_streamer_generation"](
            hf_messages=[{"role": "user", "content": "hi"}],
            pil_images=[],
            hf_tools=None,
            enable_thinking=True,
            max_new_tokens=64,
            temperature=1.0,
            top_p=0.95,
            preferred_model_id="qwen38_27b",
            repeat_penalty=1.0,
            presence_penalty=1.5,
        )
        gen_thread.join(timeout=3.0)
        self.assertIsNone(err_box[0])
        self.assertEqual(len(captured_kwargs), 1)
        self.assertGreater(captured_kwargs[0].get("repetition_penalty", 1.0), 1.0)


if __name__ == "__main__":
    unittest.main()
