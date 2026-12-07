"""Stage S1: general multi-study SP-T engine (approved design 2026-12-06)."""

from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from bionexus.engine import (PinnedAnnotation, StudyUpload, assess_pair, integrate_group,
                             prepare_spt_study, run_spt_project)
from bionexus.engine.integrate import GroupError, build_group
from bionexus.engine.parse import read_matrix
from bionexus.engine.synthetic import build_fixture, gene_id, model, true_tpm
from bionexus.records import State

REL = 1e-12


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    root = tmp_path_factory.mktemp("s1")
    fx = build_fixture(root / "inputs")
    res = run_spt_project(fx["uploads"], fx["annotation"], root / "out")
    return fx, res, root / "out"


def _upload(fx, sid):
    return next(u for u in fx["uploads"] if u.study_id == sid)


# ---------- positive: exactness against the known model ----------

def test_fpkm_t02_equals_true_tpm_over_own_universe(project):
    fx, res, _ = project
    lengths, counts = model()
    run = res["runs"]["S2"]
    genes = [g for g in range(1, 39) if g != 2]          # gene 2 has NA -> excluded (R-06)
    expected = true_tpm(counts[:, 0:3], lengths, genes)  # s2d has no metadata
    got = run.linear_tpm.loc[[gene_id(g) for g in genes], ["s2a", "s2b", "s2c"]].to_numpy()
    np.testing.assert_allclose(got, expected, rtol=REL, atol=0)


def test_filtered_tpm_is_reclosed_exactly_with_q_limitation(project):
    fx, res, _ = project
    lengths, counts = model()
    run = res["runs"]["S3"]
    genes = list(range(3, 35))
    cols = {"s3a": 1, "s3b": 2, "s3c": 3, "s3e": 5}
    expected = true_tpm(counts[:, [cols[c] for c in run.samples]], lengths, genes)
    got = run.linear_tpm.loc[[gene_id(g) for g in genes], run.samples].to_numpy()
    np.testing.assert_allclose(got, expected, rtol=REL, atol=0)
    assert all(c["action"].startswith("re-closed") and c["factor"] > 1 for c in run.closure)
    assert any("retained fraction" in lim for lim in run.limitations)


def test_complete_tpm_is_unchanged(project):
    fx, res, _ = project
    run = res["runs"]["S1"]
    parsed = read_matrix(_upload(fx, "S1").matrix_path)
    assert all(c["factor"] == 1.0 for c in run.closure)
    src = pd.DataFrame(parsed.values, index=[l.split(".")[0] for l in parsed.row_labels],
                       columns=parsed.sample_ids)
    assert np.array_equal(run.linear_tpm.loc[src.index, src.columns].to_numpy(), src.to_numpy())


def test_n03_ladder_steps_1_2_3_are_exact(project):
    fx, res, _ = project
    run = res["runs"]["S4"]
    steps = {d["gene"]: d["step"] for d in run.n03_decisions}
    assert steps == {gene_id(7): 1, gene_id(8): 2, gene_id(9): 3}
    parsed = read_matrix(_upload(fx, "S4").matrix_path)
    raw = pd.DataFrame(parsed.values, index=parsed.row_labels, columns=parsed.sample_ids)
    tpm = raw / raw.sum(axis=0) * 1e6
    np.testing.assert_allclose(run.linear_tpm.loc[gene_id(9)], tpm.loc["GENE9"] + tpm.loc["ALIAS9"],
                               rtol=REL)
    np.testing.assert_allclose(run.linear_tpm.loc[gene_id(7)], tpm.loc["GENE7"], rtol=REL)
    np.testing.assert_allclose(run.linear_tpm.loc[gene_id(8)], tpm.loc["GENE8"], rtol=REL)


def test_n03_step4_excludes_gene_for_that_study_only_and_asks_once(project):
    fx, res, _ = project
    s5 = res["runs"]["S5"]
    assert gene_id(10) not in s5.genes and gene_id(10) in res["runs"]["S1"].genes
    asked = [q for q in s5.questions if q["rule_id"] == "N-03"]
    assert len(asked) == 1 and asked[0]["genes_unlocked"] == 1


