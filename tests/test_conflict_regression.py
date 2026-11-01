"""Frozen benchmark accounting, without historical scientific score floors."""
from collections import Counter
import pytest
from conflict.parse_rule import analyze_rules
from dataset import CONTROLLERS, FLOW_CONFLICT_INPUTS, flow_conflict_context, load_flow_conflict


@pytest.mark.parametrize("controller", CONTROLLERS)
def test_every_frozen_pair_has_an_explicit_outcome(controller):
    df = load_flow_conflict(controller)
    counts = Counter()
    for idx, row in df.iterrows():
        context = flow_conflict_context(controller, df.attrs["source_sha256"], int(idx))
        result = analyze_rules(row["rule1"], row["rule2"], controller, context=context)
        counts[result.outcome] += 1
        assert result.outcome in {"analyzed", "malformed", "unsupported", "invalid_semantics", "unknown_context"}
        if result.outcome == "analyzed":
            assert isinstance(result.interaction, bool)
            assert result.relation is not None
            assert result.explanation is not None
        else:
            assert result.interaction is None
            assert result.reasons
        for source, parsed in zip((row["rule1"], row["rule2"]), result.parses):
            assert parsed.raw == source
            if parsed.rule:
                assert parsed.rule.raw == source
    assert sum(counts.values()) == FLOW_CONFLICT_INPUTS[controller][1]
    assert counts["analyzed"] > 0
