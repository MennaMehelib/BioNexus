"""Project-level run in one space (SP-T, or SP-P from stage S4): prepare every study,
assess pairs, plan groups, integrate every valid group, rank questions by samples
unlocked, write the report."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from ..provenance import sha256_file, _software_versions
from .compat import all_pairs, plan_groups, samples_unlocked_by_pairs
from .integrate import (
    SPACE_VALUE,
    GroupError,
    assess_donor_overlap,
    build_group_ledger_preview,
    build_j03_limitations,
    grade_j01,
    group_space,
    integrate_group,
    study_condition_structure,
)
from .model import PinnedAnnotation, StudyUpload
from .parse import ParseError, read_integer_matrix, read_matrix
from .spc import prepare_spc_study
from .spp import prepare_spp_study
from .spt import prepare_spt_study

PREPARE = {"SP-T": prepare_spt_study, "SP-P": prepare_spp_study, "SP-C": prepare_spc_study}


def _sample_count(run) -> int:
    if run.sample_ledger:
        return len(run.sample_ledger)
    try:
        if run.space == "SP-C":
            return read_integer_matrix(run.upload.matrix_path, allow_na=True).n_samples
        return len(read_matrix(run.upload.matrix_path).sample_ids)
    except (ParseError, OSError):
        return 0


def _questions(runs, pairs) -> list[dict]:
    items: list[dict] = []
    for run in runs.values():
        for q in run.questions:
            entry = dict(q)
            if q["level"] == "study":
                entry["samples_unlocked"] = _sample_count(run)
            items.append(entry)
    by_finding: dict[tuple, list[frozenset]] = {}
    for key, pa in pairs.items():
        if pa.passes_gate:
            continue
        open_checks = tuple(sorted(r.check_id for r in pa.records if r.outcome.value in
                                   {"need_fact", "need_decision", "not_assessable", "blocked"}))
        by_finding.setdefault(open_checks, []).append(key)
    for checks, keys in by_finding.items():
        affected = sorted("|".join(sorted(k)) for k in keys)
        items.append({"study": ", ".join(affected), "level": "pair", "rule_id": "J-04",
                      "question": f"Resolve {', '.join(checks)} for {len(keys)} study pair(s) "
                                  "(evidence or adjudication; J-02 v0.2)",
                      "open_findings": list(checks), "pairs": affected,
                      "samples_unlocked": samples_unlocked_by_pairs(runs, pairs, keys)})
    items.sort(key=lambda q: (-(q.get("samples_unlocked") or 0), -(q.get("genes_unlocked") or 0),
                              q["study"], q["rule_id"]))
    for rank, q in enumerate(items, start=1):
        q["rank"] = rank
    return items


def run_spt_project(uploads: list[StudyUpload], annotation: PinnedAnnotation,
                    out_dir: Path, *, offset: float = 1.0, integrate: bool = True,
                    extra_manifest: dict | None = None) -> dict:
    """Run SP-T. ``integrate=False`` (assess mode) stops before any matrix is built."""
    return run_space_project(uploads, annotation, out_dir, space="SP-T", offset=offset,
                             integrate=integrate, extra_manifest=extra_manifest)


def run_space_project(uploads: list[StudyUpload], annotation: PinnedAnnotation,
                      out_dir: Path, *, space: str = "SP-T", offset: float = 1.0,
                      integrate: bool = True, extra_manifest: dict | None = None) -> dict:
    """Run one space. ``integrate=False`` (assess mode) stops before any matrix is built."""
    if space not in PREPARE:
        raise ValueError(f"space must be one of {sorted(PREPARE)}")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if len({u.study_id for u in uploads}) != len(uploads):
        raise ValueError("study identifiers must be unique")
    runs = {u.study_id: PREPARE[space](u, annotation) for u in uploads}
    pairs = all_pairs(runs)
    plan = plan_groups(runs, pairs)

    group_results, group_failures = [], []
    eligible = []
    pair_records_by_group: dict[str, list] = {}
    for group in plan["groups"]:
        try:
            group_space(list(group["studies"]), runs)
            study_set = frozenset(group["studies"])
            g_pair_recs = [
                r
                for k, pa in pairs.items()
                if k <= study_set
                for r in pa.records
            ]
            pair_records_by_group[group["group_id"]] = g_pair_recs
            preview_ledger = build_group_ledger_preview(list(group["studies"]), runs)
            g_struct = study_condition_structure(preview_ledger)
            g_donor = assess_donor_overlap(preview_ledger)
            group["j01_grades"] = grade_j01(
                list(group["studies"]),
                runs,
                records=g_pair_recs,
                passes_gate=True,
                structure=g_struct,
                donor_overlap=g_donor,
            )
            group["j03_limitations"] = build_j03_limitations(
                list(group["studies"]),
                runs,
                records=g_pair_recs,
                structure=g_struct,
                donor_overlap=g_donor,
                space=space,
            )
            eligible.append(group)
        except GroupError as exc:       # e.g. an all-R1 group in SP-P (belongs to SP-C)
            group_failures.append({**group, "reason": str(exc)})
    for group in (eligible if integrate else []):
        try:
            group_results.append(
                integrate_group(
                    group,
                    runs,
                    offset,
                    out_dir / "groups" / group["group_id"],
                    pair_records=pair_records_by_group.get(group["group_id"], ()),
                )
            )
        except GroupError as exc:
            group_failures.append({**group, "reason": str(exc)})

    exclusions = [e.to_dict() for r in runs.values() for e in r.exclusions]
    for g in group_results:
        for e in g["group_exclusions"]:
            exclusions.append({**e, "group": g["group_id"]})
    pd.DataFrame(exclusions, columns=["level", "study", "item", "rule_id", "outcome", "reason",
                                      "unlock", "group"]).to_csv(
        out_dir / "exclusions.tsv", sep="\t", index=False, lineterminator="\n")
    questions = _questions(runs, pairs)
    dump = lambda obj, name: (out_dir / name).write_text(
        json.dumps(obj, indent=2, sort_keys=True, default=str), encoding="utf-8")
    dump({s: r.summary() for s, r in runs.items()}, "study_runs.json")
    dump([pa.to_dict() for pa in pairs.values()], "compatibility.json")
    dump({**plan, "integrated": [{k: v for k, v in g.items() if k != "group_exclusions"}
                                 for g in group_results],
          "failed": group_failures}, "groups.json")
    dump(questions, "questions.json")

    summary = {
        "mode": "integrate" if integrate else "assess",
        "space": space,
        **({SPACE_VALUE[space][1]: offset}
           if SPACE_VALUE[space][1] is not None
           else {"transformation": "uncorrected_raw_integer_counts"}),
        "planned_groups": [{"group_id": g["group_id"], "studies": g["studies"],
                            "samples": g["samples"], "shared_genes": g["shared_genes"],
                            "j01_grades": g.get("j01_grades")}
                           for g in eligible],
        "studies_uploaded": len(uploads),
        "studies_admitted": sorted(s for s, r in runs.items() if r.status == "admitted"),
        "studies_excluded": sorted(s for s, r in runs.items() if r.status != "admitted"),
        "groups": [{"group_id": g["group_id"], "role": g["role"], "studies": g["studies"],
                    "integrated_samples": g["integrated_samples"],
                    "shared_genes": g["shared_genes"], "validation_passed": g["validation_passed"],
                    "matrix_sha256": g["matrix_sha256"],
                    "j01_grades": g.get("j01_grades")} for g in group_results],
        "primary_group": group_results[0]["group_id"] if group_results else None,
        "pair_states": {"|".join(sorted(k)): pa.state.value for k, pa in pairs.items()},
        "exclusion_counts": pd.Series([e["level"] for e in exclusions]).value_counts().to_dict()
        if exclusions else {},
        "questions": len(questions),
    }
    (out_dir / "report.md").write_text(_report(summary, runs, pairs, plan, group_results,
                                               group_failures, questions), encoding="utf-8")
    outputs = sorted(str(p.relative_to(out_dir)).replace("\\", "/")
                     for p in out_dir.rglob("*") if p.is_file() and p.name != "run_manifest.json")
    manifest = {"schema": "bionexus.run_manifest.v1", **(extra_manifest or {}),
                "summary": summary, "annotation": annotation.to_dict(),
                "inputs": [{"study": u.study_id, "matrix": str(u.matrix_path),
                            "matrix_sha256": runs[u.study_id].matrix_sha256,
                            "metadata": str(u.metadata_path) if u.metadata_path else None,
                            "metadata_sha256": runs[u.study_id].metadata_sha256}
                           for u in uploads],
                "software_versions": _software_versions(),
                "outputs": {name: sha256_file(out_dir / name) for name in outputs}}
    (out_dir / "run_manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True),
                                               encoding="utf-8")
    return {"summary": summary, "runs": runs, "pairs": pairs, "plan": plan,
            "groups": group_results, "failed_groups": group_failures, "questions": questions}


def _report(summary, runs, pairs, plan, groups, failures, questions) -> str:
    space = summary["space"]
    value_label, offset_key, standing = SPACE_VALUE[space]
    title = (f"BioNexus integration report ({space})" if summary["mode"] == "integrate"
             else f"BioNexus compatibility assessment ({space}; assess mode: no matrix built)")
    space_line = (
        f"Space: {space} = {value_label}, {offset_key[len('offset_'):]} = {summary[offset_key]}"
        if offset_key is not None
        else f"Space: {space} = {value_label} (no library-size closure or log offset)"
    )
    lines = [f"# {title}", "", space_line, "", "## Outcome", ""]
    if groups:
        for g in groups:
            g_j01 = g.get("j01_grades") or {}
            j01_txt = (
                f"; J-01 (T={g_j01.get('T')}, Q={g_j01.get('Q')}, J={g_j01.get('J')})"
                if g_j01 else ""
            )
            lines.append(f"- **{g['group_id']} ({g['role']})**: studies {', '.join(g['studies'])}; "
                         f"{g['integrated_samples']} samples × {g['shared_genes']} shared genes; "
                         f"tissue {', '.join(g['common_tissues'])}; V-01 "
                         f"{'passed' if g['validation_passed'] else 'FAILED'}; "
                         f"matrix SHA-256 `{g['matrix_sha256']}`{j01_txt}")
    elif summary["mode"] == "assess":
        lines.append(f"- Assess mode: {len(summary['planned_groups'])} valid group(s) planned; "
                     "no matrix was built.")
        for g in summary["planned_groups"]:
            g_j01 = g.get("j01_grades") or {}
            j01_txt = (
                f"; J-01 (T={g_j01.get('T')}, Q={g_j01.get('Q')}, J={g_j01.get('J')})"
                if g_j01 else ""
            )
            lines.append(f"  - {g['group_id']}: {', '.join(g['studies'])} "
                         f"({g['samples']} samples × {g['shared_genes']} shared genes){j01_txt}")
    else:
        lines.append("- No valid group: no integrated matrix was produced.")
    for f in failures:
        lines.append(f"- Group {f['group_id']} produced no matrix: {f['reason']}")
    lines += ["", "## Studies", "", "| Study | Representation | Status | Retained samples | "
              "Canonical genes | Notes |", "|---|---|---|---|---|---|"]
    for s, r in runs.items():
        note = "; ".join(e.reason for e in r.exclusions if e.level == "study")
        rep = (f"{r.representation} ({r.representation_class})" if r.representation_class
               else r.representation)
        lines.append(f"| {s} | {rep} | {r.status} | {len(r.samples)} | "
                     f"{len(r.genes)} | {note} |")
    lines += ["", "## Pairwise compatibility (J-04 & J-01)", ""]
    for key, pa in pairs.items():
        j01_txt = (
            f" | J-01 (T={pa.j01_grades['T']}, Q={pa.j01_grades['Q']}, J={pa.j01_grades['J']})"
            if pa.j01_grades else ""
        )
        lines.append(f"- {' | '.join(sorted(key))}: **{pa.state.value}**"
                     f"{'' if pa.passes_gate else ' — integration gate closed'}{j01_txt}")
    if plan["ungrouped_studies"]:
        lines.append(f"- Admitted but in no valid group: {', '.join(plan['ungrouped_studies'])}")
    lines += ["", "## Exclusions", "",
              f"Counts by level: {summary['exclusion_counts']}. Full list: `exclusions.tsv`.", "",
              "## Questions (ranked by samples unlocked)", ""]
    for q in questions[:20]:
        lines.append(f"{q['rank']}. [{q['study']}] {q['question']} "
                     f"(samples unlocked: {q.get('samples_unlocked') or 0}"
                     f"{', genes: ' + str(q['genes_unlocked']) if q.get('genes_unlocked') else ''})")
    lines += ["", "## Limitations", ""]
    seen = list(standing)
    for lim in [lim for g in groups for lim in g["limitations"]] +             [lim for r in runs.values() for lim in r.limitations]:
        if lim not in seen:
            seen.append(lim)
    lines += [f"- {lim}" for lim in seen]

    j03_items: dict[tuple[str, str, str, str], dict] = {}
    for g in (groups or plan.get("groups") or []):
        for item in (g.get("j03_limitations") or {}).get("items", []):
            k = (item["code"], item["rule_id"], item["status"], item["reason"])
            j03_items[k] = item
    for pa in pairs.values():
        for item in (pa.j03_limitations or {}).get("items", []):
            k = (item["code"], item["rule_id"], item["status"], item["reason"])
            j03_items[k] = item
    if j03_items:
        j03_cat_status = "owner_approved_v1_active"
        for g in (groups or plan.get("groups") or []):
            st = (g.get("j03_limitations") or {}).get("catalogue_validation_status")
            if st:
                j03_cat_status = str(st)
                break
        lines += [
            "",
            f"### Structured Material Limitations (J-03; catalogue validation status: {j03_cat_status})",
            "",
        ]
        for k in sorted(j03_items):
            item = j03_items[k]
            lines.append(f"- [{item['code']}] ({item['rule_id']}, {item['status']}): {item['reason']}")
    return "\n".join(lines) + "\n"
