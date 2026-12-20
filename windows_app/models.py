"""
Data models, static catalogs, resolution presets, ComfyUI workflow packs,
i18n translation helpers, and path/string utilities for the OmniHub Windows Client
(1:1 parity with macOS, defaulting to Simplified Chinese "zh").
"""
from __future__ import annotations

import os
import re
import sys
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# ─── Core i18n State & Translation Helpers (Default: Simplified Chinese "zh") ─

from windows_app.i18n import (
    SUPPORTED_LANGUAGES,
    get_lang,
    is_en,
    localize_text as _i18n_localize_text,
    normalize_lang,
    set_lang,
    tr,
)


_SHARD_DESC_EXACT: Dict[str, str] = {
    "3D 视频 VAE BF16 (9.7 GB)": "3D Video VAE BF16 (9.7 GB)",
    "32kHz 立体声 VAE BF16 (0.6 GB)": "32kHz Stereo Audio VAE BF16 (0.6 GB)",
    "Unsloth UD-Q4_K_M 主模型 (16.5 GB)": "Unsloth UD-Q4_K_M Main Weights (16.5 GB)",
    "多模态视觉投影器 (0.93 GB)": "Multimodal Vision Projector (0.93 GB)",
    "多模态视觉投影器 (0.82 GB)": "Multimodal Vision Projector (0.82 GB)",
    "Unsloth MTP 多词元投机解码头 (1.31 GB)": "Unsloth MTP Speculative Head (1.31 GB)",
    "Unsloth UD-Q4_K_XL 编程主模型 (13.5 GB)": "Unsloth UD-Q4_K_XL Coding Main Weights (13.5 GB)",
    "Unsloth UD-Q4_K_XL 30B MoE 编程主模型 (16.5 GB)": "Unsloth UD-Q4_K_XL 30B MoE Coding Weights (16.5 GB)",
    "Unsloth Q4_K_M 80B MoE 旗舰编程主模型 (45.2 GB)": "Unsloth Q4_K_M 80B MoE Flagship Coding Weights (45.2 GB)",
    "图像 VAE": "Image VAE",
}

_SHARD_DESC_PREFIXES: List[Tuple[str, str]] = [
    ("DiT 音视频主干 BF16 ", "DiT A/V Backbone BF16 "),
    ("多模态编码器 BF16 ", "Multimodal Encoder BF16 "),
    ("模型文件 ", "Model File "),
    ("权重分片 ", "Model File "),
    ("编码器 ", "Text Encoder "),
]


def localize_shard_desc(desc: Optional[str]) -> Optional[str]:
    if desc is None or get_lang() == "zh" or not desc:
        return desc
    if get_lang() != "en":
        localized = _i18n_localize_text(desc, get_lang())
        if localized != desc:
            return localized
    if desc in _SHARD_DESC_EXACT:
        return _i18n_localize_text(_SHARD_DESC_EXACT[desc], get_lang()) if get_lang() != "en" else _SHARD_DESC_EXACT[desc]
    out = desc
    for zh_p, en_p in _SHARD_DESC_PREFIXES:
        if out.startswith(zh_p):
            return en_p + out[len(zh_p) :]
    return _i18n_localize_text(out, get_lang())


_SERVER_EXACT_MAP: Dict[str, str] = {
    "尚未连接云端 GPU": "Cloud GPU Not Connected",
    "云端 ComfyUI 尚未启动": "Cloud ComfyUI not started",
    "Google Drive 自动软链持久化": "Google Drive Auto-Symlink Persistence",
    "Google Drive 实时软链挂载": "Google Drive Live Symlink Mounted",
    "Google Drive 云盘自动持久化": "Google Drive Cloud Auto-Persistence",
    "实例本地高速存储": "Instance Local High-Speed Storage",
    "尚未启动（支持一键拉起 ComfyUI + Google Drive 自动软链持久化）": (
        "Not started (1-click ComfyUI + Google Drive symlink persistence)"
    ),
    "ComfyUI 已停止（节点、模型与工作流已持久化保存至 Google Drive）": (
        "ComfyUI stopped (nodes, models & workflows persisted to Google Drive)"
    ),
    "正在初始化 ComfyUI 环境与 Google Drive 持久化目录...": (
        "Initializing ComfyUI environment & Google Drive persistence directories..."
    ),
    "正在释放现有常驻模型显存，为 ComfyUI 腾出完整 96GB 空间...": (
        "Releasing co-resident VRAM models to free full 96GB for ComfyUI..."
    ),
    "正在从 Google Drive 恢复历史持久化的 ComfyUI 节点、模型与工作流...": (
        "Restoring persisted ComfyUI custom nodes, models & workflows from Google Drive..."
    ),
    "正在克隆官方最新 ComfyUI 核心引擎...": "Cloning official ComfyUI core engine...",
    "正在安装 ComfyUI 核心依赖（保留当前 G4 Blackwell CUDA PyTorch）...": (
        "Installing ComfyUI core dependencies (preserving CUDA PyTorch)..."
    ),
    "正在恢复已持久化的自定义节点并配置 ComfyUI-Manager...": (
        "Restoring persisted custom nodes & configuring ComfyUI-Manager..."
    ),
    "正在检查并安装已保存自定义节点的 Python 依赖包...": (
        "Checking & installing Python dependencies for custom nodes..."
    ),
    "正在拉起 ComfyUI 节点推理引擎 (端口 8188)...": "Starting ComfyUI node engine (port 8188)...",
    "ComfyUI 内核已就绪，正在建立 Cloudflare 高速全屏画布隧道...": (
        "ComfyUI engine ready, opening Cloudflare fullscreen canvas tunnel..."
    ),
    "正在先从 Google Drive 检查已持久化的历史模型权重...": (
        "Checking persisted model files in Google Drive..."
    ),
    "正在先从 Google Drive 检查已持久化的历史模型文件...": (
        "Checking persisted model files in Google Drive..."
    ),
    "正在将配齐的模型与中文工作流持久化同步至 Google Drive...": (
        "Syncing installed models & workflows to Google Drive..."
    ),
    "正在预装并校验 llama.cpp CUDA 高速推理引擎...": "Verifying llama.cpp CUDA inference engine...",
    "正在映射 MiniMax-H3 BF16 多模态编码器权重 (14 分片)...": (
        "Mapping MiniMax-H3 BF16 multimodal encoder files (14 shards)..."
    ),
    "正在映射 MiniMax-H3 BF16 多模态编码器模型 (14 分片)...": (
        "Mapping MiniMax-H3 BF16 multimodal encoder files (14 shards)..."
    ),
    "正在映射 MiniMax-H3 BF16 33B DiT 主干权重 (13 分片)...": (
        "Mapping MiniMax-H3 BF16 33B DiT backbone files (13 shards)..."
    ),
    "正在映射 MiniMax-H3 BF16 33B DiT 主干模型 (13 分片)...": (
        "Mapping MiniMax-H3 BF16 33B DiT backbone files (13 shards)..."
    ),
    "正在映射 3D 视频 VAE 与 32kHz 立体声 VAE 权重...": (
        "Mapping 3D Video VAE & 32kHz Stereo Audio VAE..."
    ),
    "正在映射 3D 视频 VAE 与 32kHz 立体声 VAE 模型...": (
        "Mapping 3D Video VAE & 32kHz Stereo Audio VAE..."
    ),
    "正在构建 MiniMax-H3 BF16 原生 GPU 计算图与 Processor...": (
        "Building MiniMax-H3 native BF16 GPU graph & Processor..."
    ),
    "正在映射 Qwen-Image-2.1 权重并构建 GPU 管线...": "Mapping Qwen-Image-2.1 model files & building GPU pipeline...",
    "正在映射 Qwen-Image-2.1 模型并构建 GPU 管线...": "Mapping Qwen-Image-2.1 model files & building GPU pipeline...",
    "正在映射 Z-Image-Turbo 权重并构建 8 步极速生图管线...": (
        "Mapping Z-Image-Turbo model files & building 8-step turbo pipeline..."
    ),
    "正在映射 Z-Image-Turbo 模型并构建 8 步极速生图管线...": (
        "Mapping Z-Image-Turbo model files & building 8-step turbo pipeline..."
    ),
    "正在预热 Qwen3.8-27B-UD-Q4_K_M.gguf 与 mmproj 视觉权重...": (
        "Warming up Qwen3.8-27B-UD-Q4_K_M.gguf & mmproj vision module..."
    ),
    "正在预热 Qwen3.8-27B-UD-Q4_K_M.gguf 与 mmproj 视觉模块...": (
        "Warming up Qwen3.8-27B-UD-Q4_K_M.gguf & mmproj vision module..."
    ),
    "正在自动补齐 Unsloth MTP 投机解码加速头 (1.31 GB)...": (
        "Fetching Unsloth MTP speculative decoding head (1.31 GB)..."
    ),
    "正在检查账号下已有的 Colab 实例...": "Checking existing Colab runtimes on your account...",
    "旧实例已失效或正在销毁，正在自动清理并重新分配新实例...": (
        "Previous runtime expired; cleaning up and allocating a fresh runtime..."
    ),
    "容器仍在初始化，继续尝试连接内核...": "Container still initializing, retrying kernel connection...",
    "正在上传最新多模型开源服务端代码 (app.py)...": "Uploading multi-model server engine (app.py)...",
    "正在云端配置 Google Drive 持久化、多模型引擎并启动隧道 (约需 40~90 秒)...": (
        "Configuring Google Drive persistence, engines & tunnel (~40-90s)..."
    ),
    "尚未授权登录 Google 账号，请先点击「绑定账号」": "Google account not authorized. Please click Bind first.",
    "已释放全部云端实例": "All cloud runtimes released",
    "已释放全部云端实例。": "All cloud runtimes released.",
}

_SERVER_REGEX_RULES: List[Tuple[re.Pattern[str], object]] = [
    (
        re.compile(r"^已无缝接管在线 ComfyUI 画布（(.+?)）$"),
        lambda m: f"Reconnected to active ComfyUI canvas ({localize_server_text(m.group(1))})",
    ),
    (
        re.compile(r"^ComfyUI 进程已退出 \(code=([^)]+)\)，可点击重新启动$"),
        r"ComfyUI process exited (code=\1). Click to restart.",
    ),
    (
        re.compile(r"^正在建立 (.+?) 目录软链 \(models / workflows / output\)\.\.\.$"),
        lambda m: f"Linking {localize_server_text(m.group(1))} directories (models / workflows / output)...",
    ),
    (
        re.compile(r"^正在 8 线程极速下载 (.+?) 至 (.+?)\.\.\.$"),
        r"8-thread downloading \1 to \2...",
    ),
    (
        re.compile(r"^正在下载 (.+?) 至 (.+?)\.\.\.$"),
        r"Downloading \1 to \2...",
    ),
    (
        re.compile(r"^正在准备配齐「(.+?)」（共 (\d+) 个官方(?:权重|模型文件)）\.\.\.$"),
        r'Preparing workflow pack "\1" (\2 official files)...',
    ),
    (
        re.compile(r"^正在生成「(.+?)」全中文三步傻瓜注释工作流\.\.\.$"),
        r'Generating guided workflow templates for "\1"...',
    ),
    (
        re.compile(r"^正在为 (.+?) 启动 8 路并发 HTTP Range 极速下载通道\.\.\.$"),
        r"Starting 8-thread HTTP Range downloader for \1...",
    ),
    (
        re.compile(r"^\[(\d+/\d+)\] (.+?) 已就绪 \((.+?)\)，跳过下载$"),
        r"[\1] \2 ready (\3), skipping",
    ),
    (
        re.compile(r"^\[(\d+/\d+)\] 正在 8 线程并发下载 (.+?) \((.+?)\)\.\.\.$"),
        lambda m: f"[{m.group(1)}] 8-thread downloading {m.group(2)} ({localize_shard_desc(m.group(3))})...",
    ),
    (
        re.compile(r"^正在获取 (.+?) 的分词器与 Processor 配置文件\.\.\.$"),
        r"Fetching tokenizer & processor configs for \1...",
    ),
    (
        re.compile(r"^正在评估显存余量并(?:装载|加载) (.+?) (?:至|到) GPU\.\.\.$"),
        r"Checking free VRAM and loading \1 onto GPU...",
    ),
    (
        re.compile(r"^\[显存常驻加速\] 正在将子模块 (.+?) 预热锁入 GPU 显存\.\.\.$"),
        r"[VRAM Pinning] Locking submodule \1 into GPU VRAM...",
    ),
    (
        re.compile(r"^正在向 Google Colab 申请分配 (.+?) 实例\.\.\.$"),
        r"Requesting Google Colab \1 runtime...",
    ),
    (
        re.compile(r"^成功分配 (.+?) 云端虚拟机！正在等待容器内核就绪\.\.\.$"),
        r"Allocated \1 cloud VM! Waiting for kernel startup...",
    ),
    (
        re.compile(r"^当前已分配实例型号为 \[(.+?)\]，正在释放并切换为您选择的 \[(.+?)\]\.\.\.$"),
        r"Current runtime is [\1], releasing and switching to [\2]...",
    ),
    (
        re.compile(r"^正在检查已有实例 \[(.+?)\] \((.+?)\) 连通性\.\.\.$"),
        r"Checking connectivity of existing runtime [\1] (\2)...",
    ),
    (
        re.compile(r"^启动超时，日志尾部:\s*(.*)$"),
        r"Startup timed out. Recent logs: \1",
    ),
]


