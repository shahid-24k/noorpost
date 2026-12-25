"""
pipeline.py — Restored Master Pipeline (May Workflow + UmmahAPI / Sunnah.com + Audio Engine)
NoorPost v2.3

Workflow:
CONTENT SELECTION (UmmahAPI Primary -> Sunnah.com Secondary -> SQLite Local Fallback)
-> AUTHENTIC CONTENT VERIFICATION (Quran, Sahih Bukhari, Sahih Muslim only)
-> MAY-STYLE VIDEO GENERATION + PERSONAL AUDIO / QURAN RECITATION
-> FINAL VIDEO & AUDIO VALIDATION (Fail-Closed)
-> BINARY DEDUPLICATION (Dropbox content_hash & PublicationLedger)
-> DROPBOX (/NoorPost/ + /NoorPost_Outbox/<hash>.ready.json)
-> MAKE.COM (Scenario 4329862)
-> INSTAGRAM REELS
"""

import json
import math
import random
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import config
from logger import log
from content_db import AUTHENTIC_CONTENT
from duas_db import DUAS, CAPTION_TEMPLATES
from categories import resolve_category
from database import (
    init_db,
    sync_duas,
    upsert_content_item,
    get_next_authentic_content,
    is_recent_duplicate,
    is_duplicate_caption,
    record_video,
    update_video_status,
    record_publication,
    start_scheduler_run,
    finish_scheduler_run,
)
from caption_engine import generate_caption
from video_generator import generate_video
from ummah_api import ummah_api
from sunnah_api import sunnah_client
from nasheed_engine import nasheed_engine
from quran_audio import get_quran_recitation, is_quranic_content
from instagram import post_reel
from publisher.deduplication import compute_dropbox_content_hash


def select_content(
    category: Optional[str] = None,
    categories_list: Optional[List[str]] = None,
    force_sahih_hadith: bool = False,
    prefer_ummah: bool = True,
) -> Dict[str, Any]:
    """
    Select verified authentic Islamic content with strict duplicate prevention.
    1. Primary: UmmahAPI (Quran, Sahih al-Bukhari, Sahih Muslim).
    2. Secondary: Sunnah.com API (Sahih Bukhari / Muslim).
    3. Tertiary: Local verified SQLite pool with strict_sahih_only=True.
    """
    init_db()
    sync_duas(AUTHENTIC_CONTENT)


    if prefer_ummah:
        try:
            ummah_item = None
            if force_sahih_hadith or category == "prophetic_hadith":
                log("[UmmahAPI] Querying verified Sahih Hadith (bukhari)...")
                raw = ummah_api.get_random_hadith("bukhari")
                if raw:
                    ummah_item = ummah_api.format_hadith_record(raw["collection"], raw["hadith_number"])
            elif category == "quranic_verses":
                log("[UmmahAPI] Querying verified Qur'an verse...")
                raw = ummah_api.get_random_ayah()
                if raw:
                    ummah_item = ummah_api.format_quran_record(raw["surah_number"], raw["ayah_number"])
            elif category is None:
                choice = random.choice(["quran", "bukhari", "curated_muslim"])
                if choice == "quran":
                    log("[UmmahAPI] Rotating: Querying verified Qur'an verse...")
                    raw = ummah_api.get_random_ayah()
                    if raw:
                        ummah_item = ummah_api.format_quran_record(raw["surah_number"], raw["ayah_number"])
                elif choice == "bukhari":
                    log("[UmmahAPI] Rotating: Querying verified Sahih Hadith (bukhari)...")
                    raw = ummah_api.get_random_hadith("bukhari")
                    if raw:
                        ummah_item = ummah_api.format_hadith_record(raw["collection"], raw["hadith_number"])
                else:
                    log("Rotating to curated Sunnah.com-verified Sahih Muslim & Dua pool.")

            if ummah_item:
                ok, reason = ummah_api.verify_content_item(ummah_item)
                if ok:
                    row_id = upsert_content_item(ummah_item)
                    ummah_item["id"] = row_id
                    if not is_recent_duplicate(row_id, hours=24):
                        log(f"Selected Verified Content (UmmahAPI): [{ummah_item['source']}]")
                        return ummah_item
                    log(f"ℹ  UmmahAPI item {ummah_item['source']} was recently published; rotating to fallback pool.")
                else:
                    log(f"UmmahAPI verification rejected candidate: {reason}", level="WARNING")
        except Exception as e:
            log(f"UmmahAPI query failed or offline ({e}); proceeding to secondary/database fallback.", level="WARNING")


    if force_sahih_hadith or category == "prophetic_hadith":
        if sunnah_client.is_configured():
            try:
                log("Querying Sunnah.com API for verified Sahih Hadith...")
                raw_hadith = sunnah_client.get_random_hadith("bukhari") or sunnah_client.get_random_hadith("muslim")
                if raw_hadith:
                    hadith_item = sunnah_client.format_hadith_record(raw_hadith)
                    if hadith_item:
                        row_id = upsert_content_item(hadith_item)
                        hadith_item["id"] = row_id
                        if not is_recent_duplicate(row_id, hours=24):
                            log(f"Selected Verified Sahih Hadith (Sunnah.com): [{hadith_item['source']}]")
                            return hadith_item
            except Exception as e:
                log(f"Sunnah.com API query failed ({e}); falling back to local canonical database.", level="WARNING")
        category = "prophetic_hadith"


    item = get_next_authentic_content(
        category=category,
        categories_list=categories_list,
        exclude_recent_hours=24,
        require_approved=True,
        strict_sahih_only=True,
    )
    content_id = item["id"]
    if is_recent_duplicate(content_id, hours=24):
        log(f"Content #{content_id} recently published; selecting next non-recent item...", level="WARNING")
        item = get_next_authentic_content(
            category=category,
            categories_list=categories_list,
            exclude_recent_hours=48,
            require_approved=True,
            strict_sahih_only=True,
        )

    cat_name = item.get("category", "daily_duas")
    content_type = item.get("type", item.get("dua_type", "Authentic Content"))
    log(f"Selected Authentic Content: [{cat_name}] [{content_type}] {item['source']}")
    return item


