"""Verify the numeric companion through the normal command and file boundary."""

from contextlib import redirect_stderr
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from circular_economy_lab import __version__
from circular_economy_lab.cli import main
from circular_economy_lab.verification import MAX_REPORT_BYTES

ROOT = Path(__file__).resolve().parents[1]


class CsvCommandTests(unittest.TestCase):
    def run_cli(self, *arguments):
        return subprocess.run(
            [sys.executable, "-m", "circular_economy_lab", *map(str, arguments)],
            cwd=ROOT, capture_output=True, timeout=15,
        )

    def make_report(self, parent, kind="compare"):
        base = "hypothetical-demand-packaging.json" if kind == "demand-sensitivity" else "hypothetical-packaging.json"
        arguments = [kind, ROOT / "examples" / base]
        if kind != "compare":
            grid = "hypothetical-wash-grid.json" if kind == "wash-sensitivity" else "hypothetical-demand-grid.json"
            arguments.append(ROOT / "examples" / grid)
        result = self.run_cli(*arguments)
        self.assertEqual(result.returncode, 0, result.stderr)
        source = parent / (kind + ".json")
        source.write_bytes(result.stdout)
        return source, result.stdout

    def test_all_report_kinds_export_deterministically_to_stdout_and_new_file(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            for kind, expected_rows in (("compare", 33), ("wash-sensitivity", 393), ("demand-sensitivity", 223)):
                with self.subTest(kind=kind):
                    source, original = self.make_report(parent, kind)
                    stdout = self.run_cli("export-csv", source)
                    self.assertEqual(stdout.returncode, 0, stdout.stderr)
                    self.assertEqual(stdout.stderr, b"")
                    target = parent / (kind + ".csv")
                    saved = self.run_cli("export-csv", source, "--output", target)
                    self.assertEqual(saved.returncode, 0, saved.stderr)
                    self.assertEqual(saved.stdout, b"")
                    self.assertEqual(saved.stderr, b"")
                    self.assertEqual(target.read_bytes(), stdout.stdout)
                    rows = list(csv.DictReader(io.StringIO(stdout.stdout.decode("ascii"), newline="")))
                    self.assertEqual(len(rows), expected_rows)
                    self.assertTrue(all(len(row) == 17 for row in rows))
                    self.assertTrue(all(row["report_sha256"] == "sha256:" + hashlib.sha256(original).hexdigest() for row in rows))
                    self.assertTrue(all(row["exporter_version"] == "v" + __version__ for row in rows))
                    self.assertEqual(rows[0]["metric"], "single_use.containers_purchased")
                    self.assertEqual(rows[0]["value_exact"], "exact:" + str(json.loads(original).get("base", json.loads(original))["service_uses"]))
                    self.assertEqual(source.read_bytes(), original)
                    if os.name == "posix":
                        self.assertEqual(stat.S_IMODE(target.stat().st_mode) & 0o077, 0)
            self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])

    def test_altered_invalid_oversized_and_nonregular_inputs_create_no_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            source, original = self.make_report(parent)
            changed = json.loads(original)
            changed["single_use"]["cost"]["decimal"] = "0.000000"
            target = parent / "rejected.csv"
            for raw in (b"[]", b"not JSON", json.dumps(changed).encode(), b" " * (MAX_REPORT_BYTES + 1)):
                source.write_bytes(raw)
                result = self.run_cli("export-csv", source, "--output", target)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, b"")
                self.assertNotIn(b"Traceback", result.stderr)
                self.assertFalse(target.exists())
                self.assertEqual(source.read_bytes(), raw)
            paths = [parent, parent / "missing.json"]
            if hasattr(os, "mkfifo") and hasattr(os, "O_NONBLOCK"):
                fifo = parent / "pipe"
                os.mkfifo(fifo)
                paths.append(fifo)
            for path in paths:
                result = self.run_cli("export-csv", path, "--output", target)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, b"")
                self.assertNotIn(b"Traceback", result.stderr)
                self.assertFalse(target.exists())
            self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])

    def test_existing_destinations_input_aliases_and_missing_parents_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            source, original = self.make_report(parent)
            existing = parent / "existing.csv"
            existing.write_bytes(b"keep this CSV")
            hardlink = parent / "alias.json"
            os.link(source, hardlink)
            symlink = parent / "link.json"
            symlink.symlink_to(source)
            dangling = parent / "dangling.csv"
            dangling.symlink_to(parent / "absent.csv")
            for target in (source, existing, hardlink, symlink, dangling, parent, parent / "missing" / "report.csv"):
                result = self.run_cli("export-csv", source, "--output", target)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, b"")
                self.assertNotIn(b"Traceback", result.stderr)
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(hardlink.read_bytes(), original)
            self.assertEqual(existing.read_bytes(), b"keep this CSV")
            self.assertTrue(symlink.is_symlink())
            self.assertTrue(dangling.is_symlink())
            self.assertFalse((parent / "absent.csv").exists())
            self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])

    def test_output_limit_is_checked_before_file_publication(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            source, original = self.make_report(parent)
            target = parent / "too-large.csv"
            with patch("circular_economy_lab.csv_export.MAX_CSV_BYTES", 1), redirect_stderr(io.StringIO()) as errors:
                self.assertEqual(main(["export-csv", str(source), "--output", str(target)]), 1)
            self.assertIn("CSV export exceeds", errors.getvalue())
            self.assertFalse(target.exists())
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])

    def test_csv_has_no_format_switch_and_help_describes_companion(self):
        result = self.run_cli("export-csv", "missing.json", "--format", "json")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        help_result = self.run_cli("export-csv", "--help")
        self.assertEqual(help_result.returncode, 0)
        self.assertIn(b"5,000,000", help_result.stdout)
        self.assertIn(b"retain the original JSON", b" ".join(help_result.stdout.split()))


if __name__ == "__main__":
    unittest.main()
