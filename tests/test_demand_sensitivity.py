"""Independent demand-grid arithmetic, source recovery and strict limits."""

from copy import deepcopy
from dataclasses import FrozenInstanceError, fields
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from circular_economy_lab import __version__
from circular_economy_lab import demand_sensitivity as demand
from circular_economy_lab.inputs import InputError, MAX_INPUT_BYTES, parse_input
from circular_economy_lab.model import compare
from circular_economy_lab.report import build_report


RAW = (
    Path(__file__).resolve().parents[1] / "examples/hypothetical-packaging.json"
).read_bytes()


def raw_json(data):
    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")


def grid_data(values=None):
    return {
        "schema_version": 1,
        "service_uses": [7, 1, 6] if values is None else values,
        "provenance": {
            "kind": "hypothetical",
            "description": "Invented independent demand cases for arithmetic tests.",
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


class DemandGridValidationTests(unittest.TestCase):
    def reject(self, data):
        with self.assertRaises(InputError):
            demand.parse_demand_grid(json.dumps(data).encode("utf-8"))

    def test_declared_order_and_provenance_are_preserved_in_immutable_values(self):
        data = grid_data([1_000_000_000, 1, 7])
        data["provenance"] = {
            "kind": "user_supplied", "description": "Separate café grid\n\t\u202e",
            "sources": ["Second citation", "First citation"],
        }
        grid = demand.parse_demand_grid(raw_json(data))
        self.assertIsInstance(grid, demand.DemandGrid)
        self.assertEqual(grid.service_uses, (1_000_000_000, 1, 7))
        self.assertEqual(grid.provenance_kind, "user_supplied")
        self.assertEqual(grid.provenance_description, data["provenance"]["description"])
        self.assertEqual(grid.provenance_sources, ("Second citation", "First citation"))
        with self.assertRaises(FrozenInstanceError):
            grid.service_uses = (1,)
        with self.assertRaises(TypeError):
            grid.service_uses[0] = 2

    def test_grid_requires_one_to_32_unique_integer_values_without_coercion(self):
        for values in (None, {}, "7", [], list(range(1, 34)), [7, 7], [1, 2, 1]):
            with self.subTest(values=values):
                data = grid_data()
                data["service_uses"] = values
                self.reject(data)
        for value in (None, {}, [], True, False, 0, -1, 1.0, 1.5, "1", "01", "1e2", 1_000_000_001):
            with self.subTest(value=value):
                self.reject(grid_data([value]))
        values = list(range(32, 0, -1))
        self.assertEqual(demand.parse_demand_grid(raw_json(grid_data(values))).service_uses, tuple(values))
        self.assertEqual(demand.MAX_DEMAND_VALUES, 32)

    def test_missing_unknown_and_wrong_typed_grid_fields_are_rejected(self):
        for key in grid_data():
            data = grid_data()
            del data[key]
            with self.subTest(missing=key):
                self.reject(data)
        for value in (None, [], "grid", 1):
            with self.subTest(root=value):
                self.reject(value)
        data = grid_data()
        data["unrecognized"] = 1
        self.reject(data)
        for value in (None, True, 0, 2, "1", 1.0):
            data = grid_data()
            data["schema_version"] = value
            with self.subTest(schema=value):
                self.reject(data)

    def test_provenance_contract_rejects_unsupported_types_text_and_resource_counts(self):
        for value in (None, [], "hypothetical", 1):
            data = grid_data()
            data["provenance"] = value
            self.reject(data)
        for key in ("kind", "description", "sources"):
            data = grid_data()
            del data["provenance"][key]
            self.reject(data)
        changes = [
            ("unknown", "extra"), ("kind", "observed"), ("kind", None),
            ("description", ""), ("description", " \n\t"), ("description", 1),
            ("description", "x" * 2001), ("description", "bad\x1btext"),
            ("description", "\ud800"), ("sources", None), ("sources", "citation"),
            ("sources", ["citation"] * 9), ("sources", [""]),
            ("sources", ["x" * 501]), ("sources", [1]), ("sources", ["\udfff"]),
        ]
        for key, value in changes:
            with self.subTest(field=key, value=repr(value)[:40]):
                data = grid_data()
                data["provenance"][key] = value
                self.reject(data)
        data = grid_data()
        data["provenance"] = {"kind": "hypothetical", "description": "é" * 2000, "sources": ["é" * 500] * 8}
        parsed = demand.parse_demand_grid(raw_json(data))
        self.assertEqual(parsed.provenance_description, data["provenance"]["description"])
        self.assertEqual(len(parsed.provenance_sources), 8)

    def test_duplicate_fields_and_invalid_json_number_tokens_fail_cleanly(self):
        raw = raw_json(grid_data([7]))
        replacements = (
            (b'"schema_version": 1', b'"schema_version": 1, "schema_version": 1'),
            (b'"kind": "hypothetical"', b'"kind": "hypothetical", "kind": "hypothetical"'),
            (b'"service_uses": [', b'"service_uses": [1], "service_uses": ['),
            (b'"schema_version": 1', b'"schema_version": NaN'),
            (b'"schema_version": 1', b'"schema_version": Infinity'),
            (b"    7", b"    7e0"), (b"    7", b"    07"),
            (b"    7", b"    " + b"9" * 5000),
        )
        for old, new in replacements:
            with self.subTest(replacement=new[:60]), self.assertRaises(InputError):
                demand.parse_demand_grid(raw.replace(old, new))

    def test_payload_is_bounded_bytes_utf8_json_with_an_inclusive_size_limit(self):
        for raw in (None, "{}", bytearray(b"{}"), b"", b"\xff", b"{bad}",
                    b" " * (MAX_INPUT_BYTES + 1), b"[" * 3000 + b"]" * 3000):
            with self.subTest(kind=type(raw)), self.assertRaises(InputError):
                demand.parse_demand_grid(raw)
        self.assertEqual(MAX_INPUT_BYTES, 65_536)
        raw = raw_json(grid_data())
        padded = raw + b" " * (MAX_INPUT_BYTES - len(raw))
        self.assertEqual(demand.parse_demand_grid(padded), demand.parse_demand_grid(raw))


class DemandReportTests(unittest.TestCase):
    def test_replenishment_reverses_an_advantage_at_four_then_five_services(self):
        base = hand_base()
        base.update(service_uses=4, lifespans=[4])
        base["reusable"] = {
            "acquisition_cost": "2", "embodied_kg_co2e": "2",
            "wash_cost_per_use": "0", "wash_kg_co2e_per_use": "0",
        }
        base["single_use"] = {"acquisition_cost": "0.6", "embodied_kg_co2e": "0.6"}
        report = demand.build_demand_report(raw_json(base), raw_json(grid_data([4, 5])))
        expected = [
            (4, 1, 0, "2", "12/5", "-2/5", "1/2", "-1/10"),
            (5, 2, 3, "4", "3", "1", "4/5", "1/5"),
        ]
        for case, (n, count, unused, reusable, single, difference, per_use, delta_per_use) in zip(report["cases"], expected):
            self.assertEqual(case["service_uses"], n)
            self.assertEqual(case["containers_purchased"], count)
            self.assertEqual(case["unused_service_capacity"], unused)
            self.assertEqual(case["single_use"]["containers_purchased"], n)
            for quantity in ("cost", "emissions"):
                self.assertEqual(case[quantity]["exact"], reusable)
                self.assertEqual(case["single_use"][quantity]["exact"], single)
                self.assertEqual(case["difference_reusable_minus_single_use"][quantity]["exact"], difference)
                self.assertEqual(case[quantity + "_per_service"]["exact"], per_use)
                self.assertEqual(case["single_use"][quantity + "_per_service"]["exact"], "3/5")
                self.assertEqual(case["difference_reusable_minus_single_use"][quantity + "_per_service"]["exact"], delta_per_use)

    def test_hand_worked_nondivisible_demands_preserve_both_declared_orders(self):
        report = demand.build_demand_report(raw_json(hand_base()), raw_json(grid_data()))
        self.assertEqual(report["grid"]["service_uses"], [7, 1, 6])
        self.assertEqual(report["grid"]["lifespans"], [4, 3])
        self.assertEqual(report["grid"]["case_count"], 6)
        expected = [
            (7, 4, 2, 1, "47/10", "37/5", "-23/10", "39/10"),
            (7, 3, 3, 2, "67/10", "52/5", "-3/10", "69/10"),
            (1, 4, 1, 3, "21/10", "16/5", "11/10", "27/10"),
            (1, 3, 1, 2, "21/10", "16/5", "11/10", "27/10"),
            (6, 4, 2, 2, "23/5", "36/5", "-7/5", "21/5"),
            (6, 3, 2, 0, "23/5", "36/5", "-7/5", "21/5"),
        ]
        for case_id, (case, values) in enumerate(zip(report["cases"], expected), 1):
            n, life, count, unused, cost, emissions, cost_difference, emissions_difference = values
            with self.subTest(case_id=case_id):
                self.assertEqual((case["case_id"], case["service_uses"], case["lifespan_service_uses"]), (case_id, n, life))
                self.assertEqual((case["containers_purchased"], case["unused_service_capacity"]), (count, unused))
                for name, value in (("cost", cost), ("emissions", emissions)):
                    self.assertEqual(case[name]["exact"], value)
                    self.assertEqual(Fraction(case[name + "_per_service"]["exact"]), Fraction(value) / n)
                for name, value in (("cost", cost_difference), ("emissions", emissions_difference)):
                    delta = case["difference_reusable_minus_single_use"]
                    self.assertEqual(delta[name]["exact"], value)
                    self.assertEqual(Fraction(delta[name + "_per_service"]["exact"]), Fraction(value) / n)
                self.assertEqual(Fraction(case["single_use"]["cost"]["exact"]), n)
                self.assertEqual(Fraction(case["single_use"]["emissions"]["exact"]), Fraction(n, 2))
        self.assertEqual(len(report["cases"]), len(expected))

    def test_components_units_and_same_demand_denominators_are_explicit(self):
        case = demand.build_demand_report(raw_json(hand_base()), raw_json(grid_data([7])))["cases"][0]
        self.assertEqual(case["cost"], {"exact": "47/10", "decimal": "4.700000", "unit": "USD"})
        self.assertEqual(case["emissions_per_service"], {"exact": "37/35", "decimal": "1.057143", "unit": "kg CO2e/service use"})
        self.assertEqual(case["components"], {
            "acquisition_cost": {"exact": "4", "decimal": "4.000000", "unit": "USD"},
            "washing_cost": {"exact": "7/10", "decimal": "0.700000", "unit": "USD"},
            "embodied_emissions": {"exact": "6", "decimal": "6.000000", "unit": "kg CO2e"},
            "washing_emissions": {"exact": "7/5", "decimal": "1.400000", "unit": "kg CO2e"},
        })
        self.assertEqual(case["single_use"]["emissions_per_service"], {"exact": "1/2", "decimal": "0.500000", "unit": "kg CO2e/service use"})
        self.assertEqual(case["difference_reusable_minus_single_use"]["cost_per_service"], {"exact": "-23/70", "decimal": "-0.328571", "unit": "USD/service use"})

    def test_zero_and_tiny_factors_keep_exact_signed_differences_when_display_rounds_to_zero(self):
        base = hand_base()
        base["lifespans"] = [10]
        for section in ("reusable", "single_use"):
            base[section] = dict.fromkeys(base[section], "0")
        report = demand.build_demand_report(raw_json(base), raw_json(grid_data([1, 3])))
        for case in report["cases"]:
            self.assertEqual(case["cost"]["exact"], "0")
            self.assertEqual(case["emissions"]["exact"], "0")
            self.assertTrue(all(value["exact"] == "0" for value in case["difference_reusable_minus_single_use"].values()))
        base["reusable"]["acquisition_cost"] = "0.000000000002"
        base["single_use"]["acquisition_cost"] = "0.000000000001"
        report = demand.build_demand_report(raw_json(base), raw_json(grid_data([1, 3])))
        for case, sign in zip(report["cases"], (1, -1)):
            difference = case["difference_reusable_minus_single_use"]["cost"]
            self.assertEqual(Fraction(difference["exact"]), Fraction(sign, 10**12))
            self.assertEqual(difference["decimal"], "0.000000")

    def test_half_even_display_rounding_does_not_change_exact_accounting(self):
        base = hand_base()
        base["lifespans"] = [1]
        base["reusable"]["acquisition_cost"] = "0.0000005"
        base["reusable"]["wash_cost_per_use"] = "0"
        report = demand.build_demand_report(raw_json(base), raw_json(grid_data([1, 3])))
        self.assertEqual([case["cost"]["exact"] for case in report["cases"]], ["1/2000000", "3/2000000"])
        self.assertEqual([case["cost"]["decimal"] for case in report["cases"]], ["0.000000", "0.000002"])

    def test_case_limit_is_checked_before_any_base_or_variant_model_calls(self):
        base = hand_base()
        base["lifespans"] = list(range(1, 10))
        with patch.object(demand, "build_report") as original, patch.object(demand, "compare") as comparison:
            with self.assertRaisesRegex(InputError, "at most 256 cases"):
                demand.build_demand_report(raw_json(base), raw_json(grid_data(list(range(1, 33)))))
            original.assert_not_called()
            comparison.assert_not_called()

    def test_maximum_grid_counts_magnitudes_and_report_size_are_supported(self):
        base = hand_base()
        base["lifespans"] = [1, 1_000_000_000, 2, 999_999_999, 3, 4, 5, 6]
        base["reusable"] = dict.fromkeys(base["reusable"], "1000000000000")
        base["single_use"] = dict.fromkeys(base["single_use"], "1000000000000")
        values = list(range(1_000_000_000, 999_999_968, -1))
        report = demand.build_demand_report(raw_json(base), raw_json(grid_data(values)))
        self.assertEqual(demand.MAX_DEMAND_CASES, 256)
        self.assertEqual(report["grid"]["case_count"], 256)
        self.assertEqual([case["case_id"] for case in report["cases"]], list(range(1, 257)))
        self.assertEqual([case["lifespan_service_uses"] for case in report["cases"][:8]], base["lifespans"])
        case = report["cases"][0]
        self.assertEqual(case["containers_purchased"], 1_000_000_000)
        for key in ("cost", "emissions"):
            self.assertEqual(case[key]["exact"], "2000000000000000000000")
            self.assertEqual(case[key + "_per_service"]["exact"], "2000000000000")
            self.assertEqual(case["single_use"][key]["exact"], "1000000000000000000000")
            self.assertEqual(case["difference_reusable_minus_single_use"][key]["exact"], "1000000000000000000000")
        self.assertLess(len(demand.encode_demand_report(report)), demand.MAX_DEMAND_REPORT_BYTES)
        base["lifespans"] = list(range(32, 0, -1))
        self.assertEqual(demand.build_demand_report(raw_json(base), raw_json(grid_data(values[:8])))["grid"]["case_count"], 256)

    def test_only_service_count_changes_and_base_report_is_preserved_without_aliases(self):
        base_raw = raw_json(hand_base())
        scenario = parse_input(base_raw)
        with patch.object(demand, "build_report", wraps=build_report) as original, \
                patch.object(demand, "compare", wraps=compare) as comparison:
            report = demand.build_demand_report(base_raw, raw_json(grid_data()))
        original.assert_called_once_with(base_raw)
        self.assertEqual(comparison.call_count, 3)
        self.assertEqual([call.args[0].service_uses for call in comparison.call_args_list], [7, 1, 6])
        for call in comparison.call_args_list:
            for field in fields(scenario):
                if field.name != "service_uses":
                    self.assertEqual(getattr(call.args[0], field.name), getattr(scenario, field.name))
        self.assertEqual(report["base"], build_report(base_raw))
        for case, original_case in zip(report["cases"][:2], report["base"]["reusable_sensitivity"]):
            self.assertEqual({key: value for key, value in case.items() if key not in {"case_id", "service_uses", "single_use"}}, original_case)
            self.assertEqual(case["single_use"], report["base"]["single_use"])
        before = deepcopy(report)
        report["cases"][0]["single_use"]["cost"]["exact"] = "changed"
        report["cases"][0]["components"]["acquisition_cost"]["exact"] = "changed"
        self.assertEqual(report["base"], before["base"])
        self.assertEqual(report["cases"][1:], before["cases"][1:])
        self.assertEqual(parse_input(base_raw), scenario)

    def test_original_utf8_snapshots_hashes_and_separate_provenance_are_recoverable(self):
        base = hand_base()
        base["name"] = "Base café 🧺"
        grid = grid_data()
        grid["provenance"] = {"kind": "user_supplied", "description": "Demand é\n\t\u202e <>&", "sources": ["B", "A"]}
        base_raw = raw_json(base).replace(b"\n", b"\r\n")
        grid_raw = b" \n" + raw_json(grid).replace(b"\n", b"\r\n") + b"\t"
        report = demand.build_demand_report(base_raw, grid_raw)
        self.assertEqual(report["grid_provenance"], grid["provenance"])
        self.assertEqual(report["base"]["provenance"], base["provenance"])
        for source, raw in ((report["base"]["input"], base_raw), (report["grid_input"], grid_raw)):
            self.assertEqual(source["encoding"], "UTF-8")
            self.assertEqual(source["original_json"].encode("utf-8"), raw)
            self.assertEqual(source["sha256"], hashlib.sha256(raw).hexdigest())
        before = deepcopy(report)
        encoded = demand.encode_demand_report(report)
        self.assertEqual(report, before)
        self.assertTrue(all(byte < 128 for byte in encoded))
        self.assertEqual(json.loads(encoded), report)
        self.assertEqual(demand.encode_demand_report(demand.build_demand_report(base_raw, grid_raw)), encoded)
        self.assertEqual(demand.build_demand_report(report["base"]["input"]["original_json"].encode("utf-8"), report["grid_input"]["original_json"].encode("utf-8")), report)

    def test_invalid_base_or_grid_cannot_change_the_existing_comparison_contract(self):
        expected = build_report(RAW)
        demand.build_demand_report(RAW, raw_json(grid_data()))
        self.assertEqual(build_report(RAW), expected)
        for raw in (b"{}", b"\xff", RAW.replace(b'"service_uses": 1000', b'"service_uses": true')):
            with self.subTest(raw=raw[:50]), self.assertRaises(InputError):
                demand.build_demand_report(raw, raw_json(grid_data()))
        for raw in (b"{}", b"\xff", raw_json(grid_data([False]))):
            with self.subTest(grid=raw[:50]), self.assertRaises(InputError):
                demand.build_demand_report(RAW, raw)

    def test_report_states_independent_same_demand_scope_without_cross_demand_differences(self):
        report = demand.build_demand_report(raw_json(hand_base()), raw_json(grid_data()))
        self.assertEqual(report["report_schema_version"], 1)
        self.assertEqual(report["report_type"], "demand_sensitivity")
        self.assertEqual(report["tool"], {"name": "circular-economy-lab", "version": __version__})
        self.assertEqual(set(report), {"report_schema_version", "report_type", "tool", "base", "grid_input", "grid_provenance", "grid", "sensitivity_notes", "cases"})
        self.assertEqual(set(report["grid"]), {"service_uses", "lifespans", "case_count", "combination_order"})
        notes = " ".join(report["sensitivity_notes"])
        for phrase in ("independent complete comparison", "not cumulative purchases or a dynamic fleet", "same demand", "remain unchanged", "separately from base provenance", "permanent break-even", "Exact fractions remain authoritative"):
            self.assertIn(phrase, notes)
        expected = set(report["base"]["reusable_sensitivity"][0]) | {"case_id", "service_uses", "single_use"}
        for case in report["cases"]:
            self.assertEqual(set(case), expected)

    def test_encoder_includes_exact_limit_and_rejects_one_additional_encoded_byte(self):
        self.assertEqual(demand.MAX_DEMAND_REPORT_BYTES, 5_000_000)
        overhead = len(demand.encode_demand_report({"payload": ""}))
        body = "x" * (demand.MAX_DEMAND_REPORT_BYTES - overhead)
        self.assertEqual(len(demand.encode_demand_report({"payload": body})), 5_000_000)
        with self.assertRaisesRegex(InputError, "exceeds 5000000 bytes"):
            demand.encode_demand_report({"payload": body + "x"})


if __name__ == "__main__":
    unittest.main()
