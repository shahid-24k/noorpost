import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from roblox_stories import ISLAMIC_ROBLOX_STORIES, select_roblox_story, story_from_content
from roblox_3d_renderer import _clean_tts_text
from scripts.run_workflow import validate_and_build_command


class TestRobloxStoriesAndDispatch(unittest.TestCase):
    def test_all_stories_star_shahid_and_start_in_this_town(self):
        self.assertGreaterEqual(len(ISLAMIC_ROBLOX_STORIES), 4)
        for s in ISLAMIC_ROBLOX_STORIES:
            self.assertTrue("Shahid" in s["title"] or any("Shahid" in b["caption"] for b in s["beats"]))
            self.assertTrue(s["beats"][0]["caption"].startswith("In this town,"))
            self.assertTrue(s.get("source"))

    def test_select_roblox_story_by_id_and_index(self):
        self.assertEqual(select_roblox_story("fajr_walk")["id"], "fajr_walk")
        self.assertEqual(select_roblox_story("0")["id"], ISLAMIC_ROBLOX_STORIES[0]["id"])

    def test_story_from_content_builds_4_beats(self):
        st = story_from_content({"category": "daily_duas", "type": "Dua", "source": "Sahih Muslim 123", "translation": "Test"})
        self.assertEqual(len(st["beats"]), 4)
        self.assertTrue(st["beats"][0]["caption"].startswith("In this town,"))

    def test_tts_phonetic_cleaning(self):
        cleaned = _clean_tts_text("Shahid prayed Fajr ﷺ")
        self.assertIn("Shaahid", cleaned)
        self.assertIn("Fadjr", cleaned)
        self.assertIn("peace be upon him", cleaned)

    def test_workflow_dispatch_accepts_roblox_story(self):
        cmd = validate_and_build_command({"INPUT_CONTENT_TYPE": "roblox_story", "INPUT_DRY_RUN": "true"})
        self.assertIn("--roblox", cmd)
        self.assertIn("--preview", cmd)


if __name__ == "__main__":
    unittest.main()
