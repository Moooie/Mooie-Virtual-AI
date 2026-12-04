# Mooie - Dual-Monitor Observer, Hands-Free Voice VAD & Local API

Windows desktop companion engine providing dual-monitor vision observation, hands-free two-way voice conversation (with fan-noise gating and Whisper anti-hallucination filtering), isolated YouTube Live Co-Host integration, sleep scheduling, optional Genshin Impact VLA game automation, and a local shortcut HTTP micro-server (`127.0.0.1:8001`).

## Core Capabilities

- **Dual-Monitor Screen Observation**: Captures the configured display (`TARGET_MONITOR`, default Display 2) or active game window via `mss`.
- **Static Screen Detection**: Compares inter-cycle pixel deltas mathematically (`STATIC_DIFF_THRESHOLD`) and automatically pauses VLM requests when the display stays idle for consecutive cycles (`AFK_CYCLES_TRIGGER`), resuming immediately upon activity.
- **Hands-Free Voice VAD & Duplex (`voice_vad.py`)**: Evaluates speech-band energy (`200–3800 Hz`), harmonic autocorrelation, high-pass filtering, and Whisper hallucination blocklists, supporting both `turn_based` (speaker-safe) and `duplex` (headphone barge-in) modes.
- **YouTube Live Co-Host**: Reads viewer chat dynamically through `modules/youtube_chat.py` under *Zero-Trust Privilege Separation* with live connect/disconnect endpoints for Control Center.
- **Sleep Schedule & Game Automation**: Manages automatic sleep hours (`SLEEP_START`–`SLEEP_END`), Genshin Impact VLA controls (`modules/game_controller/`), and emergency browser/game killswitches.
- **Local Micro-Server (`local_api.py`, Port `:8001`)**: `ThreadingHTTPServer` bound strictly to `127.0.0.1` serving `/api/voice_status`, `/api/audio/devices`, `/api/youtube/*`, `/api/config/reload`, and hotkey action triggers for Desktop Pet and Control Center.

## Global Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Ctrl + Alt + V` | Mute/unmute mic (continuous) or toggle recording (manual); wakes from sleep |
| `Ctrl + Alt + M` | Capture target display once and comment immediately |
| `Ctrl + Alt + R` | Toggle real-time automatic observation on/off |
| `Ctrl + Alt + S` | Toggle sleep mode manually |
| `Ctrl + Alt + G` | Toggle Genshin Impact VLA game automation |
| `Ctrl + Alt + K` | Emergency Killswitch — halt game controller inputs immediately |
| `Ctrl + Alt + X` | Emergency Killswitch — abort Playwright browser session immediately |

## Dependencies and Execution

Install project dependencies using the root virtual environment (`requirements.txt`, `numpy`, `psutil`, and optional `pytchat`, `opencv-python`, `onnxruntime`). Launch through **`Mooie AI.exe`** or directly from the repository root:

```powershell
.\.venv\Scripts\python.exe game_watcher\game_watcher.py
```

Ensure a compatible LLM/VLM endpoint (such as 9router on `http://localhost:20128/v1`) and `.env` credentials are configured.
