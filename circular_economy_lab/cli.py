"""Command-line entry point; computation completes before any output is created."""

import argparse
import os
from pathlib import Path
import sys

from . import __version__
from .bundle import build_reproduction_bundle
from .csv_export import export_report_csv
from .coverage_report import build_coverage_report, encode_coverage_report
from .files import publish_new, read_bounded, read_input
from .demand_sensitivity import build_demand_report, encode_demand_report
from .demand_text import encode_demand_text_report
from .inputs import InputError
from .lifespan_report import build_lifespan_report, encode_lifespan_report
from .mix_report import build_order_mix_report, encode_order_mix_report
from .procurement_report import build_procurement_report, encode_procurement_report
from .report import build_report, encode_report
from .text_report import encode_text_report
from .verification import MAX_REPORT_BYTES, verify_report
from .verification_text import encode_verification_text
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
    targets = commands.add_parser(
        "lifespan-targets",
        help="Find the fewest uses per container that match or beat single-use "
             "cost, emissions or both at the specified demand",
    )
    procurement = commands.add_parser(
        "procurement-limits",
        help="Find the highest reusable price and embodied emissions per container "
             "that meet the single-use totals at each declared lifespan",
    )
    sensitivity = commands.add_parser(
        "wash-sensitivity",
        help="Compare a bounded grid of declared washing assumptions and lifespans",
    )
    demand = commands.add_parser(
        "demand-sensitivity",
        help="Compare independent service counts at each declared reusable lifespan",
    )
    coverage = commands.add_parser(
        "demand-coverage",
        help="Count every whole order size between the smallest and largest grid "
             "values that meets single-use cost, emissions or both",
    )
    mix = commands.add_parser(
        "order-mix",
        help="Compare buying separately for each order with sharing reusable "
             "containers across sequential orders",
    )
    verification = commands.add_parser(
        "verify-report", help="Recompute a saved JSON report from its embedded inputs, offline"
    )
    bundle = commands.add_parser(
        "bundle-report", help="Verify a saved JSON report and package its original inputs for replay"
    )
    saved_help = "Saved JSON calculation report (at most 5,000,000 bytes)"
    bundle.add_argument(
        "input", type=Path,
        help=saved_help,
    )
    bundle.add_argument(
        "--output", type=Path, required=True,
        help="New-only ZIP archive path; required, with an existing parent directory",
    )
    csv_export = commands.add_parser(
        "export-csv", help="Verify a saved JSON report and export a numeric CSV companion"
    )
    csv_export.add_argument(
        "input", type=Path,
        help=saved_help,
    )
    csv_export.add_argument(
        "--output", type=Path,
        help="New-only CSV path; defaults to stdout; retain the original JSON for assumptions",
    )
    for command in (comparison, targets, procurement, sensitivity, demand, coverage, mix, verification):
        command.add_argument(
            "input", type=Path,
            help=(saved_help if command is verification
                  else "Base UTF-8 JSON input file (at most 64 KiB)"),
        )
        if command is sensitivity:
            command.add_argument(
                "grid", type=Path, help="Wash-factor grid JSON file (at most 64 KiB)"
            )
        elif command in (demand, coverage):
            command.add_argument(
                "grid", type=Path, help="Demand grid JSON file (at most 64 KiB)"
            )
        elif command is mix:
            command.add_argument(
                "mix", type=Path, help="Order sizes and counts in UTF-8 JSON (at most 64 KiB)"
            )
        command.add_argument(
            "--output", type=Path,
            help=("New-only verification receipt; defaults to stdout" if command is verification
                  else "New-only report file; defaults to stdout"),
        )
        command.add_argument(
            "--format", choices=("json", "text"), default="json",
            help=("Receipt format (default: json)" if command is verification
                  else "Report format (default: json)"),
        )
    arguments = parser.parse_args(argv)
    try:
        raw = (
            read_bounded(arguments.input, MAX_REPORT_BYTES)
            if arguments.command in ("verify-report", "bundle-report", "export-csv")
            else read_input(arguments.input)
        )
        if arguments.command == "export-csv":
            payload = export_report_csv(raw)
        elif arguments.command == "bundle-report":
            payload = build_reproduction_bundle(raw)
        elif arguments.command == "verify-report":
            receipt = verify_report(raw)
            payload = (
                encode_verification_text(receipt)
                if arguments.format == "text" else encode_report(receipt)
            )
        elif arguments.command == "procurement-limits":
            payload = encode_procurement_report(
                build_procurement_report(raw), text=arguments.format == "text"
            )
        elif arguments.command == "lifespan-targets":
            payload = encode_lifespan_report(
                build_lifespan_report(raw), text=arguments.format == "text"
            )
        elif arguments.command == "order-mix":
            payload = encode_order_mix_report(
                build_order_mix_report(raw, read_input(arguments.mix)),
                text=arguments.format == "text",
            )
        elif arguments.command == "demand-coverage":
            payload = encode_coverage_report(
                build_coverage_report(raw, read_input(arguments.grid)),
                text=arguments.format == "text",
            )
        elif arguments.command == "demand-sensitivity":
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
