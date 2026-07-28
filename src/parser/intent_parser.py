"""LLM-driven intent-to-flow-rule translator."""

import json
import os
import re

import openai
from dotenv import load_dotenv

load_dotenv()

OPENROUTER_MODEL = "anthropic/claude-haiku-4.5"

SYSTEM_PROMPT = """\
You are an SDN flow rule compiler. Given a plain English network intent and a target \
controller, output a single valid JSON flow rule for that controller. \
Output ONLY the JSON object — no explanation, no markdown fences."""

# Few-shot examples, one pair per controller, anchoring each controller's
# distinct target JSON shape. Deliberately synthetic (different switch/IP/port
# values than any real IBNBench Intent2Flow row) so evaluation runs don't leak
# ground-truth answers through the prompt.
FEW_SHOT_EXAMPLES: dict[str, list[dict]] = {
    "Ryu": [
        {
            "intent": "In switch 1, forward TCP traffic on port 80 destined for 10.0.0.3 through port 2.",
            "flow": {
                "dpid": 1,
                "table_id": 0,
                "priority": 100,
                "match": {"eth_type": 2048, "ip_proto": 6, "tcp_dst": 80, "ipv4_dst": "10.0.0.3"},
                "actions": [{"type": "OUTPUT", "port": 2}],
            },
        },
        {
            "intent": "Forward traffic entering on port 1 of switch 2 to port 2.",
            "flow": {
                "dpid": 2,
                "table_id": 0,
                "priority": 50,
                "match": {"in_port": 1},
                "actions": [{"type": "OUTPUT", "port": 2}],
            },
        },
    ],
    "ONOS": [
        {
            "intent": "In switch 2, forward UDP traffic on port 53 destined for 10.0.0.5 through port 4.",
            "flow": {
                "flows": [
                    {
                        "priority": 105,
                        "timeout": 0,
                        "isPermanent": "true",
                        "deviceId": "of:0000000000000002",
                        "treatment": {"instructions": [{"type": "OUTPUT", "port": "4"}]},
                        "selector": {
                            "criteria": [
                                {"type": "ETH_TYPE", "ethType": "0x0800"},
                                {"type": "IPV4_DST", "ip": "10.0.0.5/32"},
                                {"type": "IP_PROTO", "protocol": 17},
                                {"type": "UDP_DST", "udpPort": 53},
                            ]
                        },
                    }
                ]
            },
        },
        {
            "intent": "Forward traffic entering on port 1 of switch 3 to port 2.",
            "flow": {
                "flows": [
                    {
                        "priority": 50,
                        "timeout": 0,
                        "isPermanent": "true",
                        "deviceId": "of:0000000000000003",
                        "treatment": {"instructions": [{"type": "OUTPUT", "port": "2"}]},
                        "selector": {"criteria": [{"type": "IN_PORT", "port": "1"}]},
                    }
                ]
            },
        },
    ],
    "ODL": [
        {
            "intent": "In switch 2, forward UDP traffic on port 53 destined for 10.0.0.5 through port 4.",
            "flow": {
                "flow-node-inventory:flow": [
                    {
                        "id": "1",
                        "priority": 105,
                        "table_id": 0,
                        "match": {
                            "ethernet-match": {"ethernet-type": {"type": 2048}},
                            "ipv4-destination": "10.0.0.5/32",
                            "ip-match": {"ip-protocol": 17},
                            "udp-destination-port": 53,
                        },
                        "instructions": {
                            "instruction": [
                                {
                                    "order": 0,
                                    "apply-actions": {
                                        "action": [
                                            {"order": 0, "output-action": {"output-node-connector": "4"}}
                                        ]
                                    },
                                }
                            ]
                        },
                    }
                ]
            },
        },
        {
            "intent": "Forward traffic entering on port 1 of switch 3 to port 2.",
            "flow": {
                "flow-node-inventory:flow": [
                    {
                        "id": "1",
                        "priority": 50,
                        "table_id": 0,
                        "match": {"in-port": 1},
                        "instructions": {
                            "instruction": [
                                {
                                    "order": 0,
                                    "apply-actions": {
                                        "action": [
                                            {"order": 0, "output-action": {"output-node-connector": "2"}}
                                        ]
                                    },
                                }
                            ]
                        },
                    }
                ]
            },
        },
    ],
    "Floodlight": [
        {
            "intent": "In switch 2, forward UDP traffic on port 53 destined for 10.0.0.5 through port 4.",
            "flow": {
                "switch": "00:00:00:00:00:00:00:02",
                "priority": "100",
                "eth_type": "0x0800",
                "ip_proto": "17",
                "udp_dst": "53",
                "ipv4_dst": "10.0.0.5",
                "actions": "output=4",
            },
        },
        {
            "intent": "Forward traffic entering on port 1 of switch 3 to port 2.",
            "flow": {
                "switch": "00:00:00:00:00:00:00:03",
                "priority": "50",
                "in_port": "1",
                "actions": "output=2",
            },
        },
    ],
}


