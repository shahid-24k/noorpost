"""
publisher/deduplication.py — Binary & Semantic Deduplication Engine
Provides exact binary SHA-256 deduplication and secondary content similarity detection.
"""

import re
import hashlib
from typing import Dict, Any, List, Optional, Tuple, Set
from pathlib import Path


def compute_file_sha256(file_path: Path, block_size: int = 65536) -> str:
    """Calculate streaming plain SHA-256 hash of a file."""
    hasher = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(block_size), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def compute_dropbox_content_hash(file_path: Path) -> str:
    """
    Calculate Dropbox-compatible content_hash:
    Splits file into 4 MB (4,194,304 bytes) blocks, hashes each with SHA-256,
    concatenates all block digests, and hashes the concatenated digests with SHA-256.
    Matches Dropbox FileMetadata.content_hash exactly.
    """
    BLOCK_SIZE = 4 * 1024 * 1024  # 4 MB
    block_hashes = b""
    with open(file_path, "rb") as f:
        while True:
            chunk = f.read(BLOCK_SIZE)
            if not chunk:
                break
            block_hashes += hashlib.sha256(chunk).digest()
    return hashlib.sha256(block_hashes).hexdigest()


def compute_bytes_sha256(data: bytes) -> str:
    """Calculate SHA-256 hash of bytes."""
    return hashlib.sha256(data).hexdigest()


