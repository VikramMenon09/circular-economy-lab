# Export verified report quantities to CSV

`export-csv` provides a numeric companion for comparison, washing-sensitivity and demand-sensitivity JSON reports. Version 0.8.0 adds [lifespan targets](LIFESPAN_TARGETS.md). Version 0.9.0 adds [procurement limits](PROCUREMENT_LIMITS.md). Version 0.10.0 adds [demand coverage](DEMAND_COVERAGE.md). Version 0.11.0 adds [order mixes](ORDER_MIX.md). The exporter verifies the entire saved report against its embedded original inputs before producing any rows. Researchers and procurement teams can compare the quantities in a table without manually extracting nested JSON.

**Retain the original JSON with the CSV.** The CSV deliberately omits names, boundary descriptions, citations, provenance prose, source text and model notes. Those are necessary to interpret the quantities. CSV is not a standalone research report or a substitute for a [reproduction bundle](BUNDLES.md).

```sh
python3 -m circular_economy_lab compare examples/hypothetical-packaging.json --output comparison-report.json
python3 -m circular_economy_lab export-csv comparison-report.json --output comparison-quantities.csv

python3 -m circular_economy_lab wash-sensitivity examples/hypothetical-packaging.json examples/hypothetical-wash-grid.json --output wash-report.json
python3 -m circular_economy_lab export-csv wash-report.json --output wash-quantities.csv

python3 -m circular_economy_lab demand-sensitivity examples/hypothetical-demand-packaging.json examples/hypothetical-demand-grid.json --output demand-report.json
python3 -m circular_economy_lab export-csv demand-report.json --output demand-quantities.csv

python3 -m circular_economy_lab lifespan-targets examples/hypothetical-packaging.json --output targets.json
python3 -m circular_economy_lab export-csv targets.json --output targets.csv

python3 -m circular_economy_lab procurement-limits examples/hypothetical-packaging.json --output limits.json
python3 -m circular_economy_lab export-csv limits.json --output limits.csv
```

The installed `circular-economy-lab export-csv` command accepts the same arguments. Omit `--output` to print CSV to stdout. This command always emits CSV and has no `--format` option. Its input must be a saved calculation report, not a base-input file, text view, verification receipt or ZIP.

## Schema 1

There are exactly seventeen columns, in this order:

```text
csv_schema_version,report_type,producer_version,exporter_version,scope,case_id,service_uses,lifespan_service_uses,metric,value_exact,value_decimal,unit,report_sha256,base_input_sha256,grid_input_sha256,base_provenance_kind,grid_provenance_kind
```

