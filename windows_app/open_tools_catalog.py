"""
Curated open-source tools catalog, HuggingFace Spaces search, and repository auto-inspection.
"""
from __future__ import annotations

import re
import urllib.parse
from typing import Any, Dict, List, Optional

import requests

_CURATED_OPEN_TOOLS: List[Dict[str, Any]] = [
    {
        "id": "open_webui",
        "template_id": "open_webui",
        "name": "Open WebUI",
        "repo_id": "open-webui/open-webui",
        "repo_url": "",
        "source": "curated",
        "category": "chat",
        "sdk": "pip",
        "runnable": True,
        "port": 8088,
        "command": 'python -c "import open_webui" 2>/dev/null || pip install -q open-webui; exec open-webui serve --host 127.0.0.1 --port {port}',
        "workdir": "/content/Open-WebUI",
        "drive_dir": "MyDrive/OmniHub/Tools/Open-WebUI",
        "likes": 0,
        "summary_zh": "通用大模型对话与知识库前端",
        "summary_en": "Self-hosted LLM chat & RAG frontend",
    },
    {
        "id": "jupyterlab",
        "template_id": "jupyterlab",
        "name": "JupyterLab",
        "repo_id": "jupyterlab/jupyterlab",
        "repo_url": "",
        "source": "curated",
        "category": "dev",
        "sdk": "pip",
        "runnable": True,
        "port": 8888,
        "command": "python -m pip show jupyterlab >/dev/null 2>&1 || pip install -q jupyterlab; exec jupyter lab --ip=127.0.0.1 --port={port} --no-browser --allow-root --ServerApp.token='' --ServerApp.password='' --ServerApp.disable_check_xsrf=True",
        "workdir": "/content/workspace",
        "drive_dir": "MyDrive/OmniHub/Tools/JupyterLab",
        "likes": 0,
        "summary_zh": "云端交互式 Notebook 开发环境",
        "summary_en": "Interactive cloud notebook IDE",
    },
    {
        "id": "sd_webui_forge",
        "template_id": "sd_webui_forge",
        "name": "SD WebUI Forge",
        "repo_id": "lllyasviel/stable-diffusion-webui-forge",
        "repo_url": "https://github.com/lllyasviel/stable-diffusion-webui-forge.git",
        "source": "curated",
        "category": "image_video",
        "sdk": "gradio",
        "runnable": True,
        "port": 7860,
        "command": "python launch.py --listen --port {port} --enable-insecure-extension-access --no-half-vae",
        "workdir": "/content/SD-WebUI-Forge",
        "drive_dir": "MyDrive/OmniHub/Tools/SD-WebUI-Forge",
        "likes": 0,
        "summary_zh": "AI 图像生成工作台",
        "summary_en": "AI image generation studio",
    },
    {
        "id": "gpt_sovits",
        "template_id": "gpt_sovits",
        "name": "GPT-SoVITS 语音",
        "repo_id": "RVC-Boss/GPT-SoVITS",
        "repo_url": "https://github.com/RVC-Boss/GPT-SoVITS.git",
        "source": "curated",
        "category": "audio",
        "sdk": "gradio",
        "runnable": True,
        "port": 9872,
        "command": "python webui.py --port {port}",
        "workdir": "/content/GPT-SoVITS",
        "drive_dir": "MyDrive/OmniHub/Tools/GPT-SoVITS",
        "likes": 0,
        "summary_zh": "语音克隆与配音合成",
        "summary_en": "Voice cloning & TTS studio",
    },
    {
        "id": "fooocus",
        "template_id": "custom",
        "name": "Fooocus",
        "repo_id": "lllyasviel/Fooocus",
        "repo_url": "https://github.com/lllyasviel/Fooocus.git",
        "source": "curated",
        "category": "image_video",
        "sdk": "gradio",
        "runnable": True,
        "port": 7865,
        "command": "python entry_with_update.py --listen 127.0.0.1 --port {port}",
        "workdir": "/content/tools/fooocus",
        "drive_dir": "MyDrive/OmniHub/Tools/Fooocus",
        "likes": 0,
        "summary_zh": "轻量级 SDXL 绘画界面",
        "summary_en": "Streamlined SDXL image interface",
    },
    {
        "id": "fish_speech",
        "template_id": "custom",
        "name": "Fish Speech",
        "repo_id": "fishaudio/fish-speech",
        "repo_url": "https://github.com/fishaudio/fish-speech.git",
        "source": "curated",
        "category": "audio",
        "sdk": "gradio",
        "runnable": True,
        "port": 7861,
        "command": "python -m tools.webui --listen 127.0.0.1:{port}",
        "workdir": "/content/tools/fish_speech",
        "drive_dir": "MyDrive/OmniHub/Tools/Fish-Speech",
        "likes": 0,
        "summary_zh": "多语言零样本语音合成",
        "summary_en": "Multilingual zero-shot TTS",
    },
    {
        "id": "whisper_webui",
        "template_id": "custom",
        "name": "Whisper WebUI",
        "repo_id": "jhj0517/Whisper-WebUI",
        "repo_url": "https://github.com/jhj0517/Whisper-WebUI.git",
        "source": "curated",
        "category": "audio",
        "sdk": "gradio",
        "runnable": True,
        "port": 7862,
        "command": "python app.py --server_port {port}",
        "workdir": "/content/tools/whisper_webui",
        "drive_dir": "MyDrive/OmniHub/Tools/Whisper-WebUI",
        "likes": 0,
        "summary_zh": "音视频语音转写与字幕提取",
        "summary_en": "Speech recognition & subtitle extraction",
    },
    {
        "id": "kohya_ss",
        "template_id": "custom",
        "name": "Kohya_ss",
        "repo_id": "bmaltais/kohya_ss",
        "repo_url": "https://github.com/bmaltais/kohya_ss.git",
        "source": "curated",
        "category": "dev",
        "sdk": "gradio",
        "runnable": True,
        "port": 7863,
        "command": "python kohya_gui.py --listen 127.0.0.1 --server_port {port} --headless",
        "workdir": "/content/tools/kohya_ss",
        "drive_dir": "MyDrive/OmniHub/Tools/Kohya_ss",
        "likes": 0,
        "summary_zh": "LoRA 与扩散模型微调训练面板",
        "summary_en": "LoRA & diffusion model training GUI",
    },
    {
        "id": "text_gen_webui",
        "template_id": "custom",
        "name": "Text Gen WebUI",
        "repo_id": "oobabooga/text-generation-webui",
        "repo_url": "https://github.com/oobabooga/text-generation-webui.git",
        "source": "curated",
        "category": "chat",
        "sdk": "gradio",
        "runnable": True,
        "port": 7864,
        "command": "python server.py --listen --listen-port {port}",
        "workdir": "/content/tools/text_gen_webui",
        "drive_dir": "MyDrive/OmniHub/Tools/TextGenWebUI",
        "likes": 0,
        "summary_zh": "本地大语言模型推理与评测控制台",
        "summary_en": "Modular LLM inference & chat UI",
    },
    {
        "id": "label_studio",
        "template_id": "custom",
        "name": "Label Studio",
        "repo_id": "HumanSignal/label-studio",
        "repo_url": "",
        "source": "curated",
        "category": "dev",
        "sdk": "pip",
        "runnable": True,
        "port": 8082,
        "command": "python -m pip show label-studio >/dev/null 2>&1 || pip install -q label-studio; exec label-studio start --port {port} --no-browser",
        "workdir": "/content/tools/label_studio",
        "drive_dir": "MyDrive/OmniHub/Tools/Label-Studio",
        "likes": 0,
        "summary_zh": "多模态训练数据标注平台",
        "summary_en": "Multimodal dataset annotation platform",
    },
    {
        "id": "sillytavern",
        "template_id": "custom",
        "name": "SillyTavern",
        "repo_id": "SillyTavern/SillyTavern",
        "repo_url": "https://github.com/SillyTavern/SillyTavern.git",
        "source": "curated",
        "category": "chat",
        "sdk": "node",
        "runnable": True,
        "port": 8000,
        "command": "npm install --no-audit --no-fund && node server.js --port {port}",
        "workdir": "/content/tools/sillytavern",
        "drive_dir": "MyDrive/OmniHub/Tools/SillyTavern",
        "likes": 0,
        "summary_zh": "角色扮演与多模型对话前端",
        "summary_en": "Advanced multi-backend LLM frontend",
    },
]