def test_primary_and_additional_groups_and_matrix_values(project):
    fx, res, out = project
    groups = {g["group_id"]: g for g in res["groups"]}
    assert groups["G1"]["studies"] == ["S1", "S2", "S3", "S4", "S5"]
    assert groups["G1"]["role"] == "primary" and groups["G1"]["integrated_samples"] == 15
    assert groups["G1"]["shared_genes"] == 31
    assert groups["G2"]["studies"] == ["S6", "S7"] and groups["G2"]["integrated_samples"] == 8
    parsed = read_matrix(out / "groups" / "G1" / "integrated_matrix.tsv")
    m = pd.DataFrame(parsed.values, index=parsed.row_labels, columns=parsed.sample_ids)
    s2 = res["runs"]["S2"].linear_tpm
    assert np.array_equal(m.loc[:, "S2:s2a"].to_numpy(),
                          np.log2(s2.loc[m.index, "s2a"].to_numpy() + 1.0))
    assert gene_id(10) not in m.index and gene_id(2) not in m.index
    assert "S3:s3c" not in m.columns            # liver sample: not in the common tissue
    val = json.loads((out / "groups" / "G1" / "validation.json").read_text())
    assert val["passed"] and val["checks"]["exact_recomputation_from_sources"]
    assert val["checks"]["written_file_round_trip_exact"]


def test_every_sample_and_source_row_is_accounted_once(project):
    fx, res, _ = project
    for sid in ("S1", "S2", "S3", "S4", "S5"):
        run = res["runs"][sid]
        parsed = read_matrix(_upload(fx, sid).matrix_path)
        assert sorted(e["sample"] for e in run.sample_ledger) == sorted(parsed.sample_ids)
        gene_excl = [e for e in run.exclusions if e.level == "gene"]
        na = sum(1 for e in gene_excl if e.rule_id == "R-06")
        unmapped_labels = {e.item for e in gene_excl if e.rule_id in ("N-01", "N-02")}
        unmapped_rows = sum(1 for l in parsed.row_labels if l in unmapped_labels)
        assert na + unmapped_rows + run.mapped_row_count == len(parsed.row_labels)
        step4 = sum(1 for d in run.n03_decisions if d["step"] == 4)
        merged = sum(len(d["source_rows"]) - 1 for d in run.n03_decisions if d["step"] != 4)
        step4_rows = sum(len(d["source_rows"]) for d in run.n03_decisions if d["step"] == 4)
        assert len(run.genes) == run.mapped_row_count - merged - step4_rows
        assert step4 == sum(1 for e in gene_excl if e.rule_id == "N-03")


def test_sample_subsetting_does_not_change_kept_values(project, tmp_path):
    fx, res, _ = project
    up = _upload(fx, "S3")
    meta = pd.read_csv(up.metadata_path, sep="\t", dtype=str, keep_default_na=False)
    smaller = tmp_path / "S3_meta_subset.tsv"
    meta[meta.sample_id != "s3b"].to_csv(smaller, sep="\t", index=False)
    run = prepare_spt_study(dataclasses.replace(up, metadata_path=smaller), fx["annotation"])
    full = res["runs"]["S3"].linear_tpm
    assert np.array_equal(run.linear_tpm.to_numpy(), full[run.samples].to_numpy())


def test_run_is_deterministic(project, tmp_path):
    fx, res, out = project
    again = run_spt_project(fx["uploads"], fx["annotation"], tmp_path / "again")
    assert [g["matrix_sha256"] for g in again["groups"]] == [g["matrix_sha256"] for g in res["groups"]]


def test_missing_condition_is_kept_with_need_fact(project):
    _, res, _ = project
    run = res["runs"]["S3"]
    assert "s3b" in run.samples
    assert any(r.check_id == "M-03.condition" and r.outcome.value == "need_fact" for r in run.records)


# ---------- negative fixtures: invalid routes are blocked at the right gate ----------

@pytest.mark.parametrize("sid,rule,outcome", [
    ("X1", "T-07", "not_assessable"),   # counts are not SP-T
    ("X2", "T-07", "blocked"),          # negatives in a linear file
    ("X3", "R-05", "need_fact"),        # TPM sum > 1e6
    ("X4", "T-07", "blocked"),          # integer values declared FPKM
])
def test_negative_studies_are_refused(project, sid, rule, outcome):
    _, res, _ = project
    run = res["runs"][sid]
    assert run.status == "excluded" and run.linear_tpm is None
    study_excl = [e for e in run.exclusions if e.level == "study"]
    assert [(e.rule_id, e.outcome) for e in study_excl] == [(rule, outcome)]
    assert all(sid not in g["studies"] for g in res["groups"])


