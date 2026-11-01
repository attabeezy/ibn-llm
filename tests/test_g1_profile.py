"""Targeted G1 regressions; this is not the frozen G2 validation corpus."""
import json
from dataclasses import replace
import pytest
from conflict.detector import analyze_pair, detect_conflict, match_space_relation, priority_order
from conflict.parse_rule import (ContextAssumption, UnparseableRuleError, analyze_rules,
                                 parse_rule, parse_rule_result)
from conflict.rule import (ContractViolationError, FIELD_BOUNDS, MatchField, Rule,
                           UnknownContextError, UnsupportedFeatureError, rule_from_dict)
from dataset import FLOW_CONFLICT_INPUTS, flow_conflict_context


def canonical(match=None, actions=(), **kwargs):
    return rule_from_dict({"dpid": 1, "match": match or {}, "actions": list(actions), **kwargs})


@pytest.mark.parametrize("name,bounds", FIELD_BOUNDS.items())
def test_numeric_field_boundaries(name, bounds):
    lo, hi = bounds
    for value in (lo, hi, str(lo), hex(hi)):
        assert canonical({name: value}).match[name].value == int(str(value), 16 if str(value).startswith("0x") else 10)
    for value in (lo-1, hi+1, True, 1.5, None, "garbage", "-1", "1e2"):
        with pytest.raises(ContractViolationError):
            canonical({name: value})


@pytest.mark.parametrize("key,maximum", [("priority", 65535), ("table_id", 254)])
def test_rule_scalar_boundaries_and_defaults(key, maximum):
    assert getattr(canonical(**{key: hex(maximum)}), key) == maximum
    assert getattr(canonical(**{key: 0}), key) == 0
    for value in (-1, maximum+1, False, "bad", 0.5):
        with pytest.raises(ContractViolationError):
            canonical(**{key: value})
    assert f"default:{key}=0" in canonical().assumptions


@pytest.mark.parametrize("actions", [("OUTPUT:0",), ("OUTPUT:65536",), ("QUEUE:4294967296", "OUTPUT:1")])
def test_action_domain_boundaries(actions):
    with pytest.raises(ContractViolationError):
        canonical(actions=actions)


@pytest.mark.parametrize("actions", [("QUEUE:1",), ("OUTPUT:1", "QUEUE:2"),
    ("OUTPUT:1", "OUTPUT:2"), ("DROP", "OUTPUT:1"), ("QUEUE:1", "QUEUE:2", "OUTPUT:1"),
    ("GROUP:1",), ("SET_FIELD:1",)])
def test_unsupported_action_programs_reject_at_direct_boundary(actions):
    with pytest.raises(UnsupportedFeatureError):
        Rule("direct", dpid=1, actions=actions)


def test_empty_and_explicit_drop_are_equal_without_raw_text_dependency():
    empty = canonical()
    explicit = canonical(actions=("DROP",))
    assert empty.actions == explicit.actions == ("DROP",)
    assert analyze_pair(empty, explicit).explanation == "redundancy"
    queued = canonical(actions=({"type": "SET_QUEUE", "queue_id": "0xffffffff"}, {"type": "OUTPUT", "port": "0xffff"}))
    assert queued.actions == ("QUEUE:4294967295", "OUTPUT:65535")
    with pytest.raises(ContractViolationError):
        rule_from_dict({"match": {}})


@pytest.mark.parametrize("match,proto", [({"tcp_dst": 80}, 6), ({"udp_src": 0}, 17), ({"icmpv4_type": 8}, 1)])
def test_prerequisites_inserted_and_recorded(match, proto):
    rule = canonical(match)
    assert rule.match["eth_type"].value == 2048
    assert rule.match["ip_proto"].value == proto
    assert f"prerequisite:ip_proto={proto}" in rule.assumptions
    explicit = canonical({**match, "ip_proto": proto, "eth_type": 2048})
    assert match_space_relation(rule, explicit) == "equal"
    assert not any(a.startswith("prerequisite:") for a in explicit.assumptions)