def localize_server_text(text: str) -> str:
    """Translate backend / bridge status strings into the active language (7 languages supported)."""
    if not text or get_lang() == "zh":
        return text
    code = get_lang()
    stripped = text.strip()
    if code != "en":
        localized = _i18n_localize_text(text, code)
        if localized != text:
            return localized
    if stripped in _SERVER_EXACT_MAP:
        return _SERVER_EXACT_MAP[stripped]
    for pattern, repl in _SERVER_REGEX_RULES:
        if pattern.search(stripped):
            return pattern.sub(repl, stripped)  # type: ignore[arg-type]
    out = _i18n_localize_text(stripped, code)
    if out != stripped:
        return out
    for zh_p, en_p in _SHARD_DESC_PREFIXES:
        if zh_p in out:
            out = out.replace(zh_p, en_p)
    for zh_exact, en_exact in _SHARD_DESC_EXACT.items():
        if zh_exact in out:
            out = out.replace(zh_exact, en_exact)
    return out


# ─── Data Models & Dynamic Bilingual Catalogs ────────────────────────────────


class ModelModality(str, Enum):
    VIDEO_AUDIO = "video_audio"
    VIDEO = "video"
    IMAGE = "image"
    AUDIO = "audio"
    LLM_VLM = "llm_vlm"
    COMFY_UI = "comfyui"


@dataclass(frozen=True)
class TaskModeItem:
    id: str
    title_zh: str
    title_en: str
    subtitle_zh: str
    subtitle_en: str
    icon: str

    @property
    def title(self) -> str:
        return tr(self.title_zh, self.title_en)

    @property
    def subtitle(self) -> str:
        return tr(self.subtitle_zh, self.subtitle_en)


class ModelFileItem:
    def __init__(
        self,
        name: str,
        desc: Optional[str] = None,
        exists: bool = False,
        size_gb: float = 0.0,
        desc_en: Optional[str] = None,
    ) -> None:
        self.name: str = name
        self._desc_zh: Optional[str] = desc
        self._desc_en: Optional[str] = desc_en
        self.exists: bool = exists
        self.size_gb: float = size_gb

    @property
    def desc(self) -> Optional[str]:
        if is_en():
            return self._desc_en if self._desc_en else localize_shard_desc(self._desc_zh)
        return self._desc_zh

    def clone(self) -> "ModelFileItem":
        return ModelFileItem(
            name=self.name,
            desc=self._desc_zh,
            exists=self.exists,
            size_gb=self.size_gb,
            desc_en=self._desc_en,
        )

    @classmethod
    def from_dict(cls, d: dict) -> "ModelFileItem":
        return cls(
            name=str(d.get("name", "")),
            desc=d.get("desc"),
            exists=bool(d.get("exists", False)),
            size_gb=float(d.get("size_gb", 0.0) or 0.0),
        )


