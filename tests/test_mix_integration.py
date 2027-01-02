"""Order-mix inputs, reports and their verified companions must agree."""

import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from circular_economy_lab import mix_report
from circular_economy_lab.bundle import build_reproduction_bundle
from circular_economy_lab.coverage_report import build_coverage_report
from circular_economy_lab.csv_export import export_report_csv
from circular_economy_lab.inputs import InputError
from circular_economy_lab.mix_report import build_order_mix_report, encode_order_mix_report
from circular_economy_lab.report import build_report, encode_report
from circular_economy_lab.verification import verify_report

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
BASE = (EXAMPLES / "hypothetical-packaging.json").read_bytes()
MIX = (EXAMPLES / "hypothetical-order-mix.json").read_bytes()


def csv_rows(raw):
    return list(csv.DictReader(StringIO(export_report_csv(raw).decode("ascii"), newline="")))


class MixIntegrationTests(unittest.TestCase):
    def test_case_identity_and_context_survive_export(self):
        report = build_order_mix_report(BASE, MIX)
        self.assertEqual(report["base"], build_report(BASE))
        raw = encode_order_mix_report(report)
        rows = csv_rows(raw)
        self.assertEqual(len(rows), 118)
        cells = {}
        for row in rows:
            self.assertEqual(row["grid_input_sha256"], "sha256:" + sha256(MIX).hexdigest())
            self.assertEqual(row["base_input_sha256"], "sha256:" + sha256(BASE).hexdigest())
            key = tuple(row[k] for k in ("scope", "case_id", "service_uses", "metric"))
            self.assertNotIn(key, cells)
            cells[key] = (row["value_exact"], row["unit"])
        self.assertEqual(cells["base_single_use", "0", "1000", "single_use.cost"], ("exact:150", "USD"))
        self.assertEqual(cells["mix_single_use", "0", "300", "single_use.cost"], ("exact:45", "USD"))
        self.assertEqual(cells["mix_order_size", "1", "60", "containers_purchased"], ("exact:6", "containers"))
        self.assertEqual(cells["mix_order_size", "1", "180", "containers_per_order"], ("exact:8", "containers/order"))
        self.assertEqual(cells["mix_separate", "2", "300", "reusable.cost_per_service"],
                         ("exact:11/60", "USD/service use"))
        self.assertEqual(cells["mix_pooled", "2", "300", "meets_both"], ("exact:1", "indicator"))
        self.assertEqual(cells["mix_separate_minus_pooled", "2", "300", "emissions"],
                         ("exact:2", "kg CO2e"))

    def test_billion_orders_round_trip_without_widening_integer_tokens(self):
        base = encode_report({**json.loads(BASE), "lifespans": [10**9]})
        grid = encode_report({**json.loads(MIX), "order_sizes": [{"service_uses": 1, "orders": 10**9}]})
        raw = encode_order_mix_report(build_order_mix_report(base, grid))
        self.assertEqual(verify_report(raw)["report"]["type"], "order_mix")
        capacity = [r["value_exact"] for r in csv_rows(raw)
                    if r["scope"].startswith("mix_") and r["metric"] == "reusable.unused_service_capacity"]
        self.assertEqual(capacity, ["exact:999999999000000000", "exact:0"])
        self.assertLess(len(raw), 65_536)

    def test_tampered_plan_or_source_cannot_be_verified_bundled_or_exported(self):
        for path, replacement in (
            (("grid", "order_sizes", 0, "orders"), 3),
            (("grid_input", "original_json"), MIX.decode() + " "),
            (("cases", 1, "purchase_counts", 0, "containers_per_order"), True),
            (("cases", 1, "pooled", "meets_both"), 1),
            (("cases", 0, "separate", "unused_service_capacity", "unit"), "containers"),
            (("cases", 0, "separate_minus_pooled", "emissions", "exact"), "0"),
        ):
            changed = build_order_mix_report(BASE, MIX)
            obj = changed
            for key in path[:-1]:
                obj = obj[key]
            obj[path[-1]] = replacement
            for action in (verify_report, build_reproduction_bundle, export_report_csv):
                with self.subTest(field=path, action=action.__name__), self.assertRaises(InputError):
                    action(encode_report(changed))

    def test_previous_release_allows_demand_coverage_but_cannot_claim_order_mix(self):
        previous = build_coverage_report(
            (EXAMPLES / "hypothetical-demand-packaging.json").read_bytes(),
            (EXAMPLES / "hypothetical-demand-grid.json").read_bytes(),
        )
        previous["tool"]["version"] = previous["base"]["tool"]["version"] = "0.10.0"
        # Digest from the unmodified 0.10.0 CLI at commit 6310690.
        self.assertEqual(verify_report(encode_report(previous))["report"]["sha256"],
                         "5c1a5dd1c249a3994ad2fafc4a364db89ae6bbb93fc04851b81ef4866b0b3c36")
        wrong = build_order_mix_report(BASE, MIX)
        wrong["tool"]["version"] = wrong["base"]["tool"]["version"] = "0.10.0"
        with self.assertRaisesRegex(InputError, "producer version"):
            verify_report(encode_report(wrong))

    def test_complete_payload_cap_includes_last_byte(self):
        report = build_order_mix_report(BASE, MIX)
        for text in (False, True):
            payload = encode_order_mix_report(report, text=text)
            with patch.object(mix_report, "MAX_MIX_REPORT_BYTES", len(payload)):
                self.assertEqual(encode_order_mix_report(report, text=text), payload)
            with patch.object(mix_report, "MAX_MIX_REPORT_BYTES", len(payload) - 1):
                with self.assertRaises(InputError):
                    encode_order_mix_report(report, text=text)

    def test_cli_preserves_originals_and_replays_a_noncanonical_mix(self):
        def run(*args):
            return subprocess.run([sys.executable, "-m", "circular_economy_lab", *args],
                                  cwd=ROOT, capture_output=True, timeout=10)

        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            base, grid, report, bundle = (folder / n for n in ("base", "mix", "report", "bundle"))
            base.write_bytes(BASE)
            data = json.loads(MIX)
            data["provenance"].update(kind="user_supplied", description="=Private café orders")
            orders = (json.dumps(data, ensure_ascii=False) + "\r\n").encode("utf-8")
            grid.write_bytes(orders)
            saved = run("order-mix", base, grid, "--output", report)
            self.assertEqual(saved.returncode, 0, saved.stderr)
            raw = report.read_bytes()
            self.assertEqual(raw, run("order-mix", base, grid).stdout)
            self.assertNotIn(b"Private", export_report_csv(raw))
            self.assertEqual(run("bundle-report", report, "--output", bundle).returncode, 0)
            with ZipFile(bundle) as archive:
                self.assertEqual(archive.read("inputs/grid.json"), orders)
                self.assertEqual(archive.read("inputs/base.json"), BASE)
                self.assertEqual(json.loads(archive.read("manifest.json"))["replay"]["command"], [
                    "circular-economy-lab", "order-mix", "inputs/base.json",
                    "inputs/grid.json", "--output", "replayed-report.json",
                ])
                self.assertEqual(raw, encode_order_mix_report(build_order_mix_report(
                    archive.read("inputs/base.json"), archive.read("inputs/grid.json"))))
            for target in (base, grid, report):
                self.assertEqual(run("order-mix", base, grid, "--output", target).returncode, 1)
            self.assertEqual((base.read_bytes(), grid.read_bytes(), report.read_bytes()), (BASE, orders, raw))
            invalid = folder / "invalid"
            failed = run("order-mix", base, EXAMPLES / "hypothetical-demand-grid.json", "--output", invalid)
            self.assertEqual((failed.returncode, failed.stdout), (1, b""))
            self.assertNotIn(b"Traceback", failed.stderr)
            self.assertFalse(invalid.exists())
