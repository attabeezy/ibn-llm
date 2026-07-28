"""Regression test guarding the project's headline result: binary
conflict/no-conflict detection F1 of the symbolic detector
(src/conflict/detector.py) against the real IBNBench FlowConflict ground
truth, aggregated across all four controllers.

This is a *result* regression test, not a unit test of detector internals:
it runs the exact same pipeline as `src/evaluate_conflict.py` (load ground
truth -> parse_rule both sides -> detect_conflict -> compare predicted vs.
expected `conflicting` boolean) and asserts the resulting F1 hasn't dropped
below a threshold set with slack below the current confirmed value, so a
future refactor of detect_conflict() that silently regresses accuracy fails
loudly here instead of only showing up next time someone happens to rerun
evaluate_conflict.py by hand.

Current confirmed baseline (re-verified against data/ibnbench/ and
project.md's "Evaluation Results Tables" section as of this test's
creation):

    Controller   Precision  Recall  F1
    Ryu          1.000      1.000   1.000
    ONOS         1.000      0.963   0.981
    ODL          1.000      0.944   0.971
    Floodlight   1.000      0.900   0.947
    Aggregate    1.000      0.952   0.976   (100 TP, 0 FP, 125 TN, 5 FN; 230/234 scored)

The real IBNBench data lives in data/ibnbench/, which is gitignored and may
or may not be present on disk. Per-controller tests are skipped (not
failed) when the relevant file is absent, matching the convention already
established in tests/test_dataset.py.
"""

import pytest

from conflict.detector import detect_conflict
from conflict.parse_rule import UnparseableRuleError, parse_rule
from dataset import CONTROLLERS, DATA_DIR, load_flow_conflict

# Slack below the current confirmed per-controller F1 values above, wide
# enough to tolerate legitimate dataset-quality variance across future
# IBNBench updates but tight enough to catch a real detector regression.
PER_CONTROLLER_F1_THRESHOLD = {
    "Ryu": 0.95,
    "ONOS": 0.93,
    "ODL": 0.92,
    "Floodlight": 0.90,
}

# Current aggregate F1 is 0.976; 0.95 leaves comfortable slack.
AGGREGATE_F1_THRESHOLD = 0.95


def _flowconflict_path(controller: str):
    for ext in ("csv", "xlsx"):
        p = DATA_DIR / f"FlowConflict-{controller}.{ext}"
        if p.exists():
            return p
    return None


def _skip_reason(stem: str) -> str:
    return (
        f"{stem} not present under {DATA_DIR} (dataset is gitignored; "
        "clone IBNBench to run this test meaningfully)"
    )


def _score_controller(controller: str) -> dict:
    """Run the same evaluation pipeline as src/evaluate_conflict.py::evaluate
    for a single controller and return confusion counts + precision/recall/F1.
    """
    df = load_flow_conflict(controller)

    tp = fp = tn = fn = 0
    unparseable = 0

    for _, row in df.iterrows():
        try:
            r1, _ = parse_rule(row["rule1"], controller=controller, llm_fallback=False)
            r2, _ = parse_rule(row["rule2"], controller=controller, llm_fallback=False)
        except UnparseableRuleError:
            unparseable += 1
            continue

        pred_conflict, _pred_type = detect_conflict(r1, r2)
        exp_conflict = row["conflicting"]

        if pred_conflict and exp_conflict:
            tp += 1
        elif pred_conflict and not exp_conflict:
            fp += 1
        elif not pred_conflict and not exp_conflict:
            tn += 1
        else:
            fn += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0

    return {
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "unparseable": unparseable,
        "n": len(df),
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }


@pytest.mark.parametrize("controller", CONTROLLERS)
def test_per_controller_f1_no_regression(controller):
    if _flowconflict_path(controller) is None:
        pytest.skip(_skip_reason(f"FlowConflict-{controller}"))

    result = _score_controller(controller)
    scored = result["tp"] + result["fp"] + result["tn"] + result["fn"]
    assert scored > 0, f"no pairs scored for {controller} (all unparseable?)"

    threshold = PER_CONTROLLER_F1_THRESHOLD[controller]
    assert result["f1"] >= threshold, (
        f"{controller}: binary conflict-detection F1 dropped to {result['f1']:.3f} "
        f"(threshold {threshold}); TP={result['tp']} FP={result['fp']} "
        f"TN={result['tn']} FN={result['fn']} scored={scored}/{result['n']}. "
        "This likely indicates a regression in src/conflict/detector.py "
        "(or its parse_rule/dataset dependencies), not benign dataset drift."
    )
    # Zero false positives is part of the documented headline result
    # (the detector never flags a non-conflicting pair as a conflict).
    assert result["fp"] == 0, (
        f"{controller}: detector produced {result['fp']} false positive(s); "
        "the documented baseline has zero FPs on every controller."
    )


def test_aggregate_f1_no_regression():
    if all(_flowconflict_path(c) is None for c in CONTROLLERS):
        pytest.skip(_skip_reason("FlowConflict-* (any controller)"))

    tp = fp = tn = fn = 0
    for controller in CONTROLLERS:
        if _flowconflict_path(controller) is None:
            continue
        result = _score_controller(controller)
        tp += result["tp"]
        fp += result["fp"]
        tn += result["tn"]
        fn += result["fn"]

    scored = tp + fp + tn + fn
    assert scored > 0, "no pairs scored across any controller (all unparseable or missing?)"

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0

    assert f1 >= AGGREGATE_F1_THRESHOLD, (
        f"Aggregate binary conflict-detection F1 dropped to {f1:.3f} "
        f"(threshold {AGGREGATE_F1_THRESHOLD}, current confirmed baseline 0.976); "
        f"TP={tp} FP={fp} TN={tn} FN={fn} scored={scored}. "
        "This is the project's headline result -- investigate "
        "src/conflict/detector.py for a regression before shipping."
    )
    assert fp == 0, (
        f"Aggregate detector produced {fp} false positive(s); the documented "
        "baseline has zero FPs across all 234 pairs."
    )
