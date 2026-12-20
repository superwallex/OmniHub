"""
Local HTTP + SSE + Media Range Bridge Server for the OmniHub WebView2 UI.
Serves static compiled Vite assets from windows_app/web_dist/ and bridges
all REST/SSE actions directly to OmniHubViewModel in pure Python.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import queue
import re
import threading
import time
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from windows_app.models import (
    COMFY_WEIGHT_SUBFOLDERS,
    CURATED_HUB_MODELS,
    GPU_CHOICES,
    IMAGE_RESOLUTIONS,
    PRESET_TEMPLATES,
    VIDEO_RESOLUTIONS,
    ComfyOutputMediaItem,
    evaluate_colab_gpu_compatibility,
    get_default_local_save_dir,
    get_idle_timeout_choices,
    get_local_save_dir,
    get_legacy_media_dirs,
    infer_source_channel,
    is_en,
    mask_sensitive_text,
    open_path_in_os,
    resolve_resource_path,
)
from windows_app import ai_studio_client
from windows_app.i18n import SUPPORTED_LANGUAGES, localize_text, normalize_lang
from windows_app.security import check_windows_hello_available
from windows_app.viewmodel import OmniHubViewModel

_UNLOCK_ALLOWED_ACTIONS = {
    "unlock_app_passcode",
    "unlock_app_hello",
    "forgot_passcode_wipe_reset",
    "refresh_windows_hello",
    "lock_app",
    "confirm_app_close",
    "minimize_app_window",
    "dismiss_close_prompt",
    "toggle_language",
    "set_language",
    "set_theme",
    "embedded_notebooklm_sync",
    "embedded_aistudio_sync",
    "embedded_flow_sync",
}


def _resolve_web_dist_dir() -> Path:
    p = resolve_resource_path("windows_app/web_dist")
    if p.exists() and (p / "index.html").is_file():
        return p
    local = Path(__file__).resolve().parent / "web_dist"
    if local.exists():
        return local
    return p


def _media_url_for(p: Optional[Path]) -> Optional[str]:
    if p is None:
        return None
    return "/api/media?path=" + urllib.parse.quote(str(p), safe="")


def _is_allowed_media_path(target: Path, vm: Any = None) -> bool:
    try:
        resolved = target.resolve()
    except Exception:
        return False
    roots = [get_local_save_dir()] + list(get_legacy_media_dirs())
    if vm is not None and hasattr(vm, "_get_registered_archive_dirs"):
        try:
            for arc_root, _owner_pid in vm._get_registered_archive_dirs():
                roots.append(arc_root)
        except Exception:
            pass
    for root in roots:
        try:
            r = root.resolve()
            if resolved == r or r in resolved.parents:
                return resolved.is_file()
        except Exception:
            continue
    return False


def _serialize_model_spec(m: Any) -> Dict[str, Any]:
    en = is_en()
    is_gguf = ("gguf" in m.id.lower()) or ("gguf" in m.repo_id.lower())
    fit = evaluate_colab_gpu_compatibility(
        m.approx_size_gb,
        m.modality.value,
        model_id=m.id,
        repo_id=m.repo_id,
        is_gguf=is_gguf,
    )
    return {
        "id": m.id,
        "name": m.name,
        "repo_id": m.repo_id,
        "badge": m.badge,
        "summary": m.summary,
        "source_channel": m.source_channel or infer_source_channel(m.repo_id, is_custom=m.is_custom),
        "gpu_fit": {
            "min_vram_gb": fit["min_vram_gb"],
            "recommended_gpus": fit["recommended_gpus"],
            "gpu_advice": fit["gpu_advice_en"] if en else fit["gpu_advice_zh"],
            "gpu_matrix": fit["gpu_matrix"],
        },
        "approx_size_gb": m.approx_size_gb,
        "modality": m.modality.value,
        "category_tag": m.category_tag,
        "default_ctx_k": m.default_ctx_k,
        "min_ctx_k": m.min_ctx_k,
        "max_ctx_k": m.max_ctx_k,
        "supports_vision": m.supports_vision,
        "supports_thinking": m.supports_thinking,
        "is_custom": m.is_custom,
        "default_steps": int(getattr(m, "default_steps", 25) or 25),
        "modes": [
            {
                "id": md.id,
                "title": md.title,
                "subtitle": md.subtitle,
                "icon": md.icon,
            }
            for md in m.modes
        ],
    }


def _serialize_curated_hub_models(vm: OmniHubViewModel) -> List[Dict[str, Any]]:
    en = is_en()
    installed_repos = {m.repo_id.strip().lower() for m in vm.all_available_models}
    out: List[Dict[str, Any]] = []
    for item in CURATED_HUB_MODELS:
        fit = evaluate_colab_gpu_compatibility(
            float(item.get("approx_size_gb") or 0.0),
            str(item.get("modality") or "llm_vlm"),
            repo_id=str(item.get("repo_id") or ""),
            is_gguf=bool(item.get("is_gguf", False)),
        )
        out.append(
            {
                "repo_id": item["repo_id"],
                "name": item["name"],
                "source_channel": item["source_channel"],
                "modality": item["modality"],
                "category": item["category"],
                "is_gguf": bool(item.get("is_gguf", False)),
                "file_pattern": item.get("file_pattern") or "",
                "approx_size_gb": float(item.get("approx_size_gb") or 0.0),
                "param_label": item.get("param_label") or "",
                "summary": item["summary_en"] if en else item["summary_zh"],
                "requires_hf_token": bool(item.get("requires_hf_token", False)),
                "installed": item["repo_id"].strip().lower() in installed_repos,
                "gpu_fit": {
                    "min_vram_gb": fit["min_vram_gb"],
                    "recommended_gpus": fit["recommended_gpus"],
                    "gpu_advice": fit["gpu_advice_en"] if en else fit["gpu_advice_zh"],
                    "gpu_matrix": fit["gpu_matrix"],
                },
            }
        )
    return out


def serialize_vm_state(vm: OmniHubViewModel) -> Dict[str, Any]:
    with vm._state_lock:
        locked = bool(getattr(vm, "app_locked", False))
        cur_media = vm.current_media_path if not locked else None
        cur_media_is_img = bool(
            cur_media is not None
            and cur_media.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
        )
        cur_media_is_aud = bool(
            cur_media is not None
            and cur_media.suffix.lower() in {".wav", ".mp3", ".flac", ".m4a", ".ogg"}
        )
        cur_elapsed = vm.media_elapsed_map.get(cur_media.name) if cur_media else None
        known_secrets = [
            s
            for s in (vm.api_access_key, vm.admin_password, vm.hf_token, vm.account_email, getattr(vm, "ai_studio_api_key", ""))
            if isinstance(s, str) and len(s.strip()) >= 4
        ]
        if vm.mask_server_url or locked:
            masked_sessions = [
                {
                    **sess,
                    "endpoint": "m-s-••••••" if sess.get("endpoint") else "",
                }
                for sess in vm.active_sessions
            ]
        else:
            masked_sessions = list(vm.active_sessions)

        state_dict: Dict[str, Any] = {
            "language": vm.language,
            "supported_languages": SUPPORTED_LANGUAGES,
            "theme_id": vm.theme_id,
            "dark_mode": vm.dark_mode,
            "app_lock": vm.app_lock_snapshot() if hasattr(vm, "app_lock_snapshot") else {"enabled": False, "has_passcode": False, "locked": False, "unlock_method": "passcode", "auto_lock_minutes": 15, "windows_hello_available": False, "windows_hello_status": "", "dpapi_supported": False},
            "active_nav_page": vm.active_nav_page,
            "model_category_filter": vm.model_category_filter,
            "has_seen_onboarding": vm.has_seen_onboarding,
            "cli_logged_in": vm.cli_logged_in,
            "account_email": vm.display_account_label if (vm.mask_server_url or locked) else vm.account_email,
            "display_account_label": vm.display_account_label,
            "show_oauth_code_input": vm.show_oauth_code_input if not locked else False,
            "is_waking_colab": vm.is_waking_colab,
            "is_releasing_colab": vm.is_releasing_colab,
            "is_connected": vm.is_connected,
            "colab_server_url": "" if locked else vm.colab_server_url,
            "masked_server_url": vm.masked_url(vm.colab_server_url),
            "mask_server_url": vm.mask_server_url,
            "admin_password": "" if locked else vm.admin_password,
            "wake_gpu_choice": vm.wake_gpu_choice,
            "gpu_choices": [{"id": gid, "label": glbl} for gid, glbl in GPU_CHOICES],
            "gpu_name": vm.gpu_name,
            "vram_used_gb": round(vm.vram_used_gb, 2),
            "vram_total_gb": round(vm.vram_total_gb, 2),
            "vram_free_gb": round(vm.vram_free_gb, 2),
            "ram_used_gb": round(vm.ram_used_gb, 2),
            "ram_total_gb": round(vm.ram_total_gb, 2),
            "ram_free_gb": round(vm.ram_free_gb, 2),
            "disk_used_gb": round(vm.disk_used_gb, 2),
            "disk_total_gb": round(vm.disk_total_gb, 2),
            "disk_free_gb": round(vm.disk_free_gb, 2),
            "shm_total_gb": round(vm.shm_total_gb, 2),
            "shm_free_gb": round(vm.shm_free_gb, 2),
            "drive_total_gb": round(vm.drive_total_gb, 2),
            "drive_free_gb": round(vm.drive_free_gb, 2),
            "drive_persisted": vm.drive_persisted,
            "drive_config_ready": vm.drive_config_ready,
            "drive_config_mode": vm.drive_config_mode,
            "drive_client_id_masked": vm.drive_client_id_masked,
            "drive_auth_busy": vm.drive_auth_busy,
            "drive_auth_message": vm.drive_auth_message,
            "drive_auth_error": vm.drive_auth_error,
            "vram_history_pct": list(vm.vram_history_pct),
            "ram_history_pct": list(vm.ram_history_pct),
            "disk_history_pct": list(vm.disk_history_pct),
            "combined_chart_mode": vm.combined_chart_mode,
            "display_remaining_cu": round(vm.display_remaining_cu, 2),
            "official_cu_balance": vm.official_cu_balance,
            "official_burn_rate": round(vm.official_burn_rate, 2) if vm.official_burn_rate is not None else None,
            "display_burn_rate": round(vm.display_burn_rate, 2),
            "uptime_seconds": vm.uptime_seconds,
            "active_vm_count": vm.active_vm_count,
            "active_sessions": masked_sessions,
            "keepalive_proxy_ws_connected": vm.keepalive_proxy_ws_connected,
            "idle_timeout_minutes": vm.idle_timeout_minutes,
            "idle_remaining_seconds": vm.idle_remaining_seconds,
            "idle_choices": [{"minutes": mins, "label": lbl} for mins, lbl in get_idle_timeout_choices()],
            "all_models": [
                _serialize_model_spec(m)
                for m in vm.all_available_models
            ],
            "curated_hub_models": _serialize_curated_hub_models(vm),
            "selected_model_id": vm.selected_model_id,
            "task_mode_id": vm.task_mode_id,
            "model_files": [
                {
                    "name": f.name,
                    "desc": f.desc,
                    "exists": f.exists,
                    "size_gb": round(f.size_gb, 2),
                }
                for f in vm.model_files
            ],
            "downloaded_count": vm.downloaded_count,
            "total_count": vm.total_count,
            "all_downloaded": vm.all_downloaded,
            "total_size_gb": round(vm.total_size_gb, 2),
            "is_downloading_weights": vm.is_downloading_weights,
            "is_verifying_weights": vm.is_verifying_weights,
            "is_loading_model": vm.is_loading_model,
            "downloading_model_id": vm.downloading_model_id,
            "loading_model_id": vm.loading_model_id,
            "model_task_progress": vm.model_task_progress,
            "model_action_error": mask_sensitive_text(vm.model_action_error, vm.mask_server_url, known_secrets),
            "loaded_model_ids": list(vm.loaded_model_ids),
            "loaded_models_detail": [
                {"id": d.id, "name": d.name, "vram_gb": float(d.vram_gb or 0.0)}
                for d in vm.loaded_models_detail
            ],
            "is_selected_model_loaded_in_vram": vm.is_selected_model_loaded_in_vram,
            "loaded_context_length": vm.loaded_context_length,
            "context_length_k": vm.context_length_k,
            "hf_token": vm.hf_token,
            "drive_backup_models": vm.drive_backup_models,
            "drive_backup_pending_count": vm.drive_backup_pending_count,
            "drive_backup_completed_count": vm.drive_backup_completed_count,
            "drive_backup_total_count": vm.drive_backup_total_count,
            "drive_backup_current_file": vm.drive_backup_current_file,
            "drive_backup_paused_reason": vm.drive_backup_paused_reason,
            "local_gateway_enabled": vm.local_gateway_enabled,
            "local_gateway_port": vm.local_gateway_port,
            "local_gateway_url": vm.local_gateway_url,
            "local_gateway_running": vm.local_gateway_running,
            "local_gateway_error": vm.local_gateway_error,
            "local_gateway_forwarded": vm.local_gateway_forwarded,
            "sse_keepalive_enabled": vm.sse_keepalive_enabled,
            "sse_keepalive_interval_sec": vm.sse_keepalive_interval_sec,
            "gateway_probe_busy": vm.gateway_probe_busy,
            "gateway_probe_ok": vm.gateway_probe_ok,
            "gateway_probe_message": vm.gateway_probe_message,
            "api_access_key": vm.api_access_key,
            "claude_project_dir": vm.claude_project_dir,
            "claude_cli_installed": vm.claude_cli_installed,
            "claude_cli_version": vm.claude_cli_version,
            "claude_desktop_installed": vm.claude_desktop_installed,
            "claude_settings_has_backup": vm.claude_settings_has_backup,
            "current_claude_model_repo": vm.current_claude_model_repo(),
            "claude_env_vars": vm.current_claude_env_vars(use_local_gateway=True),
            "visual_prompt": vm.visual_prompt,
            "soundscape_prompt": vm.soundscape_prompt,
            "music_prompt": vm.music_prompt,
            "audio_duration": float(getattr(vm, "audio_duration", 15.0) or 15.0),
            "audio_lyrics": str(getattr(vm, "audio_lyrics", "") or ""),
            "audio_voice": str(getattr(vm, "audio_voice", "Vivian") or "Vivian"),
            "audio_gemini_model": str(
                getattr(vm, "audio_gemini_model", ai_studio_client.DEFAULT_GEMINI_TTS_MODEL)
                or ai_studio_client.DEFAULT_GEMINI_TTS_MODEL
            ),
            "gemini_tts_models": ai_studio_client.get_gemini_tts_models_with_pricing(),
            "gemini_tts_usage": vm.get_gemini_tts_usage_snapshot(),
            "audio_gemini_voice": str(getattr(vm, "audio_gemini_voice", "Kore") or "Kore"),
            "active_gemini_custom_voice_id": str(getattr(vm, "active_gemini_custom_voice_id", "") or ""),
            "gemini_custom_voices": list(getattr(vm, "gemini_custom_voices", []) or []),
            "audio_language": str(getattr(vm, "audio_language", "Auto") or "Auto"),
            "audio_instruct": str(getattr(vm, "audio_instruct", "") or ""),
            "audio_ref_text": str(getattr(vm, "audio_ref_text", "") or ""),
            "audio_cfg_scale": float(getattr(vm, "audio_cfg_scale", 4.5) or 4.5),
            "audio_exaggeration": float(
                getattr(vm, "audio_exaggeration", 0.5)
                if getattr(vm, "audio_exaggeration", None) is not None
                else 0.5
            ),
            "audio_pace_cfg": float(
                getattr(vm, "audio_pace_cfg", 0.5)
                if getattr(vm, "audio_pace_cfg", None) is not None
                else 0.5
            ),
            "active_clone_voice_id": str(getattr(vm, "active_clone_voice_id", "") or ""),
            "clone_voice_presets": [
                {
                    **dict(p),
                    "audio_url": f"/api/clone_voices/audio?id={urllib.parse.quote(str(p.get('id') or ''))}",
                }
                for p in (getattr(vm, "clone_voice_presets", []) or [])
                if isinstance(p, dict)
            ],
            "gemini_tts_voices": list(ai_studio_client.GEMINI_TTS_VOICES),
            "video_resolutions": [
                {"id": r.id, "label": r.label, "width": r.width, "height": r.height}
                for r in VIDEO_RESOLUTIONS
            ],
            "image_resolutions": [
                {"id": r.id, "label": r.label, "width": r.width, "height": r.height}
                for r in IMAGE_RESOLUTIONS
            ],
            "selected_video_res_id": vm.selected_video_res.id,
            "selected_image_res_id": vm.selected_image_res.id,
            "num_frames": vm.num_frames,
            "inference_steps": vm.inference_steps,
            "seed": vm.seed,
            "randomize_seed": vm.randomize_seed,
            "batch_count": vm.batch_count,
            "denoising_strength": vm.denoising_strength,
            "enable_thinking": vm.enable_thinking,
            "max_new_tokens": vm.max_new_tokens,
            "temperature": vm.temperature,
            "top_p": vm.top_p,
            "reasoning_effort": vm.reasoning_effort,
            "is_generating": vm.is_generating,
            "progress_value": vm.progress_value,
            "current_job_elapsed": round(vm.current_job_elapsed, 1),
            "chat_history": [
                {
                    "id": t.turn_id,
                    "role": t.role,
                    "content": t.content,
                    "thinking": t.thinking,
                    "has_image": t.has_image,
                    "timestamp": "",
                }
                for t in vm.chat_history
            ],
            "preset_templates": [
                {
                    "id": f"preset_{idx}",
                    "title": tpl.title,
                    "modality": tpl.modality.value,
                    "visual": tpl.visual,
                    "soundscape": tpl.soundscape,
                    "music": tpl.music,
                }
                for idx, tpl in enumerate(PRESET_TEMPLATES)
            ],
            "local_media_dir": str(get_local_save_dir()),
            "default_local_media_dir": str(get_default_local_save_dir(create=False)),
            "local_media_items": [
                {
                    "filename": it.filename,
                    "path": str(it.path),
                    "url": _media_url_for(it.path) or "",
                    "is_image": it.is_image,
                    "is_audio": bool(getattr(it, "is_audio", False)),
                    "size_mb": round(float(getattr(it, "size_mb", 0.0) or 0.0), 2),
                    "created_ts": it.created_ts,
                    "elapsed_seconds": it.elapsed_seconds,
                    "category": getattr(it, "category", "none"),
                    "is_uploaded": bool(getattr(it, "is_uploaded", False)),
                    "collections": list(getattr(it, "collections", []) or []),
                    "project_id": str(getattr(it, "project_id", "proj_default") or "proj_default"),
                }
                for it in vm.local_media_items
            ],
            "media_collections": [dict(c) for c in getattr(vm, "media_collections", [])],
            "media_projects": [dict(p) for p in getattr(vm, "media_projects", [])],
            "active_media_project_id": str(getattr(vm, "active_media_project_id", "proj_default") or "proj_default"),
            "ai_studio_key_configured": bool(str(getattr(vm, "ai_studio_api_key", "") or "").strip()),
            "ai_studio_api_key_masked": (
                f"{vm.ai_studio_api_key[:6]}••••{vm.ai_studio_api_key[-4:]}"
                if len(getattr(vm, "ai_studio_api_key", "")) >= 12
                else ("••••" if getattr(vm, "ai_studio_api_key", "") else "")
            ),
            "ai_studio_test_busy": bool(getattr(vm, "ai_studio_test_busy", False)),
            "ai_studio_test_ok": getattr(vm, "ai_studio_test_ok", None),
            "ai_studio_test_message": str(getattr(vm, "ai_studio_test_message", "") or ""),
            "local_research_dir": str(vm.get_local_research_dir()),
            "default_local_research_dir": str(vm.get_default_local_research_dir()),
            "research_notebook_engine": getattr(vm, "research_notebook_engine", "google_notebooklm"),
            "embedded_notebooklm_supported": bool(getattr(vm, "embedded_notebooklm_supported", False)),
            "agent_workbench_mode": getattr(vm, "agent_workbench_mode", "claude_code"),
            "embedded_aistudio_supported": bool(getattr(vm, "embedded_aistudio_supported", False)),
            "embedded_flow_supported": bool(getattr(vm, "embedded_flow_supported", False)),
            "flow_auto_capture_video": bool(getattr(vm, "flow_auto_capture_video", True)),
            "flow_intercept_downloads": bool(getattr(vm, "flow_intercept_downloads", True)),
            "flow_download_threads": int(getattr(vm, "flow_download_threads", 4)),
            "flow_archive_dir": str(getattr(vm, "flow_archive_dir", "") or ""),
            "effective_flow_archive_dir": str(vm.resolve_flow_archive_dir(create=False)) if hasattr(vm, "resolve_flow_archive_dir") else str(get_local_save_dir()),
            "flow_archive_status": vm.flow_archive_manager.snapshot() if hasattr(vm, "flow_archive_manager") else {
                "active_downloads": [],
                "recent_archived": [],
                "recent_detected": [],
                "total_archived_count": 0,
                "active_count": 0,
            },
            "research_tasks": [dict(t) for t in getattr(vm, "research_tasks", [])],
            "notebooks": vm.notebook_store.snapshot() if hasattr(vm, "notebook_store") else {"active_notebook_id": "", "notebooks": []},
            "custom_open_tools": [dict(t) for t in getattr(vm, "custom_open_tools", [])],
            "open_tools_runtime": dict(getattr(vm, "open_tools_runtime", {})),
            "trash_media_items": [
                {
                    "trash_id": t.trash_id,
                    "filename": t.filename,
                    "path": str(t.path),
                    "original_dir": t.original_dir,
                    "url": _media_url_for(t.path) or "",
                    "is_image": t.is_image,
                    "is_audio": bool(getattr(t, "is_audio", False)),
                    "size_mb": round(float(t.size_mb or 0.0), 2),
                    "deleted_ts": t.deleted_ts,
                    "elapsed_seconds": t.elapsed_seconds,
                }
                for t in vm.trash_media_items
            ],
            "current_media_path": str(cur_media) if cur_media else None,
            "current_media_url": _media_url_for(cur_media),
            "current_media_is_image": cur_media_is_img,
            "current_media_is_audio": cur_media_is_aud,
            "current_media_elapsed": cur_elapsed,
            "comfy_running": vm.comfy_running,
            "comfy_starting": vm.comfy_starting,
            "comfy_syncing_drive": vm.comfy_syncing_drive,
            "comfy_downloading_weight": vm.comfy_downloading_weight,
            "comfy_installing_pack_id": vm.comfy_installing_pack_id,
            "comfy_progress": vm.comfy_progress,
            "comfy_status_message": localize_text(vm.comfy_status_message, vm.language),
            "comfy_public_url": vm.comfy_public_url,
            "masked_comfy_public_url": vm.masked_url(vm.comfy_public_url),
            "comfy_local_url": vm.comfy_local_url,
            "comfy_proxy_port": vm.comfy_proxy_port,
            "comfy_proxy_legacy_fallback": vm.comfy_proxy_legacy_fallback,
            "comfy_queue_running": vm.comfy_queue_running,
            "comfy_queue_pending": vm.comfy_queue_pending,
            "comfy_custom_nodes_count": vm.comfy_custom_nodes_count,
            "comfy_models_count": vm.comfy_models_count,
            "comfy_workflows_count": vm.comfy_workflows_count,
            "comfy_unload_others_on_start": vm.comfy_unload_others_on_start,
            "comfy_preset_packs": [
                {
                    "id": p.id,
                    "title": p.title,
                    "badge": p.badge,
                    "scenario": p.scenario,
                    "approx_size_gb": p.approx_size_gb,
                    "installed_models": p.installed_models,
                    "total_models": p.total_models,
                    "ready": p.ready,
                    "is_primary_recommended": p.is_primary_recommended,
                    "workflows": list(p.workflows),
                }
                for p in vm.comfy_preset_packs
            ],
            "comfy_recent_outputs": [
                {
                    "rel_path": o.rel_path,
                    "filename": o.filename,
                    "media_type": o.media_type,
                    "size_mb": round(o.size_mb, 2),
                }
                for o in vm.comfy_recent_outputs
            ],
            "comfy_weight_subfolders": list(COMFY_WEIGHT_SUBFOLDERS),
            "polling_config": {
                "gpu_pool": list(vm.polling_config.gpu_pool),
                "interval_sec": vm.polling_config.interval_sec,
                "max_attempts_per_wave": vm.polling_config.max_attempts_per_wave,
                "max_wave_minutes": vm.polling_config.max_wave_minutes,
                "cooldown_minutes": vm.polling_config.cooldown_minutes,
                "max_waves": vm.polling_config.max_waves,
                "risk_warnings": vm.polling_config.risk_warnings(),
            },
            "polling_state": vm.polling_controller.snapshot(),
            "gmail_config": {
                "enabled": vm.gmail_config.enabled,
                "smtp_host": vm.gmail_config.smtp_host,
                "smtp_port": vm.gmail_config.smtp_port,
                "sender_email": vm.display_account_label if (vm.mask_server_url and vm.gmail_config.sender_email) else vm.gmail_config.sender_email,
                "app_password": vm.gmail_config.app_password,
                "recipient_email": vm.display_account_label if (vm.mask_server_url and vm.gmail_config.recipient_email) else vm.gmail_config.recipient_email,
                "effective_sender": vm.display_account_label if vm.mask_server_url else (vm.gmail_config.sender_email or vm.account_email),
                "effective_recipient": vm.display_account_label if vm.mask_server_url else (vm.gmail_config.recipient_email or vm.account_email),
            },
            "desktop_notify_enabled": vm.desktop_notify_enabled,
            "manual_auth_required": vm.manual_auth_required,
            "last_connection_event": vm.last_connection_event,
            "orphan_guard": {
                "active": vm.orphan_guard_active,
                "remaining_sec": (
                    max(0, int(round(vm.orphan_guard_deadline_ts - time.time())))
                    if vm.orphan_guard_active
                    else 0
                ),
                "gpu": vm.orphan_guard_gpu,
                "reason": vm.orphan_guard_reason,
                "event_ts": vm.orphan_guard_event_ts,
                "burn_rate": round(vm.display_burn_rate, 2),
            },
            "vram_policy": vm.vram_policy,
            "idle_reclaim_minutes": vm.idle_reclaim_minutes,
            "tasks": vm.task_engine.snapshot(),
            "agent_workbench": vm.agent_workbench.snapshot(),
            "status_message": localize_text(
                mask_sensitive_text(vm.status_message, vm.mask_server_url, known_secrets),
                vm.language,
            ),
            "close_prompt": {
                "open": vm.close_prompt_open,
                "blocked": vm.close_prompt_blocked,
                "gpu_items": [localize_text(x, vm.language) for x in vm.close_prompt_gpu_items],
                "task_items": [localize_text(x, vm.language) for x in vm.close_prompt_task_items],
            },
            "live_console_lines": [] if locked else [
                localize_text(mask_sensitive_text(line, vm.mask_server_url, known_secrets), vm.language)
                for line in vm.live_console_lines[-400:]
            ],
        }
        if locked:
            state_dict["hf_token"] = ""
            state_dict["api_access_key"] = ""
            state_dict["ai_studio_api_key_masked"] = ""
            state_dict["claude_env_vars"] = {}
            state_dict["local_media_items"] = []
            state_dict["trash_media_items"] = []
            state_dict["research_tasks"] = []
            state_dict["notebooks"] = {"active_notebook_id": "", "notebooks": []}
            state_dict["agent_workbench"] = {
                "projects": [],
                "sessions": [],
                "active_session_id": "",
                "running_count": 0,
                "waiting_approval_count": 0,
            }
            if isinstance(state_dict.get("gmail_config"), dict):
                state_dict["gmail_config"]["app_password"] = ""
                state_dict["gmail_config"]["sender_email"] = ""
                state_dict["gmail_config"]["recipient_email"] = ""
        return state_dict


class WebStudioServer:
    """Hosts the built React SPA and REST/SSE bridge for OmniHubViewModel."""

    def __init__(
        self,
        vm: OmniHubViewModel,
        host: str = "127.0.0.1",
        port: int = 0,
        directory_picker: Optional[Callable[[], Optional[str]]] = None,
        comfy_window_opener: Optional[Callable[[str], bool]] = None,
        notebooklm_window_opener: Optional[Callable[[str], bool]] = None,
        embedded_notebooklm_handler: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
        aistudio_window_opener: Optional[Callable[[str], bool]] = None,
        embedded_aistudio_handler: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
        flow_window_opener: Optional[Callable[[str], bool]] = None,
        embedded_flow_handler: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
        workspace_window_opener: Optional[Callable[[str, str, str], bool]] = None,
    ) -> None:
        self.vm = vm
        self.host = host
        self.requested_port = port
        self.directory_picker = directory_picker
        self.comfy_window_opener = comfy_window_opener
        self.notebooklm_window_opener = notebooklm_window_opener
        self.embedded_notebooklm_handler = embedded_notebooklm_handler
        self.aistudio_window_opener = aistudio_window_opener
        self.embedded_aistudio_handler = embedded_aistudio_handler
        self.flow_window_opener = flow_window_opener
        self.embedded_flow_handler = embedded_flow_handler
        self.workspace_window_opener = workspace_window_opener
        self.web_dist = _resolve_web_dist_dir()
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._subs_lock = threading.Lock()
        self._subscribers: List[queue.Queue] = []
        self._notify_timer: Optional[threading.Timer] = None
        self._notify_lock = threading.Lock()

        for sig in (
            vm.state_changed,
            vm.telemetry_changed,
            vm.console_changed,
            vm.chat_changed,
            vm.media_list_changed,
            vm.media_selected,
            vm.theme_changed,
            vm.language_changed,
        ):
            sig.connect(self._schedule_broadcast)

    @property
    def port(self) -> int:
        if self._httpd is not None:
            return int(self._httpd.server_address[1])
        return self.requested_port

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def _schedule_broadcast(self, *_args: Any) -> None:
        with self._notify_lock:
            if self._notify_timer is not None:
                return
            t = threading.Timer(0.05, self._flush_broadcast)
            t.daemon = True
            self._notify_timer = t
            t.start()

    def _flush_broadcast(self) -> None:
        with self._notify_lock:
            self._notify_timer = None
        try:
            payload = json.dumps(serialize_vm_state(self.vm), ensure_ascii=False)
        except Exception:
            return
        with self._subs_lock:
            dead: List[queue.Queue] = []
            for q in self._subscribers:
                try:
                    if q.qsize() > 8:
                        while not q.empty():
                            q.get_nowait()
                    q.put_nowait(payload)
                except Exception:
                    dead.append(q)
            for dq in dead:
                if dq in self._subscribers:
                    self._subscribers.remove(dq)

    def start(self) -> str:
        if self._httpd is not None:
            return self.base_url

        parent = self

        class _Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                return

            def _send_json(self, obj: Any, status: int = 200) -> None:
                payload_obj = obj
                lang = normalize_lang(getattr(parent.vm, "language", "zh")) if hasattr(parent.vm, "language") else "zh"
                if lang != "zh" and isinstance(obj, dict):
                    localized_dict = None
                    for key in ("error", "message"):
                        val = obj.get(key)
                        if isinstance(val, str) and val:
                            tr_val = localize_text(val, lang)
                            if tr_val != val:
                                if localized_dict is None:
                                    localized_dict = dict(obj)
                                localized_dict[key] = tr_val
                    if localized_dict is not None:
                        payload_obj = localized_dict
                raw = json.dumps(payload_obj, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:
                parsed = urllib.parse.urlsplit(self.path)
                path = parsed.path

                if path == "/api/state":
                    self._send_json(serialize_vm_state(parent.vm))
                    return

                if path == "/api/events":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "keep-alive")
                    self.end_headers()

                    q: queue.Queue = queue.Queue()
                    with parent._subs_lock:
                        parent._subscribers.append(q)
                    try:
                        init_json = json.dumps(serialize_vm_state(parent.vm), ensure_ascii=False)
                        self.wfile.write(f"data: {init_json}\n\n".encode("utf-8"))
                        self.wfile.flush()
                        while True:
                            try:
                                msg = q.get(timeout=15.0)
                                self.wfile.write(f"data: {msg}\n\n".encode("utf-8"))
                                self.wfile.flush()
                            except queue.Empty:
                                self.wfile.write(b": ping\n\n")
                                self.wfile.flush()
                    except Exception:
                        pass
                    finally:
                        with parent._subs_lock:
                            if q in parent._subscribers:
                                parent._subscribers.remove(q)
                    return

                if path == "/api/media":
                    if getattr(parent.vm, "app_locked", False):
                        self.send_error(HTTPStatus.FORBIDDEN, "App locked")
                        return
                    qs = urllib.parse.parse_qs(parsed.query)
                    raw_path = (qs.get("path") or [""])[0]
                    target = Path(raw_path)
                    if not raw_path or not _is_allowed_media_path(target, parent.vm):
                        self.send_error(HTTPStatus.NOT_FOUND)
                        return
                    self._serve_file_with_range(target)
                    return

                if path == "/api/clone_voices/audio":
                    if getattr(parent.vm, "app_locked", False):
                        self.send_error(HTTPStatus.FORBIDDEN, "App locked")
                        return
                    qs = urllib.parse.parse_qs(parsed.query)
                    preset_id = (qs.get("id") or [""])[0].strip()
                    staging_name = (qs.get("staging") or [""])[0].strip()
                    cv_root = parent.vm._get_clone_voices_dir().resolve()
                    target: Optional[Path] = None
                    if preset_id:
                        for p in (getattr(parent.vm, "clone_voice_presets", []) or []):
                            if str(p.get("id") or "") == preset_id:
                                cand = Path(str(p.get("ref_audio_path") or ""))
                                if cand.is_file():
                                    target = cand
                                break
                    elif staging_name:
                        safe_name = Path(staging_name).name
                        if safe_name == staging_name and safe_name.startswith("_staging_"):
                            cand = cv_root / safe_name
                            if cand.is_file():
                                target = cand
                    if target is None:
                        self.send_error(HTTPStatus.NOT_FOUND)
                        return
                    try:
                        resolved_target = target.resolve()
                        if resolved_target.parent != cv_root and cv_root not in resolved_target.parents:
                            self.send_error(HTTPStatus.FORBIDDEN)
                            return
                    except Exception:
                        self.send_error(HTTPStatus.NOT_FOUND)
                        return
                    self._serve_file_with_range(resolved_target)
                    return

                if path == "/api/research/file":
                    if getattr(parent.vm, "app_locked", False):
                        self.send_error(HTTPStatus.FORBIDDEN, "App locked")
                        return
                    qs = urllib.parse.parse_qs(parsed.query)
                    raw_path = (qs.get("path") or [""])[0]
                    target = Path(raw_path)
                    if not raw_path or not parent.vm._is_allowed_research_file(target):
                        self.send_error(HTTPStatus.NOT_FOUND)
                        return
                    self._serve_file_with_range(target)
                    return

                # Serve static SPA assets
                rel = "index.html" if path in ("", "/") else path.lstrip("/")
                dist_root = parent.web_dist.resolve()
                cand = (dist_root / rel).resolve()
                if not (cand == dist_root or dist_root in cand.parents) or not cand.is_file():
                    cand = dist_root / "index.html"
                if not cand.is_file():
                    self.send_error(HTTPStatus.NOT_FOUND, "web_dist/index.html missing")
                    return
                raw = cand.read_bytes()
                ctype, _ = mimetypes.guess_type(str(cand))
                self.send_response(200)
                self.send_header("Content-Type", ctype or "application/octet-stream")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _serve_file_with_range(self, file_path: Path) -> None:
                size = file_path.stat().st_size
                _ext_mime = {
                    ".wav": "audio/wav",
                    ".mp3": "audio/mpeg",
                    ".flac": "audio/flac",
                    ".ogg": "audio/ogg",
                    ".m4a": "audio/mp4",
                    ".mp4": "video/mp4",
                    ".webm": "video/webm",
                    ".mov": "video/quicktime",
                    ".png": "image/png",
                    ".jpg": "image/jpeg",
                    ".jpeg": "image/jpeg",
                    ".webp": "image/webp",
                }
                ctype = _ext_mime.get(file_path.suffix.lower()) or mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
                range_hdr = self.headers.get("Range")
                start, end = 0, size - 1
                status = 200
                if range_hdr and range_hdr.startswith("bytes="):
                    spec = range_hdr[6:].split(",")[0].strip()
                    parts = spec.split("-", 1)
                    if parts[0]:
                        start = int(parts[0])
                    if len(parts) > 1 and parts[1]:
                        end = min(size - 1, int(parts[1]))
                    start = max(0, min(start, max(0, size - 1)))
                    end = max(start, min(end, max(0, size - 1)))
                    status = 206

                length = (end - start + 1) if size > 0 else 0
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(length))
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                self.end_headers()
                if length <= 0:
                    return
                with file_path.open("rb") as fp:
                    fp.seek(start)
                    rem = length
                    while rem > 0:
                        chunk = fp.read(min(65536, rem))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        rem -= len(chunk)

            def do_POST(self) -> None:
                parsed = urllib.parse.urlsplit(self.path)
                if parsed.path == "/api/research/upload":
                    if getattr(parent.vm, "app_locked", False):
                        self._send_json({"ok": False, "locked": True, "error": "App locked"}, status=403)
                        return
                    try:
                        clen = int(self.headers.get("Content-Length") or 0)
                        if clen <= 0:
                            self._send_json({"ok": False, "error": "Empty upload body"}, status=400)
                            return
                        if clen > 30 * 1024 * 1024:
                            self._send_json({"ok": False, "error": "Attachment too large (max 30 MB)"}, status=413)
                            return
                        qs = urllib.parse.parse_qs(parsed.query)
                        raw_name = Path((qs.get("filename") or ["attachment.txt"])[0]).name
                        safe_name = re.sub(r'[\\/:*?"<>|]+', "_", raw_name).strip("._") or "attachment.txt"
                        if Path(safe_name).suffix.lower() not in {".pdf", ".md", ".txt", ".csv", ".json", ".srt"}:
                            self._send_json({"ok": False, "error": "Unsupported attachment extension"}, status=400)
                            return
                        att_dir = parent.vm.get_local_research_dir() / "attachments"
                        att_dir.mkdir(parents=True, exist_ok=True)
                        dest = att_dir / f"{int(time.time())}_{safe_name}"
                        dest.write_bytes(self.rfile.read(clen))
                        self._send_json({"ok": True, "path": str(dest), "filename": safe_name})
                    except Exception as exc:
                        self._send_json({"ok": False, "error": str(exc)}, status=400)
                    return

                if parsed.path == "/api/media/upload":
                    if getattr(parent.vm, "app_locked", False):
                        self._send_json({"ok": False, "locked": True, "error": "App locked"}, status=403)
                        return
                    try:
                        clen = int(self.headers.get("Content-Length") or 0)
                        max_bytes = 150 * 1024 * 1024
                        if clen <= 0:
                            self._send_json({"ok": False, "error": "Empty upload body"}, status=400)
                            return
                        if clen > max_bytes:
                            self._send_json({"ok": False, "error": "File too large (max 150 MB)"}, status=413)
                            return
                        qs = urllib.parse.parse_qs(parsed.query)
                        filename = (qs.get("filename") or [""])[0]
                        category = (qs.get("category") or ["none"])[0]
                        collection_id = (qs.get("collection_id") or [""])[0]
                        project_id = (qs.get("project_id") or [""])[0]
                        raw_bytes = self.rfile.read(clen)
                        ok, msg, item = parent.vm.import_uploaded_media(
                            filename=filename,
                            content=raw_bytes,
                            category=category,
                            collection_id=collection_id,
                            project_id=project_id,
                        )
                        if not ok or item is None:
                            self._send_json({"ok": False, "error": msg, "message": msg}, status=400)
                            return
                        item["url"] = _media_url_for(Path(item["path"])) or ""
                        self._send_json({"ok": True, "message": msg, "item": item})
                    except Exception as exc:
                        self._send_json({"ok": False, "error": str(exc)}, status=400)
                    return

                if parsed.path == "/api/clone_voices/upload":
                    if getattr(parent.vm, "app_locked", False):
                        self._send_json({"ok": False, "locked": True, "error": "App locked"}, status=403)
                        return
                    try:
                        clen = int(self.headers.get("Content-Length") or 0)
                        max_bytes = 80 * 1024 * 1024
                        if clen <= 0:
                            self._send_json({"ok": False, "error": "Empty upload body"}, status=400)
                            return
                        if clen > max_bytes:
                            self._send_json({"ok": False, "error": "File too large (max 80 MB)"}, status=413)
                            return
                        qs = urllib.parse.parse_qs(parsed.query)
                        filename = (qs.get("filename") or ["voice_sample.wav"])[0]
                        raw_bytes = self.rfile.read(clen)
                        ok, msg, info = parent.vm.import_clone_voice_audio(filename=filename, content=raw_bytes)
                        if not ok or info is None:
                            self._send_json({"ok": False, "error": msg, "message": msg}, status=400)
                            return
                        self._send_json(
                            {
                                "ok": True,
                                "message": msg,
                                "path": info["path"],
                                "filename": info["filename"],
                                "audio_url": f"/api/clone_voices/audio?staging={urllib.parse.quote(info['staging'])}",
                            }
                        )
                    except Exception as exc:
                        self._send_json({"ok": False, "error": str(exc)}, status=400)
                    return

                if parsed.path != "/api/action":
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                try:
                    clen = int(self.headers.get("Content-Length") or 0)
                    body = self.rfile.read(clen) if clen > 0 else b"{}"
                    req = json.loads(body.decode("utf-8"))
                    action = str(req.get("action") or "")
                    payload = req.get("payload") or {}
                    if getattr(parent.vm, "app_locked", False) and action not in _UNLOCK_ALLOWED_ACTIONS:
                        self._send_json(
                            {"ok": False, "locked": True, "error": "应用已锁定，请先解锁"},
                            status=403,
                        )
                        return
                    if getattr(parent.vm, "app_locked", False) and action in (
                        "embedded_notebooklm_sync",
                        "embedded_aistudio_sync",
                        "embedded_flow_sync",
                    ):
                        payload = {**payload, "visible": False}
                    result = parent._handle_action(action, payload)
                    self._send_json(result if isinstance(result, dict) else {"ok": True})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)

        self._httpd = ThreadingHTTPServer((self.host, self.requested_port), _Handler)
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self.base_url

    def stop(self) -> None:
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None

    def _handle_action(self, action: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        vm = self.vm

        if action == "set_theme":
            vm.set_theme_id(str(payload.get("theme_id") or "sky-light"))
        elif action == "toggle_language":
            vm.toggle_language()
        elif action == "set_language":
            vm.set_language(str(payload.get("language") or "zh"))
        elif action == "set_nav_page":
            vm.set_active_nav_page(str(payload.get("page") or "cloud_models"))
        elif action == "navigate_workspace":
            vm.navigate_to_model_workspace(payload.get("model_id"))
        elif action == "mark_onboarding_seen":
            vm.mark_onboarding_seen()
        elif action == "set_model_filter":
            vm.set_model_category_filter(str(payload.get("filter") or "all"))
        elif action == "select_model":
            vm.select_model(str(payload.get("model_id") or ""))
        elif action == "select_studio_model":
            mid = str(payload.get("model_id") or "")
            if mid:
                vm.select_model(mid)
                if vm.active_model_spec.modality.value == "llm_vlm" and vm.task_mode_id == "api":
                    vm.set_task_mode("chat")
        elif action == "set_task_mode":
            vm.set_task_mode(str(payload.get("mode_id") or ""))
        elif action == "start_oauth":
            vm.start_google_oauth_login(switching_account=False)
        elif action == "switch_account":
            vm.start_google_oauth_login(switching_account=True)
        elif action == "submit_oauth_code":
            vm.submit_google_oauth_code(str(payload.get("code") or ""))
        elif action == "refresh_account":
            vm.refresh_official_colab_account_usage()
        elif action == "logout_account":
            vm.logout_google_account(clear_local_data=bool(payload.get("clear_local_data", False)))
        elif action == "configure_app_lock":
            ok, msg = vm.configure_app_lock(
                enabled=payload["enabled"] if "enabled" in payload else None,
                new_passcode=payload.get("new_passcode"),
                current_passcode=payload.get("current_passcode"),
                unlock_method=payload.get("unlock_method"),
                auto_lock_minutes=payload.get("auto_lock_minutes"),
            )
            return {"ok": ok, "message": msg, "app_lock": vm.app_lock_snapshot()}
        elif action == "lock_app":
            ok, msg = vm.lock_app()
            return {"ok": ok, "message": msg, "app_lock": vm.app_lock_snapshot()}
        elif action == "unlock_app_passcode":
            ok, msg = vm.unlock_with_passcode(str(payload.get("passcode") or ""))
            return {"ok": ok, "message": msg, "app_lock": vm.app_lock_snapshot()}
        elif action == "unlock_app_hello":
            ok, msg = vm.unlock_with_windows_hello()
            return {"ok": ok, "message": msg, "app_lock": vm.app_lock_snapshot()}
        elif action == "reset_passcode_via_hello":
            ok, msg = vm.reset_app_lock_with_hello(
                new_passcode=payload.get("new_passcode"),
                disable_lock=bool(payload.get("disable_lock", False)),
            )
            return {"ok": ok, "message": msg, "app_lock": vm.app_lock_snapshot()}
        elif action == "forgot_passcode_wipe_reset":
            ok, msg = vm.forgot_passcode_wipe_and_reset()
            return {"ok": ok, "message": msg, "app_lock": vm.app_lock_snapshot()}
        elif action == "refresh_windows_hello":
            ok, msg = check_windows_hello_available(refresh=True)
            vm.state_changed.emit()
            return {"ok": ok, "message": msg, "app_lock": vm.app_lock_snapshot()}
        elif action == "refresh_drive_config":
            vm.refresh_drive_config_status()
        elif action == "save_drive_token":
            vm.save_drive_rclone_token(
                str(payload.get("raw") or ""),
                client_id=str(payload.get("client_id") or ""),
                client_secret=str(payload.get("client_secret") or ""),
            )
        elif action == "start_drive_oauth":
            vm.start_drive_oauth_authorize(
                client_id=str(payload.get("client_id") or ""),
                client_secret=str(payload.get("client_secret") or ""),
                oauth_json=str(payload.get("oauth_json") or ""),
            )
        elif action == "start_drive_quick_auth":
            vm.start_drive_quick_authorize()
        elif action == "clear_drive_config":
            vm.clear_drive_config()
        elif action == "set_gpu":
            vm.set_wake_gpu_choice(str(payload.get("gpu") or "L4"))
        elif action == "wake_colab":
            vm.wake_colab_headless()
        elif action == "hot_redeploy_colab":
            vm.hot_redeploy_colab()
        elif action == "set_server_url":
            vm.set_colab_server_url(str(payload.get("url") or ""))
        elif action == "connect_colab":
            if "url" in payload:
                vm.set_colab_server_url(str(payload.get("url") or ""))
            vm.check_colab_status(silent=False)
        elif action == "check_colab_status":
            vm.check_colab_status(silent=False)
        elif action == "toggle_mask_url":
            vm.set_mask_server_url(not vm.mask_server_url)
        elif action == "set_admin_password":
            vm.set_admin_password(str(payload.get("password") or ""))
        elif action == "set_idle_timeout":
            vm.update_idle_timeout_config(int(payload.get("minutes", 30)))
        elif action == "release_all_vms":
            vm.disconnect_remote_colab()
        elif action == "cancel_orphan_guard":
            vm.cancel_orphan_burn_guard()
        elif action == "set_hf_token":
            vm.set_hf_token(str(payload.get("token") or ""))
        elif action == "set_context_length_k":
            vm.set_context_length_k(
                int(payload.get("k", 32)),
                sync_remote=bool(payload.get("sync_remote", True)),
            )
        elif action == "download_weights":
            vm.download_model_weights()
        elif action == "load_vram":
            vm.load_model_to_vram()
        elif action == "unload_vram":
            vm.unload_model_from_vram(payload.get("model_id"))
        elif action == "remove_custom_model":
            vm.remove_custom_hf_model(str(payload.get("model_id") or ""))
        elif action == "register_custom_model":
            vm.register_custom_hf_model(
                repo_id=str(payload.get("repo_id") or ""),
                include_pattern=str(payload.get("file_pattern") or ""),
                display_name=str(payload.get("display_name") or ""),
                modality=str(payload.get("modality") or "auto"),
            )
        elif action == "fetch_hf_trending":
            ev = threading.Event()
            box: Dict[str, Any] = {"items": []}

            def _on_loaded(res: list) -> None:
                box["items"] = res or []
                ev.set()

            cat_arg = str(payload.get("category") or payload.get("modality") or "all")
            vm.fetch_trending_hf_models(
                category=cat_arg,
                search_query=str(payload.get("query") or ""),
                force_refresh=bool(payload.get("force_refresh", False)),
                on_loaded=_on_loaded,
            )
            ev.wait(timeout=14.0)
            return {"ok": True, "items": box["items"]}
        elif action == "fetch_hf_model_detail":
            ev = threading.Event()
            detail_box: Dict[str, Any] = {"detail": {"ok": False, "error": "Timeout"}}

            def _on_detail(res: dict) -> None:
                detail_box["detail"] = res or {"ok": False}
                ev.set()

            vm.fetch_hf_model_detail(
                repo_id=str(payload.get("repo_id") or ""),
                on_loaded=_on_detail,
            )
            ev.wait(timeout=15.0)
            return detail_box["detail"]
        elif action == "start_local_gateway":
            if "port" in payload:
                vm.set_local_gateway_port(int(payload.get("port", 18090)))
            vm.start_local_gateway(silent=False)
        elif action == "stop_local_gateway":
            vm.stop_local_gateway()
        elif action == "set_local_gateway_port":
            vm.set_local_gateway_port(int(payload.get("port", 18090)))
        elif action == "set_sse_keepalive_enabled":
            vm.set_sse_keepalive_enabled(bool(payload.get("enabled", True)))
        elif action == "set_drive_backup_models":
            vm.set_drive_backup_models(bool(payload.get("enabled", False)))
        elif action == "set_sse_keepalive_interval":
            vm.set_sse_keepalive_interval(int(payload.get("interval_sec", 10)))
        elif action == "probe_local_gateway":
            vm.test_local_gateway_connection(test_inference=True)
        elif action == "refresh_claude_env":
            vm.refresh_claude_environment()
        elif action == "set_claude_project_dir":
            vm.set_claude_project_dir(str(payload.get("path") or ""))
        elif action == "pick_directory":
            chosen = self.directory_picker() if self.directory_picker else None
            return {"ok": True, "path": chosen}
        elif action == "launch_claude_terminal":
            vm.launch_claude_terminal()
        elif action == "apply_claude_settings":
            vm.apply_claude_settings_json()
        elif action == "restore_claude_settings":
            vm.restore_claude_settings_json()
        elif action == "launch_claude_desktop":
            vm.launch_claude_desktop_client()
        elif action == "regen_api_key":
            vm.regenerate_api_key()
        elif action == "sync_api_key":
            vm.sync_api_key_to_colab(str(payload.get("key") or ""))
        elif action == "set_prompts":
            if "visual" in payload:
                vm.visual_prompt = str(payload["visual"])
            if "soundscape" in payload:
                vm.soundscape_prompt = str(payload["soundscape"])
            if "music" in payload:
                vm.music_prompt = str(payload["music"])
            vm.state_changed.emit()
        elif action == "set_audio_params":
            if "audio_duration" in payload:
                try:
                    vm.audio_duration = max(4.0, min(240.0, float(payload["audio_duration"])))
                except Exception:
                    pass
            if "audio_lyrics" in payload:
                vm.audio_lyrics = str(payload["audio_lyrics"] or "")
            if "audio_voice" in payload:
                vm.audio_voice = str(payload["audio_voice"] or "Vivian")
            if "audio_gemini_model" in payload:
                vm.set_audio_gemini_model(str(payload["audio_gemini_model"] or ""))
            if "audio_gemini_voice" in payload:
                vm.audio_gemini_voice = str(payload["audio_gemini_voice"] or "Kore")
            if "active_gemini_custom_voice_id" in payload:
                vm.active_gemini_custom_voice_id = str(payload["active_gemini_custom_voice_id"] or "")
            if "audio_language" in payload:
                vm.audio_language = str(payload["audio_language"] or "Auto")
            if "audio_instruct" in payload:
                vm.audio_instruct = str(payload["audio_instruct"] or "")
            if "audio_ref_text" in payload:
                vm.audio_ref_text = str(payload["audio_ref_text"] or "")
            if "audio_cfg_scale" in payload:
                try:
                    vm.audio_cfg_scale = max(1.0, min(10.0, float(payload["audio_cfg_scale"])))
                except Exception:
                    pass
            if "audio_exaggeration" in payload:
                try:
                    vm.audio_exaggeration = round(max(0.0, min(1.5, float(payload["audio_exaggeration"]))), 2)
                except Exception:
                    pass
            if "audio_pace_cfg" in payload:
                try:
                    vm.audio_pace_cfg = round(max(0.1, min(1.0, float(payload["audio_pace_cfg"]))), 2)
                except Exception:
                    pass
            vm.state_changed.emit()
        elif action == "save_gemini_custom_voice":
            cvid_arg = payload.get("cloud_voice_id") if "cloud_voice_id" in payload else None
            ok, msg, preset = vm.save_gemini_custom_voice(
                name=str(payload.get("name") or ""),
                base_voice=str(payload.get("base_voice") or "Kore"),
                style_instruct=str(payload.get("style_instruct") or ""),
                preset_id=str(payload.get("preset_id") or ""),
                cloud_voice_id=str(cvid_arg) if cvid_arg is not None else None,
            )
            return {"ok": ok, "message": msg, "preset": preset}
        elif action == "design_gemini_cloud_voice":
            ok, msg, preset, sample_url = vm.design_gemini_cloud_voice(
                name=str(payload.get("name") or ""),
                base_voice=str(payload.get("base_voice") or "Kore"),
                style_instruct=str(payload.get("style_instruct") or ""),
                preset_id=str(payload.get("preset_id") or ""),
                model_id=str(payload.get("model_id") or ""),
            )
            return {"ok": ok, "message": msg, "preset": preset, "sample_audio_data_url": sample_url}
        elif action == "delete_gemini_custom_voice":
            ok, msg = vm.delete_gemini_custom_voice(str(payload.get("preset_id") or ""))
            return {"ok": ok, "message": msg}
        elif action == "save_clone_voice_preset":
            ok, msg, preset = vm.save_clone_voice_preset(
                name=str(payload.get("name") or ""),
                source_audio_path=str(payload.get("source_audio_path") or ""),
                ref_text=str(payload.get("ref_text") or ""),
                exaggeration=float(payload.get("exaggeration", 0.5) if payload.get("exaggeration") is not None else 0.5),
                pace_cfg=float(payload.get("pace_cfg", 0.4) if payload.get("pace_cfg") is not None else 0.4),
                notes=str(payload.get("notes") or ""),
                preset_id=str(payload.get("preset_id") or ""),
                source_filename=str(payload.get("source_filename") or ""),
            )
            if ok and isinstance(preset, dict):
                preset = {
                    **preset,
                    "audio_url": f"/api/clone_voices/audio?id={urllib.parse.quote(str(preset.get('id') or ''))}",
                }
            return {"ok": ok, "message": msg, "preset": preset}
        elif action == "select_clone_voice_preset":
            ok, msg, preset = vm.select_clone_voice_preset(str(payload.get("preset_id") or ""))
            return {"ok": ok, "message": msg, "preset": preset}
        elif action == "delete_clone_voice_preset":
            ok, msg = vm.delete_clone_voice_preset(str(payload.get("preset_id") or ""))
            return {"ok": ok, "message": msg}
        elif action == "preview_gemini_tts":
            model_id = str(
                payload.get("model_id")
                or getattr(vm, "audio_gemini_model", "")
                or ai_studio_client.DEFAULT_GEMINI_TTS_MODEL
            )
            tts_meta: Dict[str, Any] = {}
            ok, res = ai_studio_client.synthesize_tts_preview_b64(
                api_key=str(getattr(vm, "ai_studio_api_key", "") or ""),
                text=str(payload.get("text") or ""),
                voice_name=str(payload.get("voice_name") or "Kore"),
                style_instruct=str(payload.get("style_instruct") or ""),
                cache_dir=vm._config_path.parent / "tts_preview_cache",
                language=str(getattr(vm, "language", "zh") or "zh"),
                model_id=model_id,
                meta_out=tts_meta,
                cloud_voice_id=str(payload.get("cloud_voice_id") or ""),
            )
            vm.record_gemini_tts_result(tts_meta)
            if ok:
                return {
                    "ok": True,
                    "audio_data_url": res,
                    "cached": bool(tts_meta.get("cached")),
                    "style_mode_used": str(tts_meta.get("style_mode_used") or ""),
                    "style_fallback_reason": str(tts_meta.get("style_fallback_reason") or ""),
                    "usage": tts_meta,
                }
            return {
                "ok": False,
                "error": res,
                "style_mode_used": str(tts_meta.get("style_mode_used") or ""),
                "style_fallback_reason": str(tts_meta.get("style_fallback_reason") or ""),
                "usage": tts_meta,
            }
        elif action == "apply_preset":
            pid = str(payload.get("preset_id") or "")
            idx_str = pid.replace("preset_", "")
            if idx_str.isdigit():
                idx = int(idx_str)
                if 0 <= idx < len(PRESET_TEMPLATES):
                    tpl = PRESET_TEMPLATES[idx]
                    vm.visual_prompt = tpl.visual
                    vm.soundscape_prompt = tpl.soundscape
                    vm.music_prompt = tpl.music
                    vm.state_changed.emit()
        elif action == "set_video_res":
            rid = str(payload.get("res_id") or "")
            for r in VIDEO_RESOLUTIONS:
                if r.id == rid:
                    vm.selected_video_res = r
                    break
            vm.state_changed.emit()
        elif action == "set_image_res":
            rid = str(payload.get("res_id") or "")
            for r in IMAGE_RESOLUTIONS:
                if r.id == rid:
                    vm.selected_image_res = r
                    break
            vm.state_changed.emit()
        elif action == "set_num_frames":
            from windows_app.models import snap_video_frames

            vm.num_frames = snap_video_frames(int(payload.get("frames", 124)))
            vm.state_changed.emit()
        elif action == "set_steps":
            vm.inference_steps = max(4, min(60, int(payload.get("steps", 25))))
            vm.state_changed.emit()
        elif action == "set_denoising":
            vm.denoising_strength = max(0.1, min(1.0, float(payload.get("value", 0.7))))
            vm.state_changed.emit()
        elif action == "set_seed":
            vm.seed = max(0, int(payload.get("seed", 42)))
            vm.state_changed.emit()
        elif action == "set_randomize_seed":
            vm.randomize_seed = bool(payload.get("value", True))
            vm.state_changed.emit()
        elif action == "set_batch_count":
            vm.batch_count = max(1, min(4, int(payload.get("count", 1))))
            vm.state_changed.emit()
        elif action == "set_enable_thinking":
            vm.set_enable_thinking(bool(payload.get("enabled", True)))
        elif action == "set_max_tokens":
            vm.max_new_tokens = max(1024, min(65536, int(payload.get("value", 16384))))
            vm.state_changed.emit()
        elif action == "set_temperature":
            vm.temperature = max(0.0, min(2.0, float(payload.get("value", 0.7))))
            vm.state_changed.emit()
        elif action == "start_generation":
            if "visual_prompt" in payload:
                vm.visual_prompt = str(payload["visual_prompt"])
            if "soundscape_prompt" in payload:
                vm.soundscape_prompt = str(payload["soundscape_prompt"])
            if "music_prompt" in payload:
                vm.music_prompt = str(payload["music_prompt"])
            raw_refs = payload.get("reference_media_paths")
            ref_paths = [str(x) for x in raw_refs] if isinstance(raw_refs, list) else None
            started = vm.start_generation(
                first_frame_b64=payload.get("first_frame_b64"),
                last_frame_b64=payload.get("last_frame_b64"),
                reference_media_paths=ref_paths,
                audio_engine_override=payload.get("audio_engine_override"),
                project_id=payload.get("project_id"),
            )
            return {"ok": True, "started": bool(started)}
        elif action == "cancel_generation":
            vm.cancel_current_generation()
        elif action == "clear_chat":
            vm.chat_history.clear()
            vm.chat_changed.emit()
        elif action == "select_local_media":
            p_str = str(payload.get("path") or "")
            if p_str:
                vm.select_local_media(Path(p_str), auto_play=True)
        elif action == "rename_local_media":
            ok, msg = vm.rename_local_media(
                str(payload.get("path") or ""),
                str(payload.get("new_name") or ""),
            )
            return {"ok": ok, "message": msg}
        elif action == "reorder_local_media":
            raw_paths = payload.get("ordered_paths") or []
            if isinstance(raw_paths, list):
                vm.reorder_local_media([str(x) for x in raw_paths])
        elif action == "trash_local_media":
            raw_paths = payload.get("paths") or []
            paths = [str(x) for x in raw_paths] if isinstance(raw_paths, list) else []
            ok, msg, count = vm.trash_local_media(paths)
            return {"ok": ok, "message": msg, "count": count}
        elif action == "restore_trash_media":
            raw_ids = payload.get("trash_ids") or []
            ids = [str(x) for x in raw_ids] if isinstance(raw_ids, list) else []
            ok, msg, count = vm.restore_trash_media(ids)
            return {"ok": ok, "message": msg, "count": count}
        elif action == "delete_trash_permanently":
            raw_ids = payload.get("trash_ids") or []
            ids = [str(x) for x in raw_ids] if isinstance(raw_ids, list) else []
            ok, msg, count = vm.delete_trash_permanently(ids)
            return {"ok": ok, "message": msg, "count": count}
        elif action == "empty_trash":
            ok, msg, count = vm.empty_trash()
            return {"ok": ok, "message": msg, "count": count}
        elif action == "update_media_meta":
            raw_paths = payload.get("paths") or []
            paths = [str(x) for x in raw_paths] if isinstance(raw_paths, list) else []
            ok, msg, count = vm.update_media_meta(
                paths=paths,
                category=payload.get("category"),
                add_collection_id=payload.get("add_collection_id"),
                remove_collection_id=payload.get("remove_collection_id"),
                project_id=payload.get("project_id"),
            )
            return {"ok": ok, "message": msg, "count": count}
        elif action == "create_media_collection":
            ok, msg, col = vm.create_media_collection(str(payload.get("name") or ""))
            return {"ok": ok, "message": msg, "collection": col}
        elif action == "rename_media_collection":
            ok, msg = vm.rename_media_collection(
                str(payload.get("collection_id") or ""),
                str(payload.get("new_name") or ""),
            )
            return {"ok": ok, "message": msg}
        elif action == "delete_media_collection":
            ok, msg = vm.delete_media_collection(str(payload.get("collection_id") or ""))
            return {"ok": ok, "message": msg}
        elif action == "select_media_project":
            ok, msg = vm.select_media_project(str(payload.get("project_id") or ""))
            return {"ok": ok, "message": msg}
        elif action == "create_media_project":
            ok, msg, proj = vm.create_media_project(str(payload.get("name") or ""))
            return {"ok": ok, "message": msg, "project": proj}
        elif action == "rename_media_project":
            ok, msg = vm.rename_media_project(
                str(payload.get("project_id") or ""),
                str(payload.get("new_name") or ""),
            )
            return {"ok": ok, "message": msg}
        elif action == "delete_media_project":
            ok, msg = vm.delete_media_project(str(payload.get("project_id") or ""))
            return {"ok": ok, "message": msg}
        elif action == "set_ai_studio_api_key":
            vm.set_ai_studio_api_key(str(payload.get("api_key") or ""))
        elif action == "test_ai_studio_key":
            vm.test_ai_studio_key(str(payload.get("api_key") or ""))
        elif action == "start_research_task":
            ok, msg, task_obj = vm.start_research_task(
                prompt=str(payload.get("prompt") or ""),
                mode=str(payload.get("mode") or "deep_research"),
                title=str(payload.get("title") or ""),
                attachment_paths=list(payload.get("attachment_paths") or []),
                auto_sync_drive=bool(payload.get("auto_sync_drive", False)),
            )
            return {"ok": ok, "message": msg, "task": task_obj}
        elif action == "start_media_analysis_task":
            ok, msg, tasks = vm.start_media_analysis_task(
                media_paths=list(payload.get("media_paths") or []),
                analysis_mode=str(payload.get("analysis_mode") or "srt_bilingual"),
                extra_prompt=str(payload.get("extra_prompt") or ""),
                auto_sync_drive=bool(payload.get("auto_sync_drive", False)),
            )
            return {"ok": ok, "message": msg, "tasks": tasks}
        elif action == "cancel_research_task":
            vm.cancel_research_task(str(payload.get("task_id") or ""))
        elif action == "delete_research_task":
            vm.delete_research_task(str(payload.get("task_id") or ""))
        elif action == "sync_research_task_to_drive":
            ok, msg = vm.sync_research_task_to_drive(str(payload.get("task_id") or ""))
            return {"ok": ok, "message": msg}
        elif action == "send_research_to_media_studio":
            ok, msg, prompts = vm.send_research_to_media_studio(str(payload.get("task_id") or ""))
            return {"ok": ok, "message": msg, "prompts": prompts}
        elif action == "open_research_dir":
            open_path_in_os(vm.get_local_research_dir())
        elif action == "set_local_research_dir":
            ok, msg = vm.set_local_research_dir(payload.get("path"))
            return {"ok": ok, "path": str(vm.get_local_research_dir()), "message": msg}
        elif action == "open_notebooklm_window":
            target = str(payload.get("url") or "https://notebooklm.google.com").strip()
            if not target.startswith(("http://", "https://")):
                target = "https://notebooklm.google.com"
            if self.notebooklm_window_opener is not None:
                opened = bool(self.notebooklm_window_opener(target))
                return {"ok": opened, "url": target}
            webbrowser.open(target)
            return {"ok": True, "url": target}
        elif action == "set_research_notebook_engine":
            vm.set_research_notebook_engine(str(payload.get("engine") or "google_notebooklm"))
        elif action == "embedded_notebooklm_sync":
            if self.embedded_notebooklm_handler is not None:
                return dict(self.embedded_notebooklm_handler(payload) or {"ok": True})
            return {"ok": False, "supported": False}
        elif action == "open_aistudio_window":
            target = str(payload.get("url") or "https://aistudio.google.com").strip()
            if not target.startswith(("http://", "https://")):
                target = "https://aistudio.google.com"
            if self.aistudio_window_opener is not None:
                opened = bool(self.aistudio_window_opener(target))
                return {"ok": opened, "url": target}
            webbrowser.open(target)
            return {"ok": True, "url": target}
        elif action == "set_agent_workbench_mode":
            vm.set_agent_workbench_mode(str(payload.get("mode") or "claude_code"))
        elif action == "embedded_aistudio_sync":
            if self.embedded_aistudio_handler is not None:
                return dict(self.embedded_aistudio_handler(payload) or {"ok": True})
            return {"ok": False, "supported": False}
        elif action == "open_flow_window":
            target = str(payload.get("url") or "https://flow.google.com/").strip()
            if not target.startswith(("http://", "https://")):
                target = "https://flow.google.com/"
            if self.flow_window_opener is not None:
                opened = bool(self.flow_window_opener(target))
                return {"ok": opened}
            webbrowser.open(target)
            return {"ok": True}
        elif action == "embedded_flow_sync":
            if self.embedded_flow_handler is not None:
                return dict(self.embedded_flow_handler(payload) or {"ok": True})
            return {"ok": False, "supported": False}
        elif action == "set_flow_settings":
            ok, msg = vm.set_flow_settings(
                auto_capture_video=payload.get("auto_capture_video") if "auto_capture_video" in payload else None,
                intercept_downloads=payload.get("intercept_downloads") if "intercept_downloads" in payload else None,
                download_threads=payload.get("download_threads") if "download_threads" in payload else None,
                archive_dir=payload.get("archive_dir") if "archive_dir" in payload else None,
            )
            return {
                "ok": ok,
                "message": msg,
                "flow_archive_dir": str(getattr(vm, "flow_archive_dir", "") or ""),
                "effective_flow_archive_dir": str(vm.resolve_flow_archive_dir(create=False)),
            }
        elif action == "set_media_project_archive_dir":
            ok, msg = vm.set_media_project_archive_dir(
                str(payload.get("project_id") or ""),
                payload.get("archive_dir") if "archive_dir" in payload else payload.get("path"),
            )
            return {
                "ok": ok,
                "message": msg,
                "effective_flow_archive_dir": str(vm.resolve_flow_archive_dir(create=False)),
            }
        elif action == "flow_download_candidate":
            key_or_url = str(payload.get("key") or payload.get("url") or "").strip()
            pid = str(payload.get("project_id") or "").strip() or None
            return dict(vm.flow_archive_manager.download_candidate(key_or_url, project_id=pid))
        elif action == "flow_cancel_download":
            task_id = str(payload.get("task_id") or "").strip()
            return dict(vm.flow_archive_manager.cancel_download(task_id))
        elif action == "open_flow_archive_dir":
            pid = str(payload.get("project_id") or "").strip() or None
            open_path_in_os(vm.resolve_flow_archive_dir(pid, create=True))
            return {"ok": True}
        elif action == "notebook_create":
            ok, msg, nb = vm.notebook_store.create_notebook(str(payload.get("title") or ""))
            return {"ok": ok, "message": msg, "notebook": nb}
        elif action == "notebook_select":
            ok = vm.notebook_store.select_notebook(str(payload.get("notebook_id") or ""))
            return {"ok": ok}
        elif action == "notebook_rename":
            ok, msg = vm.notebook_store.rename_notebook(
                str(payload.get("notebook_id") or ""),
                str(payload.get("title") or ""),
            )
            return {"ok": ok, "message": msg}
        elif action == "notebook_delete":
            ok, msg = vm.notebook_store.delete_notebook(str(payload.get("notebook_id") or ""))
            return {"ok": ok, "message": msg}
        elif action == "notebook_add_text_source":
            ok, msg, src = vm.notebook_store.add_source_text(
                nb_id=str(payload.get("notebook_id") or ""),
                title=str(payload.get("title") or ""),
                content=str(payload.get("content") or ""),
                kind=str(payload.get("kind") or "text"),
            )
            return {"ok": ok, "message": msg, "source": src}
        elif action == "notebook_add_file_source":
            p_str = str(payload.get("path") or "").strip()
            target = Path(p_str)
            if not p_str or not vm._is_allowed_research_file(target):
                return {"ok": False, "message": "无效的附件路径"}
            ok, msg, src = vm.notebook_store.add_source_file(
                str(payload.get("notebook_id") or ""),
                target,
                api_key=vm.ai_studio_api_key,
            )
            return {"ok": ok, "message": msg, "source": src}
        elif action == "notebook_add_media_source":
            ok, msg, src = vm.add_media_asset_to_notebook(
                str(payload.get("notebook_id") or ""),
                str(payload.get("path") or ""),
            )
            return {"ok": ok, "message": msg, "source": src}
        elif action == "notebook_add_url_source":
            ok, msg, src = vm.notebook_store.add_source_url(
                str(payload.get("notebook_id") or ""),
                str(payload.get("url") or ""),
                api_key=vm.ai_studio_api_key,
            )
            return {"ok": ok, "message": msg, "source": src}
        elif action == "notebook_add_web_source":
            ok, msg, src = vm.notebook_store.add_source_web_search(
                str(payload.get("notebook_id") or ""),
                str(payload.get("query") or ""),
                mode=str(payload.get("mode") or "fast"),
                api_key=vm.ai_studio_api_key,
            )
            return {"ok": ok, "message": msg, "source": src}
        elif action == "notebook_toggle_source":
            vm.notebook_store.toggle_source(
                str(payload.get("notebook_id") or ""),
                str(payload.get("source_id") or ""),
                payload.get("selected"),
            )
        elif action == "notebook_toggle_all_sources":
            vm.notebook_store.toggle_all_sources(
                str(payload.get("notebook_id") or ""),
                bool(payload.get("selected", True)),
            )
        elif action == "notebook_delete_source":
            vm.notebook_store.delete_source(
                str(payload.get("notebook_id") or ""),
                str(payload.get("source_id") or ""),
            )
        elif action == "notebook_send_chat":
            ok, msg = vm.notebook_store.send_chat(
                str(payload.get("notebook_id") or ""),
                str(payload.get("question") or ""),
                api_key=vm.ai_studio_api_key,
            )
            return {"ok": ok, "message": msg}
        elif action == "notebook_clear_chat":
            vm.notebook_store.clear_chat(str(payload.get("notebook_id") or ""))
        elif action == "notebook_generate_studio":
            ok, msg, out = vm.notebook_store.generate_studio(
                str(payload.get("notebook_id") or ""),
                str(payload.get("studio_type") or ""),
                api_key=vm.ai_studio_api_key,
                custom_note=str(payload.get("custom_note") or ""),
            )
            return {"ok": ok, "message": msg, "output": out}
        elif action == "notebook_delete_studio":
            vm.notebook_store.delete_studio_output(
                str(payload.get("notebook_id") or ""),
                str(payload.get("output_id") or ""),
            )
        elif action == "notebook_sync_studio_drive":
            ok, msg = vm.sync_notebook_studio_to_drive(
                str(payload.get("notebook_id") or ""),
                str(payload.get("output_id") or ""),
            )
            return {"ok": ok, "message": msg}
        elif action == "notebook_send_video_to_media_studio":
            ok, msg = vm.send_studio_video_to_media_studio(
                str(payload.get("notebook_id") or ""),
                str(payload.get("output_id") or ""),
            )
            return {"ok": ok, "message": msg}
        elif action == "reveal_research_file":
            p_str = str(payload.get("path") or "").strip()
            if not p_str:
                return {"ok": False, "error": "Missing file path"}
            target = Path(p_str)
            if not vm._is_allowed_research_file(target):
                return {"ok": False, "error": "Invalid or disallowed research path"}
            open_path_in_os(target, reveal=True)
            return {"ok": True}
        elif action == "save_custom_open_tools":
            raw_tools = payload.get("tools") or []
            if isinstance(raw_tools, list):
                vm.save_custom_open_tools(raw_tools)
        elif action == "start_open_tool":
            ok, msg = vm.start_open_tool(
                str(payload.get("tool_id") or ""),
                force_restart=bool(payload.get("force_restart", False)),
            )
            return {"ok": ok, "message": msg}
        elif action == "stop_open_tool":
            vm.stop_open_tool(str(payload.get("tool_id") or ""))
        elif action == "fetch_open_tools":
            items = vm.fetch_open_tools(
                category=str(payload.get("category") or "all"),
                query=str(payload.get("query") or ""),
            )
            return {"ok": True, "items": items}
        elif action == "inspect_open_tool_source":
            item = vm.inspect_open_tool(str(payload.get("source") or ""))
            if not item:
                return {"ok": False, "error": "未识别出有效的 HuggingFace Space 或 GitHub 仓库"}
            return {"ok": True, "item": item}
        elif action == "read_media_base64":
            raw_path = str(payload.get("path") or "")
            target = Path(raw_path)
            if not raw_path or not vm._is_allowed_local_media_file(target):
                return {"ok": False, "error": "Invalid or disallowed media path"}
            if target.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}:
                return {"ok": False, "error": "Only image files can be read as base64"}
            if target.stat().st_size > 25 * 1024 * 1024:
                return {"ok": False, "error": "Image file exceeds 25 MB limit"}
            mime, _ = mimetypes.guess_type(str(target))
            b64 = base64.b64encode(target.read_bytes()).decode("ascii")
            return {"ok": True, "data_url": f"data:{mime or 'image/png'};base64,{b64}", "filename": target.name}
        elif action == "open_output_dir":
            open_path_in_os(get_local_save_dir())
        elif action == "set_local_media_dir":
            ok, msg = vm.set_local_media_dir(payload.get("path"))
            return {"ok": ok, "path": str(get_local_save_dir()), "message": msg}
        elif action == "reveal_file":
            p_str = str(payload.get("path") or "").strip()
            if not p_str:
                return {"ok": False, "error": "Missing file path"}
            target = Path(p_str)
            if not _is_allowed_media_path(target, vm):
                return {"ok": False, "error": "Invalid or disallowed media path"}
            open_path_in_os(target, reveal=True)
            return {"ok": True}
        elif action == "open_url":
            u = str(payload.get("url") or "").strip()
            if u.startswith(("http://", "https://")):
                webbrowser.open(u)
        elif action == "open_comfy_window":
            target = str(payload.get("url") or vm.ensure_comfy_proxy_started() or vm.comfy_public_url).strip()
            if not target.startswith(("http://", "https://")):
                return {"ok": False, "error": "ComfyUI URL is not ready"}
            if self.comfy_window_opener is not None:
                opened = bool(self.comfy_window_opener(target))
                return {"ok": opened, "url": target}
            webbrowser.open(target)
            return {"ok": True, "url": target}
        elif action == "open_workspace_window":
            from urllib.parse import quote

            allowed_pages = {
                "research": "学术研究",
                "media_studio": "媒体创作",
                "comfyui": "ComfyUI 工作流",
                "agent_workbench": "智能工作台",
                "task_center": "任务中心",
                "cloud_models": "算力与模型",
                "settings": "系统设置",
            }
            raw_page = str(payload.get("page") or "").strip()
            page = raw_page if raw_page in allowed_pages else "media_studio"
            raw_pid = str(payload.get("project_id") or "").strip()
            base_url = self.base_url if self._httpd is not None else f"http://{self.host}:{self.requested_port}"
            if not base_url.endswith("/"):
                base_url = f"{base_url}/"
            target_url = f"{base_url}?standalone={quote(page, safe='')}"
            title_label = allowed_pages[page]
            win_key = f"ws_{page}"
            if raw_pid:
                target_url += f"&project_id={quote(raw_pid, safe='')}"
                win_key = f"ws_{page}_{raw_pid}"
                proj_name = next(
                    (str(p.get("name") or "") for p in vm.media_projects if p.get("id") == raw_pid),
                    "",
                )
                if proj_name:
                    title_label = f"{title_label} · {proj_name}"
            title_text = f"OmniHub — {title_label}"
            if self.workspace_window_opener is not None:
                opened = bool(self.workspace_window_opener(win_key, title_text, target_url))
                return {"ok": opened, "url": target_url}
            return {"ok": True, "url": target_url, "fallback": True}
        elif action == "start_comfyui":
            vm.start_comfyui(
                force_restart=bool(payload.get("force_restart", False)),
                auto_open_browser=bool(payload.get("open_browser", True)),
            )
        elif action == "stop_comfyui":
            vm.stop_comfyui()
        elif action == "sync_comfy_drive":
            vm.sync_comfy_drive()
        elif action == "free_comfy_vram":
            vm.free_comfy_vram()
        elif action == "set_comfy_unload_others":
            vm.comfy_unload_others_on_start = bool(payload.get("value", False))
            vm.state_changed.emit()
        elif action == "install_comfy_pack":
            vm.install_comfy_pack(
                str(payload.get("pack_id") or ""),
                open_when_ready=bool(payload.get("open_when_ready", True)),
            )
        elif action == "download_comfy_weight":
            vm.download_comfy_weight(
                str(payload.get("source") or ""),
                str(payload.get("filename") or ""),
                str(payload.get("subfolder") or "diffusion_models"),
            )
        elif action == "pull_comfy_output":
            raw_it = payload.get("item") or {}
            vm.pull_comfy_output_media(ComfyOutputMediaItem.from_dict(raw_it))
        elif action == "clear_logs":
            vm.clear_console_lines()
        elif action == "set_status":
            msg = str(payload.get("message") or "").strip()
            if msg:
                vm.status_message = msg
                vm.state_changed.emit()
        elif action == "copy_text":
            tip = str(payload.get("tip") or "").strip()
            if tip:
                vm.status_message = tip
                vm.state_changed.emit()
        elif action == "set_combined_chart_mode":
            vm.set_combined_chart_mode(bool(payload.get("combined", False)))
        elif action == "start_polling":
            pool = payload.get("gpu_pool")
            sched_ts = payload.get("scheduled_ts")
            ok = vm.polling_controller.start(
                gpu_pool=pool if isinstance(pool, list) else None,
                scheduled_ts=float(sched_ts) if sched_ts else None,
            )
            return {"ok": ok}
        elif action == "stop_polling":
            vm.polling_controller.stop()
        elif action == "update_polling_config":
            vm.update_polling_config(payload)
        elif action == "update_gmail_config":
            vm.update_gmail_config(payload)
        elif action == "test_gmail":
            ok, msg = vm.send_test_gmail()
            return {"ok": ok, "message": msg}
        elif action == "set_vram_policy":
            vm.set_vram_policy(str(payload.get("policy") or "exclusive"))
        elif action == "set_idle_reclaim_minutes":
            vm.set_idle_reclaim_minutes(int(payload.get("minutes", 15)))
        elif action == "set_desktop_notify":
            vm.set_desktop_notify_enabled(bool(payload.get("enabled", True)))
        elif action == "add_task":
            t = vm.task_engine.add_task(payload)
            return {"ok": True, "task_id": t.id}
        elif action == "delete_task":
            vm.task_engine.delete_task(str(payload.get("task_id") or ""))
        elif action == "cancel_task":
            vm.task_engine.cancel_task(str(payload.get("task_id") or ""))
        elif action == "trigger_task_now":
            vm.task_engine.trigger_now(str(payload.get("task_id") or ""))
        elif action == "agent_add_project":
            ok, msg, pid = vm.agent_workbench.add_project(str(payload.get("path") or ""))
            return {"ok": ok, "message": msg, "project_id": pid}
        elif action == "agent_remove_project":
            vm.agent_workbench.remove_project(str(payload.get("project_id") or ""))
        elif action == "agent_create_session":
            sess = vm.agent_workbench.create_session(
                project_id=str(payload.get("project_id") or ""),
                title=str(payload.get("title") or ""),
                permission_mode=str(payload.get("permission_mode") or "smart"),
            )
            return {"ok": sess is not None, "session_id": sess.id if sess else None}
        elif action == "agent_select_session":
            vm.agent_workbench.select_session(str(payload.get("session_id") or ""))
        elif action == "agent_delete_session":
            vm.agent_workbench.delete_session(str(payload.get("session_id") or ""))
        elif action == "agent_clear_session":
            vm.agent_workbench.clear_session(str(payload.get("session_id") or ""))
        elif action == "agent_set_permission_mode":
            vm.agent_workbench.set_permission_mode(
                str(payload.get("session_id") or ""),
                str(payload.get("mode") or "smart"),
            )
        elif action == "agent_rename_session":
            ok = vm.agent_workbench.rename_session(
                str(payload.get("session_id") or ""),
                str(payload.get("title") or ""),
            )
            return {"ok": ok}
        elif action == "agent_archive_session":
            ok = vm.agent_workbench.set_session_archived(
                str(payload.get("session_id") or ""),
                bool(payload.get("archived", True)),
            )
            return {"ok": ok}
        elif action == "agent_set_model":
            vm.agent_workbench.set_session_model(
                str(payload.get("session_id") or ""),
                str(payload.get("model_id") or ""),
            )
        elif action == "agent_set_effort":
            vm.agent_workbench.set_session_effort(
                str(payload.get("session_id") or ""),
                str(payload.get("effort") or "high"),
            )
        elif action == "agent_send_message":
            ok, msg = vm.agent_workbench.send_message(
                str(payload.get("session_id") or ""),
                str(payload.get("content") or ""),
            )
            return {"ok": ok, "message": msg}
        elif action == "agent_stop_session":
            vm.agent_workbench.stop_session(str(payload.get("session_id") or ""))
        elif action == "agent_respond_approval":
            ok, msg = vm.agent_workbench.respond_approval(
                str(payload.get("session_id") or ""),
                str(payload.get("request_id") or ""),
                str(payload.get("decision") or ""),
            )
            return {"ok": ok, "message": msg}
        elif action == "request_app_close":
            return vm.request_app_close()
        elif action == "dismiss_close_prompt":
            vm.dismiss_close_prompt()
        elif action == "confirm_app_close":
            return vm.confirm_app_close()
        elif action == "minimize_app_window":
            vm.minimize_app_window()
        else:
            return {"ok": False, "error": f"Unknown action: {action}"}

        return {"ok": True}
