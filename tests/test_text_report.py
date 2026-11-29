"""Independent values, literal recovery and normal CLI checks for text reports."""

from collections import Counter
from contextlib import redirect_stderr
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from circular_economy_lab import __version__
from circular_economy_lab.cli import main
from circular_economy_lab.report import build_report
from circular_economy_lab.text_report import encode_text_report

ROOT = Path(__file__).resolve().parents[1]
RAW = (ROOT / "examples/hypothetical-packaging.json").read_bytes()
QUANTITY = re.compile(
    r'^  ([^:\n]+): exact=([^;\n]+); rounded=([^;\n]+); unit=("[^\n]*")$',
    re.MULTILINE,
)


def quantity_rows(text):
    return {
        label: (exact, rounded, json.loads(unit))
        for label, exact, rounded, unit in QUANTITY.findall(text)
    }


def field(text, label):
    lines = text.splitlines()
    prefix = label + ": "
    for index, line in enumerate(lines):
        if line.startswith(prefix):
            return json.loads(line[len(prefix) :])
        if line == label + " (join decoded JSON strings):":
            parts = []
            for chunk in lines[index + 1 :]:
                if not chunk.startswith('  "'):
                    break
                parts.append(json.loads(chunk.strip()))
            return "".join(parts)
    raise AssertionError(f"Missing field {label}")


def text_for(data):
    return encode_text_report(build_report(json.dumps(data).encode())).decode("ascii")


