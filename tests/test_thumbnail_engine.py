import tempfile
import unittest
from pathlib import Path
from PIL import Image

from thumbnail_engine import (
    ALL_THUMBNAIL_CATEGORIES,
    detect_thumbnail_category,
    generate_contact_sheet,
    generate_grid_crop_preview,
    generate_highlight_cover,
    generate_thumbnail,
    generate_thumbnail_title,
    validate_thumbnail,
)


class TestThumbnailEngine(unittest.TestCase):
    def test_all_ten_categories_generate_valid_1080x1920_covers(self):
        self.assertEqual(len(ALL_THUMBNAIL_CATEGORIES), 10)
        with tempfile.TemporaryDirectory() as tmp:
            covers = []
            for idx, cat in enumerate(ALL_THUMBNAIL_CATEGORIES):
                out = Path(tmp) / f"cover_{idx}.jpg"
                item = {
                    "category": "daily_duas",
                    "source": "Qur'an 2:201",
                    "translation": "Our Lord, grant us good in this world and the Hereafter.",
                }
                generate_thumbnail(item, output_path=out, category_override=cat)
                ok, err, meta = validate_thumbnail(out)
                self.assertTrue(ok, err)
                self.assertEqual((meta["width"], meta["height"]), (1080, 1920))
                covers.append(out)

            grid_out = Path(tmp) / "grid.jpg"
            generate_grid_crop_preview(covers[0], grid_out)
            with Image.open(grid_out) as im:
                self.assertEqual(im.size, (1080, 1350))

            sheet_out = Path(tmp) / "sheet.jpg"
            generate_contact_sheet(covers, sheet_out)
            self.assertTrue(sheet_out.is_file())

            hl_out = Path(tmp) / "hl_dua.jpg"
            generate_highlight_cover("DU'A", hl_out)
            with Image.open(hl_out) as im:
                self.assertEqual(im.size, (1080, 1080))

    def test_category_detection_and_short_title(self):
        self.assertEqual(detect_thumbnail_category({"category": "quranic_verses", "source": "Qur'an 2:286"}), "QUR'AN")
        self.assertEqual(detect_thumbnail_category({"category": "prophetic_hadith", "source": "Sahih al-Bukhari 1"}), "HADITH")
        self.assertEqual(detect_thumbnail_category({"category": "daily_duas", "source": "Sahih Muslim 2739"}), "DU'A")
        title = generate_thumbnail_title({"translation": "Actions are according to intentions."})
        self.assertLessEqual(len(title.split()), 6)
