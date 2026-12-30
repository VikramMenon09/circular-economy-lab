# Reproduce a report from a portable bundle

Version 0.6.0 adds `bundle-report`: verify a saved JSON calculation report and package its original inputs for another researcher to inspect, rerun or edit. It accepts comparison, washing-sensitivity and demand-sensitivity reports from the explicitly supported versions 0.4.0, 0.5.0, 0.6.0, 0.7.0, 0.8.0, 0.9.0 and 0.10.0. [Lifespan targets](LIFESPAN_TARGETS.md) support 0.8.0 through 0.10.0. [Procurement limits](PROCUREMENT_LIMITS.md) support 0.9.0 and 0.10.0. [Demand coverage](DEMAND_COVERAGE.md) requires 0.10.0.

The command first performs the complete [offline verification](VERIFICATION.md). Changed results, source hashes, units, notes, types or unsupported producer versions fail before an archive is constructed. Success establishes internal reproducibility; it does not authenticate the report or establish that its factors are measured or scientifically comparable.

## Make and replay a bundle

With the package installed in an activated virtual environment as described in the README, run these commands from the checkout. Use new output names if they already exist:

```sh
circular-economy-lab compare examples/hypothetical-packaging.json --output comparison-report.json
circular-economy-lab bundle-report comparison-report.json --output comparison-bundle.zip
python -m zipfile -e comparison-bundle.zip comparison-replay
cd comparison-replay
circular-economy-lab compare inputs/base.json --output replayed-report.json
circular-economy-lab verify-report replayed-report.json --format text
```

Extract into a **fresh directory**. The extraction command is Python's standard ZIP utility, separate from this tool's exclusive output publisher; it can replace files in an existing extraction directory. Inspect `README.txt` and `manifest.json` after extraction. Use the replay command listed in the bundle. Other report types have these replay commands.

```sh
circular-economy-lab lifespan-targets inputs/base.json --output replayed-report.json
circular-economy-lab procurement-limits inputs/base.json --output replayed-report.json
circular-economy-lab wash-sensitivity inputs/base.json inputs/grid.json --output replayed-report.json
circular-economy-lab demand-sensitivity inputs/base.json inputs/grid.json --output replayed-report.json
circular-economy-lab demand-coverage inputs/base.json inputs/grid.json --output replayed-report.json
```

Choose the command for that bundle's report type. Commands in the guide and manifest are information for the user; bundling never executes them. They use fixed filenames and a fixed operation selected from the verified report type. Scenario names, citations and other source text never become paths or executable arguments.

Replaying uses the **currently installed version**. Original producer-version labels or outer JSON formatting can differ from a new report even when all assumptions and calculations agree. The bundle preserves the actual original report separately as `report.json`. Keep it when editing a recovered input; a new scenario is a separate analysis, not a replacement for the historical record.

The hypothetical packaging example still gives single-use cost 150 and emissions 50 for 1,000 services. At reusable lifespan 100 it gives cost 150 and emissions 30, in USD and kg CO2e respectively. Bundling and recovery add no model equation, factor or environmental conclusion. All exact fractions, six-place rounded values and source declarations remain in the original report.

## What the archive contains

Entries appear in this fixed order:

| Member | Contents |
| --- | --- |
| `report.json` | The complete saved report, byte for byte, including its original outer formatting. |
| `inputs/base.json` | Exact original UTF-8 scenario bytes recovered from the verified report. |
| `inputs/grid.json` | Exact original UTF-8 washing or demand grid; absent for comparison, lifespan targets and procurement limits. |
| `verification.json` | A fresh deterministic verification receipt for the bundled report, with the current verifier version. |
| `README.txt` | Fixed replay instructions, interpretation limits and archive-metadata explanation. |
| `manifest.json` | Bundle schema 1, tool version, report identity, member hashes/lengths and replay arguments. |

There are no other entries, executable files, symlinks or explicit directory entries. Names are fixed relative paths. Source whitespace, CRLF, Unicode, decimal spellings, provenance and source hashes survive recovery; inputs are not reserialized. The manifest's `files` array lists every other member in archive order with `path`, `role`, `sha256` and `bytes`. It excludes itself to avoid a circular hash. The report identity records `type`, `producer_version`, `sha256` and `bytes`.

The archive uses uncompressed `ZIP_STORED` entries, so it needs no compression dependency. ZIP timestamps are fixed to 1 January 1980, with fixed Unix regular-file metadata and 0600 permissions, empty comments and extra fields. These are canonical container fields, **not historical creation dates**. Extractors may apply their own permission policy. Identical report bytes produce identical archive bytes with this implementation and tool version; destination paths and the time of execution are excluded.

The [Python ZIP documentation](https://docs.python.org/3/library/zipfile.html) describes stored entries, `ZipInfo` metadata and its command-line extraction utility. No external data or source code is copied into the implementation.

## Limits and file preservation

The input is one bounded regular report file of at most 5,000,000 bytes. Each embedded original input keeps its 65,536-byte limit, and the original model's case-count bounds still apply. The complete encoded ZIP is limited to 6,000,000 bytes. No network access or citation fetching occurs. The archive includes the original input text and is not encrypted; its hashes identify bytes, not trusted authorship.

`--output` is required; binary ZIP data is never sent to stdout. There is no `--format` option. A successful command exits 0 without output; input, verification or publication errors exit 1 with a concise stderr message. Missing or unsupported arguments use argparse status 2. Bundles and text review reports are not accepted as input: pass a saved JSON calculation report.

The existing [exclusive publication contract](ENGINEERING.md#publication-contract) applies to the entire ZIP. The parent directory must exist. Existing destinations, source aliases, files, directories, symlinks and dangling symlinks are preserved. The complete archive is built before staging and is published with one exclusive hard link. Validation and ordinary staging/publication failures leave no partial final archive. A competing writer wins without being replaced. The publisher requires filesystem hard-link support; abrupt process termination and later external edits retain the existing documented limits.

## Python API and maintenance

`bundle.build_reproduction_bundle(raw: bytes) -> bytes` verifies the saved report, recovers its originals from those same immutable bytes, and returns the complete deterministic ZIP or raises `InputError`. It does not read or write files, fetch references, execute replay instructions or extract an archive. `MAX_BUNDLE_BYTES` is 6,000,000. Filesystem publication remains in the CLI/file layer.

Meaningful checks inspect every member and manifest hash, independently replay extracted original inputs, exercise real historical 0.4.0 reports, and reject altered reports before ZIP construction. CLI and installed-package checks cover all six report types, deterministic console/module agreement, changed destinations, input aliases and failure cleanup. Supporting a later model or producer release still requires an explicit compatibility decision; a successful archive cannot justify accepting arbitrary future versions.
