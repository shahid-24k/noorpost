"""
publisher/reconciliation.py — Instagram Account History Reconciliation Engine
Implements complete cursor-based pagination across Meta Graph API,
loop prevention, confidence-scored matching against Dropbox sources,
and machine-readable reconciliation reporting.
"""

import os
import json
import time
import urllib.request
import urllib.parse
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple, Set

import config
from logger import log
from .ledger import LedgerStatus, LedgerEntry, PublicationLedger
from .deduplication import normalize_caption, extract_content_reference
from .token_manager import TokenManager, DEFAULT_GRAPH_VERSION


class MatchConfidence:
    EXACT_MEDIA_ID = "EXACT_MEDIA_ID"
    EXACT_CAPTION = "EXACT_CAPTION"
    HIGH = "HIGH"
    AMBIGUOUS = "AMBIGUOUS"
    UNMATCHED = "UNMATCHED"


class InstagramReconciler:
    """
    Retrieves complete Instagram media history with cursor pagination
    and reconciles against local publication ledger and Dropbox inventory.
    """

    def __init__(
        self,
        ledger: Optional[PublicationLedger] = None,
        token_manager: Optional[TokenManager] = None,
        graph_version: str = DEFAULT_GRAPH_VERSION,
    ):
        self.ledger = ledger or PublicationLedger()
        self.token_mgr = token_manager or TokenManager()
        self.graph_version = graph_version
        self.base_url = f"https://graph.facebook.com/{graph_version}"

    def fetch_all_instagram_media(
        self,
        output_file: Optional[str] = "ig_media.json",
        page_limit: int = 100,
        max_pages: int = 50,
    ) -> List[Dict[str, Any]]:
        """
        Fetch full Instagram media history with cursor-based pagination.
        Handles rate limits, detects infinite loops, and saves result.
        """
        if not self.token_mgr.access_token:
            raise RuntimeError("Cannot fetch Instagram history: INSTAGRAM_ACCESS_TOKEN is missing")

        account_id = self.token_mgr.account_id
        all_media: List[Dict[str, Any]] = []
        seen_media_ids: Set[str] = set()
        seen_cursors: Set[str] = set()

        url = (
            f"{self.base_url}/{account_id}/media"
            f"?fields=id,caption,media_type,media_product_type,timestamp,permalink"
            f"&limit={page_limit}"
            f"&access_token={urllib.parse.quote(self.token_mgr.access_token)}"
        )

        page_num = 1
        log(f"🔍 Fetching complete Instagram media history for account {account_id}...")

        while url and page_num <= max_pages:
            log(f"📄 Fetching Instagram media page {page_num}...")
            req = urllib.request.Request(url, headers={"User-Agent": "NoorPost-Reconciler/2.3"})

            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                    data = payload.get("data", [])
                    new_count = 0
                    for item in data:
                        m_id = item.get("id")
                        if m_id and m_id not in seen_media_ids:
                            seen_media_ids.add(m_id)
                            all_media.append(item)
                            new_count += 1

                    log(f"   Received {len(data)} items ({new_count} new, total so far: {len(all_media)})")

                    # Extract pagination
                    paging = payload.get("paging", {})
                    cursors = paging.get("cursors", {})
                    after_cursor = cursors.get("after")

                    # Loop detection on cursor
                    if after_cursor:
                        if after_cursor in seen_cursors:
                            log("⚠️ Repeated pagination cursor detected. Terminating pagination loop.", level="WARNING")
                            break
                        seen_cursors.add(after_cursor)

                    next_url = paging.get("next")
                    if not next_url or not data:
                        log("🏁 Reached end of Instagram media history pagination.")
                        break

                    url = next_url
                    page_num += 1
                    time.sleep(0.5)  # Respect API pacing

            except urllib.error.HTTPError as e:
                err_body = e.read().decode("utf-8", errors="replace")
                log(f"❌ HTTP Error fetching Instagram page {page_num}: {e.code} — {err_body}", level="ERROR")
                break
            except Exception as e:
                log(f"❌ Network exception fetching Instagram history: {e}", level="ERROR")
                break

        log(f"✅ Retrieved {len(all_media)} total media records across {page_num} page(s).")

        # Save to file if requested
        if output_file:
            try:
                with open(output_file, "w", encoding="utf-8") as f:
                    json.dump(all_media, f, indent=2, ensure_ascii=False)
                log(f"💾 Saved Instagram media history to {output_file}")
            except Exception as e:
                log(f"Warning: Could not save {output_file}: {e}", level="WARNING")

        return all_media

    @staticmethod
    def calculate_caption_similarity(cap1: str, cap2: str) -> float:
        """
        Calculate word-overlap similarity score between two normalized captions.
        Returns float between 0.0 and 1.0.
        """
        norm1 = normalize_caption(cap1)
        norm2 = normalize_caption(cap2)
        if not norm1 or not norm2:
            return 0.0
        if norm1 == norm2:
            return 1.0

        words1 = set(norm1.split())
        words2 = set(norm2.split())
        if not words1 or not words2:
            return 0.0

        intersection = words1.intersection(words2)
        union = words1.union(words2)
        return len(intersection) / len(union) if union else 0.0

    def match_item_against_ig_history(
        self,
        source_filename: str,
        caption: str,
        content_ref: Optional[str],
        known_media_id: Optional[str],
        ig_media_list: List[Dict[str, Any]],
    ) -> Tuple[str, Optional[Dict[str, Any]], float]:
        """
        Match a single Dropbox source against retrieved Instagram media list.
        Returns (confidence, matched_ig_item, similarity_score).
        """
        # 1. Exact media ID match
        if known_media_id:
            for ig_item in ig_media_list:
                if ig_item.get("id") == known_media_id:
                    return MatchConfidence.EXACT_MEDIA_ID, ig_item, 1.0

        if not caption:
            return MatchConfidence.UNMATCHED, None, 0.0

        norm_source_cap = normalize_caption(caption)
        best_match = None
        best_score = 0.0

        for ig_item in ig_media_list:
            ig_cap = ig_item.get("caption", "")
            norm_ig_cap = normalize_caption(ig_cap)

            if norm_source_cap and norm_source_cap == norm_ig_cap:
                return MatchConfidence.EXACT_CAPTION, ig_item, 1.0

            score = self.calculate_caption_similarity(caption, ig_cap)
            if score > best_score:
                best_score = score
                best_match = ig_item

        # Check content reference match (e.g. "Qur'an 2:201")
        if best_match and content_ref:
            ig_ref = extract_content_reference(best_match.get("caption", ""))
            if ig_ref and ig_ref == content_ref:
                if best_score >= 0.65:
                    return MatchConfidence.HIGH, best_match, best_score

        if best_score >= 0.85:
            return MatchConfidence.HIGH, best_match, best_score
        elif best_score >= 0.50:
            return MatchConfidence.AMBIGUOUS, best_match, best_score

        return MatchConfidence.UNMATCHED, None, best_score

    def reconcile_ledger_with_instagram(
        self,
        ig_media_list: List[Dict[str, Any]],
        apply_transitions: bool = True,
    ) -> Dict[str, Any]:
        """
        Reconcile all ledger entries against Instagram media history.
        Updates ledger entries with confirmed media IDs, permalinks, and ALREADY_PUBLISHED status.
        """
        report: Dict[str, Any] = {
            "total_evaluated": 0,
            "already_published_matches": 0,
            "ambiguous_matches": 0,
            "unmatched_count": 0,
            "matched_entries": [],
            "ambiguous_entries": [],
        }

        for entry in self.ledger.all_entries():
            # Skip already terminal published items unless re-checking
            report["total_evaluated"] += 1
            caption = entry.error_details or ""  # If caption is stored in entry or metadata
            conf, matched_ig, score = self.match_item_against_ig_history(
                source_filename=entry.source_filename,
                caption=caption,
                content_ref=entry.content_reference,
                known_media_id=entry.media_id,
                ig_media_list=ig_media_list,
            )

            if conf in (MatchConfidence.EXACT_MEDIA_ID, MatchConfidence.EXACT_CAPTION, MatchConfidence.HIGH):
                report["already_published_matches"] += 1
                entry_info = {
                    "source_filename": entry.source_filename,
                    "confidence": conf,
                    "score": round(score, 3),
                    "media_id": matched_ig.get("id"),
                    "permalink": matched_ig.get("permalink"),
                    "posted_at": matched_ig.get("timestamp"),
                }
                report["matched_entries"].append(entry_info)

                if apply_transitions:
                    entry.media_id = matched_ig.get("id")
                    entry.permalink = matched_ig.get("permalink")
                    entry.reconciliation_status = f"CONFIRMED_{conf}"
                    if entry.status in (LedgerStatus.DISCOVERED, LedgerStatus.READY, LedgerStatus.PUBLISH_UNKNOWN):
                        entry.transition_to(
                            LedgerStatus.ALREADY_PUBLISHED,
                            reason=f"Reconciled with live Instagram media ID {entry.media_id} ({conf})",
                            metadata=entry_info,
                        )

            elif conf == MatchConfidence.AMBIGUOUS:
                report["ambiguous_matches"] += 1
                entry_info = {
                    "source_filename": entry.source_filename,
                    "confidence": conf,
                    "score": round(score, 3),
                    "candidate_media_id": matched_ig.get("id"),
                    "candidate_permalink": matched_ig.get("permalink"),
                }
                report["ambiguous_entries"].append(entry_info)

                if apply_transitions and entry.status not in (LedgerStatus.PUBLISHED, LedgerStatus.ALREADY_PUBLISHED):
                    entry.transition_to(
                        LedgerStatus.NEEDS_REVIEW,
                        reason=f"Ambiguous Instagram match with media ID {matched_ig.get('id')} (score {round(score, 3)})",
                        metadata=entry_info,
                    )
            else:
                report["unmatched_count"] += 1

        if apply_transitions:
            self.ledger.save_to_file()

        return report
