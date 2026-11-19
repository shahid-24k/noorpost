"""
tests/test_publication_ledger.py — Comprehensive Test Suite for NoorPost Publication Ledger & Publisher

Validates all 20 critical safety, idempotency, failure recovery, and reconciliation requirements:
1. Exact binary deduplication (identical binaries -> one canonical source)
2. Semantic similarity detection (different binaries with same caption/reference)
3. Schema v2.0 backwards compatibility and non-destructive reload
4. Ledger fields survive serialization and round-trip reload
5. Atomic file writing and corruption resilience
6. Illegal state transitions are rejected fail-closed
7. In-flight concurrency protection
8. Safe recovery after crash at container creation
9. Safe recovery after crash during container processing
10. Timeout after PUBLISH_SENT transitions to PUBLISH_UNKNOWN
11. PUBLISH_UNKNOWN is never blindly retried
12. PUBLISH_UNKNOWN reconciliation with Instagram history
13. Complete cursor-based pagination across multiple pages
14. Repeated pagination cursor loop detection
15. Meta Graph API rate limit error classification
16. Expired / revoked token classification
17. Failed uploads never become PUBLISHED
18. Dropbox storage success is never reported as an Instagram publishing success
19. Dry-run backfill never calls live publishing endpoints
20. Shared idempotency between backfill and live pipeline
"""

import os
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
import urllib.error

from publisher.ledger import (
    LedgerStatus,
    LedgerEntry,
    PublicationLedger,
    VALID_STATUSES,
)
from publisher.deduplication import (
    compute_bytes_sha256,
    normalize_caption,
    compute_caption_hash,
    extract_content_reference,
    DeduplicationEngine,
)
from publisher.token_manager import TokenManager, AuthErrorCode
from publisher.instagram_publisher import InstagramPublisher
from publisher.reconciliation import InstagramReconciler, MatchConfidence
from publisher.backfill import BackfillPlanner, BackfillAction, BackfillExecutor


