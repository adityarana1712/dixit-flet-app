# === MEDIA SECTION 1: CONSTANTS & SIZE/TYPE GUARDRAILS ===
import base64
import io
import mimetypes
import os

from persona import tokenize_relevance

SUPPORTED_DOC_EXTENSIONS = [
    "pdf",
    "txt",
    "md",
    "csv",
    "json",
    "py",
    "log",
    "yaml",
    "yml",
    "xml",
    "docx",
]

SUPPORTED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
SUPPORTED_AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".aac", ".ogg"}

MAX_IMAGE_BYTES = 12 * 1024 * 1024   # 12 MB raw before resize
MAX_DOC_BYTES = 8 * 1024 * 1024      # 8 MB
MAX_AUDIO_BYTES = 10 * 1024 * 1024   # 10 MB

MAX_CONTEXT_MESSAGES = 12
MAX_CONTEXT_CHARS = 14000
INLINE_MEDIA_WEIGHT_CHARS = 2400


def format_file_size(path: str | None) -> str:
    if not path or not os.path.exists(path):
        return ""
    size = os.path.getsize(path)
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def validate_attachment_guardrails(path: str, kind: str) -> tuple[bool, str | None]:
    """Checks file existence, type/extension, and size limits before encoding."""
    if not path or not os.path.exists(path):
        return False, "File path exist nahi karta bhai."

    name = os.path.basename(path)
    ext = os.path.splitext(name.lower())[1]
    try:
        size = os.path.getsize(path)
    except OSError as ex:
        return False, f"`{name}` ka size check nahi ho paya: {ex}"

    if size <= 0:
        return False, f"`{name}` empty file hai (0 bytes)."

    if kind == "image":
        if ext and ext not in SUPPORTED_IMAGE_EXTS:
            return False, f"`{name}` unsupported image format hai ({ext})."
        if size > MAX_IMAGE_BYTES:
            return False, f"`{name}` ({format_file_size(path)}) 12 MB limit se badi hai."
    elif kind == "doc":
        allowed = {f".{e}" for e in SUPPORTED_DOC_EXTENSIONS}
        if ext not in allowed:
            return False, f"`{name}` unsupported document type hai ({ext or 'unknown'})."
        if size > MAX_DOC_BYTES:
            return False, f"`{name}` ({format_file_size(path)}) 8 MB document limit se badi hai."
    elif kind == "audio":
        if ext and ext not in SUPPORTED_AUDIO_EXTS:
            return False, f"`{name}` unsupported audio format hai ({ext})."
        if size > MAX_AUDIO_BYTES:
            return False, f"`{name}` ({format_file_size(path)}) 10 MB voice note limit se badi hai."

    return True, None


# === MEDIA SECTION 2: ENCODING & DOCUMENT EXTRACTION ===
def encode_image_file(path: str, max_dim: int = 1280) -> tuple[str, str]:
    ok, err = validate_attachment_guardrails(path, "image")
    if not ok:
        raise ValueError(err or "Invalid image attachment")

    mime_type, _ = mimetypes.guess_type(path)
    mime_type = mime_type or "image/jpeg"

    try:
        from PIL import Image  # type: ignore

        with Image.open(path) as img:
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            w, h = img.size
            if max(w, h) > max_dim:
                scale = max_dim / float(max(w, h))
                img = img.resize((int(w * scale), int(h * scale)))
            buf = io.BytesIO()
            fmt = "PNG" if mime_type == "image/png" else "JPEG"
            if fmt == "JPEG" and img.mode == "RGBA":
                img = img.convert("RGB")
            img.save(buf, format=fmt, quality=85)
            raw_bytes = buf.getvalue()
            out_mime = "image/png" if fmt == "PNG" else "image/jpeg"
            return out_mime, base64.b64encode(raw_bytes).decode("ascii")
    except Exception:
        with open(path, "rb") as fh:
            raw_bytes = fh.read()
        return mime_type, base64.b64encode(raw_bytes).decode("ascii")


