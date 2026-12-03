"""Command-line entry point: `uv run popmap <command>`.

Each pipeline step (SPEC section 7) gets a subcommand as it is written, and
`build` will run them all in order.
"""

import argparse


def main(argv: list[str] | None = None) -> int:
    """Parse the command line and run the requested pipeline step."""
    parser = argparse.ArgumentParser(prog="popmap", description=__doc__)
    parser.add_subparsers(dest="command", required=True)
    parser.parse_args(argv)
    return 0
