# Dixit (Dikshu) — Flet AI Companion App

Dixit (nickname **Dikshu**) is a Python Flet app featuring a real-time aging AI best friend / cousin (born February 25, 1999) with natural Hinglish humor, CID detective flair, multi-attachment photo/document/audio judging, WhatsApp-style timestamps and day dividers, a persistent Memory Vault, and local chat history.

## Features
- **Modular `src/` Architecture:** Organized into `main.py` (UI & async flow), `persona.py` (real-time age calculation, Hinglish rules, CID mode prompt, and time-aware ambient status), `media.py` (image resizing/encoding, PDF/DOCX/text extraction, and audio encoding), and `storage.py` (API key lookup, non-mutating chat history saving, Memory Vault persistence, and pooled HTTP session management).
- **Dynamic Real-Time Persona:** Automatically calculates Dixit's age from his birth date (`February 25, 1999`) and today's date on every turn, replying in clean, natural Hinglish.
- **Live Ambient Status & Vibe Chips:** Dynamic status subtitle under **Dixit** in the AppBar (`Chai pe charcha mode`, `Evening adda...`, `Late night...`, and live CID/typing/recording indicators) plus one-tap Hinglish **Vibe Chips** above the input bar.
- **CID Case Report Mode (`🔍`):** Toggle CID mode for structured `Pehli Nazar`, `Barikiyaan`, and `Final Verdict` reactions with a `CID CASE REPORT` badge.
- **Multi-Attachment Photo, Document & Audio Analysis (Up to 15 Items):** Pick up to **15 items** per message—photos, documents (`PDF`, `TXT`, `MD`, `CSV`, `JSON`, `PY`, `LOG`, `YAML`, `YML`, `XML`, `DOCX`), or voice notes—preview or remove individual items before sending, and tap any chat image to open a full-screen **Photo Lightbox**.
- **Memory Vault (`🧠` + `📌`):** Save and manage up to 20 remembered notes or inside jokes in `dixit_memory.json` (with automatic word-boundary trimming and error-message filtering) so Dixit carries context forward naturally.
- **Voice Notes (`🎙️`), Read Aloud (`🔊`) & Read Ticks (`✓✓`):** Record or attach voice notes, listen to replies aloud via `pyttsx3` (when installed), and view WhatsApp-style timestamps (`HH:MM AM/PM`), `✓✓` ticks, grouped bubble corners, and centered day dividers (`Today`, `Yesterday`, weekday within 7 days, `DD/MM/YYYY` beyond).
- **Fast & Resilient Network Pipeline:** Reuses a pooled `requests.Session()` with automatic reset on stale socket/connection errors, runs media prep and API calls via `asyncio.to_thread`, sends only the most recent 10 conversation turns as API context, resizes oversized images (`max 1280px` with Pillow), prioritizes `gemini-3.5-flash-lite` with fallback to `gemini-3.8-flash` and `gemini-3.6-flash`, caps `maxOutputTokens`, and preserves chat history even if a request fails.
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