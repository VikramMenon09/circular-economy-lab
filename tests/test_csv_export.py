"""Verified CSV quantity coverage, exact arithmetic examples and safe tokens."""

from copy import deepcopy
import csv
from fractions import Fraction
import hashlib
from io import StringIO
import json
from pathlib import Path
import socket
import subprocess
import unittest
from unittest.mock import patch
import urllib.request

from circular_economy_lab import __version__, csv_export
from circular_economy_lab.demand_sensitivity import build_demand_report
from circular_economy_lab.inputs import InputError, MAX_INPUT_BYTES
from circular_economy_lab.report import build_report, encode_report
from circular_economy_lab.verification import MAX_REPORT_BYTES, verify_report
from circular_economy_lab.wash_sensitivity import build_wash_report

ROOT = Path(__file__).resolve().parents[1]
COLUMNS = (
    "csv_schema_version", "report_type", "producer_version", "exporter_version",
    "scope", "case_id", "service_uses", "lifespan_service_uses", "metric",
    "value_exact", "value_decimal", "unit", "report_sha256", "base_input_sha256",
    "grid_input_sha256", "base_provenance_kind", "grid_provenance_kind",
)
TOTALS = ("cost", "emissions", "cost_per_service", "emissions_per_service")
SINGLE_METRICS = tuple("single_use." + name for name in ("containers_purchased", *TOTALS))
REUSABLE_METRICS = (
    *("reusable." + name for name in ("containers_purchased", "unused_service_capacity", *TOTALS)),
    *("components." + name for name in (
        "acquisition_cost", "washing_cost", "embodied_emissions", "washing_emissions"
    )),
    *("difference_reusable_minus_single_use." + name for name in TOTALS),
)
WASH_METRICS = (
    "wash_cost_per_use", "wash_kg_co2e_per_use", *REUSABLE_METRICS,
    *("difference_from_base_same_lifespan." + name for name in TOTALS),
)
# CSV pins include exporter version 0.10.0 and the exact schema 1 wire bytes.
# Exporter-version or wire changes require compatibility review; never silently
# normalize the exporter version or refresh these hashes to hide a change.
HISTORICAL = {
    "comparison": (
        "4288747d38f9793c94d74f6b130b9c918cc10775251370d6d6269b2d2917b177", 33,
        "038101d096f7c5252aa509301f8988eb013329765bbf21905e4e2722991d4450",
    ),
    "wash": (
        "c90849474d7cb23769aea4dd5959b70ea349adc8c1e464217e1c17645c797b26", 393,
        "60552e821afa47d19c6d2ef28ccd4d52b7949675728f8ba79c80eded276a3e22",
    ),
    "demand": (
        "09db2101c3d7179d47d0e30f5720570d8793997eb3cc09ebf5a7fc6d84ac527e", 223,
        "99c9ccd7c5600254df5b413c9df15f75156f5c6c5f8763cf800e3ef2682d184c",
    ),
}


def encoded(data):
    return (json.dumps(data, ensure_ascii=True, indent=2) + "\n").encode("ascii")


def base_data():
    return {
        "schema_version": 1, "name": "Hypothetical seven-service arithmetic",
        "currency": "USD", "service_uses": 7, "lifespans": [4, 3],
        "reusable": {
            "acquisition_cost": "2", "embodied_kg_co2e": "3",
            "wash_cost_per_use": "0.1", "wash_kg_co2e_per_use": "0.2",
        },
        "single_use": {"acquisition_cost": "1", "embodied_kg_co2e": "0.5"},
        "system_boundary": "Invented equivalent service, acquisition and washing only.",
        "provenance": {
            "kind": "hypothetical", "description": "Invented factors, not observations.",
            "sources": ["Unverified arithmetic example"],
        },
    }


def wash_data():
    return {
        "schema_version": 1, "wash_cost_per_use": ["0", "0.3"],
        "wash_kg_co2e_per_use": ["0.4", "0.2"],
        "provenance": {
            "kind": "user_supplied", "description": "Unverified independent wash assumptions.",
            "sources": ["Unverified wash citation"],
        },
    }


