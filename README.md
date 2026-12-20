# OmniHub

**English** | [Deutsch](./docs/i18n/README.de.md) | [Français](./docs/i18n/README.fr.md) | [Español](./docs/i18n/README.es.md) | [日本語](./docs/i18n/README.ja.md) | [한국어](./docs/i18n/README.ko.md) | [中文](./docs/i18n/README.zh-CN.md)

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](./LICENSE)
[![Platforms](https://img.shields.io/badge/Platforms-Windows%20%7C%20Linux%20%7C%20macOS%20%7C%20iOS%20%7C%20Android-informational)](#quick-start)
[![Languages](https://img.shields.io/badge/i18n-7%20Languages-success)](#7-language-interface)
[![Website](https://img.shields.io/badge/Website-rockyloom.com-0ea5e9)](https://www.rockyloom.com)
[![X](https://img.shields.io/badge/X-@SuperWaLLEAI-000000?logo=x&logoColor=white)](https://x.com/SuperWaLLEAI)

**OmniHub** is an open-source, cross-platform Multimodal AI Studio built for **Windows, Linux, macOS, iOS / iPadOS, and Android**, powered by Google Colab high-VRAM cloud GPUs and local productivity workflows.

Optimized out of the box for **Google Colab G4 (`NVIDIA RTX PRO 6000 Blackwell` · `96 GB` VRAM + `176 GB` System RAM)** as well as `H100 / A100 / L4` runtimes, OmniHub unifies headless cloud GPU orchestration, multimodal image/video/audio creation, **Google Flow** auto-archiving, **ComfyUI** workflows, research notebooks, an AI coding workbench, and a dual-protocol OpenAI/Anthropic API gateway inside a single workspace.

---

## Core Capabilities

### 1. Cross-Platform Native Clients + Parallel Multi-Window Workspace
- **Desktop (Windows / Linux / macOS)**: Windows & Linux run on WebView2 + React 19 SPA with PySide6 (Qt6) fallback and FFmpeg multimedia pipeline; macOS is crafted natively with SwiftUI + AppKit.
- **Mobile (iOS / iPadOS / Android)**: Pure SwiftUI (iOS) and Kotlin Jetpack Compose Material 3 (Android) clients with zero-Python native Google OAuth wake bridges, background sync, and automatic album saving (`Movies/OmniHub` & `Pictures/OmniHub`).
- **Dual-Layer Persistent Tabs & Pop-Out Windows**: Keep multiple modules (Compute & Models, Research & Notes, Media Studio, AI Coding, Scheduled Tasks) and multiple media projects open simultaneously without reloads. Detach any workspace or project into its own window for multi-monitor workflows, with strict `project_id` isolation for concurrent jobs and downloads.
- **Real-Time Telemetry & Auto-Sleep**: Smooth live charts for cloud VRAM / RAM / disk, official Compute Unit (CU) balance & burn-rate tracking, plus an idle auto-sleep watchdog and one-click instance release.

### 2. 7-Language Interface
OmniHub ships with full-stack internationalization across all 5 clients, backend messages, errors, and runtime logs, backed by a single unified dictionary source in [`locales/`](./locales) (`2,895` keys):

- `en` (**English**) · `de` (**Deutsch**) · `fr` (**Français**) · `es` (**Español**) · `ja` (**日本語**) · `ko` (**한국어**) · `zh` (**中文**, default)
- Instant language switching from **3 persistent entries**: **Settings → General → Language**, the **bottom status bar**, and the **lock screen** (accessible even when locked).
- Developer audit & sync tooling via [`scripts/i18n_audit.py`](./scripts/i18n_audit.py) (`--sync --check --strict`) ensures zero missing keys or placeholder mismatches.

### 3. All-in-One Media & Audio Studio
- **Video Generation (`MiniMax-H3`, Native BF16)**: Text-to-Video+Audio, First-Frame I2V, First/Last-Frame transitions, and Ref2VA (`24 FPS` + `32 kHz` stereo audio), with G4 176 GB DDR5 dual-backbone hot-standby acceleration.
- **Image Generation & Editing (`Qwen-Image-2.1` & `Z-Image-Turbo`)**: High-fidelity typography rendering, multi-image natural-language editing, and 8-step fast generation.
- **Audio Studio**:
  - **Speech Synthesis**: **Gemini Speech** (no GPU required, natural tone & pacing control) and **Qwen3-TTS 1.7B** (open-weight multi-language speech).
  - **Zero-Shot Voice Cloning**: **Qwen3-TTS 1.7B** cloning from a 3–15s reference audio clip.
  - **Music & BGM**: **ACE-Step 1.5 XL Turbo** generating 48 kHz stereo instrumentals or songs in 8 steps.
  - **Sound Effects & Video-to-Audio**: **MMAudio (44.1 kHz)** for text-to-SFX and frame-synced Foley for silent videos.
- **Curated Model Hub & GPU Fit Matrix**: Browse/import Hugging Face models with automatic modality detection and per-GPU VRAM compatibility indicators.

### 4. Google Flow Seamless Integration
- Embedded **Google Flow** workspace directly inside Media Studio with persistent native WebView2 hosting and pop-out standalone window support.
- **Focus Mode**: One-click collapse of the 3-tier top bar into a compact `28 px` strip to maximize the Flow canvas.
- **Checkbox Auto-Download & Multi-Threaded Archiving**: Toggle **Auto-Download** (`[✓]`) to automatically detect newly generated videos, probe with magic-bytes & `SHA-256` deduplication, download via 4-thread HTTP `Range` requests (with single-stream fallback and cancel control), and register directly into your library.
- **Project-Scoped Archive Directories**: Configure a custom save folder per media project (e.g., matching your local video editor's `clip/` directory) so files land directly where you need them without manual copying.

### 5. ComfyUI Node Studio & Open-Source Tools Proxy
- Unified authenticated reverse proxy (`/comfyui/`) and Cloudflare HTTPS tunnel support with Google Drive symlink persistence for `custom_nodes`, `models`, and `workflows`.
- Four curated ready-to-run workflow packs: **Wan2.2 14B**, **MiniMax-H3 Turbo**, **LTX-2.3 (22B)**, and **HunyuanVideo 1.5 (1080P)**.
- Local NVMe fast staging with asynchronous Drive backup, plus support for adding custom open-source web tools (e.g., Forge, GPT-SoVITS) in the workspace.

### 6. Research & Notes
- Dual notebook modes: embedded **Google NotebookLM** alongside a built-in **OmniHub local multi-source research notebook** with source management, structured Studio outputs (mind maps, flashcards, quizzes, slides), and local persistence.

### 7. AI Coding Workbench & Dual-Protocol API Gateway
- **Qwen3.8-27B** (`UD-Q4_K_M` + MTP speculative decoding / `BF16`) with up to `256K` context and multimodal vision analysis.
- Built-in **OpenAI (`/v1/chat/completions`)** and **Anthropic (`/v1/messages`)** compatible gateway plus a fixed local gateway (`127.0.0.1:18090`) for direct integration with **Claude Code**, **Cursor**, and agent workflows.
- Integrated AI coding workbench supporting **Claude Code** streaming sessions and embedded **Google AI Studio** web mode with concurrent approval queues.

### 8. Scheduled Tasks & Polling Center
- Automated GPU availability polling waves, scheduled task triggers, Gmail notification alerts, and desktop notifications.

---

## Quick Start

### System Requirements
- **Windows**: Windows 10 (1903+) or Windows 11 (x64)
- **Linux**: Modern 64-bit desktop distro (Ubuntu 22.04+, Debian 12+, Fedora, Arch) with Python 3.10+ and FFmpeg
- **macOS**: macOS 13.0 (Ventura) or later (Apple Silicon recommended)
- **iOS / iPadOS**: iOS 16.0 or later (build with Xcode or sideload `.ipa`)
- **Android**: Android 8.0 (API 26) or later (`.apk` or build from source with JDK 17+ & Android SDK)
- **Cloud Account**: A Google account with **Google Colab Pro / Pro+ / Google AI Ultra** compute units (free-tier users should run [`OmniHub_Server.ipynb`](./OmniHub_Server.ipynb) directly in the browser).

### Windows Client

**Option 1: Prebuilt Portable ZIP (Recommended)**
1. Download `OmniHub-Windows-x64.zip` from [GitHub Releases](https://github.com/superwallex/OmniHub/releases) (or GitHub Actions artifacts).
2. Extract and run `OmniHub\OmniHub.exe` (includes Python runtime, Qt6, FFmpeg, and bridge components).
3. Verify the ZIP against the published checksum before running it. If Windows warns about the file and you are unsure, stop and use the source build option. See our [Code signing policy](./CODE_SIGNING_POLICY.md).
   > *Note*: Prebuilt Windows binaries are built transparently via GitHub Actions without a commercial code-signing certificate. Some antivirus engines may trigger heuristic false positives on unsigned PyInstaller bundles (e.g., `Python.NetLoader`). You can verify integrity against `SHA256SUMS.txt` on the Releases page or run from source.

**Option 2: Build Locally from Source**
```bat
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
windows_app\build_windows_app.bat
```
Or with PowerShell:
```powershell
powershell -ExecutionPolicy Bypass -File .\windows_app\build_windows_app.ps1
```

**Option 3: Cross-Pack Windows EXE from macOS** (requires `brew install mingw-w64`):
```bash
python3 windows_app/build_windows_from_mac.py
```

**Option 4: Run in Source / Dev Mode**
```bash
python -m venv .venv
# Windows:       .venv\Scripts\activate
# Linux / macOS: source .venv/bin/activate
pip install -r windows_app/requirements-windows.txt
python windows_app/omnihub_win.py
```

### Linux Client
```bash
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
./run_linux.sh
```
Settings are saved to `~/.config/OmniHub/settings.json`; generated media defaults to `~/Videos/OmniHub`. Proxy environment variables (`HTTP_PROXY` / `HTTPS_PROXY`) and GNOME `gsettings` proxies are detected automatically.

### macOS Client
Requires Xcode Command Line Tools (`xcode-select --install`):
```bash
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
bash macos_app/build_macos_app.sh
open OmniHub.app
```
For unsigned prebuilt `.app` bundles blocked by Gatekeeper:
```bash
xattr -cr /Applications/OmniHub.app
```

### iOS / iPadOS Client
Source lives in [`ios_app/`](./ios_app). Builds use isolated ignored directories and never commit signing credentials:
```bash
# Build & install to a connected iPhone/iPad (free personal Apple ID or paid Developer account)
bash ios_app/install_release_iphone.sh

# Or open the generated Xcode project to select your signing team manually
bash ios_app/install_release_iphone.sh --open-xcode

# Build an unsigned .ipa for AltStore / SideStore / Sideloadly / TrollStore
bash ios_app/build_ios_ipa.sh

# Launch iOS Simulator preview
bash ios_app/run_ios_simulator.sh
```

### Android Client
Source lives in [`android_app/`](./android_app):
- Download **`OmniHub-Android.apk`** from [GitHub Releases](https://github.com/superwallex/OmniHub/releases), or build locally with JDK 17+ & Android SDK:
```bash
bash android_app/build_android_apk.sh
bash android_app/install_release_android.sh   # build & install via ADB
```

### Google Colab Official Web UI (Free Tier / Browser)
1. Open [Google Colab](https://colab.research.google.com/) and upload [`OmniHub_Server.ipynb`](./OmniHub_Server.ipynb).
2. Select a GPU runtime (`G4` / `A100` / `L4`) and run the cells in order.
3. Paste the resulting `https://xxxx.gradio.live` URL (and the management password you entered) into the OmniHub client to connect.

---

## Code signing policy

See the [Windows code signing policy](./CODE_SIGNING_POLICY.md),
[Windows privacy notice and portable removal instructions](./PRIVACY.md),
and [Windows build and verification guide](./docs/windows-build.md).

## Security & Authentication

See [`SECURITY.md`](./SECURITY.md) for the full security model and vulnerability reporting instructions. Key highlights:
- **Authenticated Public Endpoints**: *Wake & Deploy* generates a management password for Gradio and ComfyUI (username `omnihub`). OpenAI/Anthropic compatible clients use a separate inference key from the API Gateway panel.
- **Local Encryption & App Lock**: On Windows, sensitive API keys/tokens in `settings.json` are encrypted via **Windows DPAPI** (`dpapi:v1:`). Optional **progressive app lock** supports a custom password and/or **Windows Hello** with idle auto-lock and HTTP `403` backend protection.
- **Screen-Sharing Privacy Masking**: Enable the masking toggle before recording or taking screenshots to hide account emails, `*.gradio.live` / `*.trycloudflare.com` tunnel domains, runtime endpoints, and gateway keys.
- **Headless Drive Mount Caution**: Headless Google Drive mounting copies an OAuth refresh token into the remote VM's `rclone` config. Only install trusted custom nodes and consider isolating sensitive data in a separate Google account.
- **Self-Hosting `app.py`**: The runtime uses `nginx` and OpenSSL to secure both tunnels (including streaming and WebSockets). Install both in your Linux environment before launching `app.py` directly.

---

## Disclaimer & Compliance

- **Unofficial Independent Project**: OmniHub is an independent community open-source project and is **not affiliated with, endorsed by, or sponsored by Google LLC, Google Colab, MiniMax, Alibaba Group (Qwen), or any upstream provider**.
- **Terms of Service**: One-click headless runtime orchestration uses [`google-colab-cli`](https://pypi.org/project/google-colab-cli/) with paid Compute Units. Use only with your own Colab Pro / Pro+ / Google AI Ultra account and never abuse free tiers, mine cryptocurrency, or resell compute. If you prefer 100% browser-based interaction, use [`OmniHub_Server.ipynb`](./OmniHub_Server.ipynb).
- **Model Weights & Upstream Licenses**: This repository **does not distribute model weights or GPL source code**. Models are downloaded by users at runtime from Hugging Face and remain subject to their original licenses. ComfyUI runs as a separate process over HTTP/WebSocket inside your own VM and is licensed under **GPL-3.0**.

---

## Acknowledgements

- [DiffSynth-Studio](https://github.com/modelscope/DiffSynth-Studio)
- [ComfyUI](https://github.com/comfyanonymous/ComfyUI) & [ComfyUI-Manager](https://github.com/ltdrdata/ComfyUI-Manager)
- [MiniMax-H3](https://github.com/MiniMax-AI/MiniMax-H3)
- [Qwen](https://github.com/QwenLM) & [Unsloth](https://github.com/unslothai/unsloth)
- [llama.cpp](https://github.com/ggml-org/llama.cpp)
- [google-colab-cli](https://pypi.org/project/google-colab-cli/)

---

## Contributing & License

- Contributions are welcome! Please read [`CONTRIBUTING.md`](./CONTRIBUTING.md) and [`CODE_OF_CONDUCT.md`](./CODE_OF_CONDUCT.md) before opening a pull request.
- Security issues should be reported privately according to [`SECURITY.md`](./SECURITY.md).
- Licensed under the [Apache License 2.0](./LICENSE). See [`NOTICE`](./NOTICE) for attribution details.
- Website: [www.rockyloom.com](https://www.rockyloom.com) · X (Twitter): [@SuperWaLLEAI](https://x.com/SuperWaLLEAI)
