"""ASCII plain-text review of an existing validated report, without new arithmetic.

String fields use reversible JSON literals. Long metadata is split into quoted
chunks: decode each chunk and concatenate in order. The original input remains
one unwrapped JSON string at the end for exact UTF-8 recovery. This is a text
format, not an HTML, Markdown, terminal, or spreadsheet sanitization API.
"""

import json

WIDTH = 96
LITERAL_ESCAPES = "<>&`[]*_~"
TOTAL_QUANTITIES = (
    ("Total cost", "cost"),
    ("Total emissions", "emissions"),
    ("Cost per service", "cost_per_service"),
    ("Emissions per service", "emissions_per_service"),
)
COMPONENT_QUANTITIES = (
    ("Acquisition cost", "acquisition_cost"),
    ("Washing cost", "washing_cost"),
    ("Embodied emissions", "embodied_emissions"),
    ("Washing emissions", "washing_emissions"),
)


def _literal(value: str) -> str:
    encoded = json.dumps(value, ensure_ascii=True)
    for character in LITERAL_ESCAPES:
        encoded = encoded.replace(character, f"\\u{ord(character):04x}")
    return encoded


def _literal_chunks(value: str) -> list[str]:
    """Split on code points, preferring spaces and preserving every character."""
    if not value:
        return ['""']
    chunks = []
    start = 0
    while start < len(value):
        end = start
        encoded_length = 2  # Opening and closing JSON quotes.
        last_space = None
        while end < len(value):
            character_length = len(_literal(value[end])) - 2
            if encoded_length + character_length > WIDTH - 2:
                break
            encoded_length += character_length
            if value[end] == " ":
                last_space = end + 1
            end += 1
        if end < len(value) and last_space is not None:
            end = last_space
        chunks.append(_literal(value[start:end]))
        start = end
    return chunks


def _field(label: str, value: str) -> list[str]:
    single_line = f"{label}: {_literal(value)}"
    if len(single_line) <= WIDTH:
        return [single_line]
    return [f"{label} (join decoded JSON strings):"] + [
        f"  {chunk}" for chunk in _literal_chunks(value)
    ]


def _signed(value: str) -> str:
    if value.startswith("-") or value in ("0", "0.000000"):
        return value
    return "+" + value


def _quantity(label: str, quantity: dict, *, signed: bool = False) -> str:
    exact = quantity["exact"]
    rounded = quantity["decimal"]
    if signed:
        exact, rounded = _signed(exact), _signed(rounded)
    return (
        f"  {label}: exact={exact}; rounded={rounded}; "
        f"unit={_literal(quantity['unit'])}"
    )


def _reusable_detail(case: dict) -> list[str]:
    """One exact reusable case for either sampled or derived lifespans."""
    return [
        f"  Containers purchased: {case['containers_purchased']}",
        f"  Unused service capacity: {case['unused_service_capacity']}",
        *[_quantity(label, case[key]) for label, key in TOTAL_QUANTITIES],
        "  Components:",
        *[_quantity(label, case["components"][key]) for label, key in COMPONENT_QUANTITIES],
        "  Differences (reusable minus single-use; positive means more):",
        *[
            _quantity(
                f"Delta {label.lower()}",
                case["difference_reusable_minus_single_use"][key],
                signed=True,
            )
            for label, key in TOTAL_QUANTITIES
        ],
    ]


def encode_text_report(report: dict) -> bytes:
    """Format build_report() output; exact quantities and schema remain unchanged."""
    source = json.loads(report["input"]["original_json"])
    baseline = report["single_use"]
    cases = report["reusable_sensitivity"]
    lines = [
        "CIRCULAR ECONOMY LAB - REVIEW REPORT",
        *_field("Tool", report["tool"]["name"]),
        *_field("Tool version", report["tool"]["version"]),
        f"JSON report schema version: {report['report_schema_version']}",
        *_field("Input SHA-256", report["input"]["sha256"]),
        *_field("Name", report["name"]),
        *_field("Data kind", report["provenance"]["kind"]),
        "Data provenance is declared by the caller, not verified by this tool.",
        f"Service uses (per-service denominator): {report['service_uses']}",
        *_field("Currency", report["currency"]),
        "Exact integer/fraction values are authoritative. Rounded values use six fractional digits",
        "with half-even rounding; a displayed 0.000000 can represent a nonzero exact value.",
        "String fields are JSON literals; join decoded chunks for a multi-line field.",
        "",
        "TOTALS - ROUNDED DECIMAL DISPLAY",
        *_field("Cost unit", baseline["cost"]["unit"]),
        *_field("Emissions unit", baseline["emissions"]["unit"]),
        f"{'Case':<22} {'Containers':>12} {'Cost':>20} {'Emissions':>20}",
        f"{'Single-use':<22} {baseline['containers_purchased']:>12} "
        f"{baseline['cost']['decimal']:>20} {baseline['emissions']['decimal']:>20}",
    ]
    for case in cases:
        label = f"Reusable L={case['lifespan_service_uses']}"
        lines.append(
            f"{label:<22} {case['containers_purchased']:>12} "
            f"{case['cost']['decimal']:>20} {case['emissions']['decimal']:>20}"
        )
    lines.extend(
        [
            "",
            "SINGLE-USE - EXACT DETAIL",
            f"  Containers purchased: {baseline['containers_purchased']}",
            *[_quantity(label, baseline[key]) for label, key in TOTAL_QUANTITIES],
        ]
    )
    for case in cases:
        lines.extend(
            [
                "",
                f"REUSABLE - L={case['lifespan_service_uses']} TOTAL USES PER CONTAINER",
                *_reusable_detail(case),
            ]
        )
    lines.extend(["", "DECLARED FACTORS - INPUT DECIMAL STRINGS"])
    factors = (
        (
            "Single-use acquisition",
            "single_use",
            "acquisition_cost",
            f"{report['currency']}/container",
        ),
        ("Single-use embodied", "single_use", "embodied_kg_co2e", "kg CO2e/container"),
        (
            "Reusable acquisition",
            "reusable",
            "acquisition_cost",
            f"{report['currency']}/container",
        ),
        ("Reusable embodied", "reusable", "embodied_kg_co2e", "kg CO2e/container"),
        (
            "Reusable wash cost",
            "reusable",
            "wash_cost_per_use",
            f"{report['currency']}/service use",
        ),
        (
            "Reusable wash emissions",
            "reusable",
            "wash_kg_co2e_per_use",
            "kg CO2e/service use",
        ),
    )
    for label, section, key, unit in factors:
        lines.append(
            f"  {label}: value={_literal(source[section][key])}; unit={_literal(unit)}"
        )
    lines.extend(
        [
            "",
            "DECLARED BOUNDARY AND PROVENANCE",
            *_field("System boundary", report["system_boundary"]),
            *_field("Provenance description", report["provenance"]["description"]),
            f"Source citations: {len(report['provenance']['sources'])}",
        ]
    )
    for number, citation in enumerate(report["provenance"]["sources"], 1):
        lines.extend(_field(f"Source {number}", citation))
    lines.extend(["", "MODEL ASSUMPTIONS AND LIMITS"])
    for number, note in enumerate(report["model_notes"], 1):
        lines.extend(_field(f"Note {number}", note))
    lines.extend(
        [
            "",
            "ORIGINAL INPUT - ONE ESCAPED JSON STRING (UNWRAPPED)",
            *_field("Input encoding", report["input"]["encoding"]),
            "Decode the final JSON string, encode as UTF-8, then verify Input SHA-256 above.",
            _literal(report["input"]["original_json"]),
        ]
    )
    return ("\n".join(lines) + "\n").encode("ascii")
