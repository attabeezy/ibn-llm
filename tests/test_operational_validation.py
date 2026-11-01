"""Unit tests for OpenFlow switch runtime, packet matching, conflict gating, and rollback."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from conflict.rule import rule_from_dict
from controller.live_pipeline import LivePipelineOrchestrator
from controller.runtime import OpenFlowSwitch


def test_switch_install_dump_flow():
    switch = OpenFlowSwitch(dpid=1)
    rule_dict = {
        "dpid": 1,
        "table_id": 0,
        "priority": 100,
        "match": {"eth_type": 2048, "ipv4_dst": "10.0.0.3"},
        "actions": [{"type": "OUTPUT", "port": 2}],
    }
    entry = switch.install_flow(rule_dict)
    assert entry.rule_id.startswith("flow-1-0-")
    assert entry.priority == 100

    flows = switch.dump_flows()
    assert len(flows) == 1
    assert flows[0]["rule_id"] == entry.rule_id
    assert flows[0]["priority"] == 100
    assert flows[0]["actions"] == ["OUTPUT:2"]


def test_switch_priority_ordering():
    switch = OpenFlowSwitch(dpid=1)
    r_low = {
        "priority": 10,
        "match": {"ipv4_dst": "10.0.0.0/24"},
        "actions": [{"type": "OUTPUT", "port": 1}],
    }
    r_high = {
        "priority": 200,
        "match": {"ipv4_dst": "10.0.0.5/32"},
        "actions": [{"type": "OUTPUT", "port": 2}],
    }
    switch.install_flow(r_low)
    switch.install_flow(r_high)

    flows = switch.dump_flows()
    assert len(flows) == 2
    assert flows[0]["priority"] == 200
    assert flows[1]["priority"] == 10


def test_packet_processing_match_and_counters():
    switch = OpenFlowSwitch(dpid=1)
    rule_dict = {
        "priority": 100,
        "match": {"eth_type": 2048, "ip_proto": 6, "tcp_dst": 80, "ipv4_dst": "10.0.0.3"},
        "actions": [{"type": "OUTPUT", "port": 2}],
    }
    switch.install_flow(rule_dict)

    # Matching TCP packet to port 80
    match_pkt = {
        "eth_type": 2048,
        "ip_proto": 6,
        "tcp_dst": 80,
        "ipv4_dst": "10.0.0.3",
    }
    res = switch.process_packet(match_pkt, packet_size=100)
    assert res.matched is True
    assert res.forwarded_ports == [2]
    assert res.dropped is False

    flows = switch.dump_flows()
    assert flows[0]["packet_count"] == 1
    assert flows[0]["byte_count"] == 100

    # Non-matching packet (different port)
    miss_pkt = {
        "eth_type": 2048,
        "ip_proto": 6,
        "tcp_dst": 443,
        "ipv4_dst": "10.0.0.3",
    }
    res2 = switch.process_packet(miss_pkt, packet_size=100)
    assert res2.matched is False
    assert res2.dropped is True
    assert res2.table_miss is True

    # Counter should not change for non-matching packet
    flows = switch.dump_flows()
    assert flows[0]["packet_count"] == 1
    assert flows[0]["byte_count"] == 100


def test_packet_cidr_subnet_matching():
    switch = OpenFlowSwitch(dpid=1)
    rule_dict = {
        "priority": 50,
        "match": {"ipv4_dst": "10.0.0.0/24"},
        "actions": [{"type": "OUTPUT", "port": 1}],
    }
    switch.install_flow(rule_dict)

    res_in = switch.process_packet({"eth_type": 2048, "ipv4_dst": "10.0.0.42"})
    assert res_in.matched is True
    assert res_in.forwarded_ports == [1]

    res_out = switch.process_packet({"eth_type": 2048, "ipv4_dst": "10.0.1.42"})
    assert res_out.matched is False
    assert res_out.dropped is True


def test_pipeline_conflict_gating_rejects_shadowing(tmp_path: Path):
    pipeline = LivePipelineOrchestrator(dpid=1)

    # Mock translate_intent to return a broad drop rule first
    with patch("controller.live_pipeline.translate_intent") as mock_translate:
        mock_translate.return_value = {
            "dpid": 1,
            "table_id": 0,
            "priority": 200,
            "match": {"ipv4_dst": "10.0.0.0/24"},
            "actions": [],
            "raw": "drop 10.0.0.0/24",
        }
        res1 = pipeline.process_intent("Drop all traffic to subnet 10.0.0.0/24")
        assert res1["status"] == "INSTALLED"

        # Now attempt to install a more specific rule with lower priority (Shadowing conflict!)
        mock_translate.return_value = {
            "dpid": 1,
            "table_id": 0,
            "priority": 100,
            "match": {"ipv4_dst": "10.0.0.5/32"},
            "actions": [{"type": "OUTPUT", "port": 2}],
            "raw": "forward 10.0.0.5 to port 2",
        }
        res2 = pipeline.process_intent("Forward 10.0.0.5 to port 2")
        assert res2["status"] == "REJECTED"
        assert res2["conflict"]["conflict_type"] == "Shadowing"

        # Verify switch table still contains ONLY the first rule
        flows = pipeline.switch.dump_flows()
        assert len(flows) == 1
        assert flows[0]["priority"] == 200

        # Rollback the first rule
        rule_id = flows[0]["rule_id"]
        rb = pipeline.rollback(rule_id)
        assert rb["status"] == "ROLLED_BACK"
        assert len(pipeline.switch.dump_flows()) == 0

        # Export audit log
        audit_file = tmp_path / "audit.json"
        pipeline.export_audit_log(audit_file)
        assert audit_file.exists()
        with open(audit_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert len(data) >= 3  # install, reject, rollback
