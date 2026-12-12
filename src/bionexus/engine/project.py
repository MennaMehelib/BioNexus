"""Project-file orchestrator for the general engine (stage S2).

A project file (JSON, schema ``bionexus.project.v1``) names the uploads, the pinned
annotation, optional approved metadata decisions and J-02 claims files. The
orchestrator validates it, pins every input by SHA-256, derives the per-sample
metadata ledger from approved decisions (never by inference), runs the engine
in ``integrate`` or ``assess`` mode, and writes one run directory with a manifest
that ``verify_run`` can re-check.

Real-data guard: a project with ``data_class: "real"`` in ``integrate`` mode is
refused unless an explicit Owner authorization text is supplied; it is recorded
in the manifest.
"""

from __future__ import annotations

import csv
import dataclasses
import json
import shutil
from pathlib import Path
from typing import Mapping

import pandas as pd

from ..decisions import verify_s3_review
from ..j02 import ComponentClaim
from ..provenance import sha256_file
from .evidence import extract_geo_proposals
from .parse import read_matrix
from .model import PinnedAnnotation, StudyUpload
from .run import run_space_project

SCHEMA = "bionexus.project.v1"
CLAIMS_SCHEMA = "bionexus.j02_claims.v1"

EXIT_OK = 0                 # at least one group integrated (or assess completed) and verified
EXIT_INTERNAL = 1           # unexpected failure, including a V-01 failure
EXIT_INVALID = 2            # invalid project, missing file, input hash mismatch
EXIT_NO_GROUP = 3           # valid run, but no group passed the gates: no matrix produced
EXIT_UNAUTHORIZED = 4       # real-data integration without Owner authorization
EXIT_VERIFY_FAILED = 5      # verify-run found a mismatch

_TOP_KEYS = {"schema", "data_class", "mode", "space", "offset_c_T", "offset_c_P", "annotation", "studies",
             "description"}
_STUDY_KEYS = {
    "study_id", "matrix", "metadata", "representation", "representation_citation",
    "id_namespace", "quantifier_family", "universe_citation", "read_assignment",
    "read_assignment_citation", "j02_claims", "j02_claims_file", "s3_evidence",
    "filtered_tpm_universe", "biological_model_type", "cell_line_or_model",
    "estimand_class", "counting_semantics", "representation_verification_layer",
    "matrix_provenance_status", "effective_length_class", "r5_diagnostics_override",
    "policy_triggers", "discovery_provenance",
}
_FILE_KEYS = {"path", "sha256"}
_META_KEYS = {"path", "sha256", "sample_column", "tissue_column", "condition_column", "donor_column", "decisions"}
_ANN_KEYS = {"path", "sha256", "release", "gene_id_column", "symbol_column", "entrez_column"}
_CLAIM_FIELDS = {f.name for f in dataclasses.fields(ComponentClaim)}
_TUPLE_FIELDS = {f.name for f in dataclasses.fields(ComponentClaim)
                 if str(f.type).startswith("tuple")}


_RESERVED_ACCESSIONS = frozenset({
    "GSE13355", "GSE30999", "GSE54456", "GSE41663", "GSE63979", "GSE67785",
    "GSE52471", "GSE121212", "GSE205748",
})


def is_reserved_dataset_identifier(*values: object) -> bool:
    """True when any study ID or file path matches reserved project A1-A6, U1-U3, or data/raw."""
    for val in values:
        if not val:
            continue
        text = str(val).replace("\\", "/")
        upper = text.upper()
        if any(acc in upper for acc in _RESERVED_ACCESSIONS):
            return True
        if "/DATA/RAW/" in upper or upper.startswith("DATA/RAW/"):
            return True
    return False


class ProjectError(ValueError):
    """Invalid project file or inputs (exit code 2)."""


class UnauthorizedRealData(PermissionError):
    """Real-data integration requested without Owner authorization (exit code 4)."""


def _keys(obj, allowed: set, where: str) -> None:
    if not isinstance(obj, dict):
        raise ProjectError(f"{where} must be an object")
    unknown = set(obj) - allowed
    if unknown:
        raise ProjectError(f"{where}: unknown key(s) {sorted(unknown)}")


