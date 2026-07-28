"""Unit tests for src/conflict/parse_rule.py's per-controller raw-string parsers.

These pin down parser behavior against real edge cases surfaced during full
IBNBench evaluation runs (see evaluate_conflict.py's "Unparseable pairs"
counter and project.md's "Known Limitations" / data-quality-quirks notes):

1. Some ODL rows in data/ibnbench/FlowConflict-ODL.csv have malformed/
   truncated JSON with an extra trailing "}" (json.JSONDecodeError:
   "Extra data"). The string below is copied verbatim from row 8 of
   "ODL Flow Rule 2" in that file.
2. ODL's ground-truth "Type of Conflict" column contains an undocumented
   6th value, "Overlap", alongside the five official conflict types. This
   was checked against parse_rule.py directly: "Overlap" only ever appears
   in the conflict_type/ground-truth label column of the FlowConflict CSVs,
   never inside a rule1/rule2 string. parse_rule.py parses rule1/rule2
   strings into Rule objects and never touches conflict_type at all, so
   there is nothing here for parse_rule.py to be tested against -- this is
   intentionally NOT covered by a test in this file (it belongs to
   dataset.py / evaluate_conflict.py's ground-truth handling, a different
   concern).
3. ONOS's UDP_DST/UDP_SRC criteria are sometimes keyed "tcpPort" instead of
   "udpPort" in the raw rule JSON. _parse_onos already has a fallback for
   this (`crit.get("udpPort", crit.get("tcpPort"))`), so it currently
   normalizes correctly. The example below is copied verbatim from row 21
   of "ONOS Flow Rule 1" in data/ibnbench/FlowConflict-ONOS.csv.

All non-happy-path strings below were pulled directly from
data/ibnbench/FlowConflict-{ODL,ONOS}.csv (present locally but gitignored)
rather than synthesized, per the issue's preference for real dataset
strings. The happy-path (clean) examples for all four controllers were
likewise taken verbatim from row 0/1 of the respective FlowConflict-*
files, so they reflect the exact structure the parsers see in production,
not hand-rolled shapes.
"""

import pytest

from conflict.parse_rule import UnparseableRuleError, parse_rule

# --- Real ODL row (data/ibnbench/FlowConflict-ODL.csv, row 8, "ODL Flow Rule 2") ---
# Note the dangling extra "}" before the final newline -- valid JSON up to
# the matching close of the outer object, then one more "}" that makes the
# whole document invalid (json.JSONDecodeError: "Extra data").
ODL_MALFORMED_TRAILING_BRACE = (
    '{\n            "flow-node-inventory:flow": [\n                {\n'
    '                    "id": "7",\n                    "priority": 110,\n'
    '                    "table_id": 0,\n                    "hard-timeout": 0,\n'
    '                    "match": {\n                        "ethernet-match": {\n'
    '                            "ethernet-type": {\n                                "type": 2048\n'
    '                            }\n                        },\n'
    '                        "ipv4-destination": "10.0.0.3/32"\n                    },\n'
    '                    "flow-name": "to_h3",\n                    "instructions": {\n'
    '                        "instruction": [\n                            {\n'
    '                                "order": 0,\n                                "apply-actions": {\n'
    '                                    "action": [\n                                        {\n'
    '                                            "order": 0,\n                                            "output-action": {\n'
    '                                                "output-node-connector": "3"\n                                            }\n'
    '                                        }\n                                    ]\n'
    '                                }\n                            }\n                        ]\n'
    '                    },\n                    "idle-timeout": 0\n                }\n'
    "            ]\n        }\n    }"
)

# --- Real ODL row 0 ("ODL Flow Rule 1"), well-formed ---
ODL_CLEAN = (
    '{"flow-node-inventory:flow": [{"id": "1", "priority": 200, "table_id": 0, '
    '"hard-timeout": 0, "match": {"ethernet-match": {"ethernet-type": {"type": 2048}}, '
    '"ipv4-destination": "10.0.0.4/32", "ipv4-source": "10.0.0.2/32"}, '
    '"flow-name": "firewall_block_h1_to_h4", "instructions": { "instruction": '
    '[{"order": 0, "apply-actions": {"action": [{"order": 0, "drop-action": {}}]}}]}, '
    '"idle-timeout": 0}]}'
)

# --- Real ONOS row 21 ("ONOS Flow Rule 1"): UDP_DST keyed "tcpPort" not "udpPort" ---
ONOS_UDP_KEYED_AS_TCP = (
    "{'priority': 500, 'timeout': 0, 'isPermanent': 'true', "
    "'deviceId': 'of:0000000000000003', 'treatment': {'instructions': "
    "[{'type': 'QUEUE', 'queueId': 1}, {'type': 'OUTPUT', 'port': '2'}]}, "
    "'selector': {'criteria': [{'type': 'ETH_TYPE', 'ethType': '0x800'}, "
    "{'type': 'IP_PROTO', 'protocol': 17}, {'type': 'UDP_DST', 'tcpPort': 80}, "
    "{'type': 'IN_PORT', 'port': 1}]}}"
)

