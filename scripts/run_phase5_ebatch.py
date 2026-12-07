"""Run Phase 5A deterministic synthetic E-BATCH experiments and write JSON/Markdown evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from bionexus.experiments import run_e_batch_synthetic


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Phase 5A synthetic E-BATCH experiment")
    parser.add_argument("--out", required=True, help="Output directory for JSON and Markdown evidence")
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    res = run_e_batch_synthetic()
    p_json = out_dir / "e_batch_synthetic.json"
    p_md = out_dir / "phase5_ebatch_summary.md"

    p_json.write_text(json.dumps(res, indent=2, sort_keys=True), encoding="utf-8")
    u = res["unconfounded_m07_none"]
    ub = res["unbalanced_unconfounded_m07_none"]
    md = [
        "# BioNexus Phase 5A Synthetic E-BATCH Experiment (Evidence Only)",
        "",
        "- Data class: `synthetic_only` (no restricted real datasets accessed)",
        "- Policy status: `evidence_only_no_auto_rule_change`",
        "",
        "## Balanced Unconfounded (`M-07 = none`) ComBat (`B-04`) Evaluation",
        f"- Executed: `{u['b04_executed']}` (B-05 structural passed: `{u['b05_passed']}`)",
        f"- Study variance share (B-01): `{u['before_b01']['total_variance_share_study']:.6f}` -> `{u['after_b01']['total_variance_share_study']:.6f}`",
        f"- PC1 study R^2 (B-01): `{u['before_b01']['pc1_r2_study']:.6f}` -> `{u['after_b01']['pc1_r2_study']:.6f}`",
        f"- Condition FC MAE: `{u['condition_signal_before']['fc_mae']:.6f}` -> `{u['condition_signal_after']['fc_mae']:.6f}`",
        f"- Condition FC Spearman: `{u['condition_signal_before']['fc_spearman']:.6f}` -> `{u['condition_signal_after']['fc_spearman']:.6f}`",
        "",
        "## Unbalanced Unconfounded (`S1` 4L/2N vs `S2` 2L/4N) Comparison",
        f"- B-04 covariate-preserving FC MAE / RMSE: `{ub['condition_signal_after']['fc_mae']:.6f}` / `{ub['condition_signal_after']['fc_rmse']:.6f}`",
        f"- Batch-only centering baseline FC MAE / RMSE: `{ub['condition_signal_batch_only_baseline']['fc_mae']:.6f}` / `{ub['condition_signal_batch_only_baseline']['fc_rmse']:.6f}`",
        f"- Study variance share (B-01): `{ub['before_b01']['total_variance_share_study']:.6f}` -> B-04 `{ub['after_b01']['total_variance_share_study']:.6f}`",
        "",
        "## Confounded & B-03 Fail-Closed Verification",
        f"- Partial confounded executed: `{res['confounded_m07_partial']['b04_executed']}` (failed: `{res['confounded_m07_partial']['failed_conditions']}`)",
        f"- Complete confounded executed: `{res['confounded_m07_complete']['b04_executed']}` (failed: `{res['confounded_m07_complete']['failed_conditions']}`)",
        f"- B-03 ComBat-seq contract valid / solver_implemented: `{res['b03_spc_contract']['contract_valid']}` / `{res['b03_spc_contract']['solver_implemented']}`",
    ]
    p_md.write_text("\n".join(md) + "\n", encoding="utf-8")

    print(
        json.dumps(
            {
                "output_dir": str(out_dir),
                "files": {
                    "e_batch_synthetic.json": hashlib.sha256(p_json.read_bytes()).hexdigest(),
                    "phase5_ebatch_summary.md": hashlib.sha256(p_md.read_bytes()).hexdigest(),
                },
                "unconfounded_study_var_before": u["before_b01"]["total_variance_share_study"],
                "unconfounded_study_var_after": u["after_b01"]["total_variance_share_study"],
                "unconfounded_fc_spearman_after": u["condition_signal_after"]["fc_spearman"],
                "unbalanced_b04_fc_mae": ub["condition_signal_after"]["fc_mae"],
                "unbalanced_batch_only_baseline_fc_mae": ub["condition_signal_batch_only_baseline"]["fc_mae"],
                "partial_confounded_executed": res["confounded_m07_partial"]["b04_executed"],
                "complete_confounded_executed": res["confounded_m07_complete"]["b04_executed"],
                "b03_solver_implemented": res["b03_spc_contract"]["solver_implemented"],
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
