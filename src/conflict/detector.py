"""Formal, symbolic flow-rule conflict detector.

Implements the deterministic pairwise conflict taxonomy defined in
docs/formal_specification.md:
- Shadowing
- Redundancy
- Generalization
- Correlation
- Imbrication (calibrated cross-layer overlap)

Operates strictly over canonical Rule objects with no external runtime dependencies
or stochastic model inference.
"""

from __future__ import annotations

import ipaddress
from typing import Literal

from conflict.rule import L2_ADDRESS_FIELDS, MatchField, Rule

Relation = Literal["disjoint", "equal", "subset", "superset", "overlap"]

CONFLICT_TYPES = frozenset(
    {"Shadowing", "Redundancy", "Generalization", "Correlation", "Imbrication"}
)


def _to_range(value: object) -> tuple[int, int] | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return (value, value)
    if isinstance(value, tuple) and len(value) == 2:
        return (int(value[0]), int(value[1]))
    return None


def _value_relation(v1: object, v2: object) -> Relation:
    """Relation between two concrete (non-None) field constraints."""
    if isinstance(v1, ipaddress.IPv4Network) and isinstance(v2, ipaddress.IPv4Network):
        if v1 == v2:
            return "equal"
        if v1.subnet_of(v2):
            return "subset"
        if v2.subnet_of(v1):
            return "superset"
        return "disjoint"

    r1, r2 = _to_range(v1), _to_range(v2)
    if r1 is not None and r2 is not None:
        lo1, hi1 = r1
        lo2, hi2 = r2
        if (lo1, hi1) == (lo2, hi2):
            return "equal"
        if lo1 >= lo2 and hi1 <= hi2:
            return "subset"
        if lo2 >= lo1 and hi2 <= hi1:
            return "superset"
        if hi1 < lo2 or hi2 < lo1:
            return "disjoint"
        return "overlap"

    # Categorical or non-range values (e.g. protocol number, port string, MAC address)
    return "equal" if v1 == v2 else "disjoint"


def _relation_for_field(mf1: MatchField | None, mf2: MatchField | None) -> Relation:
    """Relation between rule 1's and rule 2's constraint on one field.

    An absent MatchField represents the universal set D_f (OpenFlow wildcard omission).
    """
    if mf1 is None and mf2 is None:
        return "equal"
    if mf1 is None:
        return "superset"  # r1 is unconstrained (universal) -> contains r2's constraint
    if mf2 is None:
        return "subset"    # r2 is unconstrained (universal) -> r1 is a subset of r2
    return _value_relation(mf1.value, mf2.value)


def match_space_relation(r1: Rule, r2: Rule) -> Relation:
    """Relation between two rules' overall match spaces (conjunction of all fields)."""
    fields = set(r1.match) | set(r2.match)

    saw_strict_subset = False
    saw_strict_superset = False

    for name in fields:
        rel = _relation_for_field(r1.match.get(name), r2.match.get(name))
        if rel == "disjoint":
            return "disjoint"
        if rel == "overlap":
            saw_strict_subset = saw_strict_superset = True
        elif rel == "subset":
            saw_strict_subset = True
        elif rel == "superset":
            saw_strict_superset = True

    if saw_strict_subset and saw_strict_superset:
        return "overlap"
    if saw_strict_subset:
        return "subset"
    if saw_strict_superset:
        return "superset"
    return "equal"


def same_action(r1: Rule, r2: Rule) -> bool:
    """Test action equivalence A1 ≡_A A2 as multiset equality of canonical actions."""
    return tuple(sorted(r1.actions)) == tuple(sorted(r2.actions))


def priority_order(r1: Rule, r2: Rule) -> tuple[Rule, Rule]:
    """Return (higher-priority, lower-priority). Ties break to r1 (incumbent precedence)."""
    p1 = r1.priority if r1.priority is not None else 0
    p2 = r2.priority if r2.priority is not None else 0
    return (r1, r2) if p1 >= p2 else (r2, r1)


def _exclusive_fields(r1: Rule, r2: Rule) -> set[str]:
    """Match fields present on exactly one side of the pair (symmetric difference)."""
    return set(r1.match) ^ set(r2.match)


def detect_conflict(r1: Rule, r2: Rule) -> tuple[bool, str | None]:
    """Classify a pair of flow rules per the formal specification.

    Returns (conflicting, conflict_type) where conflict_type is one of
    CONFLICT_TYPES or None if the rules do not conflict.
    """
    # Assumption 1: Rules on different switches or different tables do not compete.
    if not r1.matches_datapath(r2) or not r1.matches_table(r2):
        return False, None

    rel = match_space_relation(r1, r2)

    if rel == "disjoint":
        return False, None

    act_same = same_action(r1, r2)

    if rel == "overlap":
        if act_same:
            # Partial overlap with agreeing actions: no conflicting behavior observed.
            return False, None
        # Predicate 4 vs 5: Cross-layer L2 address constraint separates Imbrication from Correlation
        if _exclusive_fields(r1, r2) & L2_ADDRESS_FIELDS:
            return True, "Imbrication"
        return True, "Correlation"

    # rel in {"subset", "superset", "equal"}: one rule's match space is covered by the other
    if rel == "subset":
        specific, general = r1, r2
    elif rel == "superset":
        specific, general = r2, r1
    else:  # "equal"
        specific, general = r1, r2

    if act_same:
        return True, "Redundancy"

    higher, _lower = priority_order(r1, r2)
    if higher is specific:
        return True, "Generalization"
    return True, "Shadowing"
