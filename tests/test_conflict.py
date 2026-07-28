"""Synthetic unit tests for the symbolic conflict detector.

Hand-builds Rule objects directly (bypassing parse_rule.py, whose input
format is unknown until the real IBNBench data is downloaded and inspected)
so detector.py's logic can be validated in isolation.
"""

from conflict.detector import detect_conflict
from conflict.rule import MatchField, Rule, _normalize_match_value


def _rule(priority, match, actions, raw="test"):
    return Rule(
        raw=raw,
        priority=priority,
        match={
            name: MatchField(name=name, value=_normalize_match_value(name, value))
            for name, value in match.items()
        },
        actions=tuple(a.upper() for a in actions),
    )


def test_no_conflict_disjoint_match():
    r1 = _rule(100, {"tcp_dst": 80}, ["DROP"])
    r2 = _rule(100, {"tcp_dst": 443}, ["OUTPUT:2"])
    assert detect_conflict(r1, r2) == (False, None)


def test_shadowing():
    # Broad, high-priority rule with DROP shadows a narrower, lower-priority
    # rule that would otherwise forward the same (subset) traffic.
    broad = _rule(200, {"ipv4_dst": "10.0.0.0/24"}, ["DROP"])
    narrow = _rule(100, {"ipv4_dst": "10.0.0.3/32"}, ["OUTPUT:2"])
    assert detect_conflict(broad, narrow) == (True, "Shadowing")
    # Order-independent: same pair, arguments swapped.
    assert detect_conflict(narrow, broad) == (True, "Shadowing")


def test_redundancy():
    broad = _rule(200, {"ipv4_dst": "10.0.0.0/24"}, ["OUTPUT:2"])
    narrow = _rule(100, {"ipv4_dst": "10.0.0.3/32"}, ["OUTPUT:2"])
    assert detect_conflict(broad, narrow) == (True, "Redundancy")


def test_generalization():
    # Narrower rule evaluated first (higher priority); general rule differs
    # in action but never gets to override the specific case.
    narrow = _rule(200, {"ipv4_dst": "10.0.0.3/32"}, ["OUTPUT:2"])
    broad = _rule(100, {"ipv4_dst": "10.0.0.0/24"}, ["DROP"])
    assert detect_conflict(narrow, broad) == (True, "Generalization")


def test_correlation():
    # Overlap on exactly one field (tcp_dst range); ipv4_dst is identical on
    # both so it contributes "equal", not subset/superset/overlap. Neither
    # rule's overall match space contains the other's.
    r1 = _rule(100, {"tcp_dst": (0, 1023), "ipv4_dst": "10.0.0.5/32"}, ["DROP"])
    r2 = _rule(100, {"tcp_dst": (512, 2047), "ipv4_dst": "10.0.0.5/32"}, ["OUTPUT:2"])
    assert detect_conflict(r1, r2) == (True, "Correlation")


def test_imbrication():
    # Calibrated against every real rel=="overlap" FlowConflict pair (see
    # detector.py's _L2_ADDRESS_FIELDS docstring and project.md's Known
    # Limitations for the full evidence): the field exclusive to one side of
    # an overlapping pair is an L2 address field (eth_src/eth_dst) in every
    # ground-truth Imbrication row but never in a ground-truth Correlation
    # row. Here ipv4_dst is exclusive to r1 and eth_src is exclusive to r2,
    # with eth_type shared -- this mirrors real Ryu row 4/9/14/24/29 and
    # Floodlight row 24/27.
    r1 = _rule(100, {"eth_type": 2048, "ipv4_dst": "10.0.0.4/32"}, ["OUTPUT:1"])
    r2 = _rule(100, {"eth_type": 2048, "eth_src": "00:11:22:33:44:55"}, ["DROP"])
    assert detect_conflict(r1, r2) == (True, "Imbrication")
    assert detect_conflict(r2, r1) == (True, "Imbrication")


def test_correlation_no_l2_field_stays_correlation():
    # Same overlap shape as test_imbrication, but the field exclusive to r2
    # is in_port (a topology field) rather than an L2 address field -- this
    # mirrors every real ground-truth Correlation row in the overlap branch
    # (e.g. Ryu row 2/7/12/17/22/27, Floodlight row 19/20/22/23) and must NOT
    # be classified as Imbrication.
    r1 = _rule(100, {"eth_type": 2048, "ipv4_dst": "10.0.0.4/32"}, ["OUTPUT:1"])
    r2 = _rule(100, {"eth_type": 2048, "in_port": 3}, ["DROP"])
    assert detect_conflict(r1, r2) == (True, "Correlation")


def test_imbrication_generalization_shadowing_ambiguous_ceiling():
    # Documents a confirmed dataset-labeling ceiling (see project.md Known
    # Limitations): among real FlowConflict pairs where one rule's match
    # space is a strict subset of the other's, actions differ, and the
    # narrower/specific rule has the higher priority -- precisely the
    # Al-Shaer & Hamed "Generalization" pattern -- IBNBench's ground truth
    # assigns THREE different labels to formally identical structures:
    # Generalization (e.g. ONOS rows 66-70, ODL row 51), Imbrication (e.g.
    # ONOS rows 11/17/30/36/52, ODL rows 13/56), and even Shadowing (ONOS
    # row 1, ODL row 3), despite the specific rule always firing first. No
    # symbolic signal in the rule content (fields, priorities, actions)
    # separates these cases -- see project.md for the full row-by-row
    # evidence. This test pins the detector's current, taxonomy-consistent
    # behavior (Generalization) on such a pair, as a visible marker that the
    # ground truth may equally call this "Imbrication" or "Shadowing"
    # depending on which real row it resembles.
    specific = _rule(199, {"eth_type": 2048, "ipv4_dst": "10.0.0.4/32", "ip_proto": 6}, ["OUTPUT:2"])
    general = _rule(102, {"eth_type": 2048, "ipv4_dst": "10.0.0.4/32"}, ["OUTPUT:1"])
    assert detect_conflict(specific, general) == (True, "Generalization")
