# Dixit (Dikshu) — v20.0.0

Modular conversational companion app built with **Python**, **Flet** (`1.1.3`), and **Gemini SSE** (`adityarana1712/dixit-flet-app`), structured across `src/main.py`, `src/persona.py`, `src/media.py`, and `src/storage.py`.

## Version Info
* **App / Build Version:** `20.0.0` (Android `version_code = 20` in `pyproject.toml`)
* **Backup Payload Version:** `20` (`export_backup_json()` in `src/storage.py`)
* **App Icon:** Existing `src/assets/icon.png` kept as-is

## What's New in v20.0.0
* **Mood & On-Demand Scene Generation:** Generates mood-aware visuals via **Draw Scene** in the attachment drawer or natural-language triggers (`detect_image_request()`), with Gemini Imagen support, optional `HF_TOKEN` (`FLUX.1-schnell`) fallback, and a layered Pillow atmospheric landscape renderer (`_render_procedural_landscape()`).
* **Direct Bubble Posting & Wider Lightbox:** Posts generated scene cards directly into Dikshu's chat thread with `scroll_to_bottom` support and a widescreen preview modal.
* **Busy Guard & Import Alignment:** Added `scene_gen_state` concurrency protection in `src/main.py` and `infer_mood_palette()` / `detect_image_request()` in `src/persona.py`.

## Core Features
* **SSE Streaming & Auto-Continuation:** Cancellable `streamGenerateContent?alt=sse` streaming with TTFC/token telemetry HUD, `finishReason` continuation, 5 reply lenses, and follow-up chips.
* **Check-Ins, Quiet Hours & Snooze:** Active-session random check-ins, quiet-hours guard, 2-hour snooze, Focus/Quiet Mode, and manual `Random Ping`.
* **Memory Vault & Recall Archive Inspector:** Topic-tagged memories with conflict detection, atomic JSON writes, selective message deletion with `dixit_archived_memory.json` recall, single-entry forget, and one-tap restore.

## Run & Build (PowerShell)
```powershell
.venv\Scripts\python.exe -m flet.cli run
.venv\Scripts\python.exe -m flet.cli build apk --arch arm64-v8a --build-number 20 --build-version "20.0.0" --no-rich-output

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