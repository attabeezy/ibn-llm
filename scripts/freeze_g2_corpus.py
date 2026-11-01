"""Author the research-v1 corpus from the written specification, never detector output.

Not part of normal validation: changing these frozen bytes requires documented review.
This script imports only the standard library and does not read benchmark labels.
"""
from __future__ import annotations
import hashlib
import ipaddress
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "tests/fixtures/research_v1"
CONTROLLERS = ("Ryu", "ONOS", "ODL", "Floodlight")
FAMILIES = ("match_relations", "wildcard_cidr", "prerequisites", "actions",
            "priority", "context", "invalid_domains", "unsupported")


def rule(match=None, actions=None, **kw):
    return {**dict(dpid=1, table_id=0, priority=10, match=match or {},
                   actions=["DROP"] if actions is None else actions), **kw}


def normalized(match):
    """Fixture authoring only: spell out the specification's prerequisite closure."""
    result = dict(match)
    for name, value in match.items():
        if name in ("ipv4_src", "ipv4_dst"):
            result[name] = str(ipaddress.IPv4Network(value, strict=False))
        elif name in ("eth_src", "eth_dst"):
            result[name] = value.lower()
        elif isinstance(value, str):
            result[name] = int(value, 16 if value.lower().startswith("0x") else 10)
    if any(n.startswith(("ipv4_", "tcp_", "udp_")) or n in ("ip_proto", "icmpv4_type") for n in match):
        result.setdefault("eth_type", 2048)
    for prefix, proto in (("tcp_", 6), ("udp_", 17), ("icmpv4_", 1)):
        if any(n.startswith(prefix) for n in match):
            result.setdefault("ip_proto", proto)
    return result


def expected(relation="equal", action_equal=True, priority="equal", explanation="redundancy",
             interaction=True, context="same_known", outcome="analyzed"):
    return dict(outcome=outcome, context=context, relation=relation, action_equal=action_equal,
                priority=priority, interaction=interaction, explanation=explanation)


