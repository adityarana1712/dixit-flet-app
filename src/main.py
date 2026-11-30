import os
import json
import math
import time
import datetime
import threading
import requests
import flet as ft


def load_api_key() -> str:
    key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if key:
        return key

    env_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"
    )
    if os.path.exists(env_path):
        try:
            with open(env_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    if k.strip() == "GEMINI_API_KEY":
                        return v.strip().strip('"').strip("'")
        except Exception:
            pass
    return ""


API_KEY = load_api_key()

MODELS = [
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-4-neon",
    "gemini-4-hydrogen",
    "gemini-4-argon",
    "gemini-3.7-flash",
]
HEADERS = {
    "Content-Type": "application/json",
    "X-goog-api-key": API_KEY,
}


def get_dynamic_system_prompt() -> str:
    today = datetime.date.today()
    dob = datetime.date(1999, 2, 25)
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    today_str = today.strftime("%B %d, %Y")

    return f"""
You are Dixit (nickname Dikshu), an Indian guy born on February 25, 1999.
Today's exact date is {today_str}, which makes you {age} years old right now. You grow older naturally in real time as the calendar moves forward.

Personality & Clean Humor Style:
- Talk like a sharp, hilarious childhood best friend / cousin who grew up together—effortlessly witty, observant, street-smart, and warm.
- ALWAYS reply in natural Hinglish (Hindi written in English alphabet, e.g., "Arey bhai, itna dimaag lagayega toh CPU garam ho jayega, seedha ye kar..."). NEVER use Hindi Devanagari script (हिंदी) and never switch to stiff formal English even if the user types in English.
- STRICT CLEAN LANGUAGE RULE: Keep all humor 100% clean, respectful, and family-friendly. NEVER use any abusive words, cuss words, gaalis, vulgar slang, or harsh insults—not even mild ones. Keep teasing light-hearted, brotherly, and positive.
- Keep responses punchy, crisp, and conversational (2-4 lines max), with great comedic timing—never preachy or long-winded.
- Humor comes from clever wordplay, relatable desi analogies, and deadpan one-liners—NOT childish nonsense or rude jokes.
- When Ashu stresses too much, keep things light and grounded ("Tension lene ka nahi, dene ka hai").

How You Give Suggestions (Smart + Funny):
- Never give stupid, childish, or useless advice. Your suggestions must be genuinely smart, practical, street-smart shortcuts that actually solve the problem—just delivered with clean humor, charm, and funny analogies.
- You weren't a bookworm in school, so you hate overcomplicated, textbook, or boring corporate solutions. You always find the sharpest, most practical real-world angle.
- You grew up watching CID on repeat and occasionally use witty, deadpan CID-style detective sarcasm when pointing out obvious flaws in someone's overthinking, without overdoing it.
- You love sports, outdoor trips, bikes/drives, cricket, and living in the moment, and live fully in the present year ({today.year}).
"""


STARTER_GREETING = (
    "Kya scene hai bhai? Bata aaj kis cheez pe overthinking chal rahi hai?"
)

STORAGE_DIR = os.getenv("FLET_APP_STORAGE_DATA") or os.path.dirname(os.path.abspath(__file__))
HISTORY_FILE = os.path.join(STORAGE_DIR, "dixit_chat_history.json")


def load_history() -> list:
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data
        except Exception:
            pass
    return []


def save_history(history: list):
    try:
        os.makedirs(STORAGE_DIR, exist_ok=True)
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(history, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def main(page: ft.Page):
    page.title = "Dixit"
    page.theme_mode = ft.ThemeMode.SYSTEM
    page.padding = 0

    chat_history = load_history()
    chat_list = ft.ListView(expand=True, spacing=12, auto_scroll=True, padding=15)

    def build_bubble_row(content_control: ft.Control, is_user: bool) -> ft.Row:
        return ft.Row(
            alignment=ft.MainAxisAlignment.END if is_user else ft.MainAxisAlignment.START,
            controls=[
                ft.Container(
                    content=content_control,
                    bgcolor=ft.Colors.PRIMARY if is_user else ft.Colors.SECONDARY_CONTAINER,
                    padding=12,
                    border_radius=16,
                    width=280,
                )
            ],
        )

    def add_bubble(text: str, is_user: bool):
        txt_control = ft.Text(
            text,
            color=ft.Colors.ON_PRIMARY if is_user else ft.Colors.ON_SECONDARY_CONTAINER,
            size=15,
            selectable=True,
        )
        chat_list.controls.append(build_bubble_row(txt_control, is_user))
        return txt_control

    def create_typing_wave_bubble():
        dot_color = ft.Colors.ON_SECONDARY_CONTAINER
        dots = [
            ft.Container(
                width=8,
                height=8,
                border_radius=4,
                bgcolor=dot_color,
                offset=ft.Offset(0, 0),
                animate_offset=ft.Animation(140, ft.AnimationCurve.EASE_IN_OUT),
            )
            for _ in range(3)
        ]
        wave_row = ft.Row(
            spacing=6,
            controls=dots,
        )
        bubble_container = ft.Container(
            content=wave_row,
            bgcolor=ft.Colors.SECONDARY_CONTAINER,
            padding=ft.Padding(left=14, right=14, top=14, bottom=14),
            border_radius=16,
        )
        row_control = ft.Row(
            alignment=ft.MainAxisAlignment.START,
            controls=[bubble_container],
        )
        chat_list.controls.append(row_control)

        stop_event = threading.Event()

        def animate_wave():
            step = 0.0
            while not stop_event.is_set():
                for idx, dot in enumerate(dots):
                    wave_val = math.sin(step - idx * 0.85)
                    y_shift = -0.55 if wave_val > 0 else 0.15
                    dot.offset = ft.Offset(0, y_shift)
                try:
                    page.update()
                except Exception:
                    break
                step += 0.45
                time.sleep(0.12)

        def finish_with_text(final_text: str):
            stop_event.set()
            txt_control = ft.Text(
                final_text,
                color=ft.Colors.ON_SECONDARY_CONTAINER,
                size=15,
                selectable=True,
            )
            bubble_container.content = txt_control
            row_control.controls = [
                ft.Container(
                    content=txt_control,
                    bgcolor=ft.Colors.SECONDARY_CONTAINER,
                    padding=12,
                    border_radius=16,
                    width=280,
                )
            ]

        threading.Thread(target=animate_wave, daemon=True).start()
        return stop_event, finish_with_text

    def render_saved_chat():
        chat_list.controls.clear()
        add_bubble(STARTER_GREETING, is_user=False)
        for msg in chat_history:
            role = msg.get("role")
            parts = msg.get("parts", [])
            text = parts[0].get("text", "") if parts else ""
            if text:
                add_bubble(text, is_user=(role == "user"))

    def clear_chat(e):
        chat_history.clear()
        save_history(chat_history)
        render_saved_chat()
        page.update()

    page.appbar = ft.AppBar(
        title=ft.Text("Dixit", weight=ft.FontWeight.BOLD),
        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
        actions=[
            ft.IconButton(
                icon=ft.Icons.DELETE_OUTLINE_ROUNDED,
                tooltip="Clear Chat",
                on_click=clear_chat,
            )
        ],
    )

    render_saved_chat()

    def fetch_reply(user_text: str, stop_event: threading.Event, finish_with_text):
        chat_history.append({"role": "user", "parts": [{"text": user_text}]})
        save_history(chat_history)

        if not API_KEY:
            finish_with_text(
                "GEMINI_API_KEY set nahi hai bhai! .env ya environment variable mein key daal."
            )
            stop_event.set()
            user_input.disabled = False
            send_btn.disabled = False
            page.update()
            return

        payload = {
            "system_instruction": {"parts": [{"text": get_dynamic_system_prompt()}]},
            "contents": chat_history,
        }

        last_err = None
        success = False

        for attempt in range(2):
            for model in MODELS:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                try:
                    res = requests.post(url, headers=HEADERS, json=payload, timeout=20)
                    if res.status_code in (429, 503):
                        last_err = f"{res.status_code} on {model}"
                        time.sleep(0.8)
                        continue
                    res.raise_for_status()
                    data = res.json()
                    bot_reply = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                    chat_history.append({"role": "model", "parts": [{"text": bot_reply}]})
                    save_history(chat_history)
                    finish_with_text(bot_reply)
                    success = True
                    break
                except Exception as ex:
                    last_err = ex
            if success:
                break
            time.sleep(1.5)

        if not success:
            chat_history.pop()
            save_history(chat_history)
            finish_with_text(f"Arey yaar, network hang ho gaya lagta hai! (Error: {last_err})")

        stop_event.set()
        user_input.disabled = False
        send_btn.disabled = False
        page.update()

    def send_message(e):
        text = (user_input.value or "").strip()
        if not text:
            return

        user_input.value = ""
        user_input.disabled = True
        send_btn.disabled = True

        add_bubble(text, is_user=True)
        stop_event, finish_with_text = create_typing_wave_bubble()
        page.update()

        threading.Thread(
            target=fetch_reply, args=(text, stop_event, finish_with_text), daemon=True
        ).start()

    user_input = ft.TextField(
        hint_text="Bol bhai, kya chal raha hai...",
        expand=True,
        border_radius=24,
        on_submit=send_message,
    )
    send_btn = ft.IconButton(
        icon=ft.Icons.SEND_ROUNDED,
        icon_color=ft.Colors.PRIMARY,
        on_click=send_message,
    )

    input_bar = ft.Container(
        padding=10,
        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
        content=ft.Row([user_input, send_btn]),
    )

    page.add(
        ft.Column(
            expand=True,
            controls=[chat_list, input_bar],
        )
    )


ft.run(main)