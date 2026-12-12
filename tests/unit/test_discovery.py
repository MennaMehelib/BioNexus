"""Offline unit tests for BioNexus V1 automated discovery, inspection, references, and project persistence."""

from __future__ import annotations

import gzip
import io
import json
import urllib.error
from pathlib import Path

import pytest

from bionexus.engine.discovery import (
    FORBIDDEN_ACCESSIONS,
    DiscoveryError,
    ReferenceVerificationError,
    build_additional_info_requests,
    build_j02_claims_from_discovery,
    detect_cross_study_triggers,
    discover_geo_sra_for_study,
    discover_study_evidence,
    ensure_default_human_reference,
    inspect_uploaded_study,
    list_pinned_references,
    parse_sra_experiment_xml,
    resolve_pinned_reference,
)
import bionexus.engine.discovery.references as ref_mod
from bionexus.engine.project import ProjectError, load_project
from bionexus.provenance import sha256_file


def _gz_bytes(text: str) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb") as gz:
        gz.write(text.encode("utf-8"))
    return buf.getvalue()


def test_inspect_uploaded_study_4layer_and_namespace(tmp_path: Path):
    # Filtered TPM with decimals & col sum < 1e6 + Entrez GeneIDs + NCBI filename
    mat = tmp_path / "GSE999001_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz"
    mat.write_bytes(_gz_bytes(
        "GeneID\tGSM10001\tGSM10002\n"
        "7157\t250000.5\t300000.25\n"
        "1956\t250000.5\t200000.75\n"
    ))
    meta = tmp_path / "meta.tsv"
    meta.write_text(
        "gsm_id\torgan\tdisease_group\tcell_line\n"
        "GSM10001\tlung\tWT\tH1975 cell line\n"
        "GSM10002\tlung\tKD\tH1975 cell line\n",
        encoding="utf-8",
    )
    insp = inspect_uploaded_study(matrix_path=mat, metadata_path=meta, study_id="GSE999001")
    m = insp["matrix"]
    md = insp["metadata"]
    assert m["namespace"]["suggested"] == "entrez_gene"
    assert m["observed_numeric_properties"]["has_decimals"] is True
    assert m["observed_numeric_properties"]["all_integer_like"] is False
    assert m["observed_numeric_properties"]["column_sum_median"] == pytest.approx(500001.0)
    assert m["inferred_representation_hint"]["suggested"] == "TPM"
    assert m["inferred_representation_hint"]["filtered_tpm_possible"] is True
    assert m["inferred_representation_hint"]["is_definitive_proof"] is False
    assert m["matrix_provenance_status"] == "ncbi_geo_rnaseq_counts_reprocessed"
    assert md["suggested_sample_column"] == "gsm_id"
    assert md["suggested_tissue_column"] == "organ"
    assert md["suggested_condition_column"] == "disease_group"
    assert md["biological_model_hint"] == "cell_line"
    assert md["cell_line_hint"] == "H1975"
    assert "GSE999001" in insp["accessions"]["gse"]
    assert set(insp["accessions"]["gsm"]) == {"GSM10001", "GSM10002"}

    # Negatives suggest log_scale_suspected without claiming definitive proof
    neg_mat = tmp_path / "log_vals.tsv"
    neg_mat.write_text(
        "gene_id\tS1\tS2\n"
        "ENSG00000141510\t-1.2\t3.4\n"
        "ENSG00000146648\t0.5\t2.1\n",
        encoding="utf-8",
    )
    neg_insp = inspect_uploaded_study(matrix_path=neg_mat, study_id="NEG")
    assert neg_insp["matrix"]["namespace"]["suggested"] == "ensembl_gene"
    assert neg_insp["matrix"]["observed_numeric_properties"]["has_negatives"] is True
    assert neg_insp["matrix"]["inferred_representation_hint"]["suggested"] == "log_scale_suspected"


def test_denylist_enforcement():
    for acc in sorted(FORBIDDEN_ACCESSIONS)[:3]:
        with pytest.raises(DiscoveryError, match="restricted accession"):
            discover_geo_sra_for_study(gse=acc, allow_network=False)


