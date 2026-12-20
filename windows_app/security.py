"""
Desktop security helpers for OmniHub:
- Windows DPAPI per-user secret encryption (`dpapi:v1:...`) with legacy plaintext fallback
- Salted PBKDF2-SHA256 app passcode hashing & constant-time verification
- Windows Hello (UserConsentVerifier) availability check & prompt verification
"""
from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wintypes
import hashlib
import hmac
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Tuple

_DPAPI_PREFIX = "dpapi:v1:"
_DPAPI_ENTROPY = b"OmniHub.LocalSecret.v1"
_PBKDF2_PREFIX = "pbkdf2_sha256"
_PBKDF2_ITERATIONS = 200_000

_WIN_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
_HELLO_AVAIL_CACHE: Tuple[bool, str] | None = None

_IID_IUSER_CONSENT_VERIFIER_STATICS = "AF4F3F91-564C-4DDC-B8B5-973447627C65"
_IID_IUSER_CONSENT_VERIFIER_INTEROP = "39E050C3-4E74-441A-8DC0-B81104DF949C"
_IID_IASYNC_OPERATION_VERIFICATION = "FD596FFD-2318-558F-9DBE-D21DF43764A5"
_IID_IASYNC_INFO = "00000036-0000-0000-C000-000000000046"


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


def _make_blob(raw: bytes) -> Tuple[_DATA_BLOB, ctypes.Array]:
    if not raw:
        buf = (ctypes.c_byte * 1)()
        return _DATA_BLOB(0, buf), buf
    buf = (ctypes.c_byte * len(raw)).from_buffer_copy(raw)
    return _DATA_BLOB(len(raw), buf), buf


def protect_secret_text(plain: str) -> str:
    """Encrypt sensitive local settings using Windows DPAPI (Current User)."""
    text = str(plain or "")
    if not text:
        return ""
    if text.startswith(_DPAPI_PREFIX):
        return text
    if sys.platform != "win32":
        return text
    try:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        in_blob, _in_buf = _make_blob(text.encode("utf-8"))
        ent_blob, _ent_buf = _make_blob(_DPAPI_ENTROPY)
        out_blob = _DATA_BLOB()
        # CRYPTPROTECT_UI_FORBIDDEN = 0x1
        ok = crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            "OmniHubSecret",
            ctypes.byref(ent_blob),
            None,
            None,
            0x1,
            ctypes.byref(out_blob),
        )
        if not ok:
            return text
        try:
            raw = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return _DPAPI_PREFIX + base64.b64encode(raw).decode("ascii")
        finally:
            kernel32.LocalFree(out_blob.pbData)
    except Exception:
        return text


def unprotect_secret_text(stored: str) -> str:
    """Decrypt DPAPI-protected string; transparently passes through legacy plaintext."""
    text = str(stored or "")
    if not text or not text.startswith(_DPAPI_PREFIX):
        return text
    if sys.platform != "win32":
        return ""
    try:
        raw = base64.b64decode(text[len(_DPAPI_PREFIX) :].encode("ascii"))
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        in_blob, _in_buf = _make_blob(raw)
        ent_blob, _ent_buf = _make_blob(_DPAPI_ENTROPY)
        out_blob = _DATA_BLOB()
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            ctypes.byref(ent_blob),
            None,
            None,
            0x1,
            ctypes.byref(out_blob),
        )
        if not ok:
            return ""
        try:
            plain_bytes = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return plain_bytes.decode("utf-8")
        finally:
            kernel32.LocalFree(out_blob.pbData)
    except Exception:
        return ""


def is_dpapi_protected(stored: str) -> bool:
    return str(stored or "").startswith(_DPAPI_PREFIX)


def hash_app_passcode(passcode: str) -> str:
    """Hash a user app passcode with random 16-byte salt and PBKDF2-SHA256."""
    cleaned = str(passcode or "")
    if len(cleaned) < 4:
        raise ValueError("Passcode must be at least 4 characters")
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", cleaned.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return f"{_PBKDF2_PREFIX}:{_PBKDF2_ITERATIONS}:{salt.hex()}:{dk.hex()}"


