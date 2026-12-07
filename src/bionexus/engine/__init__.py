"""General multi-study integration engine (approved architecture, 2026-12-06).

Run-record verification replaces study whitelists. Stage S1 covers SP-T
(R4 TPM, R5 RPKM/FPKM) for N studies. See BIONEXUS_V1_TECHNICAL_DESIGN_20261206.md.
"""

from .model import Exclusion, PinnedAnnotation, StudyRun, StudyUpload
from .spt import prepare_spt_study
from .compat import assess_pair, plan_groups
from .integrate import integrate_group
from .run import run_spt_project

__all__ = [
    "Exclusion", "PinnedAnnotation", "StudyRun", "StudyUpload",
    "prepare_spt_study", "assess_pair", "plan_groups", "integrate_group",
    "run_spt_project",
]
