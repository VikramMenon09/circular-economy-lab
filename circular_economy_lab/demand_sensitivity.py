"""Strict demand grids using the unchanged exact model for independent cases."""

from copy import deepcopy
from dataclasses import dataclass, replace
import hashlib

from . import __version__
from .inputs import (
    InputError,
    _json_data,
    _object,
    _positive_integer,
    _provenance,
    parse_input,
)
from .model import compare
from .report import build_report, encode_report

MAX_DEMAND_VALUES = 32
MAX_DEMAND_CASES = 256
MAX_DEMAND_REPORT_BYTES = 5_000_000


@dataclass(frozen=True)
class DemandGrid:
    """Validated demand values in declared order, with separate provenance."""

    service_uses: tuple[int, ...]
    provenance_kind: str
    provenance_description: str
    provenance_sources: tuple[str, ...]


def parse_demand_grid(raw: bytes) -> DemandGrid:
    """Parse a bounded grid without coercing counts or sorting its values."""
    data = _object(
        _json_data(raw),
        {"schema_version", "service_uses", "provenance"},
        "demand grid",
    )
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise InputError("schema_version must be integer 1")
    values = data["service_uses"]
    if not isinstance(values, list) or not 1 <= len(values) <= MAX_DEMAND_VALUES:
        raise InputError(f"service_uses must contain 1–{MAX_DEMAND_VALUES} values")
    demands = tuple(
        _positive_integer(value, f"service_uses[{index}]")
        for index, value in enumerate(values)
    )
    if len(set(demands)) != len(demands):
        raise InputError("service_uses must not contain duplicate values")
    kind, description, sources = _provenance(data["provenance"])
    return DemandGrid(demands, kind, description, sources)


def demand_source(grid_raw: bytes, grid: DemandGrid) -> dict:
    """Keep the same recoverable grid snapshot in both demand workflows."""
    return {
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
    }


def build_demand_report(base_raw: bytes, grid_raw: bytes) -> dict:
    """Retain the complete base and recompute both options at each demand.

    Work is bounded before the base report or model runs. The only changed
    model input is service_uses; each case is a complete independent comparison,
    rather than an increment in a cumulative procurement or operating fleet.
    """
    scenario = parse_input(base_raw)
    grid = parse_demand_grid(grid_raw)
    case_count = len(grid.service_uses) * len(scenario.lifespans)
    if case_count > MAX_DEMAND_CASES:
        raise InputError(
            f"Demand grid and base lifespans must produce at most {MAX_DEMAND_CASES} cases"
        )

    base = build_report(base_raw)
    cases = []
    for service_uses in grid.service_uses:
        result = compare(replace(scenario, service_uses=service_uses))
        for case in result["reusable_sensitivity"]:
            cases.append(
                {
                    "case_id": len(cases) + 1,
                    "service_uses": service_uses,
                    "single_use": deepcopy(result["single_use"]),
                    **case,
                }
            )
    return {
        "report_schema_version": 1,
        "report_type": "demand_sensitivity",
        "tool": {"name": "circular-economy-lab", "version": __version__},
        "base": base,
        **demand_source(grid_raw, grid),
        "grid": {
            "service_uses": list(grid.service_uses),
            "lifespans": list(scenario.lifespans),
            "case_count": case_count,
            "combination_order": (
                "Service uses in declared order (outer), then base lifespan "
                "in declared order (inner)"
            ),
        },
        "sensitivity_notes": [
            "Each case overrides only service_uses. Base lifespans, reusable acquisition and embodied factors, washing factors, single-use factors, currency and the declared system boundary remain unchanged.",
            "Grid provenance describes the demand assumptions separately from base provenance. Neither source is verified by the tool; a declared service count is not an observed or forecast demand estimate.",
            "Each case is an independent complete comparison starting with no purchased containers. Cases are not cumulative purchases or a dynamic fleet, and no inventory or unused capacity carries between cases.",
            "Every case recomputes its single-use comparator at the same demand. All per-service denominators use that case's service_uses. Reusable-minus-single-use differences compare equivalent declared service counts; no totals are subtracted across different demands or from the original base demand.",
            "The unchanged model assumes sequential full reuse, charges one wash per service including the final use, and gives no credit or future allocation for unused capacity. The analyst must establish equivalent services and compatible factors and boundaries.",
            "Whole-container replenishment can reverse an earlier advantage. Negative differences mean lower modeled cost or emissions at this case only, not a permanent break-even threshold, universal superiority, causal estimate or certified life-cycle assessment.",
            "Exact fractions remain authoritative. Six-place decimal displays use half-even rounding and can show zero for a nonzero exact difference.",
        ],
        "cases": cases,
    }


def encode_demand_report(report: dict) -> bytes:
    """Encode deterministic ASCII JSON and enforce the complete report cap."""
    payload = encode_report(report)
    if len(payload) > MAX_DEMAND_REPORT_BYTES:
        raise InputError(
            f"Demand sensitivity report exceeds {MAX_DEMAND_REPORT_BYTES} bytes"
        )
    return payload
