"""Google AI Studio (Gemini API / Interactions Deep Research) & Drive Research Sync client."""

from __future__ import annotations

import base64
import configparser
import hashlib
import html
import io
import json
import mimetypes
import os
import re
import time
import urllib.request
import wave
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

GEMINI_API_BASE = "https://generativelanguage.googleapis.com"
DRIVE_API_BASE = "https://www.googleapis.com/drive/v3"
DRIVE_UPLOAD_BASE = "https://www.googleapis.com/upload/drive/v3"
OAUTH_TOKEN_URI = "https://oauth2.googleapis.com/token"
DRIVE_RCLONE_CONF_PATH = str(Path.home() / ".config" / "omnihub" / "drive_rclone.conf")
TOKEN_CONFIG_PATH = str(Path.home() / ".config" / "colab-cli" / "token.json")
ADC_PUBLIC_CLIENT_PREFIX = "764086051850-"

DEEP_RESEARCH_AGENTS = (
    "deep-research-pro-preview-12-2025",
    "deep-research-preview-04-2026",
)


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


def _gemini_headers(api_key: str, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    headers = {
        "x-goog-api-key": api_key.strip(),
        "Content-Type": "application/json",
    }
    if extra:
        headers.update(extra)
    return headers


def _extract_error_message(resp: requests.Response) -> str:
    try:
        data = resp.json()
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict) and err.get("message"):
                return f"HTTP {resp.status_code}: {err['message']}"
            if isinstance(err, str) and err:
                return f"HTTP {resp.status_code}: {err}"
    except Exception:
        pass
    text = (resp.text or "").strip()
    return f"HTTP {resp.status_code}: {text[:240] or resp.reason}"


def test_api_key(api_key: str, timeout: int = 15) -> Tuple[bool, str]:
    """Validate a Google AI Studio API key against v1beta/models."""
    key = (api_key or "").strip()
    if not key:
        return False, "请先填写 Google AI Studio API Key。"
    t0 = time.time()
    try:
        resp = requests.get(
            f"{GEMINI_API_BASE}/v1beta/models",
            headers={"x-goog-api-key": key},
            params={"pageSize": 50},
            proxies=_get_proxies(),
            timeout=timeout,
        )
        ms = int((time.time() - t0) * 1000)
        if resp.status_code != 200:
            return False, _extract_error_message(resp)
        data = resp.json() if resp.content else {}
        models = data.get("models") or []
        names = [str(m.get("name") or "").replace("models/", "") for m in models if isinstance(m, dict)]
        has_25 = any("gemini-2.5" in n for n in names)
        preview = ", ".join(n for n in names if "gemini" in n)[:90]
        note = "支持 Gemini 2.5" if has_25 else f"共 {len(names)} 个可用模型"
        return True, f"连通成功 ({ms}ms) · {note}" + (f" [{preview}...]" if preview else "")
    except requests.RequestException as exc:
        return False, f"请求失败（请检查网络或本机代理）：{exc}"


def extract_generate_content_text(data: Dict[str, Any]) -> Tuple[str, List[Dict[str, str]]]:
    """Extract markdown text and grounding citations from a generateContent response."""
    candidates = data.get("candidates") or []
    parts_text: List[str] = []
    sources: List[Dict[str, str]] = []
    if candidates and isinstance(candidates[0], dict):
        cand = candidates[0]
        content = cand.get("content") or {}
        for part in content.get("parts") or []:
            if isinstance(part, dict) and part.get("text"):
                parts_text.append(str(part["text"]))
        gm = cand.get("groundingMetadata") or {}
        for chunk in gm.get("groundingChunks") or []:
            if isinstance(chunk, dict) and isinstance(chunk.get("web"), dict):
                web = chunk["web"]
                uri = str(web.get("uri") or "").strip()
                title = str(web.get("title") or uri).strip()
                if uri:
                    sources.append({"title": title, "uri": uri})
    text = "\n".join(parts_text).strip()
    if sources:
        seen = set()
        unique_lines: List[str] = []
        for idx, s in enumerate(sources, 1):
            if s["uri"] in seen:
                continue
            seen.add(s["uri"])
            unique_lines.append(f"{len(unique_lines) + 1}. [{s['title']}]({s['uri']})")
        if unique_lines and "## 参考来源" not in text and "## Sources" not in text:
            text = f"{text}\n\n---\n\n## 参考来源\n" + "\n".join(unique_lines)
    return text, sources


def extract_interaction_result(data: Dict[str, Any]) -> Tuple[str, str, str]:
    """Return (status, step_summary, output_text) from a v1beta/interactions response."""
    status = str(data.get("status") or "in_progress").lower()

    step_summary = ""
    steps = data.get("steps") or []
    if isinstance(steps, list) and steps:
        last_step = steps[-1]
        if isinstance(last_step, dict):
            step_type = str(last_step.get("type") or last_step.get("status") or "").strip()
            step_summary = f"已完成 {len(steps)} 个研究阶段" + (f" ({step_type})" if step_type else "")

    output_text = ""
    if data.get("output_text"):
        output_text = str(data["output_text"]).strip()
    elif isinstance(data.get("outputs"), list) and data["outputs"]:
        texts: List[str] = []
        for out in data["outputs"]:
            if isinstance(out, dict):
                if out.get("text"):
                    texts.append(str(out["text"]))
                elif isinstance(out.get("content"), list):
                    for c in out["content"]:
                        if isinstance(c, dict) and c.get("text"):
                            texts.append(str(c["text"]))
        output_text = "\n".join(texts).strip()
    elif isinstance(steps, list) and steps:
        for step in reversed(steps):
            if isinstance(step, dict) and isinstance(step.get("content"), list):
                texts = [str(c["text"]) for c in step["content"] if isinstance(c, dict) and c.get("text")]
                if texts:
                    output_text = "\n".join(texts).strip()
                    break

    return status, step_summary, output_text


def start_deep_research_interaction(
    api_key: str,
    prompt: str,
    attachment_context: str = "",
    timeout: int = 30,
) -> Dict[str, Any]:
    """Start an asynchronous Deep Research task via v1beta/interactions."""
    full_input = prompt.strip()
    if attachment_context.strip():
        full_input = f"{full_input}\n\n以下是用户提供的参考底稿资料：\n\n{attachment_context.strip()}"

    last_err = ""
    for agent_name in DEEP_RESEARCH_AGENTS:
        resp = requests.post(
            f"{GEMINI_API_BASE}/v1beta/interactions",
            headers=_gemini_headers(api_key),
            json={
                "agent": agent_name,
                "input": full_input,
                "background": True,
            },
            proxies=_get_proxies(),
            timeout=timeout,
        )
        if resp.status_code in (200, 201):
            data = resp.json()
            if isinstance(data, dict) and (data.get("id") or data.get("name")):
                if not data.get("id") and data.get("name"):
                    data["id"] = str(data["name"]).split("/")[-1]
                data["agent_used"] = agent_name
                return data
        last_err = _extract_error_message(resp)
        if resp.status_code not in (400, 404):
            break

    raise RuntimeError(last_err or "无法启动 Deep Research Interactions 任务")


def get_interaction(api_key: str, interaction_id: str, timeout: int = 20) -> Dict[str, Any]:
    """Poll a running v1beta/interactions/{id} task."""
    clean_id = interaction_id.strip().split("/")[-1]
    resp = requests.get(
        f"{GEMINI_API_BASE}/v1beta/interactions/{clean_id}",
        headers={"x-goog-api-key": api_key.strip()},
        proxies=_get_proxies(),
        timeout=timeout,
    )
    if resp.status_code != 200:
        raise RuntimeError(_extract_error_message(resp))
    data = resp.json()
    return data if isinstance(data, dict) else {}


def run_gemini_search_research(
    api_key: str,
    prompt: str,
    attachment_context: str = "",
    model: str = "gemini-2.5-pro",
    timeout: int = 120,
) -> str:
    """Run grounded research via Gemini generateContent + google_search tool."""
    system_inst = (
        "你是一位严谨的研究分析专家。请使用结构化 Markdown 输出研究报告："
        "先给出核心结论摘要，再展开关键论据、对比分析与可执行建议，尽量标注出处。"
    )
    user_text = prompt.strip()
    if attachment_context.strip():
        user_text = f"{user_text}\n\n附带参考资料：\n\n{attachment_context.strip()}"

    resp = requests.post(
        f"{GEMINI_API_BASE}/v1beta/models/{model}:generateContent",
        headers=_gemini_headers(api_key),
        json={
            "systemInstruction": {"parts": [{"text": system_inst}]},
            "contents": [{"role": "user", "parts": [{"text": user_text}]}],
            "tools": [{"google_search": {}}],
        },
        proxies=_get_proxies(),
        timeout=timeout,
    )
    if resp.status_code != 200:
        raise RuntimeError(_extract_error_message(resp))
    text, _ = extract_generate_content_text(resp.json())
    if not text:
        raise RuntimeError("Gemini 未返回研究文本内容")
    return text


def upload_file_resumable(
    api_key: str,
    file_path: Path,
    mime_type: Optional[str] = None,
    timeout: int = 180,
) -> Dict[str, Any]:
    """Upload a local media/document file via Gemini v1beta resumable upload and wait until ACTIVE."""
    if not file_path.exists() or not file_path.is_file():
        raise FileNotFoundError(f"文件不存在：{file_path}")
    num_bytes = file_path.stat().st_size
    guessed_mime, _ = mimetypes.guess_type(str(file_path))
    mime = mime_type or guessed_mime or "application/octet-stream"
    proxies = _get_proxies()

    init_resp = requests.post(
        f"{GEMINI_API_BASE}/upload/v1beta/files",
        headers={
            "x-goog-api-key": api_key.strip(),
            "X-Goog-Upload-Protocol": "resumable",
            "X-Goog-Upload-Command": "start",
            "X-Goog-Upload-Header-Content-Length": str(num_bytes),
            "X-Goog-Upload-Header-Content-Type": mime,
            "Content-Type": "application/json",
        },
        json={"file": {"display_name": file_path.name}},
        proxies=proxies,
        timeout=30,
    )
    if init_resp.status_code not in (200, 201):
        raise RuntimeError(_extract_error_message(init_resp))

    upload_url = init_resp.headers.get("X-Goog-Upload-URL") or init_resp.headers.get("x-goog-upload-url")
    if not upload_url:
        raise RuntimeError("Gemini Files API 未返回上传 URL")

    with file_path.open("rb") as f:
        up_resp = requests.post(
            upload_url,
            headers={
                "Content-Length": str(num_bytes),
                "X-Goog-Upload-Offset": "0",
                "X-Goog-Upload-Command": "upload, finalize",
            },
            data=f,
            proxies=proxies,
            timeout=timeout,
        )
    if up_resp.status_code not in (200, 201):
        raise RuntimeError(_extract_error_message(up_resp))

    file_obj = (up_resp.json() or {}).get("file") or {}
    file_name = str(file_obj.get("name") or "").strip()
    state = str(file_obj.get("state") or "ACTIVE").upper()

    deadline = time.time() + 180
    while state == "PROCESSING" and file_name and time.time() < deadline:
        time.sleep(2.5)
        st_resp = requests.get(
            f"{GEMINI_API_BASE}/v1beta/{file_name}",
            headers={"x-goog-api-key": api_key.strip()},
            proxies=proxies,
            timeout=20,
        )
        if st_resp.status_code == 200:
            file_obj = st_resp.json() or file_obj
            state = str(file_obj.get("state") or "").upper()
            if state == "FAILED":
                raise RuntimeError("Gemini 云端处理媒体文件失败")

    if state == "PROCESSING":
        raise RuntimeError("等待 Gemini 处理媒体文件超时")
    return file_obj


