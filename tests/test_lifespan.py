import json
from dataclasses import replace
from pathlib import Path
import unittest

from circular_economy_lab.inputs import parse_input
from circular_economy_lab.lifespan import lifespan_targets
from circular_economy_lab.model import compare

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/hypothetical-packaging.json"


def scenario(
    n, *, cost="1", emissions="1", wash_cost="0", wash_emissions="0",
    single_cost="1", single_emissions="1",
):
    data = json.loads(EXAMPLE.read_bytes())
    data["service_uses"] = n
    data["reusable"] = {
        "acquisition_cost": cost,
        "embodied_kg_co2e": emissions,
        "wash_cost_per_use": wash_cost,
        "wash_kg_co2e_per_use": wash_emissions,
    }
    data["single_use"] = {
        "acquisition_cost": single_cost,
        "embodied_kg_co2e": single_emissions,
    }
    return parse_input(json.dumps(data).encode())


class LifespanTargetsTests(unittest.TestCase):
    def assert_targets(self, source, cost, emissions, both, lives):
        result = lifespan_targets(source)
        self.assertEqual(
            set(result), {"minimum_lifespan_service_uses", "boundary_cases"}
        )
        self.assertEqual(
            result["minimum_lifespan_service_uses"],
            {"cost": cost, "emissions": emissions, "both": both},
        )
        cases = result["boundary_cases"]
        self.assertEqual([row["lifespan_service_uses"] for row in cases], lives)
        expected = compare(replace(source, lifespans=tuple(lives)))
        self.assertEqual(cases, expected["reusable_sensitivity"])
        return cases

    def test_unlisted_emissions_minimum_and_cost_tie_at_fixed_demand(self):
        source = parse_input(EXAMPLE.read_bytes())
        cases = self.assert_targets(source, 100, 50, 100, [49, 50, 99, 100])
        self.assertEqual(
            [row["containers_purchased"] for row in cases], [21, 20, 11, 10]
        )
        self.assertEqual(
            [row["emissions"]["exact"] for row in cases], ["52", "50", "32", "30"]
        )
        self.assertEqual(
            [row["cost"]["exact"] for row in cases], ["260", "250", "160", "150"]
        )
        self.assertEqual(source.lifespans, (25, 100))

    def test_whole_purchases_raise_minimum_above_continuous_ratio(self):
        # Seven services at life two need four containers costing eight.
        # Life three buys three costing six, below the single-use cost of seven.
        source = scenario(7, cost="2", emissions="2")
        before, after = self.assert_targets(source, 3, 3, 3, [2, 3])
        self.assertEqual(before["cost"]["exact"], "8")
        self.assertEqual(after["cost"]["exact"], "6")
        self.assertEqual(after["unused_service_capacity"], 2)

    def test_emissions_can_set_joint_target_and_overlapping_rows_appear_once(self):
        self.assert_targets(scenario(12, cost="2", emissions="3"), 2, 3, 3, [1, 2, 3])

    def test_free_containers_still_require_every_wash(self):
        source = scenario(
            9, cost="0", emissions="0", wash_cost="1.1", wash_emissions="1"
        )
        cases = self.assert_targets(source, None, 1, None, [1, 9])
        self.assertEqual(cases[-1]["cost"]["exact"], "99/10")
        self.assertEqual(cases[-1]["emissions"]["exact"], "9")

    def test_zero_factors_allow_one_use_without_a_zero_lifespan_neighbor(self):
        source = scenario(
            5, cost="0", emissions="0", single_cost="0", single_emissions="0"
        )
        self.assert_targets(source, 1, 1, 1, [1])

    def test_one_service_and_impossible_target_share_one_row(self):
        self.assert_targets(scenario(1, emissions="2"), 1, None, None, [1])

    def test_both_impossible_even_with_one_container(self):
        source = scenario(5, cost="5.01", emissions="0.01", wash_emissions="1")
        (best,) = self.assert_targets(source, None, None, None, [5])
        self.assertEqual(best["containers_purchased"], 1)
        self.assertEqual(best["cost"]["exact"], "501/100")
        self.assertEqual(best["emissions"]["exact"], "501/100")

    def test_rounded_zero_cannot_hide_an_exact_excess(self):
        # This excess is also too small for a float at these magnitudes.
        source = scenario(
            3, cost="3", emissions="300000000000.000000000001",
            single_emissions="100000000000",
        )
        _, best = self.assert_targets(source, 3, None, None, [2, 3])
        delta = best["difference_reusable_minus_single_use"]["emissions"]
        self.assertEqual(delta["decimal"], "0.000000")
        self.assertEqual(delta["exact"], "1/1000000000000")

    def test_maximum_demand_with_large_and_tiny_factors(self):
        n = 1_000_000_000
        source = scenario(
            n, cost="1000000000000", single_cost="1000",
            emissions="0.000000000001", single_emissions="1000000000000",
        )
        self.assert_targets(source, n, 1, n, [1, n - 1, n])


if __name__ == "__main__":
    unittest.main()
