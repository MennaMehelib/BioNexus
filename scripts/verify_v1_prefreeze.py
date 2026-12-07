"""Read-only BioNexus V1 pre-freeze verification checker.

Strict guarantees:
- Read-only with respect to repository source, fixtures, manifests, and governance files.
- Uses temporary directories solely for disposable dual-run reproducibility checks.
- Never rewrites, repairs, or generates expected hashes.
- Never deletes, stages, or modifies untracked files; reports tracked vs untracked separately.
- Reports NOT_VERIFIABLE when an expected hash or governance artifact is absent rather than
  inventing expected values.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from bionexus.engine.model import PinnedAnnotation, StudyUpload
from bionexus.engine.project import EXIT_OK, run_project, verify_run
from bionexus.engine.synthetic import build_fixture, claims as synthetic_claims, claims_to_json, gene_id, write_annotation, write_project
from bionexus.rules import RuleRegistry, RuleStatus

# Protected T1.7 SHA-256 baseline recorded in BIONEXUS_RECORD.md
PROTECTED_T17_BASELINE: dict[str, str] = {
    "src/bionexus/metadata.py": "9f6315efa934a32f94171b5446e9ae1c12784bc4ac9ab0b6396a8407f631d7aa",
    "src/bionexus/duplicates.py": "c94e7988ec52e565a7c52e5809dbc8de21335aca750bb4570ca0857a7626fdb2",
    "tests/unit/test_metadata.py": "5a75d557292647ccf01adedfe469993f04c283804b0b25b72dfc809d1694a118",
    "tests/unit/test_duplicates.py": "8a3f2fddc3f0e505e8ecd47a5c2ff994bd12af105d0c54b215e3fe4989e59deb",
}


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run_git(args: list[str]) -> tuple[int, str, str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def _check_git_state() -> dict:
    rc_b, branch, _ = _run_git(["branch", "--show-current"])
    rc_h, head, _ = _run_git(["rev-parse", "HEAD"])
    rc_t, tracked_out, _ = _run_git(["status", "--short", "-uno"])
    rc_s, short_out, _ = _run_git(["status", "--short"])
    rc_u, untracked_out, _ = _run_git(["ls-files", "--others", "--exclude-standard"])
    tracked_lines = [ln for ln in tracked_out.splitlines() if ln.strip()]
    untracked_status_entries = [ln[3:] for ln in short_out.splitlines() if ln.startswith("?? ")]
    untracked_expanded_files = [ln for ln in untracked_out.splitlines() if ln.strip()]
    return {
        "status": "PASS" if (rc_b == 0 and rc_h == 0 and rc_t == 0 and rc_s == 0 and rc_u == 0) else "FAIL",
        "branch": branch,
        "head": head,
        "tracked_clean": len(tracked_lines) == 0,
        "tracked_clean_required_for_freeze": True,
        "freeze_working_tree_ready": len(tracked_lines) == 0,
        "tracked_modified_or_staged": tracked_lines,
        "untracked_status_entries": len(untracked_status_entries),
        "untracked_files_expanded": len(untracked_expanded_files),
        "untracked_status_entries_sample": untracked_status_entries[:15],
        "untracked_files_expanded_sample": untracked_expanded_files[:15],
    }


def _check_protected_t17() -> dict:
    results = {}
    all_ok = True
    for rel, expected in PROTECTED_T17_BASELINE.items():
        p = REPO_ROOT / rel
        if not p.is_file():
            results[rel] = {"status": "FAIL", "reason": "file missing"}
            all_ok = False
            continue
        actual = _sha256_file(p)
        ok = actual == expected
        if not ok:
            all_ok = False
        results[rel] = {"status": "PASS" if ok else "FAIL", "expected": expected, "actual": actual}
    return {"status": "PASS" if all_ok else "FAIL", "files": results}


def _check_frozen_fixtures() -> dict:
    fix_root = REPO_ROOT / "tests" / "integration" / "fixtures"
    sha_path = fix_root / "expected_outcomes.sha256"
    manifest_path = fix_root / "expected_outcomes.json"
    if not sha_path.is_file() or not manifest_path.is_file():
        return {"status": "NOT_VERIFIABLE", "reason": "expected_outcomes.json or expected_outcomes.sha256 missing"}
    pinned = sha_path.read_text(encoding="utf-8").strip()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    fixtures = manifest["fixtures"]
    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
    actual = hashlib.sha256(canonical).hexdigest()
    manifest_ok = actual == pinned
    fixture_mismatches: list[str] = []
    for spec in fixtures:
        fdir = fix_root / spec["dir"]
        for fname, exp_sha in spec["file_hashes"].items():
            fp = fdir / fname
            if not fp.is_file() or _sha256_file(fp) != exp_sha:
                fixture_mismatches.append(f"{spec['id']}/{fname}")
    ok = manifest_ok and not fixture_mismatches
    return {
        "status": "PASS" if ok else "FAIL",
        "fixture_count": len(fixtures),
        "expected_outcomes_sha256": pinned,
        "actual_canonical_sha256": actual,
        "fixture_file_mismatches": fixture_mismatches,
    }


def _check_rule_register() -> dict:
    reg_path = REPO_ROOT / "src" / "bionexus" / "rules_register.json"
    if not reg_path.is_file():
        return {"status": "NOT_VERIFIABLE", "reason": "rules_register.json missing"}
    rows = json.loads(reg_path.read_text(encoding="utf-8"))
    reg = RuleRegistry()
    enabled_gated_or_cond = [
        r["id"]
        for r in rows
        if r["status"] in {RuleStatus.ACCEPT_GATED.value, RuleStatus.CONDITIONAL.value}
        and reg.is_enabled(r["id"])
    ]
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    sha_lock_file = REPO_ROOT / "rules_register.sha256"
    lock_status = (
        "PASS"
        if (sha_lock_file.is_file() and sha_lock_file.read_text(encoding="utf-8").strip() == _sha256_file(reg_path))
        else ("FAIL" if sha_lock_file.is_file() else "NOT_VERIFIABLE")
    )
    return {
        "status": "PASS" if not enabled_gated_or_cond else "FAIL",
        "sha256": _sha256_file(reg_path),
        "status_counts": counts,
        "gated_and_conditional_disabled_by_default": len(enabled_gated_or_cond) == 0,
        "unexpectedly_enabled_rules": enabled_gated_or_cond,
        "external_lockfile_status": lock_status,
    }


def _check_coverage() -> dict:
    cov_script = REPO_ROOT / "scripts" / "coverage_report.py"
    if not cov_script.is_file():
        return {"status": "NOT_VERIFIABLE", "reason": "scripts/coverage_report.py missing"}
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC_ROOT)
    proc = subprocess.run(
        [sys.executable, "-B", str(cov_script), "--json"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return {"status": "FAIL", "returncode": proc.returncode, "stderr": proc.stderr.strip()}
    report = json.loads(proc.stdout)
    ok = bool(report.get("ac8_pass")) and bool(report.get("v1_accept_m1_pass"))
    return {
        "status": "PASS" if ok else "FAIL",
        "ac8_pass": report.get("ac8_pass"),
        "v1_accept_m1_count": report.get("v1_accept_m1_count"),
        "v1_accept_m1_pass": report.get("v1_accept_m1_pass"),
    }


def _run_dual_repro() -> dict:
    with tempfile.TemporaryDirectory(prefix="bionexus_prefreeze_") as tmp:
        root = Path(tmp)
        results: dict[str, dict] = {}

        # SP-T dual run
        fx_spt = build_fixture(root / "in_spt")
        p_spt = write_project(fx_spt, root / "proj_spt.json", mode="integrate")
        c1, r1 = run_project(p_spt, root / "spt_1", mode="integrate")
        c2, r2 = run_project(p_spt, root / "spt_2", mode="integrate")
        v1 = verify_run(root / "spt_1")["passed"]
        v2 = verify_run(root / "spt_2")["passed"]
        s1 = r1["groups"][0]["matrix_sha256"] if r1["groups"] else None
        s2 = r2["groups"][0]["matrix_sha256"] if r2["groups"] else None
        results["SP-T"] = {
            "status": "PASS" if (c1 == EXIT_OK and c2 == EXIT_OK and v1 and v2 and s1 and s1 == s2) else "FAIL",
            "matrix_sha256": s1,
            "deterministic_match": bool(s1 and s1 == s2),
            "verify_run": bool(v1 and v2),
        }

        # SP-P dual run (counts + estimated_counts mixed -> valid SP-P group)
        ann_spp = write_annotation(root)
        g1, g2 = gene_id(1), gene_id(2)
        m1 = root / "spp1.tsv"
        m1.write_text(f"gene_id\tp1\tp2\n{g1}\t100\t200\n{g2}\t300\t400\n", encoding="utf-8", newline="\n")
        m2 = root / "spp2.tsv"
        m2.write_text(f"gene_id\tp3\tp4\n{g1}\t150.5\t250.5\n{g2}\t350.5\t450.5\n", encoding="utf-8", newline="\n")
        md1 = root / "spp1_m.tsv"
        md1.write_text("sample_id\ttissue\tcondition\np1\tskin\tlesional\np2\tskin\tnormal\n", encoding="utf-8", newline="\n")
        md2 = root / "spp2_m.tsv"
        md2.write_text("sample_id\ttissue\tcondition\np3\tskin\tlesional\np4\tskin\tnormal\n", encoding="utf-8", newline="\n")
        cl = claims_to_json(synthetic_claims("length-normalized gene-level quantification (tool A)"))
        proj_spp = root / "proj_spp.json"
        proj_spp.write_text(
            json.dumps(
                {
                    "schema": "bionexus.project.v1",
                    "data_class": "synthetic",
                    "mode": "integrate",
                    "space": "SP-P",
                    "offset_c_P": 1.0,
                    "annotation": {
                        "path": str(ann_spp.path),
                        "release": ann_spp.release,
                        "sha256": ann_spp.sha256,
                    },
                    "studies": [
                        {
                            "study_id": "PP1",
                            "matrix": {"path": str(m1), "sha256": _sha256_file(m1)},
                            "representation": "counts",
                            "representation_citation": "raw",
                            "id_namespace": "ensembl_gene",
                            "metadata": {"path": str(md1), "sha256": _sha256_file(md1), "sample_column": "sample_id", "tissue_column": "tissue", "condition_column": "condition"},
                            "j02_claims": cl,
                        },
                        {
                            "study_id": "PP2",
                            "matrix": {"path": str(m2), "sha256": _sha256_file(m2)},
                            "representation": "estimated_counts",
                            "representation_citation": "rsem",
                            "id_namespace": "ensembl_gene",
                            "metadata": {"path": str(md2), "sha256": _sha256_file(md2), "sample_column": "sample_id", "tissue_column": "tissue", "condition_column": "condition"},
                            "j02_claims": cl,
                        },
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        c1, r1 = run_project(proj_spp, root / "spp_1", mode="integrate")
        c2, r2 = run_project(proj_spp, root / "spp_2", mode="integrate")
        v1 = verify_run(root / "spp_1")["passed"]
        v2 = verify_run(root / "spp_2")["passed"]
        s1 = r1["groups"][0]["matrix_sha256"] if r1["groups"] else None
        s2 = r2["groups"][0]["matrix_sha256"] if r2["groups"] else None
        results["SP-P"] = {
            "status": "PASS" if (c1 == EXIT_OK and c2 == EXIT_OK and v1 and v2 and s1 and s1 == s2) else "FAIL",
            "matrix_sha256": s1,
            "deterministic_match": bool(s1 and s1 == s2),
            "verify_run": bool(v1 and v2),
        }

        # SP-C dual run (including 9007199254740993 exact int64 preservation)
        cm1 = root / "spc1.tsv"
        cm1.write_text(f"gene_id\tc1\tc2\n{g1}\t9007199254740993\t20\n{g2}\t30\t40\n", encoding="utf-8", newline="\n")
        cm2 = root / "spc2.tsv"
        cm2.write_text(f"gene_id\tc3\tc4\n{g1}\t9007199254740995\t60\n{g2}\t70\t80\n", encoding="utf-8", newline="\n")
        cmd1 = root / "spc1_m.tsv"
        cmd1.write_text("sample_id\ttissue\tcondition\nc1\tskin\tlesional\nc2\tskin\tnormal\n", encoding="utf-8", newline="\n")
        cmd2 = root / "spc2_m.tsv"
        cmd2.write_text("sample_id\ttissue\tcondition\nc3\tskin\tlesional\nc4\tskin\tnormal\n", encoding="utf-8", newline="\n")
        proj_spc = root / "proj_spc.json"
        proj_spc.write_text(
            json.dumps(
                {
                    "schema": "bionexus.project.v1",
                    "data_class": "synthetic",
                    "mode": "integrate",
                    "space": "SP-C",
                    "annotation": {
                        "path": str(ann_spp.path),
                        "release": ann_spp.release,
                        "sha256": ann_spp.sha256,
                    },
                    "studies": [
                        {
                            "study_id": "CC1",
                            "matrix": {"path": str(cm1), "sha256": _sha256_file(cm1)},
                            "representation": "counts",
                            "representation_citation": "raw counts",
                            "id_namespace": "ensembl_gene",
                            "metadata": {"path": str(cmd1), "sha256": _sha256_file(cmd1), "sample_column": "sample_id", "tissue_column": "tissue", "condition_column": "condition"},
                            "j02_claims": cl,
                        },
                        {
                            "study_id": "CC2",
                            "matrix": {"path": str(cm2), "sha256": _sha256_file(cm2)},
                            "representation": "counts",
                            "representation_citation": "raw counts",
                            "id_namespace": "ensembl_gene",
                            "metadata": {"path": str(cmd2), "sha256": _sha256_file(cmd2), "sample_column": "sample_id", "tissue_column": "tissue", "condition_column": "condition"},
                            "j02_claims": cl,
                        },
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        c1, r1 = run_project(proj_spc, root / "spc_1", mode="integrate")
        c2, r2 = run_project(proj_spc, root / "spc_2", mode="integrate")
        v1 = verify_run(root / "spc_1")["passed"]
        v2 = verify_run(root / "spc_2")["passed"]
        s1 = r1["groups"][0]["matrix_sha256"] if r1["groups"] else None
        s2 = r2["groups"][0]["matrix_sha256"] if r2["groups"] else None
        results["SP-C"] = {
            "status": "PASS" if (c1 == EXIT_OK and c2 == EXIT_OK and v1 and v2 and s1 and s1 == s2) else "FAIL",
            "matrix_sha256": s1,
            "deterministic_match": bool(s1 and s1 == s2),
            "verify_run": bool(v1 and v2),
        }

        all_ok = all(item["status"] == "PASS" for item in results.values())
        return {"status": "PASS" if all_ok else "FAIL", "spaces": results}


def _check_governance_baselines() -> dict:
    """Report NOT_VERIFIABLE when freeze/governance artifacts do not exist in the repository."""
    rc_tag, tags_out, _ = _run_git(["tag", "--points-at", "HEAD"])
    has_v1_tag = rc_tag == 0 and any("v1.0" in t or "freeze" in t.lower() for t in tags_out.splitlines())
    set_b_path = REPO_ROOT / "SET_B_PREREGISTRATION.json"
    return {
        "od1_batch_policy_amendment": {"status": "NOT_VERIFIABLE", "reason": "no signed OD-1 decision artifact in repository"},
        "od3_unseen_accession_resolution": {"status": "NOT_VERIFIABLE", "reason": "restricted U accession ledger is external to repository"},
        "od4_supervisor_review_and_j03_freeze": {"status": "NOT_VERIFIABLE", "reason": "J-03 catalogue remains pending_od4_supervisor_review"},
        "set_b_preregistration_criteria": {
            "status": "PASS" if set_b_path.is_file() else "NOT_VERIFIABLE",
            "reason": "present" if set_b_path.is_file() else "no pre-registered Set B criteria file present",
        },
        "v1_0_freeze_tag": {
            "status": "PASS" if has_v1_tag else "NOT_VERIFIABLE",
            "reason": "freeze tag present on HEAD" if has_v1_tag else "no V1.0 freeze git tag present on HEAD",
        },
    }


def collect_prefreeze_report() -> dict:
    git_state = _check_git_state()
    protected = _check_protected_t17()
    fixtures = _check_frozen_fixtures()
    register = _check_rule_register()
    coverage = _check_coverage()
    repro = _run_dual_repro()
    gov = _check_governance_baselines()

    technical_checks = [protected, fixtures, register, coverage, repro]
    technical_pass = all(c["status"] == "PASS" for c in technical_checks)
    not_verifiable = [k for k, v in gov.items() if v["status"] == "NOT_VERIFIABLE"]
    if register.get("external_lockfile_status") == "NOT_VERIFIABLE":
        not_verifiable.append("rules_register_external_sha256_lockfile")

    return {
        "read_only": True,
        "technical_prefreeze_pass": technical_pass,
        "git_state": git_state,
        "protected_t17": protected,
        "frozen_fixtures_f01_f31": fixtures,
        "rule_register": register,
        "coverage_gates": coverage,
        "dual_run_reproducibility": repro,
        "governance_baselines": gov,
        "not_verifiable_items": not_verifiable,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only BioNexus V1 pre-freeze verification checker")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    report = collect_prefreeze_report()
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(f"Branch: {report['git_state']['branch']} @ {report['git_state']['head']}")
        print(
            f"Tracked clean: {report['git_state']['tracked_clean']} "
            f"(tracked_clean_required_for_freeze={report['git_state']['tracked_clean_required_for_freeze']}; "
            f"untracked preserved: {report['git_state']['untracked_status_entries']} status entries / "
            f"{report['git_state']['untracked_files_expanded']} expanded files)"
        )
        print(f"Protected T1.7 hashes: {report['protected_t17']['status']}")
        print(f"Frozen F01-F31 fixtures: {report['frozen_fixtures_f01_f31']['status']}")
        print(f"Rule register disabled defaults: {report['rule_register']['status']}")
        print(f"Coverage gates (AC8 15 + ACCEPT_M1 25): {report['coverage_gates']['status']}")
        print(f"Dual-run reproducibility (SP-T/SP-P/SP-C): {report['dual_run_reproducibility']['status']}")
        print(f"NOT_VERIFIABLE governance baselines: {', '.join(report['not_verifiable_items']) or 'none'}")
        print(f"Technical pre-freeze overall: {'PASS' if report['technical_prefreeze_pass'] else 'FAIL'}")

    return 0 if report["technical_prefreeze_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
