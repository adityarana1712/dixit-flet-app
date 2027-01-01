# Dixit.AI (Dikshu) — Multimodal Flet Companion

Modular Python/Flet companion app (`src/persona.py`, `src/storage.py`, `src/media.py`, `src/main.py`) with Gemini SSE streaming, local-first JSON persistence, voice notes, CID Dossier mode, and a Memory Vault.

## What's New in v20.5.0 (Build 27)
- **Flet 1.2.3 Stack Alignment:** Pinned `flet`, `flet-camera`, `flet-audio`, and `flet-audio-recorder` to `1.2.3` in `pyproject.toml`.
- **Live Two-Way Voice Loop + Exit Controls:** Continuous `listening → thinking → speaking` loop (`live_call_bar`) with per-turn `fta.Audio` playback, timestamped turn MP3s, rolling 7-turn eviction (keeping chat history and memories intact), guarded `cleanup_voice_recordings()`, and text/button exit sync via `sync_live_call_ui()`.
- **Free Hindi/Hinglish Live Sight Audio (`edge-tts` + `flet-audio`):** `synthesize_hinglish_mp3()` (`hi-IN-MadhurNeural`, stripping trailing `MEMORY:` lines) with retry fallback and cleanup.
- **Live Sight Camera Mode:** Periodic 7-second frame capture (`encode_sight_frame_bytes()`) with Hinglish observations, focus presets, and `[sight]` Memory Vault saving.
- **New Dixit.AI Brand Identity:** Updated app icon (`src/assets/icon.png`) featuring the 3D glassmorphic `D` logo, camera lens/CID magnifying motif, audio waveforms, and `Dixit.AI` wordmark.

## Android Build & Notes
- **Target:** `arm64-v8a` APK (`version_code = 27`, `version_name = "20.5.0"`) with `android.permission.CAMERA` and `android.permission.RECORD_AUDIO`.
- **Windows Smart App Control Note:** If `flet.cli build apk` exits right after `compileall -b` with code `-1058471934` (`0xC0E90002`), Windows Smart App Control is blocking the extracted `build_python_3.14.11\python\python.exe` binary. You can build the APK on a Linux/CI runner (e.g., GitHub Actions `ubuntu-latest`) or WSL2 to bypass this restriction.

## Quick Run & Compile Check
```powershell
.venv\Scripts\python.exe -m py_compile src\persona.py src\media.py src\storage.py src\main.py
.venv\Scripts\python.exe -m compileall -f src
.venv\Scripts\python.exe -m flet.cli run

dixit-flet-app/
├── pyproject.toml
├── .gitignore
├── README.md
└── src/
    ├── main.py
    ├── persona.py
    ├── media.py
    ├── storage.py
    └── assets/
        └── icon.png

Note: Dixit.AI (Dikshu) is a personal build / engineering case study tuned around a Hinglish cousin/buddy persona.