| Column | Meaning |
| --- | --- |
| `csv_schema_version` | `1`; this is a separate CSV schema, not the JSON report schema. |
| `report_type` | `comparison`, `wash_sensitivity`, `demand_sensitivity`, `lifespan_targets`, `procurement_limits`, `demand_coverage` or `order_mix`. |
| `producer_version`, `exporter_version` | Declared report producer and current exporter, with a literal `v` prefix, such as `v0.7.0`. |
| `scope` | `base_single_use`, `base_reusable`, `wash_case`, `demand_case`, `lifespan_target`, `lifespan_boundary`, `procurement_limit`, `procurement_all_lifespans`, `demand_range`, `demand_coverage`, `demand_reversal` or the [order mix scopes](#order-mix-rows). |
| `case_id` | `0` for base single-use and the all-lifespans procurement summary; one-based declared lifespan position for base reusable and procurement limits; the original stored case ID for sensitivity rows. Target, boundary, coverage and order mix IDs are described below. IDs are local to a scope and report. |
| `service_uses` | Base demand for base, wash, procurement and lifespan rows, or the actual order size for a demand case or reversal. Order mix rows carry the mix total except for `mix_order_size`, which carries the services per order. Range and coverage rows leave this field blank. |
| `lifespan_service_uses` | The row's reusable lifespan, blank for base single-use, range, lifespan target, order mix summary, mix single-use and procurement summary rows. A demand case's matching single-use rows retain its lifespan context. |
| `metric` | A fixed label from the groups below, never a supplied case name. |
| `value_exact` | Literal `exact:` followed by the canonical integer or rational, such as `exact:-2/3`. Strip the prefix before parsing it as a fraction. |
| `value_decimal` | The report's signed six-place, half-even rounded decimal token; integer counts use six zero decimal places. No float recalculation. |
| `unit` | Validated currency identifier or model-generated unit, including `containers` and `service uses` for counts. |
| `report_sha256`, `base_input_sha256`, `grid_input_sha256` | Literal `sha256:` followed by a lowercase hex digest of the exact saved report or original embedded input bytes. The grid value is blank for comparison, lifespan targets and procurement limits. |
| `base_provenance_kind`, `grid_provenance_kind` | The validated `hypothetical` or `user_supplied` declaration. The grid value is blank for comparison, lifespan targets and procurement limits. Neither label establishes scientific validity. |

In a sensitivity report, base rows also carry the parent report's grid hash and provenance kind for context; those original base quantities do not depend on the grid.

The combination of report hash, scope, case ID, service count and metric identifies a row. Reformatting otherwise valid outer JSON changes the report hash and CSV, while unchanged embedded input bytes keep their source hashes.

Rows appear in this order:

1. Original base single-use: `single_use.containers_purchased`, then `single_use.cost`, `single_use.emissions`, `single_use.cost_per_service`, `single_use.emissions_per_service`.
2. Original base reusable, in declared lifespan order: `reusable.containers_purchased`, `reusable.unused_service_capacity`; the same four quantity suffixes under `reusable.`; `components.acquisition_cost`, `components.washing_cost`, `components.embodied_emissions`, `components.washing_emissions`; then the four quantity suffixes under `difference_reusable_minus_single_use.`.
3. Sensitivity cases, in original case order. A wash case begins with `wash_cost_per_use` and `wash_kg_co2e_per_use`, includes the fourteen reusable rows above, and ends with the four quantity suffixes under `difference_from_base_same_lifespan.`. A demand case includes five matching single-use rows followed by fourteen reusable rows.
4. A lifespan report instead follows the base with target summaries and then boundary cases. The `lifespan_target` IDs 1, 2 and 3 correspond to `cost`, `emissions` and `both`. Each has an `.attainable` indicator with value 1 or 0. Only an attainable target has a `.minimum_lifespan` row in `service uses/container`. For example, `cost.attainable` of 0 means there is no `cost.minimum_lifespan` row. No zero-use lifespan is invented. The `lifespan_boundary` IDs start at 1 in ascending lifespan order, with the fourteen reusable metrics for each case.
5. A procurement report follows the base with one `procurement_limit` group per lifespan in input order. Each starts with `reusable.containers_purchased`. For each of `cost` and `emissions` it includes `.supplied`, `.allowance`, `.attainable`, `.ceiling`, `.input_limit`, `.headroom` and `.meets_target`. A negative allowance sets `.attainable` to 0 and omits the two limit rows for that metric. Zero is a real limit. The final `meets_both` indicator checks the supplied factors.
6. The final `procurement_all_lifespans` group checks one quote against every listed lifespan. It includes `reusable.max_containers_purchased`, each metric's `.attainable`, `.ceiling`, `.input_limit` and `.meets_target`, then `meets_both`. The same omission rule applies to infeasible limits. The example gives 33 base rows, 32 individual procurement rows and 10 summary rows.

For procurement, the allowance covers the entire order. The supplied factor, ceiling, input limit and signed headroom are per purchased container. A negative headroom means the supplied factor exceeds the budget. The CSV represents the floored input limit as an exact fraction. Use the original JSON's `input_limit` string when entering a value because the CSV's six-place rounded display may exceed the ceiling.

Every report includes its original base exactly once, even when its demand or washing assumptions are absent from the varied grid. With L base lifespans, there are `5 + 14L` base rows, plus twenty rows per wash case or nineteen per demand case. The comparison, wash and demand examples produce 33, 393 and 223 rows respectively, excluding the header. The lifespan example produces 95 rows comprising 33 base rows, six target rows and 56 boundary rows.

Treat plans and lifespans as alternatives. Summing totals with components or per-service values would count quantities twice. Reusable differences subtract single-use at the same demand. Washing sensitivity also subtracts the base reusable case at that lifespan. The order mix comparison subtracts the pooled plan from separate orders.

## Order mix rows

After the original base rows, the [three-order example](ORDER_MIX.md)
uses case ID 0 for `order_mix` (total orders and total services) and
`mix_single_use` (the five single-use rows for the mix). Both scopes
leave lifespan blank. For each one-based lifespan position, the exporter
then writes these groups in order.

| Scope | Meaning of `service_uses` | Measures |
| --- | --- | --- |
| `mix_order_size` | Services per order | Order count, containers per order and total separate purchases at that size |
| `mix_separate` | Total services | Fourteen reusable rows and `meets_both` (1 for yes, 0 for no) |
| `mix_pooled` | Total services | The same fifteen measures assuming immediate transfer between orders |
| `mix_separate_minus_pooled` | Total services | Separate purchases, cost and emissions minus the corresponding pooled totals |

Keep the size in your grouping key for `mix_order_size`. For the example,
33 base rows plus 7 summary and single-use rows and 39 rows per lifespan
give 118 data rows. An order mix uses the grid columns for the second
file's identity and provenance.

## Demand coverage rows

After the base rows, `demand_range` with case ID 0 records `lower_service_uses`, `upper_service_uses` and `order_size_count`. Each `demand_coverage` group uses the one-based position of its lifespan in the base list. For each of `cost`, `emissions` and `both` it gives the matching count, exact share and a `has_reversal` indicator. This indicator is 1 if a later size misses after a match. The `first_match`, `first_miss_after_match` and `last_match` rows appear only when their values exist. Zero matches and zero reversals are distinct.

A joint reversal adds two `demand_reversal` groups for that same case ID. Distinguish the adjacent orders by `service_uses`. Each group gives purchases and signed reusable-minus-single-use cost and emissions differences. The [hypothetical range](DEMAND_COVERAGE.md) produces 75 rows including the base and excluding the header.

## Exact values and spreadsheet import

The output is ASCII-compatible UTF-8 without a BOM, comma separated, with every cell quoted and CRLF record endings. Identical verified report bytes produce identical CSV bytes with the same exporter version. The format uses Python's [standard CSV writer](https://docs.python.org/3/library/csv.html).

The `exact:`, `sha256:` and `v` prefixes preserve literal identity instead of inviting spreadsheet fraction, date or numeric inference. Import the exact-value, hash and version columns as text. `value_decimal` is convenient for plotting, but spreadsheet import settings and numeric precision still matter. A small nonzero exact value can round to `0.000000`, and large values can exceed spreadsheet precision. Use the exact string for reproducible arithmetic:

```python
import csv
from fractions import Fraction

with open("comparison-quantities.csv", encoding="utf-8", newline="") as source:
    for row in csv.DictReader(source):
        token = row["value_exact"]
        if not token.startswith("exact:"):
            raise ValueError("Expected a schema-1 exact token")
        exact_value = Fraction(token[len("exact:"):])
        # Use exact_value with the row's metric, unit and scenario context.
```

[OWASP's CSV injection guidance](https://community.owasp.org/attacks/CSV_Injection) explains why quoting arbitrary text does not make it safe for every spreadsheet. This exporter excludes free-form supplied text entirely. It emits fixed labels, verified numeric tokens, prefixed identities, allowlisted provenance kinds and strictly validated currency identifiers. Negative decimal tokens contain only a sign, digits and a decimal point. This is a narrow numeric export contract, not a general sanitizer for other CSV files or a guarantee about every spreadsheet's import behavior. Do not append untrusted report names or citation text and assume this contract still applies.

## Verification, bounds and failures

The exporter supports all seven [verified report kinds and versions](VERIFICATION.md). Complete [report verification](VERIFICATION.md) rejects altered quantities, units, counts, order, hashes or metadata. It establishes internal reproducibility, not source authenticity, empirical truth or who produced the report. The exporter uses verified values and does not fetch data or introduce new factors.

The input report and encoded CSV each have an inclusive 5,000,000-byte cap. Input and case-count limits also apply during reconstruction. Output is computed and checked completely before publication. Valid input can still fail if its CSV exceeds the output cap; no partial file is saved.

`--output` requires a new path with an existing parent directory. Existing files, symlinks, aliases of the source and competing destinations are never replaced. Invalid input or ordinary failed publication exits with status 1 and a concise stderr message; argument errors use status 2. Successful output uses status 0. Stdout is a normal stream, and shell redirection can truncate a destination before the program starts; use `--output` for the exclusive-publication guarantee.

Python callers can use `csv_export.export_report_csv(raw: bytes) -> bytes`; invalid input or an oversized export raises `InputError`. The API verifies the same immutable byte snapshot from which it extracts values. `CSV_COLUMNS` declares the column order and `MAX_CSV_BYTES` declares the cap. Original files are not modified.
