import csv
import json
from pathlib import Path

import pytest

from bionexus.decisions import S3_REVIEW_SCHEMA
from bionexus.engine.evidence import extract_geo_proposals
from bionexus.engine.project import ProjectError, load_project, run_project, verify_run
from bionexus.provenance import sha256_file


def pin(path):
    return {"path": str(path), "sha256": sha256_file(path)}


def write(path, text):
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def workflow(tmp_path):
    fixtures = Path(__file__).resolve().parents[2] / "data/derived/development"
    expected = {
        "GSE54456": "0799496ec59383a77841dfa5f5b270614e21db5971c821d1afc6803e9ac38ada",
        "GSE67785": "f24c0b25c326bbad1926befeb86b7baacf42ea6823425110fadd2e4b053e6c6a",
    }
    gene = "ENSG00000000001"
    annotation = write(tmp_path / "annotation.tsv", f"gene_id\tgene_name\n{gene}\tTEST\n")
    doc = {"schema": "bionexus.project.v1", "data_class": "synthetic", "mode": "assess",
           "annotation": {**pin(annotation), "release": "synthetic"}, "studies": []}
    evidence = {}
    for label, acc, space, n in (("A3", "GSE54456", "RPKM", 3), ("A6", "GSE67785", "FPKM", 2)):
        source = fixtures / acc / "sample_metadata_from_series_matrix.tsv"
        assert sha256_file(source) == expected[acc]
        with source.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f, delimiter="\t")
            samples = [next(reader)["!Sample_geo_accession"] for _ in range(n)]
        matrix = write(tmp_path / f"{label}_matrix.tsv",
                       "gene_id\t" + "\t".join(samples) + "\n" + gene + "\t" + "\t".join(["2.5"] * n) + "\n")
        metadata = write(tmp_path / f"{label}_meta.tsv", "sample_id\ttissue\tcondition\n" +
                         "".join(f"{gsm}\t{'' if label == 'A3' and i == 0 else 'skin'}\tcase\n"
                                 for i, gsm in enumerate(samples)))
        doc["studies"].append(dict(
            study_id=label, matrix=pin(matrix), metadata=pin(metadata),
            representation=space, representation_citation="synthetic fixture",
            quantifier_family="synthetic", universe_citation="synthetic complete universe",
            id_namespace="ensembl_gene", s3_evidence={"source": pin(source)}))
        evidence[label] = extract_geo_proposals(
            source, study=label, matrix_sha256=sha256_file(matrix), metadata_sha256=sha256_file(metadata),
            source_sha256=expected[acc])
    return doc, evidence


def save_project(tmp_path, doc):
    return write(tmp_path / "project.json", json.dumps(doc))


def add_review(tmp_path, study, proposal, *, status="approved", **wrong_scope):
    binding = proposal.binding()
    receipt = write(tmp_path / f"{study['study_id']}_{proposal.component}.json", json.dumps(dict(
        schema=S3_REVIEW_SCHEMA, status=status, reviewer="owner",
        reviewed_at="2026-12-07T00:00:00Z", binding={**binding, **wrong_scope})))
    artifact = pin(receipt)
    study["s3_evidence"].setdefault("reviews", []).append({
        "proposal_sha256": binding["proposal_sha256"], "receipt": artifact,
    })
    return artifact["sha256"]


def find(evidence, space, component="quantification_approach"):
    return next(p for p in evidence.proposals if p.value_space == space and p.component == component)


