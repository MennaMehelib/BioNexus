"""Stage S2: project orchestrator, `bionexus integrate|assess|verify-run`, and the
Stage 1 review fixes (F1, F7, F9, F10, F13)."""

from __future__ import annotations

import argparse
import dataclasses
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from bionexus.cli import main as product_main
from bionexus.engine import cli_commands
from bionexus.engine import prepare_spt_study, run_spt_project
from bionexus.engine.compat import assess_pair, plan_groups, all_pairs
from bionexus.engine.parse import read_matrix
from bionexus.engine.project import (EXIT_INVALID, EXIT_NO_GROUP, EXIT_OK, EXIT_UNAUTHORIZED,
                                     EXIT_VERIFY_FAILED)
from bionexus.engine.synthetic import build_fixture, claims, claims_to_json, gene_id, write_project
from bionexus.records import State


def cli_main(argv):
    # The Engine integration scenarios use a synthetic-only test entry point.
    # The product CLI deliberately exposes only assess and verify-run.
    if argv[0] != "integrate":
        return product_main(argv)
    parser = argparse.ArgumentParser()
    cli_commands.register(parser.add_subparsers(dest="command"), commands=("integrate",))
    return cli_commands.dispatch(parser.parse_args(argv))


def test_product_cli_exposes_only_scoped_engine_commands(capsys):
    assert product_main(["--help"]) == 0
    assert "{intake,integrate,assess,verify-run,report-html,export,export-xlsx,verify-bundle,ui}" in capsys.readouterr().out
    assert product_main(["integrate"]) == 2


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


@pytest.fixture()
def fx(tmp_path):
    return build_fixture(tmp_path / "inputs")


def _project(fx, tmp_path, *, keep=None, edit=None, **kw) -> Path:
    path = write_project(fx, tmp_path / "project.json", **kw)
    doc = json.loads(path.read_text())
    if keep is not None:
        doc["studies"] = [s for s in doc["studies"] if s["study_id"] in keep]
    if edit:
        edit(doc)
    path.write_text(json.dumps(doc))
    return path


# ---------- successful runs ----------

def test_integrate_cli_reproduces_engine_outputs_and_verifies(fx, tmp_path, capsys):
    project = _project(fx, tmp_path)
    assert cli_main(["integrate", str(project), "--out", str(tmp_path / "run")]) == EXIT_OK
    direct = run_spt_project(fx["uploads"], fx["annotation"], tmp_path / "direct")
    for g in direct["groups"]:
        for name in ("integrated_matrix.tsv", "presence_table.tsv", "sample_ledger.tsv",
                     "validation.json", "offset_sensitivity.json", "group_exclusions.tsv"):
            a = tmp_path / "run" / "groups" / g["group_id"] / name
            b = tmp_path / "direct" / "groups" / g["group_id"] / name
            assert a.read_bytes() == b.read_bytes(), name
    assert cli_main(["verify-run", str(tmp_path / "run")]) == EXIT_OK
    manifest = json.loads((tmp_path / "run" / "run_manifest.json").read_text())
    assert manifest["project"]["sha256"] == sha(project)
    assert manifest["project"]["data_class"] == "synthetic"
    assert all(p["matrix_sha256"] for p in manifest["input_pins"])


def test_assess_mode_builds_no_matrix_but_plans_groups(fx, tmp_path):
    project = _project(fx, tmp_path, mode="assess")
    assert cli_main(["assess", str(project), "--out", str(tmp_path / "run")]) == EXIT_OK
    assert not list((tmp_path / "run").rglob("integrated_matrix.tsv"))
    summary = json.loads((tmp_path / "run" / "run_manifest.json").read_text())["summary"]
    assert summary["mode"] == "assess" and summary["groups"] == []
    assert [g["studies"] for g in summary["planned_groups"]] == [
        ["S1", "S2", "S3", "S4", "S5"], ["S6", "S7"]]
    assert cli_main(["verify-run", str(tmp_path / "run")]) == EXIT_OK


