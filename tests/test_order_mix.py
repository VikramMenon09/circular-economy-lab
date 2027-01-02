"""Whole-container counts and wash charges over a specified mix of orders."""

from dataclasses import FrozenInstanceError, replace
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from circular_economy_lab.inputs import InputError, MAX_INPUT_BYTES, parse_input
from circular_economy_lab.order_mix import compare_order_mix, parse_order_mix


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
BASE = (EXAMPLES / "hypothetical-packaging.json").read_bytes()
MIX = (EXAMPLES / "hypothetical-order-mix.json").read_bytes()


def mix_data(pairs):
    return {
        **json.loads(MIX),
        "order_sizes": [{"service_uses": size, "orders": count} for size, count in pairs],
    }


def mix(pairs):
    return parse_order_mix(json.dumps(mix_data(pairs)).encode())


class MixInputTests(unittest.TestCase):
    def test_order_and_source_are_preserved(self):
        data = mix_data([(180, 1), (60, 2)])
        data["provenance"] = {
            "kind": "user_supplied", "description": "Café orders", "sources": ["B", "A"],
        }
        parsed = parse_order_mix(json.dumps(data).encode())
        self.assertEqual(parsed.order_sizes, ((180, 1), (60, 2)))
        self.assertEqual((parsed.total_orders, parsed.total_service_uses), (3, 300))
        self.assertEqual(parsed.provenance_kind, "user_supplied")
        self.assertEqual(parsed.provenance_description, "Café orders")
        self.assertEqual(parsed.provenance_sources, ("B", "A"))
        with self.assertRaises(FrozenInstanceError):
            parsed.order_sizes = ()

    def test_rejects_wrong_shapes_extra_fields_and_invalid_provenance(self):
        data = mix_data([(1, 2)])
        for changes in (
            {"schema_version": True}, {"schema_version": 2}, {"extra": "x"},
            {"order_sizes": {}}, {"order_sizes": [3]}, {"order_sizes": [{"orders": 5}]},
            {"order_sizes": [{"service_uses": 10, "orders": 1, "weight": 2}]},
            {"provenance": {}}, {"provenance": {**data["provenance"], "kind": "verified"}},
        ):
            with self.subTest(changes=changes), self.assertRaises(InputError):
                parse_order_mix(json.dumps({**data, **changes}).encode())
        duplicate = json.dumps(data).replace('"orders": 2', '"orders": 1, "orders": 2')
        with self.assertRaisesRegex(InputError, "Duplicate field"):
            parse_order_mix(duplicate.encode())
        with self.assertRaises(InputError):
            parse_order_mix(MIX.ljust(MAX_INPUT_BYTES + 1))

    def test_distinct_sizes_positive_integer_counts_and_total_limit(self):
        for pairs in (
            [], [(1, 3), (1, 2)], [(size, 1) for size in range(1, 34)],
            [(2, 500_000_001)], [(1, 500_000_000), (2, 250_000_001)],
        ):
            with self.subTest(pairs=pairs), self.assertRaises(InputError):
                mix(pairs)
        for value in (None, True, False, 0, -1, 1.0, "1", 1_000_000_001):
            for pair in ((value, 1), (1, value)):
                with self.subTest(pair=pair), self.assertRaises(InputError):
                    mix([pair])

    def test_bound_is_per_size_and_lifespan_and_precedes_calculation(self):
        grid = mix([(size, 2) for size in range(1, 33)])
        source = replace(parse_input(BASE), lifespans=tuple(range(1, 9)))
        cases = compare_order_mix(source, grid)["cases"]
        self.assertEqual(sum(len(c["purchase_counts"]) for c in cases), 256)
        with patch("circular_economy_lab.order_mix.compare") as comparison:
            with self.assertRaisesRegex(InputError, "256"):
                compare_order_mix(replace(source, lifespans=source.lifespans + (9,)), grid)
            comparison.assert_not_called()


