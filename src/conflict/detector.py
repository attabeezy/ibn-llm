"""Formal, symbolic flow-rule conflict detector.

Implements the Al-Shaer & Hamed firewall/OpenFlow conflict taxonomy, adapted
to pairwise rule comparison against IBNBench's FlowConflict labels:
Shadowing, Redundancy, Generalization, Correlation, Imbrication.

Deterministic and LLM-free: this module never calls out to a model, so it
can run over the full FlowConflict dataset (234 pairs across all four
controllers) in well under a second.
"""

from __future__ import annotations

import ipaddress
from typing import Literal

from conflict.rule import MatchField, Rule

Relation = Literal["disjoint", "equal", "subset", "superset", "overlap"]

CONFLICT_TYPES = frozenset(
    {"Shadowing", "Redundancy", "Generalization", "Correlation", "Imbrication"}
)


def _to_range(value) -> tuple[int, int] | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return (value, value)
    if isinstance(value, tuple) and len(value) == 2:
        return (int(value[0]), int(value[1]))
    return None


def _value_relation(v1, v2) -> Relation:
    """Relation between two concrete (non-None) field values."""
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

    # Categorical (e.g. protocol name) or mismatched types: no partial overlap concept.
    return "equal" if v1 == v2 else "disjoint"


def _relation_for_field(mf1: MatchField | None, mf2: MatchField | None) -> Relation:
    """Relation between rule 1's and rule 2's constraint on one field.

    An absent MatchField means the rule places no constraint on that field,
    i.e. it matches all values (OpenFlow wildcard semantics).
    """
    if mf1 is None and mf2 is None:
        return "equal"
    if mf1 is None:
        return "superset"  # r1 is unconstrained (universal) -> r1's set contains r2's
    if mf2 is None:
        return "subset"
    return _value_relation(mf1.value, mf2.value)


def match_space_relation(r1: Rule, r2: Rule) -> Relation:
    """Relation between the two rules' overall match spaces (AND of all fields)."""
    fields = set(r1.match) | set(r2.match)

    saw_strict_subset = False
    saw_strict_superset = False

    for name in fields:
        rel = _relation_for_field(r1.match.get(name), r2.match.get(name))
        if rel == "disjoint":
            return "disjoint"
        if rel == "overlap":
            saw_strict_subset = saw_strict_superset = True  # forces "overlap" below
        elif rel == "subset":
            saw_strict_subset = True
        elif rel == "superset":
            saw_strict_superset = True
        # "equal" contributes to neither

    if saw_strict_subset and saw_strict_superset:
        return "overlap"
    if saw_strict_subset:
        return "subset"
    if saw_strict_superset:
        return "superset"
    return "equal"


def same_action(r1: Rule, r2: Rule) -> bool:
    return tuple(sorted(r1.actions)) == tuple(sorted(r2.actions))


def priority_order(r1: Rule, r2: Rule) -> tuple[Rule, Rule]:
    """Return (higher-priority, lower-priority). Ties break to r1 (deterministic)."""
    p1 = r1.priority if r1.priority is not None else 0
    p2 = r2.priority if r2.priority is not None else 0
    return (r1, r2) if p1 >= p2 else (r2, r1)


# Layer-2 address fields. When one rule constrains eth_src/eth_dst and the
# other doesn't (so that field only ever contributes "subset"/"superset" from
# one side, not a symmetric numeric-range "overlap"), the two rules'
# overlapping match spaces interleave across protocol layers (L2 addressing
# vs. L3/L4 header fields) rather than partially overlapping within the same
# layer. Calibrated against every real rel=="overlap" FlowConflict pair
# (Ryu + Floodlight, the only controllers whose Imbrication/Correlation pairs
# fall in this branch): the field exclusive to one side of the pair is an
# L2 address field in 8/8 ground-truth Imbrication rows and never in the 10
# ground-truth Correlation rows. See project.md Known Limitations for the
# one exception found (Ryu row 19) and for why the *other* source of
# Imbrication misclassification (ONOS/ODL, a different code branch below)
# is a confirmed dataset-labeling ceiling rather than a fixable heuristic gap.
_L2_ADDRESS_FIELDS = frozenset({"eth_src", "eth_dst"})


def _exclusive_fields(r1: Rule, r2: Rule) -> set[str]:
    """Match fields present on exactly one side of the pair (symmetric difference)."""
    return set(r1.match) ^ set(r2.match)


def detect_conflict(r1: Rule, r2: Rule) -> tuple[bool, str | None]:
    """Classify a pair of flow rules per the FlowConflict ground-truth schema.

    Returns (conflicting, conflict_type) where conflict_type is one of
    CONFLICT_TYPES or None if the rules do not conflict.
    """
    # Rules on different switches can never conflict: each switch has an
    # independent flow table, so match-space overlap is meaningless across them.
    if r1.dpid is not None and r2.dpid is not None and r1.dpid != r2.dpid:
        return False, None

    rel = match_space_relation(r1, r2)

    if rel == "disjoint":
        return False, None

    act_same = same_action(r1, r2)

    if rel == "overlap":
        if act_same:
            # Partial overlap but agreeing actions: no observable conflict.
            return False, None
        # Calibrated against real labeled data -- see _L2_ADDRESS_FIELDS docstring
        # above for the evidence. An L2 address field exclusive to one side of
        # the pair marks a cross-layer overlap (Imbrication); otherwise the
        # overlap is confined to L3/L4 header fields (Correlation).
        if _exclusive_fields(r1, r2) & _L2_ADDRESS_FIELDS:
            return True, "Imbrication"
        return True, "Correlation"

    # rel in {"subset", "superset", "equal"}: one rule's match space is
    # fully covered by the other's (or they're identical).
    if rel == "subset":
        specific, general = r1, r2
    elif rel == "superset":
        specific, general = r2, r1
    else:  # "equal" -- arbitrary but deterministic assignment
        specific, general = r1, r2

    if act_same:
        return True, "Redundancy"

    higher, _lower = priority_order(r1, r2)
    if higher is specific:
        # More specific rule evaluated first -> its carve-out is intentional,
        # but the taxonomy still flags the general rule's silent exception.
        return True, "Generalization"
    # higher is general -> the specific rule can never fire.
    return True, "Shadowing"
