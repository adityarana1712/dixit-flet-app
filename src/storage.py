# storage.py
# === STORAGE SECTION 1: ATOMIC JSON WRITES & HTTP SESSION ===
import json
import os
import tempfile
import time
from datetime import datetime

import requests

from persona import BACKUP_SCHEMA_VERSION, MAX_MEMORIES, infer_memory_tag, tokenize_relevance

MAX_ARCHIVED_RECALL = 80
_SESSION: requests.Session | None = None

MEMORY_TRIGGER_PHRASES = (
    "i like", "i love", "i hate", "i prefer", "i am ", "i'm ",
    "my goal", "my plan", "remember ", "mera ", "meri ", "mujhe ", "main ", "mai ",
)


def get_app_storage_dir() -> str:
    base = os.getenv("FLET_APP_STORAGE_DATA")
    if base:
        os.makedirs(base, exist_ok=True)
        return base
    return os.getcwd()


def _storage_file(filename: str) -> str:
    return os.path.join(get_app_storage_dir(), filename)


def _atomic_write_json(target_path: str, payload) -> None:
    parent = os.path.dirname(target_path) or "."
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".dixit_tmp_", suffix=".json", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target_path)
    except Exception:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        raise


def get_session() -> requests.Session:
    global _SESSION
    if _SESSION is None:
        _SESSION = requests.Session()
    return _SESSION


def reset_session() -> requests.Session:
    global _SESSION
    if _SESSION is None:
        _SESSION = requests.Session()
        return _SESSION
    try:
        _SESSION.close()
    except Exception:
        pass
    _SESSION = requests.Session()
    return _SESSION


# === STORAGE SECTION 2: SANITIZATION & MEMORY CONFLICT/DEDUP ===
def repair_mojibake(text: str) -> str:
    if not text:
        return text
    if any(ch in text for ch in ("Ã", "â", "ð", "Â", "\ufffd")):
        try:
            repaired = text.encode("cp1252").decode("utf-8")
            if repaired:
                return repaired
        except Exception:
            pass
    return text


def sanitize_history_entries(raw_history: list) -> list:
    cleaned = []
    for msg in raw_history or []:
        if not isinstance(msg, dict):
            continue
        role = msg.get("role", "user")
        new_parts = []
        for part in msg.get("parts", []):
            if not isinstance(part, dict):
                continue
            if "text" in part:
                p_copy = dict(part)
                p_copy["text"] = repair_mojibake(str(part["text"]))
                new_parts.append(p_copy)
            else:
                new_parts.append(part)
        entry = {"role": role, "parts": new_parts}
        if msg.get("timestamp"):
            entry["timestamp"] = msg["timestamp"]
        if msg.get("date"):
            entry["date"] = msg["date"]
        cleaned.append(entry)
    return cleaned


def format_memory_snippet(text: str, limit: int = 140) -> str:
    clean = " ".join(repair_mojibake(text or "").split()).strip()
    if not clean or clean.startswith("Arey yaar, network hang ho gaya"):
        return ""
    if len(clean) <= limit:
        return clean
    trimmed = clean[:limit].rsplit(" ", 1)[0].strip()
    return (trimmed or clean[:limit]).rstrip(".,;:") + "..."


def format_tagged_memory(note: str, tag: str | None = None) -> str:
    clean = format_memory_snippet(note, limit=130)
    if not clean:
        return ""
    if clean.startswith("[") and "]" in clean[:12]:
        return clean
    resolved_tag = (tag or infer_memory_tag(clean)).strip().lower()
    return f"[{resolved_tag}] {clean}"


def detect_memory_suggestion(user_text: str) -> str | None:
    txt = (user_text or "").strip()
    if len(txt) < 10 or len(txt) > 220:
        return None
    lowered = txt.lower()
    if any(phrase in lowered for phrase in MEMORY_TRIGGER_PHRASES):
        return format_memory_snippet(txt, limit=130)
    return None


