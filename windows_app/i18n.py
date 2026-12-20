"""Shared 7-language i18n engine for OmniHub (Python backend, CLI & cloud runtime).

Supported languages (strict display order):
  en (English), de (Deutsch), fr (Français), es (Español),
  ja (日本語), ko (한국어), zh (中文, default)
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Pattern, Tuple

SUPPORTED_LANGUAGES: List[Dict[str, str]] = [
    {"code": "en", "label": "English"},
    {"code": "de", "label": "Deutsch"},
    {"code": "fr", "label": "Français"},
    {"code": "es", "label": "Español"},
    {"code": "ja", "label": "日本語"},
    {"code": "ko", "label": "한국어"},
    {"code": "zh", "label": "中文"},
]

VALID_LANG_CODES = tuple(item["code"] for item in SUPPORTED_LANGUAGES)
_VALID_SET = frozenset(VALID_LANG_CODES)
_ZH_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")

_LOCK = threading.RLock()
_CURRENT_LANG: str = "zh"
_DICT_CACHE: Dict[str, Dict[str, str]] = {}
_PATTERNS_CACHE: Optional[List[Tuple[Pattern[str], Dict[str, str]]]] = None
_SNIPPETS_CACHE: Optional[List[Tuple[str, Dict[str, str]]]] = None
_LOADED_ROOT: Optional[Path] = None


def normalize_lang(lang: Any) -> str:
    raw = str(lang or "").strip().lower().replace("_", "-")
    if not raw:
        return "zh"
    if raw in _VALID_SET:
        return raw
    prefix = raw.split("-", 1)[0]
    if prefix in _VALID_SET:
        return prefix
    return "zh"


def get_lang() -> str:
    return _CURRENT_LANG


def is_en() -> bool:
    return _CURRENT_LANG == "en"


def set_lang(lang: str) -> str:
    global _CURRENT_LANG
    normalized = normalize_lang(lang)
    _CURRENT_LANG = normalized
    return normalized


def _resolve_locales_dir() -> Path:
    candidates: List[Path] = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "locales")
        candidates.append(Path(sys.executable).resolve().parent / "locales")
    env_dir = os.environ.get("OMNIHUB_LOCALES_DIR", "").strip()
    if env_dir:
        candidates.append(Path(env_dir))
    here = Path(__file__).resolve().parent
    candidates.append(here.parent / "locales")
    candidates.append(here / "locales")
    candidates.append(Path.cwd() / "locales")
    for p in candidates:
        if p.exists() and p.is_dir():
            return p
    return here.parent / "locales"


def reload_locales() -> None:
    global _PATTERNS_CACHE, _SNIPPETS_CACHE, _LOADED_ROOT
    with _LOCK:
        _DICT_CACHE.clear()
        _PATTERNS_CACHE = None
        _SNIPPETS_CACHE = None
        _LOADED_ROOT = None


def _ensure_loaded_dict(lang: str) -> Dict[str, str]:
    global _PATTERNS_CACHE, _SNIPPETS_CACHE, _LOADED_ROOT
    code = normalize_lang(lang)
    root = _resolve_locales_dir()
    with _LOCK:
        if _LOADED_ROOT != root:
            _DICT_CACHE.clear()
            _PATTERNS_CACHE = None
            _SNIPPETS_CACHE = None
            _LOADED_ROOT = root
        cached = _DICT_CACHE.get(code)
        if cached is not None:
            return cached
        fp = root / f"{code}.json"
        data: Dict[str, str] = {}
        if fp.exists():
            try:
                raw = json.loads(fp.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    data = {str(k): str(v) for k, v in raw.items() if isinstance(k, str) and isinstance(v, str)}
            except Exception:
                data = {}
        _DICT_CACHE[code] = data
        return data


def _ensure_loaded_patterns() -> Tuple[List[Tuple[Pattern[str], Dict[str, str]]], List[Tuple[str, Dict[str, str]]]]:
    global _PATTERNS_CACHE, _SNIPPETS_CACHE, _LOADED_ROOT
    root = _resolve_locales_dir()
    with _LOCK:
        if _LOADED_ROOT != root:
            _DICT_CACHE.clear()
            _PATTERNS_CACHE = None
            _SNIPPETS_CACHE = None
            _LOADED_ROOT = root
        if _PATTERNS_CACHE is not None and _SNIPPETS_CACHE is not None:
            return _PATTERNS_CACHE, _SNIPPETS_CACHE
        compiled: List[Tuple[Pattern[str], Dict[str, str]]] = []
        snippets: List[Tuple[str, Dict[str, str]]] = []
        fp = root / "patterns.json"
        if fp.exists():
            try:
                raw = json.loads(fp.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for item in raw.get("patterns") or []:
                        if not isinstance(item, dict):
                            continue
                        pat_str = item.get("regex")
                        repls = item.get("repl")
                        if isinstance(pat_str, str) and isinstance(repls, dict):
                            try:
                                compiled.append((re.compile(pat_str), {str(k): str(v) for k, v in repls.items()}))
                            except re.error:
                                continue
                    raw_snips = raw.get("snippets") or {}
                    if isinstance(raw_snips, dict):
                        for zh_k, trans_map in raw_snips.items():
                            if isinstance(zh_k, str) and isinstance(trans_map, dict):
                                snippets.append((zh_k, {str(k): str(v) for k, v in trans_map.items()}))
                        snippets.sort(key=lambda pair: len(pair[0]), reverse=True)
            except Exception:
                pass
        _PATTERNS_CACHE = compiled
        _SNIPPETS_CACHE = snippets
        return compiled, snippets


def _apply_params(template: str, params: Dict[str, Any]) -> str:
    if not params or "{" not in template:
        return template
    try:
        out = template
        for k, v in params.items():
            out = out.replace("{" + k + "}", str(v))
        return out
    except Exception:
        return template


def _lookup_exact(lang: str, zh: str, en: str = "") -> Optional[str]:
    table = _ensure_loaded_dict(lang)
    if zh and zh in table and table[zh]:
        return table[zh]
    if en and en in table and table[en]:
        return table[en]
    return None


def tr(zh: str, en: str = "", **params: Any) -> str:
    """Translate a message into the active language (7 languages supported)."""
    code = _CURRENT_LANG
    if code == "zh":
        base = zh or en
        return _apply_params(base, params)
    if code == "en":
        if en:
            return _apply_params(en, params)
        hit = _lookup_exact("en", zh)
        return _apply_params(hit or zh, params)
    hit = _lookup_exact(code, zh, en)
    if hit:
        return _apply_params(hit, params)
    fallback = en or _lookup_exact("en", zh) or zh
    return _apply_params(fallback, params)


def _replace_match_groups(template: str, match: re.Match[str], target_lang: str) -> str:
    def _sub(m: re.Match[str]) -> str:
        idx = int(m.group(1))
        try:
            val = match.group(idx)
        except IndexError:
            return ""
        if val is None:
            return ""
        if _ZH_CHAR_RE.search(val):
            return localize_text(val, lang=target_lang, _depth=1)
        return val

    return re.sub(r"\\(\d+)", _sub, template)


def localize_text(text: str, lang: Optional[str] = None, _depth: int = 0) -> str:
    """Localize runtime status/log/error text into target language without touching tracebacks/code."""
    if not text:
        return text
    code = normalize_lang(lang if lang is not None else _CURRENT_LANG)
    if code == "zh" or _depth > 2:
        return text
    if not _ZH_CHAR_RE.search(text):
        return text

    leading = text[: len(text) - len(text.lstrip())]
    trailing = text[len(text.rstrip()) :]
    stripped = text.strip()

    # Preserve leading timestamp / module prefix like "[2026-12-19 20:07:18] [Google Flow] "
    prefix_parts: List[str] = []
    body = stripped
    while body.startswith("["):
        end_idx = body.find("]")
        if end_idx <= 0 or end_idx > 48:
            break
        tag = body[: end_idx + 1]
        inner = tag[1:-1]
        if _ZH_CHAR_RE.search(inner):
            tr_inner = _lookup_exact(code, inner) or (_lookup_exact("en", inner) if code != "en" else None) or inner
            tag = f"[{tr_inner}]"
        prefix_parts.append(tag)
        body = body[end_idx + 1 :].lstrip()

    prefix = (" ".join(prefix_parts) + " ") if prefix_parts else ""

    # 1. Exact dictionary lookup on full stripped string or body
    hit = _lookup_exact(code, stripped) or (_lookup_exact(code, body) if body != stripped else None)
    if hit:
        if body != stripped and hit != _lookup_exact(code, stripped):
            return leading + prefix + hit + trailing
        return leading + hit + trailing

    # 2. Regex pattern lookup
    patterns, snippets = _ensure_loaded_patterns()
    for pat, repls in patterns:
        m = pat.match(body)
        if m:
            tpl = repls.get(code) or repls.get("en")
            if tpl:
                return leading + prefix + _replace_match_groups(tpl, m, code) + trailing

    # 3. Fallback to English dictionary if target lang missing
    if code != "en":
        en_hit = _lookup_exact("en", body)
        if en_hit:
            return leading + prefix + en_hit + trailing

    # 4. Known prefix/suffix snippet substitution (keeps dynamic paths/URLs/IDs/stack traces intact)
    out = body
    changed = False
    for zh_snip, trans_map in snippets:
        if zh_snip in out:
            repl = trans_map.get(code) or trans_map.get("en")
            if repl:
                out = out.replace(zh_snip, repl)
                changed = True
    if changed:
        return leading + prefix + out + trailing

    # 5. Colon-split fallback (e.g. "保存失败: <error details>")
    for sep in ("：", ": "):
        if sep in body:
            head, tail = body.split(sep, 1)
            head_tr = _lookup_exact(code, head.strip())
            if not head_tr and code != "en":
                head_tr = _lookup_exact("en", head.strip())
            if head_tr:
                tail_tr = localize_text(tail, lang=code, _depth=_depth + 1) if _ZH_CHAR_RE.search(tail) else tail
                return f"{leading}{prefix}{head_tr}: {tail_tr}{trailing}"

    return text
