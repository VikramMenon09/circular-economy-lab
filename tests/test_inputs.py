import json
from pathlib import Path
import unittest

from circular_economy_lab.inputs import InputError, MAX_INPUT_BYTES, parse_input

RAW = (
    Path(__file__).resolve().parents[1] / "examples/hypothetical-packaging.json"
).read_bytes()


class ValidationTests(unittest.TestCase):
    def reject(self, data):
        with self.assertRaises(InputError):
            parse_input(json.dumps(data).encode())

    def test_valid_input_preserves_declared_lifespan_order_and_exact_factors(self):
        scenario = parse_input(RAW)
        self.assertEqual(scenario.lifespans, (25, 100))
        self.assertEqual(str(scenario.wash_cost_per_use), "1/20")

    def test_counts_reject_boolean_zero_negative_fractional_and_oversized_values(self):
        for field in ("service_uses", "lifespans"):
            for value in (True, False, 0, -1, 1.5, "10", 1_000_000_001):
                with self.subTest(field=field, value=value):
                    data = json.loads(RAW)
                    data[field] = [value] if field == "lifespans" else value
                    self.reject(data)

    def test_factor_grammar_rejects_nonfinite_negative_exponent_and_excessive_precision(
        self,
    ):
        for value in (
            True,
            1,
            0.1,
            "NaN",
            "Infinity",
            "-0",
            "-1",
            "1e100",
            "01",
            " 1",
            "1.",
            "0.0000000000001",
            "1000000000001",
            "1" * 1000,
        ):
            with self.subTest(value=value):
                data = json.loads(RAW)
                data["reusable"]["acquisition_cost"] = value
                self.reject(data)

    def test_duplicate_fields_at_any_level_and_nonfinite_json_are_rejected(self):
        for original, replacement in (
            (b'"schema_version": 1', b'"schema_version": 1, "schema_version": 1'),
            (
                b'"acquisition_cost": "10"',
                b'"acquisition_cost": "10", "acquisition_cost": "10"',
            ),
            (b'"service_uses": 1000', b'"service_uses": NaN'),
            (b'"service_uses": 1000', b'"service_uses": Infinity'),
            (b'"service_uses": 1000', b'"service_uses": ' + b"9" * 5000),
        ):
            with (
                self.subTest(replacement=replacement[:80]),
                self.assertRaises(InputError),
            ):
                parse_input(RAW.replace(original, replacement))

    def test_missing_and_unknown_fields_are_not_silently_ignored(self):
        for target in (None, "reusable", "single_use", "provenance"):
            with self.subTest(target=target):
                data = json.loads(RAW)
                (data if target is None else data[target])["unrecognized"] = "value"
                self.reject(data)
        data = json.loads(RAW)
        del data["system_boundary"]
        self.reject(data)

    def test_metadata_and_sensitivity_work_are_bounded(self):
        changes = [
            ("lifespans", []),
            ("lifespans", [1, 1]),
            ("lifespans", list(range(1, 34))),
            ("name", "x" * 121),
            ("name", ""),
            ("name", "\ud800"),
            ("system_boundary", "x" * 2001),
            ("currency", "usd"),
            ("schema_version", True),
        ]
        for field, value in changes:
            with self.subTest(field=field):
                data = json.loads(RAW)
                data[field] = value
                self.reject(data)
        data = json.loads(RAW)
        data["provenance"]["sources"] = ["citation"] * 9
        self.reject(data)

    def test_oversized_invalid_utf8_and_excessively_nested_documents_fail_cleanly(self):
        for raw in (b" " * (MAX_INPUT_BYTES + 1), b"\xff", b"[" * 3000 + b"]" * 3000):
            with self.subTest(size=len(raw)), self.assertRaises(InputError):
                parse_input(raw)

    def test_declared_maximum_counts_and_factors_are_accepted(self):
        data = json.loads(RAW)
        data["service_uses"] = 1_000_000_000
        data["lifespans"] = list(range(1, 33))
        data["reusable"] = {
            key: "1000000000000.000000000000" for key in data["reusable"]
        }
        scenario = parse_input(json.dumps(data).encode())
        self.assertEqual(scenario.service_uses, 1_000_000_000)
        self.assertEqual(scenario.reusable.acquisition_cost, 1_000_000_000_000)


if __name__ == "__main__":
    unittest.main()
