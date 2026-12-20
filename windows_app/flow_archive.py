"""Google Flow media auto-capture, deduplication, and multi-threaded Range downloader."""

from __future__ import annotations

import hashlib
import mimetypes
import os
import re
import threading
import time
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

import requests

VIDEO_CONTENT_TYPES = ("video/mp4", "video/webm", "video/quicktime")
IMAGE_CONTENT_TYPES = ("image/png", "image/jpeg", "image/webp")
AUDIO_CONTENT_TYPES = ("audio/mpeg", "audio/mp4", "audio/wav", "audio/webm", "audio/ogg")

MIN_AUTO_VIDEO_BYTES = 256 * 1024
MIN_MULTITHREAD_BYTES = 1024 * 1024
BASELINE_WINDOW_SEC = 8.0
MAX_DETECTED_ITEMS = 30
MAX_RECENT_ARCHIVED = 20
CHUNK_RETRIES = 2

_VOLATILE_QUERY_KEYS = frozenset(
    {
        "expires",
        "signature",
        "googleaccessid",
        "x-goog-signature",
        "x-goog-date",
        "x-goog-expires",
        "x-goog-credential",
        "x-goog-signedheaders",
        "x-goog-algorithm",
        "x-goog-security-token",
        "authuser",
        "token",
        "sig",
        "e",
        "key-pair-id",
        "policy",
        "range",
    }
)

_EXT_BY_CONTENT_TYPE = {
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "audio/mpeg": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/mp4": ".m4a",
    "audio/ogg": ".ogg",
    "audio/webm": ".webm",
}

_INVALID_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_CONTENT_RANGE_RE = re.compile(r"bytes\s+\d+-\d+/(\d+)", re.IGNORECASE)
_CONTENT_RANGE_WILDCARD_RE = re.compile(r"bytes\s+\*/(\d+)", re.IGNORECASE)


def _get_proxies() -> Dict[str, str]:
    proxies = urllib.request.getproxies() or {}
    out: Dict[str, str] = {}
    http_p = proxies.get("http")
    https_p = proxies.get("https") or http_p
    if http_p:
        out["http"] = http_p
    if https_p:
        out["https"] = https_p
    return out


def normalize_page_key(page_url: str) -> str:
    raw = (page_url or "").strip()
    if not raw:
        return ""
    try:
        sp = urlsplit(raw)
        return f"{sp.scheme.lower()}://{sp.netloc.lower()}{sp.path}"
    except Exception:
        return raw.split("?", 1)[0]