def test_gzip_matrix_is_read_identically(fx, tmp_path):
    src = next(u for u in fx["uploads"] if u.study_id == "S2").matrix_path
    gz = tmp_path / "S2.tsv.gz"
    gz.write_bytes(gzip.compress(src.read_bytes()))
    a, b = read_matrix(src), read_matrix(gz)
    assert a.row_labels == b.row_labels and np.array_equal(a.values, b.values, equal_nan=True)


# ---------- invalid routes / blocked gates / missing evidence ----------

def test_only_invalid_studies_gives_no_group_exit(fx, tmp_path):
    project = _project(fx, tmp_path, keep={"X1", "X2", "X3", "X4"})
    assert cli_main(["integrate", str(project), "--out", str(tmp_path / "run")]) == EXIT_NO_GROUP
    excl = pd.read_csv(tmp_path / "run" / "exclusions.tsv", sep="\t")
    assert sorted(excl[excl.level == "study"].study) == ["X1", "X2", "X3", "X4"]
    assert not list((tmp_path / "run").rglob("integrated_matrix.tsv"))


def test_blocked_compatibility_gate_produces_no_matrix_and_a_question(fx, tmp_path):
    project = _project(fx, tmp_path, keep={"S1", "S6"})
    assert cli_main(["integrate", str(project), "--out", str(tmp_path / "run")]) == EXIT_NO_GROUP
    comp = json.loads((tmp_path / "run" / "compatibility.json").read_text())
    assert comp[0]["state"] == "requires_manual_review" and not comp[0]["passes_integration_gate"]
    questions = json.loads((tmp_path / "run" / "questions.json").read_text())
    assert questions[0]["level"] == "pair" and questions[0]["samples_unlocked"] == 7


def test_missing_j02_evidence_closes_the_gate(fx, tmp_path):
    def drop_claims(doc):
        for s in doc["studies"]:
            s.pop("j02_claims", None)
    project = _project(fx, tmp_path, keep={"S1", "S2"}, edit=drop_claims)
    assert cli_main(["integrate", str(project), "--out", str(tmp_path / "run")]) == EXIT_NO_GROUP
    comp = json.loads((tmp_path / "run" / "compatibility.json").read_text())[0]
    need = {r["check_id"] for r in comp["records"] if r["outcome"] == "need_fact"}
    assert "J02-P1.quantification_approach" in need


def test_missing_quantifier_family_excludes_r5_study(fx, tmp_path):
    def drop(doc):
        next(s for s in doc["studies"] if s["study_id"] == "S2").pop("quantifier_family")
    project = _project(fx, tmp_path, keep={"S1", "S2", "S3"}, edit=drop)
    assert cli_main(["integrate", str(project), "--out", str(tmp_path / "run")]) == EXIT_OK
    runs = json.loads((tmp_path / "run" / "study_runs.json").read_text())
    assert runs["S2"]["status"] == "excluded"
    groups = json.loads((tmp_path / "run" / "groups.json").read_text())["integrated"]
    assert [g["studies"] for g in groups] == [["S1", "S3"]]


# ---------- project validation and guards ----------

@pytest.mark.parametrize("mutate,match", [
    (lambda d: d.update(unknown_key=1), "unknown key"),
    (lambda d: d.update(schema="other"), "schema"),
    (lambda d: d.update(space="SP-X"), "must be 'SP-T', 'SP-P', or 'SP-C'"),
    (lambda d: d.update(space="SP-P"), "offset_c_T does not apply to SP-P"),
    (lambda d: d["studies"][0]["matrix"].update(sha256="0" * 64), "SHA-256 mismatch"),
    (lambda d: d["studies"][0].update(study_id="S:1"), "study_id"),
    (lambda d: d["annotation"].pop("sha256"), "sha256"),
    (lambda d: d.update(offset_c_T=0), "offset"),
])
def test_invalid_project_is_refused_and_leaves_no_output(fx, tmp_path, capsys, mutate, match):
    project = _project(fx, tmp_path, edit=mutate)
    out = tmp_path / "run"
    assert cli_main(["integrate", str(project), "--out", str(out)]) == EXIT_INVALID
    assert match in capsys.readouterr().err
    assert not out.exists()


