# Dixit (Dikshu) — v19

Modular conversational companion app built with **Python**, **Flet**, and **Gemini SSE** (`adityarana1712/dixit-flet-app`), structured across `src/main.py`, `src/persona.py`, `src/media.py`, and `src/storage.py`.

## Version Info
* **App / Build Version:** `19.0.0` (Android `version_code = 19` in `pyproject.toml`)
* **Backup Payload Version:** `19` (`export_backup_json()` in `src/storage.py`)
* **App Icon:** Existing `src/assets/icon.png` kept as-is

## Key Features
* **SSE Streaming & Auto-Continuation:** Cancellable `streamGenerateContent?alt=sse` streaming with a live telemetry HUD (TTFC, approximate tokens, chars/sec) and `finishReason` continuation for incomplete replies.
* **Reply Lenses & Follow-Ups:** Five lenses (`Normal`, `CID Dossier`, `Roast`, `TL;DR`, `Action Plan`) with per-lens temperature/token tuning and context-aware follow-up chips.
* **Check-Ins, Quiet Hours & Snooze:** Active-session random check-ins with cooldown tracking (`dixit_checkin.json`), quiet-hours guard, 2-hour snooze (`dixit_snooze.json`), Focus/Quiet Mode (`dixit_settings.json`), and manual `Random Ping`.
* **Memory Vault & Recall Archive Inspector:** Topic-tagged memories (`[exam]`, `[prep]`, `[routine]`, `[general]`) with conflict/dedup checks, atomic JSON writes (`os.replace`), selective message deletion with `dixit_archived_memory.json` recall, and an interactive **Recall Archive Inspector** to preview or forget individual archived entries.
* **Media, Search & Queue:** Up to 15 validated attachments (photos with lightbox, docs, voice notes with single-player `ft.Audio`), in-chat search with `▲ / ▼` match jumping, star remapping, `.md` transcript export, and a backoff-aware offline draft queue.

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