def analyze_media_file(
    api_key: str,
    file_path: Path,
    analysis_mode: str = "srt_bilingual",
    extra_prompt: str = "",
    model: str = "gemini-2.5-flash",
    on_step: Optional[Callable[[str], None]] = None,
) -> str:
    """Analyze a video/audio/image asset via Gemini 2.5 Flash for bilingual SRT or storyboard analysis."""
    if not file_path.exists():
        raise FileNotFoundError(f"媒体文件不存在：{file_path}")
    ext = file_path.suffix.lower()
    guessed_mime, _ = mimetypes.guess_type(str(file_path))
    mime = guessed_mime or ("video/mp4" if ext in {".mp4", ".mov", ".webm"} else "image/png")

    if analysis_mode == "srt_bilingual":
        instruction = (
            "请仔细听辨和识别该媒体中的语音、对白与画面关键信息，输出标准 `.srt` 格式的中英双语时间轴字幕。\n"
            "要求：\n"
            "1. 严格按 SRT 序号、时间戳 (`HH:MM:SS,mmm --> HH:MM:SS,mmm`)、中文一行、英文一行的格式输出；\n"
            "2. 只输出纯粹有效的 SRT 字幕正文，不要额外输出解释性文字或 Markdown 代码块围栏。"
        )
    else:
        instruction = (
            "请深度解析该媒体作品，输出结构化 Markdown：\n"
            "1. **画面内容与构图**：主体、场景环境、色调与光影；\n"
            "2. **镜头与运镜节奏**：景别、视角变化、动作节奏；\n"
            "3. **可复用的视频/生图提示词（Prompt）**：提供一段高质量中英双语提示词，可直接用于 Wan2.2 / MiniMax-H3 复刻或续写。"
        )
    if extra_prompt.strip():
        instruction = f"{instruction}\n\n补充要求：{extra_prompt.strip()}"

    size_bytes = file_path.stat().st_size
    is_small_image = ext in {".png", ".jpg", ".jpeg", ".webp"} and size_bytes <= 15 * 1024 * 1024
    if is_small_image:
        if on_step:
            on_step("正在编码图片并提交 Gemini 分析...")
        b64 = base64.b64encode(file_path.read_bytes()).decode("ascii")
        media_part: Dict[str, Any] = {"inlineData": {"mimeType": mime, "data": b64}}
    else:
        if on_step:
            on_step(f"正在上传 {file_path.name} 至 Gemini Files API...")
        uploaded = upload_file_resumable(api_key, file_path, mime_type=mime)
        file_uri = str(uploaded.get("uri") or "").strip()
        if not file_uri:
            raise RuntimeError("上传成功但未获取到 file uri")
        media_part = {"fileData": {"mimeType": str(uploaded.get("mimeType") or mime), "fileUri": file_uri}}

    if on_step:
        on_step("Gemini 正在执行多模态解析...")
    resp = requests.post(
        f"{GEMINI_API_BASE}/v1beta/models/{model}:generateContent",
        headers=_gemini_headers(api_key),
        json={
            "contents": [
                {
                    "role": "user",
                    "parts": [media_part, {"text": instruction}],
                }
            ]
        },
        proxies=_get_proxies(),
        timeout=180,
    )
    if resp.status_code != 200:
        raise RuntimeError(_extract_error_message(resp))
    text, _ = extract_generate_content_text(resp.json())
    if not text:
        raise RuntimeError("Gemini 未返回分析结果")

    if analysis_mode == "srt_bilingual":
        # Strip accidental markdown code fences if the model wrapped the SRT
        cleaned = text.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if len(lines) >= 2 and lines[-1].strip().startswith("```"):
                cleaned = "\n".join(lines[1:-1]).strip()
            elif len(lines) >= 2:
                cleaned = "\n".join(lines[1:]).strip()
        return cleaned
    return text


def extract_storyboard_prompts(api_key: str, source_markdown: str, title: str = "") -> Dict[str, str]:
    """Distill research markdown or media analysis into visual/soundscape/music prompts for Media Studio."""
    snippet = source_markdown.strip()[:8000]
    fallback_visual = f"{title}：{snippet[:360].replace(chr(10), ' ')}".strip("： ")
    if not (api_key or "").strip():
        return {"visual": fallback_visual, "soundscape": "", "music": ""}

    prompt = (
        "请把下面这段研究内容/解析报告提炼为一段可直接用于 AI 视频生成（Wan2.2 / MiniMax-H3）的分镜提示词。\n"
        "严格返回 JSON 对象（不要额外文字），包含三个字符串字段：\n"
        '- "visual": 画面主体、场景细节、光影色调与镜头运动描述（120~240字）\n'
        '- "soundscape": 简短环境音效描述（20字以内，无需要可空字符串）\n'
        '- "music": 简短背景配乐风格描述（20字以内，无需要可空字符串）\n\n'
        f"标题：{title}\n内容：\n{snippet}"
    )
    try:
        resp = requests.post(
            f"{GEMINI_API_BASE}/v1beta/models/gemini-2.5-flash:generateContent",
            headers=_gemini_headers(api_key),
            json={
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            },
            proxies=_get_proxies(),
            timeout=45,
        )
        if resp.status_code == 200:
            raw_text, _ = extract_generate_content_text(resp.json())
            parsed = json.loads(raw_text)
            if isinstance(parsed, dict) and parsed.get("visual"):
                return {
                    "visual": str(parsed.get("visual") or fallback_visual).strip(),
                    "soundscape": str(parsed.get("soundscape") or "").strip(),
                    "music": str(parsed.get("music") or "").strip(),
                }
    except Exception:
        pass
    return {"visual": fallback_visual, "soundscape": "", "music": ""}


def _load_drive_oauth_credentials() -> Tuple[Optional[Dict[str, Any]], str]:
    """Read Google Drive OAuth credentials from ~/.config/omnihub/drive_rclone.conf or token.json fallback."""
    conf_path = Path(DRIVE_RCLONE_CONF_PATH)
    if conf_path.exists():
        cp = configparser.ConfigParser()
        try:
            cp.read(str(conf_path), encoding="utf-8")
            if cp.has_section("omnihub_gdrive"):
                cid = cp.get("omnihub_gdrive", "client_id", fallback="").strip()
                csec = cp.get("omnihub_gdrive", "client_secret", fallback="").strip()
                tok_raw = cp.get("omnihub_gdrive", "token", fallback="").strip()
                if tok_raw and not cid.startswith(ADC_PUBLIC_CLIENT_PREFIX):
                    tok = json.loads(tok_raw)
                    return {
                        "client_id": cid,
                        "client_secret": csec,
                        "access_token": str(tok.get("access_token") or ""),
                        "refresh_token": str(tok.get("refresh_token") or ""),
                    }, ""
        except Exception as exc:
            return None, f"读取 Google Drive 配置失败：{exc}"

    tok_path = Path(TOKEN_CONFIG_PATH)
    if tok_path.exists():
        try:
            raw = json.loads(tok_path.read_text(encoding="utf-8"))
            cid = str(raw.get("client_id") or "").strip()
            qp = str(raw.get("quota_project_id") or "").strip()
            scopes = raw.get("scopes") or []
            has_drive_scope = any("drive" in str(s) for s in scopes)
            if has_drive_scope and not (cid.startswith(ADC_PUBLIC_CLIENT_PREFIX) and not qp):
                return {
                    "client_id": cid,
                    "client_secret": str(raw.get("client_secret") or "").strip(),
                    "access_token": str(raw.get("token") or raw.get("access_token") or "").strip(),
                    "refresh_token": str(raw.get("refresh_token") or "").strip(),
                }, ""
        except Exception:
            pass

    return None, "尚未绑定独立的 Google Drive 授权，请先前往「设置 → 存储与下载源」完成 Google Drive 授权。"


def _obtain_drive_access_token(creds: Dict[str, Any]) -> str:
    proxies = _get_proxies()
    refresh_token = str(creds.get("refresh_token") or "").strip()
    client_id = str(creds.get("client_id") or "").strip()
    client_secret = str(creds.get("client_secret") or "").strip()
    access_token = str(creds.get("access_token") or "").strip()

    if refresh_token and client_id:
        resp = requests.post(
            OAUTH_TOKEN_URI,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
            proxies=proxies,
            timeout=20,
        )
        if resp.status_code == 200:
            data = resp.json()
            if data.get("access_token"):
                return str(data["access_token"])
    if access_token:
        return access_token
    raise RuntimeError("Google Drive 令牌无效或缺少 refresh_token，请在设置中重新授权 Google Drive。")


