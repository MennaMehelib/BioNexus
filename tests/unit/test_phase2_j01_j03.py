"""Phase 2 tests (synthetic only): J-01 T/Q/J grading, J-03 L1-L6 catalogue, determinism, and parity."""

from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path

import pandas as pd

from bionexus.engine.compat import assess_pair
from bionexus.engine.export import export_bundle, render_html, verify_bundle
from bionexus.engine.integrate import J03_CATALOGUE
from bionexus.engine.project import EXIT_OK, run_project, verify_run
from bionexus.engine.spt import prepare_spt_study
from bionexus.engine.synthetic import build_fixture, claims, write_project
from bionexus.records import State


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _donor_meta(src: Path, dst: Path, donors: list[str], *, cond_override: list[str] | None = None) -> Path:
    df = pd.read_csv(src, sep="\t", dtype=str, keep_default_na=False)
    df["donor_id"] = donors[: len(df)]
    if cond_override is not None:
        df["condition"] = cond_override[: len(df)]
    df.to_csv(dst, sep="\t", index=False, lineterminator="\n")
    return dst


def test_j01_conceptual_separation_q_conditional_keeps_j_suitable(tmp_path):
    # S1 (TPM complete, tool A) + S2 (FPKM, R-06 NA gene, mixed representation -> Q='conditional'),
    # with explicit non-overlapping donor IDs and M-07='none' -> J must remain 'suitable'.
    fx = build_fixture(tmp_path / "inputs")
    ups = {u.study_id: u for u in fx["uploads"]}
    m1 = _donor_meta(ups["S1"].metadata_path, tmp_path / "m1.tsv", ["D1", "D2", "D3"],
                     cond_override=["lesional", "normal", "lesional"])
    m2 = _donor_meta(ups["S2"].metadata_path, tmp_path / "m2.tsv", ["D4", "D5", "D6"],
                     cond_override=["lesional", "normal", "normal"])
    s1 = prepare_spt_study(dataclasses.replace(ups["S1"], metadata_path=m1, donor_column="donor_id"), fx["annotation"])
    s2 = prepare_spt_study(dataclasses.replace(ups["S2"], metadata_path=m2, donor_column="donor_id"), fx["annotation"])

    pa = assess_pair(s1, s2)
    assert pa.state == State.COMPATIBLE
    assert pa.passes_gate is True
    assert pa.j01_grades["T"] == "conditional"      # mixed TPM/FPKM
    assert pa.j01_grades["Q"] == "conditional"      # R-05/mixed rep/R-06 condition
    assert pa.j01_grades["J"] == "suitable"         # Condition 4: Q='conditional' does NOT force J='limited'
    assert pa.j01_grades["evidence"]["J"]["donor_overlap_status"] == "no_overlap_detected"


def test_j01_and_j03_distinguish_detected_donor_overlap_from_not_assessed(tmp_path):
    fx = build_fixture(tmp_path / "inputs")
    ups = {u.study_id: u for u in fx["uploads"]}

    # Case A: donor_column omitted -> not_assessed (J stays suitable, L3 has status='not_assessed')
    s1_na = prepare_spt_study(ups["S1"], fx["annotation"])
    s2_na = prepare_spt_study(ups["S2"], fx["annotation"])
    pa_na = assess_pair(s1_na, s2_na)
    assert pa_na.j01_grades["J"] == "suitable"
    assert pa_na.j01_grades["evidence"]["J"]["donor_overlap_status"] == "not_assessed"
    l3_na = [it for it in pa_na.j03_limitations["items"] if it["code"] == "L3"]
    assert len(l3_na) == 1 and l3_na[0]["status"] == "not_assessed"

    # Case B: exact shared donor ID -> overlap_detected (J='limited', L3 status='detected_overlap')
    m1 = _donor_meta(ups["S1"].metadata_path, tmp_path / "d1.tsv", ["SHARED_DONOR", "D2", "D3"],
                     cond_override=["lesional", "normal", "lesional"])
    m2 = _donor_meta(ups["S2"].metadata_path, tmp_path / "d2.tsv", ["SHARED_DONOR", "D5", "D6"],
                     cond_override=["lesional", "normal", "normal"])
    s1_ov = prepare_spt_study(dataclasses.replace(ups["S1"], metadata_path=m1, donor_column="donor_id"), fx["annotation"])
    s2_ov = prepare_spt_study(dataclasses.replace(ups["S2"], metadata_path=m2, donor_column="donor_id"), fx["annotation"])
    pa_ov = assess_pair(s1_ov, s2_ov)
    assert pa_ov.j01_grades["J"] == "limited"
    assert pa_ov.j01_grades["evidence"]["J"]["donor_overlap_status"] == "overlap_detected"
    l3_ov = [it for it in pa_ov.j03_limitations["items"] if it["code"] == "L3"]
    assert len(l3_ov) == 1 and l3_ov[0]["status"] == "detected_overlap"
    assert "SHARED_DONOR" in l3_ov[0]["reason"]


