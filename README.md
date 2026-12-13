# Dixit (Dikshu) — Flet AI Companion App

Dixit (nickname **Dikshu**) is a Python Flet app featuring a real-time aging AI best friend / cousin (born February 25, 1999) with natural Hinglish humor, CID detective flair, live SSE streaming replies with stop control and a live telemetry HUD, multi-lens reply modes, multi-attachment photo/document/audio judging, in-app voice note playback with single-player guard and stop control, WhatsApp-style timestamps and day dividers, a Memory Vault with search, inline editing, auto-suggest, and JSON backup/restore, in-chat search with match jumping and Markdown transcript export, and anchored scrolling.

## Features
- **Modular `src/` Architecture:** Organized into `main.py` (UI, SSE streaming, telemetry HUD, audio/clipboard controls & async flow), `persona.py` (real-time age calculation, Hinglish rules, CID mode prompt, multi-lens reply prefixes, relevance-ranked memory retrieval, and time-aware ambient status & prompt starters), `media.py` (image resizing/encoding, PDF/DOCX/text extraction, audio encoding, and smart character/media-budgeted context selection), and `storage.py` (API key lookup, mojibake repair/sanitization, non-mutating chat history saving, Memory Vault persistence, JSON backup/restore, session stats, Markdown file export, and pooled HTTP session management).
- **Multi-Lens Reply Modes (`Normal`, `CID Dossier`, `Roast`, `TL;DR`, `Action Plan`):** Switch lenses with one tap to shape how Dikshu responds on the current turn while keeping your displayed chat bubble clean.
- **Live Stream Telemetry HUD:** Displays active model name, time-to-first-chunk (`TTFC`), approximate token count, and streaming speed (`chars/sec`) while a reply streams over SSE (`:streamGenerateContent?alt=sse`), paired with a **Stop (`⏹️`)** button to cancel generation anytime.
- **Smart Context & Relevance-Ranked Memory:** Combines recent turns with keyword-relevant older turns inside a character/media budget (`build_smart_context`) and ranks saved memories against the active prompt (`rank_relevant_memories`).
- **Time-Aware Prompt Starters & Session Snapshot:** Adapts quick starter chips to morning, midday, and evening/night windows (`get_contextual_starters`), and shows a session snapshot card (user messages, Dikshu replies, saved memories, and active lens) inside the export dialog.
- **Multi-Attachment Photo, Document & Audio Analysis (Up to 15 Items):** Pick up to **15 items** per message—photos, documents (`PDF`, `TXT`, `MD`, `CSV`, `JSON`, `PY`, `LOG`, `YAML`, `YML`, `XML`, `DOCX`), or voice notes—preview or remove individual items before sending, and tap any chat image to open a full-screen **Photo Lightbox**.
- **Memory Vault, Search, Inline Edit, Auto-Suggest & JSON Backup/Restore:** Save and manage up to 20 remembered notes or inside jokes in `dixit_memory.json` (with automatic word-boundary trimming and error-message filtering), edit entries in-place, accept `"Remember this?"` suggestions on personal notes/plans, filter live with search, and export or import JSON backups.
- **Voice Notes, Recording Timer, In-App Playback, Stop Control & Read Ticks:** Shows a live `MM:SS` recording timer, plays/pauses/stops sent voice notes in-app via `ft.Audio` with single-active-player control and status labels (`Playing...`, `Paused`), cleans up `dixit_voice_*.wav` files when clearing chat, supports `pyttsx3` read-aloud when installed, and displays WhatsApp-style timestamps (`HH:MM AM/PM`), `✓✓` ticks, grouped bubble corners, and centered day dividers.
- **In-Chat Search With Match Jumping, Copy & Transcript Export:** Highlight matching messages in chat, jump between matches with `▲ / ▼`, copy any message with one tap, and copy or save a formatted `.md` transcript file (`dixit_transcript_*.md`).
- **One-Tap Retry & Resilient Network Pipeline:** Failed reply bubbles include a **Retry (`🔄`)** button (`retry_last_turn`) that resends cleanly without duplicating your user bubble, backed by a pooled `requests.Session()` with stale-socket reset, `asyncio.to_thread` execution, `gemini-3.5-flash-lite` priority with fallback to `gemini-3.8-flash` and `gemini-3.6-flash`, mojibake repair/sanitization, and preserved chat history on errors.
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