def _ensure_drive_folder(access_token: str, folder_name: str, parent_id: str = "root") -> str:
    proxies = _get_proxies()
    headers = {"Authorization": f"Bearer {access_token}"}
    safe_name = folder_name.replace("'", "\\'")
    q = (
        f"name = '{safe_name}' and mimeType = 'application/vnd.google-apps.folder' "
        f"and '{parent_id}' in parents and trashed = false"
    )
    resp = requests.get(
        f"{DRIVE_API_BASE}/files",
        headers=headers,
        params={"q": q, "fields": "files(id,name)", "pageSize": 5},
        proxies=proxies,
        timeout=20,
    )
    if resp.status_code != 200:
        raise RuntimeError(_extract_error_message(resp))
    files = (resp.json() or {}).get("files") or []
    if files:
        return str(files[0]["id"])

    create_resp = requests.post(
        f"{DRIVE_API_BASE}/files",
        headers={**headers, "Content-Type": "application/json"},
        json={
            "name": folder_name,
            "mimeType": "application/vnd.google-apps.folder",
            "parents": [parent_id],
        },
        params={"fields": "id,name"},
        proxies=proxies,
        timeout=20,
    )
    if create_resp.status_code not in (200, 201):
        raise RuntimeError(_extract_error_message(create_resp))
    return str(create_resp.json()["id"])


def upload_research_to_drive(file_path: Path, folder_segments: Tuple[str, ...] = ("OmniHub", "Research")) -> Dict[str, Any]:
    """Upload a research Markdown/SRT file to MyDrive/OmniHub/Research using bound Google Drive OAuth."""
    if not file_path.exists() or not file_path.is_file():
        return {"ok": False, "error": f"本地报告文件不存在：{file_path}"}

    creds, err = _load_drive_oauth_credentials()
    if not creds:
        return {"ok": False, "error": err}

    try:
        access_token = _obtain_drive_access_token(creds)
        parent_id = "root"
        for seg in folder_segments:
            parent_id = _ensure_drive_folder(access_token, seg, parent_id=parent_id)

        proxies = _get_proxies()
        headers = {"Authorization": f"Bearer {access_token}"}
        safe_name = file_path.name.replace("'", "\\'")
        exist_q = f"name = '{safe_name}' and '{parent_id}' in parents and trashed = false"
        exist_resp = requests.get(
            f"{DRIVE_API_BASE}/files",
            headers=headers,
            params={"q": exist_q, "fields": "files(id,webViewLink)", "pageSize": 2},
            proxies=proxies,
            timeout=20,
        )
        existing_id = ""
        if exist_resp.status_code == 200:
            existing_files = (exist_resp.json() or {}).get("files") or []
            if existing_files:
                existing_id = str(existing_files[0]["id"])

        content_bytes = file_path.read_bytes()
        mime = "text/markdown" if file_path.suffix.lower() == ".md" else "text/plain"
        boundary = f"omnihub_boundary_{int(time.time() * 1000)}"
        meta = {"name": file_path.name} if existing_id else {"name": file_path.name, "parents": [parent_id]}

        body = (
            f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
            f"{json.dumps(meta, ensure_ascii=False)}\r\n"
            f"--{boundary}\r\nContent-Type: {mime}; charset=UTF-8\r\n\r\n"
        ).encode("utf-8") + content_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

        up_headers = {
            **headers,
            "Content-Type": f"multipart/related; boundary={boundary}",
        }
        if existing_id:
            up_resp = requests.patch(
                f"{DRIVE_UPLOAD_BASE}/files/{existing_id}",
                headers=up_headers,
                params={"uploadType": "multipart", "fields": "id,name,webViewLink"},
                data=body,
                proxies=proxies,
                timeout=60,
            )
        else:
            up_resp = requests.post(
                f"{DRIVE_UPLOAD_BASE}/files",
                headers=up_headers,
                params={"uploadType": "multipart", "fields": "id,name,webViewLink"},
                data=body,
                proxies=proxies,
                timeout=60,
            )

        if up_resp.status_code not in (200, 201):
            return {"ok": False, "error": _extract_error_message(up_resp)}
        data = up_resp.json() or {}
        fid = str(data.get("id") or existing_id)
        web_link = str(data.get("webViewLink") or f"https://drive.google.com/file/d/{fid}/view")
        drive_path = "MyDrive/" + "/".join(folder_segments) + "/" + file_path.name
        return {
            "ok": True,
            "file_id": fid,
            "web_view_link": web_link,
            "drive_path": drive_path,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _strip_json_fences(raw: str) -> str:
    txt = (raw or "").strip()
    if txt.startswith("```"):
        lines = txt.splitlines()
        if len(lines) >= 2 and lines[-1].strip().startswith("```"):
            txt = "\n".join(lines[1:-1]).strip()
        elif len(lines) >= 2:
            txt = "\n".join(lines[1:]).strip()
    return txt


def _safe_parse_json(raw: str) -> Any:
    cleaned = _strip_json_fences(raw)
    try:
        return json.loads(cleaned)
    except Exception:
        # Try extracting first JSON object or array substring
        for open_c, close_c in (("{", "}"), ("[", "]")):
            i0 = cleaned.find(open_c)
            i1 = cleaned.rfind(close_c)
            if i0 != -1 and i1 > i0:
                try:
                    return json.loads(cleaned[i0 : i1 + 1])
                except Exception:
                    pass
    return None


def fetch_url_source_text(url: str, api_key: str = "", timeout: int = 25) -> Tuple[str, str]:
    """Fetch readable title and plain text from a webpage or YouTube URL."""
    clean_url = (url or "").strip()
    if not clean_url.startswith(("http://", "https://")):
        raise ValueError("请输入以 http:// 或 https:// 开头的有效网址。")

    is_youtube = bool(re.search(r"(youtube\.com|youtu\.be)", clean_url, re.I))
    proxies = _get_proxies()
    title = clean_url
    extracted = ""

    if not is_youtube:
        try:
            resp = requests.get(
                clean_url,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
                    )
                },
                proxies=proxies,
                timeout=timeout,
            )
            if resp.status_code == 200 and resp.text:
                raw_html = resp.text
                m_title = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.I | re.S)
                if m_title:
                    title = html.unescape(re.sub(r"\s+", " ", m_title.group(1))).strip()[:140] or clean_url
                cleaned = re.sub(r"<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", raw_html, flags=re.I | re.S)
                cleaned = re.sub(r"</(p|div|li|h[1-6]|tr|br)[^>]*>", "\n", cleaned, flags=re.I)
                cleaned = re.sub(r"<[^>]+>", " ", cleaned)
                cleaned = html.unescape(cleaned)
                lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in cleaned.splitlines()]
                extracted = "\n".join(ln for ln in lines if ln)[:24000]
        except Exception:
            extracted = ""

    if (not extracted or len(extracted) < 120 or is_youtube) and (api_key or "").strip():
        try:
            resp = requests.post(
                f"{GEMINI_API_BASE}/v1beta/models/gemini-2.5-flash:generateContent",
                headers=_gemini_headers(api_key),
                json={
                    "contents": [
                        {
                            "role": "user",
                            "parts": [
                                {
                                    "text": (
                                        f"请检索并整理这个链接的核心内容、要点与结论（用中文输出完整结构化文本）：\n{clean_url}"
                                    )
                                }
                            ],
                        }
                    ],
                    "tools": [{"google_search": {}}],
                },
                proxies=proxies,
                timeout=60,
            )
            if resp.status_code == 200:
                text, _ = extract_generate_content_text(resp.json())
                if text:
                    extracted = text[:24000]
                    if title == clean_url:
                        first_line = text.splitlines()[0].lstrip("# ").strip()
                        if first_line:
                            title = first_line[:120]
        except Exception:
            pass

    if not extracted:
        raise RuntimeError("无法读取该链接正文内容（可能需要登录或目标站点拦截），请尝试复制正文作为文字来源。")
    return title, extracted


def notebook_chat_turn(
    api_key: str,
    sources: List[Dict[str, str]],
    history: List[Dict[str, str]],
    question: str,
    model: str = "gemini-2.5-pro",
    timeout: int = 90,
) -> Tuple[str, List[str]]:
    """Run grounded multi-turn chat against checked notebook sources."""
    if not (api_key or "").strip():
        raise RuntimeError("请先前往「设置 → 密钥与外部工具」填写 Google AI Studio API Key。")

    src_blocks: List[str] = []
    source_titles: List[str] = []
    for idx, s in enumerate(sources or [], 1):
        stitle = str(s.get("title") or f"来源 {idx}").strip()
        scontent = str(s.get("content") or "").strip()[:12000]
        if scontent:
            source_titles.append(stitle)
            src_blocks.append(f"【来源 {idx}：{stitle}】\n{scontent}")

    context_str = "\n\n---\n\n".join(src_blocks) if src_blocks else "（当前未勾选来源，请直接给出通用解答并提示用户添加/勾选来源。）"
    system_inst = (
        "你是用户的个人研究笔记本助手。请严格基于提供的来源资料回答问题，"
        "并在观点后以 `[来源标题]` 标注依据；若来源未覆盖，请明确说明。\n\n"
        f"以下是当前已勾选的参考来源：\n\n{context_str}"
    )

    contents: List[Dict[str, Any]] = []
    for msg in (history or [])[-10:]:
        role = "model" if msg.get("role") == "assistant" else "user"
        txt = str(msg.get("content") or "").strip()
        if txt:
            contents.append({"role": role, "parts": [{"text": txt}]})
    contents.append({"role": "user", "parts": [{"text": question.strip()}]})

    resp = requests.post(
        f"{GEMINI_API_BASE}/v1beta/models/{model}:generateContent",
        headers=_gemini_headers(api_key),
        json={
            "systemInstruction": {"parts": [{"text": system_inst}]},
            "contents": contents,
        },
        proxies=_get_proxies(),
        timeout=timeout,
    )
    if resp.status_code != 200:
        raise RuntimeError(_extract_error_message(resp))
    text, _ = extract_generate_content_text(resp.json())
    if not text:
        raise RuntimeError("未获取到回复内容")
    cited = [t for t in source_titles if t and t in text]
    if not cited and source_titles:
        cited = source_titles[:3]
    return text, cited


STUDIO_TYPE_TITLES: Dict[str, str] = {
    "audio_overview": "音频概览",
    "video_overview": "视频概览",
    "slides": "演示文稿",
    "mind_map": "思维导图",
    "report": "研究报告",
    "flashcards": "记忆闪卡",
    "quiz": "知识测验",
    "infographic": "信息图",
}