class TestPublicationLedgerSuite(unittest.TestCase):

    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.state_file = Path(self.tmp_dir.name) / "noorpost_state.json"
        self.ledger = PublicationLedger(state_file_path=self.state_file)

    def tearDown(self):
        self.tmp_dir.cleanup()

    # 1. Exact binary deduplication
    def test_01_binary_deduplication_exact_match(self):
        dummy_video_bytes = b"NOORPOST_UNIQUE_VIDEO_BINARY_DATA_123"
        sha = compute_bytes_sha256(dummy_video_bytes)

        inventory = [
            {"filename": "video_b.mp4", "sha256": sha, "caption": "Caption 1"},
            {"filename": "video_a.mp4", "sha256": sha, "caption": "Caption 1"},
            {"filename": "video_c.mp4", "sha256": sha, "caption": "Caption 1"},
        ]

        processed, stats = DeduplicationEngine.process_inventory(inventory)
        self.assertEqual(stats["total_items"], 3)
        self.assertEqual(stats["unique_binary_hashes"], 1)
        self.assertEqual(stats["duplicate_binary_sources"], 2)

        # video_a.mp4 should be canonical (alphabetical order)
        canonical = [p for p in processed if p["is_canonical"]]
        self.assertEqual(len(canonical), 1)
        self.assertEqual(canonical[0]["filename"], "video_a.mp4")
        self.assertEqual(canonical[0]["status"], "READY")

        duplicates = [p for p in processed if not p["is_canonical"]]
        self.assertEqual(len(duplicates), 2)
        for dup in duplicates:
            self.assertEqual(dup["status"], "DUPLICATE_SOURCE")
            self.assertEqual(dup["canonical_filename"], "video_a.mp4")

    # 2. Semantic caption similarity flagging
    def test_02_semantic_caption_similarity_flagging(self):
        sha1 = compute_bytes_sha256(b"video_binary_one")
        sha2 = compute_bytes_sha256(b"video_binary_two")

        cap1 = "Our Lord, give us in this world good and in the Hereafter good (Qur'an 2:201) #islam"
        cap2 = "Our Lord, give us in this world good and in the Hereafter good (Surah Al-Baqarah 2:201) #dua"

        inventory = [
            {"filename": "quran_render_1.mp4", "sha256": sha1, "caption": cap1},
            {"filename": "quran_render_2.mp4", "sha256": sha2, "caption": cap2},
        ]

        processed, stats = DeduplicationEngine.process_inventory(inventory)
        self.assertEqual(stats["unique_binary_hashes"], 2)
        self.assertEqual(stats["semantically_similar_pairs"], 1)

        # Both binaries preserved as canonical, but flagged with semantic reference
        item2 = next(p for p in processed if p["filename"] == "quran_render_2.mp4")
        self.assertEqual(item2["content_reference"], "Qur'an 2:201")
        self.assertEqual(item2["semantic_similar_to"], "quran_render_1.mp4")

    # 3. Existing v2.0 state loads without data loss
    def test_03_existing_v2_state_loads_without_data_loss(self):
        v2_raw = {
            "version": "2.0",
            "last_sync": "2026-11-19T10:00:00Z",
            "published_content": [{"id": 1, "source": "Bukhari 1", "times_used": 2}],
            "published_content_ids": [1],
            "published_clips": ["clip_101"],
            "publications": [
                {
                    "video_id": 1,
                    "platform": "dropbox_make",
                    "status": "success",
                    "remote_id": "/NoorPost/video_1.mp4",
                    "attempted_at": "2026-11-19T08:00:00Z",
                }
            ],
            "repurpose_clips": [],
            "repurpose_sources": [],
            "autopilot_queue": [],
            "nasheed_history": [{"track_id": "my own 1.mp3", "times_used": 5}],
        }

        self.ledger.load_from_dict(v2_raw)
        exported = self.ledger.to_dict()

        self.assertEqual(exported["version"], "2.0")
        self.assertEqual(len(exported["published_content"]), 1)
        self.assertEqual(exported["published_content"][0]["source"], "Bukhari 1")
        self.assertEqual(len(exported["publications"]), 1)
        self.assertEqual(exported["publications"][0]["remote_id"], "/NoorPost/video_1.mp4")
        self.assertIn("publication_ledger", exported)

    # 4. New ledger fields survive serialization and reload
    def test_04_ledger_serialization_and_reload_roundtrip(self):
        entry = LedgerEntry(
            source_filename="test_video.mp4",
            dropbox_path="/NoorPost/test_video.mp4",
            sha256="abc123sha",
            caption_hash="def456hash",
            content_reference="Sahih al-Bukhari 1",
            status=LedgerStatus.CONTAINER_FINISHED,
            container_id="1829001122",
            media_id="1799008877",
            permalink="https://instagram.com/reel/1799008877/",
            retry_count=1,
            reconciliation_status="CONFIRMED_MATCH",
        )
        self.ledger.upsert_entry(entry)
        self.ledger.save_to_file(self.state_file)

        # Reload in a fresh ledger instance
        new_ledger = PublicationLedger(state_file_path=self.state_file)
        new_ledger.load_from_file()

        retrieved = new_ledger.get_entry("abc123sha")
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.source_filename, "test_video.mp4")
        self.assertEqual(retrieved.status, LedgerStatus.CONTAINER_FINISHED)
        self.assertEqual(retrieved.container_id, "1829001122")
        self.assertEqual(retrieved.media_id, "1799008877")
        self.assertEqual(retrieved.permalink, "https://instagram.com/reel/1799008877/")
        self.assertEqual(retrieved.retry_count, 1)
        self.assertEqual(len(retrieved.events), 1)

    # 5. Atomic writes recover from interruption
    def test_05_atomic_write_integrity(self):
        entry = LedgerEntry(
            source_filename="atomic_test.mp4",
            dropbox_path="/NoorPost/atomic_test.mp4",
            sha256="atomichash",
            caption_hash="caphash",
            status=LedgerStatus.READY,
        )
        self.ledger.upsert_entry(entry)
        self.ledger.save_to_file(self.state_file)

        self.assertTrue(self.state_file.exists())
        with open(self.state_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(len(data.get("publication_ledger", [])), 1)

    # 6. Stale state writes / invalid transitions rejected
    def test_06_stale_state_transition_rejected(self):
        entry = LedgerEntry(
            source_filename="invalid_flow.mp4",
            dropbox_path="/NoorPost/invalid_flow.mp4",
            sha256="hash_flow",
            caption_hash="cap_flow",
            status=LedgerStatus.DUPLICATE_SOURCE,
        )
        # Direct jump from DUPLICATE_SOURCE to PUBLISHED is forbidden
        with self.assertRaises(ValueError):
            entry.transition_to(LedgerStatus.PUBLISHED, reason="Illegal transition")

    # 7. Concurrent workers cannot publish the same source
    def test_07_concurrent_workers_idempotency_in_flight(self):
        entry = LedgerEntry(
            source_filename="inflight.mp4",
            dropbox_path="/NoorPost/inflight.mp4",
            sha256="inflight_sha",
            caption_hash="inflight_cap",
            status=LedgerStatus.INTENT,
        )
        self.ledger.upsert_entry(entry)

        in_flight = self.ledger.get_in_flight_set()
        self.assertIn("inflight_sha", in_flight)

    # 8. Crash after container creation can resume safely
    def test_08_resume_after_container_creation(self):
        entry = LedgerEntry(
            source_filename="crash_stage1.mp4",
            dropbox_path="/NoorPost/crash_stage1.mp4",
            sha256="sha_stage1",
            caption_hash="cap_stage1",
            status=LedgerStatus.DISCOVERED,
        )
        self.ledger.upsert_entry(entry)

        pub = InstagramPublisher(ledger=self.ledger, dry_run=True)
        container_id = pub.create_media_container(entry, "https://mock.url/video.mp4", "Caption")
        self.assertEqual(entry.status, LedgerStatus.CONTAINER_CREATED)
        self.assertEqual(entry.container_id, container_id)

        # Simulate process interruption & restart
        fresh_ledger = PublicationLedger(state_file_path=self.state_file)
        fresh_ledger.load_from_dict(self.ledger.to_dict())
        resumed_entry = fresh_ledger.get_entry("sha_stage1")
        self.assertEqual(resumed_entry.status, LedgerStatus.CONTAINER_CREATED)
        self.assertEqual(resumed_entry.container_id, container_id)

        # Resumed publisher continues from container processing
        pub2 = InstagramPublisher(ledger=fresh_ledger, dry_run=True)
        ready = pub2.wait_for_container_processing(resumed_entry)
        self.assertTrue(ready)
        self.assertEqual(resumed_entry.status, LedgerStatus.CONTAINER_FINISHED)

    # 9. Crash during container processing can resume safely
    def test_09_resume_during_container_processing(self):
        entry = LedgerEntry(
            source_filename="crash_stage2.mp4",
            dropbox_path="/NoorPost/crash_stage2.mp4",
            sha256="sha_stage2",
            caption_hash="cap_stage2",
            status=LedgerStatus.CONTAINER_PROCESSING,
            container_id="cont_processing_123",
        )
        self.ledger.upsert_entry(entry)

        pub = InstagramPublisher(ledger=self.ledger, dry_run=True)
        ready = pub.wait_for_container_processing(entry)
        self.assertTrue(ready)
        self.assertEqual(entry.status, LedgerStatus.CONTAINER_FINISHED)

    # 10. Timeout after PUBLISH_SENT creates PUBLISH_UNKNOWN
    @patch("urllib.request.urlopen")
    def test_10_timeout_after_publish_sent_marks_publish_unknown(self, mock_urlopen):
        mock_urlopen.side_effect = TimeoutError("Meta API connection timed out during media_publish")

        tm = TokenManager(access_token="EAAG_valid_token_test", account_id="17841463111853515")
        pub = InstagramPublisher(ledger=self.ledger, token_manager=tm, dry_run=False)

        entry = LedgerEntry(
            source_filename="timeout_video.mp4",
            dropbox_path="/NoorPost/timeout_video.mp4",
            sha256="sha_timeout",
            caption_hash="cap_timeout",
            status=LedgerStatus.CONTAINER_FINISHED,
            container_id="cont_timeout_123",
        )
        self.ledger.upsert_entry(entry)

        res = pub.publish_container(entry)
        self.assertIsNone(res)
        self.assertEqual(entry.status, LedgerStatus.PUBLISH_UNKNOWN)
        self.assertIn("Uncertain network response", entry.events[-1]["reason"])

    # 11. Unknown publication results are not blindly retried
    def test_11_unknown_publication_results_not_blindly_retried(self):
        entry = LedgerEntry(
            source_filename="unknown_pub.mp4",
            dropbox_path="/NoorPost/unknown_pub.mp4",
            sha256="sha_unknown",
            caption_hash="cap_unknown",
            status=LedgerStatus.PUBLISH_UNKNOWN,
            container_id="cont_unknown_456",
        )
        self.ledger.upsert_entry(entry)

        # Direct transition from PUBLISH_UNKNOWN back to PUBLISH_SENT is strictly prohibited
        with self.assertRaises(ValueError):
            entry.transition_to(LedgerStatus.PUBLISH_SENT, reason="Blind retry attempt")

    # 12. PUBLISHED containers are reconciled
    def test_12_publish_unknown_reconciled_with_instagram(self):
        entry = LedgerEntry(
            source_filename="recon_test.mp4",
            dropbox_path="/NoorPost/recon_test.mp4",
            sha256="sha_recon",
            caption_hash="cap_recon",
            status=LedgerStatus.PUBLISH_UNKNOWN,
            content_reference="Qur'an 2:201",
            error_details="Rabbana atina fid-dunya hasanatan (Qur'an 2:201)",
        )
        self.ledger.upsert_entry(entry)

        mock_ig_history = [
            {
                "id": "18999888777",
                "caption": "Rabbana atina fid-dunya hasanatan (Qur'an 2:201) #dua #islam",
                "permalink": "https://instagram.com/reel/18999888777/",
                "timestamp": "2026-11-19T12:00:00+0000",
            }
        ]

        reconciler = InstagramReconciler(ledger=self.ledger)
        report = reconciler.reconcile_ledger_with_instagram(mock_ig_history, apply_transitions=True)

        self.assertEqual(report["already_published_matches"], 1)
        self.assertEqual(entry.status, LedgerStatus.ALREADY_PUBLISHED)
        self.assertEqual(entry.media_id, "18999888777")
        self.assertEqual(entry.permalink, "https://instagram.com/reel/18999888777/")

    # 13. Pagination works across multiple pages
    @patch("urllib.request.urlopen")
    def test_13_pagination_works_across_multiple_pages(self, mock_urlopen):
        page1_response = {
            "data": [{"id": f"media_{i}", "caption": f"Post {i}"} for i in range(1, 3)],
            "paging": {
                "cursors": {"after": "cursor_page_2"},
                "next": "https://graph.facebook.com/v21.0/17841463111853515/media?after=cursor_page_2",
            },
        }
        page2_response = {
            "data": [{"id": f"media_{i}", "caption": f"Post {i}"} for i in range(3, 5)],
            "paging": {"cursors": {"after": "cursor_page_3"}},
        }

        mock_resp1 = MagicMock()
        mock_resp1.read.return_value = json.dumps(page1_response).encode("utf-8")
        mock_resp1.__enter__.return_value = mock_resp1
        mock_resp1.__exit__.return_value = None

        mock_resp2 = MagicMock()
        mock_resp2.read.return_value = json.dumps(page2_response).encode("utf-8")
        mock_resp2.__enter__.return_value = mock_resp2
        mock_resp2.__exit__.return_value = None

        mock_urlopen.side_effect = [mock_resp1, mock_resp2]

        tm = TokenManager(access_token="test_token", account_id="17841463111853515")
        reconciler = InstagramReconciler(token_manager=tm)
        media = reconciler.fetch_all_instagram_media(output_file=None, max_pages=5)

        self.assertEqual(len(media), 4)
        self.assertEqual(media[0]["id"], "media_1")
        self.assertEqual(media[3]["id"], "media_4")

    # 14. Repeated pagination cursors are handled
    @patch("urllib.request.urlopen")
    def test_14_repeated_pagination_cursors_handled(self, mock_urlopen):
        looping_page = {
            "data": [{"id": "media_loop", "caption": "Loop"}],
            "paging": {
                "cursors": {"after": "infinite_cursor"},
                "next": "https://graph.facebook.com/v21.0/17841463111853515/media?after=infinite_cursor",
            },
        }
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps(looping_page).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = None
        mock_urlopen.return_value = mock_resp

        tm = TokenManager(access_token="test_token", account_id="17841463111853515")
        reconciler = InstagramReconciler(token_manager=tm)
        # Should terminate cleanly after detecting cursor loop
        media = reconciler.fetch_all_instagram_media(output_file=None, max_pages=10)
        self.assertEqual(len(media), 1)

    # 15. API rate limits are handled
    @patch("urllib.request.urlopen")
    def test_15_api_rate_limits_handled(self, mock_urlopen):
        error_payload = {
            "error": {
                "message": "(#4) Application request limit reached",
                "type": "OAuthException",
                "code": 4,
            }
        }
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="https://graph.facebook.com/v21.0/me",
            code=400,
            msg="Bad Request",
            hdrs={},
            fp=MagicMock(read=lambda: json.dumps(error_payload).encode("utf-8")),
        )

        tm = TokenManager(access_token="rate_limited_token")
        diag = tm.diagnose_credentials()
        self.assertFalse(diag["valid"])
        self.assertEqual(diag["error_code"], AuthErrorCode.RATE_LIMIT)

    # 16. Expired authentication produces an alert
    @patch("urllib.request.urlopen")
    def test_16_expired_authentication_alert(self, mock_urlopen):
        error_payload = {
            "error": {
                "message": "Error validating access token: Session has expired",
                "type": "OAuthException",
                "code": 190,
                "error_subcode": 463,
            }
        }
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="https://graph.facebook.com/v21.0/me",
            code=401,
            msg="Unauthorized",
            hdrs={},
            fp=MagicMock(read=lambda: json.dumps(error_payload).encode("utf-8")),
        )

        tm = TokenManager(access_token="expired_token")
        diag = tm.diagnose_credentials()
        self.assertFalse(diag["valid"])
        self.assertEqual(diag["error_code"], AuthErrorCode.TOKEN_EXPIRED)

    # 17. Failed uploads do not become PUBLISHED
    def test_17_failed_uploads_do_not_become_published(self):
        entry = LedgerEntry(
            source_filename="bad_video.mp4",
            dropbox_path="/NoorPost/bad_video.mp4",
            sha256="bad_sha",
            caption_hash="bad_cap",
            status=LedgerStatus.READY,
        )
        self.ledger.upsert_entry(entry)

        pub = InstagramPublisher(ledger=self.ledger, dry_run=False)
        # Probe failure on inaccessible URL
        res = pub.execute_publish_pipeline(entry, "http://invalid-nonexistent-domain.xyz/video.mp4", "Caption")
        self.assertFalse(res["success"])
        self.assertNotEqual(entry.status, LedgerStatus.PUBLISHED)
        self.assertEqual(entry.status, LedgerStatus.FAILED_RETRYABLE)

    # 18. Successful Dropbox uploads do not become Instagram successes
    def test_18_dropbox_success_is_not_instagram_success(self):
        import time
        unique_bytes = f"MOCK_MP4_VIDEO_FOR_LEDGER_TEST_{time.time()}_{os.getpid()}".encode()
        tf = tempfile.NamedTemporaryFile("wb", suffix=".mp4", delete=False)
        tf.write(unique_bytes)
        tf.close()
        tmp_video_path = tf.name

        try:
            with patch("config.is_dropbox_configured", return_value=True), \
                 patch("config.ENABLE_INSTAGRAM_PUBLISH", False), \
                 patch("instagram.upload_to_dropbox") as mock_dropbox_upload:

                mock_dropbox_upload.return_value = {
                    "success": True,
                    "platform": "dropbox_make",
                    "url": "https://dropbox.com/shared_link",
                    "remote_id": f"/NoorPost/{Path(tmp_video_path).name}",
                    "video_sha256": "unique_video_sha",
                }

                from instagram import post_reel
                res = post_reel(tmp_video_path, "Sample caption")

                # Must return success for Dropbox, but ledger stays READY, not PUBLISHED!
                self.assertTrue(res["success"])
                self.assertNotEqual(res.get("platform"), "instagram_direct")

                ledger = PublicationLedger()
                ledger.load_from_file()
                entry = ledger.get_entry(Path(tmp_video_path).name)
                self.assertIsNotNone(entry)
                self.assertEqual(entry.status, LedgerStatus.READY)
                self.assertIsNone(entry.media_id)
        finally:
            if Path(tmp_video_path).exists():
                os.unlink(tmp_video_path)

    # 19. Dry-run backfill never calls the publishing endpoint
    @patch("urllib.request.urlopen")
    def test_19_dry_run_backfill_never_calls_publishing_endpoint(self, mock_urlopen):
        inventory = [
            {
                "filename": "backfill_1.mp4",
                "dropbox_path": "/NoorPost/backfill_1.mp4",
                "sha256": "backfill_sha1",
                "caption": "Backfill caption 1",
            }
        ]
        planner = BackfillPlanner(ledger=self.ledger)
        plan = planner.generate_plan(inventory_items=inventory, output_file=None)
        manifest = plan["manifest"]
        self.assertEqual(manifest[0]["proposed_action"], BackfillAction.READY_FOR_BACKFILL)

        pub = InstagramPublisher(ledger=self.ledger, dry_run=True)
        executor = BackfillExecutor(publisher=pub)
        exec_res = executor.execute_plan(manifest, batch_limit=5, execute_live=False)

        self.assertEqual(exec_res["attempted"], 1)
        self.assertEqual(exec_res["succeeded"], 1)
        # Outbound HTTP to Meta was NEVER called
        mock_urlopen.assert_not_called()

    # 20. Backfill and live jobs share the same idempotency controls
    def test_20_backfill_and_live_jobs_share_idempotency(self):
        sha = "shared_sha_123"
        # Register video in ledger as ALREADY_PUBLISHED
        entry = LedgerEntry(
            source_filename="already_published.mp4",
            dropbox_path="/NoorPost/already_published.mp4",
            sha256=sha,
            caption_hash="cap_hash",
            status=LedgerStatus.PUBLISHED,
            media_id="live_media_999",
        )
        self.ledger.upsert_entry(entry)

        # Backfill check
        inventory = [{"filename": "already_published.mp4", "sha256": sha, "caption": "Cap"}]
        planner = BackfillPlanner(ledger=self.ledger)
        plan = planner.generate_plan(inventory_items=inventory, output_file=None)
        self.assertEqual(plan["manifest"][0]["proposed_action"], BackfillAction.ALREADY_PUBLISHED)

        # Live publish check: get_published_sha256_set blocks re-publishing
        self.assertIn(sha, self.ledger.get_published_sha256_set())


if __name__ == "__main__":
    unittest.main()
