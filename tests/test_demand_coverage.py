"""Whole order sizes, including the gaps between listed demand cases."""

from dataclasses import replace
from fractions import Fraction
import json
from pathlib import Path
import unittest

from circular_economy_lab.demand_coverage import demand_coverage
from circular_economy_lab.inputs import InputError, parse_input
from circular_economy_lab.model import compare

EXAMPLE = (
    Path(__file__).resolve().parents[1] / "examples/hypothetical-demand-packaging.json"
)


def scenario(lives, cost, emissions, wash="0", single="1"):
    data = json.loads(EXAMPLE.read_bytes())
    data["lifespans"] = lives
    data["reusable"] = {
        "acquisition_cost": cost,
        "embodied_kg_co2e": emissions,
        "wash_cost_per_use": wash,
        "wash_kg_co2e_per_use": wash,
    }
    data["single_use"] = dict.fromkeys(data["single_use"], single)
    return parse_input(json.dumps(data).encode())


def summary(count, first=None, last=None, miss=None):
    return {
        "matching_count": count,
        "first_match": first,
        "last_match": last,
        "first_miss_after_match": miss,
    }


class DemandCoverageTests(unittest.TestCase):
    def test_replacements_can_reverse_a_match_and_unlisted_sizes_can_match(self):
        source = parse_input(EXAMPLE.read_bytes())
        short, long = demand_coverage(source, 3, 9)
        # At life four, 4, 7 and 8 match. At life eight, 4 through 9 match.
        # At 9 the second long-life container costs $4 against $5.40 single-use.
        for target in ("cost", "emissions", "both"):
            self.assertEqual(short[target], summary(3, 4, 8, 5))
            self.assertEqual(long[target], summary(6, 4, 9))
        self.assertEqual(source.service_uses, 4)

    def test_clips_both_edges_and_looks_only_inside_the_requested_interval(self):
        source = parse_input(EXAMPLE.read_bytes())
        for lower, upper, expected in [
            (4, 4, summary(1, 4, 4)),
            (4, 6, summary(1, 4, 4, 5)),
            (5, 6, summary(0)),
            (6, 8, summary(2, 7, 8)),
            (8, 9, summary(1, 8, 8, 9)),
        ]:
            with self.subTest(lower=lower, upper=upper):
                found = demand_coverage(source, lower, upper)[0]["both"]
                self.assertEqual(found, expected)

    def test_washing_leaves_distinct_targets_with_exact_ties(self):
        # Cost requires four uses per purchase, emissions require three.
        source = scenario([4], "2", "1.5", wash="0.5")
        (row,) = demand_coverage(source, 2, 12)
        self.assertEqual(row["cost"], summary(3, 4, 12, 5))
        self.assertEqual(row["emissions"], summary(9, 3, 12, 5))
        self.assertEqual(row["both"], row["cost"])
        self.assertIsNot(row["both"], row["cost"])
        # At 9, adding a third container still meets the emissions target.
        later = demand_coverage(source, 6, 12)[0]
        self.assertEqual(later["emissions"], summary(7, 6, 12))

    def test_zero_and_negative_allowances_distinguish_ties_from_no_matches(self):
        free = scenario([1], "0", "0", single="0")
        equal = scenario([1], "0", "0.000000000001", wash="1")
        deficit = scenario([1], "0", "0", wash="1.000000000001")
        self.assertEqual(demand_coverage(free, 1, 10)[0]["both"], summary(10, 1, 10))
        (row,) = demand_coverage(equal, 1, 10)
        self.assertEqual(row["cost"], summary(10, 1, 10))
        self.assertEqual(row["emissions"], summary(0))
        self.assertEqual(row["both"], summary(0))
        self.assertEqual(demand_coverage(deficit, 1, 10)[0]["cost"], summary(0))

    def test_a_single_decimal_tick_above_a_large_price_excludes_exact_ties(self):
        source = scenario(
            [4, 3], "300000000000.000000000001", "300000000000", single="100000000000"
        )
        long, short = demand_coverage(source, 1, 6)
        self.assertEqual(long["both"], summary(1, 4, 4, 5))
        self.assertEqual(long["emissions"], summary(3, 3, 6, 5))
        self.assertEqual(short["both"], summary(0))
        self.assertEqual(short["emissions"], summary(2, 3, 6, 4))

    def test_billion_service_span_counts_hundreds_of_millions_of_purchase_blocks(self):
        source = scenario([4], "3.99999999", "4")
        (row,) = demand_coverage(source, 1, 1_000_000_000)
        # All 250 million block ends qualify. Cost also admits a second size
        # from purchase 100 million and a third from purchase 200 million.
        self.assertEqual(row["cost"], summary(450_000_002, 4, 1_000_000_000, 5))
        self.assertEqual(row["both"], summary(250_000_000, 4, 1_000_000_000, 5))

    def test_all_small_intervals_agree_with_independent_comparison_results(self):
        source = scenario([7, 2, 6, 1], "2.7", "3.8", wash="0.3")
        direct = {}
        for n in range(1, 25):
            cases = compare(replace(source, service_uses=n))["reusable_sensitivity"]
            for case in cases:
                delta = case["difference_reusable_minus_single_use"]
                cost = Fraction(delta["cost"]["exact"]) <= 0
                emissions = Fraction(delta["emissions"]["exact"]) <= 0
                direct[n, case["lifespan_service_uses"]] = {
                    "cost": cost, "emissions": emissions, "both": cost and emissions
                }
        for lo in range(1, 25):
            for hi in range(lo, 25):
                rows = demand_coverage(source, lo, hi)
                order = tuple(r["lifespan_service_uses"] for r in rows)
                self.assertEqual(order, source.lifespans)
                for row in rows:
                    life = row["lifespan_service_uses"]
                    for metric in ("cost", "emissions", "both"):
                        hits = [n for n in range(lo, hi + 1) if direct[n, life][metric]]
                        expected = summary(0)
                        if hits:
                            missed = (n for n in range(hits[0], hi + 1) if n not in hits)
                            miss = next(missed, None)
                            expected = summary(len(hits), hits[0], hits[-1], miss)
                        self.assertEqual(row[metric], expected, (lo, hi, life, metric))

    def test_bounds_are_positive_ordered_service_counts_without_coercion(self):
        source = parse_input(EXAMPLE.read_bytes())
        for bounds in [(0, 1), (3, 2), (1, 1_000_000_001), (True, 3), (1, 2.0)]:
            with self.subTest(bounds=bounds), self.assertRaises(InputError):
                demand_coverage(source, *bounds)
