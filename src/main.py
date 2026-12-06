import os
import json
import math
import time
import asyncio
import threading
import requests
import flet as ft

from media import (
    SUPPORTED_DOC_EXTENSIONS,
    build_document_gemini_parts,
    encode_audio_file,
    encode_image_file,
    format_file_size,
)
from persona import (
    MAX_MEMORIES,
    STARTER_GREETING,
    VIBE_CHIPS,
    current_date_iso,
    current_timestamp,
    format_chat_day_label,
    get_ambient_status,
    get_dynamic_system_prompt,
)
from storage import (
    export_backup_json,
    format_memory_snippet,
    get_session,
    import_backup_json,
    load_api_key,
    load_history,
    load_memories,
    load_saved_device_key,
    new_voice_note_path,
    reset_session,
    save_device_key,
    save_history,
    save_memories,
)

MAX_ATTACHMENTS = 15
MAX_CONTEXT_MESSAGES = 10
MAX_BUBBLE_WIDTH = 310

MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
]


def make_bubble_radius(is_user: bool):
    top_left = 18 if is_user else 5
    top_right = 5 if is_user else 18
    try:
        return ft.BorderRadius(top_left, top_right, 18, 18)
    except TypeError:
        return ft.BorderRadius(
            top_left=top_left,
            top_right=top_right,
            bottom_left=18,
            bottom_right=18,
        )


def make_user_bubble_gradient():
    try:
        return ft.LinearGradient(
            begin=ft.Alignment(-1.0, -1.0),
            end=ft.Alignment(1.0, 1.0),
            colors=["#1565C0", "#0B57D0", "#1E88E5"],
        )
    except Exception:
        return None


def make_rich_or_plain_text(content: str, color, size: float = 15.0, selectable: bool = True):
    has_markdown_syntax = any(
        token in content for token in ("**", "##", "- ", "* ", "`")
    )
    if has_markdown_syntax and hasattr(ft, "Markdown"):
        try:
            return ft.Markdown(
                content,
                selectable=selectable,
                extension_set=getattr(ft.MarkdownExtensionSet, "GITHUB_WEB", None),
            )
        except Exception:
            pass
    return ft.Text(
        content,
        color=color,
        size=size,
        selectable=selectable,
    )


def speak_text_async(text: str):
    def _worker():
        try:
            import pyttsx3  # type: ignore

            engine = pyttsx3.init()
            engine.setProperty("rate", 172)
            engine.say(text)
            engine.runAndWait()
        except Exception:
            pass

    threading.Thread(target=_worker, daemon=True).start()


def build_api_contents(history: list) -> list:
    recent = history[-MAX_CONTEXT_MESSAGES:]
    return [
        {"role": msg.get("role", "user"), "parts": list(msg.get("parts", []))}
        for msg in recent
    ]


