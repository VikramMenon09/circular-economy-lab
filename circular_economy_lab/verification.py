"""Offline internal reproducibility checks for complete saved JSON reports."""

import hashlib
import json
import re

from . import __version__
from .coverage_report import build_coverage_report
from .demand_sensitivity import build_demand_report
from .inputs import (
    InputError,
    MAX_INPUT_BYTES,
    _integer_token,
    _reject_constant,
    _reject_float,
    _unique_object,
)
from .lifespan_report import build_lifespan_report
from .mix_report import build_order_mix_report
from .procurement_report import build_procurement_report
from .report import build_report
from .wash_sensitivity import build_wash_report

MAX_REPORT_BYTES = 5_000_000
SUPPORTED_PRODUCER_VERSIONS = (
    "0.4.0", "0.5.0", "0.6.0", "0.7.0", "0.8.0", "0.9.0", "0.10.0", "0.11.0",
)
GRID_REPORT_TYPES = ("wash_sensitivity", "demand_sensitivity", "demand_coverage", "order_mix")


def _read_report(raw: bytes) -> dict:
    if not isinstance(raw, bytes) or len(raw) > MAX_REPORT_BYTES:
        raise InputError(f"Report must be bytes of at most {MAX_REPORT_BYTES} bytes")
    try:
        report = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_int=_integer_token,
            parse_float=_reject_float,
            parse_constant=_reject_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise InputError("Report must be a bounded UTF-8 JSON object") from error
    if not isinstance(report, dict):
        raise InputError("Report must be a JSON object")
    return report


def _recover_input(snapshot: object, role: str) -> bytes:
    if not isinstance(snapshot, dict) or set(snapshot) != {
        "sha256", "encoding", "original_json"
    }:
        raise InputError(
            f"Embedded {role} input must contain exactly sha256, encoding and original_json"
        )
    if snapshot["encoding"] != "UTF-8":
        raise InputError(f"Embedded {role} input encoding must be UTF-8")
    digest = snapshot["sha256"]
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise InputError(f"Embedded {role} input must have a lowercase SHA-256 hash")
    original = snapshot["original_json"]
    if not isinstance(original, str) or len(original) > MAX_INPUT_BYTES:
        raise InputError(
            f"Embedded {role} original_json must be UTF-8 text of at most {MAX_INPUT_BYTES} bytes"
        )
    try:
        raw = original.encode("utf-8")
    except UnicodeEncodeError as error:
        raise InputError(f"Embedded {role} original_json is not valid UTF-8 text") from error
    if len(raw) > MAX_INPUT_BYTES:
        raise InputError(f"Embedded {role} input exceeds {MAX_INPUT_BYTES} bytes")
    if hashlib.sha256(raw).hexdigest() != digest:
        raise InputError(f"Embedded {role} input SHA-256 does not match its original_json")
    return raw


def _canonical(report: dict) -> str:
    # JSON tokens distinguish booleans from integers, unlike Python equality.
    # Sort objects only: the order of every source list and result array matters.
    try:
        return json.dumps(
            report, sort_keys=True, separators=(",", ":"),
            ensure_ascii=True, allow_nan=False,
        )
    except RecursionError as error:
        raise InputError("Report structure exceeds the supported nesting depth") from error


def verify_report(raw: bytes) -> dict:
    """Rebuild exclusively from the embedded originals and compare every field.

    Supported producer releases share these builders and calculation conventions.
    Only their expected root/base version labels are adapted for comparison;
    nothing in the supplied report is repaired, dropped or used to bound work.
    A consistent rewrite can verify: this is not authentication or fact checking.
    """
    report = _read_report(raw)
    schema = report.get("report_schema_version")
    if type(schema) is not int or schema != 1:
        raise InputError("report_schema_version must be integer 1")
    tool = report.get("tool")
    if not isinstance(tool, dict) or set(tool) != {"name", "version"}:
        raise InputError("Report tool must contain exactly name and version")
    if tool["name"] != "circular-economy-lab":
        raise InputError("Report tool must be circular-economy-lab")
    version = tool["version"]
    if version not in SUPPORTED_PRODUCER_VERSIONS:
        raise InputError("Report producer version is not supported")

    report_type = report.get("report_type", "comparison")
    if "report_type" in report and report_type not in (
        *GRID_REPORT_TYPES, "lifespan_targets", "procurement_limits",
    ):
        raise InputError("Report type is not supported")
    if report_type == "lifespan_targets" and version not in ("0.8.0", "0.9.0", "0.10.0", "0.11.0"):
        raise InputError("Lifespan targets are not supported for this producer version")
    if report_type == "procurement_limits" and version not in ("0.9.0", "0.10.0", "0.11.0"):
        raise InputError("Procurement limits are not supported for this producer version")
    if report_type == "demand_coverage" and version not in ("0.10.0", "0.11.0"):
        raise InputError("Demand coverage is not supported for this producer version")
    if report_type == "order_mix" and version != "0.11.0":
        raise InputError("Order mix is not supported for this producer version")
    base = report if report_type == "comparison" else report.get("base")
    if not isinstance(base, dict):
        raise InputError("Report must contain a base report object")
    originals = [("base", _recover_input(base.get("input"), "base"))]
    if report_type in GRID_REPORT_TYPES:
        originals.append(("grid", _recover_input(report.get("grid_input"), "grid")))

    if report_type == "comparison":
        expected = build_report(originals[0][1])
    elif report_type == "lifespan_targets":
        expected = build_lifespan_report(originals[0][1])
    elif report_type == "procurement_limits":
        expected = build_procurement_report(originals[0][1])
    elif report_type == "wash_sensitivity":
        expected = build_wash_report(originals[0][1], originals[1][1])
    elif report_type == "demand_coverage":
        expected = build_coverage_report(originals[0][1], originals[1][1])
    elif report_type == "order_mix":
        expected = build_order_mix_report(originals[0][1], originals[1][1])
    else:
        expected = build_demand_report(originals[0][1], originals[1][1])
    expected["tool"]["version"] = version
    if report_type != "comparison":
        expected["base"]["tool"]["version"] = version
    if _canonical(report) != _canonical(expected):
        raise InputError("Saved report does not match the complete recomputed report")

    return {
        "verification_schema_version": 1,
        "result": "verified",
        "tool": {"name": "circular-economy-lab", "version": __version__},
        "report": {
            "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw),
            "type": report_type,
            "schema_version": 1,
            "producer_version": version,
        },
        "embedded_inputs": [
            {"role": role, "sha256": hashlib.sha256(source).hexdigest(), "bytes": len(source)}
            for role, source in originals
        ],
        "checks": ["embedded_input_hashes", "complete_recomputed_report"],
        "limitations": [
            "Internal reproducibility does not establish source authenticity, empirical truth, or who generated the report.",
            "Verification is offline; citations and external sources are not fetched or verified.",
        ],
    }
