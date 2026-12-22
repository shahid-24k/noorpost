"""
tests/test_stabilization.py — Focused Stabilization Regression Tests
Covers publication state lifecycle, Dropbox collision/immutability,
DNS monkeypatch removal, API verification & cache TTL, Quran sync, and GHA dry-run default.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from publisher.ledger import LedgerStatus
from ummah_api import UmmahApiClient
from sunnah_api import SunnahApiClient
from cinematic_renderer import _split_quran_phrases


class TestStabilization(unittest.TestCase):
    def test_01_lifecycle_statuses_and_publish_media_not_published(self):
        for expected in (
            "GENERATED",
            "VALIDATED",
            "UPLOADED_TO_DROPBOX",
            "READY_FOR_MAKE",
            "PUBLISHED",
            "FAILED",
            "PUBLISH_UNKNOWN",
            "NEEDS_RECONCILIATION",
        ):
            self.assertTrue(hasattr(LedgerStatus, expected))

        import pipeline
        with patch("pipeline.post_reel", return_value={
            "success": True,
            "platform": "dropbox_make",
            "url": "https://dropbox.com/s/abc/video.mp4?raw=1",
            "remote_id": "/NoorPost/video.mp4",
        }), patch("pipeline.record_publication") as mock_rec, patch("pipeline.update_video_status") as mock_upd:
            pipeline.publish_media(1, "video.mp4", "caption", {"source": "Qur'an 2:201"})
            mock_upd.assert_called_once_with(1, "ready_for_make")
            self.assertEqual(mock_rec.call_args.kwargs["status"], "ready_for_make")

    def test_02_no_dns_monkeypatch_and_immutable_manifest_conflict_rejected(self):
        import socket
        import instagram
        self.assertEqual(socket.getaddrinfo.__module__, "socket")

        with tempfile.TemporaryDirectory() as tmp:
            vpath = Path(tmp) / "sample_reel.mp4"
            vpath.write_bytes(b"FAKE_MP4_DATA_FOR_MANIFEST_TEST")

            mock_dbx = MagicMock()
            mock_meta = MagicMock()
            mock_meta.size = len(b"FAKE_MP4_DATA_FOR_MANIFEST_TEST")
            from publisher.deduplication import compute_dropbox_content_hash
            mock_meta.content_hash = compute_dropbox_content_hash(vpath)

            def fake_upload(data, path, mode=None):
                self.assertEqual(mode._tag, "add")
                if path.endswith(".ready.json"):
                    raise RuntimeError("path/conflict/file")
                m = MagicMock()
                m.size = len(data)
                m.content_hash = mock_meta.content_hash
                return m

            mock_dbx.files_upload.side_effect = fake_upload
            mock_links = MagicMock()
            mock_links.links = [MagicMock(url="https://www.dropbox.com/s/xyz/sample.mp4?dl=0")]
            mock_dbx.sharing_list_shared_links.return_value = mock_links

            with patch("video_generator.validate_video_file", return_value=(True, "", {})), \
                 patch("audio_manager.validate_mp4_audio", return_value=(True, "", {})), \
                 patch("instagram.get_dropbox_client", return_value=mock_dbx):
                res = instagram.upload_to_dropbox(str(vpath), "Caption", max_retries=1)
                self.assertFalse(res["success"])
                self.assertIn("CONFLICTING_MANIFEST_EXISTS", res["error"])

    def test_03_quran_partial_match_rejected_and_hadith_number_required(self):
        client = UmmahApiClient(api_key="mock")
        with patch.object(client, "get_ayah", return_value={
            "surah_number": 112,
            "ayah_number": 1,
            "arabic": "قُلْ هُوَ اللَّهُ أَحَدٌ",
            "translation": "Say, He is Allah, [who is] One.",
        }):
            ok, _, _ = client.verify_quran_reference(112, 1, candidate_arabic="الله")
            self.assertFalse(ok)

        ok_h, reason_h = client.verify_content_item({
            "category": "prophetic_hadith",
            "source": "Sahih al-Bukhari",
            "hadith_collection": "Sahih al-Bukhari",
            "arabic": "إِنَّمَا الأَعْمَالُ بِالنِّيَّاتِ",
        })
        self.assertFalse(ok_h)
        self.assertIn("number", reason_h.lower())

    def test_04_api_cache_ttl_expiration(self):
        client = UmmahApiClient(api_key="mock", cache_ttl_seconds=60)
        stale = {"cached_at": "2020-01-01T00:00:00Z", "data": {"ok": True}}
        self.assertFalse(client._is_cache_entry_valid(stale))

        s_client = SunnahApiClient(api_key="mock", cache_ttl_seconds=60)
        self.assertFalse(s_client._is_cache_entry_valid(stale))

    def test_05_quran_sync_modes(self):
        ts_segs = _split_quran_phrases(
            arabic="بِسْمِ اللَّهِ",
            translit="Bismillah",
            translation="In the name of Allah",
            duration=10.0,
            timing_segments=[{"arabic": "بِسْمِ اللَّهِ", "start": 0.5, "end": 4.5}],
        )
        self.assertEqual(ts_segs[0]["sync_mode"], "timestamped")
        self.assertEqual(ts_segs[0]["end"], 4.5)

        complete = _split_quran_phrases(
            arabic="قُلْ هُوَ اللَّهُ أَحَدٌ",
            translit="Qul huwa Allahu ahad",
            translation="Say, He is Allah, [who is] One.",
            duration=10.0,
        )
        self.assertEqual(len(complete), 1)
        self.assertEqual(complete[0]["sync_mode"], "complete_verse")

    def test_06_workflow_manual_default_dry_run_and_tests_present(self):
        yml = Path(".github/workflows/noorpost.yml").read_text(encoding="utf-8")
        self.assertIn("Run Pre-Deployment Automated Tests", yml)
        self.assertIn("default: true", yml)


if __name__ == "__main__":
    unittest.main()
