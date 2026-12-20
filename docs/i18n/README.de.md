# OmniHub

[English](../../README.md) | **Deutsch** | [Français](./README.fr.md) | [Español](./README.es.md) | [日本語](./README.ja.md) | [한국어](./README.ko.md) | [中文](./README.zh-CN.md)

[![Lizenz](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](../../LICENSE)
[![Plattformen](https://img.shields.io/badge/Platforms-Windows%20%7C%20Linux%20%7C%20macOS%20%7C%20iOS%20%7C%20Android-informational)](#schnellstart)
[![Sprachen](https://img.shields.io/badge/i18n-7%20Sprachen-success)](#2-interface-in-7-sprachen)
[![Website](https://img.shields.io/badge/Website-rockyloom.com-0ea5e9)](https://www.rockyloom.com)
[![X](https://img.shields.io/badge/X-@SuperWaLLEAI-000000?logo=x&logoColor=white)](https://x.com/SuperWaLLEAI)

**OmniHub** ist ein plattformübergreifendes Open-Source-Studio für multimodale KI, entwickelt für **Windows, Linux, macOS, iOS / iPadOS und Android**, angetrieben von Google Colab Cloud-GPUs mit großem VRAM sowie lokalen Produktivitäts-Workflows.

Direkt einsatzbereit optimiert für **Google Colab G4 (`NVIDIA RTX PRO 6000 Blackwell` · `96 GB` VRAM + `176 GB` System-RAM)** sowie `H100 / A100 / L4`-Laufzeitumgebungen, vereint OmniHub Headless-Cloud-GPU-Orchestrierung, multimodale Bild-, Video- und Audiogenerierung, automatische **Google Flow**-Archivierung, **ComfyUI**-Workflows, Forschungs-Notebooks, eine KI-Programmier-Workbench und ein Dual-Protokoll-API-Gateway für OpenAI/Anthropic in einem einzigen Arbeitsbereich.

---

## Kernfunktionen

### 1. Plattformübergreifende native Clients + paralleler Multi-Window-Arbeitsbereich
- **Desktop (Windows / Linux / macOS)**: Windows und Linux laufen auf WebView2 + React 19 SPA mit PySide6 (Qt6)-Fallback und einer FFmpeg-Multimedia-Pipeline; macOS ist nativ mit SwiftUI + AppKit umgesetzt.
- **Mobil (iOS / iPadOS / Android)**: Reine SwiftUI- (iOS) und Kotlin-Jetpack-Compose-Material-3-Clients (Android) mit Python-freien, nativen Google-OAuth-Wake-Bridges, Hintergrundsynchronisierung und automatischem Speichern im Album (`Movies/OmniHub` & `Pictures/OmniHub`).
- **Zweischichtige persistente Tabs & Pop-out-Fenster**: Halten Sie mehrere Module (Compute & Modelle, Forschung & Notizen, Media Studio, KI-Programmierung, Geplante Aufgaben) sowie mehrere Medienprojekte gleichzeitig ohne Neuladen geöffnet. Lösen Sie jeden Arbeitsbereich oder jedes Projekt für Multi-Monitor-Workflows in ein eigenes Fenster heraus – mit strikter `project_id`-Isolation für parallele Jobs und Downloads.
- **Echtzeit-Telemetrie & Auto-Sleep**: Flüssige Live-Diagramme für Cloud-VRAM / RAM / Speicherplatz, Überwachung des offiziellen Compute-Unit-Guthabens (CU) und der Verbrauchsrate sowie ein Leerlauf-Auto-Sleep-Watchdog und Instanzfreigabe mit einem Klick.

### 2. Interface in 7 Sprachen
OmniHub bietet eine durchgängige Full-Stack-Internationalisierung über alle 5 Clients, Backend-Meldungen, Fehlermeldungen und Laufzeitprotokolle hinweg – gestützt auf ein einheitliches Wörterbuch in [`locales/`](../../locales) (`2,895` Keys):

- `en` (**English**) · `de` (**Deutsch**) · `fr` (**Français**) · `es` (**Español**) · `ja` (**日本語**) · `ko` (**한국어**) · `zh` (**中文**, Standard)
- Sofortiger Sprachwechsel über **3 dauerhaft verfügbare Einstiegspunkte**: **Einstellungen → Allgemein → Sprache** (Settings → General → Language), die **untere Statusleiste** und den **Sperrbildschirm** (auch im gesperrten Zustand zugänglich).
- Entwickler-Audit- und Synchronisierungswerkzeug via [`scripts/i18n_audit.py`](../../scripts/i18n_audit.py) (`--sync --check --strict`) garantiert null fehlende Keys oder Platzhalter-Abweichungen.

### 3. All-in-One Media & Audio Studio
- **Videogenerierung (`MiniMax-H3`, nativ BF16)**: Text-zu-Video+Audio, First-Frame-I2V, First/Last-Frame-Übergänge und Ref2VA (`24 FPS` + `32 kHz` Stereo-Audio), mit Dual-Backbone-Hot-Standby-Beschleunigung über 176 GB DDR5 auf G4.
- **Bildgenerierung & -bearbeitung (`Qwen-Image-2.1` & `Z-Image-Turbo`)**: Detailgetreues Typografie-Rendering, natürlichsprachliche Bearbeitung mehrerer Bilder und schnelle 8-Schritt-Generierung.
- **Audio Studio**:
  - **Sprachsynthese**: **Gemini Speech** (keine GPU erforderlich, natürliche Steuerung von Tonfall und Tempo) und **Qwen3-TTS 1.7B** (mehrsprachige Sprachsynthese mit offenen Gewichten).
  - **Zero-Shot Voice Cloning**: **Qwen3-TTS 1.7B** klont Stimmen anhand eines 3–15 Sekunden langen Referenz-Audioclips.
  - **Musik & Hintergrundmusik**: **ACE-Step 1.5 XL Turbo** erzeugt 48-kHz-Stereo-Instrumentals oder Songs in 8 Schritten.
  - **Soundeffekte & Video-to-Audio**: **MMAudio (44.1 kHz)** für Text-zu-SFX sowie bildgenau synchronisierte Foley-Geräusche für stumme Videos.
- **Kuratierter Model Hub & GPU-Fit-Matrix**: Durchsuchen und importieren Sie Hugging-Face-Modelle mit automatischer Modalitätserkennung und VRAM-Kompatibilitätsanzeige pro GPU.

### 4. Nahtlose Integration von Google Flow
- Direkt in Media Studio eingebetteter **Google Flow**-Arbeitsbereich mit persistentem nativem WebView2-Hosting und Unterstützung für eigenständige Pop-out-Fenster.
- **Fokusmodus**: Einklappen der dreistufigen oberen Leiste mit einem Klick in einen kompakten `28 px`-Streifen, um die Flow-Arbeitsfläche zu maximieren.
- **Checkbox-Auto-Download & Multi-Thread-Archivierung**: Aktivieren Sie **Auto-Download** (`[✓]`), um neu generierte Videos automatisch zu erkennen, mittels Magic-Bytes & `SHA-256`-Deduplizierung zu prüfen, über 4-Thread-HTTP-`Range`-Anfragen herunterzuladen (mit Single-Stream-Fallback und Abbruchsteuerung) und direkt in Ihrer Mediathek zu registrieren.
- **Projektbezogene Archivverzeichnisse**: Legen Sie pro Medienprojekt einen eigenen Speicherordner fest (z. B. passend zum `clip/`-Verzeichnis Ihres lokalen Videoschnittprogramms), sodass Dateien ohne manuelles Kopieren direkt am gewünschten Ort landen.

### 5. ComfyUI Node Studio & Proxy für Open-Source-Tools
- Einheitlicher authentifizierter Reverse-Proxy (`/comfyui/`) und Cloudflare-HTTPS-Tunnel-Unterstützung mit Google-Drive-Symlink-Persistenz für `custom_nodes`, `models` und `workflows`.
- Vier kuratierte, sofort startbereite Workflow-Pakete: **Wan2.2 14B**, **MiniMax-H3 Turbo**, **LTX-2.3 (22B)** und **HunyuanVideo 1.5 (1080P)**.
- Schnelles lokales NVMe-Staging mit asynchronem Drive-Backup sowie Unterstützung für das Hinzufügen eigener Open-Source-Webtools (z. B. Forge, GPT-SoVITS) im Arbeitsbereich.

### 6. Forschung & Notizen
- Dualer Notebook-Modus: Eingebettetes **Google NotebookLM** neben einem integrierten **lokalen Multi-Source-Forschungs-Notebook von OmniHub** mit Quellenverwaltung, strukturierten Studio-Ausgaben (Mindmaps, Lernkarten, Quizze, Folien) und lokaler Persistenz.

### 7. KI-Programmier-Workbench & Dual-Protokoll-API-Gateway
- **Qwen3.8-27B** (`UD-Q4_K_M` + spekulatives MTP-Decoding / `BF16`) mit bis zu `256K` Kontext und multimodaler Bildanalyse.
- Integriertes **OpenAI (`/v1/chat/completions`)**- und **Anthropic (`/v1/messages`)**-kompatibles Gateway sowie ein festes lokales Gateway (`127.0.0.1:18090`) für die direkte Anbindung an **Claude Code**, **Cursor** und Agent-Workflows.
- Integrierte KI-Programmier-Workbench mit Unterstützung für **Claude Code**-Streaming-Sitzungen und eingebettetem **Google AI Studio**-Webmodus samt parallelen Freigabewarteschlangen.

### 8. Geplante Aufgaben & Polling-Center
- Automatisierte Abfragewellen für die GPU-Verfügbarkeit, zeitgesteuerte Aufgabenauslöser, Gmail-Benachrichtigungen und Desktop-Benachrichtigungen.

---

## Schnellstart

### Systemanforderungen
- **Windows**: Windows 10 (1903+) oder Windows 11 (x64)
- **Linux**: Moderne 64-Bit-Desktop-Distribution (Ubuntu 22.04+, Debian 12+, Fedora, Arch) mit Python 3.10+ und FFmpeg
- **macOS**: macOS 13.0 (Ventura) oder neuer (Apple Silicon empfohlen)
- **iOS / iPadOS**: iOS 16.0 oder neuer (Build mit Xcode oder Sideload von `.ipa`)
- **Android**: Android 8.0 (API 26) oder neuer (`.apk` oder Build aus dem Quellcode mit JDK 17+ & Android SDK)
- **Cloud-Konto**: Ein Google-Konto mit **Google Colab Pro / Pro+ / Google AI Ultra** Compute Units (Nutzer der kostenlosen Stufe sollten [`OmniHub_Server.ipynb`](../../OmniHub_Server.ipynb) direkt im Browser ausführen).

### Windows-Client

**Option 1: Vorkompilierte portable ZIP-Datei (Empfohlen)**
1. Laden Sie `OmniHub-Windows-x64.zip` von [GitHub Releases](https://github.com/superwallex/OmniHub/releases) (oder aus den GitHub-Actions-Artefakten) herunter.
2. Entpacken Sie das Archiv und starten Sie `OmniHub\OmniHub.exe` (enthält Python-Laufzeitumgebung, Qt6, FFmpeg und Bridge-Komponenten).
3. Prüfen Sie vor dem Ausführen die ZIP-Datei anhand der veröffentlichten SHA-256-Prüfsumme. Wenn Windows eine Warnung anzeigt und Sie unsicher sind, stoppen Sie und bauen Sie aus dem Quellcode. Siehe unsere [Code-Signing-Richtlinie](../../CODE_SIGNING_POLICY.md).
   > *Hinweis*: Die vorkompilierten Windows-Binärdateien werden transparent über GitHub Actions ohne kommerzielles Code-Signing-Zertifikat erstellt. Einige Antivirenprogramme können bei unsignierten PyInstaller-Paketen heuristische Fehlalarme auslösen (z. B. `Python.NetLoader`). Sie können die Integrität anhand der `SHA256SUMS.txt` auf der Releases-Seite prüfen oder aus dem Quellcode starten.

**Option 2: Lokal aus dem Quellcode kompilieren**
```bat
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
windows_app\build_windows_app.bat
```
Oder mit PowerShell:
```powershell
powershell -ExecutionPolicy Bypass -File .\windows_app\build_windows_app.ps1
```

**Option 3: Cross-Pack-Windows-EXE unter macOS erstellen** (erfordert `brew install mingw-w64`):
```bash
python3 windows_app/build_windows_from_mac.py
```

**Option 4: Im Quellcode-/Entwicklermodus ausführen**
```bash
python -m venv .venv
# Windows:       .venv\Scripts\activate
# Linux / macOS: source .venv/bin/activate
pip install -r windows_app/requirements-windows.txt
python windows_app/omnihub_win.py
```

### Linux-Client
```bash
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
./run_linux.sh
```
Einstellungen werden unter `~/.config/OmniHub/settings.json` gespeichert; generierte Medien landen standardmäßig in `~/Videos/OmniHub`. Proxy-Umgebungsvariablen (`HTTP_PROXY` / `HTTPS_PROXY`) und GNOME-`gsettings`-Proxys werden automatisch erkannt.

### macOS-Client
Erfordert die Xcode Command Line Tools (`xcode-select --install`):
```bash
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
bash macos_app/build_macos_app.sh
open OmniHub.app
```
Für nicht signierte, vorkompilierte `.app`-Bundles, die von Gatekeeper blockiert werden:
```bash
xattr -cr /Applications/OmniHub.app
```

### iOS- / iPadOS-Client
Der Quellcode befindet sich in [`ios_app/`](../../ios_app). Builds verwenden isolierte, von Git ignorierte Verzeichnisse und committen niemals Signatur-Zugangsdaten:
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

### Android-Client
Der Quellcode befindet sich in [`android_app/`](../../android_app):
- Laden Sie **`OmniHub-Android.apk`** über [GitHub Releases](https://github.com/superwallex/OmniHub/releases) herunter oder erstellen Sie das Paket lokal mit JDK 17+ & Android SDK:
```bash
bash android_app/build_android_apk.sh
bash android_app/install_release_android.sh   # build & install via ADB
```

### Offizielle Google Colab Web-UI (Kostenlose Stufe / Browser)
1. Öffnen Sie [Google Colab](https://colab.research.google.com/) und laden Sie [`OmniHub_Server.ipynb`](../../OmniHub_Server.ipynb) hoch.
2. Wählen Sie eine GPU-Laufzeitumgebung (`G4` / `A100` / `L4`) aus und führen Sie die Zellen der Reihe nach aus.
3. Fügen Sie die erzeugte URL `https://xxxx.gradio.live` (zusammen mit dem von Ihnen festgelegten Verwaltungs-Passwort) zur Verbindung in den OmniHub-Client ein.

---

## Code-Signing-Richtlinie

Siehe die [Windows-Code-Signing-Richtlinie](../../CODE_SIGNING_POLICY.md),
den [Windows-Datenschutzhinweis und Deinstallationsleitfaden](../../PRIVACY.md)
sowie die [Anleitung zu Windows-Build und Verifizierung](../windows-build.md).

## Sicherheit & Authentifizierung

Vollständige Informationen zum Sicherheitsmodell und zur Meldung von Sicherheitslücken finden Sie in [`SECURITY.md`](../../SECURITY.md). Zentrale Merkmale:
- **Authentifizierte öffentliche Endpunkte**: *Wake & Deploy* generiert ein Verwaltungs-Passwort für Gradio und ComfyUI (Benutzername `omnihub`). OpenAI-/Anthropic-kompatible Clients verwenden einen separaten Inferenz-Schlüssel aus dem API-Gateway-Panel.
- **Lokale Verschlüsselung & App-Sperre**: Unter Windows werden sensible API-Schlüssel und Token in `settings.json` per **Windows DPAPI** (`dpapi:v1:`) verschlüsselt. Die optionale **progressive App-Sperre** unterstützt ein benutzerdefiniertes Passwort und/oder **Windows Hello** inklusive automatischer Leerlauf-Sperre und HTTP-`403`-Backend-Schutz.
- **Privatsphäre-Maskierung bei Bildschirmfreigabe**: Aktivieren Sie vor Aufnahmen oder Screenshots den Maskierungsschalter, um Konto-E-Mails, `*.gradio.live`- / `*.trycloudflare.com`-Tunneldomains, Laufzeit-Endpunkte und Gateway-Schlüssel auszublenden.
- **Hinweis zum Headless-Drive-Mount**: Das Headless-Einbinden von Google Drive kopiert ein OAuth-Refresh-Token in die `rclone`-Konfiguration der entfernten VM. Installieren Sie ausschließlich vertrauenswürdige Custom Nodes und erwägen Sie, sensible Daten in einem separaten Google-Konto zu isolieren.
- **Self-Hosting von `app.py`**: Die Laufzeitumgebung nutzt `nginx` und OpenSSL zur Absicherung beider Tunnel (einschließlich Streaming und WebSockets). Installieren Sie beide Pakete in Ihrer Linux-Umgebung, bevor Sie `app.py` direkt starten.

---

## Haftungsausschluss & Compliance

- **Inoffizielles unabhängiges Projekt**: OmniHub ist ein unabhängiges Open-Source-Community-Projekt und steht in **keiner Verbindung zu Google LLC, Google Colab, MiniMax, Alibaba Group (Qwen) oder anderen Upstream-Anbietern und wird von diesen weder unterstützt noch gesponsert**.
- **Nutzungsbedingungen**: Die Headless-Laufzeit-Orchestrierung mit einem Klick nutzt [`google-colab-cli`](https://pypi.org/project/google-colab-cli/) mit kostenpflichtigen Compute Units. Verwenden Sie die Funktion ausschließlich mit Ihrem eigenen Colab Pro / Pro+ / Google AI Ultra Konto und missbrauchen Sie niemals kostenlose Kontingente, schürfen Sie keine Kryptowährungen und verkaufen Sie keine Rechenleistung weiter. Wenn Sie eine 100 % browserbasierte Nutzung bevorzugen, verwenden Sie [`OmniHub_Server.ipynb`](../../OmniHub_Server.ipynb).
- **Modellgewichte & Upstream-Lizenzen**: Dieses Repository **verteilt weder Modellgewichte noch GPL-Quellcode**. Modelle werden von den Nutzern zur Laufzeit von Hugging Face heruntergeladen und unterliegen weiterhin ihren jeweiligen Originallizenzen. ComfyUI läuft als separater Prozess über HTTP/WebSocket innerhalb Ihrer eigenen VM und steht unter der **GPL-3.0**-Lizenz.

---

## Danksagungen

- [DiffSynth-Studio](https://github.com/modelscope/DiffSynth-Studio)
- [ComfyUI](https://github.com/comfyanonymous/ComfyUI) & [ComfyUI-Manager](https://github.com/ltdrdata/ComfyUI-Manager)
- [MiniMax-H3](https://github.com/MiniMax-AI/MiniMax-H3)
- [Qwen](https://github.com/QwenLM) & [Unsloth](https://github.com/unslothai/unsloth)
- [llama.cpp](https://github.com/ggml-org/llama.cpp)
- [google-colab-cli](https://pypi.org/project/google-colab-cli/)

---

## Mitwirken & Lizenz

- Beiträge sind herzlich willkommen! Bitte lesen Sie vor dem Öffnen eines Pull Requests [`CONTRIBUTING.md`](../../CONTRIBUTING.md) und [`CODE_OF_CONDUCT.md`](../../CODE_OF_CONDUCT.md).
- Sicherheitslücken sollten vertraulich gemäß [`SECURITY.md`](../../SECURITY.md) gemeldet werden.
- Lizenziert unter der [Apache License 2.0](../../LICENSE). Details zur Namensnennung finden Sie in [`NOTICE`](../../NOTICE).
- Website: [www.rockyloom.com](https://www.rockyloom.com) · X (Twitter): [@SuperWaLLEAI](https://x.com/SuperWaLLEAI)