def generate_studio_artifact(
    api_key: str,
    studio_type: str,
    sources: List[Dict[str, str]],
    notebook_title: str = "",
    custom_note: str = "",
    model: str = "gemini-2.5-pro",
    timeout: int = 120,
) -> Dict[str, Any]:
    """Generate one of the 8 Notebook Studio outputs from selected notebook sources."""
    if not (api_key or "").strip():
        raise RuntimeError("请先前往「设置 → 密钥与外部工具」填写 Google AI Studio API Key。")

    src_blocks: List[str] = []
    for idx, s in enumerate(sources or [], 1):
        stitle = str(s.get("title") or f"来源 {idx}").strip()
        scontent = str(s.get("content") or "").strip()[:14000]
        if scontent:
            src_blocks.append(f"【来源 {idx}：{stitle}】\n{scontent}")
    if not src_blocks:
        raise ValueError("请先添加并勾选至少一个有正文的来源。")

    joined_sources = "\n\n---\n\n".join(src_blocks)[:55000]
    note_line = f"\n用户补充要求：{custom_note.strip()}" if custom_note.strip() else ""
    label = STUDIO_TYPE_TITLES.get(studio_type, studio_type)

    if studio_type == "report":
        prompt = (
            f"请根据以下资料为笔记本《{notebook_title}》撰写一份深度结构化中文报告（Markdown）："
            "包含执行摘要、关键发现对比、数据与依据、以及可落地行动建议。"
            f"{note_line}\n\n资料：\n{joined_sources}"
        )
        json_mode = False
    elif studio_type == "audio_overview":
        prompt = (
            f"请把以下资料改写为一段生动自然、有洞察力的双人中文播客对话脚本（约 900-1400 字），"
            "严格返回 JSON 对象：{\"title\": \"播客标题\", \"turns\": [{\"speaker\": \"主播A\", \"text\": \"...\"}, {\"speaker\": \"主播B\", \"text\": \"...\"}]}。"
            "要求主播 A 负责提问与串场，主播 B 负责拆解核心观点与案例，语言口语化自然，适合直接朗读。"
            f"{note_line}\n\n资料：\n{joined_sources}"
        )
        json_mode = True
    elif studio_type == "video_overview":
        prompt = (
            f"请把以下资料策划为一个 3~6 个镜头的短片视频概览脚本与生成提示词，严格返回 JSON 对象：\n"
            "{\"title\": \"视频标题\", \"scenes\": [{\"index\": 1, \"duration\": \"5s\", \"visual_prompt\": \"画面主体与运镜提示词\", \"narration\": \"旁白台词\", \"sound\": \"环境音效\"}], "
            "\"merged_visual_prompt\": \"合并后的完整视频画面主提示词（120-240字，可直接用于 Wan2.2 / MiniMax-H3）\", "
            "\"merged_soundscape\": \"环境音效描述\", \"merged_music\": \"背景配乐风格\"}"
            f"{note_line}\n\n资料：\n{joined_sources}"
        )
        json_mode = True
    elif studio_type == "slides":
        prompt = (
            f"请根据以下资料生成一套 8~10 页的中文演示文稿大纲，严格返回 JSON 数组：\n"
            "[{\"title\": \"本页标题\", \"bullets\": [\"要点1\", \"要点2\", \"要点3\"], \"note\": \"演讲者逐字备注\"}]"
            f"{note_line}\n\n资料：\n{joined_sources}"
        )
        json_mode = True
    elif studio_type == "mind_map":
        prompt = (
            f"请将以下资料梳理为层级清晰的思维导图树，严格返回 JSON 对象（最多 4 层）：\n"
            "{\"label\": \"核心主题\", \"children\": [{\"label\": \"分支1\", \"children\": [{\"label\": \"要点1\"}]}]}"
            f"{note_line}\n\n资料：\n{joined_sources}"
        )
        json_mode = True
    elif studio_type == "flashcards":
        prompt = (
            f"请根据以下资料提炼 8~12 张高价值学习记忆闪卡，严格返回 JSON 数组：\n"
            "[{\"front\": \"核心概念或问题\", \"back\": \"清晰准确的解释与结论\", \"tag\": \"分类标签\"}]"
            f"{note_line}\n\n资料：\n{joined_sources}"
        )
        json_mode = True
    elif studio_type == "quiz":
        prompt = (
            f"请根据以下资料出 5~8 道高质量中文单选题测验，严格返回 JSON 数组：\n"
            "[{\"question\": \"题干\", \"options\": [\"选项A\", \"选项B\", \"选项C\", \"选项D\"], \"answer_index\": 0, \"explanation\": \"答案解析\"}]"
            f"{note_line}\n\n资料：\n{joined_sources}"
        )
        json_mode = True
    else:  # infographic
        prompt = (
            f"请将以下资料提炼为一页视觉信息图结构，严格返回 JSON 对象：\n"
            "{\"headline\": \"主标题\", \"subtitle\": \"副标题\", "
            "\"metrics\": [{\"label\": \"核心指标或数字标签\", \"value\": \"数值或结论\"}], "
            "\"sections\": [{\"title\": \"模块标题\", \"points\": [\"关键点1\", \"关键点2\"]}], "
            "\"takeaway\": \"一句话总结洞察\"}"
            f"{note_line}\n\n资料：\n{joined_sources}"
        )
        json_mode = True

    body: Dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
    }
    if json_mode:
        body["generationConfig"] = {"responseMimeType": "application/json"}

    resp = requests.post(
        f"{GEMINI_API_BASE}/v1beta/models/{model}:generateContent",
        headers=_gemini_headers(api_key),
        json=body,
        proxies=_get_proxies(),
        timeout=timeout,
    )
    if resp.status_code != 200:
        raise RuntimeError(_extract_error_message(resp))

    raw_text, _ = extract_generate_content_text(resp.json())
    if not raw_text:
        raise RuntimeError(f"生成{label}失败：返回为空")

    structured = _safe_parse_json(raw_text) if json_mode else None
    title = f"{notebook_title} · {label}" if notebook_title else label
    markdown = raw_text
    dialogue_script = ""

    if studio_type == "audio_overview" and isinstance(structured, dict):
        title = str(structured.get("title") or title)
        turns = structured.get("turns") or []
        lines: List[str] = [f"# {title}\n"]
        tts_lines: List[str] = []
        for t in turns:
            if isinstance(t, dict) and t.get("text"):
                sp = str(t.get("speaker") or "主播").strip()
                tx = str(t.get("text") or "").strip()
                lines.append(f"**{sp}**：{tx}\n")
                tts_lines.append(f"{sp}: {tx}")
        if lines:
            markdown = "\n".join(lines)
        dialogue_script = "\n".join(tts_lines)
    elif studio_type == "video_overview" and isinstance(structured, dict):
        title = str(structured.get("title") or title)
        scenes = structured.get("scenes") or []
        lines = [f"# {title}\n"]
        for sc in scenes:
            if isinstance(sc, dict):
                lines.append(
                    f"### 镜头 {sc.get('index', '')} ({sc.get('duration', '5s')})\n"
                    f"- 画面：{sc.get('visual_prompt', '')}\n"
                    f"- 旁白：{sc.get('narration', '')}\n"
                    f"- 音效：{sc.get('sound', '')}\n"
                )
        markdown = "\n".join(lines)
    elif studio_type == "slides" and isinstance(structured, list):
        lines = [f"# {title}\n"]
        for i, sl in enumerate(structured, 1):
            if isinstance(sl, dict):
                bullets = "\n".join(f"- {b}" for b in (sl.get("bullets") or []))
                lines.append(f"## 第 {i} 页：{sl.get('title', '')}\n{bullets}\n\n> 备注：{sl.get('note', '')}\n")
        markdown = "\n".join(lines)
    elif studio_type == "mind_map" and isinstance(structured, dict):
        def _walk_tree(node: Dict[str, Any], depth: int = 0) -> List[str]:
            lbl = str(node.get("label") or "").strip()
            out = [f"{'  ' * depth}- {lbl}"] if lbl else []
            for ch in node.get("children") or []:
                if isinstance(ch, dict):
                    out.extend(_walk_tree(ch, depth + 1))
            return out
        markdown = "\n".join(_walk_tree(structured)) or raw_text
    elif studio_type == "flashcards" and isinstance(structured, list):
        lines = [f"# {title}\n"]
        for i, fc in enumerate(structured, 1):
            if isinstance(fc, dict):
                lines.append(f"### 卡片 {i} · {fc.get('tag', '')}\n- 正面：{fc.get('front', '')}\n- 背面：{fc.get('back', '')}\n")
        markdown = "\n".join(lines)
    elif studio_type == "quiz" and isinstance(structured, list):
        lines = [f"# {title}\n"]
        for i, q in enumerate(structured, 1):
            if isinstance(q, dict):
                opts = "\n".join(f"  - {o}" for o in (q.get("options") or []))
                lines.append(f"### 第 {i} 题：{q.get('question', '')}\n{opts}\n- 解析：{q.get('explanation', '')}\n")
        markdown = "\n".join(lines)
    elif studio_type == "infographic" and isinstance(structured, dict):
        title = str(structured.get("headline") or title)
        lines = [f"# {title}\n", f"_{structured.get('subtitle', '')}_\n"]
        for m in structured.get("metrics") or []:
            if isinstance(m, dict):
                lines.append(f"- **{m.get('label', '')}**: {m.get('value', '')}")
        for sec in structured.get("sections") or []:
            if isinstance(sec, dict):
                lines.append(f"\n## {sec.get('title', '')}")
                for pt in sec.get("points") or []:
                    lines.append(f"- {pt}")
        if structured.get("takeaway"):
            lines.append(f"\n> {structured.get('takeaway')}")
        markdown = "\n".join(lines)

    return {
        "title": title,
        "markdown": markdown,
        "structured": structured,
        "dialogue_script": dialogue_script,
    }


