"""Regression coverage for run outcomes and explicit representation review."""

import base64
import gzip
from pathlib import Path

import pytest

from bionexus.engine.run_presentation import describe_run, outcome_heading
from bionexus.web import BioNexusWebError, BioNexusWebService


@pytest.fixture
def service(tmp_path):
    return BioNexusWebService(tmp_path / "ui", auto_reference_allow_network=False)


def test_run_outcomes_match_artifacts_and_html_report(service):
    sid = service.create_session()["session_id"]
    service.load_demo(sid)

    def run(mode, space):
        response = service.run_engine(sid, {"mode": mode, "space": space, "data_class": "synthetic"})
        return response["run_id"], service.get_run_results(sid, response["run_id"])["outcome"]

    _, assess = run("assess", "SP-T")
    assert assess["matrix"] == "Matrix not built"
    assert assess["execution"] == "NOT RUN"
    assert assess["validation"] == "NOT APPLICABLE"
    assert assess["planned"] == {"studies": 3, "samples": 9, "genes": 35}
    assert "actual" not in assess

    rid, validated = run("integrate", "SP-T")
    assert validated["matrix"] == "Matrix built"
    assert validated["actual"] == assess["planned"]
    assert validated["validation"] == "PASS"
    assert validated["verification"] == "VERIFIED"
    assert "Matrix built" in service.render_html_api(sid, rid)
    assert service.export_bundle_api(sid, rid)["bundle_verification"]["passed"]
    assert service.export_xlsx_api(sid, rid)["xlsx_verification"]["passed"]

    rid_blocked, blocked = run("integrate", "SP-C")
    assert blocked == {
        "matrix": "Matrix blocked", "execution": "BLOCKED",
        "validation": "NOT APPLICABLE", "verification": "VERIFIED",
    }
    assert "Matrix blocked" in service.render_html_api(sid, rid_blocked)

    run_directory = service.workspace_dir / sid / "runs" / rid
    next(run_directory.glob("groups/*/integrated_matrix.tsv")).unlink()
    missing = service.get_run_results(sid, rid)["outcome"]
    assert missing["matrix"] == "Matrix unavailable"
    assert missing["verification"] == "FAILED"
    with pytest.raises(BioNexusWebError):
        service.export_bundle_api(sid, rid)


def test_completed_operation_and_failed_matrix_validation_are_distinct(tmp_path):
    group = {"group_id": "G1", "studies": ["a", "b"]}
    summary = {"mode": "integrate", "planned_groups": [group], "groups": []}
    completed = describe_run(tmp_path, summary, {"passed": True})
    assert completed["matrix"] == "Matrix not built"
    assert completed["execution"] == "COMPLETED"
    assert completed["validation"] == "NOT RUN"

    group_dir = tmp_path / "groups" / "G1"
    group_dir.mkdir(parents=True)
    (group_dir / "validation.json").write_text('{"rule_id":"V-01","passed":false}', encoding="utf-8")
    failure = describe_run(tmp_path, {**summary, "groups": [group], "primary_group": "G1"}, {"passed": True})
    assert failure["matrix"] == "Matrix unavailable"
    assert failure["validation"] == "FAIL"
    assert failure["verification"] == "VERIFIED"


def test_readable_matrix_without_validation_is_not_validated(tmp_path):
    group = {"group_id": "G1", "studies": ["a", "b"]}
    group_dir = tmp_path / "groups" / "G1"
    group_dir.mkdir(parents=True)
    (group_dir / "integrated_matrix.tsv").write_text("gene_id\tsample\ngene\t3\n", encoding="utf-8")
    outcome = describe_run(tmp_path, {"mode": "integrate", "primary_group": "G1", "groups": [group]}, {"passed": True})
    assert outcome["matrix"] == "Matrix built"
    assert outcome["validation"] == "NOT RUN"
    assert outcome_heading(outcome) == "Matrix built, validation incomplete"


