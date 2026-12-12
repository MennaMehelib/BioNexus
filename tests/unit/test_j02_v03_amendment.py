"""Unit tests for AMEND-V1-J02-0.3 (Package 1: J-02 v0.3, J-01 Q reconciliation,
T-02 / filtered-TPM boundaries, SP-C/SP-P/SP-T estimands, M-03 heterogeneity, R-05).
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from bionexus.engine.compat import assess_pair
from bionexus.engine.model import PinnedAnnotation, StudyUpload
from bionexus.engine.spc import prepare_spc_study
from bionexus.engine.spp import prepare_spp_study
from bionexus.engine.spt import prepare_spt_study
from bionexus.engine.synthetic import build_fixture, claims, gene_id
from bionexus.j02 import ComponentClaim
from bionexus.records import Outcome, State


def _partial_claims(base_claims: dict[str, ComponentClaim], drop: tuple[str, ...]) -> dict[str, ComponentClaim]:
    return {k: v for k, v in base_claims.items() if k not in drop}


def _uniform_pair_studies(tmp_path: Path, *, rep: str = "TPM", claims_map=None, **upload_kw):
    fx = build_fixture(tmp_path / "inputs")
    ups = {u.study_id: u for u in fx["uploads"]}
    s6 = ups["S6"]
    s7 = ups["S7"]
    if rep == "FPKM":
        m1 = s6.matrix_path
        m2 = s7.matrix_path
        # Build matching FPKM files using S6/S7 sample columns (decimal non-1e6 sums -> FPKM)
        for src, dst, tag in ((s6, tmp_path / "f1.tsv", "f1"), (s7, tmp_path / "f2.tsv", "f2")):
            df = pd.read_csv(src.matrix_path, sep="\t")
            for c in df.columns[1:]:
                df[c] = df[c] * 0.5
            df.to_csv(dst, sep="\t", index=False, float_format="%.6f")
        s6 = dataclasses.replace(
            s6, study_id="F1", matrix_path=tmp_path / "f1.tsv", declared_representation="FPKM",
            quantifier_family="salmon", universe_citation="synthetic universe",
        )
        s7 = dataclasses.replace(
            s7, study_id="F2", matrix_path=tmp_path / "f2.tsv", declared_representation="FPKM",
            quantifier_family="salmon", universe_citation="synthetic universe",
        )
    if claims_map is not None:
        s6 = dataclasses.replace(s6, j02_claims=claims_map)
        s7 = dataclasses.replace(s7, j02_claims=claims_map)
    if upload_kw:
        s6 = dataclasses.replace(s6, **{k: v for k, v in upload_kw.items() if k in {f.name for f in dataclasses.fields(StudyUpload)}})
        s7 = dataclasses.replace(s7, **{k: v for k, v in upload_kw.items() if k in {f.name for f in dataclasses.fields(StudyUpload)}})
    return fx["annotation"], s6, s7


def test_missing_supporting_or_optional_evidence_never_pass_and_keeps_q_separate(tmp_path):
    ann, s6, s7 = _uniform_pair_studies(tmp_path)
    partial = _partial_claims(s6.j02_claims, ("strandedness", "relevant_software_settings", "quantifier_software_identity_version"))
    r1 = prepare_spt_study(dataclasses.replace(s6, j02_claims=partial), ann)
    r2 = prepare_spt_study(dataclasses.replace(s7, j02_claims=partial), ann)

    pa = assess_pair(r1, r2)
    assert pa.state is State.COMPATIBLE_WITH_WARNINGS
    assert pa.passes_gate is True
    by_id = {r.check_id: r for r in pa.records}
    for comp in ("strandedness", "relevant_software_settings", "quantifier_software_identity_version"):
        rec = by_id[f"J02-P1.{comp}"]
        assert rec.outcome is Outcome.LIMITATION
        assert rec.evidence["limitation_kind"] == "documentation_gap"
        assert rec.evidence["evidence_status"] == "unavailable"
        assert rec.evidence["plausible_quantitative_impact"] is False

    # Owner Decision 1: incomplete documentation with no observed quantitative difference -> uncontradicted_partial_evidence
    assert pa.j01_grades["Q"] == "uncontradicted_partial_evidence"
    assert pa.j01_grades["evidence"]["Q"]["evidence_completeness"] == "partial"
    assert sorted(pa.j01_grades["evidence"]["Q"]["unavailable_components"]) == [
        "quantifier_software_identity_version",
        "relevant_software_settings",
        "strandedness",
    ]


def test_t02_same_class_conversion_alone_does_not_downgrade_q(tmp_path):
    ann, f1, f2 = _uniform_pair_studies(tmp_path, rep="FPKM")
    r1 = prepare_spt_study(f1, ann)
    r2 = prepare_spt_study(f2, ann)
    pa = assess_pair(r1, r2)

    assert pa.state is State.COMPATIBLE
    assert pa.j01_grades["T"] == "conditional"
    assert pa.j01_grades["evidence"]["Q"]["t02_conversion_applied"] is True
    # Owner Decision 2: T-02 alone on uniform same-class FPKM without observed difference keeps Q='high'
    assert pa.j01_grades["Q"] == "high"
    assert pa.j01_grades["evidence"]["Q"]["evidence_completeness"] == "complete"


def test_filtered_tpm_below_1e6_preserved_verbatim_without_silent_reclosure(tmp_path):
    fx = build_fixture(tmp_path / "inputs")
    s1 = next(u for u in fx["uploads"] if u.study_id == "S1")
    df = pd.read_csv(s1.matrix_path, sep="\t")
    # Restrict to 15 genes (sum < 1e6 due to legitimate gene filtering)
    sub = df.iloc[:15].copy()
    sub_path = tmp_path / "s1_filtered.tsv"
    sub.to_csv(sub_path, sep="\t", index=False)

    up = dataclasses.replace(s1, matrix_path=sub_path, filtered_tpm_universe=True)
    run = prepare_spt_study(up, fx["annotation"])
    assert run.status == "admitted"
    for entry in run.closure:
        assert entry["factor"] == 1.0
        assert "preserved without re-closure" in entry["action"]
    assert not any("re-closed" in lim for lim in run.limitations)
    canonical_ids = [g.split(".")[0] for g in sub["gene_id"]]
    got = run.linear_tpm.loc[canonical_ids].to_numpy()
    np.testing.assert_allclose(got, sub.iloc[:, 1:].to_numpy(), rtol=0.0, atol=1e-12)


def test_m03_cell_line_heterogeneity_records_l5_without_downgrading_q(tmp_path):
    ann, s6, s7 = _uniform_pair_studies(tmp_path)
    r1 = prepare_spt_study(dataclasses.replace(s6, biological_model_type="cell_line", cell_line_or_model="H1975"), ann)
    r2 = prepare_spt_study(dataclasses.replace(s7, biological_model_type="cell_line", cell_line_or_model="H2009"), ann)

    pa = assess_pair(r1, r2)
    assert pa.state is State.COMPATIBLE_WITH_WARNINGS
    assert pa.passes_gate is True
    # Owner Decision 3: L5 recorded & disclaimer present, Q not automatically downgraded without observed quant diff
    assert pa.j01_grades["Q"] == "high"
    assert any(it["code"] == "L5" and "H1975 vs H2009" in it["reason"] for it in pa.j03_limitations["items"])
    assert any("does not imply biological equivalence" in it["reason"] for it in pa.j03_limitations["items"])

    # Primary tissue vs cell line/organoid escalates to NEED_DECISION (requires_manual_review)
    r_prim = prepare_spt_study(dataclasses.replace(s6, biological_model_type="primary_tissue"), ann)
    pa_mix = assess_pair(r_prim, r2)
    assert pa_mix.state is State.REQUIRES_MANUAL_REVIEW
    assert pa_mix.passes_gate is False
    by_id = {r.check_id: r for r in pa_mix.records}
    assert by_id["M-03.biological_model"].outcome is Outcome.NEED_DECISION


def test_spc_three_way_counting_semantics_and_spp_separation(tmp_path):
    fx = build_fixture(tmp_path / "inputs")
    ann = fx["annotation"]
    m1 = tmp_path / "c1.tsv"
    m2 = tmp_path / "c2.tsv"
    m3 = tmp_path / "ec2.tsv"
    g1, g2 = gene_id(1), gene_id(2)
    m1.write_text(f"gene_id\ta1\ta2\n{g1}\t100\t200\n{g2}\t300\t400\n", encoding="utf-8")
    m2.write_text(f"gene_id\tb1\tb2\n{g1}\t150\t250\n{g2}\t350\t450\n", encoding="utf-8")
    m3.write_text(f"gene_id\tb1\tb2\n{g1}\t150.5\t250.5\n{g2}\t350.5\t450.5\n", encoding="utf-8")
    md1 = tmp_path / "md1.tsv"
    md2 = tmp_path / "md2.tsv"
    md1.write_text("sample_id\ttissue\tcondition\na1\tlung\tWT\na2\tlung\tKD\n", encoding="utf-8")
    md2.write_text("sample_id\ttissue\tcondition\nb1\tlung\tWT\nb2\tlung\tKD\n", encoding="utf-8")

    partial_c = _partial_claims(claims("length-normalized gene-level quantification (tool A)"),
                                ("read_fragment_assignment_method", "ambiguous_multimapping_handling"))

    # Case 1: SP-C E1+E1 unavailable overlap/multimapping, no conflict -> LIMITATION (documentation_gap)
    u1 = StudyUpload("C1", m1, "counts", "raw", "ensembl_gene", md1, quantifier_family="featurecounts", j02_claims=partial_c)
    u2 = StudyUpload("C2", m2, "counts", "raw", "ensembl_gene", md2, quantifier_family="featurecounts", j02_claims=partial_c)
    pa_lim = assess_pair(prepare_spc_study(u1, ann), prepare_spc_study(u2, ann))
    assert pa_lim.state is State.COMPATIBLE_WITH_WARNINGS
    assert pa_lim.j01_grades["Q"] == "uncontradicted_partial_evidence"

    # Case 2: Plausible unresolved counting conflict -> NEED_FACT (even with matching quantifier_family='featurecounts')
    u1_frag = dataclasses.replace(u1, counting_semantics={"counting_unit": "fragments"})
    pa_fact = assess_pair(prepare_spc_study(u1_frag, ann), prepare_spc_study(u2, ann))
    assert pa_fact.state is State.REQUIRES_MANUAL_REVIEW
    by_id_f = {r.check_id: r for r in pa_fact.records}
    assert by_id_f["J02-P1.read_fragment_assignment_method"].outcome is Outcome.NEED_FACT

    # Case 3: Known material difference (reads vs fragments) -> NEED_DECISION
    u2_reads = dataclasses.replace(u2, counting_semantics={"counting_unit": "reads"})
    pa_dec = assess_pair(prepare_spc_study(u1_frag, ann), prepare_spc_study(u2_reads, ann))
    assert pa_dec.state is State.REQUIRES_MANUAL_REVIEW
    by_id_d = {r.check_id: r for r in pa_dec.records}
    assert by_id_d["J02-P1.read_fragment_assignment_method"].outcome is Outcome.NEED_DECISION

    # Case 4: E1 + E2 allowed in SP-P (does NOT imply SP-C equivalence) while refused/gated in SP-C
    full_c = claims("length-normalized gene-level quantification (tool A)")
    u1_spp = StudyUpload("P1", m1, "counts", "raw", "ensembl_gene", md1, estimand_class="E1", j02_claims=full_c)
    u2_spp = StudyUpload("P2", m3, "estimated_counts", "salmon", "ensembl_gene", md2, estimand_class="E2", j02_claims=full_c)
    pa_spp = assess_pair(prepare_spp_study(u1_spp, ann), prepare_spp_study(u2_spp, ann))
    assert pa_spp.state is State.COMPATIBLE_WITH_WARNINGS
    rec_mix = next(r for r in pa_spp.records if r.check_id == "J-02.SP-P.estimand_mixing")
    assert rec_mix.evidence["implies_spc_compatibility"] is False

    u2_spc_e2 = StudyUpload("P2", m2, "counts", "rounded_salmon", "ensembl_gene", md2, estimand_class="E2", j02_claims=full_c)
    pa_spc_mix = assess_pair(prepare_spc_study(u1_spp, ann), prepare_spc_study(u2_spc_e2, ann))
    assert pa_spc_mix.state is State.REQUIRES_MANUAL_REVIEW
    assert {r.check_id: r.outcome for r in pa_spc_mix.records}["J02-P1.quantification_approach"] is Outcome.NEED_DECISION


def test_spt_cross_scale_effective_length_and_e3_row_unit_and_r5_diagnostics(tmp_path):
    ann, f1, f2 = _uniform_pair_studies(tmp_path, rep="FPKM")
    # Same-class FPKM+FPKM with differing effective_length_class -> NEED_DECISION
    pa_eff = assess_pair(
        prepare_spt_study(dataclasses.replace(f1, effective_length_class="transcript_effective_length"), ann),
        prepare_spt_study(dataclasses.replace(f2, effective_length_class="fixed_exon_length"), ann),
    )
    assert pa_eff.state is State.REQUIRES_MANUAL_REVIEW
    assert {r.check_id: r.outcome for r in pa_eff.records}["J02-P1.quantification_approach"] is Outcome.NEED_DECISION

    # E3 sub-gene matrix rows -> BLOCKED; aggregated gene-level E2 -> eligible
    pa_e3 = assess_pair(
        prepare_spt_study(dataclasses.replace(f1, estimand_class="E3"), ann),
        prepare_spt_study(f2, ann),
    )
    assert pa_e3.state is State.INCOMPATIBLE
    assert {r.check_id: r.outcome for r in pa_e3.records}["M-01.row_unit"] is Outcome.BLOCKED

    # Unconfirmed inferred scale -> NEED_FACT
    pa_inf = assess_pair(
        prepare_spt_study(dataclasses.replace(f1, representation_verification_layer="inferred", j02_claims={}), ann),
        prepare_spt_study(dataclasses.replace(f2, j02_claims={}), ann),
    )
    assert pa_inf.state is State.REQUIRES_MANUAL_REVIEW
    assert {r.check_id: r.outcome for r in pa_inf.records}["J02-P1.gene_level_value_calculation_normalization"] is Outcome.NEED_FACT

    # R-05 operational diagnostics without universal percentage
    pa_low = assess_pair(
        prepare_spt_study(dataclasses.replace(f1, r5_diagnostics_override={"low_mapping_rate": True}), ann),
        prepare_spt_study(f2, ann),
    )
    assert pa_low.state is State.REQUIRES_MANUAL_REVIEW
    assert {r.check_id: r.outcome for r in pa_low.records}["R-05.shared_universe"] is Outcome.NEED_FACT

    pa_panel = assess_pair(
        prepare_spt_study(dataclasses.replace(f1, r5_diagnostics_override={"suspected_targeted_panel": True}), ann),
        prepare_spt_study(f2, ann),
    )
    assert pa_panel.state is State.REQUIRES_MANUAL_REVIEW
    assert {r.check_id: r.outcome for r in pa_panel.records}["R-05.shared_universe"] is Outcome.NEED_DECISION


def test_library_prep_and_purpose_driven_read_spec_policy(tmp_path):
    ann, s6, s7 = _uniform_pair_studies(tmp_path)
    c_left = dict(s6.j02_claims)
    c_right = dict(s7.j02_claims)
    c_left["library_preparation"] = ComponentClaim(
        value="ZYMO polyA BGISEQ-500", citation="series_matrix", source_scope="study",
        source_level="protocol", applicability="APPLIES", applicability_basis="direct",
        applicability_evidence=("series_matrix",), sample_scope="all_included_samples",
    )
    c_right["library_preparation"] = ComponentClaim(
        value="TIANGEN polyA NovaSeq 6000", citation="series_matrix", source_scope="study",
        source_level="protocol", applicability="APPLIES", applicability_basis="direct",
        applicability_evidence=("series_matrix",), sample_scope="all_included_samples",
    )

    # Matching RNA-selection class with different kit/platform -> non-blocking LIMITATION (never PASS/BLOCKED, does NOT downgrade Q alone)
    pa_kit = assess_pair(
        prepare_spt_study(dataclasses.replace(s6, j02_claims=c_left, policy_triggers={"same_selection_class_diff_kit": True}), ann),
        prepare_spt_study(dataclasses.replace(s7, j02_claims=c_right), ann),
    )
    assert pa_kit.state is State.COMPATIBLE_WITH_WARNINGS
    rec_lp = {r.check_id: r for r in pa_kit.records}["J02-P1.library_preparation"]
    assert rec_lp.outcome is Outcome.LIMITATION
    assert rec_lp.evidence["limitation_kind"] == "same_selection_class_kit_platform_difference"
    assert rec_lp.evidence["plausible_quantitative_impact"] is False
    assert pa_kit.j01_grades["evidence"]["Q"]["j02_limitation_count"] == 0
    assert pa_kit.j01_grades["Q"] == "high"

    # Material layout/read_length with READ_SPEC attempted & still unavailable -> NEED_DECISION
    c_l2 = dict(c_left)
    c_r2 = dict(c_right)
    c_l2["read_length"] = ComponentClaim(
        value="50 SINGLE", citation="sra", source_scope="study", source_level="runinfo",
        applicability="APPLIES", applicability_basis="sra", applicability_evidence=("sra",),
        sample_scope="all_included_samples",
    )
    c_r2["read_length"] = ComponentClaim(
        value="300 bases/spot PAIRED (spot_length_only)", citation="sra", source_scope="study", source_level="runinfo",
        applicability="APPLIES", applicability_basis="sra", applicability_evidence=("sra",),
        sample_scope="all_included_samples",
    )
    pa_len = assess_pair(
        prepare_spt_study(dataclasses.replace(s6, j02_claims=c_l2, policy_triggers={"layout_length_trigger": "need_decision", "read_spec_attempted": True}), ann),
        prepare_spt_study(dataclasses.replace(s7, j02_claims=c_r2), ann),
    )
    assert pa_len.state is State.REQUIRES_MANUAL_REVIEW
    rec_rl = {r.check_id: r for r in pa_len.records}["J02-P1.read_length"]
    assert rec_rl.outcome is Outcome.NEED_DECISION
    assert rec_rl.evidence["read_spec_attempted"] is True


def test_unknown_scale_and_exploratory_layout_disparity_do_not_block_spt_while_contradictions_block(tmp_path: Path):
    from bionexus.engine.run import run_space_project

    ann, s6, s7 = _uniform_pair_studies(tmp_path)
    c_l = _partial_claims(s6.j02_claims, ("gene_level_value_calculation_normalization",))
    c_r = _partial_claims(s7.j02_claims, ("gene_level_value_calculation_normalization",))
    c_l["library_layout"] = ComponentClaim(
        value="SINGLE", citation="sra", source_scope="study", source_level="runinfo",
        applicability="APPLIES", applicability_basis="sra", applicability_evidence=("sra",),
        sample_scope="all_included_samples",
    )
    c_r["library_layout"] = ComponentClaim(
        value="PAIRED", citation="sra", source_scope="study", source_level="runinfo",
        applicability="APPLIES", applicability_basis="sra", applicability_evidence=("sra",),
        sample_scope="all_included_samples",
    )
    c_l["read_length"] = ComponentClaim(
        value="1 x 50 bp (SINGLE)", citation="sra", source_scope="study", source_level="runinfo",
        applicability="APPLIES", applicability_basis="sra", applicability_evidence=("sra",),
        sample_scope="all_included_samples",
    )
    c_r["read_length"] = ComponentClaim(
        value="2 x 150 bp (PAIRED)", citation="sra", source_scope="study", source_level="runinfo",
        applicability="APPLIES", applicability_basis="sra", applicability_evidence=("sra",),
        sample_scope="all_included_samples",
    )

    u_l = dataclasses.replace(
        s6,
        declared_representation="unknown",
        representation_citation=None,
        representation_verification_layer="unavailable",
        j02_claims=c_l,
        policy_triggers={"layout_length_trigger": "exploratory_limitation", "read_spec_attempted": True},
    )
    u_r = dataclasses.replace(
        s7,
        declared_representation="unknown",
        representation_citation=None,
        representation_verification_layer="unavailable",
        j02_claims=c_r,
        policy_triggers={"layout_length_trigger": "exploratory_limitation", "read_spec_attempted": True},
    )

    # 1. Exploratory SP-T integrates unknown scale + 1x50 SINGLE vs 2x150 PAIRED cleanly with transparent warnings
    res = run_space_project([u_l, u_r], ann, tmp_path / "exploratory_out", space="SP-T", integrate=True)
    assert res["summary"]["pair_states"]["S6|S7"] == "compatible_with_warnings"
    grp = res["summary"]["groups"][0]
    assert grp["validation_passed"] is True
    assert grp["j01_grades"]["Q"] == "conditional"
    j03_reasons = " ".join(it["reason"] for it in res["groups"][0]["j03_limitations"]["items"])
    assert "unknown/unavailable" in j03_reasons
    assert "Exploratory Analysis & Pattern Discovery" in j03_reasons

    # 2. SP-C and SP-P refuse unknown scale cleanly with accurate diagnostic wording (never calling it R4/R5)
    r_spc = prepare_spc_study(u_l, ann)
    assert r_spc.status == "excluded"
    assert r_spc.records[-1].outcome is Outcome.NOT_ASSESSABLE
    assert "unverified/unavailable" in r_spc.records[-1].decision_basis
    assert "length-normalized" not in r_spc.records[-1].decision_basis

    r_spp = prepare_spp_study(u_l, ann)
    assert r_spp.status == "excluded"
    assert r_spp.records[-1].outcome is Outcome.NOT_ASSESSABLE
    assert "unverified/unavailable" in r_spp.records[-1].decision_basis
    assert "length-normalized" not in r_spp.records[-1].decision_basis

    # 3. Genuine material contradiction (scale_contradicted) still blocks compatibility cleanly
    pa_blocked = assess_pair(
        prepare_spt_study(dataclasses.replace(u_l, policy_triggers={"scale_contradicted": True}), ann),
        prepare_spt_study(u_r, ann),
    )
    assert pa_blocked.state is State.INCOMPATIBLE
    assert {r.check_id: r.outcome for r in pa_blocked.records}["J02-P1.gene_level_value_calculation_normalization"] is Outcome.BLOCKED


def test_map_ids_skips_blank_ensembl_xref_rows_but_rejects_non_human_ids(tmp_path: Path) -> None:
    """Default NCBI TSV annotations leave Entrez-only EnsemblGeneID cells empty."""
    import hashlib
    from bionexus.engine.mapping import map_ids
    from bionexus.engine.model import PinnedAnnotation

    tsv_ok = tmp_path / "ncbi_like.tsv"
    tsv_ok.write_text(
        "GeneID\tSymbol\tEnsemblGeneID\n"
        "1\tA1BG\tENSG00000121410\n"
        "2\tA2M\t\n"
        "3\tTP53\tENSG00000141510\n",
        encoding="utf-8",
    )
    ann_ok = PinnedAnnotation(
        path=tsv_ok,
        release="GRCh38.p13-test",
        sha256=hashlib.sha256(tsv_ok.read_bytes()).hexdigest(),
        gene_id_column="EnsemblGeneID",
        symbol_column="Symbol",
        entrez_column="GeneID",
    )
    res_ens = map_ids(["ENSG00000121410.15", "ENSG00000141510.1", "ENSG00000000003_PAR_Y"], ann_ok, "ensembl_gene")
    assert res_ens.mapping == {
        "ENSG00000121410.15": "ENSG00000121410",
        "ENSG00000141510.1": "ENSG00000141510",
    }
    assert res_ens.unresolved == {"ENSG00000000003_PAR_Y": "not_in_pinned_annotation"}
    assert res_ens.annotation_rows_skipped == 1

    res_sym = map_ids(["A1BG", "A2M", "TP53"], ann_ok, "symbol")
    assert res_sym.mapping == {"A1BG": "ENSG00000121410", "TP53": "ENSG00000141510"}
    assert res_sym.unresolved == {"A2M": "symbol_not_in_pinned_annotation"}

    tsv_bad = tmp_path / "bad_species.tsv"
    tsv_bad.write_text(
        "GeneID\tSymbol\tEnsemblGeneID\n"
        "10\tM1\tENSMUSG00000000001\n",
        encoding="utf-8",
    )
    ann_bad = PinnedAnnotation(
        path=tsv_bad,
        release="bad-test",
        sha256=hashlib.sha256(tsv_bad.read_bytes()).hexdigest(),
        gene_id_column="EnsemblGeneID",
        symbol_column="Symbol",
        entrez_column="GeneID",
    )
    with pytest.raises(ValueError, match="non-human Ensembl gene identifier"):
        map_ids(["ENSG00000121410"], ann_bad, "ensembl_gene")


def test_spp_mixed_counts_estimated_counts_with_real_distinct_claims_integrates(tmp_path: Path) -> None:
    """Real-style SP-P mixed counts (E1) + estimated_counts (E2) with distinct claims harmonize via T-01."""
    from bionexus.j02 import ComponentClaim
    from bionexus.engine.run import run_space_project

    fx = build_fixture(tmp_path / "inputs")
    ann = fx["annotation"]
    s1 = next(u for u in fx["uploads"] if u.study_id == "S1")
    s3 = next(u for u in fx["uploads"] if u.study_id == "S3")

    rng = np.random.default_rng(19)
    df1 = pd.read_csv(s1.matrix_path, sep="\t")
    samples1 = [c for c in df1.columns if c != "gene_id"]
    c1 = pd.DataFrame(rng.integers(5, 5000, size=(len(df1), len(samples1))), columns=samples1)
    c1.insert(0, "gene_id", df1["gene_id"])
    p1 = tmp_path / "m_counts.tsv"
    c1.to_csv(p1, sep="\t", index=False)

    df3 = pd.read_csv(s3.matrix_path, sep="\t")
    samples3 = [c for c in df3.columns if c != "gene_id"]
    c2 = pd.DataFrame(rng.integers(5, 5000, size=(len(df3), len(samples3))).astype(float) + 0.375, columns=samples3)
    c2.insert(0, "gene_id", df3["gene_id"])
    p2 = tmp_path / "m_est.tsv"
    c2.to_csv(p2, sep="\t", index=False)

    def _c(val: str) -> ComponentClaim:
        return ComponentClaim(val, "doc", "study", "source", ("a" * 64,), "source_verified", complete=True, applicability="APPLIES")

    c_left = {
        "gene_level_value_calculation_normalization": _c("counts"),
        "quantification_approach": _c("HISAT2 + Subread featureCounts"),
        "source_annotation": _c("NCBI GRCh38.p13"),
    }
    c_right = {
        "gene_level_value_calculation_normalization": _c("estimated_counts"),
        "quantification_approach": _c("STAR + Salmon"),
        "source_annotation": _c("GENCODE v43"),
    }
    u1 = dataclasses.replace(
        s1, study_id="R1_STUD", matrix_path=p1, declared_representation="counts",
        quantifier_family="featurecounts", estimand_class="E1",
        representation_verification_layer="source_verified", j02_claims=c_left,
    )
    u2 = dataclasses.replace(
        s3, study_id="R2_STUD", matrix_path=p2, declared_representation="estimated_counts",
        quantifier_family="salmon", estimand_class="E2",
        representation_verification_layer="source_verified", j02_claims=c_right,
    )
    pa = assess_pair(prepare_spp_study(u1, ann), prepare_spp_study(u2, ann))
    assert pa.state is State.COMPATIBLE_WITH_WARNINGS
    assert pa.j01_grades["Q"] == "conditional"
    mix_rec = next(r for r in pa.records if r.check_id == "J-02.SP-P.estimand_mixing")
    assert mix_rec.evidence["implies_spc_compatibility"] is False

    res = run_space_project([u1, u2], ann, tmp_path / "spp_out", space="SP-P", offset=1.0, integrate=True)
    assert res["summary"]["groups"] and res["summary"]["groups"][0]["validation_passed"] is True


def test_spt_t02_harmonized_mixed_scales_and_safeguards(tmp_path: Path) -> None:
    """TPM+FPKM and TPM+RPKM proceed with LIMITATION only when genuine T-02 provenance exists."""
    from bionexus.j02 import ComponentClaim
    from bionexus.engine.run import run_space_project

    fx = build_fixture(tmp_path / "inputs")
    ann = fx["annotation"]
    s1 = next(u for u in fx["uploads"] if u.study_id == "S1")
    s6 = next(u for u in fx["uploads"] if u.study_id == "S6")
    _, f_fpkm, _ = _uniform_pair_studies(tmp_path / "fpkm_src", rep="FPKM")

    def _c(val: str) -> ComponentClaim:
        return ComponentClaim(val, "doc", "study", "source", ("a" * 64,), "source_verified", complete=True, applicability="APPLIES")

    c_tpm = {"gene_level_value_calculation_normalization": _c("TPM"), "quantification_approach": _c("NCBI GEO GRCh38.p13 pipeline")}
    c_fpkm = {"gene_level_value_calculation_normalization": _c("FPKM")}
    c_rpkm = {"gene_level_value_calculation_normalization": _c("RPKM")}

    u_tpm = dataclasses.replace(s1, study_id="T_STUDY", representation_verification_layer="source_verified", j02_claims=c_tpm)
    u_fpkm = dataclasses.replace(f_fpkm, study_id="F_STUDY", representation_verification_layer="user_confirmed", j02_claims=c_fpkm)
    u_rpkm = dataclasses.replace(
        f_fpkm, study_id="R_STUDY", declared_representation="RPKM", quantifier_family="featurecounts",
        representation_verification_layer="user_confirmed", j02_claims=c_rpkm,
    )

    # 1. TPM vs FPKM with verified T-02 provenance -> compatible_with_warnings, Q='conditional', V-01 PASS
    r_tpm = prepare_spt_study(u_tpm, ann)
    r_fpkm = prepare_spt_study(u_fpkm, ann)
    pa_tf = assess_pair(r_tpm, r_fpkm)
    assert pa_tf.state is State.COMPATIBLE_WITH_WARNINGS
    assert not any(r.outcome is Outcome.NOT_ASSESSABLE for r in pa_tf.records)
    assert pa_tf.j01_grades["Q"] == "conditional"
    assert pa_tf.j01_grades["evidence"]["Q"]["t02_conversion_applied"] is True
    assert any(it["code"] == "L4" and "T-02" in it["reason"] for it in pa_tf.j03_limitations["items"])
    out_tf = run_space_project([u_tpm, u_fpkm], ann, tmp_path / "out_tf", space="SP-T", integrate=True)
    assert out_tf["summary"]["groups"] and out_tf["summary"]["groups"][0]["validation_passed"] is True

    # 2. TPM vs RPKM with verified T-02 provenance -> compatible_with_warnings, Q='conditional', V-01 PASS
    r_rpkm = prepare_spt_study(u_rpkm, ann)
    pa_tr = assess_pair(r_tpm, r_rpkm)
    assert pa_tr.state is State.COMPATIBLE_WITH_WARNINGS
    assert not any(r.outcome is Outcome.NOT_ASSESSABLE for r in pa_tr.records)
    assert pa_tr.j01_grades["Q"] == "conditional"
    assert pa_tr.j01_grades["evidence"]["Q"]["t02_conversion_applied"] is True
    assert any(it["code"] == "L4" and "T-02" in it["reason"] for it in pa_tr.j03_limitations["items"])
    out_tr = run_space_project([u_tpm, u_rpkm], ann, tmp_path / "out_tr", space="SP-T", integrate=True)
    assert out_tr["summary"]["groups"] and out_tr["summary"]["groups"][0]["validation_passed"] is True

    # 3. FPKM vs RPKM with verified T-02 provenance & unknown quantification_approach -> proceeds with documented LIMITATION
    pa_fr = assess_pair(r_fpkm, r_rpkm)
    assert pa_fr.state is State.COMPATIBLE_WITH_WARNINGS
    rec_fr = {r.check_id: r for r in pa_fr.records}
    qa_rec = rec_fr["J02-P1.quantification_approach"]
    assert rec_fr["J02-P1.gene_level_value_calculation_normalization"].outcome is Outcome.LIMITATION
    assert qa_rec.outcome is Outcome.LIMITATION
    assert qa_rec.evidence["evidence_status"] == "unavailable"
    assert qa_rec.evidence["missing_claims"] == ["F_STUDY", "R_STUDY"]
    assert qa_rec.evidence["claims"] == {"F_STUDY": None, "R_STUDY": None}
    assert qa_rec.evidence["limitation_kind"] == "spt_t02_unknown_quantification_approach"
    assert pa_fr.j01_grades["Q"] == "conditional"
    assert pa_fr.j01_grades["evidence"]["Q"]["t02_conversion_applied"] is True
    out_fr = run_space_project([u_fpkm, u_rpkm], ann, tmp_path / "out_fr", space="SP-T", integrate=True)
    assert out_fr["summary"]["groups"] and out_fr["summary"]["groups"][0]["validation_passed"] is True

    # 3b. FPKM vs RPKM with actual material contradiction -> conservative manual review / blocked
    pa_fr_diff_qa = assess_pair(
        prepare_spt_study(dataclasses.replace(u_fpkm, j02_claims={**c_fpkm, "quantification_approach": _c("Cufflinks FPKM")}), ann),
        prepare_spt_study(dataclasses.replace(u_rpkm, j02_claims={**c_rpkm, "quantification_approach": _c("featureCounts RPKM")}), ann),
    )
    assert pa_fr_diff_qa.state is State.REQUIRES_MANUAL_REVIEW
    assert {r.check_id: r.outcome for r in pa_fr_diff_qa.records}["J02-P1.quantification_approach"] is Outcome.NEED_DECISION

    pa_fr_diff_eff = assess_pair(
        prepare_spt_study(dataclasses.replace(u_fpkm, effective_length_class="transcript_effective_length"), ann),
        prepare_spt_study(dataclasses.replace(u_rpkm, effective_length_class="fixed_exon_length"), ann),
    )
    assert pa_fr_diff_eff.state is State.REQUIRES_MANUAL_REVIEW
    assert {r.check_id: r.outcome for r in pa_fr_diff_eff.records}["J02-P1.quantification_approach"] is Outcome.NEED_DECISION

    pa_fr_no_t02 = assess_pair(
        dataclasses.replace(r_fpkm, records=[rec for rec in r_fpkm.records if rec.check_id != "T-02.closure"]),
        r_rpkm,
    )
    assert pa_fr_no_t02.state is State.REQUIRES_MANUAL_REVIEW
    assert {r.check_id: r.outcome for r in pa_fr_no_t02.records}["J02-P1.quantification_approach"] is Outcome.NEED_DECISION

    pa_fr_blk = assess_pair(
        prepare_spt_study(dataclasses.replace(u_fpkm, policy_triggers={"scale_contradicted": True}), ann),
        r_rpkm,
    )
    assert pa_fr_blk.state is State.INCOMPATIBLE
    assert {r.check_id: r.outcome for r in pa_fr_blk.records}["J02-P1.gene_level_value_calculation_normalization"] is Outcome.BLOCKED

    # 3c. Missing evidence / triggers in unrelated J-02 checks remain protected on FPKM+RPKM
    pa_fr_missing_norm = assess_pair(
        prepare_spt_study(dataclasses.replace(u_fpkm, j02_claims={}), ann),
        prepare_spt_study(dataclasses.replace(u_rpkm, j02_claims={}), ann),
    )
    assert pa_fr_missing_norm.state is State.REQUIRES_MANUAL_REVIEW
    assert {r.check_id: r.outcome for r in pa_fr_missing_norm.records}["J02-P1.quantification_approach"] is Outcome.NEED_DECISION

    pa_fr_cnt = assess_pair(
        prepare_spt_study(dataclasses.replace(u_fpkm, policy_triggers={"counting_trigger": "need_decision"}), ann),
        r_rpkm,
    )
    assert pa_fr_cnt.state is State.REQUIRES_MANUAL_REVIEW
    assert {r.check_id: r.outcome for r in pa_fr_cnt.records}["J02-P1.read_fragment_assignment_method"] is Outcome.NEED_DECISION

    # 4. TPM vs FPKM with conflicting effective_length_class remains requires_manual_review
    pa_eff = assess_pair(
        prepare_spt_study(dataclasses.replace(u_tpm, effective_length_class="transcript_effective_length"), ann),
        prepare_spt_study(dataclasses.replace(u_fpkm, effective_length_class="fixed_exon_length"), ann),
    )
    assert pa_eff.state is State.REQUIRES_MANUAL_REVIEW
    assert {r.check_id: r.outcome for r in pa_eff.records}["J02-P1.quantification_approach"] is Outcome.NEED_DECISION

    # 5. TPM vs FPKM with scale_contradicted=True remains incompatible (BLOCKED)
    pa_blk = assess_pair(
        prepare_spt_study(dataclasses.replace(u_tpm, policy_triggers={"scale_contradicted": True}), ann),
        r_fpkm,
    )
    assert pa_blk.state is State.INCOMPATIBLE
    assert {r.check_id: r.outcome for r in pa_blk.records}["J02-P1.gene_level_value_calculation_normalization"] is Outcome.BLOCKED

    # 6. TPM vs FPKM WITHOUT verified T-02 provenance must NOT receive the LIMITATION pathway
    r_fpkm_no_t02 = dataclasses.replace(
        r_fpkm,
        records=[rec for rec in r_fpkm.records if rec.check_id != "T-02.closure"],
    )
    pa_no_prov = assess_pair(r_tpm, r_fpkm_no_t02)
    assert pa_no_prov.state is State.REQUIRES_MANUAL_REVIEW
    assert {r.check_id: r.outcome for r in pa_no_prov.records}["J02-P1.gene_level_value_calculation_normalization"] is Outcome.NOT_ASSESSABLE

    r_fpkm_empty_cl = dataclasses.replace(r_fpkm, closure=[])
    pa_empty_cl = assess_pair(r_tpm, r_fpkm_empty_cl)
    assert pa_empty_cl.state is State.REQUIRES_MANUAL_REVIEW
    assert {r.check_id: r.outcome for r in pa_empty_cl.records}["J02-P1.gene_level_value_calculation_normalization"] is Outcome.NOT_ASSESSABLE

    # 7. SP-P still refuses length-normalized TPM, and unrelated J-02 triggers still apply
    assert prepare_spp_study(u_tpm, ann).status == "excluded"
    c_lib_l = {**c_tpm, "library_preparation": _c("PlatformA | cDNA")}
    c_lib_r = {**c_fpkm, "library_preparation": _c("PlatformB | PolyA")}
    pa_lib = assess_pair(
        prepare_spt_study(dataclasses.replace(u_tpm, j02_claims=c_lib_l, policy_triggers={"library_prep_trigger": "need_decision"}), ann),
        prepare_spt_study(dataclasses.replace(u_fpkm, j02_claims=c_lib_r), ann),
    )
    assert pa_lib.state is State.REQUIRES_MANUAL_REVIEW
    assert {r.check_id: r.outcome for r in pa_lib.records}["J02-P1.library_preparation"] is Outcome.NEED_DECISION
