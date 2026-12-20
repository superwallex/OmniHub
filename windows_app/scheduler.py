"""
Background Scheduling Engine for OmniHub Windows Client:
  1. Multi-GPU Wave Polling Scheduler (with anti-risk cooldown waves & scheduled start).
  2. Gmail SMTP Notification Helper (notifies user's Gmail when a runtime connects).
  3. Task Center Queue & Pipeline Executor (server-linked & scheduled execution +
     3-mode dynamic VRAM allocation: exclusive / coexist / idle_reclaim).
"""
from __future__ import annotations

import json
import os
import random
import secrets
import smtplib
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from windows_app.models import (
    MODEL_SPEC_MAP,
    ModelModality,
    get_app_config_dir,
    localize_server_text,
    resolve_resource_path,
    strip_emoji,
    tr,
)

WIN_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

RETRYABLE_WAKE_KEYWORDS = (
    "503",
    "504",
    "502",
    "429",
    "缺货",
    "繁忙",
    "capacity",
    "unavailable",
    "timeout",
    "timed out",
    "connection",
    "temporary",
    "暂时",
)

HARD_STOP_WAKE_KEYWORDS = (
    "400",
    "401",
    "403",
    "412",
    "oauth",
    "授权",
    "绑定",
    "余额",
    "不支持该机型",
    "订阅等级",
    "并发实例数已达上限",
)


def is_retryable_wake_error(err_text: str) -> bool:
    low = (err_text or "").lower()
    if any(k in low for k in HARD_STOP_WAKE_KEYWORDS):
        return False
    if any(k in low for k in RETRYABLE_WAKE_KEYWORDS):
        return True
    # Default conservatively to non-retryable on unknown hard script errors
    return "503" in low or "timeout" in low


@dataclass
class PollingConfig:
    gpu_pool: List[str] = field(default_factory=lambda: ["A100", "L4"])
    interval_sec: int = 30
    max_attempts_per_wave: int = 80
    max_wave_minutes: int = 120
    cooldown_minutes: int = 20
    max_waves: int = 4

    @classmethod
    def from_dict(cls, d: dict) -> "PollingConfig":
        raw_pool = d.get("gpu_pool")
        valid_gpus = {"G4", "H100", "A100", "L4", "T4"}
        pool = [str(g).upper() for g in (raw_pool or []) if str(g).upper() in valid_gpus]
        if not pool:
            pool = ["A100", "L4"]
        return cls(
            gpu_pool=pool,
            interval_sec=max(10, min(600, int(d.get("interval_sec", cls.interval_sec)))),
            max_attempts_per_wave=max(1, min(200, int(d.get("max_attempts_per_wave", cls.max_attempts_per_wave)))),
            max_wave_minutes=max(5, min(720, int(d.get("max_wave_minutes", cls.max_wave_minutes)))),
            cooldown_minutes=max(1, min(240, int(d.get("cooldown_minutes", cls.cooldown_minutes)))),
            max_waves=max(1, min(20, int(d.get("max_waves", cls.max_waves)))),
        )

    def risk_warnings(self) -> List[str]:
        warnings: List[str] = []
        if self.interval_sec < 30:
            warnings.append(
                tr(
                    f"请求间隔 {self.interval_sec}s 低于安全阈值 (30s)，高频轮询可能触发账号风控限流。",
                    f"Polling interval ({self.interval_sec}s) below 30s increases account rate-limit risk.",
                )
            )
        if self.max_attempts_per_wave > 100:
            warnings.append(
                tr(
                    f"单波次尝试次数 ({self.max_attempts_per_wave}) 超过 100 次，建议配合更长冷却时间。",
                    f"Attempts per wave ({self.max_attempts_per_wave}) > 100; consider longer cooldown.",
                )
            )
        if self.cooldown_minutes < 10:
            warnings.append(
                tr(
                    f"波次冷却休眠 ({self.cooldown_minutes} 分钟) 偏短，建议至少 15 分钟以规避限流。",
                    f"Cooldown ({self.cooldown_minutes} min) is short; >= 15 min is recommended.",
                )
            )
        return warnings


@dataclass
class GmailConfig:
    enabled: bool = False
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    sender_email: str = ""
    app_password: str = ""
    recipient_email: str = ""

    @classmethod
    def from_dict(cls, d: dict) -> "GmailConfig":
        return cls(
            enabled=bool(d.get("enabled", False)),
            smtp_host=str(d.get("smtp_host") or "smtp.gmail.com").strip(),
            smtp_port=int(d.get("smtp_port") or 465),
            sender_email=str(d.get("sender_email") or "").strip(),
            app_password=str(d.get("app_password") or "").strip(),
            recipient_email=str(d.get("recipient_email") or "").strip(),
        )


