# When can orders share containers?

A buyer has three orders. Two require 60 uses each and the third requires 180.
Can the buyer meet the single-use cost and greenhouse gas targets by moving
washed containers from one order to the next?

Run this hypothetical example from the repository root with Python 3.11 or later.

```sh
python3 -m circular_economy_lab order-mix examples/hypothetical-packaging.json \
  examples/hypothetical-order-mix.json --format text
```

## Read the result

All five rows cover the same **300 equivalent services**. The
[packaging input](../examples/hypothetical-packaging.json) supplies the
lifespans, factors, currency and boundary. Its original comparison for
1,000 services appears separately for reference. Only the
[order mix](../examples/hypothetical-order-mix.json) sets the new demand.
Both files contain invented assumptions.

| Purchase rule | Uses per container | Containers | Cost (USD) | Modeled emissions (kg CO₂e) | Meets both targets |
| --- | ---: | ---: | ---: | ---: | --- |
| Single-use | 1 | 300 | 45 | 15 | Baseline |
| Separate | 25 | 14 | 155 | 31 | No |
| Pooled | 25 | 12 | 135 | 27 | No |
| Separate | 100 | 4 | 55 | 11 | No |
| Pooled | 100 | 3 | 45 | 9 | Yes |

At 100 uses per container, each 60-use order needs one container and
the 180-use order needs two. Buying four leaves 100 uses of unused
capacity across the three orders. If each order can draw on what remains
from the last, three containers cover all 300 uses.

Each reusable costs USD 10 and accounts for 2 kg CO₂e before washing.
Both plans charge all 300 washes, adding USD 15 and 3 kg CO₂e. Sharing
therefore makes a difference of **USD 10 and 2 kg CO₂e** compared with
buying separately. At 25 uses, sharing avoids two purchases but leaves
both totals above single-use.

The comparison matters when deciding how much a pool could cost to operate.
At 100 uses, an additional USD 10 for the entire pool would bring its cost
up to the separate plan's USD 55. Even one extra cent would put it over
the single-use target of USD 45. These are different benchmarks.
The example excludes extra transport, labor for transfers, return logistics,
loss, storage and disposal. The tool does not estimate these amounts.

## Set the order counts

Copy the order mix file. Each row supplies a whole number of equivalent
services per order and a whole number of orders at that size.

```json
{
  "schema_version": 1,
  "order_sizes": [
    {"service_uses": 60, "orders": 2},
    {"service_uses": 180, "orders": 1}
  ],
  "provenance": {
    "kind": "hypothetical",
    "description": "Three invented orders with equivalent service requirements.",
    "sources": []
  }
}
```

- Use 1–32 distinct sizes in the order you want them displayed. Combine
  repeated sizes into one count. The row order does not define a schedule.
- Each size and count must be a positive JSON integer. The sum of size
  times count cannot exceed 1,000,000,000 services. The number of sizes
  times the number of base lifespans cannot exceed 256.
- Each UTF-8 input is limited to 65,536 bytes. Unknown and duplicate fields
  are rejected. Use the [base provenance rules](INPUTS.md) for both inputs.
  A `user_supplied` label records whose assumptions these are. The program
  cannot independently verify them.

Use [demand sensitivity](DEMAND_SENSITIVITY.md) for alternative order
sizes and [demand coverage](DEMAND_COVERAGE.md) for a range. Here every
order contributes to one fixed total. No probability or trend is inferred.

## Check the arithmetic

For size `n` repeated `r` times and life `L`, the number of services is
`N = sum(r × n)` across rows. Separate orders each start empty. Round up
**before** multiplying by the number of orders.

```text
Separate purchases = sum(r × ceil(n / L))
Pooled purchases   = ceil(N / L)
Unused capacity    = purchases × L − N
```

For example, two separate 40-use orders at life 100 require two containers.
The separate plan leaves 120 uses unused across two containers. The pooled plan leaves 20 on one container. Rounding 80 uses just once would silently assume sharing. The
[cost and emissions equations](MODEL.md) charge for every purchase
and one wash per service, including the final service. Divide totals by
`N` for per-service values. Unused capacity receives no credit.

Pooling assumes the orders can run sequentially with interchangeable
containers available immediately after washing. Both rules start with
empty inventory and hold the factors constant. This comparison cannot
establish peak stock needs, sanitation feasibility, turnaround time,
return rates or the environmental impact of moving containers.

## Reproduce and share

Use fresh output paths. The following commands preserve the report,
verify the calculations and create two portable files.

```sh
python3 -m circular_economy_lab order-mix examples/hypothetical-packaging.json \
  examples/hypothetical-order-mix.json --output mix.json
python3 -m circular_economy_lab verify-report mix.json --format text
python3 -m circular_economy_lab export-csv mix.json --output mix.csv
python3 -m circular_economy_lab bundle-report mix.json --output mix.zip
```

In the `order_mix` JSON, `grid` records the counts and totals. The
top-level `single_use` covers the mix. The original comparison stays in
`base`. Each lifespan in `cases` includes the separate `purchase_counts`
by size and the totals for `separate` and `pooled`. Each plan subtracts
single-use at the same volume. `meets_both` includes ties and compares
exact totals. The `separate_minus_pooled` fields use the direction in
their name. A positive number means the separate plan requires more.
Use `exact` for calculations. Six-place displays can hide small differences.

The [numeric CSV](CSV_EXPORT.md#order-mix-rows) keeps all 118 rows of
this example. Keep the JSON alongside it for the boundary and assumptions.
The [bundle](BUNDLES.md) preserves the source bytes from `base.input`
and `grid_input` as `inputs/base.json` and `inputs/grid.json` with hashes
and a replay command. Review the contents before sharing confidential
order data. Neither file is anonymized by bundling.
