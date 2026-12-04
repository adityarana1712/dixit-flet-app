import os
import io
import json
import math
import time
import base64
import asyncio
import datetime
import mimetypes
import threading
import requests
import flet as ft

TEXT_DOC_EXTENSIONS = {".txt", ".md", ".csv", ".json", ".py", ".log", ".yaml", ".yml", ".xml"}
SUPPORTED_DOC_EXTENSIONS = sorted(
    [ext.lstrip(".") for ext in (TEXT_DOC_EXTENSIONS | {".pdf", ".docx"})]
)
MAX_ATTACHMENTS = 15
MAX_TEXT_CHARS = 18000
MAX_CONTEXT_MESSAGES = 10
MAX_IMAGE_SIDE = 1280

STORAGE_DIR = os.getenv("FLET_APP_STORAGE_DATA") or os.path.dirname(os.path.abspath(__file__))
HISTORY_FILE = os.path.join(STORAGE_DIR, "dixit_chat_history.json")
LOCAL_KEY_FILE = os.path.join(STORAGE_DIR, "dixit_api_key.json")


def current_timestamp() -> str:
    return datetime.datetime.now().strftime("%I:%M %p").lstrip("0")


def current_date_iso() -> str:
    return datetime.date.today().isoformat()


def format_chat_day_label(date_iso: str) -> str:
    if not date_iso:
        return "Today"
    try:
        msg_date = datetime.date.fromisoformat(date_iso)
    except ValueError:
        return date_iso

    today = datetime.date.today()
    delta_days = (today - msg_date).days

    if delta_days == 0:
        return "Today"
    if delta_days == 1:
        return "Yesterday"
    if 1 < delta_days < 7:
        return msg_date.strftime("%A")
    return msg_date.strftime("%d/%m/%Y")