def send_gmail_message(
    cfg: GmailConfig,
    fallback_recipient: str,
    subject: str,
    body_text: str,
) -> tuple[bool, str]:
    """Send self-to-self Gmail notification using the signed-in Google account + App Password."""
    fallback = (fallback_recipient or "").strip()
    sender = (cfg.sender_email or fallback).strip()
    pwd = (cfg.app_password or "").strip().replace(" ", "")
    recipient = (cfg.recipient_email or fallback or sender).strip()
    if not sender or "@" not in sender:
        return False, tr(
            "请先绑定登录 Google 账号，再启用邮件提醒。",
            "Sign in with your Google account first to enable Gmail alerts.",
        )
    if not pwd:
        return False, tr(
            "请先填写 16 位 Google 应用专用密码 (App Password)。",
            "Please enter your 16-digit Google App Password.",
        )
    if not recipient or "@" not in recipient:
        return False, tr("缺少有效的收件人邮箱地址。", "Missing valid recipient email address.")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content(body_text)

    try:
        if int(cfg.smtp_port) == 587:
            with smtplib.SMTP(cfg.smtp_host, 587, timeout=15) as smtp:
                smtp.ehlo()
                smtp.starttls()
                smtp.ehlo()
                smtp.login(sender, pwd)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP_SSL(cfg.smtp_host, int(cfg.smtp_port or 465), timeout=15) as smtp:
                smtp.login(sender, pwd)
                smtp.send_message(msg)
        return True, tr(f"已成功发送通知邮件至 {recipient}", f"Notification sent to {recipient}")
    except Exception as exc:
        return False, tr(f"邮件发送失败: {exc}", f"Email failed: {exc}")


@dataclass
class TaskCenterItem:
    id: str
    name: str
    task_type: str  # "media_gen" | "coding_ready" | "comfy_workflow"
    trigger_mode: str = "on_server_ready"  # "on_server_ready" | "scheduled"
    scheduled_ts: Optional[float] = None
    target_gpus: List[str] = field(default_factory=list)  # empty means any connected GPU
    auto_poll_if_offline: bool = True
    vram_policy: str = "exclusive"  # "exclusive" | "coexist" | "idle_reclaim"
    model_id: str = "minimax_h3"
    context_k: int = 64
    prompt: str = ""
    soundscape: str = ""
    music: str = ""
    comfy_pack_id: str = "wan22_i2v_pack"
    status: str = "waiting_server"  # "pending" | "waiting_server" | "running" | "completed" | "failed" | "cancelled"
    step_text: str = ""
    progress: float = 0.0
    matched_gpu: str = ""
    created_ts: float = field(default_factory=time.time)
    started_ts: Optional[float] = None
    finished_ts: Optional[float] = None
    result_summary: str = ""
    output_media_path: str = ""
    error_message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "TaskCenterItem":
        return cls(
            id=str(d.get("id") or uuid.uuid4()),
            name=str(d.get("name") or "Automation Task"),
            task_type=str(d.get("task_type") or "media_gen"),
            trigger_mode=str(d.get("trigger_mode") or "on_server_ready"),
            scheduled_ts=float(d["scheduled_ts"]) if d.get("scheduled_ts") is not None else None,
            target_gpus=[str(x).upper() for x in (d.get("target_gpus") or [])],
            auto_poll_if_offline=bool(d.get("auto_poll_if_offline", True)),
            vram_policy=str(d.get("vram_policy") or "exclusive"),
            model_id=str(d.get("model_id") or "minimax_h3"),
            context_k=int(d.get("context_k") or 64),
            prompt=str(d.get("prompt") or ""),
            soundscape=str(d.get("soundscape") or ""),
            music=str(d.get("music") or ""),
            comfy_pack_id=str(d.get("comfy_pack_id") or "wan22_i2v_pack"),
            status=str(d.get("status") or "waiting_server"),
            step_text=str(d.get("step_text") or ""),
            progress=float(d.get("progress") or 0.0),
            matched_gpu=str(d.get("matched_gpu") or ""),
            created_ts=float(d.get("created_ts") or time.time()),
            started_ts=float(d["started_ts"]) if d.get("started_ts") is not None else None,
            finished_ts=float(d["finished_ts"]) if d.get("finished_ts") is not None else None,
            result_summary=str(d.get("result_summary") or ""),
            output_media_path=str(d.get("output_media_path") or ""),
            error_message=str(d.get("error_message") or ""),
        )


