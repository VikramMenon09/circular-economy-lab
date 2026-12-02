"""Plain-text receipt for the trusted output of verify_report(), without replay."""

from .text_report import _field


def encode_verification_text(receipt: dict) -> bytes:
    """Render a completed in-memory verification, not an untrusted receipt file."""
    report = receipt["report"]
    lines = [
        "CIRCULAR ECONOMY LAB - REPORT VERIFICATION",
        "Result: VERIFIED (internal reproducibility)",
        *_field("Verifier version", receipt["tool"]["version"]),
        f"Verification schema version: {receipt['verification_schema_version']}",
        *_field("Report type", report["type"]),
        *_field("Report producer version", report["producer_version"]),
        f"Report schema version: {report['schema_version']}",
        *_field("Report SHA-256", report["sha256"]),
        f"Report bytes: {report['bytes']}",
        "", "EMBEDDED INPUT SNAPSHOTS",
    ]
    for source in receipt["embedded_inputs"]:
        lines.extend([
            *_field("Input role", source["role"]),
            *_field("Input SHA-256", source["sha256"]),
            f"Input bytes: {source['bytes']}",
        ])
    lines.extend(["", "CHECKS COMPLETED"])
    for check in receipt["checks"]:
        lines.extend(_field("Check", check))
    lines.extend(["", "SCOPE AND LIMITS"])
    for limitation in receipt["limitations"]:
        lines.extend(_field("Limit", limitation))
    return ("\n".join(lines) + "\n").encode("ascii")
