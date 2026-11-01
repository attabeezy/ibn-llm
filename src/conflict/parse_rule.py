"""Strict controller adapters and structured research-v1 parse outcomes."""
from __future__ import annotations
import ast
import json
from dataclasses import dataclass
from conflict.rule import (SUPPORTED_MATCH_FIELDS, Rule, UnsupportedFeatureError,
                           ContractViolationError, bounded_int, normalize_switch, rule_from_dict)
from conflict.results import ParseResult, PairAnalysis


class UnparseableRuleError(ValueError):
    """Compatibility exception, with a structured status and preserved cause."""
    def __init__(self, message: str, status: str = "malformed"):
        super().__init__(message)
        self.status = status


class MalformedRuleError(ValueError):
    """Invalid syntax or container structure."""


@dataclass(frozen=True)
class ContextAssumption:
    switch: int | str
    reason: str


def _object(value, path):
    if not isinstance(value, dict):
        raise MalformedRuleError(f"{path}: expected object")
    return value


def _list(value, path):
    if not isinstance(value, list):
        raise MalformedRuleError(f"{path}: expected array")
    return value


def _keys(d, allowed, path):
    unknown = set(d) - set(allowed)
    if unknown:
        raise UnsupportedFeatureError(f"{path}: unsupported attributes {sorted(unknown)}")


def _get(d, key, path):
    if key not in d:
        raise MalformedRuleError(f"{path}: missing {key}")
    return d[key]


def _unwrap(d, key):
    if key not in d:
        return d
    _keys(d, {key}, "wrapper")
    entries = _list(d[key], key)
    if len(entries) != 1:
        raise MalformedRuleError(f"{key}: expected exactly one flow, got {len(entries)}")
    return _object(entries[0], f"{key}[0]")


def _true(value, path):
    if value is True or isinstance(value, str) and value.strip().lower() == "true":
        return
    if value is False or isinstance(value, str) and value.strip().lower() == "false":
        raise UnsupportedFeatureError(f"{path}: disabled/temporary entries are unsupported")
    raise ContractViolationError(f"{path}: expected boolean or true/false string")


def _flags(d, timeouts=(), enabled=(), zero_flags=()):
    assumptions = []
    for key in timeouts:
        if key in d and bounded_int(d[key], key, 0, 65535) != 0:
            raise UnsupportedFeatureError(f"{key}: nonzero timeout is unsupported")
    for key in enabled:
        if key in d:
            _true(d[key], key)
        else:
            assumptions.append(f"profile:{key}=true (omitted)")
    for key in zero_flags:
        if key in d and bounded_int(d[key], key, 0, 65535) != 0:
            raise UnsupportedFeatureError(f"{key}: nonzero flags are unsupported")
    return assumptions


def _canonical(d, switch, table, match, actions, assumptions=()):
    for key in ("priority", "table_id", "tableId", "table"):
        if key in d and d[key] is None:
            raise ContractViolationError(f"{key}: explicit null is not omission")
    return {"dpid": switch, "table_id": table, "priority": d.get("priority"),
            "match": match, "actions": actions, "assumptions": assumptions,
            "provenance": {k: v for k, v in d.items() if k in {
                "id", "name", "flow-name", "cookie", "appId", "active", "isPermanent",
                "timeout", "hard-timeout", "idle-timeout", "hard_timeout", "idle_timeout", "flags"}}}


def _parse_ryu(d):
    _keys(d, {"dpid", "table_id", "priority", "match", "actions", "cookie", "idle_timeout", "hard_timeout", "flags"}, "Ryu")
    assumptions = _flags(d, ("idle_timeout", "hard_timeout"), zero_flags=("flags",))
    match = _object(d.get("match", {}), "match")
    _keys(match, SUPPORTED_MATCH_FIELDS, "match")
    if "actions" not in d and d.get("dpid") is not None:
        actions = []
        assumptions.append("normalization:Ryu:omitted_actions=DROP")
    else:
        actions = _list(_get(d, "actions", "Ryu"), "actions")
    # Ryu's native SET_QUEUE and canonical QUEUE spellings both normalize.
    if any(isinstance(a, dict) and a.get("type") in {"DROP", "QUEUE"} or isinstance(a, str) and a.upper() == "DROP" for a in actions):
        assumptions.append("compatibility:Ryu:canonical_DROP/QUEUE_spelling")
    return _canonical(d, d.get("dpid"), d.get("table_id"), match, actions, assumptions)


