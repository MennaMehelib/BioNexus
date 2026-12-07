"""Pinned-annotation gene mapping and no-zero-fill gene intersection."""

from __future__ import annotations

import hashlib
import gzip
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping
import weakref

import pandas as pd

from .decisions import VerifiedRuleActivation, is_verified_rule_activation
from . import rule_versions
from .study_activation import StudyActivationError, verify_n02_activation_record
from .study_activation import study_accession_for_key, study_key_for_study


_ENSEMBL_GENE = re.compile(r"^(ENSG\d+)(?:\.\d+)?$", re.ASCII)
_SHA256 = re.compile(r"^[0-9a-f]{64}$", re.ASCII)


@dataclass(frozen=True)
class GeneMappingResult:
    mapping: dict[str, str]
    unresolved: dict[str, str]
    annotation_path: str
    annotation_release: str
    annotation_sha256: str
    namespace: str
    activation: "GeneMappingActivation | None" = None
    source_study: str | None = None
    source_matrix_sha256: str | None = None

    def to_dict(self) -> dict:
        return {
            "mapping": dict(self.mapping),
            "unresolved": dict(self.unresolved),
            "annotation_path": self.annotation_path,
            "annotation_release": self.annotation_release,
            "annotation_sha256": self.annotation_sha256,
            "namespace": self.namespace,
            "activation": self.activation.to_dict() if self.activation else None,
            "source_study": self.source_study,
            "source_matrix_sha256": self.source_matrix_sha256,
        }


@dataclass(frozen=True)
class GeneMappingActivation:
    rule_ids: tuple[str, ...]
    authorization: str
    annotation_release: str
    annotation_sha256: str
    test_evidence: dict
    source_data_evidence: dict
    active: bool = False
    verified_decision: VerifiedRuleActivation | None = None
    study_scope: dict | None = None

    def to_dict(self) -> dict:
        return {
            "rule_ids": list(self.rule_ids),
            "authorization": self.authorization,
            "annotation_release": self.annotation_release,
            "annotation_sha256": self.annotation_sha256,
            "test_evidence": dict(self.test_evidence),
            "source_data_evidence": dict(self.source_data_evidence),
            "active": self.active,
            "verified_decision": self.verified_decision.to_dict() if self.verified_decision else None,
            "study_scope": dict(self.study_scope) if self.study_scope else None,
        }


@dataclass(frozen=True)
class IntersectionResult:
    matrix: pd.DataFrame
    presence: pd.DataFrame
    shared_gene_ids: tuple[str, ...]


_VERIFIED_N02_MAPPING_RESULTS: dict[int, tuple[weakref.ref, str]] = {}


def _mapping_result_fingerprint(value: GeneMappingResult) -> str:
    payload = {
        "mapping": value.mapping, "unresolved": value.unresolved,
        "annotation_path": value.annotation_path, "annotation_release": value.annotation_release,
        "annotation_sha256": value.annotation_sha256, "namespace": value.namespace,
        "activation": value.activation.to_dict() if value.activation else None,
        "source_study": value.source_study,
        "source_matrix_sha256": value.source_matrix_sha256,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                     default=str).encode("utf-8")).hexdigest()


def is_verified_gene_mapping_result(
    value: object, *, study: str, source_matrix_sha256: str,
) -> bool:
    if not isinstance(value, GeneMappingResult) or value.activation is None:
        return False
    if value.activation.verified_decision is None:
        return False
    if value.activation.verified_decision.rule_id != "N-02":
        return is_verified_gene_mapping_activation(value.activation)
    entry = _VERIFIED_N02_MAPPING_RESULTS.get(id(value))
    return bool(
        entry and entry[0]() is value and entry[1] == _mapping_result_fingerprint(value)
        and value.source_study == study
        and value.source_matrix_sha256 == source_matrix_sha256
        and is_verified_gene_mapping_activation(
            value.activation, study=study, source_matrix_sha256=source_matrix_sha256
        )
    )


