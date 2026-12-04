"""Pipeline step 3: build the municipal crosswalk from SITUAS (ADR 0005).

What it does, in order (SPEC section 7):

1. Read the reference date written by step 2 (`fetch_boundaries`).
2. Download SITUAS report 129 (every municipal event since 1991) and report
   61 (the municipalities in force on the reference date), into the raw cache.
3. Check that report 61 lists exactly the municipalities of the boundary
   file: the map and the data must be on the same units.
4. Download ISTAT's Sardinian code file and check that its 377 old-to-new
   pairs are exactly SITUAS's Sardinian recodes of that day (ADR 0005).
5. Build the crosswalk (`crosswalk.py`): follow every code's events forward
   to the reference date, ignoring later events.
6. Write `crosswalk.parquet`, report 61 as `reference_municipalities.parquet`
   (for its NUTS 2024 codes), a report (events left out because they come
   after the reference date, and partial transfers that cross a UTS
   boundary, ADR 0005) and the download records, to `data/interim/`.

As in the other steps, nothing is written until everything has succeeded.
Two requests to SITUAS, a third ISTAT host whose limits are unknown, and
two to istat.it, all through the same 15-second throttle.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from popmap.crosswalk import CrosswalkError, cross_uts_partial_transfers, crosswalk_from_events
from popmap.fetch_boundaries import LAYER_FILES, REFERENCE
from popmap.http import ThrottledClient
from popmap.istat import sardinia_codes, situas
from popmap.manifest import downloads_to_json
from popmap.raw_cache import CachedFile, store, utc_now_iso

CROSSWALK_TABLE = "crosswalk.parquet"
CROSSWALK_REPORT = "crosswalk_report.json"
REFERENCE_MUNICIPALITIES = "reference_municipalities.parquet"  # SITUAS report 61
DOWNLOADS_LIST = "crosswalk_downloads.json"


@dataclass(frozen=True)
class CrosswalkResult:
    """What one run of the step downloaded, built and found worth reporting."""

    downloads: list[CachedFile]
    crosswalk: pd.DataFrame
    report: dict[str, Any]


def reference_date(interim_dir: Path) -> str:
    """The reference date written by `fetch_boundaries`."""
    path = interim_dir / REFERENCE
    if not path.exists():
        raise CrosswalkError(f"{path} is missing: run `popmap fetch-boundaries` first.")
    return str(json.loads(path.read_text(encoding="utf-8"))["reference_date"])


def boundary_codes(interim_dir: Path) -> set[str]:
    """The municipality codes of the boundary file written by `fetch_boundaries`."""
    table = pd.read_parquet(interim_dir / LAYER_FILES["municipalities"], columns=["PRO_COM_T"])
    return set(table["PRO_COM_T"])


def build_report(events: pd.DataFrame, crosswalk: pd.DataFrame, date: str) -> dict[str, Any]:
    """The facts a reviewer should see on each run."""
    later = events[events["date"] > date]
    crossing = cross_uts_partial_transfers(events, date)
    return {
        "reference_date": date,
        "lifetimes": len(crosswalk),
        "methods": crosswalk["method"].value_counts().sort_index().to_dict(),
        "events_after_reference_date": later[
            ["date", "event_type", "code", "name", "related_code", "related_name"]
        ].to_dict(orient="records"),
        "cross_uts_partial_transfers": crossing.to_dict(orient="records"),
    }


def build_crosswalk(
    client: ThrottledClient,
    cache_dir: Path,
    interim_dir: Path,
    now: Callable[[], str] = utc_now_iso,
) -> CrosswalkResult:
    """Run the whole step: download, check against the boundaries, build, then write."""
    date = reference_date(interim_dir)
    downloads = []
    for report_id in (situas.EVENTS_REPORT, situas.MUNICIPALITIES_REPORT):
        url = situas.report_url(report_id, date)
        downloads.append(store(client.get(url).content, url, cache_dir, now()))
    events = situas.parse_events(downloads[0].path.read_text(encoding="utf-8"))
    municipalities = situas.parse_municipalities(downloads[1].path.read_text(encoding="utf-8"))
    listed = set(municipalities["code"])

    mapped = boundary_codes(interim_dir)
    if listed != mapped:
        raise CrosswalkError(
            f"SITUAS's municipalities of {date} differ from the boundary file's: "
            f"only in SITUAS {sorted(listed - mapped)[:5]}, "
            f"only in the boundaries {sorted(mapped - listed)[:5]}"
        )

    page = client.get(sardinia_codes.CODES_PAGE_URL).text
    url = sardinia_codes.sardinia_file_url(page)
    downloads.append(store(client.get(url).content, url, cache_dir, now()))
    effective, pairs = sardinia_codes.read_sardinia_zip(downloads[2].path.read_bytes())
    checked = sardinia_codes.check_against_events(effective, pairs, events)

    crosswalk = crosswalk_from_events(events, listed, date)
    report = build_report(events, crosswalk, date)
    report["sardinia_code_pairs_checked"] = checked

    interim_dir.mkdir(parents=True, exist_ok=True)
    crosswalk.to_parquet(interim_dir / CROSSWALK_TABLE, index=False)
    municipalities.to_parquet(interim_dir / REFERENCE_MUNICIPALITIES, index=False)
    (interim_dir / CROSSWALK_REPORT).write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (interim_dir / DOWNLOADS_LIST).write_text(
        json.dumps(downloads_to_json([d.record for d in downloads]), indent=2) + "\n",
        encoding="utf-8",
    )
    return CrosswalkResult(downloads=downloads, crosswalk=crosswalk, report=report)