def vectors():
    cases = []
    def add(family, description, a, b, want, tags=()):
        count = sum(c["family"] == family for c in cases) + 1
        cases.append(dict(id=f"vector:{family}:{count:02}", family=family,
                          description=description, tags=list(tags), first=a, second=b, expected=want))
    def reject(family, description, bad, status):
        add(family, description, bad, rule(), dict(outcome=status,
            parse_statuses=[status, "accepted"], interaction=None))
    f = "match_relations"
    add(f, "Equal exact ingress", rule({"in_port": 1}), rule({"in_port": 1}), expected())
    add(f, "Disjoint ingress", rule({"in_port": 1}), rule({"in_port": 2}), expected("disjoint", explanation="disjoint", interaction=False))
    add(f, "Ingress subset wildcard", rule({"in_port": 1}), rule(), expected("subset"))
    add(f, "Wildcard superset ingress", rule(), rule({"in_port": 1}), expected("superset"))
    add(f, "Cross-dimensional overlap same action", rule({"in_port": 1}), rule({"eth_src": "00:00:00:00:00:01"}), expected("overlap", explanation="partial_overlap_same_action", interaction=False))
    add(f, "One disjoint dimension dominates", rule({"in_port": 1, "tcp_dst": 80}), rule({"in_port": 2}), expected("disjoint", explanation="disjoint", interaction=False))
    add(f, "MAC case normalization", rule({"eth_dst": "AA:BB:CC:DD:EE:FF"}), rule({"eth_dst": "aa:bb:cc:dd:ee:ff"}), expected())
    add(f, "Cross-dimensional overlap different actions", rule({"in_port": 1}, ["OUTPUT:1"], priority=20), rule({"eth_dst": "00:00:00:00:00:01"}), expected("overlap", False, "first_higher", "partial_overlap_different_actions"))
    f = "wildcard_cidr"
    add(f, "IPv4 /0 is IPv4 wildcard", rule({"ipv4_dst": "123.45.67.89/0"}), rule({"eth_type": 2048}), expected())
    add(f, "IPv4 /0 is narrower than Ethernet wildcard", rule({"ipv4_dst": "0.0.0.0/0"}), rule(), expected("subset"))
    add(f, "Host spelling equals /32", rule({"ipv4_dst": "10.0.0.1"}), rule({"ipv4_dst": "10.0.0.1/32"}), expected())
    add(f, "Host bits cleared", rule({"ipv4_src": "10.0.0.129/24"}), rule({"ipv4_src": "10.0.0.0/24"}), expected())
    add(f, "Nested prefix", rule({"ipv4_dst": "10.0.0.0/25"}), rule({"ipv4_dst": "10.0.0.0/24"}), expected("subset"))
    add(f, "Adjacent prefixes disjoint", rule({"ipv4_dst": "10.0.0.0/25"}), rule({"ipv4_dst": "10.0.0.128/25"}), expected("disjoint", explanation="disjoint", interaction=False))
    add(f, "Crossed source/destination containment", rule({"ipv4_src": "10.0.0.1", "ipv4_dst": "10.0.0.0/24"}), rule({"ipv4_src": "10.0.0.0/24", "ipv4_dst": "10.0.0.1"}), expected("overlap", explanation="partial_overlap_same_action", interaction=False))
    add(f, "IPv4 /0 excludes ARP", rule({"ipv4_src": "0.0.0.0/0"}), rule({"eth_type": 2054}), expected("disjoint", explanation="disjoint", interaction=False))
    f = "prerequisites"
    for field, value, proto in (("tcp_dst", 80, 6), ("udp_src", 53, 17), ("icmpv4_type", 8, 1)):
        add(f, f"{field} implies headers", rule({field: value}), rule({field: value, "eth_type": 2048, "ip_proto": proto}), expected(), ("recorded_prerequisites",))
        cases[-1]["first_assumptions"] = ["prerequisite:eth_type=2048", f"prerequisite:ip_proto={proto}"]
    add(f, "IPv4 implies EtherType", rule({"ipv4_src": "10.0.0.1"}), rule({"ipv4_src": "10.0.0.1/32", "eth_type": 2048}), expected())
    add(f, "TCP and UDP disjoint", rule({"tcp_dst": 80}), rule({"udp_dst": 80}), expected("disjoint", explanation="disjoint", interaction=False))
    reject(f, "TCP conflicts with UDP protocol", rule({"tcp_dst": 80, "ip_proto": 17}), "invalid_semantics")
    reject(f, "IPv4 conflicts with ARP EtherType", rule({"ipv4_dst": "10.0.0.1", "eth_type": 2054}), "invalid_semantics")
    reject(f, "Transport fields conflict", rule({"tcp_src": 0, "udp_dst": 0}), "invalid_semantics")
    f = "actions"
    add(f, "Empty actions equal explicit DROP", rule(actions=[]), rule(), expected())
    add(f, "Output scalar/hex normalization", rule(actions=[{"type": "OUTPUT", "port": "0x2"}]), rule(actions=["OUTPUT:2"]), expected())
    add(f, "Queue/output normalization", rule(actions=[{"type": "SET_QUEUE", "queue_id": "0xffffffff"}, {"type": "OUTPUT", "port": 65535}]), rule(actions=["QUEUE:4294967295", "OUTPUT:65535"]), expected())
    add(f, "Queue selection changes effective action", rule(actions=["QUEUE:0", "OUTPUT:1"]), rule(actions=["OUTPUT:1"]), expected(action_equal=False, explanation="ambiguous_precedence"))
    for description, actions in (("Queue only", ["QUEUE:0"]), ("Output before queue", ["OUTPUT:1", "QUEUE:0"]), ("Repeated output", ["OUTPUT:1", "OUTPUT:2"]), ("Mixed DROP/output", ["DROP", "OUTPUT:1"])):
        reject(f, description, rule(actions=actions), "unsupported")
    f = "priority"
    narrow, broad = {"ipv4_dst": "10.0.0.1"}, {"ipv4_dst": "10.0.0.0/24"}
    add(f, "Equal matches first higher shadow", rule(actions=["OUTPUT:1"], priority=20), rule(), expected(action_equal=False, priority="first_higher", explanation="complete_shadowing"))
    add(f, "Equal matches second higher shadow", rule(), rule(actions=["OUTPUT:1"], priority=20), expected(action_equal=False, priority="second_higher", explanation="complete_shadowing"))
    add(f, "Specific higher exception", rule(narrow, ["OUTPUT:1"], priority=20), rule(broad), expected("subset", False, "first_higher", "higher_priority_exception"))
    add(f, "Broader higher shadow", rule(broad, ["OUTPUT:1"], priority=20), rule(narrow), expected("superset", False, "first_higher", "complete_shadowing"))
    add(f, "Tie on equal spaces", rule(actions=["OUTPUT:1"]), rule(), expected(action_equal=False, explanation="ambiguous_precedence"))
    add(f, "Tie on nested spaces", rule(narrow, ["OUTPUT:1"]), rule(broad), expected("subset", False, explanation="ambiguous_precedence"))
    add(f, "Tie on overlapping spaces", rule({"in_port": 1}, ["OUTPUT:1"]), rule({"tcp_dst": 80}), expected("overlap", False, explanation="ambiguous_precedence"))
    add(f, "Equal actions remain redundant at priority bounds", rule(priority=65535), rule(priority=0), expected(priority="first_higher"))
    f = "context"
    add(f, "Equivalent normalized switch identities", rule(dpid="of:0000000000000001"), rule(dpid="00:00:00:00:00:00:00:01"), expected())
    add(f, "Separate switches", rule(dpid=1), rule(dpid=2), expected(context="separate", explanation="separate_processing_contexts", interaction=False))
    add(f, "Separate tables", rule(table_id=0), rule(table_id=254), expected(context="separate", explanation="separate_processing_contexts", interaction=False))
    unknown = expected(context="unknown", outcome="unknown_context", explanation=None, interaction=None)
    add(f, "One unknown switch", rule(dpid=None), rule(), unknown)
    add(f, "Both unknown switches", rule(dpid=None), rule(dpid=None), unknown)
    add(f, "Separate tables with unknown switches", rule(dpid=None), rule(dpid=None, table_id=1), expected(context="separate", explanation="separate_processing_contexts", interaction=False))
    add(f, "Omitted table/priority defaults", {"dpid": 1, "match": {}, "actions": []}, rule(priority=0), expected())
    cases[-1]["first_assumptions"] = ["default:table_id=0", "default:priority=0"]
    add(f, "Opaque switch identities case sensitive", rule(dpid="switch:A"), rule(dpid="switch:a"), expected(context="separate", explanation="separate_processing_contexts", interaction=False))
    f = "invalid_domains"
    for description, bad in (("Ingress zero", rule({"in_port": 0})), ("EtherType overflow", rule({"eth_type": 65536})), ("Protocol overflow", rule({"ip_proto": 256})), ("Transport negative", rule({"tcp_dst": -1})), ("ICMP boolean", rule({"icmpv4_type": True})), ("Queue overflow", rule(actions=["QUEUE:4294967296", "OUTPUT:1"])), ("Priority overflow", rule(priority=65536)), ("Table reserved", rule(table_id=255))):
        reject(f, description, bad, "invalid_semantics")
    f = "unsupported"
    for description, bad in (("IPv6 field", rule({"ipv6_dst": "::1"})), ("VLAN", rule({"vlan_vid": 1})), ("MPLS", rule({"mpls_label": 1})), ("Tunnel", rule({"tunnel_id": 1})), ("Numeric range", rule({"tcp_dst": [1, 2]})), ("MAC mask", rule({"eth_src": "00:00:00:00:00:01/ff:ff:ff:ff:ff:ff"})), ("Dotted netmask", rule({"ipv4_dst": "10.0.0.1/255.255.255.0"})), ("Packet transformation", rule(actions=["SET_FIELD:abc"]))):
        reject(f, description, bad, "unsupported")
    assert len(cases) == 64
    return cases


