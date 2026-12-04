"""Command-line entry point: `uv run popmap <command>`.

Each pipeline step (SPEC section 7) gets a subcommand as it is written, and
`build` will run them all in order. Paths are relative to the directory the
command is run from, normally the repository root.
"""

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

from popmap.build_crosswalk import build_crosswalk
from popmap.crosswalk import CrosswalkError
from popmap.fetch_boundaries import fetch_boundaries
from popmap.fetch_population import fetch_population
from popmap.http import SourceUnavailableError, ThrottledClient
from popmap.istat.boundaries import GENERALISED_FILE, BoundaryError
from popmap.istat.demo_site import DiscoveryError
from popmap.istat.posas import PosasFormatError
from popmap.istat.reconstruction import ReconstructionFormatError
from popmap.istat.sardinia_codes import SARDINIA_FILE, SardiniaCodesError
from popmap.istat.sdmx_check import CrossCheckMismatchError
from popmap.istat.situas import SITUAS_URL, SituasFormatError
from popmap.manifest import compare_downloads, load_previous_downloads
from popmap.raw_cache import DownloadRecord

RAW_DIR = Path("data/raw")
INTERIM_DIR = Path("data/interim")
MANIFEST = Path("site/data/manifest.json")
DEMO_SITE = "https://demo.istat.it/"  # every population file comes from here

# Failures that mean "the source is unreachable, no longer looks as expected,
# or disagrees with itself". They end the run with their message and leave
# the last good data in place.
SOURCE_PROBLEMS = (
    SourceUnavailableError,
    DiscoveryError,
    PosasFormatError,
    ReconstructionFormatError,
    CrossCheckMismatchError,
    BoundaryError,
    SituasFormatError,
    CrosswalkError,
    SardiniaCodesError,
)


def run_fetch_population() -> int:
    """Download and read ISTAT's population files, then report what changed."""
    result = fetch_population(ThrottledClient(), RAW_DIR, INTERIM_DIR)
    print(f"POSAS years: {min(result.downloads.posas)}-{max(result.downloads.posas)}")
    print(result.cross_check.summary())
    report_changes(result.downloads.records(), lambda url: url.startswith(DEMO_SITE))
    return 0


def report_changes(records: list[DownloadRecord], owned: Callable[[str], bool]) -> None:
    """Print which of this step's files are new, revised or gone since the published manifest.

    The manifest lists every step's files; `owned` picks out this step's by
    URL, so another step's files are not reported as removed.
    """
    previous = [record for record in load_previous_downloads(MANIFEST) if owned(record.url)]
    changes = compare_downloads(previous, records)
    if not changes:
        print("No new or revised files since the last manifest.")
    for change in changes:
        print(change.describe())


def run_fetch_boundaries() -> int:
    """Download and read ISTAT's newest boundary file, then report what changed."""
    result = fetch_boundaries(ThrottledClient(), RAW_DIR, INTERIM_DIR)
    boundaries = result.boundaries
    print(
        f"Reference geography: {boundaries.reference_date} "
        f"({len(boundaries.regions)} regions, {len(boundaries.provinces)} UTS, "
        f"{len(boundaries.municipalities)} municipalities)"
    )
    report_changes([result.download.record], lambda url: bool(GENERALISED_FILE.search(url)))
    return 0


def run_build_crosswalk() -> int:
    """Download SITUAS's events and municipality list, build the crosswalk, report."""
    result = build_crosswalk(ThrottledClient(), RAW_DIR, INTERIM_DIR)
    report = result.report
    print(f"Crosswalk onto {report['reference_date']}: {report['lifetimes']} code lifetimes")
    print(f"  methods: {report['methods']}")
    print(
        f"  Sardinian code file: {report['sardinia_code_pairs_checked']} pairs, all matching SITUAS"
    )
    later = len(report["events_after_reference_date"])
    print(f"  {later} SITUAS events after the reference date left out")
    for event in report["cross_uts_partial_transfers"]:
        print(
            f"  partial transfer across UTS, ignored: {event['date']} {event['name']} "
            f"({event['uts']}) to {event['related_name']} ({event['related_uts']})"
        )
    report_changes(
        [cached.record for cached in result.downloads],
        lambda url: url.startswith(SITUAS_URL) or bool(SARDINIA_FILE.search(url)),
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse the command line and run the requested pipeline step."""
    parser = argparse.ArgumentParser(prog="popmap", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "fetch-population",
        help="download ISTAT's municipal population files (about 5 minutes, throttled)",
    )
    commands.add_parser(
        "fetch-boundaries",
        help="download ISTAT's newest boundary file (about 1 minute, throttled)",
    )
    commands.add_parser(
        "build-crosswalk",
        help="build the municipal crosswalk from SITUAS (needs fetch-boundaries; ~1 minute)",
    )
    args = parser.parse_args(argv)

    try:
        if args.command == "fetch-population":
            return run_fetch_population()
        if args.command == "fetch-boundaries":
            return run_fetch_boundaries()
        if args.command == "build-crosswalk":
            return run_build_crosswalk()
    except SOURCE_PROBLEMS as error:
        print(f"popmap {args.command} failed; previous outputs are unchanged.", file=sys.stderr)
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


def entry_point() -> None:
    """Run `main` and pass its exit code to the shell (used by the `popmap` command)."""
    sys.exit(main())
