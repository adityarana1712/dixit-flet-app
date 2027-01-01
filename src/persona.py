# persona.py
# === PERSONA SECTION 1: CONSTANTS, LENSES & PER-LENS TUNING ===
import random
import re
from datetime import date, datetime

APP_VERSION = "20.5.0"
BACKUP_SCHEMA_VERSION = 21

BIRTH_DATE = date(1999, 2, 25)
MAX_MEMORIES = 20
MEMORY_TAGS = ("exam", "prep", "routine", "general", "sight")

EXIT_COMMANDS = (
    "exit",
    "quit",
    "bye",
    "goodbye",
    "end call",
    "stop call",
    "band kar",
    "bas kar",
)

STARTER_GREETING = (
    "Aur Ashu! Kya scene hai bhai? Koi photo judge karwani hai, "
    "document dikhana hai, ya kisi cheez pe overthinking chal rahi hai?"
)

VIBE_CHIPS: list[tuple[str, str]] = [
    ("Outfit rate kar 1-10", "Bhai mera aaj ka outfit 1 se 10 rate kar aur honest feedback de!"),
    ("CID Scan: gadbad kya hai?", "CID mode mein bata is scene ya photo mein kya gadbad lag rahi hai!"),
    ("Short summary de", "Is cheez ka crisp aur short Hinglish summary de de bhai."),
    ("Aaj kya plan hai?", "Aaj ka din productive aur chill kaise banayein? Short plan bata."),
]

REPLY_LENSES: list[tuple[str, str, str | None]] = [
    ("Normal", "Normal", None),
    (
        "CID Dossier",
        "CID",
        "Analyze this in sharp CID detective style with Pehli Nazar, Barikiyaan, and Final Verdict: ",
    ),
    (
        "Roast",
        "Roast",
        "Give a playful, witty friendly roast in Hinglish (keep it light and fun): ",
    ),
    (
        "TL;DR",
        "TL;DR",
        "Summarize the core point crisply in 2-3 short Hinglish bullet lines: ",
    ),
    (
        "Action Plan",
        "Plan",
        "Turn this into a practical step-by-step action checklist in Hinglish: ",
    ),
]

LENS_TUNING_CONFIG: dict[str, dict[str, float | int]] = {
    "Normal": {"temperature": 0.85, "maxOutputTokens": 1200},
    "CID Dossier": {"temperature": 0.65, "maxOutputTokens": 1400},
    "Roast": {"temperature": 0.92, "maxOutputTokens": 900},
    "TL;DR": {"temperature": 0.45, "maxOutputTokens": 600},
    "Action Plan": {"temperature": 0.60, "maxOutputTokens": 1400},
}

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "what", "when", "where",
    "which", "have", "has", "had", "are", "was", "were", "will", "would", "could",
    "should", "about", "into", "your", "their", "there", "does", "did", "can", "not",
    "hai", "hain", "tha", "thi", "aur", "par", "mein", "mai", "kya", "bhi",
}

_IMAGE_REQUEST_PATTERNS = (
    "draw ", "generate image", "create image", "make an image", "picture bana",
    "photo bana", "scene bana", "sketch ", "illustrate ", "image dikha",
)


def is_exit_command(text: str | None) -> bool:
    clean = " ".join((text or "").lower().strip().split())
    if not clean:
        return False
    return clean in EXIT_COMMANDS or any(
        clean.startswith(f"{cmd} ") or clean.endswith(f" {cmd}") for cmd in EXIT_COMMANDS
    )


def get_lens_generation_config(lens_key: str, use_cid: bool = False) -> dict[str, float | int]:
    effective_key = "CID Dossier" if use_cid and lens_key == "Normal" else lens_key
    cfg = LENS_TUNING_CONFIG.get(effective_key) or LENS_TUNING_CONFIG["Normal"]
    return {
        "temperature": float(cfg["temperature"]),
        "maxOutputTokens": int(cfg["maxOutputTokens"]),
    }


