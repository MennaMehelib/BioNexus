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
import re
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


SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _validate_repo_path(path: Path, repo_root: Path) -> str | None:
    """Reject symlinks and any path whose resolved target escapes repo_root."""
    if path.is_symlink():
        return f"{path.name} is a symlink (rejected)"
    try:
        root_resolved = repo_root.resolve()
        path_resolved = path.resolve()
        path_resolved.relative_to(root_resolved)
    except (OSError, ValueError):
        return f"{path.name} resolves outside repo_root"
    return None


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


def check_canonical_lockfile(
    json_path: Path,
    sha_path: Path,
    *,
    required_top_keys: tuple[str, ...] = (),
    repo_root: Path | None = None,
) -> dict:
    """Strictly read-only canonical JSON + SHA-256 lockfile verification (never writes/repairs)."""
    base_root = repo_root if repo_root is not None else json_path.parent
    if json_path.is_symlink():
        return {"status": "FAIL", "reason": f"{json_path.name} is a symlink (rejected)"}
    if sha_path.is_symlink():
        return {"status": "FAIL", "reason": f"{sha_path.name} is a symlink (rejected)"}
    if not json_path.is_file() and not sha_path.is_file():
        return {"status": "NOT_VERIFIABLE", "reason": f"{json_path.name} and {sha_path.name} not present"}
    if not sha_path.is_file():
        return {"status": "NOT_VERIFIABLE", "reason": f"{sha_path.name} missing (will not auto-generate)"}
    if not json_path.is_file():
        return {"status": "FAIL", "reason": f"{json_path.name} missing while {sha_path.name} exists"}

    for candidate in (json_path, sha_path):
        err = _validate_repo_path(candidate, base_root)
        if err is not None:
            return {"status": "FAIL", "reason": err}

    try:
        doc = json.loads(json_path.read_text(encoding="utf-8"))
        pinned = sha_path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {"status": "FAIL", "reason": f"unreadable or malformed JSON/lockfile: {exc}"}
    if not SHA256_HEX_RE.fullmatch(pinned):
        return {"status": "FAIL", "reason": f"{sha_path.name} is not a valid lowercase 64-char SHA-256 hex string"}
    if not isinstance(doc, dict):
        return {"status": "FAIL", "reason": f"{json_path.name} top-level must be a JSON object"}
    missing = [k for k in required_top_keys if k not in doc]
    if missing:
        return {"status": "FAIL", "reason": f"{json_path.name} missing required keys: {missing}"}
    canonical = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode("utf-8")
    actual = hashlib.sha256(canonical).hexdigest()
    if actual != pinned:
        return {
            "status": "FAIL",
            "reason": f"{json_path.name} canonical SHA-256 mismatch against {sha_path.name}",
            "expected_sha256": pinned,
            "actual_sha256": actual,
        }
    return {"status": "PASS", "sha256": actual, "pinned_sha256": pinned, "doc": doc}


