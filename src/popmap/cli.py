"""Command-line entry point: `uv run popmap <command>`.

Each pipeline step (SPEC section 7) has a subcommand, and `build` runs
them all in order, from a clean checkout to the files in `site/data/`.
Paths are relative to the directory the command is run from, normally the
repository root.
"""

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

from popmap.adapter import GeographyAdapter
from popmap.build_crosswalk import build_crosswalk
from popmap.crosswalk import CrosswalkError
from popmap.eurostat import EurostatFormatError
from popmap.export import ExportError, export
from popmap.fetch_boundaries import fetch_boundaries
from popmap.fetch_population import fetch_population
from popmap.harmonise import HarmoniseError, harmonise
from popmap.http import SourceUnavailableError, ThrottledClient
from popmap.istat.adapter import IstatAdapter
from popmap.istat.boundaries import GENERALISED_FILE, BoundaryError
from popmap.istat.census import CENSUS_DIR, CensusFormatError, fetch_census
from popmap.istat.demo_site import DiscoveryError
from popmap.istat.posas import PosasFormatError
from popmap.istat.reconstruction import ReconstructionFormatError
from popmap.istat.sardinia_codes import SARDINIA_FILE, SardiniaCodesError
from popmap.istat.sdmx_check import CrossCheckMismatchError
from popmap.istat.situas import SITUAS_URL, SituasFormatError
from popmap.manifest import compare_downloads, load_previous_downloads
from popmap.raw_cache import DownloadRecord
from popmap.validate import ValidationError, validate

RAW_DIR = Path("data/raw")
INTERIM_DIR = Path("data/interim")
SITE_DATA_DIR = Path("site/data")
MANIFEST = SITE_DATA_DIR / "manifest.json"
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
    CensusFormatError,
)
# Failures of the pipeline's own checks, or a step run before the ones it needs.
PIPELINE_PROBLEMS = (
    *SOURCE_PROBLEMS,
    HarmoniseError,
    ValidationError,
    EurostatFormatError,
    ExportError,
    FileNotFoundError,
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


def is_release_file(url: str) -> bool:
    """A bulk file whose change is a new release (SPEC section 7): population or boundaries.

    SITUAS reports and Eurostat are left out: they change every month without
    changing the map (SITUAS lists events after the reference date, Eurostat
    only validates).
    """
    return url.startswith(DEMO_SITE) or bool(GENERALISED_FILE.search(url))


NO_RELEASE = 3  # exit code of `release-changes` when nothing new was published


def run_release_changes(previous: Path) -> int:
    """Compare the release files of `previous` with the current manifest, as a Markdown list.

    Exit code 0 when something changed, `NO_RELEASE` when nothing did, so the
    scheduled workflow can decide whether to open a pull request.
    """
    old = [r for r in load_previous_downloads(previous) if is_release_file(r.url)]
    new = [r for r in load_previous_downloads(MANIFEST) if is_release_file(r.url)]
    changes = compare_downloads(old, new)
    for change in changes:
        print(f"- {change.describe()}")
    if not changes:
        print("No new or revised ISTAT population or boundary files.")
        return NO_RELEASE
    return 0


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


def run_harmonise() -> int:
    """Put every year on the reference geography and report the national totals."""
    adapter: GeographyAdapter = IstatAdapter(INTERIM_DIR)
    table = harmonise(adapter, INTERIM_DIR)
    country = table[table["level"] == "country"]
    first, last = country.iloc[0], country.iloc[-1]
    print(
        f"Harmonised {len(table)} rows onto {adapter.reference_version()}: "
        f"Italy {first['population']:,} ({first['year']}) to {last['population']:,} "
        f"({last['year']}{', ' + last['flags'] if last['flags'] else ''})"
    )
    return 0


def run_validate() -> int:
    """Run every check on the harmonised data and print one line per check."""
    report = validate(ThrottledClient(), RAW_DIR, INTERIM_DIR)
    when = f"Eurostat {report.eurostat_years}, updated {report.eurostat_updated}"
    print(f"Validation passed ({when}):")
    print(report.summary())
    return 0


def run_export() -> int:
    """Write the site's data files from the validated tables."""
    manifest = export(IstatAdapter(INTERIM_DIR), INTERIM_DIR, SITE_DATA_DIR)
    for name, record in manifest["artefacts"].items():
        print(f"  {SITE_DATA_DIR / name}: {record['bytes']:,} bytes")
    return 0


def run_fetch_census() -> int:
    """Download the census series 1951-2001 once and keep it in the repository (ADR 0014)."""
    table = fetch_census(ThrottledClient())
    totals = table.groupby("year")["population"].sum()
    for year, total in totals.items():
        print(f"  census {year}: Italy {total:,}")
    print(f"Written to {CENSUS_DIR}/. Commit it: `popmap build` reads it from there.")
    return 0


def run_build() -> int:
    """Every step in order; the first failure stops the run and keeps the last good data."""
    for name, (function, _) in COMMANDS.items():
        if name == "build":
            continue
        print(f"== popmap {name}", flush=True)
        function()
    return 0


# name -> (function, help); in pipeline order (SPEC section 7).
COMMANDS: dict[str, tuple[Callable[[], int], str]] = {
    "fetch-population": (
        run_fetch_population,
        "download ISTAT's municipal population files (about 5 minutes, throttled)",
    ),
    "fetch-boundaries": (
        run_fetch_boundaries,
        "download ISTAT's newest boundary file (under a minute, throttled)",
    ),
    "build-crosswalk": (
        run_build_crosswalk,
        "build the municipal crosswalk from SITUAS (needs fetch-boundaries; about 1 minute)",
    ),
    "harmonise": (
        run_harmonise,
        "put every year on the reference geography (needs the three steps above)",
    ),
    "validate": (
        run_validate,
        "check the harmonised data, including against Eurostat (needs harmonise)",
    ),
    "export": (
        run_export,
        "write site/data/: population table, TopoJSON, manifest (needs validate and mapshaper)",
    ),
    "build": (run_build, "run every step above in order (about 8 minutes, throttled)"),
}


def main(argv: list[str] | None = None) -> int:
    """Parse the command line and run the requested pipeline step."""
    parser = argparse.ArgumentParser(prog="popmap", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, (_, help_text) in COMMANDS.items():
        commands.add_parser(name, help=help_text)
    changes = commands.add_parser(
        "release-changes",
        help="list new or revised ISTAT bulk files since an earlier manifest (exit 3 if none)",
    )
    changes.add_argument("previous", type=Path, help="the manifest.json of the last release")
    # Not part of `build`: the census table is downloaded once and committed (ADR 0014).
    commands.add_parser(
        "fetch-census",
        help=f"download the 1951-2001 census series into {CENSUS_DIR}/ (one slow SDMX request)",
    )
    args = parser.parse_args(argv)
    if args.command == "release-changes":
        return run_release_changes(args.previous)

    try:
        if args.command == "fetch-census":
            return run_fetch_census()
        return COMMANDS[args.command][0]()
    except PIPELINE_PROBLEMS as error:
        print(f"popmap {args.command} failed; previous outputs are unchanged.", file=sys.stderr)
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1


def entry_point() -> None:
    """Run `main` and pass its exit code to the shell (used by the `popmap` command)."""
    sys.exit(main())
