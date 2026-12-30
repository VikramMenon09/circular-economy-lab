"""Exact coverage of an inclusive demand interval, with joint reversal evidence."""

from dataclasses import replace
from fractions import Fraction

from .demand_coverage import demand_coverage
from .demand_sensitivity import MAX_DEMAND_REPORT_BYTES, demand_source, parse_demand_grid
from .inputs import InputError, parse_input
from .model import Scenario, compare, quantity
from .report import build_report, encode_report
from .text_report import _field, _literal, _quantity, encode_text_report

TARGETS = ("cost", "emissions", "both")


def _reversal_case(scenario: Scenario, lifespan: int, demand: int) -> dict:
    """Use the ordinary comparison for the two sizes at a joint reversal."""
    trial = replace(scenario, service_uses=demand, lifespans=(lifespan,))
    case = compare(trial)["reusable_sensitivity"][0]
    delta = case["difference_reusable_minus_single_use"]
    return {
        "service_uses": demand,
        "containers_purchased": case["containers_purchased"],
        "cost_difference": delta["cost"],
        "emissions_difference": delta["emissions"],
    }


def build_coverage_report(base_raw: bytes, grid_raw: bytes) -> dict:
    """Count each integer demand once, regardless of how the grid was sampled."""
    scenario = parse_input(base_raw)
    grid = parse_demand_grid(grid_raw)
    lower, upper = min(grid.service_uses), max(grid.service_uses)
    size = upper - lower + 1
    base = build_report(base_raw)
    coverage = demand_coverage(scenario, lower, upper)
    for row in coverage:
        for name in TARGETS:
            result = row[name]
            result["matching_share"] = quantity(
                Fraction(result["matching_count"], size), "share of order sizes"
            )
        miss = row["both"]["first_miss_after_match"]
        row["joint_reversal"] = [] if miss is None else [
            _reversal_case(scenario, row["lifespan_service_uses"], n)
            for n in (miss - 1, miss)
        ]

    return {
        "report_schema_version": 1,
        "report_type": "demand_coverage",
        "tool": base["tool"].copy(),
        "base": base,
        **demand_source(grid_raw, grid),
        "grid": {
            "service_uses": list(grid.service_uses),
            "lower_service_uses": lower,
            "upper_service_uses": upper,
            "order_size_count": size,
        },
        "coverage": coverage,
        "coverage_notes": [
            "Each order size is an independent number of equivalent services. "
            "The range includes every integer between the grid extremes, including unlisted sizes.",
            "The grid supplies the bounds only. Intermediate sizes are modeled scenarios. "
            "The share counts sizes once each and has no probability or forecast interpretation.",
            "A match means the reusable total is at most the single-use total at that size. "
            "Both requires cost and modeled emissions to match simultaneously. Ties count.",
            "Each case starts without inventory. The base factors, boundary, full purchase "
            "costs and one wash per service stay fixed. No unused capacity carries forward.",
            "First and last matches can have gaps. The first later miss is the first size "
            "after the first match that fails within the range. Results apply only inside the bounds.",
        ],
    }


def _review(report: dict) -> bytes:
    base, grid = report["base"], report["grid"]
    provenance = report["grid_provenance"]
    lines = [
        "CIRCULAR ECONOMY LAB - DEMAND COVERAGE",
        *_field("Tool version", report["tool"]["version"]),
        *_field("Base data kind", base["provenance"]["kind"]),
        *_field("Grid assumptions kind", provenance["kind"]),
        "",
        f"Order sizes: {grid['lower_service_uses']} to {grid['upper_service_uses']} "
        f"service uses inclusive ({grid['order_size_count']} sizes)",
        "Each match ties or beats the single-use total for the same order size.",
        "Life is uses per container. First, Next miss and Last are order sizes.",
        "Next miss is the first miss after a match. A dash means no such size in this range.",
        "Gaps can occur between matches. Shares describe order sizes only.",
        "",
        f"{'Life':>10}  {'Target':<9} {'Matches':>10} {'Exact share':>21} "
        f"{'First':>10} {'Next miss':>10} {'Last':>10}",
    ]
    for row in report["coverage"]:
        for name in TARGETS:
            result = row[name]
            bounds = " ".join(
                f"{result[key] if result[key] is not None else '-':>10}"
                for key in ("first_match", "first_miss_after_match", "last_match")
            )
            lines.append(
                f"{row['lifespan_service_uses']:>10}  {name:<9} {result['matching_count']:>10} "
                f"{result['matching_share']['exact']:>21} {bounds}"
            )
    for row in report["coverage"]:
        if not row["joint_reversal"]:
            continue
        lines.extend([
            "", f"FIRST LOSS OF A JOINT MATCH - LIFE {row['lifespan_service_uses']}",
            "Reusable minus single-use totals. At least one positive difference misses the target.",
        ])
        for case in row["joint_reversal"]:
            lines.extend([
                f"Order size {case['service_uses']} - containers bought: {case['containers_purchased']}",
                _quantity("Cost difference", case["cost_difference"], signed=True),
                _quantity("Emissions difference", case["emissions_difference"], signed=True),
            ])
    lines.extend([
        "", "COVERAGE ASSUMPTIONS AND LIMITS",
        *report["coverage_notes"],
        "", "DEMAND GRID",
        "Supplied service counts: " + ", ".join(map(str, grid["service_uses"])),
        *_field("Grid input SHA-256", report["grid_input"]["sha256"]),
        *_field("Grid provenance description", provenance["description"]),
    ])
    for index, source in enumerate(provenance["sources"], 1):
        lines.extend(_field(f"Grid source {index}", source))
    lines.extend([
        "", "ORIGINAL BASE SCENARIO",
        "The base demand is separate from the range. Only the grid sets the bounds.",
        encode_text_report(base).decode("ascii").rstrip("\n"),
        "", "ORIGINAL DEMAND GRID - ONE ESCAPED JSON STRING (UNWRAPPED)",
        "Decode the final JSON string as UTF-8 text to recover the grid.",
        _literal(report["grid_input"]["original_json"]),
    ])
    return ("\n".join(lines) + "\n").encode("ascii")


def encode_coverage_report(report: dict, *, text: bool = False) -> bytes:
    """Render only a freshly built report. Cap both complete encoded views."""
    payload = _review(report) if text else encode_report(report)
    if len(payload) > MAX_DEMAND_REPORT_BYTES:
        raise InputError(f"Demand coverage report exceeds {MAX_DEMAND_REPORT_BYTES} bytes")
    return payload
