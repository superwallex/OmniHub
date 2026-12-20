import ast
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Tuple
from unittest.mock import patch

import requests

from windows_app.comfy_proxy import OpenToolsProxyPool
from windows_app.viewmodel import OmniHubViewModel
from windows_app.web_server import WebStudioServer

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_PY_PATH = REPO_ROOT / "app.py"


def _load_open_tools_cloud_ns() -> Dict[str, Any]:
    """Load the open-tools cloud manager functions from app.py using AST without Colab dependencies."""
    source = APP_PY_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(APP_PY_PATH))

    target_funcs = {
        "_is_tcp_port_open",
        "_allocate_open_tool_port",
        "_rewrite_command_port",
        "_prepare_repo_open_tool_dir",
        "get_open_tools_status_dict",
        "stop_open_tool_core",
        "cleanup_all_open_tools",
        "start_open_tool_core",
    }
    selected = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in target_funcs:
            selected.append(node)

    ns: Dict[str, Any] = {
        "os": os,
        "re": re,
        "signal": signal,
        "socket": socket,
        "subprocess": subprocess,
        "sys": sys,
        "threading": threading,
        "time": time,
        "deque": deque,
        "Dict": Dict,
        "Any": Any,
        "Tuple": Tuple,
        "OPEN_TOOLS_LOCK": threading.RLock(),
        "OPEN_TOOLS_REGISTRY": {},
        "_RESERVED_CLOUD_PORTS": {7860, 27860, 8188, 28188, 8080},
        "OPEN_TOOL_TEMPLATES": {},
        "_is_drive_mounted_live": lambda: False,
    }
    mod = ast.Module(body=selected, type_ignores=[])
    exec(compile(mod, str(APP_PY_PATH), "exec"), ns)
    return ns


