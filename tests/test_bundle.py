"""Exact source recovery and deterministic, bounded reproduction archives."""

from copy import deepcopy
import hashlib
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import socket
import stat
import subprocess
import unittest
from unittest.mock import patch
import urllib.request
from zipfile import ZIP_STORED, ZipFile

from circular_economy_lab import __version__, bundle
from circular_economy_lab.demand_sensitivity import build_demand_report
from circular_economy_lab.inputs import InputError, MAX_INPUT_BYTES
from circular_economy_lab.report import build_report, encode_report
from circular_economy_lab.verification import MAX_REPORT_BYTES, verify_report
from circular_economy_lab.wash_sensitivity import build_wash_report

ROOT = Path(__file__).resolve().parents[1]
BASE_RAW = (ROOT / "examples" / "hypothetical-packaging.json").read_bytes()
WASH_RAW = (ROOT / "examples" / "hypothetical-wash-grid.json").read_bytes()
DEMAND_RAW = (ROOT / "examples" / "hypothetical-demand-grid.json").read_bytes()
COMMANDS = {
    "comparison": "compare",
    "wash_sensitivity": "wash-sensitivity",
    "demand_sensitivity": "demand-sensitivity",
}
REPLAY_NOTE = (
    "Replay uses the currently installed version; semantically equivalent "
    "historical output may differ in version labels or outer JSON formatting."
)
HISTORY = {
    "comparison": (
        "comparison", "4288747d38f9793c94d74f6b130b9c918cc10775251370d6d6269b2d2917b177", 6925,
        [("8df0ec5319c69c3636e743172e6f6069e5db8181d10b9f0a1f3aaf7b27afa19e", 844)],
    ),
    "wash": (
        "wash_sensitivity", "c90849474d7cb23769aea4dd5959b70ea349adc8c1e464217e1c17645c797b26", 56765,
        [("8df0ec5319c69c3636e743172e6f6069e5db8181d10b9f0a1f3aaf7b27afa19e", 844),
         ("8a134556a6a34b330436d95d02c9761b677e50e5c68d613aff4e925dfa0837e1", 476)],
    ),
    "demand": (
        "demand_sensitivity", "09db2101c3d7179d47d0e30f5720570d8793997eb3cc09ebf5a7fc6d84ac527e", 33785,
        [("e5608b330fbd723d1c4652c5d9af93e68a66983957cf5bbcdd2669d678c6634b", 1077),
         ("c94cd47193fbeef9141e3d58bae2249f9f044cc5eb124a3ef30620ee35580962", 360)],
    ),
}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode("ascii")


def current_reports(base_raw=BASE_RAW, wash_raw=WASH_RAW, demand_raw=DEMAND_RAW):
    return {
        "comparison": (build_report(base_raw), [base_raw]),
        "wash_sensitivity": (build_wash_report(base_raw, wash_raw), [base_raw, wash_raw]),
        "demand_sensitivity": (build_demand_report(base_raw, demand_raw), [base_raw, demand_raw]),
    }


def set_value(value, path, replacement):
    for part in path[:-1]:
        value = value[part]
    value[path[-1]] = replacement