_ONOS_CRITERIA = {
    "IN_PORT": ("in_port", "port"), "ETH_TYPE": ("eth_type", "ethType"),
    "ETH_SRC": ("eth_src", "mac"), "ETH_DST": ("eth_dst", "mac"),
    "IPV4_SRC": ("ipv4_src", "ip"), "IPV4_DST": ("ipv4_dst", "ip"),
    "IP_PROTO": ("ip_proto", "protocol"), "TCP_SRC": ("tcp_src", "tcpPort"),
    "TCP_DST": ("tcp_dst", "tcpPort"), "UDP_SRC": ("udp_src", "udpPort"),
    "UDP_DST": ("udp_dst", "udpPort"), "ICMPV4_TYPE": ("icmpv4_type", "icmpType"),
}


def _parse_onos(d):
    d = _unwrap(d, "flows")
    _keys(d, {"deviceId", "tableId", "priority", "selector", "treatment", "timeout", "isPermanent", "id", "appId"}, "ONOS")
    assumptions = _flags(d, ("timeout",), ("isPermanent",))
    selector = _object(d.get("selector", {"criteria": []}), "selector")
    _keys(selector, {"criteria"}, "selector")
    match = {}
    for index, criterion in enumerate(_list(_get(selector, "criteria", "selector"), "criteria")):
        path = f"criteria[{index}]"
        criterion = _object(criterion, path)
        kind = _get(criterion, "type", path)
        if not isinstance(kind, str) or kind not in _ONOS_CRITERIA:
            raise UnsupportedFeatureError(f"{path}: unsupported criterion {kind!r}")
        name, key = _ONOS_CRITERIA[kind]
        aliases = {"tcpPort"} if kind.startswith("UDP_") else {"port"} if kind.startswith("TCP_") else set()
        _keys(criterion, {"type", key} | aliases, path)
        present = [k for k in (key, *sorted(aliases)) if k in criterion]
        if not present:
            raise MalformedRuleError(f"{path}: missing {key}")
        value = criterion[present[0]]
        if len(present) > 1:
            values = [bounded_int(criterion[k], f"{path}.{k}", 0, 65535) for k in present]
            if len(set(values)) > 1:
                raise ContractViolationError(f"{path}: contradictory port aliases")
        if any(k != key for k in present):
            assumptions.append(f"compatibility:ONOS:{kind}:{','.join(present)}->{key}")
        if name in match:
            raise ContractViolationError(f"{path}: duplicate criterion {kind}")
        match[name] = value
    actions = []
    if "treatment" not in d:
        # FlowRuleCodec leaves DefaultFlowRule.Builder's empty treatment intact.
        assumptions.append("normalization:ONOS:omitted_treatment=DROP")
    else:
        treatment = _object(d["treatment"], "treatment")
        _keys(treatment, {"instructions"}, "treatment")
        for index, instruction in enumerate(_list(_get(treatment, "instructions", "treatment"), "instructions")):
            path = f"instructions[{index}]"
            instruction = _object(instruction, path)
            kind = _get(instruction, "type", path)
            if kind == "OUTPUT":
                _keys(instruction, {"type", "port"}, path)
                actions.append({"type": "OUTPUT", "port": _get(instruction, "port", path)})
            elif kind == "QUEUE":
                _keys(instruction, {"type", "queueId", "port"}, path)
                # A port-specific queue has semantics outside our queue-selection profile.
                if "port" in instruction:
                    raise UnsupportedFeatureError(f"{path}: port-specific queue instruction")
                actions.append({"type": "QUEUE", "queue_id": _get(instruction, "queueId", path)})
            elif kind == "NOACTION":
                _keys(instruction, {"type"}, path)
                actions.append("DROP")
            else:
                raise UnsupportedFeatureError(f"{path}: unsupported instruction {kind!r}")
    return _canonical(d, d.get("deviceId"), d.get("tableId"), match, actions, assumptions)


_ODL_SCALARS = {"ipv4-source": "ipv4_src", "ipv4-destination": "ipv4_dst", "in-port": "in_port",
                "tcp-source-port": "tcp_src", "tcp-destination-port": "tcp_dst",
                "udp-source-port": "udp_src", "udp-destination-port": "udp_dst"}


def _ordered(items, path):
    items = [_object(v, f"{path}[{i}]") for i, v in enumerate(_list(items, path))]
    present = ["order" in v for v in items]
    if any(present) and not all(present):
        raise ContractViolationError(f"{path}: mixed explicit/implicit order")
    if all(present) and items:
        orders = [bounded_int(v["order"], f"{path}.order", 0, 2**32-1) for v in items]
        if len(set(orders)) != len(orders):
            raise ContractViolationError(f"{path}: duplicate order")
        return [v for _, v in sorted(zip(orders, items), key=lambda pair: pair[0])]
    if len(items) > 1:
        raise ContractViolationError(f"{path}: multiple items require explicit order")
    return items


