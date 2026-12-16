"""Check review, verification, replay and CSV at fixed-demand boundaries."""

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

from circular_economy_lab import lifespan_report
from circular_economy_lab.bundle import build_reproduction_bundle
from circular_economy_lab.csv_export import export_report_csv
from circular_economy_lab.inputs import InputError, MAX_INPUT_BYTES
from circular_economy_lab.lifespan_report import build_lifespan_report, encode_lifespan_report
from circular_economy_lab.report import build_report
from circular_economy_lab.verification import verify_report

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = (ROOT / "examples/hypothetical-packaging.json").read_bytes()


def rows(raw):
    return list(csv.DictReader(StringIO(export_report_csv(raw).decode("ascii"), newline="")))


class LifespanReportTests(unittest.TestCase):
    def test_review_keeps_source_and_sample_order_separate_from_derived_cases(self):
        data = json.loads(EXAMPLE)
        data.update(name="=untrusted Ω\ncase", lifespans=[101, 5, 1])
        raw = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").replace("\n", "\r\n").encode()
        result = build_lifespan_report(raw)
        self.assertEqual(result["base"], build_report(raw))
        self.assertEqual(result["base"]["input"]["sha256"], sha256(raw).hexdigest())
        review = encode_lifespan_report(result, text=True).decode("ascii")
        self.assertEqual(json.loads(review.splitlines()[-1]).encode(), raw)
        self.assertIn('Data kind: "hypothetical"', review)
        self.assertIn(r"untrusted \u03a9\ncase", review)
        summary = review.split("BOUNDARY - L=", 1)[0].splitlines()
        self.assertEqual([line.split() for line in summary if line.startswith("  ")
                          and line.split()[0] in ("Cost", "Emissions", "Both")], [
            ["Cost", "100"], ["Emissions", "50"], ["Both", "100"],
        ])
        self.assertEqual([line.split() for line in summary if line.strip()[:1].isdigit()], [
            ["49", "21", "110", "2"], ["50", "20", "100", "0"],
            ["99", "11", "10", "-18"], ["100", "10", "0", "-20"],
        ])
        self.assertNotIn(b"untrusted", export_report_csv(encode_lifespan_report(result)))

    def test_verified_bundle_replays_one_exact_input_without_a_grid(self):
        raw = EXAMPLE.replace(b"\n", b"\r\n")
        saved = encode_lifespan_report(build_lifespan_report(raw))
        receipt = verify_report(saved)
        self.assertEqual(receipt["report"]["type"], "lifespan_targets")
        self.assertEqual(receipt["embedded_inputs"], [
            {"role": "base", "sha256": sha256(raw).hexdigest(), "bytes": len(raw)},
        ])
        with ZipFile(BytesIO(build_reproduction_bundle(saved))) as archive:
            self.assertEqual(archive.read("report.json"), saved)
            self.assertEqual(archive.read("inputs/base.json"), raw)
            self.assertNotIn("inputs/grid.json", archive.namelist())
            self.assertNotIn(b"grid.json", archive.read("README.txt"))
            self.assertEqual(json.loads(archive.read("manifest.json"))["replay"]["command"], [
                "circular-economy-lab", "lifespan-targets", "inputs/base.json",
                "--output", "replayed-report.json",
            ])

    def test_impossible_minimum_stays_distinct_from_one_and_from_rounded_zero(self):
        data = json.loads(EXAMPLE)
        data.update(service_uses=1, lifespans=[20])
        data["single_use"].update(acquisition_cost="10.05", embodied_kg_co2e="2.009999999999")
        report = build_lifespan_report(json.dumps(data).encode())
        self.assertEqual(report["minimum_lifespan_service_uses"], {
            "cost": 1, "emissions": None, "both": None,
        })
        review = encode_lifespan_report(report, text=True).decode("ascii")
        self.assertEqual(review.count("Unattainable"), 2)
        self.assertIn("Delta total emissions: exact=+1/1000000000000; rounded=0.000000", review)
        saved = encode_lifespan_report(report)
        exported = rows(saved)
        self.assertEqual([(r["metric"], r["value_exact"], r["unit"]) for r in exported
                          if r["scope"] == "lifespan_target"], [
            ("cost.attainable", "exact:1", "indicator"),
            ("cost.minimum_lifespan", "exact:1", "service uses/container"),
            ("emissions.attainable", "exact:0", "indicator"),
            ("both.attainable", "exact:0", "indicator"),
        ])
        self.assertEqual(len(exported), 5 + 14 + 4 + 14)
        delta, = [r for r in exported if r["scope"] == "lifespan_boundary"
                  and r["metric"] == "difference_reusable_minus_single_use.emissions"]
        self.assertEqual(delta["value_exact"], "exact:1/1000000000000")
        self.assertEqual(delta["value_decimal"], "0.000000")

    def test_csv_binds_each_exact_boundary_to_its_lifespan_and_source(self):
        saved = encode_lifespan_report(build_lifespan_report(EXAMPLE))
        exported = rows(saved)
        self.assertEqual(len(exported), 95)
        for row in exported:
            self.assertEqual(row["report_sha256"], "sha256:" + sha256(saved).hexdigest())
            self.assertEqual(row["base_input_sha256"], "sha256:" + sha256(EXAMPLE).hexdigest())
            self.assertEqual(row["grid_input_sha256"], "")
            self.assertEqual(row["grid_provenance_kind"], "")
            self.assertEqual(row["service_uses"], "1000")
        for i, (life, cost, emissions) in enumerate(
            [(49, 260, 52), (50, 250, 50), (99, 160, 32), (100, 150, 30)], 1
        ):
            case = [r for r in exported if r["scope"] == "lifespan_boundary"
                    and r["case_id"] == str(i)]
            self.assertEqual({r["lifespan_service_uses"] for r in case}, {str(life)})
            values = {r["metric"]: (r["value_exact"], r["unit"]) for r in case}
            self.assertEqual(len(values), 14)
            self.assertEqual(values["reusable.cost"], (f"exact:{cost}", "USD"))
            self.assertEqual(values["reusable.emissions"], (f"exact:{emissions}", "kg CO2e"))

    def test_old_labels_cannot_claim_new_results_and_tampering_fails_before_export(self):
        saved = encode_lifespan_report(build_lifespan_report(EXAMPLE))
        changed = []
        for version in ("0.4.0", "0.5.0", "0.6.0", "0.7.0"):
            report = json.loads(saved)
            report["tool"]["version"] = report["base"]["tool"]["version"] = version
            changed.append(report)
        for edit in (
            lambda r: r["minimum_lifespan_service_uses"].update(both=None),
            lambda r: r["minimum_lifespan_service_uses"].update(cost=99),
            lambda r: r["boundary_cases"].reverse(),
            lambda r: r["boundary_cases"][0]["cost"].update(exact="259"),
            lambda r: r["boundary_cases"][0]["emissions"].update(unit="g CO2e"),
            lambda r: r["base"]["input"].update(sha256="0" * 64),
            lambda r: r["base"]["tool"].update(version="0.7.0"),
            lambda r: r.update(grid_input=r["base"]["input"]),
            lambda r: r["target_notes"].clear(),
        ):
            report = json.loads(saved)
            edit(report)
            changed.append(report)
        for index, item in enumerate(changed):
            for consumer in (verify_report, export_report_csv, build_reproduction_bundle):
                with self.subTest(index=index, consumer=consumer.__name__), self.assertRaises(InputError):
                    consumer(json.dumps(item).encode())

    def test_limits_apply_to_recovered_source_and_both_complete_views(self):
        padded = EXAMPLE.ljust(MAX_INPUT_BYTES)
        result = build_lifespan_report(padded)
        self.assertEqual(verify_report(encode_lifespan_report(result))["embedded_inputs"][0]["bytes"],
                         MAX_INPUT_BYTES)
        with self.assertRaises(InputError):
            build_lifespan_report(padded + b" ")
        for text in (True, False):
            payload = encode_lifespan_report(result, text=text)
            with patch.object(lifespan_report, "MAX_LIFESPAN_REPORT_BYTES", len(payload)):
                self.assertEqual(encode_lifespan_report(result, text=text), payload)
            with patch.object(lifespan_report, "MAX_LIFESPAN_REPORT_BYTES", len(payload) - 1):
                with self.assertRaises(InputError):
                    encode_lifespan_report(result, text=text)


class LifespanCommandTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "circular_economy_lab", "lifespan-targets", *args],
            cwd=ROOT, capture_output=True, timeout=10,
        )

    def test_stdout_and_new_file_agree_and_source_aliases_are_preserved(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "data.json"
            source.write_bytes(EXAMPLE)
            alias = Path(directory) / "alias"
            alias.symlink_to(source)
            for form in ("json", "text"):
                target = Path(directory) / ("result." + form)
                args = [source, "--format", form]
                shown = self.run_cli(*args)
                saved = self.run_cli(*args, "--output", target)
                self.assertEqual(shown.returncode, 0, shown.stderr)
                self.assertEqual(saved.returncode, 0, saved.stderr)
                self.assertEqual(saved.stdout, b"")
                self.assertEqual(shown.stdout, target.read_bytes())
                if form == "json":
                    self.assertEqual(shown.stdout, self.run_cli(source).stdout)
                    self.assertEqual(verify_report(shown.stdout)["result"], "verified")
                else:
                    self.assertEqual(json.loads(shown.stdout.splitlines()[-1]).encode(), EXAMPLE)
                for existing in (source, alias, target):
                    failure = self.run_cli(*args, "--output", existing)
                    self.assertEqual(failure.returncode, 1)
                    self.assertEqual(failure.stdout, b"")
                    self.assertNotIn(b"Traceback", failure.stderr)
                self.assertTrue(alias.is_symlink())
                self.assertEqual(source.read_bytes(), EXAMPLE)
                self.assertEqual(target.read_bytes(), shown.stdout)

    def test_invalid_demand_or_extra_grid_never_publishes(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "source.json"
            target = Path(directory) / "out"
            for invalid in (b'{"service_uses":1,"service_uses":2}',
                            EXAMPLE.replace(b'"service_uses": 1000', b'"service_uses": true'),
                            EXAMPLE.ljust(MAX_INPUT_BYTES + 1), b"\xff"):
                source.write_bytes(invalid)
                failure = self.run_cli(source, "--output", target)
                self.assertEqual(failure.returncode, 1)
                self.assertEqual(failure.stdout, b"")
                self.assertNotIn(b"Traceback", failure.stderr)
                self.assertFalse(target.exists())
                self.assertEqual(source.read_bytes(), invalid)
            source.write_bytes(EXAMPLE)
            self.assertEqual(self.run_cli(source, source, "--output", target).returncode, 2)
            self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
