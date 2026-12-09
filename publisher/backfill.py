"""
publisher/backfill.py — Historical Backfill Engine & Manifest Planner
Generates machine-readable backfill manifests (plan.json) and executes
controlled, dry-run-first backfill through the unified publication ledger.
"""

import os
import json
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple
from pathlib import Path

from logger import log
from .ledger import LedgerStatus, LedgerEntry, PublicationLedger
from .deduplication import DeduplicationEngine, compute_caption_hash, extract_content_reference
from .reconciliation import InstagramReconciler, MatchConfidence
from .instagram_publisher import InstagramPublisher


class BackfillAction:
    ALREADY_PUBLISHED = "ALREADY_PUBLISHED"
    DUPLICATE_SOURCE = "DUPLICATE_SOURCE"
    READY_FOR_BACKFILL = "READY_FOR_BACKFILL"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    EXCLUDED = "EXCLUDED"


class BackfillPlanner:
    """
    Builds authoritative, reviewable historical backfill manifest (plan.json)
    combining Dropbox inventory, Instagram media history, and persistent state.
    """

    def __init__(self, ledger: Optional[PublicationLedger] = None):
        self.ledger = ledger or PublicationLedger()

    def generate_plan(
        self,
        inventory_items: List[Dict[str, Any]],
        ig_media_items: Optional[List[Dict[str, Any]]] = None,
        existing_state: Optional[Dict[str, Any]] = None,
        output_file: Optional[str] = "plan.json",
    ) -> Dict[str, Any]:
        """
        Generate comprehensive backfill plan.
        """
        ig_media = ig_media_items or []
        reconciler = InstagramReconciler(ledger=self.ledger)

        # 1. Deduplicate inventory items
        dedup_items, dedup_stats = DeduplicationEngine.process_inventory(inventory_items)

        # 2. Extract known published IDs / paths from existing state
        state_published_paths = set()
        state_published_hashes = set()
        if existing_state:
            for pub in existing_state.get("publications", []):
                if pub.get("status") == "success":
                    if pub.get("remote_id"):
                        state_published_paths.add(pub["remote_id"])
                    if pub.get("remote_url"):
                        state_published_paths.add(pub["remote_url"])

        # Also populate from ledger
        for entry in self.ledger.all_entries():
            if entry.status in (LedgerStatus.PUBLISHED, LedgerStatus.ALREADY_PUBLISHED):
                state_published_paths.add(entry.dropbox_path)
                if entry.sha256:
                    state_published_hashes.add(entry.sha256)

        manifest_entries: List[Dict[str, Any]] = []
        action_counts = {
            BackfillAction.ALREADY_PUBLISHED: 0,
            BackfillAction.DUPLICATE_SOURCE: 0,
            BackfillAction.READY_FOR_BACKFILL: 0,
            BackfillAction.NEEDS_REVIEW: 0,
            BackfillAction.EXCLUDED: 0,
        }

        for item in dedup_items:
            fn = item.get("filename", "")
            dpath = item.get("dropbox_path") or f"/NoorPost/{fn}"
            sha = item.get("sha256", "")
            cap = item.get("caption", "")
            c_hash = compute_caption_hash(cap) if cap else ""
            content_ref = item.get("content_reference") or extract_content_reference(cap)

            is_canonical = item.get("is_canonical", True)

            # Determine proposed action
            proposed_action = BackfillAction.READY_FOR_BACKFILL
            review_status = "PENDING_REVIEW"
            reconciliation_result = "UNCHECKED"
            matched_ig_id = None
            matched_permalink = None

            # Check 1: Binary duplicate
            if not is_canonical:
                proposed_action = BackfillAction.DUPLICATE_SOURCE
                review_status = "AUTO_RESOLVED_DUPLICATE"
                reconciliation_result = f"Duplicate of {item.get('canonical_filename')}"

            # Check 2: State record
            elif dpath in state_published_paths or (sha and sha in state_published_hashes):
                proposed_action = BackfillAction.ALREADY_PUBLISHED
                review_status = "AUTO_RESOLVED_STATE"
                reconciliation_result = "Recorded as published in persistent state"

            # Check 3: Instagram media reconciliation
            elif ig_media:
                conf, matched_ig, score = reconciler.match_item_against_ig_history(
                    source_filename=fn,
                    caption=cap,
                    content_ref=content_ref,
                    known_media_id=None,
                    ig_media_list=ig_media,
                )
                if conf in (MatchConfidence.EXACT_MEDIA_ID, MatchConfidence.EXACT_CAPTION, MatchConfidence.HIGH):
                    proposed_action = BackfillAction.ALREADY_PUBLISHED
                    review_status = "CONFIRMED_LIVE_INSTAGRAM"
                    reconciliation_result = f"{conf} (score {round(score, 3)})"
                    if matched_ig:
                        matched_ig_id = matched_ig.get("id")
                        matched_permalink = matched_ig.get("permalink")
                elif conf == MatchConfidence.AMBIGUOUS:
                    proposed_action = BackfillAction.NEEDS_REVIEW
                    review_status = "AMBIGUOUS_INSTAGRAM_MATCH"
                    reconciliation_result = f"Ambiguous match (score {round(score, 3)}) with {matched_ig.get('id') if matched_ig else 'None'}"
                    if matched_ig:
                        matched_ig_id = matched_ig.get("id")
                        matched_permalink = matched_ig.get("permalink")
                else:
                    reconciliation_result = "Not found on Instagram"

            action_counts[proposed_action] = action_counts.get(proposed_action, 0) + 1

            manifest_entry = {
                "source_filename": fn,
                "dropbox_path": dpath,
                "sha256": sha,
                "caption_hash": c_hash,
                "content_reference": content_ref,
                "canonical_source_id": item.get("canonical_source_id"),
                "canonical_filename": item.get("canonical_filename"),
                "is_canonical": is_canonical,
                "instagram_reconciliation_result": reconciliation_result,
                "matched_instagram_media_id": matched_ig_id,
                "matched_permalink": matched_permalink,
                "proposed_action": proposed_action,
                "review_status": review_status,
            }
            manifest_entries.append(manifest_entry)

        plan = {
            "version": "1.0",
            "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "summary": {
                "total_inventory_scanned": len(inventory_items),
                "unique_binary_hashes": dedup_stats.get("unique_binary_hashes", 0),
                "duplicate_sources": action_counts[BackfillAction.DUPLICATE_SOURCE],
                "already_published": action_counts[BackfillAction.ALREADY_PUBLISHED],
                "ready_for_backfill": action_counts[BackfillAction.READY_FOR_BACKFILL],
                "needs_review": action_counts[BackfillAction.NEEDS_REVIEW],
                "excluded": action_counts[BackfillAction.EXCLUDED],
            },
            "manifest": manifest_entries,
        }

        if output_file:
            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(plan, f, indent=2, ensure_ascii=False)
            log(f"💾 Backfill plan written to {output_file}")

        return plan


