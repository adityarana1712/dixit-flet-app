# Dixit (Dikshu) — Flet AI Companion App

Dixit (nickname **Dikshu**) is a Python Flet app featuring a real-time aging AI best friend / cousin (born February 25, 1999) with natural Hinglish humor, CID detective flair, multi-photo judging, document analysis, WhatsApp-style timestamps and day dividers, and local chat persistence.

## Features
- **Dynamic Real-Time Persona:** Automatically calculates Dixit's age from his birth date (`February 25, 1999`) and today's date on every turn, replying in clean, natural Hinglish.
- **Multi-Attachment Photo & Document Analysis (Up to 15 Items):** Pick up to **15 photos** or **15 documents** (`PDF`, `TXT`, `MD`, `CSV`, `JSON`, `PY`, `LOG`, `YAML`, `YML`, `XML`, `DOCX`) per message, preview or remove individual items before sending, and get reactions/summaries from Gemini.
- **WhatsApp-Style Timestamps & Day Dividers:** Every chat bubble displays a bottom-right timestamp (`HH:MM AM/PM`) grouped under centered date pills (`Today`, `Yesterday`, weekday name within 7 days, and `DD/MM/YYYY` beyond), persisted across restarts in `dixit_chat_history.json`.
- **Fast Response Pipeline:** Reuses a persistent `requests.Session()`, sends only the most recent 10 conversation turns as API context, resizes oversized images (`max 1280px` when Pillow is installed), prioritizes `gemini-3.5-flash-lite` with fallback to `gemini-3.8-flash` and `gemini-3.6-flash`, and caps `maxOutputTokens` for snappy replies.
- **Animated Wave Typing Indicator:** Smooth async wave animation (`page.run_task`) while waiting for a response.
- **Flexible API Key Management:** Loads `GEMINI_API_KEY` from saved device storage (`dixit_api_key.json`), environment variables, project-root `.env`, or bundled `src/assets/config.json`, plus an in-app **Key (`🔑`)** dialog in the top bar.

## Project Structure
```text
Dixit/
├── src/
│   ├── main.py
│   └── assets/
│       └── icon.png
├── pyproject.toml
├── README.md
└── .gitignore