class Phase2OpenToolsProxyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg_dir = Path(self.tmp.name) / "config"
        self.media_dir = Path(self.tmp.name) / "media"
        self.workdir = Path(self.tmp.name) / "custom_tool"
        self.cfg_dir.mkdir(parents=True, exist_ok=True)
        self.media_dir.mkdir(parents=True, exist_ok=True)
        self.workdir.mkdir(parents=True, exist_ok=True)

        (self.workdir / "index.html").write_text("<html><body>OpenTool OK</body></html>", encoding="utf-8")

        self.cloud_ns = _load_open_tools_cloud_ns()
        self.patch_cfg = patch("windows_app.viewmodel.get_app_config_dir", return_value=self.cfg_dir)
        self.patch_cfg.start()
        self.vm = OmniHubViewModel()
        self.vm.set_local_media_dir(str(self.media_dir))
        self.web_srv = WebStudioServer(self.vm, host="127.0.0.1", port=0)
        self.web_base = self.web_srv.start()

    def tearDown(self) -> None:
        try:
            self.cloud_ns["cleanup_all_open_tools"]()
        except Exception:
            pass
        try:
            self.vm.shutdown()
        finally:
            self.web_srv.stop()
            self.patch_cfg.stop()
            self.tmp.cleanup()

    def test_port_allocation_avoids_reserved_and_rewrites_cmd(self) -> None:
        allocated = self.cloud_ns["_allocate_open_tool_port"](7860, "sd_webui_forge")
        self.assertNotIn(allocated, self.cloud_ns["_RESERVED_CLOUD_PORTS"])
        self.assertGreaterEqual(allocated, 28190)

        self.assertEqual(
            self.cloud_ns["_rewrite_command_port"]("python launch.py --listen --port 7860", 28191),
            "python launch.py --listen --port 28191",
        )
        self.assertEqual(
            self.cloud_ns["_rewrite_command_port"]("python webui.py --port {port}", 28192),
            "python webui.py --port 28192",
        )

    def test_end_to_end_cloud_tool_launch_and_local_proxy_forwarding(self) -> None:
        ns = self.cloud_ns
        py_exe = sys.executable

        # 1. Start real child HTTP server managed by start_open_tool_core
        t = threading.Thread(
            target=ns["start_open_tool_core"],
            kwargs={
                "tool_id": "demo_http_tool",
                "name": "Demo WebUI",
                "template_id": "custom",
                "command": f'"{py_exe}" -m http.server {{port}} --bind 127.0.0.1',
                "requested_port": 7860,
                "workdir": str(self.workdir),
            },
            daemon=True,
        )
        t.start()

        tool_status: Dict[str, Any] = {}
        deadline = time.time() + 10.0
        while time.time() < deadline:
            tool_status = (ns["get_open_tools_status_dict"]() or {}).get("demo_http_tool") or {}
            if tool_status.get("status") in ("running", "error"):
                break
            time.sleep(0.15)
        self.assertEqual(tool_status.get("status"), "running", msg=f"logs={tool_status.get('logs')}")
        internal_port = int(tool_status["internal_port"])
        self.assertNotEqual(internal_port, 7860)

        # 2. Spin up lightweight mock cloud proxy gateway forwarding /minimax_api/tools_proxy/demo_http_tool/* -> 127.0.0.1:internal_port
        class _CloudGatewayHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def do_GET(self) -> None:
                prefix = "/minimax_api/tools_proxy/demo_http_tool"
                if not self.path.startswith(prefix):
                    self.send_error(404)
                    return
                sub = self.path[len(prefix) :] or "/"
                r = requests.get(f"http://127.0.0.1:{internal_port}{sub}", timeout=5)
                self.send_response(r.status_code)
                for k, v in r.headers.items():
                    if k.lower() not in ("transfer-encoding", "connection", "content-encoding"):
                        self.send_header(k, v)
                self.end_headers()
                self.wfile.write(r.content)

        cloud_gw = ThreadingHTTPServer(("127.0.0.1", 0), _CloudGatewayHandler)
        gw_port = int(cloud_gw.server_address[1])
        threading.Thread(target=cloud_gw.serve_forever, daemon=True).start()

        proxy_pool = OpenToolsProxyPool(
            state_provider=lambda: {
                "base_url": f"http://127.0.0.1:{gw_port}",
                "admin_password": "",
                "is_connected": True,
            },
            start_port=18220,
        )
        try:
            local_url = proxy_pool.ensure_started("demo_http_tool")
            self.assertTrue(local_url.startswith("http://127.0.0.1:"))

            html_resp = requests.get(f"{local_url}/index.html", timeout=5)
            self.assertEqual(html_resp.status_code, 200)
            self.assertIn("OpenTool OK", html_resp.text)

            ok, _ = ns["stop_open_tool_core"]("demo_http_tool")
            self.assertTrue(ok)
            self.assertEqual(ns["get_open_tools_status_dict"]()["demo_http_tool"]["status"], "stopped")
        finally:
            proxy_pool.stop_all()
            cloud_gw.shutdown()
            cloud_gw.server_close()

    def test_viewmodel_saves_workdir_and_serializes_runtime_local_url(self) -> None:
        tools_payload = [
            {
                "id": "fooocus_custom",
                "name": "Fooocus",
                "template_id": "custom",
                "command": "python entry_with_update.py --port 7865",
                "port": 7865,
                "workdir": "/content/Fooocus",
                "drive_dir": "MyDrive/OmniHub/Tools/Fooocus",
            }
        ]
        r = requests.post(
            f"{self.web_base}/api/action",
            json={"action": "save_custom_open_tools", "payload": {"tools": tools_payload}},
            timeout=5,
        )
        self.assertEqual(r.status_code, 200)

        with patch.object(self.vm._open_tools_proxy, "ensure_started", return_value="http://127.0.0.1:18190"):
            self.vm._apply_status_response(
                {
                    "gpu_name": "NVIDIA RTX PRO 6000",
                    "open_tools": {
                        "fooocus_custom": {
                            "id": "fooocus_custom",
                            "name": "Fooocus",
                            "template_id": "custom",
                            "status": "running",
                            "internal_port": 7865,
                            "requested_port": 7865,
                            "message": "服务已就绪 (:7865)",
                            "logs": ["Running on local URL: http://127.0.0.1:7865"],
                        }
                    },
                }
            )
        st = requests.get(f"{self.web_base}/api/state", timeout=5).json()
        self.assertEqual(st["custom_open_tools"][0]["workdir"], "/content/Fooocus")
        self.assertEqual(st["open_tools_runtime"]["fooocus_custom"]["local_url"], "http://127.0.0.1:18190")

    def test_open_tools_catalog_search_and_docker_filtering(self) -> None:
        from windows_app.open_tools_catalog import search_open_tools

        class _FakeResp:
            def __init__(self, payload: Any, status_code: int = 200) -> None:
                self._payload = payload
                self.status_code = status_code

            def json(self) -> Any:
                return self._payload

        hf_spaces_payload = [
            {
                "id": "demo-org/docker-app",
                "sdk": "docker",
                "likes": 999,
                "cardData": {"title": "Docker App", "short_description": "Container tool"},
                "tags": ["whisper"],
            },
            {
                "id": "demo-org/whisper-space",
                "sdk": "gradio",
                "likes": 120,
                "cardData": {"title": "Whisper Space", "app_file": "webui.py", "short_description": "Audio ASR"},
                "tags": ["audio", "asr"],
            },
        ]
        with patch("windows_app.open_tools_catalog.requests.get", return_value=_FakeResp(hf_spaces_payload)):
            items = search_open_tools(query="whisper", category="all")

        hf_items = [x for x in items if x.get("source") == "hf_space"]
        self.assertEqual(len(hf_items), 2)
        self.assertEqual(hf_items[0]["repo_id"], "demo-org/whisper-space")
        self.assertTrue(hf_items[0]["runnable"])
        self.assertEqual(hf_items[0]["command"], "python webui.py")
        self.assertEqual(hf_items[1]["repo_id"], "demo-org/docker-app")
        self.assertFalse(hf_items[1]["runnable"])

    def test_inspect_open_tool_source_hf_space_and_github(self) -> None:
        from windows_app.open_tools_catalog import inspect_open_tool_source

        class _FakeResp:
            def __init__(self, payload: Any, status_code: int = 200) -> None:
                self._payload = payload
                self.status_code = status_code

            def json(self) -> Any:
                return self._payload

        def _fake_get(url: str, *args: Any, **kwargs: Any) -> _FakeResp:
            if "/api/spaces/owner/st-tool" in url:
                return _FakeResp(
                    {
                        "id": "owner/st-tool",
                        "sdk": "streamlit",
                        "likes": 42,
                        "cardData": {"title": "My Streamlit", "app_file": "main.py"},
                    }
                )
            if "api.github.com/repos/foo/bar/contents" in url:
                return _FakeResp([{"name": "README.md"}, {"name": "webui.py"}, {"name": "requirements.txt"}])
            if "api.github.com/repos/foo/bar" in url:
                return _FakeResp(
                    {"name": "BarUI", "description": "Demo audio app", "stargazers_count": 300, "topics": ["tts"]}
                )
            return _FakeResp({}, status_code=404)

        with patch("windows_app.open_tools_catalog.requests.get", side_effect=_fake_get):
            sp = inspect_open_tool_source("https://huggingface.co/spaces/owner/st-tool")
            gh = inspect_open_tool_source("https://github.com/foo/bar")

        self.assertIsNotNone(sp)
        assert sp is not None
        self.assertEqual(sp["sdk"], "streamlit")
        self.assertEqual(sp["port"], 8501)
        self.assertIn("streamlit run main.py", sp["command"])

        self.assertIsNotNone(gh)
        assert gh is not None
        self.assertEqual(gh["repo_url"], "https://github.com/foo/bar.git")
        self.assertEqual(gh["command"], "python webui.py --port {port}")

    def test_prepare_repo_open_tool_dir_clones_and_installs_deps_once(self) -> None:
        ns = _load_open_tools_cloud_ns()
        prep_fn = ns["_prepare_repo_open_tool_dir"]
        target = Path(self.tmp.name) / "cloned_tool"
        logs: deque = deque(maxlen=50)
        st: Dict[str, Any] = {"message": ""}
        calls: list[list[str]] = []

        def _fake_run(cmd: list[str], *args: Any, **kwargs: Any) -> Any:
            calls.append(list(cmd))
            if len(cmd) >= 2 and cmd[0] == "git" and cmd[1] == "clone":
                (target / ".git").mkdir(parents=True, exist_ok=True)
                (target / "requirements.txt").write_text("gradio>=4.0\n", encoding="utf-8")

            class _Ok:
                returncode = 0
                stdout = ""
                stderr = ""

            return _Ok()

        with patch.object(ns["subprocess"], "run", side_effect=_fake_run):
            out1 = prep_fn("mytool", "https://github.com/foo/bar.git", str(target), "python app.py", st, logs)
            out2 = prep_fn("mytool", "https://github.com/foo/bar.git", str(target), "python app.py", st, logs)

        self.assertEqual(out1, str(target))
        self.assertEqual(out2, str(target))
        self.assertTrue((target / ".omnihub_deps_ok").is_file())
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][:3], ["git", "clone", "--depth"])
        self.assertEqual(calls[1][-2:], ["-r", str(target / "requirements.txt")])

    def test_web_server_actions_fetch_open_tools_and_save_repo_url(self) -> None:
        res = requests.post(
            f"{self.web_base}/api/action",
            json={"action": "fetch_open_tools", "payload": {"category": "curated", "query": "whisper"}},
            timeout=5,
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["ok"])
        self.assertTrue(any(it["id"] == "whisper_webui" for it in data["items"]))

        save_res = requests.post(
            f"{self.web_base}/api/action",
            json={
                "action": "save_custom_open_tools",
                "payload": {
                    "tools": [
                        {
                            "id": "whisper_webui",
                            "name": "Whisper WebUI",
                            "template_id": "custom",
                            "command": "python app.py --server_port {port}",
                            "port": 7864,
                            "workdir": "/content/tools/whisper_webui",
                            "drive_dir": "MyDrive/OmniHub/Tools/Whisper-WebUI",
                            "repo_url": "https://github.com/jhj0517/Whisper-WebUI.git",
                        }
                    ]
                },
            },
            timeout=5,
        )
        self.assertEqual(save_res.status_code, 200)
        st = requests.get(f"{self.web_base}/api/state", timeout=5).json()
        self.assertEqual(
            st["custom_open_tools"][0]["repo_url"],
            "https://github.com/jhj0517/Whisper-WebUI.git",
        )


if __name__ == "__main__":
    unittest.main()
