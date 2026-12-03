"""Store downloaded files under their SHA-256 checksum, and describe each download.

ADR 0002 requires a checksum for every downloaded file in the manifest, and a
raw cache keyed by the same checksum. Keying by content rather than by name
means an unchanged file is stored once however often it is downloaded, and a
revised file (same name, new content) can never be mistaken for the old one.

Files live in `data/raw/`, which is gitignored (SPEC section 3).
"""

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse


@dataclass(frozen=True)
class DownloadRecord:
    """What the manifest records about one downloaded file (ADR 0002, requirement 2)."""

    url: str
    retrieved_at: str  # ISO 8601, UTC, to the second
    size_bytes: int
    sha256: str


@dataclass(frozen=True)
class CachedFile:
    """A downloaded file: its manifest record and where its bytes are on disk."""

    record: DownloadRecord
    path: Path


def sha256_hex(content: bytes) -> str:
    """Return the SHA-256 checksum of `content` as 64 lowercase hex characters."""
    return hashlib.sha256(content).hexdigest()


def utc_now_iso() -> str:
    """Return the current UTC time as an ISO 8601 string, to the second."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def store(content: bytes, url: str, cache_dir: Path, retrieved_at: str) -> CachedFile:
    """Save `content` in the cache unless identical bytes are already there.

    The file name is `<sha256>-<name in the URL>`: the checksum makes it
    unique, the original name keeps it recognisable when browsing the folder.
    """
    checksum = sha256_hex(content)
    original_name = PurePosixPath(urlparse(url).path).name or "download"
    path = cache_dir / f"{checksum}-{original_name}"
    if not path.exists():
        cache_dir.mkdir(parents=True, exist_ok=True)
        # Write to a temporary name first, so an interrupted run never leaves
        # a truncated file under a checksum it does not match.
        partial = path.with_name(path.name + ".partial")
        partial.write_bytes(content)
        partial.replace(path)
    record = DownloadRecord(
        url=url, retrieved_at=retrieved_at, size_bytes=len(content), sha256=checksum
    )
    return CachedFile(record=record, path=path)
