"""Pure-Python OpenFlow 1.3 switch runtime engine.

Provides deterministic, zero-dependency switch emulation:
- Priority-ordered multi-table flow tables
- OpenFlow 1.3 packet match evaluation (exact, CIDR subnets, ranges)
- OpenFlow action processing (OUTPUT, DROP, QUEUE)
- Flow stats tracking (packet_count, byte_count)
- Flow installation, deletion, and table read-back (dump_flows)
"""

from __future__ import annotations

import ipaddress
import time
from dataclasses import dataclass, field
from typing import Any

from conflict.rule import MatchField, Rule, rule_from_dict


@dataclass
class FlowEntry:
    """An active flow table entry inside an OpenFlow switch."""

    rule_id: str
    rule: Rule
    priority: int
    table_id: int = 0
    packet_count: int = 0
    byte_count: int = 0
    installed_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        """Convert entry into serializable dictionary for table dump."""
        match_dict: dict[str, Any] = {}
        for k, v in self.rule.match.items():
            if isinstance(v.value, ipaddress.IPv4Network):
                match_dict[k] = str(v.value)
            else:
                match_dict[k] = v.value

        return {
            "rule_id": self.rule_id,
            "dpid": self.rule.dpid,
            "table_id": self.table_id,
            "priority": self.priority,
            "match": match_dict,
            "actions": list(self.rule.actions),
            "packet_count": self.packet_count,
            "byte_count": self.byte_count,
            "installed_at": self.installed_at,
        }


@dataclass
class PacketResult:
    """Outcome of injecting a packet into the switch runtime."""

    matched: bool
    rule_id: str | None = None
    rule: Rule | None = None
    priority: int | None = None
    actions: tuple[str, ...] = ()
    forwarded_ports: list[int] = field(default_factory=list)
    queued_ids: list[int] = field(default_factory=list)
    dropped: bool = False
    table_miss: bool = False


class OpenFlowSwitch:
    """Pure-Python OpenFlow 1.3 Switch with priority-ordered flow tables."""

    def __init__(self, dpid: int | str = 1):
        self.dpid = dpid
        # Flow tables indexed by table_id (default table 0)
        self.tables: dict[int, list[FlowEntry]] = {0: []}
        self._next_rule_id = 1

    def install_flow(self, rule_input: Rule | dict, table_id: int = 0) -> FlowEntry:
        """Install a flow rule into the specified table.

        Follows OpenFlow 1.3 OFPFC_ADD semantics:
        - If an entry with identical match and priority exists, update its actions.
        - Otherwise, insert new entry and keep table sorted by priority descending.
        """
        if isinstance(rule_input, dict):
            rule = rule_from_dict(rule_input)
        else:
            rule = rule_input

        prio = rule.priority if rule.priority is not None else 100
        tbl_id = rule.table_id if rule.table_id is not None else table_id

        if tbl_id not in self.tables:
            self.tables[tbl_id] = []

        table = self.tables[tbl_id]

        # Check for existing entry with identical match and priority
        for entry in table:
            if entry.priority == prio and entry.rule.match == rule.match:
                entry.rule = rule
                return entry

        rule_id = f"flow-{self.dpid}-{tbl_id}-{self._next_rule_id}"
        self._next_rule_id += 1

        entry = FlowEntry(
            rule_id=rule_id,
            rule=rule,
            priority=prio,
            table_id=tbl_id,
        )

        table.append(entry)
        # Keep sorted by priority descending
        table.sort(key=lambda e: e.priority, reverse=True)
        return entry

    def delete_flow(self, rule_id: str, table_id: int = 0) -> bool:
        """Remove a flow entry by rule_id."""
        if table_id not in self.tables:
            return False
        initial_len = len(self.tables[table_id])
        self.tables[table_id] = [e for e in self.tables[table_id] if e.rule_id != rule_id]
        return len(self.tables[table_id]) < initial_len

    def clear_table(self, table_id: int = 0) -> None:
        """Remove all flows in the table."""
        self.tables[table_id] = []

    def dump_flows(self, table_id: int = 0) -> list[dict[str, Any]]:
        """Read back active flow table entries (controller dump-flows)."""
        entries = self.tables.get(table_id, [])
        return [e.to_dict() for e in entries]

    def get_flow_entries(self, table_id: int = 0) -> list[FlowEntry]:
        """Return raw FlowEntry objects in table order."""
        return list(self.tables.get(table_id, []))

    def process_packet(
        self,
        packet_headers: dict[str, Any],
        packet_size: int = 64,
        table_id: int = 0,
    ) -> PacketResult:
        """Evaluate packet headers against table flows in priority order.

        Updates matching flow statistics and returns PacketResult.
        """
        entries = self.tables.get(table_id, [])

        for entry in entries:
            if self._matches(entry.rule, packet_headers):
                # Match found! Update counters
                entry.packet_count += 1
                entry.byte_count += packet_size

                # Process actions
                forwarded_ports: list[int] = []
                queued_ids: list[int] = []
                dropped = False

                for action in entry.rule.actions:
                    act_upper = action.upper()
                    if act_upper == "DROP":
                        dropped = True
                    elif act_upper.startswith("OUTPUT:"):
                        try:
                            port = int(act_upper.split(":")[1])
                            forwarded_ports.append(port)
                        except ValueError:
                            pass
                    elif act_upper.startswith("QUEUE:"):
                        try:
                            qid = int(act_upper.split(":")[1])
                            queued_ids.append(qid)
                        except ValueError:
                            pass

                # If no actions or dropped
                if not entry.rule.actions or not forwarded_ports and not queued_ids:
                    dropped = True

                return PacketResult(
                    matched=True,
                    rule_id=entry.rule_id,
                    rule=entry.rule,
                    priority=entry.priority,
                    actions=entry.rule.actions,
                    forwarded_ports=forwarded_ports,
                    queued_ids=queued_ids,
                    dropped=dropped,
                    table_miss=False,
                )

        # Table-miss: OpenFlow 1.3 default drop behavior
        return PacketResult(
            matched=False,
            dropped=True,
            table_miss=True,
        )

    def _matches(self, rule: Rule, headers: dict[str, Any]) -> bool:
        """Check if all match fields in rule match the packet headers."""
        for field_name, match_field in rule.match.items():
            if field_name not in headers:
                # Rule requires a field that packet does not have
                return False

            pkt_val = headers[field_name]
            rule_val = match_field.value

            if isinstance(rule_val, ipaddress.IPv4Network):
                try:
                    pkt_ip = (
                        pkt_val
                        if isinstance(pkt_val, ipaddress.IPv4Address)
                        else ipaddress.IPv4Address(str(pkt_val).strip())
                    )
                    if pkt_ip not in rule_val:
                        return False
                except ValueError:
                    return False
            elif isinstance(rule_val, tuple) and len(rule_val) == 2:
                # Port or value range (lo, hi)
                try:
                    v = int(pkt_val)
                    if not (rule_val[0] <= v <= rule_val[1]):
                        return False
                except (ValueError, TypeError):
                    return False
            elif isinstance(rule_val, int):
                try:
                    if int(pkt_val) != rule_val:
                        return False
                except (ValueError, TypeError):
                    return False
            else:
                # String comparison (case-insensitive for MAC)
                if str(pkt_val).lower().strip() != str(rule_val).lower().strip():
                    return False

        return True
