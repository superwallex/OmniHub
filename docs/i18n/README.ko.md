# OmniHub

[English](../../README.md) | [Deutsch](./README.de.md) | [Français](./README.fr.md) | [Español](./README.es.md) | [日本語](./README.ja.md) | **한국어** | [中文](./README.zh-CN.md)

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](../../LICENSE)
[![Platforms](https://img.shields.io/badge/Platforms-Windows%20%7C%20Linux%20%7C%20macOS%20%7C%20iOS%20%7C%20Android-informational)](#quick-start)
[![Languages](https://img.shields.io/badge/i18n-7%20Languages-success)](#7-language-interface)
[![Website](https://img.shields.io/badge/Website-rockyloom.com-0ea5e9)](https://www.rockyloom.com)
[![X](https://img.shields.io/badge/X-@SuperWaLLEAI-000000?logo=x&logoColor=white)](https://x.com/SuperWaLLEAI)

**OmniHub**는 Google Colab의 고용량 VRAM 클라우드 GPU와 로컬 생산성 워크플로를 기반으로 **Windows, Linux, macOS, iOS / iPadOS, Android**용으로 구축된 오픈소스 크로스 플랫폼 멀티모달 AI 스튜디오입니다.

**Google Colab G4 (`NVIDIA RTX PRO 6000 Blackwell` · `96 GB` VRAM + `176 GB` 시스템 RAM)** 및 `H100 / A100 / L4` 런타임에 즉시 최적화되어 있으며, 헤드리스 클라우드 GPU 오케스트레이션, 멀티모달 이미지·영상·오디오 생성, **Google Flow** 자동 아카이빙, **ComfyUI** 워크플로, 리서치 노트북, AI 코딩 워크벤치, OpenAI/Anthropic 듀얼 프로토콜 API 게이트웨이를 하나의 작업 공간에 통합합니다.

---

## 주요 기능

### 1. 크로스 플랫폼 네이티브 클라이언트 + 병렬 멀티 윈도우 워크스페이스
- **데스크톱 (Windows / Linux / macOS)**: Windows와 Linux는 WebView2 + React 19 SPA 기반에 PySide6(Qt6) 폴백 및 FFmpeg 멀티미디어 파이프라인으로 동작하며, macOS는 SwiftUI + AppKit 네이티브로 제작되었습니다.
- **모바일 (iOS / iPadOS / Android)**: 순수 SwiftUI(iOS) 및 Kotlin Jetpack Compose Material 3(Android) 클라이언트로, Python 없이 동작하는 네이티브 Google OAuth 웨이크 브리지, 백그라운드 동기화, 자동 앨범 저장(`Movies/OmniHub` 및 `Pictures/OmniHub`)을 지원합니다.
- **이중 영속 탭 및 팝아웃 창**: 여러 모듈(연산 및 모델, 리서치 및 노트, 미디어 스튜디오, AI 코딩, 예약 작업)과 여러 미디어 프로젝트를 새로고침 없이 동시에 열어둘 수 있습니다. 모든 워크스페이스나 프로젝트를 별도 창으로 분리해 멀티 모니터 환경에 맞춰 사용할 수 있으며, 동시 작업 및 다운로드는 `project_id` 단위로 엄격히 격리됩니다.
- **실시간 텔레메트리 및 자동 절전**: 클라우드 VRAM / RAM / 디스크 상태를 부드러운 실시간 차트로 확인하고, 공식 Compute Unit(CU) 잔여량 및 소모율을 추적하며, 유휴 상태 자동 절전 워치독과 원클릭 인스턴스 해제를 지원합니다.

<a id="7-language-interface"></a>
### 2. 7개 언어 인터페이스
OmniHub는 5개 클라이언트 전체와 백엔드 메시지, 오류, 런타임 로그까지 풀스택 다국어화(i18n)를 기본 제공하며, [`locales/`](../../locales) 내 단일 통합 사전(`2,895`개 키)을 기반으로 동작합니다:

- `en` (**English**) · `de` (**Deutsch**) · `fr` (**Français**) · `es` (**Español**) · `ja` (**日本語**) · `ko` (**한국어**) · `zh` (**中文**, 기본값)
- **3개의 상시 진입점**에서 즉시 언어 전환 가능: **설정 → 일반 → 언어**, **하단 상태 표시줄**, **잠금 화면** (잠금 상태에서도 접근 가능).
- [`scripts/i18n_audit.py`](../../scripts/i18n_audit.py) (`--sync --check --strict`)를 통한 개발자 감사 및 동기화 도구로 누락된 키나 플레이스홀더 불일치가 없도록 보장합니다.

### 3. 올인원 미디어 및 오디오 스튜디오
- **영상 생성 (`MiniMax-H3`, Native BF16)**: 텍스트 투 비디오+오디오(Text-to-Video+Audio), 첫 프레임 기반 I2V, 시작/끝 프레임 전환, Ref2VA(`24 FPS` + `32 kHz` 스테레오 오디오)를 지원하며, G4 176 GB DDR5 듀얼 백본 핫 스탠바이 가속을 제공합니다.
- **이미지 생성 및 편집 (`Qwen-Image-2.1` & `Z-Image-Turbo`)**: 고정밀 타이포그래피 렌더링, 다중 이미지 자연어 편집, 8스텝 고속 생성을 지원합니다.
- **오디오 스튜디오**:
  - **음성 합성**: **Gemini Speech** (GPU 불필요, 자연스러운 어조 및 속도 제어) 및 **Qwen3-TTS 1.7B** (오픈 웨이트 다국어 음성 합성).
  - **제로샷 보이스 클로닝**: **Qwen3-TTS 1.7B**를 사용해 3~15초 분량의 참조 오디오 클립으로 음성을 복제합니다.
  - **음악 및 BGM**: **ACE-Step 1.5 XL Turbo**로 8스텝 만에 48 kHz 스테레오 연주곡 또는 보컬 곡을 생성합니다.
  - **효과음 및 영상 기반 오디오(Video-to-Audio)**: **MMAudio (44.1 kHz)**를 통한 텍스트 기반 효과음(SFX) 생성 및 무음 영상용 프레임 동기화 폴리(Foley) 오디오 생성.
- **큐레이션 모델 허브 및 GPU 적합성 매트릭스**: 자동 모달리티 감지 및 GPU별 VRAM 호환성 지표와 함께 Hugging Face 모델을 탐색하고 가져올 수 있습니다.

### 4. Google Flow 심리스 통합
- 영속적인 네이티브 WebView2 호스팅과 독립 팝아웃 창을 지원하는 미디어 스튜디오 내 **Google Flow** 임베디드 워크스페이스.
- **집중 모드 (Focus Mode)**: 원클릭으로 3단 상단 바를 컴팩트한 `28 px` 바 형태로 접어 Flow 캔버스를 최대화합니다.
- **체크박스 자동 다운로드 및 멀티스레드 아카이빙**: **자동 다운로드(Auto-Download)**(`[✓]`)를 켜면 새로 생성된 영상을 자동으로 감지하고, 매직 바이트(magic-bytes) 및 `SHA-256` 중복 검사를 거친 뒤, 4스레드 HTTP `Range` 요청(단일 스트림 폴백 및 취소 제어 포함)으로 다운로드하여 라이브러리에 즉시 등록합니다.
- **프로젝트별 아카이브 디렉터리**: 미디어 프로젝트마다 사용자 지정 저장 폴더(예: 로컬 영상 편집기의 `clip/` 디렉터리)를 설정해 두면 수동 복사 없이 파일이 필요한 위치에 바로 저장됩니다.

### 5. ComfyUI 노드 스튜디오 및 오픈소스 도구 프록시
- 통합 인증 리버스 프록시(`/comfyui/`) 및 Cloudflare HTTPS 터널을 지원하며, `custom_nodes`, `models`, `workflows`는 Google Drive 심볼릭 링크로 영구 보존됩니다.
- 바로 실행 가능한 4가지 큐레이션 워크플로 팩: **Wan2.2 14B**, **MiniMax-H3 Turbo**, **LTX-2.3 (22B)**, **HunyuanVideo 1.5 (1080P)**.
- 로컬 NVMe 고속 스테이징과 비동기 Drive 백업을 제공하며, 작업 공간에 사용자 지정 오픈소스 웹 도구(예: Forge, GPT-SoVITS)를 추가할 수 있습니다.

### 6. 리서치 및 노트
- 듀얼 노트북 모드: 임베디드 **Google NotebookLM**과 함께 소스 관리, 구조화된 Studio 출력(마인드맵, 플래시카드, 퀴즈, 슬라이드), 로컬 영구 저장을 지원하는 내장 **OmniHub 로컬 멀티소스 리서치 노트북**을 제공합니다.

### 7. AI 코딩 워크벤치 및 듀얼 프로토콜 API 게이트웨이
- 최대 `256K` 컨텍스트와 멀티모달 비전 분석을 지원하는 **Qwen3.8-27B** (`UD-Q4_K_M` + MTP 추측 디코딩 / `BF16`).
- 내장 **OpenAI (`/v1/chat/completions`)** 및 **Anthropic (`/v1/messages`)** 호환 게이트웨이와 고정 로컬 게이트웨이(`127.0.0.1:18090`)를 통해 **Claude Code**, **Cursor** 및 에이전트 워크플로와 직접 연동됩니다.
- **Claude Code** 스트리밍 세션과 동시 승인 큐(approval queue)가 포함된 임베디드 **Google AI Studio** 웹 모드를 지원하는 통합 AI 코딩 워크벤치.

### 8. 예약 작업 및 폴링 센터
- 자동화된 GPU 가용성 폴링 웨이브, 예약 작업 트리거, Gmail 알림 경보 및 데스크톱 알림을 제공합니다.

---

<a id="quick-start"></a>
## 빠른 시작

### 시스템 요구 사항
- **Windows**: Windows 10 (1903 이상) 또는 Windows 11 (x64)
- **Linux**: Python 3.10+ 및 FFmpeg이 설치된 최신 64비트 데스크톱 배포판 (Ubuntu 22.04+, Debian 12+, Fedora, Arch)
- **macOS**: macOS 13.0 (Ventura) 이상 (Apple Silicon 권장)
- **iOS / iPadOS**: iOS 16.0 이상 (Xcode로 빌드하거나 `.ipa` 사이드로딩)
- **Android**: Android 8.0 (API 26) 이상 (`.apk` 설치 또는 JDK 17+ 및 Android SDK로 소스 빌드)
- **클라우드 계정**: **Google Colab Pro / Pro+ / Google AI Ultra** 컴퓨팅 단위를 보유한 Google 계정 (무료 등급 사용자는 브라우저에서 [`OmniHub_Server.ipynb`](../../OmniHub_Server.ipynb)를 직접 실행하세요).

### Windows 클라이언트

**방법 1: 사전 빌드된 포터블 ZIP (권장)**
1. [GitHub Releases](https://github.com/superwallex/OmniHub/releases) (또는 GitHub Actions 아티팩트)에서 `OmniHub-Windows-x64.zip`을 다운로드합니다.
2. 압축을 해제한 뒤 `OmniHub\OmniHub.exe`를 실행합니다(Python 런타임, Qt6, FFmpeg 및 브리지 구성 요소 포함).
3. 실행하기 전에 공개된 SHA-256 체크섬으로 ZIP 파일을 검증하세요. Windows 경고가 표시되고 확신이 서지 않으면 실행을 중단하고 소스에서 빌드하세요. [코드 서명 정책](../../CODE_SIGNING_POLICY.md)을 참조하세요.
   > *참고*: 사전 빌드된 Windows 바이너리는 상용 코드 서명 인증서 없이 GitHub Actions에서 오픈소스 코드로 자동 빌드됩니다. 서명되지 않은 PyInstaller 패키지에 대해 일부 백신이 휴리스틱 오탐(예: `Python.NetLoader`)을 일으킬 수 있습니다. Releases 페이지의 `SHA256SUMS.txt`로 무결성을 확인하거나 소스에서 직접 실행할 수 있습니다.

**방법 2: 소스에서 로컬 빌드**
```bat
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
windows_app\build_windows_app.bat
```
또는 PowerShell을 사용할 수 있습니다:
```powershell
powershell -ExecutionPolicy Bypass -File .\windows_app\build_windows_app.ps1
```

**방법 3: macOS에서 Windows EXE 크로스 패키징** (`brew install mingw-w64` 필요):
```bash
python3 windows_app/build_windows_from_mac.py
```

**방법 4: 소스 / 개발 모드로 실행**
```bash
python -m venv .venv
# Windows:       .venv\Scripts\activate
# Linux / macOS: source .venv/bin/activate
pip install -r windows_app/requirements-windows.txt
python windows_app/omnihub_win.py
```

### Linux 클라이언트
```bash
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
./run_linux.sh
```
설정은 `~/.config/OmniHub/settings.json`에 저장되며, 생성된 미디어는 기본적으로 `~/Videos/OmniHub`에 저장됩니다. 프록시 환경 변수(`HTTP_PROXY` / `HTTPS_PROXY`)와 GNOME `gsettings` 프록시 설정은 자동으로 감지됩니다.

### macOS 클라이언트
Xcode Command Line Tools(`xcode-select --install`)가 필요합니다:
```bash
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
bash macos_app/build_macos_app.sh
open OmniHub.app
```
Gatekeeper에 의해 차단된 미서명 사전 빌드 `.app` 번들의 경우:
```bash
xattr -cr /Applications/OmniHub.app
```

### iOS / iPadOS 클라이언트
소스는 [`ios_app/`](../../ios_app)에 있습니다. 빌드는 `.gitignore`로 제외된 격리 디렉터리를 사용하며 서명 자격 증명을 절대 커밋하지 않습니다:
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

### Android 클라이언트
소스는 [`android_app/`](../../android_app)에 있습니다:
- [GitHub Releases](https://github.com/superwallex/OmniHub/releases)에서 **`OmniHub-Android.apk`**를 다운로드하거나 JDK 17+ 및 Android SDK로 로컬에서 빌드합니다:
```bash
bash android_app/build_android_apk.sh
bash android_app/install_release_android.sh   # build & install via ADB
```

### Google Colab 공식 웹 UI (무료 등급 / 브라우저)
1. [Google Colab](https://colab.research.google.com/)을 열고 [`OmniHub_Server.ipynb`](../../OmniHub_Server.ipynb)를 업로드합니다.
2. GPU 런타임(`G4` / `A100` / `L4`)을 선택하고 셀을 순서대로 실행합니다.
3. 출력된 `https://xxxx.gradio.live` URL(및 입력한 관리 비밀번호)을 OmniHub 클라이언트에 붙여넣어 연결합니다.

---

## 코드 서명 정책

[Windows 코드 서명 정책](../../CODE_SIGNING_POLICY.md),
[Windows 개인정보 처리방침 및 제거 안내](../../PRIVACY.md),
[Windows 빌드 및 검증 가이드](../windows-build.md)를 참조하세요.

## 보안 및 인증

전체 보안 모델 및 취약점 제보 안내는 [`SECURITY.md`](../../SECURITY.md)를 참조하세요. 주요 사항:
- **인증된 공개 엔드포인트**: *Wake & Deploy*는 Gradio 및 ComfyUI용 관리 비밀번호(사용자 이름 `omnihub`)를 생성합니다. OpenAI/Anthropic 호환 클라이언트는 API 게이트웨이 패널에서 발급하는 별도의 추론 키를 사용합니다.
- **로컬 암호화 및 앱 잠금**: Windows에서는 `settings.json` 내 민감한 API 키/토큰이 **Windows DPAPI** (`dpapi:v1:`)로 암호화됩니다. 선택 사항인 **단계적 앱 잠금(progressive app lock)**은 사용자 지정 비밀번호 및/또는 **Windows Hello**를 지원하며 유휴 자동 잠금과 HTTP `403` 백엔드 보호를 제공합니다.
- **화면 공유 개인정보 마스킹**: 녹화나 스크린샷 촬영 전 마스킹 토글을 활성화하면 계정 이메일, `*.gradio.live` / `*.trycloudflare.com` 터널 도메인, 런타임 엔드포인트, 게이트웨이 키를 가릴 수 있습니다.
- **헤드리스 Drive 마운트 주의사항**: 헤드리스 Google Drive 마운트는 원격 VM의 `rclone` 설정에 OAuth 리프레시 토큰을 복사합니다. 신뢰할 수 있는 커스텀 노드만 설치하고, 민감한 데이터는 별도의 Google 계정에 격리하는 것을 권장합니다.
- **자체 호스팅 `app.py`**: 런타임은 스트리밍 및 WebSocket을 포함한 두 터널을 보호하기 위해 `nginx`와 OpenSSL을 사용합니다. `app.py`를 직접 실행하기 전에 Linux 환경에 두 패키지를 모두 설치하세요.

---

## 면책 조항 및 규정 준수

- **비공식 독립 프로젝트**: OmniHub는 독립적인 커뮤니티 오픈소스 프로젝트이며, **Google LLC, Google Colab, MiniMax, Alibaba Group (Qwen) 또는 어떠한 업스트림 제공업체와도 제휴, 승인 또는 후원을 받지 않습니다**.
- **이용 약관**: 원클릭 헤드리스 런타임 오케스트레이션은 유료 Compute Units와 함께 [`google-colab-cli`](https://pypi.org/project/google-colab-cli/)를 사용합니다. 반드시 본인 소유의 Colab Pro / Pro+ / Google AI Ultra 계정에서만 사용하며, 무료 등급 악용, 암호화폐 채굴, 컴퓨팅 자원 재판매를 절대 금합니다. 100% 브라우저 기반 사용을 선호하는 경우 [`OmniHub_Server.ipynb`](../../OmniHub_Server.ipynb)를 사용하세요.
- **모델 가중치 및 업스트림 라이선스**: 이 저장소는 **모델 가중치나 GPL 소스 코드를 배포하지 않습니다**. 모델은 사용자가 런타임 시 Hugging Face에서 직접 다운로드하며 각 모델의 원본 라이선스를 따릅니다. ComfyUI는 사용자 자신의 VM 내부에서 HTTP/WebSocket을 통해 별도 프로세스로 실행되며 **GPL-3.0** 라이선스가 적용됩니다.

---

## 감사의 말

- [DiffSynth-Studio](https://github.com/modelscope/DiffSynth-Studio)
- [ComfyUI](https://github.com/comfyanonymous/ComfyUI) & [ComfyUI-Manager](https://github.com/ltdrdata/ComfyUI-Manager)
- [MiniMax-H3](https://github.com/MiniMax-AI/MiniMax-H3)
- [Qwen](https://github.com/QwenLM) & [Unsloth](https://github.com/unslothai/unsloth)
- [llama.cpp](https://github.com/ggml-org/llama.cpp)
- [google-colab-cli](https://pypi.org/project/google-colab-cli/)

---

## 기여 및 라이선스

- 기여를 환영합니다! Pull Request를 생성하기 전에 [`CONTRIBUTING.md`](../../CONTRIBUTING.md) 및 [`CODE_OF_CONDUCT.md`](../../CODE_OF_CONDUCT.md)를 읽어주세요.
- 보안 취약점은 [`SECURITY.md`](../../SECURITY.md)에 따라 비공개로 제보해 주세요.
- [Apache License 2.0](../../LICENSE)에 따라 라이선스가 부여됩니다. 저작자 표시에 대한 자세한 내용은 [`NOTICE`](../../NOTICE)를 참조하세요.
- 웹사이트: [www.rockyloom.com](https://www.rockyloom.com) · X (Twitter): [@SuperWaLLEAI](https://x.com/SuperWaLLEAI)