def _check_rule_register(repo_root: Path = REPO_ROOT) -> dict:
    reg_path = repo_root / "src" / "bionexus" / "rules_register.json"
    sha_lock_file = repo_root / "rules_register.sha256"
    if reg_path.is_symlink():
        return {"status": "FAIL", "reason": "rules_register.json is a symlink (rejected)"}
    if sha_lock_file.is_symlink():
        return {"status": "FAIL", "reason": "rules_register.sha256 is a symlink (rejected)"}
    if not reg_path.is_file():
        return {"status": "NOT_VERIFIABLE", "reason": "rules_register.json missing"}

    reg_err = _validate_repo_path(reg_path, repo_root)
    if reg_err is not None:
        return {"status": "FAIL", "reason": reg_err}
    if sha_lock_file.exists():
        lock_err = _validate_repo_path(sha_lock_file, repo_root)
        if lock_err is not None:
            return {"status": "FAIL", "reason": lock_err}

    try:
        rows = json.loads(reg_path.read_text(encoding="utf-8"))
        actual_sha = _sha256_file(reg_path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {"status": "FAIL", "reason": f"unreadable or malformed rules_register.json: {exc}"}

    if not isinstance(rows, list):
        return {"status": "FAIL", "reason": "rules_register.json top-level must be a JSON array"}

    repo_status_map: dict[str, RuleStatus] = {}
    counts: dict[str, int] = {}
    repo_explicit_enabled: set[str] = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not isinstance(row.get("status"), str):
            return {"status": "FAIL", "reason": "rules_register.json contains malformed rule entry"}
        try:
            st = RuleStatus(row["status"])
        except ValueError as exc:
            return {"status": "FAIL", "reason": f"rules_register.json invalid rule status: {exc}"}
        rid = row["id"]
        if rid in repo_status_map:
            return {"status": "FAIL", "reason": f"rules_register.json duplicate rule id: {rid}"}
        repo_status_map[rid] = st
        counts[st.value] = counts.get(st.value, 0) + 1
        if st in {RuleStatus.ACCEPT_GATED, RuleStatus.CONDITIONAL} and (
            row.get("enabled") is True or row.get("default_enabled") is True
        ):
            repo_explicit_enabled.add(rid)

    reg = RuleRegistry()
    unexpectedly_enabled: set[str] = set(repo_explicit_enabled)
    for rid, st in repo_status_map.items():
        if st in {RuleStatus.ACCEPT_GATED, RuleStatus.CONDITIONAL}:
            if rid in reg._rules and reg.is_enabled(rid):
                unexpectedly_enabled.add(rid)
    for rid, meta in reg._rules.items():
        if meta["status"] in {RuleStatus.ACCEPT_GATED, RuleStatus.CONDITIONAL}:
            if reg.is_enabled(rid) or repo_status_map.get(rid) is RuleStatus.ACCEPT_M1:
                unexpectedly_enabled.add(rid)
    enabled_gated_or_cond = sorted(unexpectedly_enabled)

    if sha_lock_file.is_file():
        try:
            pinned = sha_lock_file.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError):
            lock_status = "FAIL"
        else:
            lock_status = "PASS" if (SHA256_HEX_RE.fullmatch(pinned) and pinned == actual_sha) else "FAIL"
    elif sha_lock_file.exists():
        lock_status = "FAIL"
    else:
        lock_status = "NOT_VERIFIABLE"

    ok = (len(enabled_gated_or_cond) == 0) and (lock_status != "FAIL")
    return {
        "status": "PASS" if ok else "FAIL",
        "sha256": actual_sha,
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


def _has_valid_approver(entry: dict) -> bool:
    approver = entry.get("approved_by")
    return isinstance(approver, str) and bool(approver.strip())


def check_governance_manifest(repo_root: Path = REPO_ROOT) -> dict:
    """Verify canonical V1_GOVERNANCE_DECISIONS.json + lockfile and track external pending approvals."""
    res = check_canonical_lockfile(
        repo_root / "V1_GOVERNANCE_DECISIONS.json",
        repo_root / "V1_GOVERNANCE_DECISIONS.sha256",
        required_top_keys=("schema", "recorded_at_utc", "authority_basis", "decisions"),
        repo_root=repo_root,
    )
    if res["status"] != "PASS":
        return res
    doc = res.pop("doc")
    if doc.get("schema") != "bionexus.v1_governance_decisions.v1":
        return {"status": "FAIL", "reason": f"V1_GOVERNANCE_DECISIONS.json unexpected schema: {doc.get('schema')!r}"}
    decisions = doc.get("decisions")
    required_ids = ("OD-1", "OD-3", "OD-4", "R-03", "T-05", "B-03")
    if not isinstance(decisions, dict) or any(rid not in decisions for rid in required_ids):
        missing = [rid for rid in required_ids if not isinstance(decisions, dict) or rid not in decisions]
        return {"status": "FAIL", "reason": f"V1_GOVERNANCE_DECISIONS.json missing decisions: {missing}"}

    for rid, entry in decisions.items():
        if not isinstance(entry, dict):
            return {"status": "FAIL", "reason": f"V1_GOVERNANCE_DECISIONS.json decision {rid!r} must be a JSON object"}
        raw_status = entry.get("status")
        if not isinstance(raw_status, str) or not raw_status.strip():
            return {"status": "FAIL", "reason": f"V1_GOVERNANCE_DECISIONS.json decision {rid!r} missing valid status"}
        norm_status = raw_status.strip().lower()
        if norm_status == "approved" or norm_status.startswith("approved_"):
            if not _has_valid_approver(entry):
                return {
                    "status": "FAIL",
                    "reason": f"V1_GOVERNANCE_DECISIONS.json decision {rid!r} claims approved without non-empty approved_by",
                }

    pending_external: list[str] = []
    superseded_legacy: list[str] = []
    for key, gate_name in (
        ("OD-3", "od3_unseen_accession_resolution"),
        ("OD-4", "od4_supervisor_review_and_j03_freeze"),
    ):
        entry = decisions[key]
        st_low = str(entry["status"]).strip().lower()
        is_approved = (st_low == "approved" or st_low.startswith("approved_")) and _has_valid_approver(entry)
        if is_approved:
            continue
        if entry.get("superseded_for_v1_delivery") is True or st_low.startswith(("retired_", "deferred_post_v1")):
            superseded_legacy.append(gate_name)
        elif st_low.startswith("pending") or not _has_valid_approver(entry):
            pending_external.append(gate_name)

    return {
        "status": "PASS",
        "schema": doc["schema"],
        "sha256": res["sha256"],
        "pinned_sha256": res["pinned_sha256"],
        "recorded_decision_ids": sorted(decisions.keys()),
        "v1_conservative_statuses": {k: str(decisions[k]["status"]) for k in required_ids},
        "external_pending_approvals": pending_external,
        "superseded_legacy_gates": superseded_legacy,
    }


def check_set_b_preregistration(repo_root: Path = REPO_ROOT) -> dict:
    """Verify canonical SET_B_PREREGISTRATION.json + lockfile (metadata policy only, no datasets opened)."""
    res = check_canonical_lockfile(
        repo_root / "SET_B_PREREGISTRATION.json",
        repo_root / "SET_B_PREREGISTRATION.sha256",
        required_top_keys=(
            "schema",
            "data_access_status",
            "pool_structure",
            "required_role_slots",
            "leakage_and_exclusion_policy",
            "pre_registered_acceptance_criteria",
        ),
        repo_root=repo_root,
    )
    if res["status"] != "PASS":
        return res
    doc = res.pop("doc")
    if doc.get("schema") != "bionexus.set_b_preregistration.v1":
        return {"status": "FAIL", "reason": f"SET_B_PREREGISTRATION.json unexpected schema: {doc.get('schema')!r}"}
    if doc.get("data_access_status") != "metadata_policy_only_no_datasets_opened":
        return {"status": "FAIL", "reason": "SET_B_PREREGISTRATION.json data_access_status unexpected"}
    pool_structure = doc.get("pool_structure")
    if not isinstance(pool_structure, dict):
        return {"status": "FAIL", "reason": "SET_B_PREREGISTRATION.json pool_structure must be a JSON object"}
    for pool_name in ("B_main", "B_reserve"):
        pool = pool_structure.get(pool_name)
        if not isinstance(pool, dict):
            return {"status": "FAIL", "reason": f"SET_B_PREREGISTRATION.json missing pool {pool_name!r}"}
        eval_limit = pool.get("evaluation_limit")
        if isinstance(eval_limit, bool) or eval_limit != 1:
            return {"status": "FAIL", "reason": f"SET_B_PREREGISTRATION.json {pool_name}.evaluation_limit must be 1"}
        if pool.get("tuning_permitted") is not False:
            return {"status": "FAIL", "reason": f"SET_B_PREREGISTRATION.json {pool_name}.tuning_permitted must be false"}
    role_slots = doc.get("required_role_slots")
    if not isinstance(role_slots, dict):
        return {"status": "FAIL", "reason": "SET_B_PREREGISTRATION.json required_role_slots must be a JSON object"}
    return {
        "status": "PASS",
        "schema": doc["schema"],
        "sha256": res["sha256"],
        "pinned_sha256": res["pinned_sha256"],
        "data_access_status": doc["data_access_status"],
        "accession_selection_status": doc.get("accession_selection_status"),
        "role_slots": sorted(role_slots.keys()),
    }


def _check_governance_baselines(
    repo_root: Path = REPO_ROOT,
    *,
    gov_manifest: dict | None = None,
    set_b: dict | None = None,
) -> dict:
    """Report signed manifest status, freeze tag status, and honest pending external approvals."""
    rc_tag, tags_out, _ = _run_git(["tag", "--points-at", "HEAD"])
    has_v1_tag = rc_tag == 0 and any("v1.0" in t or "freeze" in t.lower() for t in tags_out.splitlines())
    gov_m = gov_manifest if gov_manifest is not None else check_governance_manifest(repo_root)
    set_b_res = set_b if set_b is not None else check_set_b_preregistration(repo_root)
    pending_ext = set(gov_m.get("external_pending_approvals", []))
    superseded = set(gov_m.get("superseded_legacy_gates", []))

    gov_status = gov_m.get("status")
    if "od3_unseen_accession_resolution" in superseded:
        od3_status = "SUPERSEDED_BY_OWNER"
        od3_reason = "external Owner closure deferred post-V1 by OWNER-V1-GOVERNANCE-ALIGNMENT-2026-12-08 (Set U stays conservatively excluded; approved_by remains null)"
    elif "od3_unseen_accession_resolution" in pending_ext:
        od3_status = "PENDING_EXTERNAL"
        od3_reason = "external Owner resolution pending (conflicting accession conservatively kept in locked U)"
    elif gov_status == "PASS":
        od3_status = "PASS"
        od3_reason = "external Owner resolution recorded in signed governance manifest"
    else:
        od3_status = gov_status
        od3_reason = gov_m.get("reason", "governance manifest missing or invalid")

    if "od4_supervisor_review_and_j03_freeze" in superseded:
        od4_status = "SUPERSEDED_BY_OWNER"
        od4_reason = "legacy OD-4 V1 blocker retired by OWNER-V1-GOVERNANCE-ALIGNMENT-2026-12-08 (external Supervisor approval never obtained/fabricated; J-03 operates under owner_approved_v1_active while B-01..B-04 stay disabled)"
    elif "od4_supervisor_review_and_j03_freeze" in pending_ext:
        od4_status = "PENDING_EXTERNAL"
        od4_reason = "external Supervisor review pending; J-03 retains pending_od4_supervisor_review tag"
    elif gov_status == "PASS":
        od4_status = "PASS"
        od4_reason = "external Supervisor review recorded in signed governance manifest"
    else:
        od4_status = gov_status
        od4_reason = gov_m.get("reason", "governance manifest missing or invalid")

    return {
        "od1_batch_policy_amendment": {
            "status": "PASS" if gov_status == "PASS" else gov_status,
            "v1_disposition": gov_m.get("v1_conservative_statuses", {}).get("OD-1", "unknown"),
            "reason": "V1 keeps B-02..B-04 disabled by default; locked §28 baseline unchanged"
            if gov_status == "PASS"
            else gov_m.get("reason", "governance manifest missing or invalid"),
        },
        "od3_unseen_accession_resolution": {
            "status": od3_status,
            "reason": od3_reason,
        },
        "od4_supervisor_review_and_j03_freeze": {
            "status": od4_status,
            "reason": od4_reason,
        },
        "set_b_preregistration_criteria": {
            "status": set_b_res.get("status"),
            "sha256": set_b_res.get("sha256"),
            "reason": "hash-locked metadata preregistration verified (no datasets opened)"
            if set_b_res.get("status") == "PASS"
            else set_b_res.get("reason", "missing or invalid Set B preregistration"),
        },
        "v1_0_freeze_tag": {
            "status": "PASS" if has_v1_tag else "NOT_VERIFIABLE",
            "reason": "freeze tag present on HEAD" if has_v1_tag else "no V1.0 freeze git tag present on HEAD",
        },
    }


def collect_prefreeze_report(repo_root: Path = REPO_ROOT) -> dict:
    git_state = _check_git_state()
    protected = _check_protected_t17()
    fixtures = _check_frozen_fixtures()
    register = _check_rule_register(repo_root)
    coverage = _check_coverage()
    repro = _run_dual_repro()
    gov_manifest = check_governance_manifest(repo_root)
    set_b = check_set_b_preregistration(repo_root)
    gov = _check_governance_baselines(repo_root, gov_manifest=gov_manifest, set_b=set_b)

    technical_checks = [protected, fixtures, register, coverage, repro, gov_manifest, set_b]
    technical_pass = all(c["status"] == "PASS" for c in technical_checks)
    not_verifiable = [k for k, v in gov.items() if v["status"] == "NOT_VERIFIABLE"]
    if register.get("external_lockfile_status") == "NOT_VERIFIABLE":
        not_verifiable.append("rules_register_external_sha256_lockfile")
    external_pending = [k for k, v in gov.items() if v["status"] == "PENDING_EXTERNAL"]

    return {
        "read_only": True,
        "technical_prefreeze_pass": technical_pass,
        "git_state": git_state,
        "protected_t17": protected,
        "frozen_fixtures_f01_f31": fixtures,
        "rule_register": register,
        "coverage_gates": coverage,
        "dual_run_reproducibility": repro,
        "governance_manifest": gov_manifest,
        "set_b_preregistration": set_b,
        "governance_baselines": gov,
        "external_pending_approvals": external_pending,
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
        print(f"Governance manifest lockfile: {report['governance_manifest']['status']}")
        print(f"Set B preregistration lockfile: {report['set_b_preregistration']['status']}")
        print(f"External pending approvals: {', '.join(report['external_pending_approvals']) or 'none'}")
        print(f"NOT_VERIFIABLE items: {', '.join(report['not_verifiable_items']) or 'none'}")
        print(f"Technical pre-freeze overall: {'PASS' if report['technical_prefreeze_pass'] else 'FAIL'}")

    return 0 if report["technical_prefreeze_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
