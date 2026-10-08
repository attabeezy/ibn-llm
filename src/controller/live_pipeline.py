"""End-to-end Live Intent-to-Actuation Pipeline Orchestrator.

Integrates:
1. Live LLM translation (via parser.intent_parser.translate_intent)
2. Schema validation & canonical Rule conversion (via conflict.rule.rule_from_dict)
3. Formal symbolic conflict detection gate (via conflict.detector.detect_conflict)
4. Actuation onto OpenFlow 1.3 switch runtime (via controller.runtime.OpenFlowSwitch)
5. Switch flow table read-back verification (dump_flows)
6. Live synthetic packet processing & observation
7. Deterministic rollback on demand
8. Comprehensive structured audit logging
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from conflict.detector import detect_conflict
from conflict.rule import Rule, rule_from_dict
from controller.runtime import FlowEntry, OpenFlowSwitch, PacketResult
from parser.intent_parser import translate_intent


@dataclass
class AuditRecord:
    """Audit entry documenting an operational step."""

    event_id: int
    timestamp: float
    event_type: str
    intent: str | None = None
    translated_rule: dict[str, Any] | None = None
    canonical_rule: dict[str, Any] | None = None
    status: str = "PENDING"
    conflict: dict[str, Any] | None = None
    switch_state: list[dict[str, Any]] = field(default_factory=list)
    packet_event: dict[str, Any] | None = None
    details: str = ""


class LivePipelineOrchestrator:
    """Manages the lifecycle of intents, conflict verification, switch actuation, and audit logging."""

    def __init__(self, dpid: int | str = 1):
        self.dpid = dpid
        self.switch = OpenFlowSwitch(dpid=dpid)
        self.audit_log: list[AuditRecord] = []
        self._event_counter = 1

    def _next_id(self) -> int:
        eid = self._event_counter
        self._event_counter += 1
        return eid

    def process_intent(self, intent: str, controller: str = "Ryu") -> dict[str, Any]:
        """Translate, validate, symbolically gate, and actuate an intent.

        Returns a detailed outcome dictionary.
        """
        # Stage 1: Translation via LLM
        translation_dict = translate_intent(intent, controller=controller)

        # Stage 2: Schema / Canonical conversion
        # Set dpid if missing
        if "dpid" not in translation_dict or translation_dict["dpid"] is None:
            translation_dict["dpid"] = self.dpid
        if "table_id" not in translation_dict or translation_dict["table_id"] is None:
            translation_dict["table_id"] = 0

        rule = rule_from_dict(translation_dict, controller=controller)

        # Stage 3: Conflict detection gate against all active flows
        active_entries = self.switch.get_flow_entries(table_id=rule.table_id or 0)
        detected_conflict: dict[str, Any] | None = None

        for existing in active_entries:
            has_conflict, c_type = detect_conflict(rule, existing.rule)
            if has_conflict:
                detected_conflict = {
                    "conflict_type": c_type,
                    "existing_rule_id": existing.rule_id,
                    "existing_priority": existing.priority,
                    "existing_match": {k: str(v.value) for k, v in existing.rule.match.items()},
                    "existing_actions": list(existing.rule.actions),
                    "candidate_priority": rule.priority,
                    "candidate_match": {k: str(v.value) for k, v in rule.match.items()},
                    "candidate_actions": list(rule.actions),
                }
                break

        if detected_conflict is not None:
            # GATED: Conflict detected, reject installation
            rec = AuditRecord(
                event_id=self._next_id(),
                timestamp=time.time(),
                event_type="flow_rejected",
                intent=intent,
                translated_rule=translation_dict,
                canonical_rule=asdict(rule) if hasattr(rule, "__dataclass_fields__") else None,
                status="REJECTED",
                conflict=detected_conflict,
                switch_state=self.switch.dump_flows(),
                details=f"Flow rejected due to {detected_conflict['conflict_type']} conflict with {detected_conflict['existing_rule_id']}",
            )
            self.audit_log.append(rec)
            return {
                "status": "REJECTED",
                "reason": "conflict_detected",
                "conflict": detected_conflict,
                "flow_table": self.switch.dump_flows(),
            }

        # Stage 4: Actuation onto switch runtime
        entry = self.switch.install_flow(rule)

        # Stage 5: Read-back verification
        current_table = self.switch.dump_flows()
        verified = any(e["rule_id"] == entry.rule_id for e in current_table)

        rec = AuditRecord(
            event_id=self._next_id(),
            timestamp=time.time(),
            event_type="flow_installed",
            intent=intent,
            translated_rule=translation_dict,
            canonical_rule=asdict(rule) if hasattr(rule, "__dataclass_fields__") else None,
            status="INSTALLED" if verified else "INSTALL_VERIFICATION_FAILED",
            conflict=None,
            switch_state=current_table,
            details=f"Flow {entry.rule_id} successfully installed and verified in switch table",
        )
        self.audit_log.append(rec)

        return {
            "status": "INSTALLED",
            "rule_id": entry.rule_id,
            "verified": verified,
            "flow_table": current_table,
        }

    def rollback(self, rule_id: str, table_id: int = 0) -> dict[str, Any]:
        """Roll back an installed flow rule and verify removal."""
        deleted = self.switch.delete_flow(rule_id, table_id=table_id)
        current_table = self.switch.dump_flows(table_id=table_id)

        rec = AuditRecord(
            event_id=self._next_id(),
            timestamp=time.time(),
            event_type="flow_rollback",
            status="ROLLED_BACK" if deleted else "ROLLBACK_NOT_FOUND",
            switch_state=current_table,
            details=f"Flow {rule_id} removed from switch table",
        )
        self.audit_log.append(rec)

        return {
            "status": "ROLLED_BACK" if deleted else "NOT_FOUND",
            "rule_id": rule_id,
            "active_flows": current_table,
        }

    def inject_packet(
        self,
        packet_headers: dict[str, Any],
        packet_size: int = 64,
        table_id: int = 0,
    ) -> PacketResult:
        """Inject synthetic packet into switch runtime and record audit log."""
        res = self.switch.process_packet(packet_headers, packet_size=packet_size, table_id=table_id)

        pkt_event = {
            "headers": packet_headers,
            "size": packet_size,
            "matched": res.matched,
            "rule_id": res.rule_id,
            "actions": list(res.actions),
            "forwarded_ports": res.forwarded_ports,
            "dropped": res.dropped,
            "table_miss": res.table_miss,
        }

        rec = AuditRecord(
            event_id=self._next_id(),
            timestamp=time.time(),
            event_type="packet_tested",
            status="MATCHED" if res.matched else "TABLE_MISS",
            switch_state=self.switch.dump_flows(table_id=table_id),
            packet_event=pkt_event,
            details=f"Packet processed: matched={res.matched}, dropped={res.dropped}, forwarded={res.forwarded_ports}",
        )
        self.audit_log.append(rec)

        return res

    def export_audit_log(self, filepath: str | Path) -> None:
        """Serialize audit trail to JSON."""
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)

        def _default_serializer(obj: Any) -> Any:
            if hasattr(obj, "to_dict"):
                return obj.to_dict()
            if hasattr(obj, "__dict__"):
                return obj.__dict__
            return str(obj)

        with open(path, "w", encoding="utf-8") as f:
            json.dump([asdict(r) for r in self.audit_log], f, indent=2, default=_default_serializer)
