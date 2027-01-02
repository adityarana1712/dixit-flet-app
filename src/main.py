# main.py
# === MAIN SECTION 1: IMPORTS, TELEMETRY HUD & UI HELPERS ===
import asyncio
import json
import math
import os
import random
import threading
import time

import flet as ft
import requests

from media import (
    SUPPORTED_DOC_EXTENSIONS,
    build_call_health_summary,
    build_document_gemini_parts,
    build_smart_context,
    encode_audio_file,
    encode_image_file,
    encode_sight_frame_bytes,
    encode_video_file,
    format_file_size,
    generate_mood_scene_image,
    synthesize_hinglish_mp3,
    validate_attachment_guardrails,
)
from persona import (
    MAX_MEMORIES,
    REPLY_LENSES,
    STARTER_GREETING,
    apply_reply_lens,
    build_followup_suggestions,
    build_scene_caption_preset,
    build_sight_prompt,
    current_date_iso,
    current_timestamp,
    detect_image_request,
    format_chat_day_label,
    generate_random_checkin,
    get_ambient_status,
    get_contextual_starters,
    get_dynamic_system_prompt,
    get_lens_generation_config,
    is_exit_command,
    is_within_quiet_hours,
    parse_sight_response,
)
from storage import (
    archive_deleted_messages,
    audit_memory_vault,
    build_memory_vault_digest,
    build_starred_highlights_markdown,
    cleanup_voice_recordings,
    compute_session_stats,
    detect_memory_suggestion,
    export_backup_json,
    find_conflicting_memory,
    forget_archived_message,
    format_tagged_memory,
    format_transcript_markdown,
    get_app_storage_dir,
    get_session,
    import_backup_json,
    is_checkins_snoozed,
    list_archived_previews,
    load_api_key,
    load_archived_messages,
    load_draft_queue,
    load_history,
    load_last_checkin_ts,
    load_live_call_digest,
    load_memories,
    load_quiet_mode,
    load_saved_device_key,
    load_starred_indices,
    mark_draft_attempt,
    new_live_turn_audio_path,
    new_photo_capture_path,
    new_sight_audio_path,
    new_voice_note_path,
    peek_next_ready_draft,
    prune_duplicate_memories,
    prune_orphaned_scene_images,
    prune_short_memories,
    repair_mojibake,
    reset_session,
    restore_archived_message,
    sanitize_history_entries,
    save_archived_messages,
    save_device_key,
    save_draft_queue,
    save_history,
    save_last_checkin_ts,
    save_live_call_digest,
    save_memories,
    save_quiet_mode,
    save_starred_indices,
    save_transcript_markdown_file,
    snooze_checkins_for,
    summarize_draft_queue,
    summarize_memory_tags,
)

try:
    import flet_camera as fc  # type: ignore
except Exception:
    fc = None

try:
    import flet_audio as fta  # type: ignore
except Exception:
    fta = None

try:
    import flet_audio_recorder as far  # type: ignore
except Exception:
    far = None

SIGHT_INTERVAL_SECONDS = 7
LIVE_TURN_LISTEN_SECONDS = 10
CAMERA_JUDGE_PROMPTS: list[tuple[str, str]] = [
    ("Live Sight", "Live camera mein jo dikh raha hai uska crisp Hinglish review de."),
    ("Ideas Do", "Jo tu camera mein dekh raha hai uske basis par 2-3 practical ideas de."),
    ("Outfit 1-10", "Bhai mera ye look/outfit 1 se 10 rate kar aur honest feedback de!"),
    ("CID Scan", "CID mode mein is scene ko scan kar aur bata kya detail ya gadbad dikh rahi hai!"),
]

# Modern Obsidian & Cyan palette tokens
BG_CANVAS = "#0B1120"
BG_CHROME = "#0F172A"
BG_SURFACE = "#162033"
BG_SURFACE_ALT = "#1E293B"
BORDER_SUBTLE = "#243247"
ACCENT_CYAN = "#38BDF8"
ACCENT_BLUE = "#2563EB"
ACCENT_AMBER = "#F59E0B"
ACCENT_GREEN = "#34D399"
ACCENT_RED = "#F87171"
TEXT_PRIMARY = "#F1F5F9"
TEXT_MUTED = "#94A3B8"
MONO_FONT = "Consolas"

MAX_ATTACHMENTS = 15
MAX_BUBBLE_WIDTH = 315
LIVE_TURN_GAP_SECONDS = 0.5
ACTIVE_CHECKIN_MIN_SECONDS = 5 * 60
ACTIVE_CHECKIN_MAX_SECONDS = 15 * 60
AUTO_CHECKIN_COOLDOWN_SECONDS = 1 * 3600

MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
]


def _looks_incomplete_reply(text: str, finish_reason: str | None = None) -> bool:
    if finish_reason == "MAX_TOKENS":
        return True
    stripped = (text or "").rstrip()
    if not stripped:
        return False
    terminal_chars = (
        ".", "!", "?", "…", ":", ";", ")", "]", "}", '"', "'",
        "😄", "🔥", "✅", "📌",
    )
    if stripped.endswith(terminal_chars):
        return False
    return len(stripped) > 40


def _remap_stars_after_removal(stars: set[int], removed: set[int]) -> set[int]:
    remapped: set[int] = set()
    removed_sorted = sorted(removed)
    for idx in stars:
        if idx in removed:
            continue
        shift = sum(1 for r in removed_sorted if r < idx)
        remapped.add(idx - shift)
    return remapped


class StreamTelemetryHUD:
    """Tracks TTFC (time to first chunk), stream speed, and character/token estimate during SSE streaming."""

    def __init__(self):
        self.model_name: str = ""
        self.start_ts: float = 0.0
        self.first_chunk_ts: float | None = None
        self.char_count: int = 0

        self.badge_text = ft.Text(
            "",
            size=10.5,
            weight=ft.FontWeight.W_500,
            color=TEXT_MUTED,
            font_family=MONO_FONT,
        )
        self.container = ft.Container(
            visible=False,
            padding=ft.Padding(left=10, right=10, top=4, bottom=4),
            border_radius=12,
            bgcolor=BG_SURFACE,
            border=ft.Border.all(1, BORDER_SUBTLE),
            content=ft.Row(
                spacing=6,
                tight=True,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(ft.Icons.BOLT_ROUNDED, size=13, color=ACCENT_CYAN),
                    self.badge_text,
                ],
            ),
        )

    def start(self, model_name: str):
        self.model_name = model_name
        self.start_ts = time.perf_counter()
        self.first_chunk_ts = None
        self.char_count = 0
        self.badge_text.value = f"{model_name} • connecting..."
        self.container.visible = True

    def on_text_update(self, current_text: str):
        now = time.perf_counter()
        if self.first_chunk_ts is None and current_text:
            self.first_chunk_ts = now
        self.char_count = len(current_text or "")
        ttfc_ms = int(((self.first_chunk_ts or now) - self.start_ts) * 1000)
        elapsed_s = max(now - (self.first_chunk_ts or self.start_ts), 0.05)
        cps = int(self.char_count / elapsed_s)
        approx_tokens = max(1, self.char_count // 4)
        self.badge_text.value = (
            f"{self.model_name} • TTFC {ttfc_ms}ms • ~{approx_tokens} tok • {cps} c/s"
        )

    def finish(self):
        self.container.visible = False


def make_bubble_radius(is_user: bool):
    top_left = 20 if is_user else 6
    top_right = 6 if is_user else 20
    try:
        return ft.BorderRadius(top_left, top_right, 20, 20)
    except TypeError:
        return ft.BorderRadius(
            top_left=top_left,
            top_right=top_right,
            bottom_left=20,
            bottom_right=20,
        )


def make_user_bubble_gradient():
    try:
        return ft.LinearGradient(
            begin=ft.Alignment(-1.0, -1.0),
            end=ft.Alignment(1.0, 1.0),
            colors=["#0284C7", "#2563EB"],
        )
    except Exception:
        return None


def make_rich_or_plain_text(content: str, color, size: float = 14.5, selectable: bool = True):
    has_markdown_syntax = any(token in content for token in ("**", "##", "- ", "* ", "`"))
    if has_markdown_syntax and hasattr(ft, "Markdown"):
        try:
            return ft.Markdown(
                content,
                selectable=selectable,
                extension_set=getattr(ft.MarkdownExtensionSet, "GITHUB_WEB", None),
            )
        except Exception:
            pass
    return ft.Text(content, color=color, size=size, selectable=selectable)


def speak_text_async(text: str, enabled: bool = True):
    if not enabled:
        return
    clean = repair_mojibake((text or "").strip())
    if not clean:
        return

    def _worker():
        try:
            import pyttsx3  # type: ignore

            engine = pyttsx3.init()
            engine.setProperty("rate", 172)
            engine.say(clean)
            engine.runAndWait()
        except Exception:
            pass

    threading.Thread(target=_worker, daemon=True).start()


def _ask_gemini_single_turn(
    api_key: str,
    system_prompt: str,
    parts: list[dict],
    max_tokens: int = 240,
    temperature: float = 0.75,
) -> str:
    headers = {"Content-Type": "application/json", "X-goog-api-key": api_key}
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"maxOutputTokens": max_tokens, "temperature": temperature},
    }
    sess = get_session()
    last_err = ""
    for model in MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        try:
            res = sess.post(url, headers=headers, json=payload, timeout=22)
            if res.status_code in (429, 503):
                last_err = f"{res.status_code}"
                continue
            if not res.ok:
                last_err = f"{res.status_code}"
                continue
            data = res.json() or {}
            cands = data.get("candidates") or []
            if not cands:
                continue
            out = " ".join(
                str(p.get("text", ""))
                for p in (cands[0].get("content", {}).get("parts") or [])
                if isinstance(p, dict) and p.get("text")
            ).strip()
            if out:
                return repair_mojibake(out)
        except Exception as ex:
            last_err = str(ex)
    raise RuntimeError(last_err or "Gemini vision call failed")


def _resolve_audio_recorder_cls():
    if far is not None and hasattr(far, "AudioRecorder"):
        return far.AudioRecorder
    if hasattr(ft, "AudioRecorder"):
        return ft.AudioRecorder
    return None


