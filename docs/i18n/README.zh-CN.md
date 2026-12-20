# OmniHub

[English](../../README.md) | [Deutsch](./README.de.md) | [Français](./README.fr.md) | [Español](./README.es.md) | [日本語](./README.ja.md) | [한국어](./README.ko.md) | **中文**

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](../../LICENSE)
[![Platforms](https://img.shields.io/badge/Platforms-Windows%20%7C%20Linux%20%7C%20macOS%20%7C%20iOS%20%7C%20Android-informational)](#quick-start)
[![Languages](https://img.shields.io/badge/i18n-7%20Languages-success)](#7-language-interface)
[![Website](https://img.shields.io/badge/Website-rockyloom.com-0ea5e9)](https://www.rockyloom.com)
[![X](https://img.shields.io/badge/X-@SuperWaLLEAI-000000?logo=x&logoColor=white)](https://x.com/SuperWaLLEAI)

**OmniHub** 是一款开源的跨平台多模态 AI 工作台，支持 **Windows、Linux、macOS、iOS / iPadOS 与 Android**，结合 Google Colab 高显存云端 GPU 与本地生产力工作流。

针对 **Google Colab G4（`NVIDIA RTX PRO 6000 Blackwell` · `96 GB` 显存 + `176 GB` 系统内存）** 以及 `H100 / A100 / L4` 运行时开箱优化，OmniHub 将无头云端 GPU 调度、多模态图像/视频/音频创作、**Google Flow** 自动归档、**ComfyUI** 工作流、研究笔记本、AI 编程工作台以及双协议 OpenAI/Anthropic API 网关整合进同一工作区。

---

## 核心功能

### 1. 跨平台原生客户端 + 并行多窗口工作区
- **桌面端（Windows / Linux / macOS）**：Windows 与 Linux 基于 WebView2 + React 19 SPA 构建，提供 PySide6 (Qt6) 回退方案及 FFmpeg 多媒体处理管线；macOS 采用 SwiftUI + AppKit 原生开发。
- **移动端（iOS / iPadOS / Android）**：纯 SwiftUI（iOS）与 Kotlin Jetpack Compose Material 3（Android）客户端，支持零 Python 原生 Google OAuth 唤醒桥接、后台同步及自动保存至系统相册（`Movies/OmniHub` 与 `Pictures/OmniHub`）。
- **双层持久化标签页与独立弹窗**：同时打开多个功能模块（算力与模型、研究与笔记、媒体工作台、AI 编程、定时任务）与多个媒体项目而无需重新加载；支持将任意工作区或项目拆分为独立窗口用于多屏协作，并通过严格的 `project_id` 隔离并发任务与下载。
- **实时监控与自动休眠**：提供云端显存 / 内存 / 磁盘的实时图表、官方 Compute Unit (CU) 余额与消耗速率追踪，以及空闲自动休眠看门狗和一键释放实例。

<a id="7-language-interface"></a>
### 2. 7 种语言界面
OmniHub 全栈支持多语言，覆盖全部 5 端客户端、后端提示、报错信息及运行时日志，由 [`locales/`](../../locales) 下的单一统一词典源（共 `2,895` 个词条）驱动：

- `en` (**English**) · `de` (**Deutsch**) · `fr` (**Français**) · `es` (**Español**) · `ja` (**日本語**) · `ko` (**한국어**) · `zh` (**中文**，默认)
- **3 个常驻入口**即时切换语言：**设置 → 通用 → 语言**、**底部状态栏**以及**锁屏界面**（锁定状态下也可切换）。
- 通过 [`scripts/i18n_audit.py`](../../scripts/i18n_audit.py)（`--sync --check --strict`）进行开发期校对与同步，确保无缺失词条或占位符不匹配。

### 3. 一体化媒体与音频工作台
- **视频生成（`MiniMax-H3`，原生 BF16）**：支持文生音视频（Text-to-Video+Audio）、首帧图生视频（First-Frame I2V）、首尾帧过渡及参考图生音视频（Ref2VA，`24 FPS` + `32 kHz` 立体声音频），依托 G4 176 GB DDR5 实现双主干热备加速。
- **图像生成与编辑（`Qwen-Image-2.1` & `Z-Image-Turbo`）**：高精度文字排版渲染、多图自然语言编辑及 8 步快速生成。
- **音频工作台**：
  - **语音合成**：**Gemini Speech**（无需 GPU，支持自然语调与语速控制）与 **Qwen3-TTS 1.7B**（开源权重多语种语音合成）。
  - **零样本声音克隆**：**Qwen3-TTS 1.7B** 仅需 3–15 秒参考音频即可克隆人声。
  - **音乐与配乐**：**ACE-Step 1.5 XL Turbo** 8 步生成 48 kHz 立体声纯音乐或歌曲。
  - **音效与视频配音**：**MMAudio (44.1 kHz)** 支持文本生成音效及无声视频的帧同步拟音（Foley）。
- **精选模型库与 GPU 适配矩阵**：浏览或导入 Hugging Face 模型，自动识别模态并标明各型号 GPU 的显存兼容性。

### 4. Google Flow 无缝集成
- 在媒体工作台内直接嵌入 **Google Flow**，由原生 WebView2 持久化托管并支持拆分为独立窗口。
- **专注模式**：一键将三层顶栏折叠为 `28 px` 紧凑条，最大化 Flow 画布空间。
- **勾选自动下载与多线程归档**：开启 **自动下载**（`[✓]`）即可自动捕获新生成的视频，经文件头魔数（magic-bytes）与 `SHA-256` 去重校验后，通过 4 线程 HTTP `Range` 请求下载（支持单流回退与取消控制）并直接入库。
- **项目级归档目录**：为每个媒体项目单独配置保存文件夹（例如直接对接本地剪辑软件的 `clip/` 目录），生成文件直接落盘到位，无需手动拷贝。

### 5. ComfyUI 节点工作台与开源工具代理
- 统一的鉴权反向代理（`/comfyui/`）并支持 Cloudflare HTTPS 隧道，通过 Google Drive 软链接持久化保存 `custom_nodes`、`models` 与 `workflows`。
- 内置四套开箱即用工作流包：**Wan2.2 14B**、**MiniMax-H3 Turbo**、**LTX-2.3 (22B)** 与 **HunyuanVideo 1.5 (1080P)**。
- 支持本地 NVMe 高速暂存与异步 Drive 备份，并可在工作区内添加自定义开源 Web 工具（如 Forge、GPT-SoVITS 等）。

### 6. 研究与笔记
- 双笔记本模式：内嵌 **Google NotebookLM**，同时内置 **OmniHub 本地多源研究笔记本**，支持资料管理、结构化 Studio 产出（思维导图、闪卡、测验、演示文稿）及本地持久化存储。

### 7. AI 编程工作台与双协议 API 网关
- **Qwen3.8-27B**（`UD-Q4_K_M` + MTP 投机解码 / `BF16`），支持最高 `256K` 上下文与多模态视觉分析。
- 内置兼容 **OpenAI（`/v1/chat/completions`）** 与 **Anthropic（`/v1/messages`）** 协议的网关，并提供固定本地网关端口（`127.0.0.1:18090`），可直接接入 **Claude Code**、**Cursor** 及各类 Agent 工作流。
- 集成 AI 编程工作台，支持 **Claude Code** 流式会话及内嵌 **Google AI Studio** 网页模式，并具备并发审批队列。

### 8. 定时任务与轮询中心
- 支持 GPU 可用性自动轮询波次、定时任务触发、Gmail 通知提醒及桌面通知。

---

<a id="quick-start"></a>
## 快速开始

### 系统要求
- **Windows**：Windows 10 (1903+) 或 Windows 11 (x64)
- **Linux**：主流 64 位桌面发行版（Ubuntu 22.04+、Debian 12+、Fedora、Arch），需配备 Python 3.10+ 与 FFmpeg
- **macOS**：macOS 13.0 (Ventura) 及以上（推荐 Apple Silicon）
- **iOS / iPadOS**：iOS 16.0 及以上（使用 Xcode 编译或侧载 `.ipa`）
- **Android**：Android 8.0 (API 26) 及以上（直接安装 `.apk`，或使用 JDK 17+ 与 Android SDK 从源码构建）
- **云端账号**：拥有 **Google Colab Pro / Pro+ / Google AI Ultra** 算力单元的 Google 账号（免费版用户请直接在浏览器中运行 [`OmniHub_Server.ipynb`](../../OmniHub_Server.ipynb)）。

### Windows 客户端

**方式一：预编译便携版 ZIP（推荐）**
1. 从 [GitHub Releases](https://github.com/superwallex/OmniHub/releases)（或 GitHub Actions 构建产物）下载 `OmniHub-Windows-x64.zip`。
2. 解压后运行 `OmniHub\OmniHub.exe`（已内置 Python 运行时、Qt6、FFmpeg 及桥接组件）。
3. 运行前先核对发布页的 SHA-256 校验值。如果 Windows 提示风险且你无法确认文件来源，请停止运行，改用源码构建。参见[代码签名政策](../../CODE_SIGNING_POLICY.md)、[Windows 隐私及卸载说明](../../PRIVACY.md)和[构建验证指南](../windows-build.md)。
   > *说明*：预编译 Windows 包由 GitHub Actions 基于开源源码自动构建，暂未配置商业代码签名证书，部分安全软件可能对未签名的 PyInstaller 程序产生启发式误报（如 `Python.NetLoader`）。可对照 Releases 页面的 `SHA256SUMS.txt` 校验文件完整性，或直接从源码运行。

**方式二：从源码本地构建**
```bat
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
windows_app\build_windows_app.bat
```
或使用 PowerShell：
```powershell
powershell -ExecutionPolicy Bypass -File .\windows_app\build_windows_app.ps1
```

**方式三：在 macOS 上交叉打包 Windows EXE**（需先执行 `brew install mingw-w64`）：
```bash
python3 windows_app/build_windows_from_mac.py
```

**方式四：源码 / 开发模式运行**
```bash
python -m venv .venv
# Windows:       .venv\Scripts\activate
# Linux / macOS: source .venv/bin/activate
pip install -r windows_app/requirements-windows.txt
python windows_app/omnihub_win.py
```

### Linux 客户端
```bash
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
./run_linux.sh
```
配置保存在 `~/.config/OmniHub/settings.json`；生成的媒体文件默认保存至 `~/Videos/OmniHub`。系统会自动检测代理环境变量（`HTTP_PROXY` / `HTTPS_PROXY`）与 GNOME `gsettings` 代理设置。

### macOS 客户端
需要安装 Xcode 命令行工具（`xcode-select --install`）：
```bash
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
bash macos_app/build_macos_app.sh
open OmniHub.app
```
若未签名的预编译 `.app` 应用包被 Gatekeeper 拦截，可执行：
```bash
xattr -cr /Applications/OmniHub.app
```

### iOS / iPadOS 客户端
源码位于 [`ios_app/`](../../ios_app)。构建过程使用独立的 Git 忽略目录，绝不会提交任何签名凭据：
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

### Android 客户端
源码位于 [`android_app/`](../../android_app)：
- 从 [GitHub Releases](https://github.com/superwallex/OmniHub/releases) 下载 **`OmniHub-Android.apk`**，或使用 JDK 17+ 与 Android SDK 本地构建：
```bash
bash android_app/build_android_apk.sh
bash android_app/install_release_android.sh   # build & install via ADB
```

### Google Colab 官方 Web UI（免费版 / 浏览器模式）
1. 打开 [Google Colab](https://colab.research.google.com/) 并上传 [`OmniHub_Server.ipynb`](../../OmniHub_Server.ipynb)。
2. 选择 GPU 运行时（`G4` / `A100` / `L4`）并按顺序执行单元格。
3. 将生成的 `https://xxxx.gradio.live` 地址（及你设置的管理密码）填入 OmniHub 客户端即可连接。

---

## 代码签名政策

请参阅 [Windows 代码签名政策](../../CODE_SIGNING_POLICY.md)、
[Windows 隐私及卸载说明](../../PRIVACY.md)以及
[Windows 构建验证指南](../windows-build.md)。

## 安全与鉴权

完整的安全模型与漏洞报告指引请参阅 [`SECURITY.md`](../../SECURITY.md)。要点如下：
- **鉴权公网端点**：*唤醒并部署*（Wake & Deploy）会为 Gradio 与 ComfyUI 生成管理密码（用户名为 `omnihub`）；OpenAI/Anthropic 兼容客户端则使用 API 网关面板中独立的推理密钥。
- **本地加密与应用锁**：在 Windows 上，`settings.json` 中的敏感 API 密钥与令牌会通过 **Windows DPAPI**（`dpapi:v1:`）加密存储。可选的**渐进式应用锁**支持自定义密码与/或 **Windows Hello**，并提供空闲自动锁定及后端 HTTP `403` 拦截保护。
- **录屏隐私遮罩**：录屏或截图前开启隐私遮罩开关，可隐藏账号邮箱、`*.gradio.live` / `*.trycloudflare.com` 隧道域名、运行时端点以及网关密钥。
- **无头挂载 Google Drive 注意事项**：无头挂载 Google Drive 会将 OAuth 刷新令牌写入远程虚拟机的 `rclone` 配置中。请仅安装可信的自定义节点，并建议将敏感数据隔离在单独的 Google 账号中。
- **自托管 `app.py`**：运行时依赖 `nginx` 与 OpenSSL 来保护两条隧道（含流式传输与 WebSocket）。直接启动 `app.py` 前请先在 Linux 环境中安装上述两项组件。

---

## 免责声明与合规说明

- **非官方独立项目**：OmniHub 为独立的社区开源项目，**与 Google LLC、Google Colab、MiniMax、阿里巴巴集团（Qwen）或任何上游服务商均无关联，亦未获得其背书或赞助**。
- **服务条款**：一键无头运行时调度通过 [`google-colab-cli`](https://pypi.org/project/google-colab-cli/) 调用付费算力单元（Compute Units）。请仅搭配您本人拥有的 Colab Pro / Pro+ / Google AI Ultra 账号使用，严禁滥用免费额度、进行加密货币挖矿或转售算力。如需纯浏览器端交互，请使用 [`OmniHub_Server.ipynb`](../../OmniHub_Server.ipynb)。
- **模型权重与上游许可**：本仓库**不分发模型权重或 GPL 源码**。模型由用户在运行时自行从 Hugging Face 下载，并受其原始许可证约束。ComfyUI 在您的虚拟机内部作为独立进程通过 HTTP/WebSocket 运行，采用 **GPL-3.0** 协议授权。

---

## 致谢

- [DiffSynth-Studio](https://github.com/modelscope/DiffSynth-Studio)
- [ComfyUI](https://github.com/comfyanonymous/ComfyUI) & [ComfyUI-Manager](https://github.com/ltdrdata/ComfyUI-Manager)
- [MiniMax-H3](https://github.com/MiniMax-AI/MiniMax-H3)
- [Qwen](https://github.com/QwenLM) & [Unsloth](https://github.com/unslothai/unsloth)
- [llama.cpp](https://github.com/ggml-org/llama.cpp)
- [google-colab-cli](https://pypi.org/project/google-colab-cli/)

---

## 贡献与开源协议

- 欢迎贡献代码！提交 Pull Request 前请先阅读 [`CONTRIBUTING.md`](../../CONTRIBUTING.md) 与 [`CODE_OF_CONDUCT.md`](../../CODE_OF_CONDUCT.md)。
- 如发现安全问题，请按照 [`SECURITY.md`](../../SECURITY.md) 的说明私下报告。
- 本项目基于 [Apache License 2.0](../../LICENSE) 开源，归属声明详情请参阅 [`NOTICE`](../../NOTICE)。
- 官网：[www.rockyloom.com](https://www.rockyloom.com) · X (Twitter)：[@SuperWaLLEAI](https://x.com/SuperWaLLEAI)
