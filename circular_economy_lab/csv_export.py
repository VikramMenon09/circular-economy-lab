"""Bounded numeric CSV companions for completely verified saved reports."""

import csv
from fractions import Fraction
from io import StringIO
import json

from . import __version__
from .coverage_report import TARGETS
from .inputs import InputError
from .model import quantity
from .verification import GRID_REPORT_TYPES, verify_report

MAX_CSV_BYTES = 5_000_000
CSV_COLUMNS = (
    "csv_schema_version", "report_type", "producer_version", "exporter_version",
    "scope", "case_id", "service_uses", "lifespan_service_uses", "metric",
    "value_exact", "value_decimal", "unit", "report_sha256", "base_input_sha256",
    "grid_input_sha256", "base_provenance_kind", "grid_provenance_kind",
)
_TOTALS = ("cost", "emissions", "cost_per_service", "emissions_per_service")
_COMPONENTS = ("acquisition_cost", "washing_cost", "embodied_emissions", "washing_emissions")


def _count(metric: str, value: int, unit: str) -> tuple[str, str, str, str]:
    return metric, str(value), f"{value}.000000", unit


def _quantity(metric: str, value: dict) -> tuple[str, str, str, str]:
    # These exact/decimal/unit strings have passed full report reconstruction.
    return metric, value["exact"], value["decimal"], value["unit"]


def _single_use(result: dict):
    yield _count("single_use.containers_purchased", result["containers_purchased"], "containers")
    for name in _TOTALS:
        yield _quantity(f"single_use.{name}", result[name])


def _reusable(result: dict):
    yield _count("reusable.containers_purchased", result["containers_purchased"], "containers")
    capacity = result["unused_service_capacity"]
    # Across many separate orders unused capacity can exceed the integer
    # token limit. Order-mix reports preserve it as an exact quantity.
    if isinstance(capacity, dict):
        yield _quantity("reusable.unused_service_capacity", capacity)
    else:
        yield _count("reusable.unused_service_capacity", capacity, "service uses")
    for name in _TOTALS:
        yield _quantity(f"reusable.{name}", result[name])
    for name in _COMPONENTS:
        yield _quantity(f"components.{name}", result["components"][name])
    for name in _TOTALS:
        yield _quantity(
            f"difference_reusable_minus_single_use.{name}",
            result["difference_reusable_minus_single_use"][name],
        )


def _wash_case(result: dict):
    for name in ("wash_cost_per_use", "wash_kg_co2e_per_use"):
        yield _quantity(name, result[name])
    yield from _reusable(result)
    for name in _TOTALS:
        yield _quantity(
            f"difference_from_base_same_lifespan.{name}",
            result["difference_from_base_same_lifespan"][name],
        )


def _procurement_case(case: dict, supplied: dict, *, summary: bool = False):
    count = "max_containers_purchased" if summary else "containers_purchased"
    yield _count(f"reusable.{count}", case[count], "containers")
    for name in ("cost", "emissions"):
        metric = case[name]
        if not summary:
            yield _quantity(f"{name}.supplied", supplied[name])
            yield _quantity(f"{name}.allowance", metric["allowance"])
        attainable = metric["ceiling"] is not None
        yield _count(f"{name}.attainable", int(attainable), "indicator")
        if attainable:
            yield _quantity(f"{name}.ceiling", metric["ceiling"])
            # The input string is floored, so it can differ from the exact ceiling.
            limit = quantity(Fraction(metric["input_limit"]), supplied[name]["unit"])
            yield _quantity(f"{name}.input_limit", limit)
        if not summary:
            yield _quantity(f"{name}.headroom", metric["headroom"])
        yield _count(f"{name}.meets_target", int(metric["meets_target"]), "indicator")
    yield _count("meets_both", int(case["meets_both"]), "indicator")


def _mix_plan(plan: dict):
    yield from _reusable(plan)
    yield _count("meets_both", int(plan["meets_both"]), "indicator")


def _coverage_case(case: dict):
    for target in TARGETS:
        result = case[target]
        yield _count(f"{target}.matching_count", result["matching_count"], "order sizes")
        yield _quantity(f"{target}.matching_share", result["matching_share"])
        has_miss = result["first_miss_after_match"] is not None
        yield _count(f"{target}.has_reversal", int(has_miss), "indicator")
        for key in ("first_match", "first_miss_after_match", "last_match"):
            if result[key] is not None:
                yield _count(f"{target}.{key}", result[key], "service uses")