@pytest.mark.parametrize("match", [{"tcp_dst": 80, "udp_dst": 80}, {"tcp_dst": 80, "ip_proto": 17},
    {"ipv4_src": "1.2.3.4", "eth_type": 2054}, {"icmpv4_type": 8, "ip_proto": 6},
    {"ip_proto": 6, "eth_type": 34525}])
def test_infeasible_prerequisites_reject(match):
    with pytest.raises(ContractViolationError):
        canonical(match)


def test_tcp_udp_and_nonipv4_spaces_are_disjoint():
    tcp, udp, arp = canonical({"tcp_dst": 80}), canonical({"udp_dst": 80}), canonical({"eth_type": 2054})
    assert match_space_relation(tcp, udp) == match_space_relation(tcp, arp) == "disjoint"


def test_cidr_zero_prefix_is_ipv4_universe_and_normalization_is_immutable():
    rule = canonical({"ipv4_dst": "123.45.67.89/0"})
    ipv4 = canonical({"eth_type": 2048})
    assert match_space_relation(rule, ipv4) == "equal"
    assert match_space_relation(rule, canonical()) == "subset"
    assert canonical({"ipv4_dst": "10.0.0.129/24"}).match["ipv4_dst"].value.compressed == "10.0.0.0/24"
    assert canonical({"eth_src": "AA:BB:CC:DD:EE:FF"}).match["eth_src"].value == "aa:bb:cc:dd:ee:ff"
    with pytest.raises(TypeError):
        rule.match["tcp_dst"] = MatchField("tcp_dst", 80)
    with pytest.raises(UnsupportedFeatureError):
        MatchField("ipv6_dst", "::1")
    with pytest.raises(UnsupportedFeatureError):
        MatchField("ipv4_dst", "10.0.0.1/255.255.255.0")


@pytest.mark.parametrize("relation,first_match,second_match", [
    ("equal", {"tcp_dst": 80}, {"tcp_dst": 80}),
    ("subset", {"ipv4_dst": "10.0.0.1"}, {"ipv4_dst": "10.0.0.0/24"}),
    ("overlap", {"tcp_dst": 80}, {"ipv4_dst": "10.0.0.1"}),
])
def test_equal_priority_overlap_never_assumes_incumbent(relation, first_match, second_match):
    r1 = canonical(first_match, ("OUTPUT:1",), priority=100)
    r2 = canonical(second_match, ("OUTPUT:2",), priority=100)
    for a, b in ((r1, r2), (r2, r1)):
        result = analyze_pair(a, b)
        assert result.explanation == "ambiguous_precedence" and result.interaction is True
        assert result.priority == "equal"
        assert priority_order(a, b) is None
    assert analyze_pair(r1, r2).relation == relation


def test_equal_match_unequal_priority_always_shadowing():
    high = canonical({"tcp_dst": 80}, ("DROP",), priority=200)
    low = canonical({"tcp_dst": 80}, ("OUTPUT:1",), priority=100)
    assert detect_conflict(high, low) == detect_conflict(low, high) == (True, "Shadowing")
    assert analyze_pair(high, low).priority == "first_higher"
    assert analyze_pair(low, high).priority == "second_higher"


def test_same_action_partial_overlap_is_not_redundancy():
    first = canonical({"tcp_dst": 80}, ("OUTPUT:1",))
    second = canonical({"ipv4_dst": "10.0.0.1"}, ("OUTPUT:1",))
    result = analyze_pair(first, second)
    assert result.relation == "overlap" and result.interaction is False
    assert result.explanation == "partial_overlap_same_action"


def test_unknown_and_distinct_context_are_explicit():
    unknown = replace(canonical(), dpid=None)
    result = analyze_pair(unknown, canonical())
    assert result.outcome == "unknown_context" and result.interaction is None
    with pytest.raises(UnknownContextError):
        detect_conflict(unknown, canonical())
    separate = analyze_pair(unknown, replace(unknown, table_id=1))
    assert separate.context == "separate" and separate.interaction is False
    for identity in ("of:0000000000000001", "00:00:00:00:00:00:00:01", "0x1", "openflow:1", "01"):
        assert analyze_pair(canonical(dpid=identity), canonical()).context == "same_known"
    assert analyze_pair(canonical(dpid="opaque:a"), canonical(dpid="opaque:b")).context == "separate"


