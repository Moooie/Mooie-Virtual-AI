<div align="center">
  <img src="docs/images/banner-studio.png" alt="Mooie Virtual AI — Clean Studio Header" width="100%" />
</div>

<p align="center">
  <strong>English</strong> &middot; <strong><a href="README.id.md">Bahasa Indonesia</a></strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11%2064--bit-161614?style=flat-square" alt="Platform Windows" />
  <img src="https://img.shields.io/badge/Control%20Center-Tauri%20v2%20%2B%20React%2019-C84B31?style=flat-square" alt="Tauri v2 React 19" />
  <img src="https://img.shields.io/badge/3D%20Avatar-Three.js%20%2B%20VRM%201.0-5F5B53?style=flat-square" alt="Three.js VRM 1.0" />
  <img src="https://img.shields.io/badge/Backend-Python%203.10%2B-161614?style=flat-square" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Memory-SQLite%20FTS5%20Offline-2E7D4F?style=flat-square" alt="SQLite FTS5" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-5F5B53?style=flat-square" alt="MIT License" /></a>
</p>

# Mooie Virtual AI

Mooie Virtual AI is a multi-platform 3D anime virtual assistant platform for Windows that integrates **VRM 1.0** avatars (Three.js and `@pixiv/three-vrm`), **Text-to-Speech (Fish Audio)** voice synthesis, **Speech-to-Text (Groq Whisper)** transcription, multi-modal language and vision models through **9router** (OpenAI API compatible), and offline long-term memory powered by **SQLite FTS5 + Hybrid Search**.

The entire service ecosystem is managed centrally by **Mooie Control Center (`Mooie AI.exe`)**, a Tauri v2 desktop supervisor application that coordinates ordered service orchestration, atomic `.env` editing, real-time log inspection, configuration hot-reload, and clean child-process termination through a Windows Job Object.

---

## Table of Contents

