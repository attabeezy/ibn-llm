"""Parse a raw FlowConflict rule1/rule2 string into the canonical Rule representation.

Formats observed by inspecting the real IBNBench data (data/ibnbench/FlowConflict-*):

- Ryu: valid JSON already matching parser/intent_parser.py's schema
  ({"dpid", "table_id", "priority", "match": {...}, "actions": [...]}).
- ONOS: Python dict-repr (single-quoted, not valid JSON), match fields under
  selector.criteria, actions under treatment.instructions. Some rows wrap the
  whole thing in {"flows": [...]}; some omit "treatment" (no actions) entirely.
- ODL: JSON, sometimes wrapped in a top-level "flow-node-inventory:flow" list,
  sometimes not. Deeply nested OpenDaylight REST match/instruction structure.
- Floodlight: flat single-object JSON, string-typed priority/ports, hex-string
  eth_type, actions as a comma-separated "output=1" style string. Its "name"
  field encodes the conflict type in some rows (e.g. "intent_28_imbric_28") --
  never read "name"/"switch"/"active" as a match/action signal, since that
  would leak the label being predicted.
"""

from __future__ import annotations

import ast
import json
import re

from conflict.rule import Rule, rule_from_dict


class UnparseableRuleError(ValueError):
    """Raised when a raw rule1/rule2 string cannot be mapped to a Rule."""


def _hex_or_int(value) -> int:
    if isinstance(value, str) and value.lower().startswith("0x"):
        return int(value, 16)
    return int(value)


def _parse_onos(d: dict) -> dict:
    if "flows" in d:
        d = d["flows"][0]

    match = {}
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
        # Unrecognized criterion types are ignored; match-space overlap only
        # needs fields present in both rules of a pair.

    actions = []
    for instr in d.get("treatment", {}).get("instructions", []):
        kind = instr.get("type")
        if kind == "OUTPUT":
            actions.append({"type": "OUTPUT", "port": int(instr["port"])})
        elif kind == "QUEUE":
            actions.append({"type": "QUEUE", "port": instr.get("queueId")})
        else:
            actions.append({"type": kind})

    return {
        "dpid": d.get("deviceId"),
        "table_id": None,
        "priority": d.get("priority"),
        "match": match,
        "actions": actions,
    }


def _parse_odl(d: dict) -> dict:
    if "flow-node-inventory:flow" in d:
        d = d["flow-node-inventory:flow"][0]

    m = d.get("match", {})
    match = {}
    eth_type = m.get("ethernet-match", {}).get("ethernet-type", {}).get("type")
    if eth_type is not None:
        match["eth_type"] = int(eth_type)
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

    return {
        "dpid": None,
        "table_id": d.get("table_id"),
        "priority": d.get("priority"),
        "match": match,
        "actions": actions,
    }


_FLOODLIGHT_INT_FIELDS = {"ip_proto", "in_port", "tcp_dst", "tcp_src", "udp_dst", "udp_src"}
_FLOODLIGHT_PASSTHROUGH_FIELDS = {"eth_dst", "eth_src", "ipv4_dst", "ipv4_src"}
# "name"/"switch"/"active" are deliberately excluded: they are metadata, and
# "name" leaks the ground-truth conflict type in some rows (e.g. "..._imbric_28").


def _parse_floodlight(d: dict) -> dict:
    match = {}
    if "eth_type" in d:
        match["eth_type"] = _hex_or_int(d["eth_type"])
    for key in _FLOODLIGHT_INT_FIELDS:
        if key in d:
            match[key] = int(d[key])
    for key in _FLOODLIGHT_PASSTHROUGH_FIELDS:
        if key in d:
            match[key] = d[key]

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
            else:
                actions.append({"type": kind.upper()})
        else:
            actions.append({"type": token.upper()})

    return {
        "dpid": d.get("switch"),
        "table_id": None,
        "priority": int(d.get("priority", 0)),
        "match": match,
        "actions": actions,
    }


def parse_rule(raw: str, controller: str = "Ryu", llm_fallback: bool = False) -> tuple[Rule, bool]:
    """Parse a raw FlowConflict rule string into the canonical Rule representation.

    Returns (rule, used_llm_fallback). Raises UnparseableRuleError (not
    silently) if the string can't be mapped, so the evaluator can count and
    report these rather than mis-scoring them as a wrong classification.
    """
    try:
        if controller == "ONOS":
            parsed = ast.literal_eval(raw.strip())
            canonical = _parse_onos(parsed)
        else:
            parsed = json.loads(raw)
            if controller == "Ryu":
                canonical = parsed
            elif controller == "ODL":
                canonical = _parse_odl(parsed)
            elif controller == "Floodlight":
                canonical = _parse_floodlight(parsed)
            else:
                raise UnparseableRuleError(f"Unknown controller: {controller}")
        return rule_from_dict(canonical, controller=controller), False
    except (json.JSONDecodeError, ValueError, SyntaxError, KeyError, TypeError) as e:
        if llm_fallback:
            return _parse_via_llm(raw, controller), True
        raise UnparseableRuleError(
            f"Could not parse {controller} rule string: {raw[:100]!r} ({e})"
        ) from e


def _parse_via_llm(raw: str, controller: str) -> Rule:
    """Secondary fallback: ask an LLM to coerce an unparseable rule string into
    the canonical Ryu-style schema. Only used when --llm-fallback is passed,
    keeping the default evaluation run deterministic and LLM-free.
    """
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