def native(controller, match=None, actions=None, **extra):
    if controller == "Ryu":
        return {"dpid": 1, "match": match or {}, "actions": [] if actions is None else actions, **extra}
    if controller == "ONOS":
        return {"deviceId": "of:0000000000000001", "selector": {"criteria": match or []},
                "treatment": {"instructions": [] if actions is None else actions}, **extra}
    if controller == "ODL":
        return {"match": match or {}, "instructions": {"instruction": [] if actions is None else [{"order": 0, "apply-actions": {"action": actions}}]}, **extra}
    return {"switch": "00:00:00:00:00:00:00:01", "actions": "" if actions is None else actions, **(match or {}), **extra}


@pytest.mark.parametrize("controller", ["Ryu", "ONOS", "ODL", "Floodlight"])
def test_native_drop_raw_preservation_and_serialization(controller):
    raw = json.dumps(native(controller))
    parsed = parse_rule_result(raw, controller)
    assert parsed.status == "accepted"
    assert parsed.rule.raw == raw and parsed.rule.actions == ("DROP",)
    json.dumps(analyze_pair(parsed, parsed).to_dict())


@pytest.mark.parametrize("controller,key", [("Ryu", "actions"), ("Floodlight", "actions"), ("ODL", "instructions")])
def test_missing_action_container_is_not_drop(controller, key):
    rule = native(controller)
    del rule[key]
    if controller == "Ryu":
        del rule["dpid"]
    parsed = parse_rule_result(json.dumps(rule), controller)
    assert parsed.status == "malformed" and parsed.rule is None


@pytest.mark.parametrize("controller,payload", [("Ryu", {"dpid": 1}),
    ("Floodlight", {"switch": "00:00:00:00:00:00:00:01", "name": "drop_rule"})])
def test_complete_native_rules_have_documented_omitted_actions_default(controller, payload):
    parsed = parse_rule_result(json.dumps(payload), controller)
    assert parsed.status == "accepted" and parsed.rule.actions == ("DROP",)
    assert f"normalization:{controller}:omitted_actions=DROP" in parsed.rule.assumptions
    payload["actions"] = None
    assert parse_rule_result(json.dumps(payload), controller).status == "malformed"


def test_onos_omitted_treatment_uses_documented_builder_default():
    rule = native("ONOS")
    del rule["treatment"]
    parsed = parse_rule_result(json.dumps(rule), "ONOS")
    assert parsed.status == "accepted" and parsed.rule.actions == ("DROP",)
    assert "normalization:ONOS:omitted_treatment=DROP" in parsed.rule.assumptions
    rule["treatment"] = {}
    assert parse_rule_result(json.dumps(rule), "ONOS").status == "malformed"


@pytest.mark.parametrize("criterion,name,value", [
    ({"type": "ETH_SRC", "mac": "AA:BB:CC:DD:EE:FF"}, "eth_src", "aa:bb:cc:dd:ee:ff"),
    ({"type": "ETH_DST", "mac": "00:00:00:00:00:01"}, "eth_dst", "00:00:00:00:00:01"),
    ({"type": "ICMPV4_TYPE", "icmpType": 8}, "icmpv4_type", 8),
])
def test_onos_repaired_mappings_and_table(criterion, name, value):
    payload = native("ONOS", [criterion], tableId="0x7")
    for raw in (json.dumps(payload), repr(payload)):
        parsed = parse_rule_result(raw, "ONOS")
        assert parsed.status == "accepted" and parsed.rule.table_id == 7
        assert parsed.rule.match[name].value == value


