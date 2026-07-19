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
    # Overlap across 2+ independent range fields simultaneously, differing
    # actions. Provisional heuristic -- see TODO(imbrication-calibration) in
    # detector.py. (CIDR-aligned IP blocks can only be equal/subset/disjoint,
    # never partially overlapping, so both fields here use port ranges.)
    r1 = _rule(100, {"tcp_dst": (0, 1023), "tcp_src": (0, 1023)}, ["DROP"])
    r2 = _rule(100, {"tcp_dst": (512, 2047), "tcp_src": (512, 2047)}, ["OUTPUT:2"])
    assert detect_conflict(r1, r2) == (True, "Imbrication")
