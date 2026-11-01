"""Pairwise packet-space analysis under the research-v1 bounded profile."""
from __future__ import annotations
import ipaddress
from typing import Literal
from conflict.rule import L2_ADDRESS_FIELDS, MatchField, Rule, ContractViolationError, UnknownContextError
from conflict.results import PairAnalysis, ParseResult

Relation = Literal["disjoint", "equal", "subset", "superset", "overlap"]
CONFLICT_TYPES = frozenset({"Shadowing", "Redundancy", "Generalization", "Correlation", "Imbrication", "Ambiguous precedence"})


def _value_relation(v1: object, v2: object) -> Relation:
    if isinstance(v1, ipaddress.IPv4Network) and isinstance(v2, ipaddress.IPv4Network):
        if v1 == v2:
            return "equal"
        if v1.subnet_of(v2):
            return "subset"
        if v2.subnet_of(v1):
            return "superset"
        return "disjoint"
    return "equal" if v1 == v2 else "disjoint"


def _relation_for_field(mf1: MatchField | None, mf2: MatchField | None) -> Relation:
    # An IPv4 /0 constrains header presence via its inserted EtherType, but
    # does not constrain the address dimension within IPv4 packets.
    if mf1 and isinstance(mf1.value, ipaddress.IPv4Network) and mf1.value.prefixlen == 0:
        mf1 = None
    if mf2 and isinstance(mf2.value, ipaddress.IPv4Network) and mf2.value.prefixlen == 0:
        mf2 = None
    if mf1 is None and mf2 is None:
        return "equal"
    if mf1 is None:
        return "superset"
    if mf2 is None:
        return "subset"
    return _value_relation(mf1.value, mf2.value)


def _require_rule(rule: Rule) -> None:
    if type(rule) is not Rule:
        raise ContractViolationError("Analysis requires a validated canonical Rule; legacy rules are diagnostic only")


def match_space_relation(r1: Rule, r2: Rule) -> Relation:
    _require_rule(r1)
    _require_rule(r2)
    subset = superset = False
    for name in set(r1.match) | set(r2.match):
        rel = _relation_for_field(r1.match.get(name), r2.match.get(name))
        if rel == "disjoint":
            return "disjoint"
        subset |= rel == "subset"
        superset |= rel == "superset"
    if subset and superset:
        return "overlap"
    return "subset" if subset else "superset" if superset else "equal"


def same_action(r1: Rule, r2: Rule) -> bool:
    _require_rule(r1)
    _require_rule(r2)
    return r1.actions == r2.actions


def priority_order(r1: Rule, r2: Rule) -> tuple[Rule, Rule] | None:
    """Return higher/lower rules, or None for a tie (no precedence assumption)."""
    if r1.priority == r2.priority:
        return None
    return (r1, r2) if r1.priority > r2.priority else (r2, r1)


def _exclusive_fields(r1: Rule, r2: Rule) -> set[str]:
    """Historical exclusive-L2 heuristic, unchanged and never a semantic primitive."""
    return set(r1.match) ^ set(r2.match)


def analyze_pair(first: Rule | ParseResult, second: Rule | ParseResult) -> PairAnalysis:
    def parsed(value):
        if isinstance(value, ParseResult):
            return value
        _require_rule(value)
        return ParseResult(str(value.provenance.get("controller", "canonical")), value.raw, "accepted", value)
    parses = (parsed(first), parsed(second))
    # Both parse results are retained; deterministic category precedence does
    # not conceal a different failure on the other side.
    for status in ("malformed", "unsupported", "invalid_semantics"):
        if any(p.status == status for p in parses):
            return PairAnalysis(status, parses, "unavailable", reasons=tuple(f"rule{i+1}:{r}" for i, p in enumerate(parses) for r in p.reasons))
    r1, r2 = (p.rule for p in parses)
    if r1 is None or r2 is None:
        raise ContractViolationError("Accepted parse result requires a Rule")
    _require_rule(r1)
    _require_rule(r2)
    rel = match_space_relation(r1, r2)
    equal = same_action(r1, r2)
    priority = "equal" if r1.priority == r2.priority else "first_higher" if r1.priority > r2.priority else "second_higher"
    evidence = dict(parses=parses, relation=rel, action_equal=equal, priority=priority)
    if r1.table_id != r2.table_id or (r1.dpid is not None and r2.dpid is not None and r1.dpid != r2.dpid):
        return PairAnalysis("analyzed", context="separate", interaction=False, explanation="separate_processing_contexts", **evidence)
    if r1.dpid is None or r2.dpid is None:
        return PairAnalysis("unknown_context", context="unknown", reasons=("Missing switch identity; supply an explicit context assumption",), **evidence)
    assumed = any(a.startswith("context:") for r in (r1, r2) for a in r.assumptions)
    context = "same_assumed" if assumed else "same_known"
    if rel == "disjoint":
        explanation, interaction, legacy = "disjoint", False, None
    elif equal:
        interaction = rel != "overlap"
        explanation = "redundancy" if interaction else "partial_overlap_same_action"
        legacy = "Redundancy" if interaction else None
    elif priority == "equal":
        explanation, interaction, legacy = "ambiguous_precedence", True, "Ambiguous precedence"
        if rel == "overlap":
            # Preserve the original overlap label mapping even when the
            # canonical explanation correctly identifies ambiguous precedence.
            legacy = "Imbrication" if _exclusive_fields(r1, r2) & L2_ADDRESS_FIELDS else "Correlation"
    elif rel == "overlap":
        explanation, interaction = "partial_overlap_different_actions", True
        legacy = "Imbrication" if _exclusive_fields(r1, r2) & L2_ADDRESS_FIELDS else "Correlation"
    else:
        higher, _ = priority_order(r1, r2)
        specific = r1 if rel == "subset" else r2 if rel == "superset" else None
        explanation = "higher_priority_exception" if higher is specific else "complete_shadowing"
        interaction = True
        legacy = "Generalization" if higher is specific else "Shadowing"
    return PairAnalysis("analyzed", context=context, interaction=interaction, explanation=explanation, legacy_type=legacy, **evidence)


def detect_conflict(r1: Rule, r2: Rule) -> tuple[bool, str | None]:
    """Compatibility tuple view. Unknown context raises; no false prediction."""
    result = analyze_pair(r1, r2)
    if result.interaction is None:
        raise UnknownContextError("; ".join(result.reasons))
    return result.interaction, result.legacy_type
