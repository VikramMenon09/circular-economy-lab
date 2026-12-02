"""Pinned real 0.4.0 artifacts protect compatibility against future builder drift."""

import hashlib
from pathlib import Path
import unittest

from circular_economy_lab import __version__
from circular_economy_lab.verification import SUPPORTED_PRODUCER_VERSIONS, verify_report

FIXTURES = Path(__file__).parent / "fixtures" / "v0.4.0"
BASE = {"role": "base", "sha256": "8df0ec5319c69c3636e743172e6f6069e5db8181d10b9f0a1f3aaf7b27afa19e", "bytes": 844}
HISTORY = {
    "comparison": {
        "sha256": "4288747d38f9793c94d74f6b130b9c918cc10775251370d6d6269b2d2917b177",
        "bytes": 6925, "type": "comparison", "inputs": [BASE],
    },
    "wash": {
        "sha256": "c90849474d7cb23769aea4dd5959b70ea349adc8c1e464217e1c17645c797b26",
        "bytes": 56765, "type": "wash_sensitivity", "inputs": [BASE, {
            "role": "grid", "sha256": "8a134556a6a34b330436d95d02c9761b677e50e5c68d613aff4e925dfa0837e1", "bytes": 476,
        }],
    },
    "demand": {
        "sha256": "09db2101c3d7179d47d0e30f5720570d8793997eb3cc09ebf5a7fc6d84ac527e",
        "bytes": 33785, "type": "demand_sensitivity", "inputs": [
            {"role": "base", "sha256": "e5608b330fbd723d1c4652c5d9af93e68a66983957cf5bbcdd2669d678c6634b", "bytes": 1077},
            {"role": "grid", "sha256": "c94cd47193fbeef9141e3d58bae2249f9f044cc5eb124a3ef30620ee35580962", "bytes": 360},
        ],
    },
}


class HistoricalVerificationTests(unittest.TestCase):
    def test_real_0_4_reports_and_embedded_sources_keep_their_pinned_identities(self):
        for name, expected in HISTORY.items():
            with self.subTest(report=name):
                raw = (FIXTURES / (name + ".json")).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), expected["sha256"])
                self.assertEqual(len(raw), expected["bytes"])
                receipt = verify_report(raw)
                self.assertEqual(receipt["result"], "verified")
                self.assertEqual(receipt["report"], {
                    "sha256": expected["sha256"], "bytes": expected["bytes"],
                    "type": expected["type"], "schema_version": 1, "producer_version": "0.4.0",
                })
                self.assertEqual(receipt["embedded_inputs"], expected["inputs"])
                self.assertEqual(receipt["tool"]["version"], __version__)
                self.assertEqual((FIXTURES / (name + ".json")).read_bytes(), raw)

    def test_current_release_is_explicitly_supported(self):
        # A release bump requires the documented compatibility review; never
        # derive the supported set automatically from the new version string.
        self.assertIn(__version__, SUPPORTED_PRODUCER_VERSIONS)


if __name__ == "__main__":
    unittest.main()
