import hashlib
import json

import pytest

from bionexus.decisions import S3_REVIEW_SCHEMA, verify_s3_review
from bionexus.engine.evidence import extract_geo_proposals


def _extract(path, body):
    path.write_text(body, encoding="utf-8")
    return extract_geo_proposals(
        path, study="example", matrix_sha256="a" * 64, metadata_sha256="b" * 64,
        source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )


def test_repeated_empty_and_conflicting_fields_are_retained(tmp_path):
    path = tmp_path / "geo.tsv"
    body = (
        "!Sample_geo_accession\t!Sample_data_processing\t!Sample_data_processing.2\n"
        "GSM1\tCufflinks (version 2.2.1) was used to calculate values (FPKM)\t\n"
        "GSM2\tCufflinks (version 2.1) was used to calculate values (FPKM)\t\n"
    )
    evidence = _extract(path, body)
    proposal = next(p for p in evidence.proposals if p.component == "quantification_approach")
    assert proposal.status == "unreviewed"
    assert proposal.claim.conflicting_evidence == ("Cufflinks 2.1 FPKM", "Cufflinks 2.2.1 FPKM")
    assert not proposal.claim.complete
    assert proposal.binding()["source_name"] == "geo.tsv"
    assert [(field, column, gsm) for field, column, gsm, _ in proposal.observations] == [
        ("!Sample_data_processing", 1, "GSM1"),
        ("!Sample_data_processing", 1, "GSM2"),
    ]
    assert evidence.observations[1] == ("!Sample_data_processing.2", 2, "GSM1", "")
    assert evidence == _extract(path, body)
    assert proposal.binding() == _extract(path, body).proposals[1].binding()
    with pytest.raises(ValueError, match="source hash mismatch"):
        extract_geo_proposals(path, study="example", matrix_sha256="a" * 64,
                              metadata_sha256="b" * 64, source_sha256="c" * 64)


def test_exon_count_aggregation_alone_does_not_establish_value_space(tmp_path):
    source = "The expression of a gene is the sum of read counts of all exons in a gene."
    evidence = _extract(
        tmp_path / "geo.tsv",
        f"!Sample_geo_accession\t!Sample_data_processing.2\nGSM1\t{source}\n",
    )
    proposal, = evidence.proposals
    assert proposal.component == "quantification_approach"
    assert proposal.claim.value == "Sum of exon read counts per gene"
    assert proposal.value_space is None
    assert proposal.binding()["value_space"] is None
    assert proposal.observations == (("!Sample_data_processing.2", 1, "GSM1", source),)


def test_empty_and_absent_evidence_produce_no_claims(tmp_path):
    path = tmp_path / "geo.tsv"
    evidence = _extract(path, "!Sample_geo_accession\t!Sample_extract_protocol_ch1\nGSM1\t\n")
    assert evidence.observations == (("!Sample_extract_protocol_ch1", 1, "GSM1", ""),)
    assert not evidence.proposals
    assert not _extract(path, "!Sample_geo_accession\nGSM1\n").observations


@pytest.mark.parametrize("body", [
    "!Sample_geo_accession\nGSM1\nGSM1\n",
    "!Sample_geo_accession\nsubject1\n",
    "!Sample_title\nname\n",
])
def test_invalid_sample_scope_is_refused(tmp_path, body):
    with pytest.raises(ValueError):
        _extract(tmp_path / "geo.tsv", body)


@pytest.mark.parametrize("status", ["approved", "rejected", "unresolved"])
def test_review_requires_exact_binding_pin_and_external_authority(tmp_path, status):
    proposal, = _extract(
        tmp_path / "geo.tsv",
        "!Sample_geo_accession\t!Sample_extract_protocol_ch1\n"
        "GSM1\tLibraries were prepared using the Illumina mRNA-Seq kit.\n",
    ).proposals
    binding = proposal.binding()
    path = tmp_path / "review.json"
    doc = dict(schema=S3_REVIEW_SCHEMA, status=status, reviewer="owner",
               reviewed_at="2026-12-07T00:00:00Z", binding=binding)
    path.write_text(json.dumps(doc), encoding="utf-8")
    pin = hashlib.sha256(path.read_bytes()).hexdigest()
    assert verify_s3_review(path, pin, binding, {pin: "owner"}) == doc
    if status == "approved":
        with pytest.raises(ValueError, match="not authorized"):
            verify_s3_review(path, pin, binding, {pin: "somebody else"})
    for key, value in {
        "study": "other", "purpose": "J02-P2", "component": "source_annotation",
        "sample_ids": ["GSM2"], "matrix_sha256": "e" * 64, "metadata_sha256": "f" * 64,
        "source_sha256": "a" * 64, "source_name": "other.tsv",
    }.items():
        with pytest.raises(ValueError, match="scope"):
            verify_s3_review(path, pin, {**binding, key: value}, {pin: "owner"})
    with pytest.raises(ValueError, match="hash mismatch"):
        verify_s3_review(path, "d" * 64, binding, {})


@pytest.mark.parametrize("body", ['{"status":"rejected","status":"approved"}', '{"status":NaN}'])
def test_ambiguous_or_non_json_receipt_fails_closed(tmp_path, body):
    path = tmp_path / "review.json"
    path.write_text(body, encoding="utf-8")
    pin = hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="invalid S3 review JSON"):
        verify_s3_review(path, pin, {}, {pin: "owner"})
