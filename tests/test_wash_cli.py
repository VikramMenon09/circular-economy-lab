import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from unittest.mock import patch

from circular_economy_lab.inputs import InputError
from circular_economy_lab.report import build_report
from circular_economy_lab.text_report import encode_text_report
from circular_economy_lab.wash_sensitivity import build_wash_report
from circular_economy_lab.wash_text import encode_wash_text_report

ROOT = Path(__file__).resolve().parents[1]
BASE = (ROOT / "examples/hypothetical-packaging.json").read_bytes()
GRID = (ROOT / "examples/hypothetical-wash-grid.json").read_bytes()


def literal_line(value):
    encoded = json.dumps(value, ensure_ascii=True)
    for character in "<>&`[]*_~":
        encoded = encoded.replace(character, f"\\u{ord(character):04x}")
    return encoded


class WashTextTests(unittest.TestCase):
    def test_review_preserves_base_report_and_both_original_inputs(self):
        base = BASE.replace(b"\n", b"\r\n")
        grid = GRID.replace(b"\n", b"\r\n")
        report = build_wash_report(base, grid)
        result = encode_wash_text_report(report)
        self.assertEqual(result, encode_wash_text_report(build_wash_report(base, grid)))
        text = result.decode("ascii")
        self.assertIn(encode_text_report(build_report(base)).decode("ascii"), text)
        self.assertIn(hashlib.sha256(base).hexdigest(), text)
        self.assertIn(hashlib.sha256(grid).hexdigest(), text)
        self.assertEqual(json.loads(text.splitlines()[-1]).encode("utf-8"), grid)
        lines = text.splitlines()
        original_marker = lines.index("ORIGINAL INPUT - ONE ESCAPED JSON STRING (UNWRAPPED)")
        self.assertEqual(json.loads(lines[original_marker + 3]).encode("utf-8"), base)
        self.assertIn('Base data kind: "hypothetical"', text)
        self.assertIn('Grid assumptions kind: "hypothetical"', text)
        self.assertIn('base provenance does not verify', text)
        self.assertIn("base input literal follows its Decode instruction", text)
        self.assertIn("final line of the complete wash report contains the GRID input", text)

    def test_every_grid_quantity_is_bound_to_its_case_label_and_unit(self):
        report = build_wash_report(BASE, GRID)
        text = encode_wash_text_report(report).decode("ascii")
        labels = {
            "wash_cost_per_use": "Wash cost per use", "wash_kg_co2e_per_use": "Wash emissions per use",
            "cost": "Total cost", "emissions": "Total emissions",
            "cost_per_service": "Cost per service", "emissions_per_service": "Emissions per service",
            "acquisition_cost": "Acquisition cost", "washing_cost": "Washing cost",
            "embodied_emissions": "Embodied emissions", "washing_emissions": "Washing emissions",
        }
        count = 0
        def expected(label, value, signed=False):
            def sign(s): return ("+" + s) if signed and Fraction(s) > 0 else s
            return f"  {label}: exact={sign(value['exact'])}; rounded={sign(value['decimal'])}; unit={literal_line(value['unit'])}"
        for case in report["cases"]:
            after = text.split(f"GRID CASE {case['case_id']} - EXACT DETAIL\n", 1)[1]
            block = after.split("\nGRID CASE ", 1)[0].split("\nGRID PROVENANCE", 1)[0]
            self.assertIn(f"Lifespan (total uses per container): {case['lifespan_service_uses']}", block)
            for key in ("wash_cost_per_use", "wash_kg_co2e_per_use", "cost", "emissions", "cost_per_service", "emissions_per_service"):
                self.assertIn(expected(labels[key], case[key]), block); count += 1
            for key, quantity in case["components"].items():
                self.assertIn(expected(labels[key], quantity), block); count += 1
            for group, prefix in (("difference_reusable_minus_single_use", "Delta"), ("difference_from_base_same_lifespan", "Change")):
                for key, quantity in case[group].items():
                    self.assertIn(expected(f"{prefix} {labels[key].lower()}", quantity, True), block); count += 1
        self.assertEqual(count, 18 * 18)
        first = report["cases"][0]
        self.assertEqual(first["cost"]["exact"], "420")
        self.assertEqual(first["emissions"]["exact"], "85")
        self.assertEqual(first["difference_from_base_same_lifespan"]["cost"]["exact"], "-30")
        self.assertEqual(first["difference_from_base_same_lifespan"]["emissions"]["exact"], "-5")

    def test_grid_provenance_is_literal_and_output_limit_is_enforced(self):
        grid = json.loads(GRID)
        grid["provenance"]["kind"] = "user_supplied"
        grid["provenance"]["description"] = '<script>example</script>\n# title\t\u202e' * 20
        grid["provenance"]["sources"] = ['[link](https://example.invalid/) `code` & data']
        raw = json.dumps(grid, ensure_ascii=False).encode("utf-8")
        report = build_wash_report(BASE, raw)
        text = encode_wash_text_report(report).decode("ascii")
        self.assertNotIn('<script>', text)
        self.assertNotIn('\u202e', text)
        kind_line = next(line for line in text.splitlines() if line.startswith("Grid assumptions kind: "))
        self.assertEqual(json.loads(kind_line.split(": ", 1)[1]), "user_supplied")
        self.assertEqual(json.loads(text.splitlines()[-1]).encode("utf-8"), raw)
        with patch('circular_economy_lab.wash_text.MAX_WASH_REPORT_BYTES', 1):
            with self.assertRaises(InputError): encode_wash_text_report(report)