FIELDS = {
    "in_port": ("0xffff", "IN_PORT", "port"), "eth_src": ("AA:BB:CC:DD:EE:FF", "ETH_SRC", "mac"),
    "eth_dst": ("00:00:00:00:00:01", "ETH_DST", "mac"), "eth_type": ("0x800", "ETH_TYPE", "ethType"),
    "ipv4_src": ("10.0.0.129/24", "IPV4_SRC", "ip"), "ipv4_dst": ("10.0.0.1", "IPV4_DST", "ip"),
    "ip_proto": ("0x6", "IP_PROTO", "protocol"), "tcp_src": ("0", "TCP_SRC", "tcpPort"),
    "tcp_dst": ("65535", "TCP_DST", "tcpPort"), "udp_src": ("53", "UDP_SRC", "udpPort"),
    "udp_dst": ("80", "UDP_DST", "udpPort"), "icmpv4_type": ("8", "ICMPV4_TYPE", "icmpType"),
}
ODL_NAMES = dict(in_port="in-port", ipv4_src="ipv4-source", ipv4_dst="ipv4-destination",
                 tcp_src="tcp-source-port", tcp_dst="tcp-destination-port", udp_src="udp-source-port", udp_dst="udp-destination-port")


def native(controller, match=None, actions=None, defaults=False):
    match, actions = match or {}, ["DROP"] if actions is None else actions
    if controller == "Ryu":
        payload = {"dpid": "0x1", "match": match, "actions": [] if actions == ["DROP"] else [
            {"type": "SET_QUEUE" if a.startswith("QUEUE:") else "OUTPUT", "queue_id" if a.startswith("QUEUE:") else "port": a.split(":")[1]} for a in actions]}
    elif controller == "ONOS":
        payload = {"deviceId": "of:0000000000000001", "selector": {"criteria": [
            {"type": FIELDS[n][1], FIELDS[n][2]: v} for n, v in match.items()]},
            "treatment": {"instructions": [] if actions == ["DROP"] else [
                {"type": "QUEUE" if a.startswith("QUEUE:") else "OUTPUT", "queueId" if a.startswith("QUEUE:") else "port": a.split(":")[1]} for a in actions]}}
    elif controller == "ODL":
        m = {}
        for name, value in match.items():
            if name in ODL_NAMES:
                m[ODL_NAMES[name]] = value
            elif name in ("eth_type", "eth_src", "eth_dst"):
                key, leaf = {"eth_type": ("ethernet-type", "type"), "eth_src": ("ethernet-source", "address"), "eth_dst": ("ethernet-destination", "address")}[name]
                m.setdefault("ethernet-match", {})[key] = {leaf: value}
            elif name == "ip_proto":
                m["ip-match"] = {"ip-protocol": value}
            else:
                m["icmpv4-match"] = {"icmpv4-type": value}
        acts = [] if actions == ["DROP"] else [
            {"order": i, "set-queue-action" if a.startswith("QUEUE:") else "output-action": {
                "queue-id" if a.startswith("QUEUE:") else "output-node-connector": a.split(":")[1]}} for i, a in enumerate(actions)]
        payload = {"match": m, "instructions": {"instruction": [{"order": 0, "apply-actions": {"action": acts}}]}}
    else:
        payload = {"switch": "00:00:00:00:00:00:00:01", "name": "g2_fixture", **match,
                   "actions": "" if actions == ["DROP"] else ",".join(("set_queue=" if a.startswith("QUEUE:") else "output=") + a.split(":")[1] for a in actions)}
    if not defaults:
        payload[{"Ryu": "table_id", "ONOS": "tableId", "ODL": "table_id", "Floodlight": "table"}[controller]] = "0xfe"
        payload["priority"] = "0xffff"
    return payload


