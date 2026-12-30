# Dixit (Dikshu) — Multimodal Flet Companion

Modular Python/Flet companion app (`src/persona.py`, `src/storage.py`, `src/media.py`, `src/main.py`) with Gemini SSE streaming, local-first JSON persistence, voice notes, CID Dossier mode, and a Memory Vault.

## What's New in v20.2.2
- **Memory Vault Tag Breakdown:** Added `summarize_memory_tags()` in `storage.py` and surfaced live `[tag:count]` breakdown badges inside the Memory Vault health header.
- **Starred Highlights Export (v20.2.1):** `build_starred_highlights_markdown()` with one-tap `Copy ⭐` in *Session Snapshot & Export*.
- **Obsidian & Cyan UI + Vault Digest (v20.2.0):** Floating pill composer, `PopupMenuItem(content=ft.Row(...))` overflow menu, `build_memory_vault_digest()`, and `summarize_draft_queue()` ready/waiting backoff counts.
- **Android Build:** Verified `arm64-v8a` release APK pipeline (`v20.2.1`, build `23`).

## Roadmap (Deferred — v20.3.0 / Build 24)
- **In-App Camera Layout (`flet-camera`):** Live preview, front/back switch, photo capture, and 60-second auto-stop video recording with prompt-preset judging (`Outfit 1-10`, `CID Scan`, `Friendly Roast`, `What's this?`).
- **Android Permissions:** `android.permission.CAMERA` and `android.permission.RECORD_AUDIO` in `pyproject.toml`.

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



# Note: Dixit (Dikshu) is a personal build / engineering case study tuned around a custom Hinglish cousin/buddy persona (defaulting to the name Ashu). If you fork or run it for yourself, you can swap the persona copy, greeting, and prompts inside src/persona.py