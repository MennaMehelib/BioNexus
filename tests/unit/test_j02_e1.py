"""E1 (Owner-approved 2026-12-06, addendum 29.6.14): equal documented values for the
CONDITIONAL P1 components #7-#10 and P1 source annotation."""

from __future__ import annotations

from dataclasses import replace

import pytest

from bionexus.j02 import (CRITICALITY, E1_COMPONENTS, SAMPLE_SCOPE_ALL, ComponentClaim,
                          _component_outcome)
from bionexus.records import Outcome

H = "a" * 64


def _c(value="PAIRED", **kw):
    base = dict(value=value, citation="producer record (SRA analysis XML)",
                source_scope="study:all runs", source_level="producer file",
                evidence_sha256=(H,), complete=True, sample_scope=SAMPLE_SCOPE_ALL)
    base.update(kw)
    return ComponentClaim(**base)


def test_e1_scope_is_exactly_the_approved_components():
    assert E1_COMPONENTS == {"read_length", "library_layout", "strandedness",
                             "library_preparation", "source_annotation"}
    assert all(CRITICALITY[c][0] == "CONDITIONAL" for c in E1_COMPONENTS)


@pytest.mark.parametrize("component", sorted(E1_COMPONENTS))
@pytest.mark.parametrize("applicability", [None, "UNRESOLVED"])
def test_e1_equal_values_pass_with_outcome_invariant_applicability(component, applicability):
    out, basis, ev, _ = _component_outcome(component, "J02-P1", _c(applicability=applicability),
                                           _c(applicability=applicability))
    assert out is Outcome.PASS and basis.startswith("E1")
    assert ev["evidence_policy"] == "E1"
    assert ev["applicability_determination"] == "not determined; outcome-invariant (E1)"


def _without_e1(component, left, right, purpose="J02-P1"):
    return _component_outcome(component, purpose, left, right)[0]


@pytest.mark.parametrize("left,right", [
    (_c(), _c("SINGLE")),                                      # values differ
    (_c(), _c(sample_scope=None)),                             # scope not stated
    (_c(), _c(sample_scope="partial")),                        # part of the samples
    (_c(), _c(conflicting_evidence=("run X says otherwise",))),  # contradicted
    (_c(), _c(evidence_sha256=())),                            # not file-bound
    (_c(), _c(evidence_sha256=("nothex",))),
    (_c(), _c(citation=" ")),                                  # not cited
    (_c(), _c(complete=False, missing_route="need_fact")),    # incomplete
    (_c(), _c(temporarily_inaccessible=("source offline",))),
    (_c(), None),
])
def test_e1_not_applied_when_any_condition_fails(left, right):
    assert _without_e1("library_layout", left, right) is not Outcome.PASS


@pytest.mark.parametrize("component", ["read_fragment_assignment_method",
                                       "ambiguous_multimapping_handling",
                                       "quantifier_software_identity_version",
                                       "relevant_software_settings"])
def test_e1_never_for_components_3_to_6(component):
    assert _without_e1(component, _c("featureCounts"), _c("featureCounts")) is not Outcome.PASS


def test_e1_never_for_p2_source_annotation():
    assert CRITICALITY["source_annotation"][1] == "CONDITIONAL"
    assert _without_e1("source_annotation", _c("GCF"), _c("GCF"), purpose="J02-P2") \
        is not Outcome.PASS


def test_unchanged_behaviour_without_sample_scope():
    """Pre-E1 claims (no sample_scope) keep their v0.2 outcome."""
    out, _, ev, _ = _component_outcome("strandedness", "J02-P1", _c(sample_scope=None),
                                       _c(sample_scope=None))
    assert out is Outcome.NOT_ASSESSABLE and "evidence_policy" not in ev


def test_resolved_applicability_unchanged():
    ok = dict(applicability="APPLIES", applicability_basis="kit documents it",
              applicability_evidence=("doc",))
    out, basis, ev, _ = _component_outcome("library_layout", "J02-P1", _c(**ok), _c(**ok))
    assert out is Outcome.PASS and not basis.startswith("E1") and "evidence_policy" not in ev
    out2 = _component_outcome("library_layout", "J02-P1", _c(**ok), _c("SINGLE", **ok))[0]
    assert out2 is not Outcome.PASS
