"""Tests for controller-parser contracts and feature-support matrix defined in docs/formal_specification.md.
"""

import pytest

from conflict.parse_rule import (
    UnparseableRuleError,
    parse_rule,
)
from conflict.rule import (
    SUPPORTED_MATCH_FIELDS,
    UnsupportedFeatureError,
    rule_from_dict,
)


class TestFeatureSupportMatrix:
    """Tests preservation and normalization across the four controllers."""

    def test_ryu_preserves_supported_fields(self):
        raw = '{"dpid": 1, "table_id": 0, "priority": 100, "match": {"ipv4_dst": "10.0.0.1", "tcp_dst": 80}, "actions": [{"type": "OUTPUT", "port": 2}]}'
        rule, _ = parse_rule(raw, controller="Ryu", strict=True)
        assert "ipv4_dst" in rule.match
        assert "tcp_dst" in rule.match
        assert rule.actions == ("OUTPUT:2",)

    def test_onos_normalizes_criteria_and_instructions(self):
        raw = "{'priority': 100, 'deviceId': 'of:00001', 'selector': {'criteria': [{'type': 'ETH_TYPE', 'ethType': '0x800'}, {'type': 'IPV4_DST', 'ip': '10.0.0.1/32'}]}, 'treatment': {'instructions': [{'type': 'OUTPUT', 'port': 3}]}}"
        rule, _ = parse_rule(raw, controller="ONOS", strict=True)
        assert rule.match["eth_type"].value == 0x800
        assert rule.match["ipv4_dst"].value.compressed == "10.0.0.1/32"
        assert rule.actions == ("OUTPUT:3",)

    def test_odl_normalizes_nested_rest_schema(self):
        raw = '{"flow-node-inventory:flow": [{"id": "1", "priority": 100, "table_id": 0, "match": {"ethernet-match": {"ethernet-type": {"type": 2048}}, "ipv4-destination": "10.0.0.1/32"}, "instructions": {"instruction": [{"apply-actions": {"action": [{"output-action": {"output-node-connector": "2"}}]}}]}}]}'
        rule, _ = parse_rule(raw, controller="ODL", strict=True)
        assert rule.match["eth_type"].value == 2048
        assert rule.match["ipv4_dst"].value.compressed == "10.0.0.1/32"
        assert rule.actions == ("OUTPUT:2",)

    def test_floodlight_normalizes_flat_schema(self):
        raw = '{"switch": "00:00:00:00:00:00:00:01", "priority": "100", "eth_type": "0x0800", "ipv4_dst": "10.0.0.1", "actions": "output=2"}'
        rule, _ = parse_rule(raw, controller="Floodlight", strict=True)
        assert rule.match["eth_type"].value == 0x800
        assert rule.match["ipv4_dst"].value.compressed == "10.0.0.1/32"
        assert rule.actions == ("OUTPUT:2",)


class TestFailClosedPolicy:
    """Verifies that unknown or unsupported constructs fail closed in strict mode."""

    def test_ryu_rejects_unsupported_field(self):
        raw = '{"match": {"unknown_field_xyz": 123}, "actions": []}'
        with pytest.raises(UnparseableRuleError) as exc_info:
            parse_rule(raw, controller="Ryu", strict=True)
        assert exc_info.value.__cause__ is not None
        assert isinstance(exc_info.value.__cause__, UnsupportedFeatureError)

    def test_onos_rejects_unsupported_criterion(self):
        raw = "{'selector': {'criteria': [{'type': 'UNSUPPORTED_MPLS_LABEL', 'label': 100}]}}"
        with pytest.raises(UnparseableRuleError) as exc_info:
            parse_rule(raw, controller="ONOS", strict=True)
        assert exc_info.value.__cause__ is not None
        assert isinstance(exc_info.value.__cause__, UnsupportedFeatureError)

    def test_odl_rejects_unsupported_match_key(self):
        raw = '{"match": {"unsupported-vlan-match": {"vlan-id": 10}}}'
        with pytest.raises(UnparseableRuleError) as exc_info:
            parse_rule(raw, controller="ODL", strict=True)
        assert exc_info.value.__cause__ is not None
        assert isinstance(exc_info.value.__cause__, UnsupportedFeatureError)

    def test_floodlight_rejects_unsupported_field(self):
        raw = '{"priority": "100", "unsupported_field": "123"}'
        with pytest.raises(UnparseableRuleError) as exc_info:
            parse_rule(raw, controller="Floodlight", strict=True)
        assert exc_info.value.__cause__ is not None
        assert isinstance(exc_info.value.__cause__, UnsupportedFeatureError)


class TestMetadataStripping:
    """Ensures non-semantic controller metadata is stripped and does not contaminate match."""

    def test_floodlight_name_stripped(self):
        raw = '{"name": "intent_01_shadowing_01", "switch": "1", "priority": "100", "ipv4_dst": "10.0.0.1", "actions": "output=1"}'
        rule, _ = parse_rule(raw, controller="Floodlight")
        assert "name" not in rule.match
        assert "switch" not in rule.match
        assert "active" not in rule.match

    def test_odl_flow_name_stripped(self):
        raw = '{"flow-node-inventory:flow": [{"flow-name": "block_host", "priority": 100, "match": {"ipv4-destination": "10.0.0.1/32"}, "instructions": {"instruction": []}}]}'
        rule, _ = parse_rule(raw, controller="ODL")
        assert "flow-name" not in rule.match
