"""
Local fixed-port HTTP reverse proxy gateway (127.0.0.1:<port>) for OmniHub Windows Client.

Allows official Claude Desktop (Third-Party Gateway mode), Claude Code CLI, and OpenAI/Anthropic
clients to configure a permanent loopback URL (`http://127.0.0.1:18090`) once and continue working
seamlessly across Google Colab runtime restarts, GPU switches, and tunnel URL rotations.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, Optional, Tuple

import requests


_HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
    "accept-encoding",
}


def _extract_message_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for blk in content:
            if isinstance(blk, dict) and blk.get("type") == "text":
                txt = str(blk.get("text") or "")
                if txt:
                    parts.append(txt)
            elif isinstance(blk, str) and blk:
                parts.append(blk)
        return "\n".join(parts)
    if content is None:
        return ""
    return str(content)


def _normalize_gateway_request_body(norm_path: str, body_bytes: bytes) -> bytes:
    """Hoist mid-conversation `system`/`developer` messages to top-level system or index 0.

    Newer Claude Code CLI versions (e.g. 2.1.x) may append a `role="system"` entry inside
    `messages` after `user` messages, which causes HuggingFace Jinja chat templates (such as
    Qwen3.8) to raise a TemplateError (HTTP 500) because `system` is only allowed at index 0.
    """
    if not body_bytes:
        return body_bytes
    is_anthropic = "messages" in norm_path
    is_openai = "chat/completions" in norm_path
    if not (is_anthropic or is_openai):
        return body_bytes

    try:
        payload = json.loads(body_bytes.decode("utf-8"))
    except Exception:
        return body_bytes
    if not isinstance(payload, dict):
        return body_bytes

    raw_messages = payload.get("messages")
    if not isinstance(raw_messages, list) or not raw_messages:
        return body_bytes

    has_misplaced_system = any(
        isinstance(m, dict)
        and str(m.get("role") or "").lower() in ("system", "developer")
        and (is_anthropic or idx > 0)
        for idx, m in enumerate(raw_messages)
    )
    if not has_misplaced_system:
        return body_bytes

    extracted_sys_texts = []
    filtered_messages = []
    for m in raw_messages:
        if isinstance(m, dict) and str(m.get("role") or "").lower() in ("system", "developer"):
            txt = _extract_message_text(m.get("content")).strip()
            if txt:
                extracted_sys_texts.append(txt)
        else:
            filtered_messages.append(m)

    if is_anthropic:
        existing_sys = payload.get("system")
        if isinstance(existing_sys, list):
            new_sys = list(existing_sys)
            for txt in extracted_sys_texts:
                new_sys.append({"type": "text", "text": txt})
            payload["system"] = new_sys
        elif isinstance(existing_sys, str) and existing_sys.strip():
            payload["system"] = "\n\n".join([existing_sys.strip(), *extracted_sys_texts])
        elif extracted_sys_texts:
            payload["system"] = "\n\n".join(extracted_sys_texts)
        payload["messages"] = filtered_messages
    else:
        if extracted_sys_texts:
            filtered_messages.insert(
                0,
                {"role": "system", "content": "\n\n".join(extracted_sys_texts)},
            )
        payload["messages"] = filtered_messages

    try:
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")
    except Exception:
        return body_bytes


class _ThreadedHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _detect_upstream_tunnel_disconnect(status_code: int, ctype: str, payload: bytes) -> Optional[str]:
    """Identify dead Gradio/Colab tunnel responses so clients do not misread HTML 404/502 as 'model not found'."""
    low_ctype = (ctype or "").lower()
    is_json = "application/json" in low_ctype
    if status_code in (502, 503, 504) and not is_json:
        return (
            f"[OmniHub 网关] 云端 GPU 隧道暂不可达 (HTTP {status_code})，实例可能已断开或正在重启。"
            f"请前往「算力与模型」页面确认状态并重新唤醒。 (Colab tunnel unreachable HTTP {status_code}.)"
        )
    if status_code == 404 and not is_json:
        return (
            "[OmniHub 网关] 云端 GPU 隧道地址已失效或实例已被释放 (HTTP 404)，请前往「算力与模型」页面重新唤醒并加载模型。"
            " (Cloud tunnel expired or Colab runtime terminated.)"
        )
    if status_code in (502, 503, 504) and is_json:
        low_body = payload[:512].decode("utf-8", errors="ignore").lower()
        if "gradio" in low_body or "tunnel" in low_body or not payload.strip():
            return (
                f"[OmniHub 网关] 云端 GPU 服务异常断开 (HTTP {status_code})，请前往「算力与模型」页面重新连接或唤醒。"
                f" (Colab gateway disconnected HTTP {status_code}.)"
            )
    return None


class LocalGatewayServer:
    """Thread-safe local loopback proxy forwarding Anthropic & OpenAI API requests to Colab."""

    def __init__(
        self,
        state_provider: Callable[[], Dict[str, Any]],
        on_activity: Optional[Callable[[], None]] = None,
        on_upstream_disconnect: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._state_provider = state_provider
        self._on_activity = on_activity
        self._on_upstream_disconnect = on_upstream_disconnect
        self._lock = threading.Lock()
        self._server: Optional[_ThreadedHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._port: int = 18090
        self._running: bool = False
        self._session = requests.Session()

        self.forwarded_requests: int = 0
        self.last_status_code: int = 0
        self.last_latency_ms: int = 0
        self.last_error: str = ""

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._running and self._server is not None

    @property
    def port(self) -> int:
        with self._lock:
            return self._port

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self, port: int = 18090) -> Tuple[bool, str]:
        target_port = max(1024, min(65535, int(port)))
        with self._lock:
            if self._running and self._server is not None and self._port == target_port:
                return True, ""
        self.stop()

        parent = self

        class _ProxyHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_OPTIONS(self) -> None:
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "*")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self) -> None:
                self._handle("GET")

            def do_POST(self) -> None:
                self._handle("POST")

            def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(raw)
                self.wfile.flush()

            def _send_protocol_error(self, path: str, status: int, message: str, err_type: str = "overloaded_error") -> None:
                if "messages" in path:
                    self._send_json(
                        status,
                        {"type": "error", "error": {"type": err_type, "message": message}},
                    )
                else:
                    self._send_json(
                        status,
                        {"error": {"message": message, "type": "server_error", "code": err_type}},
                    )

            def _handle(self, method: str) -> None:
                parsed = urllib.parse.urlsplit(self.path)
                path = parsed.path or "/"
                state = parent._state_provider() or {}
                cloud_base = str(state.get("base_url") or "").strip().rstrip("/")
                cloud_key = str(state.get("api_key") or "").strip()
                is_connected = bool(state.get("is_connected", False))
                is_llm_loaded = bool(state.get("is_llm_loaded", False))
                active_repo = str(state.get("active_model_repo") or "")
                active_name = str(state.get("active_model_name") or "")
                keepalive_enabled = bool(state.get("sse_keepalive_enabled", True))
                try:
                    keepalive_interval = max(5, min(60, int(state.get("sse_keepalive_interval_sec", 10) or 10)))
                except (TypeError, ValueError):
                    keepalive_interval = 10

                if path == "/health":
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "service": "omnihub-local-gateway",
                            "port": parent.port,
                            "cloud_connected": is_connected,
                            "llm_loaded": is_llm_loaded,
                            "active_model": active_repo or active_name,
                            "active_model_name": active_name,
                            "cloud_base_url_configured": bool(cloud_base),
                            "forwarded_requests": parent.forwarded_requests,
                            "sse_keepalive_enabled": keepalive_enabled,
                            "sse_keepalive_interval_sec": keepalive_interval,
                        },
                    )
                    return

                # Normalize accidental /v1/v1 prefix from some clients
                norm_path = path
                if norm_path.startswith("/v1/v1/"):
                    norm_path = "/v1/" + norm_path[len("/v1/v1/"):]

                allowed_paths = {
                    "/v1/models",
                    "/models",
                    "/v1/messages",
                    "/messages",
                    "/v1/messages/count_tokens",
                    "/messages/count_tokens",
                    "/v1/chat/completions",
                    "/chat/completions",
                    "/v1/images/generations",
                    "/images/generations",
                }
                if norm_path not in allowed_paths:
                    self._send_protocol_error(
                        norm_path,
                        404,
                        f"Unsupported OmniHub local gateway endpoint: {norm_path}",
                        err_type="not_found_error",
                    )
                    return

                if not is_connected or not cloud_base:
                    if norm_path in ("/v1/models", "/models"):
                        self._send_json(200, {"object": "list", "data": []})
                        return
                    self._send_protocol_error(
                        norm_path,
                        503,
                        "[OmniHub 网关] 当前未连接云端 GPU 实例（可能已断开或被释放），请前往「算力与模型」页面重新唤醒并加载模型。"
                        " (OmniHub is not connected to a Colab GPU runtime yet.)",
                    )
                    return

                is_image_req = "images/generations" in norm_path
                if method == "POST" and not is_image_req and not is_llm_loaded:
                    self._send_protocol_error(
                        norm_path,
                        503,
                        "[OmniHub 网关] 云端 GPU 尚未加载编程模型，请先在「算力与模型」页面选择模型并点击「加载到 GPU」。"
                        " (No LLM or coding model is loaded on Colab GPU yet.)",
                    )
                    return

                body_bytes = b""
                if method == "POST":
                    try:
                        c_len = int(self.headers.get("Content-Length") or "0")
                    except ValueError:
                        c_len = 0
                    if c_len > 0:
                        body_bytes = self.rfile.read(c_len)
                        body_bytes = _normalize_gateway_request_body(norm_path, body_bytes)

                fwd_headers: Dict[str, str] = {}
                for k, v in self.headers.items():
                    if k.lower() in _HOP_BY_HOP_HEADERS:
                        continue
                    if k.lower() in ("authorization", "x-api-key"):
                        continue
                    fwd_headers[k] = v
                if cloud_key:
                    fwd_headers["Authorization"] = f"Bearer {cloud_key}"
                    fwd_headers["x-api-key"] = cloud_key
                lower_fwd = {k.lower() for k in fwd_headers}
                if "x-omnihub-sse-keepalive" not in lower_fwd:
                    fwd_headers["X-OmniHub-SSE-Keepalive"] = "1" if keepalive_enabled else "0"
                if "x-omnihub-sse-keepalive-interval" not in lower_fwd:
                    fwd_headers["X-OmniHub-SSE-Keepalive-Interval"] = str(keepalive_interval)

                target_url = f"{cloud_base}{norm_path}"
                if parsed.query:
                    target_url = f"{target_url}?{parsed.query}"

                t0 = time.time()
                upstream_resp = None
                headers_sent = False
                is_sse = False
                try:
                    upstream_resp = parent._session.request(
                        method=method,
                        url=target_url,
                        headers=fwd_headers,
                        data=body_bytes if method == "POST" else None,
                        stream=True,
                        timeout=(15.0, 900.0),
                    )
                    ctype = upstream_resp.headers.get("Content-Type", "application/json")
                    is_sse = "text/event-stream" in ctype.lower()

                    if is_sse:
                        with parent._lock:
                            parent.forwarded_requests += 1
                            parent.last_status_code = upstream_resp.status_code
                            parent.last_error = ""
                        self.send_response(upstream_resp.status_code)
                        self.send_header("Content-Type", ctype)
                        self.send_header("Cache-Control", "no-cache")
                        self.send_header("X-Accel-Buffering", "no")
                        self.send_header("Connection", "close")
                        self.end_headers()
                        headers_sent = True
                        self.close_connection = True
                        for chunk in upstream_resp.iter_content(chunk_size=None):
                            if not chunk:
                                continue
                            self.wfile.write(chunk)
                            self.wfile.flush()
                        lat_ms = int(round((time.time() - t0) * 1000))
                        with parent._lock:
                            parent.last_latency_ms = lat_ms
                    else:
                        payload = upstream_resp.content
                        lat_ms = int(round((time.time() - t0) * 1000))
                        tunnel_err = _detect_upstream_tunnel_disconnect(
                            upstream_resp.status_code,
                            ctype,
                            payload,
                        )
                        if tunnel_err:
                            with parent._lock:
                                parent.forwarded_requests += 1
                                parent.last_status_code = 503
                                parent.last_latency_ms = lat_ms
                                parent.last_error = tunnel_err
                            self._send_protocol_error(
                                norm_path,
                                503,
                                tunnel_err,
                                err_type="overloaded_error",
                            )
                            if parent._on_upstream_disconnect is not None:
                                try:
                                    parent._on_upstream_disconnect(tunnel_err)
                                except Exception:
                                    pass
                        else:
                            with parent._lock:
                                parent.forwarded_requests += 1
                                parent.last_status_code = upstream_resp.status_code
                                parent.last_latency_ms = lat_ms
                                parent.last_error = ""
                            self.send_response(upstream_resp.status_code)
                            self.send_header("Content-Type", ctype)
                            self.send_header("Content-Length", str(len(payload)))
                            self.send_header("Connection", "close")
                            self.end_headers()
                            headers_sent = True
                            self.close_connection = True
                            if payload:
                                self.wfile.write(payload)
                                self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass
                except Exception as exc:
                    lat_ms = int(round((time.time() - t0) * 1000))
                    friendly_err = (
                        "[OmniHub 网关] 云端 GPU 隧道连接已断开或实例已被释放，请前往「算力与模型」页面重新唤醒并加载模型。"
                        f" ({exc})"
                    )
                    with parent._lock:
                        parent.last_status_code = 503
                        parent.last_latency_ms = lat_ms
                        parent.last_error = friendly_err
                    if not headers_sent:
                        try:
                            self._send_protocol_error(
                                norm_path,
                                503,
                                friendly_err,
                                err_type="api_error",
                            )
                        except Exception:
                            pass
                    elif is_sse:
                        try:
                            err_evt = json.dumps(
                                {
                                    "type": "error",
                                    "error": {"type": "api_error", "message": friendly_err},
                                },
                                ensure_ascii=False,
                            )
                            self.wfile.write(f"event: error\ndata: {err_evt}\n\n".encode("utf-8"))
                            self.wfile.flush()
                        except Exception:
                            pass
                    if parent._on_upstream_disconnect is not None:
                        try:
                            parent._on_upstream_disconnect(friendly_err)
                        except Exception:
                            pass
                finally:
                    if upstream_resp is not None:
                        try:
                            upstream_resp.close()
                        except Exception:
                            pass
                    if parent._on_activity is not None:
                        try:
                            parent._on_activity()
                        except Exception:
                            pass

        try:
            srv = _ThreadedHTTPServer(("127.0.0.1", target_port), _ProxyHandler)
        except OSError as exc:
            with self._lock:
                self._running = False
                self._server = None
                self.last_error = str(exc)
            return False, str(exc)

        actual_port = int(srv.server_address[1])
        th = threading.Thread(target=srv.serve_forever, name=f"OmniHubLocalGateway:{actual_port}", daemon=True)
        with self._lock:
            self._server = srv
            self._thread = th
            self._port = actual_port
            self._running = True
            self.last_error = ""
        th.start()
        return True, ""

    def stop(self) -> None:
        with self._lock:
            srv = self._server
            th = self._thread
            self._server = None
            self._thread = None
            self._running = False
        if srv is not None:
            try:
                srv.shutdown()
            except Exception:
                pass
            try:
                srv.server_close()
            except Exception:
                pass
        if th is not None and th.is_alive():
            try:
                th.join(timeout=2.0)
            except Exception:
                pass