def test_onos_json_boolean_null_and_literal_syntax():
    rule = native("ONOS", isPermanent=True, timeout=0, appId=None)
    assert parse_rule_result(json.dumps(rule), "ONOS").status == "accepted"
    assert parse_rule_result(repr(rule), "ONOS").status == "accepted"
    assert parse_rule_result("{'deviceId': __import__('os')}", "ONOS").status == "malformed"


def test_onos_aliases_recorded_and_conflicts_rejected():
    raw = native("ONOS", [{"type": "UDP_DST", "tcpPort": 80}])
    parsed = parse_rule_result(json.dumps(raw), "ONOS")
    assert parsed.rule.match["udp_dst"].value == 80
    assert any(a.startswith("compatibility:") for a in parsed.rule.assumptions)
    raw["selector"]["criteria"][0]["udpPort"] = 81
    assert parse_rule_result(json.dumps(raw), "ONOS").status == "invalid_semantics"


@pytest.mark.parametrize("controller,key", [("ONOS", "flows"), ("ODL", "flow-node-inventory:flow")])
def test_wrappers_exactly_one_entry(controller, key):
    entry = native(controller)
    assert parse_rule_result(json.dumps({key: [entry]}), controller).status == "accepted"
    for entries in ([], [entry, entry], {}, [None]):
        assert parse_rule_result(json.dumps({key: entries}), controller).status == "malformed"
    assert parse_rule_result(json.dumps({key: [entry], "extra": True}), controller).status == "unsupported"


@pytest.mark.parametrize("controller,extra", [
    ("Ryu", {"hard_timeout": 1}), ("Ryu", {"flags": 1}),
    ("ONOS", {"isPermanent": False}), ("ONOS", {"timeout": 1}),
    ("ODL", {"idle-timeout": 1}), ("Floodlight", {"active": False}),
    ("Floodlight", {"entry_type": "group"}), ("Floodlight", {"hard_timeout": 1}),
])
def test_behavior_flags_rejected(controller, extra):
    assert parse_rule_result(json.dumps(native(controller, **extra)), controller).status == "unsupported"


@pytest.mark.parametrize("controller,match,actions", [
    ("Ryu", {"vlan_vid": 1}, None), ("Ryu", None, [{"type": "GROUP", "group_id": 1}]),
    ("ONOS", [{"type": "ETH_SRC", "mac": "00:00:00:00:00:01", "macMask": "ff:ff:ff:ff:ff:ff"}], None),
    ("ONOS", None, [{"type": "OUTPUT", "port": 1, "unknown": 2}]),
    ("ODL", {"ethernet-match": {"ethernet-source": {"address": "00:00:00:00:00:01", "mask": "ff:ff:ff:ff:ff:ff"}}}, None),
    ("ODL", {"ip-match": {"ip-protocol": 6, "ip-dscp": 1}}, None),
    ("Floodlight", {"ipv6_dst": "::1"}, None), ("Floodlight", None, "set_field=abc"),
])
def test_unknown_nested_semantics_never_ignored(controller, match, actions):
    assert parse_rule_result(json.dumps(native(controller, match, actions)), controller).status == "unsupported"


def test_odl_icmp_queue_and_explicit_action_order():
    actions = [{"order": 5, "output-action": {"output-node-connector": "2"}},
               {"order": 2, "set-queue-action": {"queue-id": "0x3"}}]
    payload = native("ODL", {"icmpv4-match": {"icmpv4-type": 8}}, actions)
    parsed = parse_rule_result(json.dumps(payload), "ODL", context=ContextAssumption(1, "test switch"))
    assert parsed.status == "accepted"
    assert parsed.rule.actions == ("QUEUE:3", "OUTPUT:2")
    assert parsed.rule.match["icmpv4_type"].value == 8
    assert analyze_pair(parsed, parsed).context == "same_assumed"
    actions[1]["order"] = 5
    assert parse_rule_result(json.dumps(payload), "ODL").status == "invalid_semantics"
    del actions[1]["order"]
    assert parse_rule_result(json.dumps(payload), "ODL").status == "invalid_semantics"