def test_prescribed_geo_fixtures_draft_review_and_ranked_questions(tmp_path, workflow):
    doc, evidence = workflow
    a3 = find(evidence["A3"], None)
    a6 = find(evidence["A6"], "FPKM")
    assert a3.claim.value == "Sum of exon read counts per gene"
    normalization = find(evidence["A3"], "RPKM", "gene_level_value_calculation_normalization")
    assert normalization.claim.value == "RPKM"
    assert {cell[0] for cell in normalization.observations} == {"!Sample_data_processing.3"}
    assert all("normalized to" in cell[3] and "(RPKM)" in cell[3]
               for cell in normalization.observations)
    assert normalization.sample_ids == a3.sample_ids
    assert not any(p.component == a3.component and p.value_space is not None
                   for p in evidence["A3"].proposals)
    assert next(p for p in evidence["A3"].proposals if p.component == "library_preparation").claim.value == "Illumina mRNA-Seq kit"
    assert a6.claim.value == "Cufflinks 2.2.1 FPKM"
    assert a3.binding()["source_sha256"] == doc["studies"][0]["s3_evidence"]["source"]["sha256"]
    assert a6.binding()["source_sha256"] == doc["studies"][1]["s3_evidence"]["source"]["sha256"]
    assert {cell[0] for cell in a3.observations} == {"!Sample_data_processing.2"}
    assert {cell[0] for cell in a6.observations} == {"!Sample_data_processing.5"}
    assert {cell[0] for cell in find(evidence["A6"], "counts").observations} == {
        "!Sample_data_processing.4",
    }
    assert all("Cufflinks (version 2.2.1)" in cell[3] for cell in a6.observations)
    assert {cell[2] for cell in a6.observations} == set(a6.sample_ids)
    assert len(a3.sample_ids) == 174 and len(a6.sample_ids) == 28
    assert find(evidence["A6"], "counts").claim.value == "HTSeq 0.5.4p3 counts"
    assert find(evidence["A6"], "FPKM", "gene_level_value_calculation_normalization").claim.value == "FPKM"
    path = save_project(tmp_path, doc)
    draft = load_project(path, tmp_path / "draft")
    assert all(not u.j02_claims for u in draft["uploads"])
    assert all(p["status"] == "unreviewed" for item in draft["inputs"]
               for p in item["s3_evidence"]["proposals"])
    draft_code, draft_result = run_project(path, tmp_path / "draft_run")
    assert draft_code == 0 and draft_result["pairs"]
    assert any("J02-P1.quantification_approach" in q.get("open_findings", [])
               for q in draft_result["questions"])
    trust = {add_review(tmp_path, study, proposal): "owner"
             for study, proposal in zip(doc["studies"], (a3, a6))}
    path = save_project(tmp_path, doc)
    with pytest.raises(ProjectError, match="not authorized"):
        load_project(path, tmp_path / "untrusted")
    target = tmp_path / "reviewed"
    reviewed = load_project(path, target, trusted_s3_reviews=trust)
    assert [u.j02_claims["J02-P1:quantification_approach"].value for u in reviewed["uploads"]] == [
        a3.claim.value, a6.claim.value,
    ]
    code, result = run_project(path, target, trusted_s3_reviews=trust)
    assert code == 0 and verify_run(target)["passed"]
    pair, = result["pairs"].values()
    finding = next(r for r in pair.records if r.check_id == "J02-P1.quantification_approach")
    assert a3.claim.value in json.dumps(finding.evidence)
    assert a6.claim.value in json.dumps(finding.evidence)
    assert finding.outcome.value in {"need_fact", "need_decision"}
    questions = result["questions"]
    counts = [q["samples_unlocked"] for q in questions]
    assert len(set(counts)) >= 2 and counts == sorted(counts, reverse=True)
    assert [q["rank"] for q in questions] == list(range(1, len(questions) + 1))
    assert any(any("gene_level_value_calculation_normalization" in check
                   for check in q.get("open_findings", [])) for q in questions)
    assert not list(target.rglob("integrated_matrix.tsv"))
    receipt = Path(doc["studies"][0]["s3_evidence"]["reviews"][0]["receipt"]["path"])
    receipt.write_text("tampered", encoding="utf-8")
    assert not verify_run(target)["passed"]


@pytest.mark.parametrize("status", ["rejected", "unresolved"])
def test_nonapproval_leaves_claim_out(tmp_path, workflow, status):
    doc, evidence = workflow
    add_review(tmp_path, doc["studies"][0], find(evidence["A3"], None), status=status)
    reviewed = load_project(save_project(tmp_path, doc), tmp_path / "out")
    assert not reviewed["uploads"][0].j02_claims
    assert reviewed["inputs"][0]["s3_evidence"]["reviews"][0]["status"] == status


@pytest.mark.parametrize("problem,message", [
    ("stale", "stale"),
    ("wrong_scope", "exact proposal and scope"),
    ("wrong_scale", "value space"),
    ("other_claim", "cannot be combined"),
    ("unpinned", "explicit matrix and metadata pins"),
])
def test_s3_scope_refusals(tmp_path, workflow, problem, message):
    doc, evidence = workflow
    study = doc["studies"][1]
    proposal = find(evidence["A6"], "counts" if problem == "wrong_scale" else "FPKM")
    overrides = {"purpose": "J02-P2"} if problem == "wrong_scope" else {}
    review = add_review(tmp_path, study, proposal, **overrides)
    if problem == "stale":
        study["s3_evidence"]["reviews"][0]["proposal_sha256"] = "f" * 64
    if problem == "other_claim":
        study["j02_claims"] = {}
    if problem == "unpinned":
        study["matrix"].pop("sha256")
    with pytest.raises(ProjectError, match=message):
        load_project(save_project(tmp_path, doc), tmp_path / "out", trusted_s3_reviews={review: "owner"})



def test_changed_geo_source_invalidates_old_approval(tmp_path, workflow):
    doc, evidence = workflow
    study = doc["studies"][0]
    proposal = find(evidence["A3"], None)
    review = add_review(tmp_path, study, proposal)
    original = Path(study["s3_evidence"]["source"]["path"])
    changed = tmp_path / original.name
    changed.write_bytes(original.read_bytes().replace(
        b"reads with less than 3 mismatches", b"reads with less than 4 mismatches"))
    assert sha256_file(changed) != sha256_file(original)
    study["s3_evidence"]["source"] = pin(changed)
    with pytest.raises(ProjectError, match="stale"):
        load_project(save_project(tmp_path, doc), tmp_path / "out",
                     trusted_s3_reviews={review: "owner"})


def test_draft_is_not_a_legacy_assessor_claim(tmp_path, workflow):
    doc, evidence = workflow
    study = doc["studies"][0]
    proposal = find(evidence["A3"], None)
    study.pop("s3_evidence")
    study["j02_claims"] = {
        "J02-P1:quantification_approach": {**proposal.binding(), "status": proposal.status},
    }
    with pytest.raises(ProjectError, match="unknown key"):
        load_project(save_project(tmp_path, doc), tmp_path / "out")