def test_j02_difference_without_evidence_closes_the_gate(project):
    _, res, _ = project
    pa = res["pairs"][frozenset(("S1", "S6"))]
    assert pa.state is State.REQUIRES_MANUAL_REVIEW and not pa.passes_gate
    open_ids = [r.check_id for r in pa.records if r.outcome.value != "pass"]
    assert open_ids == ["J02-P1.quantification_approach"]
    q = next(q for q in res["questions"] if q["level"] == "pair")
    assert q["samples_unlocked"] == 8 and q["rank"] == 1


def test_different_annotation_is_not_integrated(project, tmp_path):
    fx, res, _ = project
    other = tmp_path / "ann2.tsv"
    other.write_bytes(fx["annotation"].path.read_bytes() + b"\n")
    ann2 = PinnedAnnotation(other, "synthetic-r2", hashlib.sha256(other.read_bytes()).hexdigest())
    a = prepare_spt_study(_upload(fx, "S1"), fx["annotation"])
    b = prepare_spt_study(_upload(fx, "S2"), ann2)
    pa = assess_pair(a, b)
    assert not pa.passes_gate
    assert any(r.check_id == "J-01.annotation_and_space" and r.outcome.value == "not_assessable"
               for r in pa.records)
    with pytest.raises(GroupError, match="annotations"):
        build_group(["S1", "S2"], {"S1": a, "S2": b}, 1.0)


@pytest.mark.parametrize("offset", [0, -1.0, float("nan"), True])
def test_invalid_offset_refused(project, offset):
    _, res, _ = project
    with pytest.raises(ValueError, match="offset"):
        build_group(["S1", "S2"], res["runs"], offset)


def test_v01_detects_source_change_after_preparation(project, tmp_path):
    fx, _, _ = project
    src = _upload(fx, "S1").matrix_path
    copy = tmp_path / "S1_copy.tsv"
    copy.write_bytes(src.read_bytes())
    up = dataclasses.replace(_upload(fx, "S1"), matrix_path=copy)
    runs = {"S1": prepare_spt_study(up, fx["annotation"]),
            "S2": prepare_spt_study(_upload(fx, "S2"), fx["annotation"])}
    copy.write_bytes(src.read_bytes().replace(b"s1a", b"s1a", 1) + b"\n")
    with pytest.raises(AssertionError, match="changed"):
        integrate_group({"studies": ["S1", "S2"], "group_id": "T"}, runs, 1.0, tmp_path / "g")


def test_r5_without_quantifier_or_citation_needs_fact(project):
    fx, _, _ = project
    up = _upload(fx, "S2")
    r1 = prepare_spt_study(dataclasses.replace(up, quantifier_family=None), fx["annotation"])
    r2 = prepare_spt_study(dataclasses.replace(up, representation_citation=" "), fx["annotation"])
    assert [(e.rule_id, e.outcome) for e in r1.exclusions] == [("T-02", "need_fact")]
    assert [(e.rule_id, e.outcome) for e in r2.exclusions] == [("R-02", "need_fact")]


def test_overlap_assignment_never_sums(project):
    fx, _, _ = project
    up = dataclasses.replace(_upload(fx, "S4"), read_assignment="overlap",
                             read_assignment_citation="synthetic: overlap counting")
    run = prepare_spt_study(up, fx["annotation"])
    assert {d["gene"]: d["step"] for d in run.n03_decisions}[gene_id(9)] == 4
    assert gene_id(9) not in run.genes


def test_ragged_or_non_numeric_matrix_is_blocked(project, tmp_path):
    fx, _, _ = project
    bad = tmp_path / "bad.tsv"
    bad.write_text("gene_id\ta\tb\nENSG00000000001\t1.5\n", encoding="utf-8")
    run = prepare_spt_study(dataclasses.replace(_upload(fx, "S1"), matrix_path=bad),
                            fx["annotation"])
    assert [(e.rule_id, e.outcome) for e in run.exclusions] == [("G-02", "blocked")]
    bad.write_text("gene_id\ta\nENSG00000000001\tabc\n", encoding="utf-8")
    run = prepare_spt_study(dataclasses.replace(_upload(fx, "S1"), matrix_path=bad),
                            fx["annotation"])
    assert [(e.rule_id, e.outcome) for e in run.exclusions] == [("G-02", "blocked")]


def test_no_metadata_excludes_samples_not_study_silently(project):
    fx, _, _ = project
    run = prepare_spt_study(dataclasses.replace(_upload(fx, "S1"), metadata_path=None),
                            fx["annotation"])
    assert run.status == "excluded"
    assert sum(1 for e in run.exclusions if e.level == "sample") == 3
