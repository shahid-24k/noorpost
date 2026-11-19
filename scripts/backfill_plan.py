#!/usr/bin/env python3
"""
scripts/backfill_plan.py — CLI for Generating Historical Backfill Plan

Usage:
    python scripts/backfill_plan.py inventory.json --ig ig_media.json --state noorpost_state.json -o plan.json

Input formats:
    inventory.json: List of objects with keys:
        - filename: str
        - dropbox_path: str (optional)
        - sha256: str
        - caption: str (optional)
        - direct_video_url: str (optional)
        - size: int (optional)

    ig_media.json: List of objects with keys:
        - id: str
        - caption: str
        - timestamp: str
        - permalink: str
        - media_type: str

    noorpost_state.json: Existing v2.0 schema state file.
"""

import sys
import json
import argparse
from typing import Optional, Any, Dict, List
from pathlib import Path

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from publisher.ledger import PublicationLedger
from publisher.backfill import BackfillPlanner


def load_json(path: Optional[str]) -> Any:
    if not path or not Path(path).exists():
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def main():
    parser = argparse.ArgumentParser(
        description="Generate machine-readable backfill plan for historical NoorPost videos."
    )
    parser.add_argument("inventory", help="Path to inventory.json file")
    parser.add_argument("--ig", help="Path to ig_media.json file (Instagram history)", default=None)
    parser.add_argument("--state", help="Path to noorpost_state.json file", default=None)
    parser.add_argument("-o", "--output", help="Path to output plan.json", default="plan.json")

    args = parser.parse_args()

    inventory_data = load_json(args.inventory)
    if not inventory_data:
        print(f"Error: inventory file '{args.inventory}' not found or empty.", file=sys.stderr)
        sys.exit(1)

    ig_data = load_json(args.ig) or []
    state_data = load_json(args.state) or {}

    ledger = PublicationLedger()
    if state_data:
        ledger.load_from_dict(state_data)

    planner = BackfillPlanner(ledger=ledger)
    plan = planner.generate_plan(
        inventory_items=inventory_data,
        ig_media_items=ig_data,
        existing_state=state_data,
        output_file=args.output,
    )

    summary = plan.get("summary", {})
    print("=" * 60)
    print("              NOORPOST HISTORICAL BACKFILL PLAN")
    print("=" * 60)
    print(f"Total inventory scanned:  {summary.get('total_inventory_scanned', 0)}")
    print(f"Unique binary videos:     {summary.get('unique_binary_hashes', 0)}")
    print(f"Duplicate source copies:  {summary.get('duplicate_sources', 0)}")
    print(f"Already published:        {summary.get('already_published', 0)}")
    print(f"Ready for backfill:       {summary.get('ready_for_backfill', 0)}")
    print(f"Needs manual review:      {summary.get('needs_review', 0)}")
    print(f"Excluded:                 {summary.get('excluded', 0)}")
    print("=" * 60)
    print(f"Plan file generated: {args.output}")


if __name__ == "__main__":
    main()
