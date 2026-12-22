"""
publisher/ledger.py — Authoritative Publication Ledger for NoorPost
Maintains complete lifecycle tracking of every video and publishing attempt
with append-only event histories, atomic persistence, and v2.0 schema compatibility.
"""

import os
import json
import tempfile
import threading
from datetime import datetime, timezone
from dataclasses import dataclass, field, asdict
from typing import Dict, Any, List, Optional, Set
from pathlib import Path


class LedgerStatus:
    DISCOVERED = "DISCOVERED"
    GENERATED = "GENERATED"
    VALIDATED = "VALIDATED"
    UPLOADED_TO_DROPBOX = "UPLOADED_TO_DROPBOX"
    READY_FOR_MAKE = "READY_FOR_MAKE"
    DUPLICATE_SOURCE = "DUPLICATE_SOURCE"
    ALREADY_PUBLISHED = "ALREADY_PUBLISHED"
    READY = "READY"
    INTENT = "INTENT"
    CONTAINER_CREATED = "CONTAINER_CREATED"
    CONTAINER_PROCESSING = "CONTAINER_PROCESSING"
    CONTAINER_FINISHED = "CONTAINER_FINISHED"
    PUBLISH_SENT = "PUBLISH_SENT"
    PUBLISH_UNKNOWN = "PUBLISH_UNKNOWN"
    PUBLISHED = "PUBLISHED"
    PUBLISHED_NEEDS_RECONCILIATION = "PUBLISHED_NEEDS_RECONCILIATION"
    NEEDS_RECONCILIATION = "NEEDS_RECONCILIATION"
    FAILED = "FAILED"
    FAILED_RETRYABLE = "FAILED_RETRYABLE"
    FAILED_PERMANENT = "FAILED_PERMANENT"
    NEEDS_REVIEW = "NEEDS_REVIEW"


VALID_STATUSES: Set[str] = {
    LedgerStatus.DISCOVERED,
    LedgerStatus.GENERATED,
    LedgerStatus.VALIDATED,
    LedgerStatus.UPLOADED_TO_DROPBOX,
    LedgerStatus.READY_FOR_MAKE,
    LedgerStatus.DUPLICATE_SOURCE,
    LedgerStatus.ALREADY_PUBLISHED,
    LedgerStatus.READY,
    LedgerStatus.INTENT,
    LedgerStatus.CONTAINER_CREATED,
    LedgerStatus.CONTAINER_PROCESSING,
    LedgerStatus.CONTAINER_FINISHED,
    LedgerStatus.PUBLISH_SENT,
    LedgerStatus.PUBLISH_UNKNOWN,
    LedgerStatus.PUBLISHED,
    LedgerStatus.PUBLISHED_NEEDS_RECONCILIATION,
    LedgerStatus.NEEDS_RECONCILIATION,
    LedgerStatus.FAILED,
    LedgerStatus.FAILED_RETRYABLE,
    LedgerStatus.FAILED_PERMANENT,
    LedgerStatus.NEEDS_REVIEW,
}

TERMINAL_STATUSES: Set[str] = {
    LedgerStatus.DUPLICATE_SOURCE,
    LedgerStatus.ALREADY_PUBLISHED,
    LedgerStatus.PUBLISHED,
    LedgerStatus.FAILED_PERMANENT,
}