def test_non_empty_output_directory_is_refused(fx, tmp_path):
    project = _project(fx, tmp_path)
    out = tmp_path / "run"
    out.mkdir()
    (out / "keep.txt").write_text("existing")
    assert cli_main(["integrate", str(project), "--out", str(out)]) == EXIT_INVALID
    assert (out / "keep.txt").read_text() == "existing"


def test_real_data_integration_requires_owner_authorization(fx, tmp_path):
    project = _project(fx, tmp_path, data_class="real")
    assert cli_main(["integrate", str(project), "--out", str(tmp_path / "r1")]) == EXIT_UNAUTHORIZED
    assert not (tmp_path / "r1").exists()
    assert cli_main(["assess", str(project), "--out", str(tmp_path / "r2")]) == EXIT_OK
    assert cli_main(["integrate", str(project), "--out", str(tmp_path / "r3"),
                     "--owner-authorization", "test authorization"]) == EXIT_OK
    manifest = json.loads((tmp_path / "r3" / "run_manifest.json").read_text())
    assert manifest["owner_authorization"] == "test authorization"

    # Ordinary user datasets (data_class='user') integrate without Owner authorization;
    # reserved project accessions (e.g. GSE54456) still enforce Owner authorization.
    (tmp_path / "u").mkdir()
    user_proj = _project(fx, tmp_path / "u", keep={"S1", "S2"}, data_class="user")
    assert cli_main(["integrate", str(user_proj), "--out", str(tmp_path / "r_user")]) == EXIT_OK
    (tmp_path / "res").mkdir()
    reserved_proj = _project(
        fx, tmp_path / "res", keep={"S1", "S2"}, data_class="user",
        edit=lambda d: d["studies"][0].update(study_id="GSE54456_A3"),
    )
    assert cli_main(["integrate", str(reserved_proj), "--out", str(tmp_path / "r_res")]) == EXIT_UNAUTHORIZED
    assert cli_main(["integrate", str(reserved_proj), "--out", str(tmp_path / "r_res_ok"),
                     "--owner-authorization", "Owner reserved A3 release"]) == EXIT_OK


# ---------- output / provenance integrity ----------

@pytest.mark.parametrize("tamper", ["matrix", "extra", "input", "manifest_output"])
def test_verify_run_detects_tampering(fx, tmp_path, tamper):
    project = _project(fx, tmp_path, keep={"S1", "S2", "S3"})
    run = tmp_path / "run"
    assert cli_main(["integrate", str(project), "--out", str(run)]) == EXIT_OK
    if tamper == "matrix":
        p = run / "groups" / "G1" / "integrated_matrix.tsv"
        p.write_bytes(p.read_bytes().replace(b"1", b"2", 1))
    elif tamper == "extra":
        (run / "groups" / "G1" / "note.txt").write_text("x")
    elif tamper == "input":
        src = next(u for u in fx["uploads"] if u.study_id == "S1").matrix_path
        src.write_bytes(src.read_bytes() + b"\n")
    else:
        (run / "report.md").write_text("edited")
    assert cli_main(["verify-run", str(run)]) == EXIT_VERIFY_FAILED


# ---------- approved metadata decisions and claims files ----------

def _decision(tmp_path, fx, *, status="approved", bind_ok=True, tissue_map=None):
    up = next(u for u in fx["uploads"] if u.study_id == "S1")
    raw = tmp_path / "raw_meta.tsv"
    raw.write_text("!Sample_geo_accession\t!Sample_source_name_ch1\t!Sample_characteristics_ch1\n"
                   "GSM1\tnormal_skin\tgroup: NN\nGSM2\tPsoriasis_skin\tgroup: PP\n"
                   "GSM3\tblood\tgroup: NN\n", encoding="utf-8")
    dec = {"status": status, "decision_id": "T-meta", "approved_by": "test",
           "inputs": {"matrix_sha256": sha(up.matrix_path) if bind_ok else "0" * 64,
                      "metadata_sha256": sha(raw)},
           "sample_id_mapping": {"pairs": [{"matrix_id": "s1a", "metadata_id": "GSM1"},
                                           {"matrix_id": "s1b", "metadata_id": "GSM2"},
                                           {"matrix_id": "s1c", "metadata_id": "GSM3"}]},
           "metadata_projections": [
               {"target_field": "tissue", "source_column": "!Sample_source_name_ch1",
                "mode": "value_map",
                "value_map": tissue_map or {"normal_skin": "skin", "Psoriasis_skin": "skin"}},
               {"target_field": "condition", "source_column": "!Sample_characteristics_ch1",
                "mode": "value_map", "value_map": {"group: NN": "NN", "group: PP": "PP"}}]}
    path = tmp_path / "decisions.json"
    path.write_text(json.dumps(dec))
    return raw, path


