#!/usr/bin/env python3
"""
scripts/reconcile.py — CLI for Instagram History Reconciliation

Usage:
    python scripts/reconcile.py --fetch-ig ig_media.json
    python scripts/reconcile.py --reconcile --ig ig_media.json --state assets/state/noorpost_state.json
"""

import sys
import json
import argparse
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from publisher.ledger import PublicationLedger
from publisher.reconciliation import InstagramReconciler
from publisher.token_manager import TokenManager


def main():
    parser = argparse.ArgumentParser(description="Instagram History Reconciliation Tool")
    parser.add_argument("--fetch-ig", help="Fetch live Instagram media history and save to JSON file", default=None)
    parser.add_argument("--ig", help="Path to ig_media.json file", default="ig_media.json")
    parser.add_argument("--state", help="Path to state file", default="assets/state/noorpost_state.json")
    parser.add_argument("--dry-run", action="store_true", help="Do not save changes to state file")

    args = parser.parse_args()

    token_mgr = TokenManager()
    ledger = PublicationLedger()
    if Path(args.state).exists():
        ledger.load_from_file(Path(args.state))

    reconciler = InstagramReconciler(ledger=ledger, token_manager=token_mgr)

    if args.fetch_ig:
        if not token_mgr.is_configured():
            print("Error: Instagram access token not configured in environment or .env", file=sys.stderr)
            sys.exit(1)
        media = reconciler.fetch_all_instagram_media(output_file=args.fetch_ig)
        print(f"Fetched {len(media)} media records to {args.fetch_ig}")
        return

    # Reconciliation mode
    if Path(args.ig).exists():
        with open(args.ig, "r", encoding="utf-8") as f:
            ig_media = json.load(f)
    else:
        print(f"Error: Instagram media file '{args.ig}' not found.", file=sys.stderr)
        sys.exit(1)

    report = reconciler.reconcile_ledger_with_instagram(
        ig_media_list=ig_media,
        apply_transitions=not args.dry_run,
    )

    print("=" * 60)
    print("         INSTAGRAM RECONCILIATION SUMMARY")
    print("=" * 60)
    print(f"Total evaluated:      {report['total_evaluated']}")
    print(f"Confirmed matches:    {report['already_published_matches']}")
    print(f"Ambiguous matches:    {report['ambiguous_matches']}")
    print(f"Unmatched items:      {report['unmatched_count']}")
    print("=" * 60)


if __name__ == "__main__":
    main()