GEMINI_TTS_VOICES: List[Dict[str, str]] = [
    {
        "id": "Achernar",
        "gender": "female",
        "trait_zh": "轻柔",
        "trait_en": "soft",
        "pitch_zh": "高音",
        "pitch_en": "high pitch",
        "label_zh": "Achernar · 女声 · 轻柔 · 高音",
        "label_en": "Achernar · Female, soft, high pitch",
    },
    {
        "id": "Achird",
        "gender": "male",
        "trait_zh": "亲切",
        "trait_en": "friendly",
        "pitch_zh": "中音",
        "pitch_en": "mid pitch",
        "label_zh": "Achird · 男声 · 亲切 · 中音",
        "label_en": "Achird · Male, friendly, mid pitch",
    },
    {
        "id": "Algenib",
        "gender": "male",
        "trait_zh": "沙哑低沉",
        "trait_en": "gravelly",
        "pitch_zh": "低音",
        "pitch_en": "low pitch",
        "label_zh": "Algenib · 男声 · 沙哑低沉 · 低音",
        "label_en": "Algenib · Male, gravelly, low pitch",
    },
    {
        "id": "Algieba",
        "gender": "male",
        "trait_zh": "随和",
        "trait_en": "easy-going",
        "pitch_zh": "中低音",
        "pitch_en": "mid-low pitch",
        "label_zh": "Algieba · 男声 · 随和 · 中低音",
        "label_en": "Algieba · Male, easy-going, mid-low pitch",
    },
    {
        "id": "Alnilam",
        "gender": "male",
        "trait_zh": "坚定沉稳",
        "trait_en": "firm",
        "pitch_zh": "中低音",
        "pitch_en": "mid-low pitch",
        "label_zh": "Alnilam · 男声 · 坚定沉稳 · 中低音",
        "label_en": "Alnilam · Male, firm, mid-low pitch",
    },
    {
        "id": "Aoede",
        "gender": "female",
        "trait_zh": "清亮自然",
        "trait_en": "breezy",
        "pitch_zh": "中音",
        "pitch_en": "mid pitch",
        "label_zh": "Aoede · 女声 · 清亮自然 · 中音",
        "label_en": "Aoede · Female, breezy, mid pitch",
    },
    {
        "id": "Autonoe",
        "gender": "female",
        "trait_zh": "明亮",
        "trait_en": "bright",
        "pitch_zh": "中音",
        "pitch_en": "mid pitch",
        "label_zh": "Autonoe · 女声 · 明亮 · 中音",
        "label_en": "Autonoe · Female, bright, mid pitch",
    },
    {
        "id": "Callirrhoe",
        "gender": "female",
        "trait_zh": "随和舒缓",
        "trait_en": "easy-going",
        "pitch_zh": "中音",
        "pitch_en": "mid pitch",
        "label_zh": "Callirrhoe · 女声 · 随和舒缓 · 中音",
        "label_en": "Callirrhoe · Female, easy-going, mid pitch",
    },
    {
        "id": "Charon",
        "gender": "male",
        "trait_zh": "磁性播报",
        "trait_en": "informative",
        "pitch_zh": "偏低音",
        "pitch_en": "lower pitch",
        "label_zh": "Charon · 男声 · 磁性播报 · 偏低音",
        "label_en": "Charon · Male, informative, lower pitch",
    },
    {
        "id": "Despina",
        "gender": "female",
        "trait_zh": "丝滑柔和",
        "trait_en": "smooth",
        "pitch_zh": "中音",
        "pitch_en": "mid pitch",
        "label_zh": "Despina · 女声 · 丝滑柔和 · 中音",
        "label_en": "Despina · Female, smooth, mid pitch",
    },
    {
        "id": "Enceladus",
        "gender": "male",
        "trait_zh": "气声磁性",
        "trait_en": "breathy",
        "pitch_zh": "偏低音",
        "pitch_en": "lower pitch",
        "label_zh": "Enceladus · 男声 · 气声磁性 · 偏低音",
        "label_en": "Enceladus · Male, breathy, lower pitch",
    },
    {
        "id": "Erinome",
        "gender": "female",
        "trait_zh": "清晰通透",
        "trait_en": "clear",
        "pitch_zh": "中音",
        "pitch_en": "mid pitch",
        "label_zh": "Erinome · 女声 · 清晰通透 · 中音",
        "label_en": "Erinome · Female, clear, mid pitch",
    },
    {
        "id": "Fenrir",
        "gender": "male",
        "trait_zh": "昂扬戏剧",
        "trait_en": "excitable",
        "pitch_zh": "偏年轻音",
        "pitch_en": "younger pitch",
        "label_zh": "Fenrir · 男声 · 昂扬戏剧 · 偏年轻音",
        "label_en": "Fenrir · Male, excitable, younger pitch",
    },
    {
        "id": "Gacrux",
        "gender": "female",
        "trait_zh": "成熟大气",
        "trait_en": "mature",
        "pitch_zh": "中音",
        "pitch_en": "mid pitch",
        "label_zh": "Gacrux · 女声 · 成熟大气 · 中音",
        "label_en": "Gacrux · Female, mature, mid pitch",
    },
    {
        "id": "Iapetus",
        "gender": "male",
        "trait_zh": "清晰干练",
        "trait_en": "clear",
        "pitch_zh": "中低音",
        "pitch_en": "mid-low pitch",
        "label_zh": "Iapetus · 男声 · 清晰干练 · 中低音",
        "label_en": "Iapetus · Male, clear, mid-low pitch",
    },
    {
        "id": "Kore",
        "gender": "female",
        "trait_zh": "沉稳笃定",
        "trait_en": "firm",
        "pitch_zh": "中音",
        "pitch_en": "mid pitch",
        "label_zh": "Kore · 女声 · 沉稳笃定 · 中音",
        "label_en": "Kore · Female, firm, mid pitch",
    },
    {
        "id": "Laomedeia",
        "gender": "female",
        "trait_zh": "轻快活泼",
        "trait_en": "upbeat",
        "pitch_zh": "中高音",
        "pitch_en": "mid-high pitch",
        "label_zh": "Laomedeia · 女声 · 轻快活泼 · 中高音",
        "label_en": "Laomedeia · Female, upbeat, mid-high pitch",
    },
    {
        "id": "Leda",
        "gender": "female",
        "trait_zh": "年轻叙事",
        "trait_en": "youthful",
        "pitch_zh": "中高音",
        "pitch_en": "mid-high pitch",
        "label_zh": "Leda · 女声 · 年轻叙事 · 中高音",
        "label_en": "Leda · Female, youthful, mid-high pitch",
    },
    {
        "id": "Orus",
        "gender": "male",
        "trait_zh": "稳重旁白",
        "trait_en": "firm",
        "pitch_zh": "中低音",
        "pitch_en": "mid-low pitch",
        "label_zh": "Orus · 男声 · 稳重旁白 · 中低音",
        "label_en": "Orus · Male, firm, mid-low pitch",
    },
    {
        "id": "Puck",
        "gender": "male",
        "trait_zh": "活力阳光",
        "trait_en": "upbeat",
        "pitch_zh": "中音",
        "pitch_en": "mid pitch",
        "label_zh": "Puck · 男声 · 活力阳光 · 中音",
        "label_en": "Puck · Male, upbeat, mid pitch",
    },
    {
        "id": "Pulcherrima",
        "gender": "ungendered",
        "trait_zh": "干脆前卫",
        "trait_en": "forward",
        "pitch_zh": "中高音",
        "pitch_en": "mid-high pitch",
        "label_zh": "Pulcherrima · 中性 · 干脆前卫 · 中高音",
        "label_en": "Pulcherrima · Ungendered, forward, mid-high pitch",
    },
    {
        "id": "Rasalgethi",
        "gender": "male",
        "trait_zh": "专业解说",
        "trait_en": "informative",
        "pitch_zh": "中音",
        "pitch_en": "mid pitch",
        "label_zh": "Rasalgethi · 男声 · 专业解说 · 中音",
        "label_en": "Rasalgethi · Male, informative, mid pitch",
    },
    {
        "id": "Sadachbia",
        "gender": "male",
        "trait_zh": "灵动有力",
        "trait_en": "lively",
        "pitch_zh": "低音",
        "pitch_en": "low pitch",
        "label_zh": "Sadachbia · 男声 · 灵动有力 · 低音",
        "label_en": "Sadachbia · Male, lively, low pitch",
    },
    {
        "id": "Sadaltager",
        "gender": "male",
        "trait_zh": "博学沉静",
        "trait_en": "knowledgeable",
        "pitch_zh": "中音",
        "pitch_en": "mid pitch",
        "label_zh": "Sadaltager · 男声 · 博学沉静 · 中音",
        "label_en": "Sadaltager · Male, knowledgeable, mid pitch",
    },
    {
        "id": "Schedar",
        "gender": "male",
        "trait_zh": "均衡平和",
        "trait_en": "even",
        "pitch_zh": "中低音",
        "pitch_en": "mid-low pitch",
        "label_zh": "Schedar · 男声 · 均衡平和 · 中低音",
        "label_en": "Schedar · Male, even, mid-low pitch",
    },
    {
        "id": "Sulafat",
        "gender": "female",
        "trait_zh": "温暖亲和",
        "trait_en": "warm",
        "pitch_zh": "中音",
        "pitch_en": "mid pitch",
        "label_zh": "Sulafat · 女声 · 温暖亲和 · 中音",
        "label_en": "Sulafat · Female, warm, mid pitch",
    },
    {
        "id": "Umbriel",
        "gender": "male",
        "trait_zh": "顺滑低沉",
        "trait_en": "smooth",
        "pitch_zh": "偏低音",
        "pitch_en": "lower pitch",
        "label_zh": "Umbriel · 男声 · 顺滑低沉 · 偏低音",
        "label_en": "Umbriel · Male, smooth, lower pitch",
    },
    {
        "id": "Vindemiatrix",
        "gender": "female",
        "trait_zh": "温柔细腻",
        "trait_en": "gentle",
        "pitch_zh": "中音",
        "pitch_en": "mid pitch",
        "label_zh": "Vindemiatrix · 女声 · 温柔细腻 · 中音",
        "label_en": "Vindemiatrix · Female, gentle, mid pitch",
    },
    {
        "id": "Zephyr",
        "gender": "female",
        "trait_zh": "明快清脆",
        "trait_en": "bright",
        "pitch_zh": "中高音",
        "pitch_en": "mid-high pitch",
        "label_zh": "Zephyr · 女声 · 明快清脆 · 中高音",
        "label_en": "Zephyr · Female, bright, mid-high pitch",
    },
    {
        "id": "Zubenelgenubi",
        "gender": "male",
        "trait_zh": "轻松日常",
        "trait_en": "casual",
        "pitch_zh": "中低音",
        "pitch_en": "mid-low pitch",
        "label_zh": "Zubenelgenubi · 男声 · 轻松日常 · 中低音",
        "label_en": "Zubenelgenubi · Male, casual, mid-low pitch",
    },
]


DEFAULT_GEMINI_TTS_MODEL = "gemini-3.8-flash-tts"