def _register_persisted_g1_mapping_result(
    value: GeneMappingResult, *, verified_g1_pair: object,
) -> GeneMappingResult:
    """Register only a mapping object contained in a live, fully checked G1 proof.

    This private bridge is called by the G1 evidence verifier after it has
    validated the complete pinned row/provenance bundle. It is deliberately
    not a public arbitrary-registration API.
    """
    from .j02 import is_verified_g1_pair

    if not isinstance(value, GeneMappingResult) or not is_verified_g1_pair(verified_g1_pair):
        raise ValueError("persisted mapping registration requires a live verified G1 pair")
    studies = getattr(verified_g1_pair, "studies", {})
    matches = [study for study in studies.values() if study.gene_mapping is value]
    if len(matches) != 1:
        raise ValueError("mapping result is not uniquely contained in the verified G1 pair")
    study = matches[0]
    if (value.activation is None or value.activation.verified_decision is None
            or value.source_study != study.study
            or value.source_matrix_sha256 != study.source_matrix_sha256
            or value.annotation_sha256 != verified_g1_pair.reference_sha256
            or not is_verified_gene_mapping_activation(
                value.activation, study=study.study,
                source_matrix_sha256=study.source_matrix_sha256,
            )):
        raise ValueError("persisted mapping is not bound to the verified study and N-02 activation")
    oid = id(value)
    _VERIFIED_N02_MAPPING_RESULTS[oid] = (
        weakref.ref(value, lambda _ref, key=oid: _VERIFIED_N02_MAPPING_RESULTS.pop(key, None)),
        _mapping_result_fingerprint(value),
    )
    if not is_verified_gene_mapping_result(
        value, study=study.study, source_matrix_sha256=study.source_matrix_sha256,
    ):
        _VERIFIED_N02_MAPPING_RESULTS.pop(oid, None)
        raise ValueError("persisted mapping failed post-registration verification")
    return value


def _unregister_persisted_g1_mapping_result(value: GeneMappingResult) -> None:
    """Roll back a partial private G1 restoration registration."""
    entry = _VERIFIED_N02_MAPPING_RESULTS.get(id(value))
    if entry is not None and entry[0]() is value:
        _VERIFIED_N02_MAPPING_RESULTS.pop(id(value), None)


