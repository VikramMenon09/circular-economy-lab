# How long does a reusable container need to last?

Suppose you need 1,000 equivalent services. You know the cost and emissions of each container and each wash. What is the shortest reusable lifespan that keeps the order's total at or below the single-use total?

Run this example from the checkout with Python 3.11 or newer. All inputs are hypothetical.

```sh
python3 -m circular_economy_lab lifespan-targets examples/hypothetical-packaging.json --format text
python3 -m circular_economy_lab lifespan-targets examples/hypothetical-packaging.json --output targets.json
python3 -m circular_economy_lab verify-report targets.json --format text
python3 -m circular_economy_lab export-csv targets.json --output targets.csv
python3 -m circular_economy_lab bundle-report targets.json --output targets.zip
```

The installed command is `circular-economy-lab lifespan-targets INPUT`. Use the same [base JSON](INPUTS.md) as for `compare`. The declared lifespans remain examples for comparison. The calculation also considers lifespans outside that list.

## Read the result

The [sample input](../examples/hypothetical-packaging.json) lists 25 and 100 uses per container. The single-use order costs USD 150 and accounts for 50 kg CO₂e. The reusable option adds USD 50 and 10 kg CO₂e for washing all 1,000 services. Each reusable container adds USD 10 and 2 kg CO₂e.

| Uses per container, including the first | Containers bought | Total USD | Total kg CO₂e | Difference in USD | Difference in kg CO₂e |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 49 | 21 | 260 | 52 | +110 | +2 |
| 50 | 20 | 250 | 50 | +100 | 0 |
| 99 | 11 | 160 | 32 | +10 | −18 |
| 100 | 10 | 150 | 30 | 0 | −20 |

Differences subtract the single-use total from the reusable total. Zero qualifies. **50 uses** matches emissions, but costs USD 100 more. **100 uses** is the first lifespan to meet both targets. Cost ties at that point and modeled emissions are 20 kg CO₂e lower. These results apply to this order and these factors only.

The assumed lifespan is a capacity. The last container can have unused services. Washing, loss, return logistics and the local electricity supply can matter in practice. Check [what the model covers](MODEL.md) and justify equivalent service and comparable system boundaries before interpreting a result. The targets do not predict return behavior, size a concurrent fleet or establish a permanent advantage as demand changes.

## Check the arithmetic

Work separately in the declared currency and in kg CO₂e. Let `N` be service demand, `S` the single-use quantity per container, `R` the reusable quantity per container and `W` the reusable wash quantity per service. At lifespan `L`, sequential reuse buys `ceil(N / L)` whole containers. The requirement is

```text
ceil(N / L) × R + N × W ≤ N × S
allowance for purchases = N × (S − W)
```

1. If the allowance is smaller than `R`, even one container exceeds it. The target is unattainable. This also covers washes alone exceeding the single-use total when `R = 0`.
2. Otherwise, if `R = 0`, every lifespan qualifies. The minimum is 1.
3. For positive `R`, the purchase limit is `K = floor(allowance / R)`. It is at least one. The least integer `L` satisfying `ceil(N / L) ≤ K` is `ceil(N / K)`, since the condition is equivalent to `L × K ≥ N`.

At fixed demand, increasing lifespan can only reduce or preserve purchases. All factors are nonnegative and the wash total stays fixed. If both individual minima exist, their maximum therefore meets both requirements. If either is unattainable, so is the joint target. There is no need to examine lifespans above `N`, because one container already serves the entire order at `L = N`.

Dividing a container price by a per-service saving alone can give the wrong answer. For seven services, take a hypothetical single-use price of 1, reusable price of 2 and zero wash cost. Two uses per container would require four containers costing 8. A lifespan of three uses requires three containers costing 6, below the single-use total of 7.

## Reproduce and audit

The JSON report has schema 1 and type `lifespan_targets`, introduced in version 0.8.0. Its `base` is the full original comparison with the supplied sample order, units, boundary, provenance, original UTF-8 input and SHA-256. It takes no grid.

- `minimum_lifespan_service_uses` contains `cost`, `emissions` and `both`. Each is an integer from 1 through demand or `null` for an unattainable target. The text view prints **Unattainable**.
- `boundary_cases` contains each attainable minimum and the preceding lifespan when positive. If a target is unattainable, it includes the one-container case at `L = N`. Shared lifespans appear once in ascending order. The joint target shares an individual boundary, so at most four cases are needed, even for one billion services.
- Each boundary case contains the full reusable quantities and differences from the same-demand single-use option. Exact fractions determine the result. Rounded displays can hide very small differences. The text table shows exact differences, followed by the detailed cases and the original comparison. Its last line recovers the original input as a JSON string.

Input is limited to 65,536 bytes and each output view to 5,000,000 bytes. Use a new destination for each `--output`. [Verification](VERIFICATION.md) recomputes all targets and cases. The [bundle](BUNDLES.md) contains just one source input. The [CSV](CSV_EXPORT.md) distinguishes attainable targets from unavailable minima and keeps boundary cases separate from sampled cases.

## Evidence and assumptions

The [Western Australian Government study overview](https://www.wa.gov.au/service/environment/environment-information-services/life-cycle-assessment-of-single-use-plastic-items-and-their-alternatives-australia-and-new-zealand) discusses why washing, electricity, transport and regional assumptions matter for Australian and New Zealand comparisons. It was updated 10 August 2026. The overview and [site terms](https://www.wa.gov.au/terms-of-use) were checked on 15 December 2026. The example uses invented factors and the equations above derive from this project's accounting model. No study data, text, figures or thresholds are redistributed.
