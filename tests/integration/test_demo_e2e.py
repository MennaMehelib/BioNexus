"""End-to-end execution test for the reproducible BioNexus V1 demo script."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_reproducible_demo_script_runs_end_to_end(tmp_path):
    demo_out = tmp_path / "demo_run"
    proc = subprocess.run(
        [sys.executable, "-B", str(ROOT / "scripts" / "run_demo.py"), "--output-dir", str(demo_out)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    summary = json.loads((demo_out / "demo_summary.json").read_text(encoding="utf-8"))
    assert summary["intake_out_of_scope_state"] == "incompatible"
    assert set(summary["observed_compatibility_states"]) == {
        "compatible",
        "compatible_with_warnings",
        "requires_manual_review",
        "incompatible",
    }
    assert summary["verify_run_passed"] is True
    assert summary["verify_bundle_passed"] is True
    assert summary["inputs_verified_unchanged"] >= 10
    assert (demo_out / "report.html").is_file()
    assert (demo_out / "bionexus_demo_bundle.zip").is_file()
    assert summary["integrated_groups"][0]["validation_passed"] is True
