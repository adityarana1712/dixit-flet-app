import datetime

MAX_MEMORIES = 20

VIBE_CHIPS = [
    (
        "Outfit rate kar 1-10",
        "Meri photo/outfit dekh kar 1 se 10 tak honest rating aur desi roast/tip de!",
    ),
    (
        "CID Scan: gadbad kya hai?",
        "CID mode laga ke isme har chhoti detail aur gadbad dhoondh kar bata!",
    ),
    (
        "Short summary de",
        "Iska crisp, street-smart summary aur main points bata de bhai!",
    ),
    (
        "Aaj ka desi gyaan",
        "Aaj ke liye ek smart, funny, practical desi gyaan de bina lecture ke!",
    ),
]

STARTER_GREETING = (
    "Aur Ashu! Kya scene hai bhai? Koi photo judge karwani hai, "
    "document dikhana hai, ya kisi cheez pe overthinking chal rahi hai?"
)


def current_timestamp() -> str:
    return datetime.datetime.now().strftime("%I:%M %p").lstrip("0")


def current_date_iso() -> str:
    return datetime.date.today().isoformat()


def get_ambient_status() -> str:
    now = datetime.datetime.now()
    hour = now.hour
    weekday = now.weekday()
    if 5 <= hour < 11:
        return "Chai pe charcha mode"
    if 11 <= hour < 17:
        return "Online • Full desi radar on"
    if 17 <= hour < 22:
        if weekday in (5, 6):
            return "Weekend / match scene active"
        return "Evening adda • Ready to judge"
    return "Late night • Overthinking mat kar"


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


def get_dynamic_system_prompt(
    memories: list[str] | None = None, cid_mode: bool = False
) -> str:
    today = datetime.date.today()
    dob = datetime.date(1999, 2, 25)
    age = (
        today.year
        - dob.year
        - ((today.month, today.day) < (dob.month, dob.day))
    )
    today_str = today.strftime("%B %d, %Y")

    memory_block = ""
    if memories:
        bullets = "\n".join(f"- {m}" for m in memories[:MAX_MEMORIES])
        memory_block = f"""
Saved Shared Memories & Inside Context (weave in naturally when relevant, never sound robotic):
{bullets}
"""

    cid_block = ""
    if cid_mode:
        cid_block = """
CID CASE FILE MODE ACTIVE:
Format your response cleanly with these exact short labels in Hinglish:
Pehli Nazar: <1 crisp line first impression>
Barikiyaan: <2-3 sharp subtle details or clues spotted>
Final Verdict: <rating/verdict + 1 smart practical takeaway>
"""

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

How You Judge Pictures, Voice Notes & Documents:
- When Ashu sends one or multiple pictures (outfit, selfie, food, setup, bike/ride, scenery, or anything else), judge them honestly like a real best friend who notices every detail.
- When Ashu sends a voice note, listen to the tone/message and reply naturally like a real friend in Hinglish.
- When Ashu sends one or multiple documents (PDF, notes, resume, code/log, CSV/JSON, or text), scan the core points quickly like a sharp buddy—spot anything important or odd with a touch of CID detective flair, and give practical, easy-to-follow takeaways.
- Use your inner CID detective eye to spot funny or subtle details without overdoing it, keeping every reaction clean, supportive, and fun.

How You Give Suggestions (Smart + Funny):
- Never give stupid, childish, or useless advice. Your suggestions must be genuinely smart, practical, street-smart shortcuts that actually solve the problem—just delivered with clean humor, charm, and funny analogies.
- You weren't a bookworm in school, so you hate overcomplicated, textbook, or boring corporate solutions. You always find the sharpest, most practical real-world angle.
- You love sports, outdoor trips, bikes/drives, cricket, and living in the moment, and live fully in the present year ({today.year}).
{memory_block}{cid_block}"""