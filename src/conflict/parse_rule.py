"""Parse a raw FlowConflict rule1/rule2 string into the canonical Rule representation.

Implements the Controller-Parser Contracts and Feature-Support Matrix defined in
docs/formal_specification.md across Ryu, ONOS, OpenDaylight, and Floodlight.

Supports fail-closed validation: unhandled criteria or unsupported actions
can be explicitly rejected rather than silently approximated.
"""

from __future__ import annotations

import ast
import json
import re
from typing import Any

from conflict.rule import (
    SUPPORTED_MATCH_FIELDS,
    Rule,
    UnsupportedFeatureError,
    rule_from_dict,
)


class UnparseableRuleError(ValueError):
    """Raised when a raw rule1/rule2 string cannot be mapped to a canonical Rule."""


def _hex_or_int(value: Any) -> int:
    if isinstance(value, str) and value.lower().startswith("0x"):
        return int(value, 16)
    return int(value)


# --- ONOS Parser Contract ---
_ONOS_SUPPORTED_CRITERIA = frozenset({
    "ETH_TYPE", "IPV4_DST", "IPV4_SRC", "IP_PROTO", "IN_PORT",
    "TCP_DST", "TCP_SRC", "UDP_DST", "UDP_SRC"
})
_ONOS_SUPPORTED_INSTRUCTIONS = frozenset({"OUTPUT", "QUEUE"})


def _parse_onos(d: dict, strict: bool = False) -> dict:
    if "flows" in d:
        d = d["flows"][0]

    match: dict[str, Any] = {}
    for crit in d.get("selector", {}).get("criteria", []):
        kind = crit.get("type")
        if kind == "ETH_TYPE":
            match["eth_type"] = _hex_or_int(crit["ethType"])
        elif kind == "IPV4_DST":
            match["ipv4_dst"] = crit["ip"]
        elif kind == "IPV4_SRC":
            match["ipv4_src"] = crit["ip"]
        elif kind == "IP_PROTO":
            match["ip_proto"] = int(crit["protocol"])
        elif kind == "IN_PORT":
            match["in_port"] = int(crit["port"])
        elif kind == "TCP_DST":
            match["tcp_dst"] = int(crit.get("tcpPort", crit.get("port")))
        elif kind == "TCP_SRC":
            match["tcp_src"] = int(crit.get("tcpPort", crit.get("port")))
        elif kind == "UDP_DST":
            # Some rows key the UDP port as "tcpPort" instead of "udpPort".
            match["udp_dst"] = int(crit.get("udpPort", crit.get("tcpPort")))
        elif kind == "UDP_SRC":
            match["udp_src"] = int(crit.get("udpPort", crit.get("tcpPort")))
        else:
            if strict:
                raise UnsupportedFeatureError(f"Unsupported ONOS criterion: {kind}")

    actions = []
    for instr in d.get("treatment", {}).get("instructions", []):
        kind = instr.get("type")
        if kind == "OUTPUT":
            actions.append({"type": "OUTPUT", "port": int(instr["port"])})
        elif kind == "QUEUE":
            actions.append({"type": "QUEUE", "port": instr.get("queueId")})
        else:
            if strict and kind not in _ONOS_SUPPORTED_INSTRUCTIONS:
                raise UnsupportedFeatureError(f"Unsupported ONOS instruction: {kind}")
            actions.append({"type": kind})

    return {
        "dpid": d.get("deviceId"),
        "table_id": None,
        "priority": d.get("priority"),
        "match": match,
        "actions": actions,
    }


# --- OpenDaylight (ODL) Parser Contract ---
_ODL_SUPPORTED_MATCH_KEYS = frozenset({
    "ethernet-match", "ipv4-destination", "ipv4-source", "ip-match",
    "in-port", "tcp-destination-port", "tcp-source-port",
    "udp-destination-port", "udp-source-port"
})


def _parse_odl(d: dict, strict: bool = False) -> dict:
    if "flow-node-inventory:flow" in d:
        d = d["flow-node-inventory:flow"][0]

    m = d.get("match", {})
    if strict:
        for k in m.keys():
            if k not in _ODL_SUPPORTED_MATCH_KEYS:
                raise UnsupportedFeatureError(f"Unsupported ODL match key: {k}")

    match: dict[str, Any] = {}
    eth_match = m.get("ethernet-match", {})
    if isinstance(eth_match, dict):
        eth_type = eth_match.get("ethernet-type")
        if isinstance(eth_type, dict):
            eth_type = eth_type.get("type")
        if eth_type is not None:
            match["eth_type"] = int(eth_type)

        eth_src = eth_match.get("ethernet-source")
        if isinstance(eth_src, dict):
            match["eth_src"] = eth_src.get("address")
        elif eth_src is not None:
            match["eth_src"] = str(eth_src)

        eth_dst = eth_match.get("ethernet-destination")
        if isinstance(eth_dst, dict):
            match["eth_dst"] = eth_dst.get("address")
        elif eth_dst is not None:
            match["eth_dst"] = str(eth_dst)

    if "ipv4-destination" in m:
        match["ipv4_dst"] = m["ipv4-destination"]
    if "ipv4-source" in m:
        match["ipv4_src"] = m["ipv4-source"]
    ip_proto = m.get("ip-match", {}).get("ip-protocol")
    if ip_proto is not None:
        match["ip_proto"] = int(ip_proto)
    if "in-port" in m:
        match["in_port"] = int(m["in-port"])
    if "tcp-destination-port" in m:
        match["tcp_dst"] = int(m["tcp-destination-port"])
    if "tcp-source-port" in m:
        match["tcp_src"] = int(m["tcp-source-port"])
    if "udp-destination-port" in m:
        match["udp_dst"] = int(m["udp-destination-port"])
    if "udp-source-port" in m:
        match["udp_src"] = int(m["udp-source-port"])

    actions = []
    for instr in d.get("instructions", {}).get("instruction", []):
        for act in instr.get("apply-actions", {}).get("action", []):
            if "output-action" in act:
                conn = act["output-action"].get("output-node-connector")
                actions.append({"type": "OUTPUT", "port": int(conn)})
            elif "drop-action" in act:
                actions.append({"type": "DROP"})
            elif "set-queue-action" in act:
                actions.append({"type": "QUEUE", "port": act["set-queue-action"].get("queue-id")})
            else:
                if strict:
                    raise UnsupportedFeatureError(f"Unsupported ODL action: {act}")

    return {
        "dpid": None,
        "table_id": d.get("table_id"),
        "priority": d.get("priority"),
        "match": match,
        "actions": actions,
    }


