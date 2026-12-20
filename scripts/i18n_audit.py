#!/usr/bin/env python3
"""OmniHub 7-language i18n extraction, sync, and coverage audit tool.

Usage:
  python scripts/i18n_audit.py --extract   # Extract all unique translatable pairs across all 5 platforms
  python scripts/i18n_audit.py --sync      # Sync root locales/*.json into windows_app/web_ui/src/locales/
  python scripts/i18n_audit.py --check     # Validate JSON, coverage, placeholder parity & exit non-zero on error
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
LOCALES_DIR = ROOT / "locales"
WEB_LOCALES_DIR = ROOT / "windows_app" / "web_ui" / "src" / "locales"
LANGS = ("en", "de", "fr", "es", "ja", "ko", "zh")
TARGET_LANGS = ("en", "de", "fr", "es", "ja", "ko")

ZH_RE = re.compile(r"[\u4e00-\u9fff]")
PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")

# Matches tr('zh', 'en') / L("zh", "en") with single or double quotes (handling escaped quotes)
STATIC_TR_RE = re.compile(
    r"""\b(?:tr|L|_t)\(\s*(['"])((?:\\.|(?!\1)[^\\\n]){1,400})\1\s*,\s*(['"])((?:\\.|(?!\3)[^\\\n]){0,400})\3(?:\s*[,)])"""
)
# Matches multi-line tr(\n 'zh',\n 'en'\n)
MULTILINE_TR_RE = re.compile(
    r"""\b(?:tr|L|_t)\(\s*\n\s*(['"])((?:\\.|(?!\1)[^\\\n]){1,400})\1\s*,\s*\n\s*(['"])((?:\\.|(?!\3)[^\\\n]){0,400})\3"""
)
# Matches single-arg tr('zh')
SINGLE_TR_RE = re.compile(
    r"""\btr\(\s*(['"])((?:\\.|(?!\1)[^\\\n]){1,300})\1\s*\)"""
)
# Matches zh_key = "..." / _zh="..." catalog entries
CATALOG_ZH_RE = re.compile(
    r"""(?:name_zh|badge_zh|summary_zh|title_zh|subtitle_zh|scenario_zh|visual_zh|label_zh|desc_zh|zh)\s*[:=]\s*(['"])((?:\\.|(?!\1)[^\\\n]){1,300})\1"""
)
CATALOG_EN_RE = re.compile(
    r"""(?:name_en|badge_en|summary_en|title_en|subtitle_en|scenario_en|visual_en|label_en|desc_en|en)\s*[:=]\s*(['"])((?:\\.|(?!\1)[^\\\n]){1,300})\1"""
)


def _unescape(s: str) -> str:
    return (
        s.replace(r"\'", "'")
        .replace(r'\"', '"')
        .replace(r"\n", "\n")
        .replace(r"\t", "\t")
        .replace(r"\\", "\\")
    )


def _collect_source_files() -> List[Path]:
    files: List[Path] = []
    web_src = ROOT / "windows_app" / "web_ui" / "src"
    if web_src.exists():
        files.extend(sorted(p for p in web_src.rglob("*.ts*") if "locales" not in p.parts))
    win_dir = ROOT / "windows_app"
    if win_dir.exists():
        files.extend(sorted(win_dir.glob("*.py")))
    for name in ("app.py", "colab_bridge.py", "runtime_auth.py"):
        p = ROOT / name
        if p.exists():
            files.append(p)
    for folder, ext in (("macos_app", "*.swift"), ("ios_app", "*.swift"), ("android_app", "*.kt")):
        d = ROOT / folder
        if d.exists():
            files.extend(sorted(d.rglob(ext)))
    return files


def extract_pairs() -> Tuple[Dict[str, str], Set[str]]:
    """Return ({zh_key: en_hint}, {en_only_keys})."""
    pairs: Dict[str, str] = {}
    for fp in _collect_source_files():
        text = fp.read_text(encoding="utf-8", errors="ignore")
        for pat in (STATIC_TR_RE, MULTILINE_TR_RE):
            for m in pat.finditer(text):
                zh = _unescape(m.group(2))
                en = _unescape(m.group(4))
                if not ZH_RE.search(zh):
                    continue
                if zh not in pairs or (not pairs[zh] and en):
                    pairs[zh] = en
        for m in SINGLE_TR_RE.finditer(text):
            zh = _unescape(m.group(2))
            if ZH_RE.search(zh) and zh not in pairs:
                pairs[zh] = ""
        # Also pull paired *_zh / *_en lines in Python/TS/Swift/KT catalogs
        lines = text.splitlines()
        pending_zh = ""
        for line in lines:
            mz = CATALOG_ZH_RE.search(line)
            if mz:
                cand = _unescape(mz.group(2))
                if ZH_RE.search(cand):
                    pending_zh = cand
                    pairs.setdefault(cand, "")
            me = CATALOG_EN_RE.search(line)
            if me and pending_zh:
                en_val = _unescape(me.group(2))
                if not pairs.get(pending_zh):
                    pairs[pending_zh] = en_val
                pending_zh = ""
    # Also include existing _SERVER_EXACT_MAP / _SHARD_DESC_EXACT entries from locales/en.json if present
    en_path = LOCALES_DIR / "en.json"
    if en_path.exists():
        try:
            existing_en = json.loads(en_path.read_text(encoding="utf-8"))
            if isinstance(existing_en, dict):
                for k, v in existing_en.items():
                    if isinstance(k, str) and isinstance(v, str) and ZH_RE.search(k):
                        if k not in pairs or (not pairs[k] and v):
                            pairs[k] = v
        except Exception:
            pass
    return pairs, set()


def cmd_extract(out_path: Path) -> int:
    pairs, _ = extract_pairs()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(pairs, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    missing_en = sum(1 for v in pairs.values() if not v)
    print(f"Extracted {len(pairs)} unique zh keys ({missing_en} missing en) -> {out_path}")
    return 0


def cmd_sync() -> int:
    if not LOCALES_DIR.exists():
        print(f"ERROR: locales dir missing: {LOCALES_DIR}", file=sys.stderr)
        return 1
    WEB_LOCALES_DIR.mkdir(parents=True, exist_ok=True)
    synced = 0
    for code in LANGS:
        src = LOCALES_DIR / f"{code}.json"
        if src.exists():
            shutil.copy2(src, WEB_LOCALES_DIR / f"{code}.json")
            synced += 1
    pat_src = LOCALES_DIR / "patterns.json"
    if pat_src.exists():
        shutil.copy2(pat_src, WEB_LOCALES_DIR / "patterns.json")
        synced += 1
    print(f"Synced {synced} locale files -> {WEB_LOCALES_DIR}")
    return 0


def _placeholders(s: str) -> Set[str]:
    return set(PLACEHOLDER_RE.findall(s))


def cmd_check(strict_coverage: bool = False) -> int:
    errors: List[str] = []
    dicts: Dict[str, Dict[str, str]] = {}

    for code in LANGS:
        fp = LOCALES_DIR / f"{code}.json"
        if not fp.exists():
            errors.append(f"Missing locale file: {fp}")
            continue
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"Invalid JSON in {fp}: {exc}")
            continue
        if not isinstance(data, dict):
            errors.append(f"Root must be object in {fp}")
            continue
        dicts[code] = {str(k): str(v) for k, v in data.items()}

    pat_fp = LOCALES_DIR / "patterns.json"
    if not pat_fp.exists():
        errors.append(f"Missing patterns file: {pat_fp}")
    else:
        try:
            pat_data = json.loads(pat_fp.read_text(encoding="utf-8"))
            for i, item in enumerate(pat_data.get("patterns") or []):
                re.compile(item["regex"])
        except Exception as exc:
            errors.append(f"Invalid patterns.json: {exc}")

    en_dict = dicts.get("en", {})
    base_keys = set(en_dict.keys())
    print(f"Base en.json keys: {len(base_keys)}")

    for code in ("de", "fr", "es", "ja", "ko"):
        d = dicts.get(code, {})
        missing = base_keys - set(d.keys())
        empty = [k for k, v in d.items() if not v.strip()]
        bad_ph = []
        for k in base_keys & set(d.keys()):
            expected = _placeholders(en_dict[k])
            if expected and _placeholders(d[k]) != expected:
                bad_ph.append((k, expected, _placeholders(d[k])))
        print(f"  {code}: keys={len(d)}, missing={len(missing)}, empty={len(empty)}, placeholder_mismatch={len(bad_ph)}")
        if strict_coverage and missing:
            errors.append(f"{code}.json missing {len(missing)} keys")
        if empty:
            errors.append(f"{code}.json has {len(empty)} empty values")
        if bad_ph:
            errors.append(f"{code}.json has {len(bad_ph)} placeholder mismatches (sample: {bad_ph[0][0][:40]})")

    if errors:
        print("ERRORS:")
        for e in errors:
            print(f"  - {e}")
        return 1
    print("i18n check PASSED")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--extract", nargs="?", const="locales/_extracted_pairs.json", help="Extract unique pairs")
    parser.add_argument("--sync", action="store_true", help="Sync locales/*.json into web_ui/src/locales/")
    parser.add_argument("--check", action="store_true", help="Validate locale JSONs and placeholders")
    parser.add_argument("--strict", action="store_true", help="Fail if any target language misses keys from en.json")
    args = parser.parse_args()

    rc = 0
    if args.extract:
        rc |= cmd_extract(ROOT / args.extract)
    if args.sync:
        rc |= cmd_sync()
    if args.check:
        rc |= cmd_check(strict_coverage=args.strict)
    if not (args.extract or args.sync or args.check):
        parser.print_help()
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
