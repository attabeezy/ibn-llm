"""Canonical structured representation of a single SDN flow rule.

Both the FlowConflict rule-string parser (parse_rule.py) and the Intent2Flow
LLM output (parser/intent_parser.py's dict schema) map into this one
representation, so detector.py only ever operates on Rule objects.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field
from typing import Union

RangeValue = tuple[int, int]
FieldValue = Union[int, str, RangeValue, "ipaddress.IPv4Network"]

# Fields whose values are IPv4 networks/addresses.
IP_FIELDS = {"ipv4_src", "ipv4_dst"}


@dataclass(frozen=True)
class MatchField:
    """One match predicate, e.g. ipv4_dst = 10.0.0.3/32, or tcp_dst = 80."""

    name: str
    value: FieldValue


@dataclass(frozen=True)
class Rule:
    raw: str
    dpid: int | str | None = None
    table_id: int | None = None
    priority: int | None = None
    match: dict[str, MatchField] = field(default_factory=dict)
    actions: tuple[str, ...] = ()
    parse_ok: bool = True


def _normalize_action(action) -> str:
    """Turn one action dict/str from an Intent2Flow-style rule into a canonical token."""
    if isinstance(action, str):
        return action.upper()
    if isinstance(action, dict):
        kind = str(action.get("type", "")).upper()
        if "port" in action:
            return f"{kind}:{action['port']}"
        return kind
    return str(action).upper()


def _normalize_match_value(name: str, value) -> FieldValue:
    if name in IP_FIELDS:
        # Bare IPs are treated as /32 host routes; CIDR strings pass through.
        text = value if "/" in str(value) else f"{value}/32"
        return ipaddress.ip_network(text, strict=False)
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return (int(value[0]), int(value[1]))
    return value


def rule_from_dict(d: dict, controller: str = "Ryu") -> Rule:
    """Adapt an Intent2Flow-style flow rule dict into the canonical Rule.

    Expected shape (see parser/intent_parser.py's RYU_EXAMPLES):
        {"dpid": int, "table_id": int, "priority": int,
         "match": {field: value, ...}, "actions": [{"type": ..., "port": ...}, ...]}
    """
    raw_match = d.get("match", {}) or {}
    match = {
        name: MatchField(name=name, value=_normalize_match_value(name, value))
        for name, value in raw_match.items()
    }
    actions = tuple(_normalize_action(a) for a in d.get("actions", []) or [])
    return Rule(
        raw=str(d),
        dpid=d.get("dpid"),
        table_id=d.get("table_id"),
        priority=d.get("priority"),
        match=match,
        actions=actions,
        parse_ok=True,
    )
