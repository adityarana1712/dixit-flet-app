# media.py
# === MEDIA SECTION 1: CONSTANTS & SIZE/TYPE GUARDRAILS ===
import base64
import io
import math
import mimetypes
import os
import random
import re
import time

import requests

from persona import infer_mood_palette, tokenize_relevance

SUPPORTED_DOC_EXTENSIONS = [
    "pdf", "txt", "md", "csv", "json", "py", "log", "yaml", "yml", "xml", "docx",
]
SUPPORTED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
SUPPORTED_AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".aac", ".ogg"}
SUPPORTED_VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".3gp"}

MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_DOC_BYTES = 8 * 1024 * 1024
MAX_AUDIO_BYTES = 10 * 1024 * 1024
MAX_VIDEO_BYTES = 20 * 1024 * 1024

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
    elif kind == "video":
        if ext and ext not in SUPPORTED_VIDEO_EXTS:
            return False, f"`{name}` unsupported video format hai ({ext})."
        if size > MAX_VIDEO_BYTES:
            return False, f"`{name}` ({format_file_size(path)}) 20 MB video limit se badi hai."
    return True, None


# === MEDIA SECTION 2: ENCODING, DOCUMENT EXTRACTION & MOOD SCENE GENERATION ===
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
            ".wav": "audio/wav", ".mp3": "audio/mp3", ".m4a": "audio/mp4",
            ".aac": "audio/aac", ".ogg": "audio/ogg",
        }
        mime_type = mime_map.get(ext, "audio/wav")
    with open(path, "rb") as fh:
        raw_bytes = fh.read()
    return mime_type, base64.b64encode(raw_bytes).decode("ascii")


def encode_video_file(path: str) -> tuple[str, str]:
    ok, err = validate_attachment_guardrails(path, "video")
    if not ok:
        raise ValueError(err or "Invalid video attachment")
    mime_type, _ = mimetypes.guess_type(path)
    if not mime_type:
        ext = os.path.splitext(path.lower())[1]
        mime_map = {
            ".mp4": "video/mp4",
            ".mov": "video/quicktime",
            ".webm": "video/webm",
            ".mkv": "video/x-matroska",
            ".3gp": "video/3gpp",
        }
        mime_type = mime_map.get(ext, "video/mp4")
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
                pages = [
                    f"[Page {i}]\n{(p.extract_text() or '').strip()}"
                    for i, p in enumerate(reader.pages[:20], 1)
                    if (p.extract_text() or "").strip()
                ]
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


