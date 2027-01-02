# Circular Economy Lab

Compare reusable and single-use packaging procurement cost and modeled greenhouse-gas emissions over a declared number of equivalent service uses. Run several reusable lifespan assumptions together to see how purchasing whole replacement containers changes the result.

This is a small, transparent accounting tool. It is not a certified life-cycle assessment, an observed emissions-factor database, a fleet-sizing model, or a universal product recommendation. The included example is entirely hypothetical.

Python 3.11 or newer is required. There are no runtime dependencies or network requests.

## Can orders share reusable containers?

Two orders need 60 services each and a third needs 180. At a lifespan of 100 uses, buying separately takes **four containers**. If washed containers can move straight to the next order, the same 300 services take **three containers**.

```sh
python3 -m circular_economy_lab order-mix examples/hypothetical-packaging.json examples/hypothetical-order-mix.json --format text
```

In this hypothetical example, separate purchases and washing cost USD 55. Sharing costs USD 45, tying single-use cost. Modeled emissions are 11 kg CO₂e for separate purchases, 9 for sharing and 15 for single-use. Sharing leaves no room for extra costs if the goal is to match single-use on both measures. The [worked example](docs/ORDER_MIX.md) explains what has to be true for containers to carry over and how to check a different mix.

## Check a range of order sizes

At which order size does buying another container put a reusable option over budget? [Demand coverage](docs/DEMAND_COVERAGE.md) counts the whole order sizes that meet the single-use cost and emissions targets between the smallest and largest values in a demand grid.

```sh
python3 -m circular_economy_lab demand-coverage examples/hypothetical-demand-packaging.json examples/hypothetical-demand-grid.json --format text
```

In the hypothetical example, each reusable container lasts four or eight uses. At four uses, **3 of 7** order sizes meet both targets. Orders of 4, 7 and 8 qualify. The fifth service requires a second container, which puts both totals above single-use. At eight uses, **6 of 7** sizes qualify. These shares count possible order sizes. Predicting how often each size occurs would require separate demand data.

## Check a supplier quote

For a fixed order, what price and embodied emissions per reusable container would meet the single-use totals? The [procurement limits report](docs/PROCUREMENT_LIMITS.md) shows both limits after washing, the margin on the supplied figures and the largest values you can enter without exceeding either limit.

```sh
python3 -m circular_economy_lab procurement-limits examples/hypothetical-packaging.json --format text
```

For the **hypothetical** order of 1,000 services, a lifespan of 25 uses allows **USD 2.50 and 1 kg CO₂e** per purchased container. A lifespan of 100 uses allows **USD 10 and 4 kg CO₂e**. The supplied USD 10 and 2 kg CO₂e meet both limits only in the second case. To meet both targets at **every listed lifespan**, a single quote must stay at or below USD 2.50 and 1 kg CO₂e per container.

## Find the minimum reusable lifespan

For a fixed order, how long must each reusable container last to match or beat single-use packaging? Version 0.8.0 solves for cost and emissions separately and together. Run the [lifespan analysis](docs/LIFESPAN_TARGETS.md) with the included hypothetical input.

```sh
python3 -m circular_economy_lab lifespan-targets examples/hypothetical-packaging.json --format text
```

For 1,000 services the model needs **50 uses per container to match emissions and 100 to match cost**. The shortest lifespan that meets both targets is 100 uses. At 99 uses the order needs 11 containers and costs USD 160. At 100 uses it needs 10 and matches the single-use cost of USD 150. These are modeled capacities including the first use. Changing demand or washing assumptions can change the answer.

## Choose a workflow

| Question | Command |
| --- | --- |
| What happens at the lifespans I supplied? | [`compare`](docs/MODEL.md) |
| What price and embodied emissions can each reusable container have? | [`procurement-limits`](docs/PROCUREMENT_LIMITS.md) |
| What lifespan meets each target at this demand? | [`lifespan-targets`](docs/LIFESPAN_TARGETS.md) |
| How do washing costs and emissions affect the result? | [`wash-sensitivity`](docs/WASH_SENSITIVITY.md) |
| How do whole-container replacements affect different order sizes? | [`demand-sensitivity`](docs/DEMAND_SENSITIVITY.md) |
| How do purchases change if washed containers can move between orders? | [`order-mix`](docs/ORDER_MIX.md) |
| How many sizes in a range meet the targets, including sizes between samples? | [`demand-coverage`](docs/DEMAND_COVERAGE.md) |
| Can I reproduce a saved JSON report from its inputs? | [`verify-report`](docs/VERIFICATION.md) |
| How do I share a report, its inputs and replay instructions? | [`bundle-report`](docs/BUNDLES.md) |
| How do I export verified quantities for analysis? | [`export-csv`](docs/CSV_EXPORT.md) |

## Run the comparison and export examples