def find_conflicting_memory(candidate: str, memories: list[str]) -> tuple[int, str] | None:
    cand_clean = format_tagged_memory(candidate).lower()
    if not cand_clean:
        return None
    cand_tokens = tokenize_relevance(cand_clean)
    if not cand_tokens:
        return None
    best_idx = -1
    best_ratio = 0.0
    for idx, existing in enumerate(memories):
        ex_lower = existing.lower()
        if ex_lower == cand_clean or cand_clean in ex_lower or ex_lower in cand_clean:
            return idx, existing
        ex_tokens = tokenize_relevance(ex_lower)
        if not ex_tokens:
            continue
        overlap = len(cand_tokens & ex_tokens)
        union = len(cand_tokens | ex_tokens)
        jaccard = overlap / float(union) if union else 0.0
        if overlap >= 2 and jaccard >= 0.45 and jaccard > best_ratio:
            best_ratio = jaccard
            best_idx = idx
    return (best_idx, memories[best_idx]) if best_idx >= 0 else None


# === STORAGE SECTION 3: KEYS, HISTORY, MEMORIES, STARS & DRAFT QUEUE ===
def load_saved_device_key() -> str:
    path = _storage_file("dixit_api_key.json")
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                return str(json.load(fh).get("api_key", "")).strip()
    except Exception:
        pass
    return ""


def save_device_key(api_key: str) -> None:
    _atomic_write_json(_storage_file("dixit_api_key.json"), {"api_key": (api_key or "").strip()})


def load_api_key() -> str:
    saved = load_saved_device_key()
    if saved:
        return saved
    env_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if env_key:
        return env_key
    for candidate in (".env", os.path.join("..", ".env")):
        if os.path.exists(candidate):
            try:
                with open(candidate, "r", encoding="utf-8") as fh:
                    for line in fh:
                        line = line.strip()
                        if line.startswith("GEMINI_API_KEY="):
                            return line.split("=", 1)[1].strip().strip('"').strip("'")
            except Exception:
                pass
    for cfg_path in (os.path.join("src", "assets", "config.json"), os.path.join("assets", "config.json")):
        if os.path.exists(cfg_path):
            try:
                with open(cfg_path, "r", encoding="utf-8") as fh:
                    val = str(json.load(fh).get("GEMINI_API_KEY", "")).strip()
                if val:
                    return val
            except Exception:
                pass
    return ""


def load_history() -> list:
    path = _storage_file("dixit_chat_history.json")
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, list):
                return sanitize_history_entries(data)
    except Exception:
        pass
    return []


def save_history(history: list) -> None:
    serializable = []
    for msg in sanitize_history_entries(history):
        text_only_parts = [p for p in msg.get("parts", []) if "text" in p] or [{"text": "[Media attachment]"}]
        item = {"role": msg.get("role", "user"), "parts": text_only_parts}
        if msg.get("timestamp"):
            item["timestamp"] = msg["timestamp"]
        if msg.get("date"):
            item["date"] = msg["date"]
        serializable.append(item)
    _atomic_write_json(_storage_file("dixit_chat_history.json"), serializable)


def load_memories() -> list[str]:
    path = _storage_file("dixit_memory.json")
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, list):
                return [repair_mojibake(str(x)) for x in data if str(x).strip()][:MAX_MEMORIES]
    except Exception:
        pass
    return []


def save_memories(memories: list[str]) -> None:
    cleaned = [repair_mojibake(str(m)).strip() for m in memories if str(m).strip()][:MAX_MEMORIES]
    _atomic_write_json(_storage_file("dixit_memory.json"), cleaned)


def load_starred_indices() -> list[int]:
    path = _storage_file("dixit_starred.json")
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, list):
                return [int(i) for i in data if isinstance(i, int) and i >= 0]
    except Exception:
        pass
    return []


def save_starred_indices(indices: list[int]) -> None:
    unique_sorted = sorted({int(i) for i in indices if isinstance(i, int) and i >= 0})
    _atomic_write_json(_storage_file("dixit_starred.json"), unique_sorted)


def load_draft_queue() -> list[dict]:
    path = _storage_file("dixit_draft_queue.json")
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, list):
                return [d for d in data if isinstance(d, dict) and str(d.get("text", "")).strip()]
    except Exception:
        pass
    return []


