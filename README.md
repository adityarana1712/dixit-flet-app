# Dixit (Dikshu) — Multimodal Flet Companion

Modular Python/Flet companion app (`src/persona.py`, `src/storage.py`, `src/media.py`, `src/main.py`) with Gemini SSE streaming, local-first JSON persistence, voice notes, CID Dossier mode, and a Memory Vault.

## What's New in v20.4.0 (Build 26)
- **Free Hindi/Hinglish Live Sight Audio (`edge-tts` + `flet-audio`):** Added `synthesize_hinglish_mp3()` (`hi-IN-MadhurNeural`, stripping any trailing `MEMORY:` line and cleaning up empty/failed writes), `new_sight_audio_path()` (`live_sight.mp3` + cleanup on clear), and overlap-safe `flet-audio` playback inside `_run_live_sight_loop()` with overlay release on close.
- **Live Sight Camera Mode (`flet-camera` v20.3.1):** Periodic 7-second frame capture (`encode_sight_frame_bytes()`) with Hinglish observations, focus presets (`Live Sight`, `Ideas Do`, `Outfit 1-10`, `CID Scan`), and automatic `[sight]` Memory Vault saving.
- **Camera Initialization & Platform Guards:** Added `_init_camera_control()` with `CameraResolutionPreset` support for Flet `1.2.2` Android/Web/iOS builds, and gated `fc.Camera` so Windows desktop runs stay crash-free.
- **Talk & Ask Fallback:** Safe `AudioRecorder` resolution with a live-frame + prompt fallback when no audio-recorder extension is bundled in the APK.
- **Memory Vault Tag Breakdown (v20.2.2):** `summarize_memory_tags()` in `storage.py` with live `[tag:count]` badges inside the Memory Vault health header.
- **Starred Highlights Export (v20.2.1):** `build_starred_highlights_markdown()` with one-tap `Copy ⭐` in *Session Snapshot & Export*.
- **Obsidian & Cyan UI + Vault Digest (v20.2.0):** Floating pill composer, overflow menu, `build_memory_vault_digest()`, and `summarize_draft_queue()`.

## Android Build & Notes
- **Target:** `arm64-v8a` APK (`version_code = 26`, `version_name = "20.4.0"`) with `android.permission.CAMERA` and `android.permission.RECORD_AUDIO`.
- **Audio narration note:** Live Sight attempts `edge-tts` + `flet-audio` playback on Android first, and falls back to `speak_text_async()` (which uses a `pyttsx3` desktop guard) if MP3 synthesis or `flet-audio` is unavailable.

## Quick Run & Compile Check
```powershell
python -m py_compile src\persona.py src\media.py src\storage.py src\main.py
.venv\Scripts\python.exe -m flet.cli run

dixit-flet-app/
├── pyproject.toml
├── .gitignore
└── src/
    ├── main.py
    ├── persona.py
    ├── media.py
    ├── storage.py
    └── assets/
        └── icon.png

Note: Dixit (Dikshu) is a personal build / engineering case study tuned around a Hinglish cousin/buddy persona.