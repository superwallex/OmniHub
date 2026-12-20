import json
import tempfile
import unittest
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from unittest.mock import patch

import requests

from windows_app.agent_workbench import (
    AgentWorkbenchManager,
    BaseAgentEngine,
    ClaudeCodeStreamEngine,
    build_control_response_payload,
)
from windows_app.models import MODEL_SPEC_MAP
from windows_app.viewmodel import OmniHubViewModel
from windows_app.web_server import WebStudioServer


class _FakeVm:
    def __init__(self) -> None:
        self.is_connected = True
        self.local_gateway_running = True
        self.loaded_model_ids = ["qwen3_coder_30b_gguf"]
        self.all_available_models = [MODEL_SPEC_MAP["qwen3_coder_30b_gguf"]]
        self.logs: List[str] = []
        self.emit_count = 0

        class _Sig:
            def __init__(self, owner: "_FakeVm") -> None:
                self._owner = owner

            def emit(self) -> None:
                self._owner.emit_count += 1

        self.state_changed = _Sig(self)

    def current_claude_env_vars(self, use_local_gateway: bool = True) -> Dict[str, str]:
        return {
            "ANTHROPIC_BASE_URL": "http://127.0.0.1:18090",
            "ANTHROPIC_AUTH_TOKEN": "sk-omnihub-local",
            "ANTHROPIC_MODEL": "unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF",
        }

    def append_console_line(self, line: str) -> None:
        self.logs.append(line)


class _FakeAgentEngine(BaseAgentEngine):
    engine_type = "claude_code"

    def __init__(self) -> None:
        self.started_args: Optional[Dict[str, Any]] = None
        self.control_replies: List[Dict[str, Any]] = []
        self.stopped = False
        self.on_event: Optional[Callable[[Dict[str, Any]], None]] = None
        self.on_exit: Optional[Callable[[int], None]] = None

    def start_turn(
        self,
        *,
        project_path: str,
        prompt: str,
        env_vars: Dict[str, str],
        model_repo: str,
        permission_mode: str,
        effort: str = "high",
        claude_session_id: str,
        on_event: Callable[[Dict[str, Any]], None],
        on_stderr: Callable[[str], None],
        on_exit: Callable[[int], None],
    ) -> None:
        self.started_args = {
            "project_path": project_path,
            "prompt": prompt,
            "env_vars": env_vars,
            "model_repo": model_repo,
            "permission_mode": permission_mode,
            "effort": effort,
            "claude_session_id": claude_session_id,
        }
        self.on_event = on_event
        self.on_exit = on_exit

    def send_control_response(
        self,
        request_id: str,
        allow: bool,
        updated_input: Optional[Dict[str, Any]] = None,
        deny_message: str = "",
    ) -> bool:
        self.control_replies.append(
            build_control_response_payload(
                request_id=request_id,
                allow=allow,
                updated_input=updated_input,
                deny_message=deny_message,
            )
        )
        return True

    def stop(self) -> None:
        self.stopped = True


class AgentWorkbenchTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.proj_a = self.root / "proj_alpha"
        self.proj_b = self.root / "proj_beta"
        self.proj_a.mkdir()
        self.proj_b.mkdir()
        self.store = self.root / "workbench.json"
        self.engines: List[_FakeAgentEngine] = []
        self.vm = _FakeVm()
        self.mgr = AgentWorkbenchManager(
            vm=self.vm,
            storage_path=self.store,
            engine_factory=self._make_engine,
        )

    def tearDown(self) -> None:
        self.mgr.shutdown()
        self.tmp.cleanup()

    def _make_engine(self, _engine_type: str) -> _FakeAgentEngine:
        eng = _FakeAgentEngine()
        self.engines.append(eng)
        return eng

    def test_project_crud_and_persistence(self) -> None:
        ok, _, pid_a = self.mgr.add_project(str(self.proj_a))
        self.assertTrue(ok)
        self.assertIsNotNone(pid_a)
        # Adding same folder reuses project without duplicating
        ok2, _, pid_a2 = self.mgr.add_project(str(self.proj_a))
        self.assertTrue(ok2)
        self.assertEqual(pid_a, pid_a2)
        self.assertEqual(len(self.mgr.projects), 1)

        ok_b, _, pid_b = self.mgr.add_project(str(self.proj_b))
        self.assertTrue(ok_b)
        self.assertEqual(len(self.mgr.projects), 2)

        # Reload from storage preserves projects and sessions
        mgr2 = AgentWorkbenchManager(vm=self.vm, storage_path=self.store)
        self.assertEqual(len(mgr2.projects), 2)
        self.assertEqual(len(mgr2.sessions), 2)

        # Removing project preserves folder on disk
        mgr2.remove_project(pid_b or "")
        self.assertEqual(len(mgr2.projects), 1)
        self.assertTrue(self.proj_b.is_dir())

    def test_stream_events_and_no_duplicate_text(self) -> None:
        _, _, pid = self.mgr.add_project(str(self.proj_a))
        sess_id = self.mgr.active_session_id
        ok, msg = self.mgr.send_message(sess_id, "Check app.py")
        self.assertTrue(ok, msg)
        eng = self.engines[-1]
        assert eng.on_event is not None and eng.on_exit is not None

        eng.on_event({"type": "system", "subtype": "init", "session_id": "claude-sid-01"})
        eng.on_event({
            "type": "stream_event",
            "event": {"type": "content_block_start", "content_block": {"type": "thinking"}},
        })
        eng.on_event({
            "type": "stream_event",
            "event": {"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "Inspecting..."}},
        })
        eng.on_event({
            "type": "stream_event",
            "event": {"type": "content_block_start", "content_block": {"type": "text"}},
        })
        eng.on_event({
            "type": "stream_event",
            "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Let me read "}},
        })
        eng.on_event({
            "type": "stream_event",
            "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "app.py."}},
        })
        eng.on_event({
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "thinking", "thinking": "Inspecting..."},
                    {"type": "text", "text": "Let me read app.py."},
                    {"type": "tool_use", "id": "tu_1", "name": "Read", "input": {"file_path": "app.py"}},
                ]
            },
        })
        eng.on_event({
            "type": "user",
            "message": {
                "content": [{"type": "tool_result", "tool_use_id": "tu_1", "content": "print('ok')", "is_error": False}]
            },
        })
        eng.on_event({"type": "result", "is_error": False, "result": "Let me read app.py."})
        eng.on_exit(0)

        sess = self.mgr.sessions[sess_id]
        self.assertEqual(sess.claude_session_id, "claude-sid-01")
        self.assertEqual(sess.status, "idle")
        asst = sess.messages[-1]
        self.assertEqual(asst.content, "Let me read app.py.")
        self.assertEqual(asst.thinking, "Inspecting...")
        self.assertEqual(len(asst.tool_calls), 1)
        self.assertEqual(asst.tool_calls[0].status, "done")
        self.assertEqual(asst.tool_calls[0].output, "print('ok')")

    def test_smart_auto_and_plan_permission_flows(self) -> None:
        self.mgr.add_project(str(self.proj_a))
        sid = self.mgr.active_session_id
        self.mgr.send_message(sid, "Refactor")
        eng = self.engines[-1]
        assert eng.on_event is not None

        # Smart mode auto-approves Read
        eng.on_event({
            "type": "control_request",
            "request_id": "req_read",
            "request": {"subtype": "can_use_tool", "tool_name": "Read", "input": {"file_path": "a.py"}},
        })
        self.assertEqual(len(eng.control_replies), 1)
        self.assertEqual(eng.control_replies[0]["response"]["response"]["behavior"], "allow")
        self.assertEqual(self.mgr.sessions[sid].status, "running")

        # Smart mode pauses on Bash for user approval
        eng.on_event({
            "type": "assistant",
            "message": {"content": [{"type": "tool_use", "id": "tu_bash", "name": "Bash", "input": {"command": "pytest"}}]},
        })
        eng.on_event({
            "type": "control_request",
            "request_id": "req_bash_1",
            "request": {"subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "pytest"}},
        })
        self.assertEqual(self.mgr.sessions[sid].status, "waiting_approval")
        self.assertIsNotNone(self.mgr.sessions[sid].pending_approval)

        # User picks "allow_session" -> sends control_response + remembers Bash
        ok, _ = self.mgr.respond_approval(sid, "req_bash_1", "allow_session")
        self.assertTrue(ok)
        self.assertEqual(eng.control_replies[-1]["response"]["response"]["behavior"], "allow")
        self.assertIn("Bash", self.mgr.sessions[sid].session_allowed_tools)

        # Second Bash call in same session auto-approves
        eng.on_event({
            "type": "control_request",
            "request_id": "req_bash_2",
            "request": {"subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "ruff check"}},
        })
        self.assertEqual(eng.control_replies[-1]["response"]["request_id"], "req_bash_2")
        self.assertEqual(eng.control_replies[-1]["response"]["response"]["behavior"], "allow")

        # Plan mode auto-denies Edit
        eng.on_event({"type": "result", "is_error": False, "result": "done"})
        self.mgr.set_permission_mode(sid, "plan")
        self.mgr.send_message(sid, "Analyze only")
        eng2 = self.engines[-1]
        assert eng2.on_event is not None
        eng2.on_event({
            "type": "control_request",
            "request_id": "req_edit_plan",
            "request": {"subtype": "can_use_tool", "tool_name": "Edit", "input": {"file_path": "x.py"}},
        })
        self.assertEqual(eng2.control_replies[-1]["response"]["response"]["behavior"], "deny")

    def test_concurrent_two_projects_and_readiness_guards(self) -> None:
        self.mgr.add_project(str(self.proj_a))
        sid_a = self.mgr.active_session_id
        self.mgr.add_project(str(self.proj_b))
        sid_b = self.mgr.active_session_id

        ok_a, _ = self.mgr.send_message(sid_a, "Task A")
        ok_b, _ = self.mgr.send_message(sid_b, "Task B")
        self.assertTrue(ok_a)
        self.assertTrue(ok_b)
        snap = self.mgr.snapshot()
        self.assertEqual(snap["running_count"], 2)

        self.mgr.stop_session(sid_a)
        self.assertEqual(self.mgr.sessions[sid_a].status, "idle")
        self.assertEqual(self.mgr.sessions[sid_b].status, "running")

        # Missing loaded LLM blocks new send
        self.vm.loaded_model_ids = []
        self.mgr.stop_session(sid_b)
        ok_fail, err = self.mgr.send_message(sid_b, "Should fail")
        self.assertFalse(ok_fail)
        self.assertTrue(len(err) > 0)

    def test_web_server_agent_workbench_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_cfg, patch(
            "windows_app.viewmodel.get_app_config_dir",
            return_value=Path(tmp_cfg),
        ):
            vm = OmniHubViewModel()
            server = WebStudioServer(vm, host="127.0.0.1", port=0)
            base = server.start()
            try:
                st = requests.get(f"{base}/api/state", timeout=5).json()
                self.assertIn("agent_workbench", st)

                r_add = requests.post(
                    f"{base}/api/action",
                    json={"action": "agent_add_project", "payload": {"path": str(self.proj_a)}},
                    timeout=5,
                )
                self.assertEqual(r_add.status_code, 200)
                pid = r_add.json().get("project_id")
                self.assertTrue(pid)

                r_sess = requests.post(
                    f"{base}/api/action",
                    json={"action": "agent_create_session", "payload": {"project_id": pid, "permission_mode": "auto"}},
                    timeout=5,
                )
                self.assertEqual(r_sess.status_code, 200)
                sid = r_sess.json().get("session_id")
                self.assertTrue(sid)

                requests.post(
                    f"{base}/api/action",
                    json={"action": "agent_set_permission_mode", "payload": {"session_id": sid, "mode": "plan"}},
                    timeout=5,
                )
                self.assertEqual(vm.agent_workbench.sessions[sid].permission_mode, "plan")

                requests.post(
                    f"{base}/api/action",
                    json={"action": "agent_rename_session", "payload": {"session_id": sid, "title": "Auth Fix"}},
                    timeout=5,
                )
                self.assertEqual(vm.agent_workbench.sessions[sid].title, "Auth Fix")

                requests.post(
                    f"{base}/api/action",
                    json={"action": "agent_set_effort", "payload": {"session_id": sid, "effort": "xhigh"}},
                    timeout=5,
                )
                self.assertEqual(vm.agent_workbench.sessions[sid].effort, "xhigh")

                requests.post(
                    f"{base}/api/action",
                    json={"action": "agent_set_model", "payload": {"session_id": sid, "model_id": "qwen3_coder_30b_gguf"}},
                    timeout=5,
                )
                self.assertEqual(vm.agent_workbench.sessions[sid].model_id, "qwen3_coder_30b_gguf")

                requests.post(
                    f"{base}/api/action",
                    json={"action": "agent_archive_session", "payload": {"session_id": sid, "archived": True}},
                    timeout=5,
                )
                self.assertTrue(vm.agent_workbench.sessions[sid].archived)

                # Verify --effort and --permission-prompt-tool stdio flags on ClaudeCodeStreamEngine
                cmd = ClaudeCodeStreamEngine().build_command(
                    ["claude"],
                    Path("settings.json"),
                    "unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF",
                    "smart",
                    "",
                    effort="max",
                )
                self.assertIn("--effort", cmd)
                self.assertIn("max", cmd)
                self.assertIn("--permission-prompt-tool", cmd)
                self.assertIn("stdio", cmd)
                self.assertNotIn("--permission-prompts", cmd)

                # Clean up test project from vm storage so local user state stays clean
                requests.post(
                    f"{base}/api/action",
                    json={"action": "agent_remove_project", "payload": {"project_id": pid}},
                    timeout=5,
                )
            finally:
                vm.shutdown()
                server.stop()

    def test_concurrent_approval_queue_and_batch_allow_session(self) -> None:
        self.mgr.add_project(str(self.proj_a))
        sid = self.mgr.active_session_id
        self.mgr.send_message(sid, "Create files and install")
        eng = self.engines[-1]
        assert eng.on_event is not None

        eng.on_event({
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "tool_use", "id": "tu_w1", "name": "Write", "input": {"file_path": "package.json"}},
                    {"type": "tool_use", "id": "tu_w2", "name": "Write", "input": {"file_path": "README.md"}},
                    {"type": "tool_use", "id": "tu_b1", "name": "Bash", "input": {"command": "npm install"}},
                ]
            },
        })
        eng.on_event({
            "type": "control_request",
            "request_id": "req_w1",
            "request": {"subtype": "can_use_tool", "tool_name": "Write", "input": {"file_path": "package.json"}},
        })
        eng.on_event({
            "type": "control_request",
            "request_id": "req_w2",
            "request": {"subtype": "can_use_tool", "tool_name": "Write", "input": {"file_path": "README.md"}},
        })
        eng.on_event({
            "type": "control_request",
            "request_id": "req_b1",
            "request": {"subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "npm install"}},
        })

        sess = self.mgr.sessions[sid]
        self.assertEqual(sess.status, "waiting_approval")
        self.assertIsNotNone(sess.pending_approval)
        assert sess.pending_approval is not None
        self.assertEqual(sess.pending_approval.request_id, "req_w1")
        self.assertEqual(sess.to_dict(persist=False)["pending_approval_count"], 3)

        # Allow Write for session -> batch-approves both req_w1 and req_w2, leaving req_b1
        ok, msg = self.mgr.respond_approval(sid, "req_w1", "allow_session")
        self.assertTrue(ok, msg)
        self.assertEqual(
            [r["response"]["request_id"] for r in eng.control_replies],
            ["req_w1", "req_w2"],
        )
        self.assertTrue(all(r["response"]["response"]["behavior"] == "allow" for r in eng.control_replies))
        self.assertEqual(sess.status, "waiting_approval")
        self.assertIsNotNone(sess.pending_approval)
        assert sess.pending_approval is not None
        self.assertEqual(sess.pending_approval.request_id, "req_b1")
        self.assertEqual(sess.to_dict(persist=False)["pending_approval_count"], 1)

        # Deny req_b1 -> queue becomes empty and session resumes running
        ok2, msg2 = self.mgr.respond_approval(sid, "req_b1", "deny")
        self.assertTrue(ok2, msg2)
        self.assertEqual(eng.control_replies[-1]["response"]["request_id"], "req_b1")
        self.assertEqual(eng.control_replies[-1]["response"]["response"]["behavior"], "deny")
        self.assertIsNone(sess.pending_approval)
        self.assertEqual(sess.to_dict(persist=False)["pending_approval_count"], 0)
        self.assertEqual(sess.status, "running")

    def test_misleading_model_error_rewritten_to_cloud_disconnect_guidance(self) -> None:
        self.mgr.add_project(str(self.proj_a))
        sid = self.mgr.active_session_id
        ok, err = self.mgr.send_message(sid, "Build scaffold")
        self.assertTrue(ok, err)
        eng = self.engines[-1]
        assert eng.on_event is not None

        # Simulate cloud GPU disconnect during generation -> Claude Code emits misleading model error
        self.vm.is_connected = False
        eng.on_event({
            "type": "assistant",
            "message": {
                "content": [
                    {
                        "type": "text",
                        "text": "There's an issue with the selected model (unsloth/Qwen3-Coder-Next-GGUF). It may not exist or you may not have access to it.",
                    }
                ]
            },
        })
        eng.on_event({
            "type": "result",
            "is_error": True,
            "result": "There's an issue with the selected model (unsloth/Qwen3-Coder-Next-GGUF).",
        })

        sess = self.mgr.sessions[sid]
        self.assertEqual(sess.status, "error")
        self.assertTrue("云端 GPU" in sess.status_detail or "disconnected" in sess.status_detail.lower())
        last_msg = sess.messages[-1]
        self.assertTrue(last_msg.is_error)
        self.assertIn("⚠️", last_msg.content)


if __name__ == "__main__":
    unittest.main()
