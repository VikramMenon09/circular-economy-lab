"""User-facing demand reports, source recovery and publication failures."""

from contextlib import redirect_stderr
from copy import deepcopy
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from circular_economy_lab.cli import main
from circular_economy_lab.demand_sensitivity import build_demand_report
from circular_economy_lab.demand_text import encode_demand_text_report
from circular_economy_lab.inputs import InputError
from circular_economy_lab.report import build_report
from circular_economy_lab.text_report import encode_text_report

ROOT = Path(__file__).resolve().parents[1]
BASE = (ROOT / "examples/hypothetical-demand-packaging.json").read_bytes()
GRID = (ROOT / "examples/hypothetical-demand-grid.json").read_bytes()
QUANTITY = re.compile(
    r'^  ([^:\n]+): exact=([^;\n]+); rounded=([^;\n]+); unit=("[^\n]*")$',
    re.MULTILINE,
)


class DemandTextTests(unittest.TestCase):
    def test_case_labels_bind_every_quantity_to_the_correct_demand_and_comparator(self):
        report = build_demand_report(BASE, GRID)
        unchanged = deepcopy(report)
        text = encode_demand_text_report(report).decode("ascii")
        self.assertEqual(report, unchanged)
        self.assertIn("SAME demand", text)
        self.assertIn("not a time step or cumulative purchase schedule", text)
        self.assertIn("not establish a persistent break-even threshold", text)
        self.assertIn("Base data kind: \"hypothetical\"", text)
        totals = {
            "Total cost": "cost", "Total emissions": "emissions",
            "Cost per service": "cost_per_service",
            "Emissions per service": "emissions_per_service",
        }
        components = {
            "Acquisition cost": "acquisition_cost", "Washing cost": "washing_cost",
            "Embodied emissions": "embodied_emissions", "Washing emissions": "washing_emissions",
        }
        checked = 0
        for case in report["cases"]:
            block = text.split(f"DEMAND CASE {case['case_id']} - EXACT DETAIL\n", 1)[1]
            block = block.split("\nDEMAND CASE ", 1)[0].split("\nDEMAND PROVENANCE", 1)[0]
            rows = {
                label: (exact.removeprefix("+"), rounded.removeprefix("+"), json.loads(unit))
                for label, exact, rounded, unit in QUANTITY.findall(block)
            }
            expected = {
                **{label: case[key] for label, key in totals.items()},
                **{f"Single-use {label.lower()}": case["single_use"][key]
                   for label, key in totals.items()},
                **{label: case["components"][key] for label, key in components.items()},
                **{f"Delta {label.lower()}": case["difference_reusable_minus_single_use"][key]
                   for label, key in totals.items()},
            }
            self.assertEqual(set(rows), set(expected))
            for label, value in expected.items():
                self.assertEqual(rows[label], (value["exact"], value["decimal"], value["unit"]))
                checked += 1
            self.assertIn(f"Service uses (per-service denominator): {case['service_uses']}", block)
            self.assertIn(f"Lifespan (total uses per container): {case['lifespan_service_uses']}", block)
            self.assertIn(f"Reusable containers purchased: {case['containers_purchased']}", block)
            self.assertIn(f"Single-use containers purchased: {case['service_uses']}", block)
        self.assertEqual(checked, 160)
        # Independently worked replenishment example, not just format agreement.
        by_demand = {c["service_uses"]: c for c in report["cases"] if c["lifespan_service_uses"] == 4}
        self.assertEqual(by_demand[4]["cost"]["exact"], "2")
        self.assertEqual(by_demand[4]["single_use"]["cost"]["exact"], "12/5")
        self.assertEqual(by_demand[5]["cost"]["exact"], "4")
        self.assertEqual(by_demand[5]["single_use"]["cost"]["exact"], "3")
        self.assertEqual(by_demand[4]["difference_reusable_minus_single_use"]["cost"]["exact"], "-2/5")
        self.assertEqual(by_demand[5]["difference_reusable_minus_single_use"]["cost"]["exact"], "1")

    def test_source_bytes_provenance_and_base_are_recoverable_without_control_sequences(self):
        data = json.loads(GRID)
        data["service_uses"] = [9, 3, 4]
        data["provenance"]["kind"] = "user_supplied"
        data["provenance"]["description"] = 'Caf\u00e9 <script>\n[link](x)\t\u202e ' * 25
        data["provenance"]["sources"] = ['A "citation" & text']
        grid = json.dumps(data, ensure_ascii=False, indent=2).replace("\n", "\r\n").encode()
        base = BASE.replace(b"\n", b"\r\n")
        report = build_demand_report(base, grid)
        payload = encode_demand_text_report(report)
        self.assertEqual(payload, encode_demand_text_report(build_demand_report(base, grid)))
        text = payload.decode("ascii")
        self.assertIn(encode_text_report(build_report(base)).decode("ascii"), text)
        self.assertIn(hashlib.sha256(base).hexdigest(), text)
        self.assertIn(hashlib.sha256(grid).hexdigest(), text)
        self.assertEqual(json.loads(text.splitlines()[-1]).encode(), grid)
        lines = text.splitlines()
        marker = lines.index("ORIGINAL INPUT - ONE ESCAPED JSON STRING (UNWRAPPED)")
        self.assertEqual(json.loads(lines[marker + 3]).encode(), base)
        self.assertTrue(all(char == "\n" or 32 <= ord(char) < 127 for char in text))
        self.assertNotIn("<script>", text)
        kind_line = next(line for line in lines if line.startswith("Grid assumptions kind: "))
        self.assertEqual(json.loads(kind_line.split(": ", 1)[1]), "user_supplied")
        self.assertIn("ORIGINAL base demand", text)
        self.assertIn("final line of the complete demand report contains the GRID input", text)
        with patch("circular_economy_lab.demand_text.MAX_DEMAND_REPORT_BYTES", len(payload) - 1):
            with self.assertRaises(InputError):
                encode_demand_text_report(report)
        with patch("circular_economy_lab.demand_text.MAX_DEMAND_REPORT_BYTES", len(payload)):
            self.assertEqual(encode_demand_text_report(report), payload)

    def test_tiny_negative_difference_is_preserved_when_display_rounds_to_zero(self):
        base = json.loads(BASE)
        base["lifespans"] = [1]
        for factors in (base["reusable"], base["single_use"]):
            for key in factors:
                factors[key] = "0"
        base["single_use"]["acquisition_cost"] = "0.000000000001"
        text = encode_demand_text_report(build_demand_report(json.dumps(base).encode(), GRID)).decode()
        self.assertIn('Delta total cost: exact=-3/1000000000000; rounded=0.000000; unit="USD"', text)
        self.assertIn('Delta cost per service: exact=-1/1000000000000; rounded=0.000000; unit="USD/service use"', text)


class DemandCommandTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "circular_economy_lab", *map(str, args)],
            cwd=ROOT, capture_output=True, timeout=10,
        )

    def test_normal_workflow_both_formats_replays_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            base, grid = parent / "base.json", parent / "grid.json"
            base.write_bytes(BASE)
            grid.write_bytes(GRID)
            default = self.run_cli("demand-sensitivity", base, grid)
            self.assertEqual(default.returncode, 0, default.stderr)
            for fmt in ("json", "text"):
                args = ["demand-sensitivity", base, grid, "--format", fmt]
                output = parent / ("report." + fmt)
                stdout = self.run_cli(*args)
                saved = self.run_cli(*args, "--output", output)
                self.assertEqual(saved.returncode, 0, saved.stderr)
                self.assertEqual(stdout.returncode, 0, stdout.stderr)
                self.assertEqual(saved.stdout, b"")
                self.assertEqual(output.read_bytes(), stdout.stdout)
                if fmt == "json":
                    self.assertEqual(default.stdout, stdout.stdout)
                    report = json.loads(stdout.stdout)
                    recovered_base = report["base"]["input"]["original_json"].encode()
                    recovered_grid = report["grid_input"]["original_json"].encode()
                else:
                    lines = stdout.stdout.decode().splitlines()
                    marker = lines.index("ORIGINAL INPUT - ONE ESCAPED JSON STRING (UNWRAPPED)")
                    recovered_base = json.loads(lines[marker + 3]).encode()
                    recovered_grid = json.loads(lines[-1]).encode()
                self.assertEqual(recovered_base, BASE)
                self.assertEqual(recovered_grid, GRID)
                base.write_bytes(recovered_base)
                grid.write_bytes(recovered_grid)
                replay = self.run_cli(*args)
                self.assertEqual(replay.returncode, 0, replay.stderr)
                self.assertEqual(replay.stdout, stdout.stdout)
                refusal = self.run_cli(*args, "--output", output)
                self.assertEqual(refusal.returncode, 1)
                self.assertEqual(output.read_bytes(), stdout.stdout)
            self.assertEqual(base.read_bytes(), BASE)
            self.assertEqual(grid.read_bytes(), GRID)
            self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])

    def test_input_aliases_invalid_grid_and_missing_parent_leave_sources_intact(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            base, grid = parent / "base.json", parent / "grid.json"
            base.write_bytes(BASE)
            grid.write_bytes(GRID)
            for source in (base, grid):
                alias = parent / ("alias-" + source.name)
                os.link(source, alias)
                symlink = parent / ("link-" + source.name)
                symlink.symlink_to(source)
                for target in (source, alias, symlink, parent / "missing" / "report"):
                    result = self.run_cli("demand-sensitivity", base, grid, "--output", target)
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, b"")
                    self.assertNotIn(b"Traceback", result.stderr)
            self.assertEqual(base.read_bytes(), BASE)
            self.assertEqual(grid.read_bytes(), GRID)
            data = json.loads(GRID)
            data["service_uses"] = [4, 4]
            bad = json.dumps(data).encode()
            grid.write_bytes(bad)
            for fmt in ("json", "text"):
                output = parent / ("invalid." + fmt)
                result = self.run_cli("demand-sensitivity", base, grid, "--format", fmt, "--output", output)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, b"")
                self.assertNotIn(b"Traceback", result.stderr)
                self.assertFalse(output.exists())
            self.assertEqual(base.read_bytes(), BASE)
            self.assertEqual(grid.read_bytes(), bad)
            self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])

    def test_failed_publication_and_output_cap_create_no_final_file(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report.txt"
            args = ["demand-sensitivity", str(ROOT / "examples/hypothetical-demand-packaging.json"),
                    str(ROOT / "examples/hypothetical-demand-grid.json"), "--format", "text", "--output", str(output)]
            for target, injected in (
                ("circular_economy_lab.files.os.link", OSError("injected link failure")),
                ("circular_economy_lab.demand_text.MAX_DEMAND_REPORT_BYTES", 1),
            ):
                context = patch(target, side_effect=injected) if isinstance(injected, Exception) else patch(target, injected)
                with context, redirect_stderr(io.StringIO()) as errors:
                    self.assertEqual(main(args), 1)
                self.assertIn("error:", errors.getvalue())
                self.assertEqual(list(Path(directory).iterdir()), [])

    @unittest.skipUnless(os.name == "posix", "POSIX closed output descriptor")
    def test_closed_stdout_fails_cleanly(self):
        launch = "import os,sys;os.close(1);os.execv(sys.executable,[sys.executable,'-m','circular_economy_lab','demand-sensitivity',*sys.argv[1:]])"
        result = subprocess.run(
            [sys.executable, "-c", launch, str(ROOT / "examples/hypothetical-demand-packaging.json"),
             str(ROOT / "examples/hypothetical-demand-grid.json"), "--format", "text"],
            cwd=ROOT, capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"Standard output is closed", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
