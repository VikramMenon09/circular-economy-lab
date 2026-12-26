"""Supplier factor limits at the declared demand, with one recoverable input."""

from .inputs import InputError, parse_input
from .model import quantity
from .procurement import all_lifespan_limits, procurement_limits
from .report import build_report, encode_report
from .text_report import _field, encode_text_report

MAX_PROCUREMENT_REPORT_BYTES = 5_000_000


def build_procurement_report(raw: bytes) -> dict:
    """Retain the original comparison and solve for both per-container factors."""
    base = build_report(raw)
    scenario = parse_input(raw)
    cases = procurement_limits(scenario)
    return {
        "report_schema_version": 1,
        "report_type": "procurement_limits",
        "tool": base["tool"].copy(),
        "base": base,
        "supplied": {
            "cost": quantity(scenario.reusable.acquisition_cost, f"{scenario.currency}/container"),
            "emissions": quantity(scenario.reusable.embodied_kg_co2e, "kg CO2e/container"),
        },
        "limits": cases,
        "all_lifespans": all_lifespan_limits(cases),
        "limit_notes": [
            "Each row uses the full order at one assumed life, including the first use.",
            "The allowance is the single-use total less one reusable wash per service.",
            "Divide by whole containers bought to get the exact per-container ceiling.",
            "A single quote must fit the largest purchase count to pass every listed lifespan.",
            "No limit is feasible if washing alone exceeds the target. Zero is a valid ceiling.",
            "Max input rounds down to 12 decimal places and is capped at 1000000000000.",
            "Use that input string to try a limit. Six-place display rounding can overshoot it.",
            "Headroom is allowance per container minus the supplied factor. A tie qualifies.",
            "Both targets must hold separately. Savings cannot offset excess emissions.",
            "These limits depend on the stated service, boundaries, lifespans and wash assumptions.",
        ],
    }


def _table(rows: list[tuple[str, ...]]) -> list[str]:
    widths = [max(map(len, column)) for column in zip(*rows)]
    return ["  ".join(cell.rjust(width) for cell, width in zip(row, widths)) for row in rows]


def _text(report: dict) -> bytes:
    base = report["base"]
    common = report["all_lifespans"]
    lines = [
        "CIRCULAR ECONOMY LAB - PROCUREMENT LIMITS",
        f"Fixed demand (equivalent services): {base['service_uses']}",
        *_field("Data kind", base["provenance"]["kind"]),
        "",
        "ONE QUOTE FOR ALL LISTED LIFESPANS",
        f"Most containers purchased in any case: {common['max_containers_purchased']}",
    ]
    for name, label in (("cost", "price"), ("emissions", "emissions")):
        limit = common[name]["input_limit"]
        unit = report["supplied"][name]["unit"]
        value = "Infeasible" if limit is None else f"{limit} {unit}"
        lines.append(f"Maximum {label} input: {value}")
    verdict = "Yes" if common["meets_both"] else "No"
    lines.extend([
        f"Supplied quote meets both at every listed lifespan: {verdict}",
        "",
        "DO THE SUPPLIED FACTORS MATCH OR BEAT SINGLE-USE?",
    ])
    verdicts = [("Uses", "Bought", "Cost", "Emissions", "Both")]
    for case in report["limits"]:
        verdicts.append((
            str(case["lifespan_service_uses"]), str(case["containers_purchased"]),
            "Yes" if case["cost"]["meets_target"] else "No",
            "Yes" if case["emissions"]["meets_target"] else "No",
            "Yes" if case["meets_both"] else "No",
        ))
    lines.extend(_table(verdicts))
    for metric, heading in (("cost", "ACQUISITION PRICE"), ("emissions", "EMBODIED EMISSIONS")):
        supplied = report["supplied"][metric]
        allowance = report["limits"][0][metric]["allowance"]
        lines.extend([
            "", f"{heading} ({supplied['unit']})",
            f"Supplied per container: {supplied['exact']}",
            f"Order allowance after washing: {allowance['exact']} {allowance['unit']}",
        ])
        rows = [("Uses", "Bought", "Exact ceiling", "Max input", "Exact headroom")]
        for case in report["limits"]:
            value = case[metric]
            ceiling = value["ceiling"]
            rows.append((
                str(case["lifespan_service_uses"]), str(case["containers_purchased"]),
                ceiling["exact"] if ceiling is not None else "Infeasible",
                value["input_limit"] if ceiling is not None else "Infeasible",
                value["headroom"]["exact"],
            ))
        lines.extend(_table(rows))
    lines.extend([
        "", *report["limit_notes"],
        "", "ORIGINAL COMPARISON AND INPUT", encode_text_report(base).decode("ascii"),
    ])
    return "\n".join(lines).encode("ascii")


def encode_procurement_report(report: dict, *, text: bool = False) -> bytes:
    """Bound both the machine-readable report and its review view."""
    payload = _text(report) if text else encode_report(report)
    if len(payload) > MAX_PROCUREMENT_REPORT_BYTES:
        raise InputError(f"Procurement report exceeds {MAX_PROCUREMENT_REPORT_BYTES} bytes")
    return payload