- [1. Project Overview and Application Components](#1-project-overview-and-application-components)
  - [Interface Preview and Key Features](#interface-preview-and-key-features)
- [2. Architecture and Execution Flow](#2-architecture-and-execution-flow)
  - [Diagram A: Launch and Supervision Flow](#diagram-a-launch-and-supervision-flow)
  - [Diagram B: End-to-End Interaction Processing Flow](#diagram-b-end-to-end-interaction-processing-flow)
  - [Pipeline Summary](#pipeline-summary)
- [3. Required and Optional Components to Install](#3-required-and-optional-components-to-install)
  - [A. System Software](#a-system-software)
  - [B. Python Libraries and Add-On Modules](#b-python-libraries-and-add-on-modules)
  - [C. Frontend Packages and Native Crates](#c-frontend-packages-and-native-crates)
  - [D. Assets and External Services](#d-assets-and-external-services)
- [4. Step-by-Step Installation Guide](#4-step-by-step-installation-guide)
  - [Step 1: Verify System Prerequisites](#step-1-verify-system-prerequisites)
  - [Step 2: Clone the Repository](#step-2-clone-the-repository)
  - [Step 3: Create Virtual Environment and Install Python Dependencies](#step-3-create-virtual-environment-and-install-python-dependencies)
  - [Step 4: Install Frontend Dependencies](#step-4-install-frontend-dependencies)
  - [Step 5: Place VRM Avatar Files in the Root Directory](#step-5-place-vrm-avatar-files-in-the-root-directory)
  - [Step 6: Configure `.env` and Run Initial Validation](#step-6-configure-env-and-run-initial-validation)
  - [Step 7: Build the Desktop Pet Binary](#step-7-build-the-desktop-pet-binary)
  - [Step 8: Build the Control Center Binary](#step-8-build-the-control-center-binary)
- [5. Running Mooie](#5-running-mooie)
  - [Execution Flow of `start_control_center.bat` and `Mooie AI.exe`](#execution-flow-of-start_control_centerbat-and-mooie-aiexe)
  - [Control Center 5-Group Sidebar Navigation](#control-center-5-group-sidebar-navigation)
  - [Operational Flags, System Tray, and Desktop Shortcut](#operational-flags-system-tray-and-desktop-shortcut)
  - [Alternative Launch Modes](#alternative-launch-modes)
  - [Global Shortcuts Reference](#global-shortcuts-reference)
- [6. Directory Structure](#6-directory-structure)
- [7. Environment Variables Reference](#7-environment-variables-reference)
- [8. Automated Testing](#8-automated-testing)
- [9. Troubleshooting](#9-troubleshooting)
- [10. Security and Remote Access](#10-security-and-remote-access)
- [Additional Component Documentation](#additional-component-documentation)
- [License](#license)

---

## 1. Project Overview and Application Components

Mooie Virtual AI consists of one central **Control Center** supervisor and **4 managed runtime services**, backed by offline hybrid memory, an isolated YouTube Live Co-Host, and a modular plugin skill registry.

| Component | Role | Core Stack | Primary Responsibilities |
| :--- | :--- | :--- | :--- |
| **Mooie Control Center (`Mooie AI.exe`)** | Primary Supervisor | Tauri v2 (Rust), React 19, TypeScript, Tailwind CSS v4 | Unified lifecycle orchestration for 4 services, Windows Job Object isolation (`KILL_ON_JOB_CLOSE`), 2,000-line per-service console log buffer, atomic `.env` editor with API Vault, live configuration hot-reload, and `.py` file watcher. |
| **Web Server & Web Companion (`server.py`)** | Service 1 (`:8000`) | Python `aiohttp`, WebSocket, HTML5 PWA, Service Worker | Unified HTTP + WebSocket bridge, Web Companion & PWA UI, low-latency LLM-to-TTS FIFO streaming, Companion Drawer (history, affection, preferences, journals), and strict static security middleware. |
| **3D VRM Desktop Pet (`desktop_pet/`)** | Service 2 (Native UI) | Tauri v2 (WebView2 DirectComposition), Three.js, `@pixiv/three-vrm`, Electron Fallback | Transparent *always-on-top* 3D avatar overlay, per-pixel click-through, 19 emotion presets, procedural animations, multi-monitor desktop roaming, 3-point adaptive lighting, Adaptive FPS (`60/30/12 FPS`), 3D sleep bed, and 9 global hotkeys. |
| **Game Watcher & Voice VAD (`game_watcher/`)** | Service 3 (`:8001`) | Python, `mss`, `sounddevice`, Audio DSP, Local HTTP API | Dual-monitor screen observation with static screen detection, hands-free two-way voice chat (speech-band VAD, fan noise filter, Whisper anti-hallucination gate, `turn_based` and `duplex` modes), YouTube Live Co-Host, automatic sleep schedule, and VLA game agent with emergency killswitch. |
| **Discord Bot (`discord_bot.py`)** | Service 4 (Optional) | `discord.py[voice]`, `PyNaCl`, `discord-ext-voice-recv` | Text replies and MP3 voice notes in text channels, attachment extraction (PDF, DOCX, XLSX, PPTX, source code, images), and real-time voice conversation in Discord Voice Channels (`!join` / `/join`). |

### Core Supporting Subsystems

- **YouTube Live Co-Host (`modules/youtube_chat.py`)**: Reads live stream chat messages using `pytchat` under *Zero-Trust Privilege Separation*, strictly isolated from Windows automation and skill execution, with anti-prompt-injection filtering, spam throttling, and URL sanitization.
- **Offline Hybrid Memory (`modules/db.py`, `memory.py`, `hybrid_search.py`)**: Local SQLite persistence with FTS5 full-text indexing and offline TF-IDF hybrid search, asynchronous fact micro-extraction, a *Pre-Retention Distiller* into `long_term_facts`, and configurable 7-day raw log retention (`AUTO_DELETE_DAYS`).
- **Modular Skill System (`skills/`)**: Python plugin registry covering automated weekly backups (Windows DPAPI `.env` encryption), Playwright browser automation with privacy guards and killswitch (`Ctrl+Alt+X`), a project-jailed Coding Agent, and a Virtual Piano player.

### Interface Preview and Key Features

#### A. Control Center and Web Companion

| Mooie Control Center (`Mooie AI.exe`) | Web Companion 3D & PWA (`index.html`) |
| :---: | :---: |
| <img src="docs/images/control-center-preview.png" alt="Mooie Control Center Studio Deck" width="100%" /> | <img src="docs/images/web-companion-preview.png" alt="Mooie Web Companion 3D VRM" width="100%" /> |
| **Unified Studio Supervisor**: Launches and monitors all 4 services sequentially (*Server*, *Desktop Pet*, *Game Watcher*, *Discord Bot*) with live PID, RAM, and uptime telemetry, Quick Controls Bar (YouTube Live, outfit switching, sleep toggle, mic mute, killswitch), real-time console logs, and an atomic `.env` vault. | **Browser & PWA Interface**: Renders the VRM 1.0 3D avatar with 3-point adaptive lighting, low-latency text and voice chat, customizable atmospheric backgrounds, and the Companion Drawer (conversation history, affection level, favorite topics, and daily journals). |

#### B. Native 3D VRM Desktop Pet (Tauri v2 DirectComposition)

<table>
  <tr>
    <td width="300" align="center" valign="top">
      <img src="docs/images/desktop-pet-toolbar.png" alt="Mooie Desktop Pet Hover Mini-Toolbar" width="260" />
    </td>
    <td valign="top">
      <strong>Hover Mini-Toolbar and Direct Interactive Controls</strong>
      <p>Hovering the cursor over the Desktop Pet reveals a floating control bar providing instant access to core desktop actions:</p>
      <ul>
        <li><strong>Scale &amp; Zoom Presets (<code>-</code> / <code>+</code> / <code>S</code> / <code>M</code> / <code>L</code>)</strong>: Switches quickly between <em>Small Full-Body</em> (220&times;380), <em>Medium</em> (300&times;500), and <em>Large Portrait</em> (400&times;660), alongside fine-grained mouse scroll zooming and corner resize grip.</li>
        <li><strong>VRM Outfit Switcher</strong>: Toggles live between the primary avatar (<code>Mooie_Avatar.vrm</code>) and casual outfit (<code>Mooie_Hangout_Avatar.vrm</code>) without restarting the application.</li>
        <li><strong>Click-Through Mode (<code>Ctrl+Alt+T</code>)</strong>: Passes mouse clicks transparently through the avatar window to underlying desktop apps or games.</li>
        <li><strong>Desktop Roaming (<code>Ctrl+Alt+W</code>)</strong>: Enables autonomous multi-monitor walking with automatic body orientation or pins the avatar in place.</li>
        <li><strong>Quick Mic Toggle (<code>Ctrl+Alt+V</code>) &amp; Safe Close</strong>: Mutes or unmutes the microphone directly through the <code>:8001</code> bridge alongside a safe close control.</li>
      </ul>
    </td>
  </tr>
</table>

| Procedural Gestures &amp; Live Status Indicators | Adaptive Scale &amp; True Transparent Overlay |
| :---: | :---: |
| <img src="docs/images/desktop-pet-gesture.jpg" alt="Mooie Desktop Pet Waving Gesture on Windows 11 Desktop" width="100%" /> | <img src="docs/images/desktop-pet-overlay.jpg" alt="Mooie Desktop Pet Large Scale Transparent Overlay" width="100%" /> |
| **19 Emotion Presets, Lip-Sync &amp; Privacy Indicators**: Supports procedural body and hand animations (waving, thinking, happy, surprised), cursor eye-tracking, hair and skirt physics (<em>SpringBone</em>), and two bottom-corner status LEDs (WebSocket <code>:8000</code> connection and microphone active/muted state on <code>:8001</code>). | **Borderless Transparency &amp; Adaptive FPS (`60/30/12 FPS`)**: Uses WebView2 DirectComposition for true alpha transparency directly over Windows 11, drag-and-drop repositioning, time-of-day anime lighting, and automatic power scaling from **60 FPS** (active), **30 FPS** (idle), down to **12 FPS** on a 3D bed during sleep mode. |

---

## 2. Architecture and Execution Flow

Mooie's runtime architecture is divided into two clear layers: process supervision on Windows (Diagram A) and end-to-end interaction processing from multi-channel inputs to outputs (Diagram B).

### Diagram A: Launch and Supervision Flow

The following diagram illustrates how `start_control_center.bat` launches `Mooie AI.exe`, orchestrates the four services sequentially inside a Windows Job Object, and performs live configuration hot-reloads.

```mermaid
flowchart TD
    START["User Launches start_control_center.bat or Mooie AI.exe"]
    CHECK{"Mooie AI.exe Present?"}
    ERR["Error: Run control_center\\build_control_center.bat first"]
    CC["Mooie AI.exe (Mooie Control Center Supervisor)"]
    ENV[".env (Atomic Store and API Vault)"]
    TRAY["System Tray (Open, Start All, Stop All, Quit)"]

    START --> CHECK
    CHECK -->|"No"| ERR
    CHECK -->|"Yes (Close Launcher Shell)"| CC
    CC <-->|"Atomic Read/Write"| ENV
    CC <-->|"Hide to Tray / Clean Exit"| TRAY

    subgraph JOB["Windows Job Object (KILL_ON_JOB_CLOSE)"]
        S1["1. server.py (HTTP and WebSocket :8000)"]
        HEALTH{"GET /api/health Ready? (Max 20s)"}
        S2["2. mooie-desktop-pet.exe (3D VRM Desktop Pet)"]
        S3["3. game_watcher.py (Vision, VAD, YouTube :8001)"]
        S4["4. discord_bot.py (Discord Text and Voice Bot)"]

        S1 --> HEALTH
        HEALTH -->|"Ready"| S2
        HEALTH -->|"Ready"| S3
        HEALTH -->|"Ready"| S4
    end

    CC -->|"Ordered Auto-Start"| S1
    CC -.->|"POST /api/config/reload (Hot-Reload)"| S1
    CC -.->|"POST /api/config/reload (Hot-Reload)"| S3
```

### Diagram B: End-to-End Interaction Processing Flow

The following diagram shows how data flows across all input channels into the AI reasoning, memory, and skill core, and out to speech synthesis, 3D animations, Web Companion, and Discord.

```mermaid
flowchart TD
    subgraph IN["1. Input Channels"]
        I_MIC["Microphone (Speech-Band VAD and Groq Whisper STT)"]
        I_SCR["Dual-Monitor Vision (mss and Static Detection)"]
        I_YT["YouTube Live Chat (Zero-Trust Isolated)"]
        I_WEB["Web Companion and PWA (Browser / Tunnel)"]
        I_DISC["Discord (Text Channels, Attachments and Voice)"]
    end

    subgraph PROC["2. Core Processing Layer"]
        LLM["9router LLM / VLM (OpenAI-Compatible API)"]
        MEM["Hybrid Memory (SQLite FTS5, TF-IDF and Distiller)"]
        SKL["Modular Skill System (Backup, Browser, Coding, Piano)"]
        LLM <--> MEM
        LLM <--> SKL
    end

    subgraph OUT["3. Output Channels"]
        O_TTS["Fish Audio TTS (Voice Synthesis)"]
        O_PET["3D VRM Desktop Pet (Lip-Sync, Expressions, Bubbles)"]
        O_WEB["Web Companion and PWA Interface"]
        O_DISC["Discord Text Replies and MP3/Voice Audio"]
    end

    I_MIC -->|"game_watcher.py :8001"| LLM
    I_SCR -->|"game_watcher.py :8001"| LLM
    I_YT -->|"Isolated Without Skill Access"| LLM
    I_WEB -->|"server.py :8000"| LLM
    I_DISC -->|"discord_bot.py"| LLM

    LLM --> O_TTS
    O_TTS -->|"WebSocket :8000"| O_PET
    O_TTS -->|"WebSocket :8000"| O_WEB
    O_TTS --> O_DISC
    LLM -->|"Text Streaming"| O_WEB
    LLM -->|"Text Replies"| O_DISC
```

### Pipeline Summary

1. **Voice Conversation (Speech-Band VAD and `turn_based` / `duplex` Modes)**
   - `game_watcher.py` captures microphone audio via `sounddevice`, while `voice_vad.py` applies a high-pass filter (default 200 Hz), fan noise suppression, and human speech-band energy/harmonic evaluation (200–3800 Hz).
   - Validated audio segments are transcribed via **Groq Whisper** behind an anti-hallucination gate (`STT_HALLUCINATION_BLOCKLIST`, `STT_NO_SPEECH_MAX`), sent to **9router** LLM with SQLite memory context, synthesized with **Fish Audio TTS**, and streamed to Desktop Pet for lip-sync and facial expression playback.
   - `turn_based` mode (default) waits for TTS playback completion before reopening the microphone (safe without headphones), whereas `duplex` mode enables TTS chunk prefetching and adaptive barge-in.

2. **Dual-Monitor Screen Observation and VLA Game Agent**
   - Screenshots are captured from the target monitor (`TARGET_MONITOR`, default Display 2) via `mss`.
   - *Static Screen Detection* measures pixel deltas between cycles (`STATIC_DIFF_THRESHOLD`). When the display remains unchanged for consecutive cycles (`AFK_CYCLES_TRIGGER`), VLM calls pause automatically to save tokens and CPU, resuming immediately upon screen activity.
   - Manual captures can be triggered at any time with `Ctrl+Alt+M`. For supported titles (Genshin Impact), the autonomous Vision-Language-Action (VLA) agent in `modules/game_controller/` toggles via `Ctrl+Alt+G` and halts immediately with killswitch `Ctrl+Alt+K`.

3. **YouTube Live Co-Host (*Zero-Trust Privilege Separation*)**
   - `modules/youtube_chat.py` reads live chat messages via stream URL or 11-character Video ID configured in `.env` or the Control Center's *YouTube Live Co-Host* panel.
   - Viewer messages remain isolated from Windows automation, local private files/memory, and skill invocation, passing strict anti-prompt-injection, spam, and link sanitization before LLM processing.

4. **Sleep Schedule and Adaptive FPS (`60 / 30 / 12 FPS`)**
   - Automatic sleep runs between `SLEEP_START` and `SLEEP_END` (default `23:59`–`04:30`) or manually via `Ctrl+Alt+S` and the System Tray menu.
   - While asleep, Game Watcher mutes the microphone and locks action shortcuts, while Web Companion and Discord Bot remain operational.
   - Desktop Pet displays a low-poly 3D bed with floating `Zzz` particles and scales frame rate dynamically via **Adaptive FPS**: **60 FPS** when speaking or interacting, **30 FPS** when idle, and **12 FPS** during sleep.

5. **SQLite FTS5 Hybrid Memory, 7-Day Retention, and Hot-Reload**
   - Conversation history, affection state, preferences, and daily journals reside in local SQLite databases indexed with FTS5 and offline TF-IDF.
   - Periodic maintenance in `server.py` runs the *Pre-Retention Distiller* into permanent facts (`long_term_facts`) prior to pruning raw logs older than `AUTO_DELETE_DAYS` (default 7 days).
   - Configuration edits made in Control Center are written atomically to `.env` (preserving comments) and propagated via `POST /api/config/reload` to `:8000` and `:8001` without restarting the entire stack.

---

## 3. Required and Optional Components to Install

This section lists all system tools, Python packages, frontend dependencies, native crates, model assets, and external API services required to build and run Mooie Virtual AI.

### A. System Software

| Component | Purpose | Requirement | Verification Command (PowerShell) |
| :--- | :--- | :--- | :--- |
| **Windows 10 / Windows 11 (64-bit)** | Target OS for WebView2, DirectComposition, Windows Job Object, and DPAPI. | Required | `(Get-CimInstance Win32_OperatingSystem).Caption` |
| **Git** | Source cloning and local version control. | Required | `git --version` |
| **Python 3.10+** (`pip`, `venv`) | Runs backend services (`server.py`, `game_watcher.py`, `discord_bot.py`, `onboarding.py`). | Required | `python --version` |
| **Node.js 18+ and npm** | Installs Three.js/VRM packages (`desktop_pet`) and builds React/Vite UI (`control_center`). | Required | `node -v; npm -v` |
| **Rust Toolchain (`rustup` and `cargo`)** | Compiles Tauri v2 native binaries (`mooie-desktop-pet.exe` and `Mooie AI.exe`). | Required | `rustc --version; cargo --version` |
| **Windows C/C++ Compiler** (`TDM-GCC-64` GNU target or *Visual Studio Build Tools C++* MSVC target) | Native linker and toolchain required by Rust on Windows. Repository build scripts include default TDM-GCC-64 path support. | Required | `gcc --version` *(GNU)* or `where.exe cl` *(MSVC)* |
| **Microsoft Edge WebView2 Runtime** | Rendering engine for Tauri v2 Desktop Pet and Control Center (preinstalled on most Windows 10/11 systems). | Required | `winget list --id Microsoft.EdgeWebView2Runtime` |
| **Brave or Chromium** | Browser runtime for Playwright Browser Automation and Virtual Piano (falls back to Playwright Chromium if absent). | Optional | `where.exe brave` |

### B. Python Libraries and Add-On Modules

#### 1. Core Packages in `requirements.txt` (Required for Core Services)

| Category | Packages (`requirements.txt`) | Purpose | Status |
| :--- | :--- | :--- | :--- |
| **HTTP Server, WebSocket & API Clients** | `aiohttp`, `websockets`, `httpx`, `requests` | Port `:8000` HTTP/WS server, `:8001` local bridge, and async/sync HTTP clients. | Required |
| **LLM, STT & Translation** | `openai`, `groq`, `translators` | OpenAI-compatible 9router client, Groq Whisper STT transcription, and translation helpers. | Required |
| **Documents & Image Processing** | `python-docx`, `pypdf`, `openpyxl`, `python-pptx`, `Pillow` | Document/attachment extraction and VLM screenshot image compression. | Required |
| **Discord Bot (Text & Voice)** | `discord.py[voice]`, `PyNaCl`, `imageio-ffmpeg`, `discord-ext-voice-recv` | Discord text channels, voice encryption, FFmpeg audio, and Voice Channel receiving. | Required *(installed via `requirements.txt`)* |
| **Screen Capture, Audio, Hotkeys & Automation** | `mss`, `keyboard`, `pygame`, `sounddevice`, `playwright` | Dual-monitor capture, global hotkeys, audio playback, mic capture, and browser automation. | Required |

#### 2. Additional Python Packages (Outside `requirements.txt`)

| Package / Component | Specific Purpose | Status | Verification Command (PowerShell) |
| :--- | :--- | :--- | :--- |
| **`numpy`** | VAD audio DSP (`game_watcher/voice_vad.py`), mic calibration (`onboarding.py`), and TF-IDF hybrid search. | Required | `.\.venv\Scripts\python.exe -c "import numpy; print(numpy.__version__)"` |
| **`psutil`** | Stale process inspection and cleanup in `desktop_pet/desktop_pet.py`. | Recommended | `.\.venv\Scripts\python.exe -c "import psutil; print(psutil.__version__)"` |
| **`pytchat`** | Live chat stream reader for the YouTube Live Co-Host (`modules/youtube_chat.py`). | Optional | `.\.venv\Scripts\python.exe -c "import pytchat"` |
| **`opencv-python`**, **`onnxruntime`** | YOLO object detection and VLA autonomous game vision (`modules/game_controller/`). | Optional | `.\.venv\Scripts\python.exe -c "import cv2, onnxruntime"` |
| **Playwright Chromium (`playwright install chromium`)** | Isolated Chromium binary stored under `./.playwright_browsers` when Brave is not installed. | Optional | `Test-Path .\.playwright_browsers` |

### C. Frontend Packages and Native Crates

| Directory | Key Packages / Crates | Purpose | Status | Verification Command (PowerShell) |
| :--- | :--- | :--- | :--- | :--- |
| **`desktop_pet/`** (`package.json`) | `three`, `@pixiv/three-vrm`, `electron` *(optional fallback)* | 3D VRM 1.0 rendering shared by Desktop Pet and Web Companion; optional Electron runtime fallback. | Required (`three`, `@pixiv/three-vrm`); Optional (`electron`) | `Test-Path .\desktop_pet\node_modules\@pixiv\three-vrm` |
| **`control_center/`** (`package.json`) | React 19, Vite 6, Tailwind CSS v4, TypeScript 5.8, `lucide-react`, `@tauri-apps/api`, `@fontsource/fira-sans`, `@fontsource/fira-code` | Control Center WebView UI with offline fonts and typed Tauri v2 IPC bindings. | Required | `Test-Path .\control_center\node_modules\@tauri-apps\api` |
| **`desktop_pet/src-tauri/`** & **`control_center/src-tauri/`** (`Cargo.toml`) | `tauri` v2, `tauri-plugin-single-instance`, `tauri-plugin-global-shortcut`, `serde`, `serde_json`, `sysinfo`, `notify`, `ureq`, `windows-sys` | Windows native runtime (WebView2, Job Object, System Tray, IPC, process & file watchers). Downloaded automatically by `cargo` into `.cargo_cache`. | Required (Automatic during build) | `cargo --version` |

### D. Assets and External Services

| Component | Description | Status | Verification |
| :--- | :--- | :--- | :--- |
| **Primary Avatar (`Mooie_Avatar.vrm`)** | User-supplied **VRM 1.0** 3D avatar file placed in the project root directory (excluded from Git). | Required | `Test-Path .\Mooie_Avatar.vrm` |
| **Alternate Avatar (`Mooie_Hangout_Avatar.vrm`)** | Optional secondary VRM 1.0 file for live outfit switching in Web Companion and Desktop Pet. | Optional | `Test-Path .\Mooie_Hangout_Avatar.vrm` |
| **LLM/VLM Endpoint (9router)** | Running **9router** server at `http://localhost:20128/v1` or any OpenAI Chat Completions compatible endpoint. | Required | `curl.exe -s http://localhost:20128/v1/models` or *API Vault* connection test |
| **Groq API Key** | Groq credential for Whisper Speech-to-Text (`whisper-large-v3-turbo`). | Required | `.\.venv\Scripts\python.exe onboarding.py --check` |
| **Fish Audio API Key & Model ID** | Fish Audio account credentials and voice model ID for TTS synthesis. | Required | `.\.venv\Scripts\python.exe onboarding.py --check` |
| **Discord Bot Token** | Bot token from Discord Developer Portal to enable `discord_bot.py`. | Optional | Configured in `.env` (`DISCORD_BOT_TOKEN`) |

---

## 4. Step-by-Step Installation Guide

Run all commands below in **Windows PowerShell** from the project workspace directory. Use semicolons (`;`) as command separators in Windows PowerShell 5.1.

### Step 1: Verify System Prerequisites

Confirm all system tools are installed and accessible on `PATH`:

```powershell
git --version
python --version
node -v
npm -v
cargo --version
```

If building with the GNU toolchain (`TDM-GCC-64`), also verify `gcc`:

```powershell
gcc --version
```

**Expected result:** Each command prints its version (Python 3.10+, Node.js 18+, Rust/Cargo active) without unrecognized command errors.

### Step 2: Clone the Repository

Download the source code and navigate into the repository root:

```powershell
git clone https://github.com/Moooie/Mooie-Virtual-AI.git
Set-Location Mooie-Virtual-AI
```

**Expected result:** Verify core repository files exist:

```powershell
Test-Path .\requirements.txt; Test-Path .\start_control_center.bat
```

Both checks must return `True`.

### Step 3: Create Virtual Environment and Install Python Dependencies

Create `.venv`, upgrade `pip`, and install core Python dependencies plus required runtime helpers:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install numpy psutil
```

Install optional packages depending on desired capabilities:

```powershell
# Optional: YouTube Live Co-Host
pip install pytchat

# Optional: Autonomous VLA game vision & YOLO detector
pip install opencv-python onnxruntime

# Optional: Isolated Playwright Chromium browser (if Brave is not installed)
$env:PLAYWRIGHT_BROWSERS_PATH = ".\.playwright_browsers"
.\.venv\Scripts\playwright.exe install chromium
```

**Expected result:** Test importing core Python modules inside the virtual environment:

```powershell
.\.venv\Scripts\python.exe -c "import aiohttp, websockets, openai, groq, sounddevice, numpy, psutil; print('Core Python dependencies ready')"
```

### Step 4: Install Frontend Dependencies

Install JavaScript dependencies for both `desktop_pet` and `control_center` from the repository root:

```powershell
npm --prefix desktop_pet install
npm --prefix control_center install
```

**Expected result:** Verify key `node_modules` directories exist:

```powershell
Test-Path .\desktop_pet\node_modules\@pixiv\three-vrm; Test-Path .\control_center\node_modules\react
```

Both checks must return `True`.

### Step 5: Place VRM Avatar Files in the Root Directory

Private `.vrm` models are excluded from GitHub (`.gitignore` ignores `*.vrm`). Place **VRM 1.0** avatar files directly in the **repository root directory** (not inside `desktop_pet/`):

```text
Mooie-Virtual-AI/
├── Mooie_Avatar.vrm                  <-- Required (primary VRM 1.0 avatar)
├── Mooie_Hangout_Avatar.vrm          <-- Optional (alternate outfit VRM 1.0 avatar)
├── server.py
├── index.html
├── desktop_pet/
└── control_center/
```

A single copy at root is shared automatically by Web Companion (`index.html`), the Tauri v2 Desktop Pet (`mooieasset://` protocol), and Electron fallback mode.

**Expected result:**

```powershell
Test-Path .\Mooie_Avatar.vrm
```

Must return `True`.

### Step 6: Configure `.env` and Run Initial Validation

Copy `.env.example` to `.env`:

```powershell
Copy-Item .env.example .env
```

Open `.env` and fill in at least the core credentials:
- `NINEROUTER_BASE_URL` and `NINEROUTER_API_KEY` (plus `LLM_MODEL` if customized)
- `GROQ_API_KEY` (Whisper Speech-to-Text)
- `FISH_API_KEY` and `FISH_MODEL_ID` (Fish Audio Text-to-Speech)
- `DISCORD_BOT_TOKEN` (optional, only if running `discord_bot.py`)

> **Security Note:** `.env` is excluded by `.gitignore` and must never be committed. Once Control Center is running, daily settings and the API Vault can be managed directly through the UI.

Run non-interactive configuration validation:

```powershell
.\.venv\Scripts\python.exe onboarding.py --check
```

To select a Windows microphone, calibrate the VAD noise floor, and test TTS interactively:

```powershell
.\.venv\Scripts\python.exe onboarding.py
```

**Expected result:** `onboarding.py --check` reports all mandatory keys are present without errors.

### Step 7: Build the Desktop Pet Binary

Compile the Desktop Pet Tauri v2 executable from the repository root:

```powershell
.\desktop_pet\build_tauri.bat
```

This script executes two stages:
1. `[1/2]` Syncs frontend UI modules to `desktop_pet\src-tauri\ui_dist` via `sync_tauri_ui.py`.
2. `[2/2]` Compiles the release binary (`cargo build --release`) using local cache `.cargo_cache`.

Output executable path:
- `desktop_pet\src-tauri\target\release\mooie-desktop-pet.exe`

**Expected result:**

```powershell
Test-Path .\desktop_pet\src-tauri\target\release\mooie-desktop-pet.exe
```

Must return `True`.

### Step 8: Build the Control Center Binary

Compile Mooie Control Center from the repository root:

```powershell
.\control_center\build_control_center.bat
```

This script executes three stages plus root deployment:
1. **`[1/3]` Frontend Dependencies**: Runs `npm ci` (or `npm install` when no lockfile is present).
2. **`[2/3]` Vite + TypeScript Build**: Runs strict typechecking (`tsc --noEmit`) and production bundling (`vite build`).
3. **`[3/3]` Tauri v2 Release Compile**: Runs `cargo build --release` in `control_center\src-tauri`, then copies `mooie-control-center.exe` to **`Mooie AI.exe`** and **`WebView2Loader.dll`** to the repository root.

> **Note:** Ensure no running instance of `Mooie AI.exe` (including in the System Tray) holds a file lock before rebuilding.

After Steps 7 and 8 complete, the compiled executable layout looks like this:

```text
Mooie-Virtual-AI/
├── Mooie AI.exe                                                  <-- Primary executable (copied to root automatically)
├── WebView2Loader.dll                                            <-- Required WebView2 loader DLL sidecar
├── start_control_center.bat                                      <-- Quick launcher script for Mooie AI.exe
├── control_center/src-tauri/target/release/
│   ├── mooie-control-center.exe                                  <-- Source Control Center release binary
│   └── WebView2Loader.dll
└── desktop_pet/src-tauri/target/release/
    └── mooie-desktop-pet.exe                                     <-- 3D VRM Desktop Pet release binary
```

**Expected result:**

```powershell
Test-Path ".\Mooie AI.exe"; Test-Path ".\WebView2Loader.dll"
```

Both checks must return `True`.

---

## 5. Running Mooie

### Execution Flow of `start_control_center.bat` and `Mooie AI.exe`

The recommended entry point is launching **`Mooie AI.exe`** directly from the repository root or via `start_control_center.bat`:

```powershell
.\start_control_center.bat
```

What happens when `.\start_control_center.bat` runs:
1. The script sets the working directory to the repository root and looks for **`Mooie AI.exe`** at root first, falling back to `control_center\src-tauri\target\release\mooie-control-center.exe`.
2. If neither binary exists, it displays an error guiding the user to run `control_center\build_control_center.bat`.
3. When found, it launches `start "" "<exe-path>"` and closes its command window immediately so only the **Mooie AI — Control Center** GUI stays open.
4. Upon launch (`auto_start_on_launch = true` by default), the Rust supervisor starts all four services sequentially inside a Windows Job Object:
   - **`server.py` (`:8000`)** -> waits until `GET /api/health` responds (up to 20s timeout).
   - **`mooie-desktop-pet.exe`** (3D VRM Desktop Pet, or Electron when fallback runtime is selected).
   - **`game_watcher.py` (`:8001`)** (screen observer, voice VAD, YouTube Live Co-Host, and local shortcut API).
   - **`discord_bot.py`** (Discord text and Voice Channel bot).

### Control Center 5-Group Sidebar Navigation

| Sidebar Group | Sub-Pages | Summary |
| :--- | :--- | :--- |
| **Studio Deck** | `Services & Control`, `Live Status & Memory` | Per-service and bulk Start/Stop/Restart controls, Desktop Pet runtime switch (`tauri` / `electron`), *Auto-Start on Launch* toggle, PID/RAM/uptime telemetry, and companion memory overview. |
| **Live Console** | `All Logs`, `Server (:8000)`, `Desktop Pet`, `Game Watcher (:8001)`, `Discord Bot` | Real-time log viewer up to 2,000 lines per service plus `build` stream, severity filters (`info`, `warn`, `error`), error badges, search, auto-scroll lock, copy, and clear. |
| **Stream & Persona** | `YouTube Live Co-Host`, `Identity & Idle`, `Avatar & Sleep` | Live YouTube URL connect/disconnect without restarting, user name privacy rules, subconscious idle thought bubbles, root `.vrm` file discovery, and sleep schedule controls. |
| **Voice & Audio** | `Mic & Voice Mode`, `VAD & Anti-Hallucination` | Live Windows audio input device selector, `turn_based`/`duplex` mode switch, fan filter & auto-gain toggles, VAD threshold sliders, and Whisper hallucination blocklist editor. |
| **System & Skills** | `Game Watcher & Admin`, `Skills & Maintenance`, `Developer Tools`, `API Vault` | Target display & capture resolution, UAC Administrator relaunch, weekly backup / Playwright / Coding / Piano toggles, `.py` dev auto-reload watcher, Desktop Pet Tauri rebuild button, and masked API credential vault with 9router test. |

### Operational Flags, System Tray, and Desktop Shortcut

- **Launch Without Auto-Start (`--no-autostart`)**: Open Control Center in standby mode without starting the 4 backend services:
  ```powershell
  & ".\Mooie AI.exe" --no-autostart
  ```
- **Minimize to System Tray (`X`)**: Closing the window while services are running hides Control Center to the **System Tray** without stopping active services. Left-click the tray icon to restore the window.
- **Clean Shutdown of All Services**: Right-click the **Mooie AI** tray icon and click **Keluar** (Quit). All child services stop cleanly and the **Windows Job Object (`KILL_ON_JOB_CLOSE`)** ensures zero orphaned processes remain.
- **Optional Desktop Shortcut**: Right-click **`Mooie AI.exe`** -> *Show more options* (Windows 11) -> *Send to* -> *Desktop (create shortcut)*, ensuring *Start in* points to the repository root directory.

### Alternative Launch Modes

| Use Case | PowerShell Command | Notes |
| :--- | :--- | :--- |
| All components in separate terminal windows | `.\start_all.bat` | Opens 4 separate CMD windows; pass `--electron` to force Electron Desktop Pet fallback. |
| Web Server & WebSocket only | `.\.venv\Scripts\python.exe server.py` | Serves Web Companion on `http://localhost:8000`. |
| Desktop Pet Tauri v2 only | `.\start_pet_tauri.bat` | Launches Tauri v2 via `desktop_pet\desktop_pet.py --tauri`. |
| Desktop Pet Electron Fallback | `.\.venv\Scripts\python.exe desktop_pet\desktop_pet.py --electron` | Fallback mode when Tauri binary has not been built. |
| Game Watcher & Voice VAD only | `.\.venv\Scripts\python.exe game_watcher\game_watcher.py` | Runs screen watcher, voice VAD, YouTube Co-Host, and Local API `:8001`. |
| Discord Bot only | `.\.venv\Scripts\python.exe discord_bot.py` | Runs Discord text and Voice Channel integration standalone. |

### Global Shortcuts Reference

| Shortcut | Action | Active While Sleeping |
| :--- | :--- | :--- |
| `Ctrl + Alt + T` | Toggle Desktop Pet *Click-Through* transparency mode | Yes |
| `Ctrl + Alt + V` | Mute/unmute mic (*hands-free*) or start/send voice; wakes Mooie from sleep | Yes (wakes via Game Watcher) |
| `Ctrl + Alt + M` | Capture target monitor once and trigger AI vision commentary | No |
| `Ctrl + Alt + S` | Toggle sleep mode manually | Yes |
| `Ctrl + Alt + R` | Toggle real-time automatic monitor observation | No |
| `Ctrl + Alt + G` | Toggle autonomous game agent (Genshin Impact VLA) | No |
| `Ctrl + Alt + K` | Emergency Killswitch — halt all game automation inputs immediately | No |
| `Ctrl + Alt + X` | Emergency Killswitch — abort and close Playwright browser session immediately | Yes |
| `Ctrl + Alt + W` | Toggle Desktop Roaming (autonomous walking across monitors) | No |

---

## 6. Directory Structure

```text
Mooie-Virtual-AI/
├── control_center/                 # Mooie Control Center (Tauri v2 + React 19 + Vite + Tailwind v4)
│   ├── src/                        # TypeScript UI (5 sidebar groups, telemetry, API Vault)
│   ├── src-tauri/                  # Rust supervisor, Windows Job Object, atomic .env store
│   ├── build_control_center.bat    # Release build script -> copies Mooie AI.exe & WebView2Loader.dll to root
│   └── README.md                   # Control Center technical documentation
├── desktop_pet/                    # 3D VRM Desktop Pet (Tauri v2 primary + Electron fallback)
│   ├── src-tauri/                  # Rust WebView2 host + secure mooieasset:// protocol
│   ├── js/                         # 3D ES modules (motion_controllers.js, sleep_system.js, lighting.js)
│   ├── renderer.js                 # Three.js renderer orchestrator & 60/30/12 Adaptive FPS loop
│   ├── desktop_pet.py              # Launcher selecting Tauri v2 -> Electron fallback
│   ├── sync_tauri_ui.py            # Copies UI assets into src-tauri/ui_dist
│   ├── build_tauri.bat             # Builds mooie-desktop-pet.exe release binary
│   └── README.md                   # Desktop Pet technical documentation
├── game_watcher/                   # Dual-monitor observer, Voice VAD & Local API (:8001)
│   ├── game_watcher.py             # Main watcher, voice chat, YouTube Co-Host & VLA runtime
│   ├── voice_vad.py                # Audio DSP, speech-band VAD & STT anti-hallucination filters
│   ├── local_api.py                # ThreadingHTTPServer bound to 127.0.0.1:8001
│   └── README.md                   # Game Watcher & Local API technical documentation
├── web/                            # Web Companion & PWA frontend assets (styles.css, app.js, motion)
├── docs/images/                    # Documentation visual assets (banners, Control Center, Web & Desktop Pet)
├── modules/                        # Python backend core (config, db, memory, hybrid_search, llm,
│                                   # tts, stt, cleaner, expressions, files, automation,
│                                   # permissions, piano_intent, youtube_chat, game_controller/)
├── skills/                         # Modular skill plugins (backup, browser, coding, piano)
├── tests/                          # Python unittest suite & JavaScript motion parity tests
├── index.html                      # Web Companion 3D entry page (PWA)
├── README.md                       # Primary documentation (English)
├── README.id.md                    # Complete documentation (Bahasa Indonesia)
├── manifest.json / sw.js           # PWA manifest and Service Worker
├── server.py                       # Unified HTTP + WebSocket server (:8000) & security middleware
├── discord_bot.py                  # Discord Bot service (Text + Voice Channels)
├── onboarding.py                   # .env validation & microphone calibration utility
├── start_control_center.bat        # Quick launcher for Mooie AI.exe
├── start_all.bat                   # Alternative multi-window CMD launcher
├── start_pet_tauri.bat             # Standalone Tauri v2 Desktop Pet launcher
├── run_tests.bat                   # Runs full Python + JavaScript automated test suites
├── requirements.txt                # Core Python dependencies
├── .env.example                    # Environment template (placeholders only)
├── LICENSE                         # Software license (MIT License)
└── .gitignore                      # Excludes .env, databases, caches, binaries, and .vrm files
```

> **Local Generated / Ignored Artifacts:** `Mooie AI.exe`, `WebView2Loader.dll`, `Mooie_Avatar.vrm`, `.env`, `.venv/`, `.cargo_cache/`, `.npm_cache/`, `.playwright_browsers/`, and SQLite database files.

---

## 7. Environment Variables Reference

Full variable descriptions and defaults are documented in [`.env.example`](.env.example).

### 1. LLM, STT, TTS, and Networking

| Variable | Default | Description |
| :--- | :--- | :--- |
| `PORT` / `WS_PORT` | `8000` / `8765` | Primary unified HTTP+WebSocket port and local loopback backup WS port. |
| `NINEROUTER_BASE_URL` | `http://localhost:20128/v1` | OpenAI-compatible LLM/VLM provider endpoint. |
| `NINEROUTER_API_KEY` | *(secret)* | Authentication key for 9router / LLM provider. |
| `LLM_MODEL` / `VLM_MODEL` | `Vibe-Combos` | Primary text chat model and vision-language model identifier. |
| `GROQ_API_KEY` | *(secret)* | Groq API key for Whisper STT (`whisper-large-v3-turbo`). |
| `FISH_API_KEY` / `FISH_MODEL_ID` | *(secret)* | Fish Audio API key and voice model identifier for TTS. |
| `FISH_TTS_ENGINE` / `TTS_SPEED` | `s2.1-pro-free` / `1.0` | Fish Audio synthesis engine and playback speed multiplier. |
| `DISCORD_BOT_TOKEN` | *(secret, optional)* | Discord Bot token to enable `discord_bot.py`. |

### 2. Privacy, Identity, and Memory

| Variable | Default | Description |
| :--- | :--- | :--- |
| `ALLOW_USER_NAME_MENTION` | `false` | Controls whether user personal name mentions are allowed in responses. |
| `USER_NAME` | *(empty)* | Local user nickname when `ALLOW_USER_NAME_MENTION=true`. |
| `USER_FILTER_NAMES` | *(empty)* | Comma-separated names stripped from responses when privacy filtering is enabled. |
| `AUTO_DELETE_DAYS` | `7` | Raw conversation log retention window (days) after distillation to `long_term_facts`. |
| `ENABLE_SUBCONSCIOUS_IDLE` | `true` | Enables periodic idle thought bubbles when inactive. |
| `SUBCONSCIOUS_IDLE_MINUTES` / `SUBCONSCIOUS_MAX_BURST` | `7.0` / `1` | Idle interval before a thought triggers and maximum burst count per quiet session. |

### 3. YouTube Live Co-Host

| Variable | Default | Description |
| :--- | :--- | :--- |
| `YOUTUBE_LIVE_URL` | *(empty)* | YouTube live stream URL, Studio popout chat link, or 11-character Video ID. |
| `YOUTUBE_CHAT_ENABLED` | `false` | Starts YouTube live chat polling automatically when Game Watcher starts. |
| `YOUTUBE_CHAT_INTERVAL` | `25.0` | Minimum interval (seconds) between viewer chat responses. |
| `YOUTUBE_CHAT_ONLY_MENTION` | `false` | When `true`, replies only to viewer messages mentioning Mooie. |

### 4. Voice, VAD, and STT Anti-Hallucination

| Variable | Default | Description |
| :--- | :--- | :--- |
| `VOICE_MODE` | `turn_based` | `turn_based` (safe without headphones) or `duplex` (adaptive barge-in, headphones recommended). |
| `VOICE_DUPLEX_PREFETCH` / `VOICE_DUPLEX_ENERGY_RATIO` | `true` / `3.2` | Prefetches TTS chunks and sets barge-in energy ratio in `duplex` mode. |
| `MIC_MODE` | `continuous` | `continuous` (hands-free VAD) or shortcut-controlled push-to-talk mode. |
| `AUDIO_INPUT_DEVICE` | *(empty / default)* | Specific Windows audio input device index or substring name. |
| `MIC_FAN_FILTER` / `MIC_AUTO_GAIN` | `true` / `true` | Enables fan-noise attenuation and automatic microphone gain normalization. |
| `VAD_ENERGY_THRESHOLD` / `VAD_SILENCE_TIMEOUT` | `0.0055` / `1.0` | Initial VAD trigger energy and silence timeout (seconds) to close speech capture. |
| `STT_HIGHPASS_HZ` / `STT_NOISE_GATE_BAND` | `200` / `0.12` | High-pass cutoff frequency before STT and low-band noise gate ratio. |
| `STT_MIN_AUDIO_SECONDS` / `STT_HALLUCINATION_BLOCKLIST` | `0.8` / *(phrase list)* | Minimum audio length sent to Whisper and pipe-delimited hallucination phrases to reject. |

### 5. Sleep Schedule, Screen Watcher & Skills

| Variable | Default | Description |
| :--- | :--- | :--- |
| `SLEEP_ENABLED` | `true` | Enables automated sleep scheduling on Game Watcher and Desktop Pet. |
| `SLEEP_START` / `SLEEP_END` | `23:59` / `04:30` | Sleep start and wake times in 24-hour `HH:MM` format. |
| `TARGET_MONITOR` | `2` | Windows display index captured when no target game window is focused. |
| `CAPTURE_WIDTH` / `CAPTURE_HEIGHT` / `CAPTURE_QUALITY` | `1280` / `720` / `75` | VLM capture scaling dimensions and JPEG compression quality. |
| `WEEKLY_BACKUP_ENABLED` / `BACKUP_DEST_DIR` | `true` / `./berisi backup file/weekly` | Automated weekly backups (`.env` encrypted via Windows DPAPI). |
| `BROWSER_ENGINE` / `BROWSER_HEADLESS` / `BROWSER_EPHEMERAL` | `auto` / `false` / `true` | Playwright browser selection (`auto`, `brave`, `chromium`), visibility, and ephemeral context. |
| `PIANO_ENABLED` / `PIANO_URL` / `PIANO_BPM` | `false` / `onlinepianist.com` / `100` | Virtual Piano skill configuration (disabled by default). |

---

## 8. Automated Testing

Run all Python (`unittest`) and JavaScript motion parity tests:

```powershell
.\run_tests.bat
```

Run Rust backend unit tests for Mooie Control Center:

```powershell
cargo test --manifest-path control_center\src-tauri\Cargo.toml
```

Run TypeScript typechecking for the Control Center UI:

```powershell
npm --prefix control_center run typecheck
```

---

## 9. Troubleshooting

| Symptom / Error | Likely Cause | Resolution |
| :--- | :--- | :--- |
| **`[ERROR] Binary Mooie AI belum ditemukan`** when running `start_control_center.bat` | Control Center binary has not been built or copied to the root directory. | Run `.\control_center\build_control_center.bat` from root while ensuring no running `Mooie AI.exe` locks the file. |
| **`cargo`, `rustc`, or `gcc` not recognized** during build | Rust (`rustup`) or C/C++ compiler (`TDM-GCC-64` / VS Build Tools) missing from system `PATH`. | Install Rust via `rustup` and either TDM-GCC-64 (GNU target) or Visual Studio C++ Build Tools (MSVC target), then reopen PowerShell. |
| **`WebView2Loader.dll` missing** on launch | `WebView2Loader.dll` is not beside `Mooie AI.exe` or WebView2 Runtime is missing. | Re-run `.\control_center\build_control_center.bat` to copy both files to root, and ensure Microsoft Edge WebView2 Runtime is installed. |
| **3D Avatar does not render** in Desktop Pet or Web Companion | `Mooie_Avatar.vrm` is missing from the root directory, not VRM 1.0, or `desktop_pet/node_modules` is missing. | Confirm `Test-Path .\Mooie_Avatar.vrm`, run `npm --prefix desktop_pet install`, and rebuild `.\desktop_pet\build_tauri.bat`. |
| **Ports `8000` or `8001` already in use** | A previous `server.py` or `game_watcher.py` process is still running. | Close Mooie cleanly via System Tray -> **Keluar**, or inspect/stop listeners via `Get-NetTCPConnection -LocalPort 8000,8001 -State Listen`. |
| **Game agent or hotkeys ignored in elevated games** | Game runs as Administrator; Windows UIPI blocks standard-integrity input. | Use *Relaunch as Administrator* inside *System & Skills -> Game Watcher & Admin*, or launch `Mooie AI.exe` as Administrator. |
| **Microphone misses speech or triggers on fan noise** | Wrong audio device, uncalibrated noise floor, or `duplex` used without headphones. | Run `.\.venv\Scripts\python.exe onboarding.py`, switch to `VOICE_MODE=turn_based` if using speakers, enable `MIC_FAN_FILTER=true`, and tune VAD in Control Center. |

---

## 10. Security and Remote Access

Web Companion (`server.py`) supports remote mobile or external browser access through a Cloudflare Tunnel:

```powershell
cloudflared tunnel --url http://localhost:8000
```

Defense-in-depth safeguards enforced automatically:

1. **Strict Static File Allowlist & Middleware (`server.py`)**:
   - Exposes only explicit public routes (`/`, `/index.html`, `/manifest.json`, `/sw.js`, `/icon-*.png`, `/Mooie_Avatar.vrm`, `/Mooie_Hangout_Avatar.vrm`, `/web`, `/assets`, `/backgrounds`, and Three.js / Three-VRM bundles).
   - Inspects both raw and decoded paths before any prefix match, rejecting traversal (`..`, `%2e`, `%2f`, `%5c`, `\`), null bytes, trailing dots/spaces, dotfiles, internal modules/skills, databases, backups, and source extensions with `403 Forbidden`.
2. **Loopback-Only Administrative & Bridge Endpoints (`127.0.0.1` / `::1`)**:
   - Config reload, coding/skill execution, Playwright controls, Desktop Pet bridge routes, host-side WebSocket commands, and all Game Watcher `:8001` APIs reject proxied, non-local, untrusted `Origin`, and cross-site CSRF requests (`403` / `415`).
   - Companion Drawer hides local host controls automatically when accessed remotely over a tunnel.

---

## Additional Component Documentation

- [Mooie Control Center Documentation](control_center/README.md)
- [3D VRM Desktop Pet Documentation](desktop_pet/README.md)
- [Game Watcher and Local API Documentation](game_watcher/README.md)

---

## License

This project is distributed under the **[MIT License](LICENSE)**. Third-party `.vrm` avatar models and external API credentials remain subject to their respective providers' terms and licenses.