def test_input_changes_invalidate_runs_and_detach_preserves_original(service):
    sid = service.create_session()["session_id"]
    before = service.load_demo(sid)
    plan = service.run_engine(sid, {"mode": "assess", "space": "SP-T", "input_revision": before["input_revision"]})
    wrong_target = {"mode": "integrate", "space": "SP-C", "assessment_run_id": plan["run_id"]}
    with pytest.raises(BioNexusWebError) as mismatch:
        service.run_engine(sid, wrong_target)
    assert mismatch.value.code == "STALE_PLAN"

    old_input = next(st for st in before["studies"] if st["study_id"] == "S1")
    original = Path(old_input["metadata_path"])
    assert original.is_file()
    service.update_study(sid, {"study_id": "S1", "remove_role": "metadata"})
    after = service.get_session(sid)
    assert after["input_revision"] > before["input_revision"]
    assert not after["engine_runs"]
    assert after["has_previous_runs"]
    assert original.is_file()
    assert next(st for st in after["studies"] if st["study_id"] == "S1")["metadata_path"] is None
    with pytest.raises(BioNexusWebError) as stale:
        service.run_engine(sid, {"mode": "assess", "space": "SP-T", "input_revision": before["input_revision"]})
    assert stale.value.code == "STALE_INPUTS"


def test_integration_errors_distinguish_recorded_validation_failure(service, monkeypatch):
    sid = service.create_session()["session_id"]
    service.load_demo(sid)

    def fail_without_validation(*args, **kwargs):
        raise AssertionError("unexpected integration error")

    def fail_validation(project, output, **kwargs):
        group = output / "groups" / "G1"
        group.mkdir(parents=True)
        (group / "validation.json").write_text('{"rule_id":"V-01","passed":false}', encoding="utf-8")
        raise AssertionError("matrix check failed")

    request = {"mode": "integrate", "space": "SP-T", "data_class": "synthetic"}
    monkeypatch.setattr("bionexus.web.run_project", fail_without_validation)
    with pytest.raises(BioNexusWebError) as failed:
        service.run_engine(sid, request)
    assert failed.value.code == "ENGINE_ERROR"
    monkeypatch.setattr("bionexus.web.run_project", fail_validation)
    with pytest.raises(BioNexusWebError) as invalid:
        service.run_engine(sid, request)
    assert invalid.value.code == "V01_FAILED"
    assert not service.get_session(sid)["engine_runs"]


def upload_mismatch(service, source_dir, *, evidence):
    sid = service.create_session()["session_id"]
    service.load_demo(sid)
    matrix = gzip.compress(b"gene_id\ts1\nsymbol1\t3\n", mtime=0)
    name = "GSE99999_raw_counts_GRCh38.p13_NCBI.tsv.gz"
    for kind in evidence:
        (source_dir / name.replace("raw_counts", kind)).write_bytes(matrix)
    uploaded = service.upload_file(sid, {
        "role": "matrix", "study_id": "GSE99999", "filename": name,
        "representation": "TPM", "content_base64": base64.b64encode(matrix).decode("ascii"),
    })
    result = service.discover_session_evidence(sid, {
        "study_ids": ["GSE99999"], "local_search_dirs": [str(source_dir)],
        "allow_network": False, "fetch_read_spec": False,
    })
    study = next(st for st in result["studies"] if st["study_id"] == "GSE99999")
    return sid, uploaded, study, matrix


def test_cancel_then_confirm_preserves_bytes_and_reruns_the_engine(service, tmp_path):
    sid, uploaded, study, matrix = upload_mismatch(service, tmp_path, evidence=["raw_counts"])
    review = study["representation_review"]
    assert (review["declared"], review["detected"]) == ("TPM", "counts")
    assert review["source"] and review["sha256"] == uploaded["sha256"]
    assert study["representation"] == "TPM"
    assert study["policy_triggers"]["scale_contradicted"]
    args = {"mode": "assess", "space": "SP-T"}
    before = service.run_engine(sid, args)
    keep = service.resolve_representation(sid, {**review, "study_id": "GSE99999", "action": "keep"})
    kept = next(st for st in keep["studies"] if st["study_id"] == "GSE99999")
    assert kept["representation"] == "TPM"
    assert kept["representation_review"]["status"] == "kept"
    assert kept["policy_triggers"]["scale_contradicted"]

    confirmed = service.resolve_representation(sid, {**review, "study_id": "GSE99999", "action": "confirm"})
    selected = next(st for st in confirmed["studies"] if st["study_id"] == "GSE99999")
    assert selected["representation"] == "counts"
    assert selected["representation_resolution"]["declared"] == "TPM"
    assert selected["j02_claims"]["gene_level_value_calculation_normalization"]["value"] == "counts"
    assert not selected["policy_triggers"].get("scale_contradicted")
    assert not confirmed["engine_runs"]
    assert Path(uploaded["path"]).read_bytes() == matrix

    after = service.run_engine(sid, args)
    assert before["run_id"] != after["run_id"]
    assert after["study_runs"]["GSE99999"]["representation"] == "counts"
    assert "GSE99999" in after["summary"]["studies_excluded"]
    assert not after["summary"]["groups"]