# Per-controller JSON Schemas, derived from the shapes shown in FEW_SHOT_EXAMPLES above.
# Ryu/Floodlight are flat dicts; ONOS nests selector.criteria/treatment.instructions;
# ODL nests under "flow-node-inventory:flow". Only the structurally load-bearing fields
# are required — match/criteria contents vary per intent (TCP vs UDP vs port-forward).
FLOW_SCHEMAS: dict[str, dict] = {
    "Ryu": {
        "type": "object",
        "properties": {
            "dpid": {"type": "integer"},
            "table_id": {"type": "integer"},
            "priority": {"type": "integer"},
            "match": {"type": "object"},
            "actions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"type": {"type": "string"}},
                    "required": ["type"],
                },
            },
        },
        "required": ["dpid", "priority", "match", "actions"],
    },
    "ONOS": {
        "type": "object",
        "properties": {
            "flows": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "priority": {"type": "integer"},
                        "deviceId": {"type": "string"},
                        "treatment": {
                            "type": "object",
                            "properties": {"instructions": {"type": "array"}},
                            "required": ["instructions"],
                        },
                        "selector": {
                            "type": "object",
                            "properties": {"criteria": {"type": "array"}},
                            "required": ["criteria"],
                        },
                    },
                    "required": ["priority", "deviceId", "treatment", "selector"],
                },
            },
        },
        "required": ["flows"],
    },
    "ODL": {
        "type": "object",
        "properties": {
            "flow-node-inventory:flow": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "priority": {"type": "integer"},
                        "table_id": {"type": "integer"},
                        "match": {"type": "object"},
                        "instructions": {
                            "type": "object",
                            "properties": {"instruction": {"type": "array"}},
                            "required": ["instruction"],
                        },
                    },
                    "required": ["priority", "table_id", "match", "instructions"],
                },
            },
        },
        "required": ["flow-node-inventory:flow"],
    },
    "Floodlight": {
        "type": "object",
        "properties": {
            "switch": {"type": "string"},
            "priority": {"type": "string"},
            "actions": {"type": "string"},
        },
        "required": ["switch", "priority", "actions"],
    },
}

_JSON_SCHEMA_TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "null": type(None),
}


def _validate_schema(data, schema: dict, path: str = "$") -> None:
    """Minimal recursive JSON Schema (subset) validator: type/properties/required/items.

    No `jsonschema` dependency is declared in pyproject.toml, and this project only
    needs the small subset of JSON Schema used in FLOW_SCHEMAS above, so a hand-rolled
    check avoids adding a dependency for a handful of type/required/items rules.
    """
    expected_type = schema.get("type")
    if expected_type:
        py_type = _JSON_SCHEMA_TYPES.get(expected_type)
        if py_type is not None:
            # bool is a subclass of int in Python; don't let it satisfy "integer"/"number".
            if expected_type in ("integer", "number") and isinstance(data, bool):
                raise ValueError(f"{path}: expected {expected_type}, got bool")
            if not isinstance(data, py_type):
                raise ValueError(
                    f"{path}: expected {expected_type}, got {type(data).__name__}"
                )

    if expected_type == "object" and isinstance(data, dict):
        for key in schema.get("required", []):
            if key not in data:
                raise ValueError(f"{path}: missing required field {key!r}")
        for key, sub_schema in schema.get("properties", {}).items():
            if key in data:
                _validate_schema(data[key], sub_schema, f"{path}.{key}")

    if expected_type == "array" and isinstance(data, list):
        item_schema = schema.get("items")
        if item_schema:
            for i, item in enumerate(data):
                _validate_schema(item, item_schema, f"{path}[{i}]")


def _build_few_shot_text(controller: str) -> str:
    examples = FEW_SHOT_EXAMPLES.get(controller)
    if not examples:
        return ""
    lines = [f"Examples ({controller}):"]
    for ex in examples:
        lines.append(f"Intent: {ex['intent']}")
        lines.append(f"Flow rule: {json.dumps(ex['flow'])}")
        lines.append("")
    return "\n".join(lines)


def translate_intent(intent: str, controller: str = "Ryu") -> dict:
    """Translate a plain English intent into a controller flow rule dict.

    Args:
        intent: Natural language network configuration request.
        controller: Target SDN controller ('Ryu', 'ONOS', 'ODL', 'Floodlight').

    Returns:
        Parsed flow rule dict.

    Raises:
        ValueError: If the LLM output cannot be parsed as valid JSON.
    """
    client = openai.OpenAI(
        api_key=os.environ["OPENROUTER_API_KEY"],
        base_url="https://openrouter.ai/api/v1",
    )

    few_shot = _build_few_shot_text(controller)
    user_message = f"{few_shot}Intent: {intent}\nController: {controller}\nFlow rule:"

    # response_format mode: OpenRouter's strict `json_schema` structured-output mode
    # is an OpenAI-endpoint feature whose support is translated per upstream provider;
    # for an Anthropic-backed route (anthropic/claude-haiku-4.5) that translation isn't
    # reliably available. We use the widely-supported `json_object` mode (guarantees
    # syntactically valid JSON, not schema-conformant) and enforce the schema ourselves
    # below via `_validate_schema`, so malformed/off-schema output is still caught.
    response = client.chat.completions.create(
        model=OPENROUTER_MODEL,
        max_tokens=512,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ],
        response_format={"type": "json_object"},
    )

    raw = response.choices[0].message.content.strip()

    # Strip markdown fences if the model adds them despite instructions
    raw = re.sub(r"^```[a-z]*\n?", "", raw)
    raw = re.sub(r"\n?```$", "", raw)

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"LLM returned non-JSON output: {raw!r}") from e

    schema = FLOW_SCHEMAS.get(controller)
    if schema is not None:
        try:
            _validate_schema(parsed, schema)
        except ValueError as e:
            raise ValueError(
                f"LLM output for controller {controller!r} failed schema validation: {e}. "
                f"Raw output: {raw!r}"
            ) from e

    return parsed