@dataclass
class OpenModelSpec:
    id: str
    name_zh: str
    name_en: str
    repo_id: str
    badge_zh: str
    badge_en: str
    summary_zh: str
    summary_en: str
    approx_size_gb: float
    icon: str
    modality: ModelModality
    default_steps: int
    modes: List[TaskModeItem]
    default_files: List[ModelFileItem]
    include_pattern: str = ""
    is_custom: bool = False
    category_tag: str = "other"  # "coding" | "llm" | "image_video" | "comfy" | "other"
    default_ctx_k: int = 32
    min_ctx_k: int = 4
    max_ctx_k: int = 256
    supports_vision: bool = True
    supports_thinking: bool = True
    source_channel: str = ""

    @property
    def name(self) -> str:
        return tr(self.name_zh, self.name_en)

    @property
    def badge(self) -> str:
        return tr(self.badge_zh, self.badge_en)

    @property
    def summary(self) -> str:
        return tr(self.summary_zh, self.summary_en)

    @classmethod
    def from_custom_dict(cls, d: dict) -> "OpenModelSpec":
        mod_raw = str(d.get("modality") or "llm_vlm")
        if mod_raw == "video_audio":
            mod = ModelModality.VIDEO_AUDIO
            icon = "film.stack"
            steps = 35
            modes = [
                TaskModeItem(
                    id="fl2va",
                    title_zh="帧",
                    title_en="Frames",
                    subtitle_zh="直接输入文字文生音视频，或从素材库/本地选首帧、尾帧生成过渡视频",
                    subtitle_en="Text-to-video directly, or pick start/end frames for guided transitions",
                    icon="frames",
                ),
                TaskModeItem(
                    id="ref2va",
                    title_zh="素材",
                    title_en="Ingredients",
                    subtitle_zh="从素材库挑选角色、场景图片或参考视频添加到提示词生成视频（需阶段 2 Ref2VA 引擎）",
                    subtitle_en="Add character/scene images or reference videos from library to guide generation",
                    icon="ingredients",
                ),
            ]
        elif mod_raw == "image":
            mod = ModelModality.IMAGE
            icon = "sparkles.rectangle.stack"
            steps = 20
            modes = [
                TaskModeItem(
                    id="t2i",
                    title_zh="高清文生图",
                    title_en="HD Text-to-Image",
                    subtitle_zh="自定义 HuggingFace 图像生成管线",
                    subtitle_en="Custom HuggingFace image generation pipeline",
                    icon="photo.artframe",
                ),
                TaskModeItem(
                    id="i2i_edit",
                    title_zh="图生图风格重绘",
                    title_en="Image-to-Image Restyle",
                    subtitle_zh="上传参考底图并调节重绘幅度，保留构图生成全新细节",
                    subtitle_en="Upload a reference image and adjust denoising strength to restyle",
                    icon="wand.and.rays",
                ),
            ]
        elif mod_raw == "audio":
            mod = ModelModality.AUDIO
            icon = "waveform"
            arch_low = str(d.get("pipeline_arch") or "").lower()
            repo_low = str(d.get("repo_id") or "").lower()
            if "clone" in arch_low or "chatterbox" in arch_low or "chatterbox" in repo_low or (
                "qwen3-tts" in repo_low and "base" in repo_low
            ):
                steps = 20
                modes = [
                    TaskModeItem(
                        id="tts_clone",
                        title_zh="音色克隆配音",
                        title_en="Voice Clone TTS",
                        subtitle_zh="上传或选取 3~15 秒参考音频，克隆目标音色进行配音合成",
                        subtitle_en="Clone a voice from a 3-15s reference audio clip",
                        icon="waveform",
                    ),
                ]
            elif "tts" in arch_low or any(k in repo_low for k in ("qwen3-tts", "cosyvoice", "indextts", "parler-tts", "kokoro", "bark")):
                steps = 20
                modes = [
                    TaskModeItem(
                        id="tts_custom",
                        title_zh="人声配音合成",
                        title_en="Voice Synthesis",
                        subtitle_zh="输入文案与语气要求生成自然语音配音",
                        subtitle_en="Synthesize natural speech from text and style instructions",
                        icon="waveform",
                    ),
                ]
            elif "acestep" in arch_low or "music" in repo_low:
                steps = 8 if "turbo" in repo_low else 27
                modes = [
                    TaskModeItem(
                        id="t2m",
                        title_zh="音乐与歌曲生成",
                        title_en="Music & Song",
                        subtitle_zh="输入曲风描述与可选歌词分段，生成立体声音乐或配乐",
                        subtitle_en="Generate stereo music or songs from style prompt and optional lyrics",
                        icon="music",
                    ),
                ]
            elif "mmaudio" in arch_low or "mmaudio" in repo_low:
                steps = 25
                modes = [
                    TaskModeItem(
                        id="t2a",
                        title_zh="文字生成音效",
                        title_en="Text-to-SFX",
                        subtitle_zh="用自然语言描述环境声音或动作拟音",
                        subtitle_en="Describe ambient audio or sound effects with text",
                        icon="waveform",
                    ),
                    TaskModeItem(
                        id="v2a",
                        title_zh="视频画面配音",
                        title_en="Video-to-SFX",
                        subtitle_zh="选择项目视频自动匹配贴合画面的同步音效",
                        subtitle_en="Select a video to synthesize synchronized sound effects",
                        icon="film",
                    ),
                ]
            else:
                steps = 25
                modes = [
                    TaskModeItem(
                        id="t2a",
                        title_zh="音频生成",
                        title_en="Audio Generation",
                        subtitle_zh="自定义 HuggingFace 音频/音效/配乐生成管线",
                        subtitle_en="Custom HuggingFace audio generation pipeline",
                        icon="waveform",
                    ),
                ]
        else:
            mod = ModelModality.LLM_VLM
            icon = "shippingbox.fill"
            steps = 20
            modes = [
                TaskModeItem(
                    id="chat",
                    title_zh="深度推理对话",
                    title_en="Deep Reasoning Chat",
                    subtitle_zh="自定义 HuggingFace 模型对话、长思维链推理与代码创作",
                    subtitle_en="Custom HuggingFace model chat, CoT reasoning & coding",
                    icon="bubble.left.and.bubble.right",
                ),
                TaskModeItem(
                    id="vlm",
                    title_zh="图像视觉理解",
                    title_en="Vision Understanding",
                    subtitle_zh="拖入图片进行画面解析、OCR 识别或反推提示词",
                    subtitle_en="Drop images for scene analysis, OCR, or prompt reverse-engineering",
                    icon="eye",
                ),
                TaskModeItem(
                    id="api",
                    title_zh="API 协议网关",
                    title_en="API Protocol Gateway",
                    subtitle_zh="提供 OpenAI (/v1) 与 Anthropic (/v1/messages) 双协议公网接口",
                    subtitle_en="Public dual-protocol gateway compatible with OpenAI (/v1) & Anthropic (/v1/messages)",
                    icon="network",
                ),
            ]
        repo_id = str(d.get("repo_id") or "")
        name = str(d.get("name") or repo_id.split("/")[-1] or "Custom Model")
        size_gb = float(d.get("approx_size_gb") or 0.0)
        arch = str(d.get("pipeline_arch") or "gguf").upper()
        inc = str(d.get("include_pattern") or "")
        badge_zh = f"自定义 {arch} · {size_gb:.1f} GB" if size_gb > 0 else f"自定义 HF · {arch}"
        badge_en = f"Custom {arch} · {size_gb:.1f} GB" if size_gb > 0 else f"Custom HF · {arch}"
        pat_desc = f" ({inc})" if inc else ""
        summary_zh = str(d.get("category") or f"自定义 HuggingFace 仓库 {repo_id}{pat_desc}")
        summary_en = f"Custom HuggingFace repo {repo_id}{pat_desc}"
        low_repo = repo_id.lower()
        if mod == ModelModality.COMFY_UI:
            cat_tag = "comfy"
        elif mod == ModelModality.AUDIO:
            cat_tag = "audio"
        elif mod in (ModelModality.VIDEO_AUDIO, ModelModality.VIDEO, ModelModality.IMAGE):
            cat_tag = "image_video"
        elif any(k in low_repo for k in ("coder", "devstral", "codestral", "deepseek-coder", "starcoder")):
            cat_tag = "coding"
        else:
            cat_tag = "llm"
        raw_ctx = int(d.get("context_length") or 0)
        inferred_max_k = max(4, min(256, raw_ctx // 1024)) if raw_ctx >= 4096 else 256
        min_k = max(4, min(64, int(d.get("min_ctx_k") or 4)))
        max_k = max(min_k, min(256, int(d.get("max_ctx_k") or inferred_max_k)))
        def_k = int(d.get("default_ctx_k") or (64 if cat_tag == "coding" else 32))
        def_k = max(min_k, min(max_k, def_k))
        return cls(
            id=str(d.get("id") or f"custom_{uuid.uuid4().hex[:8]}"),
            name_zh=name,
            name_en=name,
            repo_id=repo_id,
            badge_zh=badge_zh,
            badge_en=badge_en,
            summary_zh=summary_zh,
            summary_en=summary_en,
            approx_size_gb=size_gb,
            icon=icon,
            modality=mod,
            default_steps=steps,
            modes=modes,
            default_files=[],
            include_pattern=inc,
            is_custom=True,
            category_tag=cat_tag,
            default_ctx_k=def_k,
            min_ctx_k=min_k,
            max_ctx_k=max_k,
            supports_vision=("mmproj" in inc.lower() or "vl" in low_repo or "3.8" in low_repo),
            supports_thinking=(cat_tag != "coding"),
            source_channel=str(d.get("source_channel") or infer_source_channel(repo_id, is_custom=True)),
        )


def infer_source_channel(repo_id: str, is_custom: bool = False) -> str:
    """Infer user-facing official/community release channel label from repo_id."""
    low = (repo_id or "").strip().lower()
    org = (repo_id.split("/")[0] if "/" in repo_id else "").strip()
    if low.startswith("minimaxai/"):
        return "MiniMax 官方"
    if low.startswith("qwen/"):
        return "Qwen 官方"
    if low.startswith("tongyi-mai/"):
        return "Tongyi-MAI 官方"
    if low.startswith("comfyanonymous/"):
        return "ComfyUI 官方"
    if low.startswith("unsloth/"):
        if "mistral" in low or "devstral" in low:
            return "Mistral / Unsloth"
        return "Unsloth / HuggingFace"
    if low.startswith("deepseek-ai/"):
        return "DeepSeek 官方"
    if low.startswith("black-forest-labs/"):
        return "Black Forest Labs 官方"
    if low.startswith("wan-ai/"):
        return "Wan-AI 官方"
    if low.startswith("google/"):
        return "Google 官方"
    if low.startswith("meta-llama/"):
        return "Meta 官方"
    if low.startswith("zai-org/") or low.startswith("thudm/"):
        return "智谱 GLM 官方"
    if org:
        return f"HuggingFace · {org}" if is_custom else org
    return "HuggingFace 自定义" if is_custom else "官方精选"


_COLAB_GPU_TIERS: List[Tuple[str, str, float]] = [
    ("T4", "T4 16G", 15.0),
    ("L4", "L4 24G", 22.5),
    ("A100_40", "A100 40G", 39.0),
    ("A100_80", "A100/H100 80G", 78.0),
    ("G4", "G4 96G", 94.0),
]


def evaluate_colab_gpu_compatibility(
    approx_size_gb: float,
    modality: str,
    model_id: str = "",
    repo_id: str = "",
    is_gguf: bool = False,
) -> Dict[str, Any]:
    """Evaluate compatibility and recommended Colab GPUs (T4/L4/A100/H100/G4) for a model."""
    mid = (model_id or "").strip().lower()
    mod = (modality or "").strip().lower()
    rlow = (repo_id or "").strip().lower()
    size = max(0.0, float(approx_size_gb or 0.0))

    if mod == "comfyui" or mid == "comfyui_studio":
        matrix = [
            {"gpu": "T4 16G", "tier": "T4", "status": "tight"},
            {"gpu": "L4 24G", "tier": "L4", "status": "recommended"},
            {"gpu": "A100 40G", "tier": "A100", "status": "recommended"},
            {"gpu": "A100/H100 80G", "tier": "H100", "status": "recommended"},
            {"gpu": "G4 96G", "tier": "G4", "status": "recommended"},
        ]
        return {
            "min_vram_gb": 12.0,
            "recommended_gpus": ["L4", "A100", "H100", "G4"],
            "gpu_advice_zh": "L4 / A100 / H100 / G4 均可流畅运行节点工作流；T4 适合轻量生图",
            "gpu_advice_en": "Smooth on L4/A100/H100/G4; T4 fits lightweight image graphs",
            "gpu_matrix": matrix,
        }

    if mid in ("minimax_h3", "minimax_h3_ref2va", "minimax_h3_image") or "minimax-h3" in rlow:
        matrix = [
            {"gpu": "T4 16G", "tier": "T4", "status": "incompatible"},
            {"gpu": "L4 24G", "tier": "L4", "status": "incompatible"},
            {"gpu": "A100 40G", "tier": "A100", "status": "tight"},
            {"gpu": "A100/H100 80G", "tier": "H100", "status": "recommended"},
            {"gpu": "G4 96G", "tier": "G4", "status": "recommended"},
        ]
        return {
            "min_vram_gb": 40.0,
            "recommended_gpus": ["A100", "H100", "G4"],
            "gpu_advice_zh": "推荐 A100 80G / H100 / G4 (开启分层显存轮换，A100 40G 偏紧)",
            "gpu_advice_en": "Best on A100 80G / H100 / G4 (A100 40G is tight)",
            "gpu_matrix": matrix,
        }

    if mid == "qwen38_27b":
        matrix = [
            {"gpu": "T4 16G", "tier": "T4", "status": "incompatible"},
            {"gpu": "L4 24G", "tier": "L4", "status": "incompatible"},
            {"gpu": "A100 40G", "tier": "A100", "status": "incompatible"},
            {"gpu": "A100/H100 80G", "tier": "H100", "status": "compatible"},
            {"gpu": "G4 96G", "tier": "G4", "status": "compatible"},
        ]
        return {
            "min_vram_gb": 52.0,
            "recommended_gpus": ["A100", "H100", "G4"],
            "gpu_advice_zh": "BF16 原生需 ≥52G 显存 (仅 A100 80G/H100/G4)；AI 编程建议优先用 GGUF 或 Coder MoE",
            "gpu_advice_en": "Native BF16 needs >=52G VRAM (A100 80G/H100/G4); prefer GGUF or Coder MoE for coding",
            "gpu_matrix": matrix,
        }

    if mid in ("qwen_image_21", "z_image_turbo") or mod == "image":
        need_gb = 24.0 if size <= 0 else (24.0 if size <= 36.0 else min(78.0, round(size * 0.78, 1)))
    elif mod == "audio":
        need_gb = 6.0 if size <= 0 else round(size + 1.8, 1)
    elif size <= 0:
        return {
            "min_vram_gb": 0.0,
            "recommended_gpus": ["L4", "A100", "H100", "G4"],
            "gpu_advice_zh": "显存待下载探测（GGUF/中等模型通常适配 L4 起步，大模型建议 A100/G4）",
            "gpu_advice_en": "VRAM TBD on probe (L4+ for quantized/medium, A100/G4 for large models)",
            "gpu_matrix": [
                {"gpu": "T4 16G", "tier": "T4", "status": "tight"},
                {"gpu": "L4 24G", "tier": "L4", "status": "compatible"},
                {"gpu": "A100 40G", "tier": "A100", "status": "compatible"},
                {"gpu": "A100/H100 80G", "tier": "H100", "status": "recommended"},
                {"gpu": "G4 96G", "tier": "G4", "status": "recommended"},
            ],
        }
    else:
        overhead = 2.2 if (is_gguf or "gguf" in mid or "gguf" in rlow) else 3.0
        need_gb = round(size + overhead, 1)

    matrix: List[Dict[str, str]] = []
    rec_tiers: List[str] = []
    first_fit_idx: Optional[int] = None
    for idx, (code, label, cap_gb) in enumerate(_COLAB_GPU_TIERS):
        tier_key = "A100" if code == "A100_40" else ("H100" if code == "A100_80" else code)
        if cap_gb >= need_gb:
            if first_fit_idx is None:
                first_fit_idx = idx
            status = "recommended" if (idx - first_fit_idx <= 1 or cap_gb >= need_gb + 12.0) else "compatible"
            if status == "recommended" and tier_key not in rec_tiers:
                rec_tiers.append(tier_key)
                if code == "A100_80" and "A100" not in rec_tiers:
                    rec_tiers.append("A100")
        elif cap_gb >= need_gb - 2.5:
            status = "tight"
        else:
            status = "incompatible"
        matrix.append({"gpu": label, "tier": tier_key, "status": status})

    if not rec_tiers:
        for m in matrix:
            if m["status"] in ("compatible", "tight") and m["tier"] not in rec_tiers:
                rec_tiers.append(m["tier"])

    best_label = next((m["gpu"] for m in matrix if m["status"] == "recommended"), None) or next(
        (m["gpu"] for m in matrix if m["status"] in ("compatible", "tight")), "A100/G4"
    )
    if need_gb <= 14.5:
        adv_zh = f"约需 {need_gb:.0f}G 显存 · T4 / L4 起步全卡流畅"
        adv_en = f"~{need_gb:.0f}G VRAM · Smooth from T4/L4 up"
    elif need_gb <= 22.5:
        adv_zh = f"约需 {need_gb:.0f}G 显存 · 推荐 L4 24G / A100 / G4"
        adv_en = f"~{need_gb:.0f}G VRAM · Best on L4 24G / A100 / G4"
    elif need_gb <= 39.0:
        adv_zh = f"约需 {need_gb:.0f}G 显存 · 推荐 A100 / H100 / G4"
        adv_en = f"~{need_gb:.0f}G VRAM · Best on A100 / H100 / G4"
    elif need_gb <= 78.0:
        adv_zh = f"约需 {need_gb:.0f}G 显存 · 推荐 {best_label} / G4 96G"
        adv_en = f"~{need_gb:.0f}G VRAM · Best on {best_label} / G4 96G"
    else:
        adv_zh = f"约需 {need_gb:.0f}G 显存 · 推荐 G4 96G (或启用 CPU 卸载)"
        adv_en = f"~{need_gb:.0f}G VRAM · Best on G4 96G (or CPU offload)"

    return {
        "min_vram_gb": need_gb,
        "recommended_gpus": rec_tiers,
        "gpu_advice_zh": adv_zh,
        "gpu_advice_en": adv_en,
        "gpu_matrix": matrix,
    }


@dataclass(frozen=True)
class ResolutionOption:
    id: str
    label_zh: str
    label_en: str
    width: int
    height: int

    @property
    def label(self) -> str:
        return tr(self.label_zh, self.label_en)


@dataclass(frozen=True)
class PresetTemplate:
    modality: ModelModality
    title_zh: str
    title_en: str
    visual_zh: str
    visual_en: str = ""
    soundscape: str = ""
    music: str = ""

    @property
    def title(self) -> str:
        return tr(self.title_zh, self.title_en)

    @property
    def visual(self) -> str:
        return tr(self.visual_zh, self.visual_en or self.visual_zh)


@dataclass
class LoadedModelSummary:
    id: str
    name: str
    mode: Optional[str] = None
    vram_gb: Optional[float] = None
    context_length: Optional[int] = None

    @classmethod
    def from_dict(cls, d: dict) -> "LoadedModelSummary":
        raw_id = str(d.get("id", ""))
        raw_name = strip_emoji(str(d.get("name", "")))
        if raw_id in MODEL_SPEC_MAP:
            raw_name = MODEL_SPEC_MAP[raw_id].name
        return cls(
            id=raw_id,
            name=raw_name,
            mode=strip_emoji(str(d["mode"])) if d.get("mode") else None,
            vram_gb=float(d["vram_gb"]) if d.get("vram_gb") is not None else None,
            context_length=int(d["context_length"]) if d.get("context_length") is not None else None,
        )


@dataclass
class ComfyOutputMediaItem:
    rel_path: str
    filename: str
    media_type: str = "video"
    size_mb: float = 0.0
    mtime: int = 0

    @classmethod
    def from_dict(cls, d: dict) -> "ComfyOutputMediaItem":
        return cls(
            rel_path=str(d.get("rel_path", "")),
            filename=str(d.get("filename", "")),
            media_type=str(d.get("media_type") or "video"),
            size_mb=float(d.get("size_mb") or 0.0),
            mtime=int(d.get("mtime") or 0),
        )


_COMFY_PACK_I18N: Dict[str, Tuple[str, str, str, str, str, str]] = {
    "wan22_i2v_flf2v": (
        "万相 Wan2.2 14B · 图生视频 + 首尾帧双工作流",
        "Wan2.2 14B · Image-to-Video + First/Last Frame Dual Workflows",
        "新手首选 · 4步极速",
        "Beginner Pick · 4-Step Fast",
        "含「单图动起来」与「首尾双图丝滑过渡」2 套中文画布，G4 约 25 秒出片，纯官方内置节点零红框报错",
        "Includes Single-Image I2V & First/Last-Frame Smooth Transition workflows (~25s on G4, pure built-in nodes, zero missing-node errors)",
    ),
    "minimax_h3_i2v_flf2v": (
        "MiniMax-H3 Turbo · 图生有声视频 + 首尾帧双工作流",
        "MiniMax-H3 Turbo · Audio-Video I2V + First/Last Frame Workflows",
        "自带立体声音效 · 8步加速",
        "Synced Stereo Audio · 8-Step",
        "含「单图生有声视频」与「首尾双图有声过渡」2 套极简画布，一次生成高清动态画面 + 同步环境音效/配乐/对白",
        "Includes Single-Image & First/Last-Frame Audio-Video workflows generating HD motion with synced ambient SFX, music & dialogue",
    ),
    "ltx23_flf2v": (
        "LTX-2.3 (22B) · 首尾帧电影级运镜有声工作流",
        "LTX-2.3 (22B) · Cinematic First/Last-Frame Camera Control + Audio",
        "电影推拉摇移 · 仅 2 个模型文件",
        "Cinematic Camera · Only 2 Files",
        "专为首尾关键帧大幅度镜头运动优化（如高空俯拍平滑推镜至低角度特写 + 自动合成配乐音轨）",
        "Optimized for dramatic camera motion between keyframes (e.g., aerial crane dive to low-angle close-up with synced soundtrack)",
    ),
    "hunyuan15_i2v_1080p": (
        "混元 HunyuanVideo 1.5 · 单图直出 1080P 超分工作流",
        "HunyuanVideo 1.5 · Single-Image Direct 1080P Super-Res Workflow",
        "720P + 1080P 双路超清",
        "720P + 1080P Dual Output",
        "已默认激活潜空间超分管线，传 1 张图一键自动渲染 720P 原片与 1920×1080 超高清成片",
        "Latent super-resolution pipeline enabled by default — upload 1 image to render both 720P base and crisp 1920×1080 HD video",
    ),
}


@dataclass
class ComfyPresetPackItem:
    id: str
    _title: str
    _badge: str
    _scenario: str
    approx_size_gb: float
    workflows: List[str]
    installed_models: int = 0
    total_models: int = 0
    workflows_installed: bool = False
    ready: bool = False

    @property
    def title(self) -> str:
        entry = _COMFY_PACK_I18N.get(self.id)
        if entry:
            return tr(entry[0], entry[1])
        return localize_server_text(self._title)

    @property
    def badge(self) -> str:
        entry = _COMFY_PACK_I18N.get(self.id)
        if entry:
            return tr(entry[2], entry[3])
        return localize_server_text(self._badge)

    @property
    def scenario(self) -> str:
        entry = _COMFY_PACK_I18N.get(self.id)
        if entry:
            return tr(entry[4], entry[5])
        return localize_server_text(self._scenario)

    @property
    def is_primary_recommended(self) -> bool:
        return self.id == "wan22_i2v_flf2v"

    @classmethod
    def from_dict(cls, d: dict) -> "ComfyPresetPackItem":
        return cls(
            id=str(d.get("id", "")),
            _title=str(d.get("title", "")),
            _badge=str(d.get("badge", "")),
            _scenario=str(d.get("scenario", "")),
            approx_size_gb=float(d.get("approx_size_gb") or 0.0),
            workflows=list(d.get("workflows") or []),
            installed_models=int(d.get("installed_models") or 0),
            total_models=int(d.get("total_models") or 0),
            workflows_installed=bool(d.get("workflows_installed", False)),
            ready=bool(d.get("ready", False)),
        )


@dataclass
class LocalMediaItem:
    path: Path
    filename: str
    is_image: bool
    created_ts: float
    is_audio: bool = False
    elapsed_seconds: Optional[float] = None
    size_mb: float = 0.0
    category: str = "none"  # "none" | "character" | "scene"
    is_uploaded: bool = False
    collections: List[str] = field(default_factory=list)
    project_id: str = "proj_default"


@dataclass
class TrashMediaItem:
    trash_id: str
    filename: str
    path: Path
    original_dir: str
    is_image: bool
    deleted_ts: float
    is_audio: bool = False
    elapsed_seconds: Optional[float] = None
    size_mb: float = 0.0


@dataclass
class ChatTurnItem:
    role: str  # "user" | "assistant"
    content: str
    thinking: str = ""
    has_image: bool = False
    turn_id: str = field(default_factory=lambda: str(uuid.uuid4()))


# ─── Static Catalogs (1:1 Parity with macOS OmniHubStudio.swift) ────────────

OPEN_MODEL_CATALOG: List[OpenModelSpec] = [
    OpenModelSpec(
        id="minimax_h3",
        name_zh="MiniMax-H3 (33B)",
        name_en="MiniMax-H3 (33B)",
        repo_id="MiniMaxAI/MiniMax-H3",
        badge_zh="BF16 原生 · 134 GB",
        badge_en="Native BF16 · 134 GB",
        summary_zh="全模态 BF16 原生满血精度同步生成高清视频与 32kHz 立体声音效、人声对白及配乐",
        summary_en="Full-modality native BF16 generation of HD video with synced 32kHz stereo SFX, dialogue & music",
        approx_size_gb=134.1,
        icon="film.stack",
        modality=ModelModality.VIDEO_AUDIO,
        default_steps=35,
        category_tag="image_video",
        modes=[
            TaskModeItem(
                id="fl2va",
                title_zh="帧",
                title_en="Frames",
                subtitle_zh="直接输入文字文生音视频，或从素材库/本地选首帧、尾帧生成过渡视频",
                subtitle_en="Text-to-video directly, or pick start/end frames for guided transitions",
                icon="frames",
            ),
            TaskModeItem(
                id="ref2va",
                title_zh="素材",
                title_en="Ingredients",
                subtitle_zh="从素材库挑选角色、场景图片或参考视频添加到提示词生成视频（需阶段 2 Ref2VA 引擎）",
                subtitle_en="Add character/scene images or reference videos from library to guide generation",
                icon="ingredients",
            ),
        ],
        default_files=(
            [
                ModelFileItem(
                    name=f"FL2VA/transformer/model-{i:05d}-of-00013.safetensors",
                    desc=f"DiT 音视频主干 BF16 {i}/13",
                    desc_en=f"DiT A/V Backbone BF16 {i}/13",
                )
                for i in range(1, 14)
            ]
            + [
                ModelFileItem(
                    name=f"FL2VA/text_encoder/model-{i:05d}-of-00014.safetensors",
                    desc=f"多模态编码器 BF16 {i}/14",
                    desc_en=f"Multimodal Encoder BF16 {i}/14",
                )
                for i in range(1, 15)
            ]
            + [
                ModelFileItem(
                    name="FL2VA/video_vae/source/model.safetensors",
                    desc="3D 视频 VAE BF16 (9.7 GB)",
                    desc_en="3D Video VAE BF16 (9.7 GB)",
                ),
                ModelFileItem(
                    name="FL2VA/audio_vae/model.safetensors",
                    desc="32kHz 立体声 VAE BF16 (0.6 GB)",
                    desc_en="32kHz Stereo Audio VAE BF16 (0.6 GB)",
                ),
            ]
        ),
    ),
    OpenModelSpec(
        id="minimax_h3_ref2va",
        name_zh="MiniMax-H3 Ref2VA (33B · 多素材)",
        name_en="MiniMax-H3 Ref2VA (33B · Ingredients)",
        repo_id="MiniMaxAI/MiniMax-H3",
        badge_zh="多素材参考 · 增量 62 GB",
        badge_en="Ingredients Ref · +62 GB",
        summary_zh="支持多张角色/场景图片与参考视频融合生成高清有声视频（与 MiniMax-H3 自动零拷贝共享编码器与 VAE）",
        summary_en="Generate synced video & audio from multiple character/scene images and reference videos (zero-copy shares encoder & VAE with MiniMax-H3)",
        approx_size_gb=134.1,
        icon="film.stack",
        modality=ModelModality.VIDEO_AUDIO,
        default_steps=35,
        category_tag="image_video",
        source_channel="MiniMax 官方",
        modes=[
            TaskModeItem(
                id="ref2va",
                title_zh="素材",
                title_en="Ingredients",
                subtitle_zh="从素材库挑选角色、场景图片或参考视频融合生成视频",
                subtitle_en="Pick character/scene images or reference videos from library to guide generation",
                icon="ingredients",
            ),
            TaskModeItem(
                id="fl2va",
                title_zh="帧",
                title_en="Frames",
                subtitle_zh="直接输入文字文生音视频，或选首尾帧生成过渡视频",
                subtitle_en="Text-to-video directly, or pick start/end frames for guided transitions",
                icon="frames",
            ),
        ],
        default_files=(
            [
                ModelFileItem(
                    name=f"Ref2VA/transformer/model-{i:05d}-of-00013.safetensors",
                    desc=f"Ref2VA 多素材 DiT 主干 BF16 {i}/13",
                    desc_en=f"Ref2VA DiT Backbone BF16 {i}/13",
                )
                for i in range(1, 14)
            ]
            + [
                ModelFileItem(
                    name=f"Ref2VA/text_encoder/model-{i:05d}-of-00014.safetensors",
                    desc=f"多模态编码器 BF16 {i}/14 (共享)",
                    desc_en=f"Multimodal Encoder BF16 {i}/14 (Shared)",
                )
                for i in range(1, 15)
            ]
            + [
                ModelFileItem(
                    name="Ref2VA/video_vae/source/model.safetensors",
                    desc="3D 视频 VAE BF16 (共享)",
                    desc_en="3D Video VAE BF16 (Shared)",
                ),
                ModelFileItem(
                    name="Ref2VA/audio_vae/model.safetensors",
                    desc="32kHz 立体声 VAE BF16 (共享)",
                    desc_en="32kHz Stereo Audio VAE BF16 (Shared)",
                ),
            ]
        ),
    ),
    OpenModelSpec(
        id="comfyui_studio",
        name_zh="ComfyUI 节点工作台",
        name_en="ComfyUI Node Studio",
        repo_id="comfyanonymous/ComfyUI",
        badge_zh="节点视频创作 · 云盘软链持久化",
        badge_en="Node Workflows · Drive Symlink",
        summary_zh="一键拉起云端 ComfyUI + Manager 全屏节点画布，自定义节点、视频模型与工作流自动软链持久化至 Google Drive",
        summary_en="One-click cloud ComfyUI + Manager fullscreen node canvas with auto Google Drive symlink persistence for nodes, models & workflows",
        approx_size_gb=0.0,
        icon="point.3.connected.trianglepath.dotted",
        modality=ModelModality.COMFY_UI,
        default_steps=25,
        category_tag="comfy",
        modes=[
            TaskModeItem(
                id="comfy_canvas",
                title_zh="全屏节点画布",
                title_en="Fullscreen Node Canvas",
                subtitle_zh="一键部署并跳转浏览器全屏节点画布，复用 G4 保活、折线监控与自动休眠",
                subtitle_en="Deploy & open fullscreen node canvas in browser with G4 keepalive, telemetry & auto-sleep",
                icon="macwindow.badge.plus",
            ),
            TaskModeItem(
                id="comfy_assets",
                title_zh="极速下载模型与回传成片",
                title_en="Fast Model DL & Output Pull",
                subtitle_zh="8 线程极速下载视频模型至云盘 models 目录，并将 output 成片一键回传本机",
                subtitle_en="8-thread high-speed model download to Drive and 1-click output media sync to local PC",
                icon="externaldrive.badge.icloud",
            ),
        ],
        default_files=[],
    ),
    OpenModelSpec(
        id="qwen38_27b",
        name_zh="Qwen3.8-27B",
        name_en="Qwen3.8-27B",
        repo_id="Qwen/Qwen3.8-27B",
        badge_zh="BF16 原生 · 51.8 GB",
        badge_en="Native BF16 · 51.8 GB",
        summary_zh="Hugging Face 榜首开源多模态大模型（BF16 原生满血精度，支持最高 256K 上下文，需大显存实例）",
        summary_en="Top open-source multimodal LLM in full native BF16 precision with up to 256K context (high-VRAM GPU)",
        approx_size_gb=51.8,
        icon="brain",
        modality=ModelModality.LLM_VLM,
        default_steps=20,
        category_tag="llm",
        default_ctx_k=32,
        min_ctx_k=4,
        max_ctx_k=256,
        modes=[
            TaskModeItem(
                id="chat",
                title_zh="深度推理对话",
                title_en="Deep Reasoning Chat",
                subtitle_zh="支持长思维链推理、代码架构、复杂逻辑与分镜脚本创作",
                subtitle_en="Long chain-of-thought reasoning, architecture design, logic & storyboard writing",
                icon="bubble.left.and.bubble.right",
            ),
            TaskModeItem(
                id="vlm",
                title_zh="图像视觉理解",
                title_en="Vision Understanding",
                subtitle_zh="拖入图片进行画面解析、OCR 识别或反推专业生图/生视频提示词",
                subtitle_en="Drop images for scene analysis, OCR, or reverse-engineering image/video prompts",
                icon="eye",
            ),
            TaskModeItem(
                id="api",
                title_zh="API 协议网关",
                title_en="API Protocol Gateway",
                subtitle_zh="提供 OpenAI (/v1) 与 Anthropic (/v1/messages) 双协议公网接口",
                subtitle_en="Dual-protocol public gateway supporting OpenAI (/v1) & Anthropic (/v1/messages)",
                icon="network",
            ),
        ],
        default_files=[
            ModelFileItem(
                name=f"model-{i:05d}-of-00018.safetensors",
                desc=f"模型文件 {i}/18",
                desc_en=f"Model File {i}/18",
            )
            for i in range(1, 19)
        ],
    ),
    OpenModelSpec(
        id="qwen38_27b_gguf",
        name_zh="Qwen3.8-27B-GGUF",
        name_en="Qwen3.8-27B-GGUF",
        repo_id="unsloth/Qwen3.8-27B-GGUF",
        badge_zh="UD-Q4_K_M + MTP · 18.7 GB",
        badge_en="UD-Q4_K_M + MTP · 18.7 GB",
        summary_zh="Unsloth 动态 4-bit 量化 + 原生 MTP 多词元投机解码加速，支持最高 256K 上下文与多模态视觉理解",
        summary_en="Unsloth dynamic 4-bit quantization + native MTP speculative decoding (~100 tok/s), up to 256K context & vision",
        approx_size_gb=18.7,
        icon="cpu",
        modality=ModelModality.LLM_VLM,
        default_steps=20,
        category_tag="llm",
        default_ctx_k=32,
        min_ctx_k=4,
        max_ctx_k=256,
        supports_vision=True,
        supports_thinking=True,
        modes=[
            TaskModeItem(
                id="chat",
                title_zh="深度推理对话",
                title_en="Deep Reasoning Chat",
                subtitle_zh="UD-Q4_K_M + MTP 投机解码极速推理，支持长思维链、代码架构与超长上下文分析",
                subtitle_en="Ultra-fast UD-Q4_K_M + MTP speculative decoding for CoT reasoning, coding & long-context analysis",
                icon="bubble.left.and.bubble.right",
            ),
            TaskModeItem(
                id="vlm",
                title_zh="图像视觉理解",
                title_en="Vision Understanding",
                subtitle_zh="内置 mmproj-F16 视觉投影器，支持图片解析、OCR 与生图/生视频提示词反推",
                subtitle_en="Built-in mmproj-F16 vision projector for image analysis, OCR & prompt reverse-engineering",
                icon="eye",
            ),
            TaskModeItem(
                id="api",
                title_zh="Claude 接入与 API 网关",
                title_en="Claude & API Gateway",
                subtitle_zh="固定本地端口一键接入 Claude Code / Claude Desktop 及 OpenAI 双协议公网接口",
                subtitle_en="Fixed-port local gateway for Claude Code / Claude Desktop plus OpenAI & Anthropic APIs",
                icon="network",
            ),
        ],
        default_files=[
            ModelFileItem(
                name="Qwen3.8-27B-UD-Q4_K_M.gguf",
                desc="Unsloth UD-Q4_K_M 主模型 (16.5 GB)",
                desc_en="Unsloth UD-Q4_K_M Main Weights (16.5 GB)",
            ),
            ModelFileItem(
                name="mmproj-F16.gguf",
                desc="多模态视觉投影器 (0.93 GB)",
                desc_en="Multimodal Vision Projector (0.93 GB)",
            ),
            ModelFileItem(
                name="MTP/mtp-Qwen3.8-27B-Q4_0.gguf",
                desc="Unsloth MTP 多词元投机解码头 (1.31 GB)",
                desc_en="Unsloth MTP Speculative Head (1.31 GB)",
            ),
        ],
    ),
    OpenModelSpec(
        id="qwen3_14b_gguf",
        name_zh="Qwen3-14B (T4 轻量编程)",
        name_en="Qwen3-14B (T4 Coding)",
        repo_id="unsloth/Qwen3-14B-GGUF",
        badge_zh="T4 16G 友好 · 9.2 GB",
        badge_en="T4 16G Friendly · 9.2 GB",
        summary_zh="14B 轻量通用编码与工具调用模型 (UD-Q4_K_XL)，专为 T4 16GB 显存全量驻留与 ≥32K 上下文优化",
        summary_en="14B lightweight coding & tool-calling model (UD-Q4_K_XL), tuned for full VRAM fit on T4 16GB with ≥32K context",
        approx_size_gb=9.16,
        icon="cpu",
        modality=ModelModality.LLM_VLM,
        default_steps=20,
        category_tag="coding",
        default_ctx_k=32,
        min_ctx_k=4,
        max_ctx_k=128,
        supports_vision=False,
        supports_thinking=True,
        modes=[
            TaskModeItem(
                id="api",
                title_zh="Claude 接入与 API 网关",
                title_en="Claude & API Gateway",
                subtitle_zh="一键启动 Claude Code 终端或配置 Claude Desktop",
                subtitle_en="1-click launch Claude Code or configure Claude Desktop",
                icon="network",
            ),
            TaskModeItem(
                id="chat",
                title_zh="编程对话测试",
                title_en="Coding Chat Test",
                subtitle_zh="测试轻量编程与工具推理能力",
                subtitle_en="Test lightweight coding & reasoning",
                icon="bubble.left.and.bubble.right",
            ),
        ],
        default_files=[
            ModelFileItem(
                name="Qwen3-14B-UD-Q4_K_XL.gguf",
                desc="Unsloth UD-Q4_K_XL 14B 编程主模型 (9.16 GB)",
                desc_en="Unsloth UD-Q4_K_XL 14B Coding Weights (9.16 GB)",
            ),
        ],
    ),
    OpenModelSpec(
        id="devstral_small_2_24b_gguf",
        name_zh="Devstral Small 2 (24B)",
        name_en="Devstral Small 2 (24B)",
        repo_id="unsloth/Devstral-Small-2-24B-Instruct-2512-GGUF",
        badge_zh="L4 24G 友好 · 编程 Agent · 14.3 GB",
        badge_en="L4 24G Friendly · Coding Agent · 14.3 GB",
        summary_zh="Mistral 开源 Agent 编程模型 (UD-Q4_K_XL + 视觉)，256K 上下文，适配 Claude Code 多轮工具调用与代码库修改",
        summary_en="Mistral open-weight agentic coding model (UD-Q4_K_XL + vision) with 256K context for Claude Code & multi-turn tool use",
        approx_size_gb=14.3,
        icon="cpu",
        modality=ModelModality.LLM_VLM,
        default_steps=20,
        category_tag="coding",
        default_ctx_k=64,
        min_ctx_k=4,
        max_ctx_k=256,
        supports_vision=True,
        supports_thinking=False,
        modes=[
            TaskModeItem(
                id="api",
                title_zh="Claude 接入与 API 网关",
                title_en="Claude & API Gateway",
                subtitle_zh="一键启动 Claude Code 终端或配置官方 Claude Desktop（固定本地端口永不失效）",
                subtitle_en="1-click launch Claude Code terminal or connect Claude Desktop via fixed local gateway",
                icon="network",
            ),
            TaskModeItem(
                id="chat",
                title_zh="编程对话测试",
                title_en="Coding Chat Test",
                subtitle_zh="快速验证代码生成、架构设计与长上下文响应速度",
                subtitle_en="Quickly test coding quality, architecture design & long-context speed",
                icon="bubble.left.and.bubble.right",
            ),
            TaskModeItem(
                id="vlm",
                title_zh="界面截图 / 报错看图",
                title_en="UI / Error Screenshot Vision",
                subtitle_zh="内置 mmproj-F16 视觉投影器，支持拖入 UI 稿或报错截图分析修复",
                subtitle_en="Built-in mmproj-F16 vision projector to inspect UI mockups or error screenshots",
                icon="eye",
            ),
        ],
        default_files=[
            ModelFileItem(
                name="Devstral-Small-2-24B-Instruct-2512-UD-Q4_K_XL.gguf",
                desc="Unsloth UD-Q4_K_XL 编程主模型 (13.5 GB)",
                desc_en="Unsloth UD-Q4_K_XL Coding Main Weights (13.5 GB)",
            ),
            ModelFileItem(
                name="mmproj-F16.gguf",
                desc="多模态视觉投影器 (0.82 GB)",
                desc_en="Multimodal Vision Projector (0.82 GB)",
            ),
        ],
    ),
    OpenModelSpec(
        id="qwen3_coder_30b_gguf",
        name_zh="Qwen3-Coder 30B-A3B",
        name_en="Qwen3-Coder 30B-A3B",
        repo_id="unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF",
        badge_zh="L4 24G 友好 · 3B 激活极速 · 16.5 GB",
        badge_en="L4 24G Friendly · 3B Active Fast · 16.5 GB",
        summary_zh="阿里开源 30B MoE (仅激活 3.3B) 编程大模型，256K 上下文，兼具 L4 显存亲和度与高吞吐工具调用能力",
        summary_en="Qwen3 30B MoE (3.3B active) coding model with 256K context — high throughput & tool-calling accuracy on L4 24GB",
        approx_size_gb=16.5,
        icon="cpu",
        modality=ModelModality.LLM_VLM,
        default_steps=20,
        category_tag="coding",
        default_ctx_k=64,
        min_ctx_k=4,
        max_ctx_k=256,
        supports_vision=False,
        supports_thinking=False,
        modes=[
            TaskModeItem(
                id="api",
                title_zh="Claude 接入与 API 网关",
                title_en="Claude & API Gateway",
                subtitle_zh="一键启动 Claude Code 终端或配置官方 Claude Desktop（固定本地端口永不失效）",
                subtitle_en="1-click launch Claude Code terminal or connect Claude Desktop via fixed local gateway",
                icon="network",
            ),
            TaskModeItem(
                id="chat",
                title_zh="编程对话测试",
                title_en="Coding Chat Test",
                subtitle_zh="快速测试 30B MoE 极速代码补全、重构与排错表现",
                subtitle_en="Test 30B MoE ultra-fast code generation, refactoring & debugging",
                icon="bubble.left.and.bubble.right",
            ),
        ],
        default_files=[
            ModelFileItem(
                name="Qwen3-Coder-30B-A3B-Instruct-UD-Q4_K_XL.gguf",
                desc="Unsloth UD-Q4_K_XL 30B MoE 编程主模型 (16.5 GB)",
                desc_en="Unsloth UD-Q4_K_XL 30B MoE Coding Weights (16.5 GB)",
            ),
        ],
    ),
    OpenModelSpec(
        id="qwen3_coder_next_gguf",
        name_zh="Qwen3-Coder-Next (80B MoE)",
        name_en="Qwen3-Coder-Next (80B MoE)",
        repo_id="unsloth/Qwen3-Coder-Next-GGUF",
        badge_zh="A100 80G / G4 旗舰 · 45.2 GB",
        badge_en="A100 80G / G4 Flagship · 45.2 GB",
        summary_zh="80B 总参 / 3B 激活混合 MoE 旗舰编程模型，专为 Claude Code 等长程 Agent 工程开发与复杂工具链优化",
        summary_en="80B total / 3B active hybrid MoE flagship coding model purpose-built for Claude Code & long-horizon engineering agents",
        approx_size_gb=45.2,
        icon="cpu",
        modality=ModelModality.LLM_VLM,
        default_steps=20,
        category_tag="coding",
        default_ctx_k=64,
        min_ctx_k=4,
        max_ctx_k=256,
        supports_vision=False,
        supports_thinking=False,
        modes=[
            TaskModeItem(
                id="api",
                title_zh="Claude 接入与 API 网关",
                title_en="Claude & API Gateway",
                subtitle_zh="一键启动 Claude Code 终端或配置官方 Claude Desktop（固定本地端口永不失效）",
                subtitle_en="1-click launch Claude Code terminal or connect Claude Desktop via fixed local gateway",
                icon="network",
            ),
            TaskModeItem(
                id="chat",
                title_zh="编程对话测试",
                title_en="Coding Chat Test",
                subtitle_zh="验证 80B MoE 旗舰编码、复杂架构规划与多步推理能力",
                subtitle_en="Test 80B MoE flagship coding, architecture planning & multi-step reasoning",
                icon="bubble.left.and.bubble.right",
            ),
        ],
        default_files=[
            ModelFileItem(
                name="Qwen3-Coder-Next-Q4_K_M.gguf",
                desc="Unsloth Q4_K_M 80B MoE 旗舰编程主模型 (45.2 GB)",
                desc_en="Unsloth Q4_K_M 80B MoE Flagship Coding Weights (45.2 GB)",
            ),
        ],
    ),
    OpenModelSpec(
        id="qwen_image_21",
        name_zh="Qwen-Image-2.1",
        name_en="Qwen-Image-2.1",
        repo_id="Qwen/Qwen-Image-2.1",
        badge_zh="文生图与修图 · 30.9 GB",
        badge_en="T2I & Image Edit · 30.9 GB",
        summary_zh="通义千问新一代旗舰图像生成与自然语言多图指令编辑模型",
        summary_en="Flagship Qwen text-to-image generation and natural-language multi-image editing model",
        approx_size_gb=30.9,
        icon="paintbrush.pointed",
        modality=ModelModality.IMAGE,
        default_steps=40,
        category_tag="image_video",
        modes=[
            TaskModeItem(
                id="t2i",
                title_zh="高清文生图",
                title_en="HD Text to Image",
                subtitle_zh="复杂构图、精准中英文排版与高质感摄影/插画生成",
                subtitle_en="Complex composition, accurate bilingual typography & studio-grade photography/illustration",
                icon="photo.artframe",
            ),
            TaskModeItem(
                id="i2i_edit",
                title_zh="多图指令修图",
                title_en="Multi-Image Instruction Edit",
                subtitle_zh="上传 1~2 张原图，用自然语言指令改局部、换背景或融合主体",
                subtitle_en="Upload 1-2 reference images to edit regions, swap backgrounds, or fuse subjects via natural language",
                icon="wand.and.rays",
            ),
        ],
        default_files=[
            ModelFileItem(name="transformer/diffusion_pytorch_model-00001-of-00002.safetensors", desc="DiT 1/2", desc_en="DiT 1/2"),
            ModelFileItem(name="transformer/diffusion_pytorch_model-00002-of-00002.safetensors", desc="DiT 2/2", desc_en="DiT 2/2"),
            ModelFileItem(name="text_encoder/model-00001-of-00004.safetensors", desc="编码器 1/4", desc_en="Text Encoder 1/4"),
            ModelFileItem(name="text_encoder/model-00002-of-00004.safetensors", desc="编码器 2/4", desc_en="Text Encoder 2/4"),
            ModelFileItem(name="text_encoder/model-00003-of-00004.safetensors", desc="编码器 3/4", desc_en="Text Encoder 3/4"),
            ModelFileItem(name="text_encoder/model-00004-of-00004.safetensors", desc="编码器 4/4", desc_en="Text Encoder 4/4"),
            ModelFileItem(name="vae/diffusion_pytorch_model.safetensors", desc="图像 VAE", desc_en="Image VAE"),
        ],
    ),
    OpenModelSpec(
        id="z_image_turbo",
        name_zh="Z-Image-Turbo",
        name_en="Z-Image-Turbo",
        repo_id="Tongyi-MAI/Z-Image-Turbo",
        badge_zh="8步极速生图 · 30.6 GB",
        badge_en="8-Step Turbo T2I · 30.6 GB",
        summary_zh="Hugging Face 高人气 8 步蒸馏极速写实摄影与中英文海报生图模型",
        summary_en="Popular 8-step distilled photorealistic & bilingual poster image generation model",
        approx_size_gb=30.6,
        icon="bolt.square",
        modality=ModelModality.IMAGE,
        default_steps=8,
        category_tag="image_video",
        modes=[
            TaskModeItem(
                id="t2i",
                title_zh="8 步极速文生图",
                title_en="8-Step Turbo T2I",
                subtitle_zh="仅需 8 步采样，秒级输出商业级人像摄影与中英文排版画面",
                subtitle_en="Commercial-grade portraits & bilingual poster typography in just 8 sampling steps",
                icon="bolt",
            ),
            TaskModeItem(
                id="i2i_edit",
                title_zh="图生图风格重绘",
                title_en="Image-to-Image Restyle",
                subtitle_zh="上传参考底图并调节重绘幅度，保留构图生成全新细节",
                subtitle_en="Upload a reference image and adjust denoising strength to restyle while preserving composition",
                icon="square.on.square",
            ),
        ],
        default_files=[
            ModelFileItem(name="transformer/diffusion_pytorch_model-00001-of-00003.safetensors", desc="DiT 1/3", desc_en="DiT 1/3"),
            ModelFileItem(name="transformer/diffusion_pytorch_model-00002-of-00003.safetensors", desc="DiT 2/3", desc_en="DiT 2/3"),
            ModelFileItem(name="transformer/diffusion_pytorch_model-00003-of-00003.safetensors", desc="DiT 3/3", desc_en="DiT 3/3"),
            ModelFileItem(name="text_encoder/model-00001-of-00003.safetensors", desc="编码器 1/3", desc_en="Text Encoder 1/3"),
            ModelFileItem(name="text_encoder/model-00002-of-00003.safetensors", desc="编码器 2/3", desc_en="Text Encoder 2/3"),
            ModelFileItem(name="text_encoder/model-00003-of-00003.safetensors", desc="编码器 3/3", desc_en="Text Encoder 3/3"),
            ModelFileItem(name="vae/diffusion_pytorch_model.safetensors", desc="图像 VAE", desc_en="Image VAE"),
        ],
    ),
    OpenModelSpec(
        id="minimax_h3_image",
        name_zh="MiniMax-H3-Image (33B · 4K)",
        name_en="MiniMax-H3-Image (33B · 4K)",
        repo_id="MiniMaxAI/MiniMax-H3-Image",
        badge_zh="6步原生 4K · 共享编码器",
        badge_en="6-Step Native 4K · Shared Enc",
        summary_zh="33B DiT + 32B VLM 6 步原生 4K 文生图与多参考图指令修图（与 MiniMax-H3 自动零拷贝共享编码器）",
        summary_en="33B DiT + 32B VLM 6-step native 4K T2I & multi-ref editing (auto-shares encoder with MiniMax-H3)",
        approx_size_gb=135.3,
        icon="paintbrush.pointed",
        modality=ModelModality.IMAGE,
        default_steps=6,
        category_tag="image_video",
        source_channel="MiniMax 官方",
        modes=[
            TaskModeItem(
                id="t2i",
                title_zh="6 步原生 4K 文生图",
                title_en="6-Step Native 4K T2I",
                subtitle_zh="6 步极速生成 16MP 高保真图像，支持复杂构图与双语排版",
                subtitle_en="6-step 16MP native 4K generation with rich composition & bilingual typography",
                icon="photo.artframe",
            ),
            TaskModeItem(
                id="i2i_edit",
                title_zh="多图指令修图",
                title_en="Multi-Image Instruction Edit",
                subtitle_zh="上传多张参考图，自然语言指令修改主体、背景与光影风格",
                subtitle_en="Upload reference images to edit subjects, backgrounds & lighting via natural language",
                icon="wand.and.rays",
            ),
        ],
        default_files=(
            [
                ModelFileItem(
                    name=f"transformer_diffusers/diffusion_pytorch_model-{i:05d}-of-00012.safetensors",
                    desc=f"MiniMax-H3-Image 33B 图像 DiT {i}/12",
                    desc_en=f"MiniMax-H3-Image 33B DiT {i}/12",
                )
                for i in range(1, 13)
            ]
            + [
                ModelFileItem(
                    name=f"text_encoder/model-{i:05d}-of-00014.safetensors",
                    desc=f"32B 视觉多模态编码器 {i}/14",
                    desc_en=f"32B Multimodal Encoder {i}/14",
                )
                for i in range(1, 15)
            ]
            + [
                ModelFileItem(
                    name="vae_diffusers/diffusion_pytorch_model.safetensors",
                    desc="4K 16MP 图像 VAE 解码器",
                    desc_en="4K 16MP Image VAE",
                )
            ]
        ),
    ),
    OpenModelSpec(
        id="qwen3_tts_custom",
        name_zh="Qwen3-TTS (1.7B · 多音色配音)",
        name_en="Qwen3-TTS (1.7B · Custom Voice)",
        repo_id="Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
        badge_zh="10 语种配音 · 4.5 GB",
        badge_en="10-Lang TTS · 4.5 GB",
        summary_zh="通义千问开源 1.7B 高自然度语音合成，内置多风格中英音色并支持语气控制，T4 即可流畅运行",
        summary_en="Qwen 1.7B expressive multilingual speech synthesis with preset voices & style instructions; T4 ready",
        approx_size_gb=4.52,
        icon="waveform",
        modality=ModelModality.AUDIO,
        default_steps=20,
        category_tag="audio",
        source_channel="Qwen 官方",
        modes=[
            TaskModeItem(
                id="tts_custom",
                title_zh="多音色配音",
                title_en="Preset Voice TTS",
                subtitle_zh="选择预置音色与语种，输入台词与语气说明即可生成配音",
                subtitle_en="Pick a preset voice & language to synthesize expressive speech",
                icon="waveform",
            ),
        ],
        default_files=[
            ModelFileItem(name="model.safetensors", desc="Qwen3-TTS 1.7B 主干权重 (3.83 GB)", desc_en="Qwen3-TTS 1.7B Backbone (3.83 GB)"),
            ModelFileItem(name="speech_tokenizer/model.safetensors", desc="12Hz 语音分词器权重 (0.68 GB)", desc_en="12Hz Speech Tokenizer (0.68 GB)"),
        ],
    ),
    OpenModelSpec(
        id="qwen3_tts_clone",
        name_zh="Qwen3-TTS (1.7B · 音色克隆)",
        name_en="Qwen3-TTS (1.7B · Voice Clone)",
        repo_id="Qwen/Qwen3-TTS-12Hz-1.7B-Base",
        badge_zh="零样本克隆 · 4.5 GB",
        badge_en="Zero-Shot Clone · 4.5 GB",
        summary_zh="只需一段 3~15 秒参考音频即可克隆说话人音色，支持跨语种配音，T4 即可流畅运行",
        summary_en="Zero-shot voice cloning from a 3-15s reference audio clip with cross-lingual synthesis; T4 ready",
        approx_size_gb=4.54,
        icon="waveform",
        modality=ModelModality.AUDIO,
        default_steps=20,
        category_tag="audio",
        source_channel="Qwen 官方",
        modes=[
            TaskModeItem(
                id="tts_clone",
                title_zh="音色克隆",
                title_en="Voice Clone",
                subtitle_zh="从媒体库或本地选取参考音色音频，复刻音色朗读新台词",
                subtitle_en="Select a reference voice clip to clone and speak your script",
                icon="waveform",
            ),
        ],
        default_files=[
            ModelFileItem(name="model.safetensors", desc="Qwen3-TTS 1.7B 音色克隆权重 (3.86 GB)", desc_en="Qwen3-TTS 1.7B Base Weights (3.86 GB)"),
            ModelFileItem(name="speech_tokenizer/model.safetensors", desc="12Hz 语音分词器权重 (0.68 GB)", desc_en="12Hz Speech Tokenizer (0.68 GB)"),
        ],
    ),
    OpenModelSpec(
        id="chatterbox_tts",
        name_zh="Chatterbox TTS (英文克隆 · 情绪控制)",
        name_en="Chatterbox TTS (English Clone)",
        repo_id="ResembleAI/chatterbox",
        badge_zh="英文克隆 · 情绪可控 · 3.2 GB",
        badge_en="English Clone · Expressive · 3.2 GB",
        summary_zh="英文 YouTube/播客零样本克隆口碑旗舰，支持调节情绪张力与语速节奏，T4 即可流畅运行",
        summary_en="Expressive English zero-shot voice cloning with exaggeration & pace controls; T4 ready",
        approx_size_gb=3.20,
        icon="waveform",
        modality=ModelModality.AUDIO,
        default_steps=20,
        category_tag="audio",
        source_channel="Resemble AI 官方",
        modes=[
            TaskModeItem(
                id="tts_clone",
                title_zh="英文音色克隆",
                title_en="English Voice Clone",
                subtitle_zh="选取 3~15 秒英文干声参考音频，支持情绪张力与节奏控制",
                subtitle_en="Clone an English voice from a 3-15s clip with expressiveness and pace controls",
                icon="waveform",
            ),
        ],
        default_files=[
            ModelFileItem(name="t3_cfg.safetensors", desc="Chatterbox T3 语音主干权重 (约 2.13 GB)", desc_en="Chatterbox T3 Weights (2.13 GB)"),
            ModelFileItem(name="s3gen.safetensors", desc="Chatterbox S3Gen 声码器权重 (约 1.06 GB)", desc_en="Chatterbox S3Gen Vocoder (1.06 GB)"),
            ModelFileItem(name="ve.safetensors", desc="Chatterbox 说话人声纹编码器 (约 5.7 MB)", desc_en="Chatterbox Voice Encoder (5.7 MB)"),
            ModelFileItem(name="conds.pt", desc="内置默认声学条件 (约 0.1 MB)", desc_en="Default Conditionals (0.1 MB)"),
            ModelFileItem(name="tokenizer.json", desc="英文语音分词词表", desc_en="English Tokenizer"),
        ],
    ),
    OpenModelSpec(
        id="acestep_v15_xl_turbo",
        name_zh="ACE-Step 1.5 XL Turbo (音乐与歌曲)",
        name_en="ACE-Step 1.5 XL Turbo (Music)",
        repo_id="ACE-Music/acestep-v15-xl-turbo-diffusers",
        badge_zh="8 步出歌 · 11.1 GB",
        badge_en="8-Step Music · 11.1 GB",
        summary_zh="8 步极速生成 48kHz 立体声完整歌曲或纯音乐背景配乐，支持中英文歌词结构分段",
        summary_en="8-step 48kHz stereo music & song generator supporting structured bilingual lyrics or instrumentals",
        approx_size_gb=11.11,
        icon="music",
        modality=ModelModality.AUDIO,
        default_steps=8,
        category_tag="audio",
        source_channel="ACE-Music 官方",
        modes=[
            TaskModeItem(
                id="t2m",
                title_zh="音乐与配乐",
                title_en="Music & BGM",
                subtitle_zh="描述曲风、乐器与情绪，可选填写歌词生成立体声音乐",
                subtitle_en="Describe genre, instruments & mood with optional lyrics",
                icon="music",
            ),
        ],
        default_files=[
            ModelFileItem(name="transformer/diffusion_pytorch_model-00001-of-00002.safetensors", desc="音乐 DiT 主干 1/2 (4.99 GB)", desc_en="Music DiT 1/2 (4.99 GB)"),
            ModelFileItem(name="transformer/diffusion_pytorch_model-00002-of-00002.safetensors", desc="音乐 DiT 主干 2/2 (3.35 GB)", desc_en="Music DiT 2/2 (3.35 GB)"),
            ModelFileItem(name="condition_encoder/diffusion_pytorch_model.safetensors", desc="音乐条件编码器 (1.22 GB)", desc_en="Condition Encoder (1.22 GB)"),
            ModelFileItem(name="text_encoder/model.safetensors", desc="歌词与风格编码器 (1.19 GB)", desc_en="Text Encoder (1.19 GB)"),
            ModelFileItem(name="vae/diffusion_pytorch_model.safetensors", desc="48kHz 立体声 VAE (0.34 GB)", desc_en="48kHz Stereo VAE (0.34 GB)"),
            ModelFileItem(name="silence_latent.pt", desc="静音潜空间参考张量", desc_en="Silence Latent Tensor"),
        ],
    ),
    OpenModelSpec(
        id="mmaudio_large_44k",
        name_zh="MMAudio (44kHz · 音效与视频配音)",
        name_en="MMAudio (44kHz · SFX & V2A)",
        repo_id="hkchengrex/MMAudio",
        badge_zh="44.1kHz 拟音 · 6.7 GB",
        badge_en="44.1kHz SFX · 6.7 GB",
        summary_zh="高保真环境音效与拟音合成，既可纯文字生成音效，也支持直接为已有视频匹配同步音轨",
        summary_en="High-fidelity 44.1kHz sound effects from text prompts or synchronized directly to your video",
        approx_size_gb=6.74,
        icon="waveform",
        modality=ModelModality.AUDIO,
        default_steps=25,
        category_tag="audio",
        source_channel="MMAudio 开源",
        modes=[
            TaskModeItem(
                id="t2a",
                title_zh="文字生成音效",
                title_en="Text-to-SFX",
                subtitle_zh="输入声音描述直接生成 44.1kHz 高保真环境音效",
                subtitle_en="Generate 44.1kHz sound effects directly from text",
                icon="waveform",
            ),
            TaskModeItem(
                id="v2a",
                title_zh="视频画面配音",
                title_en="Video-to-SFX",
                subtitle_zh="挑选项目中的无声视频，自动生成贴合画面动作的同步音效",
                subtitle_en="Pick a video from your project to synthesize frame-synced sound effects",
                icon="film",
            ),
        ],
        default_files=[
            ModelFileItem(name="weights/mmaudio_large_44k_v2.pth", desc="MMAudio Large 44kHz 主干 (4.12 GB)", desc_en="MMAudio Large 44kHz Weights (4.12 GB)"),
            ModelFileItem(name="ext_weights/v1-44.pth", desc="44kHz 音频 VAE (1.22 GB)", desc_en="44kHz Audio VAE (1.22 GB)"),
            ModelFileItem(name="ext_weights/synchformer_state_dict.pth", desc="画面时序同步编码器 (0.95 GB)", desc_en="Synchformer Encoder (0.95 GB)"),
            ModelFileItem(name="ext_weights/best_netG.pt", desc="44kHz 声码器 (0.45 GB)", desc_en="BigVGAN Vocoder (0.45 GB)"),
        ],
    ),
]

MODEL_SPEC_MAP: Dict[str, OpenModelSpec] = {m.id: m for m in OPEN_MODEL_CATALOG}

CURATED_HUB_MODELS: List[Dict[str, Any]] = [
    {
        "repo_id": "unsloth/Qwen3-235B-A22B-GGUF",
        "name": "Qwen3-235B-A22B (MoE 旗舰)",
        "source_channel": "Qwen / Unsloth",
        "modality": "llm_vlm",
        "category": "llm",
        "is_gguf": True,
        "file_pattern": "*Q2_K_L*.gguf",
        "approx_size_gb": 86.0,
        "param_label": "235B (22B 激活)",
        "summary_zh": "阿里通义千问 MoE 超大旗舰推理与通用模型（G4 96GB 可加载 Q2_K_L 量化，兼顾极强逻辑与推理）",
        "summary_en": "Alibaba flagship 235B MoE (22B active) reasoning model; fits G4 96GB with Q2_K_L quantization",
        "requires_hf_token": False,
    },
    {
        "repo_id": "unsloth/DeepSeek-R1-Distill-Qwen-32B-GGUF",
        "name": "DeepSeek-R1-Distill-32B",
        "source_channel": "DeepSeek / Unsloth",
        "modality": "llm_vlm",
        "category": "llm",
        "is_gguf": True,
        "file_pattern": "*Q4_K_M*.gguf",
        "approx_size_gb": 19.9,
        "param_label": "32B",
        "summary_zh": "DeepSeek-R1 蒸馏 32B 强数学与长思维链推理模型，L4 24GB 即可流畅运行",
        "summary_en": "DeepSeek-R1 distilled 32B math & chain-of-thought reasoning model; runs smoothly on L4 24GB",
        "requires_hf_token": False,
    },
    {
        "repo_id": "unsloth/Qwen2.5-Coder-32B-Instruct-GGUF",
        "name": "Qwen2.5-Coder-32B-Instruct",
        "source_channel": "Qwen / Unsloth",
        "modality": "llm_vlm",
        "category": "coding",
        "is_gguf": True,
        "file_pattern": "*Q4_K_M*.gguf",
        "approx_size_gb": 19.8,
        "param_label": "32B",
        "summary_zh": "经典稠密 32B 编程大模型，代码补全、重构与单元测试准确率极高，L4 24GB 友好",
        "summary_en": "Proven 32B dense coding model with high accuracy on refactoring & unit tests; L4 24GB friendly",
        "requires_hf_token": False,
    },
    {
        "repo_id": "unsloth/Qwen3-30B-A3B-GGUF",
        "name": "Qwen3-30B-A3B (思考通用版)",
        "source_channel": "Qwen / Unsloth",
        "modality": "llm_vlm",
        "category": "llm",
        "is_gguf": True,
        "file_pattern": "*Q4_K_M*.gguf",
        "approx_size_gb": 18.6,
        "param_label": "30B (3.3B 激活)",
        "summary_zh": "Qwen3 通用 MoE 模型（仅 3.3B 激活），支持思考/非思考双模式切换，L4 24GB 上下文充裕",
        "summary_en": "Qwen3 general MoE (3.3B active) with hybrid thinking toggle & roomy context on L4 24GB",
        "requires_hf_token": False,
    },
    {
        "repo_id": "unsloth/GLM-4-32B-0414-GGUF",
        "name": "GLM-4-32B-0414",
        "source_channel": "智谱 GLM / Unsloth",
        "modality": "llm_vlm",
        "category": "coding",
        "is_gguf": True,
        "file_pattern": "*Q4_K_M*.gguf",
        "approx_size_gb": 19.6,
        "param_label": "32B",
        "summary_zh": "智谱开源 32B 工程与前端代码强项模型，擅长中文语境理解、工具调用与网页生成",
        "summary_en": "Zhipu 32B open-weight model strong at Chinese, tool use & frontend engineering",
        "requires_hf_token": False,
    },
    {
        "repo_id": "unsloth/gemma-3-27b-it-GGUF",
        "name": "Gemma-3-27B-it",
        "source_channel": "Google / Unsloth",
        "modality": "llm_vlm",
        "category": "llm",
        "is_gguf": True,
        "file_pattern": "*Q4_K_M*.gguf",
        "approx_size_gb": 16.6,
        "param_label": "27B",
        "summary_zh": "Google 开源 27B 多语言对话与长文理解模型，128K 上下文，L4 24GB / A100 高效运行",
        "summary_en": "Google open-weight 27B multilingual model with 128K context; fast on L4 24GB / A100",
        "requires_hf_token": False,
    },
    {
        "repo_id": "unsloth/Llama-3.3-70B-Instruct-GGUF",
        "name": "Llama-3.3-70B-Instruct",
        "source_channel": "Meta / Unsloth",
        "modality": "llm_vlm",
        "category": "llm",
        "is_gguf": True,
        "file_pattern": "*Q4_K_M*.gguf",
        "approx_size_gb": 42.5,
        "param_label": "70B",
        "summary_zh": "Meta 70B 经典旗舰指令模型，英文写作、指令遵循与复杂结构化输出能力均衡，适合 A100 80G / G4",
        "summary_en": "Meta 70B flagship instruction model for writing & structured reasoning on A100 80G / G4",
        "requires_hf_token": False,
    },
    {
        "repo_id": "unsloth/DeepSeek-Coder-V2-Lite-Instruct-GGUF",
        "name": "DeepSeek-Coder-V2-Lite (16B)",
        "source_channel": "DeepSeek / Unsloth",
        "modality": "llm_vlm",
        "category": "coding",
        "is_gguf": True,
        "file_pattern": "*Q4_K_M*.gguf",
        "approx_size_gb": 10.4,
        "param_label": "16B MoE",
        "summary_zh": "轻量 16B MoE 编程模型（2.4B 激活），T4 16GB 即可全显存畅跑，适合低成本极速编程辅助",
        "summary_en": "Lightweight 16B MoE coder (2.4B active) that fits comfortably inside T4 16GB VRAM",
        "requires_hf_token": False,
    },
    {
        "repo_id": "black-forest-labs/FLUX.1-schnell",
        "name": "FLUX.1-schnell",
        "source_channel": "Black Forest Labs 官方",
        "modality": "image",
        "category": "image_video",
        "is_gguf": False,
        "file_pattern": "",
        "approx_size_gb": 23.8,
        "param_label": "12B DiT",
        "summary_zh": "4 步极速文生图开源标杆（Apache-2.0 协议，无需授权 Token），L4 / A100 极速出图",
        "summary_en": "4-step fast open-weight image generator (Apache-2.0, no HF token needed) for L4 / A100",
        "requires_hf_token": False,
    },
    {
        "repo_id": "black-forest-labs/FLUX.1-dev",
        "name": "FLUX.1-dev",
        "source_channel": "Black Forest Labs 官方",
        "modality": "image",
        "category": "image_video",
        "is_gguf": False,
        "file_pattern": "",
        "approx_size_gb": 23.8,
        "param_label": "12B DiT",
        "summary_zh": "高精度开源美学文生图模型，细节与光影表现极强（受限仓库，需先在 HuggingFace 同意协议并填 Token）",
        "summary_en": "High-aesthetic 12B image model (gated repo: requires HF license acceptance & HF Token)",
        "requires_hf_token": True,
    },
    {
        "repo_id": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
        "name": "Qwen3-TTS (1.7B · 声线捏音色)",
        "source_channel": "Qwen 官方",
        "modality": "audio",
        "category": "audio",
        "is_gguf": False,
        "file_pattern": "",
        "approx_size_gb": 4.52,
        "param_label": "1.7B",
        "summary_zh": "用自然语言描述音色特征（年龄、性别、语调、情绪）直接定制全新专属配音人声",
        "summary_en": "Design custom speaker voices directly from natural language style descriptions",
        "requires_hf_token": False,
    },
    {
        "repo_id": "Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice",
        "name": "Qwen3-TTS (0.6B · 轻量多音色)",
        "source_channel": "Qwen 官方",
        "modality": "audio",
        "category": "audio",
        "is_gguf": False,
        "file_pattern": "",
        "approx_size_gb": 2.50,
        "param_label": "0.6B",
        "summary_zh": "超轻量 0.6B 语音合成模型，仅约 2.5 GB 显存，极速出声，适合 T4 低显存多模型共驻",
        "summary_en": "Ultra-light 0.6B TTS model (~2.5 GB), fast inference and easy VRAM co-residency on T4",
        "requires_hf_token": False,
    },
    {
        "repo_id": "ACE-Music/acestep-v15-xl-sft-diffusers",
        "name": "ACE-Step 1.5 XL SFT (精调歌曲)",
        "source_channel": "ACE-Music 官方",
        "modality": "audio",
        "category": "audio",
        "is_gguf": False,
        "file_pattern": "",
        "approx_size_gb": 11.11,
        "param_label": "4B DiT",
        "summary_zh": "ACE-Step 1.5 XL 精调版本，人声咬字与编曲细节更细腻，适合高质量人声歌曲与配乐",
        "summary_en": "Fine-tuned ACE-Step 1.5 XL with richer arrangement and vocal clarity",
        "requires_hf_token": False,
    },
    {
        "repo_id": "cvssp/audioldm2",
        "name": "AudioLDM 2 (通用音效与配乐)",
        "source_channel": "CVSSP 开源",
        "modality": "audio",
        "category": "audio",
        "is_gguf": False,
        "file_pattern": "",
        "approx_size_gb": 4.20,
        "param_label": "1.1B",
        "summary_zh": "经典 Diffusers 开源文本生成音效与纯音乐管线，T4 即可稳定运行",
        "summary_en": "Classic open-weight Diffusers text-to-audio SFX & ambient music pipeline; T4 compatible",
        "requires_hf_token": False,
    },
]

VIDEO_RESOLUTIONS: List[ResolutionOption] = [
    ResolutionOption(
        "v_832_480",
        "832 × 480 (16:9 480P · 推荐)",
        "832 × 480 (16:9 480P · Recommended)",
        832,
        480,
    ),
    ResolutionOption(
        "v_480_832",
        "480 × 832 (9:16 480P 竖屏)",
        "480 × 832 (9:16 480P Vertical)",
        480,
        832,
    ),
    ResolutionOption(
        "v_1280_720",
        "1280 × 720 (16:9 720P 高清)",
        "1280 × 720 (16:9 720P HD)",
        1280,
        720,
    ),
    ResolutionOption(
        "v_720_1280",
        "720 × 1280 (9:16 720P 竖屏)",
        "720 × 1280 (9:16 720P Vertical)",
        720,
        1280,
    ),
    ResolutionOption(
        "v_1920_1088",
        "1920 × 1088 (16:9 1080P 超清)",
        "1920 × 1088 (16:9 1080P FHD)",
        1920,
        1088,
    ),
    ResolutionOption(
        "v_1088_1920",
        "1088 × 1920 (9:16 1080P 竖屏超清)",
        "1088 × 1920 (9:16 1080P Vertical FHD)",
        1088,
        1920,
    ),
    ResolutionOption(
        "v_640_640",
        "640 × 640 (1:1 480P 方形)",
        "640 × 640 (1:1 480P Square)",
        640,
        640,
    ),
    ResolutionOption(
        "v_960_960",
        "960 × 960 (1:1 720P 方形)",
        "960 × 960 (1:1 720P Square)",
        960,
        960,
    ),
    ResolutionOption(
        "v_1024_1024",
        "1024 × 1024 (1:1 1080P 方形)",
        "1024 × 1024 (1:1 1080P Square)",
        1024,
        1024,
    ),
]

IMAGE_RESOLUTIONS: List[ResolutionOption] = [
    ResolutionOption(
        "i_1024_1024",
        "1024 × 1024 (1:1 超清方图 · 推荐)",
        "1024 × 1024 (1:1 Square HD · Recommended)",
        1024,
        1024,
    ),
    ResolutionOption(
        "i_1344_768",
        "1344 × 768 (16:9 电影横幅)",
        "1344 × 768 (16:9 Cinematic Wide)",
        1344,
        768,
    ),
    ResolutionOption(
        "i_768_1344",
        "768 × 1344 (9:16 竖版海报)",
        "768 × 1344 (9:16 Vertical Poster)",
        768,
        1344,
    ),
    ResolutionOption(
        "i_1536_1024",
        "1536 × 1024 (3:2 单反摄影)",
        "1536 × 1024 (3:2 DSLR Photo)",
        1536,
        1024,
    ),
]

PRESET_TEMPLATES: List[PresetTemplate] = [
    PresetTemplate(
        modality=ModelModality.VIDEO_AUDIO,
        title_zh="[动漫] 新海诚风 · 盛夏樱花铁道口",
        title_en="[Anime] Makoto Shinkai · Cherry Blossom Railway Crossing",
        visual_zh=(
            "Masterpiece Makoto Shinkai anime style, 2D cel-shaded animation. A teenage girl in a Japanese sailor "
            "school uniform standing at a sunlit railway crossing in late spring. A green commuter train speeds past "
            "in front of her, creating a strong gust of wind that blows her long black hair and a flurry of pink "
            "cherry blossom petals across the frame. Dramatic lens flare, glowing cumulous clouds in a deep blue sky, "
            "vibrant cinematic lighting, smooth 24fps keyframe animation."
        ),
        soundscape=(
            "Metallic clacking of train wheels on railway tracks, rhythmic dinging of the railroad crossing warning "
            "bell, warm spring wind rustling through leaves, a soft gasp from the girl."
        ),
        music="Emotional and nostalgic solo piano melody joined by warm acoustic guitar and soaring cinematic strings.",
    ),
    PresetTemplate(
        modality=ModelModality.VIDEO_AUDIO,
        title_zh="[动漫] 飞碟社风 · 苍蓝雷光剑术对决",
        title_en="[Anime] ufotable Sakuga · Blue Lightning Sword Duel",
        visual_zh=(
            "High-budget ufotable anime action sakuga, dynamic fast-paced camera tracking. A silver-haired anime "
            "swordsman in a dark haori coat dashes across a shattered stone temple under a blood-red full moon, "
            "swinging a katana wreathed in crackling blue lightning and swirling water dragon effects. Sparks and "
            "glowing embers fly toward the camera in slow-motion impact frames, intense anime shading, dramatic motion blur."
        ),
        soundscape=(
            "Sharp metallic sword unsheathing and clashing clang, roaring thunder and crackling electric arcs, "
            "heavy stone debris crumbling, fierce battle cry."
        ),
        music="Epic dark orchestral battle music with fast taiko drums, intense choir, and distorted electric guitar riffs.",
    ),
    PresetTemplate(
        modality=ModelModality.VIDEO_AUDIO,
        title_zh="[写实] 冰岛巨型瀑布 FPV 穿越机航拍",
        title_en="[Realistic] Icelandic Waterfall FPV Drone Dive",
        visual_zh=(
            "FPV drone shot diving down a majestic Icelandic waterfall surrounded by lush green moss and basalt "
            "columns under golden hour sunlight, mist rising into a rainbow."
        ),
        soundscape="Roaring waterfall rushing water, wind whooshing past the camera, distant seabirds calling.",
        music="Epic cinematic acoustic guitar and soaring cello.",
    ),
    PresetTemplate(
        modality=ModelModality.IMAGE,
        title_zh="[生图] 东方赛博霓虹商业海报（含中文排版）",
        title_en="[Image] Cyberpunk Shanghai Neon Poster (Typography)",
        visual_zh=(
            "超清商业电影海报摄影，雨夜霓虹闪烁的未来上海外滩街道，一位身着机能风银色夹克的少女回眸凝视镜头，"
            "景深虚化光斑，顶部醒目发光现代中文字体排版写着“未来纪元 2026”，极致光影细节，8K画质。"
        ),
        visual_en=(
            "Ultra-HD commercial movie poster photography, futuristic rain-slicked Shanghai Bund street glowing with "
            "neon reflections at night, a young woman in a sleek silver techwear jacket looking back over her shoulder "
            'at the camera, creamy bokeh light orbs, bold glowing modern title typography at the top reading "FUTURE ERA 2026", '
            "cinematic lighting, 8K detail."
        ),
    ),
    PresetTemplate(
        modality=ModelModality.IMAGE,
        title_zh="[生图] 胶片质感午后咖啡馆肖像",
        title_en="[Image] Medium Format Film Afternoon Tokyo Cafe",
        visual_zh=(
            "Hasselblad medium format film photography, soft golden afternoon sunlight streaming through wooden "
            "blinds onto a cozy minimalist Tokyo cafe table, a ceramic pour-over coffee dripper with rising steam "
            "beside an open sketchbook, natural film grain, ultra-detailed textures."
        ),
    ),
    PresetTemplate(
        modality=ModelModality.LLM_VLM,
        title_zh="[推理] 为 AI 视频导演生成 3 组新海诚风分镜提示词",
        title_en="[Reasoning] Write 3 Makoto Shinkai Anime Storyboard Prompts",
        visual_zh=(
            "请帮我构思 3 组极具画面感的新海诚风格动画短片分镜，每组包含："
            "1) 英文 Visual & Camera 镜头提示词；2) Soundscape 环境音描述；3) Background Music 配乐描述。"
        ),
        visual_en=(
            "Please design 3 vivid Makoto Shinkai-style anime short film storyboards. For each shot include: "
            "1) Visual & Camera prompt; 2) Soundscape description; 3) Background Music description."
        ),
    ),
    PresetTemplate(
        modality=ModelModality.LLM_VLM,
        title_zh="[视觉] 深度解析图片构图并反推生图/生视频 Prompt",
        title_en="[Vision] Analyze Composition & Reverse-Engineer T2I/T2V Prompt",
        visual_zh="请仔细观察这张图片的主体、光影色调、镜头景别与艺术风格，先做简要中文分析，然后反推出一段高质量的英文生图/生视频 Prompt。",
        visual_en=(
            "Carefully examine the subject, lighting, color grading, camera framing, and artistic style of this image. "
            "Provide a brief breakdown first, then reverse-engineer a detailed English T2I / T2V generation prompt."
        ),
    ),
]


def build_default_comfy_preset_packs() -> List[ComfyPresetPackItem]:
    return [
        ComfyPresetPackItem(
            id="wan22_i2v_flf2v",
            _title="万相 Wan2.2 14B · 图生视频 + 首尾帧双工作流",
            _badge="新手首选 · 4步极速",
            _scenario="含「单图动起来」与「首尾双图丝滑过渡」2 套中文画布，G4 约 25 秒出片，纯官方内置节点零红框报错",
            approx_size_gb=35.4,
            workflows=[
                "01_Wan2.2_极速单图生视频(4步傻瓜版).json",
                "02_Wan2.2_首尾帧丝滑过渡(双图4步极速).json",
            ],
            installed_models=0,
            total_models=6,
        ),
        ComfyPresetPackItem(
            id="minimax_h3_i2v_flf2v",
            _title="MiniMax-H3 Turbo · 图生有声视频 + 首尾帧双工作流",
            _badge="自带立体声音效 · 8步加速",
            _scenario="含「单图生有声视频」与「首尾双图有声过渡」2 套极简画布，一次生成高清动态画面 + 同步环境音效/配乐/对白",
            approx_size_gb=39.1,
            workflows=[
                "03_MiniMax-H3_极速图生有声视频(单图带立体声).json",
                "04_MiniMax-H3_首尾帧有声过渡(双图带立体声).json",
            ],
            installed_models=0,
            total_models=5,
        ),
        ComfyPresetPackItem(
            id="ltx23_flf2v",
            _title="LTX-2.3 (22B) · 首尾帧电影级运镜有声工作流",
            _badge="电影推拉摇移 · 仅 2 个模型文件",
            _scenario="专为首尾关键帧大幅度镜头运动优化（如高空俯拍平滑推镜至低角度特写 + 自动合成配乐音轨）",
            approx_size_gb=36.3,
            workflows=["05_LTX-2.3_首尾帧电影运镜(双图极速带音效).json"],
            installed_models=0,
            total_models=2,
        ),
        ComfyPresetPackItem(
            id="hunyuan15_i2v_1080p",
            _title="混元 HunyuanVideo 1.5 · 单图直出 1080P 超分工作流",
            _badge="720P + 1080P 双路超清",
            _scenario="已默认激活潜空间超分管线，传 1 张图一键自动渲染 720P 原片与 1920×1080 超高清成片",
            approx_size_gb=43.5,
            workflows=["06_Hunyuan1.5_单图直出1080P超清视频.json"],
            installed_models=0,
            total_models=7,
        ),
    ]


COMFY_WEIGHT_SUBFOLDERS: List[str] = [
    "diffusion_models",
    "checkpoints",
    "loras",
    "vae",
    "text_encoders",
    "clip_vision",
    "controlnet",
    "upscale_models",
    "audio_encoders",
    "gguf",
]

GPU_CHOICES = [
    ("G4", "G4 · PRO 6000"),
    ("H100", "H100 · 80GB"),
    ("A100", "A100 · 80GB"),
    ("L4", "L4 · 24GB"),
    ("T4", "T4 · 16GB"),
]


def get_idle_timeout_choices() -> List[Tuple[int, str]]:
    return [
        (15, tr("15 分钟", "15 min")),
        (30, tr("30 分钟", "30 min")),
        (60, tr("60 分钟", "60 min")),
        (0, tr("关闭", "Off")),
    ]


IDLE_TIMEOUT_CHOICES = [
    (15, "15 分钟"),
    (30, "30 分钟"),
    (60, "60 分钟"),
    (0, "关闭"),
]

VIDEO_DURATION_PRESETS = [
    (90, "4s"),
    (124, "5s"),
    (192, "8s"),
    (243, "10s"),
    (294, "12s"),
    (362, "15s"),
]


# ─── String & Path Helpers ───────────────────────────────────────────────────

_EMOJI_RE = re.compile(
    "["
    "\U0001F1E6-\U0001F1FF"
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0000FE0F"
    "\U0000200D"
    "\U000020E3"
    "]+",
    flags=re.UNICODE,
)


def strip_emoji(text: str) -> str:
    if not text:
        return ""
    cleaned = _EMOJI_RE.sub("", text)
    cleaned = re.sub(r" {2,}", " ", cleaned)
    return cleaned.strip()


def snap_video_frames(val: int) -> int:
    snapped = int(round((val - 5) / 17.0)) * 17 + 5
    return max(90, min(362, snapped))


def format_duration(sec: float, compact: bool = False) -> str:
    s = max(0.0, float(sec))
    if s < 60.0:
        return f"{s:.1f}s" if (compact or is_en()) else f"{s:.1f} 秒"
    mins = int(s) // 60
    rem = s - mins * 60
    if compact:
        return f"{mins}m{rem:.0f}s"
    if is_en():
        return f"{mins}m {rem:.1f}s"
    return f"{mins}分{rem:.1f}秒"


def format_uptime_hms(seconds: int) -> str:
    s = max(0, int(seconds))
    h = s // 3600
    m = (s % 3600) // 60
    rem = s % 60
    return f"{h:02d}:{m:02d}:{rem:02d}"


def mask_url_display(text: str, mask_enabled: bool) -> str:
    if not mask_enabled or not text:
        return text
    out = re.sub(r"https?://[a-zA-Z0-9.-]+\.gradio\.live", "https://••••••••••••.gradio.live", text)
    out = re.sub(r"https?://[a-zA-Z0-9.-]+\.trycloudflare\.com", "https://••••••••••••.trycloudflare.com", out)
    return out


def mask_email_display(email: str, mask_enabled: bool) -> str:
    """Tiered email masking: 1st char visible daily, fully masked when privacy mode is on."""
    if not email:
        return ""
    if mask_enabled:
        return "••••••@••••" if "@" in email else "••••••"
    if "@" not in email:
        return f"{email[:1]}••••"
    local, domain = email.split("@", 1)
    prefix = local[:1] if local else ""
    return f"{prefix}••••@{domain}"


def mask_sensitive_text(
    text: str,
    mask_enabled: bool,
    known_secrets: Optional[List[str]] = None,
) -> str:
    """Redact tunnel URLs, API keys, HF tokens, emails, and VM endpoints in logs/status."""
    if not mask_enabled or not text:
        return text
    out = mask_url_display(text, True)
    out = re.sub(r"sk-colab-[A-Za-z0-9_-]{4,}", "sk-colab-••••••••••••", out)
    out = re.sub(r"hf_[A-Za-z0-9]{6,}", "hf_••••••••••••", out)
    out = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "••••••@••••", out)
    out = re.sub(r"\bm-s-[A-Za-z0-9_-]{4,}\b", "m-s-••••••", out)
    for secret in known_secrets or []:
        if isinstance(secret, str):
            s = secret.strip()
            if len(s) >= 4:
                out = out.replace(s, "••••••••")
    return out


def get_project_or_bundle_root() -> Path:
    """Locate repository root (in source mode) or PyInstaller bundle directory (in .exe mode)."""
    if getattr(sys, "frozen", False):
        if hasattr(sys, "_MEIPASS"):
            return Path(sys._MEIPASS)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resolve_resource_path(filename: str) -> Path:
    """Find bundled resource (app.py, colab_bridge.py, OmniHub_Server.ipynb, AppIcon.ico)."""
    candidates = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / filename)
        candidates.append(exe_dir / "_internal" / filename)
        if hasattr(sys, "_MEIPASS"):
            candidates.append(Path(sys._MEIPASS) / filename)
    win_dir = Path(__file__).resolve().parent
    repo_root = win_dir.parent
    candidates.extend([
        repo_root / filename,
        win_dir / filename,
        win_dir / "assets" / filename,
    ])
    for p in candidates:
        if p.exists():
            return p
    return candidates[0]


