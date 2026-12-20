# Contributing to OmniHub

Thank you for your interest in contributing to OmniHub! All contributions are submitted under the terms of the [Apache License 2.0](./LICENSE).

## Local Development Setup

### 1. Python Backend & Desktop Shell (Windows / Linux)

```bash
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
python -m venv .venv

# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate

pip install -r windows_app/requirements-windows.txt
python windows_app/omnihub_win.py
```

### 2. React Web UI (`windows_app/web_ui`)

```bash
cd windows_app/web_ui
npm install
npm run dev       # local Vite dev server
npm run build     # production build to windows_app/web_dist/
```

### 3. Native Clients

- **macOS (`macos_app/`)**: `bash macos_app/build_macos_app.sh` (requires Xcode Command Line Tools)
- **iOS / iPadOS (`ios_app/`)**: `bash ios_app/run_ios_simulator.sh` or `bash ios_app/install_release_iphone.sh` (requires macOS + Xcode)
- **Android (`android_app/`)**: `bash android_app/build_android_apk.sh` (requires JDK 17+ and Android SDK)

## Testing & Verification

Run the Python test suite from the repository root:

```bash
python -m pytest tests/test_i18n.py tests/test_flow_archive.py tests/test_security_lock.py tests/test_web_studio_server.py -q
```

If you changed backend Python files, verify compilation:

```bash
python -m py_compile windows_app/i18n.py windows_app/models.py windows_app/viewmodel.py windows_app/web_server.py app.py
```

## Internationalization (7 Languages)

OmniHub supports **7 languages** with `locales/` at the repository root as the **single source of truth**:

`en` (English), `de` (Deutsch), `fr` (Français), `es` (Español), `ja` (日本語), `ko` (한국어), `zh` (中文).

Whenever you add, edit, or remove UI copy, runtime messages, or logs:

1. Use `tr(zh, en)` in Python/TypeScript/Kotlin or `L(zh, en)` in Swift rather than hardcoding a single language.
2. Preserve all placeholders (`{var}`, `%s`, `%d`, `%.1f`, `%1$s`), URLs, file paths, and product/model names verbatim.
3. Update the translation dictionaries in `locales/{en,de,fr,es,ja,ko,zh}.json`.
4. Sync and run the strict audit script before opening a PR:

```bash
python scripts/i18n_audit.py --sync --check --strict
```

CI and reviewers expect `missing=0`, `empty=0`, and `placeholder_mismatch=0`.

## Pull Request Checklist

- Keep changes focused and minimal; avoid unrelated refactoring.
- Ensure WebUI builds cleanly (`npm run build`) and relevant `pytest` tests pass.
- Do **not** commit personal emails, API keys, OAuth credentials, signing keystores, local absolute paths, or large binary/video files.
- Report unverified platforms honestly (e.g., if you could not run Xcode or Gradle locally).
- Follow the [Code of Conduct](./CODE_OF_CONDUCT.md).