# Permitted state transitions for validation
ALLOWED_TRANSITIONS: Dict[str, Set[str]] = {
    LedgerStatus.DISCOVERED: {
        LedgerStatus.GENERATED,
        LedgerStatus.VALIDATED,
        LedgerStatus.UPLOADED_TO_DROPBOX,
        LedgerStatus.READY_FOR_MAKE,
        LedgerStatus.DUPLICATE_SOURCE,
        LedgerStatus.ALREADY_PUBLISHED,
        LedgerStatus.READY,
        LedgerStatus.INTENT,
        LedgerStatus.NEEDS_REVIEW,
        LedgerStatus.FAILED,
        LedgerStatus.FAILED_PERMANENT,
    },
    LedgerStatus.GENERATED: {
        LedgerStatus.VALIDATED,
        LedgerStatus.FAILED,
        LedgerStatus.FAILED_PERMANENT,
        LedgerStatus.NEEDS_REVIEW,
    },
    LedgerStatus.VALIDATED: {
        LedgerStatus.UPLOADED_TO_DROPBOX,
        LedgerStatus.READY,
        LedgerStatus.FAILED,
        LedgerStatus.FAILED_PERMANENT,
        LedgerStatus.NEEDS_REVIEW,
    },
    LedgerStatus.UPLOADED_TO_DROPBOX: {
        LedgerStatus.READY_FOR_MAKE,
        LedgerStatus.READY,
        LedgerStatus.FAILED,
        LedgerStatus.FAILED_RETRYABLE,
        LedgerStatus.FAILED_PERMANENT,
        LedgerStatus.NEEDS_REVIEW,
    },
    LedgerStatus.READY_FOR_MAKE: {
        LedgerStatus.INTENT,
        LedgerStatus.PUBLISH_SENT,
        LedgerStatus.PUBLISHED,
        LedgerStatus.PUBLISH_UNKNOWN,
        LedgerStatus.NEEDS_RECONCILIATION,
        LedgerStatus.FAILED,
        LedgerStatus.FAILED_RETRYABLE,
        LedgerStatus.FAILED_PERMANENT,
        LedgerStatus.NEEDS_REVIEW,
    },
    LedgerStatus.DUPLICATE_SOURCE: {
        LedgerStatus.NEEDS_REVIEW,  # Operator review can reclassify
    },
    LedgerStatus.ALREADY_PUBLISHED: {
        LedgerStatus.NEEDS_REVIEW,  # Re-audit review
    },
    LedgerStatus.READY: {
        LedgerStatus.INTENT,
        LedgerStatus.NEEDS_REVIEW,
        LedgerStatus.FAILED_RETRYABLE,
        LedgerStatus.FAILED_PERMANENT,
    },
    LedgerStatus.INTENT: {
        LedgerStatus.CONTAINER_CREATED,
        LedgerStatus.FAILED_RETRYABLE,
        LedgerStatus.FAILED_PERMANENT,
        LedgerStatus.NEEDS_REVIEW,
        LedgerStatus.READY,  # If aborted before external call
    },
    LedgerStatus.CONTAINER_CREATED: {
        LedgerStatus.CONTAINER_PROCESSING,
        LedgerStatus.CONTAINER_FINISHED,
        LedgerStatus.FAILED_RETRYABLE,
        LedgerStatus.FAILED_PERMANENT,
        LedgerStatus.NEEDS_REVIEW,
    },
    LedgerStatus.CONTAINER_PROCESSING: {
        LedgerStatus.CONTAINER_FINISHED,
        LedgerStatus.FAILED_RETRYABLE,
        LedgerStatus.FAILED_PERMANENT,
        LedgerStatus.NEEDS_REVIEW,
    },
    LedgerStatus.CONTAINER_FINISHED: {
        LedgerStatus.PUBLISH_SENT,
        LedgerStatus.FAILED_RETRYABLE,
        LedgerStatus.FAILED_PERMANENT,
        LedgerStatus.NEEDS_REVIEW,
    },
    LedgerStatus.PUBLISH_SENT: {
        LedgerStatus.PUBLISHED,
        LedgerStatus.PUBLISH_UNKNOWN,  # Network drop/timeout during publish
        LedgerStatus.FAILED_RETRYABLE,
        LedgerStatus.FAILED_PERMANENT,
        LedgerStatus.NEEDS_REVIEW,
    },
    LedgerStatus.PUBLISH_UNKNOWN: {
        LedgerStatus.PUBLISHED,  # Reconciled from Instagram API query
        LedgerStatus.ALREADY_PUBLISHED,
        LedgerStatus.PUBLISHED_NEEDS_RECONCILIATION,
        LedgerStatus.NEEDS_RECONCILIATION,
        LedgerStatus.FAILED,
        LedgerStatus.FAILED_PERMANENT,
        LedgerStatus.NEEDS_REVIEW,
    },
    LedgerStatus.PUBLISHED: set(),  # Terminal success
    LedgerStatus.PUBLISHED_NEEDS_RECONCILIATION: {
        LedgerStatus.PUBLISHED,
        LedgerStatus.NEEDS_RECONCILIATION,
        LedgerStatus.NEEDS_REVIEW,
    },
    LedgerStatus.NEEDS_RECONCILIATION: {
        LedgerStatus.PUBLISHED,
        LedgerStatus.ALREADY_PUBLISHED,
        LedgerStatus.FAILED,
        LedgerStatus.FAILED_PERMANENT,
        LedgerStatus.NEEDS_REVIEW,
    },
    LedgerStatus.FAILED: {
        LedgerStatus.READY,
        LedgerStatus.READY_FOR_MAKE,
        LedgerStatus.GENERATED,
        LedgerStatus.FAILED_RETRYABLE,
        LedgerStatus.FAILED_PERMANENT,
        LedgerStatus.NEEDS_REVIEW,
    },
    LedgerStatus.FAILED_RETRYABLE: {
        LedgerStatus.READY,
        LedgerStatus.INTENT,
        LedgerStatus.FAILED_PERMANENT,
        LedgerStatus.NEEDS_REVIEW,
    },
    LedgerStatus.FAILED_PERMANENT: {
        LedgerStatus.NEEDS_REVIEW,
    },
    LedgerStatus.NEEDS_REVIEW: {
        LedgerStatus.READY,
        LedgerStatus.ALREADY_PUBLISHED,
        LedgerStatus.DUPLICATE_SOURCE,
        LedgerStatus.FAILED_PERMANENT,
        LedgerStatus.PUBLISHED,
    },
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass
class LedgerEvent:
    timestamp: str
    from_status: str
    to_status: str
    reason: str
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "LedgerEvent":
        return cls(
            timestamp=data.get("timestamp", _utc_now_iso()),
            from_status=data.get("from_status", ""),
            to_status=data.get("to_status", ""),
            reason=data.get("reason", ""),
            metadata=data.get("metadata", {}),
        )


@dataclass
class LedgerEntry:
    source_filename: str
    dropbox_path: str
    sha256: str
    caption_hash: str
    content_hash: Optional[str] = None
    content_reference: Optional[str] = None
    canonical_source_id: Optional[str] = None
    instagram_account_id: str = "17841463111853515"
    status: str = LedgerStatus.DISCOVERED
    container_id: Optional[str] = None
    media_id: Optional[str] = None
    permalink: Optional[str] = None
    created_at: str = field(default_factory=_utc_now_iso)
    updated_at: str = field(default_factory=_utc_now_iso)
    retry_count: int = 0
    error_details: Optional[str] = None
    reconciliation_status: Optional[str] = None
    events: List[Dict[str, Any]] = field(default_factory=list)

    def __post_init__(self):
        if self.status not in VALID_STATUSES:
            raise ValueError(f"Invalid status '{self.status}'. Must be one of {sorted(VALID_STATUSES)}")
        if not self.events:
            initial_event = LedgerEvent(
                timestamp=self.created_at,
                from_status="",
                to_status=self.status,
                reason="Initial ledger entry creation",
            )
            self.events.append(initial_event.to_dict())

    def transition_to(
        self,
        new_status: str,
        reason: str,
        metadata: Optional[Dict[str, Any]] = None,
        force: bool = False,
    ) -> None:
        """
        Transition entry to a new status with validation and event recording.
        If force=True, bypasses transition graph validation (for administrative resets).
        """
        if new_status not in VALID_STATUSES:
            raise ValueError(f"Invalid target status '{new_status}'")

        if not force:
            allowed = ALLOWED_TRANSITIONS.get(self.status, set())
            if new_status not in allowed:
                raise ValueError(
                    f"Illegal status transition from '{self.status}' to '{new_status}'. "
                    f"Allowed targets: {sorted(allowed)}"
                )

        now = _utc_now_iso()
        event = LedgerEvent(
            timestamp=now,
            from_status=self.status,
            to_status=new_status,
            reason=reason,
            metadata=metadata or {},
        )
        self.events.append(event.to_dict())
        self.status = new_status
        self.updated_at = now

        if new_status == LedgerStatus.FAILED_RETRYABLE:
            self.retry_count += 1
        if metadata and "error" in metadata:
            self.error_details = str(metadata["error"])

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "LedgerEntry":
        return cls(
            source_filename=data["source_filename"],
            dropbox_path=data["dropbox_path"],
            sha256=data.get("sha256", ""),
            caption_hash=data.get("caption_hash", ""),
            content_hash=data.get("content_hash"),
            content_reference=data.get("content_reference"),
            canonical_source_id=data.get("canonical_source_id"),
            instagram_account_id=data.get("instagram_account_id", "17841463111853515"),
            status=data.get("status", LedgerStatus.DISCOVERED),
            container_id=data.get("container_id"),
            media_id=data.get("media_id"),
            permalink=data.get("permalink"),
            created_at=data.get("created_at", _utc_now_iso()),
            updated_at=data.get("updated_at", _utc_now_iso()),
            retry_count=data.get("retry_count", 0),
            error_details=data.get("error_details"),
            reconciliation_status=data.get("reconciliation_status"),
            events=data.get("events", []),
        )


class PublicationLedger:
    """
    Authoritative ledger manager. Provides atomic persistence, conflict-free
    merges, query helpers, and v2.0 state file synchronization.
    """

    def __init__(self, state_file_path: Optional[Path] = None):
        self.state_file_path = state_file_path or Path("assets/state/noorpost_state.json")
        self._entries: Dict[str, LedgerEntry] = {}  # Key: sha256 or source_filename
        self._filename_index: Dict[str, str] = {}    # filename -> key
        self._sha_index: Dict[str, str] = {}         # sha256 -> key
        self._content_hash_index: Dict[str, str] = {}  # content_hash -> key
        self._raw_state: Dict[str, Any] = {}         # Preserves full v2.0 schema keys
        self._dropbox_rev: Optional[str] = None     # Revision tag for conditional updates
        self._lock = threading.RLock()

    def load_from_dict(self, state_data: Dict[str, Any], rev: Optional[str] = None) -> None:
        """Load state and ledger entries from dictionary while preserving full schema v2.0."""
        with self._lock:
            self._raw_state = dict(state_data)
            self._dropbox_rev = rev
            self._entries.clear()
            self._filename_index.clear()
            self._sha_index.clear()
            self._content_hash_index.clear()

            ledger_items = state_data.get("publication_ledger", [])
            for item in ledger_items:
                entry = LedgerEntry.from_dict(item)
                key = entry.content_hash or entry.sha256 or entry.source_filename
                self._entries[key] = entry
                self._filename_index[entry.source_filename] = key
                if entry.sha256:
                    self._sha_index[entry.sha256] = key
                if entry.content_hash:
                    self._content_hash_index[entry.content_hash] = key

    def load_from_file(self, path: Optional[Path] = None) -> None:
        """Load state directly from a local JSON file."""
        target = path or self.state_file_path
        if not target.exists():
            return
        with open(target, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.load_from_dict(data)

    def save_to_file(self, path: Optional[Path] = None) -> None:
        """
        Atomically save current state and ledger to file using a temporary file
        and atomic rename, preventing corruption from crashes mid-write.
        """
        with self._lock:
            target = path or self.state_file_path
            target.parent.mkdir(parents=True, exist_ok=True)

            out_data = self.to_dict()

            # Atomic write via temporary file
            temp_dir = target.parent
            with tempfile.NamedTemporaryFile("w", dir=temp_dir, delete=False, encoding="utf-8") as tf:
                json.dump(out_data, tf, indent=2, ensure_ascii=False)
                tf.flush()
                os.fsync(tf.fileno())
                temp_name = tf.name

            # Atomic replace
            os.replace(temp_name, target)

    def to_dict(self) -> Dict[str, Any]:
        """Export state dictionary ensuring schema v2.0 backwards compatibility."""
        with self._lock:
            out = dict(self._raw_state)
            out["version"] = "2.0"
            out["last_sync"] = _utc_now_iso()

            # Serialize ledger entries
            out["publication_ledger"] = [entry.to_dict() for entry in self._entries.values()]

            # Synchronize high-level publications array for backwards compatibility
            existing_pubs = out.get("publications", [])
            pub_map = {p.get("remote_id"): p for p in existing_pubs if p.get("remote_id")}

            for entry in self._entries.values():
                if entry.status in (LedgerStatus.PUBLISHED, LedgerStatus.ALREADY_PUBLISHED):
                    pub_key = entry.dropbox_path
                    if pub_key not in pub_map:
                        pub_map[pub_key] = {
                            "video_id": 0,
                            "platform": "instagram_direct",
                            "status": "success",
                            "remote_url": entry.permalink,
                            "remote_id": entry.media_id or entry.dropbox_path,
                            "error_message": None,
                            "attempted_at": entry.updated_at,
                        }

            out["publications"] = list(pub_map.values())
            return out

    def get_entry(self, identifier: str) -> Optional[LedgerEntry]:
        """Retrieve entry by SHA-256, Dropbox content_hash, or filename."""
        with self._lock:
            if identifier in self._entries:
                return self._entries[identifier]
            if identifier in self._content_hash_index:
                return self._entries[self._content_hash_index[identifier]]
            if identifier in self._sha_index:
                return self._entries[self._sha_index[identifier]]
            if identifier in self._filename_index:
                return self._entries[self._filename_index[identifier]]
            return None

    def upsert_entry(self, entry: LedgerEntry) -> LedgerEntry:
        """Insert or update entry in ledger."""
        with self._lock:
            key = entry.content_hash or entry.sha256 or entry.source_filename
            self._entries[key] = entry
            self._filename_index[entry.source_filename] = key
            if entry.sha256:
                self._sha_index[entry.sha256] = key
            if entry.content_hash:
                self._content_hash_index[entry.content_hash] = key
            return entry

    def record_transition(
        self,
        identifier: str,
        new_status: str,
        reason: str,
        metadata: Optional[Dict[str, Any]] = None,
        force: bool = False,
    ) -> LedgerEntry:
        """Find entry and apply a status transition."""
        with self._lock:
            entry = self.get_entry(identifier)
            if not entry:
                raise KeyError(f"No ledger entry found for identifier '{identifier}'")
            entry.transition_to(new_status, reason, metadata=metadata, force=force)
            return entry

    def find_by_status(self, status: str) -> List[LedgerEntry]:
        """Return all entries with matching status."""
        with self._lock:
            return [e for e in self._entries.values() if e.status == status]

    def all_entries(self) -> List[LedgerEntry]:
        """Return all ledger entries."""
        with self._lock:
            return list(self._entries.values())

    def get_published_sha256_set(self) -> Set[str]:
        """Set of all SHA-256 and Dropbox content_hashes that have already been published."""
        with self._lock:
            published_statuses = {
                LedgerStatus.PUBLISHED,
                LedgerStatus.ALREADY_PUBLISHED,
            }
            published_hashes: Set[str] = set()
            for e in self._entries.values():
                if e.status in published_statuses:
                    if e.sha256:
                        published_hashes.add(e.sha256)
                    if e.content_hash:
                        published_hashes.add(e.content_hash)
            return published_hashes

    def get_in_flight_set(self) -> Set[str]:
        """Set of SHA-256 or filenames currently in flight."""
        with self._lock:
            in_flight_statuses = {
                LedgerStatus.INTENT,
                LedgerStatus.CONTAINER_CREATED,
                LedgerStatus.CONTAINER_PROCESSING,
                LedgerStatus.CONTAINER_FINISHED,
                LedgerStatus.PUBLISH_SENT,
                LedgerStatus.PUBLISH_UNKNOWN,
            }
            return {
                (e.sha256 or e.source_filename)
                for e in self._entries.values()
                if e.status in in_flight_statuses
            }

    @property
    def dropbox_rev(self) -> Optional[str]:
        return self._dropbox_rev

    @dropbox_rev.setter
    def dropbox_rev(self, value: Optional[str]) -> None:
        self._dropbox_rev = value
