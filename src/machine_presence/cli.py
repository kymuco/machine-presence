from __future__ import annotations

import argparse

from machine_presence import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="machine-presence",
        description="Machine Presence SDK command line interface.",
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="Show the Machine Presence SDK version and exit.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.version:
        print(f"machine-presence {__version__}")
        return 0

    parser.print_help()
    return 0