def equivalents():
    cases = []
    specifications = [(name, {name: value[0]}, (["DROP"], ["OUTPUT:65535"], ["QUEUE:4294967295", "OUTPUT:2"])[i % 3], False)
                      for i, (name, value) in enumerate(FIELDS.items())]
    specifications += [("wildcard_defaults", {}, ["DROP"], True),
                       ("cidr_zero", {"ipv4_dst": "123.45.67.89/0", "in_port": "1"}, ["OUTPUT:1"], False),
                       ("explicit_prerequisites", {"eth_type": "0x800", "ip_proto": "17", "udp_src": "0", "udp_dst": "65535"}, ["QUEUE:0", "OUTPUT:65535"], False),
                       ("combined_tcp", {"in_port": "1", "eth_src": "AA:BB:CC:DD:EE:FF", "ipv4_src": "10.0.0.1", "tcp_dst": "80"}, ["QUEUE:3", "OUTPUT:2"], False)]
    for name, match, actions, defaults in specifications:
        encodings = []
        for controller in CONTROLLERS:
            payload = native(controller, match, actions, defaults)
            assumptions = []
            closed = normalized(match)
            assumptions += [f"prerequisite:{n}={v}" for n, v in closed.items() if n not in match]
            if defaults:
                assumptions += ["default:table_id=0", "default:priority=0"]
                if controller == "Ryu":
                    del payload["actions"]
                    assumptions += ["normalization:Ryu:omitted_actions=DROP"]
                elif controller == "ONOS":
                    del payload["selector"]
                    del payload["treatment"]
                    assumptions += ["normalization:ONOS:omitted_treatment=DROP"]
                elif controller == "Floodlight":
                    del payload["actions"]
                    assumptions += ["normalization:Floodlight:omitted_actions=DROP"]
            if controller == "ONOS":
                assumptions += ["profile:isPermanent=true (omitted)"]
            if controller == "Floodlight":
                assumptions += ["profile:active=true (omitted)"]
            if controller == "ODL":
                assumptions += ["context:G2 explicit fixture switch"]
                if name == "combined_tcp":
                    payload["instructions"]["instruction"][0]["apply-actions"]["action"].reverse()
                if name == "cidr_zero":
                    payload = {"flow-node-inventory:flow": [payload]}
            if controller == "ONOS" and name == "cidr_zero":
                payload = {"flows": [payload]}
            raw = repr(payload) if controller == "ONOS" and name == "combined_tcp" else json.dumps(payload)
            encodings.append(dict(id=f"encoding:{name}:{controller}", controller=controller, raw=raw,
                context={"switch": 1, "reason": "G2 explicit fixture switch"} if controller == "ODL" else None,
                expected_assumptions=sorted(assumptions)))
        cases.append(dict(id=f"equivalent:{name}", tags=list(match) + ["defaults" if defaults else "explicit_context"],
            expected=rule(normalized(match), actions, table_id=0 if defaults else 254, priority=0 if defaults else 65535), encodings=encodings))
    return cases


