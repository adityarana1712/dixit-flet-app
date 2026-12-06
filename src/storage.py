import datetime
import json
import os
import threading
import requests

from persona import MAX_MEMORIES

STORAGE_DIR = os.getenv("FLET_APP_STORAGE_DATA") or os.path.dirname(
    os.path.abspath(__file__)
)
HISTORY_FILE = os.path.join(STORAGE_DIR, "dixit_chat_history.json")
LOCAL_KEY_FILE = os.path.join(STORAGE_DIR, "dixit_api_key.json")
MEMORY_FILE = os.path.join(STORAGE_DIR, "dixit_memory.json")

_session_lock = threading.Lock()
_session = requests.Session()


def get_session() -> requests.Session:
    with _session_lock:
        return _session


def reset_session() -> requests.Session:
    global _session
    with _session_lock:
        try:
            _session.close()
        except Exception:
            pass
        _session = requests.Session()
        return _session


def new_voice_note_path() -> str:
    os.makedirs(STORAGE_DIR, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    return os.path.join(STORAGE_DIR, f"dixit_voice_{stamp}.wav")


def format_memory_snippet(raw_text: str, limit: int = 140) -> str:
    collapsed = " ".join((raw_text or "").split()).strip()
    if len(collapsed) <= limit:
        return collapsed
    cut = collapsed[:limit].rsplit(" ", 1)[0].strip()
    return (cut or collapsed[:limit]).rstrip(".,;:") + "..."


def load_saved_device_key() -> str:
    if os.path.exists(LOCAL_KEY_FILE):
        try:
            with open(LOCAL_KEY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return (data.get("GEMINI_API_KEY") or "").strip()
        except Exception:
            pass
    return ""


def save_device_key(key: str):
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
    saved_key = load_saved_device_key()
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


def load_memories() -> list[str]:
    if os.path.exists(MEMORY_FILE):
        try:
            with open(MEMORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return [str(m).strip() for m in data if str(m).strip()][
                        :MAX_MEMORIES
                    ]
        except Exception:
            pass
    return []


def save_memories(memories: list[str]):
    try:
        os.makedirs(STORAGE_DIR, exist_ok=True)
        with open(MEMORY_FILE, "w", encoding="utf-8") as f:
            json.dump(list(memories[:MAX_MEMORIES]), f, ensure_ascii=False, indent=2)
    except Exception:
        pass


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
        text_items: list[str] = []
        image_count = 0
        audio_count = 0
        doc_names: list[str] = []

        for part in msg.get("parts", []):
            if not isinstance(part, dict):
                continue
            if "text" in part:
                txt = str(part["text"])
                if txt.startswith("[Attached Document: "):
                    first_line = txt.splitlines()[0]
                    doc_names.append(first_line.strip("[]"))
                else:
                    text_items.append(txt)
            elif "inline_data" in part and isinstance(part["inline_data"], dict):
                mime = part["inline_data"].get("mime_type", "")
                if mime.startswith("image/"):
                    image_count += 1
                elif mime.startswith("audio/"):
                    audio_count += 1
                elif mime == "application/pdf":
                    doc_names.append("Attached Document: PDF")

        prefix_tags: list[str] = []
        if image_count == 1:
            prefix_tags.append("[Photo]")
        elif image_count > 1:
            prefix_tags.append(f"[{image_count} Photos]")
        if audio_count == 1:
            prefix_tags.append("[Voice Note]")
        elif audio_count > 1:
            prefix_tags.append(f"[{audio_count} Voice Notes]")
        for d in doc_names:
            prefix_tags.append(f"[{d}]")

        clean_parts: list[dict] = []
        if prefix_tags and not text_items:
            clean_parts.append({"text": " ".join(prefix_tags)})
        elif prefix_tags and text_items:
            clean_parts.append({"text": f"{' '.join(prefix_tags)} {text_items[0]}"})
            for extra_txt in text_items[1:]:
                clean_parts.append({"text": extra_txt})
        else:
            for txt in text_items:
                clean_parts.append({"text": txt})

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


def export_backup_json(memories: list[str], history: list) -> str:
    payload = {
        "app": "Dixit",
        "version": 7,
        "exported_at": datetime.datetime.now().isoformat(),
        "memories": list(memories[:MAX_MEMORIES]),
        "history": load_history() if not history else history,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def import_backup_json(raw_json: str) -> tuple[list[str], list]:
    data = json.loads(raw_json)
    if not isinstance(data, dict):
        raise ValueError("Invalid backup format")
    raw_mems = data.get("memories", [])
    raw_hist = data.get("history", [])
    if not isinstance(raw_mems, list) or not isinstance(raw_hist, list):
        raise ValueError("Backup missing memories or history list")
    cleaned_mems = [str(m).strip() for m in raw_mems if str(m).strip()][:MAX_MEMORIES]
    save_memories(cleaned_mems)
    save_history(raw_hist)
    return cleaned_mems, load_history()