def verify_app_passcode(passcode: str, encoded_hash: str) -> bool:
    """Verify user-entered passcode in constant time against stored PBKDF2 hash."""
    if not passcode or not encoded_hash:
        return False
    parts = str(encoded_hash).split(":")
    if len(parts) != 4 or parts[0] != _PBKDF2_PREFIX:
        return False
    try:
        iters = int(parts[1])
        salt = bytes.fromhex(parts[2])
        expected = bytes.fromhex(parts[3])
    except Exception:
        return False
    if iters < 10_000 or not salt or not expected:
        return False
    actual = hashlib.pbkdf2_hmac("sha256", str(passcode).encode("utf-8"), salt, iters)
    return hmac.compare_digest(actual, expected)


def _guid_from_str(guid_str: str) -> ctypes.Structure:
    import uuid

    class _GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    return _GUID.from_buffer_copy(uuid.UUID(guid_str).bytes_le)


def _vtable_entry(obj_ptr: ctypes.c_void_p, index: int) -> ctypes.c_void_p:
    vtbl = ctypes.cast(ctypes.c_void_p.from_address(obj_ptr.value), ctypes.POINTER(ctypes.c_void_p))
    return vtbl[index]


def _com_release(obj_ptr: ctypes.c_void_p) -> None:
    if obj_ptr and obj_ptr.value:
        try:
            fn = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(_vtable_entry(obj_ptr, 2))
            fn(obj_ptr)
        except Exception:
            pass


def _resolve_omnihub_hwnd(hwnd: int = 0) -> int:
    if sys.platform != "win32":
        return 0
    user32 = ctypes.windll.user32
    if hwnd and user32.IsWindow(wintypes.HWND(hwnd)):
        return int(hwnd)
    try:
        found = int(user32.FindWindowW(None, "OmniHub") or 0)
        if found and user32.IsWindow(wintypes.HWND(found)):
            return found
    except Exception:
        pass
    try:
        fg = int(user32.GetForegroundWindow() or 0)
        if fg and user32.IsWindow(wintypes.HWND(fg)):
            return fg
    except Exception:
        pass
    return 0


def _focus_owner_window_for_hello(hwnd: int) -> None:
    """Bring the owner window to foreground and allow Windows Credential UI to take focus."""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        user32 = ctypes.windll.user32
        wh = wintypes.HWND(hwnd)
        if not user32.IsWindow(wh):
            return
        if user32.IsIconic(wh):
            user32.ShowWindow(wh, 9)  # SW_RESTORE
        user32.BringWindowToTop(wh)
        user32.SetForegroundWindow(wh)
        user32.AllowSetForegroundWindow(ctypes.c_uint32(0xFFFFFFFF))  # ASFW_ANY
    except Exception:
        pass


def _await_winrt_int32_async(op_ptr: ctypes.c_void_p, timeout_sec: float = 90.0) -> Tuple[str, int, int]:
    """Poll IAsyncInfo until completion and read Int32 enum result via IAsyncOperation::GetResults."""
    import time

    iid_info = _guid_from_str(_IID_IASYNC_INFO)
    qi_fn = ctypes.WINFUNCTYPE(
        ctypes.c_long,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    )(_vtable_entry(op_ptr, 0))
    info_ptr = ctypes.c_void_p()
    hr = qi_fn(op_ptr, ctypes.byref(iid_info), ctypes.byref(info_ptr))
    if hr != 0 or not info_ptr.value:
        return "error", -1, int(hr)

    try:
        get_status = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_int32),
        )(_vtable_entry(info_ptr, 7))
        get_error = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_int32),
        )(_vtable_entry(info_ptr, 8))
        cancel_fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(_vtable_entry(info_ptr, 9))

        deadline = time.monotonic() + max(1.0, float(timeout_sec))
        status = ctypes.c_int32(0)
        while time.monotonic() < deadline:
            hr_st = get_status(info_ptr, ctypes.byref(status))
            if hr_st != 0:
                return "error", -1, int(hr_st)
            if status.value != 0:  # 0 = AsyncStatus::Started
                break
            time.sleep(0.02)
        else:
            try:
                cancel_fn(info_ptr)
            except Exception:
                pass
            return "timeout", -1, 0

        if status.value == 2:  # AsyncStatus::Canceled
            return "canceled", -1, 0
        if status.value == 3:  # AsyncStatus::Error
            err_hr = ctypes.c_int32(0)
            get_error(info_ptr, ctypes.byref(err_hr))
            return "error", -1, int(err_hr.value)

        # AsyncStatus::Completed (1): call IAsyncOperation<T>::GetResults (slot 8)
        get_results = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_int32),
        )(_vtable_entry(op_ptr, 8))
        res_val = ctypes.c_int32(-1)
        hr_res = get_results(op_ptr, ctypes.byref(res_val))
        if hr_res != 0:
            return "error", -1, int(hr_res)
        return "completed", int(res_val.value), 0
    finally:
        _com_release(info_ptr)


