"""Unit & integration tests for OmniHub 7-language internationalization."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from windows_app import i18n
from windows_app.i18n import (
    SUPPORTED_LANGUAGES,
    VALID_LANG_CODES,
    get_lang,
    localize_text,
    normalize_lang,
    reload_locales,
    set_lang,
    tr,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
LOCALES_DIR = REPO_ROOT / "locales"
EXPECTED_ORDER = ["en", "de", "fr", "es", "ja", "ko", "zh"]
PLACEHOLDER_RE = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}|%[sd]|%\.\d+[fg]")


@pytest.fixture(autouse=True)
def _restore_lang():
    prev = get_lang()
    reload_locales()
    yield
    set_lang(prev)


def test_supported_languages_order_and_labels():
    assert [item["code"] for item in SUPPORTED_LANGUAGES] == EXPECTED_ORDER
    assert list(VALID_LANG_CODES) == EXPECTED_ORDER
    assert [item["label"] for item in SUPPORTED_LANGUAGES] == [
        "English",
        "Deutsch",
        "Français",
        "Español",
        "日本語",
        "한국어",
        "中文",
    ]


def test_all_seven_locale_dicts_complete_and_valid():
    zh_path = LOCALES_DIR / "zh.json"
    en_path = LOCALES_DIR / "en.json"
    assert zh_path.exists() and en_path.exists()
    zh_data = json.loads(zh_path.read_text(encoding="utf-8"))
    en_data = json.loads(en_path.read_text(encoding="utf-8"))
    assert len(zh_data) > 2000
    assert set(zh_data.keys()) == set(en_data.keys())

    base_keys = set(zh_data.keys())
    for code in EXPECTED_ORDER:
        fp = LOCALES_DIR / f"{code}.json"
        assert fp.exists(), f"missing locale file: {fp}"
        data = json.loads(fp.read_text(encoding="utf-8"))
        assert isinstance(data, dict)
        assert set(data.keys()) == base_keys, f"key mismatch in {code}.json"
        empties = [k for k, v in data.items() if not isinstance(v, str) or not v.strip()]
        assert not empties, f"empty translations in {code}.json: {empties[:5]}"

        mismatches = []
        for k, v in data.items():
            src_ph = sorted(PLACEHOLDER_RE.findall(k))
            dst_ph = sorted(PLACEHOLDER_RE.findall(v))
            if src_ph and src_ph != dst_ph:
                mismatches.append((k, src_ph, dst_ph))
        assert not mismatches, f"placeholder mismatch in {code}.json: {mismatches[:5]}"


def test_normalize_lang_variants_and_fallback():
    assert normalize_lang("zh") == "zh"
    assert normalize_lang("zh-CN") == "zh"
    assert normalize_lang("en_US") == "en"
    assert normalize_lang("DE-at") == "de"
    assert normalize_lang("fr-CA") == "fr"
    assert normalize_lang("es-MX") == "es"
    assert normalize_lang("ja-JP") == "ja"
    assert normalize_lang("ko_KR") == "ko"
    assert normalize_lang("pt-BR") == "zh"
    assert normalize_lang("") == "zh"
    assert normalize_lang(None) == "zh"


def test_tr_across_seven_languages_and_params():
    set_lang("zh")
    assert tr("取消", "Cancel") == "取消"
    assert tr("已选 {n} 项", "{n} selected", n=3) == "已选 3 项"

    set_lang("en")
    assert tr("取消", "Cancel") == "Cancel"
    assert tr("已选 {n} 项", "{n} selected", n=3) == "3 selected"

    for code in ("de", "fr", "es", "ja", "ko"):
        set_lang(code)
        val = tr("取消", "Cancel")
        assert isinstance(val, str) and val.strip()
        param_val = tr("不存在的键 {n}", "Missing key {n}", n=7)
        assert "7" in param_val


def test_localize_text_timestamps_errors_and_tracebacks():
    set_lang("en")
    ts_line = "[2026-12-19 20:07:18] [Google Flow] 已清空历史输出，正在监听云端实时日志..."
    out = localize_text(ts_line, "en")
    assert out.startswith("[2026-12-19 20:07:18] [Google Flow] ")
    assert "已清空" not in out

    # Preserve raw Python traceback verbatim
    tb = (
        "Traceback (most recent call last):\n"
        '  File "app.py", line 12, in <module>\n'
        "    raise RuntimeError('CUDA out of memory')\n"
        "RuntimeError: CUDA out of memory"
    )
    assert localize_text(tb, "ja") == tb
    assert localize_text(tb, "de") == tb

    # Colon-split error preserves dynamic detail
    err_de = localize_text("保存失败: E:\\bad\\path\\clip.mp4", "de")
    assert "E:\\bad\\path\\clip.mp4" in err_de

    # zh mode returns original string untouched
    assert localize_text("应用已锁定，请先解锁", "zh") == "应用已锁定，请先解锁"


def test_viewmodel_language_switching_and_default_runtime_strings(tmp_path, monkeypatch):
    from unittest.mock import patch
    from windows_app.viewmodel import OmniHubViewModel

    with patch("windows_app.viewmodel.get_app_config_dir", return_value=tmp_path):
        vm = OmniHubViewModel()
        vm.gpu_name = "尚未连接云端 GPU"
        vm.status_message = "已生成新的随机 API Key。"

        seen_values = []
        for code in ("de", "fr", "es", "ja", "ko", "en", "zh"):
            vm.set_language(code)
            assert vm.language == code
            assert get_lang() == code
            seen_values.append(vm.gpu_name)

        # Returning to zh restores exact original default strings
        assert vm.gpu_name == "尚未连接云端 GPU"
        assert vm.status_message == "已生成新的随机 API Key。"
        # Multiple distinct translations produced across languages
        assert len(set(seen_values)) >= 4


def test_web_server_allows_set_language_while_locked_and_exposes_supported_languages(
    tmp_path,
):
    from unittest.mock import patch
    from windows_app.web_server import _UNLOCK_ALLOWED_ACTIONS, serialize_vm_state
    from windows_app.viewmodel import OmniHubViewModel

    assert "set_language" in _UNLOCK_ALLOWED_ACTIONS

    with patch("windows_app.viewmodel.get_app_config_dir", return_value=tmp_path):
        vm = OmniHubViewModel()
        vm.set_language("ja")
        state = serialize_vm_state(vm)
        assert state["language"] == "ja"
        assert [item["code"] for item in state["supported_languages"]] == EXPECTED_ORDER


def test_web_server_persists_language_via_action_handler(tmp_path):
    import urllib.error
    import urllib.request
    from unittest.mock import patch

    from windows_app.web_server import WebStudioServer
    from windows_app.viewmodel import OmniHubViewModel

    with patch("windows_app.viewmodel.get_app_config_dir", return_value=tmp_path):
        vm = OmniHubViewModel()
        srv = WebStudioServer(vm, port=0)
        base_url = srv.start()
        try:
            req = urllib.request.Request(
                f"{base_url}/api/action",
                data=json.dumps({"action": "set_language", "payload": {"language": "fr"}}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                assert body["ok"] is True
            assert vm.language == "fr"

            # Lock error message should be localized when language is non-zh
            vm.app_locked = True
            locked_req = urllib.request.Request(
                f"{base_url}/api/action",
                data=json.dumps({"action": "release_all_runtimes", "payload": {}}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                urllib.request.urlopen(locked_req, timeout=5)
                pytest.fail("Expected HTTP 403 when locked")
            except urllib.error.HTTPError as exc:
                assert exc.code == 403
                err_body = json.loads(exc.read().decode("utf-8"))
                assert err_body["locked"] is True
                assert err_body["error"] != "应用已锁定，请先解锁"
        finally:
            srv.stop()
