"""
Local loopback authenticating reverse proxy for ComfyUI (HTTP + WebSocket).

Routes ComfyUI requests through the primary Gradio tunnel (`/comfyui/...`) with automatic
Basic Auth injection and Origin/Host alignment so the embedded WebView2 canvas and popup
window work reliably even when `*.trycloudflare.com` is blocked or unstable. Falls back
to `comfy_public_url` if the remote Colab runtime is still running an older `runtime_auth.py`
without `/comfyui/` routing.
"""
from __future__ import annotations

import base64
import re
import socket
import ssl
import threading
import urllib.parse
import urllib.request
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

_STRIP_RESPONSE_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "content-length",
    "x-frame-options",
    "content-security-policy",
    "content-security-policy-report-only",
}


class _ThreadedHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _basic_auth_header(password: str) -> str:
    raw = f"omnihub:{password}".encode("utf-8")
    return "Basic " + base64.b64encode(raw).decode("ascii")


def _select_system_proxy(scheme: str) -> Optional[str]:
    try:
        proxies = urllib.request.getproxies()
    except Exception:
        return None
    return proxies.get(scheme) or proxies.get("https") or proxies.get("http")


def _open_upstream_socket(
    host: str,
    port: int,
    use_tls: bool,
    timeout: float = 15.0,
) -> socket.socket:
    """Open a TCP (and optional TLS) socket to upstream, honoring system HTTP CONNECT proxy."""
    proxy_url = _select_system_proxy("https" if use_tls else "http")
    is_loopback = host in ("127.0.0.1", "localhost", "::1")

    sock: Optional[socket.socket] = None
    if proxy_url and not is_loopback:
        p = urllib.parse.urlsplit(proxy_url if "://" in proxy_url else f"http://{proxy_url}")
        if p.hostname and p.port:
            sock = socket.create_connection((p.hostname, p.port), timeout=timeout)
            connect_req = (
                f"CONNECT {host}:{port} HTTP/1.1\r\n"
                f"Host: {host}:{port}\r\n"
                f"Proxy-Connection: keep-alive\r\n\r\n"
            ).encode("ascii")
            sock.sendall(connect_req)
            buf = b""
            while b"\r\n\r\n" not in buf:
                chunk = sock.recv(4096)
                if not chunk:
                    sock.close()
                    raise RuntimeError("Proxy closed connection during CONNECT")
                buf += chunk
                if len(buf) > 32768:
                    sock.close()
                    raise RuntimeError("Proxy CONNECT response too large")
            status_line = buf.split(b"\r\n", 1)[0].decode("latin1", errors="replace")
            parts = status_line.split(" ", 2)
            if len(parts) < 2 or not parts[1].startswith("2"):
                sock.close()
                raise RuntimeError(f"Proxy CONNECT failed: {status_line}")

    if sock is None:
        sock = socket.create_connection((host, port), timeout=timeout)

    if use_tls:
        ctx = ssl.create_default_context()
        return ctx.wrap_socket(sock, server_hostname=host)
    return sock


def _pump_bidirectional(left: socket.socket, right: socket.socket) -> None:
    """Relay raw WebSocket bytes in both directions until either side closes."""
    stop_event = threading.Event()

    def _copy(src: socket.socket, dst: socket.socket) -> None:
        try:
            src.settimeout(None)
            while not stop_event.is_set():
                data = src.recv(65536)
                if not data:
                    break
                dst.sendall(data)
        except Exception:
            pass
        finally:
            stop_event.set()
            try:
                dst.shutdown(socket.SHUT_WR)
            except Exception:
                pass

    t1 = threading.Thread(target=_copy, args=(left, right), daemon=True)
    t2 = threading.Thread(target=_copy, args=(right, left), daemon=True)
    t1.start()
    t2.start()
    t1.join()
    t2.join()


