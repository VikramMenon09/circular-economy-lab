import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from circular_economy_lab.files import publish_new, read_input
from circular_economy_lab.inputs import InputError, MAX_INPUT_BYTES
from circular_economy_lab.report import build_report, encode_report

ROOT = Path(__file__).resolve().parents[1]
RAW = (ROOT / "examples/hypothetical-packaging.json").read_bytes()


class ReportAndFileTests(unittest.TestCase):
    def test_report_is_byte_deterministic_and_recovers_original_input(self):
        report = build_report(RAW)
        self.assertEqual(report["input"]["original_json"].encode("utf-8"), RAW)
        self.assertEqual(report["input"]["sha256"], hashlib.sha256(RAW).hexdigest())
        self.assertEqual(encode_report(report), encode_report(build_report(RAW)))
        alternate = RAW.replace(b"\n", b"\r\n")
        self.assertNotEqual(
            build_report(alternate)["input"]["sha256"], report["input"]["sha256"]
        )
        self.assertEqual(build_report(alternate)["single_use"], report["single_use"])

    def test_file_read_rejects_size_over_limit_and_nonregular_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            source = parent / "oversized.json"
            source.write_bytes(b" " * (MAX_INPUT_BYTES + 1))
            with self.assertRaises(InputError):
                read_input(source)
            with self.assertRaises((InputError, OSError)):
                read_input(parent)
            if hasattr(os, "mkfifo"):
                fifo = parent / "pipe"
                os.mkfifo(fifo)
                with self.assertRaises(InputError):
                    read_input(fifo)

    def test_new_report_is_complete_and_existing_destinations_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            target = parent / "report.json"
            publish_new(target, b'{"complete": true}\n')
            self.assertEqual(json.loads(target.read_bytes()), {"complete": True})
            with self.assertRaises(FileExistsError):
                publish_new(target, b"replacement")
            self.assertEqual(target.read_bytes(), b'{"complete": true}\n')
            self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])

    @unittest.skipUnless(os.name == "posix", "POSIX permission bits")
    def test_published_report_does_not_grant_group_or_other_access(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "private-report.json"
            publish_new(target, b'{"private": true}\n')
            self.assertEqual(stat.S_IMODE(target.stat().st_mode) & 0o077, 0)

    def test_existing_symlinks_and_source_hardlink_aliases_are_never_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            source = parent / "source.json"
            source.write_bytes(RAW)
            hardlink = parent / "hardlink.json"
            os.link(source, hardlink)
            symlink = parent / "symlink.json"
            symlink.symlink_to(source)
            dangling = parent / "dangling.json"
            dangling.symlink_to(parent / "absent")
            for target in (source, hardlink, symlink, dangling, parent):
                with (
                    self.subTest(target=target.name),
                    self.assertRaises(FileExistsError),
                ):
                    publish_new(target, b"replacement")
            self.assertEqual(source.read_bytes(), RAW)
            self.assertTrue(dangling.is_symlink())
            self.assertFalse((parent / "absent").exists())

    def test_competing_writer_wins_without_our_report_replacing_it(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            target = parent / "report.json"
            real_link = os.link

            def competing_link(source, destination):
                target.write_bytes(b"other writer")
                return real_link(source, destination)

            with patch(
                "circular_economy_lab.files.os.link", side_effect=competing_link
            ):
                with self.assertRaises(FileExistsError):
                    publish_new(target, b"our complete report")
            self.assertEqual(target.read_bytes(), b"other writer")
            self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])

    def test_staging_and_link_failures_leave_no_final_or_temporary_report(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            for operation in ("fsync", "link"):
                target = parent / f"{operation}.json"
                with self.subTest(operation=operation):
                    with patch(
                        f"circular_economy_lab.files.os.{operation}",
                        side_effect=OSError("injected failure"),
                    ):
                        with self.assertRaises(OSError):
                            publish_new(target, b"complete report")
                    self.assertFalse(target.exists())
                    self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])


class CommandTests(unittest.TestCase):
    def run_cli(self, *arguments):
        return subprocess.run(
            [sys.executable, "-m", "circular_economy_lab", *map(str, arguments)],
            cwd=ROOT,
            capture_output=True,
            check=False,
            timeout=10,
        )

    def test_normal_entry_point_stdout_and_new_report_match(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            source = parent / "input.json"
            output = parent / "report.json"
            source.write_bytes(RAW)
            stdout = self.run_cli("compare", source)
            saved = self.run_cli("compare", source, "--output", output)
            self.assertEqual(stdout.returncode, 0, stdout.stderr)
            self.assertEqual(saved.returncode, 0, saved.stderr)
            self.assertEqual(saved.stdout, b"")
            self.assertEqual(stdout.stdout, output.read_bytes())
            self.assertEqual(source.read_bytes(), RAW)
            self.assertEqual(
                json.loads(stdout.stdout)["single_use"]["cost"]["exact"], "150"
            )

    def test_invalid_input_creates_nothing_and_does_not_write_stdout(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            source = parent / "input.json"
            output = parent / "report.json"
            source.write_bytes(b'{"schema_version": true}')
            result = self.run_cli("compare", source, "--output", output)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, b"")
            self.assertNotIn(b"Traceback", result.stderr)
            self.assertFalse(output.exists())
            self.assertEqual(source.read_bytes(), b'{"schema_version": true}')

    def test_command_rejects_source_as_output_without_truncation(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.json"
            source.write_bytes(RAW)
            result = self.run_cli("compare", source, "--output", source)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(source.read_bytes(), RAW)
            self.assertEqual(result.stdout, b"")

    @unittest.skipUnless(hasattr(os, "openpty"), "Requires a POSIX pseudo-terminal")
    def test_hung_up_terminal_exits_cleanly_after_generic_output_error(self):
        master, slave = os.openpty()
        os.close(master)
        try:
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "circular_economy_lab",
                    "compare",
                    str(ROOT / "examples/hypothetical-packaging.json"),
                ],
                cwd=ROOT,
                stdout=slave,
                stderr=subprocess.PIPE,
                timeout=10,
            )
        finally:
            os.close(slave)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(b"circular-economy-lab: error:", result.stderr)
        self.assertNotIn(b"Exception ignored", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)

    @unittest.skipUnless(Path("/dev/full").exists(), "Requires /dev/full")
    def test_full_output_device_exits_cleanly_without_shutdown_reflush(self):
        with open("/dev/full", "wb") as full:
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "circular_economy_lab",
                    "compare",
                    str(ROOT / "examples/hypothetical-packaging.json"),
                ],
                cwd=ROOT,
                stdout=full,
                stderr=subprocess.PIPE,
                timeout=10,
            )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(b"circular-economy-lab: error:", result.stderr)
        self.assertNotIn(b"Exception ignored", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)

    @unittest.skipUnless(
        os.name == "posix", "Requires a closed POSIX stdout descriptor"
    )
    def test_stdout_closed_before_python_startup_reports_a_clean_error(self):
        launcher = (
            "import os, sys; os.close(1); "
            "os.execv(sys.executable, [sys.executable, '-m', "
            "'circular_economy_lab', 'compare', sys.argv[1]])"
        )
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                launcher,
                str(ROOT / "examples/hypothetical-packaging.json"),
            ],
            cwd=ROOT,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"Standard output is closed", result.stderr)
        self.assertNotIn(b"Exception ignored", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
