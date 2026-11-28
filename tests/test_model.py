import json
from pathlib import Path
import unittest

from circular_economy_lab.inputs import parse_input
from circular_economy_lab.model import compare

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/hypothetical-packaging.json"


def case(**changes):
    data = json.loads(EXAMPLE.read_bytes())
    data.update(changes)
    return data


def calculate(data):
    return compare(parse_input(json.dumps(data).encode()))


class ArithmeticTests(unittest.TestCase):
    def test_hand_calculated_lifespan_sensitivity(self):
        result = calculate(case())
        baseline = result["single_use"]
        self.assertEqual(baseline["cost"]["exact"], "150")
        self.assertEqual(baseline["emissions"]["exact"], "50")
        short, long = result["reusable_sensitivity"]
        self.assertEqual(
            (
                short["containers_purchased"],
                short["cost"]["exact"],
                short["emissions"]["exact"],
            ),
            (40, "450", "90"),
        )
        self.assertEqual(
            (
                long["containers_purchased"],
                long["cost"]["exact"],
                long["emissions"]["exact"],
            ),
            (10, "150", "30"),
        )
        self.assertEqual(
            long["difference_reusable_minus_single_use"]["cost"]["exact"], "0"
        )
        self.assertEqual(
            long["difference_reusable_minus_single_use"]["emissions"]["exact"], "-20"
        )

    def test_nondivisible_demand_buys_whole_containers_and_keeps_unused_capacity(self):
        data = case(service_uses=7, lifespans=[3])
        data["reusable"] = {
            "acquisition_cost": "2",
            "embodied_kg_co2e": "3",
            "wash_cost_per_use": "0.1",
            "wash_kg_co2e_per_use": "0.2",
        }
        data["single_use"] = {"acquisition_cost": "1", "embodied_kg_co2e": "0.5"}
        result = calculate(data)["reusable_sensitivity"][0]
        self.assertEqual(result["containers_purchased"], 3)
        self.assertEqual(result["unused_service_capacity"], 2)
        self.assertEqual(result["cost"]["exact"], "67/10")
        self.assertEqual(result["emissions"]["exact"], "52/5")
        self.assertEqual(result["cost_per_service"]["exact"], "67/70")
        self.assertEqual(result["cost_per_service"]["decimal"], "0.957143")
        self.assertEqual(
            result["difference_reusable_minus_single_use"]["cost"]["exact"], "-3/10"
        )

    def test_unused_future_capacity_receives_no_credit_and_final_use_is_washed(self):
        result = calculate(case(service_uses=1, lifespans=[10]))[
            "reusable_sensitivity"
        ][0]
        self.assertEqual(result["containers_purchased"], 1)
        self.assertEqual(result["unused_service_capacity"], 9)
        self.assertEqual(result["cost"]["exact"], "201/20")
        self.assertEqual(result["emissions"]["exact"], "201/100")

    def test_per_service_fractions_remain_exact_when_decimal_repeats(self):
        data = case(service_uses=3, lifespans=[2])
        data["reusable"]["acquisition_cost"] = "1"
        data["reusable"]["wash_cost_per_use"] = "0"
        result = calculate(data)["reusable_sensitivity"][0]
        self.assertEqual(result["cost_per_service"]["exact"], "2/3")
        self.assertEqual(result["cost_per_service"]["decimal"], "0.666667")

    def test_zero_factors_and_one_use_lifetime_are_supported(self):
        data = case(service_uses=100, lifespans=[1, 1000])
        data["reusable"] = {key: "0" for key in data["reusable"]}
        data["single_use"] = {key: "0" for key in data["single_use"]}
        short, long = calculate(data)["reusable_sensitivity"]
        self.assertEqual(short["containers_purchased"], 100)
        self.assertEqual(long["containers_purchased"], 1)
        self.assertEqual(long["cost"]["exact"], "0")
        self.assertEqual(
            long["difference_reusable_minus_single_use"]["emissions"]["decimal"],
            "0.000000",
        )

    def test_replenishment_can_reverse_a_lower_cost_result_at_a_later_service_count(
        self,
    ):
        data = case(service_uses=4, lifespans=[4])
        data["reusable"]["acquisition_cost"] = "2"
        data["reusable"]["wash_cost_per_use"] = "0"
        data["single_use"]["acquisition_cost"] = "0.6"
        first = calculate(data)["reusable_sensitivity"][0]
        data["service_uses"] = 5
        later = calculate(data)["reusable_sensitivity"][0]
        self.assertEqual(
            first["difference_reusable_minus_single_use"]["cost"]["exact"], "-2/5"
        )
        self.assertEqual(
            later["difference_reusable_minus_single_use"]["cost"]["exact"], "1"
        )

    def test_small_values_remain_in_authoritative_exact_field(self):
        data = case(service_uses=1, lifespans=[1])
        data["single_use"]["acquisition_cost"] = "0.000000000001"
        result = calculate(data)["single_use"]["cost"]
        self.assertEqual(result["exact"], "1/1000000000000")
        self.assertEqual(result["decimal"], "0.000000")


if __name__ == "__main__":
    unittest.main()
