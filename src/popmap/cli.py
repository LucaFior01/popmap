"""Command-line entry point: `uv run popmap <command>`.

Each step of the Italy pipeline (SPEC section 7) has a subcommand. `build`
runs every step of every scope (ADR 0020), from a clean checkout to the
files in `site/data/<scope>/`; `build --scope world` runs one scope. The
World and Europe scopes have few, fast steps, so they have no subcommands
of their own. Paths are relative to the directory the command is run from,
normally the repository root.
"""

import argparse
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from popmap.adapter import GeographyAdapter
from popmap.areas import AreasError, write_areas
from popmap.build_crosswalk import build_crosswalk
from popmap.cartogram.build import build_cartograms
from popmap.crosswalk import CrosswalkError
from popmap.europe.adapter import EuropeAdapter, EuropeAdapterError
from popmap.europe.fetch import POPULATION_URL as EUROPE_POPULATION_URL
from popmap.europe.fetch import fetch_europe
from popmap.europe.gisco import GiscoFormatError
from popmap.europe.validate import validate_europe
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
from popmap.istat.intercensal import INTERCENSAL_DIR, IntercensalFormatError, fetch_intercensal
from popmap.istat.posas import PosasFormatError
from popmap.istat.reconstruction import ReconstructionFormatError
from popmap.istat.sardinia_codes import SARDINIA_FILE, SardiniaCodesError
from popmap.istat.sdmx_check import CrossCheckMismatchError
from popmap.istat.situas import SITUAS_URL, SituasFormatError
from popmap.manifest import compare_downloads, load_previous_downloads
from popmap.raw_cache import DownloadRecord
from popmap.validate import ValidationError, validate
from popmap.world.adapter import WorldAdapter, WorldAdapterError
from popmap.world.fetch import fetch_world
from popmap.world.natural_earth import NaturalEarthFormatError
from popmap.world.validate import validate_world
from popmap.world.wpp import WppFormatError

SCOPES = ["italy", "europe", "world"]  # ADR 0020
RAW_DIR = Path("data/raw")  # shared by every scope: files are keyed by checksum
INTERIM_ROOT = Path("data/interim")
SITE_DATA_ROOT = Path("site/data")
INTERIM_DIR = INTERIM_ROOT / "italy"  # the Italy steps' own folder
SITE_DATA_DIR = SITE_DATA_ROOT / "italy"
MANIFEST = SITE_DATA_DIR / "manifest.json"
DEMO_SITE = "https://demo.istat.it/"  # every population file comes from here
# The UN, Eurostat and GISCO publish no rate limit; one request a second is polite.
OTHER_SOURCES_INTERVAL_S = 1.0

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
    IntercensalFormatError,
    WppFormatError,
    NaturalEarthFormatError,
    WorldAdapterError,
    GiscoFormatError,
    AreasError,
    EuropeAdapterError,
    EurostatFormatError,
)
# Failures of the pipeline's own checks, or a step run before the ones it needs.
PIPELINE_PROBLEMS = (
    *SOURCE_PROBLEMS,
    HarmoniseError,
    ValidationError,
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
    """A file whose change is a new release (SPEC section 7): population or boundaries.

    For Italy, ISTAT's bulk population files and boundary file; SITUAS
    reports and the Eurostat validation table are left out, since they
    change every month without changing the map. For Europe and the world,
    every population and boundary file, but not the lists used to find them.
    """
    return (
        url.startswith(DEMO_SITE)
        or bool(GENERALISED_FILE.search(url))
        or url.startswith(EUROPE_POPULATION_URL)
        or url.endswith((".csv.gz", "_update.zip", ".gpkg", "admin_0_countries.zip"))
    )


NO_RELEASE = 3  # exit code of `release-changes` when nothing new was published


def run_release_changes(previous: Path) -> int:
    """Compare the release files of an earlier `site/data/` with the current one, as Markdown.

    `previous` is a copy of `site/data/` from the last release, with one
    folder per scope. Exit code 0 when something changed, `NO_RELEASE` when
    nothing did, so the scheduled workflow can decide whether to open a
    pull request.
    """
    changes = []
    for scope in SCOPES:
        old = load_previous_downloads(previous / scope / "manifest.json")
        new = load_previous_downloads(SITE_DATA_ROOT / scope / "manifest.json")
        changes += compare_downloads(
            [r for r in old if is_release_file(r.url)], [r for r in new if is_release_file(r.url)]
        )
    for change in changes:
        print(f"- {change.describe()}")
    if not changes:
        print("No new or revised population or boundary files.")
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
    """Write the Italy scope's data files from the validated tables."""
    print_artefacts(export(IstatAdapter(INTERIM_DIR), INTERIM_DIR, SITE_DATA_DIR), SITE_DATA_DIR)
    return 0


def run_fetch_census() -> int:
    """Download the census series 1951-2001 once and keep it in the repository (ADR 0014)."""
    table = fetch_census(ThrottledClient())
    totals = table.groupby("year")["population"].sum()
    for year, total in totals.items():
        print(f"  census {year}: Italy {total:,}")
    print(f"Written to {CENSUS_DIR}/. Commit it: `popmap build` reads it from there.")
    return 0


def run_fetch_intercensal() -> int:
    """Download the yearly reconstructions 1982-2001 once and keep them (ADR 0016)."""
    tables = fetch_intercensal(ThrottledClient())
    for period, table in tables.items():
        totals = table.groupby("year")["population"].sum()
        first, last = totals.index.min(), totals.index.max()
        print(
            f"  reconstruction {period}: {table['municipality_code'].nunique():,} municipalities, "
            f"Italy {totals[first]:,} in {first}, {totals[last]:,} in {last}"
        )
    print(f"Written to {INTERCENSAL_DIR}/. Commit it: `popmap build` reads it from there.")
    return 0


def print_artefacts(manifest: dict[str, Any], folder: Path) -> None:
    """One line per exported file, with its size."""
    for name, record in manifest["artefacts"].items():
        print(f"  {folder / name}: {record['bytes']:,} bytes")


def print_checks(report: dict[str, Any]) -> None:
    """One line per validation check."""
    for check in report["checks"]:
        print(f"  {'ok  ' if check['passed'] else 'FAIL'} {check['name']}: {check['summary']}")


def build_italy() -> None:
    """Every Italy step in order (about 8 minutes, throttled)."""
    for name, (function, _) in COMMANDS.items():
        print(f"== popmap {name}", flush=True)
        function()


def build_world() -> None:
    """Fetch, harmonise, validate and export the World scope (under a minute)."""
    interim, site = INTERIM_ROOT / "world", SITE_DATA_ROOT / "world"
    last_year = datetime.now(UTC).year  # 1 January of this year is the last date shown
    sources = fetch_world(ThrottledClient(OTHER_SOURCES_INTERVAL_S), RAW_DIR, interim, last_year)
    print(f"WPP {sources['wpp_edition']}, years to {last_year}")
    adapter = WorldAdapter(interim)
    harmonise(adapter, interim)
    print_checks(validate_world(interim))
    print_artefacts(export(adapter, interim, site), site)


def build_europe() -> None:
    """Fetch, harmonise, validate and export the Europe scope (under a minute)."""
    interim, site = INTERIM_ROOT / "europe", SITE_DATA_ROOT / "europe"
    sources = fetch_europe(ThrottledClient(OTHER_SOURCES_INTERVAL_S), RAW_DIR, interim)
    print(f"NUTS {sources['nuts_version']}, Eurostat updated {sources['eurostat_updated']}")
    adapter = EuropeAdapter(interim)
    harmonise(adapter, interim)
    print_checks(validate_europe(interim))
    print_artefacts(export(adapter, interim, site), site)


BUILDS: dict[str, Callable[[], None]] = {
    "italy": build_italy,
    "europe": build_europe,
    "world": build_world,
}


def run_areas() -> int:
    """Write every scope's unit areas for the density measure (ADR 0039)."""
    for scope, path in write_areas(SITE_DATA_ROOT, RAW_DIR).items():
        print(f"{scope}: {path} ({path.stat().st_size:,} bytes)")
    return 0


def run_cartograms(scopes: list[str]) -> int:
    """Compute the contiguous cartograms of each scope from its published files (ADR 0028)."""
    for scope in scopes:
        print(f"== cartograms of {scope}", flush=True)
        for path in build_cartograms(scope, SITE_DATA_ROOT / scope):
            print(f"  {path}: {path.stat().st_size:,} bytes")
    return 0


def run_build(scopes: list[str]) -> int:
    """Build each scope in turn; the first failure stops the run and keeps the last good data.

    The cartograms come last, from the files just exported, so they always
    match the populations on the site.
    """
    for scope in scopes:
        print(f"=== scope {scope}", flush=True)
        BUILDS[scope]()
        run_cartograms([scope])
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
        "write site/data/italy/: population, TopoJSON, manifest (needs validate and mapshaper)",
    ),
}


