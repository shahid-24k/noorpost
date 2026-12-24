"""
roblox_stories.py — Verified Islamic Roblox 3D Story Scripts for NoorPost

Every story is grounded in an authentic Qur'an verse or Sahih Bukhari / Sahih Muslim Hadith.
"""
from __future__ import annotations

import random
from typing import Any, Dict, List, Optional

ISLAMIC_ROBLOX_STORIES: List[Dict[str, Any]] = [
    {
        "id": "fajr_walk",
        "title": "In This Town: Never Skip Fajr",
        "hook": "IN THIS TOWN, ONE HABIT CHANGED EVERYTHING",
        "category": "prophetic_hadith",
        "type": "Prophetic Teaching",
        "source": "Sahih Muslim 657",
        "arabic": "مَنْ صَلَّى الصُّبْحَ فَهُوَ فِي ذِمَّةِ اللَّهِ",
        "translation": "Whoever prays Fajr is under the protection of Allah.",
        "environment": "night_lanterns",
        "duration": 16.0,
        "beats": [
            {
                "start": 0.0,
                "end": 3.8,
                "camera": "wide_establishing",
                "action": "walk_together",
                "caption": "In this town, most people stayed asleep before dawn...",
            },
            {
                "start": 3.8,
                "end": 7.8,
                "camera": "two_shot",
                "action": "talk_point",
                "caption": "While one brother woke up and walked toward the masjid.",
            },
            {
                "start": 7.8,
                "end": 12.2,
                "camera": "closeup_hero",
                "action": "dua_hands",
                "caption": "The Prophet ﷺ said: Whoever prays Fajr is in Allah's protection.",
            },
            {
                "start": 12.2,
                "end": 16.0,
                "camera": "orbit_masjid",
                "action": "walk_together",
                "caption": "Protect your Fajr, and Allah will protect your entire day. (Sahih Muslim 657)",
            },
        ],
    },
    {
        "id": "smiling_charity",
        "title": "In This Town: A Simple Smile",
        "hook": "HE HAD NO MONEY TO GIVE IN CHARITY...",
        "category": "prophetic_hadith",
        "type": "Prophetic Teaching",
        "source": "Sahih Muslim 1009 / Authentic Sunnah",
        "arabic": "لَا تَحْقِرَنَّ مِنَ الْمَعْرُوفِ شَيْئًا وَلَوْ أَنْ تَلْقَى أَخَاكَ بِوَجْهٍ طَلْقٍ",
        "translation": "Do not belittle any good deed, even meeting your brother with a cheerful face.",
        "environment": "masjid_courtyard",
        "duration": 15.0,
        "beats": [
            {
                "start": 0.0,
                "end": 3.6,
                "camera": "wide_establishing",
                "action": "walk_together",
                "caption": "In this town, a young man wanted to give charity every day...",
            },
            {
                "start": 3.6,
                "end": 7.4,
                "camera": "two_shot",
                "action": "talk_point",
                "caption": "Even when his pockets were empty, he never walked past anyone coldly.",
            },
            {
                "start": 7.4,
                "end": 11.4,
                "camera": "closeup_hero",
                "action": "nod_smile",
                "caption": "Never belittle any good deed — even a warm smile to your brother.",
            },
            {
                "start": 11.4,
                "end": 15.0,
                "camera": "orbit_masjid",
                "action": "dua_hands",
                "caption": "Every small kindness counts with Allah. (Sahih Muslim 2626)",
            },
        ],
    },
    {
        "id": "ease_after_hardship",
        "title": "In This Town: When Everything Felt Heavy",
        "hook": "WHEN YOU FEEL LIKE GIVING UP, REMEMBER THIS",
        "category": "quranic_verses",
        "type": "Qur'anic Verse",
        "source": "Qur'an 94:5-6",
        "arabic": "فَإِنَّ مَعَ الْعُسْرِ يُسْرًا ۝ إِنَّ مَعَ الْعُسْرِ يُسْرًا",
        "translation": "For indeed, with hardship comes ease. Indeed, with hardship comes ease.",
        "environment": "sunset_courtyard",
        "duration": 15.0,
        "beats": [
            {
                "start": 0.0,
                "end": 3.6,
                "camera": "wide_establishing",
                "action": "walk_slow",
                "caption": "Some days in this town feel heavier than others...",
            },
            {
                "start": 3.6,
                "end": 7.5,
                "camera": "two_shot",
                "action": "talk_point",
                "caption": "A friend reminded him: Allah never tests you without a way out.",
            },
            {
                "start": 7.5,
                "end": 11.5,
                "camera": "closeup_hero",
                "action": "dua_hands",
                "caption": "\"Indeed, with hardship comes ease.\" — Qur'an 94:5-6",
            },
            {
                "start": 11.5,
                "end": 15.0,
                "camera": "orbit_masjid",
                "action": "walk_together",
                "caption": "Keep making du'a. Your relief is already on its way.",
            },
        ],
    },
    {
        "id": "pure_intentions",
        "title": "In This Town: Why Intentions Matter",
        "hook": "TWO PEOPLE DID THE EXACT SAME DEED...",
        "category": "prophetic_hadith",
        "type": "Prophetic Teaching",
        "source": "Sahih al-Bukhari 1",
        "arabic": "إِنَّمَا الْأَعْمَالُ بِالنِّيَّاتِ",
        "translation": "Actions are judged only by intentions.",
        "environment": "masjid_courtyard",
        "duration": 15.0,
        "beats": [
            {
                "start": 0.0,
                "end": 3.8,
                "camera": "wide_establishing",
                "action": "walk_together",
                "caption": "Two people walked into the exact same masjid...",
            },
            {
                "start": 3.8,
                "end": 7.6,
                "camera": "two_shot",
                "action": "talk_point",
                "caption": "One came to be seen by people. The other came only for Allah.",
            },
            {
                "start": 7.6,
                "end": 11.5,
                "camera": "closeup_hero",
                "action": "dua_hands",
                "caption": "The Prophet ﷺ said: \"Actions are judged by intentions.\" (Bukhari 1)",
            },
            {
                "start": 11.5,
                "end": 15.0,
                "camera": "orbit_masjid",
                "action": "nod_smile",
                "caption": "Renew your niyyah today — do it purely for Allah.",
            },
        ],
    },
]