def _parse_odl(d):
    d = _unwrap(d, "flow-node-inventory:flow")
    _keys(d, {"id", "flow-name", "cookie", "table_id", "priority", "match", "instructions", "hard-timeout", "idle-timeout"}, "ODL")
    _flags(d, ("hard-timeout", "idle-timeout"))
    m = _object(d.get("match", {}), "match")
    _keys(m, set(_ODL_SCALARS) | {"ethernet-match", "ip-match", "icmpv4-match"}, "match")
    match = {name: m[key] for key, name in _ODL_SCALARS.items() if key in m}
    if "ethernet-match" in m:
        eth = _object(m["ethernet-match"], "ethernet-match")
        _keys(eth, {"ethernet-type", "ethernet-source", "ethernet-destination"}, "ethernet-match")
        for key, name, leaf in (("ethernet-type", "eth_type", "type"), ("ethernet-source", "eth_src", "address"), ("ethernet-destination", "eth_dst", "address")):
            if key in eth:
                entry = _object(eth[key], key)
                _keys(entry, {leaf}, key)
                match[name] = _get(entry, leaf, key)
    for key, leaf, name in (("ip-match", "ip-protocol", "ip_proto"), ("icmpv4-match", "icmpv4-type", "icmpv4_type")):
        if key in m:
            entry = _object(m[key], key)
            _keys(entry, {leaf}, key)
            match[name] = _get(entry, leaf, key)
    instructions = _object(_get(d, "instructions", "ODL"), "instructions")
    _keys(instructions, {"instruction"}, "instructions")
    ordered = _ordered(_get(instructions, "instruction", "instructions"), "instruction")
    if len(ordered) > 1:
        raise UnsupportedFeatureError("Multiple ODL instruction blocks are unsupported")
    actions = []
    for instruction in ordered:
        _keys(instruction, {"order", "apply-actions"}, "instruction")
        apply = _object(_get(instruction, "apply-actions", "instruction"), "apply-actions")
        _keys(apply, {"action"}, "apply-actions")
        for action in _ordered(_get(apply, "action", "apply-actions"), "action"):
            _keys(action, {"order", "output-action", "set-queue-action", "drop-action"}, "action")
            kinds = set(action) - {"order"}
            if len(kinds) != 1:
                raise MalformedRuleError("action: expected exactly one action kind")
            kind = next(iter(kinds))
            entry = _object(action[kind], kind)
            leaf = "output-node-connector" if kind == "output-action" else "queue-id" if kind == "set-queue-action" else None
            _keys(entry, {leaf} if leaf else set(), kind)
            actions.append({"type": "OUTPUT" if kind == "output-action" else "QUEUE" if leaf else "DROP",
                            **({"port" if kind == "output-action" else "queue_id": _get(entry, leaf, kind)} if leaf else {})})
    return _canonical(d, None, d.get("table_id"), match, actions)


def _parse_floodlight(d):
    _keys(d, SUPPORTED_MATCH_FIELDS | {"switch", "name", "active", "priority", "table", "actions", "cookie", "idle_timeout", "hard_timeout", "entry_type"}, "Floodlight")
    assumptions = _flags(d, ("idle_timeout", "hard_timeout"), ("active",))
    if "entry_type" in d and d["entry_type"] != "flow":
        raise UnsupportedFeatureError("Floodlight entry_type must be flow")
    if "actions" not in d and d.get("switch") is not None and isinstance(d.get("name"), str) and d["name"].strip():
        text = ""
        assumptions.append("normalization:Floodlight:omitted_actions=DROP")
    else:
        text = _get(d, "actions", "Floodlight")
    if not isinstance(text, str):
        raise MalformedRuleError("actions: expected comma-separated string")
    actions = []
    if text.strip():
        for token in text.split(","):
            token = token.strip()
            if not token:
                raise MalformedRuleError("actions: empty token in nonempty program")
            if token.lower() == "drop":
                actions.append("DROP")
                assumptions.append("compatibility:Floodlight:drop=empty_actions")
                continue
            if "=" not in token:
                raise UnsupportedFeatureError(f"Unsupported Floodlight action: {token}")
            kind, value = token.split("=", 1)
            kind = kind.strip().lower()
            if kind == "output":
                actions.append({"type": "OUTPUT", "port": value.strip()})
            elif kind in {"set_queue", "queue"}:
                actions.append({"type": "QUEUE", "queue_id": value.strip()})
                if kind == "queue":
                    assumptions.append("compatibility:Floodlight:queue=set_queue")
            else:
                raise UnsupportedFeatureError(f"Unsupported Floodlight action: {kind}")
    return _canonical(d, d.get("switch"), d.get("table"), {k: v for k, v in d.items() if k in SUPPORTED_MATCH_FIELDS}, actions, assumptions)