def rejections():
    cases = []
    for controller in CONTROLLERS:
        def add(name, status, payload, tag):
            raw = payload if isinstance(payload, str) else json.dumps(payload)
            cases.append(dict(id=f"rejection:{controller}:{name}", controller=controller,
                              raw=raw, expected_status=status, tags=[tag]))
        def changed(**kw):
            return {**native(controller), **kw}
        add("syntax", "malformed", "{broken", "syntax")
        add("duplicate_key", "malformed", '{"actions": [], "actions": []}', "duplicate_key")
        container = {"Ryu": {"actions": None}, "ONOS": {"treatment": {}}, "ODL": {"instructions": {}}, "Floodlight": {"actions": None}}[controller]
        add("container", "malformed", changed(**container), "incomplete_container")
        if controller in ("ONOS", "ODL"):
            key = "flows" if controller == "ONOS" else "flow-node-inventory:flow"
            payload = {key: [native(controller), native(controller)]}
        else:
            payload = [native(controller), native(controller)]
        add("multiple_entries", "malformed", payload, "multiple_entry_wrapper")
        table = {"Ryu": "table_id", "ONOS": "tableId", "ODL": "table_id", "Floodlight": "table"}[controller]
        add("table_bound", "invalid_semantics", changed(**{table: 255}), "invalid_bounds")
        add("priority_bound", "invalid_semantics", changed(priority=65536), "invalid_bounds")
        add("transport_bound", "invalid_semantics", native(controller, {"tcp_dst": "65536"}), "invalid_bounds")
        add("prerequisite", "invalid_semantics", native(controller, {"tcp_dst": "80", "ip_proto": "17"}), "contradictory_prerequisites")
        add("unknown_top", "unsupported", changed(experimenter={"hidden": 1}), "unknown_field")
        match_payload = native(controller)
        if controller == "Ryu": match_payload["match"]["ipv6_dst"] = "::1"
        elif controller == "ONOS": match_payload["selector"]["criteria"] = [{"type": "IPV6_DST", "ip": "::1/128"}]
        elif controller == "ODL": match_payload["match"]["ipv6-destination"] = "::1/128"
        else: match_payload["ipv6_dst"] = "::1"
        add("unknown_match", "unsupported", match_payload, "unsupported_match")
        action_payload = native(controller)
        if controller == "Ryu": action_payload["actions"] = [{"type": "GROUP", "group_id": 1}]
        elif controller == "ONOS": action_payload["treatment"]["instructions"] = [{"type": "GROUP", "groupId": 1}]
        elif controller == "ODL": action_payload["instructions"]["instruction"][0] = {"order": 0, "goto-table": {"table_id": 1}}
        else: action_payload["actions"] = "group=1"
        add("unknown_action", "unsupported", action_payload, "unsupported_action_or_instruction")
        nested = native(controller, actions=["OUTPUT:1"])
        if controller == "Ryu": nested["actions"][0]["unknown"] = 1
        elif controller == "ONOS": nested["treatment"]["instructions"][0]["unknown"] = 1
        elif controller == "ODL": nested["instructions"]["instruction"][0]["apply-actions"]["action"][0]["output-action"]["unknown"] = 1
        else: nested["actions"] = "set_field=abc"
        add("nested_semantics", "unsupported", nested, "nested_semantics")
        flag = {"Ryu": {"flags": 1}, "ONOS": {"isPermanent": False}, "ODL": {"hard-timeout": 1}, "Floodlight": {"active": False}}[controller]
        add("behavior_flag", "unsupported", changed(**flag), "behavior_flag")
        add("mask", "unsupported", native(controller, {"ipv4_dst": "10.0.0.1/255.255.255.0"}), "mask")
        add("queue_only", "unsupported", native(controller, actions=["QUEUE:1"]), "action_program")
        add("output_before_queue", "unsupported", native(controller, actions=["OUTPUT:1", "QUEUE:1"]), "action_order")
    return cases