def main(page: ft.Page):
    page.title = "Dixit"
    page.theme_mode = ft.ThemeMode.SYSTEM
    page.padding = 0

    chat_history = load_history()
    memories = load_memories()
    cid_mode_state = {"active": False}
    recording_state = {"active": False, "path": None}
    drawer_state = {"open": False}
    last_rendered_day = {"label": None}
    last_request_cache: dict = {}
    active_audio_players: list = []
    attachments: list[dict] = []

    user_gradient = make_user_bubble_gradient()

    def show_snack(msg: str, duration: int = 1800):
        snack = ft.SnackBar(content=ft.Text(msg), duration=duration)
        page.overlay.append(snack)
        snack.open = True
        page.update()

    status_text = ft.Text(
        get_ambient_status(),
        size=11.5,
        color=ft.Colors.ON_SURFACE_VARIANT,
        max_lines=1,
        overflow=ft.TextOverflow.ELLIPSIS,
    )
    presence_dot = ft.Container(
        width=9,
        height=9,
        border_radius=5,
        bgcolor=ft.Colors.GREEN_400,
    )
    cid_badge = ft.Container(
        visible=False,
        padding=ft.Padding(left=7, right=7, top=2, bottom=2),
        border_radius=10,
        bgcolor=ft.Colors.with_opacity(0.2, ft.Colors.AMBER),
        border=ft.Border.all(1, ft.Colors.with_opacity(0.5, ft.Colors.AMBER)),
        content=ft.Text(
            "CID",
            size=10,
            weight=ft.FontWeight.BOLD,
            color=ft.Colors.AMBER,
        ),
    )

    def sync_header_state(custom_subtitle: str | None = None):
        is_cid = cid_mode_state["active"]
        cid_badge.visible = is_cid
        if custom_subtitle:
            status_text.value = custom_subtitle
        elif is_cid:
            status_text.value = "CID Detective Mode • Barikiyaan scan"
        else:
            status_text.value = get_ambient_status()

        if recording_state["active"]:
            presence_dot.bgcolor = ft.Colors.RED_400
        elif is_cid:
            presence_dot.bgcolor = ft.Colors.AMBER
        else:
            presence_dot.bgcolor = ft.Colors.GREEN_400

    # --- Lightbox for Images ---
    lightbox_image = ft.Image(
        src="",
        width=360,
        height=420,
        fit=ft.BoxFit.CONTAIN,
        border_radius=12,
    )

    def close_lightbox(e=None):
        lightbox_dialog.open = False
        page.update()

    lightbox_dialog = ft.AlertDialog(
        modal=False,
        content=ft.Container(
            padding=4,
            content=ft.Column(
                tight=True,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[lightbox_image],
            ),
        ),
        actions=[ft.TextButton("Close", on_click=close_lightbox)],
    )
    page.overlay.append(lightbox_dialog)

    def open_lightbox(img_path: str):
        lightbox_image.src = img_path
        lightbox_dialog.open = True
        page.update()

    # --- Memory Vault + Search + Backup/Restore ---
    memory_search_input = ft.TextField(
        hint_text="Search memories...",
        prefix_icon=ft.Icons.SEARCH_ROUNDED,
        dense=True,
        on_change=lambda e: (refresh_memory_list(), page.update()),
    )
    new_memory_input = ft.TextField(
        label="Add a memory / inside joke",
        hint_text="e.g., Ashu wears grey sneakers & loves cricket",
    )
    memory_list_col = ft.Column(
        spacing=6,
        tight=True,
        scroll=ft.ScrollMode.AUTO,
        height=210,
    )

    def refresh_memory_list():
        memory_list_col.controls.clear()
        query = (memory_search_input.value or "").strip().lower()
        filtered = [
            (idx, mem)
            for idx, mem in enumerate(memories)
            if not query or query in mem.lower()
        ]
        if not filtered:
            empty_msg = (
                "Koi matching memory nahi mili bhai."
                if query
                else "Abhi koi memory save nahi hai. Kisi chat bubble par 📌 tap kar ya yahan add kar."
            )
            memory_list_col.controls.append(
                ft.Text(
                    empty_msg,
                    size=12.5,
                    color=ft.Colors.ON_SURFACE_VARIANT,
                )
            )
            return

        for idx, mem in filtered:
            def make_del(i: int):
                def _del(e):
                    if 0 <= i < len(memories):
                        memories.pop(i)
                        save_memories(memories)
                        refresh_memory_list()
                        page.update()
                return _del

            memory_list_col.controls.append(
                ft.Container(
                    padding=8,
                    border_radius=12,
                    bgcolor=ft.Colors.SURFACE_CONTAINER,
                    border=ft.Border.all(1, ft.Colors.with_opacity(0.08, ft.Colors.OUTLINE)),
                    content=ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Text(mem, size=12.5, expand=True),
                            ft.IconButton(
                                icon=ft.Icons.DELETE_OUTLINE_ROUNDED,
                                icon_size=18,
                                on_click=make_del(idx),
                            ),
                        ],
                    ),
                )
            )

    def add_memory_note(note: str):
        clean = format_memory_snippet(note, limit=140)
        if not clean:
            return
        if clean not in memories:
            memories.insert(0, clean)
            del memories[MAX_MEMORIES:]
            save_memories(memories)
        refresh_memory_list()
        show_snack("Dikshu ne yaad rakh liya 📌", duration=1600)

    def add_memory_from_dialog(e=None):
        val = (new_memory_input.value or "").strip()
        if val:
            new_memory_input.value = ""
            add_memory_note(val)

    backup_json_field = ft.TextField(
        label="Backup JSON (Copy or Paste to Restore)",
        multiline=True,
        min_lines=5,
        max_lines=8,
        text_size=11.5,
    )

    def close_backup_dialog(e=None):
        backup_dialog.open = False
        page.update()

    def handle_import_backup(e):
        raw = (backup_json_field.value or "").strip()
        if not raw:
            show_snack("Pehle backup JSON paste kar bhai!")
            return
        try:
            restored_mems, restored_hist = import_backup_json(raw)
            memories.clear()
            memories.extend(restored_mems)
            chat_history.clear()
            chat_history.extend(restored_hist)
            refresh_memory_list()
            render_saved_chat()
            backup_dialog.open = False
            show_snack("Backup restore ho gaya! ✅")
        except Exception as ex:
            show_snack(f"Invalid backup JSON: {ex}", duration=2600)

    backup_dialog = ft.AlertDialog(
        modal=True,
        title=ft.Text("Backup & Restore"),
        content=ft.Container(
            width=340,
            content=ft.Column(
                tight=True,
                spacing=8,
                controls=[
                    ft.Text(
                        "Copy this JSON to save your memories & chat, or paste an older backup below to restore:",
                        size=12,
                        color=ft.Colors.ON_SURFACE_VARIANT,
                    ),
                    backup_json_field,
                ],
            ),
        ),
        actions=[
            ft.TextButton("Close", on_click=close_backup_dialog),
            ft.Button("Restore JSON", on_click=handle_import_backup),
        ],
    )
    page.overlay.append(backup_dialog)

    def open_backup_dialog(e):
        backup_json_field.value = export_backup_json(memories, chat_history)
        memory_dialog.open = False
        backup_dialog.open = True
        page.update()

    def close_memory_dialog(e=None):
        memory_dialog.open = False
        page.update()

    memory_dialog = ft.AlertDialog(
        modal=True,
        title=ft.Text("Dikshu Memory Vault"),
        content=ft.Container(
            width=340,
            content=ft.Column(
                tight=True,
                spacing=8,
                controls=[
                    memory_search_input,
                    ft.Row(
                        spacing=6,
                        controls=[
                            ft.Container(expand=True, content=new_memory_input),
                            ft.IconButton(
                                icon=ft.Icons.ADD_CIRCLE_ROUNDED,
                                icon_color=ft.Colors.PRIMARY,
                                on_click=add_memory_from_dialog,
                            ),
                        ],
                    ),
                    ft.Divider(height=1),
                    memory_list_col,
                ],
            ),
        ),
        actions=[
            ft.TextButton("Backup / Restore", on_click=open_backup_dialog),
            ft.TextButton("Done", on_click=close_memory_dialog),
        ],
    )
    page.overlay.append(memory_dialog)

    def open_memory_dialog(e):
        memory_search_input.value = ""
        refresh_memory_list()
        memory_dialog.open = True
        page.update()

    # --- Chat List, Hero Intro Card & Scroll-to-Bottom Pill ---
    async def scroll_to_bottom(e=None):
        try:
            await chat_list.scroll_to(offset=-1, duration=240)
        except Exception:
            try:
                chat_list.scroll_to(-1)
            except Exception:
                pass
        scroll_down_btn.visible = False
        page.update()

    def on_chat_scroll(e):
        try:
            pixels = getattr(e, "pixels", None)
            max_extent = getattr(e, "max_scroll_extent", None)
            if pixels is not None and max_extent is not None:
                far_up = (max_extent - pixels) > 140
                if scroll_down_btn.visible != far_up:
                    scroll_down_btn.visible = far_up
                    page.update()
        except Exception:
            pass

    chat_list = ft.ListView(
        expand=True,
        spacing=12,
        auto_scroll=True,
        padding=ft.Padding(left=14, right=14, top=14, bottom=18),
        on_scroll=on_chat_scroll,
    )

    scroll_down_btn = ft.Container(
        visible=False,
        right=16,
        bottom=14,
        border_radius=20,
        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
        border=ft.Border.all(1, ft.Colors.with_opacity(0.16, ft.Colors.OUTLINE)),
        padding=8,
        on_click=scroll_to_bottom,
        content=ft.Icon(
            ft.Icons.KEYBOARD_ARROW_DOWN_ROUNDED,
            size=20,
            color=ft.Colors.ON_SURFACE,
        ),
    )

    hero_intro_card = ft.Container(
        padding=14,
        border_radius=18,
        bgcolor=ft.Colors.with_opacity(0.75, ft.Colors.SURFACE_CONTAINER),
        border=ft.Border.all(1, ft.Colors.with_opacity(0.1, ft.Colors.OUTLINE)),
        content=ft.Column(
            spacing=10,
            tight=True,
            controls=[
                ft.Row(
                    spacing=10,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Container(
                            width=42,
                            height=42,
                            border_radius=21,
                            gradient=user_gradient,
                            bgcolor=ft.Colors.PRIMARY,
                            alignment=ft.Alignment(0, 0),
                            content=ft.Text(
                                "D",
                                color=ft.Colors.WHITE,
                                weight=ft.FontWeight.BOLD,
                                size=18,
                            ),
                        ),
                        ft.Column(
                            spacing=1,
                            tight=True,
                            expand=True,
                            controls=[
                                ft.Text(
                                    "Dikshu • Cousin & CID Buddy",
                                    weight=ft.FontWeight.W_600,
                                    size=14,
                                ),
                                ft.Text(
                                    "Tap a vibe below or drop a photo, doc, or voice note.",
                                    size=11.5,
                                    color=ft.Colors.ON_SURFACE_VARIANT,
                                ),
                            ],
                        ),
                    ],
                ),
            ],
        ),
    )

    chat_stage = ft.Container(
        expand=True,
        content=ft.Stack(
            expand=True,
            controls=[
                chat_list,
                scroll_down_btn,
            ],
        ),
    )

    # --- Attachments, Drawer & Composer Controls ---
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

    vibe_row = ft.Row(
        spacing=6,
        scroll=ft.ScrollMode.AUTO,
        controls=[],
    )
    plus_btn = ft.IconButton(
        icon=ft.Icons.ADD_ROUNDED,
        icon_color=ft.Colors.ON_SURFACE_VARIANT,
        tooltip="More options & attachments",
    )
    user_input = ft.TextField(
        hint_text="Message Dikshu...",
        expand=True,
        border=ft.OutlineInputBorder(border_radius=24),
        content_padding=ft.Padding(left=14, right=14, top=10, bottom=10),
    )
    mic_inline_btn = ft.IconButton(
        icon=ft.Icons.MIC_ROUNDED,
        icon_color=ft.Colors.PRIMARY,
        tooltip="Record or Attach Voice Note",
    )
    send_btn = ft.IconButton(
        visible=False,
        icon=ft.Icons.SEND_ROUNDED,
        icon_color=ft.Colors.PRIMARY,
        tooltip="Send message",
    )
    cid_drawer_btn = ft.IconButton(
        icon=ft.Icons.SEARCH_ROUNDED,
        icon_color=ft.Colors.ON_SURFACE_VARIANT,
        tooltip="Toggle CID Case Mode",
    )

    def sync_composer_controls():
        has_text = bool((user_input.value or "").strip())
        has_att = bool(attachments)
        show_send = has_text or has_att
        send_btn.visible = show_send
        mic_inline_btn.visible = not show_send
        vibe_row.visible = (not has_text) and (len(chat_history) <= 2)

    def refresh_preview_bar():
        preview_items_row.controls.clear()
        if not attachments:
            preview_bar.visible = False
            sync_composer_controls()
            return

        img_count = sum(1 for a in attachments if a["kind"] == "image")
        doc_count = sum(1 for a in attachments if a["kind"] == "doc")
        aud_count = sum(1 for a in attachments if a["kind"] == "audio")
        parts_label = []
        if img_count:
            parts_label.append(f"{img_count} photo{'s' if img_count > 1 else ''}")
        if doc_count:
            parts_label.append(f"{doc_count} doc{'s' if doc_count > 1 else ''}")
        if aud_count:
            parts_label.append(f"{aud_count} voice note{'s' if aud_count > 1 else ''}")
        preview_summary_text.value = (
            f"Selected ({len(attachments)}/{MAX_ATTACHMENTS}): " + ", ".join(parts_label)
        )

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
                    border_radius=12,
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
                                bgcolor=ft.Colors.with_opacity(0.68, ft.Colors.BLACK),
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
                icon_name = (
                    ft.Icons.MIC_ROUNDED if item["kind"] == "audio" else ft.Icons.DESCRIPTION_ROUNDED
                )
                chip = ft.Container(
                    padding=ft.Padding(left=8, right=6, top=6, bottom=6),
                    border_radius=12,
                    bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                    border=ft.Border.all(1, ft.Colors.with_opacity(0.08, ft.Colors.OUTLINE)),
                    content=ft.Row(
                        spacing=6,
                        tight=True,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Icon(
                                icon=icon_name,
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
        sync_composer_controls()

    def clear_attachment(e=None):
        attachments.clear()
        refresh_preview_bar()
        if e is not None:
            page.update()

    preview_bar = ft.Container(
        visible=False,
        padding=ft.Padding(left=12, right=8, top=6, bottom=6),
        border_radius=14,
        bgcolor=ft.Colors.SURFACE_CONTAINER,
        border=ft.Border.all(1, ft.Colors.with_opacity(0.08, ft.Colors.OUTLINE)),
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

    audio_recorder = None
    try:
        if hasattr(ft, "AudioRecorder"):
            audio_recorder = ft.AudioRecorder()
            page.services.append(audio_recorder)
    except Exception:
        audio_recorder = None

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

    def close_drawer_if_open():
        if drawer_state["open"]:
            drawer_state["open"] = False
            attach_drawer.visible = False
            plus_btn.icon = ft.Icons.ADD_ROUNDED

    def toggle_attach_drawer(e=None):
        drawer_state["open"] = not drawer_state["open"]
        attach_drawer.visible = drawer_state["open"]
        plus_btn.icon = ft.Icons.CLOSE_ROUNDED if drawer_state["open"] else ft.Icons.ADD_ROUNDED
        page.update()

    async def pick_image(e):
        close_drawer_if_open()
        files = await file_picker.pick_files(
            allow_multiple=True,
            file_type=ft.FilePickerFileType.IMAGE,
        )
        _add_picked_files(files, "image")

    async def pick_document(e):
        close_drawer_if_open()
        files = await file_picker.pick_files(
            allow_multiple=True,
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=SUPPORTED_DOC_EXTENSIONS,
        )
        _add_picked_files(files, "doc")

    async def toggle_voice_recording(e):
        close_drawer_if_open()
        if audio_recorder is None:
            files = await file_picker.pick_files(
                allow_multiple=False,
                file_type=ft.FilePickerFileType.AUDIO,
            )
            _add_picked_files(files, "audio")
            return

        try:
            if not recording_state["active"]:
                rec_path = new_voice_note_path()
                await audio_recorder.start_recording(output_path=rec_path)
                recording_state["active"] = True
                recording_state["path"] = rec_path
                mic_inline_btn.icon = ft.Icons.STOP_CIRCLE_ROUNDED
                mic_inline_btn.icon_color = ft.Colors.ERROR
                sync_header_state("Voice note record ho raha hai...")
                page.update()
            else:
                saved_path = await audio_recorder.stop_recording()
                target_path = saved_path or recording_state.get("path")
                recording_state["active"] = False
                recording_state["path"] = None
                mic_inline_btn.icon = ft.Icons.MIC_ROUNDED
                mic_inline_btn.icon_color = ft.Colors.PRIMARY
                sync_header_state()
                if (
                    target_path
                    and os.path.exists(target_path)
                    and os.path.getsize(target_path) > 256
                    and len(attachments) < MAX_ATTACHMENTS
                ):
                    attachments.append(
                        {
                            "kind": "audio",
                            "path": target_path,
                            "name": os.path.basename(target_path),
                        }
                    )
                    refresh_preview_bar()
                else:
                    show_snack("Mic recording empty thi—audio file pick kar le bhai.")
                    files = await file_picker.pick_files(
                        allow_multiple=False,
                        file_type=ft.FilePickerFileType.AUDIO,
                    )
                    _add_picked_files(files, "audio")
                page.update()
        except Exception:
            recording_state["active"] = False
            recording_state["path"] = None
            mic_inline_btn.icon = ft.Icons.MIC_ROUNDED
            mic_inline_btn.icon_color = ft.Colors.PRIMARY
            sync_header_state()
            files = await file_picker.pick_files(
                allow_multiple=False,
                file_type=ft.FilePickerFileType.AUDIO,
            )
            _add_picked_files(files, "audio")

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
                        border=ft.Border.all(1, ft.Colors.with_opacity(0.08, ft.Colors.OUTLINE)),
                        content=ft.Text(
                            day_label,
                            size=11,
                            weight=ft.FontWeight.W_500,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        ),
                    )
                ],
            )
        )

    def build_timestamp_footer(
        ts_text: str,
        fg_color,
        is_user: bool = False,
        speak_text: str | None = None,
        pin_text: str | None = None,
        on_retry=None,
    ) -> ft.Row:
        footer_controls: list[ft.Control] = []

        if on_retry is not None:
            footer_controls.append(
                ft.IconButton(
                    icon=ft.Icons.REFRESH_ROUNDED,
                    icon_size=14,
                    icon_color=ft.Colors.ERROR,
                    tooltip="Retry sending",
                    style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
                    on_click=on_retry,
                )
            )

        if pin_text:
            footer_controls.append(
                ft.IconButton(
                    icon=ft.Icons.PUSH_PIN_ROUNDED,
                    icon_size=13,
                    icon_color=ft.Colors.with_opacity(0.75, fg_color),
                    tooltip="Save to Dikshu Memory",
                    style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
                    on_click=lambda e, t=pin_text: add_memory_note(t),
                )
            )

        if speak_text and not is_user:
            footer_controls.append(
                ft.IconButton(
                    icon=ft.Icons.VOLUME_UP_ROUNDED,
                    icon_size=14,
                    icon_color=ft.Colors.with_opacity(0.75, fg_color),
                    tooltip="Listen aloud",
                    style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
                    on_click=lambda e, t=speak_text: speak_text_async(t),
                )
            )

        footer_controls.append(
            ft.Text(
                ts_text,
                size=10.5,
                color=ft.Colors.with_opacity(0.7, fg_color),
            )
        )

        if is_user:
            footer_controls.append(
                ft.Text(
                    "✓✓",
                    size=10.5,
                    weight=ft.FontWeight.BOLD,
                    color=ft.Colors.with_opacity(0.9, fg_color),
                )
            )

        return ft.Row(
            alignment=ft.MainAxisAlignment.END,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=4,
            tight=True,
            controls=footer_controls,
        )

    def build_bubble_row(
        content_control: ft.Control,
        is_user: bool,
        is_cid_case: bool = False,
    ) -> ft.Row:
        border_color = (
            ft.Colors.with_opacity(0.55, ft.Colors.AMBER)
            if (is_cid_case and not is_user)
            else ft.Colors.with_opacity(0.1, ft.Colors.OUTLINE)
        )
        bubble_bg = (
            ft.Colors.PRIMARY
            if is_user
            else (
                ft.Colors.with_opacity(0.95, ft.Colors.SURFACE_CONTAINER_HIGHEST)
                if is_cid_case
                else ft.Colors.SECONDARY_CONTAINER
            )
        )
        return ft.Row(
            alignment=ft.MainAxisAlignment.END if is_user else ft.MainAxisAlignment.START,
            controls=[
                ft.Container(
                    content=content_control,
                    bgcolor=None if (is_user and user_gradient) else bubble_bg,
                    gradient=user_gradient if is_user else None,
                    border=ft.Border.all(1, border_color),
                    padding=ft.Padding(left=13, right=13, top=10, bottom=7),
                    border_radius=make_bubble_radius(is_user),
                    width=MAX_BUBBLE_WIDTH,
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

    def build_audio_card(audio_name: str, audio_path: str | None, fg_color) -> ft.Container:
        size_str = format_file_size(audio_path) if audio_path else ""
        subtitle = f"Voice Note • {size_str}" if size_str else "Voice Note"
        can_play = bool(audio_path and os.path.exists(audio_path) and hasattr(ft, "Audio"))

        play_btn = ft.IconButton(
            icon=ft.Icons.PLAY_ARROW_ROUNDED if can_play else ft.Icons.GRAPHIC_EQ_ROUNDED,
            icon_color=fg_color,
            icon_size=22,
            tooltip="Play / Pause Voice Note" if can_play else "Voice Note",
            style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
        )

        if can_play:
            play_state = {"player": None, "playing": False}

            def toggle_play(e):
                try:
                    if play_state["player"] is None:
                        player = ft.Audio(
                            src=audio_path,
                            autoplay=True,
                            on_state_changed=lambda ev: _on_state(ev.data),
                        )
                        play_state["player"] = player
                        active_audio_players.append(player)
                        page.services.append(player)
                        play_state["playing"] = True
                        play_btn.icon = ft.Icons.PAUSE_ROUNDED
                        page.update()
                    elif play_state["playing"]:
                        play_state["player"].pause()
                        play_state["playing"] = False
                        play_btn.icon = ft.Icons.PLAY_ARROW_ROUNDED
                        page.update()
                    else:
                        play_state["player"].resume()
                        play_state["playing"] = True
                        play_btn.icon = ft.Icons.PAUSE_ROUNDED
                        page.update()
                except Exception:
                    show_snack("Audio play nahi ho paya is device par.")

            def _on_state(state_str):
                if str(state_str).lower() == "completed":
                    play_state["playing"] = False
                    play_btn.icon = ft.Icons.PLAY_ARROW_ROUNDED
                    try:
                        page.update()
                    except Exception:
                        pass

            play_btn.on_click = toggle_play

        return ft.Container(
            padding=10,
            border_radius=12,
            bgcolor=ft.Colors.with_opacity(0.14, fg_color),
            content=ft.Row(
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    play_btn,
                    ft.Column(
                        spacing=2,
                        tight=True,
                        expand=True,
                        controls=[
                            ft.Text(
                                audio_name,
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

    def build_cid_header_pill(fg_color) -> ft.Container:
        return ft.Container(
            padding=ft.Padding(left=8, right=8, top=3, bottom=3),
            border_radius=8,
            bgcolor=ft.Colors.with_opacity(0.18, ft.Colors.AMBER),
            border=ft.Border.all(1, ft.Colors.with_opacity(0.45, ft.Colors.AMBER)),
            content=ft.Row(
                spacing=5,
                tight=True,
                controls=[
                    ft.Icon(ft.Icons.SEARCH_ROUNDED, size=13, color=ft.Colors.AMBER),
                    ft.Text(
                        "CID CASE DOSSIER",
                        size=10,
                        weight=ft.FontWeight.BOLD,
                        color=fg_color,
                    ),
                ],
            ),
        )

    def add_bubble(
        text: str,
        is_user: bool,
        image_paths: list[str] | None = None,
        docs: list[dict] | None = None,
        audios: list[dict] | None = None,
        timestamp: str | None = None,
        date_iso: str | None = None,
        is_cid_case: bool = False,
        is_error_reply: bool = False,
    ):
        maybe_add_day_divider(date_iso)
        items: list[ft.Control] = []
        fg_color = ft.Colors.WHITE if is_user else ft.Colors.ON_SECONDARY_CONTAINER
        ts_str = timestamp if timestamp is not None else current_timestamp()

        if is_cid_case and not is_user:
            items.append(build_cid_header_pill(fg_color))

        valid_imgs = [p for p in (image_paths or []) if p and os.path.exists(p)]
        if len(valid_imgs) == 1:
            items.append(
                ft.Container(
                    border_radius=12,
                    clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                    on_click=lambda e, p=valid_imgs[0]: open_lightbox(p),
                    content=ft.Image(
                        src=valid_imgs[0],
                        width=250,
                        height=210,
                        fit=ft.BoxFit.COVER,
                    ),
                )
            )
        elif len(valid_imgs) > 1:
            thumb_grid = ft.Row(
                wrap=True,
                spacing=6,
                run_spacing=6,
                controls=[
                    ft.Container(
                        border_radius=8,
                        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                        on_click=lambda e, p=img_p: open_lightbox(p),
                        content=ft.Image(
                            src=img_p,
                            width=80,
                            height=80,
                            fit=ft.BoxFit.COVER,
                        ),
                    )
                    for img_p in valid_imgs
                ],
            )
            items.append(thumb_grid)

        for d in docs or []:
            items.append(build_doc_card(d.get("name", "Document"), d.get("path"), fg_color))

        for a in audios or []:
            items.append(build_audio_card(a.get("name", "Voice Note"), a.get("path"), fg_color))

        txt_control = None
        if text:
            if is_user or is_error_reply:
                txt_control = ft.Text(
                    text,
                    color=fg_color,
                    size=15,
                    selectable=True,
                )
            else:
                txt_control = make_rich_or_plain_text(text, fg_color, size=15.0)
            items.append(txt_control)

        allow_pin = bool(text) and not is_error_reply
        allow_speak = bool(text) and not is_user and not is_error_reply

        if ts_str:
            items.append(
                build_timestamp_footer(
                    ts_str,
                    fg_color,
                    is_user=is_user,
                    speak_text=text if allow_speak else None,
                    pin_text=text if allow_pin else None,
                )
            )

        bubble_content = (
            ft.Column(spacing=6, tight=True, controls=items)
            if len(items) > 1
            else items[0]
        )
        chat_list.controls.append(
            build_bubble_row(bubble_content, is_user, is_cid_case=is_cid_case)
        )
        return txt_control

    def create_typing_wave_bubble():
        maybe_add_day_divider(current_date_iso())
        sync_header_state(
            "CID investigation chalu hai..." if cid_mode_state["active"] else "Dixit likh raha hai..."
        )
        fg_color = ft.Colors.ON_SECONDARY_CONTAINER
        dots = [
            ft.Container(
                width=8,
                height=8,
                border_radius=4,
                bgcolor=fg_color,
                offset=ft.Offset(0, 0),
                scale=1.0,
                animate_offset=ft.Animation(160, ft.AnimationCurve.EASE_IN_OUT),
                animate_scale=ft.Animation(160, ft.AnimationCurve.EASE_IN_OUT),
            )
            for _ in range(3)
        ]
        wave_row = ft.Row(
            spacing=6,
            alignment=ft.MainAxisAlignment.CENTER,
            controls=dots,
        )
        bubble_container = ft.Container(
            content=wave_row,
            bgcolor=ft.Colors.SECONDARY_CONTAINER,
            border=ft.Border.all(1, ft.Colors.with_opacity(0.1, ft.Colors.OUTLINE)),
            padding=ft.Padding(left=16, right=16, top=13, bottom=13),
            border_radius=make_bubble_radius(False),
        )
        row_control = ft.Row(
            alignment=ft.MainAxisAlignment.START,
            controls=[bubble_container],
        )
        chat_list.controls.append(row_control)

        stop_event = threading.Event()
        stream_state = {"started": False, "text_ctrl": None}

        async def animate_wave():
            phase = 0.0
            while not stop_event.is_set() and not stream_state["started"]:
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

        def update_streaming_text(partial_text: str, is_cid: bool = False):
            if not stream_state["started"]:
                stream_state["started"] = True
                txt_ctrl = ft.Text(
                    partial_text,
                    color=fg_color,
                    size=15,
                    selectable=True,
                )
                stream_state["text_ctrl"] = txt_ctrl
                body_items: list[ft.Control] = []
                if is_cid:
                    body_items.append(build_cid_header_pill(fg_color))
                body_items.append(txt_ctrl)
                row_control.controls = [
                    ft.Container(
                        content=ft.Column(spacing=5, tight=True, controls=body_items),
                        bgcolor=ft.Colors.SECONDARY_CONTAINER,
                        border=ft.Border.all(
                            1,
                            ft.Colors.with_opacity(0.55, ft.Colors.AMBER)
                            if is_cid
                            else ft.Colors.with_opacity(0.1, ft.Colors.OUTLINE),
                        ),
                        padding=ft.Padding(left=13, right=13, top=10, bottom=10),
                        border_radius=make_bubble_radius(False),
                        width=MAX_BUBBLE_WIDTH,
                    )
                ]
            elif stream_state["text_ctrl"] is not None:
                stream_state["text_ctrl"].value = partial_text

        def finish_with_text(
            final_text: str,
            ts_str: str | None = None,
            is_cid: bool = False,
            is_error: bool = False,
            on_retry=None,
        ):
            stop_event.set()
            stream_state["started"] = True
            sync_header_state()
            reply_ts = ts_str or current_timestamp()
            txt_control = (
                ft.Text(final_text, color=fg_color, size=15, selectable=True)
                if is_error
                else make_rich_or_plain_text(final_text, fg_color, size=15.0)
            )
            body_items: list[ft.Control] = []
            if is_cid and not is_error:
                body_items.append(build_cid_header_pill(fg_color))
            body_items.extend(
                [
                    txt_control,
                    build_timestamp_footer(
                        reply_ts,
                        fg_color,
                        is_user=False,
                        speak_text=final_text if not is_error else None,
                        pin_text=final_text if not is_error else None,
                        on_retry=on_retry if is_error else None,
                    ),
                ]
            )
            bubble_body = ft.Column(
                spacing=5,
                tight=True,
                controls=body_items,
            )
            row_control.controls = [
                ft.Container(
                    content=bubble_body,
                    bgcolor=ft.Colors.SECONDARY_CONTAINER,
                    border=ft.Border.all(
                        1,
                        ft.Colors.with_opacity(0.55, ft.Colors.AMBER)
                        if (is_cid and not is_error)
                        else ft.Colors.with_opacity(0.1, ft.Colors.OUTLINE),
                    ),
                    padding=ft.Padding(left=13, right=13, top=10, bottom=7),
                    border_radius=make_bubble_radius(False),
                    width=MAX_BUBBLE_WIDTH,
                )
            ]

        page.run_task(animate_wave)
        return stop_event, update_streaming_text, finish_with_text

    def render_saved_chat():
        chat_list.controls.clear()
        last_rendered_day["label"] = None
        first_saved_date = next(
            (m.get("date") for m in chat_history if m.get("date")),
            current_date_iso(),
        )
        if not chat_history:
            chat_list.controls.append(hero_intro_card)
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
                is_err = (role != "user") and text.startswith("Arey yaar, network hang ho gaya")
                is_cid = (not is_err) and ("Pehli Nazar:" in text and "Final Verdict:" in text)
                add_bubble(
                    text,
                    is_user=(role == "user"),
                    timestamp=saved_ts,
                    date_iso=saved_date,
                    is_cid_case=is_cid,
                    is_error_reply=is_err,
                )
        sync_composer_controls()

    def clear_chat(e):
        chat_history.clear()
        save_history(chat_history)
        clear_attachment()
        render_saved_chat()
        page.update()

    def toggle_cid_mode(e):
        cid_mode_state["active"] = not cid_mode_state["active"]
        if cid_mode_state["active"]:
            cid_drawer_btn.icon_color = ft.Colors.AMBER
            user_input.hint_text = "CID Mode ON: case, photo, ya doc bhej..."
        else:
            cid_drawer_btn.icon_color = ft.Colors.ON_SURFACE_VARIANT
            user_input.hint_text = "Message Dikshu..."
        sync_header_state()
        page.update()

    key_field = ft.TextField(
        label="Gemini API Key",
        password=True,
        can_reveal_password=True,
        value=load_saved_device_key(),
    )

    def close_key_dialog(e=None):
        key_dialog.open = False
        page.update()

    def save_key_from_dialog(e=None):
        entered = (key_field.value or "").strip()
        save_device_key(entered)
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
        key_field.value = load_saved_device_key() or load_api_key()
        key_dialog.open = True
        page.update()

    avatar_badge = ft.Container(
        width=36,
        height=36,
        border_radius=18,
        gradient=user_gradient,
        bgcolor=ft.Colors.PRIMARY,
        alignment=ft.Alignment(0, 0),
        content=ft.Text(
            "D",
            color=ft.Colors.WHITE,
            weight=ft.FontWeight.BOLD,
            size=16,
        ),
    )

    page.appbar = ft.AppBar(
        leading=ft.Container(
            padding=ft.Padding(left=10, top=6, bottom=6),
            content=ft.Stack(
                width=38,
                height=38,
                controls=[
                    avatar_badge,
                    ft.Container(right=0, bottom=0, content=presence_dot),
                ],
            ),
        ),
        title=ft.Column(
            spacing=1,
            tight=True,
            controls=[
                ft.Row(
                    spacing=6,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Text("Dixit", weight=ft.FontWeight.BOLD, size=17),
                        cid_badge,
                    ],
                ),
                status_text,
            ],
        ),
        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
        actions=[
            ft.IconButton(
                icon=ft.Icons.PSYCHOLOGY_ROUNDED,
                tooltip="Dikshu Memory Vault",
                on_click=open_memory_dialog,
            ),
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

    def set_inputs_enabled(enabled: bool):
        user_input.disabled = not enabled
        send_btn.disabled = not enabled
        mic_inline_btn.disabled = not enabled
        plus_btn.disabled = not enabled
        cid_drawer_btn.disabled = not enabled

    def _prepare_user_parts(user_text: str, batch_attachments: list[dict]) -> tuple[list[dict] | None, str | None]:
        user_parts: list[dict] = []
        img_items = [a for a in batch_attachments if a["kind"] == "image" and a.get("path")]
        doc_items = [a for a in batch_attachments if a["kind"] == "doc" and a.get("path")]
        aud_items = [a for a in batch_attachments if a["kind"] == "audio" and a.get("path")]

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
                return None, f"`{img.get('name', 'Photo')}` read nahi ho payi bhai! (Error: {ex})"

        for doc in doc_items:
            doc_parts, doc_err = build_document_gemini_parts(doc["path"])
            if doc_err or not doc_parts:
                return None, doc_err or f"`{doc.get('name', 'Document')}` read nahi ho paya bhai!"
            user_parts.extend(doc_parts)

        for aud in aud_items:
            try:
                mime_type, b64_data = encode_audio_file(aud["path"])
                user_parts.append(
                    {
                        "inline_data": {
                            "mime_type": mime_type,
                            "data": b64_data,
                        }
                    }
                )
            except Exception as ex:
                return None, f"`{aud.get('name', 'Voice Note')}` read nahi ho paya bhai! (Error: {ex})"

        if img_items and doc_items:
            default_prompt = (
                f"In {len(img_items)} photos aur {len(doc_items)} documents ko check kar, main baatein bata, aur apna honest reaction de!"
            )
        elif aud_items:
            default_prompt = "Is voice note ko sun kar bhai jaise Hinglish mein jawab de!"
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

        return user_parts, None

    def _stream_sse_request(
        url: str,
        headers: dict,
        payload: dict,
        timeout: int,
        on_chunk,
    ) -> tuple[bool, str]:
        def _open_stream(sess: requests.Session):
            return sess.post(
                url,
                headers=headers,
                json=payload,
                timeout=timeout,
                stream=True,
            )

        sess = get_session()
        try:
            res = _open_stream(sess)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout, OSError):
            res = _open_stream(reset_session())

        with res:
            if res.status_code in (429, 503):
                return False, f"{res.status_code}"
            if not res.ok:
                return False, f"{res.status_code}: {res.text[:180]}"

            accumulated = ""
            for raw_line in res.iter_lines(decode_unicode=True):
                if not raw_line:
                    continue
                line = raw_line.strip()
                if not line.startswith("data:"):
                    continue
                json_str = line[5:].strip()
                if not json_str or json_str == "[DONE]":
                    continue
                try:
                    chunk_obj = json.loads(json_str)
                    candidates = chunk_obj.get("candidates") or []
                    if not candidates:
                        continue
                    parts = candidates[0].get("content", {}).get("parts", [])
                    for p in parts:
                        piece = p.get("text")
                        if piece:
                            accumulated += piece
                            on_chunk(accumulated)
                except Exception:
                    continue

            final_txt = accumulated.strip()
            if not final_txt:
                return False, "Empty SSE stream"
            return True, final_txt

    def retry_last_turn(e=None):
        if not last_request_cache:
            return
        if (
            chat_history
            and chat_history[-1].get("role") == "model"
            and any(
                "network hang ho gaya" in str(p.get("text", ""))
                for p in chat_history[-1].get("parts", [])
            )
        ):
            chat_history.pop()
            save_history(chat_history)
        if chat_list.controls:
            chat_list.controls.pop()

        set_inputs_enabled(False)
        stop_event, update_streaming_text, finish_with_text = create_typing_wave_bubble()
        page.update()

        page.run_task(
            handle_fetch_reply,
            last_request_cache["text"],
            last_request_cache["attachments"],
            last_request_cache["user_ts"],
            last_request_cache["user_date"],
            last_request_cache["use_cid"],
            stop_event,
            update_streaming_text,
            finish_with_text,
            True,
        )

    async def handle_fetch_reply(
        user_text: str,
        batch_attachments: list[dict],
        user_ts: str,
        user_date: str,
        use_cid: bool,
        stop_event: threading.Event,
        update_streaming_text,
        finish_with_text,
        is_retry: bool = False,
    ):
        prep_start = time.perf_counter()
        has_heavy_media = bool(batch_attachments)
        loop = asyncio.get_running_loop()

        if not is_retry:
            user_parts, prep_err = await asyncio.to_thread(
                _prepare_user_parts, user_text, batch_attachments
            )
            if prep_err or not user_parts:
                finish_with_text(
                    prep_err or "Attachment read nahi ho paya bhai!", is_error=True
                )
                stop_event.set()
                set_inputs_enabled(True)
                page.update()
                return

            chat_history.append(
                {
                    "role": "user",
                    "parts": user_parts,
                    "timestamp": user_ts,
                    "date": user_date,
                }
            )
            save_history(chat_history)

        active_key = load_api_key()
        if not active_key:
            finish_with_text(
                "GEMINI_API_KEY set nahi hai bhai! Upar key icon tap karke key daal ya .env mein set kar.",
                is_error=True,
            )
            stop_event.set()
            set_inputs_enabled(True)
            page.update()
            return

        request_headers = {
            "Content-Type": "application/json",
            "X-goog-api-key": active_key,
        }

        payload = {
            "system_instruction": {
                "parts": [{"text": get_dynamic_system_prompt(memories, cid_mode=use_cid)}]
            },
            "contents": build_api_contents(chat_history),
            "generationConfig": {
                "maxOutputTokens": 200 if use_cid else 180,
                "temperature": 0.85,
            },
        }

        req_timeout = 38 if has_heavy_media else 22
        prep_elapsed = time.perf_counter() - prep_start

        last_err = None
        success = False

        def push_chunk_to_ui(text_so_far: str):
            def _apply():
                update_streaming_text(text_so_far, is_cid=use_cid)
                try:
                    page.update()
                except Exception:
                    pass

            loop.call_soon_threadsafe(_apply)

        for model in MODELS:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse"
            api_start = time.perf_counter()
            try:
                ok, result_or_err = await asyncio.to_thread(
                    _stream_sse_request,
                    url,
                    request_headers,
                    payload,
                    req_timeout,
                    push_chunk_to_ui,
                )
                api_elapsed = time.perf_counter() - api_start
                print(
                    f"[Dixit] stream model={model} cid={use_cid} prep={prep_elapsed:.2f}s api={api_elapsed:.2f}s ok={ok}"
                )
                if not ok:
                    last_err = f"{result_or_err} on {model}"
                    await asyncio.sleep(0.25)
                    continue

                reply_ts = current_timestamp()
                reply_date = current_date_iso()
                chat_history.append(
                    {
                        "role": "model",
                        "parts": [{"text": result_or_err}],
                        "timestamp": reply_ts,
                        "date": reply_date,
                    }
                )
                save_history(chat_history)
                finish_with_text(result_or_err, reply_ts, is_cid=use_cid, is_error=False)
                success = True
                break
            except Exception as ex:
                api_elapsed = time.perf_counter() - api_start
                print(
                    f"[Dixit] stream model={model} cid={use_cid} prep={prep_elapsed:.2f}s api={api_elapsed:.2f}s err={ex}"
                )
                last_err = ex

        if not success:
            err_ts = current_timestamp()
            err_date = current_date_iso()
            err_msg = f"Arey yaar, network hang ho gaya lagta hai! (Error: {last_err})"
            chat_history.append(
                {
                    "role": "model",
                    "parts": [{"text": err_msg}],
                    "timestamp": err_ts,
                    "date": err_date,
                }
            )
            save_history(chat_history)
            finish_with_text(
                err_msg,
                err_ts,
                is_cid=False,
                is_error=True,
                on_retry=retry_last_turn,
            )

        stop_event.set()
        set_inputs_enabled(True)
        sync_composer_controls()
        page.update()

    def dispatch_send(override_text: str | None = None):
        close_drawer_if_open()
        text = (override_text if override_text is not None else (user_input.value or "")).strip()
        batch_attachments = list(attachments)
        use_cid = cid_mode_state["active"]

        if not text and not batch_attachments:
            return

        if hero_intro_card in chat_list.controls:
            chat_list.controls.remove(hero_intro_card)

        img_paths = [a["path"] for a in batch_attachments if a["kind"] == "image" and a.get("path")]
        doc_list = [a for a in batch_attachments if a["kind"] == "doc" and a.get("path")]
        aud_list = [a for a in batch_attachments if a["kind"] == "audio" and a.get("path")]

        user_ts = current_timestamp()
        user_date = current_date_iso()
        last_request_cache.clear()
        last_request_cache.update(
            {
                "text": text,
                "attachments": batch_attachments,
                "user_ts": user_ts,
                "user_date": user_date,
                "use_cid": use_cid,
            }
        )

        if override_text is None:
            user_input.value = ""
        clear_attachment()
        set_inputs_enabled(False)

        add_bubble(
            text,
            is_user=True,
            image_paths=img_paths,
            docs=doc_list,
            audios=aud_list,
            timestamp=user_ts,
            date_iso=user_date,
        )
        stop_event, update_streaming_text, finish_with_text = create_typing_wave_bubble()
        sync_composer_controls()
        page.update()

        page.run_task(
            handle_fetch_reply,
            text,
            batch_attachments,
            user_ts,
            user_date,
            use_cid,
            stop_event,
            update_streaming_text,
            finish_with_text,
            False,
        )

    def send_message(e):
        dispatch_send()

    def on_input_changed(e):
        sync_composer_controls()
        page.update()

    # Wire up callbacks & controls now that all handlers are defined
    vibe_row.controls = [
        ft.Container(
            padding=ft.Padding(left=11, right=11, top=6, bottom=6),
            border_radius=16,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            border=ft.Border.all(1, ft.Colors.with_opacity(0.09, ft.Colors.OUTLINE)),
            on_click=lambda e, prompt=v_prompt: dispatch_send(prompt),
            content=ft.Text(
                v_label,
                size=11.5,
                color=ft.Colors.ON_SURFACE,
            ),
        )
        for v_label, v_prompt in VIBE_CHIPS
    ]
    cid_drawer_btn.on_click = toggle_cid_mode

    def _drawer_tile(icon, label: str, on_click, tint=None):
        fg = tint or ft.Colors.PRIMARY
        return ft.Container(
            padding=ft.Padding(left=12, right=12, top=8, bottom=8),
            border_radius=12,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
            border=ft.Border.all(1, ft.Colors.with_opacity(0.08, ft.Colors.OUTLINE)),
            on_click=on_click,
            content=ft.Row(
                spacing=6,
                tight=True,
                controls=[
                    ft.Icon(icon=icon, size=18, color=fg),
                    ft.Text(label, size=12, weight=ft.FontWeight.W_500),
                ],
            ),
        )

    attach_drawer = ft.Container(
        visible=False,
        padding=8,
        border_radius=14,
        bgcolor=ft.Colors.SURFACE_CONTAINER,
        border=ft.Border.all(1, ft.Colors.with_opacity(0.1, ft.Colors.OUTLINE)),
        content=ft.Row(
            spacing=8,
            scroll=ft.ScrollMode.AUTO,
            controls=[
                _drawer_tile(ft.Icons.ADD_PHOTO_ALTERNATE_ROUNDED, "Photos", pick_image),
                _drawer_tile(ft.Icons.ATTACH_FILE_ROUNDED, "Docs", pick_document),
                _drawer_tile(
                    ft.Icons.SEARCH_ROUNDED,
                    "CID Mode",
                    toggle_cid_mode,
                    tint=ft.Colors.AMBER,
                ),
            ],
        ),
    )

    plus_btn.on_click = toggle_attach_drawer
    user_input.on_change = on_input_changed
    user_input.on_submit = send_message
    mic_inline_btn.on_click = toggle_voice_recording
    send_btn.on_click = send_message

    render_saved_chat()
    sync_composer_controls()

    input_bar = ft.Container(
        padding=ft.Padding(left=8, right=8, top=6, bottom=10),
        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
        border=ft.Border.only(
            top=ft.BorderSide(1, ft.Colors.with_opacity(0.08, ft.Colors.OUTLINE))
        ),
        content=ft.Column(
            spacing=6,
            tight=True,
            controls=[
                vibe_row,
                attach_drawer,
                preview_bar,
                ft.Row(
                    spacing=2,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        plus_btn,
                        user_input,
                        mic_inline_btn,
                        send_btn,
                    ],
                ),
            ],
        ),
    )

    page.add(
        ft.Column(
            expand=True,
            spacing=0,
            controls=[chat_stage, input_bar],
        )
    )


ft.run(main)