# Dixit (Dikshu) — Flet AI Companion App

Dixit (nickname **Dikshu**) is a Flet app built in Python featuring a real-time aging AI best friend / cousin (born February 25, 1999) with natural Hinglish humor, CID detective flair, photo judging, document analysis, WhatsApp-style timestamps, and local chat history persistence.

## Features
- **Dynamic Real-Time Persona:** Automatically calculates Dixit's age from his birth date (`February 25, 1999`) and today's date on every message, replying in clean, natural Hinglish.
- **Multi-Attachment Photo & Document Analysis (Up to 15 Items):** Pick up to **15 photos** or **15 documents** (`PDF`, `TXT`, `MD`, `CSV`, `JSON`, `PY`, `LOG`, `YAML`, `YML`, `XML`, `DOCX`) per message, preview/remove individual items before sending, and get reactions/summaries from Gemini.
- **WhatsApp-Style Timestamps:** Every chat bubble displays a bottom-right timestamp (`HH:MM AM/PM`) and preserves timestamps across restarts in `dixit_chat_history.json`.
- **Animated Wave Typing Indicator:** Smooth async wave animation (`page.run_task`) while waiting for a response.
- **Flexible API Key Management:** Loads `GEMINI_API_KEY` from saved device storage (`dixit_api_key.json`), environment variables, project-root `.env`, or bundled `src/assets/config.json`, plus an in-app **Key (`🔑`)** dialog in the top bar.
- **Multi-Model Fallback:** Prioritizes `gemini-3.8-flash` with automatic retry/fallback across configured Gemini models.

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