def build_caption(content: Dict[str, Any], caption_style: Optional[str] = None) -> str:
    """
    Generate English-only structured captions via caption_engine.generate_caption():
    - Qur'anic verses: reference only (no Arabic, no translation repetition)
    - Duas & Hadiths: English translation + reference + Save/Share CTA
    """
    caption = generate_caption(content, style=caption_style)
    if is_duplicate_caption(caption) and not caption_style:
        for alt_style in ("reflective", "educational", "daily_dua", "short"):
            candidate = generate_caption(content, style=alt_style)
            if not is_duplicate_caption(candidate):
                caption = candidate
                break

    log("Caption generated.")
    return caption


def generate_media(
    dua: Dict[str, Any],
    caption: str,
    theme: Optional[str] = None,
    layout: Optional[str] = None,
    preset: Optional[str] = None,
    duration: Optional[int] = None,
    script_style: Optional[str] = None,
    enable_audio: bool = True,
) -> Dict[str, Any]:
    """Generate 1080x1920 May video with verified Quran or personal mood audio."""
    cat_key = dua.get("category", "daily_duas")
    theme_name = theme or getattr(config, "THEME_MODE", "dark-gold") or "dark-gold"
    preset_name = preset or getattr(config, "DEFAULT_PRESET", "balanced")
    video_dur = float(duration) if duration is not None else float(getattr(config, "VIDEO_DURATION", 15))

    if not enable_audio:
        raise RuntimeError("Audio cannot be disabled for a publishable NoorPost Reel.")

    if is_quranic_content(dua):
        audio_info = get_quran_recitation(dua)
        if audio_info.get("duration"):

            video_dur = max(5.0, float(audio_info["duration"]))
        if audio_info.get("timing_segments") and not dua.get("timing_segments"):
            dua = dict(dua)
            dua["timing_segments"] = audio_info["timing_segments"]
    else:
        audio_info = nasheed_engine.prepare_audio_for_video(dua, float(video_dur))
        if not audio_info or not audio_info.get("audio_path"):
            raise RuntimeError(f"No valid personal audio available for '{dua.get('source')}'.")

    video_path, preview_path = generate_video(
        content=dua,
        theme=theme_name,
        layout=layout,
        preset=preset_name,
        duration=video_dur if duration is not None or is_quranic_content(dua) else None,
        enable_audio=enable_audio,
        audio_info=audio_info,
    )

    from thumbnail_engine import (
        detect_thumbnail_category,
        generate_thumbnail,
        generate_thumbnail_title,
        validate_thumbnail,
    )
    from video_generator import validate_video_file
    from audio_manager import validate_mp4_audio

    thumb_category = detect_thumbnail_category(dua)
    thumb_title = generate_thumbnail_title(dua, thumb_category)
    vp = Path(video_path)
    cover_path = str(vp.with_name(f"{vp.stem}_cover.jpg"))
    generate_thumbnail(dua, output_path=cover_path, category_override=thumb_category, title_override=thumb_title)
    t_ok, t_err, t_meta = validate_thumbnail(cover_path)
    if not t_ok:
        raise RuntimeError(f"Thumbnail quality validation failed: {t_err}")

    v_ok, v_err, v_meta = validate_video_file(video_path)
    a_ok, a_err, a_meta = validate_mp4_audio(video_path)
    if not v_ok or not a_ok:
        raise RuntimeError(f"Media validation failed: video={v_err}, audio={a_err}")

    src_text = str(dua.get("source", "")).strip()
    if not src_text or not str(dua.get("arabic", "")).strip() or not caption.strip():
        raise RuntimeError("Quality gate failed: missing source, Arabic text, or caption.")

    metadata_path = str(vp.with_name(f"{vp.stem}_metadata.json"))
    metadata_payload = {
        "category": thumb_category,
        "pipeline_category": cat_key,
        "title": thumb_title,
        "arabic": dua.get("arabic", ""),
        "transliteration": dua.get("transliteration", ""),
        "translation": dua.get("translation", ""),
        "explanation": dua.get("commentary", ""),
        "source": src_text,
        "reference_number": dua.get("hadith_number") or dua.get("verse_number") or src_text,
        "authenticity_grading": dua.get("grading", ""),
        "suggested_thumbnail_title": thumb_title,
        "caption_hook": caption.splitlines()[0] if caption else "",
        "hashtags": [w for w in caption.split() if w.startswith("#")],
        "video_path": video_path,
        "cover_path": cover_path,
        "preview_path": preview_path,
        "audio_validation": a_meta,
        "video_validation": v_meta,
        "thumbnail_validation": t_meta,
    }
    Path(metadata_path).write_text(json.dumps(metadata_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    video_id = record_video(
        dua_id=dua.get("id") or 1,
        video_path=video_path,
        preview_path=preview_path,
        caption=caption,
        theme=theme_name,
        font=getattr(config, "FONT_MODE", "amiri"),
        duration=int(round(video_dur)),
        layout=layout or "may",
        preset=preset_name,
        category=cat_key,
    )

    return {
        "video_id": video_id,
        "video_path": video_path,
        "cover_path": cover_path,
        "metadata_path": metadata_path,
        "preview_path": preview_path,
        "theme": theme_name,
        "preset": preset_name,
        "category": cat_key,
        "thumbnail_category": thumb_category,
        "thumbnail_title": thumb_title,
        "audio_info": audio_info,
    }


def publish_media(video_id: int, video_path: str, caption: str, dua: Dict[str, Any]) -> Dict[str, Any]:
    """Upload validated video and caption to Dropbox for Make.com scenario 4329862."""
    results: Dict[str, Any] = {}
    log("Initiating Dropbox -> Make.com handoff (Scenario 4329862)...")
    try:
        ig_res = post_reel(video_path, caption)
        results["instagram"] = ig_res
        platform = ig_res.get("platform", "dropbox_make")
        ledger_status = str(ig_res.get("ledger_status", "")).upper()

        if platform == "instagram_direct" and ig_res.get("success") and ledger_status == "PUBLISHED":
            pub_status = "published"
            rec_status = "success"
        elif ig_res.get("success") and platform in ("dropbox_make", "dropbox_storage"):
            pub_status = "ready_for_make"
            rec_status = "ready_for_make"
        elif ledger_status == "PUBLISH_UNKNOWN":
            pub_status = "publish_unknown"
            rec_status = "publish_unknown"
        elif ledger_status in ("NEEDS_RECONCILIATION", "PUBLISHED_NEEDS_RECONCILIATION"):
            pub_status = "needs_reconciliation"
            rec_status = "needs_reconciliation"
        else:
            pub_status = "failed"
            rec_status = "failed"

        record_publication(
            video_id=video_id,
            platform=platform,
            status=rec_status,
            remote_url=ig_res.get("url"),
            remote_id=ig_res.get("remote_id"),
            error_message=ig_res.get("error"),
        )
    except Exception as e:
        log(f"Dropbox handoff exception: {e}", level="ERROR")
        results["instagram"] = {"success": False, "error": str(e)}
        pub_status = "failed"
        record_publication(video_id=video_id, platform="dropbox_make", status="failed", error_message=str(e))

    update_video_status(video_id, pub_status)

    try:
        from youtube import upload_short
        yt_res = upload_short(video_path, dua, caption)
        results["youtube"] = yt_res
        if yt_res.get("success"):
            record_publication(
                video_id=video_id,
                platform="youtube",
                status="success",
                remote_url=yt_res.get("url"),
                remote_id=yt_res.get("remote_id"),
            )
    except Exception as e:
        log(f"YouTube Shorts upload skipped/failed: {e}", level="WARNING")

    return results


def run_pipeline(
    job_id: Optional[str] = None,
    category: Optional[str] = None,
    categories_list: Optional[List[str]] = None,
    caption_style: Optional[str] = None,
    script_style: Optional[str] = None,
    theme: Optional[str] = None,
    layout: Optional[str] = None,
    preset: Optional[str] = None,
    duration: Optional[int] = None,
    force_sahih_hadith: bool = False,
    enable_audio: bool = True,
    dry_run: bool = False,
    roblox_mode: bool = False,
    roblox_story_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute complete NoorPost May-restored pipeline cycle (or Roblox 3D Story mode)."""
    run_id = start_scheduler_run(job_id) if job_id else None
    log("=" * 60)
    log(f"NoorPost Pipeline started at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    log("=" * 60)

    try:
        if roblox_mode:
            from roblox_stories import select_roblox_story
            from roblox_3d_renderer import generate_roblox_reel
            from thumbnail_engine import detect_thumbnail_category, generate_thumbnail, generate_thumbnail_title, validate_thumbnail
            from video_generator import validate_video_file
            from audio_manager import validate_mp4_audio

            dua = select_roblox_story(roblox_story_id)
            if duration is not None:
                dua["duration"] = float(duration)
            caption = build_caption(dua, caption_style=caption_style)
            video_path, preview_path = generate_roblox_reel(dua, fps=24)

            thumb_category = detect_thumbnail_category(dua)
            thumb_title = generate_thumbnail_title(dua, thumb_category)
            vp = Path(video_path)
            cover_path = str(vp.with_name(f"{vp.stem}_cover.jpg"))
            generate_thumbnail(dua, output_path=cover_path, category_override=thumb_category, title_override=thumb_title)
            validate_thumbnail(cover_path)
            _, _, v_meta = validate_video_file(video_path)
            _, _, a_meta = validate_mp4_audio(video_path)

            video_id = record_video(
                dua_id=1,
                video_path=video_path,
                preview_path=preview_path,
                caption=caption,
                theme="roblox-3d",
                font="segoe",
                duration=int(round(float(dua.get("duration", 15.0)))),
                layout="roblox_3d",
                preset=preset or "balanced",
                category=dua.get("category", "prophetic_hadith"),
            )
            media = {
                "video_id": video_id,
                "video_path": video_path,
                "cover_path": cover_path,
                "preview_path": preview_path,
                "thumbnail_category": thumb_category,
                "thumbnail_title": thumb_title,
                "audio_info": {"source": "roblox_3d"},
            }
        else:
            dua = select_content(
                category=category,
                categories_list=categories_list,
                force_sahih_hadith=force_sahih_hadith,
            )

            caption = build_caption(dua, caption_style=caption_style)

            media = generate_media(
                dua=dua,
                caption=caption,
                theme=theme,
                layout=layout,
                preset=preset,
                duration=duration,
                script_style=script_style,
                enable_audio=enable_audio,
            )
        video_id = media["video_id"]
        video_path = media["video_path"]
        preview_path = media["preview_path"]


        content_hash = compute_dropbox_content_hash(Path(video_path))
        try:
            from publisher.ledger import PublicationLedger
            state_file = Path("assets/state/noorpost_state.json")
            if state_file.exists():
                ledger = PublicationLedger()
                with open(state_file, "r", encoding="utf-8") as f:
                    ledger.load_from_dict(json.load(f))
                if content_hash in ledger.get_published_sha256_set():
                    log(f"Binary content_hash already published ({content_hash}); blocking duplicate upload.", level="ERROR")
                    if run_id:
                        finish_scheduler_run(run_id, status="duplicate_blocked", video_id=video_id)
                    return {
                        "status": "duplicate_blocked",
                        "video_id": video_id,
                        "video_path": video_path,
                        "preview_path": preview_path,
                        "content_hash": content_hash,
                    }
        except Exception as e:
            log(f"Warning checking ledger deduplication: {e}", level="WARNING")


        if getattr(config, "REQUIRE_APPROVAL", False):
            log(f"⏸  REQUIRE_APPROVAL enabled. Video saved locally: {video_path}")
            if run_id:
                finish_scheduler_run(run_id, status="pending_approval", video_id=video_id)
            return {
                "status": "pending_approval",
                "video_id": video_id,
                "video_path": video_path,
                "preview_path": preview_path,
                "content_hash": content_hash,
                "caption": caption,
                "content": dua,
                "audio_info": media.get("audio_info"),
            }

        if dry_run or getattr(config, "PREVIEW_ONLY", False):
            log(f"ℹ  Safe/preview mode active. Generated locally without uploading: {video_path}")
            if run_id:
                finish_scheduler_run(run_id, status="preview_only", video_id=video_id)
            return {
                "status": "preview_only",
                "dry_run": True,
                "video_id": video_id,
                "video_path": video_path,
                "cover_path": media.get("cover_path"),
                "metadata_path": media.get("metadata_path"),
                "preview_path": preview_path,
                "content_hash": content_hash,
                "caption": caption,
                "content": dua,
                "thumbnail_category": media.get("thumbnail_category"),
                "thumbnail_title": media.get("thumbnail_title"),
                "audio_info": media.get("audio_info"),
            }


        pub_results = publish_media(video_id, video_path, caption, dua)
        ig_ok = pub_results.get("instagram", {}).get("success", False)

        log("=" * 60)
        log(f"Dropbox -> Make.com: {'SUCCESS' if ig_ok else 'FAILED'}")
        log("Cycle complete — بارك الله فيك")
        log("=" * 60)

        if run_id:
            finish_scheduler_run(run_id, status="completed", video_id=video_id)

        return {
            "status": "completed",
            "video_id": video_id,
            "video_path": video_path,
            "preview_path": preview_path,
            "content_hash": content_hash,
            "caption": caption,
            "content": dua,
            "audio_info": media.get("audio_info"),
            "publishing": pub_results,
        }
    except Exception as e:
        log(f"Pipeline failed: {e}", level="ERROR")
        if run_id:
            finish_scheduler_run(run_id, status="failed", error_message=str(e))
        raise
