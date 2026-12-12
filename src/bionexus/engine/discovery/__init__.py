"""Universal automated evidence discovery & dataset inspection package for BioNexus V1."""

from .claim_builder import (
    DEFAULT_USER_PURPOSE_ID,
    DEFAULT_USER_PURPOSE_LABEL,
    DEFAULT_USER_PURPOSE_SCOPE,
    build_additional_info_requests,
    build_j02_claims_from_discovery,
    detect_cross_study_triggers,
    discover_study_evidence,
)
from .geo_sra import (
    FORBIDDEN_ACCESSIONS,
    DiscoveryError,
    check_accession_allowed,
    discover_geo_sra_for_study,
    parse_series_matrix_bytes,
    parse_sra_experiment_xml,
    parse_sra_runinfo_bytes,
    verify_ncbi_rnaseq_counts_scale,
)
from .inspect import (
    detect_namespace,
    extract_accessions,
    inspect_matrix_file,
    inspect_metadata_file,
    inspect_uploaded_study,
)
from .references import (
    DEFAULT_HUMAN_REFERENCE_ID,
    ReferenceVerificationError,
    ensure_default_human_reference,
    list_pinned_references,
    resolve_pinned_reference,
)

__all__ = [
    "DEFAULT_HUMAN_REFERENCE_ID",
    "DEFAULT_USER_PURPOSE_ID",
    "DEFAULT_USER_PURPOSE_LABEL",
    "DEFAULT_USER_PURPOSE_SCOPE",
    "FORBIDDEN_ACCESSIONS",
    "DiscoveryError",
    "ReferenceVerificationError",
    "build_additional_info_requests",
    "build_j02_claims_from_discovery",
    "check_accession_allowed",
    "detect_cross_study_triggers",
    "detect_namespace",
    "discover_geo_sra_for_study",
    "discover_study_evidence",
    "ensure_default_human_reference",
    "extract_accessions",
    "inspect_matrix_file",
    "inspect_metadata_file",
    "inspect_uploaded_study",
    "list_pinned_references",
    "parse_series_matrix_bytes",
    "parse_sra_experiment_xml",
    "parse_sra_runinfo_bytes",
    "resolve_pinned_reference",
    "verify_ncbi_rnaseq_counts_scale",
]