def encode_audio_file(path: str) -> tuple[str, str]:
    ok, err = validate_attachment_guardrails(path, "audio")
    if not ok:
        raise ValueError(err or "Invalid audio attachment")

    mime_type, _ = mimetypes.guess_type(path)
    if not mime_type:
        ext = os.path.splitext(path.lower())[1]
        mime_map = {
            ".wav": "audio/wav",
            ".mp3": "audio/mp3",
            ".m4a": "audio/mp4",
            ".aac": "audio/aac",
            ".ogg": "audio/ogg",
        }
        mime_type = mime_map.get(ext, "audio/wav")

    with open(path, "rb") as fh:
        raw_bytes = fh.read()
    return mime_type, base64.b64encode(raw_bytes).decode("ascii")


def build_document_gemini_parts(path: str, max_chars: int = 12000) -> tuple[list[dict] | None, str | None]:
    ok, err = validate_attachment_guardrails(path, "doc")
    if not ok:
        return None, err or "Invalid document attachment"

    name = os.path.basename(path)
    ext = os.path.splitext(name.lower())[1]

    try:
        if ext == ".pdf":
            try:
                from pypdf import PdfReader  # type: ignore

                reader = PdfReader(path)
                pages = []
                for idx, page in enumerate(reader.pages[:20], start=1):
                    txt = (page.extract_text() or "").strip()
                    if txt:
                        pages.append(f"[Page {idx}]\n{txt}")
                extracted = "\n\n".join(pages).strip()
                if extracted:
                    return [{"text": f"[Document: {name}]\n{extracted[:max_chars]}"}], None
            except ImportError:
                pass

            with open(path, "rb") as fh:
                b64 = base64.b64encode(fh.read()).decode("ascii")
            return [{"inline_data": {"mime_type": "application/pdf", "data": b64}}], None

        if ext == ".docx":
            try:
                import docx  # type: ignore

                doc = docx.Document(path)
                paras = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
                extracted = "\n\n".join(paras).strip()
                if not extracted:
                    return None, f"`{name}` empty DOCX lag rahi hai bhai."
                return [{"text": f"[Document: {name}]\n{extracted[:max_chars]}"}], None
            except ImportError:
                return None, "python-docx installed nahi hai is device par."

        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            content = fh.read(max_chars).strip()
        if not content:
            return None, f"`{name}` empty file hai bhai!"
        return [{"text": f"[Document: {name}]\n{content}"}], None
    except Exception as ex:
        return None, f"`{name}` read karne mein error aaya: {ex}"


# === MEDIA SECTION 3: SMART CONTEXT BUDGETING ===
def estimate_message_weight(msg: dict, media_weight: int = INLINE_MEDIA_WEIGHT_CHARS) -> int:
    weight = 0
    for part in msg.get("parts", []):
        if not isinstance(part, dict):
            continue
        if "text" in part:
            weight += len(str(part.get("text", "")))
        elif "inline_data" in part:
            weight += media_weight
    return max(weight, 60)


def build_smart_context(
    history: list[dict],
    current_query: str = "",
    max_messages: int = MAX_CONTEXT_MESSAGES,
    max_chars: int = MAX_CONTEXT_CHARS,
    media_weight: int = INLINE_MEDIA_WEIGHT_CHARS,
) -> list[dict]:
    """Selects recent turns within a character budget while pulling up to 3 keyword-relevant older turns."""
    if not history:
        return []

    q_tokens = tokenize_relevance(current_query)
    recent_slice = history[-max_messages:]
    older_slice = history[:-max_messages] if len(history) > max_messages else []

    picked_older: list[dict] = []
    if q_tokens and older_slice:
        scored_older: list[tuple[int, int, dict]] = []
        for idx, msg in enumerate(older_slice):
            txt = " ".join(
                str(p.get("text", ""))
                for p in msg.get("parts", [])
                if isinstance(p, dict) and "text" in p
            )
            overlap = len(q_tokens & tokenize_relevance(txt))
            if overlap >= 2:
                scored_older.append((overlap, idx, msg))
        scored_older.sort(key=lambda item: (item[0], item[1]), reverse=True)
        chosen = [item[2] for item in scored_older[:3]]
        chosen.sort(key=lambda m: history.index(m) if m in history else 0)
        picked_older = chosen

    candidates = [*picked_older, *recent_slice]
    selected_rev: list[dict] = []
    used_chars = 0

    for msg in reversed(candidates):
        w = estimate_message_weight(msg, media_weight=media_weight)
        if selected_rev and (used_chars + w) > max_chars:
            break
        selected_rev.append({"role": msg.get("role", "user"), "parts": list(msg.get("parts", []))})
        used_chars += w

    selected_rev.reverse()
    return selected_rev