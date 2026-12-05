import base64
import io
import mimetypes
import os

TEXT_DOC_EXTENSIONS = {
    ".txt",
    ".md",
    ".csv",
    ".json",
    ".py",
    ".log",
    ".yaml",
    ".yml",
    ".xml",
}
SUPPORTED_DOC_EXTENSIONS = sorted(
    [ext.lstrip(".") for ext in (TEXT_DOC_EXTENSIONS | {".pdf", ".docx"})]
)
MAX_TEXT_CHARS = 18000
MAX_IMAGE_SIDE = 1280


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


def encode_audio_file(file_path: str) -> tuple[str, str]:
    ext = os.path.splitext(file_path)[1].lower()
    mime_map = {
        ".wav": "audio/wav",
        ".mp3": "audio/mp3",
        ".m4a": "audio/mp4",
        ".aac": "audio/aac",
        ".ogg": "audio/ogg",
    }
    mime_type = (
        mime_map.get(ext) or mimetypes.guess_type(file_path)[0] or "audio/wav"
    )
    with open(file_path, "rb") as f:
        b64_data = base64.b64encode(f.read()).decode("utf-8")
    return mime_type, b64_data


def build_document_gemini_parts(
    file_path: str,
) -> tuple[list[dict] | None, str | None]:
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

    return (
        None,
        f"`{ext}` format abhi supported nahi hai bhai. PDF, TXT, MD, CSV, JSON, PY, ya DOCX bhej.",
    )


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