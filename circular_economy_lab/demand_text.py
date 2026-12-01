"""Plain-text review of independently evaluated demand cases, without arithmetic."""

from .demand_sensitivity import MAX_DEMAND_REPORT_BYTES
from .inputs import InputError
from .text_report import (
    COMPONENT_QUANTITIES, TOTAL_QUANTITIES, _field, _literal, _quantity,
    encode_text_report,
)


def encode_demand_text_report(report: dict) -> bytes:
    """Render build_demand_report() output, not an untrusted report document."""
    base = report["base"]
    provenance = report["grid_provenance"]
    lines = [
        "CIRCULAR ECONOMY LAB - DEMAND SENSITIVITY REVIEW",
        *_field("Tool version", report["tool"]["version"]),
        f"Demand report schema version: {report['report_schema_version']}",
        *_field("Base input SHA-256", base["input"]["sha256"]),
        *_field("Grid input SHA-256", report["grid_input"]["sha256"]),
        *_field("Base data kind", base["provenance"]["kind"]),
        *_field("Grid assumptions kind", provenance["kind"]),
        "Grid counts replace only total service uses; all factors and boundaries stay fixed.",
        "Base provenance does not verify the demand assumptions or factor suitability at each volume.",
        "Each row is an independent comparison, not a time step or cumulative purchase schedule.",
        "Compare reusable and single-use options at the SAME demand in each row.",
        "Whole-container replacement can reverse an advantage at a later demand.",
        "These selected cases do not establish a persistent break-even threshold or a forecast.",
        f"Grid cases: {report['grid']['case_count']}",
        *_field("Case order", report["grid"]["combination_order"]),
        "Exact values are authoritative. Six-place half-even display may round nonzero values to zero.",
        "String metadata uses reversible JSON literals; join decoded chunks in order.",
        "",
        "DECLARED AXES",
        "Demand (independent total service uses): "
        + ", ".join(str(value) for value in report["grid"]["service_uses"]),
        "Lifespan (total uses per container): "
        + ", ".join(str(value) for value in report["grid"]["lifespans"]),
        "",
        "SAME-DEMAND TOTALS - ROUNDED DECIMAL DISPLAY",
        *_field("Cost unit", base["currency"]),
        *_field("Emissions unit", "kg CO2e"),
        "Bought is the number of reusable containers purchased for that independent case.",
        f"{'Case':>4} {'Demand':>10} {'Lifespan':>10} {'Bought':>10} "
        f"{'Single cost':>20} {'Reuse cost':>20} {'Single emissions':>20} {'Reuse emissions':>20}",
    ]
    for case in report["cases"]:
        single = case["single_use"]
        lines.append(
            f"{case['case_id']:>4} {case['service_uses']:>10} "
            f"{case['lifespan_service_uses']:>10} {case['containers_purchased']:>10} "
            f"{single['cost']['decimal']:>20} {case['cost']['decimal']:>20} "
            f"{single['emissions']['decimal']:>20} {case['emissions']['decimal']:>20}"
        )
    for case in report["cases"]:
        single = case["single_use"]
        lines.extend([
            "", f"DEMAND CASE {case['case_id']} - EXACT DETAIL",
            f"  Service uses (per-service denominator): {case['service_uses']}",
            f"  Lifespan (total uses per container): {case['lifespan_service_uses']}",
            f"  Reusable containers purchased: {case['containers_purchased']}",
            f"  Unused reusable service capacity: {case['unused_service_capacity']}",
            f"  Single-use containers purchased: {single['containers_purchased']}",
            "  Single-use at this demand:",
            *[_quantity(f"Single-use {label.lower()}", single[key])
              for label, key in TOTAL_QUANTITIES],
            "  Reusable at this demand:",
            *[_quantity(label, case[key]) for label, key in TOTAL_QUANTITIES],
            "  Reusable components:",
            *[_quantity(label, case["components"][key])
              for label, key in COMPONENT_QUANTITIES],
            "  Differences (reusable minus single-use at the SAME demand; positive means more):",
            *[_quantity(f"Delta {label.lower()}",
                        case["difference_reusable_minus_single_use"][key], signed=True)
              for label, key in TOTAL_QUANTITIES],
        ])
    lines.extend([
        "", "DEMAND PROVENANCE - SEPARATE FROM THE BASE INPUT",
        *_field("Grid provenance description", provenance["description"]),
        f"Grid source citations: {len(provenance['sources'])}",
    ])
    for index, source in enumerate(provenance["sources"], 1):
        lines.extend(_field(f"Grid source {index}", source))
    lines.extend(["", "SENSITIVITY ASSUMPTIONS AND LIMITS"])
    for index, note in enumerate(report["sensitivity_notes"], 1):
        lines.extend(_field(f"Sensitivity note {index}", note))
    lines.extend([
        "", "BASE SCENARIO - ORIGINAL DEMAND AND INPUT",
        "This section uses the ORIGINAL base demand, not a grid count unless they coincide.",
        "The base input literal follows its Decode instruction within this section.",
        "The final line of the complete demand report contains the GRID input instead.",
        encode_text_report(base).decode("ascii").rstrip("\n"),
        "", "ORIGINAL DEMAND GRID - ONE ESCAPED JSON STRING (UNWRAPPED)",
        *_field("Grid input encoding", report["grid_input"]["encoding"]),
        "Decode the final JSON string, encode as UTF-8, then verify Grid input SHA-256 above.",
        _literal(report["grid_input"]["original_json"]),
    ])
    payload = ("\n".join(lines) + "\n").encode("ascii")
    if len(payload) > MAX_DEMAND_REPORT_BYTES:
        raise InputError(f"Demand sensitivity report exceeds {MAX_DEMAND_REPORT_BYTES} bytes")
    return payload
