# Plain-text review reports

Use a review report when a reader needs the modeled comparison and its assumptions without navigating a JSON document:

```sh
python3 -m circular_economy_lab compare examples/hypothetical-packaging.json \
  --format text --output comparison-review.txt
```

Omit `--output` to print the same bytes to stdout. JSON remains the default format and the recommended machine-readable interface. `--format json` is byte-identical to the default for the same input and tool version. Filename extensions do not select the format.

## Reading the comparison

The opening identifies the tool version, JSON report schema, input SHA-256, provenance kind and service-use denominator. The totals table shows whole containers purchased and modeled cost/emissions for single-use packaging and every declared reusable lifespan, in input order. These are the same values produced by the JSON calculation.

The table uses six-place decimal display. Exact details follow for each case: total and per-service quantities, reusable acquisition/washing components, unused capacity, and reusable-minus-single-use differences. Positive differences are higher modeled cost/emissions; negative differences are lower. Difference details add a `+` prefix to positive exact and rounded values; zero stays unsigned. These prefixes change the display, not the numeric values from JSON. Neither sign is a universal product recommendation. The detailed `exact=` integer or fraction is authoritative. A tiny nonzero quantity may display as zero in the rounded column; that does not make its exact value zero.

For example, the hypothetical 1,000-service fixture gives single-use totals of USD 150 and 50 kg CO2e. Reusable lifetimes of 25 and 100 uses give USD 450 / 90 kg CO2e and USD 150 / 30 kg CO2e respectively. The output retains the six declared input factor strings, their units, system boundary, provenance description, citations and every model limitation. The comparison still assumes sequential reuse and the documented washing convention; no calculation or input-schema change is introduced by the text view.

## Literal text and layout

Arbitrary names, descriptions, citations and original input are represented as JSON string literals. Non-ASCII characters and embedded newlines/tabs appear as escapes; selected markup characters are also represented with valid JSON Unicode escapes. For example, `\u202e` stays visibly escaped rather than changing a terminal's reading direction. The encoding builds on Python's documented [JSON string serialization](https://docs.python.org/3/library/json.html#json.dumps).

Long metadata fields use a label ending in `(join decoded JSON strings):`, followed by separately quoted chunks. Decode each chunk with `json.loads` and join the resulting strings without adding spaces or newlines. No original characters are dropped or normalized. This keeps ordinary review lines compact while retaining the full field.

This is a **plain-text** format, not Markdown, HTML or CSV. Its literal-string convention is not a general web or spreadsheet sanitizer. Keep it as text when sharing it. Exceptional large quantities can require wider detail lines, and the final original-input string is deliberately unwrapped. Human-readable labels/layout may evolve with the tool; use the JSON schema for structured analysis.

## Recover the exact source input

The final appendix is headed `ORIGINAL INPUT - ONE ESCAPED JSON STRING (UNWRAPPED)`. Its final line is one complete JSON string containing the original UTF-8 input, including whitespace and numeric spelling. The recovery example below works for `compare` text reports from 0.2.0 through 0.9.0, [lifespan targets](LIFESPAN_TARGETS.md) from 0.8.0 and 0.9.0, and [procurement limits](PROCUREMENT_LIMITS.md) from 0.9.0. Use the filename of your text report.

```python
import hashlib
import json
from pathlib import Path

text = Path("comparison-review.txt").read_text(encoding="ascii")
original = json.loads(text.splitlines()[-1]).encode("utf-8")
print(hashlib.sha256(original).hexdigest())  # Compare with Input SHA-256 above.
with open("recovered-input.json", "xb") as destination:
    destination.write(original)
```

The exclusive `xb` mode refuses an existing file. Re-running the same command on the recovered input reproduces the report bytes for the same tool version and format. The hash identifies the supplied bytes; it does not authenticate external factor claims or prevent someone from editing both a report and its displayed hash.

## Saving and sharing

Both formats use the same new-only publication path and private report permissions described in the [input/output contract](INPUTS.md). Existing files and input aliases are refused. Invalid inputs or an unsupported format produce no final report. Source files remain untouched. Stdout is a stream; use `--output` when the no-overwrite guarantee matters, because shell redirection can truncate a file before the program starts.

Sharing either report format shares the original inputs and their provenance text. Review those contents before making a report public.
