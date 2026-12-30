# Which order sizes meet cost and emissions targets?

A buyer can give a minimum and maximum order size without knowing the mix of future orders. `demand-coverage` counts every whole size in that interval where reusable packaging costs no more than single-use packaging, has no higher modeled greenhouse-gas emissions, or satisfies both conditions. Each comparison uses the same number of equivalent services for both options. Ties count.

```sh
python3 -m circular_economy_lab demand-coverage examples/hypothetical-demand-packaging.json examples/hypothetical-demand-grid.json --format text
```

## Read the hypothetical example

The supplied grid lists **3, 4, 5, 8 and 9** services. The original [demand sensitivity report](DEMAND_SENSITIVITY.md) compares those five scenarios. Coverage includes 6 and 7 too. A life of four uses means that a fifth service requires buying a second container.

| Services in the order | Single-use cost (USD) | Reusable cost (USD) | Single-use kg CO₂e | Reusable kg CO₂e | Meets both at life 4 |
| ---: | ---: | ---: | ---: | ---: | :--- |
| 3 | 1.80 | 2 | 0.9 | 1 | No |
| 4 | 2.40 | 2 | 1.2 | 1 | Yes |
| 5 | 3.00 | 4 | 1.5 | 2 | No |
| 6 | 3.60 | 4 | 1.8 | 2 | No |
| 7 | 4.20 | 4 | 2.1 | 2 | Yes |
| 8 | 4.80 | 4 | 2.4 | 2 | Yes |
| 9 | 5.40 | 6 | 2.7 | 3 | No |

The base assumes USD 0.60 and 0.30 kg CO₂e per single-use container, USD 2 and 1 kg CO₂e per reusable container, and zero washing factors to isolate replacement effects. With four uses per reusable container, **3 of 7** order sizes meet both targets. With eight uses, orders of 4 through 9 meet both, or **6 of 7**.

For the shorter life, moving from 4 to 5 services changes the cost difference from −USD 0.40 to +USD 1 and the emissions difference from −0.20 to +0.50 kg CO₂e. The report shows both orders so the reversal can be checked. At 7 services the order meets both again. The first and last matches alone cannot show the gap.

These are invented inputs from the project's [base example](../examples/hypothetical-demand-packaging.json) and [grid](../examples/hypothetical-demand-grid.json). They have no observed geography, time period or demand distribution. The share weights every integer size equally. It cannot tell a buyer the probability of meeting either target, the share of actual orders, or the total savings over a year.

## Choose the range

Use the existing [base input](INPUTS.md) and [demand grid](DEMAND_SENSITIVITY.md). For a custom interval, two distinct counts in `service_uses` are enough. A single count represents a one-size interval. Keep the grid provenance specific to the choice of bounds. For example, a complete hypothetical grid for orders of 100 through 500 services is

```json
{
  "schema_version": 1,
  "service_uses": [100, 500],
  "provenance": {
    "kind": "hypothetical",
    "description": "Invented bounds for independent order sizes. No observed orders.",
    "sources": []
  }
}
```

The grid allows 1–32 distinct whole counts from 1 through 1,000,000,000. Its original order is retained. Only the minimum and maximum determine the inclusive interval. The original base demand remains in its own comparison and can be outside the range. Each order starts with no inventory. All factors, the boundary and the list of up to 32 lifespans stay fixed. The [sequential-use model](MODEL.md) charges a wash on every service, including the last, and gives no credit for remaining capacity. Check whether these assumptions stay credible across your entire range.

## Interpret a result

The JSON report type is `demand_coverage`. It retains the complete `base`, separate `grid_input` and `grid_provenance`, the original service counts, bounds and `order_size_count` in `grid`, and a `coverage` row per lifespan in input order. Each row reports `cost`, `emissions` and `both` with the same fields.

| Field | Meaning |
| --- | --- |
| `matching_count` | Number of sizes that meet the target within the range. |
| `matching_share` | Count divided by the inclusive number of sizes. Use the exact fraction when six-place rounding hides a small share. |
| `first_match`, `last_match` | Smallest and largest matching order size. Both are null when none qualify. |
| `first_miss_after_match` | Smallest failing order size after the first match, or null if no match occurs or no later size fails within the interval. |

When the combined target changes from met to missed, `joint_reversal` shows the last matching size immediately before that first miss and the next size. It includes purchase counts and exact reusable-minus-single-use differences in the declared currency and kg CO₂e. A positive difference on either measure breaks the joint match. Otherwise, the evidence list is empty. The report makes no claim outside the declared interval.

## Check the calculation

Take one measure at a time. With demand `n`, lifespan `L`, single-use factor `s`, reusable purchase factor `r`, and per-service washing factor `w`, the rule is

```text
k = ceil(n / L)
k × r ≤ n × (s − w)
```

If washing alone exceeds the single-use amount, no size can match. If the two are equal, only a zero purchase factor can match. Otherwise the required average number of uses per purchased container is `q = r / (s − w)`. For both targets use the larger required average, unless one target is impossible.

An average above `L` is impossible. For feasible averages, the orders needing exactly `k` containers run from `(k − 1)L + 1` through `kL`. Within this block, all sizes from `ceil(kq)` onward qualify, subject to the block limits. A complete block therefore contributes `min(L, 1 + floor(k × (L − q)))` matches. This count can only grow across complete blocks. Once the start of a block qualifies, so do all later blocks within the interval.

The [implementation](../circular_economy_lab/demand_coverage.py) sums the increasing part with integer division and Euclidean remainders, counts fully covered blocks together and clips the final block. Subtracting the count through `lower − 1` from the count through `upper` handles both endpoints. Work depends on factor precision and the number of lifespans. Even a billion-size range needs at most two extra ordinary comparisons per life for reversal evidence. The separate 256-case bound for enumerated demand sensitivity remains unchanged.

## Verify and share

```sh
python3 -m circular_economy_lab demand-coverage examples/hypothetical-demand-packaging.json examples/hypothetical-demand-grid.json --output coverage.json
python3 -m circular_economy_lab verify-report coverage.json
python3 -m circular_economy_lab export-csv coverage.json --output coverage.csv
python3 -m circular_economy_lab bundle-report coverage.json --output coverage.zip
```

Use new output paths. Each input is limited to 65,536 bytes. Both JSON and text reports are limited to 5,000,000 bytes. The [verified CSV](CSV_EXPORT.md) includes the range, exact shares and reversal evidence. Keep the JSON for provenance, boundaries and interpretation. The [bundle](BUNDLES.md) preserves both inputs for replay. Verification checks internal reproducibility only. The analyst remains responsible for factor suitability and equivalent service.
