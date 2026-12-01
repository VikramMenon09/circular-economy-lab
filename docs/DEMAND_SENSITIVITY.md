# Compare independent service volumes

`demand-sensitivity` evaluates declared total service counts at every reusable lifespan in a base input. Researchers and procurement analysts can inspect whole-container replacement boundaries while retaining the original case. Each row compares the same number of services for reusable and single-use packaging.

```sh
python3 -m circular_economy_lab demand-sensitivity \
  examples/hypothetical-demand-packaging.json examples/hypothetical-demand-grid.json \
  --output demand-report.json
python3 -m circular_economy_lab demand-sensitivity \
  examples/hypothetical-demand-packaging.json examples/hypothetical-demand-grid.json \
  --format text --output demand-review.txt
```

The installed `circular-economy-lab` command accepts the same arguments. JSON is the default; text gives a totals table, exact case details, and both complete sources. `--output` refuses existing paths and input aliases. Each source is read once and remains unchanged.

## A worked replacement boundary

Both new examples are entirely **hypothetical**. Reusable acquisition costs USD 2 per container and single-use acquisition costs USD 0.6. Invented embodied emissions are 1 and 0.3 kg CO2e per container respectively. Washing is explicitly zero to isolate replacement arithmetic; this does not describe an observed washing process. Lifespans are 4 and 8 total uses, and demands are 3, 4, 5, 8 and 9 services.

For lifespan 4, the report includes:

| Service uses | Reusable containers | Unused capacity | Single-use cost (USD) | Reusable cost (USD) | Reusable minus single-use (USD) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 1 | 1 | 1.8 | 2 | +0.2 |
| 4 | 1 | 0 | 2.4 | 2 | −0.4 |
| 5 | 2 | 3 | 3 | 4 | +1 |
| 8 | 2 | 0 | 4.8 | 4 | −0.8 |
| 9 | 3 | 3 | 5.4 | 6 | +0.6 |

At four uses the reusable total is lower; at five a second container is charged in full and the total is higher. Modeled emissions similarly change from 1 versus 1.2 kg CO2e at four services to 2 versus 1.5 kg CO2e at five. These selected points do not establish a persistent break-even threshold. The tool does not interpolate, find a first crossover or rank products globally.

## Separate input and interpretation

The base schema is unchanged. The demand grid is a second regular UTF-8 JSON file, at most 65,536 bytes, containing exactly `schema_version`, `service_uses` and `provenance`; see [the complete example](../examples/hypothetical-demand-grid.json).

- `schema_version` must be integer 1. Unknown and duplicate fields are rejected.
- `service_uses` contains 1–32 distinct JSON integers, each from 1 to 1,000,000,000. Booleans, strings, floats, zero and negative counts are rejected. Declared order is preserved and need not be increasing.
- The demand count times the number of base lifespans must be at most 256, checked before any model call.
- Provenance uses the [existing limits](INPUTS.md): kind `hypothetical` or `user_supplied`, a nonblank description up to 2,000 characters, and up to eight citation strings of 500 characters each. Demand provenance is separate from factor provenance; the tool does not verify either or fetch citations.

Demand is the outer axis and lifespan the inner axis. Each combination uses the unchanged [model equations](MODEL.md) with the new demand, including its single-use total, wash charges, purchases, unused capacity and per-service denominator. Factors, currency, lifespan assumptions and boundaries stay fixed. The analyst must justify factor suitability and equivalent services at every volume.

Cases are **independent alternatives**, not forecast periods or cumulative purchases. Each starts with no purchased containers; no inventory or unused capacity carries between cases. Do not add the cases' purchases or emissions as though they were consecutive periods. There are no bulk discounts, scale effects, operating fleets or time dynamics. The washing grid remains a separate command, not a combined demand/washing cross-product.

## Report contract and source recovery

The report has `report_type: "demand_sensitivity"`, its own `report_schema_version: 1`, and the tool version. `base` retains the complete original comparison, including its original demand, source text/hash and provenance. `grid_input` stores the demand source's `sha256`, `encoding` and `original_json`; `grid_provenance` preserves its separate evidence. `grid` lists both axes, `case_count` and `combination_order`.

Each flattened `cases` entry has a sequential `case_id`, `service_uses`, its same-demand `single_use` results, and the existing reusable-case fields: lifespan, purchases, unused capacity, totals, per-service quantities, components and `difference_reusable_minus_single_use`. Differences compare options at the **same demand**; totals at different demands are not subtracted from each other or from the original base case.

Exact integer/fraction strings are authoritative. Six-place decimal strings use half-even rounding and can show zero for a nonzero exact difference. Identical source bytes produce identical output for this tool version; no timestamps or absolute paths are added. Recover the sources from a saved JSON report:

```python
import hashlib
import json
from pathlib import Path

report = json.loads(Path("demand-report.json").read_bytes())
for filename, source in (
    ("recovered-base.json", report["base"]["input"]),
    ("recovered-demand-grid.json", report["grid_input"]),
):
    raw = source["original_json"].encode("utf-8")
    if hashlib.sha256(raw).hexdigest() != source["sha256"]:
        raise ValueError("Source hash mismatch")
    with open(filename, "xb") as output:
        output.write(raw)
```

Exclusive `xb` refuses existing files. Re-run `demand-sensitivity recovered-base.json recovered-demand-grid.json` with the same tool version to reproduce JSON bytes. Hashes identify source bytes; they do not authenticate input claims.

Text reports display same-demand totals and all sixteen exact cost/emissions quantities per case with units, denominators and container/capacity counts. `Bought` in the table means reusable containers. The later base section uses the **original base demand**, which may be absent from the grid. Its source literal follows the decode instruction in the `ORIGINAL INPUT` subsection; the final line of the complete report contains the **demand grid** literal instead. Decode each JSON string, encode as UTF-8 and verify the corresponding hash. Metadata uses the [reversible plain-text convention](REPORTS.md), not a spreadsheet format.

Both demand formats are capped at 5,000,000 encoded bytes before file publication. The existing atomic, new-only output path and private permissions apply. Sharing a report shares both complete inputs. Stdout is a stream; use `--output` for the no-overwrite guarantee rather than shell redirection.
