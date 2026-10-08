"""Live End-to-End Operational Validation Script.

Executes a complete, verifiable operational validation run using live LLM calls:
1. Real translation via anthropic/claude-haiku-4.5 via OpenRouter API.
2. Canonical schema validation and domain verification.
3. Formal symbolic conflict detection gating.
4. Pure-Python OpenFlow 1.3 switch actuation.
5. Active flow table read-back verification.
6. Packet-level packet injection, forwarding, and counter verification.
7. Conflicting intent rejection and data plane protection.
8. Flow rollback and table state restoration.
9. Emission of structured audit report to data/operational_validation_audit.json.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from controller.live_pipeline import LivePipelineOrchestrator


def main() -> None:
    print("=" * 70)
    print("IBN-LLM LIVE END-TO-END OPERATIONAL VALIDATION")
    print("Zero hand-waving: Live API calls, symbolic gating, packet observation")
    print("=" * 70)

    if not os.environ.get("OPENROUTER_API_KEY"):
        print("ERROR: OPENROUTER_API_KEY is not set in environment or .env!")
        sys.exit(1)

    pipeline = LivePipelineOrchestrator(dpid=1)

    # -------------------------------------------------------------------------
    # Scenario 1: Initial Forwarding Intent Installation & Packet Verification
    # -------------------------------------------------------------------------
    intent1 = "In switch 1, forward TCP traffic on port 80 destined for 10.0.0.3 through port 2."
    print(f"\n[Scenario 1] Submitting Intent 1:")
    print(f"  Intent: \"{intent1}\"")
    print("  -> Querying live LLM (anthropic/claude-haiku-4.5)...")

    res1 = pipeline.process_intent(intent1, controller="Ryu")
    print(f"  -> Pipeline Status: {res1['status']}")
    if res1["status"] != "INSTALLED":
        print(f"  FAILED: Expected INSTALLED, got {res1}")
        sys.exit(1)

    rule1_id = res1["rule_id"]
    print(f"  -> Actuated Flow ID: {rule1_id}")
    print(f"  -> Table Read-Back: {len(res1['flow_table'])} active flow(s)")

    # Packet Test A: Matching TCP 80 to 10.0.0.3
    pkt_a = {"eth_type": 2048, "ip_proto": 6, "tcp_dst": 80, "ipv4_dst": "10.0.0.3"}
    obs_a = pipeline.inject_packet(pkt_a, packet_size=128)
    print(f"  -> Packet A (TCP:80 -> 10.0.0.3): Matched={obs_a.matched}, Forwarded={obs_a.forwarded_ports}, Dropped={obs_a.dropped}")
    assert obs_a.matched is True and obs_a.forwarded_ports == [2], "Packet A forwarding failed!"

    # Packet Test B: Non-matching UDP 53 to 10.0.0.3
    pkt_b = {"eth_type": 2048, "ip_proto": 17, "udp_dst": 53, "ipv4_dst": "10.0.0.3"}
    obs_b = pipeline.inject_packet(pkt_b, packet_size=64)
    print(f"  -> Packet B (UDP:53 -> 10.0.0.3): Matched={obs_b.matched}, TableMiss={obs_b.table_miss}, Dropped={obs_b.dropped}")
    assert obs_b.matched is False and obs_b.dropped is True, "Packet B drop failed!"

    # -------------------------------------------------------------------------
    # Scenario 2: Non-Conflicting Second Intent Installation
    # -------------------------------------------------------------------------
    intent2 = "In switch 1, forward UDP traffic on port 53 destined for 10.0.0.5 through port 4."
    print(f"\n[Scenario 2] Submitting Intent 2 (Non-Conflicting):")
    print(f"  Intent: \"{intent2}\"")
    print("  -> Querying live LLM...")

    res2 = pipeline.process_intent(intent2, controller="Ryu")
    print(f"  -> Pipeline Status: {res2['status']}")
    if res2["status"] != "INSTALLED":
        print(f"  FAILED: Expected INSTALLED, got {res2}")
        sys.exit(1)

    rule2_id = res2["rule_id"]
    print(f"  -> Actuated Flow ID: {rule2_id}")
    print(f"  -> Table Read-Back: {len(res2['flow_table'])} active flow(s)")
    assert len(res2["flow_table"]) == 2, "Expected 2 active flows in table!"

    # Packet Test C: Matching UDP 53 to 10.0.0.5
    pkt_c = {"eth_type": 2048, "ip_proto": 17, "udp_dst": 53, "ipv4_dst": "10.0.0.5"}
    obs_c = pipeline.inject_packet(pkt_c, packet_size=64)
    print(f"  -> Packet C (UDP:53 -> 10.0.0.5): Matched={obs_c.matched}, Forwarded={obs_c.forwarded_ports}, Dropped={obs_c.dropped}")
    assert obs_c.matched is True and obs_c.forwarded_ports == [4], "Packet C forwarding failed!"

    # -------------------------------------------------------------------------
    # Scenario 3: Contradictory Conflicting Intent Gating & Rejection
    # -------------------------------------------------------------------------
    # Intent 3 conflicts with Intent 1: Drops TCP traffic to 10.0.0.3 (broad superset or exact match with conflicting DROP action)
    intent3 = "In switch 1, with priority 200, drop all TCP traffic destined for 10.0.0.3."
    print(f"\n[Scenario 3] Submitting Intent 3 (Contradictory / Conflict):")
    print(f"  Intent: \"{intent3}\"")
    print("  -> Querying live LLM...")

    res3 = pipeline.process_intent(intent3, controller="Ryu")
    print(f"  -> Pipeline Status: {res3['status']}")
    print(f"  -> Conflict Detected: {res3.get('conflict', {}).get('conflict_type')}")
    print(f"  -> Conflicting Flow: {res3.get('conflict', {}).get('existing_rule_id')}")

    if res3["status"] != "REJECTED":
        print(f"  FAILED: Expected REJECTED due to conflict, got {res3['status']}")
        sys.exit(1)

    print(f"  -> Table Read-Back (Protection Check): {len(res3['flow_table'])} active flow(s) remain untouched")
    assert len(res3["flow_table"]) == 2, "Flow table must not be corrupted by rejected rule!"

    # Verify Packet A still forwards safely
    obs_a2 = pipeline.inject_packet(pkt_a, packet_size=128)
    print(f"  -> Data Plane Integrity Check: Packet A still Forwarded={obs_a2.forwarded_ports}")
    assert obs_a2.forwarded_ports == [2], "Data plane integrity violated!"

    # -------------------------------------------------------------------------
    # Scenario 4: Flow Rollback & Table Restoration
    # -------------------------------------------------------------------------
    print(f"\n[Scenario 4] Rolling back Rule 2 ({rule2_id}):")
    rb_res = pipeline.rollback(rule2_id)
    print(f"  -> Rollback Status: {rb_res['status']}")
    print(f"  -> Table Read-Back after Rollback: {len(rb_res['active_flows'])} active flow(s)")
    assert len(rb_res["active_flows"]) == 1, "Expected exactly 1 flow after rollback!"

    # Verify Packet C is now dropped
    obs_c2 = pipeline.inject_packet(pkt_c, packet_size=64)
    print(f"  -> Packet C post-rollback: Matched={obs_c2.matched}, TableMiss={obs_c2.table_miss}, Dropped={obs_c2.dropped}")
    assert obs_c2.matched is False and obs_c2.dropped is True, "Rolled-back flow still active!"

    # Verify Packet A still forwards safely
    obs_a3 = pipeline.inject_packet(pkt_a, packet_size=128)
    print(f"  -> Packet A post-rollback: Matched={obs_a3.matched}, Forwarded={obs_a3.forwarded_ports}")
    assert obs_a3.forwarded_ports == [2], "Packet A disrupted after rollback!"

    # -------------------------------------------------------------------------
    # Scenario 5: Audit Log Export
    # -------------------------------------------------------------------------
    out_dir = Path(__file__).resolve().parent.parent / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    audit_path = out_dir / "operational_validation_audit.json"

    pipeline.export_audit_log(audit_path)
    print(f"\n[Audit Export] Structured audit trail exported to:")
    print(f"  {audit_path}")
    print(f"  Total logged transaction events: {len(pipeline.audit_log)}")

    print("\n" + "=" * 70)
    print("SUCCESS: End-to-end operational validation fully verified!")
    print("=" * 70)


if __name__ == "__main__":
    main()
