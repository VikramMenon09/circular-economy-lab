"""Independent wash-grid arithmetic, strict bounds and reproducible source tests."""

from copy import deepcopy
from dataclasses import FrozenInstanceError
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from circular_economy_lab import __version__
from circular_economy_lab.inputs import (
    InputError,
    MAX_INPUT_BYTES,
    WashGrid,
    parse_input,
    parse_wash_grid,
)
from circular_economy_lab.model import compare
from circular_economy_lab.report import build_report
from circular_economy_lab import wash_sensitivity as wash

RAW = (
    Path(__file__).resolve().parents[1] / "examples/hypothetical-packaging.json"
).read_bytes()
AXES = ("wash_cost_per_use", "wash_kg_co2e_per_use")


def raw_json(data):
    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")


def grid_data():
    return {
        "schema_version": 1,
        "wash_cost_per_use": ["0.3", "0.1"],
        "wash_kg_co2e_per_use": ["0.4", "0.2"],
        "provenance": {
            "kind": "hypothetical",
            "description": "Invented wash-factor alternatives for an arithmetic example.",
            "sources": [],
        },
    }


def hand_base():
    data = json.loads(RAW)
    data.update(service_uses=7, lifespans=[4, 3])
    data["reusable"] = {
        "acquisition_cost": "2",
        "embodied_kg_co2e": "3",
        "wash_cost_per_use": "0.1",
        "wash_kg_co2e_per_use": "0.2",
    }
    data["single_use"] = {"acquisition_cost": "1", "embodied_kg_co2e": "0.5"}
    return data