def test_j01_all_technical_q_j_branches_and_j04_unchanged(tmp_path):
    fx = build_fixture(tmp_path / "inputs")
    ups = {u.study_id: u for u in fx["uploads"]}
    runs = {sid: prepare_spt_study(ups[sid], fx["annotation"]) for sid in ("S1", "S3", "S6", "S7")}

    # S6 vs S7: both TPM, identical pipeline/universe/annotation, all-lesional -> M-07='none'
    pa_clean = assess_pair(runs["S6"], runs["S7"])
    assert pa_clean.state == State.COMPATIBLE
    assert pa_clean.j01_grades["T"] == "compatible"
    assert pa_clean.j01_grades["Q"] == "high"
    assert pa_clean.j01_grades["J"] == "suitable"

    # S1 vs S6: different quantification approach (J-02 need_fact -> Q='not_assessable', J='not_suitable')
    pa_rev = assess_pair(runs["S1"], runs["S6"])
    assert pa_rev.state == State.REQUIRES_MANUAL_REVIEW
    assert pa_rev.passes_gate is False
    assert pa_rev.j01_grades["Q"] == "not_assessable"
    assert pa_rev.j01_grades["J"] == "not_suitable"

    # Complete study-condition confounding -> J='not_suitable', L2 emitted, J-04 gate still unchanged
    m_c1 = _donor_meta(ups["S6"].metadata_path, tmp_path / "mc1.tsv", ["D1", "D2", "D3", "D4"],
                       cond_override=["disease"] * 4)
    m_c2 = _donor_meta(ups["S7"].metadata_path, tmp_path / "mc2.tsv", ["D5", "D6", "D7", "D8"],
                       cond_override=["healthy"] * 4)
    r_c1 = prepare_spt_study(dataclasses.replace(ups["S6"], metadata_path=m_c1, donor_column="donor_id"), fx["annotation"])
    r_c2 = prepare_spt_study(dataclasses.replace(ups["S7"], metadata_path=m_c2, donor_column="donor_id"), fx["annotation"])
    pa_conf = assess_pair(r_c1, r_c2)
    assert pa_conf.state == State.COMPATIBLE                 # Condition 3: J-04 state unchanged
    assert pa_conf.j01_grades["J"] == "not_suitable"         # complete confounding
    assert any(it["code"] == "L2" for it in pa_conf.j03_limitations["items"])

    # Disjoint tissues -> T='incompatible', J='not_suitable', J-04='incompatible'
    blood = tmp_path / "blood_meta.tsv"
    blood.write_text("sample_id\ttissue\tcondition\ns1a\tblood\tnormal\ns1b\tblood\tnormal\ns1c\tblood\tlesional\n",
                     encoding="utf-8")
    r_blood = prepare_spt_study(dataclasses.replace(ups["S1"], study_id="S_BLOOD", metadata_path=blood), fx["annotation"])
    pa_inc = assess_pair(runs["S1"], r_blood)
    assert pa_inc.state == State.INCOMPATIBLE
    assert pa_inc.j01_grades["T"] == "incompatible"
    assert pa_inc.j01_grades["J"] == "not_suitable"