def save_draft_queue(drafts: list[dict]) -> None:
    clean = [
        {
            "text": repair_mojibake(str(d.get("text", ""))).strip(),
            "lens_key": str(d.get("lens_key", "Normal")),
            "queued_at": str(d.get("queued_at", datetime.now().strftime("%I:%M %p"))),
            "attempts": int(d.get("attempts", 0) or 0),
            "last_attempt_ts": float(d.get("last_attempt_ts", 0.0) or 0.0),
        }
        for d in (drafts or [])
        if isinstance(d, dict) and str(d.get("text", "")).strip()
    ]
    _atomic_write_json(_storage_file("dixit_draft_queue.json"), clean)


def peek_next_ready_draft(drafts: list[dict], min_retry_gap_seconds: float = 15.0, now_epoch: float | None = None):
    now = time.time() if now_epoch is None else float(now_epoch)
    for idx, item in enumerate(drafts or []):
        if not isinstance(item, dict) or not str(item.get("text", "")).strip():
            continue
        if (now - float(item.get("last_attempt_ts", 0.0) or 0.0)) >= max(0.0, float(min_retry_gap_seconds)):
            return idx, item
    return -1, None


def mark_draft_attempt(drafts: list[dict], idx: int, now_epoch: float | None = None) -> list[dict]:
    now = time.time() if now_epoch is None else float(now_epoch)
    if 0 <= idx < len(drafts):
        updated = dict(drafts[idx])
        updated["attempts"] = int(updated.get("attempts", 0) or 0) + 1
        updated["last_attempt_ts"] = now
        drafts[idx] = updated
        save_draft_queue(drafts)
    return drafts


def summarize_draft_queue(
    drafts: list[dict],
    min_retry_gap_seconds: float = 15.0,
    now_epoch: float | None = None,
) -> dict[str, int]:
    now = time.time() if now_epoch is None else float(now_epoch)
    gap = max(0.0, float(min_retry_gap_seconds))
    total = 0
    ready_count = 0
    max_attempts = 0
    for item in drafts or []:
        if not isinstance(item, dict) or not str(item.get("text", "")).strip():
            continue
        total += 1
        attempts = int(item.get("attempts", 0) or 0)
        if attempts > max_attempts:
            max_attempts = attempts
        last_ts = float(item.get("last_attempt_ts", 0.0) or 0.0)
        if (now - last_ts) >= gap:
            ready_count += 1
    return {
        "total": total,
        "ready": ready_count,
        "waiting": max(0, total - ready_count),
        "max_attempts": max_attempts,
    }


def build_starred_highlights_markdown(history: list, starred_indices: set[int] | list[int]) -> str:
    star_set = {int(i) for i in (starred_indices or ()) if isinstance(i, int) and i >= 0}
    lines = ["# Dixit Starred Highlights", ""]
    count = 0
    for idx, msg in enumerate(history or []):
        if idx not in star_set or not isinstance(msg, dict):
            continue
        who = "You" if msg.get("role") == "user" else "Dikshu"
        body = " ".join(
            repair_mojibake(str(p.get("text", "")))
            for p in msg.get("parts", [])
            if isinstance(p, dict) and "text" in p
        ).strip()
        if not body:
            continue
        count += 1
        meta = f" ({msg.get('date', '')} {msg.get('timestamp', '')})".strip()
        lines.append(f"- **{who}**{meta}: {body}")
    if count == 0:
        lines.append("_No starred messages yet._")
    return "\n".join(lines).strip()


# === STORAGE SECTION 4: BACKUP, TRANSCRIPT EXPORT, STATS & MEDIA FILES ===
def audit_memory_vault(
    memories: list[str],
    similarity_threshold: float = 0.72,
) -> dict[str, list]:
    short_indices: list[int] = []
    duplicate_pairs: list[tuple[int, int, str, str]] = []
    tokenized = [tokenize_relevance(m) for m in memories]

    for i, raw in enumerate(memories):
        stripped = (raw or "").strip()
        if len(stripped) < 12 or len(tokenized[i]) <= 1:
            short_indices.append(i)

    for i in range(len(memories)):
        toks_a = tokenized[i]
        if not toks_a:
            continue
        for j in range(i + 1, len(memories)):
            toks_b = tokenized[j]
            if not toks_b:
                continue
            overlap = len(toks_a & toks_b)
            union = len(toks_a | toks_b)
            if union and (overlap / union) >= similarity_threshold:
                duplicate_pairs.append((i, j, memories[i], memories[j]))

    return {
        "short_indices": short_indices,
        "duplicate_pairs": duplicate_pairs,
    }


