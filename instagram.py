"""
instagram.py — Cloud publishing & Instagram integration for NoorPost Ultimate
Uploads videos and captions to Dropbox (for Make.com auto-publishing)
and optionally supports direct Instagram Graph API publication.
Includes network retry handling and security protections.
"""

import time
import json
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional

import config
from logger import log

def _to_direct_dropbox_url(url: str) -> str:
    """Convert a Dropbox shared web link (?dl=0) to a direct raw media URL (?raw=1)."""
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return url
    import re
    if re.search(r"([?&])dl=[01]\b", url):
        return re.sub(r"([?&])dl=[01]\b", r"\1raw=1", url, count=1)
    if "raw=1" not in url:
        sep = "&" if "?" in url else "?"
        return f"{url}{sep}raw=1"
    return url


def get_dropbox_client():
    """Build authenticated Dropbox client using refresh token."""
    import dropbox
    if not config.DROPBOX_REFRESH_TOKEN and not config.DROPBOX_ACCESS_TOKEN:
        raise ValueError("Dropbox credentials missing. Set DROPBOX_REFRESH_TOKEN or DROPBOX_ACCESS_TOKEN in .env")

    if config.DROPBOX_REFRESH_TOKEN and config.DROPBOX_APP_KEY and config.DROPBOX_APP_SECRET:
        return dropbox.Dropbox(
            oauth2_refresh_token=config.DROPBOX_REFRESH_TOKEN,
            app_key=config.DROPBOX_APP_KEY,
            app_secret=config.DROPBOX_APP_SECRET,
        )
    return dropbox.Dropbox(config.DROPBOX_ACCESS_TOKEN)

def _get_or_create_shared_link(dbx, dropbox_path: str) -> str:
    """Reuse an existing Dropbox shared link before creating a new one; never revoke working links."""
    try:
        links = dbx.sharing_list_shared_links(path=dropbox_path, direct_only=True)
        if getattr(links, "links", None):
            return _to_direct_dropbox_url(links.links[0].url)
    except Exception:
        pass
    try:
        link = dbx.sharing_create_shared_link_with_settings(dropbox_path)
        return _to_direct_dropbox_url(link.url)
    except Exception:
        try:
            links = dbx.sharing_list_shared_links(path=dropbox_path)
            if getattr(links, "links", None):
                return _to_direct_dropbox_url(links.links[0].url)
        except Exception:
            pass
    return dropbox_path


def _is_conflict_error(exc: Exception) -> bool:
    return "conflict" in str(exc).lower()


def _upload_no_overwrite(
    dbx,
    data: bytes,
    remote_path: str,
    expected_size: int,
    expected_content_hash: str = "",
):
    """Upload bytes using WriteMode('add') (no overwrite) and verify remote size and content_hash."""
    import dropbox
    meta = dbx.files_upload(data, remote_path, mode=dropbox.files.WriteMode("add"))
    if hasattr(meta, "size") and isinstance(meta.size, int) and expected_size > 0:
        if meta.size != expected_size:
            raise RuntimeError(f"Uploaded size mismatch for {remote_path}: local {expected_size} vs remote {meta.size}")
    if (
        expected_content_hash
        and hasattr(meta, "content_hash")
        and isinstance(meta.content_hash, str)
        and meta.content_hash != expected_content_hash
    ):
        raise RuntimeError(
            f"Uploaded content_hash mismatch for {remote_path}: local {expected_content_hash} vs remote {meta.content_hash}"
        )
    return meta