def get_app_config_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        root = Path(base) / "OmniHub" if base else (Path.home() / "AppData" / "Local" / "OmniHub")
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support" / "OmniHub"
    else:
        root = Path.home() / ".config" / "OmniHub"
    root.mkdir(parents=True, exist_ok=True)
    return root


_CUSTOM_LOCAL_SAVE_DIR: Optional[Path] = None


def get_default_local_save_dir(create: bool = False) -> Path:
    """Return platform default local media output directory."""
    if sys.platform == "darwin":
        save_dir = Path.home() / "Movies" / "OmniHub"
    else:
        xdg_videos = os.environ.get("XDG_VIDEOS_DIR", "").strip()
        if xdg_videos and Path(xdg_videos).is_dir():
            videos_root = Path(xdg_videos)
        else:
            videos_root = Path.home() / "Videos"
            if not videos_root.exists():
                videos_root = Path(os.path.expanduser("~")) / "Videos"
        save_dir = videos_root / "OmniHub"
    if create:
        save_dir.mkdir(parents=True, exist_ok=True)
    return save_dir


def set_custom_local_save_dir(path_str: Optional[str]) -> Tuple[bool, str, Path]:
    """Configure or reset the local media output directory, validating writability."""
    global _CUSTOM_LOCAL_SAVE_DIR
    cleaned = str(path_str or "").strip()
    if not cleaned:
        _CUSTOM_LOCAL_SAVE_DIR = None
        return True, "", get_default_local_save_dir(create=True)
    try:
        expanded = os.path.expanduser(cleaned)
        target = Path(expanded).resolve()
    except Exception as exc:
        return False, tr(f"目录路径无效：{exc}", f"Invalid directory path: {exc}"), get_local_save_dir()
    if target.exists() and not target.is_dir():
        return (
            False,
            tr("所选路径不是文件夹，请选择有效的目录。", "Selected path is not a directory."),
            get_local_save_dir(),
        )
    try:
        target.mkdir(parents=True, exist_ok=True)
    except Exception as exc:
        return (
            False,
            tr(f"无法创建或访问该目录：{exc}", f"Cannot create or access directory: {exc}"),
            get_local_save_dir(),
        )
    _CUSTOM_LOCAL_SAVE_DIR = target
    return True, "", target


