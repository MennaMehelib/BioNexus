"""End-to-end CLI tests for all BioNexus V1 subcommands."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from bionexus.cli import main as cli_main
from bionexus.engine.project import EXIT_OK, EXIT_VERIFY_FAILED
from bionexus.engine.synthetic import build_fixture, write_project


def test_cli_help_lists_all_v1_subcommands(capsys):
    assert cli_main(["--help"]) == 0
    out = capsys.readouterr().out
    for cmd in ("intake", "integrate", "assess", "verify-run", "report-html", "export", "verify-bundle", "ui"):
        assert cmd in out


def test_cli_full_pipeline_assess_integrate_verify_html_export(tmp_path, capsys):
    fx = build_fixture(tmp_path / "inputs")
    proj = write_project(fx, tmp_path / "project.json", mode="integrate")

    assess_dir = tmp_path / "run_assess"
    assert cli_main(["assess", str(proj), "--out", str(assess_dir)]) == EXIT_OK
    assert cli_main(["verify-run", str(assess_dir)]) == EXIT_OK
    assert not list(assess_dir.rglob("integrated_matrix.tsv"))

    integ_dir = tmp_path / "run_integ"
    assert cli_main(["integrate", str(proj), "--out", str(integ_dir)]) == EXIT_OK
    assert cli_main(["verify-run", str(integ_dir)]) == EXIT_OK

    html_out = tmp_path / "report.html"
    assert cli_main(["report-html", str(integ_dir), "--out", str(html_out)]) == EXIT_OK
    assert html_out.is_file()
    assert "BioNexus V1 Compatibility" in html_out.read_text(encoding="utf-8")

    bundle_out = tmp_path / "export_bundle.zip"
    assert cli_main(["export", str(integ_dir), "--out", str(bundle_out)]) == EXIT_OK
    assert bundle_out.is_file()
    assert cli_main(["verify-bundle", str(bundle_out)]) == EXIT_OK

    # Tampered run & tampered bundle both fail closed via CLI
    bad_bundle = tmp_path / "bad_bundle.zip"
    with zipfile.ZipFile(bundle_out, "r") as src, zipfile.ZipFile(bad_bundle, "w") as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == "report.html":
                data += b"tamper"
            dst.writestr(info, data)
    assert cli_main(["verify-bundle", str(bad_bundle)]) == EXIT_VERIFY_FAILED

    (integ_dir / "report.md").write_text("tampered", encoding="utf-8")
    assert cli_main(["verify-run", str(integ_dir)]) == EXIT_VERIFY_FAILED
    assert cli_main(["report-html", str(integ_dir), "--out", str(tmp_path / "refused.html")]) == EXIT_VERIFY_FAILED
    assert cli_main(["export", str(integ_dir), "--out", str(tmp_path / "refused.zip")]) == EXIT_VERIFY_FAILED
