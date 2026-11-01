"""Independent finite packet interpreter. No production-analysis imports.

Inputs are explicitly normalized, frozen JSON rules. Header presence is modeled
by missing dictionary keys; matching never synthesizes absent headers.
"""
from __future__ import annotations

from ipaddress import IPv4Address, IPv4Network
from itertools import product


def packets(universe: dict) -> list[dict]:
    result = []
    fixed = universe["fixed"]
    for ingress in universe["ingress"]:
        result.append({"in_port": ingress, "eth_type": universe["non_ipv4_eth_type"],
                       "eth_src": fixed["eth_src"], "eth_dst": fixed["eth_dst"]})
        for destination, protocol in product(universe["ipv4_destinations"], universe["protocols"]):
            base = {"in_port": ingress, "eth_type": 2048, "eth_src": fixed["eth_src"],
                    "eth_dst": fixed["eth_dst"], "ipv4_src": fixed["ipv4_src"],
                    "ipv4_dst": destination, "ip_proto": protocol}
            if protocol in (6, 17):
                prefix = "tcp" if protocol == 6 else "udp"
                for port in universe["destination_ports"]:
                    result.append({**base, f"{prefix}_src": fixed["source_port"], f"{prefix}_dst": port})
            elif protocol == 1:
                result.append({**base, "icmpv4_type": fixed["icmpv4_type"]})
            else:
                result.append(base)
    return result


def matching_packets(rule: dict, universe: list[dict]) -> frozenset[int]:
    networks = {name: IPv4Network(value) for name, value in rule["match"].items()
                if name in ("ipv4_src", "ipv4_dst")}
    def matches(packet):
        for name, value in rule["match"].items():
            if name not in packet:
                return False
            if name in networks:
                if IPv4Address(packet[name]) not in networks[name]:
                    return False
            elif packet[name] != value:
                return False
        return True
    return frozenset(i for i, packet in enumerate(universe) if matches(packet))


def compare(first: dict, second: dict, left: frozenset[int], right: frozenset[int]) -> dict:
    """Derive observable semantics by enumerated set algebra and the contract."""
    if not left or not right:
        raise ValueError("Every frozen reference rule must have a packet witness")
    if left.isdisjoint(right):
        relation = "disjoint"
    elif left == right:
        relation = "equal"
    elif left < right:
        relation = "subset"
    elif left > right:
        relation = "superset"
    else:
        relation = "overlap"
    equal_action = first["actions"] == second["actions"]
    priority = ("equal" if first["priority"] == second["priority"] else
                "first_higher" if first["priority"] > second["priority"] else "second_higher")
    result = dict(outcome="analyzed", context="same_known", relation=relation,
                  action_equal=equal_action, priority=priority)
    if first["table_id"] != second["table_id"] or (
        first["dpid"] is not None and second["dpid"] is not None and first["dpid"] != second["dpid"]
    ):
        return {**result, "context": "separate", "interaction": False,
                "explanation": "separate_processing_contexts"}
    if first["dpid"] is None or second["dpid"] is None:
        return {**result, "outcome": "unknown_context", "context": "unknown",
                "interaction": None, "explanation": None}
    if relation == "disjoint":
        interaction, explanation = False, "disjoint"
    elif equal_action:
        interaction = left <= right or right <= left
        explanation = "redundancy" if interaction else "partial_overlap_same_action"
    elif priority == "equal":
        interaction, explanation = True, "ambiguous_precedence"
    else:
        higher, lower = (left, right) if priority == "first_higher" else (right, left)
        interaction = True
        explanation = ("complete_shadowing" if lower <= higher else
                       "higher_priority_exception" if higher < lower else
                       "partial_overlap_different_actions")
    return {**result, "interaction": interaction, "explanation": explanation}