def _run_winrt_mta_task(fn) -> Tuple[str, int, int]:
    """Execute a WinRT COM task on a dedicated MTA thread to avoid STA pump deadlocks."""
    import threading

    result_box: dict = {"outcome": ("error", -1, 0), "exc": None}

    def _worker() -> None:
        combase = ctypes.windll.combase
        hr_init = combase.RoInitialize(1)  # RO_INIT_MULTITHREADED
        need_uninit = hr_init in (0, 1)
        try:
            result_box["outcome"] = fn(combase)
        except Exception as exc:
            result_box["exc"] = exc
        finally:
            if need_uninit:
                try:
                    combase.RoUninitialize()
                except Exception:
                    pass

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    t.join()
    if result_box["exc"] is not None:
        raise result_box["exc"]
    return result_box["outcome"]


def check_windows_hello_available(refresh: bool = False) -> Tuple[bool, str]:
    """Check whether Windows Hello (PIN / Fingerprint / Face) is configured on this PC."""
    global _HELLO_AVAIL_CACHE
    if sys.platform != "win32":
        return False, "仅 Windows 设备支持 Windows Hello"
    if _HELLO_AVAIL_CACHE is not None and not refresh:
        return _HELLO_AVAIL_CACHE

    def _check(combase) -> Tuple[str, int, int]:
        cls_name = "Windows.Security.Credentials.UI.UserConsentVerifier"
        hcls = ctypes.c_void_p()
        hr = combase.WindowsCreateString(cls_name, len(cls_name), ctypes.byref(hcls))
        if hr != 0:
            return "error", -1, int(hr)
        factory = ctypes.c_void_p()
        op = ctypes.c_void_p()
        try:
            iid_statics = _guid_from_str(_IID_IUSER_CONSENT_VERIFIER_STATICS)
            hr = combase.RoGetActivationFactory(hcls, ctypes.byref(iid_statics), ctypes.byref(factory))
            if hr != 0 or not factory.value:
                return "error", -1, int(hr)
            check_fn = ctypes.WINFUNCTYPE(
                ctypes.c_long,
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_void_p),
            )(_vtable_entry(factory, 6))
            hr = check_fn(factory, ctypes.byref(op))
            if hr != 0 or not op.value:
                return "error", -1, int(hr)
            return _await_winrt_int32_async(op, timeout_sec=8.0)
        finally:
            _com_release(op)
            _com_release(factory)
            combase.WindowsDeleteString(hcls)

    try:
        kind, val, err_hr = _run_winrt_mta_task(_check)
        if kind == "completed":
            if val == 0:  # Available
                _HELLO_AVAIL_CACHE = (True, "已就绪（支持本机 PIN / 指纹 / 人脸）")
            elif val == 1:  # DeviceNotPresent
                _HELLO_AVAIL_CACHE = (False, "当前系统未检测到生物识别或 Windows Hello 凭据")
            elif val == 2:  # NotConfiguredForUser
                _HELLO_AVAIL_CACHE = (False, "当前 Windows 账户尚未设置 PIN 或指纹/人脸")
            elif val == 3:  # DisabledByPolicy
                _HELLO_AVAIL_CACHE = (False, "已被系统组策略禁用 Windows Hello")
            elif val == 4:  # DeviceBusy
                _HELLO_AVAIL_CACHE = (False, "Windows Hello 设备忙碌中")
            else:
                _HELLO_AVAIL_CACHE = (False, f"Windows Hello 暂不可用 ({val})")
        else:
            _HELLO_AVAIL_CACHE = (False, f"Windows Hello 状态检测异常 (0x{err_hr & 0xFFFFFFFF:08X})")
    except Exception as exc:
        _HELLO_AVAIL_CACHE = (False, f"Windows Hello 状态检测异常: {exc}")
    return _HELLO_AVAIL_CACHE


