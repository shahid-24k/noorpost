"""
roblox_stories.py — Verified Islamic "In This Town" Roblox 3D Stories starring Shahid

Every story starts with "In this town, ..." and follows a high-retention arc:
1. Cold-open hook (0-3s): Intriguing setup in the town featuring Shahid.
2. Relatable struggle / conflict: Something most people in town get wrong.
3. Islamic turning point & authentic advice (Qur'an / Sahih Bukhari / Sahih Muslim).
4. Payoff + comment-driving takeaway.
"""
from __future__ import annotations

import random
from typing import Any, Dict, List, Optional

ISLAMIC_ROBLOX_STORIES: List[Dict[str, Any]] = [
    {
        "id": "mother_gift",
        "title": "In This Town: Shahid's Gift For His Mother",
        "suggested_thumbnail_title": "A Gift For Your Mother",
        "hook": "CAN YOU STILL GIVE YOUR MOTHER A GIFT?",
        "category": "forgiveness_repentance",
        "type": "Prophetic Teaching",
        "source": "Sahih Muslim 1631",
        "arabic": "أَوْ وَلَدٍ صَالِحٍ يَدْعُو لَهُ",
        "translation": "When a person dies, their deeds end except three: ongoing charity, beneficial knowledge, or a righteous child who prays for them.",
        "environment": "masjid_courtyard",
        "duration": 22.0,
        "beats": [
            {
                "start": 0.0,
                "end": 5.0,
                "camera": "poolside_two_shot",
                "action": "sit_poolside",
                "friend_action": "sit_poolside",
                "hero_face": "sad",
                "friend_face": "worried",
                "caption": "In this town, Shahid sat quietly by the courtyard, missing his mother.",
            },
            {
                "start": 5.0,
                "end": 10.5,
                "camera": "over_shoulder_hero",
                "action": "nod_smile",
                "friend_action": "talk_point",
                "hero_face": "worried",
                "friend_face": "shock",
                "caption": "His friend asked: Can you still give your mother a gift after she passes away?",
            },
            {
                "start": 10.5,
                "end": 16.5,
                "camera": "low_angle_hero",
                "action": "dua_hands",
                "friend_action": "nod_smile",
                "hero_face": "happy",
                "friend_face": "smile",
                "caption": "Shahid smiled: Yes — every du'a you make and every sadaqah in her name reaches her.",
            },
            {
                "start": 16.5,
                "end": 22.0,
                "camera": "orbit_masjid",
                "action": "dua_hands",
                "friend_action": "dua_hands",
                "hero_face": "happy",
                "friend_face": "happy",
                "caption": "Send this to a friend who loves their mother, and make du'a for her today.",
            },
        ],
    },
    {
        "id": "fajr_walk",
        "title": "In This Town: Shahid's 4:30 AM Secret",
        "suggested_thumbnail_title": "Shahid's 4:30 AM Secret",
        "hook": "IN THIS TOWN, EVERYONE SLEPT THROUGH THIS",
        "category": "prophetic_hadith",
        "type": "Prophetic Teaching",
        "source": "Sahih Muslim 657",
        "arabic": "مَنْ صَلَّى الصُّبْحَ فَهُوَ فِي ذِمَّةِ اللَّهِ",
        "translation": "Whoever prays Fajr is under the protection of Allah.",
        "environment": "night_lanterns",
        "duration": 20.0,
        "beats": [
            {
                "start": 0.0,
                "end": 4.2,
                "camera": "wide_establishing",
                "action": "walk_together",
                "friend_action": "walk_slow",
                "hero_face": "happy",
                "friend_face": "sleep",
                "caption": "In this town, everyone kept hitting snooze at 4:30 AM... except Shahid.",
            },
            {
                "start": 4.2,
                "end": 9.0,
                "camera": "over_shoulder_hero",
                "action": "nod_smile",
                "friend_action": "angry_point",
                "hero_face": "smile",
                "friend_face": "angry",
                "caption": "His friend asked: Shahid, why do you wake up when the whole street is asleep?",
            },
            {
                "start": 9.0,
                "end": 14.5,
                "camera": "low_angle_hero",
                "action": "dua_hands",
                "friend_action": "shock_stepback",
                "hero_face": "happy",
                "friend_face": "shock",
                "caption": "Shahid smiled: The Prophet ﷺ said whoever prays Fajr is in Allah's protection.",
            },
            {
                "start": 14.5,
                "end": 20.0,
                "camera": "orbit_masjid",
                "action": "jump_joy",
                "friend_action": "walk_together",
                "hero_face": "happy",
                "friend_face": "happy",
                "caption": "Protect your Fajr, and Allah will protect your entire day. Did you pray Fajr today?",
            },
        ],
    },
    {
        "id": "smiling_charity",
        "title": "In This Town: Shahid Had Zero Coins",
        "suggested_thumbnail_title": "Charity Without Any Coins",
        "hook": "IN THIS TOWN, SHAHID HAD NOTHING TO GIVE",
        "category": "prophetic_hadith",
        "type": "Prophetic Teaching",
        "source": "Sahih Muslim 2626",
        "arabic": "لَا تَحْقِرَنَّ مِنَ الْمَعْرُوفِ شَيْئًا وَلَوْ أَنْ تَلْقَى أَخَاكَ بِوَجْهٍ طَلْقٍ",
        "translation": "Do not belittle any good deed, even meeting your brother with a cheerful face.",
        "environment": "masjid_courtyard",
        "duration": 20.0,
        "beats": [
            {
                "start": 0.0,
                "end": 4.2,
                "camera": "wide_establishing",
                "action": "walk_approach",
                "friend_action": "walk_approach",
                "hero_face": "happy",
                "friend_face": "sad",
                "caption": "In this town, people thought charity was only for the rich... until Shahid proved them wrong.",
            },
            {
                "start": 4.2,
                "end": 9.0,
                "camera": "two_shot",
                "action": "talk_point",
                "friend_action": "shock_stepback",
                "hero_face": "happy",
                "friend_face": "shock",
                "caption": "Shahid's pockets were completely empty, yet he still walked out smiling at everyone.",
            },
            {
                "start": 9.0,
                "end": 14.5,
                "camera": "low_angle_hero",
                "action": "nod_smile",
                "friend_action": "nod_smile",
                "hero_face": "happy",
                "friend_face": "happy",
                "caption": "He remembered: Never belittle any good deed — even meeting your brother with a warm smile.",
            },
            {
                "start": 14.5,
                "end": 20.0,
                "camera": "orbit_masjid",
                "action": "jump_joy",
                "friend_action": "dua_hands",
                "hero_face": "happy",
                "friend_face": "happy",
                "caption": "You don't need money to earn sadaqah today. Who can you smile at right now?",
            },
        ],
    },
    {
        "id": "ease_after_hardship",
        "title": "In This Town: When Shahid Felt Like Quitting",
        "suggested_thumbnail_title": "With Hardship Comes Ease",
        "hook": "IN THIS TOWN, ONE VERSE SAVED SHAHID",
        "category": "quranic_verses",
        "type": "Qur'anic Verse",
        "source": "Qur'an 94:5-6",
        "arabic": "فَإِنَّ مَعَ الْعُسْرِ يُسْرًا ۝ إِنَّ مَعَ الْعُسْرِ يُسْرًا",
        "translation": "For indeed, with hardship comes ease. Indeed, with hardship comes ease.",
        "environment": "sunset_courtyard",
        "duration": 20.0,
        "beats": [
            {
                "start": 0.0,
                "end": 4.2,
                "camera": "low_angle_hero",
                "action": "cry_slump",
                "friend_action": "walk_approach",
                "hero_face": "cry",
                "friend_face": "worried",
                "caption": "In this town, Shahid felt like every door had slammed shut on the same day.",
            },
            {
                "start": 4.2,
                "end": 9.0,
                "camera": "over_shoulder_hero",
                "action": "nod_smile",
                "friend_action": "talk_point",
                "hero_face": "sad",
                "friend_face": "smile",
                "caption": "He almost gave up... until his friend stopped him outside the masjid.",
            },
            {
                "start": 9.0,
                "end": 14.5,
                "camera": "closeup_hero",
                "action": "dua_hands",
                "friend_action": "dua_hands",
                "hero_face": "happy",
                "friend_face": "happy",
                "caption": "Allah promised in the Qur'an: With hardship comes ease — not after it, with it.",
            },
            {
                "start": 14.5,
                "end": 20.0,
                "camera": "orbit_masjid",
                "action": "walk_together",
                "friend_action": "walk_together",
                "hero_face": "happy",
                "friend_face": "happy",
                "caption": "If your week feels heavy, keep making du'a. Your relief is closer than you think.",
            },
        ],
    },
    {
        "id": "pure_intentions",
        "title": "In This Town: Two Prayers, Different Rewards",
        "suggested_thumbnail_title": "Intentions Decide Your Reward",
        "hook": "IN THIS TOWN, TWO MEN PRAYED SIDE BY SIDE",
        "category": "prophetic_hadith",
        "type": "Prophetic Teaching",
        "source": "Sahih al-Bukhari 1",
        "arabic": "إِنَّمَا الْأَعْمَالُ بِالنِّيَّاتِ",
        "translation": "Actions are judged only by intentions.",
        "environment": "masjid_courtyard",
        "duration": 20.0,
        "beats": [
            {
                "start": 0.0,
                "end": 4.2,
                "camera": "wide_establishing",
                "action": "walk_together",
                "caption": "In this town, Shahid and another man did the exact same good deed...",
            },
            {
                "start": 4.2,
                "end": 9.0,
                "camera": "two_shot",
                "action": "talk_point",
                "caption": "One did it so people would praise him. Shahid did it quietly only for Allah.",
            },
            {
                "start": 9.0,
                "end": 14.5,
                "camera": "closeup_hero",
                "action": "dua_hands",
                "caption": "The Prophet ﷺ taught: Actions are judged only by their intentions.",
            },
            {
                "start": 14.5,
                "end": 20.0,
                "camera": "orbit_masjid",
                "action": "nod_smile",
                "caption": "Check your niyyah before you act today — do it for Allah alone.",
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


def story_from_content(content: Dict[str, Any], duration: float = 18.0) -> Dict[str, Any]:
    """Convert any NoorPost authentic content item into a Shahid 'In This Town' 4-beat 3D story."""
    source = str(content.get("source", "Authentic Islamic Reminder")).strip()
    translation = str(content.get("translation", "")).strip()
    arabic = str(content.get("arabic", "")).strip()
    ctype = str(content.get("type", "Islamic Reminder")).strip()

    short_trans = translation if len(translation) <= 125 else (translation[:122].rsplit(" ", 1)[0] + "...")
    dur = max(12.0, float(duration))
    q = dur / 4.0

    return {
        "id": "custom_content",
        "title": f"In This Town: Shahid & {source}",
        "hook": f"IN THIS TOWN • {source}".upper()[:48],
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
                "caption": "In this town, most people rushed through their day and forgot one truth...",
            },
            {
                "start": round(q, 2),
                "end": round(q * 2.2, 2),
                "camera": "two_shot",
                "action": "talk_point",
                "caption": f"Shahid paused and remembered: {short_trans or 'Remember Allah in every step.'}",
            },
            {
                "start": round(q * 2.2, 2),
                "end": round(q * 3.2, 2),
                "camera": "closeup_hero",
                "action": "dua_hands",
                "caption": f"Verified reminder from {source}.",
            },
            {
                "start": round(q * 3.2, 2),
                "end": dur,
                "camera": "orbit_masjid",
                "action": "nod_smile",
                "caption": "Save this for a hard day and share it with a friend.",
            },
        ],
    }