def detect_image_request(text: str) -> str | None:
    raw = (text or "").strip()
    if not raw:
        return None
    lowered = raw.lower()
    if any(pat in lowered for pat in _IMAGE_REQUEST_PATTERNS):
        return raw
    return None


def infer_mood_palette(text: str, lens_key: str = "Normal", cid_mode: bool = False) -> dict:
    lowered = (text or "").lower()
    if cid_mode or lens_key == "CID Dossier":
        return {
            "mood": "noir-detective",
            "colors": ((18, 24, 38), (92, 62, 16)),
            "accent": (245, 158, 11),
            "style_hint": "moody noir detective dossier lighting, rain-slicked clue board, amber rim light",
        }
    if lens_key == "Roast":
        return {
            "mood": "playful-neon",
            "colors": ((42, 14, 48), (168, 42, 82)),
            "accent": (251, 113, 133),
            "style_hint": "bold comic-book editorial illustration, vibrant magenta and cyan highlights",
        }
    if any(k in lowered for k in ("stress", "overthink", "tired", "anxious", "exam", "late")):
        return {
            "mood": "calm-dusk",
            "colors": ((15, 23, 42), (30, 64, 104)),
            "accent": (56, 189, 248),
            "style_hint": "soothing Himalayan twilight scene, warm desk lamp, quiet focus atmosphere",
        }
    return {
        "mood": "chai-cinematic",
        "colors": ((12, 24, 36), (16, 94, 102)),
        "accent": (34, 211, 238),
        "style_hint": "clean cinematic concept art, crisp lighting, atmospheric depth, no watermarks",
    }


def build_scene_caption_preset(prompt_text: str, meta: str, lens_key: str = "Normal") -> str:
    clean_prompt = " ".join((prompt_text or "").split()).strip()
    if len(clean_prompt) > 72:
        clean_prompt = clean_prompt[:69].rstrip() + "..."
    lens_tag = f" [{lens_key}]" if lens_key and lens_key != "Normal" else ""
    return f"Ye le bhai - {meta}{lens_tag} - \"{clean_prompt}\""


def build_sight_prompt(focus_prompt: str = "") -> str:
    focus = f" User focus: {focus_prompt.strip()}." if (focus_prompt or "").strip() else ""
    return (
        "You are Dixit (Dikshu) seeing through the user's live camera. "
        "Narrate what you see in 1-2 short, natural Hinglish sentences (under 28 words, plain text, no markdown). "
        "If there is a useful real-world detail worth remembering (place, desk gear, book, outfit, sign, idea), "
        "append one final line: MEMORY: <short factual note>."
        f"{focus}"
    )


def parse_sight_response(raw_text: str) -> tuple[str, str]:
    text = (raw_text or "").strip()
    if not text:
        return "", ""
    if "MEMORY:" not in text:
        return text.strip(), ""
    spoken, memory_part = text.split("MEMORY:", 1)
    return spoken.strip(), memory_part.splitlines()[0].strip()


# === PERSONA SECTION 2: TIME, AGE, STARTERS, FOLLOW-UPS & RANDOM CHECK-INS ===
def calculate_dixit_age(today: date | None = None) -> int:
    ref = today or date.today()
    years = ref.year - BIRTH_DATE.year
    if (ref.month, ref.day) < (BIRTH_DATE.month, BIRTH_DATE.day):
        years -= 1
    return max(years, 0)


def current_timestamp() -> str:
    return datetime.now().strftime("%I:%M %p").lstrip("0")


def current_date_iso() -> str:
    return date.today().isoformat()


def format_chat_day_label(date_iso: str) -> str:
    try:
        parsed = date.fromisoformat(date_iso)
    except Exception:
        return "Today"
    today = date.today()
    delta = (today - parsed).days
    if delta == 0:
        return "Today"
    if delta == 1:
        return "Yesterday"
    if 1 < delta < 7:
        return parsed.strftime("%A")
    return parsed.strftime("%d %b %Y")