# === MAIN SECTION 2: APP STATE, DIALOGS, MEMORY CONFLICT & DRAFT QUEUE ===
def main(page: ft.Page):
    page.title = "Dixit.AI"
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = BG_CANVAS
    page.padding = 0
    page.fonts = {
        "Courgette": "fonts/Courgette-Regular.ttf",
    }
    page.theme = ft.Theme(font_family="Courgette")
    page.dark_theme = ft.Theme(font_family="Courgette")

    chat_history = sanitize_history_entries(load_history())
    memories = [repair_mojibake(m) for m in load_memories()]
    archived_entries = load_archived_messages()
    archived_recall = [
        f"({entry.get('role', 'user')}) {entry.get('text', '')}"
        for entry in archived_entries
        if entry.get("text")
    ]
    starred_indices = set(load_starred_indices())
    draft_queue = load_draft_queue()
    quiet_mode_state = {"enabled": load_quiet_mode()}

    selection_state = {"active": False, "indices": set()}
    cid_mode_state = {"active": False}
    active_lens_state = {"key": "Normal"}
    recording_state = {"active": False, "path": None, "seconds": 0, "stop_event": None}
    stream_control = {"cancel_event": None, "active": False}
    drawer_state = {"open": False}
    scene_gen_state = {"busy": False}
    live_call_state = {
        "active": False,
        "phase": "idle",  # idle | listening | thinking | speaking
        "stop_event": None,
        "task_running": False,
        "turns_completed": 0,
        "last_tts_ok": None,
    }
    chat_search_state = {
        "open": False,
        "query": "",
        "starred_only": False,
        "match_keys": [],
        "current_idx": -1,
    }
    suggested_memory_state = {"note": None}
    last_rendered_day = {"label": None}
    last_request_cache: dict = {}
    active_audio_players: list = []
    current_audio_state: dict = {
        "player": None,
        "playing": False,
        "play_btn": None,
        "stop_btn": None,
        "subtitle_ctrl": None,
        "default_subtitle": "",
    }
    attachments: list[dict] = []
    user_is_scrolled_up = {"flag": False}

    telemetry_hud = StreamTelemetryHUD()
    prune_orphaned_scene_images(keep_latest=12)

    clipboard_service = None
    try:
        if hasattr(ft, "Clipboard"):
            clipboard_service = ft.Clipboard()
            page.services.append(clipboard_service)
    except Exception:
        clipboard_service = None

    user_gradient = make_user_bubble_gradient()

    def _collect_referenced_audio_paths() -> set[str]:
        refs: set[str] = set()
        for item in attachments:
            p = item.get("path")
            if p:
                refs.add(os.path.abspath(p))
        for msg in chat_history:
            if not isinstance(msg, dict):
                continue
            for part in msg.get("parts", []):
                if isinstance(part, dict) and part.get("path"):
                    refs.add(os.path.abspath(str(part["path"])))
        return refs

    def show_snack(msg: str, duration: int = 1800):
        snack = ft.SnackBar(
            bgcolor=BG_SURFACE_ALT,
            content=ft.Text(msg, color=TEXT_PRIMARY, size=13),
            duration=duration,
        )
        page.overlay.append(snack)
        snack.open = True
        page.update()

    def copy_to_clipboard(text: str):
        if not text:
            return
        copied = False
        try:
            if clipboard_service is not None and hasattr(clipboard_service, "set"):
                clipboard_service.set(text)
                copied = True
        except Exception:
            copied = False

        if not copied and hasattr(page, "set_clipboard"):
            try:
                page.set_clipboard(text)
                copied = True
            except Exception:
                copied = False

        if copied:
            show_snack("Copied to clipboard 📋", duration=1400)
        else:
            show_snack("Copy supported nahi hai is environment mein.", duration=1600)

    def stop_any_active_audio(reset_position: bool = True):
        prev_player = current_audio_state.get("player")
        prev_play_btn = current_audio_state.get("play_btn")
        prev_stop_btn = current_audio_state.get("stop_btn")
        prev_sub = current_audio_state.get("subtitle_ctrl")
        default_sub = current_audio_state.get("default_subtitle", "")

        if prev_player is not None:
            try:
                if reset_position and hasattr(prev_player, "release"):
                    prev_player.release()
                else:
                    prev_player.pause()
            except Exception:
                pass
        if prev_play_btn is not None:
            prev_play_btn.icon = ft.Icons.PLAY_ARROW_ROUNDED
        if prev_stop_btn is not None:
            prev_stop_btn.visible = False
        if prev_sub is not None and default_sub:
            prev_sub.value = default_sub

        current_audio_state["playing"] = False
        current_audio_state["play_btn"] = None
        current_audio_state["stop_btn"] = None
        current_audio_state["subtitle_ctrl"] = None
        current_audio_state["default_subtitle"] = ""

    last_call_digest = load_live_call_digest()
    last_call_summary_str = str(last_call_digest.get("summary") or "")
    initial_status = (
        f"Last call: {last_call_summary_str}"
        if last_call_summary_str
        else get_ambient_status()
    )
    status_text = ft.Text(
        initial_status,
        size=11.5,
        color=TEXT_MUTED,
        max_lines=1,
        overflow=ft.TextOverflow.ELLIPSIS,
    )
    presence_dot = ft.Container(
        width=9,
        height=9,
        border_radius=5,
        bgcolor=ACCENT_GREEN,
        border=ft.Border.all(1.5, BG_CHROME),
    )
    cid_badge = ft.Container(
        visible=False,
        padding=ft.Padding(left=7, right=7, top=2, bottom=2),
        border_radius=10,
        bgcolor=ft.Colors.with_opacity(0.18, ACCENT_AMBER),
        border=ft.Border.all(1, ft.Colors.with_opacity(0.55, ACCENT_AMBER)),
        content=ft.Text("CID", size=9.5, weight=ft.FontWeight.BOLD, color=ACCENT_AMBER, font_family=MONO_FONT),
    )
    hero_last_call_text = ft.Text(
        f"Last call: {last_call_summary_str}" if last_call_summary_str else "Pick a reply lens or drop a photo, doc, or voice note.",
        size=12,
        color=ACCENT_CYAN if last_call_summary_str else TEXT_MUTED,
    )

    def sync_header_state(custom_subtitle: str | None = None):
        is_cid = cid_mode_state["active"] or active_lens_state["key"] == "CID Dossier"
        cid_badge.visible = is_cid
        if custom_subtitle:
            status_text.value = custom_subtitle
        elif live_call_state["active"]:
            status_text.value = f"Live Call • {live_call_state['phase']} (T{live_call_state['turns_completed']})"
        elif selection_state["active"]:
            status_text.value = f"Selected {len(selection_state['indices'])} • Recall kept"
        elif recording_state["active"]:
            secs = recording_state["seconds"]
            status_text.value = f"Recording {secs // 60:02d}:{secs % 60:02d}..."
        elif quiet_mode_state["enabled"]:
            status_text.value = "Focus / Quiet Mode • Random pings paused"
        elif is_checkins_snoozed():
            status_text.value = "Check-ins snoozed • Quiet guard active"
        elif is_cid:
            status_text.value = "CID Detective Mode • Barikiyaan scan"
        else:
            status_text.value = get_ambient_status()

        if recording_state["active"] or live_call_state["active"]:
            presence_dot.bgcolor = ACCENT_RED if recording_state["active"] else ACCENT_CYAN
        elif quiet_mode_state["enabled"] or is_checkins_snoozed():
            presence_dot.bgcolor = TEXT_MUTED
        elif is_cid:
            presence_dot.bgcolor = ACCENT_AMBER
        else:
            presence_dot.bgcolor = ACCENT_GREEN

    def sync_selection_actions():
        has_sel = bool(selection_state["indices"])
        delete_selected_btn.visible = selection_state["active"] and has_sel
        select_mode_btn.icon_color = ACCENT_CYAN if selection_state["active"] else TEXT_MUTED

    def toggle_selection_mode(e=None):
        selection_state["active"] = not selection_state["active"]
        if not selection_state["active"]:
            selection_state["indices"].clear()
        sync_selection_actions()
        sync_header_state()
        render_saved_chat()
        page.update()

    def toggle_message_selection(msg_idx: int, checked: bool):
        if checked:
            selection_state["indices"].add(msg_idx)
        else:
            selection_state["indices"].discard(msg_idx)
        sync_selection_actions()
        sync_header_state()
        page.update()

    def _sync_archived_recall():
        updated_archive = load_archived_messages()
        archived_recall.clear()
        archived_recall.extend(
            f"({entry.get('role', 'user')}) {entry.get('text', '')}"
            for entry in updated_archive
            if entry.get("text")
        )

    def delete_selected_messages(e=None):
        selected = {i for i in selection_state["indices"] if 0 <= i < len(chat_history)}
        if not selected:
            return

        removed_msgs = [chat_history[i] for i in sorted(selected)]
        archive_deleted_messages(removed_msgs)
        _sync_archived_recall()

        chat_history[:] = [msg for i, msg in enumerate(chat_history) if i not in selected]
        starred_indices.clear()
        starred_indices.update(_remap_stars_after_removal(starred_indices, selected))

        save_history(sanitize_history_entries(chat_history))
        save_starred_indices(sorted(starred_indices))

        selection_state["indices"].clear()
        selection_state["active"] = False
        sync_selection_actions()
        sync_header_state()
        render_saved_chat()
        show_snack(f"Deleted {len(selected)} message(s) — Dikshu still remembers 🧠", duration=2000)
        page.update()

    def clear_recall_archive(e=None):
        archived_recall.clear()
        save_archived_messages([])
        refresh_archive_inspector_list()
        show_snack("Deleted-chat recall archive cleared.", duration=1500)
        page.update()

    select_mode_btn = ft.IconButton(
        icon=ft.Icons.CHECK_BOX_OUTLINED,
        icon_color=TEXT_MUTED,
        tooltip="Select messages to delete (keeps Dikshu recall)",
        on_click=toggle_selection_mode,
    )
    delete_selected_btn = ft.IconButton(
        visible=False,
        icon=ft.Icons.DELETE_FOREVER_ROUNDED,
        icon_color=ACCENT_RED,
        tooltip="Delete selected (Dikshu remembers)",
        on_click=delete_selected_messages,
    )

    def toggle_quiet_mode(e=None):
        quiet_mode_state["enabled"] = not quiet_mode_state["enabled"]
        save_quiet_mode(quiet_mode_state["enabled"])
        quiet_mode_btn.icon = (
            ft.Icons.NOTIFICATIONS_OFF_ROUNDED
            if quiet_mode_state["enabled"]
            else ft.Icons.NOTIFICATIONS_ACTIVE_ROUNDED
        )
        quiet_mode_btn.icon_color = ACCENT_AMBER if quiet_mode_state["enabled"] else TEXT_MUTED
        sync_header_state()
        show_snack(
            "Focus Mode ON — random pings paused."
            if quiet_mode_state["enabled"]
            else "Focus Mode OFF — random pings active.",
            duration=1600,
        )
        page.update()

    quiet_mode_btn = ft.IconButton(
        icon=(
            ft.Icons.NOTIFICATIONS_OFF_ROUNDED
            if quiet_mode_state["enabled"]
            else ft.Icons.NOTIFICATIONS_ACTIVE_ROUNDED
        ),
        icon_color=ACCENT_AMBER if quiet_mode_state["enabled"] else TEXT_MUTED,
        tooltip="Toggle Focus / Quiet Mode (Pause Random Pings)",
        on_click=toggle_quiet_mode,
    )

    # --- Lightbox for Images ---
    lightbox_image = ft.Image(
        src="",
        width=760,
        height=430,
        fit=ft.BoxFit.CONTAIN,
        border_radius=12,
    )

    def close_lightbox(e=None):
        lightbox_dialog.open = False
        page.update()

    lightbox_dialog = ft.AlertDialog(
        modal=False,
        bgcolor=BG_CHROME,
        content=ft.Container(
            width=780,
            padding=6,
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

    # --- Recall Archive Inspector Dialog (Restore + Forget) ---
    archive_inspector_col = ft.Column(
        spacing=6,
        tight=True,
        scroll=ft.ScrollMode.AUTO,
        height=240,
    )

    def refresh_archive_inspector_list():
        archive_inspector_col.controls.clear()
        previews = list_archived_previews(limit=30)
        if not previews:
            archive_inspector_col.controls.append(
                ft.Text("Recall archive khali hai bhai.", size=12.5, color=TEXT_MUTED)
            )
            return

        for idx, item in enumerate(previews):
            role_label = "You" if item.get("role") == "user" else "Dikshu"
            meta = f"{item.get('date', '')} {item.get('timestamp', '')}".strip()
            header = f"{role_label} • {meta}" if meta else role_label

            def make_restore(i: int):
                def _restore(e):
                    restored_msg, _ = restore_archived_message(i)
                    if restored_msg:
                        chat_history.append(restored_msg)
                        save_history(sanitize_history_entries(chat_history))
                        _sync_archived_recall()
                        refresh_archive_inspector_list()
                        render_saved_chat()
                        show_snack("Message restored to chat ↩️", duration=1500)
                        page.update()
                return _restore

            def make_forget(i: int):
                def _forget(e):
                    forget_archived_message(i)
                    _sync_archived_recall()
                    refresh_archive_inspector_list()
                    show_snack("Entry forgotten from recall.", duration=1300)
                    page.update()
                return _forget

            archive_inspector_col.controls.append(
                ft.Container(
                    padding=10,
                    border_radius=12,
                    bgcolor=BG_SURFACE,
                    border=ft.Border.all(1, BORDER_SUBTLE),
                    content=ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Column(
                                spacing=2,
                                tight=True,
                                expand=True,
                                controls=[
                                    ft.Text(header, size=10.5, color=TEXT_MUTED, font_family=MONO_FONT),
                                    ft.Text(item.get("text", ""), size=12.5, color=TEXT_PRIMARY),
                                ],
                            ),
                            ft.IconButton(
                                icon=ft.Icons.RESTORE_ROUNDED,
                                icon_size=18,
                                icon_color=ACCENT_CYAN,
                                tooltip="Restore to chat",
                                style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
                                on_click=make_restore(idx),
                            ),
                            ft.IconButton(
                                icon=ft.Icons.DELETE_OUTLINE_ROUNDED,
                                icon_size=18,
                                icon_color=ACCENT_RED,
                                tooltip="Forget this entry",
                                style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
                                on_click=make_forget(idx),
                            ),
                        ],
                    ),
                )
            )

    def close_archive_inspector_dialog(e=None):
        archive_inspector_dialog.open = False
        page.update()

    archive_inspector_dialog = ft.AlertDialog(
        modal=True,
        bgcolor=BG_CHROME,
        title=ft.Text("Recall Archive Inspector", color=TEXT_PRIMARY, weight=ft.FontWeight.W_600),
        content=ft.Container(width=340, content=archive_inspector_col),
        actions=[
            ft.TextButton("Forget All", on_click=clear_recall_archive),
            ft.TextButton("Done", on_click=close_archive_inspector_dialog),
        ],
    )
    page.overlay.append(archive_inspector_dialog)

    def open_archive_inspector_dialog(e=None):
        refresh_archive_inspector_list()
        memory_dialog.open = False
        archive_inspector_dialog.open = True
        page.update()

    # --- Memory Vault + Health Digest + Chip Toolbar + Search + Edit + Backup/Restore ---
    vault_health_text = ft.Text("", size=11, color=TEXT_MUTED, font_family=MONO_FONT)
    memory_search_input = ft.TextField(
        hint_text="Search memories or [tag]...",
        prefix_icon=ft.Icons.SEARCH_ROUNDED,
        dense=True,
        bgcolor=BG_SURFACE,
        border_color=BORDER_SUBTLE,
        focused_border_color=ACCENT_CYAN,
        border_radius=12,
        on_change=lambda e: (refresh_memory_list(), page.update()),
    )
    new_memory_input = ft.TextField(
        label="Add a memory / inside joke",
        hint_text="e.g., CHSL exam on 28th",
        bgcolor=BG_SURFACE,
        border_color=BORDER_SUBTLE,
        focused_border_color=ACCENT_CYAN,
        border_radius=12,
    )
    memory_list_col = ft.Column(
        spacing=6,
        tight=True,
        scroll=ft.ScrollMode.AUTO,
        height=215,
    )

    def sync_memory_vault_health() -> None:
        digest = build_memory_vault_digest(memories, max_memories=MAX_MEMORIES)
        tag_counts = summarize_memory_tags(memories)
        tag_summary = " ".join(f"[{k}:{v}]" for k, v in list(tag_counts.items())[:4])
        suffix = f" • {tag_summary}" if tag_summary else ""
        health = digest["health"]
        if health == "needs_trim":
            vault_health_text.color = ACCENT_AMBER
        elif health == "healthy":
            vault_health_text.color = ACCENT_GREEN
        else:
            vault_health_text.color = TEXT_MUTED
        vault_health_text.value = f"Vault: {digest['summary']} • {health}{suffix}"

    edit_memory_index = {"idx": -1}
    edit_memory_field = ft.TextField(
        label="Edit memory",
        multiline=True,
        min_lines=2,
        max_lines=4,
        bgcolor=BG_SURFACE,
        border_color=BORDER_SUBTLE,
        focused_border_color=ACCENT_CYAN,
        border_radius=12,
    )

    conflict_state = {"idx": -1, "new_note": ""}
    conflict_existing_text = ft.Text("", size=12.5, color=TEXT_MUTED)
    conflict_incoming_text = ft.Text("", size=12.5, weight=ft.FontWeight.W_600, color=TEXT_PRIMARY)

    def close_conflict_dialog(e=None):
        conflict_dialog.open = False
        conflict_state["idx"] = -1
        conflict_state["new_note"] = ""
        page.update()

    def replace_conflicting_memory(e=None):
        idx = conflict_state["idx"]
        new_note = conflict_state["new_note"]
        if 0 <= idx < len(memories) and new_note:
            memories[idx] = new_note
            save_memories(memories)
            suggested_memory_state["note"] = None
            suggest_memory_bar.visible = False
            refresh_memory_list()
            sync_memory_vault_health()
            show_snack("Purani memory replace kar di ✅", duration=1600)
        conflict_dialog.open = False
        conflict_state["idx"] = -1
        conflict_state["new_note"] = ""
        page.update()

    def keep_both_memories(e=None):
        new_note = conflict_state["new_note"]
        if new_note and new_note not in memories:
            memories.insert(0, new_note)
            del memories[MAX_MEMORIES:]
            save_memories(memories)
            suggested_memory_state["note"] = None
            suggest_memory_bar.visible = False
            refresh_memory_list()
            sync_memory_vault_health()
            show_snack("Nayi memory bhi save kar li 📌", duration=1600)
        conflict_dialog.open = False
        conflict_state["idx"] = -1
        conflict_state["new_note"] = ""
        page.update()

    conflict_dialog = ft.AlertDialog(
        modal=True,
        bgcolor=BG_CHROME,
        title=ft.Text("Similar Memory Found", color=TEXT_PRIMARY, weight=ft.FontWeight.W_600),
        content=ft.Container(
            width=330,
            content=ft.Column(
                tight=True,
                spacing=8,
                controls=[
                    ft.Text("Existing:", size=11, color=TEXT_MUTED),
                    conflict_existing_text,
                    ft.Text("New:", size=11, color=ACCENT_CYAN),
                    conflict_incoming_text,
                ],
            ),
        ),
        actions=[
            ft.TextButton("Cancel", on_click=close_conflict_dialog),
            ft.TextButton("Keep Both", on_click=keep_both_memories),
            ft.Button("Replace Old", on_click=replace_conflicting_memory),
        ],
    )
    page.overlay.append(conflict_dialog)

    def close_edit_memory_dialog(e=None):
        edit_memory_dialog.open = False
        page.update()

    def save_edited_memory(e=None):
        idx = edit_memory_index["idx"]
        updated = format_tagged_memory(repair_mojibake(edit_memory_field.value or ""))
        if 0 <= idx < len(memories) and updated:
            memories[idx] = updated
            save_memories(memories)
            refresh_memory_list()
            sync_memory_vault_health()
            show_snack("Memory update ho gayi ✏️", duration=1500)
        edit_memory_dialog.open = False
        page.update()

    edit_memory_dialog = ft.AlertDialog(
        modal=True,
        bgcolor=BG_CHROME,
        title=ft.Text("Edit Memory", color=TEXT_PRIMARY, weight=ft.FontWeight.W_600),
        content=ft.Container(width=320, content=edit_memory_field),
        actions=[
            ft.TextButton("Cancel", on_click=close_edit_memory_dialog),
            ft.Button("Save", on_click=save_edited_memory),
        ],
    )
    page.overlay.append(edit_memory_dialog)

    def open_edit_memory(idx: int):
        if 0 <= idx < len(memories):
            edit_memory_index["idx"] = idx
            edit_memory_field.value = memories[idx]
            edit_memory_dialog.open = True
            page.update()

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
            memory_list_col.controls.append(ft.Text(empty_msg, size=12.5, color=TEXT_MUTED))
            return

        for idx, mem in filtered:
            def make_del(i: int):
                def _del(e):
                    if 0 <= i < len(memories):
                        memories.pop(i)
                        save_memories(memories)
                        refresh_memory_list()
                        sync_memory_vault_health()
                        page.update()
                return _del

            def make_edit(i: int):
                def _edit(e):
                    open_edit_memory(i)
                return _edit

            memory_list_col.controls.append(
                ft.Container(
                    padding=10,
                    border_radius=12,
                    bgcolor=BG_SURFACE,
                    border=ft.Border.all(1, BORDER_SUBTLE),
                    content=ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Text(mem, size=12.5, color=TEXT_PRIMARY, expand=True),
                            ft.IconButton(
                                icon=ft.Icons.EDIT_OUTLINED,
                                icon_size=17,
                                icon_color=TEXT_MUTED,
                                tooltip="Edit memory",
                                style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
                                on_click=make_edit(idx),
                            ),
                            ft.IconButton(
                                icon=ft.Icons.DELETE_OUTLINE_ROUNDED,
                                icon_size=18,
                                icon_color=ACCENT_RED,
                                tooltip="Delete memory",
                                style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
                                on_click=make_del(idx),
                            ),
                        ],
                    ),
                )
            )

    def add_memory_note(note: str, check_conflict: bool = True):
        clean = format_tagged_memory(repair_mojibake(note))
        if not clean:
            return
        if clean in memories:
            suggested_memory_state["note"] = None
            suggest_memory_bar.visible = False
            show_snack("Ye memory pehle se saved hai bhai.", duration=1400)
            return

        if check_conflict:
            conflict = find_conflicting_memory(clean, memories)
            if conflict is not None:
                c_idx, existing_txt = conflict
                conflict_state["idx"] = c_idx
                conflict_state["new_note"] = clean
                conflict_existing_text.value = existing_txt
                conflict_incoming_text.value = clean
                conflict_dialog.open = True
                page.update()
                return

        memories.insert(0, clean)
        del memories[MAX_MEMORIES:]
        save_memories(memories)
        suggested_memory_state["note"] = None
        suggest_memory_bar.visible = False
        refresh_memory_list()
        sync_memory_vault_health()
        show_snack("Dikshu ne yaad rakh liya 📌", duration=1600)

    def add_memory_from_dialog(e=None):
        val = (new_memory_input.value or "").strip()
        if val:
            new_memory_input.value = ""
            add_memory_note(val, check_conflict=True)

    def run_memory_audit_action(e=None):
        report = audit_memory_vault(memories)
        sync_memory_vault_health()
        dup_count = len(report["duplicate_pairs"])
        short_count = len(report["short_indices"])
        if dup_count == 0 and short_count == 0:
            show_snack("Memory Vault clean hai bhai - no duplicates found ✅", duration=1800)
            return
        msg_parts = []
        if dup_count:
            msg_parts.append(f"{dup_count} near-duplicate pair(s)")
        if short_count:
            msg_parts.append(f"{short_count} very short note(s)")
        show_snack("Audit: " + " • ".join(msg_parts) + " found.", duration=2800)

    def prune_duplicate_memories_action(e=None):
        pruned, removed_count = prune_duplicate_memories(memories)
        if removed_count == 0:
            show_snack("Koi near-duplicate memory nahi mili bhai ✅", duration=1600)
            return
        memories[:] = pruned
        save_memories(memories)
        refresh_memory_list()
        sync_memory_vault_health()
        show_snack(f"Pruned {removed_count} duplicate memory(ies) 🧹", duration=2000)
        page.update()

    def prune_short_memories_action(e=None):
        pruned, removed_count = prune_short_memories(memories)
        if removed_count == 0:
            show_snack("Koi low-signal short memory nahi mili bhai ✅", duration=1600)
            return
        memories[:] = pruned
        save_memories(memories)
        refresh_memory_list()
        sync_memory_vault_health()
        show_snack(f"Trimmed {removed_count} short memory(ies) ✂️", duration=2000)
        page.update()

    backup_json_field = ft.TextField(
        label="Backup JSON (Copy or Paste to Restore)",
        multiline=True,
        min_lines=5,
        max_lines=8,
        text_size=11.5,
        bgcolor=BG_SURFACE,
        border_color=BORDER_SUBTLE,
        border_radius=12,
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
            memories.extend([repair_mojibake(m) for m in restored_mems])
            chat_history.clear()
            chat_history.extend(sanitize_history_entries(restored_hist))
            starred_indices.clear()
            save_starred_indices([])
            refresh_memory_list()
            sync_memory_vault_health()
            render_saved_chat()
            backup_dialog.open = False
            show_snack("Backup restore ho gaya! ✅")
        except Exception as ex:
            show_snack(f"Invalid backup JSON: {ex}", duration=2600)

    backup_dialog = ft.AlertDialog(
        modal=True,
        bgcolor=BG_CHROME,
        title=ft.Text("Backup & Restore", color=TEXT_PRIMARY, weight=ft.FontWeight.W_600),
        content=ft.Container(
            width=340,
            content=ft.Column(
                tight=True,
                spacing=8,
                controls=[
                    ft.Text(
                        "Copy this JSON to save your memories & chat, or paste an older backup below to restore:",
                        size=12,
                        color=TEXT_MUTED,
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

    def _vault_chip(label: str, icon, on_click) -> ft.Container:
        return ft.Container(
            padding=ft.Padding(left=10, right=10, top=6, bottom=6),
            border_radius=12,
            bgcolor=BG_SURFACE_ALT,
            border=ft.Border.all(1, BORDER_SUBTLE),
            on_click=on_click,
            content=ft.Row(
                spacing=5,
                tight=True,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(icon=icon, size=14, color=ACCENT_CYAN),
                    ft.Text(label, size=11.5, weight=ft.FontWeight.W_500, color=TEXT_PRIMARY),
                ],
            ),
        )

    vault_toolbar_row = ft.Row(
        spacing=6,
        scroll=ft.ScrollMode.AUTO,
        controls=[
            _vault_chip("Audit", ft.Icons.FACT_CHECK_OUTLINED, run_memory_audit_action),
            _vault_chip("Dedup", ft.Icons.CLEANING_SERVICES_OUTLINED, prune_duplicate_memories_action),
            _vault_chip("Trim Short", ft.Icons.CONTENT_CUT_ROUNDED, prune_short_memories_action),
        ],
    )

    memory_dialog = ft.AlertDialog(
        modal=True,
        bgcolor=BG_CHROME,
        title=ft.Column(
            spacing=2,
            tight=True,
            controls=[
                ft.Text("Dikshu Memory Vault", color=TEXT_PRIMARY, weight=ft.FontWeight.W_600),
                vault_health_text,
            ],
        ),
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
                                icon_color=ACCENT_CYAN,
                                on_click=add_memory_from_dialog,
                            ),
                        ],
                    ),
                    vault_toolbar_row,
                    ft.Divider(height=1, color=BORDER_SUBTLE),
                    memory_list_col,
                ],
            ),
        ),
        actions=[
            ft.TextButton("Recall Archive", on_click=open_archive_inspector_dialog),
            ft.TextButton("Backup / Restore", on_click=open_backup_dialog),
            ft.TextButton("Done", on_click=close_memory_dialog),
        ],
    )
    page.overlay.append(memory_dialog)

    def open_memory_dialog(e):
        memory_search_input.value = ""
        refresh_memory_list()
        sync_memory_vault_health()
        memory_dialog.open = True
        page.update()

    # --- Transcript Export Dialog + Session Snapshot Card + Starred Digest ---
    snapshot_row = ft.Row(alignment=ft.MainAxisAlignment.SPACE_AROUND, controls=[])
    session_snapshot_card = ft.Container(
        padding=10,
        border_radius=12,
        bgcolor=BG_SURFACE,
        border=ft.Border.all(1, BORDER_SUBTLE),
        content=snapshot_row,
    )
    transcript_field = ft.TextField(
        label="Chat Transcript (Markdown)",
        multiline=True,
        min_lines=5,
        max_lines=9,
        read_only=True,
        text_size=11.5,
        bgcolor=BG_SURFACE,
        border_color=BORDER_SUBTLE,
        border_radius=12,
    )

    def close_transcript_dialog(e=None):
        transcript_dialog.open = False
        page.update()

    def copy_transcript(e=None):
        copy_to_clipboard(transcript_field.value or "")

    def copy_starred_highlights(e=None):
        copy_to_clipboard(build_starred_highlights_markdown(chat_history, starred_indices))

    def save_transcript_file_action(e=None):
        if not chat_history:
            show_snack("Export karne ke liye abhi koi chat nahi hai bhai.")
            return
        try:
            saved_path = save_transcript_markdown_file(chat_history)
            show_snack(f"Saved: {os.path.basename(saved_path)} 📄", duration=2600)
        except Exception as ex:
            show_snack(f"File save failed: {ex}", duration=2400)

    transcript_dialog = ft.AlertDialog(
        modal=False,
        bgcolor=BG_CHROME,
        title=ft.Text("Session Snapshot & Export", color=TEXT_PRIMARY, weight=ft.FontWeight.W_600),
        content=ft.Container(
            width=340,
            content=ft.Column(
                tight=True,
                spacing=8,
                controls=[session_snapshot_card, transcript_field],
            ),
        ),
        actions=[
            ft.TextButton("Close", on_click=close_transcript_dialog),
            ft.TextButton("Copy ⭐", on_click=copy_starred_highlights),
            ft.TextButton("Save .md", on_click=save_transcript_file_action),
            ft.Button("Copy All", on_click=copy_transcript),
        ],
    )
    page.overlay.append(transcript_dialog)

    def open_transcript_dialog(e=None):
        stats = compute_session_stats(chat_history, memories, starred_count=len(starred_indices))
        snapshot_row.controls = [
            ft.Text(f"You: {stats['user_messages']}", size=11, weight=ft.FontWeight.W_600, color=TEXT_PRIMARY, font_family=MONO_FONT),
            ft.Text(f"Bot: {stats['bot_messages']}", size=11, weight=ft.FontWeight.W_600, color=TEXT_PRIMARY, font_family=MONO_FONT),
            ft.Text(f"Mem: {stats['memory_count']}", size=11, weight=ft.FontWeight.W_600, color=ACCENT_CYAN, font_family=MONO_FONT),
            ft.Text(f"⭐ {stats['starred_count']}", size=11, weight=ft.FontWeight.W_600, color=ACCENT_AMBER, font_family=MONO_FONT),
        ]
        transcript_field.value = format_transcript_markdown(chat_history)
        transcript_dialog.open = True
        page.update()

    # --- Draft Queue Bar (Offline / Failed Turn Queue + Backoff Drain) ---
    draft_queue_label = ft.Text(
        "",
        size=11.5,
        color=TEXT_PRIMARY,
        expand=True,
        max_lines=1,
        overflow=ft.TextOverflow.ELLIPSIS,
    )

    def sync_draft_queue_bar():
        if not draft_queue:
            draft_queue_bar.visible = False
            return
        summary = summarize_draft_queue(draft_queue, min_retry_gap_seconds=15.0)
        top_draft = draft_queue[0]
        attempts = int(top_draft.get("attempts", 0) or 0)
        att_label = f" • try {attempts}" if attempts > 0 else ""
        ready_tag = f" • {summary['ready']} ready" if summary["ready"] else ""
        draft_queue_label.value = (
            f"Queued ({summary['total']}){ready_tag}: \"{top_draft.get('text', '')}\" [{top_draft.get('lens_key', 'Normal')}]{att_label}"
        )
        draft_queue_bar.visible = True

    def flush_next_draft(e=None, respect_backoff: bool = False):
        if not draft_queue or stream_control["active"]:
            return
        if respect_backoff:
            idx, item = peek_next_ready_draft(draft_queue, min_retry_gap_seconds=15.0)
            if idx < 0 or not item:
                return
            draft_queue.pop(idx)
        else:
            item = draft_queue.pop(0)
        save_draft_queue(draft_queue)
        sync_draft_queue_bar()
        lens_key = item.get("lens_key", "Normal")
        active_lens_state["key"] = lens_key
        cid_mode_state["active"] = lens_key == "CID Dossier"
        refresh_lens_row()
        sync_header_state()
        dispatch_send(override_text=item.get("text", ""))

    def discard_queued_drafts(e=None):
        draft_queue.clear()
        save_draft_queue(draft_queue)
        sync_draft_queue_bar()
        show_snack("Queued drafts cleared.", duration=1300)
        page.update()

    draft_queue_bar = ft.Container(
        visible=False,
        padding=ft.Padding(left=12, right=6, top=5, bottom=5),
        border_radius=12,
        bgcolor=BG_SURFACE,
        border=ft.Border.all(1, ft.Colors.with_opacity(0.35, ACCENT_AMBER)),
        content=ft.Row(
            spacing=6,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.SCHEDULE_SEND_ROUNDED, size=16, color=ACCENT_AMBER),
                draft_queue_label,
                ft.TextButton("Send Next", on_click=lambda e: flush_next_draft(e, respect_backoff=False)),
                ft.IconButton(
                    icon=ft.Icons.DELETE_SWEEP_ROUNDED,
                    icon_size=16,
                    icon_color=TEXT_MUTED,
                    tooltip="Clear queued drafts",
                    style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
                    on_click=discard_queued_drafts,
                ),
            ],
        ),
    )

    def queue_message_draft(raw_text: str, lens_key: str):
        clean = repair_mojibake(raw_text).strip()
        if not clean:
            return
        draft_queue.append(
            {
                "text": clean,
                "lens_key": lens_key,
                "queued_at": current_timestamp(),
                "attempts": 1,
                "last_attempt_ts": time.time(),
            }
        )
        save_draft_queue(draft_queue)
        sync_draft_queue_bar()

    # --- Live Two-Way Conversation Bar + Exit Handler ---
    live_call_status = ft.Text("Live voice idle", size=11.5, color=TEXT_PRIMARY, expand=True)
    live_call_health_chip = ft.Text("Turns 0 • Slot 0/7", size=10.5, color=ACCENT_CYAN, font_family=MONO_FONT)
    live_call_phase_icon = ft.Icon(ft.Icons.RECORD_VOICE_OVER_ROUNDED, size=18, color=ACCENT_CYAN)
    live_call_recordings_history: list[str] = []
    live_call_player_ref: dict = {"player": None}
    LIVE_CALL_RETENTION_LIMIT = 7

    def _sync_live_call_health_chip() -> None:
        phase = live_call_state.get("phase", "idle")
        if phase == "listening":
            live_call_phase_icon.color = ACCENT_RED
        elif phase == "thinking":
            live_call_phase_icon.color = ACCENT_AMBER
        elif phase == "speaking":
            live_call_phase_icon.color = ACCENT_GREEN
        else:
            live_call_phase_icon.color = ACCENT_CYAN
        live_call_health_chip.value = build_call_health_summary(
            turns_completed=int(live_call_state.get("turns_completed", 0)),
            retained_recordings=len(live_call_recordings_history),
            retention_limit=LIVE_CALL_RETENTION_LIMIT,
            last_tts_ok=live_call_state.get("last_tts_ok"),
        )

    def _register_live_recording(path: str | None) -> None:
        if not path:
            return
        if path not in live_call_recordings_history:
            live_call_recordings_history.append(path)
        while len(live_call_recordings_history) > LIVE_CALL_RETENTION_LIMIT:
            oldest = live_call_recordings_history.pop(0)
            try:
                if oldest and os.path.exists(oldest):
                    os.remove(oldest)
            except OSError:
                pass
        _sync_live_call_health_chip()

    def _release_service_control(ctrl) -> None:
        if ctrl is None:
            return
        for collection in (active_audio_players, page.services):
            try:
                if ctrl in collection:
                    collection.remove(ctrl)
            except Exception:
                pass

    def _cleanup_live_call_artifacts(clear_all: bool = False) -> None:
        player = live_call_player_ref.get("player")
        live_call_player_ref["player"] = None
        _release_service_control(player)

        if clear_all:
            for path in list(live_call_recordings_history):
                try:
                    if path and os.path.exists(path):
                        os.remove(path)
                except OSError:
                    pass
            live_call_recordings_history.clear()
            try:
                cleanup_voice_recordings(
                    referenced_paths=_collect_referenced_audio_paths(),
                    include_scenes=False,
                )
            except Exception:
                pass
            _sync_live_call_health_chip()

    async def end_live_conversation(reason: str = "Conversation ended"):
        summary = build_call_health_summary(
            turns_completed=int(live_call_state.get("turns_completed", 0)),
            retained_recordings=len(live_call_recordings_history),
            retention_limit=LIVE_CALL_RETENTION_LIMIT,
            last_tts_ok=live_call_state.get("last_tts_ok"),
        )
        save_live_call_digest(summary, int(live_call_state.get("turns_completed", 0)))
        hero_last_call_text.value = f"Last call: {summary}"
        hero_last_call_text.color = ACCENT_CYAN
        live_call_state["active"] = False
        live_call_state["phase"] = "idle"
        ev = live_call_state.get("stop_event")
        if ev is not None:
            ev.set()
            live_call_state["stop_event"] = None

        stop_ev = stream_control.get("cancel_event")
        if stop_ev is not None:
            stop_ev.set()

        _stop_recording_timer()
        if recording_state["active"] and audio_recorder is not None:
            try:
                await audio_recorder.stop_recording()
            except Exception:
                pass
        recording_state["active"] = False
        recording_state["path"] = None
        recording_state["seconds"] = 0
        mic_inline_btn.icon = ft.Icons.MIC_ROUNDED
        mic_inline_btn.icon_color = ACCENT_CYAN

        stop_any_active_audio(reset_position=True)
        active_turn_player = live_call_player_ref.get("player")
        if active_turn_player is not None:
            try:
                if hasattr(active_turn_player, "release"):
                    await active_turn_player.release()
            except Exception:
                pass
        if sight_audio_player is not None:
            try:
                if hasattr(sight_audio_player, "release"):
                    await sight_audio_player.release()
                elif hasattr(sight_audio_player, "pause"):
                    sight_audio_player.pause()
            except Exception:
                pass

        # Keep chat_history & memories intact; clear unreferenced live-call recordings on exit
        _cleanup_live_call_artifacts(clear_all=True)

        live_call_bar.visible = False
        set_inputs_enabled(True)
        sync_live_call_ui()
        sync_header_state(f"{reason} • {summary}")
        show_snack(f"{reason} 👋", duration=1600)
        page.update()

    async def _run_live_conversation_loop(stop_ev: threading.Event):
        live_call_state["task_running"] = True
        live_call_state["turns_completed"] = 0
        live_call_state["last_tts_ok"] = None
        _sync_live_call_health_chip()
        try:
            while not stop_ev.is_set() and live_call_state["active"]:
                api_key = load_api_key()
                if not api_key:
                    live_call_status.value = "Set Gemini API Key first"
                    page.update()
                    break

                if audio_recorder is None:
                    live_call_status.value = "Mic unavailable — type & send, or tap Exit"
                    page.update()
                    if not stop_ev.is_set() and live_call_state["active"]:
                        await asyncio.sleep(max(1.0, LIVE_TURN_GAP_SECONDS * 2))
                    continue

                live_call_state["phase"] = "listening"
                live_call_status.value = f"Listening ({LIVE_TURN_LISTEN_SECONDS}s)..."
                _sync_live_call_health_chip()
                sync_header_state()
                page.update()

                rec_path = new_voice_note_path()
                try:
                    await audio_recorder.start_recording(output_path=rec_path)
                except Exception:
                    live_call_status.value = "Mic start failed — tap Exit or retry"
                    page.update()
                    if not stop_ev.is_set() and live_call_state["active"]:
                        await asyncio.sleep(max(1.0, LIVE_TURN_GAP_SECONDS * 2))
                    continue

                for _ in range(LIVE_TURN_LISTEN_SECONDS):
                    if stop_ev.is_set() or not live_call_state["active"]:
                        break
                    await asyncio.sleep(1.0)

                saved_path = None
                try:
                    saved_path = await audio_recorder.stop_recording()
                except Exception:
                    saved_path = None

                if stop_ev.is_set() or not live_call_state["active"]:
                    break

                audio_path = saved_path or rec_path
                _register_live_recording(audio_path)
                ok, _ = validate_attachment_guardrails(audio_path or "", "audio")
                if not audio_path or not ok:
                    if not stop_ev.is_set() and live_call_state["active"]:
                        await asyncio.sleep(LIVE_TURN_GAP_SECONDS)
                    continue

                live_call_state["phase"] = "thinking"
                live_call_status.value = "Dikshu thinking..."
                _sync_live_call_health_chip()
                sync_header_state()
                page.update()

                try:
                    mime_aud, b64_aud = await asyncio.to_thread(encode_audio_file, audio_path)
                    sys_prompt = get_dynamic_system_prompt(
                        memories,
                        cid_mode=cid_mode_state["active"],
                        query_hint="live two-way voice",
                        archived_memories=archived_recall,
                    )
                    reply = await asyncio.to_thread(
                        _ask_gemini_single_turn,
                        api_key,
                        sys_prompt,
                        [
                            {"inline_data": {"mime_type": mime_aud, "data": b64_aud}},
                            {
                                "text": (
                                    "Reply naturally in 1-2 short Hinglish sentences for a live voice call. "
                                    "If the user explicitly asks to end/exit/bye/quit, reply briefly with 'Alright bhai, bye!'."
                                )
                            },
                        ],
                        220,
                        0.75,
                    )
                except Exception as turn_ex:
                    print(f"[Dixit Live] turn gemini err={turn_ex}")
                    if not stop_ev.is_set() and live_call_state["active"]:
                        await asyncio.sleep(LIVE_TURN_GAP_SECONDS)
                    continue

                if stop_ev.is_set() or not live_call_state["active"]:
                    break

                spoken, _ = parse_sight_response(reply)
                spoken_clean = (spoken or reply or "").strip()
                if not spoken_clean:
                    if not stop_ev.is_set() and live_call_state["active"]:
                        await asyncio.sleep(LIVE_TURN_GAP_SECONDS)
                    continue

                spoken_norm = " ".join(
                    "".join(ch if ch.isalnum() or ch.isspace() else " " for ch in spoken_clean.lower()).split()
                )
                exit_markers = (
                    "alright bhai bye",
                    "bye bhai",
                    "jaldi bye",
                    "baad mein baat",
                    "baad me baat",
                    "call band",
                    "exit kar",
                    "goodbye",
                )
                user_asked_exit = (
                    is_exit_command(spoken_clean)
                    or any(marker in spoken_norm for marker in exit_markers)
                    or ("bye" in spoken_norm.split() and len(spoken_norm.split()) <= 18)
                )

                live_call_state["turns_completed"] += 1
                turn_count = live_call_state["turns_completed"]
                ts_now = current_timestamp()
                date_now = current_date_iso()
                chat_history.append(
                    {"role": "model", "parts": [{"text": spoken_clean}], "timestamp": ts_now, "date": date_now}
                )
                save_history(sanitize_history_entries(chat_history))
                render_saved_chat()

                if user_asked_exit:
                    live_call_state["active"] = False
                    live_call_state["phase"] = "idle"
                    stop_ev.set()
                    page.run_task(end_live_conversation, "Exited live conversation")
                    break

                live_call_state["phase"] = "speaking"
                live_call_status.value = "Dikshu speaking..."
                _sync_live_call_health_chip()
                sync_header_state()

                saved_mp3 = ""
                for attempt in range(2):
                    base_mp3 = new_live_turn_audio_path()
                    mp3_path = os.path.join(
                        os.path.dirname(base_mp3),
                        f"live_call_turn_{turn_count}_{int(time.time() * 1000)}_{attempt}.mp3",
                    )
                    try:
                        saved_mp3 = await synthesize_hinglish_mp3(
                            spoken_clean,
                            mp3_path,
                            voice="hi-IN-MadhurNeural",
                            rate="+10%",
                        )
                    except Exception as tts_ex:
                        print(f"[Dixit Live] tts attempt {attempt} err={tts_ex}")
                        saved_mp3 = ""
                    if saved_mp3 and os.path.exists(saved_mp3) and os.path.getsize(saved_mp3) > 0:
                        break
                    await asyncio.sleep(min(0.25, LIVE_TURN_GAP_SECONDS * 0.5))

                if saved_mp3:
                    _register_live_recording(saved_mp3)

                saved_mp3_valid = bool(
                    saved_mp3 and os.path.exists(saved_mp3) and os.path.getsize(saved_mp3) > 0
                )
                live_call_state["last_tts_ok"] = saved_mp3_valid
                _sync_live_call_health_chip()
                print(
                    f"[Dixit Live] turn={turn_count} valid={saved_mp3_valid} path={saved_mp3} text_len={len(spoken_clean)}"
                )

                if saved_mp3_valid and fta is not None and hasattr(fta, "Audio") and live_call_state["active"]:
                    turn_player = None
                    playback_done = asyncio.Event()

                    def _on_turn_audio_state(ev):
                        state_val = str(getattr(ev, "data", "") or "").lower()
                        if state_val in ("completed", "disposed", "stopped"):
                            playback_done.set()

                    try:
                        if sight_audio_player is not None:
                            try:
                                await sight_audio_player.release()
                            except Exception:
                                pass
                        turn_player = fta.Audio(
                            src=saved_mp3,
                            autoplay=False,
                            on_state_change=_on_turn_audio_state,
                        )
                        live_call_player_ref["player"] = turn_player
                        active_audio_players.append(turn_player)
                        page.services.append(turn_player)
                        page.update()
                        await asyncio.sleep(0.05)
                        await turn_player.play()
                        est_wait = max(0.8, min(10.0, len(spoken_clean) / 15.0))
                        try:
                            await asyncio.wait_for(playback_done.wait(), timeout=est_wait)
                        except asyncio.TimeoutError:
                            pass
                    except Exception as ex:
                        print(f"[Dixit Live] audio play err={ex}")
                        live_call_state["last_tts_ok"] = False
                        _sync_live_call_health_chip()
                        speak_text_async(spoken_clean, enabled=True)
                        await asyncio.sleep(max(0.6, LIVE_TURN_GAP_SECONDS))
                    finally:
                        live_call_player_ref["player"] = None
                        if turn_player is not None:
                            try:
                                await turn_player.release()
                            except Exception:
                                pass
                            _release_service_control(turn_player)
                else:
                    page.update()
                    speak_text_async(spoken_clean, enabled=True)
                    await asyncio.sleep(max(0.6, LIVE_TURN_GAP_SECONDS))

                if user_asked_exit:
                    live_call_state["active"] = False
                    live_call_state["phase"] = "idle"
                    stop_ev.set()
                    page.run_task(end_live_conversation, "Exited live conversation")
                    break

                # Rolling eviction after the 7th turn: recording 1 is erased, then oldest on each subsequent turn
                if turn_count >= LIVE_CALL_RETENTION_LIMIT:
                    _cleanup_live_call_artifacts(clear_all=False)

                if not stop_ev.is_set() and live_call_state["active"]:
                    await asyncio.sleep(LIVE_TURN_GAP_SECONDS)
        finally:
            live_call_state["task_running"] = False

    def start_live_conversation(e=None):
        if live_call_state["active"]:
            return
        stop_ev = threading.Event()
        live_call_state.update(
            {
                "active": True,
                "phase": "listening",
                "stop_event": stop_ev,
                "turns_completed": 0,
                "last_tts_ok": None,
            }
        )
        live_call_bar.visible = True
        live_call_status.value = "Starting live voice..."
        _sync_live_call_health_chip()
        sync_live_call_ui()
        sync_header_state()
        page.update()
        if not live_call_state["task_running"]:
            page.run_task(_run_live_conversation_loop, stop_ev)

    live_call_bar = ft.Container(
        visible=False,
        padding=ft.Padding(left=12, right=8, top=6, bottom=6),
        border_radius=12,
        bgcolor=BG_SURFACE_ALT,
        border=ft.Border.all(1, ft.Colors.with_opacity(0.55, ACCENT_CYAN)),
        content=ft.Row(
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                live_call_phase_icon,
                live_call_status,
                live_call_health_chip,
                ft.Button(
                    "Exit",
                    icon=ft.Icons.CALL_END_ROUNDED,
                    bgcolor=ACCENT_RED,
                    color=ft.Colors.WHITE,
                    on_click=lambda e: page.run_task(end_live_conversation, "Exited live conversation"),
                ),
            ],
        ),
    )

    # === MAIN SECTION 3: CHAT VIEWPORT, STARS, SEARCH JUMP, AUDIO & RANDOM CHECK-INS ===
    async def scroll_to_bottom(e=None):
        user_is_scrolled_up["flag"] = False
        scroll_down_btn.visible = False
        try:
            page.update()
        except Exception:
            pass
        try:
            await chat_list.scroll_to(offset=-1, duration=140)
        except Exception:
            try:
                await chat_list.scroll_to(offset=-1, duration=0)
            except Exception:
                pass

    async def force_scroll_bottom(force: bool = True):
        if chat_search_state["query"] or chat_search_state["starred_only"]:
            return
        if not force and user_is_scrolled_up["flag"]:
            return
        user_is_scrolled_up["flag"] = False
        scroll_down_btn.visible = False
        try:
            await chat_list.scroll_to(offset=-1, duration=0)
        except Exception:
            pass

    def on_chat_scroll(e):
        if chat_search_state["query"] or chat_search_state["starred_only"]:
            return
        try:
            pixels = getattr(e, "pixels", None)
            max_extent = getattr(e, "max_scroll_extent", None)
            if pixels is not None and max_extent is not None and max_extent > 0:
                far_up = (max_extent - pixels) > 80
                user_is_scrolled_up["flag"] = far_up
                if scroll_down_btn.visible != far_up:
                    scroll_down_btn.visible = far_up
                    page.update()
        except Exception:
            pass

    chat_list = ft.ListView(
        expand=True,
        spacing=12,
        auto_scroll=False,
        padding=ft.Padding(left=14, right=14, top=16, bottom=28),
        on_scroll=on_chat_scroll,
    )

    scroll_down_btn = ft.Container(
        visible=False,
        right=16,
        bottom=14,
        border_radius=20,
        bgcolor=BG_SURFACE_ALT,
        border=ft.Border.all(1, BORDER_SUBTLE),
        padding=8,
        on_click=scroll_to_bottom,
        content=ft.Icon(ft.Icons.KEYBOARD_ARROW_DOWN_ROUNDED, size=20, color=TEXT_PRIMARY),
    )

    hero_intro_card = ft.Container(
        padding=18,
        border_radius=20,
        bgcolor=BG_SURFACE,
        border=ft.Border.all(1, BORDER_SUBTLE),
        content=ft.Column(
            spacing=10,
            tight=True,
            controls=[
                ft.Row(
                    spacing=12,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Container(
                            width=46,
                            height=46,
                            border_radius=16,
                            gradient=user_gradient,
                            bgcolor=ACCENT_BLUE,
                            alignment=ft.Alignment(0, 0),
                            content=ft.Text("D", color=ft.Colors.WHITE, weight=ft.FontWeight.BOLD, size=20),
                        ),
                        ft.Column(
                            spacing=2,
                            tight=True,
                            expand=True,
                            controls=[
                                ft.Text("Dixit.AI • Cousin & CID Buddy", weight=ft.FontWeight.W_700, size=15, color=TEXT_PRIMARY),
                                hero_last_call_text,
                            ],
                        ),
                    ],
                ),
            ],
        ),
    )

    def toggle_star_index(msg_idx: int | None):
        if msg_idx is None or msg_idx < 0:
            return
        if msg_idx in starred_indices:
            starred_indices.remove(msg_idx)
            show_snack("Star hata diya.", duration=1200)
        else:
            starred_indices.add(msg_idx)
            show_snack("Message starred ⭐", duration=1200)
        save_starred_indices(sorted(starred_indices))
        render_saved_chat()
        page.update()

    # --- In-Chat Search + Starred Filter + Match Jump (▲ / ▼) ---
    chat_search_count_text = ft.Text("", size=11, color=TEXT_MUTED, font_family=MONO_FONT)

    async def jump_to_search_match(delta: int):
        keys = chat_search_state["match_keys"]
        if not keys:
            return
        total = len(keys)
        next_idx = (chat_search_state["current_idx"] + delta) % total
        chat_search_state["current_idx"] = next_idx
        target_key = keys[next_idx]
        chat_search_count_text.value = f"{next_idx + 1}/{total}"

        for ctrl in chat_list.controls:
            k = getattr(ctrl, "key", None)
            if isinstance(k, str) and k.startswith("search_match_"):
                box = ctrl.controls[0] if getattr(ctrl, "controls", None) else None
                if isinstance(box, ft.Container):
                    is_active = k == target_key
                    box.border = ft.Border.all(
                        2 if is_active else 1.5,
                        ACCENT_AMBER if is_active else ACCENT_CYAN,
                    )
        page.update()
        try:
            await chat_list.scroll_to(key=target_key, duration=180)
        except Exception:
            pass

    prev_match_btn = ft.IconButton(
        icon=ft.Icons.KEYBOARD_ARROW_UP_ROUNDED,
        icon_size=18,
        icon_color=TEXT_MUTED,
        tooltip="Previous match",
        style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
        on_click=lambda e: page.run_task(jump_to_search_match, -1),
    )
    next_match_btn = ft.IconButton(
        icon=ft.Icons.KEYBOARD_ARROW_DOWN_ROUNDED,
        icon_size=18,
        icon_color=TEXT_MUTED,
        tooltip="Next match",
        style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
        on_click=lambda e: page.run_task(jump_to_search_match, 1),
    )

    def toggle_starred_filter(e=None):
        chat_search_state["starred_only"] = not chat_search_state["starred_only"]
        starred_filter_btn.icon_color = ACCENT_AMBER if chat_search_state["starred_only"] else TEXT_MUTED
        if not chat_search_state["open"]:
            chat_search_state["open"] = True
            chat_search_bar.visible = True
        render_saved_chat()
        page.update()
        if chat_search_state["match_keys"]:
            page.run_task(jump_to_search_match, 0)

    starred_filter_btn = ft.IconButton(
        icon=ft.Icons.STAR_ROUNDED,
        icon_size=18,
        icon_color=TEXT_MUTED,
        tooltip="Filter starred messages",
        style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
        on_click=toggle_starred_filter,
    )

    def on_search_query_changed(e):
        chat_search_state["query"] = (e.control.value or "").strip().lower()
        render_saved_chat()
        page.update()
        if chat_search_state["match_keys"]:
            page.run_task(jump_to_search_match, 0)

    chat_search_field = ft.TextField(
        hint_text="Search in chat...",
        dense=True,
        expand=True,
        border=ft.InputBorder.NONE,
        color=TEXT_PRIMARY,
        hint_style=ft.TextStyle(color=TEXT_MUTED, size=13),
        on_change=on_search_query_changed,
    )

    def toggle_chat_search(e=None):
        chat_search_state["open"] = not chat_search_state["open"]
        chat_search_bar.visible = chat_search_state["open"]
        if not chat_search_state["open"]:
            chat_search_state["query"] = ""
            chat_search_state["starred_only"] = False
            starred_filter_btn.icon_color = TEXT_MUTED
            chat_search_state["match_keys"] = []
            chat_search_state["current_idx"] = -1
            chat_search_field.value = ""
            chat_search_count_text.value = ""
            user_is_scrolled_up["flag"] = False
            scroll_down_btn.visible = False
            render_saved_chat()
        page.update()

    chat_search_bar = ft.Container(
        visible=False,
        padding=ft.Padding(left=14, right=6, top=6, bottom=6),
        bgcolor=BG_CHROME,
        border=ft.Border.only(bottom=ft.BorderSide(1, BORDER_SUBTLE)),
        content=ft.Row(
            spacing=4,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.SEARCH_ROUNDED, size=18, color=ACCENT_CYAN),
                chat_search_field,
                starred_filter_btn,
                chat_search_count_text,
                prev_match_btn,
                next_match_btn,
                ft.IconButton(
                    icon=ft.Icons.CLOSE_ROUNDED,
                    icon_size=18,
                    icon_color=TEXT_MUTED,
                    tooltip="Close search",
                    on_click=toggle_chat_search,
                ),
            ],
        ),
    )

    # --- "Remember this?" Auto-Suggest Bar ---
    suggest_memory_label = ft.Text(
        "",
        size=11.5,
        color=TEXT_PRIMARY,
        expand=True,
        max_lines=1,
        overflow=ft.TextOverflow.ELLIPSIS,
    )

    def accept_suggested_memory(e=None):
        note = suggested_memory_state.get("note")
        if note:
            add_memory_note(note, check_conflict=True)
            page.update()

    def dismiss_suggested_memory(e=None):
        suggested_memory_state["note"] = None
        suggest_memory_bar.visible = False
        page.update()

    suggest_memory_bar = ft.Container(
        visible=False,
        padding=ft.Padding(left=12, right=8, top=5, bottom=5),
        border_radius=12,
        bgcolor=BG_SURFACE,
        border=ft.Border.all(1, ft.Colors.with_opacity(0.35, ACCENT_CYAN)),
        content=ft.Row(
            spacing=6,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.LIGHTBULB_OUTLINE_ROUNDED, size=16, color=ACCENT_CYAN),
                suggest_memory_label,
                ft.TextButton("Save 📌", on_click=accept_suggested_memory),
                ft.IconButton(
                    icon=ft.Icons.CLOSE_ROUNDED,
                    icon_size=15,
                    icon_color=TEXT_MUTED,
                    style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
                    on_click=dismiss_suggested_memory,
                ),
            ],
        ),
    )

    chat_stage = ft.Container(
        expand=True,
        bgcolor=BG_CANVAS,
        content=ft.Column(
            expand=True,
            spacing=0,
            controls=[
                chat_search_bar,
                ft.Stack(
                    expand=True,
                    controls=[chat_list, scroll_down_btn],
                ),
            ],
        ),
    )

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
                        bgcolor=BG_SURFACE,
                        border=ft.Border.all(1, BORDER_SUBTLE),
                        content=ft.Text(day_label, size=10.5, weight=ft.FontWeight.W_600, color=TEXT_MUTED, font_family=MONO_FONT),
                    )
                ],
            )
        )

    def build_timestamp_footer(
        ts_text: str,
        fg_color,
        is_user: bool = False,
        msg_index: int | None = None,
        is_starred: bool = False,
        speak_text: str | None = None,
        pin_text: str | None = None,
        copy_text: str | None = None,
        on_retry=None,
    ) -> ft.Row:
        footer_controls: list[ft.Control] = []

        if on_retry is not None:
            footer_controls.append(
                ft.IconButton(
                    icon=ft.Icons.REFRESH_ROUNDED,
                    icon_size=14,
                    icon_color=ACCENT_RED,
                    tooltip="Retry sending",
                    style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
                    on_click=on_retry,
                )
            )

        if msg_index is not None:
            footer_controls.append(
                ft.IconButton(
                    icon=ft.Icons.STAR_ROUNDED if is_starred else ft.Icons.STAR_OUTLINE_ROUNDED,
                    icon_size=14,
                    icon_color=ACCENT_AMBER if is_starred else ft.Colors.with_opacity(0.65, fg_color),
                    tooltip="Star / Unstar message",
                    style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
                    on_click=lambda e, idx=msg_index: toggle_star_index(idx),
                )
            )

        if copy_text:
            footer_controls.append(
                ft.IconButton(
                    icon=ft.Icons.COPY_ROUNDED,
                    icon_size=13,
                    icon_color=ft.Colors.with_opacity(0.65, fg_color),
                    tooltip="Copy message",
                    style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
                    on_click=lambda e, t=copy_text: copy_to_clipboard(t),
                )
            )

        if pin_text:
            footer_controls.append(
                ft.IconButton(
                    icon=ft.Icons.PUSH_PIN_ROUNDED,
                    icon_size=13,
                    icon_color=ft.Colors.with_opacity(0.65, fg_color),
                    tooltip="Save to Dikshu Memory",
                    style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
                    on_click=lambda e, t=pin_text: add_memory_note(t, check_conflict=True),
                )
            )

        if speak_text and not is_user:
            footer_controls.append(
                ft.IconButton(
                    icon=ft.Icons.VOLUME_UP_ROUNDED,
                    icon_size=14,
                    icon_color=ft.Colors.with_opacity(0.65, fg_color),
                    tooltip="Listen aloud",
                    style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
                    on_click=lambda e, t=speak_text: speak_text_async(t, enabled=True),
                )
            )

        footer_controls.append(ft.Text(ts_text, size=10, color=ft.Colors.with_opacity(0.68, fg_color), font_family=MONO_FONT))

        if is_user:
            footer_controls.append(
                ft.Text("✓✓", size=10, weight=ft.FontWeight.BOLD, color=ft.Colors.with_opacity(0.88, fg_color), font_family=MONO_FONT)
            )

        return ft.Row(
            alignment=ft.MainAxisAlignment.END,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=3,
            tight=True,
            controls=footer_controls,
        )

    def build_bubble_row(
        content_control: ft.Control,
        is_user: bool,
        is_cid_case: bool = False,
        is_search_match: bool = False,
        row_key: str | None = None,
        msg_index: int | None = None,
    ) -> ft.Row:
        if is_search_match:
            border_width = 1.5
            border_color = ACCENT_CYAN
        elif is_cid_case and not is_user:
            border_width = 1
            border_color = ft.Colors.with_opacity(0.55, ACCENT_AMBER)
        elif is_user:
            border_width = 0
            border_color = ft.Colors.TRANSPARENT
        else:
            border_width = 1
            border_color = BORDER_SUBTLE

        bubble_bg = ACCENT_BLUE if is_user else (BG_SURFACE_ALT if is_cid_case else BG_SURFACE)
        bubble_box = ft.Container(
            content=content_control,
            bgcolor=None if (is_user and user_gradient) else bubble_bg,
            gradient=user_gradient if is_user else None,
            border=ft.Border.all(border_width, border_color) if border_width > 0 else None,
            padding=ft.Padding(left=14, right=14, top=10, bottom=7),
            border_radius=make_bubble_radius(is_user),
            width=MAX_BUBBLE_WIDTH,
        )
        row_controls: list[ft.Control] = []
        if selection_state["active"] and msg_index is not None and not is_user:
            row_controls.append(
                ft.Checkbox(
                    value=(msg_index in selection_state["indices"]),
                    on_change=lambda e, idx=msg_index: toggle_message_selection(idx, bool(e.control.value)),
                )
            )
        row_controls.append(bubble_box)
        if selection_state["active"] and msg_index is not None and is_user:
            row_controls.append(
                ft.Checkbox(
                    value=(msg_index in selection_state["indices"]),
                    on_change=lambda e, idx=msg_index: toggle_message_selection(idx, bool(e.control.value)),
                )
            )
        return ft.Row(
            key=row_key,
            alignment=ft.MainAxisAlignment.END if is_user else ft.MainAxisAlignment.START,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=row_controls,
        )

    def build_doc_card(doc_name: str, doc_path: str | None, fg_color) -> ft.Container:
        size_str = format_file_size(doc_path) if doc_path else ""
        subtitle = f"Document • {size_str}" if size_str else "Document"
        return ft.Container(
            padding=10,
            border_radius=12,
            bgcolor=ft.Colors.with_opacity(0.12, fg_color),
            content=ft.Row(
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(icon=ft.Icons.DESCRIPTION_ROUNDED, color=fg_color, size=22),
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
                            ft.Text(subtitle, color=ft.Colors.with_opacity(0.75, fg_color), size=11, font_family=MONO_FONT),
                        ],
                    ),
                ],
            ),
        )

    def build_audio_card(audio_name: str, audio_path: str | None, fg_color) -> ft.Container:
        size_str = format_file_size(audio_path) if audio_path else ""
        default_sub = f"Voice Note • {size_str}" if size_str else "Voice Note"
        can_play = bool(audio_path and os.path.exists(audio_path) and hasattr(ft, "Audio"))

        subtitle_ctrl = ft.Text(default_sub, color=ft.Colors.with_opacity(0.75, fg_color), size=11, font_family=MONO_FONT)
        play_btn = ft.IconButton(
            icon=ft.Icons.PLAY_ARROW_ROUNDED if can_play else ft.Icons.GRAPHIC_EQ_ROUNDED,
            icon_color=fg_color,
            icon_size=22,
            tooltip="Play / Pause Voice Note" if can_play else "Voice Note",
            style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
        )
        stop_btn = ft.IconButton(
            visible=False,
            icon=ft.Icons.STOP_ROUNDED,
            icon_color=fg_color,
            icon_size=19,
            tooltip="Stop Voice Note",
            style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
        )

        if can_play:
            card_state = {"player": None, "playing": False}

            def _reset_card_ui():
                card_state["playing"] = False
                play_btn.icon = ft.Icons.PLAY_ARROW_ROUNDED
                stop_btn.visible = False
                subtitle_ctrl.value = default_sub

            def stop_this_audio(e=None):
                try:
                    if card_state["player"] is not None:
                        if hasattr(card_state["player"], "release"):
                            card_state["player"].release()
                        else:
                            card_state["player"].pause()
                except Exception:
                    pass
                _reset_card_ui()
                if current_audio_state.get("player") is card_state.get("player"):
                    current_audio_state["playing"] = False
                    current_audio_state["play_btn"] = None
                    current_audio_state["stop_btn"] = None
                    current_audio_state["subtitle_ctrl"] = None
                    current_audio_state["default_subtitle"] = ""
                page.update()

            def toggle_play(e):
                try:
                    is_same_active = (
                        current_audio_state.get("player") is not None
                        and current_audio_state.get("player") is card_state.get("player")
                    )
                    if not is_same_active:
                        stop_any_active_audio(reset_position=True)

                    if card_state["player"] is None:
                        player = ft.Audio(
                            src=audio_path,
                            autoplay=True,
                            on_state_change=lambda ev: _on_state(ev.data),
                        )
                        card_state["player"] = player
                        active_audio_players.append(player)
                        page.services.append(player)
                        card_state["playing"] = True
                        play_btn.icon = ft.Icons.PAUSE_ROUNDED
                        stop_btn.visible = True
                        subtitle_ctrl.value = "Playing..."
                        current_audio_state["player"] = player
                        current_audio_state["playing"] = True
                        current_audio_state["play_btn"] = play_btn
                        current_audio_state["stop_btn"] = stop_btn
                        current_audio_state["subtitle_ctrl"] = subtitle_ctrl
                        current_audio_state["default_subtitle"] = default_sub
                        page.update()
                    elif card_state["playing"]:
                        card_state["player"].pause()
                        card_state["playing"] = False
                        play_btn.icon = ft.Icons.PLAY_ARROW_ROUNDED
                        subtitle_ctrl.value = f"Paused • {default_sub}"
                        current_audio_state["playing"] = False
                        page.update()
                    else:
                        card_state["player"].resume()
                        card_state["playing"] = True
                        play_btn.icon = ft.Icons.PAUSE_ROUNDED
                        stop_btn.visible = True
                        subtitle_ctrl.value = "Playing..."
                        current_audio_state["player"] = card_state["player"]
                        current_audio_state["playing"] = True
                        current_audio_state["play_btn"] = play_btn
                        current_audio_state["stop_btn"] = stop_btn
                        current_audio_state["subtitle_ctrl"] = subtitle_ctrl
                        current_audio_state["default_subtitle"] = default_sub
                        page.update()
                except Exception:
                    show_snack("Audio play nahi ho paya is device par.")

            def _on_state(state_str):
                if str(state_str).lower() == "completed":
                    _reset_card_ui()
                    if current_audio_state.get("player") is card_state.get("player"):
                        current_audio_state["playing"] = False
                        current_audio_state["play_btn"] = None
                        current_audio_state["stop_btn"] = None
                        current_audio_state["subtitle_ctrl"] = None
                        current_audio_state["default_subtitle"] = ""
                    try:
                        page.update()
                    except Exception:
                        pass

            play_btn.on_click = toggle_play
            stop_btn.on_click = stop_this_audio

        return ft.Container(
            padding=10,
            border_radius=12,
            bgcolor=ft.Colors.with_opacity(0.12, fg_color),
            content=ft.Row(
                spacing=6,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    play_btn,
                    stop_btn,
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
                            subtitle_ctrl,
                        ],
                    ),
                ],
            ),
        )

    def build_cid_header_pill(fg_color) -> ft.Container:
        return ft.Container(
            padding=ft.Padding(left=8, right=8, top=3, bottom=3),
            border_radius=8,
            bgcolor=ft.Colors.with_opacity(0.15, ACCENT_AMBER),
            border=ft.Border.all(1, ft.Colors.with_opacity(0.45, ACCENT_AMBER)),
            content=ft.Row(
                spacing=5,
                tight=True,
                controls=[
                    ft.Icon(ft.Icons.SEARCH_ROUNDED, size=12, color=ACCENT_AMBER),
                    ft.Text("CID CASE DOSSIER", size=9.5, weight=ft.FontWeight.BOLD, color=ACCENT_AMBER, font_family=MONO_FONT),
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
        msg_index: int | None = None,
        is_starred: bool = False,
        is_cid_case: bool = False,
        is_error_reply: bool = False,
        is_search_match: bool = False,
        row_key: str | None = None,
    ):
        clean_text = repair_mojibake(text)
        maybe_add_day_divider(date_iso)
        items: list[ft.Control] = []
        fg_color = ft.Colors.WHITE if is_user else TEXT_PRIMARY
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
                    content=ft.Image(src=valid_imgs[0], width=250, height=175, fit=ft.BoxFit.CONTAIN),
                )
            )
        elif len(valid_imgs) > 1:
            items.append(
                ft.Row(
                    wrap=True,
                    spacing=6,
                    run_spacing=6,
                    controls=[
                        ft.Container(
                            border_radius=8,
                            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                            on_click=lambda e, p=img_p: open_lightbox(p),
                            content=ft.Image(src=img_p, width=80, height=80, fit=ft.BoxFit.COVER),
                        )
                        for img_p in valid_imgs
                    ],
                )
            )

        for d in docs or []:
            items.append(build_doc_card(d.get("name", "Document"), d.get("path"), fg_color))

        for a in audios or []:
            items.append(build_audio_card(a.get("name", "Voice Note"), a.get("path"), fg_color))

        txt_control = None
        if clean_text:
            if is_user or is_error_reply:
                txt_control = ft.Text(clean_text, color=fg_color, size=14.5, selectable=True)
            else:
                txt_control = make_rich_or_plain_text(clean_text, fg_color, size=14.5)
            items.append(txt_control)

        if ts_str:
            items.append(
                build_timestamp_footer(
                    ts_str,
                    fg_color,
                    is_user=is_user,
                    msg_index=msg_index,
                    is_starred=is_starred,
                    speak_text=clean_text if (clean_text and not is_user and not is_error_reply) else None,
                    pin_text=clean_text if (clean_text and not is_error_reply) else None,
                    copy_text=clean_text or None,
                )
            )

        bubble_content = ft.Column(spacing=6, tight=True, controls=items) if len(items) > 1 else items[0]
        chat_list.controls.append(
            build_bubble_row(
                bubble_content,
                is_user,
                is_cid_case=is_cid_case,
                is_search_match=is_search_match,
                row_key=row_key,
                msg_index=msg_index,
            )
        )
        return txt_control

    def maybe_inject_random_checkin(force: bool = False):
        if not force:
            if quiet_mode_state["enabled"] or is_checkins_snoozed() or is_within_quiet_hours():
                return
        now_epoch = time.time()
        last_ts = load_last_checkin_ts()
        if not force:
            if (now_epoch - last_ts) < AUTO_CHECKIN_COOLDOWN_SECONDS:
                return
            if random.random() > 0.35:
                return

        _, checkin_msg = generate_random_checkin(memories=memories)
        chat_history.append(
            {
                "role": "model",
                "parts": [{"text": checkin_msg}],
                "timestamp": current_timestamp(),
                "date": current_date_iso(),
            }
        )
        save_history(sanitize_history_entries(chat_history))
        save_last_checkin_ts(now_epoch)

    def trigger_manual_random_ping(e=None):
        close_drawer_if_open()
        if stream_control["active"]:
            return
        maybe_inject_random_checkin(force=True)
        render_saved_chat()
        page.update()
        page.run_task(force_scroll_bottom, True)

    def snooze_two_hours(e=None):
        close_drawer_if_open()
        snooze_checkins_for(2.0)
        sync_header_state()
        show_snack("Random check-ins snoozed for 2h 💤", duration=1600)
        page.update()

    async def active_session_checkin_loop():
        while True:
            sleep_seconds = random.randint(ACTIVE_CHECKIN_MIN_SECONDS, ACTIVE_CHECKIN_MAX_SECONDS)
            await asyncio.sleep(sleep_seconds)
            if stream_control["active"] or recording_state["active"] or live_call_state["active"]:
                continue
            if draft_queue and load_api_key():
                ready_idx, _ = peek_next_ready_draft(draft_queue, min_retry_gap_seconds=15.0)
                if ready_idx >= 0:
                    mark_draft_attempt(draft_queue, ready_idx)
                    flush_next_draft(respect_backoff=True)
                    continue
            if quiet_mode_state["enabled"] or is_checkins_snoozed() or is_within_quiet_hours():
                continue
            if chat_search_state["query"] or chat_search_state["starred_only"]:
                continue
            before_len = len(chat_history)
            maybe_inject_random_checkin(force=False)
            if len(chat_history) > before_len:
                render_saved_chat()
                try:
                    page.update()
                    await force_scroll_bottom(False)
                except Exception:
                    break

    def stop_active_stream(e=None):
        ev = stream_control.get("cancel_event")
        if ev is not None:
            ev.set()
            show_snack("Stream rok diya bhai ⏹️", duration=1300)

    def create_typing_wave_bubble(cancel_event: threading.Event):
        maybe_add_day_divider(current_date_iso())
        sync_header_state(
            "CID investigation chalu hai..." if cid_mode_state["active"] else "Dixit likh raha hai..."
        )
        dots = [
            ft.Container(
                width=8,
                height=8,
                border_radius=4,
                bgcolor=ACCENT_CYAN,
                offset=ft.Offset(0, 0),
                scale=1.0,
                animate_offset=ft.Animation(160, ft.AnimationCurve.EASE_IN_OUT),
                animate_scale=ft.Animation(160, ft.AnimationCurve.EASE_IN_OUT),
            )
            for _ in range(3)
        ]
        stop_stream_btn = ft.IconButton(
            icon=ft.Icons.STOP_CIRCLE_OUTLINED,
            icon_size=18,
            icon_color=ACCENT_RED,
            tooltip="Stop generating",
            style=ft.ButtonStyle(padding=0, visual_density=ft.VisualDensity.COMPACT),
            on_click=stop_active_stream,
        )
        row_control = ft.Row(
            alignment=ft.MainAxisAlignment.START,
            controls=[
                ft.Container(
                    content=ft.Row(
                        spacing=6,
                        alignment=ft.MainAxisAlignment.CENTER,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[*dots, stop_stream_btn],
                    ),
                    bgcolor=BG_SURFACE,
                    border=ft.Border.all(1, BORDER_SUBTLE),
                    padding=ft.Padding(left=14, right=10, top=10, bottom=10),
                    border_radius=make_bubble_radius(False),
                )
            ],
        )
        chat_list.controls.append(row_control)
        page.run_task(force_scroll_bottom, True)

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
                await asyncio.sleep(0.16)

        def update_streaming_text(partial_text: str, is_cid: bool = False):
            clean_partial = repair_mojibake(partial_text)
            telemetry_hud.on_text_update(clean_partial)
            if not stream_state["started"]:
                stream_state["started"] = True
                txt_ctrl = ft.Text(clean_partial, color=TEXT_PRIMARY, size=14.5, selectable=True)
                stream_state["text_ctrl"] = txt_ctrl
                body_items: list[ft.Control] = []
                if is_cid:
                    body_items.append(build_cid_header_pill(TEXT_PRIMARY))
                body_items.append(txt_ctrl)
                body_items.append(
                    ft.Row(
                        alignment=ft.MainAxisAlignment.END,
                        controls=[ft.TextButton("Stop ⏹️", on_click=stop_active_stream)],
                    )
                )
                row_control.controls = [
                    ft.Container(
                        content=ft.Column(spacing=5, tight=True, controls=body_items),
                        bgcolor=BG_SURFACE,
                        border=ft.Border.all(
                            1,
                            ft.Colors.with_opacity(0.55, ACCENT_AMBER) if is_cid else BORDER_SUBTLE,
                        ),
                        padding=ft.Padding(left=14, right=14, top=10, bottom=8),
                        border_radius=make_bubble_radius(False),
                        width=MAX_BUBBLE_WIDTH,
                    )
                ]
            elif stream_state["text_ctrl"] is not None:
                stream_state["text_ctrl"].value = clean_partial
            if not user_is_scrolled_up["flag"]:
                page.run_task(force_scroll_bottom, False)

        def finish_with_text(
            final_text: str,
            ts_str: str | None = None,
            msg_index: int | None = None,
            is_cid: bool = False,
            is_error: bool = False,
            on_retry=None,
        ):
            clean_final = repair_mojibake(final_text)
            stop_event.set()
            stream_state["started"] = True
            telemetry_hud.finish()
            sync_header_state()
            reply_ts = ts_str or current_timestamp()
            txt_control = (
                ft.Text(clean_final, color=TEXT_PRIMARY, size=14.5, selectable=True)
                if is_error
                else make_rich_or_plain_text(clean_final, TEXT_PRIMARY, size=14.5)
            )
            body_items: list[ft.Control] = []
            if is_cid and not is_error:
                body_items.append(build_cid_header_pill(TEXT_PRIMARY))
            body_items.extend(
                [
                    txt_control,
                    build_timestamp_footer(
                        reply_ts,
                        TEXT_PRIMARY,
                        is_user=False,
                        msg_index=msg_index,
                        is_starred=(msg_index in starred_indices) if msg_index is not None else False,
                        speak_text=clean_final if not is_error else None,
                        pin_text=clean_final if not is_error else None,
                        copy_text=clean_final,
                        on_retry=on_retry if is_error else None,
                    ),
                ]
            )
            row_control.controls = [
                ft.Container(
                    content=ft.Column(spacing=5, tight=True, controls=body_items),
                    bgcolor=BG_SURFACE_ALT if (is_cid and not is_error) else BG_SURFACE,
                    border=ft.Border.all(
                        1,
                        ft.Colors.with_opacity(0.55, ACCENT_AMBER)
                        if (is_cid and not is_error)
                        else BORDER_SUBTLE,
                    ),
                    padding=ft.Padding(left=14, right=14, top=10, bottom=7),
                    border_radius=make_bubble_radius(False),
                    width=MAX_BUBBLE_WIDTH,
                )
            ]
            if not is_error:
                refresh_followup_row(clean_final, active_lens_state["key"])
            page.run_task(force_scroll_bottom, True)

        page.run_task(animate_wave)
        return stop_event, update_streaming_text, finish_with_text

    def render_saved_chat():
        chat_list.controls.clear()
        last_rendered_day["label"] = None
        search_q = chat_search_state["query"]
        starred_only = chat_search_state["starred_only"]
        chat_search_state["match_keys"] = []
        chat_search_state["current_idx"] = -1

        first_saved_date = next(
            (m.get("date") for m in chat_history if m.get("date")),
            current_date_iso(),
        )
        if not chat_history and not search_q and not starred_only:
            chat_list.controls.append(hero_intro_card)
        add_bubble(STARTER_GREETING, is_user=False, date_iso=first_saved_date)

        match_keys: list[str] = []
        last_bot_text = ""
        for idx, msg in enumerate(chat_history):
            role = msg.get("role")
            parts = msg.get("parts", [])
            saved_ts = msg.get("timestamp", "")
            saved_date = msg.get("date") or current_date_iso()
            text = ""
            for p in parts:
                if "text" in p:
                    text = repair_mojibake(p["text"])
                    break
            if text:
                if role != "user":
                    last_bot_text = text
                is_starred = idx in starred_indices
                text_matches = (not search_q) or (search_q in text.lower())
                star_matches = (not starred_only) or is_starred
                is_highlighted = bool(search_q or starred_only) and text_matches and star_matches
                row_key = f"search_match_{idx}" if is_highlighted else f"msg_row_{idx}"
                if is_highlighted:
                    match_keys.append(row_key)
                is_err = (role != "user") and text.startswith("Arey yaar, network hang ho gaya")
                is_cid = (not is_err) and ("Pehli Nazar:" in text and "Final Verdict:" in text)
                add_bubble(
                    text,
                    is_user=(role == "user"),
                    timestamp=saved_ts,
                    date_iso=saved_date,
                    msg_index=idx,
                    is_starred=is_starred,
                    is_cid_case=is_cid,
                    is_error_reply=is_err,
                    is_search_match=is_highlighted,
                    row_key=row_key,
                )

        if last_bot_text and not last_bot_text.startswith("GEMINI_API_KEY set nahi hai"):
            refresh_followup_row(last_bot_text, active_lens_state["key"])
        else:
            followup_row.visible = False

        chat_search_state["match_keys"] = match_keys
        if search_q or starred_only:
            chat_search_count_text.value = f"0/{len(match_keys)}" if match_keys else "0 matches"
            prev_match_btn.disabled = len(match_keys) == 0
            next_match_btn.disabled = len(match_keys) == 0
        else:
            chat_search_count_text.value = ""
            prev_match_btn.disabled = True
            next_match_btn.disabled = True

        sync_composer_controls()
        if not search_q and not starred_only:
            page.run_task(force_scroll_bottom, True)

    def clear_chat(e):
        archive_deleted_messages(chat_history)
        _sync_archived_recall()
        stop_any_active_audio(reset_position=True)
        chat_history.clear()
        save_history(chat_history)
        starred_indices.clear()
        save_starred_indices([])
        selection_state["indices"].clear()
        selection_state["active"] = False
        sync_selection_actions()
        clear_attachment()
        cleanup_voice_recordings(referenced_paths=set(), include_scenes=True)
        suggested_memory_state["note"] = None
        suggest_memory_bar.visible = False
        followup_row.visible = False
        render_saved_chat()
        page.update()

    def toggle_cid_mode(e):
        cid_mode_state["active"] = not cid_mode_state["active"]
        if cid_mode_state["active"]:
            active_lens_state["key"] = "CID Dossier"
            cid_drawer_btn.icon_color = ACCENT_AMBER
            user_input.hint_text = "CID Mode ON: case, photo, ya doc bhej..."
        else:
            if active_lens_state["key"] == "CID Dossier":
                active_lens_state["key"] = "Normal"
            cid_drawer_btn.icon_color = TEXT_MUTED
            user_input.hint_text = "Message Dixit.AI..."
        refresh_lens_row()
        sync_header_state()
        page.update()

    key_field = ft.TextField(
        label="Gemini API Key",
        password=True,
        can_reveal_password=True,
        value=load_saved_device_key(),
        bgcolor=BG_SURFACE,
        border_color=BORDER_SUBTLE,
        focused_border_color=ACCENT_CYAN,
        border_radius=12,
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
        bgcolor=BG_CHROME,
        title=ft.Text("Set Gemini API Key", color=TEXT_PRIMARY, weight=ft.FontWeight.W_600),
        content=ft.Column(
            tight=True,
            spacing=8,
            controls=[
                ft.Text("Is device par Gemini API key save kar le bhai:", size=13, color=TEXT_MUTED),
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
        border_radius=12,
        gradient=user_gradient,
        bgcolor=ACCENT_BLUE,
        alignment=ft.Alignment(0, 0),
        content=ft.Text("D", color=ft.Colors.WHITE, weight=ft.FontWeight.BOLD, size=16),
    )

    live_call_app_btn = ft.IconButton(
        icon=ft.Icons.CALL_ROUNDED,
        icon_color=ACCENT_GREEN,
        tooltip="Start / Exit Live Call",
        on_click=lambda e: (
            page.run_task(end_live_conversation, "Exited live conversation")
            if live_call_state["active"]
            else start_live_conversation(e)
        ),
    )

    def sync_live_call_ui():
        active = bool(live_call_state["active"])
        live_call_app_btn.icon = ft.Icons.CALL_END_ROUNDED if active else ft.Icons.CALL_ROUNDED
        live_call_app_btn.icon_color = ACCENT_RED if active else ACCENT_GREEN
        live_call_bar.visible = active

    def build_appbar_overflow_menu(
        on_select_mode,
        on_export,
        on_api_key,
        on_clear_chat,
    ) -> ft.PopupMenuButton:
        def _item(label: str, icon, handler, is_danger: bool = False) -> ft.PopupMenuItem:
            fg = ACCENT_RED if is_danger else TEXT_PRIMARY
            return ft.PopupMenuItem(
                content=ft.Row(
                    spacing=10,
                    tight=True,
                    controls=[
                        ft.Icon(icon=icon, size=18, color=fg),
                        ft.Text(label, size=13.5, color=fg),
                    ],
                ),
                on_click=handler,
            )

        menu_items: list = [
            _item("Select Messages", ft.Icons.CHECK_BOX_OUTLINED, on_select_mode),
            _item("Snapshot & Export", ft.Icons.DOWNLOAD_ROUNDED, on_export),
            _item("Set Gemini API Key", ft.Icons.KEY_ROUNDED, on_api_key),
        ]
        if hasattr(ft, "PopupMenuDivider"):
            menu_items.append(ft.PopupMenuDivider())
        menu_items.append(
            _item("Clear Chat", ft.Icons.DELETE_OUTLINE_ROUNDED, on_clear_chat, is_danger=True)
        )
        return ft.PopupMenuButton(
            icon=ft.Icons.MORE_VERT_ROUNDED,
            icon_color=TEXT_MUTED,
            tooltip="More options",
            bgcolor=BG_CHROME,
            items=menu_items,
        )

    page.appbar = ft.AppBar(
        bgcolor=BG_CHROME,
        elevation=0,
        leading=ft.Container(
            padding=ft.Padding(left=12, top=8, bottom=8),
            content=ft.Stack(
                width=38,
                height=38,
                controls=[
                    avatar_badge,
                    ft.Container(right=-1, bottom=-1, content=presence_dot),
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
                        ft.Text("Dixit.AI", weight=ft.FontWeight.BOLD, size=17, color=TEXT_PRIMARY),
                        cid_badge,
                    ],
                ),
                status_text,
            ],
        ),
        actions=[
            delete_selected_btn,
            live_call_app_btn,
            quiet_mode_btn,
            ft.IconButton(
                icon=ft.Icons.SEARCH_ROUNDED,
                icon_color=TEXT_MUTED,
                tooltip="Search Chat",
                on_click=toggle_chat_search,
            ),
            ft.IconButton(
                icon=ft.Icons.PSYCHOLOGY_ROUNDED,
                icon_color=ACCENT_CYAN,
                tooltip="Dikshu Memory Vault",
                on_click=open_memory_dialog,
            ),
            build_appbar_overflow_menu(
                on_select_mode=toggle_selection_mode,
                on_export=open_transcript_dialog,
                on_api_key=open_key_dialog,
                on_clear_chat=clear_chat,
            ),
        ],
    )

    # === MAIN SECTION 4: COMPOSER, FOLLOW-UP CHIPS & SSE STREAM PIPELINE ===
    lens_row = ft.Row(spacing=6, scroll=ft.ScrollMode.AUTO, controls=[])
    followup_row = ft.Row(visible=False, spacing=6, scroll=ft.ScrollMode.AUTO, controls=[])

    def refresh_followup_row(reply_text: str, lens_key: str):
        chips = build_followup_suggestions(reply_text, lens_key=lens_key)
        if not chips or stream_control["active"]:
            followup_row.visible = False
            return
        followup_row.controls = [
            ft.Container(
                padding=ft.Padding(left=11, right=11, top=5, bottom=5),
                border_radius=14,
                bgcolor=BG_SURFACE,
                border=ft.Border.all(1, ft.Colors.with_opacity(0.35, ACCENT_CYAN)),
                on_click=lambda e, prompt=f_prompt: dispatch_send(prompt),
                content=ft.Text(f"↳ {f_label}", size=11, color=ACCENT_CYAN, weight=ft.FontWeight.W_500),
            )
            for f_label, f_prompt in chips
        ]
        followup_row.visible = True

    def select_reply_lens(lens_key: str):
        active_lens_state["key"] = lens_key
        cid_mode_state["active"] = lens_key == "CID Dossier"
        refresh_lens_row()
        sync_header_state()
        page.update()

    def refresh_lens_row():
        lens_row.controls.clear()
        for key, short_label, _ in REPLY_LENSES:
            is_selected = active_lens_state["key"] == key
            lens_row.controls.append(
                ft.Container(
                    padding=ft.Padding(left=11, right=11, top=5, bottom=5),
                    border_radius=14,
                    bgcolor=ft.Colors.with_opacity(0.18, ACCENT_CYAN) if is_selected else BG_SURFACE,
                    border=ft.Border.all(1, ACCENT_CYAN if is_selected else BORDER_SUBTLE),
                    on_click=lambda e, k=key: select_reply_lens(k),
                    content=ft.Text(
                        short_label,
                        size=11,
                        weight=ft.FontWeight.W_600 if is_selected else ft.FontWeight.NORMAL,
                        color=ACCENT_CYAN if is_selected else TEXT_MUTED,
                    ),
                )
            )

    preview_items_row = ft.Row(spacing=8, scroll=ft.ScrollMode.AUTO, expand=True)
    preview_summary_text = ft.Text("", size=12, weight=ft.FontWeight.W_500, color=TEXT_PRIMARY)
    vibe_row = ft.Row(spacing=6, scroll=ft.ScrollMode.AUTO, controls=[])

    plus_btn = ft.IconButton(
        icon=ft.Icons.ADD_ROUNDED,
        icon_color=TEXT_MUTED,
        tooltip="More options & attachments",
    )
    user_input = ft.TextField(
        hint_text="Message Dixit.AI...",
        expand=True,
        border=ft.InputBorder.NONE,
        color=TEXT_PRIMARY,
        hint_style=ft.TextStyle(color=TEXT_MUTED, size=14),
        content_padding=ft.Padding(left=6, right=6, top=10, bottom=10),
    )
    mic_inline_btn = ft.IconButton(
        icon=ft.Icons.MIC_ROUNDED,
        icon_color=ACCENT_CYAN,
        tooltip="Record or Attach Voice Note",
    )
    send_btn = ft.IconButton(
        visible=False,
        icon=ft.Icons.ARROW_UPWARD_ROUNDED,
        icon_color=ft.Colors.WHITE,
        bgcolor=ACCENT_BLUE,
        tooltip="Send message",
    )
    cid_drawer_btn = ft.IconButton(
        icon=ft.Icons.SEARCH_ROUNDED,
        icon_color=TEXT_MUTED,
        tooltip="Toggle CID Case Mode",
    )

    def set_inputs_enabled(enabled: bool):
        user_input.disabled = not enabled
        send_btn.disabled = not enabled
        mic_inline_btn.disabled = not enabled
        plus_btn.disabled = not enabled
        cid_drawer_btn.disabled = not enabled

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
                            ft.Image(src=item["path"], width=62, height=62, fit=ft.BoxFit.COVER),
                            ft.Container(
                                right=2,
                                top=2,
                                bgcolor=ft.Colors.with_opacity(0.75, ft.Colors.BLACK),
                                border_radius=10,
                                padding=2,
                                content=ft.Icon(icon=ft.Icons.CLOSE_ROUNDED, size=14, color=ft.Colors.WHITE),
                                on_click=make_remove_handler(idx),
                            ),
                        ],
                    ),
                )
            else:
                icon_name = ft.Icons.MIC_ROUNDED if item["kind"] == "audio" else ft.Icons.DESCRIPTION_ROUNDED
                chip = ft.Container(
                    padding=ft.Padding(left=8, right=6, top=6, bottom=6),
                    border_radius=12,
                    bgcolor=BG_SURFACE_ALT,
                    border=ft.Border.all(1, BORDER_SUBTLE),
                    content=ft.Row(
                        spacing=6,
                        tight=True,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Icon(icon=icon_name, size=18, color=ACCENT_CYAN),
                            ft.Text(
                                item["name"],
                                size=12,
                                color=TEXT_PRIMARY,
                                max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS,
                                width=95,
                            ),
                            ft.Icon(icon=ft.Icons.CLOSE_ROUNDED, size=15, color=TEXT_MUTED, on_click=make_remove_handler(idx)),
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
        bgcolor=BG_SURFACE,
        border=ft.Border.all(1, BORDER_SUBTLE),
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
                            icon_color=TEXT_MUTED,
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
    audio_recorder_cls = _resolve_audio_recorder_cls()
    if audio_recorder_cls is not None:
        try:
            audio_recorder = audio_recorder_cls()
            page.services.append(audio_recorder)
        except Exception:
            audio_recorder = None

    def _add_picked_files(files, kind: str):
        if not files:
            return
        remaining = MAX_ATTACHMENTS - len(attachments)
        if remaining <= 0:
            show_snack(f"Max {MAX_ATTACHMENTS} attachments allowed bhai.")
            return
        existing_paths = {a["path"] for a in attachments}
        added = 0
        for chosen in files:
            if added >= remaining:
                break
            if not chosen.path or chosen.path in existing_paths:
                continue
            ok, guard_err = validate_attachment_guardrails(chosen.path, kind)
            if not ok:
                show_snack(guard_err or "File guardrail rejected.", duration=2400)
                continue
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

    def generate_mood_scene_action(prompt_override: str | None = None):
        close_drawer_if_open()
        if scene_gen_state["busy"] or stream_control["active"]:
            return
        raw_prompt = (
            prompt_override if prompt_override is not None else (user_input.value or "")
        ).strip()
        if not raw_prompt:
            raw_prompt = "Aaj ka vibe aur mood dikhane wala scene bana de"
        if prompt_override is None:
            user_input.value = ""
            sync_composer_controls()

        scene_gen_state["busy"] = True
        set_inputs_enabled(False)
        sync_header_state("Generating mood scene...")
        show_snack("Mood scene bana raha hoon 🎨", duration=1400)
        page.update()

        async def _worker():
            try:
                img_path, meta = await asyncio.to_thread(
                    generate_mood_scene_image,
                    raw_prompt,
                    get_app_storage_dir(),
                    load_api_key(),
                    active_lens_state["key"],
                    cid_mode_state["active"],
                )
                if img_path and os.path.exists(img_path):
                    reply_ts = current_timestamp()
                    reply_date = current_date_iso()
                    caption = build_scene_caption_preset(raw_prompt, meta, active_lens_state["key"])
                    chat_history.append(
                        {
                            "role": "model",
                            "parts": [{"text": f"[{caption}]"}],
                            "timestamp": reply_ts,
                            "date": reply_date,
                        }
                    )
                    reply_idx = len(chat_history) - 1
                    save_history(sanitize_history_entries(chat_history))
                    prune_orphaned_scene_images(keep_latest=12)

                    if hero_intro_card in chat_list.controls:
                        chat_list.controls.remove(hero_intro_card)

                    add_bubble(
                        caption,
                        is_user=False,
                        image_paths=[os.path.abspath(img_path)],
                        timestamp=reply_ts,
                        date_iso=reply_date,
                        msg_index=reply_idx,
                        is_cid_case=cid_mode_state["active"],
                    )
                    page.update()
                    await force_scroll_bottom(True)
                    show_snack(f"Scene posted ({meta})", duration=1800)
                else:
                    show_snack(meta, duration=2400)
            finally:
                scene_gen_state["busy"] = False
                set_inputs_enabled(True)
                sync_header_state()
                page.update()

        page.run_task(_worker)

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

    def _stop_recording_timer():
        ev = recording_state.get("stop_event")
        if ev is not None:
            ev.set()
            recording_state["stop_event"] = None

    async def _run_recording_timer(ev: threading.Event):
        while not ev.is_set() and recording_state["active"]:
            await asyncio.sleep(1.0)
            if ev.is_set() or not recording_state["active"]:
                break
            recording_state["seconds"] += 1
            sync_header_state()
            try:
                page.update()
            except Exception:
                break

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
                stop_any_active_audio(reset_position=True)
                rec_path = new_voice_note_path()
                await audio_recorder.start_recording(output_path=rec_path)
                stop_ev = threading.Event()
                recording_state["active"] = True
                recording_state["path"] = rec_path
                recording_state["seconds"] = 0
                recording_state["stop_event"] = stop_ev
                mic_inline_btn.icon = ft.Icons.STOP_CIRCLE_ROUNDED
                mic_inline_btn.icon_color = ACCENT_RED
                sync_header_state("Recording 00:00...")
                page.run_task(_run_recording_timer, stop_ev)
                page.update()
            else:
                _stop_recording_timer()
                saved_path = await audio_recorder.stop_recording()
                target_path = saved_path or recording_state.get("path")
                rec_secs = recording_state["seconds"]
                recording_state["active"] = False
                recording_state["path"] = None
                recording_state["seconds"] = 0
                mic_inline_btn.icon = ft.Icons.MIC_ROUNDED
                mic_inline_btn.icon_color = ACCENT_CYAN
                sync_header_state()
                ok, _ = validate_attachment_guardrails(target_path or "", "audio")
                if target_path and ok and len(attachments) < MAX_ATTACHMENTS:
                    base_name = os.path.basename(target_path)
                    label = f"{base_name} ({rec_secs}s)" if rec_secs > 0 else base_name
                    attachments.append({"kind": "audio", "path": target_path, "name": label})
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
            _stop_recording_timer()
            recording_state["active"] = False
            recording_state["path"] = None
            recording_state["seconds"] = 0
            mic_inline_btn.icon = ft.Icons.MIC_ROUNDED
            mic_inline_btn.icon_color = ACCENT_CYAN
            sync_header_state()
            files = await file_picker.pick_files(
                allow_multiple=False,
                file_type=ft.FilePickerFileType.AUDIO,
            )
            _add_picked_files(files, "audio")

    def _prepare_user_parts(
        user_text: str,
        batch_attachments: list[dict],
        lens_key: str = "Normal",
    ) -> tuple[list[dict] | None, str | None]:
        user_parts: list[dict] = []
        img_items = [a for a in batch_attachments if a["kind"] == "image" and a.get("path")]
        doc_items = [a for a in batch_attachments if a["kind"] == "doc" and a.get("path")]
        aud_items = [a for a in batch_attachments if a["kind"] == "audio" and a.get("path")]
        vid_items = [a for a in batch_attachments if a["kind"] == "video" and a.get("path")]

        for vid in vid_items:
            try:
                mime_type, b64_data = encode_video_file(vid["path"])
                user_parts.append({"inline_data": {"mime_type": mime_type, "data": b64_data}})
            except Exception as ex:
                return None, f"`{vid.get('name', 'Video')}` read nahi ho payi bhai! ({ex})"

        for img in img_items:
            try:
                mime_type, b64_data = encode_image_file(img["path"])
                user_parts.append({"inline_data": {"mime_type": mime_type, "data": b64_data}})
            except Exception as ex:
                return None, f"`{img.get('name', 'Photo')}` read nahi ho payi bhai! ({ex})"

        for doc in doc_items:
            doc_parts, doc_err = build_document_gemini_parts(doc["path"])
            if doc_err or not doc_parts:
                return None, doc_err or f"`{doc.get('name', 'Document')}` read nahi ho paya bhai!"
            user_parts.extend(doc_parts)

        for aud in aud_items:
            try:
                mime_type, b64_data = encode_audio_file(aud["path"])
                user_parts.append({"inline_data": {"mime_type": mime_type, "data": b64_data}})
            except Exception as ex:
                return None, f"`{aud.get('name', 'Voice Note')}` read nahi ho payi bhai! ({ex})"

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
        elif vid_items:
            default_prompt = "Is video ko dekh kar bhai jaise Hinglish mein judge kar aur reaction de!"
        elif len(doc_items) > 1:
            names_preview = ", ".join(d.get("name", "file") for d in doc_items[:5])
            default_prompt = (
                f"In {len(doc_items)} documents ({names_preview}) ko check kar, main baatein bata, aur apna reaction de!"
            )
        elif len(doc_items) == 1:
            d_name = doc_items[0].get("name", "file")
            default_prompt = f"Is document ({d_name}) ko check kar, main baatein bata, aur apna reaction de!"
        else:
            default_prompt = ""

        raw_prompt = user_text or default_prompt
        prompt_text = apply_reply_lens(lens_key, raw_prompt) if raw_prompt else ""
        if prompt_text:
            user_parts.append({"text": prompt_text})

        return user_parts, None

    def _stream_sse_request(
        url: str,
        headers: dict,
        payload: dict,
        timeout: int,
        on_chunk,
        cancel_event: threading.Event,
    ) -> tuple[bool, str, str | None]:
        def _open_stream(sess: requests.Session):
            return sess.post(url, headers=headers, json=payload, timeout=timeout, stream=True)

        sess = get_session()
        try:
            res = _open_stream(sess)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout, OSError):
            res = _open_stream(reset_session())

        with res:
            if res.status_code in (429, 503):
                return False, f"{res.status_code}", None
            if not res.ok:
                return False, f"{res.status_code}: {res.text[:180]}", None

            res.encoding = "utf-8"
            accumulated = ""
            last_finish_reason: str | None = None
            for raw_line in res.iter_lines(decode_unicode=True):
                if cancel_event.is_set():
                    break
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
                    cand0 = candidates[0]
                    if cand0.get("finishReason"):
                        last_finish_reason = str(cand0.get("finishReason"))
                    parts = cand0.get("content", {}).get("parts", [])
                    for p in parts:
                        piece = p.get("text")
                        if piece:
                            accumulated += repair_mojibake(piece)
                            on_chunk(accumulated)
                except Exception:
                    continue

            final_txt = repair_mojibake(accumulated).strip()
            if not final_txt:
                return False, "Empty SSE stream", last_finish_reason
            return True, final_txt, last_finish_reason

    def retry_last_turn(e=None):
        if not last_request_cache:
            return
        if (
            chat_history
            and chat_history[-1].get("role") == "model"
            and any("network hang ho gaya" in str(p.get("text", "")) for p in chat_history[-1].get("parts", []))
        ):
            chat_history.pop()
            save_history(sanitize_history_entries(chat_history))
        if chat_list.controls:
            chat_list.controls.pop()

        user_is_scrolled_up["flag"] = False
        scroll_down_btn.visible = False
        followup_row.visible = False
        cancel_ev = threading.Event()
        stream_control["cancel_event"] = cancel_ev
        stream_control["active"] = True
        set_inputs_enabled(False)
        stop_event, update_streaming_text, finish_with_text = create_typing_wave_bubble(cancel_ev)
        page.update()

        page.run_task(
            handle_fetch_reply,
            last_request_cache["text"],
            last_request_cache["attachments"],
            last_request_cache["user_ts"],
            last_request_cache["user_date"],
            last_request_cache["use_cid"],
            last_request_cache.get("lens_key", "Normal"),
            None,
            stop_event,
            update_streaming_text,
            finish_with_text,
            cancel_ev,
            True,
        )

    async def handle_fetch_reply(
        user_text: str,
        batch_attachments: list[dict],
        user_ts: str,
        user_date: str,
        use_cid: bool,
        lens_key: str,
        user_msg_idx: int | None,
        stop_event: threading.Event,
        update_streaming_text,
        finish_with_text,
        cancel_ev: threading.Event,
        is_retry: bool = False,
    ):
        prep_start = time.perf_counter()
        has_heavy_media = bool(batch_attachments)
        loop = asyncio.get_running_loop()

        if not is_retry:
            user_parts, prep_err = await asyncio.to_thread(
                _prepare_user_parts, user_text, batch_attachments, lens_key
            )
            if prep_err or not user_parts:
                finish_with_text(prep_err or "Attachment read nahi ho paya bhai!", is_error=True)
                stop_event.set()
                stream_control["active"] = False
                stream_control["cancel_event"] = None
                set_inputs_enabled(True)
                page.update()
                return

            saved_display_parts = [
                {"text": user_text} if ("text" in p and user_text) else p
                for p in user_parts
            ]
            chat_history.append(
                {
                    "role": "user",
                    "parts": saved_display_parts,
                    "timestamp": user_ts,
                    "date": user_date,
                }
            )
            user_msg_idx = len(chat_history) - 1
            save_history(sanitize_history_entries(chat_history))

        active_key = load_api_key()
        if not active_key:
            if user_text and not batch_attachments:
                queue_message_draft(user_text, lens_key)
            finish_with_text(
                "GEMINI_API_KEY set nahi hai bhai! Draft queue mein save kar diya hai—key set karke 'Send Next' daba de.",
                is_error=True,
            )
            stop_event.set()
            stream_control["active"] = False
            stream_control["cancel_event"] = None
            set_inputs_enabled(True)
            page.update()
            return

        request_headers = {
            "Content-Type": "application/json",
            "X-goog-api-key": active_key,
        }

        budgeted_contents = build_smart_context(chat_history, current_query=user_text)
        if budgeted_contents and user_text and lens_key != "Normal":
            last_msg = dict(budgeted_contents[-1])
            lensed_prompt = apply_reply_lens(lens_key, user_text)
            last_msg["parts"] = [
                {"text": lensed_prompt} if "text" in p else p
                for p in last_msg.get("parts", [])
            ]
            budgeted_contents[-1] = last_msg

        lens_cfg = get_lens_generation_config(lens_key, use_cid=use_cid)
        payload = {
            "system_instruction": {
                "parts": [
                    {
                        "text": get_dynamic_system_prompt(
                            memories,
                            cid_mode=use_cid,
                            query_hint=user_text,
                            archived_memories=archived_recall,
                        )
                    }
                ]
            },
            "contents": budgeted_contents,
            "generationConfig": {
                "maxOutputTokens": lens_cfg["maxOutputTokens"],
                "temperature": lens_cfg["temperature"],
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
            if cancel_ev.is_set():
                break
            telemetry_hud.start(model)
            try:
                page.update()
            except Exception:
                pass
            lens_row = ft.Row(spacing=6, scroll=ft.ScrollMode.AUTO, controls=[])
    followup_row = ft.Row(visible=False, spacing=6, scroll=ft.ScrollMode.AUTO, controls=[])

    def refresh_followup_row(reply_text: str, lens_key: str):
        chips = build_followup_suggestions(reply_text, lens_key=lens_key)
        if not chips or stream_control["active"]:
            followup_row.visible = False
            return
        followup_row.controls = [
            ft.Container(
                padding=ft.Padding(left=11, right=11, top=5, bottom=5),
                border_radius=14,
                bgcolor=BG_SURFACE,
                border=ft.Border.all(1, ft.Colors.with_opacity(0.35, ACCENT_CYAN)),
                on_click=lambda e, prompt=f_prompt: dispatch_send(prompt),
                content=ft.Text(f"↳ {f_label}", size=11, color=ACCENT_CYAN, weight=ft.FontWeight.W_500),
            )
            for f_label, f_prompt in chips
        ]
        followup_row.visible = True

    def select_reply_lens(lens_key: str):
        active_lens_state["key"] = lens_key
        cid_mode_state["active"] = lens_key == "CID Dossier"
        refresh_lens_row()
        sync_header_state()
        page.update()

    def refresh_lens_row():
        lens_row.controls.clear()
        for key, short_label, _ in REPLY_LENSES:
            is_selected = active_lens_state["key"] == key
            lens_row.controls.append(
                ft.Container(
                    padding=ft.Padding(left=11, right=11, top=5, bottom=5),
                    border_radius=14,
                    bgcolor=ft.Colors.with_opacity(0.18, ACCENT_CYAN) if is_selected else BG_SURFACE,
                    border=ft.Border.all(1, ACCENT_CYAN if is_selected else BORDER_SUBTLE),
                    on_click=lambda e, k=key: select_reply_lens(k),
                    content=ft.Text(
                        short_label,
                        size=11,
                        weight=ft.FontWeight.W_600 if is_selected else ft.FontWeight.NORMAL,
                        color=ACCENT_CYAN if is_selected else TEXT_MUTED,
                    ),
                )
            )

    preview_items_row = ft.Row(spacing=8, scroll=ft.ScrollMode.AUTO, expand=True)
    preview_summary_text = ft.Text("", size=12, weight=ft.FontWeight.W_500, color=TEXT_PRIMARY)
    vibe_row = ft.Row(spacing=6, scroll=ft.ScrollMode.AUTO, controls=[])

    plus_btn = ft.IconButton(
        icon=ft.Icons.ADD_ROUNDED,
        icon_color=TEXT_MUTED,
        tooltip="More options & attachments",
    )
    user_input = ft.TextField(
        hint_text="Message Dixit.AI...",
        expand=True,
        border=ft.InputBorder.NONE,
        color=TEXT_PRIMARY,
        hint_style=ft.TextStyle(color=TEXT_MUTED, size=14),
        content_padding=ft.Padding(left=6, right=6, top=10, bottom=10),
    )
    mic_inline_btn = ft.IconButton(
        icon=ft.Icons.MIC_ROUNDED,
        icon_color=ACCENT_CYAN,
        tooltip="Record or Attach Voice Note",
    )
    send_btn = ft.IconButton(
        visible=False,
        icon=ft.Icons.ARROW_UPWARD_ROUNDED,
        icon_color=ft.Colors.WHITE,
        bgcolor=ACCENT_BLUE,
        tooltip="Send message",
    )
    cid_drawer_btn = ft.IconButton(
        icon=ft.Icons.SEARCH_ROUNDED,
        icon_color=TEXT_MUTED,
        tooltip="Toggle CID Case Mode",
    )

    def set_inputs_enabled(enabled: bool):
        user_input.disabled = not enabled
        send_btn.disabled = not enabled
        mic_inline_btn.disabled = not enabled
        plus_btn.disabled = not enabled
        cid_drawer_btn.disabled = not enabled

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
                            ft.Image(src=item["path"], width=62, height=62, fit=ft.BoxFit.COVER),
                            ft.Container(
                                right=2,
                                top=2,
                                bgcolor=ft.Colors.with_opacity(0.75, ft.Colors.BLACK),
                                border_radius=10,
                                padding=2,
                                content=ft.Icon(icon=ft.Icons.CLOSE_ROUNDED, size=14, color=ft.Colors.WHITE),
                                on_click=make_remove_handler(idx),
                            ),
                        ],
                    ),
                )
            else:
                icon_name = ft.Icons.MIC_ROUNDED if item["kind"] == "audio" else ft.Icons.DESCRIPTION_ROUNDED
                chip = ft.Container(
                    padding=ft.Padding(left=8, right=6, top=6, bottom=6),
                    border_radius=12,
                    bgcolor=BG_SURFACE_ALT,
                    border=ft.Border.all(1, BORDER_SUBTLE),
                    content=ft.Row(
                        spacing=6,
                        tight=True,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Icon(icon=icon_name, size=18, color=ACCENT_CYAN),
                            ft.Text(
                                item["name"],
                                size=12,
                                color=TEXT_PRIMARY,
                                max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS,
                                width=95,
                            ),
                            ft.Icon(icon=ft.Icons.CLOSE_ROUNDED, size=15, color=TEXT_MUTED, on_click=make_remove_handler(idx)),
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
        bgcolor=BG_SURFACE,
        border=ft.Border.all(1, BORDER_SUBTLE),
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
                            icon_color=TEXT_MUTED,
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
    audio_recorder_cls = _resolve_audio_recorder_cls()
    if audio_recorder_cls is not None:
        try:
            audio_recorder = audio_recorder_cls()
            page.services.append(audio_recorder)
        except Exception:
            audio_recorder = None

    def _add_picked_files(files, kind: str):
        if not files:
            return
        remaining = MAX_ATTACHMENTS - len(attachments)
        if remaining <= 0:
            show_snack(f"Max {MAX_ATTACHMENTS} attachments allowed bhai.")
            return
        existing_paths = {a["path"] for a in attachments}
        added = 0
        for chosen in files:
            if added >= remaining:
                break
            if not chosen.path or chosen.path in existing_paths:
                continue
            ok, guard_err = validate_attachment_guardrails(chosen.path, kind)
            if not ok:
                show_snack(guard_err or "File guardrail rejected.", duration=2400)
                continue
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

    def generate_mood_scene_action(prompt_override: str | None = None):
        close_drawer_if_open()
        if scene_gen_state["busy"] or stream_control["active"]:
            return
        raw_prompt = (
            prompt_override if prompt_override is not None else (user_input.value or "")
        ).strip()
        if not raw_prompt:
            raw_prompt = "Aaj ka vibe aur mood dikhane wala scene bana de"
        if prompt_override is None:
            user_input.value = ""
            sync_composer_controls()

        scene_gen_state["busy"] = True
        set_inputs_enabled(False)
        sync_header_state("Generating mood scene...")
        show_snack("Mood scene bana raha hoon 🎨", duration=1400)
        page.update()

        async def _worker():
            try:
                img_path, meta = await asyncio.to_thread(
                    generate_mood_scene_image,
                    raw_prompt,
                    get_app_storage_dir(),
                    load_api_key(),
                    active_lens_state["key"],
                    cid_mode_state["active"],
                )
                if img_path and os.path.exists(img_path):
                    reply_ts = current_timestamp()
                    reply_date = current_date_iso()
                    caption = build_scene_caption_preset(raw_prompt, meta, active_lens_state["key"])
                    chat_history.append(
                        {
                            "role": "model",
                            "parts": [{"text": f"[{caption}]"}],
                            "timestamp": reply_ts,
                            "date": reply_date,
                        }
                    )
                    reply_idx = len(chat_history) - 1
                    save_history(sanitize_history_entries(chat_history))
                    prune_orphaned_scene_images(keep_latest=12)

                    if hero_intro_card in chat_list.controls:
                        chat_list.controls.remove(hero_intro_card)

                    add_bubble(
                        caption,
                        is_user=False,
                        image_paths=[os.path.abspath(img_path)],
                        timestamp=reply_ts,
                        date_iso=reply_date,
                        msg_index=reply_idx,
                        is_cid_case=cid_mode_state["active"],
                    )
                    page.update()
                    await force_scroll_bottom(True)
                    show_snack(f"Scene posted ({meta})", duration=1800)
                else:
                    show_snack(meta, duration=2400)
            finally:
                scene_gen_state["busy"] = False
                set_inputs_enabled(True)
                sync_header_state()
                page.update()

        page.run_task(_worker)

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

    def _stop_recording_timer():
        ev = recording_state.get("stop_event")
        if ev is not None:
            ev.set()
            recording_state["stop_event"] = None

    async def _run_recording_timer(ev: threading.Event):
        while not ev.is_set() and recording_state["active"]:
            await asyncio.sleep(1.0)
            if ev.is_set() or not recording_state["active"]:
                break
            recording_state["seconds"] += 1
            sync_header_state()
            try:
                page.update()
            except Exception:
                break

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
                stop_any_active_audio(reset_position=True)
                rec_path = new_voice_note_path()
                await audio_recorder.start_recording(output_path=rec_path)
                stop_ev = threading.Event()
                recording_state["active"] = True
                recording_state["path"] = rec_path
                recording_state["seconds"] = 0
                recording_state["stop_event"] = stop_ev
                mic_inline_btn.icon = ft.Icons.STOP_CIRCLE_ROUNDED
                mic_inline_btn.icon_color = ACCENT_RED
                sync_header_state("Recording 00:00...")
                page.run_task(_run_recording_timer, stop_ev)
                page.update()
            else:
                _stop_recording_timer()
                saved_path = await audio_recorder.stop_recording()
                target_path = saved_path or recording_state.get("path")
                rec_secs = recording_state["seconds"]
                recording_state["active"] = False
                recording_state["path"] = None
                recording_state["seconds"] = 0
                mic_inline_btn.icon = ft.Icons.MIC_ROUNDED
                mic_inline_btn.icon_color = ACCENT_CYAN
                sync_header_state()
                ok, _ = validate_attachment_guardrails(target_path or "", "audio")
                if target_path and ok and len(attachments) < MAX_ATTACHMENTS:
                    base_name = os.path.basename(target_path)
                    label = f"{base_name} ({rec_secs}s)" if rec_secs > 0 else base_name
                    attachments.append({"kind": "audio", "path": target_path, "name": label})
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
            _stop_recording_timer()
            recording_state["active"] = False
            recording_state["path"] = None
            recording_state["seconds"] = 0
            mic_inline_btn.icon = ft.Icons.MIC_ROUNDED
            mic_inline_btn.icon_color = ACCENT_CYAN
            sync_header_state()
            files = await file_picker.pick_files(
                allow_multiple=False,
                file_type=ft.FilePickerFileType.AUDIO,
            )
            _add_picked_files(files, "audio")

    def _prepare_user_parts(
        user_text: str,
        batch_attachments: list[dict],
        lens_key: str = "Normal",
    ) -> tuple[list[dict] | None, str | None]:
        user_parts: list[dict] = []
        img_items = [a for a in batch_attachments if a["kind"] == "image" and a.get("path")]
        doc_items = [a for a in batch_attachments if a["kind"] == "doc" and a.get("path")]
        aud_items = [a for a in batch_attachments if a["kind"] == "audio" and a.get("path")]
        vid_items = [a for a in batch_attachments if a["kind"] == "video" and a.get("path")]

        for vid in vid_items:
            try:
                mime_type, b64_data = encode_video_file(vid["path"])
                user_parts.append({"inline_data": {"mime_type": mime_type, "data": b64_data}})
            except Exception as ex:
                return None, f"`{vid.get('name', 'Video')}` read nahi ho payi bhai! ({ex})"

        for img in img_items:
            try:
                mime_type, b64_data = encode_image_file(img["path"])
                user_parts.append({"inline_data": {"mime_type": mime_type, "data": b64_data}})
            except Exception as ex:
                return None, f"`{img.get('name', 'Photo')}` read nahi ho payi bhai! ({ex})"

        for doc in doc_items:
            doc_parts, doc_err = build_document_gemini_parts(doc["path"])
            if doc_err or not doc_parts:
                return None, doc_err or f"`{doc.get('name', 'Document')}` read nahi ho paya bhai!"
            user_parts.extend(doc_parts)

        for aud in aud_items:
            try:
                mime_type, b64_data = encode_audio_file(aud["path"])
                user_parts.append({"inline_data": {"mime_type": mime_type, "data": b64_data}})
            except Exception as ex:
                return None, f"`{aud.get('name', 'Voice Note')}` read nahi ho payi bhai! ({ex})"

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
        elif vid_items:
            default_prompt = "Is video ko dekh kar bhai jaise Hinglish mein judge kar aur reaction de!"
        elif len(doc_items) > 1:
            names_preview = ", ".join(d.get("name", "file") for d in doc_items[:5])
            default_prompt = (
                f"In {len(doc_items)} documents ({names_preview}) ko check kar, main baatein bata, aur apna reaction de!"
            )
        elif len(doc_items) == 1:
            d_name = doc_items[0].get("name", "file")
            default_prompt = f"Is document ({d_name}) ko check kar, main baatein bata, aur apna reaction de!"
        else:
            default_prompt = ""

        raw_prompt = user_text or default_prompt
        prompt_text = apply_reply_lens(lens_key, raw_prompt) if raw_prompt else ""
        if prompt_text:
            user_parts.append({"text": prompt_text})

        return user_parts, None

    def _stream_sse_request(
        url: str,
        headers: dict,
        payload: dict,
        timeout: int,
        on_chunk,
        cancel_event: threading.Event,
    ) -> tuple[bool, str, str | None]:
        def _open_stream(sess: requests.Session):
            return sess.post(url, headers=headers, json=payload, timeout=timeout, stream=True)

        sess = get_session()
        try:
            res = _open_stream(sess)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout, OSError):
            res = _open_stream(reset_session())

        with res:
            if res.status_code in (429, 503):
                return False, f"{res.status_code}", None
            if not res.ok:
                return False, f"{res.status_code}: {res.text[:180]}", None

            res.encoding = "utf-8"
            accumulated = ""
            last_finish_reason: str | None = None
            for raw_line in res.iter_lines(decode_unicode=True):
                if cancel_event.is_set():
                    break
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
                    cand0 = candidates[0]
                    if cand0.get("finishReason"):
                        last_finish_reason = str(cand0.get("finishReason"))
                    parts = cand0.get("content", {}).get("parts", [])
                    for p in parts:
                        piece = p.get("text")
                        if piece:
                            accumulated += repair_mojibake(piece)
                            on_chunk(accumulated)
                except Exception:
                    continue

            final_txt = repair_mojibake(accumulated).strip()
            if not final_txt:
                return False, "Empty SSE stream", last_finish_reason
            return True, final_txt, last_finish_reason

    def retry_last_turn(e=None):
        if not last_request_cache:
            return
        if (
            chat_history
            and chat_history[-1].get("role") == "model"
            and any("network hang ho gaya" in str(p.get("text", "")) for p in chat_history[-1].get("parts", []))
        ):
            chat_history.pop()
            save_history(sanitize_history_entries(chat_history))
        if chat_list.controls:
            chat_list.controls.pop()

        user_is_scrolled_up["flag"] = False
        scroll_down_btn.visible = False
        followup_row.visible = False
        cancel_ev = threading.Event()
        stream_control["cancel_event"] = cancel_ev
        stream_control["active"] = True
        set_inputs_enabled(False)
        stop_event, update_streaming_text, finish_with_text = create_typing_wave_bubble(cancel_ev)
        page.update()

        page.run_task(
            handle_fetch_reply,
            last_request_cache["text"],
            last_request_cache["attachments"],
            last_request_cache["user_ts"],
            last_request_cache["user_date"],
            last_request_cache["use_cid"],
            last_request_cache.get("lens_key", "Normal"),
            None,
            stop_event,
            update_streaming_text,
            finish_with_text,
            cancel_ev,
            True,
        )

    async def handle_fetch_reply(
        user_text: str,
        batch_attachments: list[dict],
        user_ts: str,
        user_date: str,
        use_cid: bool,
        lens_key: str,
        user_msg_idx: int | None,
        stop_event: threading.Event,
        update_streaming_text,
        finish_with_text,
        cancel_ev: threading.Event,
        is_retry: bool = False,
    ):
        prep_start = time.perf_counter()
        has_heavy_media = bool(batch_attachments)
        loop = asyncio.get_running_loop()

        if not is_retry:
            user_parts, prep_err = await asyncio.to_thread(
                _prepare_user_parts, user_text, batch_attachments, lens_key
            )
            if prep_err or not user_parts:
                finish_with_text(prep_err or "Attachment read nahi ho paya bhai!", is_error=True)
                stop_event.set()
                stream_control["active"] = False
                stream_control["cancel_event"] = None
                set_inputs_enabled(True)
                page.update()
                return

            saved_display_parts = [
                {"text": user_text} if ("text" in p and user_text) else p
                for p in user_parts
            ]
            chat_history.append(
                {
                    "role": "user",
                    "parts": saved_display_parts,
                    "timestamp": user_ts,
                    "date": user_date,
                }
            )
            user_msg_idx = len(chat_history) - 1
            save_history(sanitize_history_entries(chat_history))

        active_key = load_api_key()
        if not active_key:
            if user_text and not batch_attachments:
                queue_message_draft(user_text, lens_key)
            finish_with_text(
                "GEMINI_API_KEY set nahi hai bhai! Draft queue mein save kar diya hai—key set karke 'Send Next' daba de.",
                is_error=True,
            )
            stop_event.set()
            stream_control["active"] = False
            stream_control["cancel_event"] = None
            set_inputs_enabled(True)
            page.update()
            return

        request_headers = {
            "Content-Type": "application/json",
            "X-goog-api-key": active_key,
        }

        budgeted_contents = build_smart_context(chat_history, current_query=user_text)
        if budgeted_contents and user_text and lens_key != "Normal":
            last_msg = dict(budgeted_contents[-1])
            lensed_prompt = apply_reply_lens(lens_key, user_text)
            last_msg["parts"] = [
                {"text": lensed_prompt} if "text" in p else p
                for p in last_msg.get("parts", [])
            ]
            budgeted_contents[-1] = last_msg

        lens_cfg = get_lens_generation_config(lens_key, use_cid=use_cid)
        payload = {
            "system_instruction": {
                "parts": [
                    {
                        "text": get_dynamic_system_prompt(
                            memories,
                            cid_mode=use_cid,
                            query_hint=user_text,
                            archived_memories=archived_recall,
                        )
                    }
                ]
            },
            "contents": budgeted_contents,
            "generationConfig": {
                "maxOutputTokens": lens_cfg["maxOutputTokens"],
                "temperature": lens_cfg["temperature"],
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
            if cancel_ev.is_set():
                break
            telemetry_hud.start(model)
            try:
                page.update()
            except Exception:
                pass

            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse"
            api_start = time.perf_counter()
            try:
                ok, result_or_err, finish_reason = await asyncio.to_thread(
                    _stream_sse_request,
                    url,
                    request_headers,
                    payload,
                    req_timeout,
                    push_chunk_to_ui,
                    cancel_ev,
                )
                api_elapsed = time.perf_counter() - api_start
                print(
                    f"[Dixit] stream model={model} lens={lens_key} finish={finish_reason} prep={prep_elapsed:.2f}s api={api_elapsed:.2f}s ok={ok}"
                )
                if not ok:
                    if cancel_ev.is_set():
                        break
                    last_err = f"{result_or_err} on {model}"
                    await asyncio.sleep(0.25)
                    continue

                clean_reply = repair_mojibake(result_or_err)
                if not cancel_ev.is_set() and _looks_incomplete_reply(clean_reply, finish_reason):
                    cont_payload = {
                        **payload,
                        "contents": [
                            *budgeted_contents,
                            {"role": "model", "parts": [{"text": clean_reply}]},
                            {
                                "role": "user",
                                "parts": [
                                    {
                                        "text": "Continue directly from where you stopped without repeating what was already written, and finish every sentence cleanly."
                                    }
                                ],
                            },
                        ],
                    }
                    cont_ok, cont_txt, _ = await asyncio.to_thread(
                        _stream_sse_request,
                        url,
                        request_headers,
                        cont_payload,
                        req_timeout,
                        lambda so_far: push_chunk_to_ui(f"{clean_reply}\n\n{so_far}"),
                        cancel_ev,
                    )
                    if cont_ok and cont_txt:
                        clean_reply = repair_mojibake(f"{clean_reply}\n\n{cont_txt}").strip()

                reply_ts = current_timestamp()
                reply_date = current_date_iso()
                chat_history.append(
                    {
                        "role": "model",
                        "parts": [{"text": clean_reply}],
                        "timestamp": reply_ts,
                        "date": reply_date,
                    }
                )
                reply_idx = len(chat_history) - 1
                save_history(sanitize_history_entries(chat_history))
                finish_with_text(clean_reply, reply_ts, msg_index=reply_idx, is_cid=use_cid, is_error=False)
                success = True
                break
            except Exception as ex:
                api_elapsed = time.perf_counter() - api_start
                print(
                    f"[Dixit] stream model={model} lens={lens_key} prep={prep_elapsed:.2f}s api={api_elapsed:.2f}s err={ex}"
                )
                last_err = ex

        if not success:
            err_ts = current_timestamp()
            err_date = current_date_iso()
            if not cancel_ev.is_set() and user_text and not batch_attachments:
                queue_message_draft(user_text, lens_key)
            err_msg = (
                "Generation stopped bhai."
                if cancel_ev.is_set()
                else f"Arey yaar, network hang ho gaya lagta hai! Draft queue mein bhi save kar diya. (Error: {last_err})"
            )
            chat_history.append(
                {
                    "role": "model",
                    "parts": [{"text": err_msg}],
                    "timestamp": err_ts,
                    "date": err_date,
                }
            )
            err_idx = len(chat_history) - 1
            save_history(sanitize_history_entries(chat_history))
            finish_with_text(
                err_msg,
                err_ts,
                msg_index=err_idx,
                is_cid=False,
                is_error=not cancel_ev.is_set(),
                on_retry=retry_last_turn if not cancel_ev.is_set() else None,
            )

        stop_event.set()
        telemetry_hud.finish()
        stream_control["active"] = False
        stream_control["cancel_event"] = None
        set_inputs_enabled(True)
        sync_composer_controls()
        page.update()

    def dispatch_send(override_text: str | None = None):
        close_drawer_if_open()
        stop_any_active_audio(reset_position=True)
        text = (override_text if override_text is not None else (user_input.value or "")).strip()
        batch_attachments = list(attachments)
        lens_key = active_lens_state["key"]
        use_cid = cid_mode_state["active"] or lens_key == "CID Dossier"

        if not text and not batch_attachments:
            return

        if not batch_attachments and is_exit_command(text):
            if override_text is None:
                user_input.value = ""
                sync_composer_controls()
            page.run_task(end_live_conversation, "Exited live conversation")
            return

        if not batch_attachments:
            img_req = detect_image_request(text)
            if img_req:
                if override_text is None:
                    user_input.value = ""
                    sync_composer_controls()
                generate_mood_scene_action(img_req)
                return

        if chat_search_state["open"] or chat_search_state["query"] or chat_search_state["starred_only"]:
            chat_search_state["query"] = ""
            chat_search_state["starred_only"] = False
            starred_filter_btn.icon_color = TEXT_MUTED
            chat_search_state["match_keys"] = []
            chat_search_state["current_idx"] = -1
            chat_search_field.value = ""
            chat_search_bar.visible = False
            chat_search_state["open"] = False
            render_saved_chat()

        user_is_scrolled_up["flag"] = False
        scroll_down_btn.visible = False
        followup_row.visible = False

        if hero_intro_card in chat_list.controls:
            chat_list.controls.remove(hero_intro_card)

        suggestion = detect_memory_suggestion(text)
        if suggestion and suggestion not in memories:
            suggested_memory_state["note"] = suggestion
            suggest_memory_label.value = f"Remember: \"{suggestion}\""
            suggest_memory_bar.visible = True
        else:
            suggested_memory_state["note"] = None
            suggest_memory_bar.visible = False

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
                "lens_key": lens_key,
            }
        )

        if override_text is None:
            user_input.value = ""
        clear_attachment()
        cancel_ev = threading.Event()
        stream_control["cancel_event"] = cancel_ev
        stream_control["active"] = True
        set_inputs_enabled(False)

        predicted_user_idx = len(chat_history)
        add_bubble(
            text,
            is_user=True,
            image_paths=img_paths,
            docs=doc_list,
            audios=aud_list,
            timestamp=user_ts,
            date_iso=user_date,
            msg_index=predicted_user_idx,
            is_starred=(predicted_user_idx in starred_indices),
        )
        stop_event, update_streaming_text, finish_with_text = create_typing_wave_bubble(cancel_ev)
        sync_composer_controls()
        page.update()
        page.run_task(force_scroll_bottom, True)

        page.run_task(
            handle_fetch_reply,
            text,
            batch_attachments,
            user_ts,
            user_date,
            use_cid,
            lens_key,
            predicted_user_idx,
            stop_event,
            update_streaming_text,
            finish_with_text,
            cancel_ev,
            False,
        )

    def send_message(e):
        dispatch_send()

    def on_input_changed(e):
        sync_composer_controls()
        page.update()

    refresh_lens_row()
    sync_draft_queue_bar()
    sync_selection_actions()
    sync_live_call_ui()
    sync_header_state()

    starter_items = [
        *get_contextual_starters(),
        ("Live Call", start_live_conversation),
    ]
    vibe_row.controls = [
        ft.Container(
            padding=ft.Padding(left=11, right=11, top=6, bottom=6),
            border_radius=14,
            bgcolor=BG_SURFACE,
            border=ft.Border.all(1, BORDER_SUBTLE),
            on_click=(
                v_prompt
                if callable(v_prompt)
                else (lambda e, prompt=v_prompt: dispatch_send(prompt))
            ),
            content=ft.Text(
                f"📞 {v_label}" if v_label == "Live Call" else v_label,
                size=11.5,
                color=ACCENT_CYAN if callable(v_prompt) else TEXT_PRIMARY,
                weight=ft.FontWeight.W_600 if callable(v_prompt) else ft.FontWeight.NORMAL,
            ),
        )
        for v_label, v_prompt in starter_items
    ]
    cid_drawer_btn.on_click = toggle_cid_mode

    def _drawer_tile(icon, label: str, on_click, tint=None):
        fg = tint or ACCENT_CYAN
        return ft.Container(
            padding=ft.Padding(left=12, right=12, top=8, bottom=8),
            border_radius=12,
            bgcolor=BG_SURFACE_ALT,
            border=ft.Border.all(1, BORDER_SUBTLE),
            on_click=on_click,
            content=ft.Row(
                spacing=6,
                tight=True,
                controls=[
                    ft.Icon(icon=icon, size=18, color=fg),
                    ft.Text(label, size=12, weight=ft.FontWeight.W_500, color=TEXT_PRIMARY),
                ],
            ),
        )

    # --- Camera / Live Sight Overlay (defined BEFORE attach_drawer to avoid UnboundLocalError) ---
    sight_state = {
        "open": False,
        "initialized": False,
        "active": False,
        "voice": True,
        "busy": False,
        "talking": False,
        "talk_path": None,
        "cam_index": 0,
        "cameras": [],
        "selected_prompt": CAMERA_JUDGE_PROMPTS[0][1],
        "last_spoken": "",
        "speaking": False,
        "stop_event": None,
    }

    sight_status_text = ft.Text("Eyes idle", size=11.5, weight=ft.FontWeight.W_600, color=TEXT_MUTED, font_family=MONO_FONT)
    sight_caption_text = ft.Text(
        "Tap Live Sight so Dixit can see & narrate in Hinglish, or tap Talk to ask for ideas.",
        size=12.5,
        color=TEXT_PRIMARY,
        max_lines=3,
        overflow=ft.TextOverflow.ELLIPSIS,
    )
    _plat_name = str(getattr(page, "platform", "") or "").lower()
    _is_mobile_or_web = any(k in _plat_name for k in ("android", "ios", "web"))
    cam_control = fc.Camera(expand=True) if (fc is not None and _is_mobile_or_web) else None
    sight_prompt_row = ft.Row(spacing=6, scroll=ft.ScrollMode.AUTO, controls=[])
    sight_audio_player = None
    if fta is not None and hasattr(fta, "Audio"):
        try:
            sight_audio_player = fta.Audio(src="", autoplay=False)
            page.services.append(sight_audio_player)
        except Exception:
            sight_audio_player = None

    def _resolve_camera_resolution_preset():
        if fc is None or not hasattr(fc, "CameraResolutionPreset"):
            return None
        rp = fc.CameraResolutionPreset
        return (
            getattr(rp, "MEDIUM", None)
            or getattr(rp, "medium", None)
            or getattr(rp, "HIGH", None)
            or getattr(rp, "high", None)
            or getattr(rp, "LOW", None)
            or getattr(rp, "low", None)
        )

    async def _init_camera_control(cam_desc):
        if cam_control is None:
            return
        preset = _resolve_camera_resolution_preset()
        try:
            if preset is not None:
                await cam_control.initialize(
                    description=cam_desc,
                    resolution_preset=preset,
                    enable_audio=False,
                )
            else:
                await cam_control.initialize(cam_desc, None, False)
        except TypeError:
            await cam_control.initialize(cam_desc, preset, False)

    def _store_sight_memory(note: str) -> None:
        clean_note = repair_mojibake((note or "").strip())
        if not clean_note:
            return
        tagged = format_tagged_memory(clean_note, tag="sight")
        if tagged and tagged not in memories and find_conflicting_memory(tagged, memories) is None:
            memories.insert(0, tagged)
            del memories[MAX_MEMORIES:]
            save_memories(memories)
            sync_memory_vault_health()

    def _narrate_hinglish(text: str) -> None:
        clean = repair_mojibake((text or "").strip())
        if not clean or not sight_state["voice"]:
            return
        if clean == sight_state["last_spoken"]:
            return
        sight_state["last_spoken"] = clean
        speak_text_async(clean, enabled=True)

    def refresh_sight_prompt_chips():
        sight_prompt_row.controls.clear()
        for label, prompt in CAMERA_JUDGE_PROMPTS:
            selected = sight_state["selected_prompt"] == prompt
            sight_prompt_row.controls.append(
                ft.Container(
                    padding=ft.Padding(left=11, right=11, top=5, bottom=5),
                    border_radius=14,
                    bgcolor=ft.Colors.with_opacity(0.22, ACCENT_CYAN) if selected else BG_SURFACE_ALT,
                    border=ft.Border.all(1, ACCENT_CYAN if selected else BORDER_SUBTLE),
                    on_click=lambda e, p=prompt: (
                        sight_state.__setitem__("selected_prompt", p),
                        refresh_sight_prompt_chips(),
                        page.update(),
                    ),
                    content=ft.Text(label, size=11, color=ACCENT_CYAN if selected else TEXT_PRIMARY),
                )
            )

    def _stop_sight_loop():
        ev = sight_state.get("stop_event")
        if ev is not None:
            ev.set()
            sight_state["stop_event"] = None
        sight_state["active"] = False
        sight_toggle_btn.text = "Live Sight"

    async def _run_live_sight_loop(stop_ev: threading.Event):
        api_key = load_api_key()
        while not stop_ev.is_set() and sight_state["open"] and sight_state["active"]:
            if not sight_state["busy"] and cam_control is not None and sight_state["initialized"]:
                sight_state["busy"] = True
                try:
                    raw_frame = await cam_control.take_picture()
                    if raw_frame and api_key:
                        mime_type, b64_img = await asyncio.to_thread(encode_sight_frame_bytes, raw_frame)
                        sys_prompt = get_dynamic_system_prompt(
                            memories,
                            cid_mode=cid_mode_state["active"],
                            query_hint="live sight camera",
                            archived_memories=archived_recall,
                        )
                        parts = [
                            {"inline_data": {"mime_type": mime_type, "data": b64_img}},
                            {"text": build_sight_prompt(sight_state["selected_prompt"])},
                        ]
                        raw_reply = await asyncio.to_thread(
                            _ask_gemini_single_turn,
                            api_key,
                            sys_prompt,
                            parts,
                            200,
                            0.75,
                        )
                        spoken, mem_note = parse_sight_response(raw_reply)
                        sight_caption_text.value = spoken or "Dekh raha hoon..."
                        sight_status_text.value = f"Live Sight • {SIGHT_INTERVAL_SECONDS}s"
                        _store_sight_memory(mem_note)
                        if (
                            sight_state["voice"]
                            and spoken
                            and spoken != sight_state["last_spoken"]
                            and not sight_state.get("speaking")
                        ):
                            sight_state["speaking"] = True
                            sight_state["last_spoken"] = spoken
                            try:
                                mp3_path = new_sight_audio_path()
                                saved_mp3 = await synthesize_hinglish_mp3(
                                    spoken,
                                    mp3_path,
                                    voice="hi-IN-MadhurNeural",
                                    rate="+5%",
                                )
                                if saved_mp3 and sight_audio_player is not None:
                                    sight_audio_player.src = saved_mp3
                                    try:
                                        await sight_audio_player.release()
                                    except Exception:
                                        pass
                                    await sight_audio_player.play()
                                else:
                                    _narrate_hinglish(spoken)
                            except Exception:
                                _narrate_hinglish(spoken)
                            finally:
                                sight_state["speaking"] = False
                        page.update()
                    elif not api_key:
                        sight_status_text.value = "Set Gemini API Key for Live Sight"
                        page.update()
                except Exception as ex:
                    sight_status_text.value = f"Sight retry: {ex}"
                    page.update()
                finally:
                    sight_state["busy"] = False
            await asyncio.sleep(SIGHT_INTERVAL_SECONDS)

    def close_camera_overlay(e=None):
        _stop_sight_loop()
        if sight_audio_player is not None:
            try:
                if hasattr(sight_audio_player, "release"):
                    page.run_task(sight_audio_player.release)
                elif hasattr(sight_audio_player, "pause"):
                    sight_audio_player.pause()
            except Exception:
                pass
        sight_state["open"] = False
        sight_state["talking"] = False
        camera_overlay.visible = False
        sync_header_state()
        page.update()

    async def open_camera_overlay(e=None):
        close_drawer_if_open()
        if cam_control is None:
            show_snack(
                "Live Sight camera Android/iOS/Web ke liye hai — APK build se test kar bhai.",
                duration=2800,
            )
            return
        refresh_sight_prompt_chips()
        sight_status_text.value = "Opening eyes..."
        camera_overlay.visible = True
        sight_state["open"] = True
        page.update()
        try:
            cams = await cam_control.get_available_cameras()
            sight_state["cameras"] = cams or []
            if not cams:
                sight_status_text.value = "No camera found."
                page.update()
                return
            chosen = cams[sight_state["cam_index"] % len(cams)]
            await _init_camera_control(chosen)
            sight_state["initialized"] = True
            sight_status_text.value = "Ready — tap Live Sight or Talk"
            page.update()
        except Exception as ex:
            sight_status_text.value = f"Camera error: {ex}"
            page.update()

    async def switch_sight_camera(e=None):
        if not sight_state["cameras"] or cam_control is None:
            return
        sight_state["cam_index"] = (sight_state["cam_index"] + 1) % len(sight_state["cameras"])
        chosen = sight_state["cameras"][sight_state["cam_index"]]
        try:
            await _init_camera_control(chosen)
            sight_status_text.value = "Camera switched"
            page.update()
        except Exception as ex:
            show_snack(f"Switch failed: {ex}")

    async def toggle_live_sight(e=None):
        if not sight_state["initialized"] or cam_control is None:
            sight_status_text.value = "Camera not ready — check error above"
            page.update()
            return
        if not sight_state["active"]:
            stop_ev = threading.Event()
            sight_state["active"] = True
            sight_state["stop_event"] = stop_ev
            sight_toggle_btn.text = "Pause Eyes"
            sight_status_text.value = "Live Sight ON"
            page.run_task(_run_live_sight_loop, stop_ev)
        else:
            _stop_sight_loop()
            sight_status_text.value = "Eyes paused"
        page.update()

    def toggle_sight_voice(e=None):
        sight_state["voice"] = not sight_state["voice"]
        sight_voice_btn.icon = (
            ft.Icons.VOLUME_UP_ROUNDED if sight_state["voice"] else ft.Icons.VOLUME_OFF_ROUNDED
        )
        show_snack("Hinglish narration ON" if sight_state["voice"] else "Narration muted")
        page.update()

    async def capture_and_judge_photo(e=None):
        if cam_control is None or not sight_state["initialized"]:
            sight_status_text.value = "Camera not ready — cannot snap"
            page.update()
            return
        try:
            data = await cam_control.take_picture()
            if not data:
                show_snack("Snapshot empty thi bhai.")
                return
            out_path = new_photo_capture_path()
            with open(out_path, "wb") as fh:
                fh.write(data)
            close_camera_overlay()
            attachments.clear()
            attachments.append({"kind": "image", "path": out_path, "name": os.path.basename(out_path)})
            refresh_preview_bar()
            dispatch_send(override_text=sight_state["selected_prompt"])
        except Exception as ex:
            show_snack(f"Snapshot error: {ex}", duration=2400)

    async def _ask_with_current_frame(prompt_text: str, audio_path: str | None = None):
        api_key = load_api_key()
        if not api_key:
            sight_status_text.value = "Set Gemini API Key first"
            page.update()
            return
        raw_frame = (
            await cam_control.take_picture()
            if (cam_control is not None and sight_state["initialized"])
            else None
        )
        parts: list[dict] = []
        if audio_path and os.path.exists(audio_path):
            mime_aud, b64_aud = await asyncio.to_thread(encode_audio_file, audio_path)
            parts.append({"inline_data": {"mime_type": mime_aud, "data": b64_aud}})
        if raw_frame:
            mime_img, b64_img = await asyncio.to_thread(encode_sight_frame_bytes, raw_frame)
            parts.append({"inline_data": {"mime_type": mime_img, "data": b64_img}})
        parts.append({"text": prompt_text})
        sys_prompt = get_dynamic_system_prompt(
            memories,
            cid_mode=cid_mode_state["active"],
            query_hint="voice camera talk",
            archived_memories=archived_recall,
        )
        reply = await asyncio.to_thread(_ask_gemini_single_turn, api_key, sys_prompt, parts, 320, 0.8)
        spoken, mem_note = parse_sight_response(reply)
        sight_caption_text.value = spoken or reply
        sight_status_text.value = "Replied"
        _store_sight_memory(mem_note)
        _narrate_hinglish(spoken or reply)

    async def toggle_talk_while_seeing(e=None):
        if audio_recorder is None:
            fallback_prompt = (user_input.value or "").strip() or sight_state["selected_prompt"]
            sight_status_text.value = "Mic unavailable — asking with current frame & prompt"
            page.update()
            try:
                await _ask_with_current_frame(
                    f"{fallback_prompt} End mein likh: MEMORY: <short note> agar kuch yaad rakhne layak ho."
                )
            except Exception as ex:
                sight_status_text.value = f"Idea error: {ex}"
            page.update()
            return

        if not sight_state["talking"]:
            try:
                rec_path = new_voice_note_path()
                await audio_recorder.start_recording(output_path=rec_path)
                sight_state["talking"] = True
                sight_state["talk_path"] = rec_path
                sight_talk_btn.text = "Send Voice"
                sight_status_text.value = "Listening... bol bhai kya chahiye?"
                page.update()
            except Exception as ex:
                sight_status_text.value = f"Mic start error: {ex}"
                show_snack(f"Mic start error: {ex}")
                page.update()
        else:
            sight_state["talking"] = False
            sight_talk_btn.text = "Talk & Ask"
            try:
                saved = await audio_recorder.stop_recording()
                audio_path = saved or sight_state.get("talk_path")
                if audio_path and os.path.exists(audio_path):
                    await _ask_with_current_frame(
                        (
                            "User ne audio mein jo pucha/bola hai uska jawab Hinglish mein de "
                            "(aur agar camera frame dikh raha hai toh uske hisaab se practical ideas de). "
                            "End mein zaroor likh: MEMORY: <short note> agar kuch yaad rakhne layak ho."
                        ),
                        audio_path=audio_path,
                    )
                else:
                    sight_status_text.value = "Voice empty — try again"
                page.update()
            except Exception as ex:
                sight_status_text.value = f"Talk error: {ex}"
                page.update()

    sight_toggle_btn = ft.FilledButton(
        "Live Sight",
        icon=ft.Icons.VISIBILITY_ROUNDED,
        on_click=toggle_live_sight,
    )
    sight_talk_btn = ft.OutlinedButton(
        "Talk & Ask",
        icon=ft.Icons.MIC_ROUNDED,
        on_click=toggle_talk_while_seeing,
    )
    sight_voice_btn = ft.IconButton(
        icon=ft.Icons.VOLUME_UP_ROUNDED,
        icon_color=ACCENT_CYAN,
        tooltip="Toggle Hinglish audio narration",
        on_click=toggle_sight_voice,
    )

    camera_overlay = ft.Container(
        visible=False,
        expand=True,
        bgcolor=BG_CANVAS,
        padding=12,
        content=ft.Column(
            expand=True,
            spacing=10,
            controls=[
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.IconButton(icon=ft.Icons.CLOSE_ROUNDED, icon_color=TEXT_PRIMARY, on_click=close_camera_overlay),
                        sight_status_text,
                        ft.Row(
                            spacing=0,
                            tight=True,
                            controls=[
                                sight_voice_btn,
                                ft.IconButton(
                                    icon=ft.Icons.CAMERASWITCH_ROUNDED,
                                    icon_color=ACCENT_CYAN,
                                    on_click=switch_sight_camera,
                                ),
                            ],
                        ),
                    ],
                ),
                ft.Container(
                    expand=True,
                    border_radius=18,
                    clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                    bgcolor=BG_CHROME,
                    content=cam_control if cam_control is not None else ft.Container(),
                ),
                ft.Container(
                    padding=10,
                    border_radius=14,
                    bgcolor=BG_SURFACE,
                    border=ft.Border.all(1, BORDER_SUBTLE),
                    content=sight_caption_text,
                ),
                sight_prompt_row,
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_EVENLY,
                    controls=[
                        sight_toggle_btn,
                        sight_talk_btn,
                        ft.IconButton(
                            icon=ft.Icons.CAMERA_ALT_ROUNDED,
                            icon_size=28,
                            icon_color=ACCENT_CYAN,
                            tooltip="Snap photo & send to chat",
                            on_click=capture_and_judge_photo,
                        ),
                    ],
                ),
            ],
        ),
    )

    attach_drawer = ft.Container(
        visible=False,
        padding=8,
        border_radius=14,
        bgcolor=BG_SURFACE,
        border=ft.Border.all(1, BORDER_SUBTLE),
        content=ft.Row(
            spacing=8,
            scroll=ft.ScrollMode.AUTO,
            controls=[
                _drawer_tile(
                    ft.Icons.CALL_ROUNDED,
                    "Live Call",
                    lambda e: (close_drawer_if_open(), start_live_conversation(e)),
                    tint=ACCENT_GREEN,
                ),
                _drawer_tile(ft.Icons.ADD_PHOTO_ALTERNATE_ROUNDED, "Photos", pick_image),
                _drawer_tile(ft.Icons.ATTACH_FILE_ROUNDED, "Docs", pick_document),
                _drawer_tile(
                    ft.Icons.PHOTO_CAMERA_ROUNDED,
                    "Camera",
                    lambda e: page.run_task(open_camera_overlay, e),
                    tint=ACCENT_CYAN,
                ),
                _drawer_tile(
                    ft.Icons.AUTO_AWESOME_ROUNDED,
                    "Draw Scene",
                    lambda e: generate_mood_scene_action(),
                    tint=ACCENT_CYAN,
                ),
                _drawer_tile(
                    ft.Icons.SEARCH_ROUNDED,
                    "CID Mode",
                    toggle_cid_mode,
                    tint=ACCENT_AMBER,
                ),
                _drawer_tile(
                    ft.Icons.CASINO_ROUNDED,
                    "Random Ping",
                    trigger_manual_random_ping,
                    tint=ACCENT_CYAN,
                ),
                _drawer_tile(
                    ft.Icons.SNOOZE_ROUNDED,
                    "Snooze 2h",
                    snooze_two_hours,
                    tint=ACCENT_AMBER,
                ),
            ],
        ),
    )

    plus_btn.on_click = toggle_attach_drawer
    user_input.on_change = on_input_changed
    user_input.on_submit = send_message
    mic_inline_btn.on_click = toggle_voice_recording
    send_btn.on_click = send_message

    maybe_inject_random_checkin(force=False)
    render_saved_chat()
    sync_composer_controls()

    composer_pill = ft.Container(
        padding=ft.Padding(left=4, right=6, top=2, bottom=2),
        border_radius=26,
        bgcolor=BG_SURFACE,
        border=ft.Border.all(1, BORDER_SUBTLE),
        content=ft.Row(
            spacing=2,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                plus_btn,
                user_input,
                mic_inline_btn,
                send_btn,
            ],
        ),
    )

    input_bar = ft.Container(
        padding=ft.Padding(left=10, right=10, top=8, bottom=12),
        bgcolor=BG_CHROME,
        border=ft.Border.only(top=ft.BorderSide(1, BORDER_SUBTLE)),
        content=ft.Column(
            spacing=7,
            tight=True,
            controls=[
                telemetry_hud.container,
                live_call_bar,
                draft_queue_bar,
                suggest_memory_bar,
                followup_row,
                lens_row,
                vibe_row,
                attach_drawer,
                preview_bar,
                composer_pill,
            ],
        ),
    )

    page.add(
        ft.Stack(
            expand=True,
            controls=[
                ft.Column(
                    expand=True,
                    spacing=0,
                    controls=[chat_stage, input_bar],
                ),
                camera_overlay,
            ],
        )
    )
    page.run_task(active_session_checkin_loop)
    page.run_task(force_scroll_bottom, True)


if __name__ == "__main__":
    ft.run(main)