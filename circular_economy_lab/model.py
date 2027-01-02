"""Pure exact arithmetic; filesystem and JSON handling live elsewhere."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from fractions import Fraction


@dataclass(frozen=True)
class Factors:
    acquisition_cost: Fraction
    embodied_kg_co2e: Fraction


@dataclass(frozen=True)
class Scenario:
    name: str
    currency: str
    service_uses: int
    lifespans: tuple[int, ...]
    reusable: Factors
    single_use: Factors
    wash_cost_per_use: Fraction
    wash_kg_co2e_per_use: Fraction
    system_boundary: str
    provenance_kind: str
    provenance_description: str
    provenance_sources: tuple[str, ...]


def quantity(value: Fraction, unit: str) -> dict:
    """Exact fraction is authoritative; the decimal is a labeled convenience."""
    with localcontext() as context:
        context.prec = 80  # Input bounds keep all report magnitudes below 1e22.
        decimal = (Decimal(value.numerator) / Decimal(value.denominator)).quantize(
            Decimal("0.000001"), rounding=ROUND_HALF_EVEN
        )
    if decimal == 0:
        decimal = abs(decimal)
    return {"exact": str(value), "decimal": format(decimal, ".6f"), "unit": unit}


def totals(
    containers: int, cost: Fraction, emissions: Fraction, scenario: Scenario
) -> dict:
    return {
        "containers_purchased": containers,
        "cost": quantity(cost, scenario.currency),
        "emissions": quantity(emissions, "kg CO2e"),
        "cost_per_service": quantity(
            cost / scenario.service_uses, f"{scenario.currency}/service use"
        ),
        "emissions_per_service": quantity(
            emissions / scenario.service_uses, "kg CO2e/service use"
        ),
    }


def reusable_case(scenario: Scenario, lifespan: int, containers: int) -> dict:
    """Charge each purchased container and one wash per service at fixed demand."""
    n = scenario.service_uses
    baseline_cost = n * scenario.single_use.acquisition_cost
    baseline_emissions = n * scenario.single_use.embodied_kg_co2e
    acquisition = containers * scenario.reusable.acquisition_cost
    embodied = containers * scenario.reusable.embodied_kg_co2e
    washing_cost = n * scenario.wash_cost_per_use
    washing_emissions = n * scenario.wash_kg_co2e_per_use
    cost = acquisition + washing_cost
    emissions = embodied + washing_emissions
    result = totals(containers, cost, emissions, scenario)
    result.update(
        {
            "lifespan_service_uses": lifespan,
            "unused_service_capacity": containers * lifespan - n,
            "components": {
                "acquisition_cost": quantity(acquisition, scenario.currency),
                "washing_cost": quantity(washing_cost, scenario.currency),
                "embodied_emissions": quantity(embodied, "kg CO2e"),
                "washing_emissions": quantity(washing_emissions, "kg CO2e"),
            },
            "difference_reusable_minus_single_use": {
                "cost": quantity(cost - baseline_cost, scenario.currency),
                "emissions": quantity(emissions - baseline_emissions, "kg CO2e"),
                "cost_per_service": quantity(
                    (cost - baseline_cost) / n, f"{scenario.currency}/service use"
                ),
                "emissions_per_service": quantity(
                    (emissions - baseline_emissions) / n, "kg CO2e/service use"
                ),
            },
        }
    )
    return result


def compare(scenario: Scenario) -> dict:
    """Compare a validated scenario over sequential, fully utilized container lives."""
    n = scenario.service_uses
    return {
        "single_use": totals(
            n,
            n * scenario.single_use.acquisition_cost,
            n * scenario.single_use.embodied_kg_co2e,
            scenario,
        ),
        "reusable_sensitivity": [
            reusable_case(scenario, lifespan, (n + lifespan - 1) // lifespan)
            for lifespan in scenario.lifespans
        ],
    }
