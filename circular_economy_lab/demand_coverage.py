"""Count independent order sizes that meet same-demand single-use targets."""

from fractions import Fraction
from math import ceil

from .inputs import InputError, _positive_integer
from .model import Scenario


def _required_average(
    single: Fraction, reusable: Fraction, wash: Fraction
) -> Fraction | None:
    """Minimum services per purchased container, or None if impossible."""
    # k * reusable <= n * (single - wash), with both k and n positive.
    if wash > single:
        return None
    if reusable == 0:
        return Fraction(0)
    return reusable / (single - wash) if single > wash else None


def _floor_sum(blocks: int, slope: Fraction) -> int:
    """Sum floor(k * slope) for k = 1..blocks by counting lattice rows."""
    # Shift k to 0..blocks-1. Each column has (step * k + offset) // scale
    # points. Remove whole multiples before counting the remaining rows.
    step, scale = slope.numerator, slope.denominator
    offset = step
    total = 0
    while True:
        whole, step = divmod(step, scale)
        total += whole * blocks * (blocks - 1) // 2
        whole, offset = divmod(offset, scale)
        total += whole * blocks

        # Row j >= 1 contains floor((height - j * scale) / step) points
        # while j * scale <= height. Reverse these rows into new columns.
        # The new divisor is the Euclidean remainder, strictly smaller.
        height = step * blocks + offset
        blocks, offset = divmod(height, scale)
        if not blocks:
            return total
        step, scale = scale, step


def _matches_through(n: int, life: int, required: Fraction) -> int:
    """Count matches in 1..n without enumerating order sizes or purchases."""
    blocks, tail = divmod(n, life)
    # Block k ends at k * life and qualifies from ceil(k * required).
    # Its matching suffix contains min(life, 1 + floor(k * slack)) order sizes.
    slack = life - required
    growing = min(blocks, (life - 1) // slack) if slack else blocks
    matches = growing + _floor_sum(growing, slack) + (blocks - growing) * life
    # Count only the available part of the next block.
    start = ceil((blocks + 1) * required)
    return matches + min(tail, max(0, n - start + 1))


def _coverage(lower: int, upper: int, life: int, required: Fraction | None) -> dict:
    result = {
        "matching_count": 0,
        "first_match": None,
        "last_match": None,
        "first_miss_after_match": None,
    }
    if required is None or required > life:
        return result

    # Every complete purchase block has at least one match at its end.
    first_block = (lower - 1) // life + 1
    last_block = (upper - 1) // life + 1
    first = max(lower, ceil(first_block * required))
    if first > upper:
        return result
    result["first_match"] = first
    result["last_match"] = (
        upper if upper >= last_block * required else (last_block - 1) * life
    )
    # Only a replacement can undo a match. If the next block starts
    # with a match, its entire suffix and all later blocks qualify.
    replacement = first_block * life + 1
    if replacement <= upper and replacement < (first_block + 1) * required:
        result["first_miss_after_match"] = replacement
    before = _matches_through(lower - 1, life, required)
    result["matching_count"] = _matches_through(upper, life, required) - before
    return result


def demand_coverage(scenario: Scenario, lower: int, upper: int) -> list[dict]:
    """Summarize all whole demands in the inclusive range for each lifespan."""
    _positive_integer(lower, "lower")
    _positive_integer(upper, "upper")
    if lower > upper:
        raise InputError("Lower demand cannot exceed upper demand")

    cost = _required_average(
        scenario.single_use.acquisition_cost,
        scenario.reusable.acquisition_cost,
        scenario.wash_cost_per_use,
    )
    emissions = _required_average(
        scenario.single_use.embodied_kg_co2e,
        scenario.reusable.embodied_kg_co2e,
        scenario.wash_kg_co2e_per_use,
    )
    # The same average n/k must meet both targets at a given order size.
    both = None if cost is None or emissions is None else max(cost, emissions)
    return [
        {
            "lifespan_service_uses": life,
            "cost": _coverage(lower, upper, life, cost),
            "emissions": _coverage(lower, upper, life, emissions),
            "both": _coverage(lower, upper, life, both),
        }
        for life in scenario.lifespans
    ]
