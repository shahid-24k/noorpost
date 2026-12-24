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
QURAN_TIMING_CACHE_FILE = config.BASE_DIR / "assets" / "cache" / "quran_timing_cache.json"


def fetch_quran_timing_segments(
    surah: int,
    ayah: int,
    duration: float,
    translation_hint: str = "",
    allow_single: bool = False,
) -> list:
    """
    Fetch real Mishary Alafasy word-level timestamps and word-aligned Arabic,
    transliteration, and English meaning from Quran.com v4 API (with disk cache).
    Returns a list of phrase dicts [{arabic, transliteration, translation, start, end}]
    or [] if unavailable.
    """
    import json

    cache_key = f"{int(surah)}:{int(ayah)}"
    cache: dict = {}
    if QURAN_TIMING_CACHE_FILE.is_file():
        try:
            cache = json.loads(QURAN_TIMING_CACHE_FILE.read_text(encoding="utf-8"))
        except Exception:
            cache = {}

    entry = cache.get(cache_key)
    if not isinstance(entry, dict) or not entry.get("words") or not entry.get("ts"):
        try:
            rec_url = f"https://api.quran.com/api/v4/chapter_recitations/7/{int(surah)}?segments=true"
            w_url = f"https://api.quran.com/api/v4/verses/by_key/{int(surah)}:{int(ayah)}?words=true&word_fields=text_uthmani"
            req1 = urllib.request.Request(rec_url, headers={"User-Agent": "NoorPost/2.3"})
            req2 = urllib.request.Request(w_url, headers={"User-Agent": "NoorPost/2.3"})
            with urllib.request.urlopen(req1, timeout=10) as r1:
                rec_data = json.loads(r1.read().decode("utf-8"))
            with urllib.request.urlopen(req2, timeout=10) as r2:
                w_data = json.loads(r2.read().decode("utf-8"))

            ts_list = (rec_data.get("audio_file") or {}).get("timestamps") or []
            ts_entry = next((t for t in ts_list if t.get("verse_key") == cache_key), None)
            words_raw = (w_data.get("verse") or {}).get("words") or []
            words = [w for w in words_raw if w.get("char_type_name") == "word"]
            if not ts_entry or not words or not ts_entry.get("segments"):
                return []

            entry = {
                "ts": {
                    "timestamp_from": ts_entry.get("timestamp_from", 0),
                    "timestamp_to": ts_entry.get("timestamp_to", 0),
                    "segments": ts_entry.get("segments", []),
                },
                "words": [
                    {
                        "pos": int(w.get("position", idx + 1)),
                        "arabic": str(w.get("text_uthmani") or "").strip(),
                        "transliteration": str((w.get("transliteration") or {}).get("text") or "").strip(),
                        "translation": str((w.get("translation") or {}).get("text") or "").strip(),
                    }
                    for idx, w in enumerate(words)
                ],
            }
            QURAN_TIMING_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
            cache[cache_key] = entry
            QURAN_TIMING_CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:
            log(f"Quran.com timing lookup skipped ({cache_key}): {exc}", level="INFO")
            return []

    words = entry["words"]
    ts_from = float(entry["ts"].get("timestamp_from", 0))
    segs = entry["ts"].get("segments") or []

    word_times = {}
    for seg in segs:
        if isinstance(seg, list) and len(seg) >= 3:
            wpos = int(seg[0])
            s_sec = max(0.0, (float(seg[1]) - ts_from) / 1000.0)
            e_sec = max(s_sec + 0.05, (float(seg[2]) - ts_from) / 1000.0)
            if wpos in word_times:
                word_times[wpos] = (min(word_times[wpos][0], s_sec), max(word_times[wpos][1], e_sec))
            else:
                word_times[wpos] = (s_sec, e_sec)

    # Group words at Qur'anic waqf pause marks (ۖ ۗ ۚ ۛ ۙ) into readable phrases
    waqf_groups = []
    cur_group = []
    for w in words:
        cur_group.append(w)
        if any(mark in w["arabic"] for mark in ("ۖ", "ۗ", "ۚ", "ۛ", "ۙ")):
            waqf_groups.append(cur_group)
            cur_group = []
    if cur_group:
        waqf_groups.append(cur_group)

    phrases_words = []
    for grp in waqf_groups:
        if len(grp) > 10:
            sub_n = max(2, (len(grp) + 7) // 8)
            for i in range(sub_n):
                s_i = round(i * len(grp) / sub_n)
                e_i = round((i + 1) * len(grp) / sub_n)
                if grp[s_i:e_i]:
                    phrases_words.append(grp[s_i:e_i])
        else:
            phrases_words.append(grp)

    if len(phrases_words) <= 1 and not allow_single:
        return []

    body_start = 0.0
    body_end = max(body_start + 1.0, float(duration) - 0.35)

    en_clauses = []
    if translation_hint and translation_hint.strip():
        en_clauses = [c.strip() for c in re.split(r"(?<=[.;?!,])\s+", translation_hint.strip()) if c.strip()]
    use_exact_clauses = len(en_clauses) == len(phrases_words)

    out = []
    prev_end = body_start
    for idx, grp in enumerate(phrases_words):
        times = [word_times[w["pos"]] for w in grp if w["pos"] in word_times]
        if times:
            raw_s = min(t[0] for t in times)
            raw_e = max(t[1] for t in times)
        else:
            raw_s = prev_end
            raw_e = prev_end + (body_end - body_start) / len(phrases_words)

        p_start = prev_end if idx > 0 else max(body_start, raw_s)
        p_end = min(body_end, max(p_start + 0.6, raw_e))
        if idx == len(phrases_words) - 1:
            p_end = body_end
        prev_end = p_end

        ar_text = " ".join(w["arabic"] for w in grp).strip()
        tr_text = " ".join(w["transliteration"] for w in grp if w["transliteration"]).strip()
        if use_exact_clauses:
            en_text = en_clauses[idx]
        else:
            raw_en = " ".join(w["translation"] for w in grp if w["translation"]).strip()
            en_text = re.sub(r"[\[\]\(\)]", "", raw_en)
            en_text = re.sub(r"\s{2,}", " ", en_text).strip()

        out.append({
            "arabic": ar_text,
            "transliteration": tr_text,
            "translation": en_text,
            "start": round(p_start, 3),
            "end": round(p_end, 3),
        })

    return out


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
            log(f"⬇  Downloading authentic Qur'an recitation ({surah}:{ayah}) from {url}...")
            req = urllib.request.Request(url, headers={"User-Agent": "NoorPost/2.3"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                content = resp.read()


            if url.endswith(QURAN_AUDIO_EDITION):
                import json
                payload = json.loads(content.decode("utf-8"))
                if payload.get("code") == 200 and isinstance(payload.get("data"), dict):
                    audio_url = payload["data"].get("audio")
                    if audio_url:
                        log(f"⬇  Fetching recitation stream from: {audio_url}")
                        audio_req = urllib.request.Request(audio_url, headers={"User-Agent": "NoorPost/2.3"})
                        with urllib.request.urlopen(audio_req, timeout=25) as a_resp:
                            content = a_resp.read()

            if len(content) < 5000:
                raise RuntimeError(f"Recitation response too small ({len(content)} bytes).")

            destination.parent.mkdir(parents=True, exist_ok=True)
            temp_dest = destination.with_suffix(destination.suffix + ".download")
            with open(temp_dest, "wb") as f:
                f.write(content)


            val_meta = validate_audio_file(temp_dest, min_bytes=5000, min_mean_volume_db=-45.0)
            temp_dest.replace(destination)
            log(f"Verified authentic Qur'an recitation: Surah {surah}:{ayah} ({val_meta['duration']:.2f}s).")
            return {
                "audio_path": str(destination),
                "duration": float(val_meta["duration"]),
                "codec": val_meta["codec"],
                "mean_volume_db": val_meta["mean_volume_db"],
                "source_url": url,
            }
        except Exception as e:
            last_error = str(e)
            log(f"Recitation download attempt failed ({url}): {e}", level="WARNING")

    raise RuntimeError(
        f"Failed to acquire authentic Qur'an recitation for {surah}:{ayah}: {last_error}. "
        "Generation aborted. Fake or synthetic audio is strictly prohibited."
    )


def extract_ayah_range(item: Dict[str, Any]) -> Tuple[int, int, int]:
    """
    Extract (surah_number, start_ayah, end_ayah) from content item fields or source string.
    Supports ranges like 'Qur'an 20:25-28' as well as single ayahs 'Qur'an 2:255'.
    """
    candidates = [
        str(item.get("source", "")),
        str(item.get("source_url", "")),
        str(item.get("reference", "")),
        str(item.get("verse_key", "")),
        str(item.get("type", "")),
    ]
    for candidate in candidates:
        m_range = re.search(
            r"(?:qur['’]?an|surah)?\s*(\d{1,3})\s*[:：/ ]\s*(\d{1,3})\s*[-–]\s*(\d{1,3})",
            candidate,
            re.IGNORECASE,
        )
        if m_range:
            s_num = int(m_range.group(1))
            a_start = int(m_range.group(2))
            a_end = int(m_range.group(3))
            if 1 <= s_num <= 114 and 1 <= a_start <= a_end:
                return s_num, a_start, a_end

    s_num, a_num = extract_ayah_reference(item)
    return s_num, a_num, a_num


def _get_or_download_single_ayah(surah: int, ayah: int) -> Tuple[Path, Dict[str, Any]]:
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
            log(f"Qur'an recitation cache verified: Surah {surah}:{ayah} ({result['duration']:.2f}s).")
            return destination, result
        except Exception as exc:
            log(f"Cached Qur'an recitation failed validation; replacing it: {exc}", level="WARNING")
            destination.unlink(missing_ok=True)
    result = _download_recitation(surah, ayah, destination)
    return destination, result


def prepare_quran_recitation(item: Dict[str, Any]) -> Dict[str, Any]:
    """
    Retrieve and validate authentic Qur'anic recitation for the given verse or verse range.
    Enforces that:
    1. A valid Surah and Ayah (or Ayah range) reference is parsed.
    2. Recitation audio is authentic (Alafasy), decodable, and audible.
    3. Background music is strictly prohibited.
    """
    surah, start_ayah, end_ayah = extract_ayah_range(item)

    if end_ayah > start_ayah and (end_ayah - start_ayah) <= 10:
        destination = QURAN_AUDIO_DIR / f"{surah:03d}_{start_ayah:03d}_{end_ayah:03d}_{QURAN_AUDIO_EDITION}.mp3"
        ayah_parts = []
        for a_num in range(start_ayah, end_ayah + 1):
            p_path, p_meta = _get_or_download_single_ayah(surah, a_num)
            ayah_parts.append((a_num, p_path, float(p_meta["duration"])))

        if not destination.is_file():
            import shutil
            import subprocess
            ffmpeg = shutil.which("ffmpeg")
            if not ffmpeg:
                raise RuntimeError("ffmpeg is required to concatenate multi-ayah Qur'an recitations.")
            cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
            for _, p_path, _ in ayah_parts:
                cmd.extend(["-i", str(p_path)])
            n_parts = len(ayah_parts)
            streams = "".join(f"[{i}:a]" for i in range(n_parts))
            cmd.extend([
                "-filter_complex", f"{streams}concat=n={n_parts}:v=0:a=1[outa]",
                "-map", "[outa]", "-c:a", "libmp3lame", "-b:a", f"{QURAN_AUDIO_BITRATE}k",
                str(destination),
            ])
            subprocess.run(cmd, check=True, capture_output=True, timeout=60)

        val_meta = validate_audio_file(destination, min_bytes=5000, min_mean_volume_db=-45.0)
        result = {
            "audio_path": str(destination),
            "duration": float(val_meta["duration"]),
            "codec": val_meta["codec"],
            "mean_volume_db": val_meta["mean_volume_db"],
        }

        timing_segments = []
        offset = 0.0
        body_end = max(1.45, float(result["duration"]) - 0.35)
        for idx_a, (a_num, _, a_dur) in enumerate(ayah_parts):
            sub_segs = fetch_quran_timing_segments(
                surah=surah,
                ayah=a_num,
                duration=a_dur,
                allow_single=True,
            )
            for s in sub_segs:
                s_start = max(0.45, offset + float(s["start"]) - (0.45 if idx_a > 0 else 0.0))
                s_end = min(body_end, offset + float(s["end"]))
                if idx_a == len(ayah_parts) - 1 and s is sub_segs[-1]:
                    s_end = body_end
                timing_segments.append({
                    "arabic": s["arabic"],
                    "transliteration": s["transliteration"],
                    "translation": s["translation"],
                    "start": round(s_start, 3),
                    "end": round(max(s_start + 0.5, s_end), 3),
                })
            offset += a_dur
        ref_label = f"Surah {surah}:{start_ayah}-{end_ayah}"
        track_id = f"quran_{surah:03d}_{start_ayah:03d}_{end_ayah:03d}_{QURAN_AUDIO_EDITION}"
        track_title = f"Qur'an {surah}:{start_ayah}-{end_ayah} — Mishary Rashid Alafasy"
    else:
        destination, result = _get_or_download_single_ayah(surah, start_ayah)
        timing_segments = fetch_quran_timing_segments(
            surah=surah,
            ayah=start_ayah,
            duration=float(result["duration"]),
            translation_hint=str(item.get("translation", "")),
        )
        ref_label = f"Surah {surah}:{start_ayah}"
        track_id = f"quran_{surah:03d}_{start_ayah:03d}_{QURAN_AUDIO_EDITION}"
        track_title = f"Qur'an {surah}:{start_ayah} — Mishary Rashid Alafasy"

    result.update({
        "track_id": track_id,
        "track_title": track_title,
        "audio_path": str(destination),
        "start_time": 0.0,
        "end_time": float(result["duration"]),
        "duration": float(result["duration"]),
        "volume": 1.0,
        "highlight_label": f"{ref_label} Complete Recitation",
        "attribution": "",
        "license_status": "AUTHENTIC_QURAN_RECITATION",
        "mood": "quran_recitation",
        "is_quran_recitation": True,
        "loop": False,
        "preserve_original": True,
        "surah_number": surah,
        "ayah_number": start_ayah,
        "timing_segments": timing_segments,
    })
    return result


get_quran_recitation = prepare_quran_recitation
