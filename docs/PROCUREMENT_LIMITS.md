# What can the order afford per reusable container?

A buyer needs 1,000 equivalent services. A hypothetical supplier quotes USD 10 and 2 kg CO₂e per reusable container. How much room does that leave against the single-use order after washing? How does the answer change if each container lasts 25 uses or 100?

## Try the example

Run these commands from the checkout with Python 3.11 or newer. Choose new output filenames if you have run the example before. The [input](../examples/hypothetical-packaging.json) uses invented numbers for teaching.

```sh
python3 -m circular_economy_lab procurement-limits examples/hypothetical-packaging.json --format text
python3 -m circular_economy_lab procurement-limits examples/hypothetical-packaging.json --output limits.json
python3 -m circular_economy_lab verify-report limits.json --format text
python3 -m circular_economy_lab export-csv limits.json --output limits.csv
python3 -m circular_economy_lab bundle-report limits.json --output limits.zip
```

The installed command is `circular-economy-lab procurement-limits INPUT`. It uses the same [input contract](INPUTS.md) as `compare`. Text and JSON preserve the original comparison and input.

## Read the result

The single-use order totals USD 150 and 50 kg CO₂e. One wash per reusable service costs USD 50 and accounts for 10 kg CO₂e across the order. The buyer has **USD 100 and 40 kg CO₂e** left for the containers.

| Assumed uses per container | Containers bought | Maximum price each | Maximum embodied kg CO₂e each | Supplied figures meet both? |
| ---: | ---: | ---: | ---: | :--- |
| 25 | 40 | USD 2.50 | 1 | No |
| 100 | 10 | USD 10.00 | 4 | Yes |

At 25 uses the quote exceeds the two limits by USD 7.50 and 1 kg CO₂e per container. At 100 uses the price ties the limit and embodied emissions leave 2 kg CO₂e per container unused. That gives a total cost of USD 150 and modeled emissions of 30 kg CO₂e, including washing. Each row covers the whole order independently.

Use the [lifespan calculation](LIFESPAN_TARGETS.md) for the inverse question of how long containers must last at the current price and emissions.

## Can one quote cover all the listed lifespans?

In the example, the buyer might get either 25 or 100 uses. The order with 40 purchases has to fit the same budget as the order with ten. A quote of **USD 2.50 and 1 kg CO₂e per container** works in both cases. It uses the full budget at 25 uses and leaves room at 100. The original USD 10 and 2 kg CO₂e quote fails the combined check even though it passes at 100 uses.

The report takes the largest purchase count across the listed lifespans. At fixed demand, washing and the single-use targets stay constant, so buying more containers can only increase or maintain the totals for a fixed nonnegative quote. Ties and the order of the list do not affect the answer. The calculation covers only the listed cases, with no probability assigned to them. It gives no assurance at other lifespans or order sizes.

## Check the calculation

Work separately in the declared currency and in kg CO₂e. Let `N` denote equivalent services, `L` total uses per container including the first, `S` the single-use factor per container, `W` the reusable wash factor per service, and `R` the supplied reusable factor per container.

```text
containers purchased K = ceil(N / L)
order target            K × R + N × W ≤ N × S
order allowance A       = N × (S − W)
per-container ceiling   = A / K      when A ≥ 0
signed headroom         = A / K − R
```

- **Negative allowance.** Washing alone exceeds the target. Even a zero input fails. The ceiling and maximum input are absent. The negative headroom measures the order shortfall divided by purchases. Cutting the container factor alone cannot solve this case.
- **Zero allowance.** A zero factor qualifies. Any positive factor fails, even if its six-place display rounds to zero.
- **Positive allowance.** A supplied factor meets the target if headroom is zero or positive. Multiply headroom by the number bought to recover the single-use total minus the reusable total. This sign is the reverse of the difference in `compare`.
- **Both targets.** Each must hold separately. A price saving cannot compensate for excess emissions.

## Entering a limit without rounding above it

Five services at two uses per container require three purchases. Suppose the single-use cost is USD 1.05 and washing costs USD 0.05 per use. The allowance is USD 5. The exact ceiling is **5/3** per container. A displayed value of 1.666667 exceeds it.

The report's **Max input** is `"1.666666666666"`. With that value the order stays USD 0.000000000002 below the single-use cost. Adding just 0.000000000001 per container puts the order USD 0.000000000001 over. The tool rounds down to twelve decimal places and caps the input at 1,000,000,000,000, the largest accepted factor. The exact mathematical ceiling remains visible even if it exceeds that cap.

To try a limit, copy the quoted `input_limit` string into `reusable.acquisition_cost` or `reusable.embodied_kg_co2e` in a new scenario. Update its name and provenance to describe the hypothetical change. Rerun `compare` and inspect that same lifespan. If your supplier quotes in cents, round the acceptable price down to the next whole cent or keep an exact whole-cent value.

## Report fields and evidence

The schema 1 report has type `procurement_limits`, introduced in version 0.9.0. `base` preserves the original comparison, declared boundary and provenance, original UTF-8 source and SHA-256. `supplied` gives the two original reusable quantities per container. The `limits` array follows the source lifespan order. Each row includes the lifespan, purchase count, `cost`, `emissions` and `meets_both`.

| Field within each metric | Meaning |
| --- | --- |
| `allowance` | Signed total left for the order after washing |
| `ceiling` | Exact per-container limit, or `null` when washing alone exceeds the target |
| `input_limit` | Largest permitted decimal string for this entry, or `null` for the same reason |
| `headroom` | Signed per-container margin, available even when the target is infeasible |
| `meets_target` | Whether the supplied value meets this metric's target, including ties |

The `all_lifespans` summary records `max_containers_purchased` and the common `ceiling`, `input_limit` and `meets_target` for each metric. Its `meets_both` is true only when the supplied quote meets both targets at every listed lifespan. If washing exceeds either budget, the corresponding limit is absent even if the other target is attainable.

The [CSV companion](CSV_EXPORT.md) encodes the limit and the input as exact rational quantities. Missing limits have an explicit attainability indicator. Keep the JSON for the original decimal input strings, assumptions and provenance. The [reproduction bundle](BUNDLES.md) needs one original input. [Verification](VERIFICATION.md) reconstructs every field from its exact bytes.

## Scope

The [model](MODEL.md) assumes sequential use, whole purchases and one wash for every service including the last. It gives no credit for unused life. A change in material could affect durability, wash requirements or other factors. Recalculate with consistent inputs and equivalent services before interpreting a different offer. This example cannot establish a supplier's performance, operational fleet size or environmental superiority.

The [Western Australian Government's assessment overview](https://www.wa.gov.au/service/environment/environment-information-services/life-cycle-assessment-of-single-use-plastic-items-and-their-alternatives-australia-and-new-zealand) discusses sensitivity to wash choices and electricity supply. It provides background only. The overview and [terms of use](https://www.wa.gov.au/terms-of-use) were checked on 16 and 25 December 2026. All factors in this example come from the project's hypothetical input. No external factors, tables or figures are reproduced.
