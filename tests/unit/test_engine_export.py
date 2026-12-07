"""Tests for read-only HTML report rendering, hash-manifested ZIP export, and bundle verification."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import types
import zipfile
from pathlib import Path

import pytest

from bionexus.engine.export import (
    ExportError,
    _is_symlink_or_junction,
    export_bundle,
    render_html,
    verify_bundle,
)
from bionexus.engine.project import EXIT_OK, run_project
from bionexus.engine.synthetic import build_fixture, write_project


@pytest.fixture()
def verified_runs(tmp_path):
    fx = build_fixture(tmp_path / "inputs")
    proj_integ = write_project(fx, tmp_path / "project_integrate.json", mode="integrate")
    run_integ = tmp_path / "run_integrate"
    code, _ = run_project(proj_integ, run_integ, mode="integrate")
    assert code == EXIT_OK

    proj_assess = write_project(fx, tmp_path / "project_assess.json", mode="assess")
    run_assess = tmp_path / "run_assess"
    code, _ = run_project(proj_assess, run_assess, mode="assess")
    assert code == EXIT_OK
    return {"fx": fx, "run_integ": run_integ, "run_assess": run_assess}


def test_render_html_integrate_and_assess_content_and_xss_escape(verified_runs, tmp_path):
    html_integ = render_html(verified_runs["run_integ"])
    assert "<!DOCTYPE html>" in html_integ
    assert "BioNexus V1 Compatibility" in html_integ
    assert "compatible" in html_integ
    assert "PASS" in html_integ
    assert "Run Manifest SHA-256" in html_integ

    html_assess = render_html(verified_runs["run_assess"])
    assert "Not built (assess mode)" in html_assess

    # Inject XSS payload into report.md? Wait: editing report.md changes verify-run hash, so test
    # XSS escaping via study limitation or project metadata before a clean run.
    fx = build_fixture(tmp_path / "inputs_xss")
    proj = write_project(fx, tmp_path / "project_xss.json", mode="assess")
    doc = json.loads(proj.read_text(encoding="utf-8"))
    doc["studies"][0]["study_id"] = "S1_<img src=x onerror=alert(1)>"
    doc["annotation"]["release"] = "Ensembl_<script>alert(1)</script>"
    proj.write_text(json.dumps(doc), encoding="utf-8")
    run_xss = tmp_path / "run_xss"
    code, _ = run_project(proj, run_xss, mode="assess")
    assert code == EXIT_OK
    html_xss = render_html(run_xss)
    assert "<script>alert(1)</script>" not in html_xss
    assert "<img src=x onerror=alert(1)>" not in html_xss
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_xss
    assert "&lt;img src=x onerror=alert(1)&gt;" in html_xss


def test_render_html_and_export_fail_closed_on_tampered_run(verified_runs, tmp_path):
    run_dir = verified_runs["run_integ"]
    (run_dir / "report.md").write_text("tampered", encoding="utf-8")

    with pytest.raises(ExportError, match="unverified run"):
        render_html(run_dir)
    with pytest.raises(ExportError, match="unverified run"):
        export_bundle(run_dir, tmp_path / "out.zip")
    assert not (tmp_path / "out.zip").exists()


def test_export_bundle_refuses_overwrite_and_inside_run_dir(verified_runs, tmp_path):
    run_dir = verified_runs["run_integ"]

    with pytest.raises(ExportError, match="inside the run directory"):
        export_bundle(run_dir, run_dir / "bundle.zip")

    existing = tmp_path / "already.zip"
    existing.write_bytes(b"existing")
    with pytest.raises(ExportError, match="overwrite"):
        export_bundle(run_dir, existing)
    assert existing.read_bytes() == b"existing"


def test_export_and_verify_bundle_round_trip(verified_runs, tmp_path):
    run_dir = verified_runs["run_integ"]
    bundle = tmp_path / "exports" / "v1_bundle.zip"
    res = export_bundle(run_dir, bundle)
    assert bundle.is_file()
    assert res["run_verification"]["passed"] is True
    assert res["member_count"] >= 5

    ver = verify_bundle(bundle)
    assert ver["passed"] is True
    assert ver["problems"] == []
    assert ver["run_manifest_sha256"] == res["run_manifest_sha256"]

    with zipfile.ZipFile(bundle, "r") as zf:
        names = set(zf.namelist())
        assert {"bundle_manifest.json", "report.html", "run_manifest.json"}.issubset(names)


def test_verify_bundle_detects_tampering_missing_extra_and_traversal(verified_runs, tmp_path):
    run_dir = verified_runs["run_integ"]
    clean_bundle = tmp_path / "clean.zip"
    export_bundle(run_dir, clean_bundle)

    # 1. Tampered member bytes
    tampered = tmp_path / "tampered.zip"
    with zipfile.ZipFile(clean_bundle, "r") as src, zipfile.ZipFile(tampered, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "report.html":
                data = data + b"<!-- modified -->"
            dst.writestr(item, data)
    ver_tampered = verify_bundle(tampered)
    assert ver_tampered["passed"] is False
    assert any("report.html" in p for p in ver_tampered["problems"])

    # 2. Missing member
    missing = tmp_path / "missing.zip"
    with zipfile.ZipFile(clean_bundle, "r") as src, zipfile.ZipFile(missing, "w") as dst:
        for item in src.infolist():
            if item.filename == "questions.json":
                continue
            dst.writestr(item, src.read(item.filename))
    ver_missing = verify_bundle(missing)
    assert ver_missing["passed"] is False
    assert any("missing" in p for p in ver_missing["problems"])

    # 3. Extra unlisted member & path traversal entry
    traversal = tmp_path / "traversal.zip"
    with zipfile.ZipFile(clean_bundle, "r") as src, zipfile.ZipFile(traversal, "w") as dst:
        for item in src.infolist():
            dst.writestr(item, src.read(item.filename))
        dst.writestr("../evil.txt", b"escape")
    ver_trav = verify_bundle(traversal)
    assert ver_trav["passed"] is False
    assert any("unsafe" in p for p in ver_trav["problems"])

    # 4. Non-existent archive
    assert verify_bundle(tmp_path / "does_not_exist.zip")["passed"] is False


def test_is_symlink_or_junction_detects_windows_reparse_attribute(monkeypatch, tmp_path):
    target = tmp_path / "dir_entry"
    target.mkdir()
    monkeypatch.setattr(
        os,
        "lstat",
        lambda p: types.SimpleNamespace(
            st_mode=stat.S_IFDIR,
            st_file_attributes=getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400),
            st_reparse_tag=0,
        ),
    )
    assert _is_symlink_or_junction(target) is True


@pytest.mark.skipif(sys.platform != "win32", reason="Windows NTFS junction test")
def test_export_bundle_rejects_windows_directory_junctions(verified_runs, tmp_path):
    run_dir = verified_runs["run_integ"]

    # 1. Junction as run_dir itself
    target_outside = tmp_path / "outside_target"
    target_outside.mkdir()
    junc_run = tmp_path / "junc_run"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(junc_run), str(run_dir)], check=True, capture_output=True)
    with pytest.raises(ExportError, match="junction"):
        export_bundle(junc_run, tmp_path / "out1.zip")

    # 2. Junction as export output parent directory
    junc_out_dir = tmp_path / "junc_out_dir"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(junc_out_dir), str(target_outside)], check=True, capture_output=True)
    with pytest.raises(ExportError, match="junction"):
        export_bundle(run_dir, junc_out_dir / "out2.zip")

    # 3. Junction placed inside run_dir (even an empty dir junction)
    empty_ext = tmp_path / "empty_ext"
    empty_ext.mkdir()
    junc_inside = run_dir / "linked_subdir"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(junc_inside), str(empty_ext)], check=True, capture_output=True)
    with pytest.raises(ExportError, match="junction"):
        export_bundle(run_dir, tmp_path / "out3.zip")
