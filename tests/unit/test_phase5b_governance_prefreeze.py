"""Phase 5B unit tests: governance manifest, Set B preregistration, lockfile checks, and read-only enforcement."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from bionexus.rules import RuleRegistry, RuleStatus

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import verify_v1_prefreeze as prefreeze  # noqa: E402


def _copy_governance_tree(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "src" / "bionexus").mkdir(parents=True, exist_ok=True)
    for rel in (
        "V1_GOVERNANCE_DECISIONS.json",
        "V1_GOVERNANCE_DECISIONS.sha256",
        "SET_B_PREREGISTRATION.json",
        "SET_B_PREREGISTRATION.sha256",
        "rules_register.sha256",
        "src/bionexus/rules_register.json",
    ):
        shutil.copy2(REPO_ROOT / rel, root / rel)
    return root


def test_phase5b_P_governance_manifest_preregistration_and_lockfiles_pass():
    proc = subprocess.run(
        [sys.executable, "-B", str(SCRIPTS_DIR / "verify_v1_prefreeze.py"), "--json"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    rep = json.loads(proc.stdout)
    assert rep["read_only"] is True
    assert rep["technical_prefreeze_pass"] is True
    assert rep["rule_register"]["external_lockfile_status"] == "PASS"
    assert rep["governance_manifest"]["status"] == "PASS"
    assert rep["set_b_preregistration"]["status"] == "PASS"
    assert rep["set_b_preregistration"]["data_access_status"] == "metadata_policy_only_no_datasets_opened"
    # Legacy OD-3 and OD-4 V1 delivery blockers cleanly retired by Owner decision (approved_by stays null)
    assert rep["external_pending_approvals"] == []
    assert sorted(rep["governance_manifest"]["superseded_legacy_gates"]) == [
        "od3_unseen_accession_resolution",
        "od4_supervisor_review_and_j03_freeze",
    ]
    assert rep["governance_baselines"]["od3_unseen_accession_resolution"]["status"] == "SUPERSEDED_BY_OWNER"
    assert rep["governance_baselines"]["od4_supervisor_review_and_j03_freeze"]["status"] == "SUPERSEDED_BY_OWNER"
    assert rep["not_verifiable_items"] == ["v1_0_freeze_tag"]


def test_phase5b_N_tampered_lockfiles_or_missing_decisions_fail_closed(tmp_path):
    # 1. Tampering 1 byte in V1_GOVERNANCE_DECISIONS.json fails closed without repairing .sha256
    r1 = _copy_governance_tree(tmp_path / "case1")
    gov_p = r1 / "V1_GOVERNANCE_DECISIONS.json"
    sha_before = hashlib.sha256((r1 / "V1_GOVERNANCE_DECISIONS.sha256").read_bytes()).hexdigest()
    doc = json.loads(gov_p.read_text(encoding="utf-8"))
    doc["decisions"]["OD-1"]["status"] = "tampered_approval"
    gov_p.write_text(json.dumps(doc), encoding="utf-8")
    res1 = prefreeze.check_governance_manifest(r1)
    assert res1["status"] == "FAIL"
    assert hashlib.sha256((r1 / "V1_GOVERNANCE_DECISIONS.sha256").read_bytes()).hexdigest() == sha_before

    # 2. Tampering SET_B_PREREGISTRATION.json fails closed
    r2 = _copy_governance_tree(tmp_path / "case2")
    sb_p = r2 / "SET_B_PREREGISTRATION.json"
    sb_doc = json.loads(sb_p.read_text(encoding="utf-8"))
    sb_doc["data_access_status"] = "datasets_opened"
    sb_p.write_text(json.dumps(sb_doc), encoding="utf-8")
    assert prefreeze.check_set_b_preregistration(r2)["status"] == "FAIL"

    # 3. Tampering rules_register.sha256 fails closed
    r3 = _copy_governance_tree(tmp_path / "case3")
    (r3 / "rules_register.sha256").write_text("0" * 64 + "\n", encoding="utf-8")
    reg_res = prefreeze._check_rule_register(r3)
    assert reg_res["status"] == "FAIL"
    assert reg_res["external_lockfile_status"] == "FAIL"

    # 4. Missing required decision ID even with matching lockfile fails closed
    r4 = _copy_governance_tree(tmp_path / "case4")
    doc4 = json.loads((r4 / "V1_GOVERNANCE_DECISIONS.json").read_text(encoding="utf-8"))
    doc4["decisions"].pop("OD-4")
    (r4 / "V1_GOVERNANCE_DECISIONS.json").write_text(json.dumps(doc4), encoding="utf-8")
    (r4 / "V1_GOVERNANCE_DECISIONS.sha256").write_text(
        hashlib.sha256(json.dumps(doc4, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest() + "\n",
        encoding="utf-8",
    )
    assert prefreeze.check_governance_manifest(r4)["status"] == "FAIL"


def test_phase5b_E_missing_lockfile_reports_not_verifiable_and_never_creates_file(tmp_path):
    r_miss = _copy_governance_tree(tmp_path / "missing")
    (r_miss / "V1_GOVERNANCE_DECISIONS.sha256").unlink()
    (r_miss / "rules_register.sha256").unlink()

    gov_m = prefreeze.check_governance_manifest(r_miss)
    assert gov_m["status"] == "NOT_VERIFIABLE"
    assert not (r_miss / "V1_GOVERNANCE_DECISIONS.sha256").exists()

    reg_m = prefreeze._check_rule_register(r_miss)
    assert reg_m["external_lockfile_status"] == "NOT_VERIFIABLE"
    assert not (r_miss / "rules_register.sha256").exists()

    # All gated and conditional rules remain strictly disabled in RuleRegistry()
    reg = RuleRegistry()
    rows = json.loads((REPO_ROOT / "src" / "bionexus" / "rules_register.json").read_text(encoding="utf-8"))
    for row in rows:
        if row["status"] in {RuleStatus.ACCEPT_GATED.value, RuleStatus.CONDITIONAL.value}:
            assert reg.is_enabled(row["id"]) is False


def _write_canonical_manifest_and_lock(json_path: Path, sha_path: Path, doc: dict) -> None:
    json_path.write_text(json.dumps(doc), encoding="utf-8")
    digest = hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    sha_path.write_text(digest + "\n", encoding="utf-8")


def test_phase5b_N_malformed_json_binary_bytes_and_invalid_hex_fail_closed(tmp_path):
    # 1. Malformed JSON in governance, Set B, and rules_register.json
    r1 = _copy_governance_tree(tmp_path / "malformed_json")
    (r1 / "V1_GOVERNANCE_DECISIONS.json").write_text("{not valid json", encoding="utf-8")
    (r1 / "SET_B_PREREGISTRATION.json").write_text("{not valid json", encoding="utf-8")
    (r1 / "src" / "bionexus" / "rules_register.json").write_text("[{broken", encoding="utf-8")
    assert prefreeze.check_governance_manifest(r1)["status"] == "FAIL"
    assert prefreeze.check_set_b_preregistration(r1)["status"] == "FAIL"
    assert prefreeze._check_rule_register(r1)["status"] == "FAIL"

    # 2. Non-UTF-8 raw binary bytes in .json and .sha256 lockfiles fail closed (no UnicodeDecodeError)
    r2 = _copy_governance_tree(tmp_path / "binary_bytes")
    (r2 / "V1_GOVERNANCE_DECISIONS.json").write_bytes(b"\xff\xfe\x00\x80")
    (r2 / "SET_B_PREREGISTRATION.sha256").write_bytes(b"\xff\xfe\x00\x80")
    (r2 / "rules_register.sha256").write_bytes(b"\xff\xfe\x00\x80")
    assert prefreeze.check_governance_manifest(r2)["status"] == "FAIL"
    assert prefreeze.check_set_b_preregistration(r2)["status"] == "FAIL"
    reg_bin = prefreeze._check_rule_register(r2)
    assert reg_bin["status"] == "FAIL"
    assert reg_bin["external_lockfile_status"] == "FAIL"

    r2b = _copy_governance_tree(tmp_path / "binary_reg_json")
    (r2b / "src" / "bionexus" / "rules_register.json").write_bytes(b"\xff\xfe\x00\x80")
    assert prefreeze._check_rule_register(r2b)["status"] == "FAIL"

    # 3. Uppercase / short / non-hex digest strings fail closed
    r3 = _copy_governance_tree(tmp_path / "bad_hex")
    gov_sha = (r3 / "V1_GOVERNANCE_DECISIONS.sha256").read_text(encoding="utf-8").strip().upper()
    (r3 / "V1_GOVERNANCE_DECISIONS.sha256").write_text(gov_sha + "\n", encoding="utf-8")
    (r3 / "SET_B_PREREGISTRATION.sha256").write_text("abcd1234\n", encoding="utf-8")
    reg_sha = (r3 / "rules_register.sha256").read_text(encoding="utf-8").strip().upper()
    (r3 / "rules_register.sha256").write_text(reg_sha + "\n", encoding="utf-8")
    assert prefreeze.check_governance_manifest(r3)["status"] == "FAIL"
    assert prefreeze.check_set_b_preregistration(r3)["status"] == "FAIL"
    assert prefreeze._check_rule_register(r3)["external_lockfile_status"] == "FAIL"

    # 4. Missing JSON while .sha256 exists fails closed
    r4 = _copy_governance_tree(tmp_path / "missing_json")
    (r4 / "V1_GOVERNANCE_DECISIONS.json").unlink()
    (r4 / "SET_B_PREREGISTRATION.json").unlink()
    assert prefreeze.check_governance_manifest(r4)["status"] == "FAIL"
    assert prefreeze.check_set_b_preregistration(r4)["status"] == "FAIL"


def test_phase5b_N_governance_schema_decision_types_unsigned_approvals_and_transition(tmp_path):
    # 1. Wrong schema fails closed even with valid lockfile hash
    r1 = _copy_governance_tree(tmp_path / "bad_schema")
    doc1 = json.loads((r1 / "V1_GOVERNANCE_DECISIONS.json").read_text(encoding="utf-8"))
    doc1["schema"] = "bionexus.wrong_schema.v0"
    _write_canonical_manifest_and_lock(r1 / "V1_GOVERNANCE_DECISIONS.json", r1 / "V1_GOVERNANCE_DECISIONS.sha256", doc1)
    assert prefreeze.check_governance_manifest(r1)["status"] == "FAIL"

    # 2. Malformed non-dict decision entry fails closed instead of crashing
    r2 = _copy_governance_tree(tmp_path / "bad_entry")
    doc2 = json.loads((r2 / "V1_GOVERNANCE_DECISIONS.json").read_text(encoding="utf-8"))
    doc2["decisions"]["OD-3"] = "approved"
    _write_canonical_manifest_and_lock(r2 / "V1_GOVERNANCE_DECISIONS.json", r2 / "V1_GOVERNANCE_DECISIONS.sha256", doc2)
    assert prefreeze.check_governance_manifest(r2)["status"] == "FAIL"

    # 3. Claiming status="approved" with null or blank approved_by fails closed
    for label, approver in (("null_approver", None), ("blank_approver", "   ")):
        r3 = _copy_governance_tree(tmp_path / label)
        doc3 = json.loads((r3 / "V1_GOVERNANCE_DECISIONS.json").read_text(encoding="utf-8"))
        doc3["decisions"]["OD-3"]["status"] = "approved"
        doc3["decisions"]["OD-3"]["approved_by"] = approver
        _write_canonical_manifest_and_lock(r3 / "V1_GOVERNANCE_DECISIONS.json", r3 / "V1_GOVERNANCE_DECISIONS.sha256", doc3)
        assert prefreeze.check_governance_manifest(r3)["status"] == "FAIL"

    # 4. Valid future external approvals transition OD-3 and OD-4 from PENDING_EXTERNAL to PASS
    r4 = _copy_governance_tree(tmp_path / "signed_future")
    doc4 = json.loads((r4 / "V1_GOVERNANCE_DECISIONS.json").read_text(encoding="utf-8"))
    doc4["decisions"]["OD-3"]["status"] = "approved_owner_record"
    doc4["decisions"]["OD-3"]["approved_by"] = "External Owner (synthetic test fixture)"
    doc4["decisions"]["OD-4"]["status"] = "approved_supervisor_review"
    doc4["decisions"]["OD-4"]["approved_by"] = "External Supervisor (synthetic test fixture)"
    _write_canonical_manifest_and_lock(r4 / "V1_GOVERNANCE_DECISIONS.json", r4 / "V1_GOVERNANCE_DECISIONS.sha256", doc4)
    gov_m = prefreeze.check_governance_manifest(r4)
    assert gov_m["status"] == "PASS"
    assert gov_m["external_pending_approvals"] == []
    baselines = prefreeze._check_governance_baselines(r4, gov_manifest=gov_m)
    assert baselines["od3_unseen_accession_resolution"]["status"] == "PASS"
    assert baselines["od4_supervisor_review_and_j03_freeze"]["status"] == "PASS"


def test_phase5b_N_repo_root_rule_register_promotion_and_set_b_schema_constraints(tmp_path):
    # MEDIUM-3: promoting a gated rule to ACCEPT_M1 in repo_root fails even if rules_register.sha256 matches
    r1 = _copy_governance_tree(tmp_path / "promoted_rule")
    reg_p = r1 / "src" / "bionexus" / "rules_register.json"
    rows = json.loads(reg_p.read_text(encoding="utf-8"))
    for row in rows:
        if row["id"] == "B-04":
            row["status"] = RuleStatus.ACCEPT_M1.value
    reg_bytes = json.dumps(rows, indent=2).encode("utf-8")
    reg_p.write_bytes(reg_bytes)
    (r1 / "rules_register.sha256").write_text(hashlib.sha256(reg_bytes).hexdigest() + "\n", encoding="utf-8")
    res_reg = prefreeze._check_rule_register(r1)
    assert res_reg["status"] == "FAIL"
    assert "B-04" in res_reg["unexpectedly_enabled_rules"]

    # LOW-1: Set B schema mismatch, evaluation_limit != 1, and tuning_permitted != false fail closed
    for case_name, mutator in (
        ("wrong_schema", lambda d: d.__setitem__("schema", "bionexus.wrong.v1")),
        ("eval_limit_2", lambda d: d["pool_structure"]["B_main"].__setitem__("evaluation_limit", 2)),
        ("eval_limit_bool", lambda d: d["pool_structure"]["B_reserve"].__setitem__("evaluation_limit", True)),
        ("tuning_true", lambda d: d["pool_structure"]["B_reserve"].__setitem__("tuning_permitted", True)),
    ):
        r_sb = _copy_governance_tree(tmp_path / case_name)
        sb_doc = json.loads((r_sb / "SET_B_PREREGISTRATION.json").read_text(encoding="utf-8"))
        mutator(sb_doc)
        _write_canonical_manifest_and_lock(
            r_sb / "SET_B_PREREGISTRATION.json", r_sb / "SET_B_PREREGISTRATION.sha256", sb_doc
        )
        assert prefreeze.check_set_b_preregistration(r_sb)["status"] == "FAIL"


def test_phase5b_N_path_containment_rejection(tmp_path):
    # Path containment works across all platforms even without OS symlink privileges
    r_base = _copy_governance_tree(tmp_path / "base_repo")
    r_outside = _copy_governance_tree(tmp_path / "outside_repo")
    outside_res = prefreeze.check_canonical_lockfile(
        r_outside / "V1_GOVERNANCE_DECISIONS.json",
        r_outside / "V1_GOVERNANCE_DECISIONS.sha256",
        repo_root=r_base,
    )
    assert outside_res["status"] == "FAIL"
    assert "outside repo_root" in outside_res["reason"]


def test_phase5b_N_symlink_rejection(tmp_path):
    # Symlink rejection (skip cleanly if OS denies symlink creation privileges, e.g. WinError 1314)
    r_sym = _copy_governance_tree(tmp_path / "symlink_repo")
    ext_json = tmp_path / "external_gov.json"
    ext_json.write_bytes((r_sym / "V1_GOVERNANCE_DECISIONS.json").read_bytes())
    (r_sym / "V1_GOVERNANCE_DECISIONS.json").unlink()
    try:
        os.symlink(ext_json, r_sym / "V1_GOVERNANCE_DECISIONS.json")
    except OSError as exc:
        pytest.skip(f"OS symlink creation unavailable in current environment: {exc}")

    assert prefreeze.check_governance_manifest(r_sym)["status"] == "FAIL"
    reg_p = r_sym / "src" / "bionexus" / "rules_register.json"
    ext_reg = tmp_path / "external_reg.json"
    ext_reg.write_bytes(reg_p.read_bytes())
    reg_p.unlink()
    os.symlink(ext_reg, reg_p)
    assert prefreeze._check_rule_register(r_sym)["status"] == "FAIL"