def _with_decision(fx, tmp_path, raw, dec):
    def edit(doc):
        s1 = next(s for s in doc["studies"] if s["study_id"] == "S1")
        s1["metadata"] = {"path": str(raw), "sha256": sha(raw),
                          "sample_column": "!Sample_geo_accession",
                          "decisions": {"path": str(dec), "sha256": sha(dec)}}
    return _project(fx, tmp_path, keep={"S1", "S2"}, edit=edit)


def test_approved_metadata_decision_is_applied_without_inference(fx, tmp_path):
    raw, dec = _decision(tmp_path, fx)
    project = _with_decision(fx, tmp_path, raw, dec)
    assert cli_main(["integrate", str(project), "--out", str(tmp_path / "run")]) == EXIT_OK
    ledger = pd.read_csv(tmp_path / "run" / "groups" / "G1" / "sample_ledger.tsv", sep="\t",
                         keep_default_na=False)
    s1 = ledger[ledger.study == "S1"].set_index("sample")
    assert list(s1.index) == ["s1a", "s1b"]               # 'blood' is not in the value map
    runs = json.loads((tmp_path / "run" / "study_runs.json").read_text())
    excluded = [e for e in runs["S1"]["sample_ledger"] if e["status"] == "excluded"]
    assert [(e["sample"], e["reason"]) for e in excluded] == [("s1c", "tissue missing (M-03)")]
    pins = json.loads((tmp_path / "run" / "run_manifest.json").read_text())["input_pins"]
    assert pins[0]["metadata_decisions"]["decision_id"] == "T-meta"


@pytest.mark.parametrize("kw,match", [({"status": "draft"}, "not 'approved'"),
                                      ({"bind_ok": False}, "different input hashes")])
def test_unapproved_or_mis_bound_decision_is_refused(fx, tmp_path, capsys, kw, match):
    raw, dec = _decision(tmp_path, fx, **kw)
    project = _with_decision(fx, tmp_path, raw, dec)
    assert cli_main(["integrate", str(project), "--out", str(tmp_path / "run")]) == EXIT_INVALID
    assert match in capsys.readouterr().err


def test_claims_file_with_purpose_specific_keys(fx, tmp_path):
    cf = tmp_path / "claims.json"
    c = claims_to_json(claims(fx["approach_A"]))
    c["J02-P2:source_annotation"] = c.pop("source_annotation")   # P2-only key
    cf.write_text(json.dumps({"schema": "bionexus.j02_claims.v1", "claims": c}))

    def edit(doc):
        s1 = next(s for s in doc["studies"] if s["study_id"] == "S1")
        s1.pop("j02_claims")
        s1["j02_claims_file"] = {"path": str(cf), "sha256": sha(cf)}
    project = _project(fx, tmp_path, keep={"S1", "S2"}, edit=edit)
    # AMEND-V1-J02-0.3: P2-only key resolves J02-P2.source_annotation as PASS, while missing
    # non-triggered J02-P1.source_annotation emits LIMITATION (not PASS and not blocking).
    assert cli_main(["integrate", str(project), "--out", str(tmp_path / "run")]) == EXIT_OK
    comp = json.loads((tmp_path / "run" / "compatibility.json").read_text())[0]
    assert comp["state"] == "compatible_with_warnings"
    non_pass = {r["check_id"]: r["outcome"] for r in comp["records"] if r["outcome"] != "pass"}
    assert non_pass == {"J02-P1.source_annotation": "limitation"}          # P2 resolved, P1 emits limitation


