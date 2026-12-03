"""The downloads section of `manifest.json`, and spotting what changed since the last run.

The manifest (SPEC section 7) is published with the site and lists, among
other things, every file the pipeline downloaded: URL, retrieval time, size
and SHA-256 checksum (ADR 0002, requirement 2). The scheduled run compares
this run's downloads with the last published manifest (requirement 3): a
URL not seen before is a new file (typically a new year), and a known URL
with a different checksum is a revision. Either one means a rebuild and a
pull request; no change means the run stops there.

The rest of the manifest is written by the export step.
"""

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from popmap.raw_cache import DownloadRecord

ChangeKind = Literal["new", "revised", "removed"]


@dataclass(frozen=True)
class FileChange:
    """One difference between the last manifest's downloads and this run's."""

    kind: ChangeKind
    url: str
    old_sha256: str | None  # None for a new file
    new_sha256: str | None  # None for a removed file

    def describe(self) -> str:
        """A one-line summary for the run log and the pull request."""
        name = self.url.rsplit("/", 1)[-1]
        if self.kind == "new":
            return f"New file: {name}"
        if self.kind == "removed":
            return f"No longer offered: {name}"
        return f"Revised: {name} (checksum {self.old_sha256!s:.12} -> {self.new_sha256!s:.12})"


def downloads_to_json(records: Sequence[DownloadRecord]) -> list[dict[str, object]]:
    """Turn download records into the list stored under `downloads` in the manifest."""
    return [asdict(record) for record in sorted(records, key=lambda record: record.url)]


def load_previous_downloads(manifest_path: Path) -> list[DownloadRecord]:
    """Read the downloads of the last published manifest; none if there is no manifest yet."""
    if not manifest_path.exists():
        return []
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    return [DownloadRecord(**entry) for entry in manifest.get("downloads", [])]


def compare_downloads(
    previous: Sequence[DownloadRecord], current: Sequence[DownloadRecord]
) -> list[FileChange]:
    """List the files that are new, revised or gone since the previous run, sorted by URL.

    Files are matched by URL. The retrieval time is ignored: downloading the
    same bytes again is not a change.
    """
    old = {record.url: record.sha256 for record in previous}
    new = {record.url: record.sha256 for record in current}
    changes: list[FileChange] = []
    for url in sorted(old.keys() | new.keys()):
        if url not in old:
            changes.append(FileChange("new", url, None, new[url]))
        elif url not in new:
            changes.append(FileChange("removed", url, old[url], None))
        elif old[url] != new[url]:
            changes.append(FileChange("revised", url, old[url], new[url]))
    return changes
