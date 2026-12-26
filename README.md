# Dixit (Dikshu) — v20.1.2

Modular conversational companion app built with **Python**, **Flet** (`1.1.3`), and **Gemini SSE** (`adityarana1712/dixit-flet-app`), structured across `src/persona.py`, `src/media.py`, `src/storage.py`, and `src/main.py`.

## Version Info
- **App / Build Version:** `20.1.2` (Android `version_code = 21` in `pyproject.toml`)
- **Backup Payload Version:** `21` (`export_backup_json()` in `src/storage.py`)
- **App Icon:** Existing `src/assets/icon.png` kept as-is

## What's New in v20.1.2
- **Short-Note Vault Pruning:** Added `prune_short_memories()` in `src/storage.py` (reusing `audit_memory_vault()`'s `short_indices` with a `min_chars=12` guard) and wired a **Trim Short** button in `memory_dialog` (`src/main.py`) to drop low-signal fragments in place.
- **Audit Feedback Polish:** Normalized the audit snackbar separator in `src/main.py` and bumped `APP_VERSION` to `"20.1.2"` in `src/persona.py`.

## Previous Releases
- **v20.1.1:** Added `audit_memory_vault()` and `prune_duplicate_memories()` with **Audit** and **Dedup** buttons, plus UTF-8/mojibake cleanup in `src/persona.py`.
- **v20.1.0:** Added `build_scene_caption_preset()`, `prune_orphaned_scene_images()`, and **Draw Scene** / `detect_image_request()` generation via Gemini Imagen, optional `HF_TOKEN` (`FLUX.1-schnell`), and layered Pillow landscapes (`_render_procedural_landscape()`).

## Core Features
- **SSE Streaming & Auto-Continuation:** Cancellable `streamGenerateContent?alt=sse` streaming with TTFC/token telemetry HUD, `finishReason` continuation, 5 reply lenses, and follow-up chips.
- **Check-Ins, Quiet Hours & Snooze:** Active-session random check-ins, quiet-hours guard, 2-hour snooze, Focus/Quiet Mode, and manual `Random Ping`.
- **Memory Vault & Recall Archive Inspector:** Topic-tagged memories with conflict detection, vault audit, duplicate pruning, short-note trimming, atomic JSON writes, selective message deletion with `dixit_archived_memory.json` recall, single-entry forget, and one-tap restore.

## Run & Build (PowerShell)
```powershell
.venv\Scripts\python.exe -m flet.cli run
.venv\Scripts\python.exe -m flet.cli build apk --arch arm64-v8a --build-number 21 --build-version "20.1.2" --no-rich-output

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

# Note: Dixit (Dikshu) is a personal build / engineering case study tuned around a custom Hinglish cousin/buddy persona (defaulting to the name Ashu). If you fork or run it for yourself, you can swap the persona copy, greeting, and prompts inside src/persona.py