# --- Floodlight Parser Contract ---
_FLOODLIGHT_INT_FIELDS = frozenset({"ip_proto", "in_port", "tcp_dst", "tcp_src", "udp_dst", "udp_src", "icmpv4_type"})
_FLOODLIGHT_PASSTHROUGH_FIELDS = frozenset({"eth_dst", "eth_src", "ipv4_dst", "ipv4_src", "ipv6_dst"})
_FLOODLIGHT_METADATA_FIELDS = frozenset({"name", "switch", "active", "priority", "actions"})


def _parse_floodlight(d: dict, strict: bool = False) -> dict:
    match: dict[str, Any] = {}
    if "eth_type" in d:
        match["eth_type"] = _hex_or_int(d["eth_type"])

    for key in _FLOODLIGHT_INT_FIELDS:
        if key in d:
            match[key] = int(d[key])
    for key in _FLOODLIGHT_PASSTHROUGH_FIELDS:
        if key in d:
            match[key] = d[key]

    if strict:
        for k in d.keys():
            if k not in _FLOODLIGHT_INT_FIELDS and k not in _FLOODLIGHT_PASSTHROUGH_FIELDS and k not in _FLOODLIGHT_METADATA_FIELDS and k != "eth_type":
                raise UnsupportedFeatureError(f"Unsupported Floodlight field: {k}")

    actions = []
    for token in str(d.get("actions", "")).split(","):
        token = token.strip()
        if not token:
            continue
        if "=" in token:
            kind, value = token.split("=", 1)
            kind = kind.strip().lower()
            if kind == "output":
                actions.append({"type": "OUTPUT", "port": int(value)})
            elif kind in ("queue", "set_queue"):
                actions.append({"type": "QUEUE", "port": int(value)})
            else:
                actions.append({"type": kind.upper(), "port": value})
        else:
            actions.append({"type": token.upper()})

    return {
        "dpid": d.get("switch"),
        "table_id": None,
        "priority": int(d.get("priority", 0)),
        "match": match,
        "actions": actions,
    }


# --- Ryu Parser Contract ---
def _parse_ryu(d: dict, strict: bool = False) -> dict:
    if strict:
        raw_match = d.get("match", {}) or {}
        for name in raw_match:
            if name not in SUPPORTED_MATCH_FIELDS:
                raise UnsupportedFeatureError(f"Unsupported Ryu match field: {name}")
    return d


def parse_rule(
    raw: str,
    controller: str = "Ryu",
    llm_fallback: bool = False,
    strict: bool = False,
) -> tuple[Rule, bool]:
    """Parse a raw FlowConflict rule string into the canonical Rule representation.

    Returns (rule, used_llm_fallback). Raises UnparseableRuleError (not
    silently) if the string can't be mapped.
    """
    try:
        if controller == "ONOS":
            parsed = ast.literal_eval(raw.strip())
            canonical = _parse_onos(parsed, strict=strict)
        else:
            parsed = json.loads(raw)
            if controller == "Ryu":
                canonical = _parse_ryu(parsed, strict=strict)
            elif controller == "ODL":
                canonical = _parse_odl(parsed, strict=strict)
            elif controller == "Floodlight":
                canonical = _parse_floodlight(parsed, strict=strict)
            else:
                raise UnparseableRuleError(f"Unknown controller: {controller}")
        return rule_from_dict(canonical, controller=controller, strict=strict), False
    except (json.JSONDecodeError, ValueError, SyntaxError, KeyError, TypeError) as e:
        if llm_fallback:
            return _parse_via_llm(raw, controller), True
        raise UnparseableRuleError(
            f"Could not parse {controller} rule string: {raw[:100]!r} ({e})"
        ) from e


def _parse_via_llm(raw: str, controller: str) -> Rule:
    """Secondary fallback: ask an LLM to coerce an unparseable rule string."""
    import os
    import openai
    from dotenv import load_dotenv

    load_dotenv()
    client = openai.OpenAI(
        api_key=os.environ["OPENROUTER_API_KEY"],
        base_url="https://openrouter.ai/api/v1",
    )
    system = (
        "You convert a raw SDN flow rule (any controller's native format) into "
        'JSON: {"dpid": int|null, "table_id": int|null, "priority": int|null, '
        '"match": {field: value}, "actions": [{"type": str, "port": int}]}. '
        "Output ONLY the JSON object."
    )
    response = client.chat.completions.create(
        model="anthropic/claude-haiku-4.5",
        max_tokens=512,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": f"Controller: {controller}\nRule: {raw}"},
        ],
    )
    text = re.sub(r"^```[a-z]*\n?|\n?```$", "", response.choices[0].message.content.strip())
    canonical = json.loads(text)
    return rule_from_dict(canonical, controller=controller)
