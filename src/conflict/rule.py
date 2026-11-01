"""Validated canonical rules for the research-v1 bounded IPv4 profile."""
from __future__ import annotations

import ipaddress
import re
from dataclasses import InitVar, dataclass, field
from types import MappingProxyType
from collections.abc import Mapping
from typing import Any

FieldValue = int | str | ipaddress.IPv4Network
IP_FIELDS = frozenset({"ipv4_src", "ipv4_dst"})
L2_ADDRESS_FIELDS = frozenset({"eth_src", "eth_dst"})
FIELD_BOUNDS = {
    "in_port": (1, 65535), "eth_type": (0, 65535), "ip_proto": (0, 255),
    "tcp_src": (0, 65535), "tcp_dst": (0, 65535),
    "udp_src": (0, 65535), "udp_dst": (0, 65535), "icmpv4_type": (0, 255),
}
PORT_AND_HEADER_FIELDS = frozenset(FIELD_BOUNDS)
SUPPORTED_MATCH_FIELDS = frozenset(FIELD_BOUNDS) | IP_FIELDS | L2_ADDRESS_FIELDS


class UnsupportedFeatureError(ValueError):
    """A construct has semantics outside the bounded profile."""


class ContractViolationError(ValueError):
    """A supported construct has an invalid value or contradictory meaning."""


class UnknownContextError(ValueError):
    """The pair cannot receive a prediction without a switch context."""


