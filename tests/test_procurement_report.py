"""End-to-end checks for the single-input procurement limits workflow."""

import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from circular_economy_lab import procurement_report
from circular_economy_lab.bundle import build_reproduction_bundle
from circular_economy_lab.csv_export import export_report_csv
from circular_economy_lab.inputs import InputError, MAX_INPUT_BYTES
from circular_economy_lab.lifespan_report import build_lifespan_report
from circular_economy_lab.procurement_report import build_procurement_report, encode_procurement_report
from circular_economy_lab.report import build_report, encode_report
from circular_economy_lab.verification import verify_report

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = (ROOT / "examples/hypothetical-packaging.json").read_bytes()


def csv_cases(saved):
    text = export_report_csv(saved).decode("ascii")
    return list(csv.DictReader(StringIO(text, newline="")))


class ProcurementReportTests(unittest.TestCase):
    def test_verdict_and_both_limits_precede_the_complete_original_comparison(self):
        data = json.loads(EXAMPLE)
        data.update(name="=Untrusted Ω\nline", lifespans=[100, 25], currency="CAD")
        raw = (json.dumps(data, ensure_ascii=False) + "\r\n").encode()
        report = build_procurement_report(raw)
        self.assertEqual(report["base"], build_report(raw))
        self.assertEqual(report["supplied"]["cost"]["unit"], "CAD/container")
        self.assertEqual(report["supplied"]["emissions"]["exact"], "2")
        review = encode_procurement_report(report, text=True).decode("ascii")
        summary, original = review.split("ORIGINAL COMPARISON AND INPUT\n")
        self.assertIn('Data kind: "hypothetical"', summary)
        self.assertIn("Order allowance after washing: 100 CAD", summary)
        self.assertIn("Order allowance after washing: 40 kg CO2e", summary)
        self.assertEqual([line.split() for line in summary.splitlines()
                          if line.strip()[:1].isdigit()], [
            ["100", "10", "Yes", "Yes", "Yes"], ["25", "40", "No", "No", "No"],
            ["100", "10", "10", "10", "0"], ["25", "40", "5/2", "2.5", "-15/2"],
            ["100", "10", "4", "4", "2"], ["25", "40", "1", "1", "-1"],
        ])
        self.assertEqual(json.loads(original.splitlines()[-1]).encode(), raw)
        self.assertIn(sha256(raw).hexdigest(), original)
        self.assertNotIn(b"Untrusted", export_report_csv(encode_procurement_report(report)))

    def test_verified_bundle_recovers_one_source_and_replays_exactly(self):
        raw = EXAMPLE.replace(b"\n", b"\r\n")
        saved = encode_procurement_report(build_procurement_report(raw))
        receipt = verify_report(saved)
        self.assertEqual(receipt["report"]["type"], "procurement_limits")
        self.assertEqual(receipt["embedded_inputs"], [
            {"role": "base", "sha256": sha256(raw).hexdigest(), "bytes": len(raw)}
        ])
        with ZipFile(BytesIO(build_reproduction_bundle(saved))) as bundle:
            self.assertNotIn("inputs/grid.json", bundle.namelist())
            self.assertEqual(bundle.read("report.json"), saved)
            self.assertEqual(json.loads(bundle.read("manifest.json"))["replay"]["command"], [
                "circular-economy-lab", "procurement-limits", "inputs/base.json",
                "--output", "replayed-report.json",
            ])
            recovered = bundle.read("inputs/base.json")
            self.assertEqual(recovered, raw)
            self.assertEqual(encode_procurement_report(build_procurement_report(recovered)), saved)

    def test_csv_separates_per_order_values_exact_limits_and_floored_inputs(self):
        data = json.loads(EXAMPLE)
        data.update(service_uses=5, lifespans=[2, 1])
        data["single_use"]["acquisition_cost"] = "1.05"
        raw = json.dumps(data).encode()
        saved = encode_procurement_report(build_procurement_report(raw))
        rows = csv_cases(saved)
        self.assertEqual(len(rows), 33 + 2 * 16)
        for row in rows:
            self.assertEqual(row["report_sha256"], "sha256:" + sha256(saved).hexdigest())
            self.assertEqual(row["base_input_sha256"], "sha256:" + sha256(raw).hexdigest())
            self.assertEqual((row["grid_input_sha256"], row["grid_provenance_kind"]), ("", ""))
            self.assertEqual(row["base_provenance_kind"], "hypothetical")
        first = {r["metric"]: (r["value_exact"], r["unit"]) for r in rows
                 if r["scope"] == "procurement_limit" and r["case_id"] == "1"}
        self.assertEqual(len(first), 16)
        self.assertEqual(first["reusable.containers_purchased"], ("exact:3", "containers"))
        self.assertEqual(first["cost.supplied"], ("exact:10", "USD/container"))
        self.assertEqual(first["cost.allowance"], ("exact:5", "USD"))
        self.assertEqual(first["cost.ceiling"], ("exact:5/3", "USD/container"))
        self.assertEqual(first["cost.input_limit"], ("exact:833333333333/500000000000", "USD/container"))
        self.assertEqual(first["cost.headroom"], ("exact:-25/3", "USD/container"))
        self.assertEqual(first["emissions.ceiling"], ("exact:1/15", "kg CO2e/container"))
        self.assertEqual(first["meets_both"], ("exact:0", "indicator"))
        self.assertEqual([r["lifespan_service_uses"] for r in rows
                          if r["metric"] == "meets_both"], ["2", "1"])

    def test_washing_deficit_and_zero_ceiling_remain_distinct_in_both_exports(self):
        data = json.loads(EXAMPLE)
        data.update(service_uses=1, lifespans=[1])
        data["single_use"].update(acquisition_cost="0.049999999999", embodied_kg_co2e="0.01")
        data["reusable"].update(acquisition_cost="0", embodied_kg_co2e="0")
        report = build_procurement_report(json.dumps(data).encode())
        review = encode_procurement_report(report, text=True)
        self.assertIn(b"Infeasible", review)
        self.assertIn(b"-1/1000000000000 USD", review)
        rows = csv_cases(encode_procurement_report(report))
        limits = {r["metric"]: r["value_exact"] for r in rows if r["scope"] == "procurement_limit"}
        self.assertEqual(len(limits), 14)
        self.assertEqual(limits["cost.attainable"], "exact:0")
        self.assertNotIn("cost.ceiling", limits)
        self.assertNotIn("cost.input_limit", limits)
        self.assertEqual(limits["cost.headroom"], "exact:-1/1000000000000")
        self.assertEqual(limits["emissions.attainable"], "exact:1")
        self.assertEqual(limits["emissions.ceiling"], "exact:0")
        self.assertEqual(limits["emissions.input_limit"], "exact:0")
        self.assertEqual(limits["emissions.meets_target"], "exact:1")
        self.assertEqual(limits["meets_both"], "exact:0")

    def test_complete_verification_blocks_old_labels_and_altered_quantities(self):
        saved = encode_procurement_report(build_procurement_report(EXAMPLE))
        for version in ("0.4.0", "0.5.0", "0.6.0", "0.7.0", "0.8.0"):
            report = json.loads(saved)
            report["tool"]["version"] = report["base"]["tool"]["version"] = version
            with self.subTest(version=version), self.assertRaises(InputError):
                verify_report(encode_report(report))
        for edit in (
            lambda r: r["limits"][0]["cost"].update(input_limit="2.500000000001"),
            lambda r: r["limits"][0]["cost"]["ceiling"].update(exact="10/4"),
            lambda r: r["limits"][1]["emissions"]["headroom"].update(decimal="2.000001"),
            lambda r: r["supplied"]["emissions"].update(unit="kg CO2e"),
            lambda r: r["limits"][0].update(meets_both=0),
            lambda r: r["limits"][0]["emissions"].update(meets_target=0),
            lambda r: r["limits"].reverse(),
            lambda r: r["limit_notes"].clear(),
            lambda r: r["base"]["tool"].update(version="0.8.0"),
            lambda r: r.update(grid_input=r["base"]["input"]),
        ):
            report = json.loads(saved)
            edit(report)
            for operation in (verify_report, export_report_csv, build_reproduction_bundle):
                with self.subTest(edit=edit, operation=operation), self.assertRaises(InputError):
                    operation(encode_report(report))

    def test_previous_lifespan_artifact_still_matches_the_released_bytes(self):
        # Digest captured from the unmodified 0.8.0 CLI at 2530807.
        report = build_lifespan_report(EXAMPLE)
        report["tool"]["version"] = report["base"]["tool"]["version"] = "0.8.0"
        previous = encode_report(report)
        self.assertEqual(sha256(previous).hexdigest(),
                         "4ed6f2a2cb3d61b609324bf2d7eb2b98537d9b19fa8986de19e2466e3b5c49d6")
        self.assertEqual(verify_report(previous)["report"]["producer_version"], "0.8.0")

    def test_input_and_rendering_bounds_are_inclusive(self):
        data = json.loads(EXAMPLE)
        data.update(lifespans=list(range(1, 33)), service_uses=1_000_000_000)
        raw = json.dumps(data).encode().ljust(MAX_INPUT_BYTES)
        report = build_procurement_report(raw)
        self.assertEqual(len(report["limits"]), 32)
        with self.assertRaises(InputError):
            build_procurement_report(raw + b" ")
        for text in (False, True):
            payload = encode_procurement_report(report, text=text)
            self.assertLess(len(payload), 5_000_000)
            with patch.object(procurement_report, "MAX_PROCUREMENT_REPORT_BYTES", len(payload)):
                self.assertEqual(encode_procurement_report(report, text=text), payload)
            with patch.object(procurement_report, "MAX_PROCUREMENT_REPORT_BYTES", len(payload) - 1):
                with self.assertRaises(InputError):
                    encode_procurement_report(report, text=text)