def verify_with_windows_hello(reason: str = "请验证身份以解锁 OmniHub", hwnd: int = 0) -> Tuple[bool, str]:
    """Prompt system Windows Hello verification dialog anchored to the app window and return (verified, message)."""
    if sys.platform != "win32":
        return False, "当前系统不支持 Windows Hello"

    prompt_text = str(reason or "请验证身份以继续").strip()
    target_hwnd = _resolve_omnihub_hwnd(hwnd)
    if target_hwnd:
        _focus_owner_window_for_hello(target_hwnd)

    def _verify(combase) -> Tuple[str, int, int]:
        cls_name = "Windows.Security.Credentials.UI.UserConsentVerifier"
        hcls = ctypes.c_void_p()
        hmsg = ctypes.c_void_p()
        hr = combase.WindowsCreateString(cls_name, len(cls_name), ctypes.byref(hcls))
        if hr != 0:
            return "error", -1, int(hr)
        hr = combase.WindowsCreateString(prompt_text, len(prompt_text), ctypes.byref(hmsg))
        if hr != 0:
            combase.WindowsDeleteString(hcls)
            return "error", -1, int(hr)

        factory = ctypes.c_void_p()
        op = ctypes.c_void_p()
        try:
            if target_hwnd:
                iid_interop = _guid_from_str(_IID_IUSER_CONSENT_VERIFIER_INTEROP)
                hr = combase.RoGetActivationFactory(hcls, ctypes.byref(iid_interop), ctypes.byref(factory))
                if hr == 0 and factory.value:
                    iid_async_op = _guid_from_str(_IID_IASYNC_OPERATION_VERIFICATION)
                    req_for_win = ctypes.WINFUNCTYPE(
                        ctypes.c_long,
                        ctypes.c_void_p,
                        wintypes.HWND,
                        ctypes.c_void_p,
                        ctypes.c_void_p,
                        ctypes.POINTER(ctypes.c_void_p),
                    )(_vtable_entry(factory, 6))
                    hr = req_for_win(
                        factory,
                        wintypes.HWND(target_hwnd),
                        hmsg,
                        ctypes.byref(iid_async_op),
                        ctypes.byref(op),
                    )
                else:
                    factory = ctypes.c_void_p()

            if not op.value:
                _com_release(factory)
                factory = ctypes.c_void_p()
                iid_statics = _guid_from_str(_IID_IUSER_CONSENT_VERIFIER_STATICS)
                hr = combase.RoGetActivationFactory(hcls, ctypes.byref(iid_statics), ctypes.byref(factory))
                if hr != 0 or not factory.value:
                    return "error", -1, int(hr)
                req_async = ctypes.WINFUNCTYPE(
                    ctypes.c_long,
                    ctypes.c_void_p,
                    ctypes.c_void_p,
                    ctypes.POINTER(ctypes.c_void_p),
                )(_vtable_entry(factory, 7))
                hr = req_async(factory, hmsg, ctypes.byref(op))

            if hr != 0 or not op.value:
                return "error", -1, int(hr)
            return _await_winrt_int32_async(op, timeout_sec=90.0)
        finally:
            _com_release(op)
            _com_release(factory)
            combase.WindowsDeleteString(hmsg)
            combase.WindowsDeleteString(hcls)

    try:
        kind, val, err_hr = _run_winrt_mta_task(_verify)
        if kind == "timeout":
            return False, "Windows Hello 验证超时，请重试"
        if kind == "canceled":
            return False, "已取消 Windows Hello 验证"
        if kind == "completed":
            if val == 0:  # Verified
                return True, "Windows Hello 验证通过"
            if val == 6:  # Canceled
                return False, "已取消 Windows Hello 验证"
            if val in (1, 2, 3):  # DeviceNotPresent / NotConfiguredForUser / DisabledByPolicy
                return False, "本机未启用 Windows Hello，请改用自定义密码"
            if val == 4:  # DeviceBusy
                return False, "Windows Hello 设备忙碌中，请稍后重试"
            if val == 5:  # RetriesExhausted
                return False, "Windows Hello 验证失败次数过多，请改用自定义密码"
            return False, f"Windows Hello 验证未通过 ({val})"
        return False, f"Windows Hello 调用异常 (0x{err_hr & 0xFFFFFFFF:08X})"
    except Exception as exc:
        return False, f"Windows Hello 调用失败: {exc}"


def wipe_directory_contents_best_effort(target_dir: Path) -> None:
    """Remove persisted WebView2 storage directory contents if unlocked."""
    if not target_dir.exists():
        return
    try:
        shutil.rmtree(target_dir, ignore_errors=True)
        target_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
