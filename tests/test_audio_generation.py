import ast
import base64
import time
import tempfile
import unittest
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock, patch

import requests

from windows_app.models import (
    CURATED_HUB_MODELS,
    MODEL_SPEC_MAP,
    ModelModality,
    OpenModelSpec,
    evaluate_colab_gpu_compatibility,
)
from windows_app.viewmodel import OmniHubViewModel
from windows_app.web_server import WebStudioServer

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_PY_PATH = REPO_ROOT / "app.py"


def _load_app_audio_symbols() -> dict:
    source = APP_PY_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(APP_PY_PATH))
    wanted_assigns = {
        "MINIMAX_H3_BF16_FILES",
        "MINIMAX_H3_REF2VA_BF16_FILES",
        "MODEL_CATALOG",
        "_UNSUPPORTED_HF_PIPELINE_TAGS",
        "_SUPPORTED_TRENDING_PIPELINE_TAGS",
        "_AUDIO_REPO_KEYWORDS",
    }
    wanted_funcs = {
        "_normalize_builtin_model_alias",
        "_infer_hf_modality",
    }
    selected = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id in wanted_assigns for t in node.targets
        ):
            selected.append(node)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id in wanted_assigns:
            selected.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name in wanted_funcs:
            selected.append(node)

    mod = ast.Module(body=selected, type_ignores=[])
    ast.fix_missing_locations(mod)
    ns: Dict[str, Any] = {
        "Any": Any,
        "Dict": Dict,
        "List": List,
        "Optional": Optional,
    }
    exec(compile(mod, str(APP_PY_PATH), "exec"), ns)
    return ns


def _make_wav_bytes(num_frames: int = 800, sample_rate: int = 24000) -> bytes:
    import io

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x01\x00" * num_frames)
    return buf.getvalue()


class AudioGenerationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg_dir = Path(self.tmp.name) / "config"
        self.media_dir = Path(self.tmp.name) / "media"
        self.cfg_dir.mkdir(parents=True, exist_ok=True)
        self.media_dir.mkdir(parents=True, exist_ok=True)

        self.patch_cfg = patch("windows_app.viewmodel.get_app_config_dir", return_value=self.cfg_dir)
        self.patch_cfg.start()

        self.vm = OmniHubViewModel()
        self.vm.set_local_media_dir(str(self.media_dir))
        self.server = WebStudioServer(self.vm, host="127.0.0.1", port=0)
        self.base = self.server.start()

    def tearDown(self) -> None:
        try:
            self.vm.shutdown()
        finally:
            self.server.stop()
            self.patch_cfg.stop()
            self.tmp.cleanup()

    def _get_state(self) -> dict:
        r = requests.get(f"{self.base}/api/state", timeout=5)
        self.assertEqual(r.status_code, 200)
        return r.json()

    def _post_action(self, action: str, payload: dict | None = None) -> tuple[dict, dict]:
        r = requests.post(
            f"{self.base}/api/action",
            json={"action": action, "payload": payload or {}},
            timeout=5,
        )
        self.assertEqual(r.status_code, 200)
        return r.json(), self._get_state()

    def test_app_audio_catalog_and_hf_inference(self) -> None:
        ns = _load_app_audio_symbols()
        catalog = ns["MODEL_CATALOG"]
        for mid in ("qwen3_tts_custom", "qwen3_tts_clone", "chatterbox_tts", "acestep_v15_xl_turbo", "mmaudio_large_44k"):
            self.assertIn(mid, catalog)
            self.assertEqual(catalog[mid]["modality"], "audio")
            self.assertTrue(len(catalog[mid]["files"]) >= 2)

        norm_fn = ns["_normalize_builtin_model_alias"]
        self.assertEqual(norm_fn(None, "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"), "qwen3_tts_custom")
        self.assertEqual(norm_fn(None, "ResembleAI/chatterbox"), "chatterbox_tts")
        self.assertEqual(norm_fn(None, "ACE-Music/acestep-v15-xl-turbo-diffusers"), "acestep_v15_xl_turbo")
        self.assertEqual(norm_fn(None, "hkchengrex/MMAudio"), "mmaudio_large_44k")

        self.assertIn("text-to-speech", ns["_SUPPORTED_TRENDING_PIPELINE_TAGS"])
        self.assertIn("text-to-audio", ns["_SUPPORTED_TRENDING_PIPELINE_TAGS"])
        self.assertNotIn("text-to-speech", ns["_UNSUPPORTED_HF_PIPELINE_TAGS"])

        infer_fn = ns["_infer_hf_modality"]
        self.assertEqual(infer_fn("Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign", "", [], False), "audio")
        self.assertEqual(infer_fn("ResembleAI/chatterbox", "", [], False), "audio")
        self.assertEqual(infer_fn("custom/my-tts", "text-to-speech", [], False), "audio")
        self.assertEqual(infer_fn("cvssp/audioldm2", "text-to-audio", [], False), "audio")

    def test_app_audio_mime_and_upload_extensions(self) -> None:
        src = APP_PY_PATH.read_text(encoding="utf-8")
        for ext in (".wav", ".mp3", ".flac", ".ogg", ".m4a"):
            self.assertIn(f'"{ext}"', src)
        self.assertIn('"audio/wav"', src)
        self.assertIn('"audio/mpeg"', src)
        self.assertIn('".json", ".txt", ".vocab", ".model", ".yaml", ".yml"', src)

    def test_models_audio_catalog_and_t4_compatibility(self) -> None:
        for mid in ("qwen3_tts_custom", "qwen3_tts_clone", "chatterbox_tts", "acestep_v15_xl_turbo", "mmaudio_large_44k"):
            spec = MODEL_SPEC_MAP[mid]
            self.assertEqual(spec.modality, ModelModality.AUDIO)
            self.assertEqual(spec.category_tag, "audio")
            fit = evaluate_colab_gpu_compatibility(spec.approx_size_gb, spec.modality.value, model_id=spec.id)
            t4_entry = next(e for e in fit["gpu_matrix"] if e["tier"] == "T4")
            self.assertIn(t4_entry["status"], ("recommended", "compatible"))

        audio_curated = [m for m in CURATED_HUB_MODELS if m.get("modality") == "audio"]
        self.assertGreaterEqual(len(audio_curated), 4)

        custom_audio = OpenModelSpec.from_custom_dict({
            "repo_id": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
            "modality": "audio",
            "pipeline_arch": "qwen3_tts_design",
            "approx_size_gb": 4.5,
        })
        self.assertEqual(custom_audio.modality, ModelModality.AUDIO)
        self.assertEqual(custom_audio.category_tag, "audio")

    def test_local_audio_upload_range_serve_rename_and_trash_restore(self) -> None:
        wav_bytes = _make_wav_bytes()
        up = requests.post(
            f"{self.base}/api/media/upload?filename=voice_sample.wav&project_id=proj_default",
            data=wav_bytes,
            headers={"Content-Type": "audio/wav"},
            timeout=5,
        )
        self.assertEqual(up.status_code, 200)
        up_data = up.json()
        self.assertTrue(up_data["ok"])
        self.assertFalse(up_data["item"]["is_image"])
        self.assertTrue(up_data["item"]["is_audio"])

        st = self._get_state()
        item = next(it for it in st["local_media_items"] if it["filename"] == up_data["item"]["filename"])
        self.assertTrue(item["is_audio"])
        self.assertFalse(item["is_image"])

        # Byte-range audio playback serving
        media_resp = requests.get(
            f"{self.base}{item['url']}",
            headers={"Range": "bytes=0-15"},
            timeout=5,
        )
        self.assertEqual(media_resp.status_code, 206)
        self.assertEqual(media_resp.headers.get("Content-Type"), "audio/wav")
        self.assertEqual(media_resp.content[:4], b"RIFF")

        # Rename keeps .wav extension
        ren, st = self._post_action("rename_local_media", {"path": item["path"], "new_name": "renamed_clip"})
        self.assertTrue(ren["ok"])
        renamed_item = next(it for it in st["local_media_items"] if it["filename"] == "renamed_clip.wav")
        self.assertTrue(renamed_item["is_audio"])

        # Trash & restore preserve is_audio
        trashed, st = self._post_action("trash_local_media", {"paths": [renamed_item["path"]]})
        self.assertTrue(trashed["ok"])
        t_item = next(t for t in st["trash_media_items"] if t["filename"] == "renamed_clip.wav")
        self.assertTrue(t_item["is_audio"])

        restored, st = self._post_action("restore_trash_media", {"trash_ids": [t_item["trash_id"]]})
        self.assertTrue(restored["ok"])
        self.assertTrue(any(it["filename"] == "renamed_clip.wav" and it["is_audio"] for it in st["local_media_items"]))

    def test_audio_params_and_model_filter_actions(self) -> None:
        _, st = self._post_action("set_model_filter", {"filter": "audio"})
        self.assertEqual(st["model_category_filter"], "audio")

        _, st = self._post_action("set_audio_params", {
            "audio_duration": 999,
            "audio_lyrics": "[Verse]\nHello world",
            "audio_voice": "Ryan",
            "audio_gemini_voice": "Puck",
            "audio_language": "English",
            "audio_instruct": "Cheerful tone",
            "audio_ref_text": "Original line",
            "audio_cfg_scale": 6.5,
        })
        self.assertEqual(st["audio_duration"], 240.0)
        self.assertEqual(st["audio_lyrics"], "[Verse]\nHello world")
        self.assertEqual(st["audio_voice"], "Ryan")
        self.assertEqual(st["audio_gemini_voice"], "Puck")
        self.assertEqual(st["audio_language"], "English")
        self.assertEqual(st["audio_instruct"], "Cheerful tone")
        self.assertEqual(st["audio_ref_text"], "Original line")
        self.assertEqual(st["audio_cfg_scale"], 6.5)

    def test_gemini_tts_no_gpu_generation_flow(self) -> None:
        self._post_action("set_ai_studio_api_key", {"api_key": "AIzaSyMockTestKeyForAudio12345"})
        self._post_action("set_audio_params", {"audio_gemini_voice": "Aoede", "audio_instruct": "Calm"})

        fake_pcm = b"\x02\x00" * 1200
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.content = b"{}"
        fake_resp.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{"inlineData": {"mimeType": "audio/L16;rate=24000", "data": base64.b64encode(fake_pcm).decode()}}]
                }
            }]
        }

        real_post = requests.post

        def _selective_post(url: str, *args, **kwargs):
            if "generativelanguage.googleapis.com" in str(url):
                return fake_resp
            return real_post(url, *args, **kwargs)

        with patch("windows_app.ai_studio_client.requests.post", side_effect=_selective_post) as mock_post:
            res, _ = self._post_action("start_generation", {
                "visual_prompt": "欢迎使用 OmniHub 语音配音功能。",
                "audio_engine_override": "gemini_tts",
            })
            self.assertTrue(res["started"])

            deadline = time.time() + 5.0
            st = self._get_state()
            while st["is_generating"] and time.time() < deadline:
                time.sleep(0.05)
                st = self._get_state()

            self.assertFalse(st["is_generating"])
            self.assertTrue(any("generativelanguage.googleapis.com" in str(c.args[0]) for c in mock_post.call_args_list))
            audio_items = [
                it for it in st["local_media_items"]
                if it.get("is_audio") and Path(it["path"]).resolve().parent == self.media_dir.resolve()
            ]
            self.assertEqual(len(audio_items), 1)
            out_path = Path(audio_items[0]["path"])
            self.assertTrue(out_path.exists())
            self.assertEqual(out_path.read_bytes()[:4], b"RIFF")
            self.assertTrue(st["current_media_is_audio"])

    def test_gemini_tts_requires_api_key(self) -> None:
        self.vm.ai_studio_api_key = ""
        res, st = self._post_action("start_generation", {
            "visual_prompt": "测试未填 Key",
            "audio_engine_override": "gemini_tts",
        })
        self.assertFalse(res["started"])
        self.assertIn("API Key", st["status_message"])

    def test_cloud_audio_clone_and_v2a_require_reference_asset(self) -> None:
        self.vm.is_connected = True
        self.vm.colab_server_url = "https://example.gradio.live"

        self.vm.select_model("qwen3_tts_clone")
        self.vm.loaded_model_ids = ["qwen3_tts_clone"]
        self.vm.visual_prompt = "克隆配音测试"
        started_clone = self.vm.start_generation(reference_media_paths=[])
        self.assertFalse(started_clone)

        self.vm.select_model("mmaudio_large_44k")
        self.vm.set_task_mode("v2a")
        self.vm.loaded_model_ids = ["mmaudio_large_44k"]
        self.vm.visual_prompt = "海浪声"
        started_v2a = self.vm.start_generation(reference_media_paths=[])
        self.assertFalse(started_v2a)

    def test_cloud_audio_generation_submits_audio_fields(self) -> None:
        ref_wav = self.media_dir / "ref_voice.wav"
        ref_wav.write_bytes(_make_wav_bytes())
        self.vm.refresh_local_media_gallery(auto_select_first=False)

        self.vm.is_connected = True
        self.vm.colab_server_url = "https://example.gradio.live"
        self.vm.select_model("qwen3_tts_clone")
        self.vm.loaded_model_ids = ["qwen3_tts_clone"]
        self.vm.audio_language = "Chinese"
        self.vm.audio_ref_text = "你好，这是参考音频"
        self.vm.visual_prompt = "请用这个声音读出新台词"

        captured_payloads: list = []

        def fake_admin_req(method: str, url: str, **kwargs):
            resp = MagicMock()
            resp.status_code = 200
            if url.endswith("/minimax_api/upload_ref"):
                resp.json.return_value = {"ref_id": "abcdef1234567890"}
            elif url.endswith("/minimax_api/generate"):
                captured_payloads.append(kwargs.get("json"))
                resp.json.return_value = {"status": "failed", "message": "stop_after_submit"}
            else:
                resp.json.return_value = {}
            return resp

        with patch.object(self.vm, "_admin_request", side_effect=fake_admin_req):
            started = self.vm.start_generation(reference_media_paths=[str(ref_wav)])
            self.assertTrue(started)
            deadline = time.time() + 3.0
            while self.vm.is_generating and time.time() < deadline:
                time.sleep(0.05)

        self.assertEqual(len(captured_payloads), 1)
        p = captured_payloads[0]
        self.assertEqual(p["model_id"], "qwen3_tts_clone")
        self.assertEqual(p["task_mode"], "tts_clone")
        self.assertEqual(p["audio_language"], "Chinese")
        self.assertEqual(p["audio_ref_text"], "你好，这是参考音频")
        self.assertEqual(p["reference_items"][0]["type"], "audio")
        self.assertEqual(p["reference_items"][0]["ref_id"], "abcdef1234567890")

    def test_chatterbox_tts_params_and_colab_payload(self) -> None:
        ref_wav = self.media_dir / "chatterbox_ref.wav"
        ref_wav.write_bytes(_make_wav_bytes())
        self.vm.refresh_local_media_gallery(auto_select_first=False)

        _, st = self._post_action("set_audio_params", {
            "audio_exaggeration": 0.7,
            "audio_pace_cfg": 0.3,
        })
        self.assertEqual(st["audio_exaggeration"], 0.7)
        self.assertEqual(st["audio_pace_cfg"], 0.3)

        self.vm.is_connected = True
        self.vm.colab_server_url = "https://example.gradio.live"
        self.vm.select_model("chatterbox_tts")
        self.vm.loaded_model_ids = ["chatterbox_tts"]
        self.vm.visual_prompt = "Hey, I'm Rocky, and this is Rocky Talk."

        captured_payloads: list = []

        def fake_admin_req(method: str, url: str, **kwargs):
            resp = MagicMock()
            resp.status_code = 200
            if url.endswith("/minimax_api/upload_ref"):
                resp.json.return_value = {"ref_id": "cbref12345678901"}
            elif url.endswith("/minimax_api/generate"):
                captured_payloads.append(kwargs.get("json"))
                resp.json.return_value = {"status": "failed", "message": "stop_after_submit"}
            else:
                resp.json.return_value = {}
            return resp

        with patch.object(self.vm, "_admin_request", side_effect=fake_admin_req):
            started = self.vm.start_generation(reference_media_paths=[str(ref_wav)])
            self.assertTrue(started)
            deadline = time.time() + 3.0
            while self.vm.is_generating and time.time() < deadline:
                time.sleep(0.05)

        self.assertEqual(len(captured_payloads), 1)
        p = captured_payloads[0]
        self.assertEqual(p["model_id"], "chatterbox_tts")
        self.assertEqual(p["task_mode"], "tts_clone")
        self.assertEqual(p["audio_exaggeration"], 0.7)
        self.assertEqual(p["audio_pace_cfg"], 0.3)
        self.assertEqual(p["reference_items"][0]["type"], "audio")
        self.assertEqual(p["reference_items"][0]["ref_id"], "cbref12345678901")

    def test_gemini_tts_voices_catalog_complete(self) -> None:
        from windows_app.ai_studio_client import GEMINI_TTS_VOICES

        self.assertEqual(len(GEMINI_TTS_VOICES), 30)
        ids = [v["id"] for v in GEMINI_TTS_VOICES]
        self.assertEqual(len(set(ids)), 30)
        for required_id in ("Achernar", "Charon", "Kore", "Pulcherrima", "Sadaltager", "Zubenelgenubi"):
            self.assertIn(required_id, ids)
        for entry in GEMINI_TTS_VOICES:
            self.assertIn(entry["gender"], {"female", "male", "ungendered"})
            self.assertTrue(entry["label_zh"].strip())
            self.assertTrue(entry["label_en"].strip())

        st = self._get_state()
        self.assertEqual(len(st["gemini_tts_voices"]), 30)

    def test_gemini_custom_voice_crud_and_persistence(self) -> None:
        res, st = self._post_action("save_gemini_custom_voice", {
            "name": 'A-Rocky-"Charon"',
            "base_voice": "Charon",
            "style_instruct": "Consistent deep-baritone documentary narration, calm pace.",
        })
        self.assertTrue(res["ok"])
        preset_id = res["preset"]["id"]
        self.assertEqual(st["active_gemini_custom_voice_id"], preset_id)
        self.assertEqual(len(st["gemini_custom_voices"]), 1)
        self.assertEqual(st["gemini_custom_voices"][0]["base_voice"], "Charon")

        # Update existing preset
        upd, st = self._post_action("save_gemini_custom_voice", {
            "preset_id": preset_id,
            "name": 'A-Rocky-"Charon"',
            "base_voice": "Orus",
            "style_instruct": "Updated steady narration style.",
        })
        self.assertTrue(upd["ok"])
        self.assertEqual(len(st["gemini_custom_voices"]), 1)
        self.assertEqual(st["gemini_custom_voices"][0]["base_voice"], "Orus")
        self.assertEqual(st["gemini_custom_voices"][0]["style_instruct"], "Updated steady narration style.")

        # Persistence across fresh ViewModel instance
        vm_reloaded = OmniHubViewModel()
        try:
            self.assertEqual(len(vm_reloaded.gemini_custom_voices), 1)
            self.assertEqual(vm_reloaded.gemini_custom_voices[0]["name"], 'A-Rocky-"Charon"')
            self.assertEqual(vm_reloaded.gemini_custom_voices[0]["base_voice"], "Orus")
        finally:
            vm_reloaded.shutdown()

        # Delete clears active custom voice reference
        dres, st = self._post_action("delete_gemini_custom_voice", {"preset_id": preset_id})
        self.assertTrue(dres["ok"])
        self.assertEqual(st["gemini_custom_voices"], [])
        self.assertEqual(st["active_gemini_custom_voice_id"], "")

    def test_preview_gemini_tts_returns_data_url_without_saving_file(self) -> None:
        self._post_action("set_ai_studio_api_key", {"api_key": "AIzaSyMockPreviewKey12345"})
        fake_pcm = b"\x03\x00" * 600
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.content = b"{}"
        fake_resp.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{"inlineData": {"mimeType": "audio/L16;rate=24000", "data": base64.b64encode(fake_pcm).decode()}}]
                }
            }]
        }
        real_post = requests.post

        def _selective_post(url: str, *args, **kwargs):
            if "generativelanguage.googleapis.com" in str(url):
                return fake_resp
            return real_post(url, *args, **kwargs)

        before_items = len(self._get_state()["local_media_items"])
        with patch("windows_app.ai_studio_client.requests.post", side_effect=_selective_post):
            res, st = self._post_action("preview_gemini_tts", {
                "voice_name": "Charon",
                "text": "你好，这是试听示例。",
                "style_instruct": "低沉克制的纪录片男声",
            })
        self.assertTrue(res["ok"])
        self.assertTrue(res["audio_data_url"].startswith("data:audio/wav;base64,"))
        self.assertEqual(len(st["local_media_items"]), before_items)

    def test_preview_gemini_tts_disk_cache_avoids_duplicate_api_calls(self) -> None:
        self._post_action("set_ai_studio_api_key", {"api_key": "AIzaSyMockCacheKey12345"})
        fake_pcm = b"\x04\x00" * 400
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.content = b"{}"
        fake_resp.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{"inlineData": {"mimeType": "audio/L16;rate=24000", "data": base64.b64encode(fake_pcm).decode()}}]
                }
            }]
        }
        api_calls: list = []
        real_post = requests.post

        def _selective_post(url: str, *args, **kwargs):
            if "generativelanguage.googleapis.com" in str(url):
                api_calls.append(url)
                return fake_resp
            return real_post(url, *args, **kwargs)

        payload = {
            "voice_name": "Charon",
            "text": "缓存命中验证示例文本。",
            "style_instruct": "沉稳低沉纪录片旁白",
        }
        with patch("windows_app.ai_studio_client.requests.post", side_effect=_selective_post):
            res1, _ = self._post_action("preview_gemini_tts", payload)
            res2, _ = self._post_action("preview_gemini_tts", payload)

        self.assertTrue(res1["ok"])
        self.assertTrue(res2["ok"])
        self.assertEqual(res1["audio_data_url"], res2["audio_data_url"])
        self.assertEqual(len(api_calls), 1)
        cache_dir = self.cfg_dir / "tts_preview_cache"
        self.assertTrue(cache_dir.exists())
        self.assertEqual(len(list(cache_dir.glob("*.wav"))), 1)

        # Fresh ViewModel & server instance should reuse disk cache without any new API call
        vm2 = OmniHubViewModel()
        srv2 = WebStudioServer(vm2, host="127.0.0.1", port=0)
        base2 = srv2.start()
        try:
            with patch("windows_app.ai_studio_client.requests.post", side_effect=_selective_post):
                r3 = requests.post(
                    f"{base2}/api/action",
                    json={"action": "preview_gemini_tts", "payload": payload},
                    timeout=5,
                )
                r3.raise_for_status()
                res3 = r3.json()
            self.assertTrue(res3["ok"])
            self.assertEqual(res3["audio_data_url"], res1["audio_data_url"])
            self.assertEqual(len(api_calls), 1)
        finally:
            srv2.stop()
            vm2.shutdown()

    def test_gemini_tts_friendly_localized_errors(self) -> None:
        from windows_app import ai_studio_client as _asc

        resp_429 = MagicMock()
        resp_429.status_code = 429
        resp_429.text = ""
        resp_429.reason = "Too Many Requests"
        resp_429.json.return_value = {
            "error": {
                "message": (
                    "You exceeded your current quota. "
                    "* Quota exceeded for metric: generativelanguage.googleapis.com/generate_content_free_tier_requests, "
                    "limit: 10, model: gemini-2.5-flash-tts. Please retry in 3h13m16.895371098s."
                )
            }
        }
        zh_429 = _asc._format_gemini_tts_error(resp_429, language="zh")
        self.assertIn("今日 Gemini 免费语音额度已用完", zh_429)
        self.assertIn("10 次/天", zh_429)
        self.assertIn("3 小时 13 分钟", zh_429)

        en_429 = _asc._format_gemini_tts_error(resp_429, language="en")
        self.assertIn("Daily free Gemini TTS quota reached", en_429)
        self.assertIn("10 requests/day", en_429)
        self.assertIn("3h 13m", en_429)

        resp_402 = MagicMock()
        resp_402.status_code = 402
        resp_402.text = ""
        resp_402.reason = "Payment Required"
        resp_402.json.return_value = {"error": {"message": "Your prepayment credits are depleted."}}
        self.assertIn("预付余额已用完", _asc._format_gemini_tts_error(resp_402, language="zh"))
        self.assertIn("prepayment credits are depleted", _asc._format_gemini_tts_error(resp_402, language="en"))

        resp_401 = MagicMock()
        resp_401.status_code = 401
        resp_401.text = ""
        resp_401.reason = "Unauthorized"
        resp_401.json.return_value = {"error": {"message": "API key not valid. Please pass a valid API key."}}
        zh_401 = _asc._format_gemini_tts_error(resp_401, language="zh")
        en_401 = _asc._format_gemini_tts_error(resp_401, language="en")
        self.assertIn("Gemini API Key 无效", zh_401)
        self.assertIn("API key not valid", zh_401)
        self.assertIn("Invalid Gemini API Key", en_401)
        self.assertIn("API key not valid", en_401)

        resp_403 = MagicMock()
        resp_403.status_code = 403
        resp_403.text = ""
        resp_403.reason = "Forbidden"
        resp_403.json.return_value = {"error": {"message": "The caller does not have permission for this feature."}}
        zh_403 = _asc._format_gemini_tts_error(resp_403, language="zh")
        en_403 = _asc._format_gemini_tts_error(resp_403, language="en")
        self.assertIn("HTTP 403", zh_403)
        self.assertNotIn("API Key 无效", zh_403)
        self.assertIn("The caller does not have permission for this feature.", zh_403)
        self.assertIn("HTTP 403", en_403)
        self.assertNotIn("Invalid Gemini API Key", en_403)
        self.assertIn("The caller does not have permission for this feature.", en_403)

    def test_gemini_tts_models_catalog_default_and_persistence(self) -> None:
        from windows_app.ai_studio_client import DEFAULT_GEMINI_TTS_MODEL, GEMINI_TTS_MODELS

        self.assertEqual(DEFAULT_GEMINI_TTS_MODEL, "gemini-3.8-flash-tts")
        self.assertEqual(len(GEMINI_TTS_MODELS), 5)
        model_ids = [m["id"] for m in GEMINI_TTS_MODELS]
        self.assertIn("gemini-3.8-flash-tts", model_ids)
        self.assertIn("gemini-2.5-flash-preview-tts", model_ids)
        self.assertIn("gemini-2.5-pro-preview-tts", model_ids)

        st0 = self._get_state()
        self.assertEqual(st0["audio_gemini_model"], "gemini-3.8-flash-tts")
        self.assertEqual(len(st0["gemini_tts_models"]), 5)

        _, st1 = self._post_action("set_audio_params", {"audio_gemini_model": "gemini-2.5-pro-preview-tts"})
        self.assertEqual(st1["audio_gemini_model"], "gemini-2.5-pro-preview-tts")

        # Persistence across fresh ViewModel instance
        vm2 = OmniHubViewModel()
        try:
            self.assertEqual(vm2.audio_gemini_model, "gemini-2.5-pro-preview-tts")
        finally:
            vm2.shutdown()

        # Unknown model falls back to default latest model
        _, st2 = self._post_action("set_audio_params", {"audio_gemini_model": "invalid-tts-model"})
        self.assertEqual(st2["audio_gemini_model"], "gemini-3.8-flash-tts")

    def test_gemini_38_structured_payload_and_wav_passthrough(self) -> None:
        from windows_app import ai_studio_client as _asc

        self._post_action("set_ai_studio_api_key", {"api_key": "AIzaSyMockV38Key12345"})
        raw_wav = _make_wav_bytes(num_frames=320, sample_rate=24000)
        captured: list = []

        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.content = b"{}"
        fake_resp.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(raw_wav).decode()}}]
                }
            }]
        }

        def _capture_post(url: str, *args, **kwargs):
            if "generativelanguage.googleapis.com" in str(url):
                captured.append((str(url), kwargs.get("json")))
                return fake_resp
            return requests.post(url, *args, **kwargs)

        out_path = self.media_dir / "v38_test.wav"
        with patch("windows_app.ai_studio_client.requests.post", side_effect=_capture_post):
            ok, _ = _asc.synthesize_tts_wav(
                api_key="AIzaSyMockV38Key12345",
                text="The lighthouse flickered on. <short pause> Nobody spoke.",
                output_wav_path=out_path,
                voice_name="Charon",
                style_instruct="Calm documentary baritone",
                model_id="gemini-3.8-flash-tts",
            )
        self.assertTrue(ok)
        self.assertEqual(out_path.read_bytes(), raw_wav)
        self.assertEqual(len(captured), 1)
        req_url, body = captured[0]
        self.assertIn("models/gemini-3.8-flash-tts:generateContent", req_url)
        part = body["contents"][0]["parts"][0]
        self.assertEqual(part["text"], "The lighthouse flickered on. <short pause> Nobody spoke.")
        self.assertEqual(
            part["speechMetadata"],
            {"speaker": "Charon", "style": "Calm documentary baritone"},
        )
        gen_cfg = body["generationConfig"]
        self.assertNotIn("responseMimeType", gen_cfg)
        self.assertNotIn("speechMetadata", gen_cfg)
        self.assertEqual(gen_cfg["responseModalities"], ["AUDIO"])
        self.assertEqual(
            gen_cfg["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"],
            "Charon",
        )

    def test_gemini_38_speech_metadata_400_auto_fallback(self) -> None:
        from windows_app import ai_studio_client as _asc

        raw_wav = _make_wav_bytes(num_frames=240, sample_rate=24000)
        resp_400_part = MagicMock()
        resp_400_part.status_code = 400
        resp_400_part.text = ""
        resp_400_part.reason = "Bad Request"
        resp_400_part.json.return_value = {
            "error": {"message": 'Invalid JSON payload received. Unknown name "speechMetadata" at \'contents[0].parts[0]\''}
        }
        resp_400_sys = MagicMock()
        resp_400_sys.status_code = 400
        resp_400_sys.text = ""
        resp_400_sys.reason = "Bad Request"
        resp_400_sys.json.return_value = {
            "error": {"message": "Developer instruction is not enabled for this model"}
        }
        resp_ok = MagicMock()
        resp_ok.status_code = 200
        resp_ok.content = b"{}"
        resp_ok.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(raw_wav).decode()}}]
                }
            }]
        }
        calls: list = []

        def _fake_post_sep(url: str, *args, **kwargs):
            calls.append(kwargs.get("json"))
            return resp_400_part if len(calls) == 1 else resp_ok

        meta_sep: dict = {}
        out_path = self.media_dir / "v38_fallback_sep.wav"
        with patch("windows_app.ai_studio_client.requests.post", side_effect=_fake_post_sep):
            ok, _ = _asc.synthesize_tts_wav(
                api_key="AIzaSyMockFallbackKey123",
                text="Hello world.",
                output_wav_path=out_path,
                voice_name="Puck",
                style_instruct="Smart, sharp tech YouTuber",
                model_id="gemini-3.8-flash-tts",
                meta_out=meta_sep,
            )
        self.assertTrue(ok)
        self.assertEqual(len(calls), 2)
        self.assertEqual(meta_sep["style_mode_used"], "separate_part")
        self.assertIn("speechMetadata", calls[0]["contents"][0]["parts"][0])
        self.assertEqual(calls[1]["contents"][0]["parts"][0]["text"], "Hello world.")
        self.assertEqual(calls[1]["contents"][0]["parts"][1]["speechMetadata"], {"style": "Smart, sharp tech YouTuber"})

        calls.clear()

        def _fake_post_plain(url: str, *args, **kwargs):
            calls.append(kwargs.get("json"))
            if len(calls) <= 2:
                return resp_400_part
            if len(calls) == 3:
                return resp_400_sys
            return resp_ok

        meta_plain: dict = {}
        out_path2 = self.media_dir / "v38_fallback_plain.wav"
        with patch("windows_app.ai_studio_client.requests.post", side_effect=_fake_post_plain):
            ok2, _ = _asc.synthesize_tts_wav(
                api_key="AIzaSyMockFallbackKey123",
                text="Hello world.",
                output_wav_path=out_path2,
                voice_name="Puck",
                style_instruct="Smart, sharp tech YouTuber",
                model_id="gemini-3.8-flash-tts",
                meta_out=meta_plain,
            )
        self.assertTrue(ok2)
        self.assertEqual(len(calls), 4)
        self.assertEqual(meta_plain["style_mode_used"], "plain_fallback")
        self.assertTrue(meta_plain.get("style_fallback_reason"))
        self.assertNotIn("systemInstruction", calls[3])
        self.assertEqual(calls[3]["contents"][0]["parts"][0]["text"], "Hello world.")

    def test_legacy_tts_bilingual_prompt_and_model_scoped_cache(self) -> None:
        from windows_app import ai_studio_client as _asc

        en_body = _asc._build_legacy_tts_prompt("Welcome back.", "Warm, calm storytelling")
        self.assertEqual(
            en_body,
            "# DIRECTOR'S NOTES\nStyle: Warm, calm storytelling\n\n# TRANSCRIPT\nWelcome back.",
        )

        zh_body = _asc._build_legacy_tts_prompt("欢迎回来。", "低沉沉稳的旁白")
        self.assertEqual(
            zh_body,
            "# 演绎说明\n风格：低沉沉稳的旁白\n\n# 朗读正文\n欢迎回来。",
        )

        # Ensure cache keys isolate different models for the same voice/text/style
        self._post_action("set_ai_studio_api_key", {"api_key": "AIzaSyMockCacheSplit123"})
        fake_pcm = b"\x05\x00" * 300
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.content = b"{}"
        fake_resp.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{"inlineData": {"mimeType": "audio/L16;rate=24000", "data": base64.b64encode(fake_pcm).decode()}}]
                }
            }]
        }
        urls_called: list[str] = []
        real_post = requests.post

        def _capture(url: str, *args, **kwargs):
            if "generativelanguage.googleapis.com" in str(url):
                urls_called.append(str(url))
                return fake_resp
            return real_post(url, *args, **kwargs)

        with patch("windows_app.ai_studio_client.requests.post", side_effect=_capture):
            r1, _ = self._post_action("preview_gemini_tts", {
                "model_id": "gemini-3.8-flash-tts",
                "voice_name": "Charon",
                "text": "模型隔离试听测试。",
                "style_instruct": "沉稳",
            })
            r2, _ = self._post_action("preview_gemini_tts", {
                "model_id": "gemini-2.5-flash-preview-tts",
                "voice_name": "Charon",
                "text": "模型隔离试听测试。",
                "style_instruct": "沉稳",
            })
        self.assertTrue(r1["ok"])
        self.assertTrue(r2["ok"])
        self.assertEqual(len(urls_called), 2)
        self.assertIn("gemini-3.8-flash-tts:generateContent", urls_called[0])
        self.assertIn("gemini-2.5-flash-preview-tts:generateContent", urls_called[1])

    def test_gemini_tts_models_include_pricing_fields(self) -> None:
        st = self._get_state()
        models = st.get("gemini_tts_models") or []
        self.assertEqual(len(models), 5)
        for m in models:
            self.assertIn("input_usd_per_1m", m)
            self.assertIn("audio_output_usd_per_1m", m)
            self.assertGreater(float(m["input_usd_per_1m"]), 0.0)
            self.assertGreater(float(m["audio_output_usd_per_1m"]), 0.0)

    def test_gemini_tts_usage_accounting_and_cache_exclusion(self) -> None:
        self._post_action("set_ai_studio_api_key", {"api_key": "AIzaSyMockUsageKey12345"})
        fake_wav = _make_wav_bytes(num_frames=400, sample_rate=24000)
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.content = b"{}"
        fake_resp.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(fake_wav).decode()}}]
                }
            }],
            "usageMetadata": {
                "promptTokenCount": 200,
                "candidatesTokenCount": 1000,
            },
        }
        real_post = requests.post

        def _selective_post(url: str, *args, **kwargs):
            if "generativelanguage.googleapis.com" in str(url):
                return fake_resp
            return real_post(url, *args, **kwargs)

        payload = {
            "model_id": "gemini-3.8-flash-tts",
            "voice_name": "Kore",
            "text": "用量统计测试文案。",
            "style_instruct": "自然平稳",
        }
        with patch("windows_app.ai_studio_client.requests.post", side_effect=_selective_post):
            r1, st1 = self._post_action("preview_gemini_tts", payload)
            r2, st2 = self._post_action("preview_gemini_tts", payload)

        self.assertTrue(r1["ok"])
        self.assertFalse(r1["cached"])
        self.assertTrue(r2["ok"])
        self.assertTrue(r2["cached"])

        usage = st2["gemini_tts_usage"]
        self.assertEqual(usage["day_requests"], 1)
        self.assertEqual(usage["month_requests"], 1)
        self.assertEqual(usage["last_prompt_tokens"], 200)
        self.assertEqual(usage["last_output_tokens"], 1000)
        self.assertGreater(usage["month_cost_usd"], 0.0)
        self.assertEqual(usage["month_cost_usd"], st1["gemini_tts_usage"]["month_cost_usd"])

        vm_reloaded = OmniHubViewModel()
        try:
            snap = vm_reloaded.get_gemini_tts_usage_snapshot()
            self.assertEqual(snap["day_requests"], 1)
            self.assertEqual(snap["month_cost_usd"], usage["month_cost_usd"])
        finally:
            vm_reloaded.shutdown()

    def test_gemini_tts_429_persists_reset_countdown_and_clears_on_success(self) -> None:
        self._post_action("set_ai_studio_api_key", {"api_key": "AIzaSyMockQuotaKey12345"})
        resp_429 = MagicMock()
        resp_429.status_code = 429
        resp_429.text = ""
        resp_429.reason = "Too Many Requests"
        resp_429.json.return_value = {
            "error": {
                "message": (
                    "Quota exceeded for metric: generate_content_free_tier_requests, "
                    "limit: 10, model: gemini-2.5-flash-tts. Please retry in 3h13m16s."
                )
            }
        }
        fake_wav = _make_wav_bytes(num_frames=320, sample_rate=24000)
        resp_ok = MagicMock()
        resp_ok.status_code = 200
        resp_ok.content = b"{}"
        resp_ok.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(fake_wav).decode()}}]
                }
            }],
            "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 200},
        }
        real_post = requests.post
        state_box = {"resp": resp_429}

        def _selective_post(url: str, *args, **kwargs):
            if "generativelanguage.googleapis.com" in str(url):
                return state_box["resp"]
            return real_post(url, *args, **kwargs)

        payload = {
            "model_id": "gemini-2.5-flash-preview-tts",
            "voice_name": "Charon",
            "text": "限额倒计时测试文案。",
            "style_instruct": "",
        }
        with patch("windows_app.ai_studio_client.requests.post", side_effect=_selective_post):
            r_err, st_err = self._post_action("preview_gemini_tts", payload)

        self.assertFalse(r_err["ok"])
        reset_ts = float(st_err["gemini_tts_usage"]["rate_limit_reset_ts"])
        remaining = reset_ts - time.time()
        self.assertGreater(remaining, 3 * 3600 + 12 * 60)
        self.assertEqual(st_err["gemini_tts_usage"]["rate_limit_daily_cap"], 10)
        self.assertEqual(st_err["gemini_tts_usage"]["rate_limit_model_id"], "gemini-2.5-flash-preview-tts")

        vm_reloaded = OmniHubViewModel()
        try:
            self.assertGreater(vm_reloaded.get_gemini_tts_usage_snapshot()["rate_limit_reset_ts"], time.time())
        finally:
            vm_reloaded.shutdown()

        # Subsequent success on same model clears countdown
        state_box["resp"] = resp_ok
        with patch("windows_app.ai_studio_client.requests.post", side_effect=_selective_post):
            r_ok, st_ok = self._post_action("preview_gemini_tts", payload)
        self.assertTrue(r_ok["ok"])
        self.assertEqual(float(st_ok["gemini_tts_usage"]["rate_limit_reset_ts"]), 0.0)

    def test_design_cloud_voice_creates_and_persists_cloud_voice_id(self) -> None:
        self._post_action("set_ai_studio_api_key", {"api_key": "AIzaSyMockDesignKey12345"})
        sample_wav = _make_wav_bytes(num_frames=160, sample_rate=24000)
        fake_create_resp = MagicMock()
        fake_create_resp.status_code = 200
        fake_create_resp.content = b"{}"
        fake_create_resp.json.return_value = {
            "id": "voices/voice_rocky_puck_99",
            "sample_audio": {
                "mime_type": "audio/wav",
                "data": base64.b64encode(sample_wav).decode(),
            },
        }
        real_post = requests.post

        def _selective_post(url: str, *args, **kwargs):
            if "/v1beta/voices" in str(url):
                return fake_create_resp
            return real_post(url, *args, **kwargs)

        with patch("windows_app.ai_studio_client.requests.post", side_effect=_selective_post):
            res, st = self._post_action("design_gemini_cloud_voice", {
                "name": "A-Rocky-Puck",
                "base_voice": "Puck",
                "style_instruct": "Smart, sharp 30-year-old Silicon Valley tech YouTuber.",
                "model_id": "gemini-3.8-flash-tts",
            })

        self.assertTrue(res["ok"])
        self.assertEqual(res["preset"]["cloud_voice_id"], "voice_rocky_puck_99")
        self.assertTrue(res["sample_audio_data_url"].startswith("data:audio/wav;base64,"))
        self.assertEqual(st["gemini_custom_voices"][0]["cloud_voice_id"], "voice_rocky_puck_99")

        vm_reloaded = OmniHubViewModel()
        try:
            self.assertEqual(vm_reloaded.gemini_custom_voices[0]["cloud_voice_id"], "voice_rocky_puck_99")
        finally:
            vm_reloaded.shutdown()

    def test_gemini_38_uses_cloud_voice_id_and_fallback_voice_config(self) -> None:
        from windows_app import ai_studio_client as _asc

        raw_wav = _make_wav_bytes(num_frames=240, sample_rate=24000)
        resp_400 = MagicMock()
        resp_400.status_code = 400
        resp_400.text = ""
        resp_400.reason = "Bad Request"
        resp_400.json.return_value = {
            "error": {"message": 'Unknown name "voice" at generation_config.speech_config.voice_config'}
        }
        resp_ok = MagicMock()
        resp_ok.status_code = 200
        resp_ok.content = b"{}"
        resp_ok.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(raw_wav).decode()}}]
                }
            }]
        }
        calls: list = []

        def _fake_post(url: str, *args, **kwargs):
            calls.append(kwargs.get("json"))
            return resp_400 if len(calls) <= 2 else resp_ok

        meta: dict = {}
        out_path = self.media_dir / "cloud_voice_ok.wav"
        with patch("windows_app.ai_studio_client.requests.post", side_effect=_fake_post):
            ok, _ = _asc.synthesize_tts_wav(
                api_key="AIzaSyMockCloudUse123",
                text="Hey, I am Rocky.",
                output_wav_path=out_path,
                voice_name="Puck",
                style_instruct="Calm pacing",
                model_id="gemini-3.8-flash-tts",
                meta_out=meta,
                cloud_voice_id="voice_rocky_puck_99",
            )
        self.assertTrue(ok)
        self.assertEqual(meta["style_mode_used"], "cloud_voice")
        self.assertEqual(
            calls[0]["generationConfig"]["speechConfig"]["voiceConfig"],
            {"voice": {"name": "voice_rocky_puck_99"}},
        )
        self.assertEqual(
            calls[2]["generationConfig"]["speechConfig"]["voiceConfig"],
            {"prebuiltVoiceConfig": {"voiceName": "voice_rocky_puck_99"}},
        )

    def test_gemini_38_style_modes_report_actual_mode_and_fallback_reason(self) -> None:
        self._post_action("set_ai_studio_api_key", {"api_key": "AIzaSyMockDiagKey123"})
        raw_wav = _make_wav_bytes(num_frames=160, sample_rate=24000)
        resp_400 = MagicMock()
        resp_400.status_code = 400
        resp_400.text = ""
        resp_400.reason = "Bad Request"
        resp_400.json.return_value = {"error": {"message": 'Unknown name "speechMetadata"'}}
        resp_ok = MagicMock()
        resp_ok.status_code = 200
        resp_ok.content = b"{}"
        resp_ok.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(raw_wav).decode()}}]
                }
            }]
        }
        attempt = {"n": 0}
        real_post = requests.post

        def _selective_post(url: str, *args, **kwargs):
            if "generativelanguage.googleapis.com" in str(url):
                attempt["n"] += 1
                return resp_400 if attempt["n"] <= 3 else resp_ok
            return real_post(url, *args, **kwargs)

        with patch("windows_app.ai_studio_client.requests.post", side_effect=_selective_post):
            res, _ = self._post_action("preview_gemini_tts", {
                "model_id": "gemini-3.8-flash-tts",
                "voice_name": "Puck",
                "text": "Diagnostic test.",
                "style_instruct": "Engaging documentary pacing",
            })
        self.assertTrue(res["ok"])
        self.assertEqual(res["style_mode_used"], "plain_fallback")
        self.assertIn("speechMetadata", res["style_fallback_reason"])

    def test_non_38_model_ignores_cloud_voice_id_and_uses_base_voice(self) -> None:
        from windows_app import ai_studio_client as _asc

        raw_wav = _make_wav_bytes(num_frames=160, sample_rate=24000)
        resp_ok = MagicMock()
        resp_ok.status_code = 200
        resp_ok.content = b"{}"
        resp_ok.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(raw_wav).decode()}}]
                }
            }]
        }
        captured: list = []

        def _capture_post(url: str, *args, **kwargs):
            captured.append(kwargs.get("json"))
            return resp_ok

        out_path = self.media_dir / "non_38_base_voice.wav"
        with patch("windows_app.ai_studio_client.requests.post", side_effect=_capture_post):
            ok, _ = _asc.synthesize_tts_wav(
                api_key="AIzaSyMockNon38Key123",
                text="Hey, I am Rocky.",
                output_wav_path=out_path,
                voice_name="Puck",
                style_instruct="Calm pacing",
                model_id="gemini-3.1-flash-tts-preview",
                cloud_voice_id="voice_rocky_puck_99",
            )
        self.assertTrue(ok)
        self.assertEqual(
            captured[0]["generationConfig"]["speechConfig"]["voiceConfig"],
            {"prebuiltVoiceConfig": {"voiceName": "Puck"}},
        )
        self.assertIn("# DIRECTOR'S NOTES", captured[0]["contents"][0]["parts"][0]["text"])

    def test_create_cloud_designed_voice_403_exposes_google_detail(self) -> None:
        self._post_action("set_ai_studio_api_key", {"api_key": "AIzaSyMockCloud403Key123"})
        fake_403_resp = MagicMock()
        fake_403_resp.status_code = 403
        fake_403_resp.text = ""
        fake_403_resp.reason = "Forbidden"
        fake_403_resp.json.return_value = {
            "error": {"message": "Permission denied: voice design requires allowlist access"}
        }
        real_post = requests.post

        def _selective_post(url: str, *args, **kwargs):
            if "/v1beta/voices" in str(url):
                return fake_403_resp
            return real_post(url, *args, **kwargs)

        with patch("windows_app.ai_studio_client.requests.post", side_effect=_selective_post):
            res, _ = self._post_action("design_gemini_cloud_voice", {
                "name": "A-Rocky-Puck",
                "base_voice": "Puck",
                "style_instruct": "Smart, sharp 30-year-old Silicon Valley tech YouTuber.",
                "model_id": "gemini-3.8-flash-tts",
            })

        self.assertFalse(res["ok"])
        self.assertIn("voice design requires allowlist access", res["message"])
        self.assertNotIn("API Key 无效", res["message"])
        joined_log = "\n".join(self.vm.live_console_lines)
        self.assertIn("[Gemini Voice Design]", joined_log)
        self.assertIn("voice design requires allowlist access", joined_log)

    def test_clone_voice_presets_crud_upload_persistence_and_auto_ref(self) -> None:
        wav_bytes = _make_wav_bytes(num_frames=600, sample_rate=24000)

        # 1. Upload sample audio and serve via Range request
        up = requests.post(
            f"{self.base}/api/clone_voices/upload?filename=rocky_sample.wav",
            data=wav_bytes,
            headers={"Content-Type": "audio/wav"},
            timeout=5,
        )
        self.assertEqual(up.status_code, 200)
        up_data = up.json()
        self.assertTrue(up_data["ok"])
        self.assertTrue(up_data["audio_url"].startswith("/api/clone_voices/audio?staging="))

        range_resp = requests.get(
            f"{self.base}{up_data['audio_url']}",
            headers={"Range": "bytes=0-15"},
            timeout=5,
        )
        self.assertEqual(range_resp.status_code, 206)
        self.assertEqual(range_resp.content[:4], b"RIFF")

        # 2. Save clone voice preset (copies into clone_voices store)
        saved, st = self._post_action("save_clone_voice_preset", {
            "name": "A-Rocky-Puck",
            "source_audio_path": up_data["path"],
            "source_filename": up_data["filename"],
            "ref_text": "Hey I am Rocky.",
            "exaggeration": 0.6,
            "pace_cfg": 0.35,
            "notes": "Tech podcast",
        })
        self.assertTrue(saved["ok"])
        preset = saved["preset"]
        pid = preset["id"]
        self.assertEqual(len(st["clone_voice_presets"]), 1)
        stored_path = Path(preset["ref_audio_path"])
        self.assertTrue(stored_path.is_file())
        self.assertEqual(stored_path.parent.resolve(), (self.cfg_dir / "clone_voices").resolve())

        # 3. Select preset and verify slider sync + persistence across reload
        sel, st = self._post_action("select_clone_voice_preset", {"preset_id": pid})
        self.assertTrue(sel["ok"])
        self.assertEqual(st["active_clone_voice_id"], pid)
        self.assertEqual(st["audio_exaggeration"], 0.6)
        self.assertEqual(st["audio_pace_cfg"], 0.35)

        vm_reloaded = OmniHubViewModel()
        try:
            self.assertEqual(vm_reloaded.active_clone_voice_id, pid)
            self.assertEqual(vm_reloaded.audio_exaggeration, 0.6)
            self.assertEqual(vm_reloaded.audio_pace_cfg, 0.35)
            self.assertEqual(len(vm_reloaded.clone_voice_presets), 1)
        finally:
            vm_reloaded.shutdown()

        # 4. Auto-use active clone voice ref audio when generating with empty reference_media_paths
        self.vm.is_connected = True
        self.vm.colab_server_url = "https://example.gradio.live"
        self.vm.select_model("chatterbox_tts")
        self.vm.loaded_model_ids = ["chatterbox_tts"]
        self.vm.visual_prompt = "Testing saved clone voice auto reference."

        captured_payloads: list = []

        def fake_admin_req(method: str, url: str, **kwargs):
            resp = MagicMock()
            resp.status_code = 200
            if url.endswith("/minimax_api/upload_ref"):
                resp.json.return_value = {"ref_id": "savedcv123456789"}
            elif url.endswith("/minimax_api/generate"):
                captured_payloads.append(kwargs.get("json"))
                resp.json.return_value = {"status": "failed", "message": "stop_after_submit"}
            else:
                resp.json.return_value = {}
            return resp

        with patch.object(self.vm, "_admin_request", side_effect=fake_admin_req):
            started = self.vm.start_generation(reference_media_paths=[])
            self.assertTrue(started)
            deadline = time.time() + 3.0
            while self.vm.is_generating and time.time() < deadline:
                time.sleep(0.05)

        self.assertEqual(len(captured_payloads), 1)
        self.assertEqual(captured_payloads[0]["model_id"], "chatterbox_tts")
        self.assertEqual(captured_payloads[0]["audio_exaggeration"], 0.6)
        self.assertEqual(captured_payloads[0]["audio_pace_cfg"], 0.35)
        self.assertEqual(captured_payloads[0]["reference_items"][0]["ref_id"], "savedcv123456789")

        # 5. Delete preset cleans up config & disk file
        deleted, st = self._post_action("delete_clone_voice_preset", {"preset_id": pid})
        self.assertTrue(deleted["ok"])
        self.assertEqual(len(st["clone_voice_presets"]), 0)
        self.assertEqual(st["active_clone_voice_id"], "")
        self.assertFalse(stored_path.exists())


if __name__ == "__main__":
    unittest.main()
