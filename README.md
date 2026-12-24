# Dixit (Dikshu) — v20.1.0

Modular conversational companion app built with **Python**, **Flet** (`1.1.3`), and **Gemini SSE** (`adityarana1712/dixit-flet-app`), structured across `src/persona.py`, `src/media.py`, `src/storage.py`, and `src/main.py`.

## Version Info
* **App / Build Version:** `20.1.0` (Android `version_code = 21` in `pyproject.toml`)
* **Backup Payload Version:** `21` (`export_backup_json()` in `src/storage.py`)
* **App Icon:** Existing `src/assets/icon.png` kept as-is

## What's New in v20.1.0
* **Scene Caption Presets:** `build_scene_caption_preset()` formats generated image captions with mood metadata, active reply lens, and trimmed prompt context.
* **Orphaned Scene Pruning:** `prune_orphaned_scene_images()` keeps the newest scene renders while removing unreferenced `dixit_scene_*.png` files after posting.
* **Mood & On-Demand Scene Generation:** Supports **Draw Scene** in the attachment drawer or prompt triggers (`detect_image_request()`) via Gemini Imagen, optional `HF_TOKEN` (`FLUX.1-schnell`), and layered Pillow atmospheric landscapes (`_render_procedural_landscape()`).

## Core Features
* **SSE Streaming & Auto-Continuation:** Cancellable `streamGenerateContent?alt=sse` streaming with TTFC/token telemetry HUD, `finishReason` continuation, 5 reply lenses, and follow-up chips.
* **Check-Ins, Quiet Hours & Snooze:** Active-session random check-ins, quiet-hours guard, 2-hour snooze, Focus/Quiet Mode, and manual `Random Ping`.
* **Memory Vault & Recall Archive Inspector:** Topic-tagged memories with conflict detection, atomic JSON writes, selective message deletion with `dixit_archived_memory.json` recall, single-entry forget, and one-tap restore.

## Run & Build (PowerShell)
```powershell
.venv\Scripts\python.exe -m flet.cli run
.venv\Scripts\python.exe -m flet.cli build apk --arch arm64-v8a --build-number 21 --build-version "20.1.0" --no-rich-output

> **Note:** Dixit (Dikshu) is a **personal build / engineering case study** tuned around a custom Hinglish cousin/buddy persona (defaulting to the name `Ashu`). If you fork or run it for yourself, you can swap the persona copy, greeting, and prompts inside `src/persona.py`.

## Project Layout
```text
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