import json
import os
import time
from datetime import datetime

import requests

from persona import MAX_MEMORIES

_SESSION: requests.Session | None = None

MEMORY_TRIGGER_PHRASES = (
    "i like",
    "i love",
    "i hate",
    "i prefer",
    "i am ",
    "i'm ",
    "my goal",
    "my plan",
    "remember ",
    "mera ",
    "meri ",
    "mujhe ",
    "main ",
    "mai ",
)


def get_app_storage_dir() -> str:
    base = os.getenv("FLET_APP_STORAGE_DATA")
    if base:
        os.makedirs(base, exist_ok=True)
        return base
    return os.getcwd()


def _storage_file(filename: str) -> str:
    return os.path.join(get_app_storage_dir(), filename)


def get_session() -> requests.Session:
    global _SESSION
    if _SESSION is None:
        _SESSION = requests.Session()
    return _SESSION


def reset_session() -> requests.Session:
    global _SESSION
    if _SESSION is not None:
        try:
            _SESSION.close()
        except Exception:
            pass
    _SESSION = requests.Session()
    return _SESSION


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


def detect_memory_suggestion(user_text: str) -> str | None:
    txt = (user_text or "").strip()
    if len(txt) < 10 or len(txt) > 220:
        return None
    lowered = txt.lower()
    if any(phrase in lowered for phrase in MEMORY_TRIGGER_PHRASES):
        return format_memory_snippet(txt, limit=130)
    return None


def load_saved_device_key() -> str:
    path = _storage_file("dixit_api_key.json")
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            return str(data.get("api_key", "")).strip()
    except Exception:
        pass
    return ""


def save_device_key(api_key: str) -> None:
    path = _storage_file("dixit_api_key.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"api_key": (api_key or "").strip()}, fh, ensure_ascii=False, indent=2)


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

    for cfg_path in (
        os.path.join("src", "assets", "config.json"),
        os.path.join("assets", "config.json"),
    ):
        if os.path.exists(cfg_path):
            try:
                with open(cfg_path, "r", encoding="utf-8") as fh:
                    cfg = json.load(fh)
                val = str(cfg.get("GEMINI_API_KEY", "")).strip()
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
    path = _storage_file("dixit_chat_history.json")
    serializable = []
    for msg in sanitize_history_entries(history):
        text_only_parts = [p for p in msg.get("parts", []) if "text" in p]
        if not text_only_parts:
            text_only_parts = [{"text": "[Media attachment]"}]
        item = {
            "role": msg.get("role", "user"),
            "parts": text_only_parts,
        }
        if msg.get("timestamp"):
            item["timestamp"] = msg["timestamp"]
        if msg.get("date"):
            item["date"] = msg["date"]
        serializable.append(item)

    with open(path, "w", encoding="utf-8") as fh:
        json.dump(serializable, fh, ensure_ascii=False, indent=2)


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
    path = _storage_file("dixit_memory.json")
    cleaned = [repair_mojibake(str(m)).strip() for m in memories if str(m).strip()][:MAX_MEMORIES]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(cleaned, fh, ensure_ascii=False, indent=2)


def export_backup_json(memories: list[str], history: list) -> str:
    payload = {
        "version": 12,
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
        ts = msg.get("timestamp", "")
        dt = msg.get("date", "")
        body = " ".join(
            repair_mojibake(str(p.get("text", "")))
            for p in msg.get("parts", [])
            if isinstance(p, dict) and "text" in p
        ).strip()
        if body:
            meta = f" ({dt} {ts})".strip()
            lines.append(f"**{who}**{meta}: {body}")
            lines.append("")
    return "\n".join(lines).strip()


def save_transcript_markdown_file(history: list) -> str:
    storage_dir = get_app_storage_dir()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = os.path.join(storage_dir, f"dixit_transcript_{stamp}.md")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(format_transcript_markdown(history) + "\n")
    return out_path


def compute_session_stats(history: list, memories: list[str]) -> dict[str, int]:
    user_msgs = sum(1 for m in history if m.get("role") == "user")
    bot_msgs = sum(1 for m in history if m.get("role") != "user")
    return {
        "user_messages": user_msgs,
        "bot_messages": bot_msgs,
        "memory_count": len(memories),
    }


def new_voice_note_path() -> str:
    stamp = int(time.time() * 1000)
    return _storage_file(f"dixit_voice_{stamp}.wav")


def cleanup_voice_recordings() -> None:
    try:
        storage_dir = get_app_storage_dir()
        for fname in os.listdir(storage_dir):
            if fname.startswith("dixit_voice_") and fname.endswith(".wav"):
                try:
                    os.remove(os.path.join(storage_dir, fname))
                except OSError:
                    pass
    except Exception:
        pass