class WashCommandTests(unittest.TestCase):
    def run_cli(self, *arguments):
        return subprocess.run([sys.executable, '-m', 'circular_economy_lab', *map(str, arguments)],
                              cwd=ROOT, capture_output=True, timeout=10)

    def test_both_formats_stdout_and_files_are_deterministic_and_preserve_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory); base = parent / 'base.json'; grid = parent / 'grid.json'
            base.write_bytes(BASE); grid.write_bytes(GRID)
            for format_name in ('json', 'text'):
                output = parent / ('report.' + format_name)
                args = ['wash-sensitivity', base, grid, '--format', format_name]
                stdout = self.run_cli(*args); saved = self.run_cli(*args, '--output', output)
                self.assertEqual(stdout.returncode, 0, stdout.stderr)
                self.assertEqual(saved.returncode, 0, saved.stderr)
                self.assertEqual(saved.stdout, b'')
                self.assertEqual(output.read_bytes(), stdout.stdout)
                self.assertEqual(self.run_cli(*args).stdout, stdout.stdout)
                self.assertEqual(self.run_cli(*args, '--output', output).returncode, 1)
                self.assertEqual(output.read_bytes(), stdout.stdout)
            self.assertEqual(self.run_cli('wash-sensitivity', base, grid).stdout, (parent / 'report.json').read_bytes())
            self.assertEqual(base.read_bytes(), BASE); self.assertEqual(grid.read_bytes(), GRID)
            self.assertEqual(list(parent.glob('.circular-economy-*.tmp')), [])

    def test_invalid_grid_and_input_aliases_leave_every_source_and_output_untouched(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory); base = parent / 'base.json'; grid = parent / 'grid.json'
            base.write_bytes(BASE); grid.write_bytes(GRID)
            for input_path in (base, grid):
                alias = parent / ('alias-' + input_path.name); os.link(input_path, alias)
                symlink = parent / ('link-' + input_path.name); symlink.symlink_to(input_path)
                for target in (input_path, alias, symlink):
                    result = self.run_cli('wash-sensitivity', base, grid, '--output', target)
                    self.assertEqual(result.returncode, 1); self.assertEqual(result.stdout, b'')
                    self.assertNotIn(b'Traceback', result.stderr)
            invalid = json.loads(GRID); invalid['wash_cost_per_use'] = ['0', '0.0']
            bad = json.dumps(invalid).encode(); grid.write_bytes(bad)
            for format_name in ('json', 'text'):
                target = parent / ('invalid-' + format_name)
                result = self.run_cli('wash-sensitivity', base, grid, '--format', format_name, '--output', target)
                self.assertEqual(result.returncode, 1); self.assertEqual(result.stdout, b'')
                self.assertNotIn(b'Traceback', result.stderr); self.assertFalse(target.exists())
            self.assertEqual(base.read_bytes(), BASE); self.assertEqual(grid.read_bytes(), bad)
            self.assertEqual(list(parent.glob('.circular-economy-*.tmp')), [])

    @unittest.skipUnless(os.name == 'posix', 'POSIX closed output descriptor')
    def test_closed_stdout_returns_clean_failure_for_new_command(self):
        launch = "import os,sys;os.close(1);os.execv(sys.executable,[sys.executable,'-m','circular_economy_lab','wash-sensitivity',*sys.argv[1:]])"
        result = subprocess.run([sys.executable, '-c', launch, str(ROOT / 'examples/hypothetical-packaging.json'), str(ROOT / 'examples/hypothetical-wash-grid.json'), '--format', 'text'], cwd=ROOT, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b'')
        self.assertIn(b'Standard output is closed', result.stderr)
        self.assertNotIn(b'Traceback', result.stderr)


if __name__ == '__main__': unittest.main()
