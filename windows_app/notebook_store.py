"""Thread-safe local NotebookLM-style notebook, multi-source & Studio 8-output store."""

from __future__ import annotations

import json
import re
import shutil
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from windows_app import ai_studio_client


STUDIO_TYPES = (
    "audio_overview",
    "video_overview",
    "slides",
    "mind_map",
    "report",
    "flashcards",
    "quiz",
    "infographic",
)


def _research_file_url(path_str: str) -> str:
    clean = str(path_str or "").strip()
    if not clean:
        return ""
    return f"/api/research/file?path={urllib.parse.quote(clean, safe='')}"


class NotebookStore:
    """Manages notebooks, sources (file/url/text/search/media), chat & Studio artifacts."""

    def __init__(
        self,
        root_dir: Path,
        on_change: Optional[Callable[[], None]] = None,
        on_log: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._lock = threading.RLock()
        self._on_change = on_change
        self._on_log = on_log
        self._root_dir = Path(root_dir)
        self._notebooks: List[Dict[str, Any]] = []
        self._active_notebook_id: str = "nb_default"
        self._load_locked()

    def set_root_dir(self, next_root: Path) -> None:
        with self._lock:
            self._root_dir = Path(next_root)
            self._root_dir.mkdir(parents=True, exist_ok=True)
            self._load_locked()
        self._emit()

    @property
    def root_dir(self) -> Path:
        return self._root_dir

    def _emit(self) -> None:
        if self._on_change is not None:
            try:
                self._on_change()
            except Exception:
                pass

    def _log(self, msg: str) -> None:
        if self._on_log is not None:
            try:
                self._on_log(msg)
            except Exception:
                pass

    def _store_path(self) -> Path:
        self._root_dir.mkdir(parents=True, exist_ok=True)
        return self._root_dir / "notebooks.json"

    def _nb_dir(self, nb_id: str) -> Path:
        safe = re.sub(r"[^a-zA-Z0-9_-]+", "_", nb_id).strip("_") or "nb_default"
        d = self._root_dir / "notebooks" / safe
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _default_notebook(self) -> Dict[str, Any]:
        now = time.time()
        return {
            "id": "nb_default",
            "title": "未命名的笔记本",
            "created_ts": now,
            "updated_ts": now,
            "chat_busy": False,
            "sources": [],
            "chat_messages": [],
            "studio_outputs": [],
        }

    def _load_locked(self) -> None:
        p = self._store_path()
        loaded_nbs: List[Dict[str, Any]] = []
        active_id = "nb_default"
        if p.exists():
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    active_id = str(raw.get("active_notebook_id") or "nb_default")
                    for nb in raw.get("notebooks") or []:
                        if not isinstance(nb, dict) or not nb.get("id"):
                            continue
                        item = {
                            "id": str(nb["id"]),
                            "title": str(nb.get("title") or "未命名的笔记本"),
                            "created_ts": float(nb.get("created_ts") or time.time()),
                            "updated_ts": float(nb.get("updated_ts") or time.time()),
                            "chat_busy": False,
                            "sources": [],
                            "chat_messages": list(nb.get("chat_messages") or []),
                            "studio_outputs": [],
                        }
                        for s in nb.get("sources") or []:
                            if not isinstance(s, dict) or not s.get("id"):
                                continue
                            s_copy = dict(s)
                            if s_copy.get("status") == "loading":
                                s_copy["status"] = "ready" if s_copy.get("content") else "failed"
                            item["sources"].append(s_copy)
                        for o in nb.get("studio_outputs") or []:
                            if not isinstance(o, dict) or not o.get("id"):
                                continue
                            o_copy = dict(o)
                            if o_copy.get("status") == "running":
                                o_copy["status"] = "failed"
                                o_copy["error"] = o_copy.get("error") or "应用重启前生成中断"
                            item["studio_outputs"].append(o_copy)
                        loaded_nbs.append(item)
            except Exception:
                loaded_nbs = []

        if not loaded_nbs:
            loaded_nbs = [self._default_notebook()]
            active_id = "nb_default"

        valid_ids = {n["id"] for n in loaded_nbs}
        if active_id not in valid_ids:
            active_id = loaded_nbs[0]["id"]
        self._notebooks = loaded_nbs
        self._active_notebook_id = active_id
        self._save_locked()

    def _save_locked(self) -> None:
        p = self._store_path()
        payload = {
            "active_notebook_id": self._active_notebook_id,
            "notebooks": self._notebooks,
        }
        p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _find_nb_locked(self, nb_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        tid = nb_id or self._active_notebook_id
        for nb in self._notebooks:
            if nb["id"] == tid:
                return nb
        return self._notebooks[0] if self._notebooks else None

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            nbs: List[Dict[str, Any]] = []
            for nb in self._notebooks:
                outs: List[Dict[str, Any]] = []
                for o in nb.get("studio_outputs") or []:
                    oc = dict(o)
                    audio_p = str(oc.get("audio_path") or "").strip()
                    oc["audio_url"] = _research_file_url(audio_p) if audio_p and Path(audio_p).exists() else ""
                    outs.append(oc)
                srcs: List[Dict[str, Any]] = []
                for s in nb.get("sources") or []:
                    sc = dict(s)
                    # Keep source list payload light yet complete for preview/inspection
                    content_str = str(sc.get("content") or "")
                    sc["preview"] = content_str[:220]
                    srcs.append(sc)
                nbs.append(
                    {
                        "id": nb["id"],
                        "title": nb["title"],
                        "created_ts": nb["created_ts"],
                        "updated_ts": nb["updated_ts"],
                        "chat_busy": bool(nb.get("chat_busy", False)),
                        "sources": srcs,
                        "chat_messages": [dict(m) for m in (nb.get("chat_messages") or [])],
                        "studio_outputs": outs,
                    }
                )
            return {
                "active_notebook_id": self._active_notebook_id,
                "notebooks": nbs,
            }

    # ── Notebook CRUD ──────────────────────────────────────────────────────────
    def create_notebook(self, title: str = "") -> Tuple[bool, str, Dict[str, Any]]:
        clean = (title or "").strip() or f"新笔记本 {len(self._notebooks) + 1}"
        nb_id = f"nb_{int(time.time() * 1000)}"
        now = time.time()
        nb = {
            "id": nb_id,
            "title": clean[:60],
            "created_ts": now,
            "updated_ts": now,
            "chat_busy": False,
            "sources": [],
            "chat_messages": [],
            "studio_outputs": [],
        }
        with self._lock:
            self._notebooks.insert(0, nb)
            self._active_notebook_id = nb_id
            self._save_locked()
        self._emit()
        return True, f"已创建笔记本「{nb['title']}」", dict(nb)

    def select_notebook(self, nb_id: str) -> bool:
        with self._lock:
            if any(n["id"] == nb_id for n in self._notebooks):
                self._active_notebook_id = nb_id
                self._save_locked()
                self._emit()
                return True
        return False

    def rename_notebook(self, nb_id: str, new_title: str) -> Tuple[bool, str]:
        clean = (new_title or "").strip()
        if not clean:
            return False, "笔记本名称不能为空"
        with self._lock:
            nb = self._find_nb_locked(nb_id)
            if not nb:
                return False, "未找到笔记本"
            nb["title"] = clean[:60]
            nb["updated_ts"] = time.time()
            self._save_locked()
        self._emit()
        return True, f"已重命名为「{clean[:60]}」"

    def delete_notebook(self, nb_id: str) -> Tuple[bool, str]:
        with self._lock:
            self._notebooks = [n for n in self._notebooks if n["id"] != nb_id]
            if not self._notebooks:
                self._notebooks = [self._default_notebook()]
            if self._active_notebook_id == nb_id or not any(
                n["id"] == self._active_notebook_id for n in self._notebooks
            ):
                self._active_notebook_id = self._notebooks[0]["id"]
            self._save_locked()
        nb_dir = self._root_dir / "notebooks" / (re.sub(r"[^a-zA-Z0-9_-]+", "_", nb_id).strip("_") or "__none__")
        if nb_dir.exists() and nb_dir.is_dir():
            shutil.rmtree(nb_dir, ignore_errors=True)
        self._emit()
        return True, "已删除笔记本"

    # ── Sources ────────────────────────────────────────────────────────────────
    def add_source_text(
        self,
        nb_id: str,
        title: str,
        content: str,
        kind: str = "text",
        url: str = "",
        file_path: str = "",
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        clean_content = (content or "").strip()
        if not clean_content:
            return False, "来源正文不能为空", None
        clean_title = (title or "").strip() or clean_content.splitlines()[0].strip()[:40] or "未命名来源"
        src_id = f"src_{int(time.time() * 1000)}"
        now = time.time()
        src = {
            "id": src_id,
            "kind": kind if kind in {"file", "url", "text", "web_search", "note", "media"} else "text",
            "title": clean_title[:80],
            "content": clean_content[:120000],
            "url": url,
            "file_path": file_path,
            "selected": True,
            "status": "ready",
            "error": "",
            "created_ts": now,
        }
        with self._lock:
            nb = self._find_nb_locked(nb_id)
            if not nb:
                return False, "未找到笔记本", None
            nb["sources"].insert(0, src)
            nb["updated_ts"] = now
            self._save_locked()
        self._emit()
        return True, f"已添加来源「{src['title']}」", dict(src)

    def add_source_file(self, nb_id: str, file_path: Path, api_key: str = "") -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        p = Path(file_path)
        if not p.exists() or not p.is_file():
            return False, "文件不存在", None

        nb_dir = self._nb_dir(nb_id)
        dest = nb_dir / p.name
        if p.resolve() != dest.resolve():
            try:
                shutil.copy2(p, dest)
            except Exception:
                dest = p

        ext = dest.suffix.lower()
        if ext in {".md", ".txt", ".csv", ".json", ".srt", ".py", ".ts", ".tsx", ".js", ".html", ".log"}:
            txt = dest.read_text(encoding="utf-8", errors="ignore").strip()
            return self.add_source_text(
                nb_id=nb_id,
                title=dest.name,
                content=txt or f"（空文本文件：{dest.name}）",
                kind="file",
                file_path=str(dest),
            )

        # Binary documents/media (PDF, images, audio, video): parse in background with Gemini if key available
        src_id = f"src_{int(time.time() * 1000)}"
        now = time.time()
        src = {
            "id": src_id,
            "kind": "file",
            "title": dest.name,
            "content": "",
            "url": "",
            "file_path": str(dest),
            "selected": True,
            "status": "loading",
            "error": "",
            "created_ts": now,
        }
        with self._lock:
            nb = self._find_nb_locked(nb_id)
            if not nb:
                return False, "未找到笔记本", None
            nb["sources"].insert(0, src)
            nb["updated_ts"] = now
            self._save_locked()
        self._emit()

        def worker() -> None:
            try:
                if not (api_key or "").strip():
                    raise RuntimeError("解析 PDF/音视频文件需要填写 Google AI Studio API Key")
                extra = (
                    "请完整提取该文件中的核心内容、关键论点、数据表格或语音对白，输出结构化中文正文，用作研究来源。"
                )
                extracted = ai_studio_client.analyze_media_file(
                    api_key,
                    dest,
                    analysis_mode="storyboard_analysis" if ext in {".mp4", ".mov", ".webm", ".png", ".jpg", ".jpeg", ".webp"} else "storyboard_analysis",
                    extra_prompt=extra,
                )
                self._update_source(nb_id, src_id, status="ready", content=extracted, error="")
            except Exception as exc:
                self._update_source(nb_id, src_id, status="failed", error=str(exc))

        threading.Thread(target=worker, daemon=True).start()
        return True, f"正在解析文件「{dest.name}」", dict(src)

    def add_source_url(self, nb_id: str, url: str, api_key: str = "") -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        clean_url = (url or "").strip()
        if not clean_url.startswith(("http://", "https://")):
            return False, "请输入有效的 http:// 或 https:// 网址", None

        src_id = f"src_{int(time.time() * 1000)}"
        now = time.time()
        src = {
            "id": src_id,
            "kind": "url",
            "title": clean_url,
            "content": "",
            "url": clean_url,
            "file_path": "",
            "selected": True,
            "status": "loading",
            "error": "",
            "created_ts": now,
        }
        with self._lock:
            nb = self._find_nb_locked(nb_id)
            if not nb:
                return False, "未找到笔记本", None
            nb["sources"].insert(0, src)
            nb["updated_ts"] = now
            self._save_locked()
        self._emit()

        def worker() -> None:
            try:
                title, text = ai_studio_client.fetch_url_source_text(clean_url, api_key=api_key)
                self._update_source(nb_id, src_id, title=title[:80], content=text, status="ready", error="")
            except Exception as exc:
                self._update_source(nb_id, src_id, status="failed", error=str(exc))

        threading.Thread(target=worker, daemon=True).start()
        return True, "正在抓取网址内容...", dict(src)

    def add_source_web_search(
        self,
        nb_id: str,
        query: str,
        mode: str = "fast",
        api_key: str = "",
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        clean_q = (query or "").strip()
        if not clean_q:
            return False, "请输入搜索主题", None
        if not (api_key or "").strip():
            return False, "请先在「设置 → 密钥与外部工具」配置 Google AI Studio API Key", None

        src_id = f"src_{int(time.time() * 1000)}"
        now = time.time()
        src = {
            "id": src_id,
            "kind": "web_search",
            "title": clean_q[:70],
            "content": "",
            "url": "",
            "file_path": "",
            "selected": True,
            "status": "loading",
            "error": "",
            "created_ts": now,
        }
        with self._lock:
            nb = self._find_nb_locked(nb_id)
            if not nb:
                return False, "未找到笔记本", None
            nb["sources"].insert(0, src)
            nb["updated_ts"] = now
            self._save_locked()
        self._emit()

        def worker() -> None:
            try:
                if mode == "deep":
                    created = ai_studio_client.start_deep_research_interaction(api_key, clean_q)
                    inter_id = str(created.get("id") or "")
                    deadline = time.time() + 1200
                    text = ""
                    while time.time() < deadline:
                        st_data = ai_studio_client.get_interaction(api_key, inter_id)
                        st, _, out_txt = ai_studio_client.extract_interaction_result(st_data)
                        if st == "completed":
                            text = out_txt
                            break
                        if st in {"failed", "cancelled", "error"}:
                            raise RuntimeError("Deep Research 执行失败")
                        time.sleep(5)
                    if not text:
                        raise RuntimeError("Deep Research 等待超时")
                else:
                    text = ai_studio_client.run_gemini_search_research(api_key, clean_q)

                out_file = self._nb_dir(nb_id) / f"{src_id}.md"
                out_file.write_text(f"# {clean_q}\n\n{text}", encoding="utf-8")
                self._update_source(
                    nb_id,
                    src_id,
                    content=text,
                    file_path=str(out_file),
                    status="ready",
                    error="",
                )
            except Exception as exc:
                self._update_source(nb_id, src_id, status="failed", error=str(exc))

        threading.Thread(target=worker, daemon=True).start()
        return True, "正在网络检索新来源...", dict(src)

    def _update_source(self, nb_id: str, src_id: str, **updates: Any) -> None:
        with self._lock:
            nb = self._find_nb_locked(nb_id)
            if not nb:
                return
            for idx, s in enumerate(nb["sources"]):
                if s["id"] == src_id:
                    nb["sources"][idx] = {**s, **updates}
                    nb["updated_ts"] = time.time()
                    break
            self._save_locked()
        self._emit()

    def toggle_source(self, nb_id: str, src_id: str, selected: Optional[bool] = None) -> None:
        with self._lock:
            nb = self._find_nb_locked(nb_id)
            if not nb:
                return
            for s in nb["sources"]:
                if s["id"] == src_id:
                    s["selected"] = (not bool(s.get("selected", True))) if selected is None else bool(selected)
                    break
            self._save_locked()
        self._emit()

    def toggle_all_sources(self, nb_id: str, selected: bool) -> None:
        with self._lock:
            nb = self._find_nb_locked(nb_id)
            if not nb:
                return
            for s in nb["sources"]:
                s["selected"] = bool(selected)
            self._save_locked()
        self._emit()

    def delete_source(self, nb_id: str, src_id: str) -> None:
        with self._lock:
            nb = self._find_nb_locked(nb_id)
            if not nb:
                return
            nb["sources"] = [s for s in nb["sources"] if s["id"] != src_id]
            nb["updated_ts"] = time.time()
            self._save_locked()
        self._emit()

    # ── Grounded Chat ──────────────────────────────────────────────────────────
    def send_chat(self, nb_id: str, question: str, api_key: str) -> Tuple[bool, str]:
        clean_q = (question or "").strip()
        if not clean_q:
            return False, "请输入提问内容"
        if not (api_key or "").strip():
            return False, "请先前往「设置 → 密钥与外部工具」配置 Google AI Studio API Key"

        now = time.time()
        user_msg = {
            "id": f"msg_{int(now * 1000)}",
            "role": "user",
            "content": clean_q,
            "citations": [],
            "created_ts": now,
        }
        with self._lock:
            nb = self._find_nb_locked(nb_id)
            if not nb:
                return False, "未找到笔记本"
            if nb.get("chat_busy"):
                return False, "上一轮对话仍在生成中"
            checked_sources = [
                {"title": s["title"], "content": s.get("content") or ""}
                for s in nb["sources"]
                if s.get("selected", True) and s.get("status") == "ready"
            ]
            history = list(nb["chat_messages"])
            nb["chat_messages"].append(user_msg)
            nb["chat_busy"] = True
            nb["updated_ts"] = now
            self._save_locked()
        self._emit()

        def worker() -> None:
            try:
                answer, cited = ai_studio_client.notebook_chat_turn(
                    api_key=api_key,
                    sources=checked_sources,
                    history=history,
                    question=clean_q,
                )
                reply = {
                    "id": f"msg_{int(time.time() * 1000)}",
                    "role": "assistant",
                    "content": answer,
                    "citations": cited,
                    "created_ts": time.time(),
                }
            except Exception as exc:
                reply = {
                    "id": f"msg_{int(time.time() * 1000)}",
                    "role": "assistant",
                    "content": f"生成回复失败：{exc}",
                    "citations": [],
                    "created_ts": time.time(),
                    "is_error": True,
                }
            with self._lock:
                nb2 = self._find_nb_locked(nb_id)
                if nb2:
                    nb2["chat_messages"].append(reply)
                    nb2["chat_busy"] = False
                    nb2["updated_ts"] = time.time()
                    self._save_locked()
            self._emit()

        threading.Thread(target=worker, daemon=True).start()
        return True, ""

    def clear_chat(self, nb_id: str) -> None:
        with self._lock:
            nb = self._find_nb_locked(nb_id)
            if not nb:
                return
            nb["chat_messages"] = []
            nb["chat_busy"] = False
            nb["updated_ts"] = time.time()
            self._save_locked()
        self._emit()

    # ── Studio 8-Output Generation ─────────────────────────────────────────────
    def generate_studio(
        self,
        nb_id: str,
        studio_type: str,
        api_key: str,
        custom_note: str = "",
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        if studio_type not in STUDIO_TYPES:
            return False, "不支持的 Studio 输出类型", None
        if not (api_key or "").strip():
            return False, "请先前往「设置 → 密钥与外部工具」配置 Google AI Studio API Key", None

        with self._lock:
            nb = self._find_nb_locked(nb_id)
            if not nb:
                return False, "未找到笔记本", None
            checked_sources = [
                {"title": s["title"], "content": s.get("content") or ""}
                for s in nb["sources"]
                if s.get("selected", True) and s.get("status") == "ready" and str(s.get("content") or "").strip()
            ]
            if not checked_sources:
                return False, "请先在左侧添加并勾选至少一个有正文的来源", None

            nb_title = nb["title"]
            out_id = f"stu_{int(time.time() * 1000)}"
            label = ai_studio_client.STUDIO_TYPE_TITLES.get(studio_type, studio_type)
            now = time.time()
            item: Dict[str, Any] = {
                "id": out_id,
                "type": studio_type,
                "title": f"{label}",
                "status": "running",
                "step_text": f"正在生成{label}...",
                "markdown": "",
                "structured": None,
                "output_path": "",
                "audio_path": "",
                "audio_note": "",
                "drive_synced": False,
                "drive_web_link": "",
                "drive_error": "",
                "error": "",
                "created_ts": now,
            }
            nb["studio_outputs"].insert(0, item)
            nb["updated_ts"] = now
            self._save_locked()
        self._emit()

        def worker() -> None:
            try:
                art = ai_studio_client.generate_studio_artifact(
                    api_key=api_key,
                    studio_type=studio_type,
                    sources=checked_sources,
                    notebook_title=nb_title,
                    custom_note=custom_note,
                )
                nb_dir = self._nb_dir(nb_id)
                md_file = nb_dir / f"{out_id}_{studio_type}.md"
                md_file.write_text(str(art.get("markdown") or ""), encoding="utf-8")

                audio_path_str = ""
                audio_note = ""
                if studio_type == "audio_overview" and art.get("dialogue_script"):
                    self._update_studio_output(nb_id, out_id, step_text="正在合成音频概览...")
                    wav_path = nb_dir / f"{out_id}_audio.wav"
                    ok_tts, tts_res = ai_studio_client.synthesize_audio_overview_wav(
                        api_key=api_key,
                        dialogue_script=str(art["dialogue_script"]),
                        output_wav_path=wav_path,
                    )
                    if ok_tts:
                        audio_path_str = tts_res
                    else:
                        audio_note = f"仅保留播客对话文稿（语音合成未完成：{tts_res}）"

                self._update_studio_output(
                    nb_id,
                    out_id,
                    title=str(art.get("title") or label),
                    status="completed",
                    step_text="已完成",
                    markdown=str(art.get("markdown") or ""),
                    structured=art.get("structured"),
                    output_path=str(md_file),
                    audio_path=audio_path_str,
                    audio_note=audio_note,
                    error="",
                )
                self._log(f"[Notebook Studio] 已生成 {label}：{md_file.name}")
            except Exception as exc:
                self._update_studio_output(
                    nb_id,
                    out_id,
                    status="failed",
                    step_text="生成失败",
                    error=str(exc),
                )
                self._log(f"[Notebook Studio] 生成 {label} 失败：{exc}")

        threading.Thread(target=worker, daemon=True).start()
        return True, f"已开始生成{label}", dict(item)

    def _update_studio_output(self, nb_id: str, out_id: str, **updates: Any) -> None:
        with self._lock:
            nb = self._find_nb_locked(nb_id)
            if not nb:
                return
            for idx, o in enumerate(nb["studio_outputs"]):
                if o["id"] == out_id:
                    nb["studio_outputs"][idx] = {**o, **updates}
                    nb["updated_ts"] = time.time()
                    break
            self._save_locked()
        self._emit()

    def delete_studio_output(self, nb_id: str, out_id: str) -> None:
        with self._lock:
            nb = self._find_nb_locked(nb_id)
            if not nb:
                return
            nb["studio_outputs"] = [o for o in nb["studio_outputs"] if o["id"] != out_id]
            nb["updated_ts"] = time.time()
            self._save_locked()
        self._emit()

    def get_studio_output(self, nb_id: str, out_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            nb = self._find_nb_locked(nb_id)
            if not nb:
                return None
            for o in nb["studio_outputs"]:
                if o["id"] == out_id:
                    return dict(o)
        return None
