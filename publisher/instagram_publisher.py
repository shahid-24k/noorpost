"""
publisher/instagram_publisher.py — Dedicated Meta Graph API Instagram Reels Publisher
Executes explicit, verifiable multi-step publishing with conservative recovery,
rate limit handling, configurable daily caps, and zero opaque transitions.
"""

import os
import time
import json
import urllib.request
import urllib.parse
from datetime import datetime, timezone
from typing import Dict, Any, Optional, Tuple

import config
from logger import log
from .ledger import LedgerStatus, LedgerEntry, PublicationLedger
from .token_manager import TokenManager, DEFAULT_GRAPH_VERSION


class InstagramPublisher:
    """
    Direct Meta Graph API client for Instagram Reels.
    Guarantees that every intermediate state is persisted to the publication ledger.
    """

    def __init__(
        self,
        ledger: Optional[PublicationLedger] = None,
        token_manager: Optional[TokenManager] = None,
        dry_run: bool = True,
        max_daily_publish: int = 5,
        graph_version: str = DEFAULT_GRAPH_VERSION,
    ):
        self.ledger = ledger or PublicationLedger()
        self.token_mgr = token_manager or TokenManager()
        self.dry_run = dry_run
        self.max_daily_publish = int(os.environ.get("NOORPOST_DAILY_CAP", max_daily_publish))
        self.graph_version = graph_version
        self.base_url = f"https://graph.facebook.com/{graph_version}"

    def check_daily_quota(self) -> Tuple[bool, int, int]:
        """
        Check if today's publication count is within the configured daily limit.
        Returns (is_allowed, count_today, max_daily_publish).
        """
        today_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        count_today = 0
        for entry in self.ledger.all_entries():
            if entry.status == LedgerStatus.PUBLISHED:
                if entry.updated_at and entry.updated_at.startswith(today_date):
                    count_today += 1

        allowed = count_today < self.max_daily_publish
        return allowed, count_today, self.max_daily_publish

    def validate_video_url_accessible(self, video_url: str, timeout: int = 15) -> Tuple[bool, Optional[str]]:
        """
        Perform a HEAD or range request to verify the video URL is publicly reachable
        before attempting container creation.
        """
        if self.dry_run:
            return True, None

        if not video_url or not video_url.startswith(("http://", "https://")):
            return False, f"Invalid URL format: {video_url}"

        try:
            req = urllib.request.Request(
                video_url,
                method="HEAD",
                headers={"User-Agent": "NoorPost-Validator/2.3"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                code = resp.getcode()
                if code in (200, 206, 302, 301):
                    return True, None
                return False, f"HTTP status {code} on video URL verification"
        except Exception as e:
            # Fall back to GET range 0-1024 if HEAD was rejected
            try:
                req_get = urllib.request.Request(
                    video_url,
                    headers={"User-Agent": "NoorPost-Validator/2.3", "Range": "bytes=0-1024"},
                )
                with urllib.request.urlopen(req_get, timeout=timeout) as resp:
                    if resp.getcode() in (200, 206):
                        return True, None
            except Exception as e2:
                return False, f"Video URL unreachable: {e2}"

            return False, f"Video URL probe failed: {e}"

    def create_media_container(
        self,
        entry: LedgerEntry,
        video_url: str,
        caption: str,
    ) -> str:
        """
        Step 1: Create media container on Instagram via Meta Graph API.
        Persists container ID immediately to ledger.
        """
        entry.transition_to(
            LedgerStatus.INTENT,
            reason="Starting Instagram container creation",
            metadata={"video_url": video_url},
        )
        self.ledger.save_to_file()

        if self.dry_run:
            mock_id = f"mock_container_{int(time.time())}"
            log(f"🔎 [DRY RUN] Simulating container creation for {entry.source_filename} -> {mock_id}")
            entry.container_id = mock_id
            entry.transition_to(
                LedgerStatus.CONTAINER_CREATED,
                reason="Simulated container creation in dry-run mode",
                metadata={"container_id": mock_id},
            )
            self.ledger.save_to_file()
            return mock_id

        # Verify token availability
        if not self.token_mgr.access_token:
            err = "Cannot publish: INSTAGRAM_ACCESS_TOKEN is missing"
            entry.transition_to(LedgerStatus.FAILED_PERMANENT, reason=err)
            self.ledger.save_to_file()
            raise RuntimeError(err)

        endpoint = f"{self.base_url}/{self.token_mgr.account_id}/media"
        params = {
            "media_type": "REELS",
            "video_url": video_url,
            "caption": caption,
            "share_to_feed": "true",
            "access_token": self.token_mgr.access_token,
        }
        data = urllib.parse.urlencode(params).encode("utf-8")

        req = urllib.request.Request(endpoint, data=data, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                resp_data = json.loads(resp.read().decode("utf-8"))
                container_id = resp_data.get("id")
                if not container_id:
                    raise ValueError(f"No container ID returned by Meta: {resp_data}")

                entry.container_id = container_id
                entry.transition_to(
                    LedgerStatus.CONTAINER_CREATED,
                    reason=f"Meta container created: {container_id}",
                    metadata={"container_id": container_id},
                )
                self.ledger.save_to_file()
                log(f"📦 Container created successfully: {container_id}")
                return container_id

        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            log(f"❌ Meta container creation failed: HTTP {e.code} — {err_body}", level="ERROR")
            entry.transition_to(
                LedgerStatus.FAILED_RETRYABLE if e.code in (500, 502, 503, 504, 429) else LedgerStatus.FAILED_PERMANENT,
                reason=f"HTTP {e.code} during container creation",
                metadata={"error": err_body, "http_code": e.code},
            )
            self.ledger.save_to_file()
            raise
        except Exception as e:
            log(f"❌ Network exception creating container: {e}", level="ERROR")
            entry.transition_to(
                LedgerStatus.FAILED_RETRYABLE,
                reason=f"Network exception: {e}",
                metadata={"error": str(e)},
            )
            self.ledger.save_to_file()
            raise

    def wait_for_container_processing(
        self,
        entry: LedgerEntry,
        max_wait_sec: int = 300,
        initial_poll_interval: float = 5.0,
    ) -> bool:
        """
        Step 2: Poll container status until FINISHED or ERROR.
        Persists CONTAINER_PROCESSING and CONTAINER_FINISHED to ledger.
        """
        if self.dry_run:
            log(f"🔎 [DRY RUN] Simulating container processing for {entry.container_id} -> FINISHED")
            if entry.status != LedgerStatus.CONTAINER_PROCESSING:
                entry.transition_to(
                    LedgerStatus.CONTAINER_PROCESSING,
                    reason="Simulating container processing",
                )
            entry.transition_to(
                LedgerStatus.CONTAINER_FINISHED,
                reason="Simulated container finished processing",
            )
            self.ledger.save_to_file()
            return True

        container_id = entry.container_id
        if not container_id:
            raise ValueError("Cannot wait for container processing: container_id is missing")

        start_time = time.time()
        interval = initial_poll_interval
        endpoint = f"{self.base_url}/{container_id}"

        while time.time() - start_time < max_wait_sec:
            query = f"{endpoint}?fields=status_code,status&access_token={urllib.parse.quote(self.token_mgr.access_token)}"
            req = urllib.request.Request(query, headers={"User-Agent": "NoorPost-Publisher/2.3"})

            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    status_code = data.get("status_code", "").upper()
                    status_desc = data.get("status", "")

                    log(f"⏳ Container {container_id} processing status: {status_code} ({status_desc})")

                    if status_code == "FINISHED":
                        entry.transition_to(
                            LedgerStatus.CONTAINER_FINISHED,
                            reason=f"Container processing finished: {status_desc}",
                            metadata=data,
                        )
                        self.ledger.save_to_file()
                        return True

                    elif status_code == "IN_PROGRESS":
                        if entry.status != LedgerStatus.CONTAINER_PROCESSING:
                            entry.transition_to(
                                LedgerStatus.CONTAINER_PROCESSING,
                                reason="Container processing in progress",
                                metadata=data,
                            )
                            self.ledger.save_to_file()

                    elif status_code in ("ERROR", "EXPIRED"):
                        err_reason = f"Container processing failed with status '{status_code}': {status_desc}"
                        log(f"❌ {err_reason}", level="ERROR")
                        entry.transition_to(
                            LedgerStatus.FAILED_RETRYABLE if status_code == "EXPIRED" else LedgerStatus.FAILED_PERMANENT,
                            reason=err_reason,
                            metadata=data,
                        )
                        self.ledger.save_to_file()
                        return False

            except Exception as e:
                log(f"⚠️ Exception polling container status: {e}", level="WARNING")

            time.sleep(interval)
            interval = min(interval * 1.5, 30.0)  # Exponential backoff capped at 30s

        # Timeout reached
        timeout_msg = f"Container {container_id} processing timed out after {max_wait_sec} seconds"
        log(f"❌ {timeout_msg}", level="ERROR")
        entry.transition_to(
            LedgerStatus.FAILED_RETRYABLE,
            reason=timeout_msg,
        )
        self.ledger.save_to_file()
        return False

    def publish_container(self, entry: LedgerEntry) -> Optional[str]:
        """
        Step 3: Publish verified container.
        Transitions to PUBLISH_SENT BEFORE making network call.
        If network drops or times out, transitions to PUBLISH_UNKNOWN to prevent duplicate publication.
        """
        container_id = entry.container_id
        if not container_id:
            raise ValueError("Cannot publish: container_id is missing")

        # Mark intent before sending request
        entry.transition_to(
            LedgerStatus.PUBLISH_SENT,
            reason="Sending publish dispatch request to Meta Graph API",
        )
        self.ledger.save_to_file()

        if self.dry_run:
            mock_media_id = f"mock_media_{int(time.time())}"
            mock_permalink = f"https://www.instagram.com/reel/{mock_media_id}/"
            log(f"🔎 [DRY RUN] Simulating publish completion for container {container_id} -> {mock_media_id}")
            entry.media_id = mock_media_id
            entry.permalink = mock_permalink
            entry.transition_to(
                LedgerStatus.PUBLISHED,
                reason="Simulated publication in dry-run mode",
                metadata={"media_id": mock_media_id, "permalink": mock_permalink},
            )
            self.ledger.save_to_file()
            return mock_media_id

        endpoint = f"{self.base_url}/{self.token_mgr.account_id}/media_publish"
        params = {
            "creation_id": container_id,
            "access_token": self.token_mgr.access_token,
        }
        data = urllib.parse.urlencode(params).encode("utf-8")
        req = urllib.request.Request(endpoint, data=data, method="POST")

        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                resp_data = json.loads(resp.read().decode("utf-8"))
                media_id = resp_data.get("id")
                if not media_id:
                    raise ValueError(f"No media ID in publish response: {resp_data}")

                entry.media_id = media_id
                entry.transition_to(
                    LedgerStatus.PUBLISHED,
                    reason=f"Publish confirmed by Meta with media_id: {media_id}",
                    metadata=resp_data,
                )
                self.ledger.save_to_file()
                log(f"🎉 Reel published successfully! Media ID: {media_id}")
                return media_id

        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            # Network drop or timeout after PUBLISH_SENT!
            # CRITICAL: We do NOT know if Instagram published the Reel or not!
            # Transition to PUBLISH_UNKNOWN and do NOT retry blindly!
            log(f"⚠️ Uncertain publish response due to network failure: {e}", level="WARNING")
            entry.transition_to(
                LedgerStatus.PUBLISH_UNKNOWN,
                reason=f"Uncertain network response after publish dispatch: {e}",
                metadata={"error": str(e)},
            )
            self.ledger.save_to_file()
            return None

        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            log(f"❌ HTTP error during publish: HTTP {e.code} — {err_body}", level="ERROR")
            entry.transition_to(
                LedgerStatus.FAILED_RETRYABLE if e.code in (500, 502, 503, 504) else LedgerStatus.FAILED_PERMANENT,
                reason=f"HTTP {e.code} on media_publish: {err_body}",
                metadata={"error": err_body, "http_code": e.code},
            )
            self.ledger.save_to_file()
            return None

    def resolve_media_details(self, entry: LedgerEntry) -> Optional[str]:
        """
        Step 4: Resolve permalink and media metadata for a published Reel.
        """
        if self.dry_run or not entry.media_id:
            return entry.permalink

        endpoint = f"{self.base_url}/{entry.media_id}?fields=id,permalink,timestamp,media_type&access_token={urllib.parse.quote(self.token_mgr.access_token)}"
        req = urllib.request.Request(endpoint, headers={"User-Agent": "NoorPost-Publisher/2.3"})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                permalink = data.get("permalink")
                if permalink:
                    entry.permalink = permalink
                    self.ledger.save_to_file()
                    log(f"🔗 Resolved Reel permalink: {permalink}")
                    return permalink
        except Exception as e:
            log(f"⚠️ Could not resolve permalink for media {entry.media_id}: {e}", level="WARNING")

        return None

    def execute_publish_pipeline(
        self,
        entry: LedgerEntry,
        video_url: str,
        caption: str,
    ) -> Dict[str, Any]:
        """
        End-to-end publishing pipeline for a single ledger entry with quota enforcement.
        """
        allowed, count_today, cap = self.check_daily_quota()
        if not allowed:
            msg = f"Daily publishing cap reached ({count_today}/{cap} reels today). Publishing deferred."
            log(f"⏸️ {msg}", level="INFO")
            return {"success": False, "status": "DAILY_CAP_REACHED", "message": msg}

        # 1. Probe URL
        url_ok, url_err = self.validate_video_url_accessible(video_url)
        if not url_ok:
            log(f"⛔ Video URL inaccessible: {url_err}", level="ERROR")
            entry.transition_to(LedgerStatus.FAILED_RETRYABLE, reason=f"Inaccessible video URL: {url_err}")
            self.ledger.save_to_file()
            return {"success": False, "status": "URL_UNREACHABLE", "error": url_err}

        # 2. Create container
        container_id = self.create_media_container(entry, video_url, caption)

        # 3. Wait for processing
        ready = self.wait_for_container_processing(entry)
        if not ready:
            return {"success": False, "status": entry.status, "error": entry.error_details}

        # 4. Dispatch publish
        media_id = self.publish_container(entry)
        if not media_id:
            return {"success": False, "status": entry.status, "error": entry.error_details}

        # 5. Resolve permalink
        self.resolve_media_details(entry)

        return {
            "success": True,
            "status": entry.status,
            "media_id": entry.media_id,
            "permalink": entry.permalink,
            "container_id": entry.container_id,
        }
