"""Deterministic report assembly with original input bytes recoverable as UTF-8."""

import hashlib
import json

from . import __version__
from .inputs import parse_input
from .model import compare


def build_report(raw: bytes) -> dict:
    scenario = parse_input(raw)
    return {
        "report_schema_version": 1,
        "tool": {"name": "circular-economy-lab", "version": __version__},
        "name": scenario.name,
        "service_uses": scenario.service_uses,
        "currency": scenario.currency,
        "system_boundary": scenario.system_boundary,
        "provenance": {
            "kind": scenario.provenance_kind,
            "description": scenario.provenance_description,
            "sources": list(scenario.provenance_sources),
        },
        "input": {
            "sha256": hashlib.sha256(raw).hexdigest(),
            "encoding": "UTF-8",
            "original_json": raw.decode("utf-8"),
        },
        "numeric_representation": {
            "authoritative": "exact (canonical integer or numerator/denominator string)",
            "decimal": "6 fractional digits, round half to even; small nonzero values may display as zero",
        },
        "model_notes": [
            "Modeled accounting comparison, not a certified life-cycle assessment or a claim of product superiority.",
            "Containers are reused sequentially to their stated maximum life; purchases are a minimum, not a peak fleet requirement.",
            "One wash is charged for every reusable service use, including the final use. Change the input factors if that convention is unsuitable.",
            "Unused capacity receives no resale, emissions credit, or allocation to future services.",
            "Loss, return logistics, transport, storage and end-of-life are excluded unless included explicitly in supplied factors and the declared boundary.",
            "No currency conversion, inflation, discounting, dynamic return rates, or persistent crossover claim is modeled.",
            "The user must establish equivalent service and comparable factor boundaries; provenance is recorded, not verified by this tool.",
            "Negative reusable-minus-single-use differences mean lower modeled cost or emissions at this declared service count only.",
        ],
        **compare(scenario),
    }


def encode_report(report: dict) -> bytes:
    return (
        json.dumps(report, sort_keys=True, indent=2, ensure_ascii=True, allow_nan=False)
        + "\n"
    ).encode("ascii")
