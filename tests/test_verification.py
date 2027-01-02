"""Whole-report tamper resistance and exact, bounded source recovery."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from circular_economy_lab import __version__
from circular_economy_lab import demand_sensitivity, report as report_module
from circular_economy_lab import verification, wash_sensitivity
from circular_economy_lab.inputs import InputError, MAX_INPUT_BYTES
from circular_economy_lab.report import build_report, encode_report
from circular_economy_lab.wash_sensitivity import build_wash_report
from circular_economy_lab.demand_sensitivity import build_demand_report


def encoded(data):
    return json.dumps(data, ensure_ascii=True, indent=2).encode("ascii") + b"\n"


def base_data():
    return {
        "schema_version": 1,
        "name": "Hypothetical seven-service case",
        "currency": "USD",
        "service_uses": 7,
        "lifespans": [4, 3],
        "reusable": {
            "acquisition_cost": "2", "embodied_kg_co2e": "3",
            "wash_cost_per_use": "0.1", "wash_kg_co2e_per_use": "0.2",
        },
        "single_use": {"acquisition_cost": "1", "embodied_kg_co2e": "0.5"},
        "system_boundary": "Invented compatible services, acquisition and washing only.",
        "provenance": {
            "kind": "hypothetical", "description": "Invented factors, not observations.",
            "sources": ["First unverified citation", "Second unverified citation"],
        },
    }


def wash_data():
    return {
        "schema_version": 1,
        "wash_cost_per_use": ["0", "0.1"],
        "wash_kg_co2e_per_use": ["0.2"],
        "provenance": {
            "kind": "user_supplied", "description": "Unverified washing assumptions.",
            "sources": ["Unverified wash citation"],
        },
    }


def demand_data():
    return {
        "schema_version": 1, "service_uses": [4, 5],
        "provenance": {
            "kind": "user_supplied", "description": "Unverified independent demand assumptions.",
            "sources": ["Unverified demand citation"],
        },
    }


BASE_RAW = encoded(base_data())
WASH_RAW = encoded(wash_data())
DEMAND_RAW = encoded(demand_data())


def reports(base_raw=BASE_RAW):
    return {
        "comparison": build_report(base_raw),
        "wash_sensitivity": build_wash_report(base_raw, WASH_RAW),
        "demand_sensitivity": build_demand_report(base_raw, DEMAND_RAW),
    }


def producer(report, version):
    result = deepcopy(report)
    result["tool"]["version"] = version
    if "base" in result:
        result["base"]["tool"]["version"] = version
    return result


def snapshot(raw):
    return {"sha256": hashlib.sha256(raw).hexdigest(),
            "encoding": "UTF-8", "original_json": raw.decode("utf-8")}


def set_path(data, path, value):
    for part in path[:-1]:
        data = data[part]
    data[path[-1]] = value


def leaves(data, path=()):
    if isinstance(data, dict):
        for key, value in data.items():
            yield from leaves(value, (*path, key))
    elif isinstance(data, list):
        for index, value in enumerate(data):
            yield from leaves(value, (*path, index))
    else:
        yield path, data


class VerificationTests(unittest.TestCase):
    def reject(self, report):
        with self.assertRaises(InputError):
            verification.verify_report(encoded(report))

    def test_original_report_types_and_supported_versions_have_exact_receipts(self):
        self.assertEqual(
            verification.SUPPORTED_PRODUCER_VERSIONS,
            ("0.4.0", "0.5.0", "0.6.0", "0.7.0", "0.8.0", "0.9.0", "0.10.0", "0.11.0"),
        )
        for kind, report in reports().items():
            sources = [("base", BASE_RAW)]
            if kind != "comparison":
                sources.append(("grid", WASH_RAW if kind == "wash_sensitivity" else DEMAND_RAW))
            for version in verification.SUPPORTED_PRODUCER_VERSIONS:
                raw = encoded(producer(report, version))
                with self.subTest(kind=kind, producer=version):
                    expected = {
                        "verification_schema_version": 1,
                        "result": "verified",
                        "tool": {"name": "circular-economy-lab", "version": __version__},
                        "report": {"sha256": hashlib.sha256(raw).hexdigest(),
                                   "bytes": len(raw), "type": kind, "schema_version": 1,
                                   "producer_version": version},
                        "embedded_inputs": [
                            {"role": role, "sha256": hashlib.sha256(source).hexdigest(),
                             "bytes": len(source)} for role, source in sources
                        ],
                        "checks": ["embedded_input_hashes", "complete_recomputed_report"],
                        "limitations": [
                            "Internal reproducibility does not establish source authenticity, empirical truth, or who generated the report.",
                            "Verification is offline; citations and external sources are not fetched or verified.",
                        ],
                    }
                    actual = verification.verify_report(raw)
                    self.assertEqual(actual, expected)
                    self.assertEqual(encode_report(actual), encode_report(verification.verify_report(raw)))
                    self.assertNotIn("timestamp", encode_report(actual).decode())

    def test_known_exact_rounded_and_unit_quantities_are_independently_checkable(self):
        report = build_report(BASE_RAW)
        self.assertEqual(report["single_use"]["cost"],
                         {"exact": "7", "decimal": "7.000000", "unit": "USD"})
        case = report["reusable_sensitivity"][0]
        self.assertEqual(case["containers_purchased"], 2)
        self.assertEqual(case["unused_service_capacity"], 1)
        self.assertEqual(case["cost"], {"exact": "47/10", "decimal": "4.700000", "unit": "USD"})
        self.assertEqual(case["emissions_per_service"],
                         {"exact": "37/35", "decimal": "1.057143", "unit": "kg CO2e/service use"})
        self.assertEqual(case["difference_reusable_minus_single_use"]["cost_per_service"],
                         {"exact": "-23/70", "decimal": "-0.328571", "unit": "USD/service use"})
        self.assertEqual(verification.verify_report(encoded(report))["result"], "verified")

    def test_every_report_leaf_rejects_an_individual_change_including_all_quantity_fields(self):
        checked = 0
        for kind, report in reports().items():
            for path, value in leaves(report):
                changed = deepcopy(report)
                replacement = value + 1 if type(value) is int else value + " altered"
                set_path(changed, path, replacement)
                with self.subTest(kind=kind, path=path):
                    self.reject(changed)
                checked += 1
        self.assertGreater(checked, 500)

    def test_missing_extra_and_reordered_structures_are_not_silently_normalized(self):
        for kind, report in reports().items():
            for key in report:
                changed = deepcopy(report)
                del changed[key]
                with self.subTest(kind=kind, missing=key):
                    self.reject(changed)
            changed = deepcopy(report)
            changed["verified"] = True
            self.reject(changed)
            base = changed if kind == "comparison" else changed["base"]
            del changed["verified"]
            base["single_use"]["cost"]["precision"] = "trusted"
            self.reject(changed)
            changed = deepcopy(report)
            base = changed if kind == "comparison" else changed["base"]
            del base["single_use"]["cost"]["decimal"]
            self.reject(changed)
            for list_name in ("model_notes", "reusable_sensitivity", "provenance"):
                changed = deepcopy(report)
                base = changed if kind == "comparison" else changed["base"]
                target = base["provenance"]["sources"] if list_name == "provenance" else base[list_name]
                target.reverse()
                self.reject(changed)
            if kind != "comparison":
                for key in ("cases", "sensitivity_notes"):
                    changed = deepcopy(report)
                    changed[key].reverse()
                    self.reject(changed)
                changed = deepcopy(report)
                changed["cases"].pop()
                self.reject(changed)
                changed = deepcopy(report)
                changed["cases"].append(deepcopy(changed["cases"][0]))
                self.reject(changed)

    def test_boolean_integer_equality_cannot_bypass_whole_tree_comparison(self):
        base = base_data()
        base.update(service_uses=1, lifespans=[1])
        for kind, report in reports(encoded(base)).items():
            base_path = () if kind == "comparison" else ("base",)
            paths = [("report_schema_version",), (*base_path, "service_uses"),
                     (*base_path, "single_use", "containers_purchased"),
                     (*base_path, "reusable_sensitivity", 0, "containers_purchased"),
                     (*base_path, "reusable_sensitivity", 0, "unused_service_capacity")]
            if kind != "comparison":
                paths.append(("cases", 0, "case_id"))
            for path in paths:
                changed = deepcopy(report)
                value = changed
                for part in path:
                    value = value[part]
                self.assertIn(value, (0, 1))
                set_path(changed, path, bool(value))
                with self.subTest(kind=kind, path=path):
                    self.reject(changed)
            changed = deepcopy(report)
            set_path(changed, (*base_path, "single_use", "cost", "exact"), 1)
            self.reject(changed)

    def test_duplicate_keys_even_with_identical_or_escaped_spellings_are_rejected(self):
        raw = encoded(build_report(BASE_RAW))
        for old, new in (
            (b'"report_schema_version": 1', b'"report_schema_version": 1, "report_schema_version": 1'),
            (b'"report_schema_version": 1', b'"report_schema_version": 1, "report_schema_versi\\u006fn": 1'),
            (b'"service_uses": 7', b'"service_uses": 99, "service_uses": 7'),
            (b'"exact": "47/10"', b'"exact": "47/10", "exact": "47/10"'),
            (b'"encoding": "UTF-8"', b'"encoding": "ASCII", "encoding": "UTF-8"'),
        ):
            self.assertIn(old, raw)
            with self.subTest(new=new), self.assertRaises(InputError):
                verification.verify_report(raw.replace(old, new, 1))

    def test_float_nonfinite_and_excessive_integer_tokens_are_rejected_before_recomputation(self):
        raw = encoded(build_report(BASE_RAW))
        for token in (b"7.0", b"7e0", b"NaN", b"Infinity", b"-Infinity", b"-0.0",
                      b"9" * 13, b"9" * 5000, b"-" + b"9" * 12):
            altered = raw.replace(b'"service_uses": 7', b'"service_uses": ' + token, 1)
            with self.subTest(token=token[:20]), \
                    patch.object(verification, "build_report", side_effect=AssertionError("Unexpected model call")), \
                    self.assertRaises(InputError):
                verification.verify_report(altered)

    def test_report_identity_requires_exact_supported_type_tool_schema_and_versions(self):
        original = build_report(BASE_RAW)
        for value in (None, False, True, "1", 0, 2):
            changed = deepcopy(original)
            changed["report_schema_version"] = value
            self.reject(changed)
        for value in (None, [], "tool", {"name": "circular-economy-lab"},
                      {"version": "0.4.0"}, {**original["tool"], "trusted": True}):
            changed = deepcopy(original)
            changed["tool"] = value
            self.reject(changed)
        for name in (None, [], True, "Circular-Economy-Lab", "other-tool"):
            changed = deepcopy(original)
            changed["tool"]["name"] = name
            self.reject(changed)
        for version in (None, [], {}, True, 4, "0.3.0", "0.12.0", "0.4.0 ", "0.5.0-dev"):
            changed = deepcopy(original)
            changed["tool"]["version"] = version
            self.reject(changed)
        for kind in (None, [], {}, True, "comparison", "verify", "wash", "demand"):
            changed = deepcopy(original)
            changed["report_type"] = kind
            self.reject(changed)
        for kind, original in reports().items():
            if kind == "comparison":
                continue
            for value in (None, [], 1, "base"):
                changed = deepcopy(original)
                changed["base"] = value
                self.reject(changed)
            for version in verification.SUPPORTED_PRODUCER_VERSIONS:
                changed = producer(original, version)
                changed["base"]["tool"]["version"] = "0.5.0" if version == "0.4.0" else "0.4.0"
                self.reject(changed)

    def test_snapshot_schema_encoding_and_sha256_are_checked_for_base_and_grid(self):
        for kind, original in reports().items():
            paths = [("input",)] if kind == "comparison" else [("base", "input"), ("grid_input",)]
            for path in paths:
                old = original
                for part in path:
                    old = old[part]
                invalid = [None, [], "snapshot", {}, {**old, "path": "/untrusted/source"}]
                invalid += [{key: value for key, value in old.items() if key != removed}
                            for removed in old]
                invalid += [{**old, "encoding": value} for value in ("utf-8", "UTF8", "ASCII", None, True, [])]
                invalid += [{**old, "sha256": value} for value in (
                    None, True, [], 1, "", "a" * 63, "a" * 65, "G" * 64,
                    old["sha256"].upper(), "0" * 64,
                )]
                invalid += [{**old, "original_json": value} for value in (None, [], 1, True, "\ud800", "\udfff")]
                for value in invalid:
                    changed = deepcopy(original)
                    set_path(changed, path, value)
                    with self.subTest(kind=kind, path=path, value=repr(value)[:80]), \
                            patch.object(verification, "build_report", side_effect=AssertionError("Unexpected rebuild")), \
                            patch.object(verification, "build_wash_report", side_effect=AssertionError("Unexpected rebuild")), \
                            patch.object(verification, "build_demand_report", side_effect=AssertionError("Unexpected rebuild")):
                        self.reject(changed)

    def test_changed_source_bytes_require_matching_hashes_and_matching_complete_results(self):
        for kind, original in reports().items():
            paths = [("input",)] if kind == "comparison" else [("base", "input"), ("grid_input",)]
            for path in paths:
                changed = deepcopy(original)
                old = changed
                for part in path:
                    old = old[part]
                # A whitespace-only source change is a different byte snapshot.
                old["original_json"] += " "
                self.reject(changed)
                old["sha256"] = hashlib.sha256(old["original_json"].encode()).hexdigest()
                # Once the exact source/hash pair agrees, its unchanged semantics
                # legitimately rebuild all the same model results.
                self.assertEqual(verification.verify_report(encoded(changed))["result"], "verified")
            changed = deepcopy(original)
            source = base_data()
            source["reusable"]["acquisition_cost"] = "9"
            target = changed if kind == "comparison" else changed["base"]
            target["input"] = snapshot(encoded(source))
            self.reject(changed)
            if kind != "comparison":
                grid = wash_data() if kind == "wash_sensitivity" else demand_data()
                if kind == "wash_sensitivity":
                    grid["wash_cost_per_use"] = ["0", "1"]
                else:
                    grid["service_uses"] = [4, 6]
                changed = deepcopy(original)
                changed["grid_input"] = snapshot(encoded(grid))
                self.reject(changed)

    def test_both_embedded_json_documents_are_strictly_reparsed_even_with_correct_hashes(self):
        for kind, original in reports().items():
            paths = [("input",)] if kind == "comparison" else [("base", "input"), ("grid_input",)]
            for path in paths:
                old = original
                for part in path:
                    old = old[part]
                original_raw = old["original_json"].encode()
                corrupted = [
                    b"{}", b"[]", b"null", b"{bad", b"\xef\xbb\xbf{}",
                    original_raw.replace(b'"schema_version": 1', b'"schema_version": 1, "schema_version": 1'),
                    original_raw.replace(b'"schema_version": 1', b'"schema_version": true'),
                    original_raw.replace(b'"schema_version": 1', b'"schema_version": 1.0'),
                    b"[" * 3000 + b"]" * 3000,
                ]
                for source in corrupted:
                    changed = deepcopy(original)
                    set_path(changed, path, snapshot(source))
                    with self.subTest(kind=kind, path=path, source=source[:20]):
                        self.reject(changed)

    def test_whitespace_and_object_order_may_vary_but_receipt_identifies_actual_report_bytes(self):
        def reverse_objects(value):
            if isinstance(value, dict):
                return {key: reverse_objects(child) for key, child in reversed(list(value.items()))}
            if isinstance(value, list):
                return [reverse_objects(child) for child in value]
            return value
        data = base_data()
        data["name"] = "Hypothetical café 🧺"
        raw_input = (" \r\n" + json.dumps(data, ensure_ascii=False) + "\t").encode()
        for kind, report in reports(raw_input).items():
            compact = json.dumps(report, ensure_ascii=True, separators=(",", ":")).encode()
            reordered = (" \r\n" + json.dumps(reverse_objects(report), ensure_ascii=False, indent=1) + "\t").encode()
            first = verification.verify_report(compact)
            second = verification.verify_report(reordered)
            self.assertNotEqual(first["report"]["sha256"], second["report"]["sha256"])
            self.assertEqual(second["report"]["sha256"], hashlib.sha256(reordered).hexdigest())
            self.assertEqual(first["embedded_inputs"], second["embedded_inputs"])
            self.assertEqual(second["embedded_inputs"][0]["bytes"], len(raw_input))
            self.assertEqual(second["report"]["type"], kind)

    def test_input_byte_limit_is_inclusive_and_counts_utf8_bytes_not_characters(self):
        padded = BASE_RAW + b" " * (MAX_INPUT_BYTES - len(BASE_RAW))
        receipt = verification.verify_report(encoded(build_report(padded)))
        self.assertEqual(receipt["embedded_inputs"][0]["bytes"], 65_536)
        for build, grid_raw in ((build_wash_report, WASH_RAW), (build_demand_report, DEMAND_RAW)):
            padded_grid = grid_raw + b" " * (MAX_INPUT_BYTES - len(grid_raw))
            receipt = verification.verify_report(encoded(build(padded, padded_grid)))
            self.assertEqual([item["bytes"] for item in receipt["embedded_inputs"]], [65_536, 65_536])
        for source in (padded + b" ", ("é" * 32769).encode("utf-8")):
            for kind, original in reports().items():
                paths = [("input",)] if kind == "comparison" else [("base", "input"), ("grid_input",)]
                for path in paths:
                    changed = deepcopy(original)
                    set_path(changed, path, snapshot(source))
                    with self.subTest(kind=kind, path=path, size=len(source)):
                        self.reject(changed)

    def test_report_byte_limit_is_inclusive_and_no_nonbyte_or_malformed_payload_escapes(self):
        self.assertEqual(verification.MAX_REPORT_BYTES, 5_000_000)
        raw = encoded(build_report(BASE_RAW))
        padded = raw + b" " * (verification.MAX_REPORT_BYTES - len(raw))
        result = verification.verify_report(padded)
        self.assertEqual(result["report"]["bytes"], 5_000_000)
        self.assertEqual(result["report"]["sha256"], hashlib.sha256(padded).hexdigest())
        bad = [padded + b" ", None, "{}", bytearray(raw), memoryview(raw), Path("report.json"),
               b"", b"\xff", b"{bad}", b"[]", b"null", b"true", b"1", b"{} trailing",
               b"\xef\xbb\xbf{}", b"[" * 4000 + b"]" * 4000,
               b'{"extra":' + b"[" * 4000 + b"0" + b"]" * 4000 + b"}"]
        for value in bad:
            with self.subTest(kind=type(value).__name__), self.assertRaises(InputError):
                verification.verify_report(value)

    def test_declared_counts_do_not_control_recomputation_or_waive_embedded_work_bounds(self):
        changed = build_report(BASE_RAW)
        changed["service_uses"] = 999999999999
        with patch.object(verification, "build_report", wraps=build_report) as rebuild:
            self.reject(changed)
            rebuild.assert_called_once_with(BASE_RAW)
        for kind in ("wash_sensitivity", "demand_sensitivity"):
            original = reports()[kind]
            base = base_data()
            base["lifespans"] = list(range(1, 10))
            grid = wash_data() if kind == "wash_sensitivity" else demand_data()
            if kind == "wash_sensitivity":
                grid["wash_cost_per_use"] = [str(value) for value in range(8)]
                grid["wash_kg_co2e_per_use"] = [str(value) for value in range(8)]
            else:
                grid["service_uses"] = list(range(1, 33))
            original["base"]["input"] = snapshot(encoded(base))
            original["grid_input"] = snapshot(encoded(grid))
            original["grid"]["case_count"] = 0
            original["cases"] = []
            with self.subTest(kind=kind), \
                    patch.object(report_module, "compare", side_effect=AssertionError("Base model must not run")), \
                    patch.object(wash_sensitivity, "compare", side_effect=AssertionError("Wash model must not run")), \
                    patch.object(demand_sensitivity, "compare", side_effect=AssertionError("Demand model must not run")):
                self.reject(original)

    def test_maximum_256_case_reports_are_supported_without_dropping_cases(self):
        base = base_data()
        base["lifespans"] = list(range(1, 9))
        base["service_uses"] = 1_000_000_000
        base["reusable"] = dict.fromkeys(base["reusable"], "1000000000000")
        base["single_use"] = dict.fromkeys(base["single_use"], "1000000000000")
        demand = demand_data()
        demand["service_uses"] = list(range(1_000_000_000, 999999968, -1))
        wash = wash_data()
        wash["wash_cost_per_use"] = [str(value) for value in range(8)]
        wash["wash_kg_co2e_per_use"] = [str(value) for value in range(4)]
        for report in (build_wash_report(encoded(base), encoded(wash)),
                       build_demand_report(encoded(base), encoded(demand))):
            self.assertEqual(report["grid"]["case_count"], 256)
            self.assertEqual(len(report["cases"]), 256)
            raw = encoded(report)
            self.assertEqual(verification.verify_report(raw)["result"], "verified")

    def test_consistently_rewritten_reports_can_verify_without_becoming_authenticated(self):
        old = build_report(BASE_RAW)
        altered = base_data()
        altered["service_uses"] = 19
        altered["provenance"] = {
            "kind": "user_supplied", "description": "A claimed source that this verifier cannot authenticate.",
            "sources": ["https://example.invalid/unverified-study"],
        }
        rewritten = build_report(encoded(altered))
        self.assertNotEqual(old["single_use"]["cost"], rewritten["single_use"]["cost"])
        receipt = verification.verify_report(encoded(producer(rewritten, "0.4.0")))
        self.assertEqual(receipt["result"], "verified")
        limits = " ".join(receipt["limitations"])
        for meaning in ("does not establish source authenticity", "empirical truth",
                        "who generated", "offline", "not fetched or verified"):
            self.assertIn(meaning, limits)

    def test_verification_has_no_filesystem_or_network_calls_and_does_not_mutate_raw_bytes(self):
        payloads = [encoded(report) for report in reports().values()]
        before = list(payloads)
        with patch("builtins.open", side_effect=AssertionError("No filesystem reads")), \
                patch("pathlib.Path.read_bytes", side_effect=AssertionError("No filesystem reads")), \
                patch("socket.socket", side_effect=AssertionError("No network")), \
                patch("urllib.request.urlopen", side_effect=AssertionError("No network")):
            for raw in payloads:
                self.assertEqual(verification.verify_report(raw)["result"], "verified")
        self.assertEqual(payloads, before)


if __name__ == "__main__":
    unittest.main()