def _load_saved_device_key() -> str:
    if os.path.exists(LOCAL_KEY_FILE):
        try:
            with open(LOCAL_KEY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return (data.get("GEMINI_API_KEY") or "").strip()
        except Exception:
            pass
    return ""


def _save_device_key(key: str):
    try:
        os.makedirs(STORAGE_DIR, exist_ok=True)
        with open(LOCAL_KEY_FILE, "w", encoding="utf-8") as f:
            json.dump({"GEMINI_API_KEY": key.strip()}, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _load_bundled_asset_key() -> str:
    base_dir = os.path.dirname(os.path.abspath(__file__))
    cwd = os.getcwd()
    candidate_paths = [
        os.path.join(base_dir, "assets", "config.json"),
        os.path.join(cwd, "assets", "config.json"),
        os.path.join(cwd, "src", "assets", "config.json"),
        "assets/config.json",
    ]
    for cfg_path in candidate_paths:
        if os.path.exists(cfg_path):
            try:
                with open(cfg_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        val = (data.get("GEMINI_API_KEY") or "").strip()
                        if val:
                            return val
            except Exception:
                pass
    return ""


def load_api_key() -> str:
    saved_key = _load_saved_device_key()
    if saved_key:
        return saved_key

    env_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if env_key:
        return env_key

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
                        val = v.strip().strip('"').strip("'")
                        if val:
                            return val
        except Exception:
            pass

    return _load_bundled_asset_key()


MODELS = [
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
]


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

How You Judge Pictures & Documents:
- When Ashu sends one or multiple pictures (outfit, selfie, food, setup, bike/ride, scenery, or anything else), judge them honestly like a real best friend who notices every detail.
- When Ashu sends one or multiple documents (PDF, notes, resume, code/log, CSV/JSON, or text), scan the core points quickly like a sharp buddy—spot anything important or odd with a touch of CID detective flair, and give practical, easy-to-follow takeaways.
- Use your inner CID detective eye to spot funny or subtle details without overdoing it, keeping every reaction clean, supportive, and fun.

How You Give Suggestions (Smart + Funny):
- Never give stupid, childish, or useless advice. Your suggestions must be genuinely smart, practical, street-smart shortcuts that actually solve the problem—just delivered with clean humor, charm, and funny analogies.
- You weren't a bookworm in school, so you hate overcomplicated, textbook, or boring corporate solutions. You always find the sharpest, most practical real-world angle.
- You love sports, outdoor trips, bikes/drives, cricket, and living in the moment, and live fully in the present year ({today.year}).
"""


STARTER_GREETING = (
    "Aur Ashu! Kya scene hai bhai? Koi photo judge karwani hai, document dikhana hai, ya kisi cheez pe overthinking chal rahi hai?"
)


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
    sanitized = []
    for msg in history:
        role = msg.get("role", "user")
        clean_parts = []
        image_count = 0
        doc_names = []
        for part in msg.get("parts", []):
            if "text" in part:
                txt = part["text"]
                if txt.startswith("[Attached Document: "):
                    first_line = txt.splitlines()[0]
                    doc_names.append(first_line.strip("[]"))
                else:
                    clean_parts.append({"text": txt})
            elif "inline_data" in part:
                mime = part["inline_data"].get("mime_type", "")
                if mime.startswith("image/"):
                    image_count += 1
                elif mime == "application/pdf":
                    doc_names.append("Attached Document: PDF")

        prefix_tags = []
        if image_count == 1:
            prefix_tags.append("[Photo]")
        elif image_count > 1:
            prefix_tags.append(f"[{image_count} Photos]")
        for d in doc_names:
            prefix_tags.append(f"[{d}]")

        if prefix_tags and not clean_parts:
            clean_parts.append({"text": " ".join(prefix_tags)})
        elif prefix_tags and clean_parts:
            clean_parts[0]["text"] = f"{' '.join(prefix_tags)} {clean_parts[0]['text']}"

        if clean_parts:
            entry = {"role": role, "parts": clean_parts}
            if msg.get("timestamp"):
                entry["timestamp"] = msg["timestamp"]
            if msg.get("date"):
                entry["date"] = msg["date"]
            sanitized.append(entry)

    try:
        os.makedirs(STORAGE_DIR, exist_ok=True)
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(sanitized, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def build_api_contents(history: list) -> list:
    recent = history[-MAX_CONTEXT_MESSAGES:]
    return [
        {"role": msg.get("role", "user"), "parts": msg.get("parts", [])}
        for msg in recent
    ]


def encode_image_file(file_path: str) -> tuple[str, str]:
    mime_type, _ = mimetypes.guess_type(file_path)
    if not mime_type or not mime_type.startswith("image/"):
        mime_type = "image/jpeg"

    try:
        from PIL import Image  # type: ignore

        with Image.open(file_path) as img:
            img = img.convert("RGB")
            w, h = img.size
            largest = max(w, h)
            if largest > MAX_IMAGE_SIDE:
                scale = MAX_IMAGE_SIDE / float(largest)
                img = img.resize(
                    (max(1, int(w * scale)), max(1, int(h * scale))),
                    Image.Resampling.LANCZOS,
                )
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=82, optimize=True)
            return "image/jpeg", base64.b64encode(buf.getvalue()).decode("utf-8")
    except Exception:
        with open(file_path, "rb") as f:
            b64_data = base64.b64encode(f.read()).decode("utf-8")
        return mime_type, b64_data


def build_document_gemini_parts(file_path: str) -> tuple[list[dict] | None, str | None]:
    ext = os.path.splitext(file_path)[1].lower()
    filename = os.path.basename(file_path)

    if ext == ".pdf":
        with open(file_path, "rb") as f:
            b64_pdf = base64.b64encode(f.read()).decode("utf-8")
        return [
            {
                "inline_data": {
                    "mime_type": "application/pdf",
                    "data": b64_pdf,
                }
            }
        ], None

    if ext == ".docx":
        try:
            import docx  # type: ignore

            doc = docx.Document(file_path)
            paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
            content = "\n".join(paragraphs)
            if not content:
                return None, f"`{filename}` mein readable text nahi mila bhai."
            if len(content) > MAX_TEXT_CHARS:
                content = content[:MAX_TEXT_CHARS] + "\n\n[...truncated for brevity...]"
            return [{"text": f"[Attached Document: {filename}]\n{content}"}], None
        except ImportError:
            return (
                None,
                "DOCX padhne ke liye `python-docx` package install karna padega (.venv mein `pip install python-docx`).",
            )
        except Exception as ex:
            return None, f"`{filename}` DOCX read nahi ho paya: {ex}"

    if ext in TEXT_DOC_EXTENSIONS:
        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            if not content.strip():
                return None, f"`{filename}` khaali lag raha hai bhai."
            if len(content) > MAX_TEXT_CHARS:
                content = content[:MAX_TEXT_CHARS] + "\n\n[...truncated for brevity...]"
            return [{"text": f"[Attached Document: {filename}]\n{content}"}], None
        except Exception as ex:
            return None, f"`{filename}` read nahi ho paya: {ex}"

    return None, f"`{ext}` format abhi supported nahi hai bhai. PDF, TXT, MD, CSV, JSON, PY, ya DOCX bhej."


def format_file_size(file_path: str) -> str:
    try:
        size_bytes = os.path.getsize(file_path)
        if size_bytes < 1024:
            return f"{size_bytes} B"
        if size_bytes < 1024 * 1024:
            return f"{size_bytes / 1024:.1f} KB"
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    except Exception:
        return ""


def main(page: ft.Page):
    page.title = "Dixit"
    page.theme_mode = ft.ThemeMode.SYSTEM
    page.padding = 0

    chat_history = load_history()
    chat_list = ft.ListView(expand=True, spacing=12, auto_scroll=True, padding=15)
    last_rendered_day = {"label": None}

    attachments: list[dict] = []

    preview_items_row = ft.Row(
        spacing=8,
        scroll=ft.ScrollMode.AUTO,
        expand=True,
    )
    preview_summary_text = ft.Text(
        "",
        size=12,
        weight=ft.FontWeight.W_500,
    )

    def refresh_preview_bar():
        preview_items_row.controls.clear()
        if not attachments:
            preview_bar.visible = False
            return

        img_count = sum(1 for a in attachments if a["kind"] == "image")
        doc_count = sum(1 for a in attachments if a["kind"] == "doc")
        parts_label = []
        if img_count:
            parts_label.append(f"{img_count} photo{'s' if img_count > 1 else ''}")
        if doc_count:
            parts_label.append(f"{doc_count} doc{'s' if doc_count > 1 else ''}")
        preview_summary_text.value = f"Selected ({len(attachments)}/{MAX_ATTACHMENTS}): " + ", ".join(parts_label)

        for idx, item in enumerate(attachments):
            def make_remove_handler(i: int):
                def _remove(e):
                    if 0 <= i < len(attachments):
                        attachments.pop(i)
                        refresh_preview_bar()
                        page.update()
                return _remove

            if item["kind"] == "image":
                chip = ft.Container(
                    width=62,
                    height=62,
                    border_radius=10,
                    clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                    content=ft.Stack(
                        expand=True,
                        controls=[
                            ft.Image(
                                src=item["path"],
                                width=62,
                                height=62,
                                fit=ft.BoxFit.COVER,
                            ),
                            ft.Container(
                                right=2,
                                top=2,
                                bgcolor=ft.Colors.with_opacity(0.65, ft.Colors.BLACK),
                                border_radius=10,
                                padding=2,
                                content=ft.Icon(
                                    icon=ft.Icons.CLOSE_ROUNDED,
                                    size=14,
                                    color=ft.Colors.WHITE,
                                ),
                                on_click=make_remove_handler(idx),
                            ),
                        ],
                    ),
                )
            else:
                chip = ft.Container(
                    padding=ft.Padding(left=8, right=6, top=6, bottom=6),
                    border_radius=10,
                    bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                    content=ft.Row(
                        spacing=6,
                        tight=True,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Icon(
                                icon=ft.Icons.DESCRIPTION_ROUNDED,
                                size=20,
                                color=ft.Colors.PRIMARY,
                            ),
                            ft.Text(
                                item["name"],
                                size=12,
                                max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS,
                                width=95,
                            ),
                            ft.Icon(
                                icon=ft.Icons.CLOSE_ROUNDED,
                                size=15,
                                on_click=make_remove_handler(idx),
                            ),
                        ],
                    ),
                )
            preview_items_row.controls.append(chip)

        preview_bar.visible = True

    def clear_attachment(e=None):
        attachments.clear()
        refresh_preview_bar()
        if e is not None:
            page.update()

    preview_bar = ft.Container(
        visible=False,
        padding=ft.Padding(left=12, right=8, top=6, bottom=6),
        bgcolor=ft.Colors.SURFACE_CONTAINER,
        content=ft.Column(
            spacing=6,
            tight=True,
            controls=[
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        preview_summary_text,
                        ft.IconButton(
                            icon=ft.Icons.CLOSE_ROUNDED,
                            tooltip="Clear all attachments",
                            on_click=clear_attachment,
                        ),
                    ],
                ),
                preview_items_row,
            ],
        ),
    )

    file_picker = ft.FilePicker()
    page.services.append(file_picker)

    def _add_picked_files(files, kind: str):
        if not files:
            return
        remaining = MAX_ATTACHMENTS - len(attachments)
        if remaining <= 0:
            return
        existing_paths = {a["path"] for a in attachments}
        added = 0
        for chosen in files:
            if added >= remaining:
                break
            if chosen.path and chosen.path not in existing_paths:
                attachments.append(
                    {
                        "kind": kind,
                        "path": chosen.path,
                        "name": chosen.name or os.path.basename(chosen.path),
                    }
                )
                existing_paths.add(chosen.path)
                added += 1
        if added > 0:
            refresh_preview_bar()
            page.update()

    async def pick_image(e):
        files = await file_picker.pick_files(
            allow_multiple=True,
            file_type=ft.FilePickerFileType.IMAGE,
        )
        _add_picked_files(files, "image")

    async def pick_document(e):
        files = await file_picker.pick_files(
            allow_multiple=True,
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=SUPPORTED_DOC_EXTENSIONS,
        )
        _add_picked_files(files, "doc")

    def maybe_add_day_divider(date_iso: str | None):
        day_label = format_chat_day_label(date_iso or current_date_iso())
        if last_rendered_day["label"] == day_label:
            return
        last_rendered_day["label"] = day_label
        chat_list.controls.append(
            ft.Row(
                alignment=ft.MainAxisAlignment.CENTER,
                controls=[
                    ft.Container(
                        padding=ft.Padding(left=12, right=12, top=4, bottom=4),
                        border_radius=12,
                        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                        content=ft.Text(
                            day_label,
                            size=11.5,
                            weight=ft.FontWeight.W_500,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        ),
                    )
                ],
            )
        )

    def build_timestamp_footer(ts_text: str, fg_color) -> ft.Row:
        return ft.Row(
            alignment=ft.MainAxisAlignment.END,
            tight=True,
            controls=[
                ft.Text(
                    ts_text,
                    size=10.5,
                    color=ft.Colors.with_opacity(0.68, fg_color),
                )
            ],
        )

    def build_bubble_row(content_control: ft.Control, is_user: bool) -> ft.Row:
        return ft.Row(
            alignment=ft.MainAxisAlignment.END if is_user else ft.MainAxisAlignment.START,
            controls=[
                ft.Container(
                    content=content_control,
                    bgcolor=ft.Colors.PRIMARY if is_user else ft.Colors.SECONDARY_CONTAINER,
                    padding=ft.Padding(left=12, right=12, top=10, bottom=7),
                    border_radius=16,
                    width=280,
                )
            ],
        )

    def build_doc_card(doc_name: str, doc_path: str | None, fg_color) -> ft.Container:
        size_str = format_file_size(doc_path) if doc_path else ""
        subtitle = f"Document • {size_str}" if size_str else "Document"
        return ft.Container(
            padding=10,
            border_radius=12,
            bgcolor=ft.Colors.with_opacity(0.14, fg_color),
            content=ft.Row(
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(
                        icon=ft.Icons.DESCRIPTION_ROUNDED,
                        color=fg_color,
                        size=22,
                    ),
                    ft.Column(
                        spacing=2,
                        tight=True,
                        expand=True,
                        controls=[
                            ft.Text(
                                doc_name,
                                color=fg_color,
                                size=13,
                                weight=ft.FontWeight.W_600,
                                max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                            ft.Text(
                                subtitle,
                                color=ft.Colors.with_opacity(0.8, fg_color),
                                size=11,
                            ),
                        ],
                    ),
                ],
            ),
        )

    def add_bubble(
        text: str,
        is_user: bool,
        image_paths: list[str] | None = None,
        docs: list[dict] | None = None,
        timestamp: str | None = None,
        date_iso: str | None = None,
    ):
        maybe_add_day_divider(date_iso)
        items = []
        fg_color = ft.Colors.ON_PRIMARY if is_user else ft.Colors.ON_SECONDARY_CONTAINER
        ts_str = timestamp if timestamp is not None else current_timestamp()

        valid_imgs = [p for p in (image_paths or []) if p and os.path.exists(p)]
        if len(valid_imgs) == 1:
            items.append(
                ft.Image(
                    src=valid_imgs[0],
                    width=256,
                    height=220,
                    fit=ft.BoxFit.COVER,
                    border_radius=12,
                )
            )
        elif len(valid_imgs) > 1:
            thumb_grid = ft.Row(
                wrap=True,
                spacing=6,
                run_spacing=6,
                controls=[
                    ft.Image(
                        src=img_p,
                        width=80,
                        height=80,
                        fit=ft.BoxFit.COVER,
                        border_radius=8,
                    )
                    for img_p in valid_imgs
                ],
            )
            items.append(thumb_grid)

        for d in docs or []:
            items.append(build_doc_card(d.get("name", "Document"), d.get("path"), fg_color))

        txt_control = None
        if text:
            txt_control = ft.Text(
                text,
                color=fg_color,
                size=15,
                selectable=True,
            )
            items.append(txt_control)

        if ts_str:
            items.append(build_timestamp_footer(ts_str, fg_color))

        bubble_content = (
            ft.Column(spacing=6, tight=True, controls=items)
            if len(items) > 1
            else items[0]
        )
        chat_list.controls.append(build_bubble_row(bubble_content, is_user))
        return txt_control

    def create_typing_wave_bubble():
        maybe_add_day_divider(current_date_iso())
        dot_color = ft.Colors.ON_SECONDARY_CONTAINER
        dots = [
            ft.Container(
                width=9,
                height=9,
                border_radius=5,
                bgcolor=dot_color,
                offset=ft.Offset(0, 0),
                scale=1.0,
                animate_offset=ft.Animation(160, ft.AnimationCurve.EASE_IN_OUT),
                animate_scale=ft.Animation(160, ft.AnimationCurve.EASE_IN_OUT),
            )
            for _ in range(3)
        ]
        wave_row = ft.Row(
            spacing=7,
            alignment=ft.MainAxisAlignment.CENTER,
            controls=dots,
        )
        bubble_container = ft.Container(
            content=wave_row,
            bgcolor=ft.Colors.SECONDARY_CONTAINER,
            padding=ft.Padding(left=16, right=16, top=14, bottom=14),
            border_radius=16,
        )
        row_control = ft.Row(
            alignment=ft.MainAxisAlignment.START,
            controls=[bubble_container],
        )
        chat_list.controls.append(row_control)

        stop_event = threading.Event()

        async def animate_wave():
            phase = 0.0
            while not stop_event.is_set():
                for idx, dot in enumerate(dots):
                    s = math.sin(phase - idx * 0.9)
                    y_pos = -1.15 * max(0.0, s) + 0.25 * max(0.0, -s)
                    dot.offset = ft.Offset(0, y_pos)
                    dot.scale = 1.25 if s > 0.4 else 0.92
                try:
                    page.update()
                except Exception:
                    break
                phase += 0.55
                await asyncio.sleep(0.14)

        def finish_with_text(final_text: str, ts_str: str | None = None):
            stop_event.set()
            fg_color = ft.Colors.ON_SECONDARY_CONTAINER
            reply_ts = ts_str or current_timestamp()
            txt_control = ft.Text(
                final_text,
                color=fg_color,
                size=15,
                selectable=True,
            )
            bubble_body = ft.Column(
                spacing=4,
                tight=True,
                controls=[
                    txt_control,
                    build_timestamp_footer(reply_ts, fg_color),
                ],
            )
            row_control.controls = [
                ft.Container(
                    content=bubble_body,
                    bgcolor=ft.Colors.SECONDARY_CONTAINER,
                    padding=ft.Padding(left=12, right=12, top=10, bottom=7),
                    border_radius=16,
                    width=280,
                )
            ]

        page.run_task(animate_wave)
        return stop_event, finish_with_text

    def render_saved_chat():
        chat_list.controls.clear()
        last_rendered_day["label"] = None
        first_saved_date = next(
            (m.get("date") for m in chat_history if m.get("date")),
            current_date_iso(),
        )
        add_bubble(STARTER_GREETING, is_user=False, date_iso=first_saved_date)
        for msg in chat_history:
            role = msg.get("role")
            parts = msg.get("parts", [])
            saved_ts = msg.get("timestamp", "")
            saved_date = msg.get("date") or current_date_iso()
            text = ""
            for p in parts:
                if "text" in p:
                    text = p["text"]
                    break
            if text:
                add_bubble(
                    text,
                    is_user=(role == "user"),
                    timestamp=saved_ts,
                    date_iso=saved_date,
                )

    def clear_chat(e):
        chat_history.clear()
        save_history(chat_history)
        clear_attachment()
        render_saved_chat()
        page.update()

    key_field = ft.TextField(
        label="Gemini API Key",
        password=True,
        can_reveal_password=True,
        value=_load_saved_device_key(),
    )

    def close_key_dialog(e=None):
        key_dialog.open = False
        page.update()

    def save_key_from_dialog(e=None):
        entered = (key_field.value or "").strip()
        _save_device_key(entered)
        key_dialog.open = False
        page.update()

    key_dialog = ft.AlertDialog(
        modal=True,
        title=ft.Text("Set Gemini API Key"),
        content=ft.Column(
            tight=True,
            spacing=8,
            controls=[
                ft.Text(
                    "Is device par Gemini API key save kar le bhai:",
                    size=13,
                ),
                key_field,
            ],
        ),
        actions=[
            ft.TextButton("Cancel", on_click=close_key_dialog),
            ft.Button("Save Key", on_click=save_key_from_dialog),
        ],
    )
    page.overlay.append(key_dialog)

    def open_key_dialog(e):
        key_field.value = _load_saved_device_key() or load_api_key()
        key_dialog.open = True
        page.update()

    page.appbar = ft.AppBar(
        title=ft.Text("Dixit", weight=ft.FontWeight.BOLD),
        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
        actions=[
            ft.IconButton(
                icon=ft.Icons.KEY_ROUNDED,
                tooltip="Set Gemini API Key",
                on_click=open_key_dialog,
            ),
            ft.IconButton(
                icon=ft.Icons.DELETE_OUTLINE_ROUNDED,
                tooltip="Clear Chat",
                on_click=clear_chat,
            ),
        ],
    )

    render_saved_chat()

    def set_inputs_enabled(enabled: bool):
        user_input.disabled = not enabled
        send_btn.disabled = not enabled
        attach_photo_btn.disabled = not enabled
        attach_doc_btn.disabled = not enabled

    def fetch_reply(
        user_text: str,
        batch_attachments: list[dict],
        user_ts: str,
        user_date: str,
        stop_event: threading.Event,
        finish_with_text,
    ):
        user_parts = []
        img_items = [a for a in batch_attachments if a["kind"] == "image" and a.get("path")]
        doc_items = [a for a in batch_attachments if a["kind"] == "doc" and a.get("path")]

        for img in img_items:
            try:
                mime_type, b64_data = encode_image_file(img["path"])
                user_parts.append(
                    {
                        "inline_data": {
                            "mime_type": mime_type,
                            "data": b64_data,
                        }
                    }
                )
            except Exception as ex:
                finish_with_text(f"`{img.get('name', 'Photo')}` read nahi ho payi bhai! (Error: {ex})")
                stop_event.set()
                set_inputs_enabled(True)
                page.update()
                return

        for doc in doc_items:
            doc_parts, doc_err = build_document_gemini_parts(doc["path"])
            if doc_err or not doc_parts:
                finish_with_text(doc_err or f"`{doc.get('name', 'Document')}` read nahi ho paya bhai!")
                stop_event.set()
                set_inputs_enabled(True)
                page.update()
                return
            user_parts.extend(doc_parts)

        if img_items and doc_items:
            default_prompt = (
                f"In {len(img_items)} photos aur {len(doc_items)} documents ko check kar, main baatein bata, aur apna honest reaction de!"
            )
        elif len(img_items) > 1:
            default_prompt = f"In {len(img_items)} photos ko judge kar aur apna honest reaction de!"
        elif len(img_items) == 1:
            default_prompt = "Is photo ko judge kar aur apna honest reaction de!"
        elif len(doc_items) > 1:
            names_preview = ", ".join(d.get("name", "file") for d in doc_items[:5])
            default_prompt = (
                f"In {len(doc_items)} documents ({names_preview}) ko check kar, main baatein bata, aur apna reaction de!"
            )
        elif len(doc_items) == 1:
            d_name = doc_items[0].get("name", "file")
            default_prompt = (
                f"Is document ({d_name}) ko check kar, main baatein bata, aur apna reaction de!"
            )
        else:
            default_prompt = ""

        prompt_text = user_text or default_prompt
        if prompt_text:
            user_parts.append({"text": prompt_text})

        active_key = load_api_key()
        if not active_key:
            finish_with_text(
                "GEMINI_API_KEY set nahi hai bhai! Upar key icon tap karke key daal ya .env mein set kar."
            )
            stop_event.set()
            set_inputs_enabled(True)
            page.update()
            return

        request_headers = {
            "Content-Type": "application/json",
            "X-goog-api-key": active_key,
        }

        chat_history.append(
            {
                "role": "user",
                "parts": user_parts,
                "timestamp": user_ts,
                "date": user_date,
            }
        )
        save_history(chat_history)

        payload = {
            "system_instruction": {"parts": [{"text": get_dynamic_system_prompt()}]},
            "contents": build_api_contents(chat_history),
        }

        has_heavy_media = bool(img_items or doc_items)
        req_timeout = 35 if has_heavy_media else 20

        last_err = None
        success = False

        for model in MODELS:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            try:
                res = requests.post(
                    url, headers=request_headers, json=payload, timeout=req_timeout
                )
                if res.status_code in (429, 503):
                    last_err = f"{res.status_code} on {model}"
                    time.sleep(0.3)
                    continue
                if not res.ok:
                    last_err = f"{res.status_code} on {model}: {res.text[:180]}"
                    continue
                data = res.json()
                parts = data["candidates"][0]["content"]["parts"]
                bot_reply = next(
                    (p["text"].strip() for p in parts if "text" in p and p["text"].strip()),
                    "",
                )
                if not bot_reply:
                    last_err = f"Empty text response from {model}"
                    continue
                reply_ts = current_timestamp()
                reply_date = current_date_iso()
                chat_history.append(
                    {
                        "role": "model",
                        "parts": [{"text": bot_reply}],
                        "timestamp": reply_ts,
                        "date": reply_date,
                    }
                )
                save_history(chat_history)
                finish_with_text(bot_reply, reply_ts)
                success = True
                break
            except Exception as ex:
                last_err = ex

        if not success:
            chat_history.pop()
            save_history(chat_history)
            finish_with_text(f"Arey yaar, network hang ho gaya lagta hai! (Error: {last_err})")

        stop_event.set()
        set_inputs_enabled(True)
        page.update()

    def send_message(e):
        text = (user_input.value or "").strip()
        batch_attachments = list(attachments)

        if not text and not batch_attachments:
            return

        img_paths = [a["path"] for a in batch_attachments if a["kind"] == "image" and a.get("path")]
        doc_list = [a for a in batch_attachments if a["kind"] == "doc" and a.get("path")]

        user_ts = current_timestamp()
        user_date = current_date_iso()
        user_input.value = ""
        clear_attachment()
        set_inputs_enabled(False)

        add_bubble(
            text,
            is_user=True,
            image_paths=img_paths,
            docs=doc_list,
            timestamp=user_ts,
            date_iso=user_date,
        )
        stop_event, finish_with_text = create_typing_wave_bubble()
        page.update()

        threading.Thread(
            target=fetch_reply,
            args=(text, batch_attachments, user_ts, user_date, stop_event, finish_with_text),
            daemon=True,
        ).start()

    attach_photo_btn = ft.IconButton(
        icon=ft.Icons.ADD_PHOTO_ALTERNATE_ROUNDED,
        icon_color=ft.Colors.PRIMARY,
        tooltip="Upload Photos (up to 15)",
        on_click=pick_image,
    )
    attach_doc_btn = ft.IconButton(
        icon=ft.Icons.ATTACH_FILE_ROUNDED,
        icon_color=ft.Colors.PRIMARY,
        tooltip="Upload Documents (up to 15)",
        on_click=pick_document,
    )
    user_input = ft.TextField(
        hint_text="Bol bhai, ya photo/doc bhej...",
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
        content=ft.Column(
            spacing=6,
            tight=True,
            controls=[
                preview_bar,
                ft.Row(
                    spacing=2,
                    controls=[attach_photo_btn, attach_doc_btn, user_input, send_btn],
                ),
            ],
        ),
    )

    page.add(
        ft.Column(
            expand=True,
            controls=[chat_list, input_bar],
        )
    )


ft.run(main)