"""Canonical structured representation of a single SDN flow rule.

Both the FlowConflict rule-string parser (parse_rule.py) and the Intent2Flow
LLM output (parser/intent_parser.py's dict schema) map into this one
representation, so detector.py only ever operates on Rule objects.

Enforces formal domain invariants, canonical action tokens, and
fail-closed parser contracts defined in docs/formal_specification.md.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field
from typing import Any, Union

RangeValue = tuple[int, int]
FieldValue = Union[int, str, RangeValue, "ipaddress.IPv4Network"]

# Supported match header fields per the formal specification.
SUPPORTED_MATCH_FIELDS = frozenset({
    "in_port",
    "eth_type",
    "eth_src",
    "eth_dst",
    "ip_proto",
    "ipv4_src",
    "ipv4_dst",
    "tcp_src",
    "tcp_dst",
    "udp_src",
    "udp_dst",
    "icmpv4_type",
    "ipv6_dst",
})

# Fields whose values are IPv4 networks/addresses.
IP_FIELDS = frozenset({"ipv4_src", "ipv4_dst"})

# Layer-2 address fields used in cross-layer Imbrication boundary.
L2_ADDRESS_FIELDS = frozenset({"eth_src", "eth_dst"})

# 16-bit integer port / protocol / header fields.
PORT_AND_HEADER_FIELDS = frozenset({
    "in_port", "eth_type", "ip_proto", "tcp_src", "tcp_dst", "udp_src", "udp_dst", "icmpv4_type"
})


class UnsupportedFeatureError(ValueError):
    """Raised when an unhandled match field, action, or controller construct is encountered."""


class ContractViolationError(ValueError):
    """Raised when a rule violates formal domain or typing invariants."""


@dataclass(frozen=True)
class MatchField:
    """One formal match predicate, e.g. ipv4_dst = 10.0.0.3/32, or tcp_dst = 80."""

    name: str
    value: FieldValue

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ContractViolationError(f"Invalid field name: {self.name!r}")


@dataclass(frozen=True)
class Rule:
    """Canonical SDN flow rule 5-tuple: ⟨dpid, table_id, priority, match, actions⟩."""

    raw: str
    dpid: int | str | None = None
    table_id: int | None = None
    priority: int | None = None
    match: dict[str, MatchField] = field(default_factory=dict)
    actions: tuple[str, ...] = ()
    parse_ok: bool = True

    def matches_datapath(self, other: Rule) -> bool:
        """Check if rules reside on the same datapath (or are datapath-agnostic)."""
        if self.dpid is None or other.dpid is None:
            return True
        return self.dpid == other.dpid

    def matches_table(self, other: Rule) -> bool:
        """Check if rules reside in the same flow table (or are table-agnostic)."""
        if self.table_id is None or other.table_id is None:
            return True
        return self.table_id == other.table_id


def _normalize_action(action: Any) -> str:
    """Turn one action dict/str from an Intent2Flow-style rule into a canonical token."""
    if isinstance(action, str):
        act_str = action.strip()
        if not act_str:
            return "DROP"
        return act_str.upper()
    if isinstance(action, dict):
        kind = str(action.get("type", "")).upper()
        if not kind:
            return "DROP"
        if "port" in action and action["port"] is not None:
            return f"{kind}:{action['port']}"
        if "queue_id" in action and action["queue_id"] is not None:
            return f"{kind}:{action['queue_id']}"
        return kind
    return str(action).upper()


def _normalize_match_value(name: str, value: Any) -> FieldValue:
    """Normalize and validate a match value into its formal domain representation."""
    if name in IP_FIELDS:
        # Bare IPs are treated as /32 host routes; CIDR strings pass through.
        text = str(value).strip()
        text = text if "/" in text else f"{text}/32"
        try:
            return ipaddress.ip_network(text, strict=False)
        except ValueError as err:
            raise ContractViolationError(f"Invalid IPv4 network {value!r} for {name}: {err}") from err

    if isinstance(value, (list, tuple)) and len(value) == 2:
        return (int(value[0]), int(value[1]))

    if name in PORT_AND_HEADER_FIELDS and isinstance(value, (int, str)):
        try:
            val_int = int(value, 16) if isinstance(value, str) and value.lower().startswith("0x") else int(value)
            return val_int
        except ValueError:
            return value

    return value


def rule_from_dict(d: dict, controller: str = "Ryu", strict: bool = False) -> Rule:
    """Adapt a normalized flow rule dict into the canonical Rule representation.

    Expected shape:
        {"dpid": int|str|None, "table_id": int|None, "priority": int|None,
         "match": {field: value, ...}, "actions": [...]}

    If strict=True, encountering an unknown match field raises UnsupportedFeatureError.
    """
    raw_match = d.get("match", {}) or {}
    match: dict[str, MatchField] = {}

    for name, value in raw_match.items():
        if strict and name not in SUPPORTED_MATCH_FIELDS:
            raise UnsupportedFeatureError(f"Unsupported match field {name!r} for {controller}")
        match[name] = MatchField(name=name, value=_normalize_match_value(name, value))

    actions = tuple(_normalize_action(a) for a in (d.get("actions", []) or []))
    # OpenFlow semantics: an empty action list specifies a DROP instruction
    if not actions and "drop" in str(d.get("raw", "")).lower():
        actions = ("DROP",)

    return Rule(
        raw=str(d),
        dpid=d.get("dpid"),
        table_id=d.get("table_id"),
        priority=d.get("priority"),
        match=match,
        actions=actions,
        parse_ok=True,
    )
