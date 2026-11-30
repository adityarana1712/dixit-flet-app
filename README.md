# Dixit (v4)

**Dixit** is an Android and desktop conversational application built with **Python** and **Flet**, featuring an AI best friend modeled after a late cousin. Designed with a grown-up, street-smart personality and clean Hinglish banter, Dixit ages naturally in real time from his birth date (February 25, 1999), brings *CID* detective flair and sports/outdoor energy, and delivers genuinely practical suggestions instead of childish fluff.

## Key Features
- **Real-Time Dynamic Aging:** Computes Dixit's current age dynamically on every prompt based on his birth date and today's date.
- **Clean Hinglish Persona:** Replies in natural Roman-script Hinglish with sharp, clean humor and practical everyday shortcuts.
- **Animated Wave Typing Indicator:** Renders a floating three-dot wave while fetching a response from the Gemini API.
- **Local Chat Persistence:** Saves messages locally to `dixit_chat_history.json` across restarts and includes a one-tap clear chat button.
- **Adaptive Theme & Resilient Fallback:** Follows system light/dark mode and retries across fallback Gemini models with backoff handling.
- **Environment-Based Secrets:** Loads `GEMINI_API_KEY` from environment variables or a local `.env` file (excluded via `.gitignore`).

## Tech Stack
- **Language & UI:** Python, Flet
- **Networking & AI:** `requests`, Gemini API (`generateContent` with multi-model fallback)
- **Packaging:** Flet CLI (`arm64-v8a` Android APK)

## Setup & Run

1. **Create a `.env` file** in the project root and add your Gemini API key:
   ```env
   GEMINI_API_KEY=your_gemini_api_key_here