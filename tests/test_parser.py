"""Unit tests for src/parser/intent_parser.py's translate_intent() error handling.

translate_intent() calls the OpenRouter/OpenAI chat completions API and then:
  1. strips defensive markdown code fences from the raw response text,
  2. json.loads()'s the result, re-raising json.JSONDecodeError as
     ValueError("LLM returned non-JSON output: ...") on failure,
  3. validates the parsed dict against the per-controller FLOW_SCHEMAS via the
     hand-rolled _validate_schema(), raising ValueError with a message
     identifying the offending field on mismatch.

evaluate_intent2flow.py wraps translate_intent() calls in a bare
`except Exception`, so it does not depend on ValueError specifically -- but
these tests pin the actual raised type/message shape as a documented
contract, since a silent change (e.g. to a different exception type) would
still be caught by evaluate_intent2flow.py's handler but would break anyone
depending on `except ValueError` directly, and would go unnoticed without a
test.

No real network calls are made anywhere in this file: openai.OpenAI is
patched so `client.chat.completions.create(...)` returns an in-memory fake
response object built by `_fake_response()`.
"""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from parser.intent_parser import FLOW_SCHEMAS, translate_intent


@pytest.fixture(autouse=True)
def _fake_api_key(monkeypatch):
    """translate_intent() reads os.environ['OPENROUTER_API_KEY'] before building
    the (mocked) client. Set a dummy value so tests don't depend on a real
    .env file being present, and never risk touching a real key."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-dummy-key")


def _fake_response(content: str):
    """Build a minimal fake object matching response.choices[0].message.content."""
    message = SimpleNamespace(content=content)
    choice = SimpleNamespace(message=message)
    return SimpleNamespace(choices=[choice])


def _mock_client(content: str):
    """Return a MagicMock standing in for openai.OpenAI(...) whose
    chat.completions.create(...) returns a fake response wrapping `content`."""
    client = MagicMock()
    client.chat.completions.create.return_value = _fake_response(content)
    return client


# Valid flow rule payloads, one per controller, matching FLOW_SCHEMAS in
# intent_parser.py. Kept structurally minimal but schema-conformant.
VALID_PAYLOADS = {
    "Ryu": {
        "dpid": 1,
        "table_id": 0,
        "priority": 100,
        "match": {"in_port": 1},
        "actions": [{"type": "OUTPUT", "port": 2}],
    },
    "ONOS": {
        "flows": [
            {
                "priority": 100,
                "deviceId": "of:0000000000000001",
                "treatment": {"instructions": [{"type": "OUTPUT", "port": "2"}]},
                "selector": {"criteria": [{"type": "IN_PORT", "port": "1"}]},
            }
        ]
    },
    "ODL": {
        "flow-node-inventory:flow": [
            {
                "id": "1",
                "priority": 100,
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
    "Floodlight": {
        "switch": "00:00:00:00:00:00:00:01",
        "priority": "100",
        "in_port": "1",
        "actions": "output=2",
    },
}


class TestValidJSONPerController:
    """(a) valid JSON matching the schema for each of the 4 controllers should
    parse and return successfully."""

    @pytest.mark.parametrize("controller", ["Ryu", "ONOS", "ODL", "Floodlight"])
    def test_valid_payload_returns_parsed_dict(self, controller):
        payload = VALID_PAYLOADS[controller]
        fake_client = _mock_client(json.dumps(payload))
        with patch("parser.intent_parser.openai.OpenAI", return_value=fake_client):
            result = translate_intent("some intent", controller=controller)
        assert result == payload
        # Confirm the (mocked) API was "called" -- i.e. we exercised the real
        # code path -- but never touched the network.
        fake_client.chat.completions.create.assert_called_once()


class TestNonJSONResponse:
    """(b) non-JSON text response should raise ValueError mentioning non-JSON output."""

    def test_plain_text_raises_value_error(self):
        fake_client = _mock_client("Sure! Here is a flow rule for switch 1.")
        with patch("parser.intent_parser.openai.OpenAI", return_value=fake_client):
            with pytest.raises(ValueError, match="LLM returned non-JSON output"):
                translate_intent("some intent", controller="Ryu")


class TestMarkdownFenceStripping:
    """(c) JSON wrapped in ```json ... ``` fences should be stripped and parse
    successfully -- confirms the existing defensive re.sub() stripping works."""

    def test_json_fenced_with_language_tag(self):
        payload = VALID_PAYLOADS["Ryu"]
        fenced = f"```json\n{json.dumps(payload)}\n```"
        fake_client = _mock_client(fenced)
        with patch("parser.intent_parser.openai.OpenAI", return_value=fake_client):
            result = translate_intent("some intent", controller="Ryu")
        assert result == payload

    def test_json_fenced_without_language_tag(self):
        payload = VALID_PAYLOADS["Floodlight"]
        fenced = f"```\n{json.dumps(payload)}\n```"
        fake_client = _mock_client(fenced)
        with patch("parser.intent_parser.openai.OpenAI", return_value=fake_client):
            result = translate_intent("some intent", controller="Floodlight")
        assert result == payload


class TestTruncatedOrMalformedJSON:
    """(d) truncated/malformed JSON (e.g. missing closing brace) should raise
    ValueError via the JSONDecodeError path."""

    def test_missing_closing_brace_raises_value_error(self):
        payload = VALID_PAYLOADS["Ryu"]
        truncated = json.dumps(payload)[:-1]  # drop the final closing brace
        fake_client = _mock_client(truncated)
        with patch("parser.intent_parser.openai.OpenAI", return_value=fake_client):
            with pytest.raises(ValueError, match="LLM returned non-JSON output"):
                translate_intent("some intent", controller="Ryu")

    def test_empty_string_raises_value_error(self):
        fake_client = _mock_client("")
        with patch("parser.intent_parser.openai.OpenAI", return_value=fake_client):
            with pytest.raises(ValueError, match="LLM returned non-JSON output"):
                translate_intent("some intent", controller="Ryu")


class TestSchemaViolation:
    """(e) syntactically valid JSON that violates the per-controller schema should
    raise ValueError via _validate_schema, identifying the offending field."""

    def test_ryu_missing_required_priority_field(self):
        payload = {k: v for k, v in VALID_PAYLOADS["Ryu"].items() if k != "priority"}
        fake_client = _mock_client(json.dumps(payload))
        with patch("parser.intent_parser.openai.OpenAI", return_value=fake_client):
            with pytest.raises(ValueError, match="missing required field 'priority'"):
                translate_intent("some intent", controller="Ryu")

    def test_ryu_wrong_type_for_priority(self):
        payload = dict(VALID_PAYLOADS["Ryu"])
        payload["priority"] = "100"  # should be an integer, not a string
        fake_client = _mock_client(json.dumps(payload))
        with patch("parser.intent_parser.openai.OpenAI", return_value=fake_client):
            with pytest.raises(ValueError, match=r"priority: expected integer, got str"):
                translate_intent("some intent", controller="Ryu")

    def test_onos_missing_required_treatment_field(self):
        payload = json.loads(json.dumps(VALID_PAYLOADS["ONOS"]))  # deep copy
        del payload["flows"][0]["treatment"]
        fake_client = _mock_client(json.dumps(payload))
        with patch("parser.intent_parser.openai.OpenAI", return_value=fake_client):
            with pytest.raises(ValueError, match="missing required field 'treatment'"):
                translate_intent("some intent", controller="ONOS")

    def test_floodlight_missing_required_switch_field(self):
        payload = {k: v for k, v in VALID_PAYLOADS["Floodlight"].items() if k != "switch"}
        fake_client = _mock_client(json.dumps(payload))
        with patch("parser.intent_parser.openai.OpenAI", return_value=fake_client):
            with pytest.raises(ValueError, match="missing required field 'switch'"):
                translate_intent("some intent", controller="Floodlight")

    def test_error_message_includes_controller_and_raw_output(self):
        """The schema-violation ValueError should be identifiable and debuggable:
        it should name the controller and include the raw LLM output."""
        payload = {k: v for k, v in VALID_PAYLOADS["Ryu"].items() if k != "priority"}
        raw = json.dumps(payload)
        fake_client = _mock_client(raw)
        with patch("parser.intent_parser.openai.OpenAI", return_value=fake_client):
            with pytest.raises(ValueError) as exc_info:
                translate_intent("some intent", controller="Ryu")
        message = str(exc_info.value)
        assert "Ryu" in message
        assert raw in message


class TestNoRealNetworkCalls:
    """Guard test: translate_intent() must never construct a real OpenAI client
    when openai.OpenAI is unpatched-but-blocked, confirming our mocking approach
    actually intercepts the call site used by intent_parser.py."""

    def test_openai_client_constructor_is_the_patched_mock(self):
        payload = VALID_PAYLOADS["Ryu"]
        fake_client = _mock_client(json.dumps(payload))
        with patch("parser.intent_parser.openai.OpenAI", return_value=fake_client) as mock_ctor:
            translate_intent("some intent", controller="Ryu")
        mock_ctor.assert_called_once()