def demand_data():
    return {
        "schema_version": 1, "service_uses": [5, 4],
        "provenance": {
            "kind": "user_supplied", "description": "Unverified independent demands.",
            "sources": ["Unverified demand citation"],
        },
    }


BASE = encoded(base_data())
WASH = encoded(wash_data())
DEMAND = encoded(demand_data())


def reports(base=BASE, wash=WASH, demand=DEMAND):
    return [build_report(base), build_wash_report(base, wash), build_demand_report(base, demand)]


def read_rows(payload):
    reader = csv.DictReader(StringIO(payload.decode("ascii"), newline=""))
    assert tuple(reader.fieldnames) == COLUMNS
    return list(reader)


def sha(raw):
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def scalar_results(value, path=()):
    """Discover source result leaves independently of the exporter's traversal."""
    if isinstance(value, dict):
        if set(value) == {"exact", "decimal", "unit"}:
            yield path, ("exact:" + value["exact"], value["decimal"], value["unit"])
        else:
            for key, child in value.items():
                yield from scalar_results(child, (*path, key))
    elif path[-1] in ("containers_purchased", "unused_service_capacity"):
        unit = "containers" if path[-1] == "containers_purchased" else "service uses"
        yield path, (f"exact:{value}", f"{value}.000000", unit)