@pytest.mark.parametrize("evidence", [[], ["raw_counts", "norm_counts_TPM"]])
def test_uncertain_or_conflicting_evidence_requires_review(service, tmp_path, evidence):
    sid, uploaded, study, _ = upload_mismatch(service, tmp_path, evidence=evidence)
    assert study["representation"] == "TPM"
    assert study["representation_review"]["status"] == "uncertain"
    assert "detected" not in study["representation_review"]
    if evidence:
        assert study["policy_triggers"]["scale_contradicted"]
    with pytest.raises(BioNexusWebError, match="unavailable or changed"):
        service.resolve_representation(sid, {
            "study_id": "GSE99999", "action": "confirm", "declared": "TPM",
            "detected": "counts", "sha256": uploaded["sha256"],
        })


def test_multi_study_cards_independent_pairing_and_provenance(service):
    sid = service.create_session()["session_id"]
    c1 = service.create_study(sid, {"study_id": "GSE100001", "display_name": "Study One"})
    c2 = service.create_study(sid, {})
    assert c1["study"]["study_id"] == "GSE100001"
    assert c2["study"]["study_id"] == "Study_2"

    m1 = "gene_id\tS1_A\tS1_B\nENSG000001\t10.0\t20.0\nENSG000002\t30.0\t40.0\n"
    m2 = "gene_id\tS2_A\tS2_B\nENSG000001\t15.0\t25.0\nENSG000002\t35.0\t45.0\n"
    md1 = "sample_id\ttissue\tcondition\nS1_A\tlung\tcontrol\nS1_B\tlung\tcase\n"
    md2 = "sample_id\ttissue\tcondition\nS2_A\tlung\tcontrol\nS2_B\tlung\tcase\n"

    up1 = service.upload_file(sid, {"role": "matrix", "study_id": "GSE100001", "filename": "s1.tsv", "representation": "TPM", "content_text": m1})
    service.upload_file(sid, {"role": "metadata", "study_id": "GSE100001", "filename": "s1_meta.tsv", "content_text": md1})
    up2 = service.upload_file(sid, {"role": "matrix", "study_id": "Study_2", "filename": "s2.tsv", "representation": "TPM", "content_text": m2})
    service.upload_file(sid, {"role": "metadata", "study_id": "Study_2", "filename": "s2_meta.tsv", "content_text": md2})
    # Leave Study_3 incomplete to ensure independent card state
    service.create_study(sid, {"study_id": "Study_3"})
    service.upload_file(sid, {"role": "matrix", "study_id": "Study_3", "filename": "s3.tsv", "representation": "TPM", "content_text": m1})

    with pytest.raises(BioNexusWebError, match="needs both matrix and metadata"):
        service.run_study_intake(sid, {"study_id": "Study_3"})

    renamed = service.update_study(sid, {"study_id": "Study_2", "new_study_id": "GSE100002", "display_name": "Study Two"})
    assert renamed["study_id"] == "GSE100002"

    sess = service.get_session(sid)
    by_id = {st["study_id"]: st for st in sess["studies"]}
    assert by_id["GSE100001"]["metadata_filename"] == "s1_meta.tsv"
    assert by_id["GSE100001"]["sample_matching_summary"]["matched_count"] == 2
    assert by_id["GSE100002"]["metadata_filename"] == "s2_meta.tsv"
    assert by_id["GSE100002"]["sample_matching_summary"]["matched_count"] == 2
    assert by_id["Study_3"]["metadata_path"] is None

    after_rm = service.remove_study(sid, "Study_3")
    assert [st["study_id"] for st in after_rm["studies"]] == ["GSE100001", "GSE100002"]
    assert Path(up1["path"]).is_file() and Path(up2["path"]).is_file()


