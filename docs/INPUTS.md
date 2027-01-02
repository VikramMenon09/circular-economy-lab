# Input and report contract

The input is one regular UTF-8 JSON file, without a byte-order mark, at most 65,536 bytes. Every field in [the example](../examples/hypothetical-packaging.json) is required. Unknown fields and duplicate JSON keys at any level are rejected instead of silently discarded.

| Field | Accepted values |
| --- | --- |
| `schema_version` | Integer 1; a boolean is not an integer here |
| `name` | Nonblank text, at most 120 characters |
| `currency` | One 3–12 character uppercase identifier: first character A–Z, remaining characters A–Z, digits or underscore; no registry validation or conversion |
| `service_uses` | Integer 1 through 1,000,000,000 |
| `lifespans` | 1–32 distinct integers, each 1 through 1,000,000,000; order is preserved |
| All six factors | Nonnegative plain decimal strings, at most 12 fractional digits and value at most 1,000,000,000,000 |
| `system_boundary` | Nonblank text, at most 2,000 characters |
| `provenance.kind` | `hypothetical` or `user_supplied` |
| `provenance.description` | Nonblank text, at most 2,000 characters |
| `provenance.sources` | A list of 0–8 nonblank citation strings, at most 500 characters each |

Factor strings may be `"0"`, `"0.05"` or `"10.000"`. A leading plus/minus sign, leading zeros such as `"01"`, surrounding whitespace, scientific notation, bare JSON floats, NaN and Infinity are rejected. Metadata rejects unpaired Unicode surrogates and control characters other than newline and tab. There are no implicit units, defaults or missing-value substitutions.

The model applies every listed lifespan to the same remaining assumptions. It does not fetch citations, verify a supplier claim, infer washing energy, convert currencies, or add a dynamic return-rate model.

## JSON report schema version 1

The report contains the input name, service count, currency, declared boundary and provenance; tool/version information; original UTF-8 input JSON and SHA-256; a numeric-format explanation; model interpretation notes; single-use results; and the reusable sensitivity list in declared order.

Each modeled cost or emissions quantity has `exact`, `decimal` and `unit`. Counts are integers. Exact fractions are strings such as `"67/70"`, so consumers should not parse them as floating-point numbers if exactness matters. Python's `Fraction(value["exact"])` recovers the exact quantity. JSON does not contain NaN or Infinity.

The original input can be reconstructed as `report["input"]["original_json"].encode("utf-8")`; hashing those bytes with SHA-256 must match `report["input"]["sha256"]`. A different whitespace layout creates a different input hash even if modeled totals match. Reports contain no generation timestamp or absolute source path. Byte-identical input produces byte-identical output for this tool version.

## Command behavior

`circular-economy-lab compare INPUT` prints the complete JSON report to stdout. `--format json` selects the same bytes explicitly. `--format text` selects the [plain-text review report](REPORTS.md), using the same modeled quantities, source hash and original input. The JSON schema and calculation are unchanged.

`--output NEW.json` or `--format text --output NEW.txt` saves the selected format as a new file, with no stdout report. The parent directory must exist. Format is selected by the flag, not inferred from the filename. Existing files, directories and symlinks are rejected, including hard-link or symbolic-link aliases of the input. There is no overwrite flag.

Saved reports default to private owner-only permissions: POSIX mode 0600, subject to a stricter process umask. The tool does not automatically grant group or other access. Original inputs are embedded in reports, so sharing a report also shares those inputs.

Successful comparisons return exit status 0. Input or filesystem errors return 1 with a concise message on stderr. Argument syntax errors use argparse's exit status 2. Validation completes before any output staging begins. The program never opens the input for writing.

## Procurement limits use the base input alone

`procurement-limits BASE` uses the order's declared lifespans and wash factors. The [report](PROCUREMENT_LIMITS.md) gives the largest acceptable decimal inputs for reusable `acquisition_cost` and `embodied_kg_co2e` at each lifespan and across all listed lifespans. A missing limit means washing alone exceeds the corresponding total. The command leaves the input unchanged.

## Lifespan targets use the base input alone

`lifespan-targets BASE` accepts the same scenario. The declared sample lifespans stay in the original comparison. The [target calculation](LIFESPAN_TARGETS.md) derives the minimum across all whole lifespans from 1 through the fixed service count.

## Washing sensitivity uses a separate input

The `wash-sensitivity` command accepts this base input plus a separate bounded grid. It does not add optional fields to the base schema or change `compare` behavior. See [the grid schema, reports and recovery contract](WASH_SENSITIVITY.md).

## Demand sensitivity uses a separate input

`demand-sensitivity BASE GRID` accepts a separate ordered list of independent service counts and demand provenance. It evaluates each count against every base lifespan with a same-demand single-use comparator. The base schema and calculation stay unchanged. See [the demand bounds, examples and recovery contract](DEMAND_SENSITIVITY.md).

`demand-coverage BASE GRID` uses the same two inputs. It counts all whole service totals within the grid's inclusive bounds. Only the extremes set the interval. See [demand coverage](DEMAND_COVERAGE.md) for the two-file example and treatment of missing boundaries.

## Repeated orders

`order-mix BASE MIX` combines order sizes and repeat counts into one total. The [order mix schema and example](ORDER_MIX.md#set-the-order-counts) explain the separate file, validation limits and provenance. The command compares fresh purchases for each order with sequential use across orders.