def _path(base: Path, value, where: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ProjectError(f"{where}: path must be a non-empty string")
    path = Path(value)
    path = path if path.is_absolute() else (base / path)
    if not path.is_file():
        raise ProjectError(f"{where}: file not found: {path}")
    return path


def _pinned_file(base: Path, spec, where: str) -> tuple[Path, str]:
    _keys(spec, _FILE_KEYS | (_META_KEYS if where.endswith("metadata") else set()), where)
    path = _path(base, spec.get("path"), where)
    actual = sha256_file(path)
    expected = spec.get("sha256")
    if expected is not None and expected != actual:
        raise ProjectError(f"{where}: SHA-256 mismatch (expected {expected}, found {actual}) (G-04)")
    return path, actual


def _claim(obj: dict, where: str) -> ComponentClaim:
    _keys(obj, _CLAIM_FIELDS, where)
    kwargs = {k: (tuple(v) if k in _TUPLE_FIELDS and isinstance(v, list) else v)
              for k, v in obj.items()}
    try:
        return ComponentClaim(**kwargs)
    except TypeError as exc:
        raise ProjectError(f"{where}: {exc}") from None


def _claims(base: Path, study: dict, sid: str) -> tuple[dict, dict | None]:
    claims: dict[str, ComponentClaim] = {}
    source = None
    if "j02_claims_file" in study:
        path, digest = _pinned_file(base, study["j02_claims_file"], f"{sid}.j02_claims_file")
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("schema") != CLAIMS_SCHEMA or not isinstance(doc.get("claims"), dict):
            raise ProjectError(f"{sid}.j02_claims_file: expected schema {CLAIMS_SCHEMA}")
        for key, obj in doc["claims"].items():
            claims[key] = _claim(obj, f"{sid}.j02_claims_file.{key}")
        source = {"path": str(path), "sha256": digest, "provenance": doc.get("provenance")}
    for key, obj in (study.get("j02_claims") or {}).items():
        claims[key] = _claim(obj, f"{sid}.j02_claims.{key}")
    return claims, source


def _s3_claims(base, spec, record, representation, trusted_reviews):
    _keys(spec, {"source", "reviews"}, "S3 evidence")
    source = spec.get("source")
    path, digest = _pinned_file(base, source, "S3 GEO source")
    if not source.get("sha256") or not record.get("metadata_sha256"):
        raise ProjectError("S3 requires pinned GEO source and project metadata")
    reviews = spec.get("reviews", [])
    if not isinstance(reviews, list):
        raise ProjectError("S3 reviews must be a list")
    try:
        extraction = extract_geo_proposals(
            path, study=record["study"], matrix_sha256=record["matrix_sha256"],
            metadata_sha256=record["metadata_sha256"], source_sha256=digest)
    except (OSError, ValueError, csv.Error) as exc:
        raise ProjectError(f"S3 GEO source: {exc}") from None
    proposals = {}
    for proposal in extraction.proposals:
        binding = proposal.binding()
        proposals[binding["proposal_sha256"]] = (proposal, binding)
    receipts = []
    claims = {}
    reviewed = set()
    matrix_samples = None
    for entry in reviews:
        _keys(entry, {"proposal_sha256", "receipt"}, "S3 review reference")
        key = entry.get("proposal_sha256")
        if not isinstance(key, str) or key not in proposals or key in reviewed:
            raise ProjectError("S3 review reference is stale, unknown, or duplicated")
        reviewed.add(key)
        proposal, binding = proposals[key]
        ref = entry.get("receipt")
        review_path, review_sha = _pinned_file(base, ref, "S3 review receipt")
        if not ref.get("sha256"):
            raise ProjectError("S3 review receipt requires an explicit pin")
        try:
            receipt = verify_s3_review(review_path, review_sha, binding, trusted_reviews)
        except ValueError as exc:
            raise ProjectError(str(exc)) from None
        if receipt["status"] == "approved":
            if proposal.value_space and proposal.value_space.casefold() != str(representation).casefold():
                raise ProjectError("S3 review value space differs from the project representation")
            if matrix_samples is None:
                try:
                    matrix_samples = set(read_matrix(Path(record["matrix"])).sample_ids)
                except ValueError as exc:
                    raise ProjectError(f"S3 matrix sample scope: {exc}") from None
            if not matrix_samples or not matrix_samples <= set(proposal.sample_ids):
                raise ProjectError("S3 review does not cover the matrix sample scope")
            claim_key = f"{proposal.purpose}:{proposal.component}"
            if claim_key in claims:
                raise ProjectError("multiple approved S3 proposals for one claim")
            claims[claim_key] = proposal.claim
        receipts.append({"path": str(review_path.resolve()), "sha256": review_sha, **receipt})
    record["s3_evidence"] = {
        "path": str(path.resolve()), "sha256": digest,
        "observations": extraction.observations,
        "proposals": [{**binding, "status": proposal.status, "observations": proposal.observations,
                       "claim": dataclasses.asdict(proposal.claim)}
                      for proposal, binding in proposals.values()],
        "reviews": receipts,
    }
    return claims


def apply_metadata_decisions(raw_path: Path, raw_sha: str, matrix_sha: str, decisions_path: Path,
                             sample_column: str, out_path: Path) -> dict:
    """Derive (sample_id, tissue, condition) from an approved decision artifact.

    Requires status 'approved' and input hashes equal to the actual matrix and
    metadata hashes. Sample IDs follow the decision's matrix_id -> metadata_id
    pairs; projections use only their explicit value maps. Values not in a map
    stay empty (tissue empty -> sample excluded; condition empty -> E-8). The verbatim
    source value of each projected field is kept beside it (tissue_original,
    condition_original). Optional ``limitations`` (Owner-approved evidence text, e.g.
    body site or biopsy type) are returned unchanged for the engine to report.
    """
    doc = json.loads(decisions_path.read_text(encoding="utf-8"))
    if doc.get("status") != "approved":
        raise ProjectError(f"{decisions_path.name}: decision status is not 'approved'")
    inputs = doc.get("inputs", {})
    if inputs.get("matrix_sha256") != matrix_sha or inputs.get("metadata_sha256") != raw_sha:
        raise ProjectError(f"{decisions_path.name}: decision is bound to different input hashes")
    sep = "," if raw_path.name.lower().endswith(".csv") else "\t"
    raw = pd.read_csv(raw_path, sep=sep, dtype=str, keep_default_na=False)
    if sample_column not in raw:
        raise ProjectError(f"{raw_path.name}: metadata lacks column '{sample_column}'")
    by_id = {}
    for row in raw.to_dict("records"):
        key = str(row[sample_column]).strip()
        if key in by_id:
            raise ProjectError(f"{raw_path.name}: duplicate metadata id {key}")
        by_id[key] = row
    limitations = doc.get("limitations", [])
    if not isinstance(limitations, list) or not all(isinstance(x, str) and x.strip()
                                                    for x in limitations):
        raise ProjectError(f"{decisions_path.name}: limitations must be a list of non-empty strings")
    projections = {p["target_field"]: p for p in doc.get("metadata_projections", [])}
    for field in projections:
        if field not in {"tissue", "condition"}:
            raise ProjectError(f"{decisions_path.name}: unsupported projection '{field}'")
        if projections[field].get("mode") != "value_map":
            raise ProjectError(f"{decisions_path.name}: projection mode must be 'value_map'")
    rows, unmapped = [], {"tissue": 0, "condition": 0}
    for pair in doc.get("sample_id_mapping", {}).get("pairs", []):
        source = by_id.get(pair["metadata_id"])
        out = {"sample_id": pair["matrix_id"], "metadata_id": pair["metadata_id"],
               "tissue": "", "condition": "", "tissue_original": "", "condition_original": ""}
        if source is not None:
            for field, proj in projections.items():
                original = str(source.get(proj["source_column"], "")).strip()
                value = proj["value_map"].get(original, "")
                out[field] = value
                out[f"{field}_original"] = original
                if not value:
                    unmapped[field] += 1
        rows.append(out)
    pd.DataFrame(rows, columns=["sample_id", "metadata_id", "tissue", "condition",
                                "tissue_original", "condition_original"]).to_csv(
        out_path, sep="\t", index=False, lineterminator="\n")
    return {"decision_id": doc.get("decision_id"), "decision_path": str(decisions_path),
            "decision_sha256": sha256_file(decisions_path), "approved_by": doc.get("approved_by"),
            "approved_at": doc.get("approved_at"), "pairs": len(rows),
            "unmapped_values": unmapped, "limitations": list(limitations),
            "projection_sources": {f: p["source_column"] for f, p in projections.items()},
            "derived_metadata": str(out_path),
            "derived_metadata_sha256": sha256_file(out_path)}


def load_project(project_path: Path, out_dir: Path, *,
                 trusted_s3_reviews: Mapping[str, str] | None = None) -> dict:
    project_path = Path(project_path)
    try:
        doc = json.loads(project_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProjectError(f"project file unreadable: {exc}") from None
    _keys(doc, _TOP_KEYS, "project")
    if doc.get("schema") != SCHEMA:
        raise ProjectError(f"project.schema must be '{SCHEMA}'")
    if doc.get("data_class") not in {"synthetic", "user", "real"}:
        raise ProjectError("project.data_class must be 'synthetic', 'user', or 'real'")
    if doc.get("mode", "integrate") not in {"integrate", "assess"}:
        raise ProjectError("project.mode must be 'integrate' or 'assess'")
    space = doc.get("space", "SP-T")
    if space not in {"SP-T", "SP-P", "SP-C"}:
        raise ProjectError("project.space must be 'SP-T', 'SP-P', or 'SP-C'")
    if space == "SP-C":
        for bad_offset in ("offset_c_T", "offset_c_P"):
            if bad_offset in doc:
                raise ProjectError(
                    f"project.{bad_offset} does not apply to SP-C (uncorrected raw integer counts are unlogged)"
                )
        offset = 1.0
    else:
        offset_key = {"SP-T": "offset_c_T", "SP-P": "offset_c_P"}[space]
        other_key = {"SP-T": "offset_c_P", "SP-P": "offset_c_T"}[space]
        if other_key in doc:
            raise ProjectError(f"project.{other_key} does not apply to {space}; use {offset_key} (D4)")
        offset = doc.get(offset_key, 1.0)
        if isinstance(offset, bool) or not isinstance(offset, (int, float)) or not offset > 0:
            raise ProjectError(f"project.{offset_key} must be a positive number")
    base = project_path.parent
    ann = doc.get("annotation")
    _keys(ann, _ANN_KEYS, "annotation")
    if not isinstance(ann.get("sha256"), str) or not isinstance(ann.get("release"), str):
        raise ProjectError("annotation needs 'release' and a pinned 'sha256'")
    ann_path, _ = _pinned_file(base, {"path": ann.get("path"), "sha256": ann["sha256"]},
                               "annotation")
    annotation = PinnedAnnotation(ann_path, ann["release"], ann["sha256"],
                                  ann.get("gene_id_column", "gene_id"),
                                  ann.get("symbol_column", "gene_name"),
                                  ann.get("entrez_column"))
    studies = doc.get("studies")
    if not isinstance(studies, list) or len(studies) < 1:
        raise ProjectError("project.studies must be a non-empty list")
    uploads, inputs = [], []
    derived = Path(out_dir) / "derived_metadata"
    for i, st in enumerate(studies):
        _keys(st, _STUDY_KEYS, f"studies[{i}]")
        sid = st.get("study_id")
        if not isinstance(sid, str) or not sid.strip() or any(c in sid for c in ":/\\|"):
            raise ProjectError(f"studies[{i}].study_id must be a non-empty string without : / \\ |")
        m_path, m_sha = _pinned_file(base, st.get("matrix"), f"{sid}.matrix")
        record = {"study": sid, "matrix": str(m_path), "matrix_sha256": m_sha}
        meta_path, sample_col, tissue_col, cond_col, donor_col = None, "sample_id", "tissue", "condition", None
        meta_limitations: tuple[str, ...] = ()
        if st.get("metadata") is not None:
            meta = st["metadata"]
            _keys(meta, _META_KEYS, f"{sid}.metadata")
            raw_path, raw_sha = _pinned_file(base, {k: meta[k] for k in ("path", "sha256")
                                                    if k in meta}, f"{sid}.metadata")
            record.update(metadata=str(raw_path), metadata_sha256=raw_sha)
            if meta.get("decisions") is not None:
                d_path, _ = _pinned_file(base, meta["decisions"], f"{sid}.metadata.decisions")
                derived.mkdir(parents=True, exist_ok=True)
                applied = apply_metadata_decisions(
                    raw_path, raw_sha, m_sha, d_path, meta.get("sample_column", "sample_id"),
                    derived / f"{sid}_metadata.tsv")
                record["metadata_decisions"] = applied
                meta_path = Path(applied["derived_metadata"])
                meta_limitations = tuple(applied["limitations"])
            else:
                meta_path = raw_path
                sample_col = meta.get("sample_column", sample_col)
                tissue_col = meta.get("tissue_column", tissue_col)
                cond_col = meta.get("condition_column", cond_col)
                donor_col = meta.get("donor_column")
        if "s3_evidence" in st:
            if "j02_claims" in st or "j02_claims_file" in st:
                raise ProjectError("S3 evidence cannot be combined with direct claims for a study")
            if not st["matrix"].get("sha256") or not (st.get("metadata") or {}).get("sha256"):
                raise ProjectError("S3 requires explicit matrix and metadata pins")
            claims = _s3_claims(base, st["s3_evidence"], record, st.get("representation"),
                                trusted_s3_reviews or {})
        else:
            claims, claims_source = _claims(base, st, sid)
            if claims_source:
                record["j02_claims_file"] = claims_source

        filtered_tpm = st.get("filtered_tpm_universe", False)
        if not isinstance(filtered_tpm, bool):
            raise ProjectError(f"{sid}.filtered_tpm_universe must be a boolean")
        for opt_str in ("biological_model_type", "cell_line_or_model", "estimand_class",
                        "representation_verification_layer", "matrix_provenance_status",
                        "effective_length_class"):
            val = st.get(opt_str)
            if val is not None and (not isinstance(val, str) or not val.strip()):
                raise ProjectError(f"{sid}.{opt_str} must be a non-empty string when provided")
        counting_sem = st.get("counting_semantics") or {}
        if not isinstance(counting_sem, dict):
            raise ProjectError(f"{sid}.counting_semantics must be an object")
        r5_ov = st.get("r5_diagnostics_override") or {}
        if not isinstance(r5_ov, dict):
            raise ProjectError(f"{sid}.r5_diagnostics_override must be an object")
        pol_trig = st.get("policy_triggers") or {}
        if not isinstance(pol_trig, dict):
            raise ProjectError(f"{sid}.policy_triggers must be an object")
        disc_prov = st.get("discovery_provenance")
        if disc_prov is not None:
            if not isinstance(disc_prov, dict):
                raise ProjectError(f"{sid}.discovery_provenance must be an object")
            record["discovery_provenance"] = disc_prov

        try:
            uploads.append(StudyUpload(
                study_id=sid, matrix_path=m_path,
                declared_representation=st.get("representation"),
                representation_citation=st.get("representation_citation"),
                id_namespace=st.get("id_namespace"), metadata_path=meta_path,
                quantifier_family=st.get("quantifier_family"),
                universe_citation=st.get("universe_citation"),
                read_assignment=st.get("read_assignment", "unknown"),
                read_assignment_citation=st.get("read_assignment_citation"),
                sample_column=sample_col, tissue_column=tissue_col, condition_column=cond_col,
                donor_column=donor_col,
                j02_claims=claims, metadata_limitations=meta_limitations,
                filtered_tpm_universe=filtered_tpm,
                biological_model_type=st.get("biological_model_type"),
                cell_line_or_model=st.get("cell_line_or_model"),
                estimand_class=st.get("estimand_class"),
                counting_semantics=counting_sem,
                representation_verification_layer=st.get("representation_verification_layer"),
                matrix_provenance_status=st.get("matrix_provenance_status"),
                effective_length_class=st.get("effective_length_class"),
                r5_diagnostics_override=r5_ov,
                policy_triggers=pol_trig,
            ))
        except TypeError as exc:
            raise ProjectError(f"{sid}: {exc}") from None
        inputs.append(record)
    if len({u.study_id for u in uploads}) != len(uploads):
        raise ProjectError("study_id values must be unique")
    return {"doc": doc, "annotation": annotation, "uploads": uploads, "inputs": inputs,
            "offset": float(offset), "space": space, "mode": doc.get("mode", "integrate"),
            "data_class": doc["data_class"], "project_sha256": sha256_file(project_path),
            "project_path": str(project_path)}


def run_project(project_path: Path, out_dir: Path, *, mode: str | None = None,
                owner_authorization: str | None = None,
                trusted_s3_reviews: Mapping[str, str] | None = None) -> tuple[int, dict]:
    out_dir = Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        raise ProjectError(f"output directory is not empty: {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        project = load_project(project_path, out_dir, trusted_s3_reviews=trusted_s3_reviews)
    except Exception:
        # The directory was verified new/empty above: remove partial derived files so a
        # refused project never leaves outputs without a manifest.
        shutil.rmtree(out_dir, ignore_errors=True)
        raise
    mode = mode or project["mode"]
    if mode not in {"integrate", "assess"}:
        raise ProjectError("mode must be 'integrate' or 'assess'")
    reserved_matched = any(
        is_reserved_dataset_identifier(
            u.study_id, u.matrix_path, u.metadata_path, project["annotation"].path,
        )
        for u in project["uploads"]
    )
    if (project["data_class"] == "real" or (project["data_class"] == "user" and reserved_matched)) and mode == "integrate" and not (
            owner_authorization and owner_authorization.strip()):
        shutil.rmtree(out_dir, ignore_errors=True)
        raise UnauthorizedRealData(
            "governed/reserved real-data integration requires an explicit Owner authorization "
            "(--owner-authorization); use mode 'assess' for compatibility-only runs")
    extra = {"project": {"path": project["project_path"], "sha256": project["project_sha256"],
                         "data_class": project["data_class"], "mode": mode},
             "owner_authorization": owner_authorization if mode == "integrate" else None,
             "input_pins": project["inputs"]}
    result = run_space_project(project["uploads"], project["annotation"], out_dir,
                               space=project["space"], offset=project["offset"],
                               integrate=(mode == "integrate"), extra_manifest=extra)
    if mode == "assess":
        return EXIT_OK, result
    if not result["groups"]:
        return EXIT_NO_GROUP, result
    return EXIT_OK, result


def verify_run(run_dir: Path) -> dict:
    """Re-check every output hash in the run manifest, every group manifest, and the
    input pins (inputs unchanged since the run)."""
    run_dir = Path(run_dir)
    manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    problems = []
    for name, digest in manifest["outputs"].items():
        path = run_dir / name
        if not path.is_file():
            problems.append(f"missing output {name}")
        elif sha256_file(path) != digest:
            problems.append(f"output changed: {name}")
    for group_manifest in sorted(run_dir.glob("groups/*/manifest.json")):
        gm = json.loads(group_manifest.read_text(encoding="utf-8"))
        for name, digest in gm["outputs"].items():
            path = group_manifest.parent / name
            if not path.is_file() or sha256_file(path) != digest:
                problems.append(f"group output changed: {group_manifest.parent.name}/{name}")
    expected_files = {name for name in manifest["outputs"]} | {"run_manifest.json"}
    actual_files = {str(p.relative_to(run_dir)).replace("\\", "/")
                    for p in run_dir.rglob("*") if p.is_file()}
    for extra in sorted(actual_files - expected_files):
        problems.append(f"unexpected file not in manifest: {extra}")
    for item in manifest.get("inputs", []):
        for key in ("matrix", "metadata"):
            path, digest = item.get(key), item.get(f"{key}_sha256")
            if path and digest and (not Path(path).is_file() or sha256_file(path) != digest):
                problems.append(f"input changed or missing: {item['study']} {key}")
    for item in manifest.get("input_pins", []):
        evidence = item.get("s3_evidence")
        if evidence:
            for pin in (evidence, *evidence["reviews"]):
                path = Path(pin["path"])
                if not path.is_file() or sha256_file(path) != pin["sha256"]:
                    problems.append(f"S3 evidence input changed or missing: {path}")
    return {"run_dir": str(run_dir), "passed": not problems, "problems": problems,
            "outputs_checked": len(manifest["outputs"])}
