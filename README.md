# Dixit (Dikshu) — Flet AI Companion App

Dixit (nickname **Dikshu**) is a Python Flet app featuring a real-time aging AI best friend / cousin (born February 25, 1999) with natural Hinglish humor, CID detective flair, live SSE streaming replies with stop control, multi-attachment photo/document/audio judging, in-app voice note playback with single-player guard, WhatsApp-style timestamps and day dividers, a Memory Vault with search, inline editing, auto-suggest, and JSON backup/restore, in-chat search and Markdown transcript export, and local chat history.

## Features
- **Modular `src/` Architecture:** Organized into `main.py` (UI, SSE streaming, audio/clipboard controls & async flow), `persona.py` (real-time age calculation, Hinglish rules, CID mode prompt, and time-aware ambient status), `media.py` (image resizing/encoding, PDF/DOCX/text extraction, and audio encoding), and `storage.py` (API key lookup, non-mutating chat history saving, Memory Vault persistence, JSON backup/restore, and pooled HTTP session management).
- **Flagship UI & Interactive Flow:** Features content-sized bubbles with gradient user messages, Markdown rendering (`ft.Markdown`), a **D** avatar with a live presence dot and `CID` header badge, a collapsible `+` attachment drawer, smart Mic ↔ Send button morphing, a starter hero card, auto-hiding Vibe Chips, smart auto-scroll, and a floating scroll-to-bottom pill (`↓`).
- **Live SSE Streaming Replies & Stop Control:** Streams replies progressively into Dixit's chat bubble via `:streamGenerateContent?alt=sse` (`_stream_sse_request` + `update_streaming_text`) with automatic model fallback and a **Stop (`⏹️`)** button to cancel generation anytime.
- **Dynamic Real-Time Persona:** Automatically calculates Dixit's age from his birth date (`February 25, 1999`) and today's date on every turn, replying in clean, natural Hinglish.
- **CID Case Report Mode:** Toggle CID mode for structured `Pehli Nazar`, `Barikiyaan`, and `Final Verdict` reactions with a `CID CASE DOSSIER` badge and amber accenting.
- **Multi-Attachment Photo, Document & Audio Analysis (Up to 15 Items):** Pick up to **15 items** per message—photos, documents (`PDF`, `TXT`, `MD`, `CSV`, `JSON`, `PY`, `LOG`, `YAML`, `YML`, `XML`, `DOCX`), or voice notes—preview or remove individual items before sending, and tap any chat image to open a full-screen **Photo Lightbox**.
- **Memory Vault, Search, Inline Edit, Auto-Suggest & JSON Backup/Restore:** Save and manage up to 20 remembered notes or inside jokes in `dixit_memory.json` (with automatic word-boundary trimming and error-message filtering), edit entries in-place, accept `"Remember this?"` suggestions on personal notes/plans, filter live with search, and export or import JSON backups.
- **Voice Notes, Recording Timer, In-App Playback, Read Aloud & Read Ticks:** Shows a live `MM:SS` recording timer, plays/pauses sent voice notes in-app via `ft.Audio` with single-active-player control, cleans up `dixit_voice_*.wav` files when clearing chat, supports `pyttsx3` read-aloud when installed, and displays WhatsApp-style timestamps (`HH:MM AM/PM`), `✓✓` ticks, grouped bubble corners, and centered day dividers.
- **In-Chat Search, Copy & Transcript Export:** Search messages with a live match count, copy any message with one tap, and export a formatted Markdown transcript from the top bar.
- **One-Tap Retry & Resilient Network Pipeline:** Failed reply bubbles include a **Retry (`🔄`)** button (`retry_last_turn`) that resends cleanly without duplicating your user bubble, backed by a pooled `requests.Session()` with stale-socket reset, `asyncio.to_thread` execution, 10-turn context windowing, image resizing (`max 1280px` with Pillow), `gemini-3.5-flash-lite` priority with fallback to `gemini-3.8-flash` and `gemini-3.6-flash`, capped `maxOutputTokens`, mojibake repair/sanitization, and preserved chat history on errors.
- **Flexible API Key Management:** Loads `GEMINI_API_KEY` from saved device storage (`dixit_api_key.json`), environment variables, project-root `.env`, or bundled `src/assets/config.json`, plus an in-app **Key (`🔑`)** dialog in the top bar.

## Project Structure
```text
Dixit/
├── src/
│   ├── main.py
│   ├── persona.py
│   ├── media.py
│   ├── storage.py
│   └── assets/
│       └── icon.png
├── pyproject.toml
├── README.md
└── .gitignore