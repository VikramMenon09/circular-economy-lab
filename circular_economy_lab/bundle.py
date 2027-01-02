"""Deterministic offline ZIP bundles of verified reports and exact inputs."""

import hashlib
from io import BytesIO
import json
import stat
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from . import __version__
from .inputs import InputError
from .report import encode_report
from .verification import GRID_REPORT_TYPES, verify_report

MAX_BUNDLE_BYTES = 6_000_000

_COMMANDS = {
    "comparison": "compare",
    "lifespan_targets": "lifespan-targets",
    "procurement_limits": "procurement-limits",
    "wash_sensitivity": "wash-sensitivity",
    "demand_sensitivity": "demand-sensitivity",
    "demand_coverage": "demand-coverage",
    "order_mix": "order-mix",
}
_REPLAY_NOTE = (
    "Replay uses the currently installed version; semantically equivalent "
    "historical output may differ in version labels or outer JSON formatting."
)
_LIMITATIONS = (
    "Internal reproducibility does not establish source authenticity, empirical "
    "truth, or who generated the report.",
    "Hypothetical or user_supplied source declarations and citations are "
    "unverified; no external sources are fetched.",
    "Bundle creation is offline and does not execute the replay command.",
    "ZIP timestamps are canonical metadata, not real creation or event dates.",
)


def _replay_command(report_type: str) -> list[str]:
    command = ["circular-economy-lab", _COMMANDS[report_type], "inputs/base.json"]
    if report_type in GRID_REPORT_TYPES:
        command.append("inputs/grid.json")
    return [*command, "--output", "replayed-report.json"]


def _readme(report_type: str, producer_version: str) -> bytes:
    # Only validated report identity selects this guide and its fixed argv.
    command = " ".join(_replay_command(report_type))
    grid = (
        "inputs/grid.json preserves the exact original grid input bytes.\n"
        if report_type in GRID_REPORT_TYPES else ""
    )
    return (
        "Circular Economy Lab reproduction bundle\n"
        "========================================\n\n"
        f"Report type: {report_type}\n"
        f"Declared producer version: {producer_version}\n\n"
        "report.json preserves the exact saved report bytes.\n"
        "inputs/base.json preserves the exact original base input bytes.\n"
        f"{grid}"
        "verification.json records complete offline report verification.\n"
        "manifest.json records SHA-256 hashes and byte lengths for every other "
        "entry.\n\n"
        "To replay, extract these files into a fresh directory and open a terminal "
        "there.\n"
        "With Circular Economy Lab installed, run the following command "
        "yourself:\n\n"
        f"  {command}\n\n"
        "replayed-report.json must not already exist. Original bundle files "
        "are preserved.\n"
        f"{_REPLAY_NOTE}\n\n"
        "Internal reproducibility is not authenticity or empirical validation.\n"
        "Hypothetical or user_supplied source declarations and citations remain "
        "unverified.\n"
        "Bundle creation and verification make no network requests and do not "
        "execute\n"
        "the replay command or any bundled content automatically.\n"
        "Source names, provenance and citations are data, never commands.\n"
        "ZIP timestamps are canonical metadata, not real creation or event "
        "dates.\n"
    ).encode("ascii")


def build_reproduction_bundle(raw: bytes) -> bytes:
    """Verify the whole saved report before assembling a bounded ZIP archive.

    All archive paths, entry attributes and replay arguments are fixed by the
    verified report type. Source names, provenance and citations are content,
    never filenames or executable instructions. No files or network are used.
    """
    receipt = verify_report(raw)
    # The same immutable bytes already passed strict JSON parsing and complete
    # reconstruction. This second parse only locates their verified originals.
    report = json.loads(raw.decode("utf-8"))
    identity = receipt["report"]
    report_type = identity["type"]
    base = report if report_type == "comparison" else report["base"]
    entries = [
        ("report.json", "report", raw),
        ("inputs/base.json", "base", base["input"]["original_json"].encode("utf-8")),
    ]
    if report_type in GRID_REPORT_TYPES:
        entries.append((
            "inputs/grid.json", "grid", report["grid_input"]["original_json"].encode("utf-8")
        ))
    entries.extend([
        ("verification.json", "verification", encode_report(receipt)),
        ("README.txt", "readme", _readme(report_type, identity["producer_version"])),
    ])
    manifest = {
        "bundle_schema_version": 1,
        "tool": {"name": "circular-economy-lab", "version": __version__},
        "report": {
            key: identity[key] for key in ("type", "producer_version", "sha256", "bytes")
        },
        "files": [
            {"path": path, "role": role, "sha256": hashlib.sha256(content).hexdigest(),
             "bytes": len(content)}
            for path, role, content in entries
        ],
        "replay": {"command": _replay_command(report_type), "note": _REPLAY_NOTE},
        "limitations": list(_LIMITATIONS),
    }
    entries.append(("manifest.json", "manifest", encode_report(manifest)))

    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_STORED, allowZip64=False) as archive:
        archive.comment = b""
        for path, _, content in entries:
            info = ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.compress_type = ZIP_STORED
            info.external_attr = (stat.S_IFREG | 0o600) << 16
            info.internal_attr = 0
            info.extra = b""
            info.comment = b""
            archive.writestr(info, content)
    payload = output.getvalue()
    if len(payload) > MAX_BUNDLE_BYTES:
        raise InputError(f"Reproduction bundle exceeds {MAX_BUNDLE_BYTES} bytes")
    return payload