def export_report_csv(raw: bytes) -> bytes:
    """Verify one saved report and return its deterministic numeric companion.

    Free-form names, provenance prose, citations and embedded source text are
    never emitted. Exact values and identities carry literal text prefixes;
    decimal values retain the report's signed six-place numeric tokens. The
    original JSON remains necessary for assumptions and source interpretation.
    """
    receipt = verify_report(raw)
    # Reparse only the same immutable bytes that passed strict verification.
    report = json.loads(raw.decode("utf-8"))
    report_type = receipt["report"]["type"]
    base = report if report_type == "comparison" else report["base"]
    has_grid = report_type in GRID_REPORT_TYPES
    prefix = (
        "1", report_type, "v" + receipt["report"]["producer_version"], "v" + __version__,
    )
    suffix = (
        "sha256:" + receipt["report"]["sha256"],
        "sha256:" + receipt["embedded_inputs"][0]["sha256"],
        "sha256:" + receipt["embedded_inputs"][1]["sha256"] if has_grid else "",
        base["provenance"]["kind"],
        report["grid_provenance"]["kind"] if has_grid else "",
    )
    output = StringIO(newline="")
    writer = csv.writer(output, delimiter=",", quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)

    def emit(scope, case_id, service_uses, lifespan, quantities):
        context = (scope, str(case_id), str(service_uses), str(lifespan))
        for metric, exact, decimal, unit in quantities:
            writer.writerow((*prefix, *context, metric, "exact:" + exact, decimal, unit, *suffix))

    emit("base_single_use", 0, base["service_uses"], "", _single_use(base["single_use"]))
    for index, result in enumerate(base["reusable_sensitivity"], 1):
        emit(
            "base_reusable", index, base["service_uses"], result["lifespan_service_uses"],
            _reusable(result),
        )
    if report_type == "order_mix":
        grid = report["grid"]
        demand = grid["total_service_uses"]
        emit("order_mix", 0, demand, "", [
            _count("total_orders", grid["total_orders"], "orders"),
            _count("total_service_uses", demand, "service uses"),
        ])
        emit("mix_single_use", 0, demand, "", _single_use(report["single_use"]))
        for index, case in enumerate(report["cases"], 1):
            life = case["lifespan_service_uses"]
            for row in case["purchase_counts"]:
                emit("mix_order_size", index, row["service_uses"], life, [
                    _count("orders", row["orders"], "orders"),
                    _count("containers_per_order", row["containers_per_order"], "containers/order"),
                    _count("containers_purchased", row["containers_purchased"], "containers"),
                ])
            for plan in ("separate", "pooled"):
                emit("mix_" + plan, index, demand, life, _mix_plan(case[plan]))
            difference = case["separate_minus_pooled"]
            emit("mix_separate_minus_pooled", index, demand, life, [
                _count("containers_purchased", difference["containers_purchased"], "containers"),
                _quantity("cost", difference["cost"]),
                _quantity("emissions", difference["emissions"]),
            ])
    elif report_type == "demand_coverage":
        grid = report["grid"]
        emit("demand_range", 0, "", "", [
            _count("lower_service_uses", grid["lower_service_uses"], "service uses"),
            _count("upper_service_uses", grid["upper_service_uses"], "service uses"),
            _count("order_size_count", grid["order_size_count"], "order sizes"),
        ])
        for index, case in enumerate(report["coverage"], 1):
            life = case["lifespan_service_uses"]
            emit("demand_coverage", index, "", life, _coverage_case(case))
            for trial in case["joint_reversal"]:
                emit("demand_reversal", index, trial["service_uses"], life, [
                    _count("reusable.containers_purchased", trial["containers_purchased"], "containers"),
                    _quantity("difference_reusable_minus_single_use.cost", trial["cost_difference"]),
                    _quantity("difference_reusable_minus_single_use.emissions", trial["emissions_difference"]),
                ])
    elif report_type == "procurement_limits":
        for index, case in enumerate(report["limits"], 1):
            emit(
                "procurement_limit", index, base["service_uses"], case["lifespan_service_uses"],
                _procurement_case(case, report["supplied"]),
            )
        emit(
            "procurement_all_lifespans", 0, base["service_uses"], "",
            _procurement_case(report["all_lifespans"], report["supplied"], summary=True),
        )
    elif report_type == "lifespan_targets":
        demand = base["service_uses"]
        for index, key in enumerate(("cost", "emissions", "both"), 1):
            minimum = report["minimum_lifespan_service_uses"][key]
            # A missing minimum must never become a zero-use lifespan.
            metrics = [_count(f"{key}.attainable", int(minimum is not None), "indicator")]
            if minimum is not None:
                metrics.append(_count(
                    f"{key}.minimum_lifespan", minimum, "service uses/container"
                ))
            emit("lifespan_target", index, demand, "", metrics)
        for index, case in enumerate(report["boundary_cases"], 1):
            emit(
                "lifespan_boundary", index, demand, case["lifespan_service_uses"],
                _reusable(case),
            )
    elif report_type == "wash_sensitivity":
        for result in report["cases"]:
            emit(
                "wash_case", result["case_id"], base["service_uses"],
                result["lifespan_service_uses"], _wash_case(result),
            )
    elif report_type == "demand_sensitivity":
        for result in report["cases"]:
            context = (
                "demand_case", result["case_id"], result["service_uses"],
                result["lifespan_service_uses"],
            )
            emit(*context, _single_use(result["single_use"]))
            emit(*context, _reusable(result))
    payload = output.getvalue().encode("ascii")
    if len(payload) > MAX_CSV_BYTES:
        raise InputError(f"CSV export exceeds {MAX_CSV_BYTES} bytes")
    return payload
