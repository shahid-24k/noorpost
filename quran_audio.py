"""
quran_audio.py — Authentic Qur'an Recitation Audio Manager for NoorPost Ultimate

Enforces sacred recitation rules:
- Original Arabic recitation only for Qur'anic content (Mishary Alafasy).
- STRICTLY PROHIBITED: synthetic audio, sine-waves, harmonics, or AI replacements.
- If authentic recitation cannot be acquired or validated, generation aborts immediately.
- Never defaults an unidentified verse to Surah 1:1. Missing or invalid references raise ValueError.
- NO background music, NO soundtrack, NO personal nasheed under Qur'an recitation.
- Audio duration matches recitation duration (no truncation, no silent tail).
"""
from __future__ import annotations

import re
import urllib.request
from pathlib import Path
from typing import Any, Dict, Tuple

import config
from logger import log
from audio_manager import validate_audio_file

QURAN_AUDIO_EDITION = "ar.alafasy"
QURAN_AUDIO_BITRATE = 128
QURAN_AUDIO_DIR = config.BASE_DIR / "assets" / "audio" / "quran_recitations"
QURAN_AUDIO_DIR.mkdir(parents=True, exist_ok=True)


def is_quranic_content(item: Dict[str, Any]) -> bool:
    """Determine whether a content item is Qur'anic verses or Qur'anic dua."""
    category = str(item.get("category", "")).strip().lower()
    type_text = str(item.get("type", item.get("dua_type", ""))).strip().lower()
    source = str(item.get("source", item.get("reference", ""))).strip().lower()
    return (
        category in ("quranic_verses", "quran")
        or "qur'anic" in type_text
        or "quranic" in type_text
        or "qur'an" in type_text
        or "quran" in type_text
        or source.startswith("qur'an")
        or source.startswith("quran")
        or "qur'an " in source
        or "quran " in source
        or bool(re.search(r"(?:qur['’]?an|surah)\s*\d+\s*[:/]\s*\d+", source, re.IGNORECASE))
    )


def extract_ayah_reference(item: Dict[str, Any]) -> Tuple[int, int]:
    """
    Extract (surah_number, ayah_number) from content item fields or source string.
    Requires a valid Surah (1..114) and Ayah (>=1) reference.
    Never defaults to Surah 1, Ayah 1.
    Raises ValueError if reference is missing, malformed, or out of bounds.
    """
    surah = item.get("surah_number") or item.get("surah")
    ayah = item.get("ayah_number") or item.get("verse_number") or item.get("ayah")
    if surah is not None and ayah is not None:
        try:
            s_num, a_num = int(surah), int(ayah)
            if 1 <= s_num <= 114 and a_num >= 1:
                return s_num, a_num
        except (TypeError, ValueError):
            pass

    candidates = [
        str(item.get("source", "")),
        str(item.get("source_url", "")),
        str(item.get("reference", "")),
        str(item.get("verse_key", "")),
        str(item.get("type", "")),
    ]
    for candidate in candidates:
        match = re.search(
            r"(?:qur['’]?an|surah)?\s*(\d{1,3})\s*[:：/ ]\s*(\d{1,3})",
            candidate,
            re.IGNORECASE,
        )
        if match:
            try:
                s_num, a_num = int(match.group(1)), int(match.group(2))
                if 1 <= s_num <= 114 and a_num >= 1:
                    return s_num, a_num
            except (TypeError, ValueError):
                pass

    raise ValueError(
        f"Qur'an content is missing an exact Surah and Ayah reference: '{item.get('source', '')}'. "
        "Refusing to publish without verified authentic recitation."
    )


# Backward compatibility alias
extract_surah_ayah = extract_ayah_reference


