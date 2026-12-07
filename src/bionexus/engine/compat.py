"""Compatibility gate and group planner for the general engine (design §6–§7).

J-02 v0.2 is evaluated by the existing, approved component logic
(``j02._component_outcome``); outcomes combine with J-04 unchanged. Only pairs
whose state is compatible or compatible_with_warnings are integration edges.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

from .. import rule_versions
from ..j02 import COMPONENTS, ComponentClaim, _component_outcome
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


def assess_pair(left: StudyRun, right: StudyRun) -> PairAssessment:
    if left.status != "admitted" or right.status != "admitted":
        raise ValueError("pair assessment requires two admitted study runs")
    scope = f"{left.study_id}|{right.study_id}"
    records: list[AssessmentRecord] = []
    lc, rc = _claims(left), _claims(right)
    for purpose in ("J02-P1", "J02-P2"):
        for component in COMPONENTS:
            # purpose-specific claim ("J02-P2:component") overrides the shared one
            key = f"{purpose}:{component}"
            outcome, basis, evidence, limits = _component_outcome(
                component, purpose, lc.get(key, lc.get(component)), rc.get(key, rc.get(component)),
                study_labels=(left.study_id, right.study_id))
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