def test_odl_unknown_instruction_cannot_turn_into_drop():
    payload = native("ODL")
    payload["instructions"]["instruction"] = [{"order": 0, "goto-table": {"table_id": 1}}]
    assert parse_rule_result(json.dumps(payload), "ODL").status == "unsupported"


def test_context_assumption_is_pair_local_hash_bound_and_not_overwrite():
    digest = FLOW_CONFLICT_INPUTS["ODL"][2]
    first = flow_conflict_context("ODL", digest, 0)
    second = flow_conflict_context("ODL", digest, 1)
    assert first.switch != second.switch
    with pytest.raises(ValueError):
        flow_conflict_context("ODL", "changed", 0)
    with pytest.raises(ValueError):
        flow_conflict_context("ODL", digest, 60)
    assert parse_rule_result(json.dumps(native("Ryu")), context=ContextAssumption(2, "conflicting supplied switch")).status == "invalid_semantics"


def test_rejection_keeps_both_sides_and_has_no_binary_prediction():
    result = analyze_rules('{"actions": [], "match": {"tcp_dst": 99999}}', '{"actions": [], "match": {"ipv6_dst": "::1"}}')
    assert result.outcome == "unsupported" and result.interaction is None
    assert [p.status for p in result.parses] == ["invalid_semantics", "unsupported"]
    assert len(result.reasons) == 2
    with pytest.raises(UnparseableRuleError) as info:
        parse_rule('{"actions": [], "match": {"tcp_dst": 99999}}')
    assert info.value.status == "invalid_semantics"
    assert isinstance(info.value.__cause__, ContractViolationError)


@pytest.mark.parametrize("raw,controller", [('{"actions": [], "actions": []}', "Ryu"),
    ("{'treatment': {}, 'treatment': {}}", "ONOS"), ('[]', "Ryu"), ('{"actions": null}', "Ryu")])
def test_malformed_payloads_are_structured(raw, controller):
    assert parse_rule_result(raw, controller).status == "malformed"


def test_legacy_permissive_rules_cannot_enter_release_checker():
    legacy, _ = parse_rule('{"actions": [], "match": {"ignored": 7}}', strict=False)
    with pytest.raises(ContractViolationError):
        analyze_pair(legacy, canonical())
    with pytest.raises(UnsupportedFeatureError):
        parse_rule('{}', llm_fallback=True)

_FIELD_ENCODINGS = {
    "in_port": ("1", {"type": "IN_PORT", "port": "1"}, {"in-port": "1"}),
    "eth_type": ("0x800", {"type": "ETH_TYPE", "ethType": "0x800"}, {"ethernet-match": {"ethernet-type": {"type": "0x800"}}}),
    "eth_src": ("AA:BB:CC:DD:EE:FF", {"type": "ETH_SRC", "mac": "AA:BB:CC:DD:EE:FF"}, {"ethernet-match": {"ethernet-source": {"address": "AA:BB:CC:DD:EE:FF"}}}),
    "eth_dst": ("00:00:00:00:00:01", {"type": "ETH_DST", "mac": "00:00:00:00:00:01"}, {"ethernet-match": {"ethernet-destination": {"address": "00:00:00:00:00:01"}}}),
    "ipv4_src": ("10.0.0.19/24", {"type": "IPV4_SRC", "ip": "10.0.0.19/24"}, {"ipv4-source": "10.0.0.19/24"}),
    "ipv4_dst": ("10.0.0.1", {"type": "IPV4_DST", "ip": "10.0.0.1"}, {"ipv4-destination": "10.0.0.1"}),
    "ip_proto": ("6", {"type": "IP_PROTO", "protocol": "6"}, {"ip-match": {"ip-protocol": "6"}}),
    "tcp_src": ("0", {"type": "TCP_SRC", "tcpPort": "0"}, {"tcp-source-port": "0"}),
    "tcp_dst": ("65535", {"type": "TCP_DST", "tcpPort": "65535"}, {"tcp-destination-port": "65535"}),
    "udp_src": ("53", {"type": "UDP_SRC", "udpPort": "53"}, {"udp-source-port": "53"}),
    "udp_dst": ("80", {"type": "UDP_DST", "udpPort": "80"}, {"udp-destination-port": "80"}),
    "icmpv4_type": ("8", {"type": "ICMPV4_TYPE", "icmpType": "8"}, {"icmpv4-match": {"icmpv4-type": "8"}}),
}