GEMINI_TTS_MODELS: List[Dict[str, Any]] = [
    {
        "id": "gemini-3.8-flash-tts",
        "label_zh": "Gemini 3.8 Flash TTS（最新推荐）",
        "label_en": "Gemini 3.8 Flash TTS (Latest)",
        "supports_speech_metadata": True,
    },
    {
        "id": "gemini-3.8-flash-lite-tts",
        "label_zh": "Gemini 3.8 Flash Lite TTS（轻量高性价比）",
        "label_en": "Gemini 3.8 Flash Lite TTS (Lite)",
        "supports_speech_metadata": True,
    },
    {
        "id": "gemini-2.5-pro-preview-tts",
        "label_zh": "Gemini 2.5 Pro TTS（专业高保真 · 付费）",
        "label_en": "Gemini 2.5 Pro TTS (Studio · Paid)",
        "supports_speech_metadata": False,
    },
    {
        "id": "gemini-2.5-flash-preview-tts",
        "label_zh": "Gemini 2.5 Flash TTS（经典 · 免费层可用）",
        "label_en": "Gemini 2.5 Flash TTS (Classic · Free Tier)",
        "supports_speech_metadata": False,
    },
    {
        "id": "gemini-3.1-flash-tts-preview",
        "label_zh": "Gemini 3.1 Flash TTS（过渡预览版）",
        "label_en": "Gemini 3.1 Flash TTS (Preview)",
        "supports_speech_metadata": False,
    },
]


def normalize_gemini_tts_model(model_id: str) -> str:
    cleaned = (model_id or "").strip()
    valid_ids = {m["id"] for m in GEMINI_TTS_MODELS}
    if cleaned in valid_ids:
        return cleaned
    return DEFAULT_GEMINI_TTS_MODEL


def _is_v38_structured_tts_model(model_id: str) -> bool:
    return (model_id or "").strip().startswith("gemini-3.8-")


def _build_legacy_tts_prompt(clean_text: str, instruct: str) -> str:
    if not instruct:
        return clean_text
    if not re.search(r"[\u4e00-\u9fff]", instruct):
        return f"# DIRECTOR'S NOTES\nStyle: {instruct}\n\n# TRANSCRIPT\n{clean_text}"
    return f"# 演绎说明\n风格：{instruct}\n\n# 朗读正文\n{clean_text}"


def _build_voice_config(
    voice: str,
    cloud_voice_id: str = "",
    voice_cfg_mode: str = "prebuilt",
) -> Dict[str, Any]:
    if cloud_voice_id:
        if voice_cfg_mode == "voice_obj":
            return {"voice": {"name": cloud_voice_id}}
        if voice_cfg_mode == "voice_str":
            return {"voice": cloud_voice_id}
        return {"prebuiltVoiceConfig": {"voiceName": cloud_voice_id}}
    return {"prebuiltVoiceConfig": {"voiceName": voice}}


def _build_tts_request_body(
    model_id: str,
    clean_text: str,
    voice: str,
    instruct: str,
    v38_style_mode: str = "part_metadata",
    cloud_voice_id: str = "",
    voice_cfg_mode: str = "prebuilt",
) -> Dict[str, Any]:
    use_cloud = bool(cloud_voice_id) and _is_v38_structured_tts_model(model_id)
    gen_cfg: Dict[str, Any] = {
        "responseModalities": ["AUDIO"],
        "speechConfig": {
            "voiceConfig": _build_voice_config(
                voice=voice,
                cloud_voice_id=cloud_voice_id if use_cloud else "",
                voice_cfg_mode=voice_cfg_mode if use_cloud else "prebuilt",
            )
        },
    }
    if _is_v38_structured_tts_model(model_id):
        # Never concatenate style directives into parts[0].text for 3.8 models,
        # because they treat text strictly as a verbatim transcript.
        if v38_style_mode == "part_metadata":
            part: Dict[str, Any] = {"text": clean_text}
            if instruct:
                meta: Dict[str, str] = {"style": instruct}
                if not use_cloud and voice:
                    meta["speaker"] = voice
                part["speechMetadata"] = meta
            return {
                "contents": [{"role": "user", "parts": [part]}],
                "generationConfig": gen_cfg,
            }
        if v38_style_mode == "separate_part" and instruct:
            return {
                "contents": [
                    {
                        "role": "user",
                        "parts": [
                            {"text": clean_text},
                            {"speechMetadata": {"style": instruct}},
                        ],
                    }
                ],
                "generationConfig": gen_cfg,
            }
        if v38_style_mode == "system_instruction" and instruct:
            return {
                "systemInstruction": {"parts": [{"text": instruct}]},
                "contents": [{"role": "user", "parts": [{"text": clean_text}]}],
                "generationConfig": gen_cfg,
            }
        return {
            "contents": [{"role": "user", "parts": [{"text": clean_text}]}],
            "generationConfig": gen_cfg,
        }
    prompt_body = _build_legacy_tts_prompt(clean_text, instruct)
    return {
        "contents": [
            {
                "role": "user",
                "parts": [{"text": prompt_body}],
            }
        ],
        "generationConfig": gen_cfg,
    }


def _post_gemini_tts_request(
    api_key: str,
    resolved_model: str,
    clean_text: str,
    voice: str,
    instruct: str,
    timeout: int,
    cloud_voice_id: str = "",
) -> Tuple[requests.Response, str, str]:
    url = f"{GEMINI_API_BASE}/v1beta/models/{resolved_model}:generateContent"
    headers = _gemini_headers(api_key)
    proxies = _get_proxies()
    use_cloud = bool(cloud_voice_id) and _is_v38_structured_tts_model(resolved_model)

    if not _is_v38_structured_tts_model(resolved_model):
        resp = requests.post(
            url,
            headers=headers,
            json=_build_tts_request_body(resolved_model, clean_text, voice, instruct),
            proxies=proxies,
            timeout=timeout,
        )
        return resp, "director_notes" if instruct else "plain", ""

    fallback_markers = (
        "unknown name",
        "speechmetadata",
        "speech_metadata",
        "systeminstruction",
        "system_instruction",
        "developer instruction",
        "invalid",
        "voiceconfig",
        "voice_config",
    )

    if use_cloud:
        first_err = ""
        for v_mode in ("voice_obj", "prebuilt", "voice_str"):
            style_modes = ("part_metadata", "plain") if instruct else ("plain",)
            for s_mode in style_modes:
                resp = requests.post(
                    url,
                    headers=headers,
                    json=_build_tts_request_body(
                        resolved_model,
                        clean_text,
                        voice,
                        instruct,
                        v38_style_mode=s_mode,
                        cloud_voice_id=cloud_voice_id,
                        voice_cfg_mode=v_mode,
                    ),
                    proxies=proxies,
                    timeout=timeout,
                )
                if resp.status_code != 400:
                    return resp, "cloud_voice", first_err
                err_msg = _extract_error_message(resp)
                if not first_err:
                    first_err = err_msg[:240]
                if not any(k in err_msg.lower() for k in fallback_markers):
                    return resp, "cloud_voice", first_err
        return resp, "cloud_voice", first_err  # type: ignore[possibly-undefined]

    if not instruct:
        resp = requests.post(
            url,
            headers=headers,
            json=_build_tts_request_body(resolved_model, clean_text, voice, instruct, v38_style_mode="plain"),
            proxies=proxies,
            timeout=timeout,
        )
        return resp, "plain", ""

    first_err = ""
    last_resp: Optional[requests.Response] = None
    for mode in ("part_metadata", "separate_part", "system_instruction", "plain"):
        resp = requests.post(
            url,
            headers=headers,
            json=_build_tts_request_body(
                resolved_model, clean_text, voice, instruct, v38_style_mode=mode
            ),
            proxies=proxies,
            timeout=timeout,
        )
        last_resp = resp
        if resp.status_code != 400:
            reported_mode = "plain_fallback" if mode == "plain" else mode
            return resp, reported_mode, first_err
        err_msg = _extract_error_message(resp)
        if not first_err:
            first_err = err_msg[:240]
        if mode == "plain":
            return resp, "plain_fallback", first_err
        if not any(k in err_msg.lower() for k in fallback_markers):
            return resp, mode, first_err
    return last_resp, "plain_fallback", first_err  # type: ignore[return-value]


