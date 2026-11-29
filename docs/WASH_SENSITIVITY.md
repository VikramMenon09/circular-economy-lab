# Washing sensitivity without replacing the base scenario

Version 0.3.0 adds `wash-sensitivity`: evaluate a finite cross-product of wash-cost factors, wash-emissions factors, and the lifespans already declared in a packaging input. Every other assumption stays fixed. This is deterministic comparative accounting, not a probability distribution, a confidence interval, causal evidence, or a search for a universally preferable product.

## Run and review

```sh
python3 -m circular_economy_lab wash-sensitivity examples/hypothetical-packaging.json examples/hypothetical-wash-grid.json
python3 -m circular_economy_lab wash-sensitivity examples/hypothetical-packaging.json examples/hypothetical-wash-grid.json --format text --output wash-review.txt
```

The installed `circular-economy-lab` command accepts the same arguments. JSON is the default; `--format json` selects it explicitly. Both formats preserve the base input and grid input separately, with their original UTF-8 text and SHA-256 hashes. No source file is edited. `--output` uses the existing exclusive publication contract: an existing file, directory, symlink, or alias of either input is never replaced. Input files are each read once as bounded snapshots. No citations are fetched and no network access is needed.

## Declare the grid

The base input keeps the existing schema. The separate grid is a UTF-8 JSON object with exactly these fields:

```json
{
  "schema_version": 1,
  "wash_cost_per_use": ["0.02", "0.05", "0.10"],
  "wash_kg_co2e_per_use": ["0.005", "0.01", "0.02"],
  "provenance": {
    "kind": "hypothetical",
    "description": "Invented factors for a sensitivity illustration, not observations.",
    "sources": []
  }
}
```

Wash cost uses the base scenario's currency per service use. Wash emissions use kg CO2e per service use. The base model charges one wash for each reusable service, including its final service. Both factors replace the base wash values rather than being added to them. The analyst must justify compatible boundaries, currency basis, functional service and physical feasibility for every combination. For example, independently crossing cost and emissions factors does not establish that all combinations correspond to available washing processes.

Each axis has 1–8 values. Values follow the base input's quoted, nonnegative plain-decimal contract: at most 12 fractional places and at most 1,000,000,000,000. Numeric aliases such as `"0"` and `"0.0"` are duplicates and are rejected within one axis. Zero is allowed; floats, booleans, exponents, negative values, unknown fields, and duplicate JSON keys are rejected. Each input is at most 65,536 bytes.

`provenance` has the same shape and bounds as the base input: `kind` is `hypothetical` or `user_supplied`, a nonblank description of at most 2,000 characters, and at most eight nonblank source citations of at most 500 characters each. Text cannot contain unsupported controls or unpaired Unicode surrogates. Provenance is an analyst declaration, not validation by the tool. Grid factors have their own provenance; the base input's evidence does not automatically support them.

The full product `cost values × emissions values × lifespans` must contain at most **256 cases**, checked before calculating comparisons. Each format is limited to **5,000,000 encoded bytes** before publication. No case is silently dropped or sampled. Supplied ordering is preserved: cost is the outer loop, emissions the next, and lifespan the inner loop. Case IDs are one-based ordinals in that order. Reordering an axis changes the order of evidence, not the accounting for a given tuple.

## Independently worked example

The supplied grid and base example are entirely hypothetical. The base has 1,000 service uses, reusable acquisition cost 10 and embodied emissions 2 per container, and lifespans of 25 and 100. Single-use totals are 150 and 50 kg CO2e. The original wash factors are 0.05 and 0.01 kg CO2e per service.

For the grid pair 0.02 and 0.005:

| Lifespan | Containers | Total cost | Total kg CO2e | Cost minus single-use | kg CO2e minus single-use | Cost change from base, same lifespan | kg CO2e change from base, same lifespan |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 25 | 40 | 420 | 85 | +270 | +35 | −30 | −5 |
| 100 | 10 | 120 | 25 | −30 | −25 | −30 | −5 |

The wash-cost change is `1,000 × (0.02 − 0.05) = −30`; the wash-emissions change is `1,000 × (0.005 − 0.01) = −5`. These changes are identical across lifespans because acquisition and embodied factors are held fixed for each same-lifespan comparison. The grid pair matching the original wash factors reproduces the base reusable results exactly. A base pair absent from the grid is still retained in the separate base report; it is not silently inserted into the grid.

These are point comparisons at the declared service count. Container replenishment can reverse an advantage at another service count. There is no persistent crossover threshold, fleet sizing, inferred loss/return behavior, certification, or claim covering other environmental impacts. All [existing model limits](MODEL.md) continue to apply.

## Reports and programmatic use

`build_wash_report(base_raw, grid_raw)` accepts two byte strings, validates both inputs, and returns the report. `encode_wash_report(report)` emits deterministic ASCII JSON; `encode_wash_text_report(report)` in `wash_text.py` emits its plain-text view. Both encoders are for reports constructed by the builder, not parsers for arbitrary untrusted report objects. Report schema version 1 is identified by `report_type: "wash_sensitivity"`; it is separate from the existing `compare` report contract.

The report contains the unchanged `base` comparison report; `grid_input` with original grid text/hash; `grid_provenance`; `grid` axes with explicit quantities/units, lifespan order and case count; explanatory notes; and ordered `cases`. Each case records its two washing factors, lifespan, whole-container count, unused capacity, totals, components, and two distinct difference groups:

- `difference_reusable_minus_single_use`: grid reusable result minus the fixed single-use result.
- `difference_from_base_same_lifespan`: grid reusable result minus the original reusable result at that same lifespan.

Both groups include total cost, total emissions, cost per service and emissions per service. Negative means lower modeled quantities at this point, not automatically preferable. Exact integer/fraction strings are authoritative. Six-place half-even decimal strings are a display convenience and can round tiny nonzero changes to zero.

The text format shows the grid table, exact detail for every case, separate grid provenance, and the full unchanged base review report. The base report contains its original input as the single JSON-literal line three lines after `ORIGINAL INPUT - ONE ESCAPED JSON STRING (UNWRAPPED)`. The last line of the complete wash report is the original grid as a JSON string. Decode each string and encode it as UTF-8 to recover the exact source bytes; verify the corresponding SHA-256. Metadata uses the same literal escaping as the [review-report guide](REPORTS.md), not a spreadsheet sanitization promise. Identical inputs and tool version give identical bytes; filenames and run timestamps are not inserted.