def prune_duplicate_memories(
    memories: list[str],
    similarity_threshold: float = 0.72,
) -> tuple[list[str], int]:
    report = audit_memory_vault(memories, similarity_threshold=similarity_threshold)
    drop_indices = {j for _, j, _, _ in report["duplicate_pairs"]}
    if not drop_indices:
        return list(memories), 0
    kept = [m for i, m in enumerate(memories) if i not in drop_indices]
    return kept, len(drop_indices)


def prune_short_memories(
    memories: list[str],
    similarity_threshold: float = 0.72,
    min_chars: int = 12,
) -> tuple[list[str], int]:
    report = audit_memory_vault(memories, similarity_threshold=similarity_threshold)
    short_indices = {
        idx
        for idx in report.get("short_indices", [])
        if 0 <= idx < len(memories) and len((memories[idx] or "").strip()) < min_chars
    }
    if not short_indices:
        return list(memories), 0
    kept = [m for i, m in enumerate(memories) if i not in short_indices]
    return kept, len(short_indices)


def build_memory_vault_digest(
    memories: list[str],
    max_memories: int = MAX_MEMORIES,
    similarity_threshold: float = 0.72,
    min_chars: int = 12,
) -> dict:
    report = audit_memory_vault(memories, similarity_threshold=similarity_threshold)
    total = len(memories)
    dup_count = len(report.get("duplicate_pairs", []))
    short_count = sum(
        1
        for idx in report.get("short_indices", [])
        if 0 <= idx < total and len((memories[idx] or "").strip()) < min_chars
    )
    capacity_pct = round((total / max_memories) * 100) if max_memories > 0 else 0

    if total == 0:
        health = "empty"
    elif dup_count == 0 and short_count == 0 and capacity_pct < 85:
        health = "healthy"
    elif dup_count + short_count >= 3 or capacity_pct >= 95:
        health = "needs_trim"
    else:
        health = "review"

    summary = f"{total}/{max_memories} ({capacity_pct}%) • {dup_count} dup • {short_count} short"
    return {
        "total": total,
        "capacity_pct": capacity_pct,
        "duplicate_pairs": dup_count,
        "short_notes": short_count,
        "health": health,
        "summary": summary,
    }


