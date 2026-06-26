"""LLM-driven intent-to-flow-rule translator."""

import json
import os
import re

import anthropic
from dotenv import load_dotenv

load_dotenv()

SYSTEM_PROMPT = """\
You are an SDN flow rule compiler. Given a plain English network intent and a target \
controller, output a single valid JSON flow rule for that controller. \
Output ONLY the JSON object — no explanation, no markdown fences."""

# Few-shot examples (Ryu format) included in every request to anchor output format.
RYU_EXAMPLES = [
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
]


def _build_few_shot_text(controller: str) -> str:
    if controller != "Ryu":
        return ""
    lines = ["Examples (Ryu):"]
    for ex in RYU_EXAMPLES:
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
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

    few_shot = _build_few_shot_text(controller)
    user_message = f"{few_shot}Intent: {intent}\nController: {controller}\nFlow rule:"

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=512,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_message}],
    )

    raw = response.content[0].text.strip()

    # Strip markdown fences if the model adds them despite instructions
    raw = re.sub(r"^```[a-z]*\n?", "", raw)
    raw = re.sub(r"\n?```$", "", raw)

    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"LLM returned non-JSON output: {raw!r}") from e
