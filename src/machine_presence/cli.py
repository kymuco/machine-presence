from __future__ import annotations

import argparse
import sys

from machine_presence import __version__
from machine_presence.config import ConfigError, load_machine_registry


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="machine_presence",
        description="Machine Presence SDK command line interface.",
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="Show the Machine Presence SDK version and exit.",
    )

    subparsers = parser.add_subparsers(dest="command")
    machines_parser = subparsers.add_parser(
        "machines",
        help="List machines from a machine_presence.toml config file.",
    )
    machines_parser.add_argument(
        "--config",
        required=True,
        help="Path to machine_presence.toml.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.version:
        print(f"machine-presence {__version__}")
        return 0

    if args.command == "machines":
        return _list_machines(args.config)

    parser.print_help()
    return 0


def _list_machines(config_path: str) -> int:
    try:
        registry = load_machine_registry(config_path)
    except ConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2

    for machine in registry.list_machines():
        tags = ", ".join(machine.tags) if machine.tags else "-"
        if machine.capabilities.supports_any():
            capabilities = ", ".join(machine.capabilities.to_names())
        else:
            capabilities = "-"
        print(f"{machine.id}\t{machine.name}\ttags={tags}\tcapabilities={capabilities}")

    return 0
