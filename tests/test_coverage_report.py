"""End-to-end coverage of the range report, evidence and verified companions."""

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

from circular_economy_lab import coverage_report
from circular_economy_lab.bundle import build_reproduction_bundle
from circular_economy_lab.coverage_report import build_coverage_report, encode_coverage_report
from circular_economy_lab.csv_export import export_report_csv
from circular_economy_lab.inputs import InputError, MAX_INPUT_BYTES
from circular_economy_lab.procurement_report import build_procurement_report
from circular_economy_lab.report import build_report, encode_report
from circular_economy_lab.verification import verify_report

ROOT = Path(__file__).resolve().parents[1]
BASE = (ROOT / "examples/hypothetical-demand-packaging.json").read_bytes()
GRID = (ROOT / "examples/hypothetical-demand-grid.json").read_bytes()


def grid(sizes):
    return json.dumps({**json.loads(GRID), "service_uses": sizes}).encode()


def rows(raw):
    return list(csv.DictReader(StringIO(export_report_csv(raw).decode("ascii"), newline="")))


class CoverageReportTests(unittest.TestCase):
    def test_sparse_grid_counts_unlisted_sizes_and_explains_first_replacement(self):
        report = build_coverage_report(BASE, GRID)
        self.assertEqual(report["base"], build_report(BASE))
        self.assertEqual(report["grid"], {
            "service_uses": [3, 4, 5, 8, 9],
            "lower_service_uses": 3, "upper_service_uses": 9, "order_size_count": 7,
        })
        short, long = report["coverage"]
        self.assertEqual(short["both"]["matching_share"], {
            "exact": "3/7", "decimal": "0.428571", "unit": "share of order sizes",
        })
        self.assertEqual(long["both"]["matching_share"]["exact"], "6/7")
        self.assertEqual(long["joint_reversal"], [])
        before, after = short["joint_reversal"]
        # 1 and 2 purchases at USD 2 each versus 4 and 5 at USD 0.60.
        self.assertEqual((before["service_uses"], before["containers_purchased"]), (4, 1))
        self.assertEqual((after["service_uses"], after["containers_purchased"]), (5, 2))
        self.assertEqual(before["cost_difference"]["exact"], "-2/5")
        self.assertEqual(after["cost_difference"]["exact"], "1")
        self.assertEqual(before["emissions_difference"]["exact"], "-1/5")
        self.assertEqual(after["emissions_difference"]["exact"], "1/2")

    def test_only_grid_extremes_set_bounds_and_the_base_can_be_outside(self):
        other = json.dumps({**json.loads(BASE), "service_uses": 900}).encode()
        sparse = build_coverage_report(other, grid([9, 3]))
        dense = build_coverage_report(BASE, grid([5, 8, 4, 3, 6, 9, 7]))
        self.assertEqual(sparse["base"]["service_uses"], 900)
        self.assertEqual(sparse["grid"]["service_uses"], [9, 3])
        self.assertEqual(sparse["coverage"], dense["coverage"])
        self.assertNotEqual(sparse["grid_input"]["sha256"], dense["grid_input"]["sha256"])

    def test_one_target_can_reverse_while_the_other_still_matches(self):
        data = json.loads(BASE)
        data["reusable"]["embodied_kg_co2e"] = "0"
        data["reusable"]["wash_kg_co2e_per_use"] = "0.3"
        case = build_coverage_report(json.dumps(data).encode(), GRID)["coverage"][0]
        self.assertEqual(case["emissions"]["matching_count"], 7)
        self.assertEqual(case["both"]["matching_count"], 3)
        self.assertIsNone(case["emissions"]["first_miss_after_match"])
        self.assertEqual(case["joint_reversal"][1]["emissions_difference"]["exact"], "0")

    def test_single_size_and_missing_boundaries_do_not_turn_into_zero_demand(self):
        report = build_coverage_report(BASE, grid([5]))
        first, second = report["coverage"]
        self.assertEqual(first["both"]["matching_share"]["exact"], "0")
        self.assertIsNone(first["both"]["first_match"])
        self.assertEqual(second["both"]["matching_share"]["exact"], "1")
        self.assertEqual(second["both"]["first_match"], 5)
        self.assertIsNone(second["both"]["first_miss_after_match"])
        csv_rows = rows(encode_coverage_report(report))
        metrics = {r["metric"]: r["value_exact"] for r in csv_rows
                   if r["scope"] == "demand_coverage" and r["case_id"] == "1"}
        self.assertEqual(metrics["both.matching_count"], "exact:0")
        self.assertEqual(metrics["both.has_reversal"], "exact:0")
        for key in ("first_match", "first_miss_after_match", "last_match"):
            self.assertNotIn("both." + key, metrics)
        self.assertFalse(any(r["scope"] == "demand_reversal" for r in csv_rows))

    def test_exact_utf8_inputs_and_different_provenance_survive_both_views(self):
        data = json.loads(GRID)
        data["provenance"].update(kind="user_supplied", description="=Untrusted été")
        raw = json.dumps(data, ensure_ascii=False, indent=2).replace("\n", "\r\n").encode()
        base = BASE + b" \n"
        report = build_coverage_report(base, raw)
        self.assertEqual(report["grid_provenance"], data["provenance"])
        self.assertEqual(report["base"]["provenance"]["kind"], "hypothetical")
        saved = encode_coverage_report(report)
        self.assertEqual(saved, encode_coverage_report(build_coverage_report(base, raw)))
        receipt = verify_report(saved)
        self.assertEqual(receipt["embedded_inputs"], [
            {"role": role, "bytes": len(value), "sha256": sha256(value).hexdigest()}
            for role, value in (("base", base), ("grid", raw))
        ])
        text = encode_coverage_report(report, text=True).decode("ascii")
        self.assertIn("3/7", text)
        self.assertIn("Cost difference: exact=-2/5", text)
        lines = text.splitlines()
        marker = lines.index("ORIGINAL INPUT - ONE ESCAPED JSON STRING (UNWRAPPED)")
        self.assertEqual(json.loads(lines[marker + 3]).encode(), base)
        self.assertEqual(json.loads(lines[-1]).encode(), raw)
        self.assertNotIn(b"Untrusted", export_report_csv(saved))
        for row in rows(saved):
            self.assertEqual(row["grid_input_sha256"], "sha256:" + sha256(raw).hexdigest())
            self.assertEqual(row["grid_provenance_kind"], "user_supplied")
            self.assertEqual(row["base_provenance_kind"], "hypothetical")

    def test_verified_csv_separates_interval_context_from_actual_boundary_sizes(self):
        saved = encode_coverage_report(build_coverage_report(BASE, GRID))
        records = rows(saved)
        interval = [r for r in records if r["scope"] == "demand_range"]
        self.assertEqual([r["value_exact"] for r in interval], ["exact:3", "exact:9", "exact:7"])
        self.assertTrue(all(r["service_uses"] == r["lifespan_service_uses"] == "" for r in interval))
        summary = [r for r in records if r["scope"] == "demand_coverage"]
        self.assertTrue(all(r["service_uses"] == "" for r in summary))
        self.assertEqual([r["value_exact"] for r in summary if r["metric"] == "both.has_reversal"],
                         ["exact:1", "exact:0"])
        differences = [r for r in records if r["scope"] == "demand_reversal"
                       and r["metric"] == "difference_reusable_minus_single_use.cost"]
        self.assertEqual([(r["service_uses"], r["value_exact"], r["unit"]) for r in differences],
                         [("4", "exact:-2/5", "USD"), ("5", "exact:1", "USD")])

    def test_forged_summaries_examples_and_source_claims_fail_all_three_consumers(self):
        original = encode_coverage_report(build_coverage_report(BASE, GRID))
        changes = [
            lambda r: r["grid"].update(order_size_count=5),
            lambda r: r["coverage"][0]["both"].update(first_match=True),
            lambda r: r["coverage"][0]["cost"].update(first_miss_after_match=None),
            lambda r: r["coverage"][0]["emissions"]["matching_share"].update(exact="1/3"),
            lambda r: r["coverage"][0]["joint_reversal"].reverse(),
            lambda r: r["coverage"][0]["joint_reversal"][0]["cost_difference"].update(unit="EUR"),
            lambda r: r["grid_provenance"].update(kind="user_supplied"),
            lambda r: r["grid_input"].update(original_json="{}"),
            lambda r: r["base"]["tool"].update(version="0.9.0"),
            lambda r: r["coverage_notes"].clear(),
        ]
        for i, change in enumerate(changes):
            report = json.loads(original)
            change(report)
            for consumer in (verify_report, build_reproduction_bundle, export_report_csv):
                with self.subTest(change=i, consumer=consumer.__name__), self.assertRaises(InputError):
                    consumer(encode_report(report))

    def test_preserves_real_previous_procurement_output_and_rejects_backdated_coverage(self):
        raw = (ROOT / "examples/hypothetical-packaging.json").read_bytes()
        old = build_procurement_report(raw)
        old["tool"]["version"] = old["base"]["tool"]["version"] = "0.9.0"
        saved = encode_report(old)
        self.assertEqual(sha256(saved).hexdigest(),
                         "bee191238dcabe5c5f40db6acc5cb738a6054722362dff17fa99ddd740881590")
        self.assertEqual(verify_report(saved)["report"]["producer_version"], "0.9.0")
        coverage = build_coverage_report(BASE, GRID)
        coverage["tool"]["version"] = coverage["base"]["tool"]["version"] = "0.9.0"
        with self.assertRaisesRegex(InputError, "Demand coverage"):
            verify_report(encode_report(coverage))

    def test_both_views_are_bounded_and_bad_inputs_fail_before_coverage(self):
        report = build_coverage_report(BASE, GRID)
        for text in (False, True):
            data = encode_coverage_report(report, text=text)
            with patch.object(coverage_report, "MAX_DEMAND_REPORT_BYTES", len(data)):
                self.assertEqual(encode_coverage_report(report, text=text), data)
            with patch.object(coverage_report, "MAX_DEMAND_REPORT_BYTES", len(data) - 1):
                with self.assertRaises(InputError):
                    encode_coverage_report(report, text=text)
        with patch.object(coverage_report, "demand_coverage") as solver:
            for raw in (grid([]), grid([True]), grid([1, 1]), grid([0]), grid([10**9 + 1]),
                        grid(list(range(1, 34))), b"[]" + b" " * MAX_INPUT_BYTES):
                with self.assertRaises(InputError):
                    build_coverage_report(BASE, raw)
            with self.assertRaises(InputError):
                build_coverage_report(b"{}", GRID)
            solver.assert_not_called()

    def test_billion_size_interval_builds_at_most_two_evidence_rows_per_life(self):
        data = json.loads(BASE)
        data["lifespans"] = list(range(32, 0, -1))
        sizes = [10**9, *range(1, 32)]
        with patch.object(coverage_report, "compare", wraps=coverage_report.compare) as compare:
            report = build_coverage_report(json.dumps(data).encode(), grid(sizes))
        self.assertEqual(report["grid"]["order_size_count"], 10**9)
        self.assertEqual([r["lifespan_service_uses"] for r in report["coverage"]], data["lifespans"])
        self.assertLessEqual(compare.call_count, 64)
        # Independently group the example by the number of services on the
        # last container, rather than summing lengths of purchase blocks.
        # Both targets require 3*n >= 10*(j+1) for n = j*life + used, where
        # j containers are exhausted and the last has 1..life uses.
        for row in report["coverage"]:
            life = row["lifespan_service_uses"]
            count = 0
            if life >= 4:  # Three or fewer uses can never reach 10/3.
                for used in range(1, life + 1):
                    last_j = (10**9 - used) // life
                    first_j = max(0, -((3 * used - 10) // (3 * life - 10)))
                    count += max(0, last_j - first_j + 1)
            self.assertEqual(row["both"]["matching_count"], count, life)
        saved = encode_coverage_report(report)
        self.assertEqual(verify_report(saved)["report"]["type"], "demand_coverage")
        self.assertLess(len(saved), 5_000_000)

    def test_cli_replays_verified_bundle_and_never_overwrites_existing_files(self):
        def run(*args):
            return subprocess.run([sys.executable, "-m", "circular_economy_lab", *args],
                                  cwd=ROOT, capture_output=True, timeout=10)

        with TemporaryDirectory() as temp:
            dst = Path(temp)
            base, demands, saved = (dst / name for name in ("base.json", "orders.json", "out.json"))
            base.write_bytes(BASE)
            demands.write_bytes(GRID)
            result = run("demand-coverage", base, demands, "--output", saved)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))
            raw = saved.read_bytes()
            with ZipFile(BytesIO(build_reproduction_bundle(raw))) as archive:
                manifest = json.loads(archive.read("manifest.json"))
                self.assertEqual(manifest["replay"]["command"], [
                    "circular-economy-lab", "demand-coverage", "inputs/base.json",
                    "inputs/grid.json", "--output", "replayed-report.json",
                ])
                self.assertEqual(archive.read("inputs/base.json"), BASE)
                self.assertEqual(archive.read("inputs/grid.json"), GRID)
            self.assertEqual(run("demand-coverage", base, demands).stdout, raw)
            for target in (saved, base, demands):
                self.assertEqual(run("demand-coverage", base, demands, "--output", target).returncode, 1)
            self.assertEqual([saved.read_bytes(), base.read_bytes(), demands.read_bytes()], [raw, BASE, GRID])
            demands.write_bytes(grid([1, 1]))
            failed = dst / "failed.json"
            result = run("demand-coverage", base, demands, "--output", failed)
            self.assertEqual((result.returncode, result.stdout), (1, b""))
            self.assertNotIn(b"Traceback", result.stderr)
            self.assertFalse(failed.exists())