# ---------- Stage 1 review fixes ----------

def test_f1_v01_uses_row_positions_for_na_rows(fx, tmp_path):
    up = next(u for u in fx["uploads"] if u.study_id == "S2")
    text = up.matrix_path.read_text().splitlines()
    dup = text[5].split("\t")
    dup[2] = "NA"                                             # same label, NA in a kept sample
    path = tmp_path / "S2_dup.tsv"
    path.write_text("\n".join(text + ["\t".join(dup)]) + "\n")
    s2 = prepare_spt_study(dataclasses.replace(up, matrix_path=path), fx["annotation"])
    s1 = prepare_spt_study(next(u for u in fx["uploads"] if u.study_id == "S1"), fx["annotation"])
    from bionexus.engine.integrate import integrate_group
    res = integrate_group({"studies": ["S1", "S2"], "group_id": "T"}, {"S1": s1, "S2": s2},
                          1.0, tmp_path / "g")
    assert res["validation_passed"]


def test_f7_quantifier_summary_rows_need_fact(fx, tmp_path):
    up = next(u for u in fx["uploads"] if u.study_id == "S2")
    path = tmp_path / "S2_summary.tsv"
    path.write_text(up.matrix_path.read_text() + "__no_feature\t5.5\t6.5\t7.5\t8.5\n")
    run = prepare_spt_study(dataclasses.replace(up, matrix_path=path), fx["annotation"])
    assert run.status == "excluded"
    assert [(e.rule_id, e.outcome) for e in run.exclusions if e.level == "study"] == [
        ("R-05", "need_fact")]


def test_f9_case_only_tissue_difference_asks_instead_of_blocking(fx, tmp_path):
    up = next(u for u in fx["uploads"] if u.study_id == "S1")
    meta = tmp_path / "S1_meta_case.tsv"
    meta.write_text(up.metadata_path.read_text().replace("\tskin\t", "\tSkin \t"))
    a = prepare_spt_study(dataclasses.replace(up, metadata_path=meta), fx["annotation"])
    b = prepare_spt_study(next(u for u in fx["uploads"] if u.study_id == "S2"), fx["annotation"])
    rec = next(r for r in assess_pair(a, b).records if r.check_id == "M-03.common_tissue")
    assert rec.outcome.value == "need_fact"


def test_f10_subgroups_found_when_full_clique_shares_no_tissue(fx, tmp_path):
    ups = {u.study_id: u for u in fx["uploads"]}
    def with_tissues(sid, tissues):
        up = ups[sid]
        meta = pd.read_csv(up.metadata_path, sep="\t", dtype=str, keep_default_na=False)
        meta["tissue"] = tissues[: len(meta)]
        path = tmp_path / f"{sid}_meta_t.tsv"
        meta.to_csv(path, sep="\t", index=False)
        return prepare_spt_study(dataclasses.replace(up, metadata_path=path), fx["annotation"])
    runs = {"S1": with_tissues("S1", ["skin", "skin", "liver"]),
            "S2": with_tissues("S2", ["skin", "skin", "blood"]),
            "S4": with_tissues("S4", ["liver", "blood", "blood"])}
    plan = plan_groups(runs, all_pairs(runs))
    assert sorted(tuple(g["studies"]) for g in plan["groups"]) == [
        ("S1", "S2"), ("S1", "S4"), ("S2", "S4")]
    assert plan["rejected_cliques"][0]["studies"] == ["S1", "S2", "S4"]


def test_f13_study_condition_structure_and_donor_limitation(fx, tmp_path):
    res = run_spt_project([u for u in fx["uploads"] if u.study_id in ("S6", "S7")],
                          fx["annotation"], tmp_path / "run")
    manifest = json.loads((tmp_path / "run" / "groups" / "G1" / "manifest.json").read_text())
    assert manifest["study_condition_structure"]["structure"] == "none"
    assert any(l.startswith("M-05") for l in manifest["limitations"])