def test_geo_sra_coverage_split_and_author_quarantine(tmp_path: Path):
    # Series has 3 GSM samples; SRA RunInfo covers 3/3 GSM->SRX->SRR; matrix has 2/3 samples!
    series_txt = "\n".join([
        "!Series_title\tMock Study",
        "!Series_relation\tBioProject: https://www.ncbi.nlm.nih.gov/bioproject/PRJNA999001",
        "!Sample_geo_accession\tGSM800001\tGSM800002\tGSM800003",
        "!Sample_title\ts1\ts2\ts3",
        "!Sample_source_name_ch1\tblood\tblood\tblood",
        "!Sample_relation\tSRA: https://www.ncbi.nlm.nih.gov/sra?term=SRX800001\tSRA: https://www.ncbi.nlm.nih.gov/sra?term=SRX800002\tSRA: https://www.ncbi.nlm.nih.gov/sra?term=SRX800003",
        "!Sample_data_processing\tRSEM hg19 author pipeline\tRSEM hg19 author pipeline\tRSEM hg19 author pipeline",
    ]) + "\n"
    runinfo_csv = (
        "Run,Experiment,SampleName,LibraryLayout,LibrarySelection,LibraryStrategy,Model,Platform,avgLength\n"
        "SRR800001,SRX800001,GSM800001,PAIRED,cDNA,RNA-Seq,Illumina NovaSeq 6000,ILLUMINA,300\n"
        "SRR800002,SRX800002,GSM800002,PAIRED,cDNA,RNA-Seq,Illumina NovaSeq 6000,ILLUMINA,300\n"
        "SRR800003,SRX800003,GSM800003,PAIRED,cDNA,RNA-Seq,Illumina NovaSeq 6000,ILLUMINA,300\n"
    )
    efetch_xml = """<EXPERIMENT_PACKAGE_SET>
      <EXPERIMENT_PACKAGE><EXPERIMENT accession="SRX800001"><DESIGN><LIBRARY_DESCRIPTOR><LIBRARY_LAYOUT><PAIRED/></LIBRARY_LAYOUT></LIBRARY_DESCRIPTOR><SPOT_DESCRIPTOR><SPOT_DECODE_SPEC>
        <READ_SPEC><READ_INDEX>0</READ_INDEX><READ_CLASS>Application Read</READ_CLASS><READ_TYPE>Forward</READ_TYPE><BASE_COORD>1</BASE_COORD></READ_SPEC>
        <READ_SPEC><READ_INDEX>1</READ_INDEX><READ_CLASS>Application Read</READ_CLASS><READ_TYPE>Reverse</READ_TYPE><BASE_COORD>151</BASE_COORD></READ_SPEC>
      </SPOT_DECODE_SPEC></SPOT_DESCRIPTOR></DESIGN></EXPERIMENT></EXPERIMENT_PACKAGE>
    </EXPERIMENT_PACKAGE_SET>"""

    def mock_fetcher(url: str) -> tuple[bytes, str]:
        if "series_matrix.txt.gz" in url:
            return _gz_bytes(series_txt), "application/x-gzip"
        if "runinfo" in url:
            return runinfo_csv.encode("utf-8"), "text/csv"
        if "efetch.fcgi" in url:
            return efetch_xml.encode("utf-8"), "text/xml"
        if "rnaseq_counts" in url:
            raise urllib.error.URLError("no rnaseq_counts archive in mock")
        raise AssertionError(f"unexpected URL {url}")

    mat = tmp_path / "GSE999002_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz"
    mat.write_bytes(_gz_bytes("GeneID\tGSM800001\tGSM800002\n7157\t500000.0\t500000.0\n1956\t500000.0\t500000.0\n"))

    disc = discover_study_evidence(
        study_id="GSE999002",
        matrix_path=mat,
        cache_dir=tmp_path / "cache",
        allow_network=True,
        fetch_read_spec=True,
        fetcher=mock_fetcher,
    )
    dp = disc["discovery_provenance"]
    assert dp["sra_run_coverage"]["matched"] == 3
    assert dp["sra_run_coverage"]["total_geo_samples"] == 3
    qcov = dp["quantified_matrix_coverage"]
    assert qcov["matched_matrix_gsm"] == 2
    assert qcov["total_geo_samples"] == 3
    assert qcov["excluded_samples"][0]["gsm"] == "GSM800003"
    assert qcov["excluded_samples"][0]["reason"] == "unverified_upstream_exclusion"

    # Author !Sample_data_processing (RSEM hg19) must NOT be attributed to NCBI-reprocessed matrix
    assert dp["author_pipeline_quarantined"] is True
    assert "quantification_approach" not in disc["j02_claims"]
    assert dp["read_spec_verified"] is True
    assert "2 x 150 bp (PAIRED)" in disc["j02_claims"]["read_length"]["value"]
    assert disc["j02_claims"]["read_length"]["complete"] is True


