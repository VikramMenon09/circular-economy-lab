"""Reproducible comparison of separate orders and an ideal sequential pool."""

from hashlib import sha256

from .inputs import InputError, parse_input
from .mix_text import encode_mix_text
from .order_mix import compare_order_mix, parse_order_mix
from .report import build_report, encode_report

MAX_MIX_REPORT_BYTES = 5_000_000


def build_order_mix_report(base_raw: bytes, grid_raw: bytes) -> dict:
    """Use order sizes and counts for demand and keep the base comparison intact."""
    scenario = parse_input(base_raw)
    mix = parse_order_mix(grid_raw)
    # Check the size/lifespan work bound before calculating even the base case.
    results = compare_order_mix(scenario, mix)
    base = build_report(base_raw)
    return {
        "report_schema_version": 1,
        "report_type": "order_mix",
        "tool": base["tool"].copy(),
        "base": base,
        "grid_input": {
            "sha256": sha256(grid_raw).hexdigest(),
            "encoding": "UTF-8",
            "original_json": grid_raw.decode("utf-8"),
        },
        "grid_provenance": {
            "kind": mix.provenance_kind,
            "description": mix.provenance_description,
            "sources": list(mix.provenance_sources),
        },
        "grid": {
            "order_sizes": [
                {"service_uses": size, "orders": count}
                for size, count in mix.order_sizes
            ],
            "total_orders": mix.total_orders,
            "total_service_uses": mix.total_service_uses,
        },
        **results,
        "notes": [
            "Order sizes and counts specify a fixed mix. All plans use the same total "
            "number of services. The original base demand is shown separately.",
            "Each separate order starts with no inventory. Round purchases up for one order "
            "before multiplying by the number of orders of that size.",
            "The ideal pool starts empty and carries washed containers between sequential "
            "orders until their stated life is used up. Round purchases up once for the mix.",
            "Both cases use the base factors and boundary, charge one wash per service "
            "including the last and give no credit for unused capacity.",
            "A case meets both targets when its cost and modeled emissions each stay at "
            "or below the corresponding single-use total. Ties count at full precision.",
            "Separate minus pooled shows the difference before any extra costs or "
            "emissions from sharing. The model assumes immediate availability and "
            "does not test scheduling, peak inventory or operational feasibility.",
        ],
    }


def encode_order_mix_report(report: dict, *, text: bool = False) -> bytes:
    """Bound each complete view before publishing either representation."""
    payload = encode_mix_text(report) if text else encode_report(report)
    if len(payload) > MAX_MIX_REPORT_BYTES:
        raise InputError(f"Order mix report exceeds {MAX_MIX_REPORT_BYTES} bytes")
    return payload