def create_cloud_designed_voice(
    api_key: str,
    display_name: str,
    description: str,
    base_voice: str = "",
    model_id: str = DEFAULT_GEMINI_TTS_MODEL,
    language: str = "zh",
    timeout: int = 60,
) -> Tuple[bool, Dict[str, Any]]:
    """Create or remix a persistent custom voice via Google Voices API (POST /v1beta/voices)."""
    is_en = str(language or "zh").strip().lower() == "en"
    clean_key = (api_key or "").strip()
    if not clean_key:
        return False, {
            "error": (
                "Please configure your Gemini API Key in Settings -> Keys & Tools."
                if is_en
                else "请先在「设置 -> 密钥与工具」填写 Gemini API Key"
            )
        }
    clean_desc = (description or "").strip()[:2000]
    if len(clean_desc) < 4:
        return False, {
            "error": (
                "Please enter a delivery style description (at least 4 characters)."
                if is_en
                else "请先填写不少于 4 个字的自定义演绎风格描述"
            )
        }
    clean_name = (display_name or "").strip()[:48] or "Custom Voice"
    target_model = normalize_gemini_tts_model(model_id)
    if not _is_v38_structured_tts_model(target_model):
        target_model = DEFAULT_GEMINI_TTS_MODEL

    clean_base = (base_voice or "").strip()
    merged_desc = (
        f"Based on the vocal baseline of {clean_base}. {clean_desc}"
        if clean_base
        else clean_desc
    )
    candidates: List[Dict[str, Any]] = []
    if clean_base:
        candidates.append(
            {
                "store": True,
                "voice": {
                    "model": target_model,
                    "type": "prompted",
                    "display_name": clean_name,
                    "prompted": {
                        "base_voice": clean_base,
                        "input": clean_desc,
                    },
                },
            }
        )
    candidates.append(
        {
            "store": True,
            "voice": {
                "model": target_model,
                "type": "prompted",
                "display_name": clean_name,
                "prompted": {"input": merged_desc},
            },
        }
    )
    candidates.append(
        {
            "store": True,
            "voice": {
                "model": target_model,
                "type": "prompted",
                "display_name": clean_name,
                "description": merged_desc,
            },
        }
    )

    url = f"{GEMINI_API_BASE}/v1beta/voices"
    headers = _gemini_headers(clean_key)
    proxies = _get_proxies()
    try:
        last_resp: Optional[requests.Response] = None
        for idx, body in enumerate(candidates):
            resp = requests.post(url, headers=headers, json=body, proxies=proxies, timeout=timeout)
            last_resp = resp
            if resp.status_code in (200, 201):
                data = resp.json() if resp.content else {}
                voice_obj = data.get("voice") if isinstance(data.get("voice"), dict) else {}
                raw_id = str(
                    data.get("id")
                    or data.get("name")
                    or voice_obj.get("id")
                    or voice_obj.get("name")
                    or ""
                ).strip()
                if raw_id.startswith("voices/"):
                    raw_id = raw_id[len("voices/") :].strip()
                if not raw_id:
                    return False, {
                        "error": (
                            "Cloud voice created without returning a valid voice ID."
                            if is_en
                            else "云端声音设计接口未返回有效的音色 ID"
                        )
                    }
                sample_raw = (
                    data.get("sample_audio")
                    or data.get("sampleAudio")
                    or voice_obj.get("sample_audio")
                    or voice_obj.get("sampleAudio")
                    or {}
                )
                sample_url = ""
                if isinstance(sample_raw, dict) and sample_raw.get("data"):
                    try:
                        mime = str(sample_raw.get("mime_type") or sample_raw.get("mimeType") or "")
                        wav_bytes = _ensure_wav_bytes(base64.b64decode(str(sample_raw["data"])), mime_type=mime)
                        sample_url = f"data:audio/wav;base64,{base64.b64encode(wav_bytes).decode('ascii')}"
                    except Exception:
                        sample_url = ""
                return True, {
                    "cloud_voice_id": raw_id,
                    "sample_audio_data_url": sample_url,
                }
            if resp.status_code == 400 and idx < len(candidates) - 1:
                err_lower = _extract_error_message(resp).lower()
                if any(k in err_lower for k in ("unknown name", "invalid", "base_voice")):
                    continue
            break

        assert last_resp is not None
        if last_resp.status_code == 404:
            raw_detail = _extract_error_message(last_resp)[:320]
            return False, {
                "error": (
                    "Cloud voice design endpoint is not enabled for this project/region yet (HTTP 404)."
                    if is_en
                    else "当前项目或区域暂未开放云端声音设计接口（HTTP 404），可先使用本地预设配合 Gemini 3.1 / 2.5 Pro。"
                ),
                "http_status": 404,
                "raw_error": raw_detail,
            }
        raw_detail = _extract_error_message(last_resp)[:320]
        if last_resp.status_code == 403:
            msg = (
                "Cloud voice design is currently denied for this project (your API key is valid, but Google blocked this endpoint—commonly due to account verification, preview allowlist, or regional restrictions). You can use local presets with Gemini 3.1 / 2.5 Pro meanwhile."
                if is_en
                else "当前项目暂不可使用云端声音设计（您的 API Key 有效，但 Google 拒绝了该接口；常见于未通过账号验证、未开通预览白名单或地区限制）。可先使用本地预设配合 Gemini 3.1 / 2.5 Pro。"
            )
            if raw_detail:
                detail_lbl = "Details" if is_en else "详情"
                sep = ": " if is_en else "："
                msg = f"{msg}\n{detail_lbl}{sep}{raw_detail}"
            return False, {
                "error": msg,
                "http_status": 403,
                "raw_error": raw_detail,
            }
        return False, {
            "error": _format_gemini_tts_error(last_resp, language=language),
            "http_status": last_resp.status_code,
            "raw_error": raw_detail,
        }
    except Exception as exc:
        return False, {"error": str(exc)}


def delete_cloud_designed_voice(
    api_key: str,
    cloud_voice_id: str,
    timeout: int = 15,
) -> bool:
    clean_key = (api_key or "").strip()
    vid = (cloud_voice_id or "").strip()
    if vid.startswith("voices/"):
        vid = vid[len("voices/") :].strip()
    if not clean_key or not vid:
        return False
    try:
        resp = requests.delete(
            f"{GEMINI_API_BASE}/v1beta/voices/{vid}",
            headers={"x-goog-api-key": clean_key},
            proxies=_get_proxies(),
            timeout=timeout,
        )
        return 200 <= resp.status_code < 300
    except Exception:
        return False


def _ensure_wav_bytes(raw_bytes: bytes, mime_type: str = "") -> bytes:
    if len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WAVE":
        return raw_bytes
    sample_rate = 24000
    rate_m = re.search(r"rate=(\d+)", mime_type or "", re.IGNORECASE)
    if rate_m:
        parsed = int(rate_m.group(1))
        if 8000 <= parsed <= 96000:
            sample_rate = parsed
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(raw_bytes)
    return buf.getvalue()


def get_gemini_tts_pricing(model_id: str) -> Dict[str, Any]:
    resolved = normalize_gemini_tts_model(model_id)
    is_2027_plus = datetime.now().year >= 2027
    if resolved == "gemini-3.8-flash-tts":
        return {
            "input_usd_per_1m": 1.00 if is_2027_plus else 0.50,
            "audio_output_usd_per_1m": 18.00 if is_2027_plus else 9.00,
            "free_tier_rpd": None,
        }
    if resolved == "gemini-3.8-flash-lite-tts":
        return {
            "input_usd_per_1m": 1.00 if is_2027_plus else 0.50,
            "audio_output_usd_per_1m": 12.00 if is_2027_plus else 6.00,
            "free_tier_rpd": None,
        }
    if resolved == "gemini-2.5-pro-preview-tts":
        return {
            "input_usd_per_1m": 1.00,
            "audio_output_usd_per_1m": 20.00,
            "free_tier_rpd": 0,
        }
    if resolved == "gemini-2.5-flash-preview-tts":
        return {
            "input_usd_per_1m": 0.50,
            "audio_output_usd_per_1m": 10.00,
            "free_tier_rpd": 10,
        }
    return {
        "input_usd_per_1m": 1.00,
        "audio_output_usd_per_1m": 20.00,
        "free_tier_rpd": None,
    }


def get_gemini_tts_models_with_pricing() -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for m in GEMINI_TTS_MODELS:
        item = dict(m)
        item.update(get_gemini_tts_pricing(m["id"]))
        out.append(item)
    return out


def parse_retry_after_seconds(raw_text: str) -> Optional[float]:
    m = re.search(r"Please retry in\s+(?:(\d+)h)?(?:(\d+)m)?(\d+(?:\.\d+)?)s", raw_text or "", re.IGNORECASE)
    if not m:
        return None
    hours = int(m.group(1) or 0)
    minutes = int(m.group(2) or 0)
    seconds = float(m.group(3) or 0.0)
    total = hours * 3600 + minutes * 60 + seconds
    return total if total > 0 else None


def extract_tts_usage_and_cost(response_json: Dict[str, Any], model_id: str) -> Dict[str, Any]:
    resolved = normalize_gemini_tts_model(model_id)
    usage = response_json.get("usageMetadata") if isinstance(response_json, dict) else None
    if not isinstance(usage, dict):
        usage = {}
    prompt_tokens = int(usage.get("promptTokenCount") or 0)
    output_tokens = int(usage.get("candidatesTokenCount") or 0)
    pricing = get_gemini_tts_pricing(resolved)
    cost_usd = (
        prompt_tokens * float(pricing["input_usd_per_1m"])
        + output_tokens * float(pricing["audio_output_usd_per_1m"])
    ) / 1_000_000.0
    return {
        "model_id": resolved,
        "prompt_tokens": max(0, prompt_tokens),
        "output_tokens": max(0, output_tokens),
        "cost_usd": round(max(0.0, cost_usd), 6),
    }


def _format_retry_duration(raw_text: str, is_en: bool) -> str:
    m = re.search(r"Please retry in\s+(?:(\d+)h)?(?:(\d+)m)?(\d+(?:\.\d+)?)s", raw_text or "", re.IGNORECASE)
    if not m:
        return ""
    hours = int(m.group(1) or 0)
    minutes = int(m.group(2) or 0)
    seconds = int(round(float(m.group(3) or 0)))
    if seconds >= 60:
        minutes += seconds // 60
        seconds %= 60
    if minutes >= 60:
        hours += minutes // 60
        minutes %= 60

    parts: List[str] = []
    if is_en:
        if hours:
            parts.append(f"{hours}h")
        if minutes:
            parts.append(f"{minutes}m")
        if not parts and seconds:
            parts.append(f"{seconds}s")
        return " ".join(parts)
    if hours:
        parts.append(f"{hours} 小时")
    if minutes:
        parts.append(f"{minutes} 分钟")
    if not parts and seconds:
        parts.append(f"{seconds} 秒")
    return " ".join(parts)


def _format_gemini_tts_error(resp: requests.Response, language: str = "zh") -> str:
    is_en = str(language or "zh").strip().lower() == "en"
    raw_err = _extract_error_message(resp)
    lower_err = raw_err.lower()

    if resp.status_code == 429:
        limit_m = re.search(r"limit:\s*(\d+)", raw_err, re.IGNORECASE)
        limit_val = limit_m.group(1) if limit_m else ""
        retry_txt = _format_retry_duration(raw_err, is_en)
        is_free_daily = ("free_tier" in lower_err) or ("per day" in lower_err)
        if is_free_daily:
            if is_en:
                limit_part = f" ({limit_val} requests/day)" if limit_val else ""
                reset_part = f". Resets in about {retry_txt}" if retry_txt else ""
                return (
                    f"Daily free Gemini TTS quota reached{limit_part}{reset_part}. "
                    "Enable pay-as-you-go billing in Google AI Studio or switch to Cloud / Clone to continue."
                )
            limit_part = f"（上限 {limit_val} 次/天）" if limit_val else ""
            reset_part = f"，约 {retry_txt} 后自动重置" if retry_txt else ""
            return (
                f"今日 Gemini 免费语音额度已用完{limit_part}{reset_part}。"
                "可在 Google AI Studio 启用按量付费，或切换「云端音色 / 克隆」继续使用。"
            )
        if is_en:
            retry_part = f". Please retry in {retry_txt}." if retry_txt else ". Please try again shortly."
            return f"Gemini TTS rate limit or quota exceeded{retry_part}"
        retry_part = f"，请约 {retry_txt} 后再试。" if retry_txt else "，请稍后再试。"
        return f"Gemini 语音请求过于频繁或已达配额上限{retry_part}"

    if resp.status_code == 402:
        if is_en:
            return (
                "Your Gemini API prepayment credits are depleted. "
                "Please add funds or apply available credits in Google AI Studio Billing."
            )
        return "Gemini API 预付余额已用完，请前往 Google AI Studio 账单页充值或关联可用赠金。"

    if resp.status_code == 401:
        detail = raw_err[:320]
        if is_en:
            base = "Invalid Gemini API Key. Please verify your key in Settings -> Keys & Tools."
            return f"{base}\nDetails: {detail}" if detail else base
        base = "Gemini API Key 无效，请在「设置 -> 密钥与工具」中核对密钥。"
        return f"{base}\n详情：{detail}" if detail else base

    if resp.status_code == 403:
        detail = raw_err[:320]
        if is_en:
            base = "Access denied by Google (HTTP 403). Your API key may be valid, but this project/account lacks permission, needs verification, or is restricted by region/tier."
            return f"{base}\nDetails: {detail}" if detail else base
        base = "Google 拒绝了该接口请求（HTTP 403，通常并非密钥本身失效，而是账号/项目权限、实名年龄验证或区域限制所致）。"
        return f"{base}\n详情：{detail}" if detail else base

    return raw_err


