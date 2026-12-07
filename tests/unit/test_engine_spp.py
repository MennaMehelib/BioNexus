"""S4: SP-P (T-01 count proportions; R1/R2/R3 admission per D6; c_P per D4).

Acceptance (roadmap §H, S4): CPM/TMM/size-factor/UQ fixtures give identical SP-P output;
quantile-normalized and gene-specific-factor fixtures are refused; T-06 refusal holds.
"""

from __future__ import annotations

import dataclasses
import json

import numpy as np
import pytest

from bionexus.engine.compat import assess_pair
from bionexus.engine.model import StudyUpload
from bionexus.engine.run import run_space_project
from bionexus.engine.spp import prepare_spp_study
from bionexus.engine.spt import prepare_spt_study
from bionexus.engine.synthetic import claims as synthetic_claims, gene_id, write_annotation
from bionexus.records import Outcome
from bionexus.rules import RuleRegistry, RuleStatus

GENES = list(range(1, 31))
SAMPLES = ["s1", "s2", "s3", "s4"]


def _counts(seed: int = 7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    c = rng.integers(2, 4000, size=(len(GENES), len(SAMPLES))).astype(np.float64)
    c[0, :] = 1.0            # smallest non-zero count is 1 in every sample (lattice anchor)
    c[1, :2] = 0.0
    return c


def _write(path, values, labels=None, samples=SAMPLES):
    labels = labels or [gene_id(g) for g in GENES]
    lines = ["gene_id\t" + "\t".join(samples)]
    for lab, row in zip(labels, values):
        lines.append(lab + "\t" + "\t".join(repr(float(v)) if v != int(v) or abs(v) > 1e15
                                            else str(int(v)) for v in row))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path


def _meta(path, samples=SAMPLES, tissue="skin"):
    rows = ["sample_id\ttissue\tcondition"] + [f"{s}\t{tissue}\t{'a' if i % 2 else 'b'}"
                                               for i, s in enumerate(samples)]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8", newline="\n")
    return path


@pytest.fixture()
def env(tmp_path):
    ann = write_annotation(tmp_path)
    meta = _meta(tmp_path / "meta.tsv")

    def upload(sid, values, rep, **kw):
        path = _write(tmp_path / f"{sid}.tsv", values, kw.pop("labels", None))
        base = dict(study_id=sid, matrix_path=path, declared_representation=rep,
                    representation_citation=f"fixture: {rep} documented", id_namespace="ensembl_gene",
                    metadata_path=meta,
                    j02_claims=synthetic_claims("length-normalized gene-level quantification (tool A)"))
        base.update(kw)
        return StudyUpload(**base)
    return ann, upload, tmp_path


def _cpm(c):
    return c / c.sum(axis=0) * 1e6


def test_t01_counts_exact_cpm_and_space(env):
    ann, upload, _ = env
    c = _counts()
    run = prepare_spp_study(upload("C1", c, "counts"), ann)
    assert run.status == "admitted" and run.space == "SP-P" and run.representation_class == "R1"
    got = run.linear_tpm.loc[[gene_id(g) for g in GENES], SAMPLES].to_numpy()
    assert np.array_equal(got, c / c.sum(axis=0) * 1e6)     # identical float operations
    assert any(r.check_id == "T-01.closure" and r.outcome is Outcome.PASS for r in run.records)
    assert [e["sample"] for e in run.closure] == SAMPLES
    assert all(e["action"].startswith("T-01") for e in run.closure)


@pytest.mark.parametrize("method", ["CPM", "TMM", "DESeq2", "UQ"])
def test_per_sample_scaled_r3_inputs_give_identical_sp_p_output(env, method):
    """T-01 P test: any per-sample scaling of the same counts gives the same CPM."""
    ann, upload, _ = env
    c = _counts()
    lib = c.sum(axis=0)
    scale = {"CPM": 1e6 / lib,
             "TMM": 1e6 / (lib * np.array([0.91, 1.07, 1.13, 0.94])),
             "DESeq2": 1.0 / np.array([0.83, 1.21, 0.97, 1.05]),
             "UQ": 1e6 / np.percentile(c, 75, axis=0)}[method]
    r3 = prepare_spp_study(upload(f"R3{method}", c * scale, method), ann)
    r1 = prepare_spp_study(upload("C1", c, "counts"), ann)
    assert r3.status == "admitted" and r3.representation_class == "R3"
    np.testing.assert_allclose(r3.linear_tpm.to_numpy(), r1.linear_tpm.to_numpy(),
                               rtol=1e-12, atol=0)
    lat = next(r for r in r3.records if r.check_id == "T-01.r3_lattice")
    assert all(ev["informative"] and ev["fraction"] == 1.0 for ev in lat.evidence["lattice"].values())
    assert any("composition correction is not carried over (D6)" in x for x in r3.limitations)


def test_r2_fractional_counts_never_rounded(env):
    ann, upload, _ = env
    c = _counts() + np.linspace(0.125, 0.875, len(GENES))[:, None]
    run = prepare_spp_study(upload("E1", c, "estimated_counts"), ann)
    assert run.status == "admitted" and run.representation_class == "R2"
    got = run.linear_tpm.loc[[gene_id(g) for g in GENES], SAMPLES].to_numpy()
    assert np.array_equal(got, c / c.sum(axis=0) * 1e6)
    assert not np.array_equal(got, _cpm(np.round(c)))
    lin = next(r for r in run.records if r.check_id == "T-07.linear")
    assert lin.evidence["non_integer_values"] > 0 and "kept as uploaded" in lin.decision_basis


def test_fractional_values_declared_as_counts_need_fact(env):
    ann, upload, _ = env
    run = prepare_spp_study(upload("C1", _counts() + 0.5, "counts"), ann)
    assert run.status == "excluded"
    ex = next(e for e in run.exclusions if e.level == "study")
    assert (ex.rule_id, ex.outcome) == ("T-07", Outcome.NEED_FACT.value)
    assert "estimated_counts" in ex.unlock


@pytest.mark.parametrize("rep,rule", [("quantile", "T-07"), ("gene_specific", "T-07"),
                                      ("RUV", "T-07"), ("ComBat", "T-07"), ("VST", "T-07"),
                                      ("normalized", "T-07"), ("TPM", "T-01"), ("FPKM", "T-01")])
def test_refused_representations(env, rep, rule):
    ann, upload, _ = env
    run = prepare_spp_study(upload("Q1", _cpm(_counts()), rep), ann)
    assert run.status == "excluded"
    ex = next(e for e in run.exclusions if e.level == "study")
    assert ex.rule_id == rule and ex.outcome == Outcome.NOT_ASSESSABLE.value


def test_quantile_normalized_fixture_refused_even_if_declared_cpm(env):
    """A quantile-normalized matrix declared as CPM contradicts the lattice → NEED_FACT."""
    ann, upload, _ = env
    c = _counts()
    target = np.sort(_cpm(c), axis=0).mean(axis=1)
    q = np.empty_like(c)
    for j in range(c.shape[1]):
        q[np.argsort(c[:, j], kind="stable"), j] = target
    run = prepare_spp_study(upload("Q1", q, "CPM"), ann)
    assert run.status == "excluded"
    ex = next(e for e in run.exclusions if e.level == "study")
    assert (ex.rule_id, ex.outcome) == ("T-01", Outcome.NEED_FACT.value)


def test_gene_specific_factor_fixture_refused_by_lattice(env):
    ann, upload, _ = env
    c = _counts()
    g = np.linspace(0.7, 1.4, len(GENES))[:, None]
    run = prepare_spp_study(upload("G1", _cpm(c) * g, "TMM"), ann)
    assert run.status == "excluded"
    ex = next(e for e in run.exclusions if e.level == "study")
    assert (ex.rule_id, ex.outcome) == ("T-01", Outcome.NEED_FACT.value)


def test_negative_values_blocked_and_zero_sum_sample_excluded(env):
    ann, upload, _ = env
    c = _counts()
    neg = c.copy()
    neg[3, 1] = -1
    assert prepare_spp_study(upload("N1", neg, "counts"), ann).exclusions[0].outcome == "blocked"
    z = c.copy()
    z[:, 2] = 0
    run = prepare_spp_study(upload("Z1", z, "counts"), ann)
    assert run.status == "admitted" and "s3" not in run.samples
    assert any(e.item == "s3" and e.rule_id == "T-01" for e in run.exclusions)


def test_missing_citation_refused(env):
    ann, upload, _ = env
    run = prepare_spp_study(upload("C1", _counts(), "counts", representation_citation=" "), ann)
    assert run.status == "excluded" and run.exclusions[0].rule_id == "R-02"


def _collision_labels():
    labels = [gene_id(g) for g in GENES]
    labels[5] = gene_id(5) + ".2"          # rows 5 and 6 both map to gene 5 (versioned)
    labels[4] = gene_id(5) + ".1"
    return labels


@pytest.mark.parametrize("rep,ra,step", [("estimated_counts", "fractional", 3),
                                         ("counts", "exclusive", 3),
                                         ("estimated_counts", "unknown", 4),
                                         ("CPM", "fractional", 4)])
def test_n03_ladder_in_sp_p(env, rep, ra, step):
    ann, upload, _ = env
    c = _counts()
    vals = c if rep != "CPM" else _cpm(c)
    up = upload("M1", vals, rep, labels=_collision_labels(), read_assignment=ra,
                read_assignment_citation="fixture: documented assignment")
    run = prepare_spp_study(up, ann)
    assert run.status == "admitted"
    d = next(d for d in run.n03_decisions if d["gene"] == gene_id(5))
    assert d["step"] == step
    if step == 3:
        np.testing.assert_allclose(run.linear_tpm.loc[gene_id(5)].to_numpy(),
                                   (_cpm(c)[4] + _cpm(c)[5]), rtol=1e-12)
        assert "CPM" in d["action"]
    else:
        assert gene_id(5) not in run.genes
        if rep == "CPM":
            assert "not additive" in d["action"]


def test_project_mixed_r1_r2_integrates_with_v01_and_sp_p_manifest(env):
    ann, upload, root = env
    c = _counts()
    a = upload("A", c, "counts")
    b = upload("B", _counts(9) + 0.25, "estimated_counts")
    res = run_space_project([a, b], ann, root / "out", space="SP-P", offset=1.0)
    assert res["summary"]["space"] == "SP-P" and res["summary"]["offset_c_P"] == 1.0
    assert len(res["groups"]) == 1 and res["groups"][0]["validation_passed"]
    gdir = root / "out" / "groups" / res["groups"][0]["group_id"]
    man = json.loads((gdir / "manifest.json").read_text(encoding="utf-8"))
    assert man["space"] == "SP-P" and man["value"] == "log2(CPM + c_P)" and man["offset_c_P"] == 1.0
    assert "offset_c_T" not in man and man["rules"]["T-01"] == "0.1"
    assert any("not carried over (D6)" in x for x in man["limitations"])
    report = (root / "out" / "report.md").read_text(encoding="utf-8")
    assert "SP-P = log2(CPM + c_P), c_P = 1.0" in report and "SP-T" not in report
    j01 = next(r for pa in res["pairs"].values() for r in pa.records
               if r.check_id == "J-01.annotation_and_space")
    assert j01.evidence["space"] == "SP-P" and j01.outcome is Outcome.PASS


def test_all_r1_group_belongs_to_sp_c_and_is_not_integrated(env):
    ann, upload, root = env
    a = upload("A", _counts(), "counts")
    b = upload("B", _counts(9), "counts")
    res = run_space_project([a, b], ann, root / "out", space="SP-P")
    assert res["groups"] == []
    assert res["failed_groups"] and "SP-C" in res["failed_groups"][0]["reason"]
    assert res["summary"]["planned_groups"] == []


def test_j01_space_mismatch_not_assessable(env, tmp_path):
    ann, upload, _ = env
    p = prepare_spp_study(upload("P", _counts(), "counts"), ann)
    tpm = _cpm(_counts(3))                               # non-integer, closes to 1e6
    t = prepare_spt_study(upload("T", tpm, "TPM"), ann)
    assert p.status == t.status == "admitted"
    rec = next(r for r in assess_pair(p, t).records if r.check_id == "J-01.annotation_and_space")
    assert rec.outcome is Outcome.NOT_ASSESSABLE and rec.evidence["space"] is None


def test_t06_refusal_holds():
    reg = RuleRegistry()
    assert reg.status("T-06") is RuleStatus.REJECTED
    with pytest.raises(ValueError):
        RuleRegistry(enabled_for_test={"T-06"})


def test_sp_t_still_refuses_counts(env):
    ann, upload, _ = env
    run = prepare_spt_study(upload("C1", _counts(), "counts"), ann)
    assert run.status == "excluded" and run.space == "SP-T"