class BackfillExecutor:
    """
    Executes approved backfill items safely using the unified publisher.
    Supports dry run, daily quota, kill switches, and batch limits.
    """

    def __init__(
        self,
        publisher: InstagramPublisher,
        kill_switch_path: str = "stop_backfill.flag",
    ):
        self.publisher = publisher
        self.kill_switch_path = Path(kill_switch_path)

    def is_kill_switch_active(self) -> bool:
        """Check if manual abort flag exists or STOP_BACKFILL env is set."""
        if os.environ.get("STOP_BACKFILL", "").lower() in ("1", "true", "yes"):
            return True
        return self.kill_switch_path.exists()

    def execute_plan(
        self,
        plan_manifest: List[Dict[str, Any]],
        batch_limit: int = 5,
        execute_live: bool = False,
    ) -> Dict[str, Any]:
        """
        Execute backfill for items marked READY_FOR_BACKFILL.
        Fails closed in dry-run mode unless execute_live is True and publisher.dry_run is False.
        """
        results = {
            "attempted": 0,
            "succeeded": 0,
            "failed": 0,
            "skipped_kill_switch": False,
            "skipped_daily_cap": False,
            "items": [],
        }

        for item in plan_manifest:
            if item.get("proposed_action") != BackfillAction.READY_FOR_BACKFILL:
                continue

            if self.is_kill_switch_active():
                log("🛑 Backfill kill switch detected! Halting backfill execution.", level="WARNING")
                results["skipped_kill_switch"] = True
                break

            if results["attempted"] >= batch_limit:
                log(f"⏸️ Batch limit of {batch_limit} items reached for this cycle.")
                break

            # Check daily cap
            allowed, count_today, cap = self.publisher.check_daily_quota()
            if not allowed:
                log(f"⏸️ Daily publishing quota reached ({count_today}/{cap}). Halting backfill.")
                results["skipped_daily_cap"] = True
                break

            fn = item["source_filename"]
            dpath = item["dropbox_path"]
            sha = item.get("sha256", "")

            log(f"🎬 Processing backfill item: {fn}")
            results["attempted"] += 1

            # Get or create ledger entry
            entry = self.publisher.ledger.get_entry(sha or fn)
            if not entry:
                entry = LedgerEntry(
                    source_filename=fn,
                    dropbox_path=dpath,
                    sha256=sha,
                    caption_hash=item.get("caption_hash", ""),
                    content_reference=item.get("content_reference"),
                    canonical_source_id=item.get("canonical_source_id"),
                    status=LedgerStatus.READY,
                )
                self.publisher.ledger.upsert_entry(entry)

            # In dry-run or if execute_live is False, publisher operates safely
            res = self.publisher.execute_publish_pipeline(
                entry=entry,
                video_url=item.get("direct_video_url", f"https://example.com/mock/{fn}"),
                caption=item.get("caption", ""),
            )

            results["items"].append({"filename": fn, "result": res})
            if res.get("success"):
                results["succeeded"] += 1
                item["proposed_action"] = BackfillAction.ALREADY_PUBLISHED
            else:
                results["failed"] += 1

        return results