def synthesize_tts_preview_b64(
    api_key: str,
    text: str,
    voice_name: str = "Kore",
    style_instruct: str = "",
    timeout: int = 45,
    cache_dir: Optional[Path] = None,
    language: str = "zh",
    model_id: str = DEFAULT_GEMINI_TTS_MODEL,
    meta_out: Optional[Dict[str, Any]] = None,
    cloud_voice_id: str = "",
) -> Tuple[bool, str]:
    """Synthesize a short in-memory WAV preview (data URL) via Gemini TTS with optional disk caching."""
    is_en = str(language or "zh").strip().lower() == "en"
    clean_text = (text or "").strip()[:240]
    if not clean_text:
        clean_text = (
            "Hello! We just launched a new feature that lets me read your script aloud in a natural, lifelike voice."
            if is_en
            else "您好！我们推出了一项新功能，它支持我用自然、真人般的声音大声朗读这些内容。"
        )

    resolved_model = normalize_gemini_tts_model(model_id)
    voice = (voice_name or "Kore").strip() or "Kore"
    clean_cloud_vid = (cloud_voice_id or "").strip()
    effective_voice_key = (
        clean_cloud_vid if (_is_v38_structured_tts_model(resolved_model) and clean_cloud_vid) else voice
    )
    instruct = (style_instruct or "").strip()[:2000]
    cache_key = hashlib.sha256(
        f"v3|{resolved_model}|{effective_voice_key}|{instruct}|{clean_text}".encode("utf-8")
    ).hexdigest()[:24]
    cache_file: Optional[Path] = (cache_dir / f"{cache_key}.wav") if cache_dir is not None else None

    if cache_file is not None and cache_file.exists():
        try:
            if cache_file.stat().st_size > 44:
                cached_b64 = base64.b64encode(cache_file.read_bytes()).decode("ascii")
                if meta_out is not None:
                    meta_out.update({"cached": True, "model_id": resolved_model})
                return True, f"data:audio/wav;base64,{cached_b64}"
        except Exception:
            pass

    if not (api_key or "").strip():
        return (
            False,
            "Please configure your Gemini API Key in Settings -> Keys & Tools."
            if is_en
            else "请先在「设置 -> 密钥与工具」填写 Gemini API Key",
        )

    try:
        resp, style_mode_used, style_fallback_reason = _post_gemini_tts_request(
            api_key=api_key,
            resolved_model=resolved_model,
            clean_text=clean_text,
            voice=voice,
            instruct=instruct,
            timeout=timeout,
            cloud_voice_id=clean_cloud_vid,
        )
        if resp.status_code != 200:
            if meta_out is not None:
                meta_out["style_mode_used"] = style_mode_used
                if style_fallback_reason:
                    meta_out["style_fallback_reason"] = style_fallback_reason
            if resp.status_code == 429 and meta_out is not None:
                raw_err = _extract_error_message(resp)
                limit_m = re.search(r"limit:\s*(\d+)", raw_err, re.IGNORECASE)
                meta_out.update(
                    {
                        "rate_limited": True,
                        "model_id": resolved_model,
                        "retry_after_sec": parse_retry_after_seconds(raw_err) or 0.0,
                        "limit": int(limit_m.group(1)) if limit_m else 0,
                        "is_free_daily": ("free_tier" in raw_err.lower()) or ("per day" in raw_err.lower()),
                    }
                )
            return False, _format_gemini_tts_error(resp, language=language)
        data = resp.json() if resp.content else {}
        audio_b64 = ""
        mime_type = ""
        for cand in data.get("candidates") or []:
            content = (cand or {}).get("content") or {}
            for part in content.get("parts") or []:
                inline = (part or {}).get("inlineData") or {}
                if inline.get("data"):
                    audio_b64 = str(inline["data"])
                    mime_type = str(inline.get("mimeType") or "")
                    break
            if audio_b64:
                break
        if not audio_b64:
            return (
                False,
                "Gemini TTS did not return preview audio data."
                if is_en
                else "Gemini TTS 未返回试听音频数据",
            )

        wav_bytes = _ensure_wav_bytes(base64.b64decode(audio_b64), mime_type=mime_type)
        if meta_out is not None:
            meta_out.update(extract_tts_usage_and_cost(data, resolved_model))
            meta_out["cached"] = False
            meta_out["style_mode_used"] = style_mode_used
            if style_fallback_reason:
                meta_out["style_fallback_reason"] = style_fallback_reason

        if cache_file is not None and cache_dir is not None:
            try:
                cache_dir.mkdir(parents=True, exist_ok=True)
                cache_file.write_bytes(wav_bytes)
                cached_files = sorted(
                    cache_dir.glob("*.wav"),
                    key=lambda p: p.stat().st_mtime,
                )
                if len(cached_files) > 80:
                    for old_file in cached_files[:-80]:
                        try:
                            old_file.unlink(missing_ok=True)
                        except Exception:
                            pass
            except Exception:
                pass

        wav_b64 = base64.b64encode(wav_bytes).decode("ascii")
        return True, f"data:audio/wav;base64,{wav_b64}"
    except Exception as exc:
        return False, str(exc)


def synthesize_tts_wav(
    api_key: str,
    text: str,
    output_wav_path: Path,
    voice_name: str = "Kore",
    style_instruct: str = "",
    timeout: int = 120,
    language: str = "zh",
    model_id: str = DEFAULT_GEMINI_TTS_MODEL,
    meta_out: Optional[Dict[str, Any]] = None,
    cloud_voice_id: str = "",
) -> Tuple[bool, str]:
    """Synthesize speech into a playable WAV file via Gemini TTS without Colab GPU."""
    is_en = str(language or "zh").strip().lower() == "en"
    clean_text = (text or "").strip()[:6000]
    if not clean_text:
        return False, "Please enter the script text to synthesize." if is_en else "请输入需要配音的台词内容"
    if not (api_key or "").strip():
        return (
            False,
            "Please configure your Gemini API Key in Settings -> Keys & Tools."
            if is_en
            else "请先在「设置 -> 密钥与工具」填写 Gemini API Key",
        )

    resolved_model = normalize_gemini_tts_model(model_id)
    voice = (voice_name or "Kore").strip() or "Kore"
    clean_cloud_vid = (cloud_voice_id or "").strip()
    instruct = (style_instruct or "").strip()

    try:
        resp, style_mode_used, style_fallback_reason = _post_gemini_tts_request(
            api_key=api_key,
            resolved_model=resolved_model,
            clean_text=clean_text,
            voice=voice,
            instruct=instruct,
            timeout=timeout,
            cloud_voice_id=clean_cloud_vid,
        )
        if resp.status_code != 200:
            if meta_out is not None:
                meta_out["style_mode_used"] = style_mode_used
                if style_fallback_reason:
                    meta_out["style_fallback_reason"] = style_fallback_reason
            if resp.status_code == 429 and meta_out is not None:
                raw_err = _extract_error_message(resp)
                limit_m = re.search(r"limit:\s*(\d+)", raw_err, re.IGNORECASE)
                meta_out.update(
                    {
                        "rate_limited": True,
                        "model_id": resolved_model,
                        "retry_after_sec": parse_retry_after_seconds(raw_err) or 0.0,
                        "limit": int(limit_m.group(1)) if limit_m else 0,
                        "is_free_daily": ("free_tier" in raw_err.lower()) or ("per day" in raw_err.lower()),
                    }
                )
            return False, _format_gemini_tts_error(resp, language=language)
        data = resp.json() if resp.content else {}
        audio_b64 = ""
        mime_type = ""
        for cand in data.get("candidates") or []:
            content = (cand or {}).get("content") or {}
            for part in content.get("parts") or []:
                inline = (part or {}).get("inlineData") or {}
                if inline.get("data"):
                    audio_b64 = str(inline["data"])
                    mime_type = str(inline.get("mimeType") or "")
                    break
            if audio_b64:
                break
        if not audio_b64:
            return (
                False,
                "Gemini TTS did not return audio data."
                if is_en
                else "Gemini TTS 未返回音频数据",
            )

        wav_bytes = _ensure_wav_bytes(base64.b64decode(audio_b64), mime_type=mime_type)
        output_wav_path.parent.mkdir(parents=True, exist_ok=True)
        output_wav_path.write_bytes(wav_bytes)
        if meta_out is not None:
            meta_out.update(extract_tts_usage_and_cost(data, resolved_model))
            meta_out["cached"] = False
            meta_out["style_mode_used"] = style_mode_used
            if style_fallback_reason:
                meta_out["style_fallback_reason"] = style_fallback_reason
        return True, str(output_wav_path)
    except Exception as exc:
        return False, str(exc)


def synthesize_audio_overview_wav(
    api_key: str,
    dialogue_script: str,
    output_wav_path: Path,
    timeout: int = 120,
) -> Tuple[bool, str]:
    """Synthesize a dialogue script into a playable 24kHz mono WAV file using Gemini TTS."""
    clean_script = (dialogue_script or "").strip()[:6000]
    if not clean_script:
        return False, "缺少播客脚本文本"
    if not (api_key or "").strip():
        return False, "未配置 API Key"
    return synthesize_tts_wav(
        api_key=api_key,
        text=f"请用自然流畅的中文播客对话语气朗读以下文稿：\n\n{clean_script}",
        output_wav_path=output_wav_path,
        voice_name="Kore",
        timeout=timeout,
    )
