"""Exercise the installed distribution from outside the source checkout."""

import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile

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
print(
    "Installed CLI: exact comparison, preserved input, deterministic output, overwrite refusal passed."
)