class BundleTests(unittest.TestCase):
    def assert_archive(self, payload, report_raw, report_type, originals, producer=__version__):
        expected_names = ["report.json", "inputs/base.json"]
        roles = ["report", "base"]
        if report_type != "comparison":
            expected_names.append("inputs/grid.json")
            roles.append("grid")
        expected_names.extend(["verification.json", "README.txt", "manifest.json"])
        roles.extend(["verification", "readme"])
        with ZipFile(BytesIO(payload)) as archive:
            self.assertEqual(archive.namelist(), expected_names)
            self.assertIsNone(archive.testzip())
            members = {name: archive.read(name) for name in expected_names}
        self.assertEqual(members["report.json"], report_raw)
        self.assertEqual(members["inputs/base.json"], originals[0])
        if report_type != "comparison":
            self.assertEqual(members["inputs/grid.json"], originals[1])

        identity = {
            "type": report_type, "producer_version": producer,
            "sha256": digest(report_raw), "bytes": len(report_raw),
        }
        receipt = json.loads(members["verification.json"])
        self.assertEqual(receipt, {
            "verification_schema_version": 1,
            "result": "verified",
            "tool": {"name": "circular-economy-lab", "version": __version__},
            "report": {**identity, "schema_version": 1},
            "embedded_inputs": [
                {"role": role, "sha256": digest(raw), "bytes": len(raw)}
                for role, raw in zip(("base", "grid"), originals)
            ],
            "checks": ["embedded_input_hashes", "complete_recomputed_report"],
            "limitations": [
                "Internal reproducibility does not establish source authenticity, "
                "empirical truth, or who generated the report.",
                "Verification is offline; citations and external sources are not fetched or verified.",
            ],
        })
        self.assertEqual(members["verification.json"], encoded(receipt))

        manifest = json.loads(members["manifest.json"])
        self.assertEqual(set(manifest), {
            "bundle_schema_version", "tool", "report", "files", "replay", "limitations"
        })
        self.assertEqual(manifest["bundle_schema_version"], 1)
        self.assertIs(type(manifest["bundle_schema_version"]), int)
        self.assertEqual(manifest["tool"], {
            "name": "circular-economy-lab", "version": __version__
        })
        self.assertEqual(manifest["report"], identity)
        self.assertEqual(manifest["files"], [
            {"path": name, "role": role, "sha256": digest(members[name]),
             "bytes": len(members[name])}
            for name, role in zip(expected_names[:-1], roles)
        ])
        command = ["circular-economy-lab", COMMANDS[report_type], "inputs/base.json"]
        if report_type != "comparison":
            command.append("inputs/grid.json")
        command.extend(["--output", "replayed-report.json"])
        self.assertEqual(manifest["replay"], {"command": command, "note": REPLAY_NOTE})
        self.assertEqual(members["manifest.json"], encoded(manifest))
        readme = members["README.txt"].decode("ascii")
        for text in (
            " ".join(command), f"Report type: {report_type}",
            f"Declared producer version: {producer}", "fresh directory",
            "Internal reproducibility is not authenticity", "unverified",
            "no network requests", "automatically", "canonical metadata",
            "not real creation or event dates", "must not already exist",
            "Original bundle files are preserved", "never commands", REPLAY_NOTE,
        ):
            self.assertIn(text, readme)
        self.assertIn("not establish source authenticity", " ".join(manifest["limitations"]))
        return members

    def reject_before_zip(self, raw):
        with patch.object(bundle, "ZipFile", side_effect=AssertionError("ZIP built before verification")) as zip_file:
            with self.assertRaises(InputError):
                bundle.build_reproduction_bundle(raw)
            zip_file.assert_not_called()

    def test_current_reports_have_exact_members_receipts_and_complete_manifests(self):
        for report_type, (report, originals) in current_reports().items():
            raw = encode_report(report)
            with self.subTest(report_type=report_type):
                self.assert_archive(bundle.build_reproduction_bundle(raw), raw, report_type, originals)

    def test_actual_0_4_fixtures_and_sources_keep_pinned_byte_identities(self):
        for name, (report_type, report_hash, report_size, source_pins) in HISTORY.items():
            with self.subTest(name=name):
                raw = (ROOT / "tests" / "fixtures" / "v0.4.0" / (name + ".json")).read_bytes()
                self.assertEqual((digest(raw), len(raw)), (report_hash, report_size))
                report = json.loads(raw)
                base = report if report_type == "comparison" else report["base"]
                originals = [base["input"]["original_json"].encode("utf-8")]
                if report_type != "comparison":
                    originals.append(report["grid_input"]["original_json"].encode("utf-8"))
                self.assertEqual([(digest(source), len(source)) for source in originals], source_pins)
                self.assert_archive(
                    bundle.build_reproduction_bundle(raw), raw, report_type, originals, "0.4.0"
                )

    def test_supported_producer_labels_preserved_without_rewriting_saved_reports(self):
        for report_type, (report, originals) in current_reports().items():
            for version in dict.fromkeys(("0.4.0", "0.5.0", "0.6.0", "0.7.0", __version__)):
                changed = deepcopy(report)
                changed["tool"]["version"] = version
                if report_type != "comparison":
                    changed["base"]["tool"]["version"] = version
                raw = encoded(changed)
                with self.subTest(report_type=report_type, version=version):
                    self.assert_archive(
                        bundle.build_reproduction_bundle(raw), raw, report_type, originals, version
                    )

    def test_verification_runs_once_and_finishes_before_zip_construction(self):
        for report_type, (report, _) in current_reports().items():
            raw = encode_report(report)
            verified = False

            def checked_verify(value):
                nonlocal verified
                self.assertIs(value, raw)
                receipt = verify_report(value)
                verified = True
                return receipt

            def checked_zip(*args, **kwargs):
                self.assertTrue(verified)
                return ZipFile(*args, **kwargs)

            with self.subTest(report_type=report_type), \
                    patch.object(bundle, "verify_report", side_effect=checked_verify) as verifier, \
                    patch.object(bundle, "ZipFile", side_effect=checked_zip) as zip_file:
                bundle.build_reproduction_bundle(raw)
                verifier.assert_called_once_with(raw)
                zip_file.assert_called_once()

    def test_deterministic_private_regular_entries_have_only_canonical_metadata(self):
        for report_type, (report, _) in current_reports().items():
            raw = encode_report(report)
            first = bundle.build_reproduction_bundle(raw)
            with self.subTest(report_type=report_type), \
                    patch("zipfile.time.localtime", side_effect=AssertionError("Wall clock read")):
                second = bundle.build_reproduction_bundle(raw)
            self.assertEqual(first, second)
            with ZipFile(BytesIO(first)) as archive:
                self.assertEqual(archive.comment, b"")
                for info in archive.infolist():
                    self.assertEqual(info.date_time, (1980, 1, 1, 0, 0, 0))
                    self.assertEqual(info.create_system, 3)
                    self.assertEqual(info.compress_type, ZIP_STORED)
                    self.assertEqual(info.compress_size, info.file_size)
                    self.assertEqual(info.external_attr, (stat.S_IFREG | 0o600) << 16)
                    self.assertTrue(stat.S_ISREG(info.external_attr >> 16))
                    self.assertFalse(info.is_dir())
                    self.assertEqual(info.internal_attr, 0)
                    self.assertEqual((info.extra, info.comment), (b"", b""))
                    self.assertEqual(info.flag_bits, 0)
                    path = PurePosixPath(info.filename)
                    self.assertFalse(path.is_absolute())
                    self.assertNotIn("..", path.parts)
                    self.assertNotIn("\\", info.filename)

    def test_metadata_cannot_supply_paths_commands_or_readme_content(self):
        marker = "../../manifest.json; $(touch SENTINEL) `id` /tmp/absolute-source"
        base = json.loads(BASE_RAW)
        base["name"] = marker
        base["provenance"]["description"] = marker
        base["provenance"]["sources"] = [marker, "file:///tmp/not-a-real-source"]
        wash = json.loads(WASH_RAW)
        demand = json.loads(DEMAND_RAW)
        for grid in (wash, demand):
            grid["provenance"]["sources"] = [marker, "https://example.invalid/unverified"]
        changed = current_reports(encoded(base), encoded(wash), encoded(demand))
        standard = current_reports()
        for report_type, (report, originals) in changed.items():
            raw = encoded(report)
            with self.subTest(report_type=report_type):
                members = self.assert_archive(
                    bundle.build_reproduction_bundle(raw), raw, report_type, originals
                )
                for name in ("manifest.json", "verification.json", "README.txt"):
                    self.assertNotIn(marker.encode(), members[name])
                standard_raw = encoded(standard[report_type][0])
                with ZipFile(BytesIO(bundle.build_reproduction_bundle(standard_raw))) as archive:
                    self.assertEqual(members["README.txt"], archive.read("README.txt"))

    def test_utf8_crlf_whitespace_and_tiny_nonzero_factors_are_preserved(self):
        base = json.loads(BASE_RAW)
        base["name"] = "Hypothetical café, e\u0301 and 🧺"
        base["service_uses"] = 1
        base["single_use"]["acquisition_cost"] = "0.000000000001"
        base["provenance"]["sources"] = ["Invented Māori citation, not verified"]
        wash = json.loads(WASH_RAW)
        wash["wash_cost_per_use"] = ["0.000000000001", "0.050000000000"]
        demand = json.loads(DEMAND_RAW)
        demand["provenance"]["description"] += " Hypothétique."

        def original(value):
            return ("\r\n" + json.dumps(value, ensure_ascii=False, indent=1).replace("\n", "\r\n")
                    + "\r\n\t ").encode("utf-8")

        for report_type, (report, originals) in current_reports(
            original(base), original(wash), original(demand)
        ).items():
            # Outer JSON is deliberately not the report encoder's output.
            raw = original(report)
            with self.subTest(report_type=report_type):
                self.assert_archive(bundle.build_reproduction_bundle(raw), raw, report_type, originals)
                base_report = report if report_type == "comparison" else report["base"]
                self.assertEqual(base_report["single_use"]["cost"], {
                    "exact": "1/1000000000000", "decimal": "0.000000", "unit": "USD"
                })

    def test_every_report_result_and_source_integrity_failure_precedes_zip_construction(self):
        for report_type, (report, _) in current_reports().items():
            prefix = () if report_type == "comparison" else ("base",)
            mutations = [
                (prefix + ("single_use", "cost", "exact"), "0"),
                (prefix + ("single_use", "cost", "decimal"), "0.000000"),
                (prefix + ("single_use", "cost", "unit"), "wrong unit"),
                (prefix + ("input", "sha256"), "0" * 64),
                (prefix + ("model_notes", 0), "Unverified replacement note"),
                (("tool", "version"), "0.12.0"),
            ]
            if report_type != "comparison":
                mutations.extend([
                    (("cases", 0, "containers_purchased"), 0),
                    (("grid_input", "sha256"), "0" * 64),
                    (("base", "tool", "version"), "0.4.0"),
                ])
            for path, value in mutations:
                changed = deepcopy(report)
                set_value(changed, path, value)
                with self.subTest(report_type=report_type, path=path):
                    self.reject_before_zip(encoded(changed))
            raw = encoded(report)
            duplicate = raw.replace(
                b'"report_schema_version": 1',
                b'"report_schema_version": 1, "report_schema_version": 1', 1,
            )
            self.assertNotEqual(duplicate, raw)
            self.reject_before_zip(duplicate)
            receipt = encoded(verify_report(raw))
            self.reject_before_zip(receipt)

    def test_invalid_raw_types_encoding_and_outer_syntax_never_build_a_zip(self):
        raw = encode_report(build_report(BASE_RAW))
        for value in (
            None, "{}", bytearray(raw), memoryview(raw), Path("report.json"),
            b"", b"\xff", b"[]", b"null", b"true", b"{}", b"{} trailing",
            b"\xef\xbb\xbf" + raw, b"[" * 4000 + b"]" * 4000,
        ):
            with self.subTest(value=repr(value)[:60]):
                self.reject_before_zip(value)

    def test_inclusive_final_zip_cap_counts_encoded_container_overhead(self):
        self.assertEqual(bundle.MAX_BUNDLE_BYTES, 6_000_000)
        raw = encode_report(build_report(BASE_RAW))
        payload = bundle.build_reproduction_bundle(raw)
        with patch.object(bundle, "MAX_BUNDLE_BYTES", len(payload)):
            self.assertEqual(bundle.build_reproduction_bundle(raw), payload)
        with patch.object(bundle, "MAX_BUNDLE_BYTES", len(payload) - 1):
            with self.assertRaisesRegex(InputError, "Reproduction bundle exceeds"):
                bundle.build_reproduction_bundle(raw)
        with ZipFile(BytesIO(payload)) as archive:
            members_size = sum(info.file_size for info in archive.infolist())
        self.assertGreater(len(payload), members_size)
        with patch.object(bundle, "MAX_BUNDLE_BYTES", members_size):
            with self.assertRaises(InputError):
                bundle.build_reproduction_bundle(raw)

    def test_largest_valid_report_with_maximum_originals_fits_and_preserves_all_padding(self):
        self.assertEqual(MAX_REPORT_BYTES, 5_000_000)
        self.assertEqual(MAX_INPUT_BYTES, 65_536)
        padded_base = BASE_RAW + b" " * (MAX_INPUT_BYTES - len(BASE_RAW))
        padded_wash = WASH_RAW + b" " * (MAX_INPUT_BYTES - len(WASH_RAW))
        padded_demand = DEMAND_RAW + b" " * (MAX_INPUT_BYTES - len(DEMAND_RAW))
        for report_type, (report, originals) in current_reports(
            padded_base, padded_wash, padded_demand
        ).items():
            raw = encode_report(report)
            raw += b" " * (MAX_REPORT_BYTES - len(raw))
            with self.subTest(report_type=report_type):
                payload = bundle.build_reproduction_bundle(raw)
                self.assertLessEqual(len(payload), bundle.MAX_BUNDLE_BYTES)
                self.assert_archive(payload, raw, report_type, originals)
                self.reject_before_zip(raw + b" ")

    def test_oversized_embedded_sources_fail_even_with_matching_hashes(self):
        for report_type, (report, _) in current_reports().items():
            paths = [("input",)] if report_type == "comparison" else [
                ("base", "input"), ("grid_input",)
            ]
            for path in paths:
                for source in (BASE_RAW + b" " * (MAX_INPUT_BYTES + 1 - len(BASE_RAW)),
                               ("é" * (MAX_INPUT_BYTES // 2 + 1)).encode()):
                    changed = deepcopy(report)
                    set_value(changed, path, {
                        "sha256": digest(source), "encoding": "UTF-8",
                        "original_json": source.decode("utf-8"),
                    })
                    with self.subTest(report_type=report_type, path=path, length=len(source)):
                        self.reject_before_zip(encoded(changed))

    def test_pure_builder_does_not_read_write_fetch_execute_or_change_its_input(self):
        payloads = [encode_report(report) for report, _ in current_reports().values()]
        originals = list(payloads)
        with patch("builtins.open", side_effect=AssertionError("Filesystem access")), \
                patch.object(Path, "read_bytes", side_effect=AssertionError("Filesystem read")), \
                patch.object(Path, "write_bytes", side_effect=AssertionError("Filesystem write")), \
                patch.object(socket, "socket", side_effect=AssertionError("Network access")), \
                patch.object(urllib.request, "urlopen", side_effect=AssertionError("Network access")), \
                patch.object(subprocess, "Popen", side_effect=AssertionError("Process execution")):
            for raw in payloads:
                self.assertIsInstance(bundle.build_reproduction_bundle(raw), bytes)
        self.assertEqual(payloads, originals)


if __name__ == "__main__":
    unittest.main()