@pytest.mark.parametrize("name,encoding", _FIELD_ENCODINGS.items())
def test_every_advertised_match_mapping_has_same_canonical_meaning(name, encoding):
    value, onos, odl = encoding
    expected = canonical({name: value})
    inputs = {"Ryu": native("Ryu", {name: value}), "ONOS": native("ONOS", [onos]),
              "ODL": native("ODL", odl), "Floodlight": native("Floodlight", {name: value})}
    for controller, payload in inputs.items():
        parsed = parse_rule_result(json.dumps(payload), controller, context=ContextAssumption(1, "explicit fixture switch"))
        assert parsed.status == "accepted", parsed.reasons
        assert parsed.rule.match == expected.match
        assert parsed.rule.actions == expected.actions
        assert parsed.rule.dpid == expected.dpid


@pytest.mark.parametrize("program", ["drop", "output", "queue_output"])
def test_all_effective_actions_across_native_formats(program):
    ryu = [] if program == "drop" else [{"type": "OUTPUT", "port": "2"}]
    onos = [{"type": "NOACTION"}] if program == "drop" else [{"type": "OUTPUT", "port": "2"}]
    odl = [{"order": 0, "drop-action": {}}] if program == "drop" else [{"order": 1, "output-action": {"output-node-connector": "2"}}]
    floodlight = "" if program == "drop" else "output=2"
    expected = ("DROP",) if program == "drop" else ("OUTPUT:2",)
    if program == "queue_output":
        ryu.insert(0, {"type": "SET_QUEUE", "queue_id": 3})
        onos.insert(0, {"type": "QUEUE", "queueId": 3})
        odl.insert(0, {"order": 0, "set-queue-action": {"queue-id": 3}})
        floodlight = "set_queue=3,output=2"
        expected = ("QUEUE:3", "OUTPUT:2")
    for controller, actions in (("Ryu", ryu), ("ONOS", onos), ("ODL", odl), ("Floodlight", floodlight)):
        parsed = parse_rule_result(json.dumps(native(controller, actions=actions)), controller)
        assert parsed.status == "accepted", parsed.reasons
        assert parsed.rule.actions == expected


@pytest.mark.parametrize("controller,key", [("Ryu", "table_id"), ("ONOS", "tableId"), ("ODL", "table_id"), ("Floodlight", "table")])
def test_native_table_preservation_and_explicit_null_rejection(controller, key):
    raw = native(controller, **{key: "0xfe"})
    assert parse_rule_result(json.dumps(raw), controller).rule.table_id == 254
    raw[key] = None
    assert parse_rule_result(json.dumps(raw), controller).status == "invalid_semantics"


@pytest.mark.parametrize("controller", ["Ryu", "ONOS", "ODL", "Floodlight"])
def test_unknown_top_level_fields_reject(controller):
    assert parse_rule_result(json.dumps(native(controller, experimenter={"hidden": 1})), controller).status == "unsupported"


def test_imbrication_legacy_mapping_does_not_override_tie_explanation():
    first = canonical({"ipv4_dst": "10.0.0.1"}, ("DROP",), priority=100)
    second = canonical({"eth_src": "00:00:00:00:00:01", "eth_type": 2048}, ("OUTPUT:1",), priority=100)
    result = analyze_pair(first, second)
    assert result.explanation == "ambiguous_precedence"
    assert result.legacy_type == "Imbrication"
    assert analyze_pair(second, first).legacy_type == result.legacy_type


def test_legacy_wrapper_keeps_compatibility_exception_type():
    with pytest.raises(UnparseableRuleError) as info:
        parse_rule('{bad json', strict=False)
    assert info.value.__cause__ is not None