def _render_procedural_landscape(
    out_path: str,
    prompt_text: str,
    palette: dict,
) -> tuple[str | None, str]:
    try:
        from PIL import Image, ImageDraw, ImageFilter  # type: ignore

        w, h = 1280, 720
        seed = abs(hash((prompt_text.strip().lower(), palette["mood"]))) % (2**32)
        rng = random.Random(seed)

        lowered = (prompt_text or "").lower()
        is_courthouse = any(k in lowered for k in ("high court", "courthouse", "court"))

        if is_courthouse:
            sky_top, sky_mid, horizon = (18, 26, 42), (48, 64, 88), (186, 168, 128)
            sun_pos, sun_col = (int(w * 0.5), int(h * 0.36)), (242, 224, 178)
            ridges = [
                (0.62, (32, 42, 58), 0.004, 18),
                (0.74, (16, 22, 32), 0.008, 10),
            ]
        elif any(k in lowered for k in ("sunrise", "morning", "sunset", "golden")):
            sky_top, sky_mid, horizon = (24, 38, 78), (214, 112, 76), (253, 206, 128)
            sun_pos, sun_col = (int(w * 0.68), int(h * 0.46)), (255, 238, 196)
            ridges = [
                (0.56, (58, 52, 82), 0.0045, 36),
                (0.65, (36, 38, 62), 0.0070, 28),
                (0.76, (20, 24, 40), 0.0110, 22),
            ]
        elif palette["mood"] == "noir-detective":
            sky_top, sky_mid, horizon = (10, 14, 24), (28, 36, 52), (96, 72, 34)
            sun_pos, sun_col = (int(w * 0.28), int(h * 0.34)), (245, 178, 66)
            ridges = [
                (0.58, (20, 25, 36), 0.005, 24),
                (0.70, (13, 17, 26), 0.009, 18),
                (0.82, (8, 10, 16), 0.014, 14),
            ]
        else:
            c0, c1 = palette["colors"]
            sky_top = tuple(max(0, int(v * 0.65)) for v in c0)
            sky_mid = c1
            horizon = tuple(min(255, int(v * 1.35 + 35)) for v in palette["accent"])
            sun_pos, sun_col = (int(w * 0.72), int(h * 0.42)), tuple(
                min(255, int(v * 1.15 + 40)) for v in palette["accent"]
            )
            ridges = [
                (0.57, tuple(max(0, int(v * 0.6)) for v in c1), 0.005, 34),
                (0.68, tuple(max(0, int(v * 0.45)) for v in c0), 0.0085, 26),
                (0.80, (10, 16, 24), 0.013, 18),
            ]

        img = Image.new("RGB", (w, h), sky_top)
        draw = ImageDraw.Draw(img)

        for y in range(h):
            t = y / float(max(1, h - 1))
            if t < 0.62:
                k = t / 0.62
                col = tuple(int(sky_top[i] + (sky_mid[i] - sky_top[i]) * k) for i in range(3))
            else:
                k = (t - 0.62) / 0.38
                col = tuple(int(sky_mid[i] + (horizon[i] - sky_mid[i]) * k) for i in range(3))
            draw.line([(0, y), (w, y)], fill=col)

        glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        gdraw = ImageDraw.Draw(glow)
        sx, sy = sun_pos
        gdraw.ellipse([sx - 210, sy - 210, sx + 210, sy + 210], fill=(*sun_col, 70))
        gdraw.ellipse([sx - 72, sy - 72, sx + 72, sy + 72], fill=(*sun_col, 220))
        glow = glow.filter(ImageFilter.GaussianBlur(radius=55))
        img = Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")
        draw = ImageDraw.Draw(img)

        for base_ratio, col, freq, amp in ridges:
            phase = rng.uniform(0, math.tau)
            pts = [(0, h)]
            for x in range(0, w + 16, 16):
                elev = (
                    math.sin(x * freq + phase) * amp
                    + math.cos(x * freq * 2.1 - phase * 0.5) * (amp * 0.45)
                )
                pts.append((x, int(h * base_ratio - elev)))
            pts.extend([(w, h), (0, h)])
            draw.polygon(pts, fill=col)

            mist = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            mdraw = ImageDraw.Draw(mist)
            my = int(h * base_ratio)
            mdraw.rectangle([0, my - 14, w, my + 26], fill=(*horizon, 34))
            mist = mist.filter(ImageFilter.GaussianBlur(radius=22))
            img = Image.alpha_composite(img.convert("RGBA"), mist).convert("RGB")
            draw = ImageDraw.Draw(img)

        if is_courthouse:
            base_y = int(h * 0.68)
            draw.rectangle([w // 2 - 220, base_y - 18, w // 2 + 220, base_y + 90], fill=(15, 20, 30))
            draw.polygon(
                [(w // 2 - 245, base_y - 18), (w // 2, base_y - 68), (w // 2 + 245, base_y - 18)],
                fill=(15, 20, 30),
            )
            for cx in range(w // 2 - 190, w // 2 + 195, 48):
                draw.rectangle([cx, base_y - 14, cx + 14, base_y + 86], fill=(26, 34, 48))

        grain = Image.effect_noise((w, h), 18).convert("L")
        grain_rgba = Image.merge("RGBA", (grain, grain, grain, grain.point(lambda p: int(p * 0.08))))
        img = Image.alpha_composite(img.convert("RGBA"), grain_rgba).convert("RGB")

        img.save(out_path, format="PNG", optimize=True)
        mood_label = "courtroom-dusk" if is_courthouse else palette["mood"]
        return out_path, f"Mood: {mood_label} (Atmospheric Scene)"
    except Exception as ex:
        return None, f"Scene generate nahi ho paya: {ex}"


def generate_mood_scene_image(
    prompt_text: str,
    storage_dir: str,
    api_key: str = "",
    lens_key: str = "Normal",
    cid_mode: bool = False,
) -> tuple[str | None, str]:
    palette = infer_mood_palette(prompt_text, lens_key=lens_key, cid_mode=cid_mode)
    full_prompt = (
        f"photorealistic {prompt_text.strip()}, {palette['style_hint']}, "
        "35mm lens, natural color grading"
    )
    os.makedirs(storage_dir, exist_ok=True)
    out_path = os.path.join(storage_dir, f"dixit_scene_{int(time.time() * 1000)}.png")

    if api_key:
        try:
            url = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                "imagen-3.0-generate-002:predict"
            )
            res = requests.post(
                url,
                headers={"Content-Type": "application/json", "X-goog-api-key": api_key},
                json={
                    "instances": [{"prompt": full_prompt}],
                    "parameters": {"sampleCount": 1, "aspectRatio": "16:9"},
                },
                timeout=25,
            )
            if res.ok:
                preds = (res.json() or {}).get("predictions") or []
                b64 = preds[0].get("bytesBase64Encoded") if preds else None
                if b64:
                    with open(out_path, "wb") as fh:
                        fh.write(base64.b64decode(b64))
                    return out_path, f"Mood: {palette['mood']} (Gemini Imagen)"
        except Exception:
            pass

    hf_token = (os.getenv("HF_TOKEN") or "").strip()
    if hf_token:
        try:
            hf_url = (
                "https://router.huggingface.co/hf-inference/models/"
                "black-forest-labs/FLUX.1-schnell"
            )
            res = requests.post(
                hf_url,
                headers={"Authorization": f"Bearer {hf_token}"},
                json={"inputs": full_prompt},
                timeout=35,
            )
            if res.ok and res.content:
                with open(out_path, "wb") as fh:
                    fh.write(res.content)
                return out_path, f"Mood: {palette['mood']} (FLUX.1-schnell)"
        except Exception:
            pass

    return _render_procedural_landscape(out_path, prompt_text, palette)


def encode_sight_frame_bytes(raw_bytes: bytes, max_dim: int = 800, quality: int = 72) -> tuple[str, str]:
    """Compresses a raw camera frame in memory for fast Live Sight polling."""
    if not raw_bytes:
        raise ValueError("Empty camera frame")
    try:
        from PIL import Image  # type: ignore

        with Image.open(io.BytesIO(raw_bytes)) as img:
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            w, h = img.size
            if max(w, h) > max_dim:
                scale = max_dim / float(max(w, h))
                img = img.resize((int(w * scale), int(h * scale)))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality)
            return "image/jpeg", base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return "image/jpeg", base64.b64encode(raw_bytes).decode("ascii")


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


async def synthesize_hinglish_mp3(
    text: str,
    out_path: str,
    voice: str = "hi-IN-MadhurNeural",
    rate: str = "+5%",
) -> str:
    """Generates a free neural Hindi/Hinglish MP3 via edge-tts and overwrites out_path."""
    clean = re.sub(r"(?im)^memory:\s*.*$", "", (text or "")).strip()
    if not clean:
        return ""
    try:
        import edge_tts  # type: ignore
    except Exception:
        return ""

    parent = os.path.dirname(out_path) or "."
    os.makedirs(parent, exist_ok=True)
    try:
        communicate = edge_tts.Communicate(clean, voice=voice, rate=rate)
        await communicate.save(out_path)
    except Exception:
        try:
            if os.path.exists(out_path) and os.path.getsize(out_path) == 0:
                os.remove(out_path)
        except OSError:
            pass
        return ""
    return out_path if (os.path.exists(out_path) and os.path.getsize(out_path) > 0) else ""


def build_call_health_summary(
    turns_completed: int,
    retained_recordings: int,
    retention_limit: int = 7,
    last_tts_ok: bool | None = None,
) -> str:
    tts_label = "TTS OK" if last_tts_ok is True else ("TTS fallback" if last_tts_ok is False else "TTS idle")
    return f"Turns {turns_completed} • Slot {min(retained_recordings, retention_limit)}/{retention_limit} • {tts_label}"