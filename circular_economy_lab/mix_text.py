"""Plain-text review of a validated order mix, without recalculating the model."""

from .text_report import (
    COMPONENT_QUANTITIES, TOTAL_QUANTITIES, _field, _literal, _quantity,
    encode_text_report,
)


def _summary(report: dict) -> list[str]:
    rows = [("Single-use", report["single_use"])]
    for case in report["cases"]:
        rows.append(("Separate", case["separate"]))
        rows.append(("Pooled", case["pooled"]))
    cost_width = max(18, *(len(row["cost"]["decimal"]) for _, row in rows))
    ghg_width = max(18, *(len(row["emissions"]["decimal"]) for _, row in rows))
    lines = [
        f"{'Life':>10}  {'Case':<10} {'Containers':>10} "
        f"{'Cost':>{cost_width}} {'Emissions':>{ghg_width}} {'Both':>5}",
    ]
    for label, row in rows:
        life = row.get("lifespan_service_uses", "-")
        both = "-" if "meets_both" not in row else ("Yes" if row["meets_both"] else "No")
        lines.append(
            f"{life:>10}  {label:<10} {row['containers_purchased']:>10} "
            f"{row['cost']['decimal']:>{cost_width}} {row['emissions']['decimal']:>{ghg_width}} {both:>5}"
        )
    return lines


def _details(case: dict) -> list[str]:
    lines = [
        "", f"LIFE {case['lifespan_service_uses']} - SEPARATE PURCHASES BY ORDER SIZE",
        f"{'Uses/order':>12} {'Orders':>12} {'Containers/order':>18} {'Total containers':>18}",
    ]
    for row in case["purchase_counts"]:
        lines.append(
            f"{row['service_uses']:>12} {row['orders']:>12} "
            f"{row['containers_per_order']:>18} {row['containers_purchased']:>18}"
        )
    for name in ("separate", "pooled"):
        result = case[name]
        delta = result["difference_reusable_minus_single_use"]
        lines.extend([
            "", f"{name.upper()} - EXACT DETAIL",
            f"  Containers purchased: {result['containers_purchased']}",
            _quantity("Unused service capacity", result["unused_service_capacity"]),
            *[_quantity(label, result[key]) for label, key in TOTAL_QUANTITIES],
            *[_quantity(label, result["components"][key]) for label, key in COMPONENT_QUANTITIES],
            "  Reusable minus single-use for the whole mix. Positive means more.",
            *[_quantity(f"Delta {label.lower()}", delta[key], signed=True)
              for label, key in TOTAL_QUANTITIES],
        ])
    gap = case["separate_minus_pooled"]
    lines.extend([
        "", "SEPARATE MINUS POOLED - EXACT DETAIL",
        "  A positive difference means the separate orders require more.",
        f"  Container difference: {gap['containers_purchased']}",
        _quantity("Cost difference", gap["cost"], signed=True),
        _quantity("Emissions difference", gap["emissions"], signed=True),
    ])
    return lines


def encode_mix_text(report: dict) -> bytes:
    """Render a freshly built order mix report with both recoverable inputs."""
    grid, base, single = report["grid"], report["base"], report["single_use"]
    provenance = report["grid_provenance"]
    lines = [
        "CIRCULAR ECONOMY LAB - ORDER MIX",
        *_field("Tool version", report["tool"]["version"]),
        *_field("Base data kind", base["provenance"]["kind"]),
        *_field("Order mix data kind", provenance["kind"]),
        f"Total orders: {grid['total_orders']}",
        f"Total service uses: {grid['total_service_uses']} (per-service denominator for the mix)",
        "",
        "WHOLE MIX TOTALS - ROUNDED DISPLAY",
        *_field("Cost unit", single["cost"]["unit"]),
        *_field("Modeled emissions unit", single["emissions"]["unit"]),
        "Life counts uses per container. Separate orders start with fresh containers.",
        "Pooled orders can use the remaining capacity of washed containers.",
        "Both means cost and emissions each meet or beat single-use totals. Ties count.",
        "Decisions use exact values. Six-place half-even rounding can hide differences.",
        "",
        *_summary(report),
        "", "SINGLE-USE FOR THE WHOLE MIX - EXACT DETAIL",
        *[_quantity(label, single[key]) for label, key in TOTAL_QUANTITIES],
    ]
    for case in report["cases"]:
        lines.extend(_details(case))
    lines.extend([
        "", "ORDER MIX ASSUMPTIONS AND LIMITS",
        *report["notes"],
        "", "ORDER MIX PROVENANCE",
        *_field("Order mix input SHA-256", report["grid_input"]["sha256"]),
        *_field("Order mix description", provenance["description"]),
    ])
    for index, source in enumerate(provenance["sources"], 1):
        lines.extend(_field(f"Order mix source {index}", source))
    lines.extend([
        "", "ORIGINAL BASE SCENARIO",
        "Only order sizes and counts set mix demand. The original base demand appears below.",
        "The final string of this section recovers the base input.",
        encode_text_report(base).decode("ascii").rstrip("\n"),
        "", "ORIGINAL ORDER MIX - ONE ESCAPED JSON STRING (UNWRAPPED)",
        "Decode the final JSON string as UTF-8 text to recover the order mix.",
        _literal(report["grid_input"]["original_json"]),
    ])
    return ("\n".join(lines) + "\n").encode("ascii")
