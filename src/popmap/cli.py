"""Command-line entry point: `uv run popmap <command>`.

Each pipeline step (SPEC section 7) gets a subcommand as it is written, and
`build` will run them all in order. Paths are relative to the directory the
command is run from, normally the repository root.
"""

import argparse
import sys
from pathlib import Path

from popmap.fetch_population import fetch_population
from popmap.http import SourceUnavailableError, ThrottledClient
from popmap.istat.demo_site import DiscoveryError
from popmap.istat.posas import PosasFormatError
from popmap.istat.reconstruction import ReconstructionFormatError
from popmap.istat.sdmx_check import CrossCheckMismatchError
from popmap.manifest import compare_downloads, load_previous_downloads

RAW_DIR = Path("data/raw")
INTERIM_DIR = Path("data/interim")
MANIFEST = Path("site/data/manifest.json")

# Failures that mean "the source is unreachable, no longer looks as expected,
# or disagrees with itself". They end the run with their message and leave
# the last good data in place.
SOURCE_PROBLEMS = (
    SourceUnavailableError,
    DiscoveryError,
    PosasFormatError,
    ReconstructionFormatError,
    CrossCheckMismatchError,
)


def run_fetch_population() -> int:
    """Download and read ISTAT's population files, then report what changed."""
    result = fetch_population(ThrottledClient(), RAW_DIR, INTERIM_DIR)
    print(f"POSAS years: {min(result.downloads.posas)}-{max(result.downloads.posas)}")
    print(result.cross_check.summary())
    changes = compare_downloads(load_previous_downloads(MANIFEST), result.downloads.records())
    if not changes:
        print("No new or revised files since the last manifest.")
    for change in changes:
        print(change.describe())
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse the command line and run the requested pipeline step."""
    parser = argparse.ArgumentParser(prog="popmap", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "fetch-population",
        help="download ISTAT's municipal population files (about 5 minutes, throttled)",
    )
    args = parser.parse_args(argv)

    try:
        if args.command == "fetch-population":
            return run_fetch_population()
    except SOURCE_PROBLEMS as error:
        print(f"popmap {args.command} failed; previous outputs are unchanged.", file=sys.stderr)
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


def entry_point() -> None:
    """Run `main` and pass its exit code to the shell (used by the `popmap` command)."""
    sys.exit(main())
