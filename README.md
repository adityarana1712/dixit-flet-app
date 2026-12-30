# Dixit (Dikshu) — Multimodal Flet Companion

Modular Python/Flet companion app (`src/persona.py`, `src/storage.py`, `src/media.py`, `src/main.py`) with Gemini SSE streaming, local-first JSON persistence, voice notes, CID Dossier mode, and a Memory Vault[cite: 4].

## What's New in v20.3.1 (Build 25)
- **Live Sight Camera Mode (`flet-camera`):** Periodic 7-second frame capture (`encode_sight_frame_bytes()`) with Hinglish observations, focus presets (`Live Sight`, `Ideas Do`, `Outfit 1-10`, `CID Scan`), and automatic `[sight]` Memory Vault saving[cite: 4, 5, 6, 7].
- **Camera Initialization & Platform Guards:** Added `_init_camera_control()` with `CameraResolutionPreset` support for Flet `1.2.2` Android/Web/iOS builds, and gated `fc.Camera` so Windows desktop runs stay crash-free[cite: 5, 11, 14].
- **Talk & Ask Fallback:** Safe `AudioRecorder` resolution with a live-frame + prompt fallback when no audio-recorder extension is bundled in the APK[cite: 5, 14].
- **Memory Vault Tag Breakdown (v20.2.2):** `summarize_memory_tags()` in `storage.py` with live `[tag:count]` badges inside the Memory Vault health header[cite: 4, 8].
- **Starred Highlights Export (v20.2.1):** `build_starred_highlights_markdown()` with one-tap `Copy ⭐` in *Session Snapshot & Export*[cite: 4, 5].
- **Obsidian & Cyan UI + Vault Digest (v20.2.0):** Floating pill composer, overflow menu, `build_memory_vault_digest()`, and `summarize_draft_queue()`[cite: 4, 5, 8].

## Android Build & Notes
- **Target:** `arm64-v8a` APK (`version_code = 25`, `version_name = "20.3.1"`) with `android.permission.CAMERA` and `android.permission.RECORD_AUDIO`[cite: 3, 4].
- **Audio narration note:** `speak_text_async()` uses a `pyttsx3` desktop guard, so Android APKs update live captions and `[sight]` memories while out-loud TTS remains a safe no-op until a mobile TTS bridge is added[cite: 5, 7].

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
## Note: Dixit (Dikshu) is a personal build / engineering case study tuned around a Hinglish cousin/buddy persona