def upload_to_dropbox(
    video_path: str,
    caption: str,
    max_retries: int = 3,
    mode: str = "live",
    batch_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Upload video and caption text to Dropbox with retry handling and write
    <hash>.ready.json manifest marker to /NoorPost_Outbox last with no overwrite.
    Returns:
        {"success": True, "url": "...", "path": "...", "content_hash": "..."} or {"success": False, "error": "..."}
    """
    import dropbox
    from publisher.deduplication import (
        compute_dropbox_content_hash,
        compute_file_sha256,
        compute_caption_hash,
    )

    from caption_engine import enforce_instagram_caption_limit
    caption = enforce_instagram_caption_limit(caption or "")

    src_video = Path(video_path)
    orig_stem = src_video.stem
    suffix = src_video.suffix or ".mp4"
    dropbox_folder = config.DROPBOX_FOLDER.rstrip("/")

    last_error = ""

    try:
        from video_generator import validate_video_file
        from audio_manager import validate_mp4_audio

        v_ok, v_err, _ = validate_video_file(video_path)
        if not v_ok:
            log(f"Pre-upload validation failed: {v_err}. Blocking upload to Dropbox.", level="ERROR")
            return {
                "success": False,
                "platform": "dropbox_make",
                "url": None,
                "remote_id": None,
                "error": f"PRE_UPLOAD_VALIDATION_FAILED: {v_err}"
            }

        a_ok, a_err, _ = validate_mp4_audio(video_path)
        if not a_ok:
            log(f"Pre-upload audio validation failed: {a_err}. Blocking upload to Dropbox.", level="ERROR")
            return {
                "success": False,
                "platform": "dropbox_make",
                "url": None,
                "remote_id": None,
                "error": f"PRE_UPLOAD_AUDIO_VALIDATION_FAILED: {a_err}"
            }
    except Exception as e:
        log(f"Pre-upload validation exception: {e}. Blocking upload to Dropbox.", level="ERROR")
        return {
            "success": False,
            "platform": "dropbox_make",
            "url": None,
            "remote_id": None,
            "error": f"PRE_UPLOAD_VALIDATION_EXCEPTION: {e}"
        }

    local_size = src_video.stat().st_size if src_video.exists() else 0
    local_content_hash = ""
    local_plain_sha256 = ""
    if src_video.exists():
        try:
            local_content_hash = compute_dropbox_content_hash(src_video)
            local_plain_sha256 = compute_file_sha256(src_video)
        except Exception as e:
            log(f"Warning computing hashes: {e}", level="WARNING")

    pub_stem = orig_stem

    local_cover = src_video.with_name(f"{orig_stem}_cover.jpg")
    local_meta = src_video.with_name(f"{orig_stem}_metadata.json")
    caption_bytes = caption.encode("utf-8")
    caption_hash = compute_caption_hash(caption) if caption else ""

    for attempt in range(1, max_retries + 1):
        try:
            dbx = get_dropbox_client()
            file_name = f"{pub_stem}{suffix}"
            dropbox_video_path = f"{dropbox_folder}/{file_name}"
            caption_name = f"{pub_stem}_caption.txt"
            dropbox_caption_path = f"{dropbox_folder}/{caption_name}"
            dropbox_cover_path = f"/NoorPost_Covers/{pub_stem}_cover.jpg"
            dropbox_meta_path = f"{dropbox_folder}/{pub_stem}_metadata.json"

            log(f"Uploading video to Dropbox (attempt {attempt}/{max_retries}, no-overwrite): {dropbox_video_path}")
            video_bytes = src_video.read_bytes()
            try:
                _upload_no_overwrite(
                    dbx,
                    video_bytes,
                    dropbox_video_path,
                    expected_size=local_size,
                    expected_content_hash=local_content_hash,
                )
                log("Video file uploaded to Dropbox.")
            except Exception as ue:
                if not _is_conflict_error(ue):
                    raise
                existing_meta = dbx.files_get_metadata(dropbox_video_path)
                remote_hash = getattr(existing_meta, "content_hash", "")
                remote_size = getattr(existing_meta, "size", -1)
                if local_content_hash and remote_hash == local_content_hash and remote_size == local_size:
                    log(f"Identical video already exists on Dropbox ({dropbox_video_path}); preserving existing file.")
                else:
                    pub_stem = f"{orig_stem}_{local_content_hash[:8]}_{int(time.time())}"
                    file_name = f"{pub_stem}{suffix}"
                    dropbox_video_path = f"{dropbox_folder}/{file_name}"
                    caption_name = f"{pub_stem}_caption.txt"
                    dropbox_caption_path = f"{dropbox_folder}/{caption_name}"
                    dropbox_cover_path = f"/NoorPost_Covers/{pub_stem}_cover.jpg"
                    dropbox_meta_path = f"{dropbox_folder}/{pub_stem}_metadata.json"
                    _upload_no_overwrite(
                        dbx,
                        video_bytes,
                        dropbox_video_path,
                        expected_size=local_size,
                        expected_content_hash=local_content_hash,
                    )
                    log(f"Video uploaded under collision-safe filename: {dropbox_video_path}")

            log("Uploading caption file to Dropbox (no-overwrite)...")
            try:
                _upload_no_overwrite(dbx, caption_bytes, dropbox_caption_path, expected_size=len(caption_bytes))
                log("Caption file uploaded to Dropbox.")
            except Exception as ce:
                if not _is_conflict_error(ce):
                    raise
                existing_cap = dbx.files_get_metadata(dropbox_caption_path)
                if getattr(existing_cap, "size", -1) != len(caption_bytes):
                    raise RuntimeError(f"Conflicting caption exists at {dropbox_caption_path}")

            shared_url = _get_or_create_shared_link(dbx, dropbox_video_path)
            log(f"Dropbox link ready: {shared_url}")

            cover_url = None
            if local_cover.is_file():
                try:
                    cover_bytes = local_cover.read_bytes()
                    try:
                        _upload_no_overwrite(dbx, cover_bytes, dropbox_cover_path, expected_size=len(cover_bytes))
                    except Exception as cve:
                        if not _is_conflict_error(cve):
                            raise
                    cover_url = _get_or_create_shared_link(dbx, dropbox_cover_path)
                    log(f"Cover uploaded to Dropbox: {dropbox_cover_path}")
                except Exception as ce:
                    log(f"Warning uploading cover to Dropbox: {ce}", level="WARNING")

            uploaded_meta_path = None
            if local_meta.is_file():
                try:
                    meta_bytes = local_meta.read_bytes()
                    try:
                        _upload_no_overwrite(dbx, meta_bytes, dropbox_meta_path, expected_size=len(meta_bytes))
                    except Exception as me:
                        if not _is_conflict_error(me):
                            raise
                    uploaded_meta_path = dropbox_meta_path
                except Exception as me:
                    log(f"Warning uploading metadata to Dropbox: {me}", level="WARNING")

            # Verify all asset paths belong to the same publication stem
            expected_prefix = pub_stem
            if not Path(dropbox_video_path).stem.startswith(expected_prefix) or not Path(dropbox_caption_path).stem.startswith(expected_prefix):
                raise RuntimeError("Asset consistency check failed: video and caption stems do not match.")

            outbox_folder = "/NoorPost_Outbox"
            ready_marker_name = f"{local_content_hash or pub_stem}.ready.json"
            dropbox_ready_path = f"{outbox_folder}/{ready_marker_name}"

            manifest_data = {
                "schema_version": "2.0",
                "publish_id": f"pub_{local_content_hash[:16] if local_content_hash else pub_stem}_{int(time.time())}",
                "publication_stem": pub_stem,
                "content_hash": local_content_hash,
                "plain_sha256": local_plain_sha256,
                "video_filename": file_name,
                "video_path": dropbox_video_path,
                "video_size_bytes": local_size,
                "caption_filename": caption_name,
                "caption_path": dropbox_caption_path,
                "caption_text": caption,
                "caption_hash": caption_hash,
                "direct_video_url": str(shared_url),
                "cover_path": dropbox_cover_path if cover_url else None,
                "cover_url": cover_url,
                "metadata_path": uploaded_meta_path,
                "mode": mode,
                "batch_id": batch_id,
                "created_at": datetime.utcnow().isoformat() + "Z",
                "status": "READY_FOR_MAKE",
            }

            log(f"Uploading immutable ready marker ({ready_marker_name}) to {outbox_folder} (LAST, no overwrite)...")
            manifest_bytes = json.dumps(manifest_data, indent=2, ensure_ascii=False).encode("utf-8")
            try:
                _upload_no_overwrite(dbx, manifest_bytes, dropbox_ready_path, expected_size=len(manifest_bytes))
                log(f"Ready marker uploaded to Outbox: {dropbox_ready_path}")
            except Exception as e:
                if _is_conflict_error(e):
                    log(f"Conflicting manifest already exists at {dropbox_ready_path}. Rejecting duplicate upload.", level="ERROR")
                    return {
                        "success": False,
                        "platform": "dropbox_make",
                        "url": None,
                        "remote_id": dropbox_video_path,
                        "manifest_path": dropbox_ready_path,
                        "content_hash": local_content_hash,
                        "error": f"CONFLICTING_MANIFEST_EXISTS: {dropbox_ready_path}",
                    }
                raise

            return {
                "success": True,
                "platform": "dropbox_make",
                "url": shared_url,
                "remote_id": dropbox_video_path,
                "manifest_path": dropbox_ready_path,
                "content_hash": local_content_hash,
                "video_sha256": local_content_hash or local_plain_sha256,
                "plain_sha256": local_plain_sha256,
                "publication_status": "READY_FOR_MAKE",
                "error": None
            }

        except Exception as e:
            last_error = str(e)
            log(f"Dropbox upload attempt {attempt} failed: {e}", level="WARNING")
            if attempt < max_retries:
                time.sleep(2 * attempt)

    return {
        "success": False,
        "platform": "dropbox_make",
        "url": None,
        "remote_id": None,
        "error": last_error
    }

def post_reel(video_path: str, caption: str) -> Dict[str, Any]:
    """
    Main dispatch function for Instagram reel publication.
    Uploads to Dropbox content storage layer and, if direct Instagram publishing is enabled,
    executes verified Meta Graph API Reels publication with complete ledger tracking.
    """
    from publisher.ledger import PublicationLedger, LedgerStatus, LedgerEntry
    from publisher.deduplication import compute_file_sha256, compute_caption_hash, extract_content_reference
    from publisher.instagram_publisher import InstagramPublisher

    if not config.is_dropbox_configured():
        msg = "Dropbox credentials not configured. Video saved locally in output_videos/."
        log(f"ℹ  {msg}", level="INFO")
        return {
            "success": False,
            "platform": "dropbox_storage",
            "url": None,
            "remote_id": None,
            "error": "NOT_CONFIGURED"
        }


    video_sha256 = ""
    try:
        if Path(video_path).exists():
            video_sha256 = compute_file_sha256(Path(video_path))
    except Exception:
        pass


    ledger = PublicationLedger()
    ledger.load_from_file()


    if video_sha256 and video_sha256 in ledger.get_published_sha256_set():
        msg = f"Video binary ({video_sha256[:12]}...) is already recorded as published. Blocking duplicate publish."
        log(f"{msg}", level="WARNING")
        return {
            "success": False,
            "platform": "dropbox_storage",
            "url": None,
            "remote_id": None,
            "error": "DUPLICATE_SOURCE_ALREADY_PUBLISHED"
        }

    existing_entry = ledger.get_entry(video_sha256 or Path(video_path).name)
    if existing_entry and existing_entry.status in (
        LedgerStatus.PUBLISH_UNKNOWN,
        LedgerStatus.PUBLISHED_NEEDS_RECONCILIATION,
        LedgerStatus.NEEDS_RECONCILIATION,
        LedgerStatus.PUBLISH_SENT,
    ):
        msg = (
            f"Video ({existing_entry.source_filename}) is in uncertain state '{existing_entry.status}'. "
            "Blocking blind re-publish until reconciled."
        )
        log(msg, level="WARNING")
        return {
            "success": False,
            "platform": "dropbox_storage",
            "url": None,
            "remote_id": None,
            "ledger_status": existing_entry.status,
            "error": "UNCERTAIN_PUBLICATION_NEEDS_RECONCILIATION",
        }


    result = upload_to_dropbox(video_path, caption)
    if not result.get("success"):
        log(f"Dropbox upload failed: {result.get('error')}", level="ERROR")
        return result


    from caption_engine import enforce_instagram_caption_limit
    caption = enforce_instagram_caption_limit(caption or "")

    file_name = Path(video_path).name
    dropbox_path = result.get("remote_id") or f"{config.DROPBOX_FOLDER}/{file_name}"
    shared_url = result.get("url")

    entry = ledger.get_entry(video_sha256 or file_name)
    if not entry:
        entry = LedgerEntry(
            source_filename=file_name,
            dropbox_path=dropbox_path,
            sha256=video_sha256,
            caption_hash=compute_caption_hash(caption) if caption else "",
            content_reference=extract_content_reference(caption),
            status=LedgerStatus.READY
        )
        ledger.upsert_entry(entry)
    else:
        if entry.status in (LedgerStatus.DISCOVERED, LedgerStatus.FAILED_RETRYABLE):
            entry.transition_to(LedgerStatus.READY, reason="Source uploaded to Dropbox and ready")

    ledger.save_to_file()
    log(f"Publication ledger updated: {file_name} -> {entry.status}")


    if getattr(config, "ENABLE_INSTAGRAM_PUBLISH", False):
        log("Executing verified direct Meta Graph API Instagram publication...")
        publisher = InstagramPublisher(ledger=ledger, dry_run=config.DRY_RUN)
        pub_result = publisher.execute_publish_pipeline(
            entry=entry,
            video_url=shared_url or "",
            caption=caption
        )
        return {
            "success": pub_result.get("success", False),
            "platform": "instagram_direct",
            "url": pub_result.get("permalink") or shared_url,
            "remote_id": pub_result.get("media_id") or entry.container_id,
            "error": pub_result.get("error"),
            "ledger_status": entry.status
        }

    log("Video ready in Dropbox — Make.com scenario 4329862 will publish to Instagram!")
    return result
