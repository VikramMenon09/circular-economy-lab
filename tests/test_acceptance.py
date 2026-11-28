"""Independent operational-ledger and real-command acceptance checks."""

from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = (ROOT / "examples/hypothetical-packaging.json").read_bytes()


def example():
    return json.loads(EXAMPLE)


class IndependentAcceptanceTests(unittest.TestCase):
    def run_cli(self, *arguments):
        return subprocess.run(
            [sys.executable, "-m", "circular_economy_lab", *map(str, arguments)],
            cwd=ROOT,
            capture_output=True,
            check=False,
            timeout=10,
        )

    def test_cli_matches_a_service_by_service_purchase_and_washing_ledger(self):
        # Track individual transactions in cents and grams, without using the
        # implementation's ceiling or closed-form procurement equations.
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "ledger.json"
            for demand in (1, 4, 7):
                data = example()
                data["service_uses"] = demand
                data["lifespans"] = [3, 10, 1]
                data["reusable"] = {
                    "acquisition_cost": "2.35",
                    "embodied_kg_co2e": "0.250",
                    "wash_cost_per_use": "0.07",
                    "wash_kg_co2e_per_use": "0.013",
                }
                data["single_use"] = {
                    "acquisition_cost": "0.42",
                    "embodied_kg_co2e": "0.110",
                }
                source.write_text(json.dumps(data), encoding="utf-8")
                result = self.run_cli("compare", source)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                cases = report["reusable_sensitivity"]
                self.assertEqual(
                    [case["lifespan_service_uses"] for case in cases], [3, 10, 1]
                )
                for lifespan, case in zip(data["lifespans"], cases):
                    with self.subTest(demand=demand, lifespan=lifespan):
                        purchased = capacity_left = 0
                        cents = grams = acquisition_cents = embodied_grams = 0
                        single_cents = single_grams = 0
                        for _ in range(demand):
                            if capacity_left == 0:
                                purchased += 1
                                capacity_left = lifespan
                                acquisition_cents += 235
                                embodied_grams += 250
                                cents += 235
                                grams += 250
                            capacity_left -= 1
                            cents += 7
                            grams += 13
                            single_cents += 42
                            single_grams += 110
                        self.assertEqual(case["containers_purchased"], purchased)
                        self.assertEqual(case["unused_service_capacity"], capacity_left)
                        self.assertEqual(
                            Fraction(case["cost"]["exact"]), Fraction(cents, 100)
                        )
                        self.assertEqual(
                            Fraction(case["emissions"]["exact"]), Fraction(grams, 1000)
                        )
                        self.assertEqual(
                            Fraction(case["cost_per_service"]["exact"]),
                            Fraction(cents, 100 * demand),
                        )
                        self.assertEqual(
                            Fraction(case["components"]["acquisition_cost"]["exact"]),
                            Fraction(acquisition_cents, 100),
                        )
                        self.assertEqual(
                            Fraction(case["components"]["embodied_emissions"]["exact"]),
                            Fraction(embodied_grams, 1000),
                        )
                        differences = case["difference_reusable_minus_single_use"]
                        self.assertEqual(
                            Fraction(differences["cost"]["exact"]),
                            Fraction(cents - single_cents, 100),
                        )
                        self.assertEqual(
                            Fraction(differences["emissions"]["exact"]),
                            Fraction(grams - single_grams, 1000),
                        )
                        self.assertEqual(case["cost"]["unit"], "USD")
                        self.assertEqual(case["emissions"]["unit"], "kg CO2e")

    def test_cli_rounds_signed_halfway_quantities_half_even_without_negative_zero(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "rounding.json"
            for factor, rounded in (
                ("0.0000005", "0.000000"),
                ("0.0000015", "0.000002"),
                ("0.0000025", "0.000002"),
            ):
                for sign in (1, -1):
                    with self.subTest(factor=factor, sign=sign):
                        data = example()
                        data["service_uses"] = 1
                        data["lifespans"] = [10]
                        data["reusable"] = dict.fromkeys(data["reusable"], "0")
                        data["single_use"] = dict.fromkeys(data["single_use"], "0")
                        chosen = "reusable" if sign == 1 else "single_use"
                        data[chosen]["acquisition_cost"] = factor
                        source.write_text(json.dumps(data), encoding="utf-8")
                        result = self.run_cli("compare", source)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        value = json.loads(result.stdout)["reusable_sensitivity"][0][
                            "difference_reusable_minus_single_use"
                        ]["cost"]
                        self.assertEqual(
                            Fraction(value["exact"]), sign * Fraction(factor)
                        )
                        prefix = "-" if sign == -1 and rounded != "0.000000" else ""
                        self.assertEqual(value["decimal"], prefix + rounded)

    def test_actual_cli_preserves_unicode_crlf_and_source_bytes_across_paths(self):
        data = example()
        data["name"] = "Réemploi 🫙"
        data["provenance"][
            "description"
        ] = "Invented\tfactors only.\nNo observed values."
        raw = (
            json.dumps(data, ensure_ascii=False, indent=2)
            .replace("\n", "\r\n")
            .encode("utf-8")
        )
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            source = parent / "original.json"
            copy = parent / "different-name.json"
            source.write_bytes(raw)
            copy.write_bytes(raw)
            first = self.run_cli("compare", source)
            second = self.run_cli("compare", copy)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(first.stdout, second.stdout)
            report = json.loads(first.stdout.decode("ascii"))
            self.assertEqual(report["input"]["original_json"].encode("utf-8"), raw)
            self.assertEqual(report["input"]["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(source.read_bytes(), raw)
            self.assertEqual(copy.read_bytes(), raw)
            self.assertEqual(report["name"], data["name"])

    def test_del_and_c1_metadata_controls_fail_before_creating_a_report(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            source = parent / "input.json"
            output = parent / "report.json"
            for field in ("name", "system_boundary", "description", "source"):
                for codepoint in (0x7F, 0x80, 0x9F):
                    with self.subTest(field=field, codepoint=codepoint):
                        data = example()
                        invalid = "Unwanted control " + chr(codepoint)
                        if field in ("name", "system_boundary"):
                            data[field] = invalid
                        elif field == "description":
                            data["provenance"][field] = invalid
                        else:
                            data["provenance"]["sources"] = [invalid]
                        raw = json.dumps(data).encode("utf-8")
                        source.write_bytes(raw)
                        result = self.run_cli("compare", source, "--output", output)
                        self.assertEqual(result.returncode, 1, result.stderr)
                        self.assertEqual(result.stdout, b"")
                        self.assertIn(b"control", result.stderr)
                        self.assertNotIn(b"Traceback", result.stderr)
                        self.assertFalse(output.exists())
                        self.assertEqual(source.read_bytes(), raw)
                        self.assertEqual(
                            list(parent.glob(".circular-economy-*.tmp")), []
                        )

    def test_maximum_work_and_factor_bounds_complete_through_the_cli(self):
        data = example()
        data["service_uses"] = 1_000_000_000
        data["lifespans"] = list(range(1, 33))
        for key in ("reusable", "single_use"):
            data[key] = dict.fromkeys(data[key], "1000000000000.000000000000")
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "maximum.json"
            source.write_text(json.dumps(data), encoding="utf-8")
            result = self.run_cli("compare", source)
            self.assertEqual(result.returncode, 0, result.stderr)
            cases = json.loads(result.stdout)["reusable_sensitivity"]
            self.assertEqual(len(cases), 32)
            self.assertEqual(cases[0]["containers_purchased"], 1_000_000_000)
            self.assertEqual(cases[0]["cost"]["exact"], "2000000000000000000000")
            self.assertEqual(cases[0]["emissions"]["exact"], "2000000000000000000000")
            self.assertEqual(
                cases[0]["cost"]["decimal"], "2000000000000000000000.000000"
            )
            self.assertEqual(cases[-1]["containers_purchased"], 31_250_000)
            self.assertEqual(cases[-1]["unused_service_capacity"], 0)

    def test_cli_missing_output_parent_and_source_aliases_preserve_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            source = parent / "input.json"
            source.write_bytes(EXAMPLE)
            linked = parent / "source-hardlink.json"
            os.link(source, linked)
            symbolic = parent / "source-symlink.json"
            symbolic.symlink_to(source)
            dangling = parent / "dangling.json"
            dangling.symlink_to(parent / "absent.json")
            for target in (
                linked,
                symbolic,
                dangling,
                parent / "missing" / "report.json",
            ):
                with self.subTest(target=target.name):
                    result = self.run_cli("compare", source, "--output", target)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertEqual(result.stdout, b"")
                    self.assertNotIn(b"Traceback", result.stderr)
                    self.assertEqual(source.read_bytes(), EXAMPLE)
                    self.assertEqual(linked.read_bytes(), EXAMPLE)
                    self.assertTrue(symbolic.is_symlink())
                    self.assertTrue(dangling.is_symlink())
                    self.assertFalse((parent / "absent.json").exists())
                    self.assertFalse((parent / "missing").exists())
                    self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])

    def test_closed_stdout_pipe_exits_cleanly_without_shutdown_reflush(self):
        read_descriptor, write_descriptor = os.pipe()
        os.close(read_descriptor)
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
                stdout=write_descriptor,
                stderr=subprocess.PIPE,
                timeout=10,
            )
        finally:
            os.close(write_descriptor)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(b"circular-economy-lab: error:", result.stderr)
        self.assertNotIn(b"Exception ignored", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
