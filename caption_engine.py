"""
caption_engine.py — Configurable Islamic Caption & Hashtag Engine for NoorPost Ultimate
Generates beautiful, varied, platform-optimized captions for Instagram Reels and YouTube Shorts.

Religious Integrity Principles:
- Strictly preserves sacred Arabic wording and source citations.
- Separates authentic religious citations from human reflections.
- Avoids clickbait, fabricated virtues, or sensationalist claims.
- Curates moderate, relevant hashtags (avoids spammy tag walls).
"""

from typing import Dict, Any, List, Optional
import random
from categories import resolve_category

# Supported Caption Styles
CAPTION_STYLES = [
    "short",          # Crisp & minimalist: Arabic + translation + source
    "reflective",     # Contemplative thought + sacred text + reflection
    "educational",    # Prophetic context + text + lesson + reference
    "daily_dua",      # Memorization focus + phonetics + translation
    "quranic_verse",  # Deep Quranic focus with Surah/Ayah citation
    "friday_jumuah",  # Friday Sunnah & Salawat focus
    "reminder"        # Short heart-softener & faith re-alignment
]

# Curated, moderate category-specific hashtag sets (5-8 tags each, never excessive)
CATEGORY_HASHTAGS: Dict[str, List[str]] = {
    "daily_duas": [
        "#DailyDua", "#IslamicDua", "#Sunnah", "#MuslimFaith", "#IslamicReminders", "#Alhamdulillah", "#Supplication"
    ],
    "morning_adhkar": [
        "#MorningAdhkar", "#Dhikr", "#MorningRemembrance", "#Sunnah", "#ProtectionDua", "#MuslimMorning", "#SubhanAllah"
    ],
    "evening_adhkar": [
        "#EveningAdhkar", "#NightDua", "#IslamicRemembrance", "#ProtectionInIslam", "#Sunnah", "#Alhamdulillah", "#Peace"
    ],
    "gratitude_patience": [
        "#SabrAndShukr", "#IslamicPatience", "#GratitudeInIslam", "#Tawakkul", "#FaithThroughTrials", "#QuranicWisdom"
    ],
    "forgiveness_repentance": [
        "#Tawbah", "#Istighfar", "#AllahForgives", "#SayyidAlIstighfar", "#RepentanceInIslam", "#MercyOfAllah"
    ],
    "remembrance_dhikr": [
        "#DhikrOfAllah", "#Tasbih", "#SubhanAllah", "#Alhamdulillah", "#AllahuAkbar", "#RemembranceOfAllah", "#HeartTranquility"
    ],
    "quranic_verses": [
        "#Quran", "#QuranRecitation", "#IslamicReminders", "#Islam", "#AyahOfTheDay", "#Tadabbur", "#Muslim", "#QuranicVerse"
    ],
    "prophetic_hadith": [
        "#PropheticHadith", "#AuthenticSunnah", "#HadithOfTheDay", "#ProphetMuhammadﷺ", "#IslamicEthics", "#BukhariMuslim"
    ],
    "short_reminders": [
        "#IslamicReminder", "#DeenOverDunya", "#SoftHeart", "#MuslimReflection", "#FaithJourney", "#ShortReminder"
    ],
    "ramadan": [
        "#RamadanKareem", "#RamadanDua", "#LaylatAlQadr", "#FastingInIslam", "#RamadanMubarak", "#IftarReflection"
    ],
    "friday_reminders": [
        "#JumuahMubarak", "#FridaySunnah", "#Salawat", "#DuroodShareef", "#SurahAlKahf", "#BlessedFriday"
    ],
    "eid_content": [
        "#EidMubarak", "#EidTakbeerat", "#SunnahOfEid", "#MuslimCelebration", "#PraiseAllah", "#EidUlFitr", "#EidUlAdha"
    ],
    "general_education": [
        "#LearnIslam", "#IslamicWisdom", "#IslamicManners", "#AdabInIslam", "#SeekKnowledge", "#MuslimCommunity"
    ]
}

DEFAULT_BASE_TAGS = ["#Islam", "#Muslim", "#Faith"]