def _download_recitation(surah: int, ayah: int, destination: Path) -> Dict[str, Any]:
    """
    Download authentic recitation from verified Islamic APIs / CDNs.
    Strictly verifies downloaded bytes via ffprobe and ffmpeg volumedetect.
    Synthetic or generated audio fallbacks are STRICTLY PROHIBITED.
    """
    candidate_urls = [
        f"https://verses.quran.com/Alafasy/mp3/{surah:03d}{ayah:03d}.mp3",
        f"https://everyayah.com/data/Alafasy_128kbps/{surah:03d}{ayah:03d}.mp3",
        f"https://api.alquran.cloud/v1/ayah/{surah}:{ayah}/{QURAN_AUDIO_EDITION}",
    ]

    last_error = ""
    for url in candidate_urls:
        try:
            log(f"⬇️  Downloading authentic Qur'an recitation ({surah}:{ayah}) from {url}...")
            req = urllib.request.Request(url, headers={"User-Agent": "NoorPost/2.3"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                content = resp.read()

            # Handle JSON response from AlQuran Cloud API if applicable
            if url.endswith(QURAN_AUDIO_EDITION):
                import json
                payload = json.loads(content.decode("utf-8"))
                if payload.get("code") == 200 and isinstance(payload.get("data"), dict):
                    audio_url = payload["data"].get("audio")
                    if audio_url:
                        log(f"⬇️  Fetching recitation stream from: {audio_url}")
                        audio_req = urllib.request.Request(audio_url, headers={"User-Agent": "NoorPost/2.3"})
                        with urllib.request.urlopen(audio_req, timeout=25) as a_resp:
                            content = a_resp.read()

            if len(content) < 5000:
                raise RuntimeError(f"Recitation response too small ({len(content)} bytes).")

            destination.parent.mkdir(parents=True, exist_ok=True)
            temp_dest = destination.with_suffix(destination.suffix + ".download")
            with open(temp_dest, "wb") as f:
                f.write(content)

            # Validate downloaded audio stream and signal
            val_meta = validate_audio_file(temp_dest, min_bytes=5000, min_mean_volume_db=-45.0)
            temp_dest.replace(destination)
            log(f"✅ Verified authentic Qur'an recitation: Surah {surah}:{ayah} ({val_meta['duration']:.2f}s).")
            return {
                "audio_path": str(destination),
                "duration": float(val_meta["duration"]),
                "codec": val_meta["codec"],
                "mean_volume_db": val_meta["mean_volume_db"],
                "source_url": url,
            }
        except Exception as e:
            last_error = str(e)
            log(f"⚠️ Recitation download attempt failed ({url}): {e}", level="WARNING")

    raise RuntimeError(
        f"Failed to acquire authentic Qur'an recitation for {surah}:{ayah}: {last_error}. "
        "Generation aborted. Fake or synthetic audio is strictly prohibited."
    )


def prepare_quran_recitation(item: Dict[str, Any]) -> Dict[str, Any]:
    """
    Retrieve and validate authentic Qur'anic recitation for the given verse.
    Enforces that:
    1. A valid Surah and Ayah reference is parsed.
    2. Recitation audio is authentic (Alafasy), decodable, and audible.
    3. Background music is strictly prohibited.
    """
    surah, ayah = extract_ayah_reference(item)
    destination = QURAN_AUDIO_DIR / f"{surah:03d}_{ayah:03d}_{QURAN_AUDIO_EDITION}.mp3"

    if destination.is_file():
        try:
            val_meta = validate_audio_file(destination, min_bytes=5000, min_mean_volume_db=-45.0)
            result = {
                "audio_path": str(destination),
                "duration": float(val_meta["duration"]),
                "codec": val_meta["codec"],
                "mean_volume_db": val_meta["mean_volume_db"],
            }
            log(f"📖 Qur'an recitation cache verified: Surah {surah}:{ayah} ({result['duration']:.2f}s).")
        except Exception as exc:
            log(f"Cached Qur'an recitation failed validation; replacing it: {exc}", level="WARNING")
            destination.unlink(missing_ok=True)
            result = _download_recitation(surah, ayah, destination)
    else:
        result = _download_recitation(surah, ayah, destination)

    result.update({
        "track_id": f"quran_{surah:03d}_{ayah:03d}_{QURAN_AUDIO_EDITION}",
        "track_title": f"Qur'an {surah}:{ayah} — Mishary Rashid Alafasy",
        "audio_path": str(destination),
        "start_time": 0.0,
        "end_time": float(result["duration"]),
        "duration": float(result["duration"]),
        "volume": 1.0,
        "highlight_label": f"Surah {surah}:{ayah} Complete Recitation",
        "attribution": "",
        "license_status": "AUTHENTIC_QURAN_RECITATION",
        "mood": "quran_recitation",
        "is_quran_recitation": True,
        "loop": False,
        "preserve_original": True,
        "surah_number": surah,
        "ayah_number": ayah,
    })
    return result


# Backward compatibility alias
get_quran_recitation = prepare_quran_recitation
