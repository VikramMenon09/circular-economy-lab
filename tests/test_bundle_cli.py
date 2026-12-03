"""Exercise archive publication and replay through the normal command."""

from contextlib import redirect_stderr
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
from zipfile import ZipFile

from circular_economy_lab.cli import main
from circular_economy_lab.demand_sensitivity import build_demand_report
from circular_economy_lab.report import build_report, encode_report
from circular_economy_lab.verification import MAX_REPORT_BYTES
from circular_economy_lab.wash_sensitivity import build_wash_report

ROOT = Path(__file__).resolve().parents[1]
BASE = (ROOT / "examples/hypothetical-packaging.json").read_bytes()
WASH = (ROOT / "examples/hypothetical-wash-grid.json").read_bytes()
DEMAND_BASE = (ROOT / "examples/hypothetical-demand-packaging.json").read_bytes()
DEMAND = (ROOT / "examples/hypothetical-demand-grid.json").read_bytes()


class BundleCommandTests(unittest.TestCase):
    def run_cli(self, *arguments):
        return subprocess.run(
            [sys.executable, "-m", "circular_economy_lab", *map(str, arguments)],
            cwd=ROOT, capture_output=True, timeout=15,
        )

    def test_normal_bundle_command_recovers_and_replays_each_report_kind(self):
        cases = (
            ("compare", build_report(BASE), [BASE]),
            ("wash-sensitivity", build_wash_report(BASE, WASH), [BASE, WASH]),
            ("demand-sensitivity", build_demand_report(DEMAND_BASE, DEMAND), [DEMAND_BASE, DEMAND]),
        )
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            for command, report, inputs in cases:
                with self.subTest(command=command):
                    raw = encode_report(report)
                    source = parent / (command + ".json")
                    source.write_bytes(raw)
                    archive = parent / (command + ".zip")
                    result = self.run_cli("bundle-report", source, "--output", archive)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout, b"")
                    self.assertEqual(result.stderr, b"")
                    copied = parent / (command + "-copy.zip")
                    again = self.run_cli("bundle-report", source, "--output", copied)
                    self.assertEqual(again.returncode, 0, again.stderr)
                    self.assertEqual(archive.read_bytes(), copied.read_bytes())
                    with ZipFile(archive) as packed:
                        self.assertIsNone(packed.testzip())
                        self.assertEqual(packed.read("report.json"), raw)
                        manifest = json.loads(packed.read("manifest.json"))
                        names = ["inputs/base.json"] + (["inputs/grid.json"] if len(inputs) == 2 else [])
                        self.assertEqual(manifest["replay"]["command"], [
                            "circular-economy-lab", command, *names, "--output", "replayed-report.json",
                        ])
                        recovered = []
                        for index, (name, original) in enumerate(zip(names, inputs)):
                            self.assertEqual(packed.read(name), original)
                            path = parent / (command + f"-input-{index}.json")
                            path.write_bytes(packed.read(name))
                            recovered.append(path)
                        receipt = json.loads(packed.read("verification.json"))
                        self.assertEqual(receipt["report"]["sha256"], hashlib.sha256(raw).hexdigest())
                    replay = self.run_cli(command, *recovered)
                    self.assertEqual(replay.returncode, 0, replay.stderr)
                    self.assertEqual(replay.stdout, raw)
                    self.assertEqual(source.read_bytes(), raw)
                    if os.name == "posix":
                        self.assertEqual(stat.S_IMODE(archive.stat().st_mode) & 0o077, 0)
            self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])

    def test_output_is_required_and_format_options_cannot_emit_binary_stdout(self):
        for arguments in (
            ["bundle-report", "does-not-exist.json"],
            ["bundle-report", "does-not-exist.json", "--format", "json", "--output", "unused.zip"],
        ):
            result = self.run_cli(*arguments)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")
            self.assertNotIn(b"Traceback", result.stderr)
        help_result = self.run_cli("bundle-report", "--help")
        self.assertEqual(help_result.returncode, 0)
        self.assertIn(b"New-only ZIP", help_result.stdout)
        self.assertIn(b"5,000,000", help_result.stdout)

    def test_invalid_altered_oversized_or_nonregular_reports_create_no_archive(self):
        altered = build_report(BASE)
        altered["reusable_sensitivity"][0]["cost"]["exact"] = "0"
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            source = parent / "report.json"
            target = parent / "must-not-exist.zip"
            for raw in (b"not JSON", b"[]", b"PK\x03\x04", encode_report(altered), b" " * (MAX_REPORT_BYTES + 1)):
                source.write_bytes(raw)
                result = self.run_cli("bundle-report", source, "--output", target)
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
                result = self.run_cli("bundle-report", path, "--output", target)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, b"")
                self.assertNotIn(b"Traceback", result.stderr)
                self.assertFalse(target.exists())
            self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])

    def test_input_aliases_existing_archives_and_missing_parents_are_preserved(self):
        raw = encode_report(build_report(BASE))
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            source = parent / "report.json"
            source.write_bytes(raw)
            existing = parent / "existing.zip"
            existing.write_bytes(b"keep existing archive")
            hardlink = parent / "alias.json"
            os.link(source, hardlink)
            symlink = parent / "link.json"
            symlink.symlink_to(source)
            dangling = parent / "dangling.zip"
            dangling.symlink_to(parent / "absent.zip")
            targets = (source, existing, hardlink, symlink, dangling, parent, parent / "missing" / "report.zip")
            for target in targets:
                result = self.run_cli("bundle-report", source, "--output", target)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, b"")
                self.assertNotIn(b"Traceback", result.stderr)
            self.assertEqual(source.read_bytes(), raw)
            self.assertEqual(hardlink.read_bytes(), raw)
            self.assertEqual(existing.read_bytes(), b"keep existing archive")
            self.assertTrue(symlink.is_symlink())
            self.assertTrue(dangling.is_symlink())
            self.assertFalse((parent / "absent.zip").exists())
            self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])

    def test_staging_failures_and_competing_writer_never_publish_partial_zip(self):
        raw = encode_report(build_report(BASE))
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            source = parent / "report.json"
            source.write_bytes(raw)
            target = parent / "bundle.zip"
            for operation in ("fsync", "link"):
                with patch(f"circular_economy_lab.files.os.{operation}", side_effect=OSError("injected failure")), redirect_stderr(io.StringIO()):
                    self.assertEqual(main(["bundle-report", str(source), "--output", str(target)]), 1)
                self.assertFalse(target.exists())
                self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])
            link = os.link
            def competing_writer(staged, destination):
                target.write_bytes(b"other writer")
                return link(staged, destination)
            with patch("circular_economy_lab.files.os.link", side_effect=competing_writer), redirect_stderr(io.StringIO()):
                self.assertEqual(main(["bundle-report", str(source), "--output", str(target)]), 1)
            self.assertEqual(target.read_bytes(), b"other writer")
            self.assertEqual(source.read_bytes(), raw)
            self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