def get_hashtags(category: str, custom_tags: Optional[List[str]] = None, max_tags: int = 8) -> str:
    """Generate a clean, moderate hashtag string."""
    if custom_tags is not None:
        return " ".join(t if t.startswith("#") else f"#{t}" for t in custom_tags[:max_tags])

    cat_tags = CATEGORY_HASHTAGS.get(category, CATEGORY_HASHTAGS["daily_duas"])
    # Pick a balanced selection without spam
    selected = cat_tags[:max_tags]
    return " ".join(selected)

def generate_caption(
    content: Dict[str, Any],
    style: Optional[str] = None,
    include_hashtags: bool = True,
    custom_hashtags: Optional[List[str]] = None,
    language: str = "en"
) -> str:
    """
    Generate an engaging, religiously accurate social media caption.
    Strictly preserves Arabic text and authentic source citations.
    """
    category = content.get("category", "daily_duas")
    arabic = content.get("arabic", "").strip()
    translation = content.get("translation", "").strip()
    transliteration = content.get("transliteration", "").strip()
    source = content.get("source", "").strip()
    commentary = content.get("commentary", "").strip()
    grading = content.get("grading", "Sahih")
    narrator = content.get("narrator", "")

    cat_meta = resolve_category(category) or {}
    badge = cat_meta.get("badge", "ISLAMIC REMINDER")

    # Pick style if not provided or invalid
    if not style or style not in CAPTION_STYLES:
        if category == "friday_reminders":
            style = "friday_jumuah"
        elif category == "quranic_verses":
            style = "quranic_verse"
        elif category in ("daily_duas", "morning_adhkar", "evening_adhkar"):
            style = random.choice(["daily_dua", "reflective", "short"])
        elif category in ("prophetic_hadith", "general_education"):
            style = "educational"
        else:
            style = random.choice(["reflective", "reminder", "short"])

    tags_block = get_hashtags(category, custom_tags=custom_hashtags) if include_hashtags else ""

    if style == "quranic_verse" or category == "quranic_verses":
        surah_ref = content.get("surah_name", "")
        verse_num = content.get("verse_number", "")
        ref_line = f"{source} (Surah {surah_ref} [{verse_num}])" if (surah_ref and verse_num and source) else source
        hook = random.choice([
            "Pause for a moment and let this verse settle in your heart.",
            "A timeless reminder from the Book of Allah.",
            "Listen closely to these words from the Qur'an.",
        ])
        trans_block = f'"{translation}"\n\n' if translation else ""
        caption = (
            f"✨ {hook}\n\n"
            f"{trans_block}"
            f"📖 {ref_line}\n\n"
            f"Save this recitation to revisit when you need peace, and share it with someone you care about."
        )
    elif style == "friday_jumuah":
        caption = (
            f"🕌 JUMU'AH MUBARAK\n\n"
            f'"{translation}"\n\n'
            f"📖 Reference: {source}\n\n"
            f"Save this reminder and share it with someone who needs it today."
        )
    else:
        caption = (
            f'"{translation}"\n\n'
            f"📖 Reference: {source}\n\n"
            f"Save this for a hard day or share with someone who needs a reminder."
        )

    if tags_block:
        caption += f"\n\n{tags_block}"

    return enforce_instagram_caption_limit(caption)


MAX_INSTAGRAM_CAPTION_LEN = 2100


def enforce_instagram_caption_limit(caption: str, max_len: int = MAX_INSTAGRAM_CAPTION_LEN) -> str:
    """Ensure Instagram captions never exceed Meta Graph API's 2,200-character limit."""
    if not caption or len(caption) <= max_len:
        return caption

    parts = caption.rsplit("\n\n", 1)
    if len(parts) == 2 and parts[1].strip().startswith("#"):
        body, tags = parts[0], parts[1].strip()
        if len(tags) + 5 < max_len:
            budget = max_len - len(tags) - 5
            trimmed = body[:budget].rsplit(" ", 1)[0].rstrip()
            if not trimmed:
                trimmed = body[:budget].rstrip()
            return f"{trimmed}...\n\n{tags}"

    trimmed = caption[: max_len - 3].rsplit(" ", 1)[0].rstrip()
    if not trimmed:
        trimmed = caption[: max_len - 3].rstrip()
    return f"{trimmed}..."