# --- Real ONOS row 0 ("ONOS Flow Rule 1"), well-formed ---
ONOS_CLEAN = (
    "{'priority': 102, 'timeout': 0, 'isPermanent': 'true', "
    "'deviceId': 'of:0000000000000004', 'treatment': {'instructions': "
    "[{'type': 'OUTPUT', 'port': '3'}]}, 'selector': {'criteria': "
    "[{'type': 'ETH_TYPE', 'ethType': '0x0800'}, {'type': 'IPV4_DST', 'ip': '10.0.0.3/32'}]}}"
)

# --- Real Ryu row 0 ("Ryu Flow Rule 1"), well-formed ---
RYU_CLEAN = (
    '{"dpid":1,"table_id":0,"priority":100,"match":{"eth_type":2048,"ip_proto":1,'
    '"icmpv4_type":8,"ipv4_dst":"10.0.0.1"},"actions":[{"type":"OUTPUT","port":3}]}'
)

# --- Real Floodlight row 0 ("Floodlight Flow Rule 1"), well-formed ---
FLOODLIGHT_CLEAN = (
    '{"switch":"00:00:00:00:00:00:00:01","name":"intent_00","active":"true",'
    '"priority":"100","eth_type":"0x0800","ip_proto":"1","icmpv4_type":"8",'
    '"ipv4_dst":"10.0.0.1","actions":"output=3"}'
)


class TestODLMalformedJSON:
    """ODL rows with an extra trailing '}' (truncated/malformed JSON)."""

    def test_trailing_brace_raises_unparseable_rule_error(self):
        # This is the same exception type evaluate_conflict.py catches to
        # bump its "Unparseable pairs (excluded)" counter -- see
        # src/evaluate_conflict.py lines ~32-37.
        with pytest.raises(UnparseableRuleError):
            parse_rule(ODL_MALFORMED_TRAILING_BRACE, controller="ODL")

    def test_trailing_brace_error_wraps_json_decode_error(self):
        with pytest.raises(UnparseableRuleError) as exc_info:
            parse_rule(ODL_MALFORMED_TRAILING_BRACE, controller="ODL")
        # The message should surface the underlying JSON error and identify
        # the controller, per parse_rule()'s error-message contract.
        assert "ODL" in str(exc_info.value)
        assert exc_info.value.__cause__ is not None
        import json

        assert isinstance(exc_info.value.__cause__, json.JSONDecodeError)


class TestONOSTcpPortKeyedUDP:
    """ONOS rows where UDP_DST/UDP_SRC criteria use 'tcpPort' instead of 'udpPort'."""

    def test_udp_dst_normalizes_tcpport_key_correctly(self):
        # _parse_onos already falls back to "tcpPort" when "udpPort" is
        # absent (parse_rule.py line ~61), so this currently parses
        # correctly rather than raising or silently dropping the field.
        rule, used_fallback = parse_rule(ONOS_UDP_KEYED_AS_TCP, controller="ONOS")
        assert used_fallback is False
        assert "udp_dst" in rule.match
        assert rule.match["udp_dst"].value == 80

    def test_udp_dst_present_alongside_other_fields(self):
        rule, _ = parse_rule(ONOS_UDP_KEYED_AS_TCP, controller="ONOS")
        assert rule.match["eth_type"].value == 0x800
        assert rule.match["ip_proto"].value == 17
        assert rule.match["in_port"].value == 1
        assert rule.priority == 500


class TestCleanHappyPath:
    """One well-formed example per controller, taken verbatim from the dataset."""

    def test_ryu_clean_parses(self):
        rule, used_fallback = parse_rule(RYU_CLEAN, controller="Ryu")
        assert used_fallback is False
        assert rule.dpid == 1
        assert rule.priority == 100
        assert rule.match["eth_type"].value == 2048
        assert rule.match["ip_proto"].value == 1
        assert rule.match["ipv4_dst"].value.compressed == "10.0.0.1/32"
        assert rule.actions == ("OUTPUT:3",)

    def test_onos_clean_parses(self):
        rule, used_fallback = parse_rule(ONOS_CLEAN, controller="ONOS")
        assert used_fallback is False
        assert rule.priority == 102
        assert rule.match["eth_type"].value == 0x800
        assert rule.match["ipv4_dst"].value.compressed == "10.0.0.3/32"
        assert rule.actions == ("OUTPUT:3",)

    def test_odl_clean_parses(self):
        rule, used_fallback = parse_rule(ODL_CLEAN, controller="ODL")
        assert used_fallback is False
        assert rule.table_id == 0
        assert rule.priority == 200
        assert rule.match["eth_type"].value == 2048
        assert rule.match["ipv4_dst"].value.compressed == "10.0.0.4/32"
        assert rule.match["ipv4_src"].value.compressed == "10.0.0.2/32"
        assert rule.actions == ("DROP",)

    def test_floodlight_clean_parses(self):
        rule, used_fallback = parse_rule(FLOODLIGHT_CLEAN, controller="Floodlight")
        assert used_fallback is False
        assert rule.dpid == "00:00:00:00:00:00:00:01"
        assert rule.priority == 100
        assert rule.match["eth_type"].value == 0x0800
        assert rule.match["ip_proto"].value == 1
        assert rule.match["ipv4_dst"].value.compressed == "10.0.0.1/32"
        assert rule.actions == ("OUTPUT:3",)
