"""Check the order mix review independently of JSON serialization."""

from hashlib import sha256
import json
from pathlib import Path
import unittest

from circular_economy_lab.mix_report import build_order_mix_report, encode_order_mix_report

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
BASE = (EXAMPLES / "hypothetical-packaging.json").read_bytes()
MIX = (EXAMPLES / "hypothetical-order-mix.json").read_bytes()


def review(base=BASE, grid=MIX):
    report = build_order_mix_report(base, grid)
    return encode_order_mix_report(report, text=True).decode("ascii")


class MixTextTests(unittest.TestCase):
    def test_summary_distinguishes_mix_from_original_base_and_counts_ties(self):
        summary, detail = review().split("SINGLE-USE FOR THE WHOLE MIX - EXACT DETAIL")
        self.assertIn("Total orders: 3\nTotal service uses: 300 (per-service denominator for the mix)", summary)
        self.assertIn('Cost unit: "USD"', summary)
        self.assertIn('Modeled emissions unit: "kg CO2e"', summary)
        rows = [" ".join(line.split()) for line in summary.strip().splitlines()[-5:]]
        self.assertEqual(rows, [
            "- Single-use 300 45.000000 15.000000 -",
            "25 Separate 14 155.000000 31.000000 No",
            "25 Pooled 12 135.000000 27.000000 No",
            "100 Separate 4 55.000000 11.000000 No",
            "100 Pooled 3 45.000000 9.000000 Yes",
        ])
        self.assertIn("Service uses (per-service denominator): 1000", detail)

    def test_separate_purchases_and_exact_signed_differences_use_the_right_units(self):
        detail = review().split("LIFE 100 - SEPARATE PURCHASES BY ORDER SIZE")[1]
        counts, separate = detail.split("SEPARATE - EXACT DETAIL")
        self.assertEqual([line.split() for line in counts.strip().splitlines()[1:]], [
            ["60", "2", "1", "2"], ["180", "1", "2", "2"],
        ])
        separate, pooled = separate.split("\nPOOLED - EXACT DETAIL")
        pooled, difference = pooled.split("SEPARATE MINUS POOLED - EXACT DETAIL")
        self.assertIn(
            'Unused service capacity: exact=100; rounded=100.000000; unit="service uses"',
            separate,
        )
        self.assertIn(
            'Delta cost per service: exact=+1/30; rounded=+0.033333; unit="USD/service use"',
            separate,
        )
        self.assertIn('Washing cost: exact=15; rounded=15.000000; unit="USD"', pooled)
        self.assertIn('Delta total emissions: exact=-6; rounded=-6.000000; unit="kg CO2e"', pooled)
        self.assertIn("Container difference: 1", difference)
        self.assertIn('Cost difference: exact=+10; rounded=+10.000000; unit="USD"', difference)
        self.assertIn('Emissions difference: exact=+2; rounded=+2.000000; unit="kg CO2e"', difference)

    def test_rounded_tie_does_not_change_the_decision(self):
        base = json.loads(BASE)
        base["reusable"]["acquisition_cost"] = "10.000000000001"
        text = review(json.dumps(base).encode())
        self.assertIn("100 Pooled 3 45.000000 9.000000 No", " ".join(text.split()))
        self.assertIn('Delta total cost: exact=+3/1000000000000; rounded=0.000000; unit="USD"', text)

    def test_large_totals_and_unused_capacity_remain_readable(self):
        base = json.loads(BASE)
        base["reusable"] = dict.fromkeys(base["reusable"], "1000000000000")
        base["lifespans"] = [1_000_000_000]
        grid = json.loads(MIX)
        grid["order_sizes"] = [{"service_uses": 1, "orders": 1_000_000_000}]
        text = review(json.dumps(base).encode(), json.dumps(grid).encode())
        summary = text.split("SINGLE-USE FOR THE WHOLE MIX - EXACT DETAIL")[0]
        header, single, separate, pooled = summary.strip().splitlines()[-4:]
        self.assertTrue(all(len(line) == len(header) for line in (single, separate, pooled)))
        self.assertEqual(separate.count("2000000000000000000000.000000"), 2)
        self.assertIn("Unused service capacity: exact=999999999000000000", text)

    def test_reversible_ascii_sources_and_separate_provenance(self):
        data = json.loads(MIX)
        data["provenance"].update(
            kind="user_supplied", description="Été\nLIFE 100", sources=["<source> ☼"],
        )
        raw = json.dumps(data, ensure_ascii=False, indent=2).replace("\n", "\r\n").encode()
        base = BASE + b"  \n"
        text = review(base, raw)
        self.assertEqual(text, review(base, raw))
        self.assertIn('Base data kind: "hypothetical"', text)
        self.assertIn(r'Order mix data kind: "user\u005fsupplied"', text)
        self.assertIn(r'Order mix description: "\u00c9t\u00e9\nLIFE 100"', text)
        self.assertIn(r'Order mix source 1: "\u003csource\u003e \u263c"', text)
        self.assertIn(sha256(base).hexdigest(), text)
        self.assertIn(sha256(raw).hexdigest(), text)
        lines = text.splitlines()
        marker = lines.index("ORIGINAL INPUT - ONE ESCAPED JSON STRING (UNWRAPPED)")
        self.assertEqual(json.loads(lines[marker + 3]).encode(), base)
        self.assertEqual(json.loads(lines[-1]).encode(), raw)