class MixArithmeticTests(unittest.TestCase):
    def test_three_order_example_charges_all_300_washes_and_matches_at_a_tie(self):
        scenario = parse_input(BASE)
        result = compare_order_mix(scenario, parse_order_mix(MIX))
        self.assertEqual(scenario.service_uses, 1000)
        single = result["single_use"]
        self.assertEqual(single["containers_purchased"], 300)
        self.assertEqual((single["cost"]["exact"], single["emissions"]["exact"]), ("45", "15"))
        short, long = result["cases"]
        # Life 25 needs 3 + 3 + 8 separately or 12 pooled. Life 100 needs
        # 1 + 1 + 2 or 3. Each plan adds USD 15 and 3 kg CO2e for washing.
        for row, mode, purchases, cost, emissions, meets in (
            (short, "separate", 14, "155", "31", False),
            (short, "pooled", 12, "135", "27", False),
            (long, "separate", 4, "55", "11", False),
            (long, "pooled", 3, "45", "9", True),
        ):
            policy = row[mode]
            self.assertEqual(policy["containers_purchased"], purchases)
            self.assertEqual(policy["cost"]["exact"], cost)
            self.assertEqual(policy["emissions"]["exact"], emissions)
            self.assertEqual(policy["components"]["washing_cost"]["exact"], "15")
            self.assertEqual(policy["components"]["washing_emissions"]["exact"], "3")
            self.assertIs(policy["meets_both"], meets)
        self.assertEqual(long["separate"]["cost_per_service"]["exact"], "11/60")
        delta = long["separate"]["difference_reusable_minus_single_use"]
        self.assertEqual(delta["cost_per_service"]["exact"], "1/30")
        self.assertEqual(delta["emissions"]["exact"], "-4")
        gap = long["separate_minus_pooled"]
        self.assertEqual(gap["containers_purchased"], 1)
        self.assertEqual(gap["cost"]["exact"], "10")
        self.assertEqual(gap["emissions"]["exact"], "2")

    def test_each_order_rounds_up_before_repeating(self):
        row = compare_order_mix(parse_input(BASE), mix([(40, 2)]))["cases"][1]
        self.assertEqual(row["purchase_counts"], [
            {"service_uses": 40, "orders": 2, "containers_per_order": 1, "containers_purchased": 2},
        ])
        self.assertEqual(row["separate"]["unused_service_capacity"]["exact"], "120")
        self.assertEqual(row["pooled"]["unused_service_capacity"]["exact"], "20")

    def test_one_short_order_has_no_capacity_to_transfer_to_another_order(self):
        case = compare_order_mix(parse_input(BASE), mix([(40, 1)]))["cases"][1]
        self.assertEqual(case["separate"], case["pooled"])
        self.assertEqual(case["pooled"]["unused_service_capacity"]["exact"], "60")
        difference = case["separate_minus_pooled"]
        self.assertEqual(difference["containers_purchased"], 0)
        self.assertEqual(difference["cost"]["exact"], "0")
        self.assertEqual(difference["emissions"]["exact"], "0")

    def test_small_sequential_replay_matches_both_purchase_rules_in_declared_order(self):
        lives = (9, 1, 6, 3, 7, 2)
        source = replace(parse_input(BASE), lifespans=lives)
        pairs = [(11, 3), (4, 7), (8, 2)]
        result = compare_order_mix(source, mix(pairs))
        self.assertEqual([c["lifespan_service_uses"] for c in result["cases"]], list(lives))
        for case in result["cases"]:
            self.assertEqual([r["service_uses"] for r in case["purchase_counts"]], [11, 4, 8])
            for policy in ("separate", "pooled"):
                purchases = remaining = 0
                for size, orders in pairs:
                    for _ in range(orders):
                        if policy == "separate":
                            remaining = 0
                        for _ in range(size):
                            if not remaining:
                                purchases += 1
                                remaining = case["lifespan_service_uses"]
                            remaining -= 1
                self.assertEqual(case[policy]["containers_purchased"], purchases)

    def test_emissions_above_target_by_a_trillionth_fail_despite_displayed_zero(self):
        data = json.loads(BASE)
        data["single_use"] = dict.fromkeys(data["single_use"], "0")
        data["reusable"] = dict.fromkeys(data["reusable"], "0")
        for amount, expected in (("0", True), ("0.000000000001", False)):
            data["reusable"]["embodied_kg_co2e"] = amount
            source = parse_input(json.dumps(data).encode())
            case = compare_order_mix(source, mix([(2, 1)]))["cases"][0]
            self.assertEqual(case["pooled"], case["separate"])
            self.assertIs(case["pooled"]["meets_both"], expected)
            self.assertEqual(case["pooled"]["emissions"]["decimal"], "0.000000")

    def test_billion_single_service_orders_keep_full_unused_capacity_exact(self):
        source = replace(parse_input(BASE), lifespans=(1_000_000_000,))
        case = compare_order_mix(source, mix([(1, 1_000_000_000)]))["cases"][0]
        self.assertEqual(case["separate"]["unused_service_capacity"], {
            "exact": "999999999000000000", "decimal": "999999999000000000.000000",
            "unit": "service uses",
        })
        self.assertEqual(case["pooled"]["unused_service_capacity"]["exact"], "0")
        self.assertEqual(case["separate_minus_pooled"]["containers_purchased"], 999_999_999)


if __name__ == "__main__":
    unittest.main()