def test_representation_review_includes_rich_source_fields(service, tmp_path):
    _, _, study, _ = upload_mismatch(service, tmp_path, evidence=["raw_counts"])
    rev = study["representation_review"]
    assert rev["declared"] == "TPM"
    assert rev["detected"] == "counts"
    assert rev["source_name"]
    assert rev["source_url"] and str(rev["source_url"]).startswith("file://") or "http" in str(rev["source_url"]) or rev["source_url"] == rev["source"]
    assert "counts" in rev["evidence_statement"]
    assert rev["verification_status"] == "source_verified"


def test_web_service_fpkm_rpkm_unknown_quantification_approach_integrates(service, tmp_path):
    sid = service.create_session()["session_id"]
    ann_path = tmp_path / "ann.tsv"
    genes = [f"ENSG{i:011d}" for i in range(1, 36)]
    ann_path.write_text("gene_id\tgene_name\n" + "\n".join(f"{g}\tG{i}" for i, g in enumerate(genes, 1)) + "\n", encoding="utf-8")
    service.upload_file(sid, {"role": "annotation", "filename": "ann.tsv", "content_text": ann_path.read_text(encoding="utf-8")})

    def mat_txt(cols, scale):
        header = "gene_id\t" + "\t".join(cols) + "\n"
        rows = "".join(f"{g}\t" + "\t".join(f"{(i + j + 1) * scale:.2f}" for j in range(len(cols))) + "\n" for i, g in enumerate(genes))
        return header + rows

    service.upload_file(sid, {
        "role": "matrix", "study_id": "FPKM_STUDY", "filename": "fpkm.tsv",
        "representation": "FPKM", "representation_verification_layer": "user_confirmed",
        "quantifier_family": "cufflinks",
        "content_text": mat_txt(["F1", "F2", "F3"], 1.3),
    })
    service.upload_file(sid, {
        "role": "metadata", "study_id": "FPKM_STUDY", "filename": "fpkm_meta.tsv",
        "content_text": "sample_id\ttissue\tcondition\nF1\tlung\tctrl\nF2\tlung\tcase\nF3\tlung\tcase\n",
    })
    service.upload_file(sid, {
        "role": "matrix", "study_id": "RPKM_STUDY", "filename": "rpkm.tsv",
        "representation": "RPKM", "representation_verification_layer": "user_confirmed",
        "quantifier_family": "featurecounts",
        "content_text": mat_txt(["R1", "R2", "R3"], 2.7),
    })
    service.upload_file(sid, {
        "role": "metadata", "study_id": "RPKM_STUDY", "filename": "rpkm_meta.tsv",
        "content_text": "sample_id\ttissue\tcondition\nR1\tlung\tctrl\nR2\tlung\tcase\nR3\tlung\tcase\n",
    })

    # Attach only normalization claims; leave quantification_approach unknown/unavailable
    for st_id, rep in (("FPKM_STUDY", "FPKM"), ("RPKM_STUDY", "RPKM")):
        service.submit_additional_info(sid, {"answers": [{"study_id": st_id, "field": "representation", "value": rep}]})

    run = service.run_engine(sid, {"mode": "integrate", "space": "SP-T"})
    pair_key = next(iter(run["summary"]["pair_states"]))
    assert run["summary"]["pair_states"][pair_key] == "compatible_with_warnings"
    res = service.get_run_results(sid, run["run_id"])
    assert res["outcome"]["matrix"] == "Matrix built"
    assert res["outcome"]["validation"] == "PASS"
    assert res["outcome"]["actual"] == {"studies": 2, "samples": 6, "genes": 35}
