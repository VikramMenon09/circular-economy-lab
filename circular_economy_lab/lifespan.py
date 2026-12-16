"""Minimum reusable lifespans at a fixed demand and fixed per-use factors."""

from dataclasses import replace
from fractions import Fraction

from .model import Scenario, compare


def _minimum_lifespan(
    n: int, single: Fraction, reusable: Fraction, wash: Fraction
) -> int | None:
    """Find the first lifespan whose reusable total is at most n * single."""
    allowance = n * (single - wash)
    if allowance < reusable:  # Even one container exceeds the allowance.
        return None
    if reusable == 0:
        return 1

    # ceil(n / lifespan) <= limit iff lifespan * limit >= n.
    limit = allowance // reusable
    return (n + limit - 1) // limit


def lifespan_targets(scenario: Scenario) -> dict:
    """Solve over all whole lifespans from 1 to N for a validated scenario."""
    n = scenario.service_uses
    cost = _minimum_lifespan(
        n,
        scenario.single_use.acquisition_cost,
        scenario.reusable.acquisition_cost,
        scenario.wash_cost_per_use,
    )
    emissions = _minimum_lifespan(
        n,
        scenario.single_use.embodied_kg_co2e,
        scenario.reusable.embodied_kg_co2e,
        scenario.wash_kg_co2e_per_use,
    )
    # Both totals are nonincreasing in lifespan at this fixed demand.
    both = None if cost is None or emissions is None else max(cost, emissions)

    # The joint target shares an individual boundary. Show the one-container
    # case for an unreachable target and the preceding life for each minimum.
    lives = set()
    for target in (cost, emissions):
        if target is None:
            lives.add(n)
        else:
            lives.add(target)
            if target > 1:
                lives.add(target - 1)
    boundary = replace(scenario, lifespans=tuple(sorted(lives)))
    return {
        "minimum_lifespan_service_uses": {
            "cost": cost,
            "emissions": emissions,
            "both": both,
        },
        "boundary_cases": compare(boundary)["reusable_sensitivity"],
    }