def normalize_caption(caption: str) -> str:
    """
    Normalize caption for similarity comparison:
    - Removes social media hashtags (#islam, #quran, etc.)
    - Removes audio attribution / decorative footers (🎵 ...)
    - Collapses whitespace and lowercases
    - Strips punctuation
    """
    if not caption:
        return ""

    text = caption.strip()

    # Remove audio attribution
    text = re.sub(r"🎵[^\n]*", "", text)
    text = re.sub(r"Audio:[^\n]*", "", text, flags=re.IGNORECASE)

    # Remove hashtags
    text = re.sub(r"#\w+", "", text)

    # Remove emojis and miscellaneous symbols
    # Keep Arabic characters, alphanumeric, basic punctuation
    text = re.sub(r"[\r\n\t]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip().lower()

    # Strip basic ASCII punctuation for fuzzy matching
    text = re.sub(r"[.,!?;:\"'()\[\]{}]", "", text)
    return text.strip()


def compute_caption_hash(caption: str) -> str:
    """Compute deterministic SHA-256 of normalized caption."""
    norm = normalize_caption(caption)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


# Regexes for extracting Islamic content references
QURAN_REGEX = re.compile(
    r"(?:qur'?an|surah|surat)\s+(?:al-?[a-z]+\s+)?(?:(\d{1,3})[:\s]+)?(\d{1,3})",
    re.IGNORECASE,
)
HADITH_BUKHARI_REGEX = re.compile(
    r"(?:sahih\s+al-?bukhari|bukhari)\s*[:#\s]*(\d+)",
    re.IGNORECASE,
)
HADITH_MUSLIM_REGEX = re.compile(
    r"(?:sahih\s+muslim|muslim)\s*[:#\s]*(\d+)",
    re.IGNORECASE,
)


def extract_content_reference(
    caption: str,
    source_hint: Optional[str] = None,
) -> Optional[str]:
    """
    Extract canonical Islamic content reference (e.g. 'Qur'an 2:201', 'Sahih al-Bukhari 1').
    Uses source_hint if provided, otherwise parses caption.
    """
    combined = f"{source_hint or ''} {caption or ''}".strip()

    m_q = QURAN_REGEX.search(combined)
    if m_q:
        surah, ayah = m_q.group(1), m_q.group(2)
        if surah and ayah:
            return f"Qur'an {int(surah)}:{int(ayah)}"
        elif ayah:
            return f"Qur'an Ayah {int(ayah)}"

    m_b = HADITH_BUKHARI_REGEX.search(combined)
    if m_b:
        h_num = m_b.group(1)
        return f"Sahih al-Bukhari {int(h_num)}"

    m_m = HADITH_MUSLIM_REGEX.search(combined)
    if m_m:
        h_num = m_m.group(1)
        return f"Sahih Muslim {int(h_num)}"

    return None


class DeduplicationEngine:
    """
    Separates exact binary duplicates from semantic content similarity.
    """

    @staticmethod
    def process_inventory(
        inventory_items: List[Dict[str, Any]]
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Takes raw inventory items (each with at least 'filename', 'sha256', and optional 'caption').
        Groups by SHA-256 to isolate exact binary duplicates.
        Selects canonical source per SHA-256 (earliest filename/timestamp).
        Marks non-canonical identical copies as DUPLICATE_SOURCE.
        Checks for semantic similarity across different binaries.

        Returns (processed_items, stats_summary).
        """
        by_sha: Dict[str, List[Dict[str, Any]]] = {}
        for item in inventory_items:
            sha = item.get("sha256", "")
            if not sha:
                # If sha256 is missing, fall back to unique filename
                sha = f"unknown_{item.get('filename')}"
            by_sha.setdefault(sha, []).append(item)

        processed: List[Dict[str, Any]] = []
        canonical_count = 0
        duplicate_count = 0
        similar_count = 0

        # Pass 1: Binary Exact Match
        for sha, group in by_sha.items():
            # Sort by filename so canonical selection is deterministic
            sorted_group = sorted(group, key=lambda x: x.get("filename", ""))
            canonical = sorted_group[0]
            canonical_fn = canonical.get("filename", "")

            # Canonical entry
            c_copy = dict(canonical)
            c_copy["is_canonical"] = True
            c_copy["canonical_source_id"] = sha
            if "status" not in c_copy or c_copy["status"] == "DISCOVERED":
                c_copy["status"] = "READY"
            processed.append(c_copy)
            canonical_count += 1

            # Exact duplicates
            for dup in sorted_group[1:]:
                d_copy = dict(dup)
                d_copy["is_canonical"] = False
                d_copy["canonical_source_id"] = sha
                d_copy["canonical_filename"] = canonical_fn
                d_copy["status"] = "DUPLICATE_SOURCE"
                d_copy["duplicate_reason"] = f"Identical binary SHA-256 to {canonical_fn}"
                processed.append(d_copy)
                duplicate_count += 1

        # Pass 2: Semantic Content Reference and Caption Similarity Detection
        by_ref: Dict[str, List[Dict[str, Any]]] = {}
        canonical_items = [p for p in processed if p.get("is_canonical")]
        seen_pairs: Set[Tuple[str, str]] = set()

        for item in canonical_items:
            cap = item.get("caption", "")
            ref = extract_content_reference(cap, item.get("content_reference"))
            if ref:
                item["content_reference"] = ref
                by_ref.setdefault(ref, []).append(item)

        # Flag semantically similar videos by reference
        for ref, group in by_ref.items():
            if len(group) > 1:
                for member in group[1:]:
                    pair_key = (group[0].get("filename", ""), member.get("filename", ""))
                    if pair_key not in seen_pairs:
                        seen_pairs.add(pair_key)
                        similar_count += 1
                        member["semantic_similar_to"] = group[0].get("filename")
                        member["semantic_reference"] = ref

        # Also detect high caption similarity among canonical items not already linked
        for i in range(len(canonical_items)):
            for j in range(i + 1, len(canonical_items)):
                item1 = canonical_items[i]
                item2 = canonical_items[j]
                fn1, fn2 = item1.get("filename", ""), item2.get("filename", "")
                if (fn1, fn2) in seen_pairs or (fn2, fn1) in seen_pairs:
                    continue

                cap1 = normalize_caption(item1.get("caption", ""))
                cap2 = normalize_caption(item2.get("caption", ""))
                if not cap1 or not cap2:
                    continue

                w1 = set(cap1.split())
                w2 = set(cap2.split())
                sim = len(w1 & w2) / len(w1 | w2) if (w1 | w2) else 0.0
                if sim >= 0.65:
                    seen_pairs.add((fn1, fn2))
                    similar_count += 1
                    item2["semantic_similar_to"] = fn1
                    item2["semantic_similarity_score"] = round(sim, 3)

        stats = {
            "total_items": len(inventory_items),
            "unique_binary_hashes": canonical_count,
            "duplicate_binary_sources": duplicate_count,
            "semantically_similar_pairs": similar_count,
        }

        return processed, stats
