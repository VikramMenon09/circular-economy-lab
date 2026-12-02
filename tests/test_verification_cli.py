"""Verify saved artifacts through normal commands without modifying any input."""

from contextlib import redirect_stderr
from copy import deepcopy
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from circular_economy_lab import __version__
from circular_economy_lab.cli import main
from circular_economy_lab.demand_sensitivity import build_demand_report
from circular_economy_lab.files import read_bounded, read_input
from circular_economy_lab.inputs import InputError, MAX_INPUT_BYTES
from circular_economy_lab.report import build_report, encode_report
from circular_economy_lab.verification import MAX_REPORT_BYTES, verify_report
from circular_economy_lab.verification_text import encode_verification_text
from circular_economy_lab.wash_sensitivity import build_wash_report

ROOT = Path(__file__).resolve().parents[1]
BASE = (ROOT / "examples/hypothetical-packaging.json").read_bytes()
WASH = (ROOT / "examples/hypothetical-wash-grid.json").read_bytes()
DEMAND_BASE = (ROOT / "examples/hypothetical-demand-packaging.json").read_bytes()
DEMAND = (ROOT / "examples/hypothetical-demand-grid.json").read_bytes()


def examples():
    return {
        "comparison": build_report(BASE),
        "wash_sensitivity": build_wash_report(BASE, WASH),
        "demand_sensitivity": build_demand_report(DEMAND_BASE, DEMAND),
    }


class VerificationCommandTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "circular_economy_lab", *map(str, args)],
            cwd=ROOT, capture_output=True, timeout=10,
        )

    def test_all_report_kinds_produce_deterministic_json_and_text_receipts(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            for kind, report in examples().items():
                raw = encode_report(report)
                source = parent / (kind + ".json")
                source.write_bytes(raw)
                default = self.run_cli("verify-report", source)
                self.assertEqual(default.returncode, 0, default.stderr)
                receipt = json.loads(default.stdout)
                self.assertEqual(receipt["result"], "verified")
                self.assertEqual(receipt["tool"]["version"], __version__)
                self.assertEqual(receipt["report"]["producer_version"], __version__)
                self.assertEqual(receipt["report"]["type"], kind)
                self.assertEqual(receipt["report"]["sha256"], hashlib.sha256(raw).hexdigest())
                self.assertEqual(receipt["report"]["bytes"], len(raw))
                expected_sources = [BASE] if kind == "comparison" else (
                    [BASE, WASH] if kind == "wash_sensitivity" else [DEMAND_BASE, DEMAND]
                )
                self.assertEqual(receipt["embedded_inputs"], [
                    {"role": role, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
                    for role, data in zip(("base", "grid"), expected_sources)
                ])
                for fmt in ("json", "text"):
                    with self.subTest(kind=kind, format=fmt):
                        args = ["verify-report", source, "--format", fmt]
                        shown = self.run_cli(*args)
                        target = parent / (kind + "-receipt." + fmt)
                        saved = self.run_cli(*args, "--output", target)
                        self.assertEqual(shown.returncode, 0, shown.stderr)
                        self.assertEqual(saved.returncode, 0, saved.stderr)
                        self.assertEqual(saved.stdout, b"")
                        self.assertEqual(target.read_bytes(), shown.stdout)
                        self.assertEqual(self.run_cli(*args).stdout, shown.stdout)
                        if fmt == "json":
                            self.assertEqual(shown.stdout, default.stdout)
                        else:
                            text = shown.stdout.decode("ascii")
                            self.assertIn("VERIFIED (internal reproducibility)", text)
                            self.assertIn(hashlib.sha256(raw).hexdigest(), text)
                            type_line = next(line for line in text.splitlines() if line.startswith("Report type: "))
                            self.assertEqual(json.loads(type_line.split(": ", 1)[1]), kind)
                            self.assertIn("authenticity", text)
                            self.assertIn("offline", text)
                            for item in receipt["embedded_inputs"]:
                                self.assertIn(item["sha256"], text)
                                self.assertIn(f"Input bytes: {item['bytes']}", text)
                        refused = self.run_cli(*args, "--output", target)
                        self.assertEqual(refused.returncode, 1)
                        self.assertEqual(target.read_bytes(), shown.stdout)
                        self.assertEqual(source.read_bytes(), raw)
                self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])

    def test_report_limit_is_separate_from_unchanged_source_limit(self):
        raw = b" " * MAX_INPUT_BYTES + encode_report(build_report(BASE))
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "large-report.json"
            source.write_bytes(raw)
            result = self.run_cli("verify-report", source)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["report"]["bytes"], len(raw))
            self.assertEqual(json.loads(result.stdout)["report"]["sha256"], hashlib.sha256(raw).hexdigest())
            with self.assertRaises(InputError):
                read_input(source)
            source.write_bytes(b" " * (MAX_REPORT_BYTES + 1))
            target = Path(directory) / "receipt.json"
            oversized = self.run_cli("verify-report", source, "--output", target)
            self.assertEqual(oversized.returncode, 1)
            self.assertIn(str(MAX_REPORT_BYTES).encode(), oversized.stderr)
            self.assertEqual(oversized.stdout, b"")
            self.assertFalse(target.exists())

    def test_altered_report_never_produces_a_receipt_or_changes_existing_files(self):
        altered = build_report(BASE)
        altered["reusable_sensitivity"][0]["cost"]["exact"] = "0"
        raw = encode_report(altered)
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            source = parent / "altered.json"
            source.write_bytes(raw)
            existing = parent / "existing.json"
            existing.write_bytes(b"keep existing")
            for fmt in ("json", "text"):
                for target in (parent / ("new." + fmt), existing):
                    result = self.run_cli("verify-report", source, "--format", fmt, "--output", target)
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, b"")
                    self.assertNotIn(b"Traceback", result.stderr)
                self.assertFalse((parent / ("new." + fmt)).exists())
            self.assertEqual(source.read_bytes(), raw)
            self.assertEqual(existing.read_bytes(), b"keep existing")
            self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])

    def test_valid_report_aliases_and_failed_publication_are_preserved(self):
        raw = encode_report(build_report(BASE))
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            source = parent / "report.json"
            source.write_bytes(raw)
            hardlink = parent / "hardlink.json"
            os.link(source, hardlink)
            symlink = parent / "symlink.json"
            symlink.symlink_to(source)
            dangling = parent / "dangling.json"
            dangling.symlink_to(parent / "absent")
            for target in (source, hardlink, symlink, dangling, parent / "missing" / "receipt"):
                result = self.run_cli("verify-report", source, "--output", target)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, b"")
                self.assertNotIn(b"Traceback", result.stderr)
            self.assertEqual(source.read_bytes(), raw)
            self.assertEqual(hardlink.read_bytes(), raw)
            self.assertTrue(symlink.is_symlink())
            self.assertTrue(dangling.is_symlink())
            self.assertFalse((parent / "absent").exists())
            target = parent / "failed.json"
            with patch("circular_economy_lab.files.os.link", side_effect=OSError("injected failure")), redirect_stderr(io.StringIO()):
                self.assertEqual(main(["verify-report", str(source), "--output", str(target)]), 1)
            self.assertFalse(target.exists())
            self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])

    def test_nonregular_reports_and_text_views_fail_cleanly(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            source = parent / "review.txt"
            source.write_text("CIRCULAR ECONOMY LAB - REVIEW\n", encoding="ascii")
            targets = [source, parent]
            if hasattr(os, "mkfifo") and hasattr(os, "O_NONBLOCK"):
                fifo = parent / "pipe"
                os.mkfifo(fifo)
                targets.append(fifo)
            for target in targets:
                result = self.run_cli("verify-report", target)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, b"")
                self.assertNotIn(b"Traceback", result.stderr)

    @unittest.skipUnless(os.name == "posix", "POSIX closed output descriptor")
    def test_closed_receipt_stdout_fails_without_a_shutdown_traceback(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "report.json"
            source.write_bytes(encode_report(build_report(BASE)))
            launcher = "import os,sys;os.close(1);os.execv(sys.executable,[sys.executable,'-m','circular_economy_lab','verify-report',sys.argv[1]])"
            result = subprocess.run([sys.executable, "-c", launcher, str(source)], cwd=ROOT, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, b"")
            self.assertIn(b"Standard output is closed", result.stderr)
            self.assertNotIn(b"Traceback", result.stderr)


class BoundedReaderAndReceiptTests(unittest.TestCase):
    def test_read_cap_checks_growth_after_stat_and_rejects_invalid_limits(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input"
            source.write_bytes(b"12345678901")
            for limit in (0, -1, True, "10"):
                with self.assertRaises(ValueError):
                    read_bounded(source, limit)
            with patch("circular_economy_lab.files.os.fstat", return_value=SimpleNamespace(st_mode=stat.S_IFREG, st_size=0)):
                with self.assertRaises(InputError):
                    read_bounded(source, 10)
            self.assertEqual(read_bounded(source, 11), source.read_bytes())

    def test_text_receipt_does_not_mutate_or_expose_embedded_metadata(self):
        data = json.loads(BASE)
        data["name"] = 'Caf\u00e9 <script>\n\t\u202e'
        raw = encode_report(build_report(json.dumps(data, ensure_ascii=False).encode("utf-8")))
        receipt = verify_report(raw)
        snapshot = deepcopy(receipt)
        text = encode_verification_text(receipt).decode("ascii")
        self.assertEqual(receipt, snapshot)
        self.assertTrue(all(c == "\n" or 32 <= ord(c) < 127 for c in text))
        self.assertNotIn("<script>", text)
        self.assertNotIn("original_json", text)
        self.assertIn(hashlib.sha256(raw).hexdigest(), text)


if __name__ == "__main__":
    unittest.main()
