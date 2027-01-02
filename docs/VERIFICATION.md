# Verify a saved JSON report

Version 0.5.0 adds offline verification for comparison, washing-sensitivity and demand-sensitivity JSON reports. The verifier recovers the original embedded inputs, checks their hashes, recomputes the report, and compares its complete content. A total, rounded value, unit, count, case order, note or provenance field that disagrees with recomputation causes verification to fail.

```sh
python3 -m circular_economy_lab compare examples/hypothetical-packaging.json --output comparison-report.json
python3 -m circular_economy_lab verify-report comparison-report.json
python3 -m circular_economy_lab verify-report comparison-report.json --format text --output verification-review.txt
```

The installed `circular-economy-lab verify-report` command accepts the same arguments. JSON is the default receipt format. To verify a grid report, pass its saved JSON file; its base and grid inputs are already embedded, so no separate source files are needed. Original inputs, citations and files named in metadata are never fetched or opened.

The command accepts JSON reports made with declared producer versions **0.4.0, 0.5.0, 0.6.0, 0.7.0, 0.8.0, 0.9.0, 0.10.0 and 0.11.0** for the original three report kinds, using report schema 1. These versions share the same calculation conventions and report content for these three workflows. Earlier or unknown producer versions are rejected; future compatibility needs an explicit review. A version label is a declaration, not proof of which software or person produced the file. Plain-text review views and verification receipts are not accepted as calculation reports.

[Lifespan targets](LIFESPAN_TARGETS.md) require **0.8.0, 0.9.0, 0.10.0 or 0.11.0** on both the report and its nested base. The verifier recovers the single base input and recomputes all three minima and every boundary case. It rejects older labels even when both version fields agree. There is no grid input.

[Procurement limits](PROCUREMENT_LIMITS.md) require **0.9.0, 0.10.0 or 0.11.0** on the report and its nested base. The verifier recomputes each exact ceiling, the largest acceptable decimal input, all signed margins and the verdicts for each lifespan and for the full list from one base input. It rejects a different input string even when rounding to six places hides the change.

[Demand coverage](DEMAND_COVERAGE.md) requires **0.10.0 or 0.11.0** on the report and nested base. The verifier recovers the base and demand grid and reconstructs the bounds, counts, shares, match positions and evidence for each joint reversal.

[Order mixes](ORDER_MIX.md) require **0.11.0** on the report and nested base. The verifier treats the order mix as the second input (`grid`). It rebuilds the total demand, individual order purchases, both plans and all comparisons from the original inputs.

## What a successful receipt establishes

Verification performs these steps before producing any output:

1. Read one regular UTF-8 file snapshot, at most 5,000,000 bytes. Reject duplicate JSON fields, floating-point or nonfinite numeric tokens, oversized integer tokens and malformed/deep JSON.
2. Require a supported report kind, schema and producer version. Recover the exact original UTF-8 input text and check its recorded SHA-256. Each original input retains its 65,536-byte limit.
3. Rebuild using only those original inputs and the existing strict parsers and exact arithmetic. Existing count, factor, axis and total-work bounds still apply; stored result counts cannot grant extra work.
4. Compare every field and its JSON type. Outer JSON whitespace, object-key order and equivalent string-escape spellings may differ; decoded values, types and array order must match. Embedded source formatting, exact fraction strings, six-place decimal strings, units, quantities and metadata must match. Only the expected root and nested-base producer-version labels are set to the explicitly supported declaration before comparison.

A canonical fraction such as `"2/3"` cannot be substituted with `"4/6"`, even though the numbers are equivalent: the report contract includes canonical representation. A JSON boolean cannot replace an integer count. Changed source formatting must match its own hash and every place where the original source appears.

The receipt records `result: "verified"`, verification schema 1, the verifier version, report kind/schema/declared producer version, and the SHA-256 and byte length of the actual report file. It also records the recomputed SHA-256 and byte length of the embedded base input and, for grid reports, the grid input. The two completed checks are `embedded_input_hashes` and `complete_recomputed_report`. Both receipt formats contain the same scope limitations.

Receipts contain no timestamps or absolute paths. Identical report bytes produce identical receipts with the same verifier version. Reformatting the outer JSON can still verify, but changes the report-file hash and therefore its receipt. The embedded input hashes continue to identify the exact bytes used for calculation.

## Interpretation and failures

Successful verification means **internal reproducibility**. It does not establish that factors were measured, citations are authentic, boundaries are scientifically comparable, or a named person produced the report. A consistently rewritten input and its correctly recomputed report can verify. The command makes no network requests and does not authenticate external sources or issue a certified life-cycle assessment.

Valid reports exit with status 0. Invalid, altered, unsupported or unreadable reports exit with status 1 and a concise error on stderr; they produce no verification receipt. Argument errors use the normal argparse status 2. The verifier never silently repairs a report or upgrades its embedded inputs.

`--output` keeps the existing exclusive-publication contract: the destination must be new, with an existing parent directory. Existing files, symlinks and aliases of the verified report remain untouched. A failed validation or ordinary failed publication leaves no final receipt. Stdout remains a normal stream; shell redirection can truncate a file before the tool starts, so use `--output` for its no-overwrite guarantee.

## Python API and maintenance

`verification.verify_report(raw: bytes)` returns the deterministic receipt or raises `InputError`. `MAX_REPORT_BYTES` is 5,000,000; `SUPPORTED_PRODUCER_VERSIONS` is an explicit tuple. Use the normal builders to create calculation reports. `encode_report(receipt)` encodes JSON, and `verification_text.encode_verification_text(receipt)` renders the trusted in-memory receipt without recomputing it or reading an untrusted receipt document.

The file layer's `read_bounded(path, maximum_bytes)` reads one regular file under a positive integer byte cap, checking both stat size and actual bytes read. `read_input(path)` still applies the original 64 KiB source cap. The CLI supplies the report cap to `verify-report`, [the verified bundle command](BUNDLES.md) and [numeric CSV export](CSV_EXPORT.md).

When accepting another producer version, first verify the historical source/report contract and capture real historical reports. Test each report kind against the current reconstruction, preserving types and all content. The [pinned 0.4.0 fixtures](../tests/fixtures/v0.4.0/README.md) protect this contract in the unit suite and installed-command CI check; their bytes and source identities are fixed independently of the current builders. Never relax the full comparison or accept arbitrary version strings to make an old report pass. Model changes require a separately specified compatibility decision.