class WavePollingController:
    """Executes wave-based multi-GPU Colab wake polling with cooldown & cancellation."""

    def __init__(self, vm: Any) -> None:
        self.vm = vm
        self._stop_ev = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._active_proc: Optional[subprocess.Popen] = None

        self.active: bool = False
        self.phase: str = "idle"  # "idle" | "scheduled" | "probing" | "waiting_interval" | "cooldown"
        self.scheduled_target_ts: Optional[float] = None
        self.current_wave: int = 0
        self.current_attempt: int = 0
        self.current_gpu: str = ""
        self.next_action_ts: float = 0.0
        self.last_error: str = ""
        self.gpu_pool: List[str] = []
        self._last_attempt_allocated_vm: bool = False

    def snapshot(self) -> Dict[str, Any]:
        now = time.time()
        rem_sec = max(0, int(round(self.next_action_ts - now))) if self.next_action_ts > now else 0
        sched_rem = (
            max(0, int(round(self.scheduled_target_ts - now)))
            if self.scheduled_target_ts and self.scheduled_target_ts > now
            else 0
        )
        return {
            "active": self.active,
            "phase": self.phase,
            "scheduled_target_ts": self.scheduled_target_ts,
            "scheduled_remaining_sec": sched_rem,
            "current_wave": self.current_wave,
            "current_attempt": self.current_attempt,
            "current_gpu": self.current_gpu,
            "next_action_remaining_sec": rem_sec,
            "last_error": self.last_error,
            "gpu_pool": list(self.gpu_pool),
        }

    def start(self, gpu_pool: Optional[List[str]] = None, scheduled_ts: Optional[float] = None) -> bool:
        with self._lock:
            if self.active or self.vm.is_waking_colab:
                return False
            if not self.vm.cli_logged_in:
                self.vm._dispatch_ui(
                    lambda: self.vm._set_status_and_log(
                        tr("请先绑定 Google 账号后再启动智能轮询。", "Sign in with Google before polling.")
                    )
                )
                return False
            pool = [g for g in (gpu_pool or self.vm.polling_config.gpu_pool) if g]
            if not pool:
                pool = [self.vm.wake_gpu_choice]
            self.gpu_pool = pool
            self._stop_ev.clear()
            self.active = True
            self.scheduled_target_ts = scheduled_ts if (scheduled_ts and scheduled_ts > time.time()) else None
            self.phase = "scheduled" if self.scheduled_target_ts else "probing"
            self.current_wave = 1
            self.current_attempt = 0
            self.current_gpu = pool[0]
            self.next_action_ts = self.scheduled_target_ts or time.time()
            self.last_error = ""
            self._last_attempt_allocated_vm = False
            self.vm._clear_orphan_burn_guard()

            t = threading.Thread(target=self._run_loop, daemon=True)
            self._thread = t
            t.start()
            self.vm._dispatch_ui(self.vm.state_changed.emit)
            return True

    def stop(self, reason: str = "") -> None:
        self._stop_ev.set()
        with self._lock:
            proc = self._active_proc
            self._active_proc = None
        terminated_proc = False
        if proc is not None and proc.poll() is None:
            terminated_proc = True
            try:
                proc.terminate()
            except Exception:
                pass
        was_active = self.active
        self.active = False
        self.phase = "idle"
        self.scheduled_target_ts = None
        self.next_action_ts = 0.0
        if reason:
            self.last_error = reason
        if was_active:
            msg = reason or tr("已手动停止智能轮询连接。", "Stopped server polling.")
            self.vm._dispatch_ui(lambda: self.vm._set_status_and_log(msg))
            self.vm._dispatch_ui(self.vm.refresh_official_colab_account_usage)
            if terminated_proc:
                def _recheck_after_kill() -> None:
                    self.vm._dispatch_ui(self.vm.refresh_official_colab_account_usage)

                t_recheck = threading.Timer(3.5, _recheck_after_kill)
                t_recheck.daemon = True
                t_recheck.start()

    def _run_loop(self) -> None:
        vm = self.vm
        cfg: PollingConfig = vm.polling_config

        try:
            # 1. Optional scheduled wait
            if self.scheduled_target_ts and self.scheduled_target_ts > time.time():
                vm._dispatch_ui(
                    lambda: vm._set_status_and_log(
                        tr(
                            f"已预约定时轮询抢卡（目标: {', '.join(self.gpu_pool)}）",
                            f"Scheduled polling queued for {', '.join(self.gpu_pool)}",
                        )
                    )
                )
                while not self._stop_ev.is_set() and time.time() < self.scheduled_target_ts:
                    self.vm._dispatch_ui(self.vm.state_changed.emit)
                    if self._stop_ev.wait(1.0):
                        return

            app_py = resolve_resource_path("app.py")
            if not app_py.exists():
                self.stop(tr("未找到服务端脚本 app.py", "app.py not found"))
                return

            pool = list(self.gpu_pool) or ["L4"]
            gpu_idx = 0
            per_gpu_count: Dict[str, int] = {}

            for wave in range(1, cfg.max_waves + 1):
                if self._stop_ev.is_set():
                    return
                self.current_wave = wave
                self.current_attempt = 0
                wave_start = time.time()

                while (
                    not self._stop_ev.is_set()
                    and self.current_attempt < cfg.max_attempts_per_wave
                    and (time.time() - wave_start) < (cfg.max_wave_minutes * 60)
                ):
                    if vm.is_connected:
                        self.stop(tr("检测到实例已在线，停止轮询。", "Runtime already online."))
                        return

                    gpu = pool[gpu_idx % len(pool)]
                    gpu_idx += 1
                    shape_offset = per_gpu_count.get(gpu, 0)
                    per_gpu_count[gpu] = shape_offset + 1
                    self.current_attempt += 1
                    self.current_gpu = gpu
                    self.phase = "probing"
                    self.next_action_ts = 0.0

                    cur_w = self.current_wave
                    cur_a = self.current_attempt
                    vm._dispatch_ui(
                        lambda g=gpu, w=cur_w, a=cur_a: vm._set_status_and_log(
                            tr(
                                f"[轮询波次 {w}/{cfg.max_waves} · 第 {a}/{cfg.max_attempts_per_wave} 次] 正在尝试连接 {g}...",
                                f"[Wave {w}/{cfg.max_waves} · #{a}/{cfg.max_attempts_per_wave}] Requesting {g}...",
                            )
                        )
                    )

                    ok, url, pwd, err = self._attempt_single_wake(
                        gpu,
                        app_py,
                        max_attempts=1,
                        shape_offset=shape_offset,
                    )
                    if self._stop_ev.is_set():
                        return

                    def _finalize_connected(conn_url: str, conn_pwd: str) -> None:
                        def _on_connected() -> None:
                            vm.set_colab_server_url(conn_url)
                            vm.set_admin_password(conn_pwd)
                            vm.set_wake_gpu_choice(gpu)
                            vm.append_console_line(
                                tr(
                                    f"✅ 智能轮询成功连接 {gpu}: {vm.masked_url(conn_url)}",
                                    f"✅ Polling connected {gpu}: {vm.masked_url(conn_url)}",
                                )
                            )
                            vm.status_message = tr(
                                f"成功连接 {gpu} 实例，正在同步云端状态...",
                                f"Connected to {gpu}! Syncing runtime...",
                            )
                            self.active = False
                            self.phase = "idle"
                            vm.state_changed.emit()
                            vm.check_colab_status(silent=False)
                            vm.refresh_official_colab_account_usage()
                            vm._notify_connection_success(gpu=gpu, url=conn_url, via_polling=True)

                        vm._dispatch_ui(_on_connected)

                    if ok and url:
                        _finalize_connected(url, pwd)
                        return

                    if getattr(self, "_last_attempt_allocated_vm", False):
                        vm._dispatch_ui(
                            lambda g=gpu, e=err: vm._set_status_and_log(
                                tr(
                                    f"⚠️ 已分配 {g} 实例但服务启动异常 ({e})，正在自动原地抢救重连（不释放实例）...",
                                    f"⚠️ Allocated {g} VM but server boot failed ({e}); auto-recovering in place...",
                                )
                            )
                        )
                        ok_r, url_r, pwd_r, err_r = self._attempt_hot_redeploy(app_py)
                        if self._stop_ev.is_set():
                            return
                        if ok_r and url_r:
                            _finalize_connected(url_r, pwd_r)
                            return
                        final_err = err_r or err
                        self.stop(
                            tr(
                                f"已分配 {gpu} 实例但自动抢救部署仍未就绪：{final_err}",
                                f"Allocated {gpu} VM but auto-recovery failed: {final_err}",
                            )
                        )
                        vm._dispatch_ui(
                            lambda g=gpu, e=final_err: vm.arm_orphan_burn_guard(
                                gpu=g,
                                reason=e,
                                timeout_sec=90,
                            )
                        )
                        return

                    self.last_error = err
                    if not is_retryable_wake_error(err):
                        self.stop(
                            tr(
                                f"轮询已安全熔断停止：{err}",
                                f"Polling halted safely: {err}",
                            )
                        )
                        return

                    # Wait interval (+-5s jitter) before next GPU try
                    if (
                        self.current_attempt < cfg.max_attempts_per_wave
                        and (time.time() - wave_start) < (cfg.max_wave_minutes * 60)
                    ):
                        jitter = random.uniform(-4.0, 5.0)
                        wait_s = max(8.0, cfg.interval_sec + jitter)
                        self.phase = "waiting_interval"
                        self.next_action_ts = time.time() + wait_s
                        vm._dispatch_ui(vm.state_changed.emit)
                        end_wait = self.next_action_ts
                        while not self._stop_ev.is_set() and time.time() < end_wait:
                            if self._stop_ev.wait(1.0):
                                return
                            vm._dispatch_ui(vm.state_changed.emit)

                # Wave exhausted -> Cooldown before next wave
                if wave < cfg.max_waves and not self._stop_ev.is_set():
                    cool_s = max(60, cfg.cooldown_minutes * 60)
                    self.phase = "cooldown"
                    self.next_action_ts = time.time() + cool_s
                    vm._dispatch_ui(
                        lambda w=wave: vm._set_status_and_log(
                            tr(
                                f"第 {w} 波轮询已达上限，进入 {cfg.cooldown_minutes} 分钟防风控冷却期...",
                                f"Wave {w} finished; cooling down {cfg.cooldown_minutes} min before next wave...",
                            )
                        )
                    )
                    end_cool = self.next_action_ts
                    while not self._stop_ev.is_set() and time.time() < end_cool:
                        if self._stop_ev.wait(1.0):
                            return
                        vm._dispatch_ui(vm.state_changed.emit)

            self.stop(
                tr(
                    f"已完成全部 {cfg.max_waves} 轮波次轮询，暂未分到目标 GPU。",
                    f"Completed all {cfg.max_waves} polling waves without available GPU.",
                )
            )
        except Exception as exc:
            self.stop(tr(f"轮询调度异常: {exc}", f"Polling error: {exc}"))

    def _run_bridge_stream(
        self,
        subargs: List[str],
        password: str,
    ) -> tuple[bool, str, str, bool]:
        vm = self.vm
        acquired_url = ""
        last_err = ""
        vm_allocated = False
        try:
            cmd = vm._resolve_python_for_bridge(install_if_missing=True) + subargs
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env={**vm._bridge_env(), "OMNIHUB_ADMIN_PASSWORD": password},
                creationflags=WIN_NO_WINDOW,
            )
            with self._lock:
                self._active_proc = proc

            assert proc.stdout is not None
            for raw_line in proc.stdout:
                if self._stop_ev.is_set():
                    break
                line = raw_line.strip()
                if not line:
                    continue
                if line.startswith("WAKE_URL:"):
                    acquired_url = line[len("WAKE_URL:") :].strip()
                elif line.startswith("WAKE_ERROR:"):
                    last_err = localize_server_text(strip_emoji(line[len("WAKE_ERROR:") :].strip()))
                else:
                    raw_clean = strip_emoji(line.replace("WAKE_LOG:", "").strip())
                    if (
                        raw_clean.startswith("成功分配")
                        or "Allocated " in raw_clean
                        or "检测到云端已在后台完成" in raw_clean
                        or "检测到云端已完成" in raw_clean
                        or "正在检查已有实例" in raw_clean
                        or "正在安全连通当前实例" in raw_clean
                    ):
                        vm_allocated = True
                        vm._dispatch_ui(vm.refresh_official_colab_account_usage)
                    clean = localize_server_text(raw_clean)
                    if clean:
                        vm._dispatch_ui(lambda c=clean: vm.append_console_line(c))
            proc.wait(timeout=30)
        except Exception as exc:
            last_err = str(exc)
        finally:
            with self._lock:
                self._active_proc = None

        if acquired_url:
            return True, acquired_url, "", vm_allocated
        return False, "", last_err or tr("未分到实例", "No runtime assigned"), vm_allocated

    def _attempt_single_wake(
        self,
        gpu: str,
        app_py: Path,
        max_attempts: int = 1,
        shape_offset: int = 0,
    ) -> tuple[bool, str, str, str]:
        self._last_attempt_allocated_vm = False
        password = secrets.token_urlsafe(32)
        ok, url, err, vm_allocated = self._run_bridge_stream(
            [
                "wake",
                "--gpu",
                gpu,
                "--app-py",
                str(app_py),
                "--max-attempts",
                str(max(1, int(max_attempts))),
                "--shape-offset",
                str(max(0, int(shape_offset))),
            ],
            password=password,
        )
        self._last_attempt_allocated_vm = vm_allocated
        if ok:
            return True, url, password, ""
        return False, "", "", err

    def _attempt_hot_redeploy(self, app_py: Path) -> tuple[bool, str, str, str]:
        password = secrets.token_urlsafe(32)
        ok, url, err, _ = self._run_bridge_stream(
            ["hot_redeploy", "--app-py", str(app_py)],
            password=password,
        )
        if ok:
            return True, url, password, ""
        return False, "", "", err


