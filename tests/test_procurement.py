import json
from fractions import Fraction
from pathlib import Path
import unittest

from circular_economy_lab.inputs import InputError, parse_input
from circular_economy_lab.model import compare
from circular_economy_lab.procurement import procurement_limits

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/hypothetical-packaging.json"


def case(n, lives):
    data = json.loads(EXAMPLE.read_bytes())
    data.update(service_uses=n, lifespans=lives)
    return data


def parse(data):
    return parse_input(json.dumps(data).encode())


class ProcurementLimitsTests(unittest.TestCase):
    def test_example_preserves_total_allowances_and_includes_exact_ties(self):
        # After 1,000 washes the order has USD 100 and 40 kg CO2e left.
        short, long = procurement_limits(parse_input(EXAMPLE.read_bytes()))
        self.assertEqual(short["containers_purchased"], 40)
        self.assertEqual(short["cost"]["allowance"], {
            "exact": "100", "decimal": "100.000000", "unit": "USD",
        })
        self.assertEqual(short["cost"]["ceiling"], {
            "exact": "5/2", "decimal": "2.500000", "unit": "USD/container",
        })
        self.assertEqual(short["cost"]["input_limit"], "2.5")
        self.assertEqual(short["cost"]["headroom"]["exact"], "-15/2")
        self.assertEqual(short["emissions"]["allowance"]["exact"], "40")
        self.assertEqual(short["emissions"]["ceiling"]["exact"], "1")
        self.assertIs(short["meets_both"], False)
        self.assertEqual(long["containers_purchased"], 10)
        self.assertEqual(long["cost"]["input_limit"], "10")
        self.assertEqual(long["cost"]["headroom"]["exact"], "0")
        self.assertIs(long["cost"]["meets_target"], True)
        self.assertEqual(long["emissions"]["input_limit"], "4")
        self.assertEqual(long["emissions"]["headroom"]["exact"], "2")
        self.assertIs(long["meets_both"], True)

    def test_partial_final_container_requires_flooring_repeating_input_limits(self):
        # Five services buy three containers. Allowances of 2 and 1 divide by 3.
        data = case(5, [2])
        data["single_use"].update(acquisition_cost="0.45", embodied_kg_co2e="0.21")
        (row,) = procurement_limits(parse(data))
        self.assertEqual(row["containers_purchased"], 3)
        self.assertEqual(row["cost"]["ceiling"]["exact"], "2/3")
        self.assertEqual(row["cost"]["ceiling"]["decimal"], "0.666667")
        self.assertEqual(row["cost"]["input_limit"], "0.666666666666")
        self.assertEqual(row["emissions"]["ceiling"]["exact"], "1/3")
        self.assertEqual(row["emissions"]["input_limit"], "0.333333333333")

        # Both exported values can be entered together. The next allowed tick
        # on either axis misses its target, even with the other still below.
        reusable = data["reusable"]
        reusable["acquisition_cost"] = row["cost"]["input_limit"]
        reusable["embodied_kg_co2e"] = row["emissions"]["input_limit"]
        source = parse(data)
        (accepted,) = procurement_limits(source)
        self.assertIs(accepted["meets_both"], True)
        (result,) = compare(source)["reusable_sensitivity"]
        delta = result["difference_reusable_minus_single_use"]
        self.assertEqual(delta["cost"]["exact"], "-1/500000000000")
        self.assertEqual(delta["emissions"]["exact"], "-1/1000000000000")
        for field, higher, metric, excess in (
            ("acquisition_cost", "0.666666666667", "cost", "1/1000000000000"),
            ("embodied_kg_co2e", "0.333333333334", "emissions", "1/500000000000"),
        ):
            with self.subTest(metric=metric):
                source = parse({**data, "reusable": {**reusable, field: higher}})
                (trial,) = procurement_limits(source)
                self.assertIs(trial[metric]["meets_target"], False)
                self.assertIs(trial["meets_both"], False)
                (result,) = compare(source)["reusable_sensitivity"]
                delta = result["difference_reusable_minus_single_use"][metric]
                self.assertEqual(delta["exact"], excess)

    def test_zero_allowance_allows_free_container_but_negative_is_impossible(self):
        data = case(7, [3])
        data["reusable"].update(
            acquisition_cost="0", embodied_kg_co2e="0",
            wash_cost_per_use="0.15", wash_kg_co2e_per_use="0.08",
        )
        (row,) = procurement_limits(parse(data))
        cost, emissions = row["cost"], row["emissions"]
        self.assertEqual(cost["ceiling"]["exact"], "0")
        self.assertEqual(cost["input_limit"], "0")
        self.assertIs(cost["meets_target"], True)
        self.assertEqual(emissions["allowance"]["exact"], "-21/100")
        self.assertIsNone(emissions["ceiling"])
        self.assertIsNone(emissions["input_limit"])
        self.assertEqual(emissions["headroom"]["exact"], "-7/100")
        self.assertIs(emissions["meets_target"], False)
        self.assertIs(row["meets_both"], False)

    def test_wash_deficit_keeps_current_price_in_negative_headroom(self):
        data = case(1, [100])
        data["reusable"]["wash_cost_per_use"] = "0.150000000001"
        (row,) = procurement_limits(parse(data))
        cost = row["cost"]
        self.assertEqual(cost["allowance"]["decimal"], "0.000000")
        self.assertIsNone(cost["ceiling"])
        self.assertIsNone(cost["input_limit"])
        self.assertEqual(cost["headroom"]["exact"], "-10000000000001/1000000000000")
        self.assertIs(cost["meets_target"], False)

    def test_adjacent_large_prices_and_tiny_emissions_keep_all_twelve_places(self):
        data = case(1, [1])
        data["single_use"].update(
            acquisition_cost="999999999999.999999999999",
            embodied_kg_co2e="0.000000000001",
        )
        data["reusable"].update(
            acquisition_cost="1000000000000", embodied_kg_co2e="0",
            wash_cost_per_use="0", wash_kg_co2e_per_use="0",
        )
        (row,) = procurement_limits(parse(data))
        self.assertEqual(row["cost"]["input_limit"], "999999999999.999999999999")
        self.assertEqual(row["emissions"]["input_limit"], "0.000000000001")
        self.assertEqual(row["cost"]["headroom"]["exact"], "-1/1000000000000")
        self.assertEqual(row["emissions"]["headroom"]["exact"], "1/1000000000000")
        self.assertIs(row["cost"]["meets_target"], False)
        self.assertIs(row["emissions"]["meets_target"], True)

    def test_input_cap_does_not_truncate_mathematical_ceiling_or_headroom(self):
        data = case(1_000_000_000, [1_000_000_000])
        data["single_use"]["acquisition_cost"] = "1000000000000"
        data["reusable"]["wash_cost_per_use"] = "0"
        (row,) = procurement_limits(parse(data))
        cost = row["cost"]
        self.assertEqual(cost["ceiling"]["exact"], str(10**21))
        self.assertEqual(cost["headroom"]["exact"], str(10**21 - 10))
        self.assertEqual(cost["input_limit"], "1000000000000")
        data["reusable"]["acquisition_cost"] = cost["input_limit"]
        self.assertIs(procurement_limits(parse(data))[0]["cost"]["meets_target"], True)
        data["reusable"]["acquisition_cost"] = "1000000000000.000000000001"
        with self.assertRaises(InputError):
            parse(data)

    def test_unsorted_lifespans_and_signed_headroom_reconcile_with_comparison(self):
        data = case(101, [101, 1, 100, 51, 50, 200])
        data["currency"] = "CAD"
        source = parse(data)
        rows = procurement_limits(source)
        self.assertEqual([r["lifespan_service_uses"] for r in rows], data["lifespans"])
        cases = compare(source)["reusable_sensitivity"]
        for row, result in zip(rows, cases, strict=True):
            count = result["containers_purchased"]
            self.assertEqual(row["containers_purchased"], count)
            delta = result["difference_reusable_minus_single_use"]
            for key, unit in (("cost", "CAD"), ("emissions", "kg CO2e")):
                metric = row[key]
                self.assertEqual(metric["allowance"]["unit"], unit)
                for name in ("ceiling", "headroom"):
                    self.assertEqual(metric[name]["unit"], f"{unit}/container")
                difference = Fraction(delta[key]["exact"])
                self.assertEqual(count * Fraction(metric["headroom"]["exact"]), -difference)
                self.assertIs(metric["meets_target"], difference <= 0)
            self.assertIs(
                row["meets_both"],
                row["cost"]["meets_target"] and row["emissions"]["meets_target"],
            )


if __name__ == "__main__":
    unittest.main()
