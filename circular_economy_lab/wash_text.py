"""Plain-text view of a validated wash report, with no new model arithmetic."""

from .inputs import InputError
from .text_report import (
    COMPONENT_QUANTITIES, TOTAL_QUANTITIES, _field, _literal, _quantity,
    encode_text_report,
)
from .wash_sensitivity import MAX_WASH_REPORT_BYTES


def encode_wash_text_report(report: dict) -> bytes:
    """Render build_wash_report() output; not an untrusted-report parser."""
    base = report["base"]
    provenance = report["grid_provenance"]
    lines = [
        "CIRCULAR ECONOMY LAB - WASH SENSITIVITY REVIEW",
        *_field("Tool version", report["tool"]["version"]),
        f"Wash report schema version: {report['report_schema_version']}",
        *_field("Base input SHA-256", base["input"]["sha256"]),
        *_field("Grid input SHA-256", report["grid_input"]["sha256"]),
        *_field("Base data kind", base["provenance"]["kind"]),
        *_field("Grid assumptions kind", provenance["kind"]),
        "Grid factors replace only washing factors; base provenance does not verify those changes.",
        "All case differences concern the declared service count, not causal effects or rankings.",
        f"Service uses (per-service denominator): {base['service_uses']}",
        f"Grid cases: {report['grid']['case_count']}",
        *_field("Case order", report["grid"]["combination_order"]),
        "Exact values are authoritative. Six-place half-even display may round nonzero values to zero.",
        "String metadata uses reversible JSON literals; join decoded chunks in order.",
        "",
        "VARIED FACTORS - EXACT INPUT AXES",
    ]
    for index, value in enumerate(report["grid"]["wash_cost_per_use"], 1):
        lines.append(_quantity(f"Wash cost axis {index}", value))
    for index, value in enumerate(report["grid"]["wash_kg_co2e_per_use"], 1):
        lines.append(_quantity(f"Wash emissions axis {index}", value))
    lines.extend([
        "Lifespan axis (total uses per container): "
        + ", ".join(str(value) for value in report["grid"]["lifespans"]),
        "",
        "GRID TOTALS - ROUNDED DECIMAL DISPLAY",
        *_field("Cost unit", base["currency"]),
        *_field("Emissions unit", "kg CO2e"),
        "Washing columns use the corresponding unit per service use.",
        f"{'Case':>4} {'Lifespan':>10} {'Wash cost/use':>18} {'Wash kg CO2e/use':>18} "
        f"{'Total cost':>20} {'Total emissions':>20}",
    ])
    for case in report["cases"]:
        lines.append(
            f"{case['case_id']:>4} {case['lifespan_service_uses']:>10} "
            f"{case['wash_cost_per_use']['decimal']:>18} "
            f"{case['wash_kg_co2e_per_use']['decimal']:>18} "
            f"{case['cost']['decimal']:>20} {case['emissions']['decimal']:>20}"
        )
    for case in report["cases"]:
        lines.extend([
            "", f"GRID CASE {case['case_id']} - EXACT DETAIL",
            f"  Lifespan (total uses per container): {case['lifespan_service_uses']}",
            f"  Containers purchased: {case['containers_purchased']}",
            f"  Unused service capacity: {case['unused_service_capacity']}",
            _quantity("Wash cost per use", case["wash_cost_per_use"]),
            _quantity("Wash emissions per use", case["wash_kg_co2e_per_use"]),
            *[_quantity(label, case[key]) for label, key in TOTAL_QUANTITIES],
            "  Components:",
            *[_quantity(label, case["components"][key]) for label, key in COMPONENT_QUANTITIES],
            "  Differences (grid reusable minus single-use; positive means more):",
            *[_quantity(f"Delta {label.lower()}",
                        case["difference_reusable_minus_single_use"][key], signed=True)
              for label, key in TOTAL_QUANTITIES],
            "  Differences (grid minus base reusable at the SAME lifespan; positive means more):",
            *[_quantity(f"Change {label.lower()}",
                        case["difference_from_base_same_lifespan"][key], signed=True)
              for label, key in TOTAL_QUANTITIES],
        ])
    lines.extend([
        "", "GRID PROVENANCE - SEPARATE FROM THE BASE INPUT",
        *_field("Grid provenance description", provenance["description"]),
        f"Grid source citations: {len(provenance['sources'])}",
    ])
    for index, source in enumerate(provenance["sources"], 1):
        lines.extend(_field(f"Grid source {index}", source))
    lines.extend(["", "SENSITIVITY ASSUMPTIONS AND LIMITS"])
    for index, note in enumerate(report["sensitivity_notes"], 1):
        lines.extend(_field(f"Sensitivity note {index}", note))
    lines.extend([
        "", "BASE SCENARIO - UNCHANGED COMPARISON AND ORIGINAL INPUT",
        "In this section, the base input literal follows its Decode instruction; it is not the file's last line.",
        "The final line of the complete wash report contains the GRID input instead.",
        encode_text_report(base).decode("ascii").rstrip("\n"),
        "", "ORIGINAL WASH GRID - ONE ESCAPED JSON STRING (UNWRAPPED)",
        *_field("Grid input encoding", report["grid_input"]["encoding"]),
        "Decode the final JSON string, encode as UTF-8, then verify Grid input SHA-256 above.",
        _literal(report["grid_input"]["original_json"]),
    ])
    payload = ("\n".join(lines) + "\n").encode("ascii")
    if len(payload) > MAX_WASH_REPORT_BYTES:
        raise InputError(f"Wash report exceeds {MAX_WASH_REPORT_BYTES} bytes")
    return payload