def _pairs_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise MalformedRuleError(f"Duplicate object key: {key}")
        result[key] = value
    return result


def _reject_constant(value):
    raise MalformedRuleError(f"Invalid JSON constant: {value}")


def _decode(raw, controller):
    if not isinstance(raw, str):
        raise MalformedRuleError("raw: expected string")
    try:
        return json.loads(raw, object_pairs_hook=_pairs_object, parse_constant=_reject_constant)
    except json.JSONDecodeError:
        if controller != "ONOS":
            raise
        # Only the existing literal form; never evaluate executable expressions.
        tree = ast.parse(raw.strip(), mode="eval")
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                keys = [ast.literal_eval(k) for k in node.keys]
                if len(set(keys)) != len(keys):
                    raise MalformedRuleError("Duplicate literal object key")
        return ast.literal_eval(tree)


def parse_rule_result(
    raw: str,
    controller: str = "Ryu",
    *,
    context: ContextAssumption | None = None,
    complete_prerequisites: bool = True,
) -> ParseResult:
    """Release parser: always strict, offline, preserving original payload and reasons.

    complete_prerequisites=False is a diagnostic ablation (G3 variant 2 only).
    """
    try:
        parsers = {"Ryu": _parse_ryu, "ONOS": _parse_onos, "ODL": _parse_odl, "Floodlight": _parse_floodlight}
        if controller not in parsers:
            raise UnsupportedFeatureError(f"Unknown controller: {controller}")
        canonical = parsers[controller](_object(_decode(raw, controller), "flow"))
        canonical["raw"] = raw
        canonical["provenance"]["controller"] = controller
        if context is not None:
            if not isinstance(context, ContextAssumption) or not isinstance(context.reason, str) or not context.reason.strip():
                raise ContractViolationError("Context assumption requires a reason")
            switch = normalize_switch(context.switch)
            if switch is None:
                raise ContractViolationError("Context assumption requires a switch")
            native = normalize_switch(canonical["dpid"])
            if native is not None and native != switch:
                raise ContractViolationError("Supplied context contradicts payload switch")
            if native is None:
                canonical["dpid"] = switch
                canonical["assumptions"] = (*canonical["assumptions"], f"context:{context.reason}")
        rule = rule_from_dict(canonical, controller, complete_prerequisites=complete_prerequisites)
        return ParseResult(controller, raw, "accepted", rule)
    except UnsupportedFeatureError as exc:
        return ParseResult(controller, raw, "unsupported", reasons=(str(exc),), error=exc)
    except ContractViolationError as exc:
        return ParseResult(controller, raw, "invalid_semantics", reasons=(str(exc),), error=exc)
    except (ValueError, TypeError, KeyError, SyntaxError, OverflowError, RecursionError) as exc:
        return ParseResult(controller, raw, "malformed", reasons=(str(exc),), error=exc)


def parse_rule(raw: str, controller: str = "Ryu", llm_fallback: bool = False,
               strict: bool = True, *, context: ContextAssumption | None = None) -> tuple[Rule, bool]:
    """Compatibility wrapper. Explicit strict=False selects diagnostic legacy code."""
    if llm_fallback:
        raise UnsupportedFeatureError("LLM fallback is excluded from offline research analysis")
    if not strict:
        if context is not None:
            raise ContractViolationError("Legacy parsing does not support release context assumptions")
        from conflict.legacy.parse_rule import parse_rule as legacy_parse, UnparseableRuleError as LegacyParseError
        try:
            return legacy_parse(raw, controller, llm_fallback=False, strict=False)
        except LegacyParseError as exc:
            raise UnparseableRuleError(str(exc)) from exc
    result = parse_rule_result(raw, controller, context=context)
    if result.status != "accepted":
        raise UnparseableRuleError(f"Could not parse {controller} rule: {'; '.join(result.reasons)}", result.status) from result.error
    return result.rule, False


def analyze_rules(raw1: str, raw2: str, controller: str = "Ryu", *, context: ContextAssumption | None = None) -> PairAnalysis:
    from conflict.detector import analyze_pair
    return analyze_pair(parse_rule_result(raw1, controller, context=context), parse_rule_result(raw2, controller, context=context))