class WashGridValidationTests(unittest.TestCase):
    def reject(self, data):
        with self.assertRaises(InputError):
            parse_wash_grid(raw_json(data))

    def test_exact_axis_order_and_provenance_are_immutable(self):
        data = grid_data()
        data["wash_cost_per_use"] = ["0.3000", "0.10", "0"]
        data["provenance"] = {
            "kind": "user_supplied",
            "description": "A supplied note\nwith a tab\tand Unicode \u202e\u00e9",
            "sources": ["Second citation", "First citation"],
        }
        grid = parse_wash_grid(raw_json(data))
        self.assertIsInstance(grid, WashGrid)
        self.assertEqual(
            grid.wash_cost_per_use, (Fraction(3, 10), Fraction(1, 10), Fraction(0))
        )
        self.assertEqual(grid.wash_kg_co2e_per_use, (Fraction(2, 5), Fraction(1, 5)))
        self.assertEqual(grid.provenance_kind, "user_supplied")
        self.assertEqual(grid.provenance_description, data["provenance"]["description"])
        self.assertEqual(grid.provenance_sources, ("Second citation", "First citation"))
        with self.assertRaises(FrozenInstanceError):
            grid.provenance_kind = "hypothetical"
        with self.assertRaises(TypeError):
            grid.wash_cost_per_use[0] = Fraction(0)

    def test_axis_counts_and_numerically_duplicate_spellings_are_rejected(self):
        for axis in AXES:
            for values in (
                None,
                "0.1",
                {},
                [],
                [str(index) for index in range(9)],
                ["0", "0.0"],
                ["0.10", "0.100"],
                ["1000000000000", "1000000000000.000000000000"],
            ):
                with self.subTest(axis=axis, values=values):
                    data = grid_data()
                    data[axis] = values
                    self.reject(data)

    def test_factors_use_existing_decimal_grammar_and_bounds_without_coercion(self):
        invalid = (
            None,
            True,
            False,
            0,
            1,
            0.1,
            float("nan"),
            float("inf"),
            "NaN",
            "Infinity",
            "-0",
            "-1",
            "+1",
            "1e-12",
            "01",
            " 1",
            "1 ",
            ".1",
            "1.",
            "0.0000000000001",
            "1000000000000.000000000001",
            "1000000000001",
            "1" * 1000,
        )
        for axis in AXES:
            for value in invalid:
                with self.subTest(axis=axis, value=value):
                    data = grid_data()
                    data[axis] = [value]
                    self.reject(data)
        data = grid_data()
        data[AXES[0]] = ["1000000000000.000000000000", "0.000000000001", "0"]
        parsed = parse_wash_grid(raw_json(data))
        self.assertEqual(
            parsed.wash_cost_per_use,
            (Fraction(10**12), Fraction(1, 10**12), Fraction(0)),
        )

    def test_grid_and_provenance_schemas_reject_missing_unknown_and_wrong_types(self):
        for key in grid_data():
            with self.subTest(missing=key):
                data = grid_data()
                del data[key]
                self.reject(data)
        for key in ("kind", "description", "sources"):
            with self.subTest(missing_provenance=key):
                data = grid_data()
                del data["provenance"][key]
                self.reject(data)
        for location in (None, "provenance"):
            data = grid_data()
            (data if location is None else data[location])["extra"] = "ignored?"
            self.reject(data)
        for schema in (None, True, False, "1", 0, 2, 1.0):
            data = grid_data()
            data["schema_version"] = schema
            self.reject(data)
        for root in (None, [], "grid", True, 1):
            self.reject(root)
        for provenance in (None, [], "provenance", True):
            data = grid_data()
            data["provenance"] = provenance
            self.reject(data)

    def test_provenance_values_have_existing_text_citation_and_control_limits(self):
        for kind in (None, True, [], {}, "observed", "Hypothetical", ""):
            data = grid_data()
            data["provenance"]["kind"] = kind
            self.reject(data)
        for description in (None, 1, "", " \t\n", "x" * 2001, "bad\x1b", "bad\r"):
            data = grid_data()
            data["provenance"]["description"] = description
            self.reject(data)
        # Use escaped JSON for lone surrogates; UTF-8 cannot encode them directly.
        with self.assertRaises(InputError):
            parse_wash_grid(
                raw_json(grid_data()).replace(
                    b"Invented wash-factor alternatives for an arithmetic example.",
                    b"\\ud800",
                )
            )
        for sources in (
            None,
            "source",
            ["cite"] * 9,
            [""],
            [False],
            ["x" * 501],
            ["bad\x00"],
        ):
            data = grid_data()
            data["provenance"]["sources"] = sources
            self.reject(data)
        data = grid_data()
        data["provenance"]["description"] = "x" * 2000
        data["provenance"]["sources"] = ["c" * 500] * 8
        grid = parse_wash_grid(raw_json(data))
        self.assertEqual(len(grid.provenance_sources), 8)

    def test_duplicate_fields_nonfinite_tokens_and_huge_integer_tokens_fail_cleanly(
        self,
    ):
        raw = raw_json(grid_data())
        for original, replacement in (
            (b'"schema_version": 1', b'"schema_version": 1, "schema_version": 1'),
            (
                b'"kind": "hypothetical"',
                b'"kind": "hypothetical", "kind": "hypothetical"',
            ),
            (b'"schema_version": 1', b'"schema_version": NaN'),
            (b'"schema_version": 1', b'"schema_version": Infinity'),
            (b'"schema_version": 1', b'"schema_version": ' + b"9" * 5000),
        ):
            with (
                self.subTest(replacement=replacement[:80]),
                self.assertRaises(InputError),
            ):
                parse_wash_grid(raw.replace(original, replacement))

    def test_raw_payloads_are_bounded_bytes_utf8_and_json(self):
        for raw in (
            None,
            "{}",
            bytearray(b"{}"),
            b"",
            b"\xff",
            b"{not json}",
            b" " * (MAX_INPUT_BYTES + 1),
            b"[" * 3000 + b"]" * 3000,
        ):
            with self.subTest(raw_type=type(raw)), self.assertRaises(InputError):
                parse_wash_grid(raw)
        raw = raw_json(grid_data())
        padded = raw + b" " * (MAX_INPUT_BYTES - len(raw))
        self.assertEqual(parse_wash_grid(padded), parse_wash_grid(raw))