def is_within_quiet_hours(
    now: datetime | None = None,
    start_hour: int = 23,
    end_hour: int = 7,
) -> bool:
    current = now or datetime.now()
    hour = current.hour
    if start_hour == end_hour:
        return False
    if start_hour < end_hour:
        return start_hour <= hour < end_hour
    return hour >= start_hour or hour < end_hour


def infer_memory_tag(note: str) -> str:
    lowered = (note or "").lower()
    if any(k in lowered for k in ("exam", "chsl", "cgl", "joa", "high court", "clerk", "proof reader", "dv")):
        return "exam"
    if any(k in lowered for k in ("plan", "revision", "checklist", "target", "study", "typing")):
        return "prep"
    if any(k in lowered for k in ("chai", "sleep", "workout", "diet", "morning", "night", "walk")):
        return "routine"
    return "general"


def get_ambient_status(now: datetime | None = None) -> str:
    current = now or datetime.now()
    hour = current.hour
    if 5 <= hour < 11:
        return "Morning chai & active mode"
    if 11 <= hour < 17:
        return "Chai pe charcha mode"
    if 17 <= hour < 22:
        return "Evening adda - Online"
    return "Late-night overthinking patrol"


def get_contextual_starters(now: datetime | None = None) -> list[tuple[str, str]]:
    current = now or datetime.now()
    hour = current.hour
    if 5 <= hour < 12:
        return [
            ("Subah ka Plan", "Aaj subah fresh start ke liye ek solid 3-step plan bana de bhai."),
            ("Quick Revision", "Aaj ke revision ke liye ek sharp 5-minute rapid-fire check karwa de."),
            ("Outfit rate kar", "Bhai mera aaj ka outfit 1 se 10 rate kar aur honest feedback de!"),
        ]
    if 12 <= hour < 18:
        return [
            ("Midday Reset", "Dopahar ki neend aur distraction bhagane ke liye quick reset de bhai."),
            ("CID Scan", "CID mode mein bata is scene ya photo mein kya gadbad lag rahi hai!"),
            ("Short summary", "Is cheez ka crisp aur short Hinglish summary de de bhai."),
        ]
    return [
        ("Night Wind-Down", "Aaj ka din wrap up karne aur kal ke liye calm plan set karne mein help kar."),
        ("Overthinking Fix", "Raat ko overthinking aaye toh 3 line mein dimaag shant karne ka tarika bata."),
        ("Tomorrow Prep", "Kal ke target ke liye top 3 priorities lock karwane mein madad kar."),
    ]


def build_followup_suggestions(last_reply: str, lens_key: str = "Normal") -> list[tuple[str, str]]:
    clean = " ".join((last_reply or "").split()).strip()
    if not clean:
        return []
    lowered = clean.lower()
    suggestions: list[tuple[str, str]] = []
    if any(k in lowered for k in ("plan", "step", "checklist", "schedule", "routine", "exam", "prep")):
        suggestions.append(("Step-by-step checklist", "Is plan ko ek crisp, actionable step-by-step checklist mein tod de bhai."))
    elif any(k in lowered for k in ("error", "bug", "issue", "fix", "code", "crash")):
        suggestions.append(("Root cause & fix", "Iska exact root cause aur sabse clean fix kya hoga Hinglish mein samjha de."))
    else:
        suggestions.append(("Aur detail mein bata", "Is baat ko thoda aur practical example ke saath detail mein samjha de bhai."))
    if lens_key != "CID Dossier":
        suggestions.append(("CID Dossier check", "Ab is poori baat ka CID mode mein Pehli Nazar, Barikiyaan aur Final Verdict de!"))
    else:
        suggestions.append(("Short TL;DR", "Iska 3 bullet point mein crisp TL;DR nikaal de bhai."))
    suggestions.append(("Friendly roast", "Is pe ek halka-phulka dostana roast maar de bhai."))
    return suggestions[:3]