class TextFormattingTests(unittest.TestCase):
    def test_example_shows_hand_calculated_values_and_complete_declarations(self):
        data = json.loads(RAW)
        data["lifespans"] = [100, 25]
        raw = json.dumps(data).encode("utf-8")
        report = build_report(raw)
        original_report = deepcopy(report)
        payload = encode_text_report(report)
        self.assertEqual(report, original_report)
        text = payload.decode("ascii")
        top, details = text.split("SINGLE-USE - EXACT DETAIL", 1)
        self.assertLess(top.index('Data kind: "hypothetical"'), top.index("TOTALS"))
        self.assertIn("Service uses (per-service denominator): 1000", top)
        self.assertIn("0.000000 can represent a nonzero exact value", top)
        self.assertEqual(field(top, "Tool version"), __version__)
        self.assertIn("JSON report schema version: 1", top)
        table_rows = [
            line.split()
            for line in top.splitlines()
            if line.startswith(("Single-use ", "Reusable L="))
        ]
        self.assertEqual(
            table_rows,
            [
                ["Single-use", "1000", "150.000000", "50.000000"],
                ["Reusable", "L=100", "10", "150.000000", "30.000000"],
                ["Reusable", "L=25", "40", "450.000000", "90.000000"],
            ],
        )
        self.assertEqual(
            re.findall(
                r"^REUSABLE - L=(\d+) TOTAL USES PER CONTAINER$", text, re.MULTILINE
            ),
            ["100", "25"],
        )
        single, long, short = details.split("REUSABLE - ")
        self.assertEqual(
            quantity_rows(single)["Cost per service"],
            ("3/20", "0.150000", "USD/service use"),
        )
        short_values = quantity_rows(short)
        self.assertEqual(short_values["Total cost"], ("450", "450.000000", "USD"))
        self.assertEqual(short_values["Acquisition cost"], ("400", "400.000000", "USD"))
        self.assertEqual(
            short_values["Washing emissions"], ("10", "10.000000", "kg CO2e")
        )
        self.assertEqual(
            short_values["Delta total cost"], ("+300", "+300.000000", "USD")
        )
        self.assertEqual(
            short_values["Delta emissions per service"],
            ("+1/25", "+0.040000", "kg CO2e/service use"),
        )
        long_values = quantity_rows(long)
        self.assertEqual(long_values["Delta total cost"], ("0", "0.000000", "USD"))
        self.assertEqual(
            long_values["Delta total emissions"], ("-20", "-20.000000", "kg CO2e")
        )
        self.assertIn('Reusable wash cost: value="0.05"; unit="USD/service use"', text)
        self.assertEqual(
            field(text, "System boundary"), json.loads(RAW)["system_boundary"]
        )
        self.assertEqual(
            field(text, "Provenance description"),
            json.loads(RAW)["provenance"]["description"],
        )
        self.assertIn("Source citations: 0", text)
        for number, note in enumerate(build_report(RAW)["model_notes"], 1):
            self.assertEqual(field(text, f"Note {number}"), note)
        self.assertEqual(payload, encode_text_report(build_report(raw)))
        self.assertTrue(all(len(line) <= 96 for line in text.splitlines()[:-1]))

    def test_nondivisible_replacements_and_exact_per_service_fractions_survive(self):
        data = json.loads(RAW)
        data.update(service_uses=7, lifespans=[3])
        data["reusable"] = {
            "acquisition_cost": "2",
            "embodied_kg_co2e": "3",
            "wash_cost_per_use": "0.1",
            "wash_kg_co2e_per_use": "0.2",
        }
        data["single_use"] = {"acquisition_cost": "1", "embodied_kg_co2e": "0.5"}
        text = text_for(data).split("REUSABLE - L=3 TOTAL USES PER CONTAINER", 1)[1]
        self.assertIn("Containers purchased: 3", text)
        self.assertIn("Unused service capacity: 2", text)
        values = quantity_rows(text)
        self.assertEqual(values["Total cost"], ("67/10", "6.700000", "USD"))
        self.assertEqual(values["Total emissions"], ("52/5", "10.400000", "kg CO2e"))
        self.assertEqual(
            values["Cost per service"], ("67/70", "0.957143", "USD/service use")
        )
        self.assertEqual(values["Delta total cost"], ("-3/10", "-0.300000", "USD"))

    def test_zero_and_tiny_negative_differences_keep_exact_sign_and_existing_rounding(
        self,
    ):
        data = json.loads(RAW)
        data.update(service_uses=1, lifespans=[1])
        for section in ("reusable", "single_use"):
            data[section] = dict.fromkeys(data[section], "0")
        zeros = quantity_rows(text_for(data).split("REUSABLE - ", 1)[1])
        self.assertTrue(
            all(
                exact == "0" and decimal == "0.000000"
                for exact, decimal, _ in zeros.values()
            )
        )
        data["single_use"]["acquisition_cost"] = "0.000000000001"
        values = quantity_rows(text_for(data).split("REUSABLE - ", 1)[1])
        self.assertEqual(
            values["Delta total cost"], ("-1/1000000000000", "0.000000", "USD")
        )
        self.assertEqual(
            values["Delta cost per service"],
            ("-1/1000000000000", "0.000000", "USD/service use"),
        )

    def test_every_json_quantity_is_retained_without_truncation_at_work_bounds(self):
        data = json.loads(RAW)
        data.update(service_uses=999_999_999, lifespans=list(range(1, 33)))
        data["reusable"] = {
            "acquisition_cost": "999999999999.000000000001",
            "embodied_kg_co2e": "0.000000000001",
            "wash_cost_per_use": "0.000000000003",
            "wash_kg_co2e_per_use": "999999999999.999999999999",
        }
        report = build_report(json.dumps(data).encode())
        text = encode_text_report(report).decode("ascii")
        expected = []

        def visit(value):
            if isinstance(value, dict):
                if set(value) == {"exact", "decimal", "unit"}:
                    expected.append(
                        (
                            Fraction(value["exact"]),
                            Decimal(value["decimal"]),
                            value["unit"],
                        )
                    )
                else:
                    for child in value.values():
                        visit(child)
            elif isinstance(value, list):
                for child in value:
                    visit(child)

        visit(report)
        actual = [
            (Fraction(exact), Decimal(rounded), json.loads(unit))
            for _, exact, rounded, unit in QUANTITY.findall(text)
        ]
        self.assertEqual(len(actual), 4 + 32 * 12)
        self.assertEqual(Counter(actual), Counter(expected))
        total_fields = {
            "Total cost": "cost",
            "Total emissions": "emissions",
            "Cost per service": "cost_per_service",
            "Emissions per service": "emissions_per_service",
        }
        component_fields = {
            "Acquisition cost": "acquisition_cost",
            "Washing cost": "washing_cost",
            "Embodied emissions": "embodied_emissions",
            "Washing emissions": "washing_emissions",
        }
        delta_fields = {
            "Delta total cost": "cost",
            "Delta total emissions": "emissions",
            "Delta cost per service": "cost_per_service",
            "Delta emissions per service": "emissions_per_service",
        }

        def assert_labeled_quantities(block, expected_values):
            rows = quantity_rows(block)
            self.assertEqual(set(rows), set(expected_values))
            for label, quantity in expected_values.items():
                with self.subTest(label=label):
                    exact, rounded, unit = rows[label]
                    self.assertEqual(
                        (exact.removeprefix("+"), rounded.removeprefix("+"), unit),
                        (quantity["exact"], quantity["decimal"], quantity["unit"]),
                    )

        single = text.split("SINGLE-USE - EXACT DETAIL", 1)[1].split("REUSABLE - ", 1)[
            0
        ]
        with self.subTest(scenario="single-use"):
            assert_labeled_quantities(
                single,
                {
                    label: report["single_use"][key]
                    for label, key in total_fields.items()
                },
            )
        for case in report["reusable_sensitivity"]:
            block = text.split(
                f"REUSABLE - L={case['lifespan_service_uses']} TOTAL USES PER CONTAINER",
                1,
            )[1].split("REUSABLE - ", 1)[0]
            self.assertIn(
                f"Containers purchased: {case['containers_purchased']}", block
            )
            self.assertIn(
                f"Unused service capacity: {case['unused_service_capacity']}", block
            )
            with self.subTest(lifespan=case["lifespan_service_uses"]):
                assert_labeled_quantities(
                    block,
                    {
                        **{label: case[key] for label, key in total_fields.items()},
                        **{
                            label: case["components"][key]
                            for label, key in component_fields.items()
                        },
                        **{
                            label: case["difference_reusable_minus_single_use"][key]
                            for label, key in delta_fields.items()
                        },
                    },
                )

    def test_arbitrary_strings_are_literal_ascii_and_original_utf8_bytes_are_recoverable(
        self,
    ):
        data = json.loads(RAW)
        data["name"] = (
            "Caf\u00e9 <img src=x> & `x` [link](x) *bold* _word_ ~~x~~\u202e\n\t"
        )
        data["provenance"]["description"] = (
            'Quoted "name" \\ tab\tline\n\u202e\U0001f9d0 <>&`[]*_~ ' * 12
        )
        data["provenance"]["sources"] = [
            "Source [A] <https://example.test/?a=1&b=2>\nnext\tcolumn"
        ]
        raw = (
            json.dumps(data, ensure_ascii=False, indent=2)
            .replace("\n", "\r\n")
            .encode("utf-8")
        )
        text = encode_text_report(build_report(raw)).decode("ascii")
        self.assertEqual(field(text, "Name"), data["name"])
        self.assertEqual(
            field(text, "Provenance description"), data["provenance"]["description"]
        )
        self.assertEqual(field(text, "Source 1"), data["provenance"]["sources"][0])
        self.assertTrue(
            all(character == "\n" or 32 <= ord(character) < 127 for character in text)
        )
        for character in "<>&`[]*_~":
            self.assertNotIn(character, text)
        self.assertIn("\\u202e", text)
        self.assertIn("\\n", text)
        self.assertIn("\\t", text)
        self.assertTrue(all(len(line) <= 96 for line in text.splitlines()[:-1]))
        recovered = json.loads(text.splitlines()[-1]).encode("utf-8")
        self.assertEqual(recovered, raw)
        self.assertEqual(
            hashlib.sha256(recovered).hexdigest(), field(text, "Input SHA-256")
        )