def export_backup_json(memories: list[str], history: list) -> str:
    payload = {
        "version": BACKUP_SCHEMA_VERSION,
        "exported_at": datetime.now().isoformat(),
        "memories": [repair_mojibake(m) for m in memories],
        "history": sanitize_history_entries(history),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def import_backup_json(raw_json: str) -> tuple[list[str], list]:
    data = json.loads(raw_json)
    if not isinstance(data, dict):
        raise ValueError("Backup root must be a JSON object.")
    raw_mems = data.get("memories") or []
    raw_hist = data.get("history") or []
    if not isinstance(raw_mems, list) or not isinstance(raw_hist, list):
        raise ValueError("Backup must contain 'memories' and 'history' lists.")
    clean_mems = [repair_mojibake(str(m)).strip() for m in raw_mems if str(m).strip()][:MAX_MEMORIES]
    clean_hist = sanitize_history_entries(raw_hist)
    save_memories(clean_mems)
    save_history(clean_hist)
    return clean_mems, clean_hist


def format_transcript_markdown(history: list) -> str:
    lines = ["# Dixit Chat Transcript", ""]
    for msg in history or []:
        who = "You" if msg.get("role") == "user" else "Dikshu"
        body = " ".join(repair_mojibake(str(p.get("text", ""))) for p in msg.get("parts", []) if isinstance(p, dict) and "text" in p).strip()
        if body:
            meta = f" ({msg.get('date', '')} {msg.get('timestamp', '')})".strip()
            lines.append(f"**{who}**{meta}: {body}\n")
    return "\n".join(lines).strip()


def save_transcript_markdown_file(history: list) -> str:
    out_path = os.path.join(get_app_storage_dir(), f"dixit_transcript_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(format_transcript_markdown(history) + "\n")
    return out_path


def compute_session_stats(history: list, memories: list[str], starred_count: int = 0) -> dict[str, int]:
    return {
        "user_messages": sum(1 for m in history if m.get("role") == "user"),
        "bot_messages": sum(1 for m in history if m.get("role") != "user"),
        "memory_count": len(memories),
        "starred_count": starred_count,
    }


def new_voice_note_path() -> str:
    return _storage_file(f"dixit_voice_{int(time.time() * 1000)}.wav")


def new_photo_capture_path() -> str:
    return _storage_file(f"dixit_cam_{int(time.time() * 1000)}.jpg")


def new_video_capture_path() -> str:
    return _storage_file(f"dixit_vid_{int(time.time() * 1000)}.mp4")


def new_sight_audio_path() -> str:
    return _storage_file("live_sight.mp3")


def new_live_turn_audio_path() -> str:
    return _storage_file("live_call_turn.mp3")


def prune_orphaned_scene_images(referenced_paths: set[str] | None = None, keep_latest: int = 12) -> int:
    removed = 0
    try:
        storage_dir = get_app_storage_dir()
        keep_set = {os.path.abspath(p) for p in (referenced_paths or set()) if p}
        scenes = [
            os.path.join(storage_dir, fname)
            for fname in os.listdir(storage_dir)
            if fname.startswith("dixit_scene_") and fname.endswith(".png")
        ]
        scenes.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        for idx, path in enumerate(scenes):
            if idx < max(0, keep_latest) or os.path.abspath(path) in keep_set:
                continue
            try:
                os.remove(path)
                removed += 1
            except OSError:
                pass
    except Exception:
        pass
    return removed


def cleanup_voice_recordings(
    referenced_paths: set[str] | list[str] | None = None,
    include_scenes: bool = False,
) -> int:
    removed = 0
    try:
        storage_dir = get_app_storage_dir()
        keep_set = {os.path.abspath(p) for p in (referenced_paths or ()) if p}
        for fname in os.listdir(storage_dir):
            full_path = os.path.join(storage_dir, fname)
            if os.path.abspath(full_path) in keep_set:
                continue
            is_voice = fname.startswith("dixit_voice_") and fname.endswith(".wav")
            is_live_audio = (fname.startswith("live_call_turn_") and fname.endswith(".mp3")) or fname in (
                "live_sight.mp3",
                "live_call_turn.mp3",
            )
            is_scene = include_scenes and fname.startswith("dixit_scene_") and fname.endswith(".png")
            if is_voice or is_live_audio or is_scene:
                try:
                    os.remove(full_path)
                    removed += 1
                except OSError:
                    pass
    except Exception:
        pass
    return removed


def save_live_call_digest(summary: str, turns: int) -> None:
    _atomic_write_json(
        _storage_file("dixit_live_call_last.json"),
        {"summary": str(summary), "turns": int(turns), "updated_at": datetime.now().isoformat()},
    )


def load_live_call_digest() -> dict:
    path = _storage_file("dixit_live_call_last.json")
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def summarize_memory_tags(memories: list[str], default_tag: str = "general") -> dict[str, int]:
    counts: dict[str, int] = {}
    for raw in memories or []:
        text = repair_mojibake(str(raw or "")).strip()
        if not text:
            continue
        tag = default_tag
        if text.startswith("[") and "]" in text:
            candidate = text[1 : text.index("]")].strip().lower()
            if candidate:
                tag = candidate
        counts[tag] = counts.get(tag, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


# === STORAGE SECTION 5: RANDOM CHECK-IN COOLDOWN, SNOOZE & FOCUS MODE STATE ===
def load_last_checkin_ts() -> float:
    path = _storage_file("dixit_checkin.json")
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                return float(json.load(fh).get("last_ts", 0.0))
    except Exception:
        pass
    return 0.0


def save_last_checkin_ts(ts_epoch: float) -> None:
    _atomic_write_json(_storage_file("dixit_checkin.json"), {"last_ts": float(ts_epoch)})


def snooze_checkins_for(hours: float) -> float:
    until_ts = time.time() + max(0.0, float(hours)) * 3600.0
    _atomic_write_json(_storage_file("dixit_snooze.json"), {"snooze_until": until_ts})
    return until_ts


def is_checkins_snoozed(now_epoch: float | None = None) -> bool:
    now = time.time() if now_epoch is None else float(now_epoch)
    path = _storage_file("dixit_snooze.json")
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                return now < float(json.load(fh).get("snooze_until", 0.0))
    except Exception:
        pass
    return False


def load_quiet_mode() -> bool:
    path = _storage_file("dixit_settings.json")
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                return bool(json.load(fh).get("quiet_mode", False))
    except Exception:
        pass
    return False


def save_quiet_mode(enabled: bool) -> None:
    _atomic_write_json(_storage_file("dixit_settings.json"), {"quiet_mode": bool(enabled)})


# === STORAGE SECTION 6: DELETED-MESSAGE RECALL ARCHIVE ===
def load_archived_messages() -> list[dict]:
    path = _storage_file("dixit_archived_memory.json")
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, list):
                return [d for d in data if isinstance(d, dict) and str(d.get("text", "")).strip()]
    except Exception:
        pass
    return []


def save_archived_messages(entries: list[dict]) -> None:
    clean = [
        {
            "role": str(d.get("role", "user")),
            "text": format_memory_snippet(str(d.get("text", "")), limit=240),
            "timestamp": str(d.get("timestamp", "")),
            "date": str(d.get("date", "")),
            "archived_at": str(d.get("archived_at", datetime.now().isoformat())),
        }
        for d in (entries or [])
        if isinstance(d, dict) and str(d.get("text", "")).strip()
    ][-MAX_ARCHIVED_RECALL:]
    _atomic_write_json(_storage_file("dixit_archived_memory.json"), clean)


def archive_deleted_messages(removed_entries: list[dict]) -> list[dict]:
    existing = load_archived_messages()
    now_iso = datetime.now().isoformat()
    for msg in removed_entries or []:
        if not isinstance(msg, dict):
            continue
        body = " ".join(repair_mojibake(str(p.get("text", ""))) for p in msg.get("parts", []) if isinstance(p, dict) and "text" in p).strip()
        if not body or body.startswith("Arey yaar, network hang ho gaya"):
            continue
        existing.append({
            "role": str(msg.get("role", "user")),
            "text": format_memory_snippet(body, limit=240),
            "timestamp": str(msg.get("timestamp", "")),
            "date": str(msg.get("date", "")),
            "archived_at": now_iso,
        })
    trimmed = existing[-MAX_ARCHIVED_RECALL:]
    save_archived_messages(trimmed)
    return trimmed


def list_archived_previews(limit: int = 20) -> list[dict[str, str]]:
    entries = load_archived_messages()
    sliced = entries[-max(1, int(limit)) :] if entries else []
    return [
        {
            "role": str(item.get("role", "user")),
            "text": str(item.get("text", "")),
            "date": str(item.get("date", "")),
            "timestamp": str(item.get("timestamp", "")),
        }
        for item in reversed(sliced)
    ]


def forget_archived_message(index_from_newest: int) -> list[dict]:
    entries = load_archived_messages()
    if not entries:
        return []
    rev = list(reversed(entries))
    if not (0 <= index_from_newest < len(rev)):
        return entries
    rev.pop(index_from_newest)
    updated = list(reversed(rev))
    save_archived_messages(updated)
    return updated


def restore_archived_message(index_from_newest: int) -> tuple[dict | None, list[dict]]:
    entries = load_archived_messages()
    if not entries:
        return None, []
    rev = list(reversed(entries))
    if not (0 <= index_from_newest < len(rev)):
        return None, entries
    picked = rev.pop(index_from_newest)
    remaining = list(reversed(rev))
    save_archived_messages(remaining)
    restored_msg = {
        "role": str(picked.get("role", "user")),
        "parts": [{"text": repair_mojibake(str(picked.get("text", "")))}],
        "timestamp": str(picked.get("timestamp", "")),
        "date": str(picked.get("date", "")),
    }
    return restored_msg, remaining