def _safe_slug(raw: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", str(raw or "").strip()).strip("_").lower()
    return slug[:36] or "custom_tool"


def _infer_category(text: str, tags: Optional[List[str]] = None) -> str:
    blob = (text + " " + " ".join(tags or [])).lower()
    if any(k in blob for k in ("tts", "voice", "audio", "speech", "whisper", "asr", "music", "sovits", "rvc")):
        return "audio"
    if any(k in blob for k in ("image", "video", "flux", "sdxl", "diffusion", "controlnet", "flux", "comfy", "face", "3d")):
        return "image_video"
    if any(k in blob for k in ("chat", "llm", "rag", "agent", "webui", "roleplay", "llama", "qwen")):
        return "chat"
    return "dev"


def _hf_space_to_tool_entry(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    sid = str(item.get("id") or "").strip()
    if "/" not in sid:
        return None
    card = item.get("cardData") if isinstance(item.get("cardData"), dict) else {}
    sdk = str(item.get("sdk") or card.get("sdk") or "gradio").strip().lower()
    app_file = str(card.get("app_file") or "app.py").strip() or "app.py"
    title = str(card.get("title") or sid.split("/")[-1]).strip()
    short_desc = str(card.get("short_description") or "").strip()
    tags = [str(t) for t in (item.get("tags") or []) if isinstance(t, str)]

    slug = _safe_slug(sid)
    if sdk == "gradio":
        port = 7860
        cmd = f"python {app_file}"
        runnable = True
    elif sdk == "streamlit":
        port = 8501
        cmd = f"streamlit run {app_file} --server.port {{port}} --server.address 127.0.0.1 --server.headless true"
        runnable = True
    elif sdk == "static":
        port = 8085
        cmd = "python -m http.server {port} --bind 127.0.0.1"
        runnable = True
    else:
        port = 7860
        cmd = f"python {app_file}"
        runnable = False

    cat = _infer_category(f"{sid} {title} {short_desc}", tags)
    summary = short_desc or f"HuggingFace Space ({sdk})"

    return {
        "id": f"hf_{slug}",
        "template_id": "custom",
        "name": title[:40],
        "repo_id": sid,
        "repo_url": f"https://huggingface.co/spaces/{sid}",
        "source": "hf_space",
        "category": cat,
        "sdk": sdk,
        "runnable": runnable,
        "port": port,
        "command": cmd,
        "workdir": f"/content/tools/{slug}",
        "drive_dir": f"MyDrive/OmniHub/Tools/{slug}",
        "likes": int(item.get("likes") or 0),
        "summary_zh": summary,
        "summary_en": summary,
    }


def _hf_headers(hf_token: str = "") -> Dict[str, str]:
    headers = {"User-Agent": "OmniHub-Windows/2.0", "Accept": "application/json"}
    tok = (hf_token or "").strip()
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    return headers


def inspect_open_tool_source(source: str, hf_token: str = "") -> Optional[Dict[str, Any]]:
    """Inspect a HuggingFace Space URL/ID or GitHub URL and derive launch config."""
    raw = str(source or "").strip()
    if not raw:
        return None

    # 1. HuggingFace Space URL or `spaces/owner/name`
    m_hf = re.search(r"(?:huggingface\.co|hf\.co|hf-mirror\.com)/spaces/([^/\s]+/[^/\s?#]+)", raw, re.IGNORECASE)
    space_id = ""
    if m_hf:
        space_id = m_hf.group(1).removesuffix(".git").strip("/")
    elif raw.lower().startswith("spaces/") and raw.count("/") == 2:
        space_id = raw[7:].strip("/")

    if space_id:
        headers = _hf_headers(hf_token)
        for host in ("https://huggingface.co", "https://hf-mirror.com"):
            try:
                r = requests.get(f"{host}/api/spaces/{space_id}?full=true", headers=headers, timeout=8)
                if r.status_code == 200 and isinstance(r.json(), dict):
                    return _hf_space_to_tool_entry(r.json())
            except Exception:
                continue
        return None

    # 2. GitHub Repository URL
    m_gh = re.search(r"github\.com/([^/\s]+/[^/\s?#]+)", raw, re.IGNORECASE)
    if m_gh:
        repo_id = m_gh.group(1).removesuffix(".git").strip("/")
        gh_headers = {"User-Agent": "OmniHub-Windows/2.0", "Accept": "application/vnd.github+json"}
        try:
            meta_r = requests.get(f"https://api.github.com/repos/{repo_id}", headers=gh_headers, timeout=8)
            meta = meta_r.json() if meta_r.status_code == 200 else {}
            files_r = requests.get(f"https://api.github.com/repos/{repo_id}/contents", headers=gh_headers, timeout=8)
            files = {
                str(f.get("name") or "")
                for f in (files_r.json() if files_r.status_code == 200 and isinstance(files_r.json(), list) else [])
                if isinstance(f, dict)
            }
            name = str(meta.get("name") or repo_id.split("/")[-1]).strip()[:40]
            desc = str(meta.get("description") or "").strip() or f"GitHub · {repo_id}"
            slug = _safe_slug(repo_id)

            port = 7860
            sdk = "python"
            if "launch.py" in files:
                cmd = "python launch.py --listen --port {port}"
            elif "webui.py" in files:
                cmd = "python webui.py --port {port}"
            elif "app.py" in files:
                cmd = "python app.py"
                sdk = "gradio"
            elif "server.py" in files:
                cmd = "python server.py --port {port}"
            elif "main.py" in files:
                cmd = "python main.py --port {port}"
            elif "package.json" in files:
                port = 3000
                sdk = "node"
                cmd = "npm install --no-audit --no-fund && npm start"
            else:
                cmd = "python app.py"

            return {
                "id": f"gh_{slug}",
                "template_id": "custom",
                "name": name,
                "repo_id": repo_id,
                "repo_url": f"https://github.com/{repo_id}.git",
                "source": "github",
                "category": _infer_category(f"{repo_id} {desc}", meta.get("topics") or []),
                "sdk": sdk,
                "runnable": True,
                "port": port,
                "command": cmd,
                "workdir": f"/content/tools/{slug}",
                "drive_dir": f"MyDrive/OmniHub/Tools/{slug}",
                "likes": int(meta.get("stargazers_count") or 0),
                "summary_zh": desc,
                "summary_en": desc,
            }
        except Exception:
            return None

    return None


def search_open_tools(query: str = "", category: str = "all", hf_token: str = "") -> List[Dict[str, Any]]:
    """Search curated open-source tools and HuggingFace Spaces."""
    q = (query or "").strip()
    cat = (category or "all").strip().lower()

    results: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()

    # 0. Direct URL inspection when user pastes a GitHub / HF Space URL
    if "github.com/" in q.lower() or "huggingface.co/spaces/" in q.lower() or q.lower().startswith("spaces/"):
        inspected = inspect_open_tool_source(q, hf_token=hf_token)
        if inspected:
            results.append(inspected)
            seen_ids.add(str(inspected.get("repo_id") or "").lower())

    # 1. Curated tools match
    q_low = q.lower()
    for item in _CURATED_OPEN_TOOLS:
        if cat not in ("all", "curated") and item.get("category") != cat:
            continue
        if q_low and not (
            q_low in item["name"].lower()
            or q_low in item["repo_id"].lower()
            or q_low in item["summary_zh"].lower()
            or q_low in item["summary_en"].lower()
        ):
            continue
        key = item["repo_id"].lower()
        if key not in seen_ids:
            seen_ids.add(key)
            results.append(dict(item))

    if cat == "curated":
        return results

    # 2. Live HuggingFace Spaces query
    cat_search_hint = {
        "chat": "llm chat",
        "image_video": "image generation video",
        "audio": "tts whisper voice",
        "dev": "jupyter code agent",
    }.get(cat, "")
    eff_search = q or cat_search_hint
    sort_param = "likes" if q else "trendingScore"
    search_qs = f"&search={urllib.parse.quote(eff_search)}" if eff_search else ""
    qpath = f"/api/spaces?sort={sort_param}&direction=-1&limit=20&full=true{search_qs}"

    headers = _hf_headers(hf_token)
    raw_arr = None
    for host in ("https://huggingface.co", "https://hf-mirror.com"):
        try:
            resp = requests.get(f"{host}{qpath}", headers=headers, timeout=10)
            if resp.status_code == 200 and isinstance(resp.json(), list):
                raw_arr = resp.json()
                break
        except Exception:
            continue

    hf_entries: List[Dict[str, Any]] = []
    for raw_item in raw_arr or []:
        if not isinstance(raw_item, dict):
            continue
        entry = _hf_space_to_tool_entry(raw_item)
        if not entry:
            continue
        if cat not in ("all", "curated") and entry["category"] != cat and not q:
            continue
        key = entry["repo_id"].lower()
        if key in seen_ids:
            continue
        seen_ids.add(key)
        hf_entries.append(entry)

    # Sort runnable Gradio/Streamlit spaces ahead of unsupported Docker spaces
    hf_entries.sort(key=lambda x: (0 if x.get("runnable") else 1, -int(x.get("likes") or 0)))
    results.extend(hf_entries[:20])
    return results
