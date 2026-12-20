# OmniHub

[English](../../README.md) | [Deutsch](./README.de.md) | [Français](./README.fr.md) | **Español** | [日本語](./README.ja.md) | [한국어](./README.ko.md) | [中文](./README.zh-CN.md)

[![Licencia](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](../../LICENSE)
[![Plataformas](https://img.shields.io/badge/Platforms-Windows%20%7C%20Linux%20%7C%20macOS%20%7C%20iOS%20%7C%20Android-informational)](#inicio-rápido)
[![Idiomas](https://img.shields.io/badge/i18n-7%20Languages-success)](#2-interfaz-en-7-idiomas)
[![Website](https://img.shields.io/badge/Website-rockyloom.com-0ea5e9)](https://www.rockyloom.com)
[![X](https://img.shields.io/badge/X-@SuperWaLLEAI-000000?logo=x&logoColor=white)](https://x.com/SuperWaLLEAI)

**OmniHub** es un estudio de IA multimodal multiplataforma y de código abierto diseñado para **Windows, Linux, macOS, iOS / iPadOS y Android**, impulsado por GPUs en la nube de alta VRAM de Google Colab y flujos de trabajo de productividad locales.

Optimizado de serie para **Google Colab G4 (`NVIDIA RTX PRO 6000 Blackwell` · `96 GB` de VRAM + `176 GB` de RAM del sistema)**, así como para entornos de ejecución `H100 / A100 / L4`, OmniHub unifica la orquestación de GPUs en la nube sin interfaz gráfica (*headless*), la creación multimodal de imagen/vídeo/audio, el archivado automático de **Google Flow**, flujos de trabajo de **ComfyUI**, cuadernos de investigación, un entorno de programación con IA y una pasarela API de protocolo dual compatible con OpenAI y Anthropic dentro de un único espacio de trabajo.

---

## Capacidades principales

### 1. Clientes nativos multiplataforma y espacio de trabajo multiventana en paralelo
- **Escritorio (Windows / Linux / macOS)**: Windows y Linux funcionan sobre WebView2 + SPA en React 19 con respaldo en PySide6 (Qt6) y canalización multimedia FFmpeg; macOS está desarrollado de forma nativa con SwiftUI + AppKit.
- **Móvil (iOS / iPadOS / Android)**: Clientes nativos puros en SwiftUI (iOS) y Kotlin Jetpack Compose Material 3 (Android), con puentes nativos de activación mediante Google OAuth sin necesidad de Python, sincronización en segundo plano y guardado automático en álbumes (`Movies/OmniHub` y `Pictures/OmniHub`).
- **Pestañas persistentes de doble capa y ventanas desacoplables**: Mantén abiertos simultáneamente múltiples módulos (Cómputo y Modelos, Investigación y Notas, Estudio Multimedia, Programación con IA, Tareas Programadas) y varios proyectos multimedia sin recargas. Desacopla cualquier espacio de trabajo o proyecto en su propia ventana para flujos de trabajo multimonitor, con aislamiento estricto por `project_id` para tareas y descargas concurrentes.
- **Telemetría en tiempo real y reposo automático**: Gráficos fluidos en vivo para VRAM / RAM / disco en la nube, seguimiento del saldo oficial de Unidades de Cómputo (CU) y tasa de consumo, además de un supervisor de suspensión automática por inactividad (*auto-sleep*) y liberación de instancia en un clic.

### 2. Interfaz en 7 idiomas
OmniHub incluye internacionalización integral (*full-stack*) en los 5 clientes, mensajes del servidor, errores y registros de ejecución, respaldada por una única fuente unificada de diccionarios en [`locales/`](../../locales) (`2,895` claves):

- `en` (**English**) · `de` (**Deutsch**) · `fr` (**Français**) · `es` (**Español**) · `ja` (**日本語**) · `ko` (**한국어**) · `zh` (**中文**, predeterminado)
- Cambio de idioma instantáneo desde **3 accesos permanentes**: **Ajustes → General → Idioma**, la **barra de estado inferior** y la **pantalla de bloqueo** (accesible incluso con la aplicación bloqueada).
- Herramientas de auditoría y sincronización para desarrolladores mediante [`scripts/i18n_audit.py`](../../scripts/i18n_audit.py) (`--sync --check --strict`) que garantizan cero claves faltantes o discrepancias de marcadores de posición.

### 3. Estudio todo en uno de multimedia y audio
- **Generación de vídeo (`MiniMax-H3`, BF16 nativo)**: Texto a vídeo y audio, imagen a vídeo desde primer fotograma (I2V), transiciones entre primer y último fotograma y Ref2VA (`24 FPS` + audio estéreo de `32 kHz`), con aceleración mediante doble arquitectura principal en espera activa (*hot-standby*) sobre los 176 GB DDR5 de G4.
- **Generación y edición de imágenes (`Qwen-Image-2.1` y `Z-Image-Turbo`)**: Renderizado tipográfico de alta fidelidad, edición multiimagen mediante lenguaje natural y generación rápida en 8 pasos.
- **Estudio de audio**:
  - **Síntesis de voz**: **Gemini Speech** (sin necesidad de GPU, con control natural de tono y ritmo) y **Qwen3-TTS 1.7B** (síntesis de voz multilingüe de pesos abiertos).
  - **Clonación de voz *zero-shot***: **Qwen3-TTS 1.7B** clona voces a partir de un clip de audio de referencia de 3–15 s.
  - **Música y música de fondo (BGM)**: **ACE-Step 1.5 XL Turbo** genera piezas instrumentales o canciones en estéreo de 48 kHz en 8 pasos.
  - **Efectos de sonido y vídeo a audio**: **MMAudio (44.1 kHz)** para generación de efectos de sonido (SFX) desde texto y *foley* sincronizado por fotogramas para vídeos mudos.
- **Centro de modelos seleccionados y matriz de compatibilidad GPU**: Explora e importa modelos de Hugging Face con detección automática de modalidad e indicadores de compatibilidad de VRAM por GPU.

### 4. Integración fluida con Google Flow
- Espacio de trabajo de **Google Flow** integrado directamente dentro del Estudio Multimedia con alojamiento nativo persistente en WebView2 y soporte para ventana independiente desacoplada.
- **Modo Enfoque**: Colapsa con un clic la barra superior de 3 niveles en una franja compacta de `28 px` para maximizar el lienzo de Flow.
- **Descarga automática por casilla y archivado multihilo**: Activa **Descarga automática** (`[✓]`) para detectar automáticamente los vídeos recién generados, verificarlos mediante *magic bytes* y deduplicación `SHA-256`, descargarlos mediante peticiones HTTP `Range` en 4 hilos (con respaldo de flujo único y control de cancelación) y registrarlos directamente en tu biblioteca.
- **Directorios de archivo por proyecto**: Configura una carpeta de guardado personalizada para cada proyecto multimedia (por ejemplo, coincidiendo con el directorio `clip/` de tu editor de vídeo local) para que los archivos lleguen directamente donde los necesitas sin copias manuales.

### 5. Estudio de nodos ComfyUI y proxy de herramientas de código abierto
- Proxy inverso autenticado unificado (`/comfyui/`) y soporte de túnel HTTPS de Cloudflare con persistencia mediante enlaces simbólicos en Google Drive para `custom_nodes`, `models` y `workflows`.
- Cuatro paquetes de flujos de trabajo seleccionados y listos para ejecutar: **Wan2.2 14B**, **MiniMax-H3 Turbo**, **LTX-2.3 (22B)** y **HunyuanVideo 1.5 (1080P)**.
- Área de preparación rápida en NVMe local con copia de seguridad asíncrona en Drive, además de soporte para añadir herramientas web personalizadas de código abierto (p. ej., Forge, GPT-SoVITS) en el espacio de trabajo.

### 6. Investigación y notas
- Modos duales de cuaderno: **Google NotebookLM** integrado junto a un **cuaderno de investigación multifuente local propio de OmniHub** con gestión de fuentes, salidas estructuradas de Studio (mapas mentales, tarjetas de estudio, cuestionarios, presentaciones) y persistencia local.

### 7. Entorno de programación con IA y pasarela API de protocolo dual
- **Qwen3.8-27B** (`UD-Q4_K_M` + decodificación especulativa MTP / `BF16`) con hasta `256K` de contexto y análisis visual multimodal.
- Pasarela integrada compatible con **OpenAI (`/v1/chat/completions`)** y **Anthropic (`/v1/messages`)**, además de una pasarela local fija (`127.0.0.1:18090`) para integración directa con **Claude Code**, **Cursor** y flujos de trabajo de agentes.
- Entorno integrado de programación con IA compatible con sesiones en streaming de **Claude Code** y modo web integrado de **Google AI Studio** con colas de aprobación concurrentes.

### 8. Tareas programadas y centro de sondeo
- Oleadas automatizadas de sondeo de disponibilidad de GPU, disparadores de tareas programadas, alertas de notificación por Gmail y notificaciones de escritorio.

---

## Inicio rápido

### Requisitos del sistema
- **Windows**: Windows 10 (1903+) o Windows 11 (x64)
- **Linux**: Distribución de escritorio moderna de 64 bits (Ubuntu 22.04+, Debian 12+, Fedora, Arch) con Python 3.10+ y FFmpeg
- **macOS**: macOS 13.0 (Ventura) o posterior (se recomienda Apple Silicon)
- **iOS / iPadOS**: iOS 16.0 o posterior (compilar con Xcode o instalar `.ipa` mediante *sideload*)
- **Android**: Android 8.0 (API 26) o posterior (`.apk` o compilar desde el código fuente con JDK 17+ y Android SDK)
- **Cuenta en la nube**: Una cuenta de Google con unidades de cómputo de **Google Colab Pro / Pro+ / Google AI Ultra** (los usuarios del nivel gratuito deben ejecutar [`OmniHub_Server.ipynb`](../../OmniHub_Server.ipynb) directamente en el navegador).

### Cliente de Windows

**Opción 1: ZIP portátil precompilado (Recomendado)**
1. Descarga `OmniHub-Windows-x64.zip` desde [GitHub Releases](https://github.com/superwallex/OmniHub/releases) (o desde los artefactos de GitHub Actions).
2. Descomprime y ejecuta `OmniHub\OmniHub.exe` (incluye el entorno de Python, Qt6, FFmpeg y los componentes puente).
3. Verifica el archivo ZIP con la suma de verificación SHA-256 publicada antes de ejecutarlo. Si Windows muestra una advertencia y no estás seguro, detente y compila desde el código fuente. Consulta nuestra [política de firma de código](../../CODE_SIGNING_POLICY.md).
   > *Nota*: Los binarios precompilados de Windows se generan de forma transparente mediante GitHub Actions sin certificado comercial de firma de código. Algunos antivirus pueden mostrar falsos positivos heurísticos en paquetes PyInstaller sin firmar (p. ej., `Python.NetLoader`). Puedes verificar la integridad con `SHA256SUMS.txt` en la página Releases o ejecutar desde el código fuente.

**Opción 2: Compilar localmente desde el código fuente**
```bat
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
windows_app\build_windows_app.bat
```
O con PowerShell:
```powershell
powershell -ExecutionPolicy Bypass -File .\windows_app\build_windows_app.ps1
```

**Opción 3: Empaquetado cruzado de EXE para Windows desde macOS** (requiere `brew install mingw-w64`):
```bash
python3 windows_app/build_windows_from_mac.py
```

**Opción 4: Ejecutar desde el código fuente / Modo desarrollo**
```bash
python -m venv .venv
# Windows:       .venv\Scripts\activate
# Linux / macOS: source .venv/bin/activate
pip install -r windows_app/requirements-windows.txt
python windows_app/omnihub_win.py
```

### Cliente de Linux
```bash
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
./run_linux.sh
```
La configuración se guarda en `~/.config/OmniHub/settings.json`; los archivos multimedia generados se guardan por defecto en `~/Videos/OmniHub`. Las variables de entorno de proxy (`HTTP_PROXY` / `HTTPS_PROXY`) y los proxies de GNOME `gsettings` se detectan automáticamente.

### Cliente de macOS
Requiere Xcode Command Line Tools (`xcode-select --install`):
```bash
git clone https://github.com/superwallex/OmniHub.git
cd OmniHub
bash macos_app/build_macos_app.sh
open OmniHub.app
```
Para paquetes `.app` precompilados sin firmar bloqueados por Gatekeeper:
```bash
xattr -cr /Applications/OmniHub.app
```

### Cliente de iOS / iPadOS
El código fuente se encuentra en [`ios_app/`](../../ios_app). Las compilaciones utilizan directorios aislados e ignorados por Git y nunca confirman credenciales de firma en el repositorio:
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

### Cliente de Android
El código fuente se encuentra en [`android_app/`](../../android_app):
- Descarga **`OmniHub-Android.apk`** desde [GitHub Releases](https://github.com/superwallex/OmniHub/releases), o compila localmente con JDK 17+ y Android SDK:
```bash
bash android_app/build_android_apk.sh
bash android_app/install_release_android.sh   # build & install via ADB
```

### Interfaz web oficial de Google Colab (Nivel gratuito / Navegador)
1. Abre [Google Colab](https://colab.research.google.com/) y sube [`OmniHub_Server.ipynb`](../../OmniHub_Server.ipynb).
2. Selecciona un entorno de ejecución con GPU (`G4` / `A100` / `L4`) y ejecuta las celdas en orden.
3. Pega la URL resultante `https://xxxx.gradio.live` (y la contraseña de administración que introdujiste) en el cliente de OmniHub para conectar.

---

## Política de firma de código

Consulta la [política de firma de código de Windows](../../CODE_SIGNING_POLICY.md),
el [aviso de privacidad y guía de desinstalación de Windows](../../PRIVACY.md)
y la [guía de compilación y verificación de Windows](../windows-build.md).

## Seguridad y autenticación

Consulta [`SECURITY.md`](../../SECURITY.md) para ver el modelo de seguridad completo y las instrucciones de notificación de vulnerabilidades. Puntos clave:
- **Puntos de conexión públicos autenticados**: *Wake & Deploy* genera una contraseña de administración para Gradio y ComfyUI (usuario `omnihub`). Los clientes compatibles con OpenAI/Anthropic utilizan una clave de inferencia independiente obtenida desde el panel de la pasarela API.
- **Cifrado local y bloqueo de aplicación**: En Windows, las claves API y tokens sensibles en `settings.json` se cifran mediante **Windows DPAPI** (`dpapi:v1:`). El **bloqueo progresivo de aplicación** opcional admite una contraseña personalizada y/o **Windows Hello** con bloqueo automático por inactividad y protección en el servidor mediante HTTP `403`.
- **Enmascaramiento de privacidad al compartir pantalla**: Activa el interruptor de enmascaramiento antes de grabar o hacer capturas de pantalla para ocultar correos de cuenta, dominios de túnel `*.gradio.live` / `*.trycloudflare.com`, puntos de conexión de ejecución y claves de pasarela.
- **Precaución al montar Drive sin interfaz (*headless*)**: El montaje *headless* de Google Drive copia un token de actualización OAuth en la configuración de `rclone` de la máquina virtual remota. Instala únicamente nodos personalizados de confianza y considera aislar los datos sensibles en una cuenta de Google independiente.
- **Autoalojamiento de `app.py`**: El entorno de ejecución utiliza `nginx` y OpenSSL para asegurar ambos túneles (incluidos *streaming* y WebSockets). Instala ambos en tu entorno Linux antes de iniciar `app.py` directamente.

---

## Aviso legal y cumplimiento

- **Proyecto independiente no oficial**: OmniHub es un proyecto comunitario independiente de código abierto y **no está afiliado, respaldado ni patrocinado por Google LLC, Google Colab, MiniMax, Alibaba Group (Qwen) ni ningún proveedor de origen (*upstream*)**.
- **Términos de servicio**: La orquestación *headless* en un clic utiliza [`google-colab-cli`](https://pypi.org/project/google-colab-cli/) con Unidades de Cómputo de pago. Úsalo únicamente con tu propia cuenta de Colab Pro / Pro+ / Google AI Ultra y nunca abuses de los niveles gratuitos, mines criptomonedas ni revendas capacidad de cómputo. Si prefieres una interacción 100 % basada en navegador, utiliza [`OmniHub_Server.ipynb`](../../OmniHub_Server.ipynb).
- **Pesos de modelos y licencias de origen (*upstream*)**: Este repositorio **no distribuye pesos de modelos ni código fuente bajo licencia GPL**. Los usuarios descargan los modelos en tiempo de ejecución desde Hugging Face y estos siguen sujetos a sus licencias originales. ComfyUI se ejecuta como un proceso independiente mediante HTTP/WebSocket dentro de tu propia máquina virtual y está licenciado bajo **GPL-3.0**.

---

## Agradecimientos

- [DiffSynth-Studio](https://github.com/modelscope/DiffSynth-Studio)
- [ComfyUI](https://github.com/comfyanonymous/ComfyUI) & [ComfyUI-Manager](https://github.com/ltdrdata/ComfyUI-Manager)
- [MiniMax-H3](https://github.com/MiniMax-AI/MiniMax-H3)
- [Qwen](https://github.com/QwenLM) & [Unsloth](https://github.com/unslothai/unsloth)
- [llama.cpp](https://github.com/ggml-org/llama.cpp)
- [google-colab-cli](https://pypi.org/project/google-colab-cli/)

---

## Contribuciones y licencia

- ¡Las contribuciones son bienvenidas! Por favor, lee [`CONTRIBUTING.md`](../../CONTRIBUTING.md) y [`CODE_OF_CONDUCT.md`](../../CODE_OF_CONDUCT.md) antes de abrir un *pull request*.
- Los problemas de seguridad deben notificarse de forma privada de acuerdo con [`SECURITY.md`](../../SECURITY.md).
- Licenciado bajo la [Licencia Apache 2.0](../../LICENSE). Consulta [`NOTICE`](../../NOTICE) para obtener los detalles de atribución.
- Sitio web: [www.rockyloom.com](https://www.rockyloom.com) · X (Twitter): [@SuperWaLLEAI](https://x.com/SuperWaLLEAI)