class WashReportTests(unittest.TestCase):
    def test_hand_worked_grid_has_cost_major_emissions_next_and_declared_lifespan_order(
        self,
    ):
        report = wash.build_wash_report(raw_json(hand_base()), raw_json(grid_data()))
        self.assertEqual(report["report_schema_version"], 1)
        self.assertEqual(report["report_type"], "wash_sensitivity")
        self.assertEqual(
            report["tool"], {"name": "circular-economy-lab", "version": __version__}
        )
        self.assertEqual(report["grid"]["case_count"], 8)
        self.assertEqual(report["grid"]["lifespans"], [4, 3])
        self.assertEqual(
            [value["exact"] for value in report["grid"]["wash_cost_per_use"]],
            ["3/10", "1/10"],
        )
        self.assertEqual(
            [value["exact"] for value in report["grid"]["wash_kg_co2e_per_use"]],
            ["2/5", "1/5"],
        )
        # Each row is independently worked: whole purchases are 2 at L4 and 3
        # at L3. Acquisition is 2 per container, embodied is 3, and N is 7.
        expected = [
            ("3/10", "2/5", 4, 2, 1, "61/10", "44/5", "7/5", "7/5"),
            ("3/10", "2/5", 3, 3, 2, "81/10", "59/5", "7/5", "7/5"),
            ("3/10", "1/5", 4, 2, 1, "61/10", "37/5", "7/5", "0"),
            ("3/10", "1/5", 3, 3, 2, "81/10", "52/5", "7/5", "0"),
            ("1/10", "2/5", 4, 2, 1, "47/10", "44/5", "0", "7/5"),
            ("1/10", "2/5", 3, 3, 2, "67/10", "59/5", "0", "7/5"),
            ("1/10", "1/5", 4, 2, 1, "47/10", "37/5", "0", "0"),
            ("1/10", "1/5", 3, 3, 2, "67/10", "52/5", "0", "0"),
        ]
        for case_id, (case, values) in enumerate(zip(report["cases"], expected), 1):
            (
                cost_factor,
                emissions_factor,
                life,
                count,
                unused,
                cost,
                emissions,
                delta_cost,
                delta_emissions,
            ) = values
            with self.subTest(case_id=case_id):
                self.assertEqual(case["case_id"], case_id)
                self.assertEqual(case["wash_cost_per_use"]["exact"], cost_factor)
                self.assertEqual(
                    case["wash_kg_co2e_per_use"]["exact"], emissions_factor
                )
                self.assertEqual(case["lifespan_service_uses"], life)
                self.assertEqual(case["containers_purchased"], count)
                self.assertEqual(case["unused_service_capacity"], unused)
                self.assertEqual(case["cost"]["exact"], cost)
                self.assertEqual(case["emissions"]["exact"], emissions)
                self.assertEqual(
                    Fraction(case["cost_per_service"]["exact"]), Fraction(cost) / 7
                )
                self.assertEqual(
                    Fraction(case["emissions_per_service"]["exact"]),
                    Fraction(emissions) / 7,
                )
                difference = case["difference_from_base_same_lifespan"]
                self.assertEqual(difference["cost"]["exact"], delta_cost)
                self.assertEqual(difference["emissions"]["exact"], delta_emissions)
                self.assertEqual(
                    Fraction(difference["cost_per_service"]["exact"]),
                    Fraction(delta_cost) / 7,
                )
                self.assertEqual(
                    Fraction(difference["emissions_per_service"]["exact"]),
                    Fraction(delta_emissions) / 7,
                )
                vs_single = case["difference_reusable_minus_single_use"]
                self.assertEqual(
                    Fraction(vs_single["cost"]["exact"]), Fraction(cost) - 7
                )
                self.assertEqual(
                    Fraction(vs_single["emissions"]["exact"]),
                    Fraction(emissions) - Fraction(7, 2),
                )
        self.assertEqual(len(report["cases"]), len(expected))
        self.assertEqual(report["base"]["single_use"]["cost"]["exact"], "7")
        self.assertEqual(report["base"]["single_use"]["emissions"]["exact"], "7/2")

    def test_components_quantities_units_and_rounding_are_independently_checkable(self):
        case = wash.build_wash_report(raw_json(hand_base()), raw_json(grid_data()))[
            "cases"
        ][0]
        self.assertEqual(
            case["cost"], {"exact": "61/10", "decimal": "6.100000", "unit": "USD"}
        )
        self.assertEqual(
            case["emissions"],
            {"exact": "44/5", "decimal": "8.800000", "unit": "kg CO2e"},
        )
        self.assertEqual(
            case["cost_per_service"],
            {"exact": "61/70", "decimal": "0.871429", "unit": "USD/service use"},
        )
        self.assertEqual(
            case["emissions_per_service"],
            {"exact": "44/35", "decimal": "1.257143", "unit": "kg CO2e/service use"},
        )
        self.assertEqual(
            case["components"],
            {
                "acquisition_cost": {
                    "exact": "4",
                    "decimal": "4.000000",
                    "unit": "USD",
                },
                "washing_cost": {
                    "exact": "21/10",
                    "decimal": "2.100000",
                    "unit": "USD",
                },
                "embodied_emissions": {
                    "exact": "6",
                    "decimal": "6.000000",
                    "unit": "kg CO2e",
                },
                "washing_emissions": {
                    "exact": "14/5",
                    "decimal": "2.800000",
                    "unit": "kg CO2e",
                },
            },
        )
        self.assertEqual(
            case["difference_reusable_minus_single_use"],
            {
                "cost": {"exact": "-9/10", "decimal": "-0.900000", "unit": "USD"},
                "emissions": {
                    "exact": "53/10",
                    "decimal": "5.300000",
                    "unit": "kg CO2e",
                },
                "cost_per_service": {
                    "exact": "-9/70",
                    "decimal": "-0.128571",
                    "unit": "USD/service use",
                },
                "emissions_per_service": {
                    "exact": "53/70",
                    "decimal": "0.757143",
                    "unit": "kg CO2e/service use",
                },
            },
        )
        self.assertEqual(
            case["difference_from_base_same_lifespan"],
            {
                "cost": {"exact": "7/5", "decimal": "1.400000", "unit": "USD"},
                "emissions": {"exact": "7/5", "decimal": "1.400000", "unit": "kg CO2e"},
                "cost_per_service": {
                    "exact": "1/5",
                    "decimal": "0.200000",
                    "unit": "USD/service use",
                },
                "emissions_per_service": {
                    "exact": "1/5",
                    "decimal": "0.200000",
                    "unit": "kg CO2e/service use",
                },
            },
        )
        self.assertEqual(case["wash_cost_per_use"]["unit"], "USD/service use")
        self.assertEqual(case["wash_kg_co2e_per_use"]["unit"], "kg CO2e/service use")

    def test_original_factor_pair_reproduces_every_base_row_without_mutating_it(self):
        base_raw = raw_json(hand_base())
        report = wash.build_wash_report(base_raw, raw_json(grid_data()))
        self.assertEqual(report["base"], build_report(base_raw))
        additions = {"case_id", *AXES, "difference_from_base_same_lifespan"}
        for case, original in zip(
            report["cases"][-2:], report["base"]["reusable_sensitivity"]
        ):
            self.assertEqual(
                {key: value for key, value in case.items() if key not in additions},
                original,
            )
            self.assertIsNot(case["components"], original["components"])
            self.assertTrue(
                all(
                    value["exact"] == "0"
                    for value in case["difference_from_base_same_lifespan"].values()
                )
            )
        before = deepcopy(report["base"])
        report["cases"][-1]["cost"]["exact"] = "forged"
        self.assertEqual(report["base"], before)
        self.assertEqual(
            wash.build_wash_report(base_raw, raw_json(grid_data()))["base"], before
        )

    def test_zero_tiny_signed_differences_and_half_even_rounding_are_retained(self):
        data = hand_base()
        data.update(service_uses=1, lifespans=[1])
        for section in ("reusable", "single_use"):
            data[section] = dict.fromkeys(data[section], "0")
        for axis in AXES:
            data["reusable"][axis] = "0.000000000001"
        grid = grid_data()
        for axis in AXES:
            grid[axis] = ["0", "0.000000000002"]
        report = wash.build_wash_report(raw_json(data), raw_json(grid))
        for case, sign in ((report["cases"][0], -1), (report["cases"][-1], 1)):
            for value in case["difference_from_base_same_lifespan"].values():
                self.assertEqual(Fraction(value["exact"]), Fraction(sign, 10**12))
                self.assertEqual(value["decimal"], "0.000000")
        self.assertEqual(report["cases"][0]["cost"]["exact"], "0")
        grid["wash_cost_per_use"] = ["0.0000005", "0.0000015"]
        grid["wash_kg_co2e_per_use"] = ["0"]
        rounded = wash.build_wash_report(raw_json(data), raw_json(grid))
        self.assertEqual(
            [value["decimal"] for value in rounded["grid"]["wash_cost_per_use"]],
            ["0.000000", "0.000002"],
        )
        self.assertEqual(
            [case["cost"]["exact"] for case in rounded["cases"]],
            ["1/2000000", "3/2000000"],
        )
        self.assertEqual(
            [case["cost"]["decimal"] for case in rounded["cases"]],
            ["0.000000", "0.000002"],
        )

    def test_work_limit_is_checked_before_any_model_comparison_or_base_report(self):
        base = hand_base()
        base["lifespans"] = [5, 4, 3, 2, 1]
        grid = grid_data()
        for axis in AXES:
            grid[axis] = [str(index) for index in range(8)]
        with (
            patch.object(wash, "build_report") as base_builder,
            patch.object(wash, "compare") as comparison,
        ):
            with self.assertRaisesRegex(InputError, "at most 256 cases"):
                wash.build_wash_report(raw_json(base), raw_json(grid))
            base_builder.assert_not_called()
            comparison.assert_not_called()

    def test_maximum_axes_case_count_and_factor_magnitudes_produce_bounded_exact_reports(
        self,
    ):
        base = hand_base()
        base.update(
            service_uses=1_000_000_000, lifespans=[1_000_000_000, 1, 999_999_999, 2]
        )
        base["reusable"] = dict.fromkeys(base["reusable"], "1000000000000")
        grid = grid_data()
        for axis in AXES:
            grid[axis] = [
                "1000000000000",
                "999999999999",
                "0.000000000001",
                "0",
                "1",
                "2",
                "3",
                "4",
            ]
        report = wash.build_wash_report(raw_json(base), raw_json(grid))
        self.assertEqual(report["grid"]["case_count"], 256)
        self.assertEqual(len(report["cases"]), 256)
        self.assertEqual(
            [case["case_id"] for case in report["cases"]], list(range(1, 257))
        )
        self.assertEqual(
            [case["lifespan_service_uses"] for case in report["cases"][:4]],
            base["lifespans"],
        )
        largest = report["cases"][1]
        self.assertEqual(largest["cost"]["exact"], "2000000000000000000000")
        self.assertEqual(largest["emissions"]["exact"], "2000000000000000000000")
        self.assertLess(
            len(wash.encode_wash_report(report)), wash.MAX_WASH_REPORT_BYTES
        )
        # Maximum base lifespan count is also permitted when the axes fit.
        base["lifespans"] = list(range(32, 0, -1))
        grid["wash_kg_co2e_per_use"] = ["0"]
        self.assertEqual(
            wash.build_wash_report(raw_json(base), raw_json(grid))["grid"][
                "case_count"
            ],
            256,
        )

    def test_base_report_runs_once_and_each_factor_pair_uses_unchanged_exact_model(
        self,
    ):
        base_raw, grid_raw = raw_json(hand_base()), raw_json(grid_data())
        original = parse_input(base_raw)
        with (
            patch.object(wash, "build_report", wraps=build_report) as base_builder,
            patch.object(wash, "compare", wraps=compare) as comparison,
        ):
            report = wash.build_wash_report(base_raw, grid_raw)
        base_builder.assert_called_once_with(base_raw)
        self.assertEqual(comparison.call_count, 4)
        for call in comparison.call_args_list:
            variant = call.args[0]
            self.assertEqual(variant.reusable, original.reusable)
            self.assertEqual(variant.single_use, original.single_use)
            self.assertEqual(variant.lifespans, original.lifespans)
            self.assertEqual(variant.system_boundary, original.system_boundary)
            self.assertEqual(
                compare(variant)["single_use"], report["base"]["single_use"]
            )
        self.assertEqual(parse_input(base_raw), original)

    def test_both_original_utf8_sources_hashes_spelling_and_separate_provenance_are_recoverable(
        self,
    ):
        base = hand_base()
        base["name"] = "Base caf\u00e9 \U0001f9fa"
        grid = grid_data()
        grid["wash_cost_per_use"] = ["0.3000", "0.10"]
        grid["provenance"] = {
            "kind": "user_supplied",
            "description": "Separate grid \u00e9\n\t\u202e <>& citation",
            "sources": ["Supplied source B", "Supplied source A"],
        }
        base_raw = raw_json(base).replace(b"\n", b"\r\n")
        grid_raw = b" \n" + raw_json(grid).replace(b"\n", b"\r\n") + b"\t"
        report = wash.build_wash_report(base_raw, grid_raw)
        self.assertEqual(report["base"], build_report(base_raw))
        self.assertEqual(report["grid_provenance"], grid["provenance"])
        self.assertEqual(report["base"]["provenance"], base["provenance"])
        self.assertIn('"0.3000"', report["grid_input"]["original_json"])
        for source, raw in (
            (report["base"]["input"], base_raw),
            (report["grid_input"], grid_raw),
        ):
            self.assertEqual(source["encoding"], "UTF-8")
            self.assertEqual(source["original_json"].encode("utf-8"), raw)
            self.assertEqual(source["sha256"], hashlib.sha256(raw).hexdigest())
        before = deepcopy(report)
        payload = wash.encode_wash_report(report)
        self.assertEqual(report, before)
        self.assertTrue(all(byte < 128 for byte in payload))
        self.assertEqual(json.loads(payload), report)
        self.assertEqual(
            wash.encode_wash_report(wash.build_wash_report(base_raw, grid_raw)), payload
        )
        self.assertEqual(
            wash.build_wash_report(
                report["base"]["input"]["original_json"].encode("utf-8"),
                report["grid_input"]["original_json"].encode("utf-8"),
            ),
            report,
        )

    def test_invalid_base_remains_rejected_and_existing_compare_contract_is_unchanged(
        self,
    ):
        expected = build_report(RAW)
        wash.build_wash_report(RAW, raw_json(grid_data()))
        self.assertEqual(build_report(RAW), expected)
        for raw in (
            b"{}",
            b"\xff",
            RAW.replace(b'"service_uses": 1000', b'"service_uses": true'),
        ):
            with self.subTest(raw=raw[:40]), self.assertRaises(InputError):
                wash.build_wash_report(raw, raw_json(grid_data()))

    def test_report_preserves_declared_limits_without_inventing_a_best_option_or_crossover(
        self,
    ):
        report = wash.build_wash_report(raw_json(hand_base()), raw_json(grid_data()))
        self.assertEqual(
            set(report),
            {
                "report_schema_version",
                "report_type",
                "tool",
                "base",
                "grid_input",
                "grid_provenance",
                "grid",
                "sensitivity_notes",
                "cases",
            },
        )
        notes = " ".join(report["sensitivity_notes"])
        self.assertIn("separately from base provenance", notes)
        self.assertIn("not a causal estimate", notes)
        self.assertIn("same lifespan", notes)
        self.assertIn("Exact fractions remain authoritative", notes)
        expected_fields = set(report["base"]["reusable_sensitivity"][0]) | {
            "case_id",
            *AXES,
            "difference_from_base_same_lifespan",
        }
        for case in report["cases"]:
            self.assertEqual(set(case), expected_fields)

    def test_json_encoder_accepts_exact_byte_limit_and_rejects_one_byte_over(self):
        self.assertEqual(wash.MAX_WASH_REPORT_BYTES, 5_000_000)
        overhead = len(wash.encode_wash_report({"payload": ""}))
        body = "x" * (wash.MAX_WASH_REPORT_BYTES - overhead)
        self.assertEqual(len(wash.encode_wash_report({"payload": body})), 5_000_000)
        with self.assertRaisesRegex(InputError, "exceeds 5000000 bytes"):
            wash.encode_wash_report({"payload": body + "x"})


if __name__ == "__main__":
    unittest.main()
