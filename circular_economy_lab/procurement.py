"""Per-container procurement limits for the declared service count and lifespans."""

from fractions import Fraction

from .inputs import MAX_FACTOR
from .model import Scenario, quantity

_INPUT_PLACES = 12  # Fractional digits accepted by inputs.DECIMAL.


def _input_limit(ceiling: Fraction) -> str:
    """Largest valid factor at or below a nonnegative exact ceiling."""
    bound = min(ceiling, MAX_FACTOR)
    scale = 10**_INPUT_PLACES
    # Nearest rounding could put the order over budget, even at 12 places.
    ticks = bound.numerator * scale // bound.denominator
    whole, remainder = divmod(ticks, scale)
    if not remainder:
        return str(whole)
    return f"{whole}.{remainder:0{_INPUT_PLACES}d}".rstrip("0")


def _limit(allowance: Fraction, containers: int, current: Fraction, unit: str) -> dict:
    per_container = f"{unit}/container"
    bound = allowance / containers
    headroom = bound - current
    # A negative allowance means washing alone exceeds the single-use total.
    # Zero still permits a free or zero-emissions container.
    return {
        "allowance": quantity(allowance, unit),
        "ceiling": quantity(bound, per_container) if allowance >= 0 else None,
        "input_limit": _input_limit(bound) if allowance >= 0 else None,
        "headroom": quantity(headroom, per_container),
        "meets_target": headroom >= 0,
    }


def procurement_limits(scenario: Scenario) -> list[dict]:
    """Solve each single-use target for a validated scenario, in input order."""
    n = scenario.service_uses
    single = scenario.single_use
    reusable = scenario.reusable
    cost_budget = n * (single.acquisition_cost - scenario.wash_cost_per_use)
    emissions_budget = n * (
        single.embodied_kg_co2e - scenario.wash_kg_co2e_per_use
    )
    cases = []
    for lifespan in scenario.lifespans:
        containers = (n + lifespan - 1) // lifespan
        cost = _limit(
            cost_budget, containers, reusable.acquisition_cost, scenario.currency
        )
        emissions = _limit(
            emissions_budget, containers, reusable.embodied_kg_co2e, "kg CO2e"
        )
        cases.append(
            {
                "lifespan_service_uses": lifespan,
                "containers_purchased": containers,
                "cost": cost,
                "emissions": emissions,
                "meets_both": cost["meets_target"] and emissions["meets_target"],
            }
        )
    return cases


def all_lifespan_limits(cases: list[dict]) -> dict:
    """Find one quote that fits every listed lifespan at this demand."""
    # The wash bill and single-use target stay fixed. The largest purchase
    # count therefore gives the tightest bound for any nonnegative factor.
    # When washing alone is over budget, every case is infeasible.
    largest = max(cases, key=lambda case: case["containers_purchased"])
    summary = {"max_containers_purchased": largest["containers_purchased"]}
    for name in ("cost", "emissions"):
        metric = largest[name]
        ceiling = metric["ceiling"]
        summary[name] = {
            "ceiling": ceiling.copy() if ceiling is not None else None,
            "input_limit": metric["input_limit"],
            "meets_target": metric["meets_target"],
        }
    summary["meets_both"] = largest["meets_both"]
    return summary