def get_local_save_dir() -> Path:
    """Active local media output directory (custom directory if configured, else platform default)."""
    if _CUSTOM_LOCAL_SAVE_DIR is not None:
        try:
            _CUSTOM_LOCAL_SAVE_DIR.mkdir(parents=True, exist_ok=True)
            return _CUSTOM_LOCAL_SAVE_DIR
        except OSError:
            pass
    return get_default_local_save_dir(create=True)


def get_legacy_media_dirs() -> List[Path]:
    dirs: List[Path] = []
    seen = set()

    def _append_unique(p: Path) -> None:
        try:
            key = str(p.resolve())
        except Exception:
            key = str(p)
        if key not in seen:
            seen.add(key)
            dirs.append(p)

    _append_unique(get_local_save_dir())
    default_dir = get_default_local_save_dir(create=False)
    if default_dir.is_dir():
        _append_unique(default_dir)
    for name in ("OmniHub", "Colab_AI_Studio"):
        d = default_dir.parent / name
        if d.is_dir():
            _append_unique(d)
    return dirs


def open_path_in_os(path: Path, reveal: bool = False) -> None:
    """Open file/folder in Explorer (Windows), Finder (macOS), or File Manager (Linux)."""
    import subprocess

    target = Path(path).resolve()
    try:
        if sys.platform == "win32":
            if reveal and target.is_file():
                subprocess.Popen(["explorer", f"/select,{str(target)}"])
            else:
                os.startfile(str(target))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            if reveal and target.is_file():
                subprocess.Popen(["open", "-R", str(target)])
            else:
                subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target.parent if reveal and target.is_file() else target)])
    except Exception:
        pass