def reference_rules():
    templates = [{}, {"in_port": 1}, {"in_port": 2}, {"in_port": 3}]
    templates += [{"ipv4_dst": x} for x in ("0.0.0.0/0", "10.0.0.0/29", "10.0.0.0/30", "10.0.0.0/31", "10.0.0.2/31", "10.0.0.0/32", "10.0.0.1/32", "192.0.2.1/32")]
    templates += [{"ip_proto": x} for x in (1, 6, 17, 253)]
    templates += [{"tcp_dst": 0}, {"tcp_dst": 80}, {"udp_dst": 0}, {"udp_dst": 80}]
    templates += [{"in_port": 1, "ipv4_dst": "10.0.0.0/30"}, {"in_port": 2, "ipv4_dst": "10.0.0.0/31"},
                  {"in_port": 1, "tcp_dst": 80}, {"in_port": 2, "tcp_dst": 80},
                  {"in_port": 1, "udp_dst": 80}, {"in_port": 2, "udp_dst": 80},
                  {"ipv4_dst": "10.0.0.0/30", "tcp_dst": 80}, {"ipv4_dst": "10.0.0.0/31", "tcp_dst": 443},
                  {"ipv4_dst": "10.0.0.2/31", "udp_dst": 80}, {"ipv4_dst": "10.0.0.0/32", "udp_dst": 65535},
                  {"in_port": 3, "ip_proto": 1}, {"in_port": 3, "ipv4_dst": "192.0.2.1/32", "ip_proto": 253}]
    assert len(templates) == 32
    behaviors = ((["DROP"], 0), (["OUTPUT:1"], 10), (["OUTPUT:2"], 10), (["QUEUE:0", "OUTPUT:1"], 20))
    return [dict(id=f"reference:{i:02}:{j}", rule=rule(normalized(match), actions, priority=priority))
            for i, match in enumerate(templates) for j, (actions, priority) in enumerate(behaviors)]


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    documents = {"vectors.json": vectors(), "equivalents.json": equivalents(),
                 "rejections.json": rejections(), "reference_rules.json": reference_rules(),
                 "universe.json": dict(ingress=[1, 2, 3], ipv4_destinations=[f"10.0.0.{i}" for i in range(5)] + ["192.0.2.1"],
                    protocols=[1, 6, 17, 253], destination_ports=[0, 80, 443, 65535], non_ipv4_eth_type=2054,
                    fixed=dict(eth_src="00:00:00:00:00:01", eth_dst="00:00:00:00:00:02", ipv4_src="192.0.2.10", source_port=12345, icmpv4_type=8))}
    hashes = {}
    for name, value in documents.items():
        data = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()
        (DEST / name).write_bytes(data)
        hashes[name] = hashlib.sha256(data).hexdigest()
    manifest = dict(version="research_v1.g2.1", specification="docs/formal_specification.md v2.0.0",
        expectation_policy="Authored from written definitions; never copied from production output or benchmark annotations.",
        families=list(FAMILIES), counts=dict(vectors=64, equivalent_rules=16, encodings=64, rejections=64, reference_rules=128, reference_pairs=16384),
        files=hashes, mapping_sources=dict(Ryu="https://ryu.readthedocs.io/en/latest/app/ofctl_rest.html",
            ONOS="https://github.com/opennetworkinglab/onos/blob/master/core/common/src/main/java/org/onosproject/codec/impl/EncodeCriterionCodecHelper.java",
            ODL="https://docs.opendaylight.org/projects/openflowplugin/en/latest/users/flow-examples.html",
            Floodlight="https://floodlight.atlassian.net/wiki/spaces/floodlightcontroller/pages/1343518/static%2B"),
        mapping_contract="docs/formal_specification.md section 4: includes action/schema sources and documented defaults")
    (DEST / "manifest.json").write_bytes((json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())


if __name__ == "__main__":
    main()
