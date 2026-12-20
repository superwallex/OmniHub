import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests

from windows_app.claude_setup import (
    apply_claude_user_settings,
    build_claude_env_vars,
    build_powershell_launch_script,
    probe_local_gateway_e2e,
    restore_claude_user_settings,
)
from windows_app.local_gateway import LocalGatewayServer, _normalize_gateway_request_body
from windows_app.models import MODEL_SPEC_MAP, OPEN_MODEL_CATALOG, ModelModality


class _FakeCloudServer:
    def __init__(self, tag: str, expected_key: str):
        self.tag = tag
        self.expected_key = expected_key
        self.seen_auths = []
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == "/v1/models":
                    out = json.dumps({"object": "list", "data": [{"id": parent.tag}]}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(out)))
                    self.end_headers()
                    self.wfile.write(out)

            def do_POST(self):
                parent.seen_auths.append(
                    (self.headers.get("Authorization"), self.headers.get("x-api-key"))
                )
                if self.headers.get("x-api-key") != parent.expected_key:
                    self.send_response(401)
                    self.end_headers()
                    return
                length = int(self.headers.get("Content-Length") or "0")
                body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}

                if self.path == "/v1/messages/count_tokens":
                    out = json.dumps({"input_tokens": 12}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(out)))
                    self.end_headers()
                    self.wfile.write(out)
                    return

                if self.path == "/v1/messages":
                    if body.get("stream"):
                        self.send_response(200)
                        self.send_header("Content-Type", "text/event-stream")
                        self.end_headers()
                        for chunk in (
                            f'event: message_start\ndata: {{"type":"message_start","message":{{"id":"{parent.tag}"}}}}\n\n',
                            'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"OK"}}\n\n',
                            'event: message_stop\ndata: {"type":"message_stop"}\n\n',
                        ):
                            self.wfile.write(chunk.encode("utf-8"))
                            self.wfile.flush()
                    else:
                        out = json.dumps({
                            "id": parent.tag,
                            "type": "message",
                            "content": [{"type": "text", "text": "OK"}],
                        }).encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(out)))
                        self.end_headers()
                        self.wfile.write(out)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class LocalGatewayAndSetupTest(unittest.TestCase):
    def test_local_gateway_503_when_offline_or_no_llm(self):
        state = {
            "base_url": "",
            "api_key": "sk-1",
            "is_connected": False,
            "is_llm_loaded": False,
            "active_model_repo": "",
            "active_model_name": "",
        }
        gw = LocalGatewayServer(lambda: state)
        ok, err = gw.start(0)
        self.assertTrue(ok, err)
        self.addCleanup(gw.stop)

        r_msg = requests.post(f"{gw.base_url}/v1/messages", json={"messages": []}, timeout=5)
        self.assertEqual(r_msg.status_code, 503)
        self.assertEqual(r_msg.json()["type"], "error")

        state["is_connected"] = True
        state["base_url"] = "http://127.0.0.1:9"
        r_oai = requests.post(f"{gw.base_url}/v1/chat/completions", json={"messages": []}, timeout=5)
        self.assertEqual(r_oai.status_code, 503)
        self.assertIn("error", r_oai.json())

    def test_local_gateway_hot_swaps_upstream_and_streams_sse(self):
        srv_a = _FakeCloudServer("cloud_a", "sk-key-a")
        srv_b = _FakeCloudServer("cloud_b", "sk-key-b")
        self.addCleanup(srv_a.close)
        self.addCleanup(srv_b.close)

        state = {
            "base_url": srv_a.url,
            "api_key": "sk-key-a",
            "is_connected": True,
            "is_llm_loaded": True,
            "active_model_repo": "unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF",
            "active_model_name": "Qwen3-Coder 30B-A3B",
        }
        gw = LocalGatewayServer(lambda: state)
        ok, err = gw.start(0)
        self.assertTrue(ok, err)
        self.addCleanup(gw.stop)

        # Call via local gateway with placeholder local key
        r1 = requests.post(
            f"{gw.base_url}/v1/messages",
            headers={"x-api-key": "sk-omnihub-local"},
            json={"stream": True, "messages": [{"role": "user", "content": "hi"}]},
            stream=True,
            timeout=5,
        )
        self.assertEqual(r1.status_code, 200)
        body1 = "".join(r1.iter_content(chunk_size=None, decode_unicode=True))
        self.assertIn("cloud_a", body1)
        self.assertEqual(srv_a.seen_auths[-1], ("Bearer sk-key-a", "sk-key-a"))

        # Hot-swap Colab tunnel URL and key WITHOUT restarting LocalGatewayServer
        state["base_url"] = srv_b.url
        state["api_key"] = "sk-key-b"

        probe = probe_local_gateway_e2e(gw.base_url, "unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF", test_inference=True)
        self.assertTrue(probe["ok"])
        self.assertIn("Qwen3-Coder 30B-A3B", probe["detail_en"])
        self.assertEqual(srv_b.seen_auths[-1], ("Bearer sk-key-b", "sk-key-b"))
        self.assertEqual(gw.forwarded_requests, 3)

    def test_apply_and_restore_claude_settings_json_preserves_user_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings_p = Path(tmp) / ".claude" / "settings.json"
            settings_p.parent.mkdir(parents=True, exist_ok=True)
            original = {
                "permissions": {"allow": ["Bash(git *)"]},
                "env": {"CUSTOM_KEEP": "keep_me", "ANTHROPIC_API_KEY": "old_key"},
            }
            settings_p.write_text(json.dumps(original, indent=2), encoding="utf-8")

            env_vars = build_claude_env_vars(
                "http://127.0.0.1:18090/v1/",
                "sk-omnihub-local",
                "unsloth/Devstral-Small-2-24B-Instruct-2512-GGUF",
            )
            self.assertEqual(env_vars["ANTHROPIC_BASE_URL"], "http://127.0.0.1:18090")
            self.assertEqual(env_vars["CLAUDE_CODE_ATTRIBUTION_HEADER"], "0")

            ok, _, _ = apply_claude_user_settings(env_vars, settings_path=settings_p)
            self.assertTrue(ok)
            updated = json.loads(settings_p.read_text(encoding="utf-8"))
            self.assertEqual(updated["permissions"], original["permissions"])
            self.assertEqual(updated["env"]["CUSTOM_KEEP"], "keep_me")
            self.assertNotIn("ANTHROPIC_API_KEY", updated["env"])
            self.assertEqual(updated["env"]["ANTHROPIC_BASE_URL"], "http://127.0.0.1:18090")

            ok_r, _ = restore_claude_user_settings(settings_path=settings_p)
            self.assertTrue(ok_r)
            restored = json.loads(settings_p.read_text(encoding="utf-8"))
            self.assertEqual(restored, original)

    def test_powershell_launch_script_clears_api_key_and_sets_project_dir(self):
        env_vars = build_claude_env_vars("http://127.0.0.1:18090", "sk-omnihub-local", "unsloth/Qwen3-Coder-Next-GGUF")
        ps1 = build_powershell_launch_script(r"D:\Work\My Repo's", env_vars)
        self.assertIn("Remove-Item Env:ANTHROPIC_API_KEY", ps1)
        self.assertIn("$env:ANTHROPIC_BASE_URL = 'http://127.0.0.1:18090'", ps1)
        self.assertIn("D:\\Work\\My Repo''s", ps1)

    def test_windows_catalog_contains_coding_models(self):
        coding_ids = [m.id for m in OPEN_MODEL_CATALOG if m.category_tag == "coding"]
        self.assertEqual(
            coding_ids,
            ["qwen3_14b_gguf", "devstral_small_2_24b_gguf", "qwen3_coder_30b_gguf", "qwen3_coder_next_gguf"],
        )
        for cid in coding_ids:
            spec = MODEL_SPEC_MAP[cid]
            self.assertEqual(spec.modality, ModelModality.LLM_VLM)
            if cid == "qwen3_14b_gguf":
                self.assertEqual(spec.default_ctx_k, 32)
                self.assertEqual(spec.min_ctx_k, 4)
                self.assertEqual(spec.max_ctx_k, 128)
                self.assertTrue(spec.supports_thinking)
            else:
                self.assertEqual(spec.default_ctx_k, 64)
                self.assertEqual(spec.min_ctx_k, 4)
                self.assertEqual(spec.max_ctx_k, 256)
                self.assertFalse(spec.supports_thinking)
            self.assertEqual(spec.modes[0].id, "api")

    def test_local_gateway_forwards_sse_keepalive_headers_and_health(self):
        seen_headers = []

        class _HeaderInspectCloudServer:
            def __init__(self):
                class Handler(BaseHTTPRequestHandler):
                    def log_message(self, *args):
                        pass

                    def do_POST(self):
                        length = int(self.headers.get("Content-Length") or "0")
                        if length:
                            self.rfile.read(length)
                        seen_headers.append(
                            (
                                self.headers.get("X-OmniHub-SSE-Keepalive"),
                                self.headers.get("X-OmniHub-SSE-Keepalive-Interval"),
                            )
                        )
                        out = json.dumps({"id": "m1", "type": "message", "content": [{"type": "text", "text": "ok"}]}).encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(out)))
                        self.end_headers()
                        self.wfile.write(out)

                self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
                self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
                threading.Thread(target=self.server.serve_forever, daemon=True).start()

            def close(self):
                self.server.shutdown()
                self.server.server_close()

        cloud = _HeaderInspectCloudServer()
        self.addCleanup(cloud.close)
        state = {
            "base_url": cloud.url,
            "api_key": "sk-k",
            "is_connected": True,
            "is_llm_loaded": True,
            "sse_keepalive_enabled": True,
            "sse_keepalive_interval_sec": 15,
        }
        gw = LocalGatewayServer(lambda: state)
        ok, err = gw.start(0)
        self.assertTrue(ok, err)
        self.addCleanup(gw.stop)

        h = requests.get(f"{gw.base_url}/health", timeout=5).json()
        self.assertTrue(h["sse_keepalive_enabled"])
        self.assertEqual(h["sse_keepalive_interval_sec"], 15)

        r1 = requests.post(f"{gw.base_url}/v1/messages", json={"messages": []}, timeout=5)
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(seen_headers[-1], ("1", "15"))

        state["sse_keepalive_enabled"] = False
        state["sse_keepalive_interval_sec"] = 25
        r2 = requests.post(f"{gw.base_url}/v1/messages", json={"messages": []}, timeout=5)
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(seen_headers[-1], ("0", "25"))

    def test_normalize_gateway_request_body_hoists_mid_system_messages(self):
        # Anthropic /v1/messages: Claude Code CLI 2.1.x appends a role=system entry after user
        anthropic_req = {
            "model": "Qwen/Qwen3.8-27B",
            "system": [{"type": "text", "text": "top-sys"}],
            "messages": [
                {"role": "user", "content": [{"type": "text", "text": "hi"}]},
                {"role": "system", "content": [{"type": "text", "text": "late-sys", "cache_control": {"type": "ephemeral"}}]},
            ],
        }
        out = json.loads(
            _normalize_gateway_request_body(
                "/v1/messages",
                json.dumps(anthropic_req).encode("utf-8"),
            ).decode("utf-8")
        )
        self.assertEqual(len(out["messages"]), 1)
        self.assertEqual(out["messages"][0]["role"], "user")
        self.assertEqual(len(out["system"]), 2)
        self.assertEqual(out["system"][1]["text"], "late-sys")

        # OpenAI /v1/chat/completions: merge mid/late system or developer messages to index 0
        openai_req = {
            "model": "Qwen/Qwen3.8-27B",
            "messages": [
                {"role": "system", "content": "sys-1"},
                {"role": "user", "content": "hello"},
                {"role": "developer", "content": "sys-2"},
            ],
        }
        out_oai = json.loads(
            _normalize_gateway_request_body(
                "/v1/chat/completions",
                json.dumps(openai_req).encode("utf-8"),
            ).decode("utf-8")
        )
        self.assertEqual([m["role"] for m in out_oai["messages"]], ["system", "user"])
        self.assertIn("sys-1", out_oai["messages"][0]["content"])
        self.assertIn("sys-2", out_oai["messages"][0]["content"])

    def test_local_gateway_rewrites_dead_tunnel_404_html_and_connect_error_to_503(self):
        class _DeadTunnelHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_POST(self):
                body = b"<html><body>Tunnel not found</body></html>"
                self.send_response(404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), _DeadTunnelHandler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))

        disconnect_reasons = []
        state = {
            "base_url": f"http://127.0.0.1:{srv.server_address[1]}",
            "api_key": "sk-1",
            "is_connected": True,
            "is_llm_loaded": True,
        }
        gw = LocalGatewayServer(
            lambda: state,
            on_upstream_disconnect=lambda msg: disconnect_reasons.append(msg),
        )
        ok, err = gw.start(0)
        self.assertTrue(ok, err)
        self.addCleanup(gw.stop)

        r_404 = requests.post(f"{gw.base_url}/v1/messages", json={"messages": []}, timeout=5)
        self.assertEqual(r_404.status_code, 503)
        j_404 = r_404.json()
        self.assertEqual(j_404["type"], "error")
        self.assertIn("[OmniHub 网关]", j_404["error"]["message"])
        self.assertGreaterEqual(len(disconnect_reasons), 1)

        state["base_url"] = "http://127.0.0.1:9"
        r_conn = requests.post(f"{gw.base_url}/v1/messages", json={"messages": []}, timeout=5)
        self.assertEqual(r_conn.status_code, 503)
        j_conn = r_conn.json()
        self.assertEqual(j_conn["type"], "error")
        self.assertIn("[OmniHub 网关]", j_conn["error"]["message"])
        self.assertGreaterEqual(len(disconnect_reasons), 2)


if __name__ == "__main__":
    unittest.main()