def bounded_int(value: Any, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ContractViolationError(f"{name}: expected decimal/hex integer, got {value!r}")
    if isinstance(value, str):
        value = value.strip()
        if not re.fullmatch(r"(?:[0-9]+|0[xX][0-9a-fA-F]+)", value):
            raise ContractViolationError(f"{name}: invalid integer {value!r}")
        try:
            value = int(value, 16 if value.lower().startswith("0x") else 10)
        except ValueError as exc:
            raise ContractViolationError(f"{name}: integer cannot be decoded") from exc
    if not low <= value <= high:
        raise ContractViolationError(f"{name}: {value} outside {low}..{high}")
    return value


def normalize_switch(value: Any) -> int | str | None:
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        return bounded_int(value, "switch", 0, 2**64 - 1)
    if not isinstance(value, str) or not value.strip():
        raise ContractViolationError("switch: expected nonempty identity")
    value = value.strip()
    if value.startswith("of:"):
        text = value[3:]
        if not re.fullmatch(r"[0-9a-fA-F]{1,16}", text):
            raise ContractViolationError("switch: invalid of: identity")
        return int(text, 16)
    if re.fullmatch(r"(?:[0-9a-fA-F]{2}:){7}[0-9a-fA-F]{2}", value):
        return int(value.replace(":", ""), 16)
    if value.startswith("openflow:"):
        return bounded_int(value[9:], "switch", 0, 2**64 - 1)
    if re.fullmatch(r"(?:[0-9]+|0[xX][0-9a-fA-F]+)", value):
        return bounded_int(value, "switch", 0, 2**64 - 1)
    return value  # opaque, case-sensitive identity; do not guess equivalence


def _normalize_match_value(name: str, value: Any) -> FieldValue:
    if not isinstance(name, str) or not name:
        raise ContractViolationError("match: expected nonempty field name")
    if name not in SUPPORTED_MATCH_FIELDS:
        raise UnsupportedFeatureError(f"Unsupported match field: {name}")
    if isinstance(value, (list, tuple, dict)):
        raise UnsupportedFeatureError(f"{name}: ranges and arbitrary masks are unsupported")
    if name in FIELD_BOUNDS:
        return bounded_int(value, name, *FIELD_BOUNDS[name])
    if name in L2_ADDRESS_FIELDS:
        if isinstance(value, str) and "/" in value:
            raise UnsupportedFeatureError(f"{name}: MAC masks are unsupported")
        if not isinstance(value, str) or not re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", value.strip()):
            raise ContractViolationError(f"{name}: invalid exact MAC {value!r}")
        return value.strip().lower()
    if not isinstance(value, (str, ipaddress.IPv4Network, ipaddress.IPv4Address)):
        raise ContractViolationError(f"{name}: expected IPv4 host or CIDR")
    try:
        text = str(value).strip()
        if "/" in text and not re.fullmatch(r"[0-9]+", text.split("/", 1)[1]):
            raise UnsupportedFeatureError(f"{name}: only CIDR prefix lengths are supported")
        return ipaddress.IPv4Network(text, strict=False)
    except ValueError as exc:
        if isinstance(exc, UnsupportedFeatureError):
            raise
        raise ContractViolationError(f"{name}: invalid IPv4 network {value!r}") from exc


def _normalize_action(action: Any) -> str:
    if isinstance(action, Mapping):
        kind = action.get("type")
        if not isinstance(kind, str):
            raise ContractViolationError("action: missing string type")
        kind = kind.upper()
        kind = "QUEUE" if kind == "SET_QUEUE" else kind
        keys = {"type"} | ({"port"} if kind == "OUTPUT" else {"queue_id"} if kind == "QUEUE" else set())
        if set(action) - keys:
            raise UnsupportedFeatureError(f"Unsupported action attributes: {set(action) - keys}")
        if kind == "DROP":
            return "DROP"
        if kind in {"OUTPUT", "QUEUE"}:
            key = "port" if kind == "OUTPUT" else "queue_id"
            if key not in action:
                raise ContractViolationError(f"{kind}: missing {key}")
            value = bounded_int(action[key], key, 1 if kind == "OUTPUT" else 0, 65535 if kind == "OUTPUT" else 2**32 - 1)
            return f"{kind}:{value}"
        raise UnsupportedFeatureError(f"Unsupported action: {kind}")
    if not isinstance(action, str) or not action.strip():
        raise ContractViolationError(f"Invalid action: {action!r}")
    token = action.strip().upper()
    if token == "DROP":
        return token
    parts = token.split(":")
    if len(parts) == 2 and parts[0] in {"OUTPUT", "QUEUE", "SET_QUEUE"}:
        kind = "QUEUE" if parts[0] == "SET_QUEUE" else parts[0]
        return _normalize_action({"type": kind, "port" if kind == "OUTPUT" else "queue_id": parts[1]})
    raise UnsupportedFeatureError(f"Unsupported action: {action}")


@dataclass(frozen=True)
class MatchField:
    name: str
    value: FieldValue

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", _normalize_match_value(self.name, self.value))


@dataclass(frozen=True)
class Rule:
    raw: str
    dpid: int | str | None = None
    table_id: int | None = None
    priority: int | None = None
    match: Mapping[str, MatchField] = field(default_factory=dict)
    actions: tuple[str, ...] = ()
    parse_ok: bool = True
    assumptions: tuple[str, ...] = ()
    provenance: Mapping[str, Any] = field(default_factory=dict)
    # Diagnostic ablation only: False skips inserting eth_type/ip_proto prerequisites.
    # Default True preserves release-v1/G1-G2 semantics. Not stored on the instance.
    complete_prerequisites: InitVar[bool] = True

    def __post_init__(self, complete_prerequisites: bool = True) -> None:
        if not isinstance(self.raw, str):
            raise ContractViolationError("raw: expected original payload string")
        if not self.parse_ok:
            raise ContractViolationError("Rejected input cannot be a canonical Rule")
        if not isinstance(self.match, Mapping):
            raise ContractViolationError("match: expected mapping")
        match = {}
        assumptions = list(self.assumptions)
        for name, mf in self.match.items():
            if not isinstance(mf, MatchField) or mf.name != name:
                raise ContractViolationError(f"match: invalid MatchField for {name!r}")
            match[name] = MatchField(name, mf.value)
        required = {}
        for name in match:
            if name in IP_FIELDS or name == "ip_proto" or name.startswith(("tcp_", "udp_")) or name == "icmpv4_type":
                required["eth_type"] = 0x0800
            proto = 6 if name.startswith("tcp_") else 17 if name.startswith("udp_") else 1 if name == "icmpv4_type" else None
            if proto is not None:
                if "ip_proto" in required and required["ip_proto"] != proto:
                    raise ContractViolationError("Contradictory transport prerequisites")
                required["ip_proto"] = proto
        for name, value in required.items():
            if name in match and match[name].value != value:
                raise ContractViolationError(f"Contradictory prerequisite: {name} must be {value}")
            if name not in match and complete_prerequisites:
                match[name] = MatchField(name, value)
                assumptions.append(f"prerequisite:{name}={value}")
        for name in ("table_id", "priority"):
            value = getattr(self, name)
            if value is None:
                value = 0
                assumptions.append(f"default:{name}=0")
            object.__setattr__(self, name, bounded_int(value, name, 0, 254 if name == "table_id" else 65535))
        if not isinstance(self.actions, (list, tuple)):
            raise ContractViolationError("actions: expected sequence")
        actions = tuple(_normalize_action(a) for a in self.actions) or ("DROP",)
        kinds = tuple(a.split(":")[0] for a in actions)
        if kinds not in {("DROP",), ("OUTPUT",), ("QUEUE", "OUTPUT")}:
            raise UnsupportedFeatureError(f"Unsupported action program: {actions}")
        object.__setattr__(self, "dpid", normalize_switch(self.dpid))
        object.__setattr__(self, "match", MappingProxyType(match))
        object.__setattr__(self, "actions", actions)
        object.__setattr__(self, "assumptions", tuple(dict.fromkeys(assumptions)))
        object.__setattr__(self, "provenance", MappingProxyType(dict(self.provenance)))

    def matches_datapath(self, other: Rule) -> bool:
        if self.dpid is None or other.dpid is None:
            raise UnknownContextError("Missing switch identity")
        return self.dpid == other.dpid

    def matches_table(self, other: Rule) -> bool:
        return self.table_id == other.table_id

    def to_dict(self) -> dict:
        return {"raw": self.raw, "dpid": self.dpid, "table_id": self.table_id,
                "priority": self.priority,
                "match": {k: str(v.value) if k in IP_FIELDS else v.value for k, v in self.match.items()},
                "actions": list(self.actions), "assumptions": list(self.assumptions),
                "provenance": dict(self.provenance)}


def rule_from_dict(
    d: dict,
    controller: str = "Ryu",
    strict: bool = True,
    *,
    complete_prerequisites: bool = True,
) -> Rule:
    """Construct a canonical rule. Validation cannot be disabled at this boundary.

    complete_prerequisites=False is a diagnostic ablation used by G3 variant 2 only.
    """
    if not isinstance(d, dict) or not isinstance(d.get("match", {}), dict):
        raise ContractViolationError("rule/match: expected object")
    if "actions" not in d or d["actions"] is None:
        raise ContractViolationError("Missing actions container")
    allowed = {"raw", "dpid", "table_id", "priority", "match", "actions", "assumptions", "provenance"}
    if set(d) - allowed:
        raise UnsupportedFeatureError(f"Unsupported canonical attributes: {set(d) - allowed}")
    return Rule(raw=d.get("raw", str(d)), dpid=d.get("dpid"), table_id=d.get("table_id"),
                priority=d.get("priority"),
                match={name: MatchField(name, value) for name, value in d.get("match", {}).items()},
                actions=d["actions"], assumptions=tuple(d.get("assumptions", ())),
                provenance=d.get("provenance", {"controller": controller}),
                complete_prerequisites=complete_prerequisites)