def test_paired_read_length_never_guessed_without_read_spec():
    # NCBI SRA <RUN><Statistics nreads="2"><Read average="150"/>...</Statistics> also verifies mate read length
    stats_xml = b"""<EXPERIMENT_PACKAGE_SET>
      <EXPERIMENT_PACKAGE>
        <EXPERIMENT accession="SRX777"><DESIGN><LIBRARY_DESCRIPTOR><LIBRARY_LAYOUT><PAIRED/></LIBRARY_LAYOUT></LIBRARY_DESCRIPTOR></DESIGN></EXPERIMENT>
        <RUN_SET><RUN accession="SRR777"><Statistics nreads="2"><Read index="0" average="150"/><Read index="1" average="150"/></Statistics></RUN></RUN_SET>
      </EXPERIMENT_PACKAGE>
    </EXPERIMENT_PACKAGE_SET>"""
    parsed_stats = parse_sra_experiment_xml(stats_xml)
    assert parsed_stats["summary"]["read_spec_verified"] is True
    assert "2 x 150 bp (PAIRED; SRA Run Statistics)" in parsed_stats["summary"]["mate_structures"]

    # Network blocks efetch XML with reCAPTCHA -> paired avgLength=300 must remain unverified/incomplete
    series_txt = (
        "!Series_title\tMock Paired\n"
        "!Series_relation\tBioProject: PRJNA999002\n"
        "!Sample_geo_accession\tGSM800010\n"
        "!Sample_relation\tSRA: https://www.ncbi.nlm.nih.gov/sra?term=SRX800010\n"
    )
    runinfo_csv = (
        "Run,Experiment,SampleName,LibraryLayout,LibrarySelection,LibraryStrategy,Model,Platform,avgLength\n"
        "SRR800010,SRX800010,GSM800010,PAIRED,cDNA,RNA-Seq,Illumina NovaSeq 6000,ILLUMINA,300\n"
    )

    def captcha_efetch(url: str) -> tuple[bytes, str]:
        if "series_matrix" in url:
            return _gz_bytes(series_txt), "application/x-gzip"
        if "runinfo" in url:
            return runinfo_csv.encode("utf-8"), "text/csv"
        return b"<html><body><div class='g-recaptcha'>Verify you are human</div></body></html>", "text/html"

    res = discover_geo_sra_for_study(
        gse="GSE999003",
        matrix_sample_ids=["GSM800010"],
        allow_network=True,
        fetch_read_spec=True,
        fetcher=captcha_efetch,
    )
    ef_rec = [s for s in res["sources_checked"] if "efetch.fcgi" in s["url"]][0]
    assert ef_rec["status"] == "unavailable_source_blocked"
    claims_out = build_j02_claims_from_discovery({"matrix": {}}, res)
    rl = claims_out["j02_claims"]["read_length"]
    assert rl["complete"] is False
    assert "unverified" in rl["value"]
    assert "150" not in rl["value"]


