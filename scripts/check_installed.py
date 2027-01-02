"""Exercise the installed distribution from outside the source checkout."""

import csv
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile
from zipfile import ZipFile

import circular_economy_lab

root = Path(__file__).resolve().parents[1]
assert not Path(circular_economy_lab.__file__).resolve().is_relative_to(root)
assert (
    importlib.metadata.version("circular-economy-lab")
    == circular_economy_lab.__version__
)
# Check the console script belonging to this interpreter, not another PATH entry.
command = Path(sysconfig.get_path("scripts")) / (
    "circular-economy-lab.exe" if os.name == "nt" else "circular-economy-lab"
)
assert command.is_file(), "Installed console command is missing"
environment = os.environ.copy()
environment.pop("PYTHONPATH", None)
environment.pop("PYTHONHOME", None)
with tempfile.TemporaryDirectory() as directory:
    parent = Path(directory)
    source = parent / "input.json"
    source.write_bytes((root / "examples/hypothetical-packaging.json").read_bytes())
    original = source.read_bytes()
    report_path = parent / "report.json"
    subprocess.run(
        [command, "compare", str(source), "--output", str(report_path)],
        cwd=parent,
        env=environment,
        check=True,
        timeout=10,
    )
    report = json.loads(report_path.read_bytes())
    assert report["single_use"]["cost"]["exact"] == "150"
    assert report["reusable_sensitivity"][1]["emissions"]["exact"] == "30"
    assert source.read_bytes() == original
    module = subprocess.run(
        [sys.executable, "-I", "-m", "circular_economy_lab", "compare", str(source)],
        cwd=parent,
        env=environment,
        capture_output=True,
        check=True,
        timeout=10,
    )
    assert module.stdout == report_path.read_bytes()
    explicit_json = subprocess.run(
        [command, "compare", str(source), "--format", "json"],
        cwd=parent,
        env=environment,
        capture_output=True,
        check=True,
        timeout=10,
    )
    assert explicit_json.stdout == module.stdout
    review_path = parent / "review.txt"
    subprocess.run(
        [command, "compare", str(source), "--format", "text", "--output", str(review_path)],
        cwd=parent,
        env=environment,
        check=True,
        timeout=10,
    )
    text_module = subprocess.run(
        [sys.executable, "-I", "-m", "circular_economy_lab", "compare", str(source),
         "--format", "text"],
        cwd=parent,
        env=environment,
        capture_output=True,
        check=True,
        timeout=10,
    )
    assert text_module.stdout == review_path.read_bytes()
    review = text_module.stdout.decode("ascii")
    assert json.loads(review.splitlines()[-1]).encode("utf-8") == original
    assert 'Data kind: "hypothetical"' in review
    assert 'Total cost: exact=150; rounded=150.000000; unit="USD"' in review
    assert 'Delta total emissions: exact=-20; rounded=-20.000000; unit="kg CO2e"' in review
    text_refusal = subprocess.run(
        [command, "compare", str(source), "--format", "text", "--output", str(review_path)],
        cwd=parent,
        env=environment,
        capture_output=True,
        check=False,
        timeout=10,
    )
    assert text_refusal.returncode == 1
    assert review_path.read_bytes() == text_module.stdout
    assert source.read_bytes() == original
    refusal = subprocess.run(
        [command, "compare", str(source), "--output", str(report_path)],
        cwd=parent,
        env=environment,
        capture_output=True,
        check=False,
        timeout=10,
    )
    assert refusal.returncode == 1
    assert report_path.read_bytes() == module.stdout
    lifespan_path = parent / "lifespan-report.json"
    for form in ("json", "text"):
        args = ["lifespan-targets", str(source), "--format", form]
        path = lifespan_path.with_suffix("." + form)
        subprocess.run(
            [command, *args, "--output", str(path)], cwd=parent, env=environment,
            check=True, timeout=10,
        )
        shown = subprocess.check_output(
            [sys.executable, "-I", "-m", "circular_economy_lab", *args],
            cwd=parent, env=environment, timeout=10,
        )
        assert path.read_bytes() == shown
        if form == "json":
            solved = json.loads(shown)
            assert solved["base"] == report
            assert solved["minimum_lifespan_service_uses"] == {
                "cost": 100, "emissions": 50, "both": 100,
            }
            assert [(c["lifespan_service_uses"], c["containers_purchased"])
                    for c in solved["boundary_cases"]] == [(49, 21), (50, 20), (99, 11), (100, 10)]
        else:
            assert json.loads(shown.splitlines()[-1]).encode("utf-8") == original
            assert b"BOUNDARY - L=49 " in shown and b"BOUNDARY - L=50 " in shown
    assert source.read_bytes() == original
    limits_path = parent / "procurement-report.json"
    for form in ("json", "text"):
        args = ["procurement-limits", str(source), "--format", form]
        path = limits_path.with_suffix("." + form)
        subprocess.run(
            [command, *args, "--output", str(path)], cwd=parent, env=environment,
            check=True, timeout=10,
        )
        shown = subprocess.check_output(
            [sys.executable, "-I", "-m", "circular_economy_lab", *args],
            cwd=parent, env=environment, timeout=10,
        )
        assert path.read_bytes() == shown
        if form == "json":
            limits = json.loads(shown)
            assert limits["base"] == report
            common = limits["all_lifespans"]
            assert common["max_containers_purchased"] == 40
            assert common["cost"]["input_limit"] == "2.5"
            assert common["emissions"]["input_limit"] == "1"
            assert common["meets_both"] is False
            assert [(row["containers_purchased"], row["cost"]["input_limit"],
                     row["emissions"]["input_limit"], row["meets_both"])
                    for row in limits["limits"]] == [(40, "2.5", "1", False), (10, "10", "4", True)]
        else:
            assert json.loads(shown.splitlines()[-1]).encode("utf-8") == original
            assert b"ACQUISITION PRICE (USD/container)" in shown
            assert b"EMBODIED EMISSIONS (kg CO2e/container)" in shown
            assert b"Supplied quote meets both at every listed lifespan: No" in shown
    assert source.read_bytes() == original
    grid = parent / "wash-grid.json"
    grid.write_bytes((root / "examples/hypothetical-wash-grid.json").read_bytes())
    original_grid = grid.read_bytes()
    for format_name in ("json", "text"):
        target = parent / f"wash-report.{format_name}"
        args = ["wash-sensitivity", str(source), str(grid), "--format", format_name]
        saved_wash = subprocess.run(
            [command, *args, "--output", str(target)], cwd=parent,
            env=environment, capture_output=True, check=True, timeout=10,
        )
        module_wash = subprocess.run(
            [sys.executable, "-I", "-m", "circular_economy_lab", *args],
            cwd=parent, env=environment, capture_output=True, check=True, timeout=10,
        )
        assert saved_wash.stdout == b""
        assert target.read_bytes() == module_wash.stdout
        if format_name == "json":
            wash = json.loads(module_wash.stdout)
            assert wash["tool"]["version"] == circular_economy_lab.__version__
            assert wash["grid"]["case_count"] == 18
            assert wash["cases"][0]["cost"]["exact"] == "420"
            assert wash["cases"][1]["cost"]["exact"] == "120"
            assert wash["cases"][1]["emissions"]["exact"] == "25"
            assert wash["cases"][8]["difference_from_base_same_lifespan"]["cost"]["exact"] == "0"
            assert wash["base"]["input"]["original_json"].encode("utf-8") == original
            assert wash["grid_input"]["original_json"].encode("utf-8") == original_grid
        else:
            text = module_wash.stdout.decode("ascii")
            assert 'Change total cost: exact=-30; rounded=-30.000000; unit="USD"' in text
            assert json.loads(text.splitlines()[-1]).encode("utf-8") == original_grid
        wash_refusal = subprocess.run(
            [command, *args, "--output", str(target)], cwd=parent,
            env=environment, capture_output=True, check=False, timeout=10,
        )
        assert wash_refusal.returncode == 1
        assert target.read_bytes() == module_wash.stdout
        assert source.read_bytes() == original
        assert grid.read_bytes() == original_grid
    demand_source = parent / "demand-base.json"
    demand_grid = parent / "demand-grid.json"
    demand_original = (root / "examples/hypothetical-demand-packaging.json").read_bytes()
    demand_grid_original = (root / "examples/hypothetical-demand-grid.json").read_bytes()
    demand_source.write_bytes(demand_original)
    demand_grid.write_bytes(demand_grid_original)
    for format_name in ("json", "text"):
        target = parent / f"demand-report.{format_name}"
        args = ["demand-sensitivity", str(demand_source), str(demand_grid), "--format", format_name]
        saved = subprocess.run(
            [command, *args, "--output", str(target)], cwd=parent,
            env=environment, capture_output=True, check=True, timeout=10,
        )
        module = subprocess.run(
            [sys.executable, "-I", "-m", "circular_economy_lab", *args],
            cwd=parent, env=environment, capture_output=True, check=True, timeout=10,
        )
        assert saved.stdout == b""
        assert target.read_bytes() == module.stdout
        if format_name == "json":
            demand = json.loads(module.stdout)
            assert demand["tool"]["version"] == circular_economy_lab.__version__
            assert demand["grid"]["case_count"] == 10
            by_n = {c["service_uses"]: c for c in demand["cases"] if c["lifespan_service_uses"] == 4}
            assert by_n[4]["cost"]["exact"] == "2"
            assert by_n[4]["single_use"]["cost"]["exact"] == "12/5"
            assert by_n[4]["difference_reusable_minus_single_use"]["cost"]["exact"] == "-2/5"
            assert by_n[5]["cost"]["exact"] == "4"
            assert by_n[5]["single_use"]["cost"]["exact"] == "3"
            assert by_n[5]["difference_reusable_minus_single_use"]["cost"]["exact"] == "1"
            assert by_n[5]["unused_service_capacity"] == 3
            recovered_base = demand["base"]["input"]["original_json"].encode("utf-8")
            recovered_grid = demand["grid_input"]["original_json"].encode("utf-8")
        else:
            text = module.stdout.decode("ascii")
            assert 'Delta total cost: exact=-2/5; rounded=-0.400000; unit="USD"' in text
            assert 'Delta total cost: exact=+1; rounded=+1.000000; unit="USD"' in text
            lines = text.splitlines()
            marker = lines.index("ORIGINAL INPUT - ONE ESCAPED JSON STRING (UNWRAPPED)")
            recovered_base = json.loads(lines[marker + 3]).encode("utf-8")
            recovered_grid = json.loads(lines[-1]).encode("utf-8")
        assert recovered_base == demand_original
        assert recovered_grid == demand_grid_original
        demand_source.write_bytes(recovered_base)
        demand_grid.write_bytes(recovered_grid)
        replay = subprocess.run(
            [command, *args], cwd=parent, env=environment,
            capture_output=True, check=True, timeout=10,
        )
        assert replay.stdout == module.stdout
        refusal = subprocess.run(
            [command, *args, "--output", str(target)], cwd=parent,
            env=environment, capture_output=True, check=False, timeout=10,
        )
        assert refusal.returncode == 1
        assert target.read_bytes() == module.stdout
        assert demand_source.read_bytes() == demand_original
        assert demand_grid.read_bytes() == demand_grid_original
    coverage_path = parent / "coverage-report.json"
    for fmt in ("json", "text"):
        target = coverage_path.with_suffix("." + fmt)
        args = ["demand-coverage", str(demand_source), str(demand_grid), "--format", fmt]
        saved = subprocess.run(
            [command, *args, "--output", str(target)], cwd=parent,
            env=environment, capture_output=True, check=True, timeout=10,
        )
        module = subprocess.run(
            [sys.executable, "-I", "-m", "circular_economy_lab", *args],
            cwd=parent, env=environment, capture_output=True, check=True, timeout=10,
        )
        assert saved.stdout == saved.stderr == module.stderr == b""
        assert target.read_bytes() == module.stdout
        if fmt == "json":
            short, long = json.loads(module.stdout)["coverage"]
            assert short["both"]["matching_share"]["exact"] == "3/7"
            assert long["both"]["matching_count"] == 6
            assert [c["service_uses"] for c in short["joint_reversal"]] == [4, 5]
        else:
            assert b"3/7" in module.stdout and b"6/7" in module.stdout
            assert json.loads(module.stdout.splitlines()[-1]).encode("utf-8") == demand_grid_original
    assert demand_source.read_bytes() == demand_original
    assert demand_grid.read_bytes() == demand_grid_original
    mix_source = parent / "orders.json"
    mix_original = (root / "examples/hypothetical-order-mix.json").read_bytes()
    mix_source.write_bytes(mix_original)
    mix_path = parent / "mix-report.json"
    for fmt in ("json", "text"):
        target = mix_path.with_suffix("." + fmt)
        args = ["order-mix", str(source), str(mix_source), "--format", fmt]
        saved = subprocess.run(
            [command, *args, "--output", str(target)], cwd=parent,
            env=environment, capture_output=True, check=True, timeout=10,
        )
        module = subprocess.run(
            [sys.executable, "-I", "-m", "circular_economy_lab", *args],
            cwd=parent, env=environment, capture_output=True, check=True, timeout=10,
        )
        assert saved.stdout == saved.stderr == module.stderr == b""
        assert target.read_bytes() == module.stdout
        if fmt == "json":
            mix = json.loads(module.stdout)
            assert mix["grid"]["total_service_uses"] == 300
            assert mix["single_use"]["cost"]["exact"] == "45"
            short, long = mix["cases"]
            assert short["separate_minus_pooled"]["containers_purchased"] == 2
            assert long["separate"]["cost"]["exact"] == "55"
            assert long["pooled"]["cost"]["exact"] == "45"
            assert not long["separate"]["meets_both"] and long["pooled"]["meets_both"]
        else:
            assert b"ORDER MIX" in module.stdout and b"300" in module.stdout
            assert json.loads(module.stdout.splitlines()[-1]).encode("utf-8") == mix_original
    assert source.read_bytes() == original and mix_source.read_bytes() == mix_original
    current_reports = [report_path, parent / "wash-report.json", parent / "demand-report.json",
                       lifespan_path, limits_path, coverage_path, mix_path]
    for source in current_reports:
        original_report = source.read_bytes()
        for format_name in ("json", "text"):
            args = ["verify-report", str(source), "--format", format_name]
            target = parent / f"{source.stem}-verification.{format_name}"
            saved = subprocess.run(
                [command, *args, "--output", str(target)], cwd=parent,
                env=environment, capture_output=True, check=True, timeout=10,
            )
            shown = subprocess.run(
                [sys.executable, "-I", "-m", "circular_economy_lab", *args],
                cwd=parent, env=environment, capture_output=True, check=True, timeout=10,
            )
            assert saved.stdout == b""
            assert target.read_bytes() == shown.stdout
            if format_name == "json":
                receipt = json.loads(shown.stdout)
                assert receipt["result"] == "verified"
                assert receipt["tool"]["version"] == circular_economy_lab.__version__
                assert receipt["report"]["sha256"] == hashlib.sha256(original_report).hexdigest()
                assert receipt["report"]["bytes"] == len(original_report)
            else:
                assert b"VERIFIED (internal reproducibility)" in shown.stdout
                assert b"authenticity" in shown.stdout
                assert hashlib.sha256(original_report).hexdigest().encode() in shown.stdout
            refusal = subprocess.run(
                [command, *args, "--output", str(target)], cwd=parent,
                env=environment, capture_output=True, check=False, timeout=10,
            )
            assert refusal.returncode == 1
            assert target.read_bytes() == shown.stdout
            assert source.read_bytes() == original_report
        # A forged rounded value must fail even when its authoritative fraction
        # remains correct. Both producers and verifiers run from the installed wheel.
        altered = json.loads(original_report)
        if source == coverage_path:
            altered["coverage"][0]["both"]["matching_share"]["decimal"] = "1.000000"
        elif source == mix_path:
            altered["cases"][0]["pooled"]["cost"]["decimal"] = "999.000000"
        elif source == limits_path:
            altered["limits"][0]["cost"]["ceiling"]["decimal"] = "999.000000"
        else:
            case = (altered.get("boundary_cases") or altered.get("cases")
                    or altered["reusable_sensitivity"])[0]
            case["cost"]["decimal"] = "999.000000"
        corrupt = parent / f"altered-{source.stem}.json"
        corrupt.write_text(json.dumps(altered), encoding="utf-8")
        rejected = subprocess.run(
            [command, "verify-report", str(corrupt), "--output", str(parent / "must-not-exist.json")],
            cwd=parent, env=environment, capture_output=True, check=False, timeout=10,
        )
        assert rejected.returncode == 1
        assert rejected.stdout == b""
        assert b"Traceback" not in rejected.stderr
        assert not (parent / "must-not-exist.json").exists()
        if source in (lifespan_path, limits_path, coverage_path, mix_path):
            continue  # These reports did not exist in 0.4.0.
        # These synthesized cases check label normalization. The pinned real
        # 0.4.0 reports are verified below to protect historical compatibility.
        legacy = json.loads(original_report)
        legacy["tool"]["version"] = "0.4.0"
        if "base" in legacy:
            legacy["base"]["tool"]["version"] = "0.4.0"
        legacy_path = parent / f"legacy-{source.stem}.json"
        legacy_path.write_text(json.dumps(legacy), encoding="utf-8")
        legacy_result = subprocess.run(
            [command, "verify-report", str(legacy_path)], cwd=parent,
            env=environment, capture_output=True, check=True, timeout=10,
        )
        assert json.loads(legacy_result.stdout)["report"]["producer_version"] == "0.4.0"
    historical = {
        "comparison": "4288747d38f9793c94d74f6b130b9c918cc10775251370d6d6269b2d2917b177",
        "wash": "c90849474d7cb23769aea4dd5959b70ea349adc8c1e464217e1c17645c797b26",
        "demand": "09db2101c3d7179d47d0e30f5720570d8793997eb3cc09ebf5a7fc6d84ac527e",
    }
    for name, digest in historical.items():
        frozen = root / "tests" / "fixtures" / "v0.4.0" / (name + ".json")
        raw = frozen.read_bytes()
        assert hashlib.sha256(raw).hexdigest() == digest
        verified = subprocess.run(
            [command, "verify-report", str(frozen)], cwd=parent,
            env=environment, capture_output=True, check=True, timeout=10,
        )
        receipt = json.loads(verified.stdout)
        assert receipt["result"] == "verified"
        assert receipt["report"]["producer_version"] == "0.4.0"
        assert receipt["report"]["sha256"] == digest
        assert receipt["report"]["bytes"] == len(raw)
        assert receipt["report"]["type"] == ("comparison" if name == "comparison" else name + "_sensitivity")
        assert frozen.read_bytes() == raw
    bundle_sources = current_reports.copy()
    bundle_sources.extend(root / "tests/fixtures/v0.4.0" / (name + ".json") for name in historical)
    historical_bundle_sha256 = {}
    for index, source in enumerate(bundle_sources):
        original_report = source.read_bytes()
        original_data = json.loads(original_report)
        report_type = original_data.get("report_type", "comparison")
        operation = {
            "comparison": "compare", "wash_sensitivity": "wash-sensitivity",
            "demand_sensitivity": "demand-sensitivity",
            "demand_coverage": "demand-coverage",
            "order_mix": "order-mix",
            "lifespan_targets": "lifespan-targets",
            "procurement_limits": "procurement-limits",
        }[report_type]
        input_names = ["inputs/base.json"]
        if report_type in ("wash_sensitivity", "demand_sensitivity", "demand_coverage", "order_mix"):
            input_names.append("inputs/grid.json")
        replay_command = ["circular-economy-lab", operation, *input_names, "--output", "replayed-report.json"]
        target = parent / f"bundle-{index}.zip"
        module_target = parent / f"module-bundle-{index}.zip"
        saved = subprocess.run(
            [command, "bundle-report", str(source), "--output", str(target)],
            cwd=parent, env=environment, capture_output=True, check=True, timeout=10,
        )
        module = subprocess.run(
            [sys.executable, "-I", "-m", "circular_economy_lab", "bundle-report", str(source),
             "--output", str(module_target)],
            cwd=parent, env=environment, capture_output=True, check=True, timeout=10,
        )
        assert saved.stdout == module.stdout == b""
        assert target.read_bytes() == module_target.read_bytes()
        if original_data["tool"]["version"] == "0.4.0":
            historical_bundle_sha256[report_type] = hashlib.sha256(target.read_bytes()).hexdigest()
        with ZipFile(target) as archive:
            assert archive.namelist() == ["report.json", *input_names, "verification.json", "README.txt", "manifest.json"]
            assert archive.testzip() is None
            assert archive.read("report.json") == original_report
            manifest = json.loads(archive.read("manifest.json"))
            assert manifest["replay"]["command"] == replay_command
            assert manifest["report"]["sha256"] == hashlib.sha256(original_report).hexdigest()
            assert manifest["report"]["producer_version"] == original_data["tool"]["version"]
            assert [item["path"] for item in manifest["files"]] == archive.namelist()[:-1]
            for item in manifest["files"]:
                content = archive.read(item["path"])
                assert item["bytes"] == len(content)
                assert item["sha256"] == hashlib.sha256(content).hexdigest()
            base_data = original_data if report_type == "comparison" else original_data["base"]
            assert archive.read(input_names[0]) == base_data["input"]["original_json"].encode("utf-8")
            if len(input_names) == 2:
                assert archive.read(input_names[1]) == original_data["grid_input"]["original_json"].encode("utf-8")
        # Extract this inspected, fixed-name archive into a fresh directory, then
        # exercise the documented replay command from the installed distribution.
        replay_directory = parent / f"replay-{index}"
        subprocess.run(
            [sys.executable, "-I", "-m", "zipfile", "-e", str(target), str(replay_directory)],
            cwd=parent, env=environment, capture_output=True, check=True, timeout=10,
        )
        subprocess.run(
            [command, *replay_command[1:]], cwd=replay_directory, env=environment,
            capture_output=True, check=True, timeout=10,
        )
        replayed = json.loads((replay_directory / "replayed-report.json").read_bytes())
        assert replayed["tool"]["version"] == circular_economy_lab.__version__
        replayed["tool"]["version"] = original_data["tool"]["version"]
        if "base" in replayed:
            replayed["base"]["tool"]["version"] = original_data["base"]["tool"]["version"]
        assert replayed == original_data
        assert (replay_directory / "report.json").read_bytes() == original_report
        refused = subprocess.run(
            [command, "bundle-report", str(source), "--output", str(target)],
            cwd=parent, env=environment, capture_output=True, check=False, timeout=10,
        )
        assert refused.returncode == 1
        assert target.read_bytes() == module_target.read_bytes()
        assert source.read_bytes() == original_report
    altered_path = parent / "altered-report.json"
    altered = json.loads(report_path.read_bytes())
    altered["single_use"]["cost"]["exact"] = "0"
    altered_path.write_text(json.dumps(altered), encoding="utf-8")
    rejected_bundle = parent / "rejected-bundle.zip"
    rejected = subprocess.run(
        [command, "bundle-report", str(altered_path), "--output", str(rejected_bundle)],
        cwd=parent, env=environment, capture_output=True, check=False, timeout=10,
    )
    assert rejected.returncode == 1 and rejected.stdout == b""
    assert b"Traceback" not in rejected.stderr and not rejected_bundle.exists()
    historical_csv_sha256 = {}
    for index, source in enumerate(bundle_sources):
        original_report = source.read_bytes()
        data = json.loads(original_report)
        kind = data.get("report_type", "comparison")
        base = data if kind == "comparison" else data["base"]
        target = parent / f"quantities-{index}.csv"
        saved = subprocess.run(
            [command, "export-csv", str(source), "--output", str(target)],
            cwd=parent, env=environment, capture_output=True, check=True, timeout=10,
        )
        module = subprocess.run(
            [sys.executable, "-I", "-m", "circular_economy_lab", "export-csv", str(source)],
            cwd=parent, env=environment, capture_output=True, check=True, timeout=10,
        )
        payload = target.read_bytes()
        assert saved.stdout == saved.stderr == module.stderr == b""
        assert module.stdout == payload
        rows = list(csv.DictReader(io.StringIO(payload.decode("ascii"), newline="")))
        expected_rows = 5 + 14 * len(base["reusable_sensitivity"])
        if kind == "lifespan_targets":
            expected_rows += 6 + 14 * 4  # Three attained targets and four boundary cases.
            assert [r["value_exact"] for r in rows if r["scope"] == "lifespan_target"] == [
                "exact:1", "exact:100", "exact:1", "exact:50", "exact:1", "exact:100"
            ]
        elif kind == "procurement_limits":
            expected_rows += 2 * 16 + 10  # Two cases and the common quote limits.
            assert [r["value_exact"] for r in rows if r["metric"] == "cost.ceiling"] == [
                "exact:5/2", "exact:10", "exact:5/2"
            ]
            assert [r["value_exact"] for r in rows if r["metric"] == "meets_both"] == [
                "exact:0", "exact:1", "exact:0"
            ]
            assert all(r["scope"] == "procurement_all_lifespans" and
                       r["lifespan_service_uses"] == "" for r in rows[-10:])
        elif kind == "demand_coverage":
            # Three bounds/count rows, three metrics per life, one two-size reversal.
            expected_rows += 3 + 3 * (6 + 5) + 2 * 3
            assert [r["value_exact"] for r in rows if r["metric"] == "both.matching_share"] == [
                "exact:3/7", "exact:6/7"
            ]
            assert [r["service_uses"] for r in rows if r["scope"] == "demand_reversal"] == [
                "4", "4", "4", "5", "5", "5"
            ]
        elif kind == "order_mix":
            # Counts, baseline, then per life two sizes, two plans and their difference.
            expected_rows += 2 + 5 + 2 * (2 * 3 + 2 * 15 + 3)
            assert [r["value_exact"] for r in rows if r["scope"] == "mix_separate_minus_pooled"
                    and r["metric"] == "cost"] == ["exact:20", "exact:10"]
            assert [r["value_exact"] for r in rows if r["metric"] == "meets_both"] == [
                "exact:0", "exact:0", "exact:0", "exact:1"
            ]
        elif "cases" in data:
            expected_rows += len(data["cases"]) * (20 if kind == "wash_sensitivity" else 19)
        assert len(rows) == expected_rows
        for row in rows:
            assert len(row) == 17
            assert row["csv_schema_version"] == "1" and row["report_type"] == kind
            assert row["report_sha256"] == "sha256:" + hashlib.sha256(original_report).hexdigest()
            assert row["base_input_sha256"] == "sha256:" + base["input"]["sha256"]
            assert row["grid_input_sha256"] == (
                "sha256:" + data["grid_input"]["sha256"] if "grid_input" in data else ""
            )
            assert row["producer_version"] == "v" + data["tool"]["version"]
            assert row["exporter_version"] == "v" + circular_economy_lab.__version__
            assert row["value_exact"].startswith("exact:")
        if kind == "comparison":
            total = next(row for row in rows if row["scope"] == "base_single_use" and row["metric"] == "single_use.cost")
            assert (total["value_exact"], total["value_decimal"], total["unit"]) == ("exact:150", "150.000000", "USD")
            difference = next(row for row in rows if row["scope"] == "base_reusable" and row["lifespan_service_uses"] == "100" and row["metric"] == "difference_reusable_minus_single_use.emissions")
            assert (difference["value_exact"], difference["value_decimal"], difference["unit"]) == ("exact:-20", "-20.000000", "kg CO2e")
        if data["tool"]["version"] == "0.4.0":
            historical_csv_sha256[kind] = hashlib.sha256(payload).hexdigest()
        refused = subprocess.run(
            [command, "export-csv", str(source), "--output", str(target)],
            cwd=parent, env=environment, capture_output=True, check=False, timeout=10,
        )
        assert refused.returncode == 1 and refused.stdout == b""
        assert target.read_bytes() == payload and source.read_bytes() == original_report
    rejected_csv = parent / "rejected.csv"
    rejected = subprocess.run(
        [command, "export-csv", str(altered_path), "--output", str(rejected_csv)],
        cwd=parent, env=environment, capture_output=True, check=False, timeout=10,
    )
    assert rejected.returncode == 1 and rejected.stdout == b""
    assert b"Traceback" not in rejected.stderr and not rejected_csv.exists()
    # Retain comparable receipts in each CI job to check ZIP identity across
    # supported Python versions and runner operating systems at publication.
    print(json.dumps({"historical_bundle_sha256": historical_bundle_sha256}, sort_keys=True))
    print(json.dumps({"historical_csv_sha256": historical_csv_sha256}, sort_keys=True))
print(
    "Installed CLI passed for all seven calculation reports. "
    "Checked JSON and text, verification, replay, CSV export, file preservation "
    "and historical 0.4.0 compatibility for the original three reports."
)
