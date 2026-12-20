# OmniHub

[English](../../README.md) | [Deutsch](./README.de.md) | [Français](./README.fr.md) | [Español](./README.es.md) | **日本語** | [한국어](./README.ko.md) | [中文](./README.zh-CN.md)

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](../../LICENSE)
[![Platforms](https://img.shields.io/badge/Platforms-Windows%20%7C%20Linux%20%7C%20macOS%20%7C%20iOS%20%7C%20Android-informational)](#quick-start)
[![Languages](https://img.shields.io/badge/i18n-7%20Languages-success)](#7-language-interface)
[![Website](https://img.shields.io/badge/Website-rockyloom.com-0ea5e9)](https://www.rockyloom.com)
[![X](https://img.shields.io/badge/X-@SuperWaLLEAI-000000?logo=x&logoColor=white)](https://x.com/SuperWaLLEAI)

**OmniHub** は、**Windows、Linux、macOS、iOS / iPadOS、Android** 向けに開発されたオープンソースのクロスプラットフォーム・マルチモーダル AI スタジオです。Google Colab の大容量 VRAM クラウド GPU とローカルの生産性向上ワークフローを統合します。

**Google Colab G4（`NVIDIA RTX PRO 6000 Blackwell`・`96 GB` VRAM + `176 GB` システム RAM）** および `H100 / A100 / L4` ランタイム向けに標準で最適化されており、ヘッドレスなクラウド GPU オーケストレーション、マルチモーダル画像・動画・音声生成、**Google Flow** 自動アーカイブ、**ComfyUI** ワークフロー、リサーチノートブック、AI コーディングワークベンチ、そして OpenAI / Anthropic デュアルプロトコル API ゲートウェイを単一のワークスペースに集約します。

---

## 主な機能

### 1. クロスプラットフォームのネイティブクライアント ＋ 並列マルチウィンドウ・ワークスペース
- **デスクトップ（Windows / Linux / macOS）**: Windows および Linux は WebView2 + React 19 SPA をベースに、PySide6（Qt6）フォールバックと FFmpeg マルチメディアパイプラインを搭載。macOS は SwiftUI + AppKit による完全ネイティブ実装です。
- **モバイル（iOS / iPadOS / Android）**: SwiftUI（iOS）および Kotlin Jetpack Compose Material 3（Android）製の純ネイティブクライアント。Python 不要のネイティブ Google OAuth 起動ブリッジ、バックグラウンド同期、アルバム自動保存（`Movies/OmniHub` および `Pictures/OmniHub`）に対応しています。
- **2層構造の常駐タブ ＆ ポップアウトウィンドウ**: 複数のモジュール（コンピュート & モデル、リサーチ & ノート、メディアスタジオ、AI コーディング、スケジュールタスク）や複数のメディアプロジェクトを、リロードなしで同時に開いたまま維持できます。任意のワークスペースやプロジェクトを独立ウィンドウとして切り出し、マルチモニター環境で並列作業でき、同時実行ジョブやダウンロードは `project_id` 単位で厳密に分離されます。
- **リアルタイムテレメトリ ＆ 自動スリープ**: クラウド側の VRAM / RAM / ディスク使用状況を示す滑らかなリアルタイムグラフ、公式コンピュートユニット（CU）残高および消費レート追跡に加え、アイドル時の自動スリープ監視（ウォッチドッグ）とワンクリックでのインスタンス解放機能を備えています。

<a id="7-language-interface"></a>
### 2. 7言語対応インターフェース
OmniHub は全 5 種類のクライアント、バックエンドメッセージ、エラー、ランタイムログに至るまでフルスタックの国際化（i18n）に対応しており、[`locales/`](../../locales) 内の単一統合辞書ソース（`2,895` キー）によって管理されています。

- `en` (**English**) · `de` (**Deutsch**) · `fr` (**Français**) · `es` (**Español**) · `ja` (**日本語**) · `ko` (**한국어**) · `zh` (**中文**, デフォルト)
- **3つの常設エントリー**（**設定 → 一般 → 言語**、**下部ステータスバー**、**ロック画面**（ロック中でも切り替え可能））から即座に言語を切り替えられます。
- [`scripts/i18n_audit.py`](../../scripts/i18n_audit.py)（`--sync --check --strict`）による開発者向け監査・同期ツールにより、キーの欠落やプレースホルダーの不一致を防ぎます。

### 3. オールインワン・メディア ＆ オーディオスタジオ
- **動画生成（`MiniMax-H3`、ネイティブ BF16）**: Text-to-Video+Audio、先頭フレーム I2V、先頭／最終フレーム補間トランジション、Ref2VA（`24 FPS` + `32 kHz` ステレオ音声）に対応。G4 の 176 GB DDR5 デュアルバックボーンによるホットスタンバイ高速化を備えています。
- **画像生成 ＆ 編集（`Qwen-Image-2.1` ＆ `Z-Image-Turbo`）**: 高精度なタイポグラフィ描画、自然言語による複数画像の編集、および 8 ステップ高速生成をサポートします。
- **オーディオスタジオ**:
  - **音声合成**: **Gemini Speech**（GPU 不要、自然なトーンや話速の制御に対応）および **Qwen3-TTS 1.7B**（オープンウェイトの多言語音声合成）。
  - **ゼロショットボイスクローニング**: **Qwen3-TTS 1.7B** により、3〜15 秒のリファレンス音声クリップから声質をクローンします。
  - **音楽 ＆ BGM 生成**: **ACE-Step 1.5 XL Turbo** により、48 kHz ステレオのインストゥルメンタルや楽曲を 8 ステップで生成します。
  - **効果音 ＆ Video-to-Audio**: **MMAudio（44.1 kHz）** によるテキストからの効果音生成、および無音動画へのフレーム同期フォーリー（効果音付け）に対応。
- **厳選モデルハブ ＆ GPU 適合マトリクス**: モダリティ自動判定および GPU ごとの VRAM 互換性インジケーター付きで Hugging Face モデルの閲覧・インポートが可能です。

### 4. Google Flow シームレス統合
- メディアスタジオ内に **Google Flow** ワークスペースを直接組み込み、ネイティブ WebView2 による永続ホスティングおよび独立ウィンドウへのポップアウトに対応しています。
- **フォーカスモード**: 3段構成の上部バーをワンクリックで `28 px` のコンパクトな帯に折りたたみ、Flow のキャンバス表示領域を最大化します。
- **チェックボックス自動ダウンロード ＆ マルチスレッドアーカイブ**: **自動ダウンロード**（`[✓]`）をオンにすると、新規生成された動画を自動検知し、マジックバイト検査および `SHA-256` 重複排除を行った上で、4 スレッド HTTP `Range` リクエスト（シングルスレッドへのフォールバックおよびキャンセル制御付き）でダウンロードし、ライブラリへ直接登録します。
- **プロジェクト別アーカイブ保存先**: メディアプロジェクトごとにカスタム保存フォルダ（例：ローカル動画編集ソフトの `clip/` ディレクトリ）を設定でき、手動コピーなしで必要な場所へ直接ファイルを配置できます。

### 5. ComfyUI ノードスタジオ ＆ オープンソースツールプロキシ
- 認証付き統合リバースプロキシ（`/comfyui/`）および Cloudflare HTTPS トンネルに対応し、Google Drive のシンボリックリンクによる `custom_nodes`、`models`、`workflows` の永続化を実現します。
- すぐに実行できる 4 つの厳選ワークフローパックを同梱：**Wan2.2 14B**、**MiniMax-H3 Turbo**、**LTX-2.3 (22B)**、**HunyuanVideo 1.5 (1080P)**。
- ローカル NVMe による高速ステージングと非同期 Drive バックアップに加え、任意のオープンソース Web ツール（Forge、GPT-SoVITS など）をワークスペースへ追加できます。

### 6. リサーチ ＆ ノート
- 2種類のノートブックモードを搭載：組み込みの **Google NotebookLM** と、ソース管理・構造化 Studio 出力（マインドマップ、フラッシュカード、クイズ、スライド）・ローカル永続化を備えた **OmniHub ローカルマルチソース・リサーチノートブック** を併用できます。

### 7. AI コーディングワークベンチ ＆ デュアルプロトコル API ゲートウェイ
- **Qwen3.8-27B**（`UD-Q4_K_M` + MTP 投機的デコーディング / `BF16`）により、最大 `256K` コンテキストとマルチモーダル画像解析に対応します。
- **OpenAI（`/v1/chat/completions`）** および **Anthropic（`/v1/messages`）** 互換のビルトインゲートウェイに加え、固定ローカルゲートウェイ（`127.0.0.1:18090`）を備え、**Claude Code**、**Cursor**、各種エージェントワークフローと直接連携できます。
- **Claude Code** のストリーミングセッションおよび組み込み **Google AI Studio** Web モードをサポートする統合 AI コーディングワークベンチ（並列承認キュー付き）を搭載しています。

### 8. スケジュールタスク ＆ ポーリングセンター
- GPU 空き状況の自動ポーリングウェーブ、スケジュールタスクのトリガー、Gmail 通知アラート、およびデスクトップ通知をサポートします。

---

<a id="quick-start"></a>
## クイックスタート

### システム要件
- **Windows**: Windows 10（1903 以降）または Windows 11（x64）
- **Linux**: モダンな 64-bit デスクトップディストリビューション（Ubuntu 22.04+、Debian 12+、Fedora、Arch など）、Python 3.10+ および FFmpeg
- **macOS**: macOS 13.0（Ventura）以降（Apple Silicon 推奨）
- **iOS / iPadOS**: iOS 16.0 以降（Xcode によるビルド、または `.ipa` のサイドロード）
- **Android**: Android 8.0（API 26）以降（`.apk` インストール、または JDK 17+ と Android SDK を用いたソースからのビルド）
- **クラウドアカウント**: **Google Colab Pro / Pro+ / Google AI Ultra** のコンピュートユニットを有する Google アカウント（無料プランの方は、ブラウザ上で [`OmniHub_Server.ipynb`](../../OmniHub_Server.ipynb) を直接実行してください）。

### Windows クライアント

**方法 1：ビルド済みポータブル ZIP（推奨）**
1. [GitHub Releases](https://github.com/superwallex/OmniHub/releases)（または GitHub Actions のアーティファクト）から `OmniHub-Windows-x64.zip` をダウンロードします。
2. 解凍して `OmniHub\OmniHub.exe` を実行します（Python ランタイム、Qt6、FFmpeg、ブリッジコンポーネントをすべて同梱しています）。
3. 実行前に公開されている SHA-256 チェックサムで ZIP を検証してください。Windows の警告が出て不安な場合は実行を中止し、ソースからビルドしてください。[コード署名ポリシー](../../CODE_SIGNING_POLICY.md)を参照してください。
   > *注記*: ビルド済みの Windows バイナリは商用コード署名証明書なしで GitHub Actions 上で公開ソースから自動生成されています。未署名の PyInstaller パッケージに対して一部セキュリティソフトが誤検知（例: `Python.NetLoader`）を行う場合があります。Releases ページの `SHA256SUMS.txt` でハッシュを検証するか、ソースコードから実行してください。

**方法 2：ソースからローカルビルド**
```bat
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
windows_app\build_windows_app.bat
```
PowerShell を使用する場合：
```powershell
powershell -ExecutionPolicy Bypass -File .\windows_app\build_windows_app.ps1
```

**方法 3：macOS から Windows EXE をクロスビルド**（`brew install mingw-w64` が必要）：
```bash
python3 windows_app/build_windows_from_mac.py
```

**方法 4：ソース／開発モードで実行**
```bash
python -m venv .venv
# Windows:       .venv\Scripts\activate
# Linux / macOS: source .venv/bin/activate
pip install -r windows_app/requirements-windows.txt
python windows_app/omnihub_win.py
```

### Linux クライアント
```bash
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
./run_linux.sh
```
設定は `~/.config/OmniHub/settings.json` に保存され、生成されたメディアはデフォルトで `~/Videos/OmniHub` に出力されます。プロキシ環境変数（`HTTP_PROXY` / `HTTPS_PROXY`）および GNOME `gsettings` のプロキシ設定は自動的に検出されます。

### macOS クライアント
Xcode Command Line Tools（`xcode-select --install`）が必要です：
```bash
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
bash macos_app/build_macos_app.sh
open OmniHub.app
```
未署名のビルド済み `.app` バンドルが Gatekeeper によってブロックされる場合：
```bash
xattr -cr /Applications/OmniHub.app
```

### iOS / iPadOS クライアント
ソースコードは [`ios_app/`](../../ios_app) にあります。ビルドには Git 管理外の隔離されたディレクトリが使用され、署名認証情報がコミットされることはありません：
```bash
# 接続中の iPhone/iPad 向けにビルド＆インストール（無料の個人 Apple ID または有料 Developer アカウントに対応）
bash ios_app/install_release_iphone.sh

# または生成された Xcode プロジェクトを開いて署名チームを手動で選択
bash ios_app/install_release_iphone.sh --open-xcode

# AltStore / SideStore / Sideloadly / TrollStore 向けの未署名 .ipa をビルド
bash ios_app/build_ios_ipa.sh

# iOS シミュレータでプレビューを起動
bash ios_app/run_ios_simulator.sh
```

### Android クライアント
ソースコードは [`android_app/`](../../android_app) にあります：
- [GitHub Releases](https://github.com/superwallex/OmniHub/releases) から **`OmniHub-Android.apk`** をダウンロードするか、JDK 17+ および Android SDK を用いてローカルでビルドします：
```bash
bash android_app/build_android_apk.sh
bash android_app/install_release_android.sh   # ビルドして ADB 経由でインストール
```

### Google Colab 公式 Web UI（無料プラン／ブラウザ実行）
1. [Google Colab](https://colab.research.google.com/) を開き、[`OmniHub_Server.ipynb`](../../OmniHub_Server.ipynb) をアップロードします。
2. GPU ランタイム（`G4` / `A100` / `L4`）を選択し、セルを上から順番に実行します。
3. 出力された `https://xxxx.gradio.live` の URL（および設定した管理パスワード）を OmniHub クライアントに貼り付けて接続します。

---

## コード署名ポリシー

[Windows コード署名ポリシー](../../CODE_SIGNING_POLICY.md)、
[Windows プライバシー通知およびアンインストール手順](../../PRIVACY.md)、
[Windows ビルド・検証ガイド](../windows-build.md)を参照してください。

## セキュリティと認証

セキュリティモデルの全容および脆弱性報告の手順については [`SECURITY.md`](../../SECURITY.md) を参照してください。主なポイントは以下のとおりです：
- **認証付きパブリックエンドポイント**: *Wake & Deploy* は Gradio および ComfyUI 用の管理パスワードを生成します（ユーザー名は `omnihub`）。OpenAI / Anthropic 互換クライアントは、API ゲートウェイパネルから取得する専用の推論キーを使用します。
- **ローカル暗号化とアプリロック**: Windows では、`settings.json` 内の機密 API キーやトークンは **Windows DPAPI**（`dpapi:v1:`）で暗号化されます。オプションの**段階的アプリロック**はカスタムパスワードおよび **Windows Hello** に対応しており、アイドル時の自動ロックと HTTP `403` によるバックエンド保護を備えています。
- **画面共有時のプライバシーマスク**: 録画やスクリーンショット撮影の前にマスクトグルを有効にすることで、アカウントのメールアドレス、`*.gradio.live` / `*.trycloudflare.com` トンネルドメイン、ランタイムエンドポイント、およびゲートウェイキーを非表示にできます。
- **ヘッドレス Drive マウントに関する注意**: ヘッドレスでの Google Drive マウントでは、リモート VM 内の `rclone` 設定に OAuth リフレッシュトークンがコピーされます。信頼できるカスタムノードのみをインストールし、機密データは専用の Google アカウントに分離することを推奨します。
- **`app.py` のセルフホスティング**: ランタイムは両方のトンネル（ストリーミングおよび WebSocket を含む）を保護するために `nginx` と OpenSSL を使用します。`app.py` を直接起動する前に、Linux 環境へ両方をインストールしてください。

---

## 免責事項およびコンプライアンス

- **非公式の独立プロジェクト**: OmniHub は独立したコミュニティによるオープンソースプロジェクトであり、**Google LLC、Google Colab、MiniMax、Alibaba Group（Qwen）、その他いかなる上流プロバイダーとも提携、承認、または後援の関係にありません**。
- **利用規約の遵守**: ワンクリックのヘッドレス・ランタイムオーケストレーションでは、有料コンピュートユニットとともに [`google-colab-cli`](https://pypi.org/project/google-colab-cli/) を使用します。必ずご自身の Colab Pro / Pro+ / Google AI Ultra アカウントでのみ利用し、無料枠の濫用、暗号資産のマイニング、計算資源の再販は絶対に行わないでください。ブラウザ完結型の操作をご希望の場合は [`OmniHub_Server.ipynb`](../../OmniHub_Server.ipynb) をご利用ください。
- **モデルウェイトと上流ライセンス**: 本リポジトリは **モデルの重みデータや GPL ソースコードを一切配布していません**。モデルは実行時にユーザー自身が Hugging Face からダウンロードする仕組みであり、各モデル本来のライセンスが適用されます。ComfyUI はユーザー自身の VM 内で HTTP/WebSocket 経由の別プロセスとして動作し、**GPL-3.0** ライセンスの下で提供されています。

---

## 謝辞

- [DiffSynth-Studio](https://github.com/modelscope/DiffSynth-Studio)
- [ComfyUI](https://github.com/comfyanonymous/ComfyUI) & [ComfyUI-Manager](https://github.com/ltdrdata/ComfyUI-Manager)
- [MiniMax-H3](https://github.com/MiniMax-AI/MiniMax-H3)
- [Qwen](https://github.com/QwenLM) & [Unsloth](https://github.com/unslothai/unsloth)
- [llama.cpp](https://github.com/ggml-org/llama.cpp)
- [google-colab-cli](https://pypi.org/project/google-colab-cli/)

---

## コントリビューションとライセンス

- コントリビューションを歓迎します！Pull Request を作成する前に [`CONTRIBUTING.md`](../../CONTRIBUTING.md) および [`CODE_OF_CONDUCT.md`](../../CODE_OF_CONDUCT.md) をご一読ください。
- セキュリティに関する問題は [`SECURITY.md`](../../SECURITY.md) に従って非公開で報告してください。
- 本プロジェクトは [Apache License 2.0](../../LICENSE) の下でライセンスされています。帰属表示の詳細は [`NOTICE`](../../NOTICE) を参照してください。
- 公式サイト: [www.rockyloom.com](https://www.rockyloom.com) · X (Twitter): [@SuperWaLLEAI](https://x.com/SuperWaLLEAI)