class CsvExportTests(unittest.TestCase):
    def assert_complete_mapping(self, raw):
        report = json.loads(raw)
        kind = report.get("report_type", "comparison")
        base = report if kind == "comparison" else report["base"]
        rows = read_rows(csv_export.export_report_csv(raw))
        groups = [("base_single_use", 0, base["service_uses"], "", base["single_use"], SINGLE_METRICS)]
        groups.extend(
            ("base_reusable", index, base["service_uses"], result["lifespan_service_uses"],
             result, REUSABLE_METRICS)
            for index, result in enumerate(base["reusable_sensitivity"], 1)
        )
        if kind != "comparison":
            groups.extend(
                ("wash_case" if kind == "wash_sensitivity" else "demand_case",
                 result["case_id"], result.get("service_uses", base["service_uses"]),
                 result["lifespan_service_uses"], result,
                 WASH_METRICS if kind == "wash_sensitivity" else (*SINGLE_METRICS, *REUSABLE_METRICS))
                for result in report["cases"]
            )
        offset = 0
        for scope, case_id, demand, lifespan, source, metric_order in groups:
            chunk = rows[offset:offset + len(metric_order)]
            self.assertEqual([row["metric"] for row in chunk], list(metric_order))
            expected = {}
            for path, value in scalar_results(source):
                metric = ".".join(path)
                if len(path) == 1 and path[0] not in ("wash_cost_per_use", "wash_kg_co2e_per_use"):
                    metric = ("single_use." if scope == "base_single_use" else "reusable.") + metric
                expected[metric] = value
            self.assertEqual(set(expected), set(metric_order))
            self.assertEqual(len(expected), len(chunk))
            for row in chunk:
                self.assertEqual((row["value_exact"], row["value_decimal"], row["unit"]), expected[row["metric"]])
                self.assertEqual((row["scope"], row["case_id"], row["service_uses"], row["lifespan_service_uses"]),
                                 (scope, str(case_id), str(demand), str(lifespan)))
                self.assertEqual(row["csv_schema_version"], "1")
                self.assertEqual(row["report_type"], kind)
                self.assertEqual(row["producer_version"], "v" + report["tool"]["version"])
                self.assertEqual(row["exporter_version"], "v" + __version__)
                self.assertEqual(row["report_sha256"], sha(raw))
                self.assertEqual(row["base_input_sha256"], sha(base["input"]["original_json"].encode("utf-8")))
                self.assertEqual(row["base_provenance_kind"], base["provenance"]["kind"])
                self.assertEqual(row["grid_input_sha256"], "" if kind == "comparison" else
                                 sha(report["grid_input"]["original_json"].encode("utf-8")))
                self.assertEqual(row["grid_provenance_kind"], "" if kind == "comparison" else
                                 report["grid_provenance"]["kind"])
            offset += len(chunk)
        self.assertEqual(offset, len(rows))
        return rows

    def reject_before_writer(self, raw):
        with patch.object(csv_export.csv, "writer", side_effect=AssertionError("CSV started before verification")) as writer:
            with self.assertRaises(InputError):
                csv_export.export_report_csv(raw)
            writer.assert_not_called()

    def test_every_quantity_count_unit_and_context_is_mapped_in_fixed_declared_order(self):
        expected_counts = (33, 193, 109)
        for report, expected in zip(reports(), expected_counts):
            with self.subTest(kind=report.get("report_type", "comparison")):
                self.assertEqual(len(self.assert_complete_mapping(encoded(report))), expected)

    def test_hand_worked_comparison_retains_negative_fractions_and_count_units(self):
        rows = read_rows(csv_export.export_report_csv(encoded(build_report(BASE))))
        first = {row["metric"]: row for row in rows if row["scope"] == "base_reusable" and row["case_id"] == "1"}
        expectations = {
            "reusable.containers_purchased": ("exact:2", "2.000000", "containers"),
            "reusable.unused_service_capacity": ("exact:1", "1.000000", "service uses"),
            "reusable.cost": ("exact:47/10", "4.700000", "USD"),
            "reusable.emissions_per_service": ("exact:37/35", "1.057143", "kg CO2e/service use"),
            "difference_reusable_minus_single_use.cost_per_service": ("exact:-23/70", "-0.328571", "USD/service use"),
            "components.acquisition_cost": ("exact:4", "4.000000", "USD"),
        }
        for metric, expected in expectations.items():
            self.assertEqual(tuple(first[metric][name] for name in ("value_exact", "value_decimal", "unit")), expected)

    def test_independent_demand_replenishment_and_wash_changes_have_matching_context(self):
        base = base_data()
        base["lifespans"] = [4]
        base["single_use"]["acquisition_cost"] = "0.6"
        base["reusable"]["wash_cost_per_use"] = "0"
        demand_rows = read_rows(csv_export.export_report_csv(encoded(build_demand_report(encoded(base), DEMAND))))
        by_demand = {(row["service_uses"], row["metric"]): row for row in demand_rows if row["scope"] == "demand_case"}
        for demand, total, difference, per_service in (("4", "12/5", "-2/5", "-1/10"), ("5", "3", "1", "1/5")):
            self.assertEqual(by_demand[(demand, "single_use.cost")]["value_exact"], "exact:" + total)
            self.assertEqual(by_demand[(demand, "difference_reusable_minus_single_use.cost")]["value_exact"], "exact:" + difference)
            self.assertEqual(by_demand[(demand, "difference_reusable_minus_single_use.cost_per_service")]["value_exact"], "exact:" + per_service)
        wash_rows = read_rows(csv_export.export_report_csv(encoded(build_wash_report(BASE, WASH))))
        first = {row["metric"]: row for row in wash_rows if row["scope"] == "wash_case" and row["case_id"] == "1"}
        self.assertEqual(first["wash_cost_per_use"]["value_exact"], "exact:0")
        self.assertEqual(first["wash_kg_co2e_per_use"]["value_exact"], "exact:2/5")
        self.assertEqual(first["difference_from_base_same_lifespan.cost"]["value_exact"], "exact:-7/10")
        self.assertEqual(first["difference_from_base_same_lifespan.cost_per_service"]["value_exact"], "exact:-1/10")
        self.assertEqual(first["difference_from_base_same_lifespan.emissions"]["value_exact"], "exact:7/5")

    def test_tiny_positive_and_negative_exact_values_survive_rounded_zero(self):
        base = base_data()
        base.update(service_uses=1, lifespans=[1])
        base["reusable"] = dict.fromkeys(base["reusable"], "0")
        base["single_use"]["acquisition_cost"] = "0.000000000001"
        rows = read_rows(csv_export.export_report_csv(encoded(build_report(encoded(base)))))
        by_metric = {row["metric"]: row for row in rows}
        self.assertEqual(by_metric["single_use.cost"]["value_exact"], "exact:1/1000000000000")
        self.assertEqual(by_metric["difference_reusable_minus_single_use.cost"]["value_exact"], "exact:-1/1000000000000")
        self.assertEqual(by_metric["single_use.cost"]["value_decimal"], "0.000000")
        self.assertEqual(by_metric["difference_reusable_minus_single_use.cost"]["value_decimal"], "0.000000")

    def test_csv_is_deterministic_ascii_quote_all_rectangular_and_crlf_without_bom(self):
        for report in reports():
            raw = encoded(report)
            payload = csv_export.export_report_csv(raw)
            self.assertEqual(payload, csv_export.export_report_csv(raw))
            self.assertFalse(payload.startswith(b"\xef\xbb\xbf"))
            self.assertTrue(payload.endswith(b"\r\n"))
            self.assertNotIn(b"\n", payload.replace(b"\r\n", b""))
            self.assertNotIn(b"\r", payload.replace(b"\r\n", b""))
            for line in payload.decode("ascii").split("\r\n")[:-1]:
                self.assertRegex(line, r'^"[^"\r\n]*"(?:,"[^"\r\n]*"){16}$')
            all_rows = list(csv.reader(StringIO(payload.decode("ascii"), newline="")))
            self.assertEqual(tuple(all_rows[0]), COLUMNS)
            self.assertTrue(all(len(row) == 17 for row in all_rows))
            for row in read_rows(payload):
                self.assertRegex(row["value_decimal"], r"^-?(?:0|[1-9][0-9]*)\.[0-9]{6}$")
                self.assertTrue(row["value_exact"].startswith("exact:"))
                self.assertEqual("exact:" + str(Fraction(row["value_exact"][6:])), row["value_exact"])
                self.assertNotRegex(row["value_exact"], r"^[=+\-@\t\r\n]")

    def test_formula_control_unicode_and_provenance_prose_never_enter_csv(self):
        base = base_data()
        markers = [
            '=HYPERLINK("https://example.invalid","café 🧺")',
            "+UNTRUSTED_BOUNDARY\n\t", "-UNTRUSTED_DESCRIPTION", "@UNTRUSTED_CITATION",
            "\tUNTRUSTED_TAB", "\u202eUNTRUSTED_UNICODE",
        ]
        base["name"], base["system_boundary"], base["provenance"]["description"] = markers[:3]
        base["provenance"]["sources"] = markers[3:]
        base["currency"] = "ABC_DEF12345"
        wash = wash_data()
        demand = demand_data()
        for grid in (wash, demand):
            grid["provenance"]["description"] = markers[0]
            grid["provenance"]["sources"] = markers[1:]
        for report in reports(encoded(base), encoded(wash), encoded(demand)):
            raw = encoded(report)
            rows = self.assert_complete_mapping(raw)
            payload = csv_export.export_report_csv(raw)
            for marker in markers:
                self.assertNotIn(marker.encode("utf-8"), payload)
            self.assertNotIn(b"UNTRUSTED", payload)
            self.assertNotIn(b"HYPERLINK", payload)
            self.assertIn("ABC_DEF12345", {row["unit"] for row in rows})
            self.assertIn("ABC_DEF12345/service use", {row["unit"] for row in rows})
            self.assertTrue({row["base_provenance_kind"] for row in rows} <= {"hypothetical", "user_supplied"})

    def test_actual_report_and_source_byte_hashes_survive_unicode_crlf_and_outer_reformatting(self):
        base = base_data()
        base["name"] = "Hypothetical café and e\u0301"
        base_raw = (json.dumps(base, ensure_ascii=False, indent=1).replace("\n", "\r\n") + "\r\n\t").encode("utf-8")
        wash_raw = WASH.replace(b"\n", b"\r\n") + b" \t"
        demand_raw = DEMAND.replace(b"\n", b"\r\n") + b" \t"
        for report in reports(base_raw, wash_raw, demand_raw):
            compact = json.dumps(report, ensure_ascii=True, separators=(",", ":")).encode("ascii")
            outer = (" \r\n" + json.dumps(report, ensure_ascii=False, indent=1).replace("\n", "\r\n") + "\t").encode("utf-8")
            first = self.assert_complete_mapping(compact)
            second = self.assert_complete_mapping(outer)
            self.assertNotEqual(first[0]["report_sha256"], second[0]["report_sha256"])
            for a, b in zip(first, second):
                self.assertEqual(a["base_input_sha256"], sha(base_raw))
                self.assertEqual({key: value for key, value in a.items() if key != "report_sha256"},
                                 {key: value for key, value in b.items() if key != "report_sha256"})

    def test_real_0_4_fixtures_have_pinned_report_csv_identities_and_complete_quantities(self):
        for name, (expected_hash, expected_rows, expected_csv_hash) in HISTORICAL.items():
            raw = (ROOT / "tests" / "fixtures" / "v0.4.0" / (name + ".json")).read_bytes()
            with self.subTest(name=name):
                self.assertEqual(hashlib.sha256(raw).hexdigest(), expected_hash)
                payload = csv_export.export_report_csv(raw)
                self.assertEqual(hashlib.sha256(payload).hexdigest(), expected_csv_hash)
                rows = self.assert_complete_mapping(raw)
                self.assertEqual(len(rows), expected_rows)
                self.assertTrue(all(row["producer_version"] == "v0.4.0" for row in rows))

    def test_supported_producer_labels_are_preserved_separately_from_exporter_version(self):
        for report in reports():
            for version in dict.fromkeys(("0.4.0", "0.5.0", "0.6.0", "0.7.0", __version__)):
                changed = deepcopy(report)
                changed["tool"]["version"] = version
                if "base" in changed:
                    changed["base"]["tool"]["version"] = version
                with self.subTest(kind=report.get("report_type", "comparison"), version=version):
                    self.assert_complete_mapping(encoded(changed))

    def test_complete_verification_runs_once_before_csv_writer_construction(self):
        writer = csv.writer
        for report in reports():
            raw = encoded(report)
            verified = False

            def checked_verify(value):
                nonlocal verified
                self.assertIs(value, raw)
                receipt = verify_report(value)
                verified = True
                return receipt

            def checked_writer(*args, **kwargs):
                self.assertTrue(verified)
                return writer(*args, **kwargs)

            with patch.object(csv_export, "verify_report", side_effect=checked_verify) as verifier, \
                    patch.object(csv_export.csv, "writer", side_effect=checked_writer) as writer_mock:
                csv_export.export_report_csv(raw)
                verifier.assert_called_once_with(raw)
                writer_mock.assert_called_once()

    def test_altered_values_types_hashes_versions_notes_and_duplicates_fail_before_export(self):
        for report in reports():
            base_path = () if "base" not in report else ("base",)
            mutations = [
                (base_path + ("single_use", "cost", "exact"), "0"),
                (base_path + ("single_use", "cost", "decimal"), "=1+1"),
                (base_path + ("single_use", "cost", "unit"), "@UNSAFE"),
                (base_path + ("single_use", "containers_purchased"), True),
                (base_path + ("input", "sha256"), "0" * 64),
                (base_path + ("model_notes", 0), "Changed model note"),
                (("tool", "version"), "0.11.0"),
            ]
            if "base" in report:
                mutations.extend([
                    (("cases", 0, "containers_purchased"), False),
                    (("grid_input", "sha256"), "0" * 64),
                    (("base", "tool", "version"), "0.4.0"),
                ])
            for path, value in mutations:
                changed = deepcopy(report)
                target = changed
                for part in path[:-1]:
                    target = target[part]
                target[path[-1]] = value
                with self.subTest(kind=report.get("report_type", "comparison"), path=path):
                    self.reject_before_writer(encoded(changed))
            raw = encoded(report)
            self.reject_before_writer(b'{"report_schema_version": 1,' + raw[1:])
            self.reject_before_writer(encoded(verify_report(raw)))

    def test_invalid_raw_input_and_report_size_fail_before_writer(self):
        raw = encoded(build_report(BASE))
        for value in (None, {}, "{}", bytearray(raw), memoryview(raw), Path("report.json"),
                      b"", b"\xff", b"[]", b"null", b"{}", b"{bad", b"{} trailing",
                      b"\xef\xbb\xbf" + raw, b"[" * 4000 + b"]" * 4000):
            with self.subTest(value=repr(value)[:40]):
                self.reject_before_writer(value)
        padded = raw + b" " * (MAX_REPORT_BYTES - len(raw))
        rows = self.assert_complete_mapping(padded)
        self.assertEqual(rows[0]["report_sha256"], sha(padded))
        self.reject_before_writer(padded + b" ")

    def test_final_encoded_csv_byte_limit_is_inclusive(self):
        self.assertEqual(csv_export.MAX_CSV_BYTES, 5_000_000)
        raw = encoded(build_report(BASE))
        payload = csv_export.export_report_csv(raw)
        with patch.object(csv_export, "MAX_CSV_BYTES", len(payload)):
            self.assertEqual(csv_export.export_report_csv(raw), payload)
        with patch.object(csv_export, "MAX_CSV_BYTES", len(payload) - 1):
            with self.assertRaisesRegex(InputError, "CSV export exceeds"):
                csv_export.export_report_csv(raw)

    def test_maximum_lifespans_and_256_case_grids_keep_all_metrics(self):
        base = base_data()
        base.update(service_uses=1_000_000_000, lifespans=list(range(32, 0, -1)), currency="ABC_DEF12345")
        base["reusable"] = dict.fromkeys(base["reusable"], "1000000000000")
        base["single_use"] = dict.fromkeys(base["single_use"], "1000000000000")
        wash = wash_data()
        wash["wash_cost_per_use"] = [str(value) for value in range(8)]
        wash["wash_kg_co2e_per_use"] = ["0"]
        demand = demand_data()
        demand["service_uses"] = list(range(1_000_000_000, 999_999_992, -1))
        for report, expected in zip(reports(encoded(base), encoded(wash), encoded(demand)), (453, 5573, 5317)):
            raw = encoded(report)
            rows = self.assert_complete_mapping(raw)
            self.assertEqual(len(rows), expected)
            self.assertLessEqual(len(csv_export.export_report_csv(raw)), csv_export.MAX_CSV_BYTES)
            if "cases" in report:
                self.assertEqual(len(report["cases"]), 256)
                self.assertEqual(rows[-1]["case_id"], "256")

    def test_embedded_input_limits_remain_inclusive_and_hash_exact_padded_sources(self):
        padded_base = BASE + b" " * (MAX_INPUT_BYTES - len(BASE))
        padded_wash = WASH + b" " * (MAX_INPUT_BYTES - len(WASH))
        padded_demand = DEMAND + b" " * (MAX_INPUT_BYTES - len(DEMAND))
        for report in reports(padded_base, padded_wash, padded_demand):
            self.assert_complete_mapping(encoded(report))
            target = report if "base" not in report else report["base"]
            too_big = padded_base + b" "
            target["input"] = {"encoding": "UTF-8", "original_json": too_big.decode("utf-8"),
                               "sha256": hashlib.sha256(too_big).hexdigest()}
            self.reject_before_writer(encoded(report))

    def test_export_has_no_filesystem_network_or_process_calls_and_keeps_raw_unchanged(self):
        payloads = [encoded(report) for report in reports()]
        before = [hashlib.sha256(raw).hexdigest() for raw in payloads]
        with patch("builtins.open", side_effect=AssertionError("Filesystem access")), \
                patch.object(Path, "read_bytes", side_effect=AssertionError("Filesystem read")), \
                patch.object(Path, "write_bytes", side_effect=AssertionError("Filesystem write")), \
                patch.object(socket, "socket", side_effect=AssertionError("Network access")), \
                patch.object(urllib.request, "urlopen", side_effect=AssertionError("Network access")), \
                patch.object(subprocess, "Popen", side_effect=AssertionError("Process execution")):
            for raw in payloads:
                self.assertIsInstance(csv_export.export_report_csv(raw), bytes)
        self.assertEqual([hashlib.sha256(raw).hexdigest() for raw in payloads], before)


if __name__ == "__main__":
    unittest.main()