class ProcurementCLITests(unittest.TestCase):
    def run_cli(self, source, *args):
        result = subprocess.run(
            [sys.executable, "-m", "circular_economy_lab", "procurement-limits", source, *args],
            cwd=ROOT, capture_output=True, timeout=10,
        )
        self.assertNotIn(b"Traceback", result.stderr)
        return result

    def test_real_command_default_text_and_no_overwrite(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "input.json"
            source.write_bytes(EXAMPLE)
            path = Path(directory) / "limits.json"
            expected = encode_procurement_report(build_procurement_report(EXAMPLE))
            default = self.run_cli(source)
            self.assertEqual((default.returncode, default.stdout, default.stderr), (0, expected, b""))
            saved = self.run_cli(source, "--format", "json", "--output", path)
            self.assertEqual((saved.returncode, saved.stdout, saved.stderr), (0, b"", b""))
            self.assertEqual(path.read_bytes(), expected)
            text = self.run_cli(source, "--format", "text")
            self.assertEqual(text.stdout, encode_procurement_report(json.loads(expected), text=True))
            for existing in (source, path):
                self.assertEqual(self.run_cli(source, "--output", existing).returncode, 1)
            self.assertEqual(path.read_bytes(), expected)
            self.assertEqual(source.read_bytes(), EXAMPLE)

    def test_invalid_input_leaves_no_report_or_partial_output(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "input.json"
            source.write_bytes(EXAMPLE.replace(b'"0.15"', b'0.15'))
            dest = Path(directory) / "rejected.txt"
            result = self.run_cli(source, "--format", "text", "--output", dest)
            self.assertEqual((result.returncode, result.stdout), (1, b""))
            self.assertFalse(dest.exists())


if __name__ == "__main__":
    unittest.main()
