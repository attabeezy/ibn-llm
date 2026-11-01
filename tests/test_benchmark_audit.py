"""Historical audit helper checks; release accounting lives in conflict regressions.

Exact historical anomaly counts and detector-derived perfect-score assertions
are deliberately not research-v1 acceptance criteria.
"""
import pytest
from audit_dataset import compute_metrics, run_full_audit, wilson_score_interval
from dataset import CONTROLLERS, load_flow_conflict
from evaluate_conflict import evaluate


def test_wilson_interval():
    assert wilson_score_interval(0, 0) == (0.0, 0.0)
    lo, hi = wilson_score_interval(100, 100)
    assert lo > 0.95 and hi == pytest.approx(1.0)
    lo, hi = wilson_score_interval(50, 100)
    assert 0.39 < lo < 0.41 and 0.59 < hi < 0.61


def test_historical_audit_retains_source_row_identity_and_labels():
    rows = run_full_audit()
    assert len(rows) == 234
    assert len({(r.controller, r.row_idx) for r in rows}) == 234
    for controller in CONTROLLERS:
        df = load_flow_conflict(controller)
        selected = [r for r in rows if r.controller == controller]
        assert len(selected) == len(df)
        for r in selected:
            assert r.benchmark_conflicting == df.iloc[r.row_idx]["conflicting"]
            assert r.benchmark_type == df.iloc[r.row_idx]["conflict_type"]
    metrics = compute_metrics(rows, target="raw")
    assert metrics["tp"] + metrics["fp"] + metrics["tn"] + metrics["fn"] == sum(r.anomaly_category != "CAT_A_SYNTAX_ERROR" for r in rows)


@pytest.mark.parametrize("mode", ["raw", "unambiguous", "adjudicated"])
def test_compatibility_evaluation_accounting(mode):
    result = evaluate("Ryu", mode=mode, limit=20)
    assert result["scored"] == sum(result[k] for k in ("tp", "fp", "tn", "fn"))
    assert result["scored"] + result["unparseable_pairs"] + result["excluded_ambiguous"] == result["n"]