def test_j03_all_six_categories_determinism_cross_format_and_bundle_verify(tmp_path):
    # Project exercising all 6 J-03 categories L1..L6:
    # - S3 (R-05 reclosed TPM + missing E-8 condition -> L1, L5)
    # - S1 + S3 + partial confounding + shared donor + different library_prep + tissue_evidence -> L2, L3, L4, L5, L6
    fx = build_fixture(tmp_path / "inputs")
    proj = write_project(fx, tmp_path / "project.json", mode="integrate")
    doc = json.loads(proj.read_text(encoding="utf-8"))
    doc["studies"] = [s for s in doc["studies"] if s["study_id"] in {"S1", "S2", "S3"}]

    # Inject approved tissue-evidence limitation + shared donor + partial confounding + J-02 library_prep difference
    s1_raw = tmp_path / "s1_raw.tsv"
    s1_raw.write_text(
        "gid\tsrc\tpheno\tdonor\n"
        "G1\tsun_skin\tlesional\tDONOR_SHARED\n"
        "G2\tsun_skin\tnormal\tDONOR_S1_ONLY\n"
        "G3\tsun_skin\tlesional\tDONOR_3\n",
        encoding="utf-8",
    )
    s1_dec = tmp_path / "s1_dec.json"
    s1_matrix_path = tmp_path / "inputs" / "S1_tpm.tsv"
    s1_dec.write_text(json.dumps({
        "status": "approved",
        "decision_id": "P2-DEC-01",
        "approved_by": "Owner test",
        "inputs": {"matrix_sha256": _sha(s1_matrix_path), "metadata_sha256": _sha(s1_raw)},
        "limitations": ["Biopsy location: sun-exposed arm <script>escaped</script>"],
        "sample_id_mapping": {"pairs": [
            {"matrix_id": "s1a", "metadata_id": "G1"},
            {"matrix_id": "s1b", "metadata_id": "G2"},
            {"matrix_id": "s1c", "metadata_id": "G3"},
        ]},
        "metadata_projections": [
            {"target_field": "tissue", "source_column": "src", "mode": "value_map", "value_map": {"sun_skin": "skin"}},
            {"target_field": "condition", "source_column": "pheno", "mode": "value_map",
             "value_map": {"lesional": "lesional", "normal": "normal"}},
        ],
    }), encoding="utf-8")

    # S2 has 'normal' only (so 'lesional' occurs only in S1 while 'normal' spans S1, S2, S3 -> M-07='partial')
    s2_meta = tmp_path / "inputs" / "S2_meta.tsv"
    s2_meta.write_text(
        "sample_id\ttissue\tcondition\n"
        "s2a\tskin\tnormal\n"
        "s2b\tskin\tnormal\n"
        "s2c\tskin\tnormal\n",
        encoding="utf-8",
    )

    # S3 partial confounding ('normal' + '' only) and missing condition (E-8)
    s3_meta = tmp_path / "inputs" / "S3_meta.tsv"
    s3_meta.write_text(
        "sample_id\ttissue\tcondition\tdonor_id\n"
        "s3a\tskin\tnormal\tDONOR_SHARED\n"
        "s3b\tskin\t\tDONOR_S3_2\n"
        "s3c\tliver\tnormal\tDONOR_S3_3\n"
        "s3d\t\tnormal\tDONOR_S3_4\n"
        "s3e\tskin\tnormal\tDONOR_S3_5\n",
        encoding="utf-8",
    )
    for st in doc["studies"]:
        if st["study_id"] == "S1":
            st["metadata"] = {
                "path": str(s1_raw), "sha256": _sha(s1_raw),
                "sample_column": "gid",
                "decisions": {"path": str(s1_dec), "sha256": _sha(s1_dec)},
            }
        elif st["study_id"] == "S2":
            st["metadata"] = {
                "path": str(s2_meta), "sha256": _sha(s2_meta),
                "sample_column": "sample_id", "tissue_column": "tissue", "condition_column": "condition",
            }
        elif st["study_id"] == "S3":
            st["metadata"] = {
                "path": str(s3_meta), "sha256": _sha(s3_meta),
                "sample_column": "sample_id", "tissue_column": "tissue",
                "condition_column": "condition", "donor_column": "donor_id",
            }
    proj.write_text(json.dumps(doc, indent=2), encoding="utf-8")

    run_a = tmp_path / "run_a"
    run_b = tmp_path / "run_b"
    assert run_project(proj, run_a, mode="integrate")[0] == EXIT_OK
    assert run_project(proj, run_b, mode="integrate")[0] == EXIT_OK

    # Determinism across repeated identical runs (normalizing only the run root path string)
    for fname in ("compatibility.json", "report.md", "groups/G1/integrated_matrix.tsv"):
        assert (run_a / fname).read_bytes() == (run_b / fname).read_bytes(), fname
    for fname in ("groups.json", "groups/G1/manifest.json"):
        ta = (run_a / fname).read_text(encoding="utf-8").replace("run_a", "<RUN>")
        tb = (run_b / fname).read_text(encoding="utf-8").replace("run_b", "<RUN>")
        assert ta == tb, fname

    compat = json.loads((run_a / "compatibility.json").read_text(encoding="utf-8"))
    groups = json.loads((run_a / "groups.json").read_text(encoding="utf-8"))
    manifest = json.loads((run_a / "groups" / "G1" / "manifest.json").read_text(encoding="utf-8"))
    report_md = (run_a / "report.md").read_text(encoding="utf-8")
    report_html = render_html(run_a)

    # All 6 J-03 categories L1..L6 present under Owner-approved V1 active catalogue
    g1_j03 = manifest["j03_limitations"]
    assert g1_j03["catalogue_validation_status"] == "owner_approved_v1_active"
    assert g1_j03["legacy_od4_status"] == "retired_as_v1_blocker_by_owner"
    assert g1_j03["categories_defined"] == sorted(J03_CATALOGUE)
    present_codes = {it["code"] for it in g1_j03["items"]}
    assert present_codes == {"L1", "L2", "L3", "L4", "L5", "L6"}
    assert "J-03" in manifest["rules"]

    # Check J-01 grades consistency across JSON, Markdown, and HTML
    gj = manifest["j01_grades"]
    assert groups["groups"][0]["j01_grades"] == gj
    assert groups["integrated"][0]["j01_grades"] == gj
    assert compat[0]["j01_grades"]["T"] == gj["T"]
    assert compat[0]["j01_grades"]["Q"] == gj["Q"]
    expected_j01_str = f"T={gj['T']}, Q={gj['Q']}, J={gj['J']}"
    assert expected_j01_str in report_md
    assert expected_j01_str in report_html
    assert "owner_approved_v1_active" in report_md
    assert "owner_approved_v1_active" in report_html
    for code in ("L1", "L2", "L3", "L4", "L5", "L6"):
        assert f"[{code}]" in report_md
        assert f"<code>{code}</code>" in report_html

    # Strict XSS escaping preserved on J-03 / HTML output
    assert "<script>escaped</script>" not in report_html
    assert "&lt;script&gt;escaped&lt;/script&gt;" in report_html

    # verify_run + export_bundle + verify_bundle all pass cleanly
    assert verify_run(run_a)["passed"] is True
    bundle = tmp_path / "phase2_bundle.zip"
    exp = export_bundle(run_a, bundle)
    assert exp["run_verification"]["passed"] is True
    assert verify_bundle(bundle)["passed"] is True
