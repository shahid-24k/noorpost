"""
scripts/build_dropbox_inventory.py — Build inventory.json from Dropbox /NoorPost folder
Reads metadata and caption files for all videos in /NoorPost (READ-ONLY).
"""

import sys
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from instagram import get_dropbox_client
from logger import log


def build_inventory(output_file: str = "inventory.json") -> list:
    dbx = get_dropbox_client()
    log("☁️ Scanning Dropbox /NoorPost folder for video inventory...")

    entries = []
    res = dbx.files_list_folder("/NoorPost")
    entries.extend(res.entries)
    while getattr(res, "has_more", False) is True:
        res = dbx.files_list_folder_continue(res.cursor)
        entries.extend(res.entries)

    mp4_map = {e.name: e for e in entries if e.name.endswith(".mp4")}
    txt_map = {e.name: e for e in entries if e.name.endswith(".txt")}

    log(f"Found {len(mp4_map)} MP4 videos and {len(txt_map)} caption files.")

    inventory = []
    for mp4_name, meta in sorted(mp4_map.items()):
        stem = Path(mp4_name).stem
        caption_name = f"{stem}_caption.txt"
        caption_text = ""

        if caption_name in txt_map:
            try:
                _, resp = dbx.files_download(f"/NoorPost/{caption_name}")
                caption_text = resp.content.decode("utf-8", errors="replace")
            except Exception as e:
                log(f"Warning: Could not download caption for {mp4_name}: {e}", level="WARNING")

        # Dropbox content_hash is a unique 256-bit hash of the binary content blocks
        item = {
            "filename": mp4_name,
            "dropbox_path": meta.path_display,
            "sha256": meta.content_hash or "",  # Dropbox binary content_hash
            "content_hash": meta.content_hash or "",
            "size": meta.size,
            "caption": caption_text,
        }
        inventory.append(item)

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(inventory, f, indent=2, ensure_ascii=False)

    log(f"✅ Generated {output_file} with {len(inventory)} items.")
    return inventory


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "inventory.json"
    build_inventory(out)
