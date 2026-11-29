"""Bounded, exact cross-products of declared wash factors and base lifespans."""

from dataclasses import replace
from fractions import Fraction
import hashlib

from . import __version__
from .inputs import InputError, MAX_WASH_CASES, parse_input, parse_wash_grid
from .model import compare, quantity
from .report import build_report, encode_report

MAX_WASH_REPORT_BYTES = 5_000_000


def _base_difference(case: dict, original: dict) -> dict:
    """Subtract authoritative exact quantities, never rounded decimal displays."""
    return {
        key: quantity(
            Fraction(case[key]["exact"]) - Fraction(original[key]["exact"]),
            case[key]["unit"],
        )
        for key in ("cost", "emissions", "cost_per_service", "emissions_per_service")
    }


def build_wash_report(base_raw: bytes, grid_raw: bytes) -> dict:
    """Keep the original report intact and compare explicit factor overrides.

    No files are read or changed here. Both byte snapshots pass the existing
    bounded schema/decimal/provenance validation before the work limit is
    checked. One compare call is made per cost/emissions factor pair, retaining
    the model's original lifespan order and unchanged single-use baseline.
    """
    scenario = parse_input(base_raw)
    grid = parse_wash_grid(grid_raw)
    case_count = (
        len(grid.wash_cost_per_use)
        * len(grid.wash_kg_co2e_per_use)
        * len(scenario.lifespans)
    )
    if case_count > MAX_WASH_CASES:
        raise InputError(
            f"Wash grid and base lifespans must produce at most {MAX_WASH_CASES} cases"
        )

    base = build_report(base_raw)
    originals = {
        case["lifespan_service_uses"]: case for case in base["reusable_sensitivity"]
    }
    cases = []
    for wash_cost in grid.wash_cost_per_use:
        for wash_emissions in grid.wash_kg_co2e_per_use:
            variant = replace(
                scenario,
                wash_cost_per_use=wash_cost,
                wash_kg_co2e_per_use=wash_emissions,
            )
            for case in compare(variant)["reusable_sensitivity"]:
                cases.append(
                    {
                        "case_id": len(cases) + 1,
                        "wash_cost_per_use": quantity(
                            wash_cost, f"{scenario.currency}/service use"
                        ),
                        "wash_kg_co2e_per_use": quantity(
                            wash_emissions, "kg CO2e/service use"
                        ),
                        **case,
                        "difference_from_base_same_lifespan": _base_difference(
                            case, originals[case["lifespan_service_uses"]]
                        ),
                    }
                )
    return {
        "report_schema_version": 1,
        "report_type": "wash_sensitivity",
        "tool": {"name": "circular-economy-lab", "version": __version__},
        "base": base,
        "grid_input": {
            "sha256": hashlib.sha256(grid_raw).hexdigest(),
            "encoding": "UTF-8",
            "original_json": grid_raw.decode("utf-8"),
        },
        "grid_provenance": {
            "kind": grid.provenance_kind,
            "description": grid.provenance_description,
            "sources": list(grid.provenance_sources),
        },
        "grid": {
            "wash_cost_per_use": [
                quantity(value, f"{scenario.currency}/service use")
                for value in grid.wash_cost_per_use
            ],
            "wash_kg_co2e_per_use": [
                quantity(value, "kg CO2e/service use")
                for value in grid.wash_kg_co2e_per_use
            ],
            "lifespans": list(scenario.lifespans),
            "case_count": case_count,
            "combination_order": (
                "Wash cost in declared order (outer), wash emissions in declared "
                "order (next), then base lifespan in declared order (inner)"
            ),
        },
        "sensitivity_notes": [
            "Each case overrides only reusable wash cost and wash emissions per service. Demand, acquisition and embodied factors, single-use factors, currency and declared boundary remain those of the base input.",
            "Grid provenance describes the wash-factor overrides separately from base provenance. Neither source is verified by the tool; user-supplied values are not automatically observed or comparable.",
            "One wash is charged for every reusable service, including the final use. The analyst must justify compatible wash processes and boundaries; this grid does not derive physical wash or electricity factors.",
            "Differences from base use the base reusable result at the same lifespan. Reusable-minus-single-use differences retain the unchanged single-use baseline.",
            "Negative differences mean lower modeled cost or emissions at this declared demand and these assumptions only. This is not a causal estimate, certified life-cycle assessment, universal best-option ranking or persistent crossover claim.",
            "Exact fractions remain authoritative. Six-place decimal displays use half-even rounding and can show zero for a nonzero exact difference.",
        ],
        "cases": cases,
    }


def encode_wash_report(report: dict) -> bytes:
    """Encode deterministic ASCII JSON, rejecting reports beyond the byte cap."""
    payload = encode_report(report)
    if len(payload) > MAX_WASH_REPORT_BYTES:
        raise InputError(
            f"Wash sensitivity report exceeds {MAX_WASH_REPORT_BYTES} bytes"
        )
    return payload