class LocalComfyProxyServer:
    """Local loopback HTTP + WebSocket reverse proxy for embedded ComfyUI / Open Tools canvas."""

    def __init__(
        self,
        state_provider: Callable[[], Dict[str, Any]],
        route_prefix: str = "/comfyui",
        fallback_enabled: bool = True,
    ) -> None:
        self._state_provider = state_provider
        self._route_prefix = "/" + route_prefix.strip("/") if route_prefix.strip("/") else ""
        self._fallback_enabled = bool(fallback_enabled)
        self._lock = threading.Lock()
        self._server: Optional[_ThreadedHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._port: int = 18188
        self._running: bool = False
        self._tls = threading.local()
        self._legacy_fallback_bases: set[str] = set()

    def _get_session(self) -> requests.Session:
        sess = getattr(self._tls, "session", None)
        if sess is None:
            sess = requests.Session()
            self._tls.session = sess
        return sess

    @property
    def is_legacy_fallback(self) -> bool:
        st = self._state_provider() or {}
        base_url = str(st.get("base_url") or "").strip().rstrip("/")
        return bool(base_url and base_url in self._legacy_fallback_bases)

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

    def start(self, preferred_port: int = 18188) -> Tuple[bool, str]:
        with self._lock:
            if self._running and self._server is not None:
                return True, ""

        parent = self

        class _ComfyHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _resolve_target(self, req_path: str) -> Tuple[Optional[str], Optional[str], str]:
                """Return (primary_url, fallback_url, password) for the given request path."""
                st = parent._state_provider() or {}
                base_url = str(st.get("base_url") or "").strip().rstrip("/")
                comfy_pub = str(st.get("comfy_public_url") or "").strip().rstrip("/")
                password = str(st.get("admin_password") or "")
                is_connected = bool(st.get("is_connected", False))

                if not is_connected or (not base_url and (not parent._fallback_enabled or not comfy_pub)):
                    return None, None, password

                norm = req_path if req_path.startswith("/") else "/" + req_path
                primary = f"{base_url}{parent._route_prefix}{norm}" if base_url else None
                fallback = f"{comfy_pub}{norm}" if (parent._fallback_enabled and comfy_pub) else None

                if parent._fallback_enabled and base_url and base_url in parent._legacy_fallback_bases and fallback:
                    return fallback, None, password
                return primary, fallback, password

            def _send_offline_html(self, status: int, title: str, detail: str) -> None:
                body = (
                    "<!doctype html><html><head><meta charset='utf-8'>"
                    "<style>body{margin:0;height:100vh;display:flex;align-items:center;"
                    "justify-content:center;background:#16181d;color:#e2e8f0;"
                    "font-family:'Microsoft YaHei UI',sans-serif;}"
                    ".box{max-width:440px;padding:24px 28px;border-radius:14px;"
                    "background:#22262f;border:1px solid #3a4152;text-align:center;}"
                    "h3{margin:0 0 8px;font-size:15px;}p{margin:0;font-size:12px;color:#94a3b8;line-height:1.5;}"
                    "</style></head><body><div class='box'>"
                    f"<h3>{title}</h3><p>{detail}</p></div></body></html>"
                ).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _handle_websocket(self) -> None:
                primary_url, fallback_url, password = self._resolve_target(self.path)
                target_url = primary_url or fallback_url
                if not target_url:
                    self.send_error(503, "ComfyUI upstream unavailable")
                    return

                parsed = urllib.parse.urlsplit(target_url)
                host = parsed.hostname or ""
                use_tls = parsed.scheme == "https"
                port = parsed.port or (443 if use_tls else 80)
                upstream_path = parsed.path or "/"
                if parsed.query:
                    upstream_path += f"?{parsed.query}"

                try:
                    up_sock = _open_upstream_socket(host, port, use_tls=use_tls, timeout=15.0)
                except Exception as exc:
                    self.send_error(502, f"WebSocket upstream connect failed: {exc}")
                    return

                try:
                    req_lines = [f"{self.command} {upstream_path} HTTP/1.1"]
                    netloc = parsed.netloc
                    req_lines.append(f"Host: {netloc}")
                    req_lines.append(f"Origin: {parsed.scheme}://{netloc}")
                    if password:
                        req_lines.append(f"Authorization: {_basic_auth_header(password)}")

                    for k, v in self.headers.items():
                        kl = k.lower()
                        if kl in ("host", "origin", "authorization", "sec-fetch-site"):
                            continue
                        req_lines.append(f"{k}: {v}")

                    raw_req = ("\r\n".join(req_lines) + "\r\n\r\n").encode("latin1")
                    up_sock.sendall(raw_req)

                    resp_buf = b""
                    while b"\r\n\r\n" not in resp_buf:
                        chunk = up_sock.recv(8192)
                        if not chunk:
                            break
                        resp_buf += chunk
                        if len(resp_buf) > 65536:
                            break

                    head_end = resp_buf.find(b"\r\n\r\n")
                    if head_end < 0:
                        up_sock.close()
                        self.send_error(502, "Invalid WebSocket handshake response")
                        return

                    head_bytes = resp_buf[: head_end + 4]
                    extra_bytes = resp_buf[head_end + 4 :]
                    status_line = head_bytes.split(b"\r\n", 1)[0].decode("latin1", errors="replace")

                    # If primary `/comfyui/ws` returned 404 on an older remote server, retry fallback
                    if " 404 " in status_line and fallback_url and primary_url and target_url == primary_url:
                        up_sock.close()
                        st = parent._state_provider() or {}
                        base_key = str(st.get("base_url") or "").strip().rstrip("/")
                        if base_key:
                            parent._legacy_fallback_bases.add(base_key)
                        fp = urllib.parse.urlsplit(fallback_url)
                        f_tls = fp.scheme == "https"
                        f_port = fp.port or (443 if f_tls else 80)
                        f_path = (fp.path or "/") + (f"?{fp.query}" if fp.query else "")
                        up_sock = _open_upstream_socket(fp.hostname or "", f_port, use_tls=f_tls, timeout=15.0)
                        fb_lines = [
                            f"{self.command} {f_path} HTTP/1.1",
                            f"Host: {fp.netloc}",
                            f"Origin: {fp.scheme}://{fp.netloc}",
                        ]
                        if password:
                            fb_lines.append(f"Authorization: {_basic_auth_header(password)}")
                        for k, v in self.headers.items():
                            kl = k.lower()
                            if kl in ("host", "origin", "authorization", "sec-fetch-site"):
                                continue
                            fb_lines.append(f"{k}: {v}")
                        up_sock.sendall(("\r\n".join(fb_lines) + "\r\n\r\n").encode("latin1"))
                        resp_buf = b""
                        while b"\r\n\r\n" not in resp_buf:
                            chunk = up_sock.recv(8192)
                            if not chunk:
                                break
                            resp_buf += chunk
                        head_end = resp_buf.find(b"\r\n\r\n")
                        if head_end < 0:
                            up_sock.close()
                            self.send_error(502, "Fallback WebSocket handshake failed")
                            return
                        head_bytes = resp_buf[: head_end + 4]
                        extra_bytes = resp_buf[head_end + 4 :]

                    self.connection.sendall(head_bytes)
                    if extra_bytes:
                        self.connection.sendall(extra_bytes)
                    self.close_connection = True
                    _pump_bidirectional(self.connection, up_sock)
                except Exception:
                    pass
                finally:
                    try:
                        up_sock.close()
                    except Exception:
                        pass

            def _handle_http(self) -> None:
                if (self.headers.get("Upgrade") or "").strip().lower() == "websocket":
                    self._handle_websocket()
                    return

                primary_url, fallback_url, password = self._resolve_target(self.path)
                if not primary_url and not fallback_url:
                    self._send_offline_html(
                        503,
                        "ComfyUI 云端通道尚未就绪",
                        "请先连接 Google Colab 实例并启动 ComfyUI 节点工作台。",
                    )
                    return

                body_bytes = b""
                if self.command in ("POST", "PUT", "PATCH"):
                    try:
                        c_len = int(self.headers.get("Content-Length") or "0")
                    except ValueError:
                        c_len = 0
                    if c_len > 0:
                        body_bytes = self.rfile.read(c_len)

                def _forward(url: str) -> requests.Response:
                    parsed = urllib.parse.urlsplit(url)
                    fwd_headers: Dict[str, str] = {}
                    for k, v in self.headers.items():
                        kl = k.lower()
                        if kl in _HOP_BY_HOP_HEADERS or kl in ("authorization", "origin", "sec-fetch-site"):
                            continue
                        fwd_headers[k] = v
                    fwd_headers["Host"] = parsed.netloc
                    fwd_headers["Accept-Encoding"] = "gzip, deflate"
                    if self.headers.get("Origin"):
                        fwd_headers["Origin"] = f"{parsed.scheme}://{parsed.netloc}"
                    if password:
                        fwd_headers["Authorization"] = _basic_auth_header(password)
                    return parent._get_session().request(
                        method=self.command,
                        url=url,
                        headers=fwd_headers,
                        data=body_bytes if body_bytes else None,
                        allow_redirects=False,
                        stream=True,
                        timeout=(12, 180),
                    )

                resp: Optional[requests.Response] = None
                used_url = primary_url or fallback_url or ""
                try:
                    resp = _forward(used_url)
                    if resp.status_code == 404 and fallback_url and primary_url and used_url == primary_url:
                        # Older Colab runtime without /comfyui/ nginx prefix: remember & fall back.
                        st = parent._state_provider() or {}
                        base_key = str(st.get("base_url") or "").strip().rstrip("/")
                        if base_key and self.path in ("/", "/system_stats", "/api/settings"):
                            parent._legacy_fallback_bases.add(base_key)
                        resp.close()
                        used_url = fallback_url
                        resp = _forward(used_url)

                    self.send_response(resp.status_code)
                    up_parsed = urllib.parse.urlsplit(used_url)
                    upstream_len = resp.headers.get("Content-Length")
                    for hk, hv in resp.headers.items():
                        hl = hk.lower()
                        if hl in _STRIP_RESPONSE_HEADERS:
                            continue
                        if hl == "location":
                            loc_p = urllib.parse.urlsplit(hv)
                            if not loc_p.netloc or loc_p.netloc == up_parsed.netloc:
                                new_path = loc_p.path or "/"
                                if new_path.startswith("/comfyui/"):
                                    new_path = new_path[len("/comfyui") :]
                                elif new_path == "/comfyui":
                                    new_path = "/"
                                hv = new_path + (f"?{loc_p.query}" if loc_p.query else "")
                        self.send_header(hk, hv)

                    if self.command == "HEAD":
                        if upstream_len is not None:
                            self.send_header("Content-Length", upstream_len)
                        self.end_headers()
                        return

                    if upstream_len is not None:
                        self.send_header("Content-Length", upstream_len)
                        self.end_headers()
                        for chunk in resp.raw.stream(65536, decode_content=False):
                            if chunk:
                                self.wfile.write(chunk)
                        self.wfile.flush()
                    else:
                        self.send_header("Transfer-Encoding", "chunked")
                        self.end_headers()
                        for chunk in resp.raw.stream(65536, decode_content=False):
                            if chunk:
                                self.wfile.write(f"{len(chunk):x}\r\n".encode("ascii") + chunk + b"\r\n")
                        self.wfile.write(b"0\r\n\r\n")
                        self.wfile.flush()
                except requests.exceptions.RequestException as exc:
                    self._send_offline_html(
                        502,
                        "无法连接到云端 ComfyUI 画布",
                        f"本地代理转发失败：{re.sub(r'[<>]', '', str(exc))}",
                    )
                finally:
                    if resp is not None:
                        try:
                            resp.close()
                        except Exception:
                            pass

            do_GET = _handle_http
            do_POST = _handle_http
            do_PUT = _handle_http
            do_DELETE = _handle_http
            do_PATCH = _handle_http
            do_HEAD = _handle_http
            do_OPTIONS = _handle_http

        try:
            srv = None
            for cand_port in (preferred_port, 0):
                try:
                    srv = _ThreadedHTTPServer(("127.0.0.1", cand_port), _ComfyHandler)
                    break
                except OSError:
                    if cand_port == 0:
                        raise
            assert srv is not None
            actual_port = int(srv.server_address[1])
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            with self._lock:
                self._server = srv
                self._thread = t
                self._port = actual_port
                self._running = True
            return True, ""
        except Exception as exc:
            return False, str(exc)

    def stop(self) -> None:
        with self._lock:
            srv = self._server
            self._server = None
            self._thread = None
            self._running = False
        if srv is not None:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass


class OpenToolsProxyPool:
    """Manage per-tool local loopback proxies forwarding to /minimax_api/tools_proxy/{tool_id}."""

    def __init__(self, state_provider: Callable[[], Dict[str, Any]], start_port: int = 18190) -> None:
        self._state_provider = state_provider
        self._start_port = int(start_port)
        self._lock = threading.Lock()
        self._proxies: Dict[str, LocalComfyProxyServer] = {}

    def ensure_started(self, tool_id: str) -> str:
        tid = str(tool_id or "").strip()
        if not tid:
            return ""
        with self._lock:
            proxy = self._proxies.get(tid)
            if proxy is None:
                preferred = self._start_port + len(self._proxies)
                proxy = LocalComfyProxyServer(
                    state_provider=self._state_provider,
                    route_prefix=f"/minimax_api/tools_proxy/{tid}",
                    fallback_enabled=False,
                )
                self._proxies[tid] = proxy
            else:
                preferred = proxy.port or (self._start_port + len(self._proxies))

        if not proxy.is_running:
            ok, _ = proxy.start(preferred_port=preferred)
            if not ok:
                return ""
        return proxy.base_url

    def get_local_url(self, tool_id: str) -> str:
        with self._lock:
            proxy = self._proxies.get(tool_id)
        if proxy is not None and proxy.is_running:
            return proxy.base_url
        return ""

    def stop_tool(self, tool_id: str) -> None:
        with self._lock:
            proxy = self._proxies.pop(tool_id, None)
        if proxy is not None:
            proxy.stop()

    def stop_all(self) -> None:
        with self._lock:
            proxies = list(self._proxies.values())
            self._proxies.clear()
        for p in proxies:
            p.stop()
