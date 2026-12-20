# OmniHub

[English](../../README.md) | [Deutsch](./README.de.md) | **Français** | [Español](./README.es.md) | [日本語](./README.ja.md) | [한국어](./README.ko.md) | [中文](./README.zh-CN.md)

[![Licence](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](../../LICENSE)
[![Plateformes](https://img.shields.io/badge/Platforms-Windows%20%7C%20Linux%20%7C%20macOS%20%7C%20iOS%20%7C%20Android-informational)](#démarrage-rapide)
[![Langues](https://img.shields.io/badge/i18n-7%20Languages-success)](#2-interface-en-7-langues)
[![Website](https://img.shields.io/badge/Website-rockyloom.com-0ea5e9)](https://www.rockyloom.com)
[![X](https://img.shields.io/badge/X-@SuperWaLLEAI-000000?logo=x&logoColor=white)](https://x.com/SuperWaLLEAI)

**OmniHub** est un studio d'IA multimodale open source et multiplateforme conçu pour **Windows, Linux, macOS, iOS / iPadOS et Android**, propulsé par les GPU cloud à haute VRAM de Google Colab et des flux de productivité locaux.

Optimisé nativement pour **Google Colab G4 (`NVIDIA RTX PRO 6000 Blackwell` · `96 Go` de VRAM + `176 Go` de RAM système)** ainsi que pour les environnements d'exécution `H100 / A100 / L4`, OmniHub réunit dans un espace de travail unique l'orchestration de GPU cloud en mode headless, la création multimodale image/vidéo/audio, l'archivage automatique **Google Flow**, les workflows **ComfyUI**, des carnets de recherche, un atelier de développement assisté par IA et une passerelle API double protocole OpenAI/Anthropic.

---

## Fonctionnalités principales

### 1. Clients natifs multiplateformes et espace de travail multifenêtre parallèle
- **Ordinateur (Windows / Linux / macOS)** : Windows et Linux s'appuient sur WebView2 + React 19 SPA avec repli sur PySide6 (Qt6) et un pipeline multimédia FFmpeg ; macOS est développé nativement avec SwiftUI + AppKit.
- **Mobile (iOS / iPadOS / Android)** : Clients natifs en SwiftUI pur (iOS) et Kotlin Jetpack Compose Material 3 (Android), dotés de passerelles de réveil Google OAuth natives sans Python, de la synchronisation en arrière-plan et de l'enregistrement automatique dans les albums (`Movies/OmniHub` et `Pictures/OmniHub`).
- **Onglets persistants à double niveau et fenêtres détachables** : Gardez plusieurs modules (Calcul et Modèles, Recherche et Notes, Studio Média, Développement IA, Tâches planifiées) et plusieurs projets multimédias ouverts simultanément sans rechargement. Détachez n'importe quel espace de travail ou projet dans sa propre fenêtre pour les configurations multi-écrans, avec une isolation stricte par `project_id` pour les tâches et téléchargements simultanés.
- **Télémétrie en temps réel et mise en veille automatique** : Graphiques fluides en direct pour la VRAM, la RAM et le disque cloud, suivi officiel du solde d'unités de calcul (CU) et du rythme de consommation, chien de garde de mise en veille automatique en cas d'inactivité et libération d'instance en un clic.

### 2. Interface en 7 langues
OmniHub intègre une internationalisation complète sur l'ensemble des 5 clients, des messages backend, des erreurs et des journaux d'exécution, s'appuyant sur une source de dictionnaire unifiée unique dans [`locales/`](../../locales) (`2 895` clés) :

- `en` (**English**) · `de` (**Deutsch**) · `fr` (**Français**) · `es` (**Español**) · `ja` (**日本語**) · `ko` (**한국어**) · `zh` (**中文**, par défaut)
- Changement de langue instantané depuis **3 accès persistants** : **Paramètres → Général → Langue**, la **barre d'état inférieure** et l'**écran de verrouillage** (accessible même lorsque l'application est verrouillée).
- Des outils d'audit et de synchronisation pour les développeurs via [`scripts/i18n_audit.py`](../../scripts/i18n_audit.py) (`--sync --check --strict`) garantissent l'absence de clés manquantes ou d'incohérences de variables.

### 3. Studio média et audio tout-en-un
- **Génération vidéo (`MiniMax-H3`, BF16 natif)** : Texte-vers-Vidéo+Audio, image-vers-vidéo depuis la première image (First-Frame I2V), transitions première/dernière image et Ref2VA (`24 FPS` + audio stéréo `32 kHz`), avec accélération G4 176 Go DDR5 à double dorsale en veille active.
- **Génération et retouche d'images (`Qwen-Image-2.1` et `Z-Image-Turbo`)** : Rendu typographique haute fidélité, édition multi-images en langage naturel et génération rapide en 8 étapes.
- **Studio audio** :
  - **Synthèse vocale** : **Gemini Speech** (sans GPU requis, contrôle naturel du ton et du rythme) et **Qwen3-TTS 1.7B** (modèle multilingue à poids ouverts).
  - **Clonage vocal zero-shot** : **Qwen3-TTS 1.7B** capable de cloner une voix à partir d'un extrait audio de référence de 3 à 15 s.
  - **Musique et fond sonore** : **ACE-Step 1.5 XL Turbo** générant des morceaux instrumentaux ou chantés en stéréo 48 kHz en 8 étapes.
  - **Effets sonores et vidéo-vers-audio** : **MMAudio (44.1 kHz)** pour la génération d'effets sonores par texte et le bruitage synchronisé image par image pour les vidéos muettes.
- **Catalogue de modèles et matrice de compatibilité GPU** : Parcourez et importez des modèles Hugging Face avec détection automatique de modalité et indicateurs de compatibilité VRAM par GPU.

### 4. Intégration transparente avec Google Flow
- Espace de travail **Google Flow** intégré directement dans le Studio Média avec hébergement natif persistant sous WebView2 et prise en charge des fenêtres autonomes détachables.
- **Mode Concentration** : Réduction en un clic de la barre supérieure à 3 niveaux en un bandeau compact de `28 px` afin de maximiser le canevas Flow.
- **Téléchargement automatique par case à cocher et archivage multithread** : Activez **Téléchargement automatique** (`[✓]`) pour détecter automatiquement les vidéos nouvellement générées, les vérifier par magic-bytes avec déduplication `SHA-256`, les télécharger via des requêtes HTTP `Range` à 4 threads (avec repli en flux unique et contrôle d'annulation) et les enregistrer directement dans votre bibliothèque.
- **Répertoires d'archivage par projet** : Configurez un dossier d'enregistrement personnalisé pour chaque projet média (par exemple en pointant vers le répertoire `clip/` de votre logiciel de montage vidéo local) afin que les fichiers arrivent directement au bon endroit sans copie manuelle.

### 5. Studio nodal ComfyUI et proxy d'outils open source
- Proxy inverse authentifié unifié (`/comfyui/`) et prise en charge du tunnel HTTPS Cloudflare avec persistance par liens symboliques Google Drive pour `custom_nodes`, `models` et `workflows`.
- Quatre packs de workflows sélectionnés prêts à l'emploi : **Wan2.2 14B**, **MiniMax-H3 Turbo**, **LTX-2.3 (22B)** et **HunyuanVideo 1.5 (1080P)**.
- Mise en cache rapide sur NVMe local avec sauvegarde asynchrone sur Drive, ainsi que la possibilité d'ajouter des outils web open source personnalisés (p. ex. Forge, GPT-SoVITS) dans l'espace de travail.

### 6. Recherche et notes
- Deux modes de carnets : **Google NotebookLM** intégré aux côtés d'un **carnet de recherche local multisource OmniHub** avec gestion des sources, productions Studio structurées (cartes mentales, fiches mémo, quiz, diapositives) et persistance locale.

### 7. Atelier de développement IA et passerelle API double protocole
- **Qwen3.8-27B** (`UD-Q4_K_M` + décodage spéculatif MTP / `BF16`) offrant jusqu'à `256K` de contexte et une analyse visuelle multimodale.
- Passerelle intégrée compatible **OpenAI (`/v1/chat/completions`)** et **Anthropic (`/v1/messages`)**, complétée par une passerelle locale fixe (`127.0.0.1:18090`) pour une intégration directe avec **Claude Code**, **Cursor** et les workflows d'agents.
- Atelier de développement IA intégré prenant en charge les sessions en streaming de **Claude Code** et le mode web intégré **Google AI Studio** avec files d'approbation simultanées.

### 8. Tâches planifiées et centre de scrutation
- Vagues automatisées de scrutation de disponibilité GPU, déclencheurs de tâches planifiées, alertes de notification Gmail et notifications de bureau.

---

## Démarrage rapide

### Configuration requise
- **Windows** : Windows 10 (1903+) ou Windows 11 (x64)
- **Linux** : Distribution de bureau 64 bits moderne (Ubuntu 22.04+, Debian 12+, Fedora, Arch) avec Python 3.10+ et FFmpeg
- **macOS** : macOS 13.0 (Ventura) ou version ultérieure (Apple Silicon recommandé)
- **iOS / iPadOS** : iOS 16.0 ou version ultérieure (compilation avec Xcode ou installation manuelle d'un `.ipa`)
- **Android** : Android 8.0 (API 26) ou version ultérieure (`.apk` ou compilation depuis les sources avec JDK 17+ et Android SDK)
- **Compte cloud** : Un compte Google disposant d'unités de calcul **Google Colab Pro / Pro+ / Google AI Ultra** (les utilisateurs de l'offre gratuite doivent exécuter [`OmniHub_Server.ipynb`](../../OmniHub_Server.ipynb) directement dans le navigateur).

### Client Windows

**Option 1 : Archive ZIP portable précompilée (Recommandée)**
1. Téléchargez `OmniHub-Windows-x64.zip` depuis [GitHub Releases](https://github.com/superwallex/OmniHub/releases) (ou les artefacts GitHub Actions).
2. Extrayez l'archive et lancez `OmniHub\OmniHub.exe` (inclut l'environnement Python, Qt6, FFmpeg et les composants passerelle).
3. Vérifiez l'archive ZIP avec la somme de contrôle SHA-256 publiée avant de l'exécuter. Si Windows affiche un avertissement et que vous avez un doute, arrêtez et compilez depuis les sources. Consultez notre [politique de signature de code](../../CODE_SIGNING_POLICY.md).
   > *Note* : Les binaires Windows précompilés sont générés de manière transparente via GitHub Actions sans certificat de signature commercial. Certains antivirus peuvent déclencher un faux positif heuristique sur les paquets PyInstaller non signés (ex. `Python.NetLoader`). Vous pouvez vérifier l'intégrité via `SHA256SUMS.txt` sur la page Releases ou lancer l'application depuis les sources.

**Option 2 : Compiler localement depuis les sources**
```bat
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
windows_app\build_windows_app.bat
```
Ou avec PowerShell :
```powershell
powershell -ExecutionPolicy Bypass -File .\windows_app\build_windows_app.ps1
```

**Option 3 : Compilation croisée de l'EXE Windows depuis macOS** (nécessite `brew install mingw-w64`) :
```bash
python3 windows_app/build_windows_from_mac.py
```

**Option 4 : Exécuter depuis les sources / mode développement**
```bash
python -m venv .venv
# Windows:       .venv\Scripts\activate
# Linux / macOS: source .venv/bin/activate
pip install -r windows_app/requirements-windows.txt
python windows_app/omnihub_win.py
```

### Client Linux
```bash
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
./run_linux.sh
```
Les paramètres sont enregistrés dans `~/.config/OmniHub/settings.json` ; les médias générés sont enregistrés par défaut dans `~/Videos/OmniHub`. Les variables d'environnement de proxy (`HTTP_PROXY` / `HTTPS_PROXY`) et les proxys GNOME `gsettings` sont détectés automatiquement.

### Client macOS
Nécessite les outils en ligne de commande Xcode (`xcode-select --install`) :
```bash
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
bash macos_app/build_macos_app.sh
open OmniHub.app
```
Pour les paquets `.app` précompilés non signés bloqués par Gatekeeper :
```bash
xattr -cr /Applications/OmniHub.app
```

### Client iOS / iPadOS
Les sources se trouvent dans [`ios_app/`](../../ios_app). Les compilations utilisent des répertoires isolés ignorés par Git et ne valident jamais d'identifiants de signature :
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

### Client Android
Les sources se trouvent dans [`android_app/`](../../android_app) :
- Téléchargez **`OmniHub-Android.apk`** depuis [GitHub Releases](https://github.com/superwallex/OmniHub/releases), ou compilez-le localement avec JDK 17+ et Android SDK :
```bash
bash android_app/build_android_apk.sh
bash android_app/install_release_android.sh   # build & install via ADB
```

### Interface web officielle de Google Colab (Offre gratuite / Navigateur)
1. Ouvrez [Google Colab](https://colab.research.google.com/) et importez [`OmniHub_Server.ipynb`](../../OmniHub_Server.ipynb).
2. Sélectionnez un environnement d'exécution GPU (`G4` / `A100` / `L4`) et exécutez les cellules dans l'ordre.
3. Collez l'URL `https://xxxx.gradio.live` obtenue (ainsi que le mot de passe de gestion que vous avez saisi) dans le client OmniHub pour vous connecter.

---

## Politique de signature de code

Consultez la [politique de signature de code Windows](../../CODE_SIGNING_POLICY.md),
l'[avis de confidentialité Windows et les instructions de désinstallation](../../PRIVACY.md)
ainsi que le [guide de build et de vérification Windows](../windows-build.md).

## Sécurité et authentification

Consultez [`SECURITY.md`](../../SECURITY.md) pour le modèle de sécurité complet et les instructions de signalement de vulnérabilités. Points clés :
- **Points de terminaison publics authentifiés** : *Wake & Deploy* génère un mot de passe de gestion pour Gradio et ComfyUI (nom d'utilisateur `omnihub`). Les clients compatibles OpenAI/Anthropic utilisent une clé d'inférence distincte issue du panneau de la passerelle API.
- **Chiffrement local et verrouillage d'application** : Sous Windows, les clés API et jetons sensibles dans `settings.json` sont chiffrés via **Windows DPAPI** (`dpapi:v1:`). Le **verrouillage progressif de l'application** (optionnel) prend en charge un mot de passe personnalisé et/ou **Windows Hello** avec verrouillage automatique en cas d'inactivité et protection backend HTTP `403`.
- **Masquage de confidentialité lors du partage d'écran** : Activez l'option de masquage avant d'enregistrer ou de faire des captures d'écran pour cacher les adresses e-mail de compte, les domaines de tunnel `*.gradio.live` / `*.trycloudflare.com`, les points de terminaison d'exécution et les clés de passerelle.
- **Précaution pour le montage Drive headless** : Le montage Google Drive en mode headless copie un jeton d'actualisation OAuth dans la configuration `rclone` de la VM distante. N'installez que des nœuds personnalisés de confiance et envisagez d'isoler vos données sensibles dans un compte Google distinct.
- **Auto-hébergement de `app.py`** : L'environnement d'exécution utilise `nginx` et OpenSSL pour sécuriser les deux tunnels (y compris le streaming et les WebSockets). Installez ces deux outils dans votre environnement Linux avant de lancer `app.py` directement.

---

## Avertissement et conformité

- **Projet indépendant non officiel** : OmniHub est un projet open source communautaire indépendant et n'est **ni affilié à, ni approuvé par, ni sponsorisé par Google LLC, Google Colab, MiniMax, Alibaba Group (Qwen) ou tout autre fournisseur en amont**.
- **Conditions d'utilisation** : L'orchestration d'environnement d'exécution headless en un clic utilise [`google-colab-cli`](https://pypi.org/project/google-colab-cli/) avec des unités de calcul payantes. Utilisez-la uniquement avec votre propre compte Colab Pro / Pro+ / Google AI Ultra et n'abusez jamais des offres gratuites, ne minez pas de cryptomonnaie et ne revendez pas de puissance de calcul. Si vous préférez une utilisation 100 % dans le navigateur, utilisez [`OmniHub_Server.ipynb`](../../OmniHub_Server.ipynb).
- **Poids des modèles et licences en amont** : Ce dépôt **ne distribue ni poids de modèles ni code source GPL**. Les modèles sont téléchargés par les utilisateurs à l'exécution depuis Hugging Face et restent soumis à leurs licences d'origine. ComfyUI s'exécute en tant que processus distinct via HTTP/WebSocket à l'intérieur de votre propre VM et est distribué sous licence **GPL-3.0**.

---

## Remerciements

- [DiffSynth-Studio](https://github.com/modelscope/DiffSynth-Studio)
- [ComfyUI](https://github.com/comfyanonymous/ComfyUI) & [ComfyUI-Manager](https://github.com/ltdrdata/ComfyUI-Manager)
- [MiniMax-H3](https://github.com/MiniMax-AI/MiniMax-H3)
- [Qwen](https://github.com/QwenLM) & [Unsloth](https://github.com/unslothai/unsloth)
- [llama.cpp](https://github.com/ggml-org/llama.cpp)
- [google-colab-cli](https://pypi.org/project/google-colab-cli/)

---

## Contribution et licence

- Les contributions sont les bienvenues ! Veuillez lire [`CONTRIBUTING.md`](../../CONTRIBUTING.md) et [`CODE_OF_CONDUCT.md`](../../CODE_OF_CONDUCT.md) avant d'ouvrir une pull request.
- Les problèmes de sécurité doivent être signalés en privé conformément à [`SECURITY.md`](../../SECURITY.md).
- Distribué sous licence [Apache License 2.0](../../LICENSE). Consultez [`NOTICE`](../../NOTICE) pour les mentions d'attribution.
- Site web : [www.rockyloom.com](https://www.rockyloom.com) · X (Twitter) : [@SuperWaLLEAI](https://x.com/SuperWaLLEAI)