def test_network_failure_and_references_catalog(tmp_path: Path, monkeypatch):
    def broken_fetch(url: str) -> tuple[bytes, str]:
        raise urllib.error.URLError("offline test error")

    res = discover_geo_sra_for_study(gse="GSE999004", allow_network=True, fetcher=broken_fetch)
    assert res["sources_checked"][0]["status"] == "unavailable"

    # Unverified SHA-256 must fail safely in both catalog and ensure_default_human_reference
    ann = tmp_path / "Human.GRCh38.p13.annot.tsv.gz"
    ann_gz = _gz_bytes("GeneID\tSymbol\tEnsemblGeneID\n7157\tTP53\tENSG00000141510\n")
    ann.write_bytes(ann_gz)
    refs_bad = list_pinned_references(extra_dirs=[tmp_path], include_default_dirs=False)
    assert len(refs_bad) == 1
    assert refs_bad[0]["status"] == "verification_failed"
    with pytest.raises(ReferenceVerificationError, match="SHA-256 mismatch"):
        resolve_pinned_reference("ncbi_human_grch38_p13", extra_dirs=[tmp_path], include_default_dirs=False)

    # Fresh-install automatic retrieval verifies SHA-256 before writing cache
    expected_sha = sha256_file(ann)
    monkeypatch.setitem(ref_mod._KNOWN_REFERENCES[0], "expected_sha256", expected_sha)

    cache_bad = tmp_path / "cache_bad"
    with pytest.raises(ReferenceVerificationError, match="SHA-256 verification"):
        ensure_default_human_reference(
            cache_dir=cache_bad,
            include_default_dirs=False,
            allow_network=True,
            fetcher=lambda _url: _gz_bytes("GeneID\tSymbol\tEnsemblGeneID\n999\tBAD\tENSG0\n"),
        )
    assert not (cache_bad / "Human.GRCh38.p13.annot.tsv.gz").exists()

    cache_ok = tmp_path / "cache_ok"
    got = ensure_default_human_reference(
        cache_dir=cache_ok,
        include_default_dirs=False,
        allow_network=True,
        fetcher=lambda _url: ann_gz,
    )
    assert got["verification_status"] == "verified_sha256"
    assert got["source_mode"] == "retrieved_and_verified"
    assert got["sha256"] == expected_sha
    assert got["assembly"] == "GRCh38.p13"

    # Subsequent call reuses locally verified cache file
    got2 = ensure_default_human_reference(cache_dir=cache_ok, include_default_dirs=False, allow_network=False)
    assert got2["source_mode"] == "local_verified"
    assert got2["sha256"] == expected_sha

    # Tampered local cache fails safely
    (cache_ok / "Human.GRCh38.p13.annot.tsv.gz").write_bytes(_gz_bytes("tampered"))
    with pytest.raises(ReferenceVerificationError, match="SHA-256 mismatch"):
        ensure_default_human_reference(cache_dir=cache_ok, include_default_dirs=False, allow_network=False)


def test_project_json_roundtrip_package1_fields(tmp_path: Path):
    ann = tmp_path / "ann.tsv"
    ann.write_text("gene_id\tgene_name\nENSG00000000001\tG1\nENSG00000000002\tG2\n", encoding="utf-8")
    m1 = tmp_path / "s1.tsv"
    m1.write_text("gene_id\ts1\nENSG00000000001\t500000.0\nENSG00000000002\t500000.0\n", encoding="utf-8")
    md1 = tmp_path / "m1.tsv"
    md1.write_text("sample_id\ttissue\tcondition\ns1\tlung\tWT\n", encoding="utf-8")

    proj_path = tmp_path / "proj.json"
    proj_doc = {
        "schema": "bionexus.project.v1",
        "data_class": "user",
        "mode": "assess",
        "space": "SP-T",
        "annotation": {"path": str(ann), "release": "test-r1", "sha256": sha256_file(ann)},
        "studies": [{
            "study_id": "S1",
            "matrix": {"path": str(m1), "sha256": sha256_file(m1)},
            "metadata": {"path": str(md1), "sha256": sha256_file(md1)},
            "representation": "TPM",
            "id_namespace": "ensembl_gene",
            "filtered_tpm_universe": True,
            "biological_model_type": "cell_line",
            "cell_line_or_model": "H1975",
            "estimand_class": "E2",
            "counting_semantics": {"counting_unit": "gene", "feature_definition": "exon_union"},
            "representation_verification_layer": "user_confirmed",
            "matrix_provenance_status": "user_uploaded_matrix",
            "effective_length_class": "salmon_effective_length",
            "r5_diagnostics_override": {"low_mapping_rate": False},
            "policy_triggers": {"same_selection_class_diff_kit": True},
            "discovery_provenance": {"gse": "GSE999001"},
        }],
    }
    proj_path.write_text(json.dumps(proj_doc, indent=2), encoding="utf-8")
    loaded = load_project(proj_path, tmp_path / "out")
    u = loaded["uploads"][0]
    assert u.filtered_tpm_universe is True
    assert u.biological_model_type == "cell_line"
    assert u.cell_line_or_model == "H1975"
    assert u.estimand_class == "E2"
    assert u.counting_semantics == {"counting_unit": "gene", "feature_definition": "exon_union"}
    assert u.representation_verification_layer == "user_confirmed"
    assert u.effective_length_class == "salmon_effective_length"
    assert u.policy_triggers == {"same_selection_class_diff_kit": True}
    assert loaded["inputs"][0]["discovery_provenance"] == {"gse": "GSE999001"}

    # Invalid boolean type for filtered_tpm_universe fails closed
    bad_doc = json.loads(json.dumps(proj_doc))
    bad_doc["studies"][0]["filtered_tpm_universe"] = "yes"
    proj_path.write_text(json.dumps(bad_doc), encoding="utf-8")
    with pytest.raises(ProjectError, match="filtered_tpm_universe must be a boolean"):
        load_project(proj_path, tmp_path / "out_bad")