class TaskCenterEngine:
    """Manages persisted scheduled/server-linked automation tasks & 3-mode VRAM scheduling."""

    def __init__(self, vm: Any) -> None:
        self.vm = vm
        self._lock = threading.RLock()
        self._tasks_path = get_app_config_dir() / "tasks.json"
        self.tasks: List[TaskCenterItem] = self._load_tasks()
        self._running_task_id: Optional[str] = None
        self._cancel_ev = threading.Event()

    def _load_tasks(self) -> List[TaskCenterItem]:
        if not self._tasks_path.exists():
            return []
        try:
            raw = json.loads(self._tasks_path.read_text(encoding="utf-8"))
            items = [TaskCenterItem.from_dict(x) for x in raw if isinstance(x, dict)]
            # Recover interrupted tasks from unexpected shutdown
            for it in items:
                if it.status == "running":
                    it.status = "waiting_server"
                    it.step_text = tr("上次重启恢复，等待重试", "Recovered after restart")
            return items
        except Exception:
            return []

    def _save_tasks(self) -> None:
        with self._lock:
            payload = [t.to_dict() for t in self.tasks[:80]]
        try:
            self._tasks_path.parent.mkdir(parents=True, exist_ok=True)
            self._tasks_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def snapshot(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [t.to_dict() for t in self.tasks]

    def add_task(self, params: Dict[str, Any]) -> TaskCenterItem:
        trig = str(params.get("trigger_mode") or "on_server_ready")
        sched_ts = float(params["scheduled_ts"]) if params.get("scheduled_ts") else None
        status = "pending" if (trig == "scheduled" and sched_ts and sched_ts > time.time()) else "waiting_server"
        task = TaskCenterItem(
            id=str(uuid.uuid4()),
            name=str(params.get("name") or tr("自动化任务", "Automation Task")).strip(),
            task_type=str(params.get("task_type") or "media_gen"),
            trigger_mode=trig,
            scheduled_ts=sched_ts,
            target_gpus=[str(g).upper() for g in (params.get("target_gpus") or []) if g],
            auto_poll_if_offline=bool(params.get("auto_poll_if_offline", True)),
            vram_policy=str(params.get("vram_policy") or self.vm.vram_policy),
            model_id=str(params.get("model_id") or self.vm.selected_model_id),
            context_k=int(params.get("context_k") or self.vm.context_length_k),
            prompt=str(params.get("prompt") or self.vm.visual_prompt),
            soundscape=str(params.get("soundscape") or self.vm.soundscape_prompt),
            music=str(params.get("music") or self.vm.music_prompt),
            comfy_pack_id=str(params.get("comfy_pack_id") or "wan22_i2v_pack"),
            status=status,
            step_text=tr("排队等待中", "Queued"),
        )
        with self._lock:
            self.tasks.insert(0, task)
        self._save_tasks()
        self.vm._dispatch_ui(self.vm.state_changed.emit)
        self.evaluate_tick()
        return task

    def delete_task(self, task_id: str) -> None:
        with self._lock:
            self.tasks = [t for t in self.tasks if t.id != task_id or t.status == "running"]
        self._save_tasks()
        self.vm._dispatch_ui(self.vm.state_changed.emit)

    def cancel_task(self, task_id: str) -> None:
        with self._lock:
            for t in self.tasks:
                if t.id == task_id:
                    if t.status == "running":
                        self._cancel_ev.set()
                        self.vm.cancel_current_generation()
                    if t.status in ("pending", "waiting_server", "running"):
                        t.status = "cancelled"
                        t.finished_ts = time.time()
                        t.step_text = tr("已取消", "Cancelled")
        self._save_tasks()
        self.vm._dispatch_ui(self.vm.state_changed.emit)

    def trigger_now(self, task_id: str) -> None:
        with self._lock:
            for t in self.tasks:
                if t.id == task_id and t.status in ("pending", "waiting_server", "failed", "cancelled"):
                    t.status = "waiting_server"
                    t.scheduled_ts = None
                    t.error_message = ""
                    t.step_text = tr("准备就绪，等待服务器执行", "Ready for execution")
        self._save_tasks()
        self.vm._dispatch_ui(self.vm.state_changed.emit)
        self.evaluate_tick()

    def _server_matches_task(self, task: TaskCenterItem) -> bool:
        if not self.vm.is_connected:
            return False
        if not task.target_gpus:
            return True
        gname = (self.vm.gpu_name or "").upper()
        return any(tg in gname for tg in task.target_gpus)

    def evaluate_tick(self) -> None:
        """Called every 2.5s from background loop to advance scheduled/server-linked tasks & idle VRAM reclaim."""
        now = time.time()
        changed = False
        need_poll_gpus: Optional[List[str]] = None

        with self._lock:
            # 1. Promote scheduled tasks whose scheduled_ts has arrived
            for t in self.tasks:
                if t.status == "pending" and t.scheduled_ts and now >= t.scheduled_ts:
                    t.status = "waiting_server"
                    t.step_text = tr("定时已到达，关联服务器检查中", "Schedule reached; checking server")
                    changed = True

            # 2. If nothing running, find first waiting_server task
            if self._running_task_id is None and not self.vm.is_generating:
                ready_task: Optional[TaskCenterItem] = None
                for t in reversed(self.tasks):
                    if t.status != "waiting_server":
                        continue
                    if self._server_matches_task(t):
                        ready_task = t
                        break
                    if (
                        not self.vm.is_connected
                        and t.auto_poll_if_offline
                        and not self.vm.polling_controller.active
                        and not self.vm.is_waking_colab
                        and self.vm.cli_logged_in
                    ):
                        need_poll_gpus = t.target_gpus or list(self.vm.polling_config.gpu_pool)
                        t.step_text = tr("离线自动启动轮询连接服务器...", "Auto-starting polling for server...")
                        changed = True
                        break

                if ready_task is not None:
                    ready_task.status = "running"
                    ready_task.started_ts = now
                    ready_task.progress = 0.05
                    ready_task.matched_gpu = self.vm.gpu_name
                    ready_task.step_text = tr("正在按显存策略调配环境...", "Allocating VRAM policy...")
                    self._running_task_id = ready_task.id
                    self._cancel_ev.clear()
                    changed = True
                    threading.Thread(target=self._execute_task_worker, args=(ready_task.id,), daemon=True).start()

        # 3. Dynamic Idle VRAM Reclaim (fallback for older servers without server-side model_idle_seconds)
        if (
            self.vm.vram_policy == "idle_reclaim"
            and self.vm.is_connected
            and not self.vm.is_generating
            and not self.vm.is_loading_model
            and self._running_task_id is None
            and self.vm.loaded_model_ids
            and not self.vm._remote_supports_model_idle
            and (now - self.vm._last_model_activity_ts) >= (self.vm.idle_reclaim_minutes * 60)
        ):
            self.vm._last_model_activity_ts = now
            self.vm.append_console_line(
                tr(
                    f"♻️ 显存空闲超过 {self.vm.idle_reclaim_minutes} 分钟，自动回收释放全部模型显存...",
                    f"♻️ VRAM idle for {self.vm.idle_reclaim_minutes}m, auto-reclaiming...",
                )
            )
            self.vm.unload_model_from_vram("all")

        if need_poll_gpus is not None:
            self.vm.polling_controller.start(gpu_pool=need_poll_gpus)

        if changed:
            self._save_tasks()
            self.vm._dispatch_ui(self.vm.state_changed.emit)

    def _get_task(self, task_id: str) -> Optional[TaskCenterItem]:
        with self._lock:
            for t in self.tasks:
                if t.id == task_id:
                    return t
        return None

    def _update_task(self, task_id: str, **fields: Any) -> None:
        with self._lock:
            for t in self.tasks:
                if t.id == task_id:
                    for k, v in fields.items():
                        setattr(t, k, v)
                    break
        self._save_tasks()
        self.vm._dispatch_ui(self.vm.state_changed.emit)

    def _execute_task_worker(self, task_id: str) -> None:
        vm = self.vm
        try:
            task = self._get_task(task_id)
            if task is None:
                return
            base = vm.normalized_base_url
            if not base:
                raise RuntimeError(tr("云端连接已断开", "Colab server disconnected"))

            spec = MODEL_SPEC_MAP.get(task.model_id)

            # Step 1: Dynamic VRAM Policy Orchestration
            if task.task_type in ("media_gen", "coding_ready") and spec is not None:
                self._apply_vram_policy_for_model(task, spec.id, spec.approx_size_gb)
                if self._cancel_ev.is_set():
                    return

                # Step 2: Ensure model files exist & load to GPU
                self._update_task(
                    task_id,
                    progress=0.25,
                    step_text=tr(f"检查并下载 {spec.name} 模型...", f"Checking files for {spec.name}..."),
                )
                r = vm._admin_request(
                    "POST",
                    f"{base}/minimax_api/select_model",
                    json=vm._build_model_request_payload(spec.id),
                    timeout=20,
                )
                st_data = r.json() if r.status_code == 200 else {}
                all_dl = bool(st_data.get("all_downloaded", False))
                if not all_dl:
                    vm._admin_request(
                        "POST",
                        f"{base}/minimax_api/download",
                        json={"model_id": spec.id, "hf_token": vm.hf_token.strip()},
                        timeout=20,
                    )
                    while not self._cancel_ev.is_set():
                        time.sleep(2.5)
                        s = vm._admin_request("GET", f"{base}/minimax_api/status", timeout=15).json()
                        if not s.get("is_downloading"):
                            if not s.get("all_downloaded"):
                                raise RuntimeError(tr("模型下载未完成", "Model download incomplete"))
                            break

                # Step 3: Load onto GPU with context setting
                if spec.id not in vm.loaded_model_ids:
                    self._update_task(
                        task_id,
                        progress=0.50,
                        step_text=tr(f"正在将 {spec.name} 加载到 GPU...", f"Loading {spec.name} onto GPU..."),
                    )
                    ctx_tokens = (
                        max(4096, min(262144, task.context_k * 1024))
                        if task.vram_policy != "coexist"
                        else min(32768, max(8192, task.context_k * 1024))
                    )
                    vm._admin_request(
                        "POST",
                        f"{base}/minimax_api/load",
                        json={
                            "model_id": spec.id,
                            "precision": "bf16",
                            "offload_mode": "disk",
                            "context_length": ctx_tokens,
                        },
                        timeout=30,
                    )
                    while not self._cancel_ev.is_set():
                        time.sleep(2.5)
                        s = vm._admin_request("GET", f"{base}/minimax_api/status", timeout=15).json()
                        if not s.get("is_loading"):
                            loaded = s.get("loaded_models") or []
                            if spec.id not in loaded and s.get("current_model") != spec.name:
                                raise RuntimeError(tr("模型加载到 GPU 失败", "Failed to load model onto GPU"))
                            break

                vm._last_model_activity_ts = time.time()

            # Step 4: Execute Payload
            if task.task_type == "coding_ready":
                vm.select_model(task.model_id)
                vm.start_local_gateway(silent=True)
                self._update_task(
                    task_id,
                    status="completed",
                    progress=1.0,
                    finished_ts=time.time(),
                    step_text=tr("编程环境与本地网关已就绪", "Coding runtime & local gateway ready"),
                    result_summary=tr(
                        f"{spec.name if spec else task.model_id} 已就绪，可通过 :18090 接入 Claude Code",
                        f"{spec.name if spec else task.model_id} ready on :{vm.local_gateway_port}",
                    ),
                )
            elif task.task_type == "comfy_workflow":
                self._update_task(
                    task_id,
                    progress=0.4,
                    step_text=tr("正在配齐工作流并启动 ComfyUI...", "Installing pack & starting ComfyUI..."),
                )
                vm.install_comfy_pack(task.comfy_pack_id, open_when_ready=False)
                vm.start_comfyui(force_restart=False, auto_open_browser=False)
                self._update_task(
                    task_id,
                    status="completed",
                    progress=1.0,
                    finished_ts=time.time(),
                    step_text=tr("ComfyUI 工作流已启动", "ComfyUI workflow started"),
                    result_summary=tr("已下发 ComfyUI 工作流与启动指令", "Dispatched ComfyUI pack & launch"),
                )
            else:
                # Media Generation via ViewModel generation pipeline
                if spec is None:
                    raise RuntimeError(tr("未找到目标模型", "Target model not found"))
                self._update_task(
                    task_id,
                    progress=0.70,
                    step_text=tr(f"正在云端生成 ({spec.name})...", f"Generating on cloud ({spec.name})..."),
                )
                vm.select_model(spec.id)
                vm.visual_prompt = task.prompt or vm.visual_prompt
                vm.soundscape_prompt = task.soundscape
                vm.music_prompt = task.music
                vm.start_generation()
                time.sleep(1.0)
                while not self._cancel_ev.is_set() and vm.is_generating:
                    pct = 0.70 + 0.28 * float(vm.progress_value)
                    self._update_task(
                        task_id,
                        progress=min(0.99, pct),
                        step_text=tr(
                            f"正在生成中 {int(vm.progress_value * 100)}%...",
                            f"Generating {int(vm.progress_value * 100)}%...",
                        ),
                    )
                    time.sleep(1.5)
                out_path = str(vm.current_media_path) if vm.current_media_path else ""
                self._update_task(
                    task_id,
                    status="completed",
                    progress=1.0,
                    finished_ts=time.time(),
                    output_media_path=out_path,
                    step_text=tr("生成完成并已保存至本机", "Completed & saved locally"),
                    result_summary=Path(out_path).name if out_path else tr("执行完成", "Done"),
                )
        except Exception as exc:
            self._update_task(
                task_id,
                status="failed",
                finished_ts=time.time(),
                error_message=str(exc),
                step_text=tr(f"执行失败: {exc}", f"Failed: {exc}"),
            )
        finally:
            with self._lock:
                self._running_task_id = None

    def _apply_vram_policy_for_model(self, task: TaskCenterItem, target_id: str, needed_gb: float) -> None:
        """Dynamically free co-resident models according to vram_policy before loading target model."""
        vm = self.vm
        base = vm.normalized_base_url
        if not base:
            return
        loaded = list(vm.loaded_model_ids)
        others = [m for m in loaded if m != target_id]
        if not others:
            return

        if task.vram_policy == "exclusive":
            vm.append_console_line(
                tr(
                    f"⚡ [独占显存策略] 为 {task.name} 卸载其它常驻模型 ({len(others)} 个)...",
                    f"⚡ [Exclusive VRAM] Unloading {len(others)} other co-resident model(s)...",
                )
            )
            for om in others:
                vm._admin_request("POST", f"{base}/minimax_api/unload", json={"model_id": om}, timeout=20)
            time.sleep(1.0)
        elif task.vram_policy == "coexist":
            # Only unload oldest co-resident model if free VRAM is tighter than needed
            if vm.vram_total_gb > 0 and vm.vram_free_gb < max(4.0, needed_gb + 2.0):
                oldest = others[0]
                vm.append_console_line(
                    tr(
                        f"⚖️ [智能共存策略] 剩余显存不足 ({vm.vram_free_gb:.1f}G)，先释放 {oldest}...",
                        f"⚖️ [Coexist VRAM] Low free VRAM ({vm.vram_free_gb:.1f}G), unloading {oldest}...",
                    )
                )
                vm._admin_request("POST", f"{base}/minimax_api/unload", json={"model_id": oldest}, timeout=20)
                time.sleep(1.0)