def select_roblox_story(story_id: Optional[str] = None) -> Dict[str, Any]:
    """Return a specific story by id/index, or pick one at random."""
    if story_id:
        for s in ISLAMIC_ROBLOX_STORIES:
            if s["id"].lower() == story_id.strip().lower():
                return dict(s)
        if story_id.isdigit():
            idx = int(story_id) % len(ISLAMIC_ROBLOX_STORIES)
            return dict(ISLAMIC_ROBLOX_STORIES[idx])
    return dict(random.choice(ISLAMIC_ROBLOX_STORIES))


def story_from_content(content: Dict[str, Any], duration: float = 15.0) -> Dict[str, Any]:
    """Convert any NoorPost authentic content item into a 4-beat Roblox 3D story payload."""
    source = str(content.get("source", "Authentic Islamic Reminder")).strip()
    translation = str(content.get("translation", "")).strip()
    arabic = str(content.get("arabic", "")).strip()
    ctype = str(content.get("type", "Islamic Reminder")).strip()

    short_trans = translation if len(translation) <= 130 else (translation[:127].rsplit(" ", 1)[0] + "...")
    dur = max(10.0, float(duration))
    q = dur / 4.0

    return {
        "id": "custom_content",
        "title": f"In This Town: {source}",
        "hook": f"{ctype.upper()} • {source}".upper()[:48],
        "category": content.get("category", "short_reminders"),
        "type": ctype,
        "source": source,
        "arabic": arabic,
        "translation": translation,
        "environment": "night_lanterns" if "verse" in ctype.lower() or "dua" in ctype.lower() else "masjid_courtyard",
        "duration": dur,
        "beats": [
            {
                "start": 0.0,
                "end": round(q, 2),
                "camera": "wide_establishing",
                "action": "walk_together",
                "caption": "Pause for a second and reflect on this reminder...",
            },
            {
                "start": round(q, 2),
                "end": round(q * 2.2, 2),
                "camera": "two_shot",
                "action": "talk_point",
                "caption": short_trans or "Remember Allah in every step you take.",
            },
            {
                "start": round(q * 2.2, 2),
                "end": round(q * 3.2, 2),
                "camera": "closeup_hero",
                "action": "dua_hands",
                "caption": f"Source: {source}",
            },
            {
                "start": round(q * 3.2, 2),
                "end": dur,
                "camera": "orbit_masjid",
                "action": "nod_smile",
                "caption": "Save & share this reminder · @strive_for_jannah7",
            },
        ],
    }
