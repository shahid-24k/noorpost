try:
    import socket
    _orig_getaddrinfo = socket.getaddrinfo
    _DNS_FALLBACK = {
        'api.dropboxapi.com': '162.125.81.19',
        'content.dropboxapi.com': '162.125.81.14',
        'notify.dropboxapi.com': '162.125.81.18',
        'www.dropbox.com': '162.125.81.1'
    }
    def _resilient_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
        try:
            return _orig_getaddrinfo(host, port, family, type, proto, flags)
        except Exception:
            if host in _DNS_FALLBACK:
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (_DNS_FALLBACK[host], port))]
            raise
    socket.getaddrinfo = _resilient_getaddrinfo
except Exception:
    pass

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

    file_name = Path(video_path).name
    dropbox_folder = config.DROPBOX_FOLDER.rstrip("/")
    dropbox_video_path = f"{dropbox_folder}/{file_name}"
    caption_name = Path(video_path).stem + "_caption.txt"
    dropbox_caption_path = f"{dropbox_folder}/{caption_name}"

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

    local_size = Path(video_path).stat().st_size if Path(video_path).exists() else 0
    local_content_hash = ""
    local_plain_sha256 = ""
    if Path(video_path).exists():
        try:
            local_content_hash = compute_dropbox_content_hash(Path(video_path))
            local_plain_sha256 = compute_file_sha256(Path(video_path))
        except Exception as e:
            log(f"Warning computing hashes: {e}", level="WARNING")

    for attempt in range(1, max_retries + 1):
        try:
            log(f"Uploading video to Dropbox (attempt {attempt}/{max_retries}): {dropbox_video_path}")
            dbx = get_dropbox_client()

            with open(video_path, "rb") as f:
                upload_meta = dbx.files_upload(
                    f.read(),
                    dropbox_video_path,
                    mode=dropbox.files.WriteMode("overwrite")
                )
            log("Video file uploaded to Dropbox.")


            if hasattr(upload_meta, "size") and isinstance(upload_meta.size, int) and local_size > 0:
                if upload_meta.size != local_size:
                    raise RuntimeError(f"Uploaded size mismatch: local {local_size} vs remote {upload_meta.size}")
            if hasattr(upload_meta, "content_hash") and isinstance(upload_meta.content_hash, str) and local_content_hash:
                if upload_meta.content_hash != local_content_hash:
                    raise RuntimeError(f"Uploaded content_hash mismatch: local {local_content_hash} vs remote {upload_meta.content_hash}")

            log("Uploading caption file to Dropbox...")
            dbx.files_upload(
                caption.encode("utf-8"),
                dropbox_caption_path,
                mode=dropbox.files.WriteMode("overwrite")
            )
            log("Caption file uploaded to Dropbox.")


            shared_url = dropbox_video_path
            try:
                link = dbx.sharing_create_shared_link_with_settings(dropbox_video_path)
                shared_url = link.url
            except Exception:
                try:
                    links = dbx.sharing_list_shared_links(path=dropbox_video_path)
                    if links.links:
                        shared_url = links.links[0].url
                except Exception:
                    pass

            shared_url = _to_direct_dropbox_url(shared_url)
            log(f"Dropbox link generated: {shared_url}")

            local_cover = Path(video_path).with_name(f"{Path(video_path).stem}_cover.jpg")
            dropbox_cover_path = f"/NoorPost_Covers/{local_cover.name}"
            cover_url = None
            if local_cover.is_file():
                try:
                    with open(local_cover, "rb") as cf:
                        dbx.files_upload(
                            cf.read(),
                            dropbox_cover_path,
                            mode=dropbox.files.WriteMode("overwrite"),
                        )
                    try:
                        clink = dbx.sharing_create_shared_link_with_settings(dropbox_cover_path)
                        cover_url = _to_direct_dropbox_url(clink.url)
                    except Exception:
                        try:
                            clinks = dbx.sharing_list_shared_links(path=dropbox_cover_path)
                            if clinks.links:
                                cover_url = _to_direct_dropbox_url(clinks.links[0].url)
                        except Exception:
                            cover_url = dropbox_cover_path
                    log(f"Cover uploaded to Dropbox: {dropbox_cover_path}")
                except Exception as ce:
                    log(f"Warning uploading cover to Dropbox: {ce}", level="WARNING")


            outbox_folder = "/NoorPost_Outbox"
            ready_marker_name = f"{local_content_hash or Path(video_path).stem}.ready.json"
            dropbox_ready_path = f"{outbox_folder}/{ready_marker_name}"

            manifest_data = {
                "schema_version": "2.0",
                "publish_id": f"pub_{local_content_hash[:16] if local_content_hash else Path(video_path).stem}_{int(time.time())}",
                "content_hash": local_content_hash,
                "plain_sha256": local_plain_sha256,
                "video_filename": file_name,
                "video_path": dropbox_video_path,
                "video_size_bytes": local_size,
                "caption_filename": caption_name,
                "caption_path": dropbox_caption_path,
                "caption_text": caption,
                "caption_hash": compute_caption_hash(caption) if caption else "",
                "direct_video_url": str(shared_url),
                "cover_path": dropbox_cover_path if cover_url else None,
                "cover_url": cover_url,
                "mode": mode,
                "batch_id": batch_id,
                "created_at": datetime.utcnow().isoformat() + "Z",
                "status": "READY_FOR_MAKE",
            }

            log(f"Uploading publication ready marker ({ready_marker_name}) to {outbox_folder} (LAST, no overwrite)...")
            try:
                dbx.files_upload(
                    json.dumps(manifest_data, indent=2, ensure_ascii=False).encode("utf-8"),
                    dropbox_ready_path,
                    mode=dropbox.files.WriteMode("add")
                )
                log(f"Ready marker uploaded to Outbox: {dropbox_ready_path}")
            except Exception as e:

                err_str = str(e).lower()
                if "conflict" in err_str:
                    log(f"ℹ Ready marker {dropbox_ready_path} already exists in Outbox. Never overwritten.", level="INFO")
                else:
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
