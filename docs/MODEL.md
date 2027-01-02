# Model, units and interpretation

Versions 0.1.0 through 0.11.0 compare one single-use option with one reusable option over **N equivalent service uses**. Version 0.2.0 adds a plain-text report. Version 0.3.0 adds a [bounded washing-factor grid](WASH_SENSITIVITY.md), evaluating the same equations with explicitly replaced wash factors. Version 0.4.0 adds [independent demand cases](DEMAND_SENSITIVITY.md), replacing N while preserving all factors and recomputing the single-use baseline at each N. Both commands retain the original base case and separate override provenance. Version 0.5.0 adds [offline report verification](VERIFICATION.md) using these unchanged calculations. Version 0.6.0 packages verified reports and their original inputs in [reproduction bundles](BUNDLES.md), without changing those equations. Version 0.7.0 exports [verified numeric CSV companions](CSV_EXPORT.md) using the same quantities. Version 0.8.0 [solves for minimum reusable lifespan](LIFESPAN_TARGETS.md) at fixed demand using the same whole-container calculations. Version 0.9.0 [solves for per-container procurement limits](PROCUREMENT_LIMITS.md) at each supplied lifespan, with the same washing convention. Version 0.10.0 [counts matching order sizes](DEMAND_COVERAGE.md) over the interval between the grid extremes. Version 0.11.0 [compares separate purchases with pooled use](ORDER_MIX.md) across a fixed number of orders. A service must provide the same function, including any relevant capacity and hygiene requirements. Declaring a common label does not establish equivalence: the analyst must justify it.

## Inputs and equations

| Symbol | Input | Unit |
| --- | --- | --- |
| N | `service_uses` | service uses |
| L | each entry in `lifespans` | total service uses per reusable container, including the first |
| cₛ | single-use `acquisition_cost` | supplied currency/container |
| gₛ | single-use `embodied_kg_co2e` | kg CO₂e/container |
| cᵣ | reusable `acquisition_cost` | supplied currency/container |
| gᵣ | reusable `embodied_kg_co2e` | kg CO₂e/container |
| w꜀ | reusable `wash_cost_per_use` | supplied currency/service use |
| w₉ | reusable `wash_kg_co2e_per_use` | kg CO₂e/service use |

For a single order or an ideal sequential pool at each L, calculate whole containers purchased as `K = ceil(N / L)`, implemented with integers as `(N + L - 1) // L`.

For separate orders, buy whole containers for each order. With `r` orders of size `n` in each row, `K = sum(r × ceil(n / L))` and `N = sum(r × n)`. Both rules use this same total `N` in the following equations.

- Single-use cost: `Cₛ = N × cₛ`.
- Single-use modeled emissions: `Gₛ = N × gₛ`.
- Reusable cost: `Cᵣ = K × cᵣ + N × w꜀`.
- Reusable modeled emissions: `Gᵣ = K × gᵣ + N × w₉`.
- Unused reusable service capacity: `K × L − N`.
- Differences: reusable minus single-use for cost and emissions.
- Per-service values: each total or difference divided by N.

N and L must be positive integers. Zero factors are allowed. For seven services and a life of three, three containers are purchased and two potential services remain unused. The full acquisition and embodied quantities of all three containers are charged to this comparison; unused capacity receives no future allocation, salvage value, or credit.

## Sequential-use and washing conventions

Each purchase calculation assumes sequential services. Separate orders end any remaining use of their containers when the order ends. Pooling carries that capacity to the next order. It gives minimum purchases under ideal full reuse. It does not calculate a peak operating fleet, simultaneous demand, cleaning turnaround, breakage, non-return, or safety stock. L is a scenario assumption, not a forecast of realized returns.

There is exactly one wash charge per reusable service, including the final service. This is a declared accounting convention, not a claim about every operating system. If your factors describe a different washing process or averaged wash frequency, document that in the boundary and derive comparable per-service factors before using them. The tool does not infer those factors or add an unobserved return process.

## Boundaries and exclusions

Acquisition costs must use one currency basis and consistent treatment of taxes, labor and other included items. All emissions factors must use compatible kg CO₂e definitions, characterization horizons and covered stages. Regional electricity and washing conditions must be appropriate to the scenario. `system_boundary` and `provenance` preserve the analyst's account of these choices, but text validation cannot establish scientific comparability.

Transport, return logistics, storage, loss and end-of-life are excluded unless the supplied factors explicitly include them. If an embodied factor already includes a stage, do not count it again in a per-service factor. There is no currency conversion, time discounting, inflation, financing, revenue forecast or causal business claim. Other environmental impacts, such as water use, land use, litter and ecosystem effects, are not evaluated. A lower GHG total is not a comprehensive environmental ranking.

Whole-container replenishment can reverse a cost advantage at a later service count. For example, with L = 4, reusable acquisition cost 2, no wash cost and single-use cost 0.6, reusable cost is 2 versus 2.4 at N = 4, but 4 versus 3 at N = 5. The tool therefore does not report a persistent break-even threshold. Demand coverage counts qualifying sizes inside a bounded interval and shows the first loss of a joint match if one occurs.

## Exact arithmetic and rounding

Plain decimal input strings are converted directly to `Fraction`, with no binary floating-point conversion. Products, sums, ceiling counts, differences and per-service ratios are exact within the enforced input bounds. Report quantities contain a canonical `exact` integer or fraction string and a convenience `decimal` string. Decimal strings use six fractional digits and half-even rounding. For example, `exact: "1/1000000000000"` is positive even though its decimal string is `"0.000000"`. The exact field controls interpretation.

The local decimal context uses 80 significant digits; bounded factors and counts keep totals at or below 2 × 10²¹ and ratio denominators small enough for the final six-place rounding. The stored original input and SHA-256 hash identify the actual input bytes; the tool version identifies the implementation. Neither hash proves the input factors are true.

## Context references

UNEP's 2021 decision-maker summary emphasizes reuse count, regional conditions, production and end-of-life, and the need to consider effects beyond a single LCA result. These considerations motivate explicit lifespan sensitivity and boundaries here. They do not supply or validate this project's example factors or code. [UNEP, Addressing Single-Use Plastic Products Pollution Using a Life Cycle Approach](https://www.lifecycleinitiative.org/wp-content/uploads/2021/02/Addressing-SUP-Products-using-LCA_UNEP-2021_Ex-Summary.pdf), PDF pages 3–4; accessed 27 November 2026.

The Western Australian Government's commissioned-study overview describes sensitivity to washing, electricity, transport and study boundaries, and reports modeled reusable lifetimes of 25–100 total uses. Its study-specific outcomes cannot be transferred to arbitrary packaging systems. No numerical emissions or cost factor has been copied from that study into this example. [Western Australian Government, life-cycle assessment overview](https://www.wa.gov.au/service/environment/environment-information-services/life-cycle-assessment-of-single-use-plastic-items-and-their-alternatives-australia-and-new-zealand), updated 10 August 2026; accessed 27 November 2026.