def test_unknown_scale_never_guessed_and_authoritative_sha256_verification(tmp_path: Path):
    # 1. Generic matrix with TPM-like column sums (1e6) must stay unknown/unavailable without authoritative source
    mat = tmp_path / "looks_like_tpm.tsv"
    mat.write_text("gene_id\tS1\tS2\nENSG00000000001\t500000.0\t500000.0\nENSG00000000002\t500000.0\t500000.0\n", encoding="utf-8")
    disc_generic = discover_study_evidence(study_id="GEN1", matrix_path=mat, allow_network=False)
    assert disc_generic["verified_representation"] == "unknown"
    assert disc_generic["representation_verification_layer"] == "unavailable"
    assert "gene_level_value_calculation_normalization" not in disc_generic["j02_claims"]
    assert disc_generic["default_purpose"]["id"] == "exploratory_analysis_and_pattern_discovery"
    assert build_additional_info_requests([{
        "study_id": "GEN1",
        "representation": "unknown",
        "representation_verification_layer": "unavailable",
        "inspection": disc_generic["inspection"],
        "discovery_provenance": disc_generic["discovery_provenance"],
        "j02_claims": disc_generic["j02_claims"],
        "policy_triggers": disc_generic["policy_triggers"],
    }]) == []

    # 2. Spoofed NCBI filename whose bytes do NOT match authoritative NCBI SHA-256 must NOT guess TPM
    raw_dir = tmp_path / "auth_raw"
    raw_dir.mkdir()
    auth_bytes = _gz_bytes("GeneID\tGSM700001\tGSM700002\n7157\t500000.0\t500000.0\n1956\t500000.0\t500000.0\n")
    (raw_dir / "GSE999005_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz").write_bytes(auth_bytes)
    spoof_bytes = _gz_bytes("GeneID\tGSM700001\tGSM700002\n7157\t10.0\t20.0\n1956\t30.0\t40.0\n")
    spoof_path = tmp_path / "GSE999005_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz"
    spoof_path.write_bytes(spoof_bytes)

    disc_spoof = discover_study_evidence(
        study_id="GSE999005",
        matrix_path=spoof_path,
        local_search_dirs=[raw_dir],
        allow_network=False,
    )
    assert disc_spoof["verified_representation"] == "unknown"
    assert disc_spoof["representation_verification_layer"] == "unavailable"

    # 3. Byte-for-byte SHA-256 match against authoritative NCBI cache verifies TPM cleanly
    real_path = tmp_path / "uploaded_real_tpm.tsv.gz"
    real_path.write_bytes(auth_bytes)
    disc_ok = discover_study_evidence(
        study_id="GSE999005",
        matrix_path=real_path,
        gse="GSE999005",
        local_search_dirs=[raw_dir],
        allow_network=False,
    )
    assert disc_ok["verified_representation"] == "TPM"
    assert disc_ok["representation_verification_layer"] == "source_verified"
    assert disc_ok["j02_claims"]["gene_level_value_calculation_normalization"]["value"] == "TPM"

    # 4. Contradiction between user declaration ('counts') and authoritative NCBI ('TPM') flags scale_contradicted
    disc_contra = discover_study_evidence(
        study_id="GSE999005",
        matrix_path=real_path,
        gse="GSE999005",
        declared_representation="counts",
        local_search_dirs=[raw_dir],
        allow_network=False,
    )
    assert disc_contra["policy_triggers"].get("scale_contradicted") is True

    # 5. Layout/read-length disparity routes to exploratory_limitation without user prompt
    st_left = {
        "study_id": "SL",
        "representation": "TPM",
        "representation_verification_layer": "source_verified",
        "j02_claims": {
            "library_layout": {"value": "SINGLE"},
            "read_length": {"value": "1 x 50 bp (SINGLE; SRA Run Statistics)"},
        },
        "policy_triggers": {},
    }
    st_right = {
        "study_id": "SR",
        "representation": "TPM",
        "representation_verification_layer": "source_verified",
        "j02_claims": {
            "library_layout": {"value": "PAIRED"},
            "read_length": {"value": "2 x 150 bp (PAIRED; SRA Run Statistics)"},
        },
        "policy_triggers": {},
    }
    trigs = detect_cross_study_triggers([st_left, st_right])
    assert trigs["SL"]["layout_length_trigger"] == "exploratory_limitation"
    assert build_additional_info_requests([st_left, st_right]) == []
