"""Formal semantics unit tests verifying mathematical properties defined in docs/formal_specification.md.
"""

import ipaddress
import pytest

from conflict.detector import (
    CONFLICT_TYPES,
    detect_conflict,
    match_space_relation,
    priority_order,
    same_action,
)
from conflict.rule import (
    ContractViolationError,
    MatchField,
    Rule,
    _normalize_match_value,
    rule_from_dict,
)


def make_rule(
    priority=100,
    match=None,
    actions=("OUTPUT:1",),
    dpid=1,
    table_id=0,
    raw="test_rule",
):
    match_dict = {}
    if match:
        for k, v in match.items():
            match_dict[k] = MatchField(name=k, value=_normalize_match_value(k, v))
    return Rule(
        raw=raw,
        dpid=dpid,
        table_id=table_id,
        priority=priority,
        match=match_dict,
        actions=tuple(actions),
    )


class TestDenotationalRelations:
    """Verifies match_space_relation conforms to the formal definitions."""

    def test_disjoint_ip_spaces(self):
        r1 = make_rule(match={"ipv4_dst": "192.168.1.0/24"})
        r2 = make_rule(match={"ipv4_dst": "192.168.2.0/24"})
        assert match_space_relation(r1, r2) == "disjoint"

    def test_strict_subset_cidr(self):
        r1 = make_rule(match={"ipv4_dst": "10.0.0.1/32"})
        r2 = make_rule(match={"ipv4_dst": "10.0.0.0/24"})
        assert match_space_relation(r1, r2) == "subset"
        assert match_space_relation(r2, r1) == "superset"

    def test_identical_match_equality(self):
        r1 = make_rule(match={"ipv4_dst": "10.0.0.1/32", "tcp_dst": 80})
        r2 = make_rule(match={"ipv4_dst": "10.0.0.1/32", "tcp_dst": 80})
        assert match_space_relation(r1, r2) == "equal"

    def test_wildcard_omission_is_superset(self):
        # r1 omits tcp_dst (wildcard: matches all), r2 constrains tcp_dst
        r1 = make_rule(match={"ipv4_dst": "10.0.0.0/24"})
        r2 = make_rule(match={"ipv4_dst": "10.0.0.0/24", "tcp_dst": 80})
        assert match_space_relation(r1, r2) == "superset"
        assert match_space_relation(r2, r1) == "subset"

    def test_partial_range_overlap(self):
        r1 = make_rule(match={"tcp_dst": (1, 100)})
        r2 = make_rule(match={"tcp_dst": (50, 150)})
        assert match_space_relation(r1, r2) == "overlap"

    def test_cross_dimensional_overlap(self):
        # r1 narrower on IP, r2 narrower on port -> overlap
        r1 = make_rule(match={"ipv4_dst": "10.0.0.1/32"})
        r2 = make_rule(match={"tcp_dst": 80})
        assert match_space_relation(r1, r2) == "overlap"


class TestActionEquivalence:
    """Verifies action equivalence multiset semantics A1 ≡_A A2."""

    def test_multiset_ordering_invariance(self):
        r1 = make_rule(actions=["OUTPUT:1", "QUEUE:2"])
        r2 = make_rule(actions=["QUEUE:2", "OUTPUT:1"])
        assert same_action(r1, r2) is True

    def test_different_actions(self):
        r1 = make_rule(actions=["OUTPUT:1"])
        r2 = make_rule(actions=["OUTPUT:2"])
        assert same_action(r1, r2) is False

    def test_drop_action_difference(self):
        r1 = make_rule(actions=["DROP"])
        r2 = make_rule(actions=["OUTPUT:1"])
        assert same_action(r1, r2) is False


class TestConflictPredicates:
    """Verifies all five formal conflict predicates."""

    def test_shadowing_predicate(self):
        # Lower priority rule whose match space is covered by a higher priority rule with different action
        higher_general = make_rule(priority=200, match={"ipv4_dst": "10.0.0.0/24"}, actions=["DROP"])
        lower_specific = make_rule(priority=100, match={"ipv4_dst": "10.0.0.1/32"}, actions=["OUTPUT:1"])
        
        is_conf, c_type = detect_conflict(higher_general, lower_specific)
        assert is_conf is True
        assert c_type == "Shadowing"

        # Order independent
        is_conf2, c_type2 = detect_conflict(lower_specific, higher_general)
        assert is_conf2 is True
        assert c_type2 == "Shadowing"

    def test_redundancy_predicate(self):
        # Same actions with subset/superset or equal match
        r1 = make_rule(priority=200, match={"ipv4_dst": "10.0.0.0/24"}, actions=["OUTPUT:1"])
        r2 = make_rule(priority=100, match={"ipv4_dst": "10.0.0.1/32"}, actions=["OUTPUT:1"])
        
        is_conf, c_type = detect_conflict(r1, r2)
        assert is_conf is True
        assert c_type == "Redundancy"

    def test_generalization_predicate(self):
        # Higher priority specific rule carves an exception from general rule with different action
        higher_specific = make_rule(priority=200, match={"ipv4_dst": "10.0.0.1/32"}, actions=["OUTPUT:2"])
        lower_general = make_rule(priority=100, match={"ipv4_dst": "10.0.0.0/24"}, actions=["OUTPUT:1"])
        
        is_conf, c_type = detect_conflict(higher_specific, lower_general)
        assert is_conf is True
        assert c_type == "Generalization"

    def test_correlation_predicate_l3_l4(self):
        # Overlapping match on L3/L4 with different actions
        r1 = make_rule(priority=100, match={"tcp_dst": (1, 100)}, actions=["OUTPUT:1"])
        r2 = make_rule(priority=100, match={"tcp_dst": (50, 150)}, actions=["OUTPUT:2"])
        
        is_conf, c_type = detect_conflict(r1, r2)
        assert is_conf is True
        assert c_type == "Correlation"

    def test_imbrication_predicate_l2_boundary(self):
        # Overlapping match involving an exclusive L2 address constraint
        r1 = make_rule(priority=100, match={"eth_type": 2048, "ipv4_dst": "10.0.0.1/32"}, actions=["OUTPUT:1"])
        r2 = make_rule(priority=100, match={"eth_type": 2048, "eth_src": "aa:bb:cc:dd:ee:ff"}, actions=["DROP"])
        
        is_conf, c_type = detect_conflict(r1, r2)
        assert is_conf is True
        assert c_type == "Imbrication"


class TestPipelineAndDatapathAssumptions:
    """Verifies isolation across datapaths and flow tables."""

    def test_different_dpid_no_conflict(self):
        r1 = make_rule(dpid=1, match={"ipv4_dst": "10.0.0.1/32"}, actions=["OUTPUT:1"])
        r2 = make_rule(dpid=2, match={"ipv4_dst": "10.0.0.1/32"}, actions=["DROP"])
        assert detect_conflict(r1, r2) == (False, None)

    def test_different_table_id_no_conflict(self):
        r1 = make_rule(table_id=0, match={"ipv4_dst": "10.0.0.1/32"}, actions=["OUTPUT:1"])
        r2 = make_rule(table_id=1, match={"ipv4_dst": "10.0.0.1/32"}, actions=["DROP"])
        assert detect_conflict(r1, r2) == (False, None)

    def test_tie_breaking_incumbent_precedence(self):
        r1 = make_rule(priority=100)
        r2 = make_rule(priority=100)
        high, low = priority_order(r1, r2)
        assert high is r1
        assert low is r2
