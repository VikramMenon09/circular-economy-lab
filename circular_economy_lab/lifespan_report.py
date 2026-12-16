"""Fixed-demand lifespan results, with the original comparison for replay."""

from .inputs import InputError, parse_input
from .lifespan import lifespan_targets
from .report import build_report, encode_report
from .text_report import _field, _reusable_detail, encode_text_report

MAX_LIFESPAN_REPORT_BYTES = 5_000_000


def build_lifespan_report(raw: bytes) -> dict:
    """Solve for lifespan at the input demand, keeping all sampled cases intact."""
    base = build_report(raw)
    return {
        "report_schema_version": 1,
        "report_type": "lifespan_targets",
        "tool": base["tool"].copy(),
        "base": base,
        **lifespan_targets(parse_input(raw)),
        "target_notes": [
            "A target is met when the reusable total is no higher than single-use. Exact ties count.",
            "The search covers whole lifespans from 1 through demand, including unsampled values.",
            "Lifespan includes the first use. All other inputs stay fixed.",
            "Boundary cases show each minimum and one use less when possible.",
            "An unattainable target (null in JSON) fails even with one container for all services.",
            "A longer lifespan cannot reduce purchases below one. Changing demand can reverse the result.",
            "These targets do not predict realized lifespans or establish a break-even demand.",
        ],
    }


def _text(report: dict) -> bytes:
    base = report["base"]
    targets = report["minimum_lifespan_service_uses"]
    lines = [
        "CIRCULAR ECONOMY LAB - MINIMUM REUSABLE LIFESPAN",
        f"Fixed demand (equivalent services): {base['service_uses']}",
        *_field("Data kind", base["provenance"]["kind"]),
        "",
        "MINIMUM TOTAL USES PER CONTAINER TO MATCH OR BEAT SINGLE-USE",
    ]
    for key, label in (("cost", "Cost"), ("emissions", "Emissions"), ("both", "Both")):
        limit = targets[key]
        lines.append(f"  {label:<12} {limit if limit is not None else 'Unattainable'}")
    lines.extend([
        "", *report["target_notes"],
        "",
        "BOUNDARY CASES - EXACT DIFFERENCES FROM SINGLE-USE",
        "Zero meets the target. A positive difference misses it, even if rounded to zero.",
    ])
    rows = [("Uses", "Bought", f"Cost ({base['currency']})", "Emissions (kg CO2e)")]
    for case in report["boundary_cases"]:
        delta = case["difference_reusable_minus_single_use"]
        rows.append((
            str(case["lifespan_service_uses"]), str(case["containers_purchased"]),
            delta["cost"]["exact"], delta["emissions"]["exact"],
        ))
    widths = [max(map(len, column)) for column in zip(*rows)]
    for row in rows:
        lines.append("  ".join(cell.rjust(width) for cell, width in zip(row, widths)))
    for case in report["boundary_cases"]:
        lines.extend([
            "", f"BOUNDARY - L={case['lifespan_service_uses']} TOTAL USES PER CONTAINER",
            *_reusable_detail(case),
        ])
    lines.extend(["", "ORIGINAL COMPARISON AND INPUT", encode_text_report(base).decode("ascii")])
    return "\n".join(lines).encode("ascii")


def encode_lifespan_report(report: dict, *, text: bool = False) -> bytes:
    """Encode one trusted result with a bound on the entire output."""
    payload = _text(report) if text else encode_report(report)
    if len(payload) > MAX_LIFESPAN_REPORT_BYTES:
        raise InputError(f"Lifespan report exceeds {MAX_LIFESPAN_REPORT_BYTES} bytes")
    return payload