class TextCommandTests(unittest.TestCase):
    def run_cli(self, *arguments):
        return subprocess.run(
            [sys.executable, "-m", "circular_economy_lab", *map(str, arguments)],
            cwd=ROOT,
            capture_output=True,
            timeout=10,
        )

    def test_json_default_and_explicit_format_are_byte_identical(self):
        source = ROOT / "examples/hypothetical-packaging.json"
        default = self.run_cli("compare", source)
        explicit = self.run_cli("compare", source, "--format", "json")
        self.assertEqual(default.returncode, 0, default.stderr)
        self.assertEqual(explicit.returncode, 0, explicit.stderr)
        self.assertEqual(default.stdout, explicit.stdout)
        self.assertEqual(json.loads(default.stdout)["tool"]["version"], __version__)

    def test_text_stdout_file_replay_and_determinism_use_normal_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.json"
            output = Path(directory) / "report.txt"
            source.write_bytes(RAW)
            first = self.run_cli("compare", source, "--format", "text")
            second = self.run_cli(
                "compare", source, "--format", "text", "--output", output
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(second.stdout, b"")
            self.assertEqual(output.read_bytes(), first.stdout)
            recovered = json.loads(
                first.stdout.decode("ascii").splitlines()[-1]
            ).encode("utf-8")
            self.assertEqual(recovered, RAW)
            source.write_bytes(recovered)
            replay = self.run_cli("compare", source, "--format", "text")
            self.assertEqual(replay.stdout, first.stdout)
            self.assertEqual(source.read_bytes(), RAW)

    def test_text_refuses_existing_paths_aliases_and_invalid_input_without_partial_outputs(
        self,
    ):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            source = parent / "input.json"
            source.write_bytes(RAW)
            existing = parent / "report.txt"
            existing.write_bytes(b"earlier report")
            alias = parent / "alias.json"
            os.link(source, alias)
            for target in (source, alias, existing, parent / "missing" / "report.txt"):
                result = self.run_cli(
                    "compare", source, "--format", "text", "--output", target
                )
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, b"")
                self.assertEqual(source.read_bytes(), RAW)
                self.assertEqual(existing.read_bytes(), b"earlier report")
            source.write_bytes(b'{"schema_version": true}')
            output = parent / "new.txt"
            result = self.run_cli(
                "compare", source, "--format", "text", "--output", output
            )
            self.assertEqual(result.returncode, 1)
            self.assertFalse(output.exists())
            bad_format = self.run_cli(
                "compare", source, "--format", "html", "--output", output
            )
            self.assertEqual(bad_format.returncode, 2)
            self.assertFalse(output.exists())
            self.assertEqual(list(parent.glob(".circular-economy-*.tmp")), [])

    def test_text_publication_failure_uses_existing_atomic_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report.txt"
            errors = io.StringIO()
            with (
                patch(
                    "circular_economy_lab.files.os.link",
                    side_effect=OSError("injected link failure"),
                ),
                redirect_stderr(errors),
            ):
                status = main(
                    [
                        "compare",
                        str(ROOT / "examples/hypothetical-packaging.json"),
                        "--format",
                        "text",
                        "--output",
                        str(output),
                    ]
                )
            self.assertEqual(status, 1)
            self.assertIn("injected link failure", errors.getvalue())
            self.assertFalse(output.exists())
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_text_reuses_clean_stdout_failure_handling(self):
        read_descriptor, write_descriptor = os.pipe()
        os.close(read_descriptor)
        try:
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "circular_economy_lab",
                    "compare",
                    str(ROOT / "examples/hypothetical-packaging.json"),
                    "--format",
                    "text",
                ],
                cwd=ROOT,
                stdout=write_descriptor,
                stderr=subprocess.PIPE,
                timeout=10,
            )
        finally:
            os.close(write_descriptor)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(b"circular-economy-lab: error:", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertNotIn(b"Exception ignored", result.stderr)


if __name__ == "__main__":
    unittest.main()
