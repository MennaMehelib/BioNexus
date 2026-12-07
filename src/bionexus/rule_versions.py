"""Registry-backed rule versions: the single runtime source of ``rule_version`` values.

``rule_version`` is the version of the rule in ``rules_register.json`` in force when an
assessment record or provenance step is emitted (BIONEXUS M1.5 §5, VC-1). Emitting code
must call ``rule_versions.rule_version(rule_id)`` through this module, not keep its own
version constant.
"""

from __future__ import annotations

from functools import lru_cache

from .rules import RuleRegistry


@lru_cache(maxsize=1)
def _registry() -> RuleRegistry:
    return RuleRegistry()


def rule_version(rule_id: str) -> str:
    """Return the register version of ``rule_id``; ``KeyError`` for an unknown id."""
    return _registry().version(rule_id)