def main(argv: list[str] | None = None) -> int:
    """Parse the command line and run the requested pipeline step."""
    parser = argparse.ArgumentParser(prog="popmap", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, (_, help_text) in COMMANDS.items():
        commands.add_parser(name, help=f"Italy: {help_text}")
    build = commands.add_parser(
        "build", help="build every scope, or those given with --scope (Italy takes 8 minutes)"
    )
    build.add_argument(
        "--scope", action="append", choices=SCOPES, help="a scope to build (repeatable)"
    )
    changes = commands.add_parser(
        "release-changes",
        help="list new or revised source files since an earlier site/data/ (exit 3 if none)",
    )
    changes.add_argument("previous", type=Path, help="a copy of site/data/ from the last release")
    # Not part of `build`: the census table is downloaded once and committed (ADR 0014).
    commands.add_parser(
        "fetch-census",
        help=f"download the 1951-2001 census series into {CENSUS_DIR}/ (one slow SDMX request)",
    )
    commands.add_parser(
        "fetch-intercensal",
        help=f"download the yearly reconstructions 1982-2001 into {INTERCENSAL_DIR}/ "
        "(a 27 MB file and one SDMX request)",
    )
    # Not part of `build`: areas change only with the geography (ADR 0039).
    commands.add_parser(
        "areas",
        help="write each scope's unit areas (km², for density) from fine boundaries to site/data/",
    )
    cartograms = commands.add_parser(
        "cartograms",
        help="recompute the contiguous cartograms from site/data/ (no download; about 20 minutes)",
    )
    cartograms.add_argument(
        "--scope", action="append", choices=SCOPES, help="a scope to compute (repeatable)"
    )
    args = parser.parse_args(argv)
    if args.command == "release-changes":
        return run_release_changes(args.previous)

    try:
        if args.command == "fetch-census":
            return run_fetch_census()
        if args.command == "fetch-intercensal":
            return run_fetch_intercensal()
        if args.command == "areas":
            return run_areas()
        if args.command == "cartograms":
            return run_cartograms(args.scope or SCOPES)
        if args.command == "build":
            return run_build(args.scope or SCOPES)
        return COMMANDS[args.command][0]()
    except PIPELINE_PROBLEMS as error:
        print(f"popmap {args.command} failed; previous outputs are unchanged.", file=sys.stderr)
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1


def entry_point() -> None:
    """Run `main` and pass its exit code to the shell (used by the `popmap` command)."""
    sys.exit(main())