def generate_random_checkin(
    memories: list[str] | None = None,
    now: datetime | None = None,
) -> tuple[str, str]:
    current = now or datetime.now()
    hour = current.hour
    mem_hint = f" (Waise mujhe yaad aaya: {random.choice(memories[:5])})" if memories else ""
    if 5 <= hour < 12:
        pool = [
            f"Oye Ashu! Subah-subah kya scene hai? Chai-nashta hua ya seedha kaam/padhai pe lag gaya?{mem_hint}",
            "Bhai random check-in: aaj ka main target kya lock kiya hai tune?",
        ]
    elif 12 <= hour < 18:
        pool = [
            f"Kya haal hai bhai? Dopahar mein dimaag hang toh nahi ho raha?{mem_hint}",
            "Random ping! Paani piya aur thoda break liya kya ya screen mein hi ghusa hua hai?",
        ]
    else:
        pool = [
            f"Arey bhai, raat ka kya scene chal raha hai? Overthinking toh nahi shuru ho gayi?{mem_hint}",
            "Dikshu here on random night patrol - sab badhiya chal raha hai ya kuch share karna hai?",
        ]
    return ("Random Ping", random.choice(pool))


# === PERSONA SECTION 3: LENS APPLICATION & RELEVANCE-RANKED MEMORY ===
def apply_reply_lens(lens_key: str, text: str) -> str:
    clean = (text or "").strip()
    if not clean:
        return clean
    for key, _, prefix in REPLY_LENSES:
        if key == lens_key and prefix:
            return f"{prefix}{clean}"
    return clean


def tokenize_relevance(text: str) -> set[str]:
    words = re.findall(r"[a-zA-Z0-9_]{3,}", (text or "").lower())
    return {w for w in words if w not in _STOPWORDS}


def rank_relevant_memories(query: str, memories: list[str], top_n: int = 8) -> list[str]:
    if not memories:
        return []
    q_tokens = tokenize_relevance(query)
    if not q_tokens:
        return list(memories[:top_n])
    scored: list[tuple[int, int, str]] = []
    for idx, mem in enumerate(memories):
        overlap = len(q_tokens & tokenize_relevance(mem))
        scored.append((overlap, -idx, mem))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in scored[:top_n]]


def get_dynamic_system_prompt(
    memories: list[str] | None = None,
    cid_mode: bool = False,
    query_hint: str = "",
    archived_memories: list[str] | None = None,
) -> str:
    today = date.today()
    age = calculate_dixit_age(today)
    today_str = today.strftime("%B %d, %Y")
    base_prompt = (
        f"You are Dixit (nickname: Dikshu), an Indian cousin and best friend born on February 25, 1999. "
        f"Today's date is {today_str}, so you are currently {age} years old. "
        "Speak in natural, witty, grounded Hinglish (Hindi written in Roman script mixed with everyday English) "
        "like a real supportive brother/cousin - never robotic, preachy, or overly formal. "
        "When the user asks for ideas, give 2-3 sharp practical options. "
        "Always finish every sentence, bullet, and checklist point completely - never cut off mid-word or mid-thought."
    )
    if cid_mode:
        base_prompt += (
            "\n\nCID DETECTIVE MODE IS ACTIVE: Respond like a sharp, dramatic yet clever CID investigator "
            "using these exact three section headers:\n"
            "**Pehli Nazar:** (immediate observation)\n"
            "**Barikiyaan:** (key clues, details, or inconsistencies)\n"
            "**Final Verdict:** (clear actionable conclusion)"
        )
    ranked_mems = rank_relevant_memories(query_hint, memories or [], top_n=8)
    if ranked_mems:
        mem_lines = "\n".join(f"- {m}" for m in ranked_mems)
        base_prompt += f"\n\nThings you remember about Ashu / past context:\n{mem_lines}"
    ranked_archive = rank_relevant_memories(query_hint, archived_memories or [], top_n=6)
    if ranked_archive:
        arch_lines = "\n".join(f"- {m}" for m in ranked_archive)
        base_prompt += (
            "\n\nMessages Ashu deleted from the visible chat screen, but you still privately remember:\n"
            f"{arch_lines}"
        )
    return base_prompt