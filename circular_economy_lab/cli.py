"""Command-line entry point; computation completes before any output is created."""

import argparse
import os
from pathlib import Path
import sys

from . import __version__
from .files import publish_new, read_input
from .demand_sensitivity import build_demand_report, encode_demand_report
from .demand_text import encode_demand_text_report
from .inputs import InputError
from .report import build_report, encode_report
from .text_report import encode_text_report
from .wash_sensitivity import build_wash_report, encode_wash_report
from .wash_text import encode_wash_text_report


def _write_stdout(payload: bytes) -> None:
    if sys.stdout is None:
        raise OSError("Standard output is closed")
    try:
        # Emit encoded bytes directly: text streams can translate newlines.
        sys.stdout.buffer.write(payload)
        sys.stdout.buffer.flush()
    except OSError:
        # Avoid a second failed flush during interpreter shutdown (exit 120).
        with open(os.devnull, "wb") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="circular-economy-lab",
        description="Compare packaging procurement cost and modeled GHG over declared service uses.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    comparison = commands.add_parser(
        "compare", help="Compare all declared reusable lifespan assumptions"
    )
    sensitivity = commands.add_parser(
        "wash-sensitivity",
        help="Compare a bounded grid of declared washing assumptions and lifespans",
    )
    demand = commands.add_parser(
        "demand-sensitivity",
        help="Compare independent service counts at each declared reusable lifespan",
    )
    for command in (comparison, sensitivity, demand):
        command.add_argument(
            "input", type=Path, help="Base UTF-8 JSON input file (at most 64 KiB)"
        )
        if command is sensitivity:
            command.add_argument(
                "grid", type=Path, help="Wash-factor grid JSON file (at most 64 KiB)"
            )
        elif command is demand:
            command.add_argument(
                "grid", type=Path, help="Demand grid JSON file (at most 64 KiB)"
            )
        command.add_argument(
            "--output", type=Path, help="New-only report file; defaults to stdout"
        )
        command.add_argument(
            "--format", choices=("json", "text"), default="json",
            help="Report format (default: json)",
        )
    arguments = parser.parse_args(argv)
    try:
        raw = read_input(arguments.input)
        if arguments.command == "demand-sensitivity":
            report = build_demand_report(raw, read_input(arguments.grid))
            payload = (
                encode_demand_text_report(report)
                if arguments.format == "text" else encode_demand_report(report)
            )
        elif arguments.command == "wash-sensitivity":
            report = build_wash_report(raw, read_input(arguments.grid))
            payload = (
                encode_wash_text_report(report)
                if arguments.format == "text" else encode_wash_report(report)
            )
        else:
            report = build_report(raw)
            payload = (
                encode_text_report(report)
                if arguments.format == "text" else encode_report(report)
            )
        if arguments.output is not None:
            publish_new(arguments.output, payload)
        else:
            _write_stdout(payload)
    except (InputError, OSError) as error:
        print(f"circular-economy-lab: error: {error}", file=sys.stderr)
        return 1
    return 0
