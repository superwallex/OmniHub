"""
Multi-project concurrent Agent Workbench backend.

Runs local headless coding agents (starting with Claude Code CLI via bidirectional
`stream-json` NDJSON IPC, structured behind `BaseAgentEngine` so additional engines
such as Codex can plug in cleanly) without requiring an Anthropic login or terminal window.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from windows_app.claude_setup import resolve_claude_command
from windows_app.models import ModelModality, get_app_config_dir, tr

WIN_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

READONLY_TOOLS: Set[str] = {
    "Read",
    "Glob",
    "Grep",
    "LS",
    "WebSearch",
    "WebFetch",
    "ToolSearch",
    "ListAgents",
    "Monitor",
}

PERMISSION_MODES = ("smart", "auto", "plan")
EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")
MAX_TOOL_OUTPUT_CHARS = 4000
MAX_MESSAGES_PER_SESSION = 60


def _truncate_text(text: str, limit: int = MAX_TOOL_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... (truncated {len(text) - limit} chars)"


def _summarize_tool_input(tool_name: str, tool_input: Dict[str, Any]) -> str:
    if not isinstance(tool_input, dict) or not tool_input:
        return ""
    for key in ("file_path", "path", "command", "pattern", "query", "url", "description", "prompt"):
        val = tool_input.get(key)
        if isinstance(val, str) and val.strip():
            one_line = " ".join(val.strip().splitlines())
            return one_line[:90] + ("..." if len(one_line) > 90 else "")
    for val in tool_input.values():
        if isinstance(val, str) and val.strip():
            one_line = " ".join(val.strip().splitlines())
            return one_line[:90] + ("..." if len(one_line) > 90 else "")
    return tool_name


def _extract_tool_result_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: List[str] = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text") or ""))
            elif isinstance(item, str):
                parts.append(item)
            else:
                try:
                    parts.append(json.dumps(item, ensure_ascii=False))
                except Exception:
                    parts.append(str(item))
        return "\n".join(p for p in parts if p)
    if content is None:
        return ""
    try:
        return json.dumps(content, ensure_ascii=False, indent=2)
    except Exception:
        return str(content)


@dataclass
class AgentProject:
    id: str
    name: str
    path: str
    created_ts: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "path": self.path,
            "created_ts": self.created_ts,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AgentProject":
        raw_path = str(data.get("path") or "").strip()
        name = str(data.get("name") or (Path(raw_path).name if raw_path else "Project"))
        return cls(
            id=str(data.get("id") or f"proj_{uuid.uuid4().hex[:8]}"),
            name=name or raw_path,
            path=raw_path,
            created_ts=float(data.get("created_ts") or time.time()),
        )


@dataclass
class AgentToolCall:
    id: str
    name: str
    input_summary: str = ""
    input_data: Dict[str, Any] = field(default_factory=dict)
    output: str = ""
    status: str = "running"  # "running" | "done" | "error" | "denied"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "input_summary": self.input_summary,
            "input_data": self.input_data,
            "output": _truncate_text(self.output),
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AgentToolCall":
        status = str(data.get("status") or "done")
        if status == "running":
            status = "error"
        return cls(
            id=str(data.get("id") or f"tc_{uuid.uuid4().hex[:8]}"),
            name=str(data.get("name") or "Tool"),
            input_summary=str(data.get("input_summary") or ""),
            input_data=dict(data.get("input_data") or {}),
            output=_truncate_text(str(data.get("output") or "")),
            status=status if status in ("running", "done", "error", "denied") else "done",
        )


@dataclass
class AgentMessage:
    id: str
    role: str  # "user" | "assistant"
    content: str = ""
    thinking: str = ""
    tool_calls: List[AgentToolCall] = field(default_factory=list)
    created_ts: float = field(default_factory=time.time)
    is_error: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "role": self.role,
            "content": self.content,
            "thinking": self.thinking,
            "tool_calls": [tc.to_dict() for tc in self.tool_calls],
            "created_ts": self.created_ts,
            "is_error": self.is_error,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AgentMessage":
        return cls(
            id=str(data.get("id") or f"msg_{uuid.uuid4().hex[:8]}"),
            role="user" if data.get("role") == "user" else "assistant",
            content=str(data.get("content") or ""),
            thinking=str(data.get("thinking") or ""),
            tool_calls=[
                AgentToolCall.from_dict(tc)
                for tc in (data.get("tool_calls") or [])
                if isinstance(tc, dict)
            ],
            created_ts=float(data.get("created_ts") or time.time()),
            is_error=bool(data.get("is_error", False)),
        )


@dataclass
class PendingApproval:
    request_id: str
    tool_name: str
    tool_input: Dict[str, Any] = field(default_factory=dict)
    summary: str = ""
    created_ts: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "request_id": self.request_id,
            "tool_name": self.tool_name,
            "tool_input": self.tool_input,
            "summary": self.summary,
            "created_ts": self.created_ts,
        }


@dataclass
class AgentSession:
    id: str
    project_id: str
    title: str
    engine_type: str = "claude_code"
    permission_mode: str = "smart"
    model_id: str = ""
    effort: str = "high"
    archived: bool = False
    claude_session_id: str = ""
    status: str = "idle"  # "idle" | "running" | "waiting_approval" | "error"
    status_detail: str = ""
    created_ts: float = field(default_factory=time.time)
    updated_ts: float = field(default_factory=time.time)
    messages: List[AgentMessage] = field(default_factory=list)
    pending_approval: Optional[PendingApproval] = None
    pending_approvals: List[PendingApproval] = field(default_factory=list)
    session_allowed_tools: Set[str] = field(default_factory=set)

    def to_dict(self, persist: bool = False) -> Dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "title": self.title,
            "engine_type": self.engine_type,
            "permission_mode": self.permission_mode,
            "model_id": self.model_id,
            "effort": self.effort,
            "archived": self.archived,
            "claude_session_id": self.claude_session_id,
            "status": "idle" if persist and self.status in ("running", "waiting_approval") else self.status,
            "status_detail": "" if persist else self.status_detail,
            "created_ts": self.created_ts,
            "updated_ts": self.updated_ts,
            "messages": [m.to_dict() for m in self.messages[-MAX_MESSAGES_PER_SESSION:]],
            "pending_approval": None if persist else (self.pending_approval.to_dict() if self.pending_approval else None),
            "pending_approval_count": 0 if persist else len(self.pending_approvals),
            "session_allowed_tools": sorted(self.session_allowed_tools),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AgentSession":
        perm = str(data.get("permission_mode") or "smart")
        if perm not in PERMISSION_MODES:
            perm = "smart"
        effort = str(data.get("effort") or "high")
        if effort not in EFFORT_LEVELS:
            effort = "high"
        status = str(data.get("status") or "idle")
        if status in ("running", "waiting_approval"):
            status = "idle"
        return cls(
            id=str(data.get("id") or f"sess_{uuid.uuid4().hex[:8]}"),
            project_id=str(data.get("project_id") or ""),
            title=str(data.get("title") or tr("新对话", "New Session")),
            engine_type=str(data.get("engine_type") or "claude_code"),
            permission_mode=perm,
            model_id=str(data.get("model_id") or ""),
            effort=effort,
            archived=bool(data.get("archived", False)),
            claude_session_id=str(data.get("claude_session_id") or ""),
            status=status if status in ("idle", "error") else "idle",
            status_detail="",
            created_ts=float(data.get("created_ts") or time.time()),
            updated_ts=float(data.get("updated_ts") or time.time()),
            messages=[
                AgentMessage.from_dict(m)
                for m in (data.get("messages") or [])
                if isinstance(m, dict)
            ][-MAX_MESSAGES_PER_SESSION:],
            pending_approval=None,
            pending_approvals=[],
            session_allowed_tools={str(x) for x in (data.get("session_allowed_tools") or []) if x},
        )


def build_control_response_payload(
    request_id: str,
    allow: bool,
    updated_input: Optional[Dict[str, Any]] = None,
    deny_message: str = "",
) -> Dict[str, Any]:
    """Build the exact Claude Agent SDK control_response envelope for stdin."""
    if allow:
        resp_body: Dict[str, Any] = {
            "behavior": "allow",
            "updatedInput": updated_input if updated_input is not None else {},
        }
    else:
        resp_body = {
            "behavior": "deny",
            "message": deny_message or "User denied tool execution.",
        }
    return {
        "type": "control_response",
        "response": {
            "subtype": "success",
            "request_id": request_id,
            "response": resp_body,
        },
    }


class BaseAgentEngine:
    """Interface for pluggable coding agent backends."""

    engine_type: str = "base"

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
        raise NotImplementedError

    def send_control_response(
        self,
        request_id: str,
        allow: bool,
        updated_input: Optional[Dict[str, Any]] = None,
        deny_message: str = "",
    ) -> bool:
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError


class ClaudeCodeStreamEngine(BaseAgentEngine):
    """Drives local `claude` CLI in silent bidirectional NDJSON `stream-json` mode."""

    engine_type = "claude_code"

    def __init__(
        self,
        cmd_resolver: Callable[[], Tuple[bool, List[str], str]] = resolve_claude_command,
        settings_dir: Optional[Path] = None,
    ) -> None:
        self._cmd_resolver = cmd_resolver
        self._settings_dir = settings_dir
        self._proc: Optional[subprocess.Popen] = None
        self._stdin_lock = threading.Lock()
        self._stopped = False
        self._stdin_closed = False

    def _write_runtime_settings(self, env_vars: Dict[str, str]) -> Path:
        base_dir = self._settings_dir or get_app_config_dir()
        base_dir.mkdir(parents=True, exist_ok=True)
        cfg_path = base_dir / "agent_runtime_settings.json"
        payload = {"env": dict(env_vars)}
        cfg_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return cfg_path

    def build_command(
        self,
        cmd_prefix: List[str],
        runtime_settings_path: Path,
        model_repo: str,
        permission_mode: str,
        claude_session_id: str,
        effort: str = "high",
    ) -> List[str]:
        cli_perm_mode = {
            "auto": "bypassPermissions",
            "plan": "plan",
            "smart": "default",
        }.get(permission_mode, "default")
        cmd = [
            *cmd_prefix,
            "-p",
            "--verbose",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--include-partial-messages",
            "--settings",
            str(runtime_settings_path),
            "--model",
            model_repo,
            "--permission-mode",
            cli_perm_mode,
            "--permission-prompt-tool",
            "stdio",
        ]
        if effort in EFFORT_LEVELS:
            cmd.extend(["--effort", effort])
        if claude_session_id:
            cmd.extend(["--resume", claude_session_id])
        return cmd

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
        ok, cmd_prefix, _ = self._cmd_resolver()
        if not ok or not cmd_prefix:
            raise RuntimeError(
                tr(
                    "未检测到本机 Claude Code CLI，请先安装后再试。",
                    "Claude Code CLI is not installed on this machine.",
                )
            )

        runtime_settings_path = self._write_runtime_settings(env_vars)
        cmd = self.build_command(
            cmd_prefix=cmd_prefix,
            runtime_settings_path=runtime_settings_path,
            model_repo=model_repo,
            permission_mode=permission_mode,
            claude_session_id=claude_session_id,
            effort=effort,
        )

        proc_env = os.environ.copy()
        proc_env.pop("ANTHROPIC_API_KEY", None)
        for k, v in env_vars.items():
            proc_env[str(k)] = str(v)

        kwargs: Dict[str, Any] = {
            "cwd": project_path,
            "env": proc_env,
            "stdin": subprocess.PIPE,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "bufsize": 1,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = WIN_NO_WINDOW

        self._stopped = False
        self._stdin_closed = False
        self._proc = subprocess.Popen(cmd, **kwargs)

        def _stderr_loop() -> None:
            proc = self._proc
            if not proc or not proc.stderr:
                return
            try:
                for raw in proc.stderr:
                    if self._stopped:
                        break
                    line = raw.rstrip("\r\n")
                    if line:
                        on_stderr(line)
            except Exception:
                pass

        def _stdout_loop() -> None:
            proc = self._proc
            rc = 0
            try:
                if proc and proc.stdout:
                    for raw in proc.stdout:
                        if self._stopped:
                            break
                        line = raw.strip()
                        if not line or not line.startswith("{"):
                            continue
                        try:
                            evt = json.loads(line)
                        except Exception:
                            continue
                        if isinstance(evt, dict):
                            on_event(evt)
                            if evt.get("type") == "result":
                                self.close_stdin()
            except Exception:
                pass
            finally:
                self.close_stdin()
                if proc is not None:
                    try:
                        rc = proc.wait(timeout=5)
                    except Exception:
                        rc = -1 if self._stopped else 1
                on_exit(rc)

        threading.Thread(target=_stderr_loop, daemon=True).start()
        threading.Thread(target=_stdout_loop, daemon=True).start()

        user_msg = {
            "type": "user",
            "message": {"role": "user", "content": prompt},
        }
        self._write_stdin_json(user_msg)

    def _write_stdin_json(self, payload: Dict[str, Any]) -> bool:
        with self._stdin_lock:
            proc = self._proc
            if self._stopped or self._stdin_closed or proc is None or proc.stdin is None:
                return False
            try:
                proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
                proc.stdin.flush()
                return True
            except Exception:
                return False

    def close_stdin(self) -> None:
        with self._stdin_lock:
            if self._stdin_closed:
                return
            self._stdin_closed = True
            proc = self._proc
            if proc is not None and proc.stdin is not None:
                try:
                    proc.stdin.close()
                except Exception:
                    pass

    def send_control_response(
        self,
        request_id: str,
        allow: bool,
        updated_input: Optional[Dict[str, Any]] = None,
        deny_message: str = "",
    ) -> bool:
        payload = build_control_response_payload(
            request_id=request_id,
            allow=allow,
            updated_input=updated_input,
            deny_message=deny_message,
        )
        return self._write_stdin_json(payload)

    def stop(self) -> None:
        self._stopped = True
        self.close_stdin()
        proc = self._proc
        if proc is None:
            return
        try:
            if proc.poll() is None:
                if sys.platform == "win32":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                        capture_output=True,
                        timeout=4,
                        creationflags=WIN_NO_WINDOW,
                    )
                if proc.poll() is None:
                    proc.terminate()
        except Exception:
            pass


class AgentWorkbenchManager:
    """Manages multiple concurrent local projects and headless Agent sessions."""

    def __init__(
        self,
        vm: Any,
        storage_path: Optional[Path] = None,
        engine_factory: Optional[Callable[[str], BaseAgentEngine]] = None,
    ) -> None:
        self.vm = vm
        self._lock = threading.RLock()
        self._storage_path = storage_path or (get_app_config_dir() / "agent_workbench.json")
        self._engine_factory = engine_factory or (lambda _eng: ClaudeCodeStreamEngine())
        self.projects: List[AgentProject] = []
        self.sessions: Dict[str, AgentSession] = {}
        self.active_session_id: str = ""
        self._runners: Dict[str, BaseAgentEngine] = {}
        self._turn_trackers: Dict[str, Dict[str, Any]] = {}
        self._load_state()

    def _emit_change(self, persist: bool = False) -> None:
        if persist:
            self._save_state()
        if self.vm is not None and hasattr(self.vm, "state_changed"):
            try:
                self.vm.state_changed.emit()
            except Exception:
                pass

    def _load_state(self) -> None:
        if not self._storage_path.exists():
            return
        try:
            raw = json.loads(self._storage_path.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(raw, dict):
            return
        projs = [
            AgentProject.from_dict(p)
            for p in (raw.get("projects") or [])
            if isinstance(p, dict) and str(p.get("path") or "").strip()
        ]
        proj_ids = {p.id for p in projs}
        sess_map: Dict[str, AgentSession] = {}
        for s_raw in raw.get("sessions") or []:
            if not isinstance(s_raw, dict):
                continue
            s = AgentSession.from_dict(s_raw)
            if s.project_id in proj_ids:
                sess_map[s.id] = s
        with self._lock:
            self.projects = projs
            self.sessions = sess_map
            active = str(raw.get("active_session_id") or "")
            if active in self.sessions:
                self.active_session_id = active
            elif self.sessions:
                self.active_session_id = next(iter(self.sessions))
            else:
                self.active_session_id = ""

    def _save_state(self) -> None:
        try:
            with self._lock:
                payload = {
                    "projects": [p.to_dict() for p in self.projects],
                    "sessions": [s.to_dict(persist=True) for s in self.sessions.values()],
                    "active_session_id": self.active_session_id,
                }
            self._storage_path.parent.mkdir(parents=True, exist_ok=True)
            self._storage_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def add_project(self, path: str) -> Tuple[bool, str, Optional[str]]:
        raw = (path or "").strip()
        if not raw or not os.path.isdir(raw):
            return False, tr("请选择有效的本地项目文件夹。", "Select a valid local folder."), None
        resolved = str(Path(raw).resolve())
        norm = os.path.normcase(resolved)

        with self._lock:
            for p in self.projects:
                if os.path.normcase(str(Path(p.path).resolve())) == norm:
                    proj_sessions = [s for s in self.sessions.values() if s.project_id == p.id]
                    if proj_sessions:
                        self.active_session_id = proj_sessions[0].id
                    else:
                        new_s = self._create_session_unlocked(p.id)
                        self.active_session_id = new_s.id
                    self._emit_change(persist=True)
                    return True, tr(f"已切换至项目：{p.name}", f"Switched to project: {p.name}"), p.id

            proj = AgentProject(
                id=f"proj_{uuid.uuid4().hex[:8]}",
                name=Path(resolved).name or resolved,
                path=resolved,
            )
            self.projects.append(proj)
            first_sess = self._create_session_unlocked(proj.id)
            self.active_session_id = first_sess.id
            self._emit_change(persist=True)
            return True, tr(f"已打开项目：{proj.name}", f"Opened project: {proj.name}"), proj.id

    def remove_project(self, project_id: str) -> None:
        runners_to_stop: List[BaseAgentEngine] = []
        with self._lock:
            sess_ids = [sid for sid, s in self.sessions.items() if s.project_id == project_id]
            for sid in sess_ids:
                r = self._runners.pop(sid, None)
                if r is not None:
                    runners_to_stop.append(r)
                self._turn_trackers.pop(sid, None)
                self.sessions.pop(sid, None)
            self.projects = [p for p in self.projects if p.id != project_id]
            if self.active_session_id not in self.sessions:
                self.active_session_id = next(iter(self.sessions), "")
            self._emit_change(persist=True)
        for r in runners_to_stop:
            r.stop()

    def _create_session_unlocked(
        self,
        project_id: str,
        title: str = "",
        permission_mode: str = "smart",
    ) -> AgentSession:
        existing_count = sum(1 for s in self.sessions.values() if s.project_id == project_id)
        perm = permission_mode if permission_mode in PERMISSION_MODES else "smart"
        sess = AgentSession(
            id=f"sess_{uuid.uuid4().hex[:8]}",
            project_id=project_id,
            title=(title or "").strip() or tr(f"会话 {existing_count + 1}", f"Session {existing_count + 1}"),
            permission_mode=perm,
        )
        self.sessions[sess.id] = sess
        return sess

    def create_session(
        self,
        project_id: str,
        title: str = "",
        permission_mode: str = "smart",
    ) -> Optional[AgentSession]:
        with self._lock:
            if not any(p.id == project_id for p in self.projects):
                return None
            sess = self._create_session_unlocked(project_id, title=title, permission_mode=permission_mode)
            self.active_session_id = sess.id
            self._emit_change(persist=True)
            return sess

    def select_session(self, session_id: str) -> None:
        with self._lock:
            if session_id in self.sessions:
                self.active_session_id = session_id
                self._emit_change(persist=True)

    def delete_session(self, session_id: str) -> None:
        runner: Optional[BaseAgentEngine] = None
        with self._lock:
            sess = self.sessions.get(session_id)
            if sess is None:
                return
            runner = self._runners.pop(session_id, None)
            self._turn_trackers.pop(session_id, None)
            pid = sess.project_id
            self.sessions.pop(session_id, None)
            remaining = [s for s in self.sessions.values() if s.project_id == pid]
            if not remaining and any(p.id == pid for p in self.projects):
                fresh = self._create_session_unlocked(pid)
                self.active_session_id = fresh.id
            elif self.active_session_id == session_id:
                self.active_session_id = remaining[0].id if remaining else next(iter(self.sessions), "")
            self._emit_change(persist=True)
        if runner is not None:
            runner.stop()

    def _clear_pending_approvals(self, sess: AgentSession) -> None:
        sess.pending_approvals.clear()
        sess.pending_approval = None

    def _format_waiting_detail(self, sess: AgentSession) -> str:
        if not sess.pending_approvals:
            return ""
        head = sess.pending_approvals[0]
        extra = len(sess.pending_approvals) - 1
        if extra > 0:
            return tr(
                f"等待确认：{head.tool_name} (+{extra})",
                f"Awaiting approval: {head.tool_name} (+{extra})",
            )
        return tr(f"等待确认：{head.tool_name}", f"Awaiting approval: {head.tool_name}")

    def clear_session(self, session_id: str) -> None:
        runner: Optional[BaseAgentEngine] = None
        with self._lock:
            sess = self.sessions.get(session_id)
            if sess is None:
                return
            runner = self._runners.pop(session_id, None)
            self._turn_trackers.pop(session_id, None)
            sess.messages.clear()
            sess.claude_session_id = ""
            sess.session_allowed_tools.clear()
            self._clear_pending_approvals(sess)
            sess.status = "idle"
            sess.status_detail = ""
            sess.updated_ts = time.time()
            self._emit_change(persist=True)
        if runner is not None:
            runner.stop()

    def set_permission_mode(self, session_id: str, mode: str) -> None:
        if mode not in PERMISSION_MODES:
            return
        with self._lock:
            sess = self.sessions.get(session_id)
            if sess is None:
                return
            sess.permission_mode = mode
            sess.updated_ts = time.time()
            self._emit_change(persist=True)

    def rename_session(self, session_id: str, title: str) -> bool:
        clean = " ".join((title or "").strip().splitlines())[:48]
        if not clean:
            return False
        with self._lock:
            sess = self.sessions.get(session_id)
            if sess is None:
                return False
            sess.title = clean
            sess.updated_ts = time.time()
            self._emit_change(persist=True)
            return True

    def set_session_archived(self, session_id: str, archived: bool) -> bool:
        with self._lock:
            sess = self.sessions.get(session_id)
            if sess is None:
                return False
            sess.archived = bool(archived)
            sess.updated_ts = time.time()
            if sess.archived and self.active_session_id == session_id:
                same_proj = [
                    s for s in self.sessions.values()
                    if s.project_id == sess.project_id and not s.archived and s.id != session_id
                ]
                any_other = [s for s in self.sessions.values() if not s.archived and s.id != session_id]
                self.active_session_id = (same_proj[0].id if same_proj else (any_other[0].id if any_other else ""))
            elif (not sess.archived) and not self.active_session_id:
                self.active_session_id = session_id
            self._emit_change(persist=True)
            return True

    def set_session_model(self, session_id: str, model_id: str) -> None:
        with self._lock:
            sess = self.sessions.get(session_id)
            if sess is None:
                return
            sess.model_id = (model_id or "").strip()
            sess.updated_ts = time.time()
            self._emit_change(persist=True)

    def set_session_effort(self, session_id: str, effort: str) -> None:
        if effort not in EFFORT_LEVELS:
            return
        with self._lock:
            sess = self.sessions.get(session_id)
            if sess is None:
                return
            sess.effort = effort
            sess.updated_ts = time.time()
            self._emit_change(persist=True)

    def _check_ready_for_turn(self, preferred_model_id: str = "") -> Tuple[bool, str, str]:
        vm = self.vm
        if not getattr(vm, "is_connected", False):
            return False, tr("请先连接云端 GPU 实例。", "Connect to a Colab GPU runtime first."), ""
        if not getattr(vm, "local_gateway_running", False):
            return False, tr("本地网关未运行，请先启用本地网关。", "Local gateway is not running."), ""

        loaded_ids = set(getattr(vm, "loaded_model_ids", []) or [])
        all_models = getattr(vm, "all_available_models", []) or []
        if preferred_model_id:
            target = next((m for m in all_models if m.id == preferred_model_id), None)
            if target is not None:
                if target.id not in loaded_ids:
                    return (
                        False,
                        tr(
                            f"所选模型 {target.name} 尚未加载到 GPU，请先前往算力与模型页加载或切换为已加载模型。",
                            f"Selected model {target.name} is not loaded on GPU.",
                        ),
                        "",
                    )
                return True, "", target.repo_id

        loaded_llm = next(
            (m for m in all_models if m.modality == ModelModality.LLM_VLM and m.id in loaded_ids),
            None,
        )
        if loaded_llm is None:
            return (
                False,
                tr("请先在算力与模型页将编程或语言模型加载到 GPU。", "Load a coding/LLM model onto GPU first."),
                "",
            )
        return True, "", loaded_llm.repo_id

    def send_message(self, session_id: str, content: str) -> Tuple[bool, str]:
        text = (content or "").strip()
        if not text:
            return False, tr("请输入任务指令。", "Enter a task instruction.")

        with self._lock:
            sess = self.sessions.get(session_id)
            if sess is None:
                return False, tr("未找到目标会话。", "Session not found.")
            preferred_mid = sess.model_id

        ready, err_msg, model_repo = self._check_ready_for_turn(preferred_mid)
        if not ready:
            return False, err_msg

        with self._lock:
            sess = self.sessions.get(session_id)
            if sess is None:
                return False, tr("未找到目标会话。", "Session not found.")
            if sess.status in ("running", "waiting_approval") or session_id in self._runners:
                return False, tr("当前会话正在执行任务，请等待或先停止。", "Session is busy.")
            proj = next((p for p in self.projects if p.id == sess.project_id), None)
            if proj is None or not os.path.isdir(proj.path):
                return False, tr("项目目录不存在或已被移动。", "Project directory does not exist.")

            now = time.time()
            is_default_title = sess.title.startswith("会话 ") or sess.title.startswith("Session ") or not sess.messages
            if is_default_title:
                first_line = " ".join(text.splitlines()).strip()
                sess.title = first_line[:24] + ("..." if len(first_line) > 24 else "")

            user_msg = AgentMessage(id=f"msg_{uuid.uuid4().hex[:8]}", role="user", content=text, created_ts=now)
            asst_msg = AgentMessage(id=f"msg_{uuid.uuid4().hex[:8]}", role="assistant", content="", created_ts=now)
            sess.messages.append(user_msg)
            sess.messages.append(asst_msg)
            if len(sess.messages) > MAX_MESSAGES_PER_SESSION:
                sess.messages = sess.messages[-MAX_MESSAGES_PER_SESSION:]

            sess.status = "running"
            sess.status_detail = tr("正在派发给 Agent...", "Dispatching to Agent...")
            self._clear_pending_approvals(sess)
            sess.updated_ts = now

            engine = self._engine_factory(sess.engine_type)
            self._runners[session_id] = engine
            self._turn_trackers[session_id] = {
                "assistant_msg_id": asst_msg.id,
                "streamed_text_step": "",
                "streamed_thinking_step": "",
                "active_block_type": "",
                "result_received": False,
                "engine": engine,
            }
            env_vars = dict(self.vm.current_claude_env_vars(use_local_gateway=True))
            env_vars["ANTHROPIC_MODEL"] = model_repo
            for mk in (
                "ANTHROPIC_DEFAULT_SONNET_MODEL",
                "ANTHROPIC_DEFAULT_OPUS_MODEL",
                "ANTHROPIC_DEFAULT_HAIKU_MODEL",
                "CLAUDE_CODE_SUBAGENT_MODEL",
            ):
                env_vars[mk] = model_repo

            project_path = proj.path
            perm_mode = sess.permission_mode
            effort_lvl = sess.effort
            claude_sid = sess.claude_session_id
            self._emit_change(persist=True)

        try:
            engine.start_turn(
                project_path=project_path,
                prompt=text,
                env_vars=env_vars,
                model_repo=model_repo,
                permission_mode=perm_mode,
                effort=effort_lvl,
                claude_session_id=claude_sid,
                on_event=lambda evt: self._handle_engine_event(session_id, engine, evt),
                on_stderr=lambda line: self._handle_engine_stderr(session_id, line),
                on_exit=lambda rc: self._handle_engine_exit(session_id, engine, rc),
            )
        except Exception as exc:
            with self._lock:
                self._runners.pop(session_id, None)
                self._turn_trackers.pop(session_id, None)
                sess2 = self.sessions.get(session_id)
                if sess2 is not None:
                    sess2.status = "error"
                    sess2.status_detail = str(exc)
                    if sess2.messages and sess2.messages[-1].role == "assistant" and not sess2.messages[-1].content:
                        sess2.messages[-1].content = str(exc)
                        sess2.messages[-1].is_error = True
                    self._emit_change(persist=True)
            return False, str(exc)

        return True, ""

    def _rewrite_turn_error(
        self,
        raw_error: str,
        existing_content: str = "",
    ) -> Tuple[str, str]:
        """Translate misleading model/gateway errors into clear cloud disconnect guidance."""
        raw = (raw_error or "").strip()
        existing = (existing_content or "").strip()
        probe = f"{raw}\n{existing}".lower()
        gw_err = str(getattr(self.vm, "local_gateway_error", "") or "").strip()
        is_connected = bool(getattr(self.vm, "is_connected", True))

        is_no_llm = any(
            k in probe
            for k in (
                "尚未加载编程模型",
                "no llm or coding model is loaded",
                "no coding model loaded",
            )
        )
        is_disconnect = any(
            k in probe
            for k in (
                "there's an issue with the selected model",
                "may not exist or you may not have access",
                "[omnihub 网关]",
                "omnihub local proxy failed",
                "not connected to a colab gpu runtime",
                "tunnel expired",
                "tunnel unreachable",
                "gateway disconnected",
                "connectionreseterror",
                "remotedisconnected",
                "failed to establish a new connection",
            )
        ) or (not is_connected and any(k in probe for k in ("model", "502", "503", "404", "connection", "api error")))

        if is_no_llm:
            detail = tr(
                "云端 GPU 尚未加载编程模型，请先前往「算力与模型」页加载模型后继续。",
                "No coding model is loaded on Colab GPU yet. Load a model to continue.",
            )
            marker = f"⚠️ {detail}"
            body = existing or raw or detail
            if marker not in body:
                body = f"{marker}\n\n（原始返回：{raw or existing}）" if (raw or existing) else marker
            return detail, body

        if is_disconnect:
            detail = tr(
                "云端 GPU 实例已断开或被释放，请前往「算力与模型」页重新唤醒并加载模型后继续。",
                "Cloud GPU runtime disconnected or released. Wake & load a model to continue.",
            )
            marker = f"⚠️ {detail}"
            orig = raw or gw_err or existing
            if existing:
                if marker in existing:
                    body = existing
                else:
                    body = f"{existing}\n\n{marker}"
            else:
                body = f"{marker}\n\n（原始返回：{orig}）" if orig else marker
            return detail, body

        detail = raw[:120] or tr("任务执行失败", "Execution failed")
        body = existing or raw or detail
        return detail, body

    def _find_turn_assistant(self, sess: AgentSession, msg_id: str) -> Optional[AgentMessage]:
        for m in reversed(sess.messages):
            if m.id == msg_id:
                return m
        for m in reversed(sess.messages):
            if m.role == "assistant":
                return m
        return None

    def _handle_engine_stderr(self, session_id: str, line: str) -> None:
        if hasattr(self.vm, "append_console_line"):
            try:
                self.vm.append_console_line(f"[Agent:{session_id[-4:]}] {line}")
            except Exception:
                pass

    def _handle_engine_event(self, session_id: str, engine: BaseAgentEngine, evt: Dict[str, Any]) -> None:
        auto_reply: Optional[Tuple[str, bool, Optional[Dict[str, Any]], str]] = None
        should_persist = False

        with self._lock:
            sess = self.sessions.get(session_id)
            tracker = self._turn_trackers.get(session_id)
            if sess is None or tracker is None or tracker.get("engine") is not engine:
                return
            asst_msg = self._find_turn_assistant(sess, str(tracker.get("assistant_msg_id") or ""))
            if asst_msg is None:
                return

            etype = str(evt.get("type") or "")

            if etype == "system":
                sub = str(evt.get("subtype") or "")
                if sub == "init":
                    sid = str(evt.get("session_id") or "").strip()
                    if sid:
                        sess.claude_session_id = sid
                        should_persist = True
                    sess.status_detail = tr("Agent 已连接工作区，思考中...", "Connected, thinking...")
                elif sub == "api_retry":
                    att = evt.get("attempt", 1)
                    max_r = evt.get("max_retries", 10)
                    err_status = evt.get("error_status")
                    err_kind = str(evt.get("error") or "").strip()
                    suffix = ""
                    if err_status:
                        suffix = f" · HTTP {err_status}"
                    elif err_kind:
                        suffix = f" · {err_kind}"
                    sess.status_detail = tr(
                        f"网关重试中 ({att}/{max_r}{suffix})...",
                        f"Retrying gateway ({att}/{max_r}{suffix})...",
                    )

            elif etype == "stream_event":
                inner = evt.get("event") or {}
                itype = str(inner.get("type") or "")
                if itype == "content_block_start":
                    cblock = inner.get("content_block") or {}
                    btype = str(cblock.get("type") or "")
                    tracker["active_block_type"] = btype
                    if btype == "text":
                        if asst_msg.content and not asst_msg.content.endswith("\n"):
                            asst_msg.content += "\n\n"
                        tracker["streamed_text_step"] = ""
                    elif btype == "thinking":
                        if asst_msg.thinking and not asst_msg.thinking.endswith("\n"):
                            asst_msg.thinking += "\n\n"
                        tracker["streamed_thinking_step"] = ""
                elif itype == "content_block_delta":
                    delta = inner.get("delta") or {}
                    dtype = str(delta.get("type") or "")
                    if dtype == "text_delta":
                        chunk = str(delta.get("text") or "")
                        if chunk:
                            asst_msg.content += chunk
                            tracker["streamed_text_step"] = str(tracker.get("streamed_text_step") or "") + chunk
                    elif dtype == "thinking_delta":
                        chunk = str(delta.get("thinking") or "")
                        if chunk:
                            asst_msg.thinking += chunk
                            tracker["streamed_thinking_step"] = str(tracker.get("streamed_thinking_step") or "") + chunk

            elif etype == "assistant":
                msg_obj = evt.get("message") or {}
                blocks = msg_obj.get("content") or []
                text_parts: List[str] = []
                think_parts: List[str] = []
                for blk in blocks:
                    if not isinstance(blk, dict):
                        continue
                    btype = str(blk.get("type") or "")
                    if btype == "text":
                        txt = str(blk.get("text") or "")
                        if txt:
                            text_parts.append(txt)
                    elif btype == "thinking":
                        thk = str(blk.get("thinking") or "")
                        if thk:
                            think_parts.append(thk)
                    elif btype == "tool_use":
                        tid = str(blk.get("id") or f"tc_{uuid.uuid4().hex[:8]}")
                        tname = str(blk.get("name") or "Tool")
                        tinput = blk.get("input") if isinstance(blk.get("input"), dict) else {}
                        summary = _summarize_tool_input(tname, tinput)
                        existing = next((tc for tc in asst_msg.tool_calls if tc.id == tid), None)
                        if existing is None:
                            asst_msg.tool_calls.append(
                                AgentToolCall(
                                    id=tid,
                                    name=tname,
                                    input_summary=summary,
                                    input_data=tinput,
                                    status="running",
                                )
                            )
                        else:
                            existing.name = tname
                            existing.input_data = tinput
                            if summary:
                                existing.input_summary = summary
                        sess.status_detail = tr(f"正在调用：{tname}", f"Running: {tname}")
                        should_persist = True

                full_step_text = "\n".join(text_parts)
                if full_step_text and not tracker.get("streamed_text_step"):
                    if asst_msg.content and not asst_msg.content.endswith("\n"):
                        asst_msg.content += "\n\n"
                    asst_msg.content += full_step_text
                    should_persist = True
                tracker["streamed_text_step"] = ""

                full_step_think = "\n".join(think_parts)
                if full_step_think and not tracker.get("streamed_thinking_step"):
                    if asst_msg.thinking and not asst_msg.thinking.endswith("\n"):
                        asst_msg.thinking += "\n\n"
                    asst_msg.thinking += full_step_think
                tracker["streamed_thinking_step"] = ""

            elif etype == "user":
                msg_obj = evt.get("message") or {}
                for blk in msg_obj.get("content") or []:
                    if not isinstance(blk, dict) or blk.get("type") != "tool_result":
                        continue
                    tid = str(blk.get("tool_use_id") or "")
                    tc = next((item for item in asst_msg.tool_calls if item.id == tid), None)
                    if tc is None:
                        continue
                    out_text = _truncate_text(_extract_tool_result_text(blk.get("content")))
                    is_err = bool(blk.get("is_error", False))
                    tc.output = out_text
                    if tc.status != "denied":
                        tc.status = "error" if is_err else "done"
                    should_persist = True

            elif etype == "control_request":
                req = evt.get("request") if isinstance(evt.get("request"), dict) else evt
                req_id = str(evt.get("request_id") or req.get("request_id") or "")
                subtype = str(req.get("subtype") or evt.get("subtype") or "")
                if subtype == "can_use_tool" and req_id:
                    tname = str(req.get("tool_name") or req.get("tool") or "Tool")
                    tinput = req.get("input") if isinstance(req.get("input"), dict) else {}
                    summary = _summarize_tool_input(tname, tinput)

                    if sess.permission_mode == "auto" or (
                        sess.permission_mode == "smart"
                        and (tname in READONLY_TOOLS or tname in sess.session_allowed_tools)
                    ):
                        auto_reply = (req_id, True, tinput, "")
                    elif sess.permission_mode == "plan" and tname not in READONLY_TOOLS:
                        for tc in reversed(asst_msg.tool_calls):
                            if tc.name == tname and tc.status == "running":
                                tc.status = "denied"
                                break
                        auto_reply = (
                            req_id,
                            False,
                            None,
                            "Plan mode active: write and shell commands are disabled.",
                        )
                    else:
                        pa = PendingApproval(
                            request_id=req_id,
                            tool_name=tname,
                            tool_input=tinput,
                            summary=summary,
                        )
                        if not any(item.request_id == req_id for item in sess.pending_approvals):
                            sess.pending_approvals.append(pa)
                        sess.pending_approval = sess.pending_approvals[0]
                        sess.status = "waiting_approval"
                        sess.status_detail = self._format_waiting_detail(sess)
                        should_persist = True

            elif etype == "result":
                tracker["result_received"] = True
                is_err = bool(evt.get("is_error", False))
                res_text = str(evt.get("result") or "").strip()
                if is_err:
                    sess.status = "error"
                    asst_msg.is_error = True
                    detail, body = self._rewrite_turn_error(res_text, asst_msg.content)
                    asst_msg.content = body
                    sess.status_detail = detail
                else:
                    if res_text and not asst_msg.content:
                        asst_msg.content = res_text
                    sess.status = "idle"
                    sess.status_detail = ""
                for tc in asst_msg.tool_calls:
                    if tc.status == "running":
                        tc.status = "error" if is_err else "done"
                self._clear_pending_approvals(sess)
                self._runners.pop(session_id, None)
                should_persist = True

            sess.updated_ts = time.time()
            self._emit_change(persist=should_persist)

        if auto_reply is not None:
            req_id, allow, upd_in, deny_msg = auto_reply
            engine.send_control_response(req_id, allow=allow, updated_input=upd_in, deny_message=deny_msg)

    def _handle_engine_exit(self, session_id: str, engine: BaseAgentEngine, returncode: int) -> None:
        with self._lock:
            tracker = self._turn_trackers.get(session_id)
            if tracker is None or tracker.get("engine") is not engine:
                return
            self._turn_trackers.pop(session_id, None)
            if self._runners.get(session_id) is engine:
                self._runners.pop(session_id, None)
            sess = self.sessions.get(session_id)
            if sess is None:
                return
            if not tracker.get("result_received"):
                asst_msg = self._find_turn_assistant(sess, str(tracker.get("assistant_msg_id") or ""))
                if returncode != 0 and sess.status in ("running", "waiting_approval"):
                    sess.status = "error"
                    raw_exit = tr(f"Agent 进程异常退出 (code={returncode})", f"Agent exited (code={returncode})")
                    existing_txt = asst_msg.content if asst_msg is not None else ""
                    detail, body = self._rewrite_turn_error(raw_exit, existing_txt)
                    sess.status_detail = detail
                    if asst_msg is not None:
                        asst_msg.content = body
                        asst_msg.is_error = True
                elif sess.status in ("running", "waiting_approval"):
                    sess.status = "idle"
                    sess.status_detail = ""
                if asst_msg is not None:
                    for tc in asst_msg.tool_calls:
                        if tc.status == "running":
                            tc.status = "error" if returncode != 0 else "done"
            self._clear_pending_approvals(sess)
            sess.updated_ts = time.time()
            self._emit_change(persist=True)

    def respond_approval(self, session_id: str, request_id: str, decision: str) -> Tuple[bool, str]:
        if decision not in ("allow", "allow_session", "deny"):
            return False, tr("无效审批操作。", "Invalid decision.")
        replies_to_send: List[Tuple[str, bool, Optional[Dict[str, Any]], str]] = []
        with self._lock:
            sess = self.sessions.get(session_id)
            runner = self._runners.get(session_id)
            if sess is None or not sess.pending_approvals:
                return False, tr("当前没有待确认的操作。", "No pending approval.")
            if request_id:
                idx = next(
                    (i for i, item in enumerate(sess.pending_approvals) if item.request_id == request_id),
                    -1,
                )
                if idx < 0:
                    return False, tr("审批请求已过期。", "Approval request expired.")
            else:
                idx = 0

            pa = sess.pending_approvals.pop(idx)
            allow = decision in ("allow", "allow_session")
            replies_to_send.append(
                (
                    pa.request_id,
                    allow,
                    pa.tool_input if allow else None,
                    "" if allow else "User denied tool execution in OmniHub Workbench.",
                )
            )
            if decision == "allow_session" and pa.tool_name:
                sess.session_allowed_tools.add(pa.tool_name)
                remaining: List[PendingApproval] = []
                for item in sess.pending_approvals:
                    if item.tool_name == pa.tool_name:
                        replies_to_send.append((item.request_id, True, item.tool_input, ""))
                    else:
                        remaining.append(item)
                sess.pending_approvals = remaining

            if not allow:
                for msg in reversed(sess.messages):
                    if msg.role == "assistant":
                        for tc in reversed(msg.tool_calls):
                            if tc.name == pa.tool_name and tc.status == "running":
                                tc.status = "denied"
                                break
                        break

            if sess.pending_approvals:
                sess.pending_approval = sess.pending_approvals[0]
                sess.status = "waiting_approval"
                sess.status_detail = self._format_waiting_detail(sess)
            else:
                sess.pending_approval = None
                sess.status = "running"
                sess.status_detail = (
                    tr(f"已允许：{pa.tool_name}，继续执行...", f"Allowed {pa.tool_name}, continuing...")
                    if allow
                    else tr(f"已拒绝：{pa.tool_name}", f"Denied {pa.tool_name}")
                )
            sess.updated_ts = time.time()
            self._emit_change(persist=True)

        if runner is not None:
            for r_id, r_allow, r_input, r_deny in replies_to_send:
                ok = runner.send_control_response(
                    r_id,
                    allow=r_allow,
                    updated_input=r_input,
                    deny_message=r_deny,
                )
                if not ok:
                    return False, tr("未能向 Agent 发送审批指令。", "Failed to deliver approval to Agent.")
        return True, ""

    def stop_session(self, session_id: str) -> None:
        runner: Optional[BaseAgentEngine] = None
        with self._lock:
            sess = self.sessions.get(session_id)
            runner = self._runners.pop(session_id, None)
            self._turn_trackers.pop(session_id, None)
            if sess is not None:
                self._clear_pending_approvals(sess)
                sess.status = "idle"
                sess.status_detail = tr("已手动停止", "Stopped by user")
                for msg in reversed(sess.messages):
                    if msg.role == "assistant":
                        for tc in msg.tool_calls:
                            if tc.status == "running":
                                tc.status = "denied"
                        break
                sess.updated_ts = time.time()
                self._emit_change(persist=True)
        if runner is not None:
            runner.stop()

    def shutdown(self) -> None:
        with self._lock:
            runners = list(self._runners.values())
            self._runners.clear()
            self._turn_trackers.clear()
        for r in runners:
            try:
                r.stop()
            except Exception:
                pass
        self._save_state()

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            sess_list = [s.to_dict(persist=False) for s in self.sessions.values()]
            running_cnt = sum(1 for s in self.sessions.values() if s.status == "running")
            waiting_cnt = sum(1 for s in self.sessions.values() if s.status == "waiting_approval")
            return {
                "projects": [p.to_dict() for p in self.projects],
                "sessions": sess_list,
                "active_session_id": self.active_session_id,
                "running_count": running_cnt,
                "waiting_approval_count": waiting_cnt,
            }