def is_verified_gene_mapping_activation(
    value: object, *, study: str | None = None,
    source_matrix_sha256: str | None = None,
) -> bool:
    if not isinstance(value, GeneMappingActivation) or not value.active:
        return False
    decision = value.verified_decision
    if not is_verified_rule_activation(decision):
        return False
    expected_namespace = "ensembl_gene" if decision.rule_id == "N-01" else "symbol"
    basic = bool(
        decision.rule_id in value.rule_ids
        and value.rule_ids == (decision.rule_id,)
        and value.authorization == decision.owner_decision_id
        and value.annotation_release == decision.parameters.get("annotation_release")
        and value.annotation_sha256 == decision.parameters.get("annotation_sha256")
        and decision.parameters.get("namespace") == expected_namespace
        and value.source_data_evidence == decision.evidence.get("source_data_evidence")
        and value.test_evidence.get("test_report_sha256") == decision.test_report_sha256
        and value.test_evidence.get("failed") == 0
        and value.test_evidence.get("skipped") == 0
        and value.test_evidence.get("passed", 0) >= 1
    )
    if not basic:
        return False
    if decision.rule_id != "N-02":
        return True
    scope = value.study_scope
    if (not isinstance(scope, dict) or study is None
            or source_matrix_sha256 is None):
        return False
    if ((study is not None and study not in {
            scope.get("study"), scope.get("study_accession")})
            or (source_matrix_sha256 is not None
                and scope.get("matrix_sha256") != source_matrix_sha256)):
        return False
    try:
        current = verify_n02_activation_record(
        scope["activation_record_path"],
            revocation_record_path=scope.get("revocation_record_path"),
            expected_study=scope.get("study_accession"),
            expected_study_key=scope.get("study_key"),
        )
    except (KeyError, OSError, StudyActivationError, TypeError, ValueError):
        return False
    return bool(
        scope.get("matrix_sha256") == current.get("matrix_sha256")
        and scope.get("decision_artifact_sha256") == current.get("decision_artifact_sha256")
        and scope.get("activation_decision_id") == current.get("activation_decision_id")
        and value.verified_decision.decision_id == current.get("activation_decision_id")
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_annotation(path: Path, gene_id_column: str, symbol_column: str) -> pd.DataFrame:
    """Read explicit TSV mappings or gene-level GTF/GFF3 annotation records."""
    if path.name.endswith((".gtf", ".gtf.gz")):
        opener = gzip.open if path.name.endswith(".gz") else open
        rows = []
        with opener(path, "rt", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, start=1):
                if not line or line.startswith("#"):
                    continue
                fields = line.rstrip("\r\n").split("\t")
                if len(fields) != 9:
                    raise ValueError(f"annotation GTF line {line_number} does not have 9 fields")
                if fields[2] != "gene":
                    continue
                attrs = {}
                for part in fields[8].strip().rstrip(";").split(";"):
                    item = part.strip().split(" ", 1)
                    if len(item) == 2:
                        attrs[item[0]] = item[1].strip().strip('"')
                if "gene_id" not in attrs:
                    raise ValueError(f"annotation GTF gene row {line_number} lacks gene_id")
                rows.append({gene_id_column: attrs["gene_id"],
                             symbol_column: attrs.get("gene_name", ""),
                             "gene_alias": attrs.get("gene_synonym", "")})
        return pd.DataFrame(rows, columns=[gene_id_column, symbol_column, "gene_alias"], dtype=str)
    if path.name.endswith((".gff", ".gff3", ".gff.gz", ".gff3.gz")):
        opener = gzip.open if path.name.endswith(".gz") else open
        rows = []
        with opener(path, "rt", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, start=1):
                if not line or line.startswith("#"):
                    continue
                fields = line.rstrip("\r\n").split("\t")
                if len(fields) != 9:
                    raise ValueError(f"annotation GFF3 line {line_number} does not have 9 fields")
                if fields[2] != "gene":
                    continue
                attrs = {}
                for part in fields[8].split(";"):
                    if "=" in part:
                        key, value = part.split("=", 1)
                        attrs[key] = value
                raw_id = attrs.get("gene_id") or attrs.get("ID", "")
                if raw_id.startswith("gene:"):
                    raw_id = raw_id[len("gene:"):]
                if not raw_id:
                    raise ValueError(f"annotation GFF3 gene row {line_number} lacks ID")
                rows.append({gene_id_column: raw_id,
                             symbol_column: attrs.get("gene_name", attrs.get("Name", "")),
                             "gene_alias": attrs.get("Alias", "")})
        return pd.DataFrame(rows, columns=[gene_id_column, symbol_column, "gene_alias"], dtype=str)
    table = pd.read_csv(path, sep="\t", dtype=str, keep_default_na=False)
    if "gene_alias" not in table:
        table["gene_alias"] = ""
    return table


def map_feature_ids(
    feature_ids: Iterable[str],
    annotation_path: str | Path,
    *,
    annotation_release: str,
    expected_sha256: str,
    namespace: str,
    gene_id_column: str = "gene_id",
    symbol_column: str = "gene_name",
    activation: GeneMappingActivation | None = None,
    study: str | None = None,
    source_matrix_sha256: str | None = None,
) -> GeneMappingResult:
    """Map exact source IDs to human versionless Ensembl IDs using a pinned table.

    Symbol matching is literal and case-sensitive. Ambiguous or absent IDs are
    reported unresolved; no guessed synonym, date repair, or symbol intersection
    is performed.
    """
    if namespace not in {"ensembl_gene", "symbol"}:
        raise ValueError("namespace must be 'ensembl_gene' or 'symbol'")
    if not isinstance(annotation_release, str) or not annotation_release.strip():
        raise ValueError("annotation_release must identify a pinned release")
    if not isinstance(expected_sha256, str) or not _SHA256.fullmatch(expected_sha256):
        raise ValueError("expected_sha256 must be a lowercase SHA-256 digest")
    path = Path(annotation_path)
    actual = _sha256(path)
    if actual != expected_sha256:
        raise ValueError("annotation resource SHA-256 does not match the pinned digest")
    if activation is not None and (
        not is_verified_gene_mapping_activation(
            activation, study=study, source_matrix_sha256=source_matrix_sha256
        )
        or activation.verified_decision.rule_id not in {"N-01", "N-02"}
        or activation.verified_decision.parameters.get("namespace") != namespace
        or activation.annotation_release != annotation_release.strip()
        or activation.annotation_sha256 != actual
    ):
        raise ValueError("gene mapping activation does not match the pinned annotation")
    table = _read_annotation(path, gene_id_column, symbol_column)
    if gene_id_column not in table or symbol_column not in table:
        raise ValueError("annotation resource lacks required gene ID or symbol columns")

    ids: dict[str, str] = {}
    symbols: dict[str, set[str]] = {}
    for raw_id, raw_symbol, raw_alias in zip(
        table[gene_id_column], table[symbol_column], table["gene_alias"]
    ):
        found = _ENSEMBL_GENE.fullmatch(raw_id)
        if not found:
            raise ValueError("annotation resource contains a non-human Ensembl gene identifier")
        canonical = found.group(1)
        prior = ids.get(canonical)
        if prior is not None and prior != raw_id:
            raise ValueError("annotation resource has duplicate canonical gene IDs")
        ids[canonical] = raw_id
        if raw_symbol:
            symbols.setdefault(raw_symbol, set()).add(canonical)
        if raw_alias:
            # Alias values are literal single identifiers. Delimited alias strings
            # are not split or normalized because delimiters are source-specific.
            symbols.setdefault(raw_alias, set()).add(canonical)

    mapped: dict[str, str] = {}
    unresolved: dict[str, str] = {}
    seen: set[str] = set()
    for value in feature_ids:
        if not isinstance(value, str) or not value:
            unresolved[str(value)] = "missing_or_non_string_feature_id"
            continue
        if value in seen:
            mapped.pop(value, None)
            unresolved[value] = "duplicate_source_feature_id"
            continue
        seen.add(value)
        if namespace == "ensembl_gene":
            match = _ENSEMBL_GENE.fullmatch(value)
            if match and match.group(1) in ids:
                mapped[value] = match.group(1)
            else:
                unresolved[value] = "not_in_pinned_annotation"
        else:
            if value.endswith("_PAR_Y"):
                unresolved[value] = "PAR_Y_suffix_requires_explicit_annotation_mapping"
                continue
            targets = symbols.get(value, set())
            if len(targets) == 1:
                mapped[value] = next(iter(targets))
            elif not targets:
                unresolved[value] = "symbol_not_in_pinned_annotation"
            else:
                unresolved[value] = "ambiguous_symbol_in_pinned_annotation"

    result = GeneMappingResult(
        mapping=mapped,
        unresolved=unresolved,
        annotation_path=str(path),
        annotation_release=annotation_release.strip(),
        annotation_sha256=actual,
        namespace=namespace,
        activation=activation,
        source_study=study if activation is not None and activation.verified_decision is not None
        and activation.verified_decision.rule_id == "N-02" else None,
        source_matrix_sha256=source_matrix_sha256 if activation is not None
        and activation.verified_decision is not None
        and activation.verified_decision.rule_id == "N-02" else None,
    )
    if (activation is not None and activation.verified_decision is not None
            and activation.verified_decision.rule_id == "N-02"):
        oid = id(result)
        _VERIFIED_N02_MAPPING_RESULTS[oid] = (
            weakref.ref(result, lambda _ref, key=oid: _VERIFIED_N02_MAPPING_RESULTS.pop(key, None)),
            _mapping_result_fingerprint(result),
        )
    return result


def activate_gene_mapping(
    *,
    annotation_release: str,
    annotation_sha256: str,
    test_evidence: Mapping[str, object],
    source_data_evidence: Mapping[str, object],
) -> GeneMappingActivation:
    """Create N-01/N-02 activation only with passing tests and A3/A6 evidence."""
    required_tests = {"command", "passed", "failed", "skipped"}
    if not required_tests <= set(test_evidence):
        raise ValueError("gene mapping activation requires complete synthetic test evidence")
    if (isinstance(test_evidence["passed"], bool)
            or not isinstance(test_evidence["passed"], int)
            or test_evidence["passed"] < 1
            or isinstance(test_evidence["failed"], bool) or test_evidence["failed"] != 0
            or isinstance(test_evidence["skipped"], bool) or test_evidence["skipped"] != 0):
        raise ValueError("gene mapping activation requires passing tests and zero failures/skips")
    required_sources = {"A3_matrix_sha256", "A6_matrix_sha256", "A3_mapping_report_sha256", "A6_mapping_report_sha256"}
    if not required_sources <= set(source_data_evidence) or any(
        not isinstance(source_data_evidence[k], str) or not _SHA256.fullmatch(source_data_evidence[k])
        for k in required_sources
    ):
        raise ValueError("gene mapping activation requires verified A3/A6 matrix and mapping-report hashes")
    if not isinstance(annotation_release, str) or not annotation_release.strip():
        raise ValueError("gene mapping activation requires a pinned annotation release")
    if not isinstance(annotation_sha256, str) or not _SHA256.fullmatch(annotation_sha256):
        raise ValueError("gene mapping activation requires the pinned annotation SHA-256")
    return GeneMappingActivation(
        rule_ids=("N-01", "N-02"),
        authorization="Owner-approved execution directive dated 2026-12-03",
        annotation_release=annotation_release.strip(),
        annotation_sha256=annotation_sha256,
        test_evidence=dict(test_evidence),
        source_data_evidence=dict(source_data_evidence),
        active=False,
    )


def bind_verified_gene_mapping_activation(
    proposal: GeneMappingActivation,
    decision: VerifiedRuleActivation,
) -> GeneMappingActivation:
    if proposal.active:
        raise ValueError("gene mapping proposal must be inactive")
    if not is_verified_rule_activation(decision):
        raise ValueError("gene mapping Decision Artifact was not verified")
    if (decision.rule_id not in proposal.rule_ids
            or decision.rule_version != rule_versions.rule_version(decision.rule_id)
            or decision.parameters.get("annotation_release") != proposal.annotation_release
            or decision.parameters.get("annotation_sha256") != proposal.annotation_sha256
            or decision.parameters.get("namespace") != (
                "ensembl_gene" if decision.rule_id == "N-01" else "symbol"
            )
            or decision.evidence.get("source_data_evidence") != proposal.source_data_evidence):
        raise ValueError("verified mapping activation does not match the pinned annotation proposal")
    return GeneMappingActivation(
        rule_ids=(decision.rule_id,), authorization=decision.owner_decision_id,
        annotation_release=proposal.annotation_release,
        annotation_sha256=proposal.annotation_sha256,
        test_evidence={**decision.test_report_summary,
                       "test_report_sha256": decision.test_report_sha256},
        source_data_evidence=dict(proposal.source_data_evidence),
        active=True, verified_decision=decision,
    )


def bind_study_scoped_n02_activation(
    proposal: GeneMappingActivation,
    decision: VerifiedRuleActivation,
    *,
    activation_record_path: str | Path,
    revocation_record_path: str | Path | None = None,
    study: str,
    study_key: str,
) -> GeneMappingActivation:
    """Bind N-02 only to a live, reverified persistent study activation record."""
    if proposal.active:
        raise ValueError("gene mapping proposal must be inactive")
    if (not is_verified_rule_activation(decision) or decision.rule_id != "N-02"
            or decision.rule_version != rule_versions.rule_version("N-02")):
        raise ValueError("a verified N-02 Decision Artifact entry is required")
    expected_study_key = study_key_for_study(study)
    if expected_study_key != study_key:
        raise ValueError("N-02 study key does not match the bound study")
    accession = study_accession_for_key(expected_study_key)
    record = verify_n02_activation_record(
        activation_record_path, revocation_record_path=revocation_record_path,
        expected_study=accession, expected_study_key=study_key,
    )
    if (record["activation_decision_id"] != decision.decision_id
            or record["decision_artifact_sha256"] != decision.decision_artifact_sha256
            or record["annotation_identity"] != proposal.annotation_release
            or record["annotation_sha256"] != proposal.annotation_sha256
            or record["source_data_evidence"] != proposal.source_data_evidence):
        raise ValueError("study activation record does not match the verified N-02 proposal")
    scope = {
        "activation_record_path": str(Path(activation_record_path).resolve()),
        "revocation_record_path": record["revocation_record_path"],
        "study": expected_study_key, "study_accession": accession,
        "study_key": expected_study_key,
        "matrix_sha256": record["matrix_sha256"],
        "decision_artifact_sha256": record["decision_artifact_sha256"],
        "activation_decision_id": record["activation_decision_id"],
    }
    return GeneMappingActivation(
        rule_ids=("N-02",), authorization=decision.owner_decision_id,
        annotation_release=proposal.annotation_release,
        annotation_sha256=proposal.annotation_sha256,
        test_evidence={**decision.test_report_summary,
                       "test_report_sha256": decision.test_report_sha256},
        source_data_evidence=dict(proposal.source_data_evidence), active=True,
        verified_decision=decision, study_scope=scope,
    )


def intersect_without_zero_fill(
    matrices: Mapping[str, pd.DataFrame],
    mappings: Mapping[str, GeneMappingResult],
) -> IntersectionResult:
    """Intersect canonical genes, retaining a presence table and source values."""
    if len(matrices) < 2 or set(matrices) != set(mappings):
        raise ValueError("at least two studies and one mapping per study are required")
    by_study: dict[str, dict[str, str]] = {}
    all_genes: dict[str, set[str]] = {}
    for study, matrix in matrices.items():
        if not isinstance(matrix, pd.DataFrame) or matrix.index.has_duplicates:
            raise ValueError(f"{study}: matrix must have unique source feature IDs")
        source_map = mappings[study].mapping
        scope = getattr(mappings[study].activation, "study_scope", None)
        expected_source_hash = scope.get("matrix_sha256") if isinstance(scope, dict) else None
        if mappings[study].activation is None or not is_verified_gene_mapping_result(
            mappings[study], study=study,
            source_matrix_sha256=expected_source_hash or "",
        ):
            raise ValueError(f"{study}: gene intersection requires verified N-01/N-02 activation")
        missing = [str(feature) for feature in matrix.index
                   if str(feature) not in source_map
                   and str(feature) not in mappings[study].unresolved]
        if missing:
            raise ValueError(f"{study}: feature IDs lack an authoritative mapping disposition")
        canonical_to_source: dict[str, str] = {}
        for source in matrix.index:
            if str(source) not in source_map:
                continue  # unresolved features are listed by the mapping artifact and excluded
            canonical = source_map[str(source)]
            if canonical in canonical_to_source:
                raise ValueError(
                    f"{study}: multiple source rows map to {canonical}; explicit N-03 handling is required"
                )
            canonical_to_source[canonical] = str(source)
        by_study[study] = canonical_to_source
        all_genes[study] = set(canonical_to_source)

    shared = set.intersection(*(set(rows) for rows in by_study.values()))
    if not shared:
        raise ValueError("no shared genes; no integrated matrix can be produced")
    # deterministic order follows the first study's matrix order
    first = next(iter(matrices))
    canonical_ids = tuple(
        mappings[first].mapping[str(feature)]
        for feature in matrices[first].index
        if str(feature) in mappings[first].mapping
        and mappings[first].mapping[str(feature)] in shared
    )
    blocks = []
    union_ids = tuple(dict.fromkeys(
        gene for study_rows in by_study.values() for gene in study_rows
    ))
    presence = pd.DataFrame(index=list(union_ids))
    for study, matrix in matrices.items():
        source_for = by_study[study]
        rows = [source_for[gene] for gene in canonical_ids]
        block = matrix.loc[rows].copy(deep=True)
        block.index = canonical_ids
        block.columns = [f"{study}:{column}" for column in block.columns]
        blocks.append(block)
        presence[study] = [gene in all_genes[study] for gene in union_ids]
    joint = pd.concat(blocks, axis=1, verify_integrity=True)
    return IntersectionResult(joint, presence, canonical_ids)
