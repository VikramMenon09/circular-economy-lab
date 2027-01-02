"""Compare purchasing separately for each order with pooling sequential use."""

from dataclasses import dataclass, replace
from fractions import Fraction

from .inputs import (
    InputError,
    MAX_SERVICE_USES,
    _json_data,
    _object,
    _positive_integer,
    _provenance,
)
from .model import Scenario, compare, quantity, reusable_case

MAX_ORDER_SIZES = 32
MAX_MIX_CASES = 256


@dataclass(frozen=True)
class OrderMix:
    """Declared (services per order, number of orders) pairs and source details."""

    order_sizes: tuple[tuple[int, int], ...]
    provenance_kind: str
    provenance_description: str
    provenance_sources: tuple[str, ...]

    @property
    def total_orders(self) -> int:
        return sum(orders for _, orders in self.order_sizes)

    @property
    def total_service_uses(self) -> int:
        return sum(size * orders for size, orders in self.order_sizes)


def parse_order_mix(raw: bytes) -> OrderMix:
    """Require one row per distinct size and bound total equivalent demand."""
    data = _object(
        _json_data(raw), {"schema_version", "order_sizes", "provenance"}, "order mix"
    )
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise InputError("schema_version must be integer 1")
    rows = data["order_sizes"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ORDER_SIZES:
        raise InputError(f"order_sizes must contain 1–{MAX_ORDER_SIZES} rows")
    sizes = []
    for index, row in enumerate(rows):
        name = f"order_sizes[{index}]"
        row = _object(row, {"service_uses", "orders"}, name)
        size = _positive_integer(row["service_uses"], f"{name}.service_uses")
        orders = _positive_integer(row["orders"], f"{name}.orders")
        sizes.append((size, orders))
    if len({size for size, _ in sizes}) != len(sizes):
        raise InputError("order_sizes must not contain duplicate service_uses")
    mix = OrderMix(tuple(sizes), *_provenance(data["provenance"]))
    if mix.total_service_uses > MAX_SERVICE_USES:
        raise InputError(f"Total service uses must be at most {MAX_SERVICE_USES}")
    return mix


def _policy(result: dict) -> dict:
    # A billion single-service orders can leave 18 digits of unused capacity.
    # Keep it as an exact quantity, within the verifier's JSON integer limit.
    delta = result["difference_reusable_minus_single_use"]
    return {
        **result,
        "unused_service_capacity": quantity(
            Fraction(result["unused_service_capacity"]), "service uses"
        ),
        "meets_both": all(
            Fraction(delta[key]["exact"]) <= 0 for key in ("cost", "emissions")
        ),
    }


def compare_order_mix(scenario: Scenario, mix: OrderMix) -> dict:
    """Evaluate two purchase rules for the same volume without expanding repeats."""
    if len(mix.order_sizes) * len(scenario.lifespans) > MAX_MIX_CASES:
        raise InputError(
            f"Order sizes and lifespans must produce at most {MAX_MIX_CASES} cases"
        )

    aggregate = replace(scenario, service_uses=mix.total_service_uses)
    combined = compare(aggregate)
    factors = scenario.reusable
    cases = []
    for pooled in combined["reusable_sensitivity"]:
        life = pooled["lifespan_service_uses"]
        counts = []
        for size, orders in mix.order_sizes:
            # Separate orders each require whole containers, even at the same size.
            per_order = (size + life - 1) // life
            counts.append({
                "service_uses": size,
                "orders": orders,
                "containers_per_order": per_order,
                "containers_purchased": per_order * orders,
            })
        purchases = sum(row["containers_purchased"] for row in counts)
        extra = purchases - pooled["containers_purchased"]
        # Identical wash charges cancel in the separate-minus-pooled difference.
        cases.append({
            "lifespan_service_uses": life,
            "purchase_counts": counts,
            "separate": _policy(reusable_case(aggregate, life, purchases)),
            "pooled": _policy(pooled),
            "separate_minus_pooled": {
                "containers_purchased": extra,
                "cost": quantity(extra * factors.acquisition_cost, scenario.currency),
                "emissions": quantity(extra * factors.embodied_kg_co2e, "kg CO2e"),
            },
        })
    return {"single_use": combined["single_use"], "cases": cases}