```sh
python3 -m circular_economy_lab compare examples/hypothetical-packaging.json
python3 -m circular_economy_lab compare examples/hypothetical-packaging.json --output comparison-report.json
python3 -m circular_economy_lab compare examples/hypothetical-packaging.json --format text --output comparison-review.txt
python3 -m circular_economy_lab wash-sensitivity examples/hypothetical-packaging.json examples/hypothetical-wash-grid.json --format text --output wash-review.txt
python3 -m circular_economy_lab demand-sensitivity examples/hypothetical-demand-packaging.json examples/hypothetical-demand-grid.json --format text --output demand-review.txt
python3 -m circular_economy_lab verify-report comparison-report.json --format text --output verification-review.txt
python3 -m circular_economy_lab bundle-report comparison-report.json --output comparison-bundle.zip
python3 -m circular_economy_lab export-csv comparison-report.json --output comparison-quantities.csv
python3 -m unittest discover -s tests -v
```

The first command prints deterministic JSON. The next two save a JSON report and a plain-text review report. The fourth saves an 18-case wash sensitivity review; the fifth saves a 10-case demand review. Both sensitivity reports retain their two original inputs. The sixth verifies the saved JSON comparison and writes a readable receipt. The seventh packages it with its original inputs for replay. The eighth exports its verified quantities to CSV. Every `--output` command refuses an existing destination, including a symlink or an alias of an input. Choose another filename for subsequent reports. Inputs are never modified by the program. Reports and verification receipts default to JSON; `--format json` selects it explicitly. `bundle-report` requires `--output` and always creates a ZIP. `export-csv` always emits CSV; retain its source JSON alongside it.

To use the installed console command in a virtual environment:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
circular-economy-lab compare examples/hypothetical-packaging.json --output installed-report.json
```

Building the package uses setuptools; the installed tool uses only the Python standard library.

## What the example shows

For 1,000 equivalent services, the invented single-use factors are USD 0.15 and 0.05 kg CO₂e per container. The reusable factors are USD 10 and 2 kg CO₂e per container, plus USD 0.05 and 0.01 kg CO₂e for a wash on every service use.

| Case | Containers purchased | Modeled cost (USD) | Modeled emissions (kg CO₂e) |
| --- | ---: | ---: | ---: |
| Single-use | 1,000 | 150 | 50 |
| Reusable, 25 uses per container | 40 | 450 | 90 |
| Reusable, 100 uses per container | 10 | 150 | 30 |

These numbers illustrate sensitivity, not measured performance. The report also gives per-service quantities, reusable cost/emissions components, reusable-minus-single-use differences, and unused reusable service capacity. A negative difference means a lower modeled result at the declared demand only.

## Supply your assumptions

Copy [the example](examples/hypothetical-packaging.json), then supply comparable service definitions and factors. A reusable lifespan includes its first service use. The model assumes containers are used sequentially to their stated life, so `ceil(service_uses / lifespan)` gives minimum purchases, not the inventory needed for simultaneous demand or washing turnaround.

- Counts are JSON integers. Decimal factors are quoted, nonnegative plain decimal strings, such as `"0.05"`; no floats or scientific notation are accepted.
- All monetary factors use the same supplied currency identifier. Currency codes are recorded, not validated against an exchange-rate service; no conversion or discounting occurs.
- `system_boundary` must describe what the factors include and omit. `provenance` records `hypothetical` or `user_supplied`, a description, and up to eight citations. The tool preserves this information but cannot verify it.
- Costs and emissions for transport, return logistics, loss, storage and end-of-life are excluded unless explicitly included in your supplied factors and boundary. Avoid adding stages twice or comparing unlike boundaries.

See the [input and report contract](docs/INPUTS.md), [formulas and model limits](docs/MODEL.md), and [engineering notes](docs/ENGINEERING.md).

## Review and reproduce a report

Version 0.2.0 adds `--format text`: a readable comparison table followed by exact quantities, assumptions, units, provenance and the original input. It uses the same calculation as JSON. The table's six-place decimals are a convenient summary; the detailed exact fractions remain authoritative, including when a tiny nonzero quantity displays as zero. See the [review-report guide](docs/REPORTS.md) for the format and input recovery.

Both report formats include the tool version, original UTF-8 input text, its SHA-256 hash, and exact rational values. In JSON, the `exact` field is authoritative: `"2/3"` remains exact even when `decimal` is `"0.666667"`; text reports label the same exact and rounded values. Decimal fields round half to even to six fractional digits, so small nonzero values can appear as zero there. Input formatting and provenance are preserved; no timestamps or absolute source paths change the report between identical runs of this version.

The safe `--output` option requires an existing parent directory and a filesystem supporting hard links. It writes a complete temporary file, then publishes it only if the destination does not exist. A validation or pre-publication failure leaves no final report. Shell redirection is outside that guarantee: `> input.json` would truncate the source before this program starts.

## Improve the project

The [roadmap](docs/ROADMAP.md) prioritizes sourced, boundary-comparable scenarios and independently checkable improvements. Follow [AGENTS.md](AGENTS.md) for substantive contributions and independent review. CI is configured to test Python 3.11 and 3.13 on Linux, plus Python 3.13 on macOS, including an installed-command check outside the checkout.

The development workflow uses Codex and requires an actual Claude CLI cross-check before publication. Independent review and passing tests do not establish that supplied factors are observed, scientifically comparable, or certified.

Code is [MIT licensed](LICENSE). Example factors are invented and carry no certification claim.
