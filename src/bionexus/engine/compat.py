"""Compatibility gate and group planner for the general engine (design §6–§7).

J-02 v0.2 is evaluated by the existing, approved component logic
(``j02._component_outcome``); outcomes combine with J-04 unchanged. Only pairs
whose state is compatible or compatible_with_warnings are integration edges.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
import math

from .. import rule_versions
from ..j02 import COMPONENTS, ComponentClaim, evaluate_j02_v03_component
from ..records import AssessmentRecord, Outcome, State, combine_outcomes
from .model import StudyRun

GATE_STATES = {State.COMPATIBLE, State.COMPATIBLE_WITH_WARNINGS}
MAPPING_COMPONENT = "mapping_reference_feature_mapping_evidence"
MAX_STUDIES_EXACT = 20  # exact clique enumeration cap; beyond it the shortfall is reported


@dataclass(frozen=True)
class PairAssessment:
    left: str
    right: str
    records: tuple[AssessmentRecord, ...]
    state: State
    j01_grades: dict | None = None
    j03_limitations: dict | None = None

    @property
    def passes_gate(self) -> bool:
        return self.state in GATE_STATES

    def to_dict(self) -> dict:
        out = {
            "pair": [self.left, self.right],
            "state": self.state.value,
            "passes_integration_gate": self.passes_gate,
            "records": [r.to_dict() for r in self.records],
        }
        if self.j01_grades is not None:
            out["j01_grades"] = self.j01_grades
        if self.j03_limitations is not None:
            out["j03_limitations"] = self.j03_limitations
        return out


def _mapping_claim(run: StudyRun) -> ComponentClaim:
    """Engine-supplied mapping evidence: pinned reference + per-row dispositions."""
    return ComponentClaim(
        value={"annotation_release": run.annotation.release,
               "annotation_sha256": run.annotation.sha256,
               "method": "exact identifier mapping on the pinned annotation; "
                         "unresolved and many-to-one rows listed"},
        citation="BioNexus engine mapping record (N-01/N-02, N-03 v0.2)",
        source_scope="study", source_level="matrix",
        evidence_sha256=tuple(h for h in (run.annotation.sha256, run.matrix_sha256) if h),
        evidence_quality="engine-verified", complete=True)


def _claims(run: StudyRun) -> dict[str, ComponentClaim]:
    claims = dict(run.upload.j02_claims) if run.upload is not None else {}
    for purpose in ("", "J02-P1:", "J02-P2:"):
        # engine-verified mapping evidence always replaces any supplied mapping claim
        claims.pop(purpose + MAPPING_COMPONENT, None)
    claims[MAPPING_COMPONENT] = _mapping_claim(run)
    return claims


def _compute_r5_diagnostics(left: StudyRun, right: StudyRun) -> tuple[dict, tuple[Outcome, str] | None]:
    """R-05 four-diagnostic evaluation without arbitrary universal percentages."""
    lg, rg = left.genes, right.genes
    shared = len(lg & rg)
    union = len(lg | rg)
    l_rate = (left.mapped_row_count / left.source_row_count) if left.source_row_count else 1.0
    r_rate = (right.mapped_row_count / right.source_row_count) if right.source_row_count else 1.0
    l_frac = (shared / len(lg)) if lg else 0.0
    r_frac = (shared / len(rg)) if rg else 0.0
    jaccard = (shared / union) if union else 0.0

    l_ov = dict(left.upload.r5_diagnostics_override) if left.upload else {}
    r_ov = dict(right.upload.r5_diagnostics_override) if right.upload else {}
    diag = {
        "shared_genes": shared,
        "left_canonical_genes": len(lg),
        "right_canonical_genes": len(rg),
        "left_mapping_rate": round(l_rate, 6),
        "right_mapping_rate": round(r_rate, 6),
        "left_overlap_fraction": round(l_frac, 6),
        "right_overlap_fraction": round(r_frac, 6),
        "jaccard": round(jaccard, 6),
        "unmapped_row_counts": {
            left.study_id: max(0, left.source_row_count - left.mapped_row_count),
            right.study_id: max(0, right.source_row_count - right.mapped_row_count),
        },
        "disjoint_mapped_counts": {
            left.study_id: len(lg - rg),
            right.study_id: len(rg - lg),
        },
    }
    if shared == 0:
        return diag, (Outcome.BLOCKED, "zero shared canonical genes between studies (R-05)")
    if l_ov.get("low_mapping_rate") or r_ov.get("low_mapping_rate"):
        return diag, (Outcome.NEED_FACT, "low per-study mapping rate requires namespace or annotation verification (R-05)")
    if l_ov.get("suspected_targeted_panel") or r_ov.get("suspected_targeted_panel"):
        return diag, (Outcome.NEED_DECISION, "suspected targeted gene panel requires universe sufficiency decision (R-05)")
    if l_ov.get("severe_asymmetric_truncation") or r_ov.get("severe_asymmetric_truncation"):
        return diag, (Outcome.NEED_DECISION, "severe asymmetric gene-universe truncation requires scope decision (R-05)")
    if l_ov.get("uncertain_sufficiency") or r_ov.get("uncertain_sufficiency"):
        return diag, (Outcome.NEED_DECISION, "shared-gene sufficiency requires explicit purpose decision (R-05)")
    return diag, None


def _has_verified_t02_conversion(run: StudyRun) -> bool:
    """Return True only when an R5 (FPKM/RPKM) study carries genuine completed T-02 provenance."""
    if (
        run.status != "admitted"
        or run.space != "SP-T"
        or run.representation not in {"FPKM", "RPKM"}
        or run.representation_class != "R5"
        or not run.closure
    ):
        return False
    has_t02_record = any(
        r.check_id == "T-02.closure"
        and r.rule_id == "T-02"
        and r.outcome is Outcome.PASS
        and isinstance(r.evidence, dict)
        and r.evidence.get("representation") == run.representation
        for r in run.records
    )
    if not has_t02_record:
        return False
    for entry in run.closure:
        if not isinstance(entry, dict):
            return False
        if not str(entry.get("action", "")).startswith("T-02 per-sample closure"):
            return False
        factor = entry.get("factor")
        orig_sum = entry.get("original_sum")
        if (
            isinstance(factor, bool)
            or not isinstance(factor, (int, float))
            or not math.isfinite(float(factor))
            or float(factor) <= 0.0
        ):
            return False
        if (
            isinstance(orig_sum, bool)
            or not isinstance(orig_sum, (int, float))
            or not math.isfinite(float(orig_sum))
            or float(orig_sum) <= 0.0
        ):
            return False
    return True


def _build_policy_context(left: StudyRun, right: StudyRun, r5_outcome: tuple[Outcome, str] | None) -> dict:
    """Derive space, estimand, provenance, and scenario triggers for J-02 v0.3."""
    lu, ru = left.upload, right.upload
    ltrig = dict(lu.policy_triggers) if lu else {}
    rtrig = dict(ru.policy_triggers) if ru else {}
    space = left.space if left.space == right.space else left.space

    # Representation verification layer (unavailable unknown scale stays non-blocking exploratory LIMITATION in SP-T;
    # explicit legacy 'observed'/'inferred' without unavailability remains NEED_FACT)
    layers = {u.representation_verification_layer for u in (lu, ru) if u and u.representation_verification_layer}
    scale_ok = not bool(layers & {"observed", "inferred"})
    if any((u.policy_triggers.get("scale_contradicted") for u in (lu, ru) if u)):
        scale_contradicted = True
    else:
        scale_contradicted = False
    scale_unavailable_exploratory = bool(
        not scale_contradicted
        and not (layers & {"observed", "inferred"})
        and any(
            u and (u.representation_verification_layer == "unavailable" or u.declared_representation == "unknown")
            for u in (lu, ru)
        )
    )

    n03_step3 = any(d.get("step") == 3 for run in (left, right) for d in run.n03_decisions) or bool(
        ltrig.get("n03_step3") or rtrig.get("n03_step3")
    )

    # Estimand & counting semantics checks
    l_est = lu.estimand_class if lu and lu.estimand_class else (
        "E1" if left.representation == "counts" else ("E2" if left.representation == "estimated_counts" else None)
    )
    r_est = ru.estimand_class if ru and ru.estimand_class else (
        "E1" if right.representation == "counts" else ("E2" if right.representation == "estimated_counts" else None)
    )
    quant_trig = ltrig.get("quantification_trigger") or rtrig.get("quantification_trigger")
    quant_reason = ltrig.get("quantification_reason") or rtrig.get("quantification_reason") or ""
    counting_trig = ltrig.get("counting_trigger") or rtrig.get("counting_trigger")
    counting_reason = ltrig.get("counting_reason") or rtrig.get("counting_reason") or ""

    if space == "SP-C" and left.space == right.space:
        if {l_est, r_est} == {"E1", "E2"}:
            quant_trig = quant_trig or "need_decision"
            quant_reason = quant_reason or "SP-C cannot treat E1 exon counts and E2 transcript estimates as equivalent raw counts"
        lcs = dict(lu.counting_semantics) if lu else {}
        rcs = dict(ru.counting_semantics) if ru else {}
        if lcs.get("material_counting_conflict") == "decision" or rcs.get("material_counting_conflict") == "decision":
            counting_trig = counting_trig or "need_decision"
            counting_reason = counting_reason or "known material counting-semantics conflict in SP-C requires decision"
        elif lcs.get("material_counting_conflict") == "fact" or rcs.get("material_counting_conflict") == "fact":
            counting_trig = counting_trig or "need_fact"
            counting_reason = counting_reason or "plausible unresolved material counting-semantics difference in SP-C"
        else:
            for dim in ("counting_unit", "feature_definition", "annotation_model", "assignment_semantics"):
                lv_dim, rv_dim = lcs.get(dim), rcs.get(dim)
                if lv_dim and rv_dim and lv_dim != rv_dim:
                    counting_trig = counting_trig or "need_decision"
                    counting_reason = counting_reason or f"SP-C {dim} mismatch ({lv_dim} vs {rv_dim})"
                    break
                if (lv_dim and not rv_dim) or (rv_dim and not lv_dim):
                    counting_trig = counting_trig or "need_fact"
                    counting_reason = counting_reason or f"SP-C {dim} documented on one study only; plausibility unresolved"
                    break

    reps_pair = {left.representation, right.representation}
    both_have_norm_claims = bool(
        lu and ru and lu.j02_claims and ru.j02_claims
        and "gene_level_value_calculation_normalization" in lu.j02_claims
        and "gene_level_value_calculation_normalization" in ru.j02_claims
    )

    spt_t02_harmonized = False
    if (
        space == "SP-T"
        and left.space == "SP-T"
        and right.space == "SP-T"
        and not scale_contradicted
    ):
        if reps_pair in ({"TPM", "FPKM"}, {"TPM", "RPKM"}):
            tpm_run = left if left.representation == "TPM" else right
            r5_run = right if left.representation == "TPM" else left
            spt_t02_harmonized = (
                tpm_run.status == "admitted"
                and tpm_run.representation == "TPM"
                and _has_verified_t02_conversion(r5_run)
            )
        elif reps_pair == {"FPKM", "RPKM"}:
            spt_t02_harmonized = (
                _has_verified_t02_conversion(left)
                and _has_verified_t02_conversion(right)
            )

    if space == "SP-T" and left.space == right.space:
        leff = lu.effective_length_class if lu else None
        reff = ru.effective_length_class if ru else None
        if leff and reff and leff != reff:
            quant_trig = quant_trig or "need_decision"
            quant_reason = quant_reason or f"SP-T effective-length definition conflict ({leff} vs {reff})"
        elif reps_pair == {"FPKM", "RPKM"}:
            l_qa = lu.j02_claims.get("quantification_approach") if (lu and lu.j02_claims) else None
            r_qa = ru.j02_claims.get("quantification_approach") if (ru and ru.j02_claims) else None
            if l_qa is not None and r_qa is not None and l_qa.value != r_qa.value:
                quant_trig = quant_trig or "need_decision"
                quant_reason = quant_reason or "SP-T cross-scale FPKM vs RPKM pairing has differing documented quantification approaches"
            elif not (spt_t02_harmonized and both_have_norm_claims):
                quant_trig = quant_trig or "need_decision"
                quant_reason = quant_reason or "SP-T cross-scale FPKM vs RPKM pairing requires verified T-02 conversion and normalization claims"

    # Mixed scales without documented quantification_approach -> NEED_FACT (except verified SP-T T-02 harmonization)
    l_has_quant = bool(lu and (lu.quantifier_family or "quantification_approach" in lu.j02_claims))
    r_has_quant = bool(ru and (ru.quantifier_family or "quantification_approach" in ru.j02_claims))
    mixed_unknown_quant = (
        len(reps_pair) > 1
        and not (l_has_quant and r_has_quant)
        and not (spt_t02_harmonized and both_have_norm_claims)
    )

    ann_trig = ltrig.get("annotation_trigger") or rtrig.get("annotation_trigger")
    if r5_outcome is not None and r5_outcome[0] in {Outcome.NEED_FACT, Outcome.NEED_DECISION}:
        if "mapping rate" in r5_outcome[1]:
            ann_trig = ann_trig or "need_fact"

    return {
        "space": space,
        "scale_verified_or_confirmed": scale_ok,
        "scale_contradicted": scale_contradicted,
        "scale_unavailable_exploratory": scale_unavailable_exploratory,
        "cross_scale_unverified_norm": reps_pair == {"FPKM", "RPKM"} and not (spt_t02_harmonized and both_have_norm_claims),
        "n03_step3": n03_step3,
        "quantification_trigger": quant_trig,
        "quantification_reason": quant_reason,
        "mixed_scales_unknown_quantifier": mixed_unknown_quant,
        "spp_harmonized_mixed_scales": bool(
            space == "SP-P"
            and left.space == "SP-P"
            and right.space == "SP-P"
            and len(reps_pair) > 1
            and reps_pair <= {"counts", "estimated_counts", "CPM", "TMM", "DESeq2", "UQ"}
        ),
        "spt_t02_harmonized_mixed_scales": spt_t02_harmonized,
        "counting_trigger": counting_trig,
        "counting_reason": counting_reason,
        "annotation_trigger": ann_trig,
        "annotation_reason": ltrig.get("annotation_reason") or rtrig.get("annotation_reason") or "",
        "library_prep_trigger": ltrig.get("library_prep_trigger") or rtrig.get("library_prep_trigger"),
        "library_prep_reason": ltrig.get("library_prep_reason") or rtrig.get("library_prep_reason") or "",
        "same_selection_class_diff_kit": bool(ltrig.get("same_selection_class_diff_kit") or rtrig.get("same_selection_class_diff_kit")),
        "layout_length_trigger": ltrig.get("layout_length_trigger") or rtrig.get("layout_length_trigger"),
        "layout_length_reason": ltrig.get("layout_length_reason") or rtrig.get("layout_length_reason") or "",
        "read_spec_attempted": bool(ltrig.get("read_spec_attempted") or rtrig.get("read_spec_attempted")),
        "strandedness_trigger": ltrig.get("strandedness_trigger") or rtrig.get("strandedness_trigger"),
        "strandedness_reason": ltrig.get("strandedness_reason") or rtrig.get("strandedness_reason") or "",
        "strict_repro_audit": bool(ltrig.get("strict_repro_audit") or rtrig.get("strict_repro_audit")),
        "conflicting_software_settings": bool(ltrig.get("conflicting_software_settings") or rtrig.get("conflicting_software_settings")),
        "paralog_scope": bool(ltrig.get("paralog_scope") or rtrig.get("paralog_scope")),
    }


def assess_pair(left: StudyRun, right: StudyRun) -> PairAssessment:
    if left.status != "admitted" or right.status != "admitted":
        raise ValueError("pair assessment requires two admitted study runs")
    scope = f"{left.study_id}|{right.study_id}"
    records: list[AssessmentRecord] = []
    r5_diag, r5_outcome = _compute_r5_diagnostics(left, right)
    if r5_outcome is not None:
        records.append(AssessmentRecord(
            check_id="R-05.shared_universe", rule_id="R-05",
            rule_version=rule_versions.rule_version("R-05"), scope=scope,
            outcome=r5_outcome[0], evidence=r5_diag, confidence=None,
            limitations=(), decision_basis=r5_outcome[1],
        ))

    # M-01 actual uploaded matrix row-unit scope check (E3 sub-gene rows out of scope)
    l_est = left.upload.estimand_class if left.upload else None
    r_est = right.upload.estimand_class if right.upload else None
    if l_est == "E3" or r_est == "E3":
        records.append(AssessmentRecord(
            check_id="M-01.row_unit", rule_id="M-01",
            rule_version=rule_versions.rule_version("M-01"), scope=scope,
            outcome=Outcome.BLOCKED,
            evidence={"left_estimand": l_est, "right_estimand": r_est},
            confidence=None, limitations=(),
            decision_basis="uploaded matrix rows represent sub-gene/exon/transcript (E3) features outside M-01 gene-level scope",
        ))

    # SP-P E1 + E2 explicit separation notice (never implies SP-C compatibility)
    if left.space == "SP-P" and right.space == "SP-P" and {left.representation, right.representation} == {"counts", "estimated_counts"}:
        records.append(AssessmentRecord(
            check_id="J-02.SP-P.estimand_mixing", rule_id="J-02",
            rule_version=rule_versions.rule_version("J-02"), scope=scope,
            outcome=Outcome.LIMITATION,
            evidence={"left_representation": left.representation, "right_representation": right.representation,
                      "implies_spc_compatibility": False, "plausible_quantitative_impact": True,
                      "limitation_kind": "observed_methodological_difference"},
            confidence=None,
            limitations=("SP-P integrates gene-level E1 counts with E2 estimated_counts cleanly; this does NOT imply SP-C equivalence.",),
            decision_basis="SP-P verified gene-level E1 counts and E2 estimated_counts harmonized (does not imply SP-C compatibility)",
        ))

    policy_ctx = _build_policy_context(left, right, r5_outcome)
    lc, rc = _claims(left), _claims(right)
    for purpose in ("J02-P1", "J02-P2"):
        for component in COMPONENTS:
            # purpose-specific claim ("J02-P2:component") overrides the shared one
            key = f"{purpose}:{component}"
            outcome, basis, evidence, limits = evaluate_j02_v03_component(
                component, purpose, lc.get(key, lc.get(component)), rc.get(key, rc.get(component)),
                study_labels=(left.study_id, right.study_id), policy_context=policy_ctx)
            records.append(AssessmentRecord(
                check_id=f"{purpose}.{component}", rule_id="J-02",
                rule_version=rule_versions.rule_version("J-02"),
                scope=scope, outcome=outcome, evidence=evidence, confidence=None,
                limitations=tuple(limits), decision_basis=basis))
    same_annotation = left.annotation.sha256 == right.annotation.sha256
    same_space = left.space == right.space
    if same_annotation and same_space:
        j01_basis = "same space and pinned annotation"
    elif not same_space:
        j01_basis = "different spaces: prepare both studies in one space"
    else:
        j01_basis = "different pinned annotations: re-map both studies to one release"
    records.append(AssessmentRecord(
        check_id="J-01.annotation_and_space", rule_id="J-01",
        rule_version=rule_versions.rule_version("J-01"), scope=scope,
        outcome=Outcome.PASS if (same_annotation and same_space) else Outcome.NOT_ASSESSABLE,
        evidence={"space": left.space if same_space else None,
                  "left_space": left.space, "right_space": right.space,
                  "left_annotation_sha256": left.annotation.sha256,
                  "right_annotation_sha256": right.annotation.sha256},
        confidence=None, limitations=(), decision_basis=j01_basis))
    common_tissue = left.tissues() & right.tissues()
    fold = lambda labels: {" ".join(t.split()).casefold() for t in labels}
    if common_tissue:
        t_outcome, t_basis = Outcome.PASS, "samples of a common tissue exist"
    elif fold(left.tissues()) & fold(right.tissues()):
        # Labels differ only in case/whitespace: never merged silently (M-06), asked instead.
        t_outcome, t_basis = (Outcome.NEED_FACT, "tissue labels differ only in case or "
                              "whitespace; confirm they name the same tissue (M-06 label map)")
    else:
        t_outcome, t_basis = (Outcome.BLOCKED, "no tissue in common: these studies cannot "
                              "form one tissue-matched matrix")
    records.append(AssessmentRecord(
        check_id="M-03.common_tissue", rule_id="M-03",
        rule_version=rule_versions.rule_version("M-03"), scope=scope,
        outcome=t_outcome,
        evidence={"left_tissues": sorted(left.tissues()), "right_tissues": sorted(right.tissues()),
                  "common_tissues": sorted(common_tissue)},
        confidence=None, limitations=(), decision_basis=t_basis))
    tissue_evidence = {run.study_id: list(run.upload.metadata_limitations)
                       for run in (left, right)
                       if run.upload is not None and run.upload.metadata_limitations}
    if tissue_evidence:
        # Owner-approved tissue-evidence differences stay visible: a limitation, never a pass.
        records.append(AssessmentRecord(
            check_id="M-03.tissue_evidence", rule_id="M-03",
            rule_version=rule_versions.rule_version("M-03"), scope=scope,
            outcome=Outcome.LIMITATION, evidence={"limitations_by_study": tissue_evidence},
            confidence=None,
            limitations=tuple(f"{s}: {x}" for s, xs in tissue_evidence.items() for x in xs),
            decision_basis="tissue identity matched through an approved label map; "
                           "documented tissue-evidence differences are reported"))
    l_model = left.upload.biological_model_type if left.upload else None
    r_model = right.upload.biological_model_type if right.upload else None
    l_cl = left.upload.cell_line_or_model if left.upload else None
    r_cl = right.upload.cell_line_or_model if right.upload else None
    non_primary = {"cell_line", "organoid", "spheroid", "ipsc"}
    if l_model and r_model:
        if ({l_model, r_model} & {"primary_tissue"}) and ({l_model, r_model} & non_primary):
            records.append(AssessmentRecord(
                check_id="M-03.biological_model", rule_id="M-03",
                rule_version=rule_versions.rule_version("M-03"), scope=scope,
                outcome=Outcome.NEED_DECISION,
                evidence={"left_model": l_model, "right_model": r_model,
                          "left_cell_line": l_cl, "right_cell_line": r_cl},
                confidence=None, limitations=(),
                decision_basis="mixing primary tissue with cell line/organoid model within shared anatomical organ requires explicit purpose confirmation",
            ))
        elif l_model in non_primary and r_model in non_primary and ((l_cl and r_cl and l_cl != r_cl) or l_model != r_model):
            records.append(AssessmentRecord(
                check_id="M-03.biological_model", rule_id="M-03",
                rule_version=rule_versions.rule_version("M-03"), scope=scope,
                outcome=Outcome.LIMITATION,
                evidence={"left_model": l_model, "right_model": r_model,
                          "left_cell_line": l_cl, "right_cell_line": r_cl,
                          "plausible_quantitative_impact": False,
                          "limitation_kind": "biological_model_heterogeneity"},
                confidence=None,
                limitations=(
                    f"Same-organ biological model heterogeneity ({l_cl or l_model} vs {r_cl or r_model}); "
                    "technical integration does not imply biological equivalence or pooled-DE validity.",
                ),
                decision_basis="same-organ cell-line/model heterogeneity documented via J-03 L5 (does not imply biological equivalence)",
            ))
    state = combine_outcomes(records)
    from .integrate import (
        assess_donor_overlap,
        build_group_ledger_preview,
        build_j03_limitations,
        grade_j01,
        study_condition_structure,
    )
    pair_studies = [left.study_id, right.study_id]
    pair_runs = {left.study_id: left, right.study_id: right}
    preview_ledger = build_group_ledger_preview(pair_studies, pair_runs)
    structure = study_condition_structure(preview_ledger)
    donor_overlap = assess_donor_overlap(preview_ledger)
    passes = state in GATE_STATES
    j01 = grade_j01(
        pair_studies,
        pair_runs,
        records=records,
        passes_gate=passes,
        structure=structure,
        donor_overlap=donor_overlap,
    )
    j03 = build_j03_limitations(
        pair_studies,
        pair_runs,
        records=records,
        structure=structure,
        donor_overlap=donor_overlap,
        space=left.space if left.space == right.space else None,
    )
    return PairAssessment(
        left.study_id,
        right.study_id,
        tuple(records),
        state,
        j01_grades=j01,
        j03_limitations=j03,
    )


def _bron_kerbosch(r: set, p: set, x: set, adj: dict, out: list) -> None:
    if not p and not x:
        out.append(frozenset(r))
        return
    pivot = max(p | x, key=lambda v: len(adj[v] & p))
    for v in sorted(p - adj[pivot]):
        _bron_kerbosch(r | {v}, p & adj[v], x & adj[v], adj, out)
        p = p - {v}
        x = x | {v}


def group_metrics(group: frozenset, runs: dict[str, StudyRun]) -> dict:
    tissues = set.intersection(*(runs[s].tissues() for s in group))
    samples = sum(int(runs[s].sample_info["tissue"].isin(tissues).sum()) for s in group)
    genes = set.intersection(*(runs[s].genes for s in group))
    return {"studies": sorted(group), "common_tissues": sorted(tissues),
            "samples": samples, "shared_genes": len(genes)}


def plan_groups(runs: dict[str, StudyRun], pairs: dict[frozenset, PairAssessment]) -> dict:
    """Maximal valid groups (cliques of gate-passing pairs), primary = most samples."""
    admitted = sorted(s for s, r in runs.items() if r.status == "admitted")
    if len(admitted) > MAX_STUDIES_EXACT:
        raise ValueError(f"{len(admitted)} studies exceed the exact-enumeration cap "
                         f"{MAX_STUDIES_EXACT}; the shortfall must be reported, not approximated")
    adj = {s: set() for s in admitted}
    for key, pa in pairs.items():
        if pa.passes_gate:
            a, b = sorted(key)
            adj[a].add(b)
            adj[b].add(a)
    cliques: list[frozenset] = []
    _bron_kerbosch(set(), set(admitted), set(), adj, cliques)
    groups, rejected = [], []
    seen: set[frozenset] = set()

    def consider(clique: frozenset) -> None:
        if len(clique) < 2 or clique in seen:
            return
        seen.add(clique)
        metrics = group_metrics(clique, runs)
        if not metrics["common_tissues"]:
            rejected.append({**metrics, "reason": "no tissue shared by every study in the group; "
                                                  "maximal sub-groups were searched"})
            if len(clique) > 2:
                for study in sorted(clique):
                    consider(clique - {study})
        elif metrics["shared_genes"] == 0:
            rejected.append({**metrics, "reason": "no shared genes; no matrix can be produced"})
        else:
            groups.append(metrics)

    for clique in cliques:
        consider(clique)
    # keep only maximal valid groups (a sub-group of another valid group adds no matrix)
    valid = [frozenset(g["studies"]) for g in groups]
    groups = [g for g, key in zip(groups, valid) if not any(key < other for other in valid)]
    groups.sort(key=lambda g: (-g["samples"], -g["shared_genes"], -len(g["studies"]),
                               g["studies"]))
    for rank, g in enumerate(groups, start=1):
        g["group_id"] = f"G{rank}"
        g["role"] = "primary" if rank == 1 else "additional"
    ungrouped = sorted(set(admitted) - {s for g in groups for s in g["studies"]})
    return {"groups": groups, "rejected_cliques": rejected, "ungrouped_studies": ungrouped,
            "edges": sorted([sorted(k) for k, pa in pairs.items() if pa.passes_gate])}


def samples_unlocked_by_pairs(runs: dict[str, StudyRun], pairs: dict[frozenset, PairAssessment],
                              keys: list[frozenset]) -> int:
    """Additional samples in the largest valid group if these pairs passed the gate."""
    current = plan_groups(runs, pairs)["groups"]
    best_now = current[0]["samples"] if current else 0
    forced = dict(pairs)
    for key in keys:
        original = pairs[key]
        forced[key] = PairAssessment(original.left, original.right, original.records,
                                     State.COMPATIBLE)
    then = plan_groups(runs, forced)["groups"]
    return max(0, (then[0]["samples"] if then else 0) - best_now)


def all_pairs(runs: dict[str, StudyRun]) -> dict[frozenset, PairAssessment]:
    admitted = sorted(s for s, r in runs.items() if r.status == "admitted")
    return {frozenset((a, b)): assess_pair(runs[a], runs[b]) for a, b in combinations(admitted, 2)}