def normalize_media_url_key(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        sp = urlsplit(raw)
        kept_params = [
            (k, v)
            for k, v in parse_qsl(sp.query, keep_blank_values=True)
            if k.lower() not in _VOLATILE_QUERY_KEYS
        ]
        kept_params.sort()
        canonical = urlunsplit(
            (sp.scheme.lower(), sp.netloc.lower(), sp.path, urlencode(kept_params, doseq=True), "")
        )
    except Exception:
        canonical = raw
    return hashlib.sha256(canonical.encode("utf-8", errors="ignore")).hexdigest()[:24]


def is_signed_direct_media_url(url: str) -> bool:
    raw = (url or "").strip()
    if not raw.lower().startswith("https://"):
        return False
    try:
        sp = urlsplit(raw)
        host = sp.netloc.lower().split(":", 1)[0]
        query_keys = {k.lower() for k, _ in parse_qsl(sp.query, keep_blank_values=True)}
    except Exception:
        return False
    signed_hosts = (
        "storage.googleapis.com",
        ".googleusercontent.com",
        ".storage.googleapis.com",
    )
    is_google_storage = any(host == h or host.endswith(h) for h in signed_hosts)
    has_sig = bool(
        query_keys
        & {"x-goog-signature", "signature", "googleaccessid", "x-goog-credential", "policy"}
    )
    return is_google_storage and has_sig


def parse_content_range_total(content_range: str) -> int:
    raw = (content_range or "").strip()
    if not raw:
        return 0
    m = _CONTENT_RANGE_RE.search(raw) or _CONTENT_RANGE_WILDCARD_RE.search(raw)
    if not m:
        return 0
    try:
        return max(0, int(m.group(1)))
    except Exception:
        return 0


def infer_media_type_from_url_or_mime(url: str = "", content_type: str = "") -> str:
    ct = (content_type or "").split(";", 1)[0].strip().lower()
    if ct.startswith("video/"):
        return "video"
    if ct.startswith("image/"):
        return "image"
    if ct.startswith("audio/"):
        return "audio"
    path_lower = urlsplit(url).path.lower() if url else ""
    if path_lower.endswith((".mp4", ".webm", ".mov", ".m4v", ".mkv")):
        return "video"
    if path_lower.endswith((".png", ".jpg", ".jpeg", ".webp")):
        return "image"
    if path_lower.endswith((".mp3", ".wav", ".m4a", ".ogg")):
        return "audio"
    return "video"


def infer_extension(url: str = "", content_type: str = "", media_type: str = "video") -> str:
    ct = (content_type or "").split(";", 1)[0].strip().lower()
    if ct in _EXT_BY_CONTENT_TYPE:
        return _EXT_BY_CONTENT_TYPE[ct]
    if url:
        try:
            name = unquote(Path(urlsplit(url).path).name)
            ext = Path(name).suffix.lower()
            if ext in {".mp4", ".webm", ".mov", ".png", ".jpg", ".jpeg", ".webp", ".mp3", ".wav", ".m4a", ".ogg"}:
                return ext
        except Exception:
            pass
    if media_type == "image":
        return ".png"
    if media_type == "audio":
        return ".mp3"
    return ".mp4"


def sanitize_filename(name: str, default_ext: str = ".mp4") -> str:
    ext_fallback = default_ext if default_ext.startswith(".") else f".{default_ext}"
    raw = unquote((name or "").strip())
    # Strip any path segments to prevent traversal.
    raw = raw.replace("\\", "/").split("/")[-1]
    raw = _INVALID_FILENAME_RE.sub("_", raw).strip(" .")
    if not raw:
        stamp = time.strftime("%Y%m%d_%H%M%S")
        return f"flow_{stamp}_{uuid.uuid4().hex[:6]}{ext_fallback}"
    p = Path(raw)
    stem = _INVALID_FILENAME_RE.sub("_", p.stem).strip(" .")
    ext = p.suffix.lower()
    if not ext or len(ext) > 8 or not re.fullmatch(r"\.[a-z0-9]+", ext):
        ext = ext_fallback
    if not stem:
        stem = f"flow_{uuid.uuid4().hex[:6]}"
    if len(stem) > 100:
        stem = stem[:100].rstrip(" ._")
    return f"{stem}{ext}"


def make_unique_path(target_dir: Path, filename: str) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_filename(filename, Path(filename).suffix or ".mp4")
    candidate = target_dir / safe_name
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    ext = candidate.suffix
    idx = 2
    while True:
        alt = target_dir / f"{stem}_{idx}{ext}"
        if not alt.exists():
            return alt
        idx += 1


def _suggest_filename_from_url(url: str, content_type: str = "", media_type: str = "video") -> str:
    ext = infer_extension(url=url, content_type=content_type, media_type=media_type)
    try:
        base = unquote(Path(urlsplit(url).path).name)
        if base and "." in base and len(base) <= 120:
            return sanitize_filename(base, default_ext=ext)
    except Exception:
        pass
    stamp = time.strftime("%Y%m%d_%H%M%S")
    prefix = "flow_video" if media_type == "video" else ("flow_img" if media_type == "image" else "flow_audio")
    return sanitize_filename(f"{prefix}_{stamp}_{uuid.uuid4().hex[:4]}{ext}", default_ext=ext)


def validate_downloaded_media(path: Path, media_type: str = "video") -> Tuple[bool, str]:
    try:
        if not path.exists() or not path.is_file():
            return False, "文件不存在"
        size = path.stat().st_size
        if size <= 0:
            return False, "文件为空"
        with path.open("rb") as f:
            head = f.read(64)
    except Exception as exc:
        return False, f"无法读取文件: {exc}"

    ext = path.suffix.lower()
    mtype = (media_type or "").lower()
    if mtype == "video" or ext in {".mp4", ".mov", ".m4v", ".webm"}:
        if ext in {".mp4", ".mov", ".m4v"}:
            if b"ftyp" in head:
                return True, ""
            return False, "MP4 文件头校验失败"
        if ext == ".webm":
            if head.startswith(b"\x1a\x45\xdf\xa3"):
                return True, ""
            return False, "WebM 文件头校验失败"
        if b"ftyp" in head or head.startswith(b"\x1a\x45\xdf\xa3"):
            return True, ""
        return False, "视频文件头校验失败"

    if mtype == "image" or ext in {".png", ".jpg", ".jpeg", ".webp"}:
        if head.startswith(b"\x89PNG\r\n\x1a\n"):
            return True, ""
        if head.startswith(b"\xff\xd8\xff"):
            return True, ""
        if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            return True, ""
        return False, "图片文件头校验失败"

    if mtype == "audio" or ext in {".mp3", ".wav", ".ogg", ".m4a"}:
        if (
            head.startswith(b"ID3")
            or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0)
            or (len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WAVE")
            or head.startswith(b"OggS")
            or b"ftyp" in head
        ):
            return True, ""
        return False, "音频文件头校验失败"

    return True, ""


def _compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


class _DownloadCancelled(Exception):
    """Raised when a user cancels an active Flow download."""


@dataclass
class _DownloadTask:
    task_id: str
    url: str
    url_key: str
    suggested_name: str
    media_type: str
    project_id: str
    target_dir: Path
    threads: int
    request_headers: Dict[str, str] = field(default_factory=dict)
    total_bytes: int = 0
    downloaded_bytes: int = 0
    started_at: float = field(default_factory=time.monotonic)
    speed_mbps: float = 0.0
    effective_threads: int = 1
    phase: str = "probing"
    cancel_event: threading.Event = field(default_factory=threading.Event)


class FlowArchiveManager:
    """Thread-safe Google Flow video/media auto-capture and accelerated downloader."""

    def __init__(
        self,
        *,
        resolve_target_dir: Callable[[Optional[str]], Path],
        get_active_project_id: Callable[[], str],
        get_config: Callable[[], Dict[str, Any]],
        on_archived: Callable[[Path, str, str, str], None],
        on_status_changed: Optional[Callable[[], None]] = None,
        log_fn: Optional[Callable[[str], None]] = None,
        baseline_window_sec: float = BASELINE_WINDOW_SEC,
        min_auto_video_bytes: int = MIN_AUTO_VIDEO_BYTES,
    ) -> None:
        self._resolve_target_dir = resolve_target_dir
        self._get_active_project_id = get_active_project_id
        self._get_config = get_config
        self._on_archived = on_archived
        self._on_status_changed = on_status_changed
        self._log_fn = log_fn
        self._baseline_window_sec = float(baseline_window_sec)
        self._min_auto_video_bytes = int(min_auto_video_bytes)

        self._lock = threading.RLock()
        self._executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix="flow_dl")
        self._current_page_key = ""
        self._baseline_until = 0.0
        self._baseline_keys: set[str] = set()
        self._archived_keys: set[str] = set()
        self._archived_hashes: Dict[str, str] = {}  # (dir_norm, sha256) -> existing path
        self._in_flight_keys: set[str] = set()
        self._active_tasks: Dict[str, _DownloadTask] = {}
        self._detected: List[Dict[str, Any]] = []
        self._recent_archived: List[Dict[str, Any]] = []
        self._total_archived_count = 0
        self._last_notify_at = 0.0

    def _log(self, message: str) -> None:
        if self._log_fn is not None:
            try:
                self._log_fn(message)
            except Exception:
                pass

    def _notify(self, force: bool = False) -> None:
        if self._on_status_changed is None:
            return
        now = time.monotonic()
        with self._lock:
            if not force and (now - self._last_notify_at) < 0.25:
                return
            self._last_notify_at = now
        try:
            self._on_status_changed()
        except Exception:
            pass

    def _safe_config(self) -> Dict[str, Any]:
        try:
            cfg = self._get_config() or {}
        except Exception:
            cfg = {}
        threads = int(cfg.get("download_threads", 4) or 4)
        return {
            "auto_capture_video": bool(cfg.get("auto_capture_video", True)),
            "intercept_downloads": bool(cfg.get("intercept_downloads", True)),
            "download_threads": max(1, min(8, threads)),
        }

    def on_page_changed(self, page_url: str) -> None:
        page_key = normalize_page_key(page_url)
        if not page_key:
            return
        with self._lock:
            if page_key != self._current_page_key:
                self._current_page_key = page_key
                self._baseline_until = time.monotonic() + self._baseline_window_sec

    def _upsert_detected(
        self,
        *,
        key: str,
        url: str,
        filename: str,
        total_bytes: int,
        status: str,
        page_url: str = "",
        media_type: str = "video",
        error: str = "",
    ) -> Dict[str, Any]:
        now_ts = time.time()
        with self._lock:
            for item in self._detected:
                if item["key"] == key:
                    if url:
                        item["url"] = url
                    if total_bytes > 0:
                        item["total_mb"] = round(total_bytes / (1024.0 * 1024.0), 2)
                    if filename:
                        item["filename"] = filename
                    item["status"] = status
                    item["ts"] = now_ts
                    if error or status in {"archived", "downloading"}:
                        item["error"] = error
                    return dict(item)
            entry = {
                "key": key,
                "url": url,
                "filename": filename,
                "media_type": media_type,
                "total_mb": round(total_bytes / (1024.0 * 1024.0), 2) if total_bytes > 0 else 0.0,
                "status": status,
                "page_url": page_url,
                "error": error,
                "ts": now_ts,
            }
            self._detected.insert(0, entry)
            if len(self._detected) > MAX_DETECTED_ITEMS:
                del self._detected[MAX_DETECTED_ITEMS:]
            return dict(entry)

    def observe_video_response(
        self,
        *,
        url: str,
        content_type: str = "",
        content_length: int = 0,
        content_range: str = "",
        page_url: str = "",
        request_headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Fast in-memory filter safe to call from WebView2 UI thread."""
        raw_url = (url or "").strip()
        if not raw_url.lower().startswith("https://"):
            return {"accepted": False, "reason": "unsupported_scheme"}

        ct = (content_type or "").split(";", 1)[0].strip().lower()
        path_lower = ""
        try:
            path_lower = urlsplit(raw_url).path.lower()
        except Exception:
            pass

        is_video = ct.startswith("video/") or (
            path_lower.endswith((".mp4", ".webm", ".mov"))
            and (not ct or ct == "application/octet-stream")
        )
        if not is_video:
            return {"accepted": False, "reason": "not_video"}

        total_size = max(int(content_length or 0), parse_content_range_total(content_range))
        if 0 < total_size < self._min_auto_video_bytes:
            return {"accepted": False, "reason": "too_small"}

        if page_url:
            self.on_page_changed(page_url)

        url_key = normalize_media_url_key(raw_url)
        if not url_key:
            return {"accepted": False, "reason": "invalid_url"}

        filename = _suggest_filename_from_url(raw_url, content_type=ct, media_type="video")
        cfg = self._safe_config()
        now_mono = time.monotonic()

        with self._lock:
            if url_key in self._archived_keys or url_key in self._in_flight_keys:
                return {"accepted": False, "reason": "duplicate", "key": url_key}
            if self._baseline_until == 0.0:
                self._baseline_until = now_mono + self._baseline_window_sec
            in_baseline = now_mono < self._baseline_until
            if in_baseline:
                self._baseline_keys.add(url_key)
                self._upsert_detected(
                    key=url_key,
                    url=raw_url,
                    filename=filename,
                    total_bytes=total_size,
                    status="baseline",
                    page_url=page_url,
                    media_type="video",
                )
                return {"accepted": False, "reason": "baseline", "key": url_key}
            if url_key in self._baseline_keys:
                return {"accepted": False, "reason": "baseline_known", "key": url_key}
            if not cfg["auto_capture_video"]:
                self._upsert_detected(
                    key=url_key,
                    url=raw_url,
                    filename=filename,
                    total_bytes=total_size,
                    status="needs_manual",
                    page_url=page_url,
                    media_type="video",
                )
                return {"accepted": False, "reason": "auto_capture_disabled", "key": url_key}

        return self.submit_download(
            url=raw_url,
            suggested_name=filename,
            media_type="video",
            force=False,
            request_headers=request_headers,
            known_total_bytes=total_size,
        )

    def submit_download(
        self,
        *,
        url: str,
        suggested_name: str = "",
        media_type: str = "video",
        project_id: Optional[str] = None,
        force: bool = False,
        request_headers: Optional[Dict[str, str]] = None,
        known_total_bytes: int = 0,
    ) -> Dict[str, Any]:
        raw_url = (url or "").strip()
        if not raw_url.lower().startswith(("http://", "https://")):
            return {"ok": False, "accepted": False, "error": "unsupported_url"}

        url_key = normalize_media_url_key(raw_url)
        cfg = self._safe_config()
        resolved_pid = (project_id or self._get_active_project_id() or "proj_default").strip()
        target_dir = self._resolve_target_dir(resolved_pid)
        default_ext = infer_extension(url=raw_url, media_type=media_type)
        fname = sanitize_filename(
            suggested_name or _suggest_filename_from_url(raw_url, media_type=media_type),
            default_ext=default_ext,
        )

        with self._lock:
            if not force and (url_key in self._archived_keys or url_key in self._in_flight_keys):
                return {"ok": True, "accepted": False, "reason": "duplicate", "key": url_key}
            if url_key in self._in_flight_keys:
                return {"ok": True, "accepted": False, "reason": "in_flight", "key": url_key}
            self._in_flight_keys.add(url_key)
            task_id = f"flow_{uuid.uuid4().hex[:8]}"
            task = _DownloadTask(
                task_id=task_id,
                url=raw_url,
                url_key=url_key,
                suggested_name=fname,
                media_type=media_type,
                project_id=resolved_pid,
                target_dir=target_dir,
                threads=cfg["download_threads"],
                request_headers=dict(request_headers or {}),
                total_bytes=max(0, int(known_total_bytes or 0)),
            )
            self._active_tasks[task_id] = task
            self._upsert_detected(
                key=url_key,
                url=raw_url,
                filename=fname,
                total_bytes=task.total_bytes,
                status="downloading",
                media_type=media_type,
            )

        self._executor.submit(self._download_worker, task)
        self._notify(force=True)
        return {"ok": True, "accepted": True, "task_id": task_id, "key": url_key}

    def download_candidate(self, key_or_url: str, project_id: Optional[str] = None) -> Dict[str, Any]:
        needle = (key_or_url or "").strip()
        if not needle:
            return {"ok": False, "message": "未指定下载项。"}
        found: Optional[Dict[str, Any]] = None
        with self._lock:
            for item in self._detected:
                if item["key"] == needle or item["url"] == needle:
                    found = dict(item)
                    break
        if found is None:
            if needle.lower().startswith(("http://", "https://")):
                return self.submit_download(url=needle, project_id=project_id, force=True)
            return {"ok": False, "message": "未找到对应的视频记录。"}
        res = self.submit_download(
            url=found["url"],
            suggested_name=found.get("filename") or "",
            media_type=found.get("media_type") or "video",
            project_id=project_id,
            force=True,
        )
        if res.get("accepted"):
            return {"ok": True, "message": "已加入加速下载队列。", **res}
        return {"ok": True, "message": "该任务已在下载中。", **res}

    def register_external_download_completed(
        self,
        file_path: Path,
        project_id: Optional[str] = None,
        media_type: str = "video",
        url: str = "",
    ) -> Tuple[bool, str]:
        p = Path(file_path)
        ok, err = validate_downloaded_media(p, media_type=media_type)
        if not ok:
            self._log(f"[Google Flow] 下载校验失败 ({p.name}): {err}")
            return False, err
        resolved_pid = (project_id or self._get_active_project_id() or "proj_default").strip()
        url_key = normalize_media_url_key(url) if url else hashlib.sha256(str(p).encode("utf-8")).hexdigest()[:24]
        self._record_archived(p, resolved_pid, media_type, url_key)
        self._log(f"[Google Flow] 已拦截归档: {p.name}")
        return True, ""

    def _record_archived(self, file_path: Path, project_id: str, media_type: str, url_key: str) -> None:
        try:
            size_mb = round(file_path.stat().st_size / (1024.0 * 1024.0), 2)
        except Exception:
            size_mb = 0.0
        now_ts = time.time()
        with self._lock:
            self._archived_keys.add(url_key)
            self._recent_archived.insert(
                0,
                {
                    "id": f"arc_{uuid.uuid4().hex[:8]}",
                    "filename": file_path.name,
                    "path": str(file_path),
                    "media_type": media_type,
                    "size_mb": size_mb,
                    "project_id": project_id,
                    "ts": now_ts,
                },
            )
            if len(self._recent_archived) > MAX_RECENT_ARCHIVED:
                del self._recent_archived[MAX_RECENT_ARCHIVED:]
            self._total_archived_count += 1
            for item in self._detected:
                if item["key"] == url_key:
                    item["status"] = "archived"
                    item["filename"] = file_path.name
                    item["error"] = ""
                    break
        try:
            self._on_archived(file_path, project_id, media_type, url_key)
        except Exception as exc:
            self._log(f"[Google Flow] 入库回调异常: {exc}")
        self._notify(force=True)

    def _build_session(self, task: _DownloadTask) -> requests.Session:
        sess = requests.Session()
        proxies = _get_proxies()
        if proxies:
            sess.proxies.update(proxies)
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
        }
        for k, v in task.request_headers.items():
            kl = k.lower()
            if kl in {"referer", "origin", "user-agent"} and v:
                headers[k] = v
        sess.headers.update(headers)
        return sess

    def cancel_download(self, task_id: str) -> Dict[str, Any]:
        tid = (task_id or "").strip()
        if not tid:
            return {"ok": False, "message": "未指定任务 ID。"}
        with self._lock:
            task = self._active_tasks.get(tid)
            if task is None:
                return {"ok": False, "message": "任务已结束或不存在。"}
            task.cancel_event.set()
            self._upsert_detected(
                key=task.url_key,
                url=task.url,
                filename=task.suggested_name,
                total_bytes=task.total_bytes,
                status="needs_manual",
                media_type=task.media_type,
                error="已取消下载",
            )
            self._active_tasks.pop(tid, None)
            self._in_flight_keys.discard(task.url_key)
        self._notify(force=True)
        return {"ok": True, "message": "已取消下载。"}

    def _probe_remote(self, sess: requests.Session, url: str) -> Tuple[int, int, bool, str]:
        """Return (status_code, total_bytes, supports_range, content_type)."""
        status_code = 0
        total_bytes = 0
        supports_range = False
        content_type = ""
        try:
            resp = sess.head(url, allow_redirects=True, timeout=(6, 10))
            status_code = resp.status_code
            content_type = str(resp.headers.get("Content-Type") or "")
            cl = resp.headers.get("Content-Length")
            if cl and str(cl).isdigit():
                total_bytes = int(cl)
            ar = str(resp.headers.get("Accept-Ranges") or "").lower()
            if "bytes" in ar:
                supports_range = True
            if status_code in {200, 206} and total_bytes > 0 and (supports_range or total_bytes < MIN_MULTITHREAD_BYTES):
                return status_code, total_bytes, supports_range, content_type
            if status_code in {401, 403}:
                # Some signed endpoints reject HEAD with 403; verify with a 1-byte Range GET.
                pass
        except requests.RequestException:
            pass

        try:
            with sess.get(url, headers={"Range": "bytes=0-0"}, stream=True, allow_redirects=True, timeout=(6, 10)) as r:
                status_code = r.status_code
                content_type = str(r.headers.get("Content-Type") or content_type)
                cr = str(r.headers.get("Content-Range") or "")
                parsed_total = parse_content_range_total(cr)
                if parsed_total > 0:
                    total_bytes = parsed_total
                elif r.status_code == 200:
                    cl = r.headers.get("Content-Length")
                    if cl and str(cl).isdigit():
                        total_bytes = int(cl)
                if r.status_code == 206:
                    supports_range = True
        except requests.RequestException:
            pass

        return status_code, total_bytes, supports_range, content_type

    def _update_progress(self, task: _DownloadTask, delta_bytes: int) -> None:
        with self._lock:
            if delta_bytes > 0:
                task.phase = "downloading"
            task.downloaded_bytes += delta_bytes
            elapsed = max(0.05, time.monotonic() - task.started_at)
            task.speed_mbps = (task.downloaded_bytes / (1024.0 * 1024.0)) / elapsed
        self._notify(force=False)

    def _download_range_chunk(
        self,
        url: str,
        headers: Dict[str, str],
        proxies: Dict[str, str],
        part_path: Path,
        start: int,
        end: int,
        task: _DownloadTask,
    ) -> None:
        expected = end - start + 1
        last_exc: Optional[Exception] = None
        for attempt in range(CHUNK_RETRIES + 1):
            if task.cancel_event.is_set():
                raise _DownloadCancelled()
            written = 0
            try:
                req_headers = dict(headers)
                req_headers["Range"] = f"bytes={start}-{end}"
                with requests.get(
                    url,
                    headers=req_headers,
                    proxies=proxies,
                    stream=True,
                    allow_redirects=True,
                    timeout=(12, 60),
                ) as resp:
                    if resp.status_code != 206:
                        raise RuntimeError(f"分片响应异常 HTTP {resp.status_code}")
                    with part_path.open("r+b") as f:
                        f.seek(start)
                        for chunk in resp.iter_content(chunk_size=128 * 1024):
                            if task.cancel_event.is_set():
                                raise _DownloadCancelled()
                            if not chunk:
                                continue
                            f.write(chunk)
                            written += len(chunk)
                            self._update_progress(task, len(chunk))
                if written != expected:
                    raise RuntimeError(f"分片长度不匹配: {written}/{expected}")
                return
            except _DownloadCancelled:
                raise
            except Exception as exc:
                last_exc = exc
                if written > 0:
                    self._update_progress(task, -written)
                if attempt < CHUNK_RETRIES:
                    time.sleep(0.4 * (attempt + 1))
        raise RuntimeError(f"分片下载失败 [{start}-{end}]: {last_exc}")

    def _download_multithread(self, sess: requests.Session, task: _DownloadTask, part_path: Path, total_bytes: int) -> None:
        threads = max(2, min(8, task.threads))
        # Avoid tiny shards when file is small.
        max_reasonable = max(2, total_bytes // (512 * 1024))
        threads = min(threads, max_reasonable)
        with self._lock:
            task.effective_threads = threads
            task.total_bytes = total_bytes
            task.downloaded_bytes = 0
            task.started_at = time.monotonic()

        with part_path.open("wb") as f:
            f.truncate(total_bytes)

        chunk_size = total_bytes // threads
        ranges: List[Tuple[int, int]] = []
        for i in range(threads):
            s = i * chunk_size
            e = total_bytes - 1 if i == threads - 1 else (s + chunk_size - 1)
            ranges.append((s, e))

        headers = dict(sess.headers)
        proxies = dict(sess.proxies)
        with ThreadPoolExecutor(max_workers=threads, thread_name_prefix="flow_seg") as pool:
            futs = [
                pool.submit(
                    self._download_range_chunk,
                    task.url,
                    headers,
                    proxies,
                    part_path,
                    s,
                    e,
                    task,
                )
                for s, e in ranges
            ]
            for fut in as_completed(futs):
                fut.result()

    def _download_single_stream(self, sess: requests.Session, task: _DownloadTask, part_path: Path) -> str:
        with self._lock:
            task.effective_threads = 1
            task.downloaded_bytes = 0
            task.started_at = time.monotonic()
        with sess.get(task.url, stream=True, allow_redirects=True, timeout=(12, 90)) as resp:
            if resp.status_code in {401, 403}:
                raise PermissionError(f"HTTP {resp.status_code}")
            if resp.status_code >= 400:
                raise RuntimeError(f"HTTP {resp.status_code}")
            cl = resp.headers.get("Content-Length")
            if cl and str(cl).isdigit():
                with self._lock:
                    task.total_bytes = int(cl)
            ct = str(resp.headers.get("Content-Type") or "")
            with part_path.open("wb") as f:
                for chunk in resp.iter_content(chunk_size=128 * 1024):
                    if task.cancel_event.is_set():
                        raise _DownloadCancelled()
                    if not chunk:
                        continue
                    f.write(chunk)
                    self._update_progress(task, len(chunk))
            return ct

    def _download_worker(self, task: _DownloadTask) -> None:
        part_path: Optional[Path] = None
        try:
            task.target_dir.mkdir(parents=True, exist_ok=True)
            sess = self._build_session(task)
            status_code, total_bytes, supports_range, probe_ct = self._probe_remote(sess, task.url)
            if task.cancel_event.is_set():
                raise _DownloadCancelled()

            if status_code in {401, 403}:
                with self._lock:
                    self._upsert_detected(
                        key=task.url_key,
                        url=task.url,
                        filename=task.suggested_name,
                        total_bytes=total_bytes,
                        status="needs_manual",
                        media_type=task.media_type,
                        error="需要网页登录态，请点击网页下载按钮",
                    )
                return

            if probe_ct:
                ext = infer_extension(url=task.url, content_type=probe_ct, media_type=task.media_type)
                if Path(task.suggested_name).suffix.lower() != ext and Path(task.suggested_name).suffix.lower() not in {
                    ".mp4",
                    ".webm",
                    ".mov",
                    ".png",
                    ".jpg",
                    ".jpeg",
                    ".webp",
                    ".mp3",
                    ".wav",
                    ".m4a",
                }:
                    task.suggested_name = sanitize_filename(f"{Path(task.suggested_name).stem}{ext}", default_ext=ext)

            part_path = task.target_dir / f".{task.task_id}.part"
            if supports_range and total_bytes >= MIN_MULTITHREAD_BYTES and task.threads > 1:
                try:
                    self._download_multithread(sess, task, part_path, total_bytes)
                except _DownloadCancelled:
                    raise
                except Exception as exc:
                    if task.cancel_event.is_set():
                        raise _DownloadCancelled()
                    self._log(f"[Google Flow] 分片下载回退单线程 ({task.suggested_name}): {exc}")
                    self._download_single_stream(sess, task, part_path)
            else:
                self._download_single_stream(sess, task, part_path)

            if task.cancel_event.is_set():
                raise _DownloadCancelled()

            # Validate magic bytes before renaming into target directory.
            val_probe = part_path
            ext_final = Path(task.suggested_name).suffix.lower() or ".mp4"
            ok, err = self._validate_part_file(val_probe, ext_final, task.media_type)
            if not ok:
                raise RuntimeError(f"媒体校验未通过: {err}")

            digest = _compute_file_sha256(part_path)
            dir_norm = str(task.target_dir.resolve()).lower()
            hash_key = f"{dir_norm}::{digest}"
            with self._lock:
                existing_str = self._archived_hashes.get(hash_key)
                if existing_str and Path(existing_str).exists():
                    part_path.unlink(missing_ok=True)
                    part_path = None
                    self._archived_keys.add(task.url_key)
                    for item in self._detected:
                        if item["key"] == task.url_key:
                            item["status"] = "archived"
                            item["filename"] = Path(existing_str).name
                            break
                    self._log(f"[Google Flow] 内容已存在，跳过重复落盘: {Path(existing_str).name}")
                    return

            final_path = make_unique_path(task.target_dir, task.suggested_name)
            os.replace(part_path, final_path)
            part_path = None

            with self._lock:
                self._archived_hashes[hash_key] = str(final_path)

            self._record_archived(final_path, task.project_id, task.media_type, task.url_key)
            self._log(
                f"[Google Flow] 自动下载入库 ({task.effective_threads} 线程): {final_path.name} -> {task.target_dir}"
            )
        except _DownloadCancelled:
            self._log(f"[Google Flow] 已取消下载: {task.suggested_name}")
        except PermissionError:
            with self._lock:
                self._upsert_detected(
                    key=task.url_key,
                    url=task.url,
                    filename=task.suggested_name,
                    total_bytes=task.total_bytes,
                    status="needs_manual",
                    media_type=task.media_type,
                    error="需要网页登录态，请点击网页下载按钮",
                )
        except Exception as exc:
            self._log(f"[Google Flow] 下载失败 ({task.suggested_name}): {exc}")
            with self._lock:
                self._upsert_detected(
                    key=task.url_key,
                    url=task.url,
                    filename=task.suggested_name,
                    total_bytes=task.total_bytes,
                    status="failed",
                    media_type=task.media_type,
                    error=str(exc),
                )
        finally:
            if part_path is not None:
                try:
                    part_path.unlink(missing_ok=True)
                except Exception:
                    pass
            with self._lock:
                self._active_tasks.pop(task.task_id, None)
                self._in_flight_keys.discard(task.url_key)
            self._notify(force=True)

    @staticmethod
    def _validate_part_file(part_path: Path, ext: str, media_type: str) -> Tuple[bool, str]:
        try:
            if not part_path.exists() or part_path.stat().st_size <= 0:
                return False, "文件为空"
            with part_path.open("rb") as f:
                head = f.read(64)
        except Exception as exc:
            return False, str(exc)

        mtype = (media_type or "").lower()
        ext_l = (ext or "").lower()
        if mtype == "video" or ext_l in {".mp4", ".mov", ".m4v", ".webm"}:
            if ext_l in {".mp4", ".mov", ".m4v"}:
                return (b"ftyp" in head, "MP4 文件头校验失败")
            if ext_l == ".webm":
                return (head.startswith(b"\x1a\x45\xdf\xa3"), "WebM 文件头校验失败")
            return (b"ftyp" in head or head.startswith(b"\x1a\x45\xdf\xa3"), "视频文件头校验失败")
        if mtype == "image" or ext_l in {".png", ".jpg", ".jpeg", ".webp"}:
            ok = (
                head.startswith(b"\x89PNG\r\n\x1a\n")
                or head.startswith(b"\xff\xd8\xff")
                or (len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP")
            )
            return (ok, "图片文件头校验失败")
        return True, ""

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            active_list = []
            for t in self._active_tasks.values():
                pct = 0.0
                if t.total_bytes > 0:
                    pct = max(0.0, min(100.0, (t.downloaded_bytes / t.total_bytes) * 100.0))
                active_list.append(
                    {
                        "id": t.task_id,
                        "filename": t.suggested_name,
                        "media_type": t.media_type,
                        "progress_pct": round(pct, 1),
                        "downloaded_mb": round(t.downloaded_bytes / (1024.0 * 1024.0), 2),
                        "total_mb": round(t.total_bytes / (1024.0 * 1024.0), 2),
                        "speed_mbps": round(max(0.0, t.speed_mbps), 2),
                        "threads": t.effective_threads,
                        "phase": t.phase,
                        "target_dir": str(t.target_dir),
                    }
                )
            return {
                "active_downloads": active_list,
                "recent_archived": [dict(x) for x in self._recent_archived],
                "recent_detected": [dict(x) for x in self._detected[:20]],
                "total_archived_count": self._total_archived_count,
                "active_count": len(active_list),
            }

    def shutdown(self) -> None:
        try:
            self._executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
