"""Focused G3 measurement helpers: reconciliation, matrix, variants, not-estimable.

Does not run the full 5x100 timing loop.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from conflict.rule import MatchField, Rule, rule_from_dict

ROOT = Path(__file__).resolve().parents[1]


def _load_run_g3():
    path = ROOT / "scripts" / "run_g3.py"
    spec = importlib.util.spec_from_file_location("run_g3", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["run_g3"] = mod
    spec.loader.exec_module(mod)
    return mod


g3 = _load_run_g3()


def _record(**kwargs) -> g3.PairRecord:
    defaults = dict(
        controller="Ryu",
        source_sha256="abc",
        row_index=0,
        original_conflicting="Yes",
        original_type="Shadowing",
        conflicting=True,
        conflict_type="Shadowing",
        rule1='{"match":{}}',
        rule2='{"match":{}}',
        outcome="analyzed",
        relation="subset",
        action_equal=False,
        priority_dir="first_higher",
        explanation="Shadowing",
        legacy_type="Shadowing",
        interaction=True,
        parse_reasons="",
        assumptions="",
        anomaly_category="WELL_FORMED",
        anomaly_reason="ok",
    )
    defaults.update(kwargs)
    return g3.PairRecord(**defaults)


def test_omitted_prerequisites_skip_insertion():
    with_prereq = Rule(
        raw="t",
        dpid=1,
        match={"tcp_dst": MatchField("tcp_dst", 80)},
        actions=("OUTPUT:1",),
        complete_prerequisites=True,
    )
    assert "eth_type" in with_prereq.match
    assert "ip_proto" in with_prereq.match
    assert any(a.startswith("prerequisite:") for a in with_prereq.assumptions)

    omitted = Rule(
        raw="t",
        dpid=1,
        match={"tcp_dst": MatchField("tcp_dst", 80)},
        actions=("OUTPUT:1",),
        complete_prerequisites=False,
    )
    assert "eth_type" not in omitted.match
    assert "ip_proto" not in omitted.match
    assert not any(a.startswith("prerequisite:") for a in omitted.assumptions)


def test_rule_from_dict_omitted_prerequisites():
    rule = rule_from_dict(
        {
            "raw": "t",
            "dpid": 1,
            "priority": 10,
            "match": {"udp_dst": 53},
            "actions": ["OUTPUT:2"],
        },
        complete_prerequisites=False,
    )
    assert "eth_type" not in rule.match
    assert "ip_proto" not in rule.match


def test_not_estimable_when_no_positives():
    records = [
        _record(
            row_index=0,
            conflicting=False,
            conflict_type=None,
            original_conflicting="No",
            original_type=None,
            interaction=False,
            explanation="NoConflict",
            legacy_type=None,
            relation="disjoint",
            action_equal=True,
        )
    ]
    metrics = g3._compute_metrics(records)
    assert metrics["precision"] == g3.NOT_ESTIMABLE
    assert metrics["precision_ci_lo"] == g3.NOT_ESTIMABLE
    assert metrics["recall"] == g3.NOT_ESTIMABLE
    assert metrics["f1"] == g3.NOT_ESTIMABLE
    assert metrics["type_accuracy"] == g3.NOT_ESTIMABLE


def test_label_explanation_matrix_shape():
    records = [
        _record(row_index=0, conflict_type="Shadowing", explanation="Shadowing"),
        _record(row_index=1, conflict_type="Shadowing", explanation="Generalization"),
        _record(row_index=2, conflict_type="Correlation", explanation="Correlation"),
        _record(
            row_index=3,
            outcome="malformed",
            interaction=None,
            relation=None,
            explanation=None,
            legacy_type=None,
            anomaly_category="CAT_A_SYNTAX_ERROR",
        ),
    ]
    matrix = g3._build_label_explanation_matrix(records)
    assert matrix["n_analyzed"] == 3
    assert "Shadowing" in matrix["rows"]
    assert "Correlation" in matrix["rows"]
    assert "Shadowing" in matrix["columns"]
    assert sum(sum(row) for row in matrix["counts"]) == 3


def test_reconcile_counts_234_identity():
    records = []
    for i in range(234):
        controller = ["Ryu", "ONOS", "ODL", "Floodlight"][i % 4]
        records.append(_record(controller=controller, row_index=i))
    # Force controller totals: redistribute to match CONTROLLERS counts roughly for reconcile
    # reconcile only checks per-controller sum == 234 when using CONTROLLERS keys in metrics.
    metrics = {
        "aggregate": g3._compute_metrics(records),
        "Ryu": g3._compute_metrics([r for r in records if r.controller == "Ryu"]),
        "ONOS": g3._compute_metrics([r for r in records if r.controller == "ONOS"]),
        "ODL": g3._compute_metrics([r for r in records if r.controller == "ODL"]),
        "Floodlight": g3._compute_metrics([r for r in records if r.controller == "Floodlight"]),
    }
    assert g3.reconcile_counts(records, metrics) == []


def test_classify_anomaly_compares_five_way_type_and_records_explanation():
    cat, reason = g3._classify_anomaly(
        outcome="analyzed",
        bm_conf=True,
        bm_type="Imbrication",
        interaction=True,
        relation="overlap",
        action_equal=False,
        priority_dir="equal",
        explanation="ambiguous_precedence",
        legacy_type="Correlation",
    )
    assert cat == "CAT_F_CROSS_LAYER_AMBIGUITY"
    assert "Correlation" in reason
    assert "ambiguous_precedence" in reason

    ok, _ = g3._classify_anomaly(
        outcome="analyzed",
        bm_conf=True,
        bm_type="Correlation",
        interaction=True,
        relation="overlap",
        action_equal=False,
        priority_dir="equal",
        explanation="ambiguous_precedence",
        legacy_type="Correlation",
    )
    assert ok == "WELL_FORMED"


def test_model_compatible_subset_excludes_undocumented_without_agreement_filter():
    records = [
        _record(row_index=0, conflict_type="Shadowing"),
        _record(row_index=1, conflict_type="WeirdLabel", anomaly_category="CAT_C_UNDOCUMENTED_LABEL"),
        _record(
            row_index=2,
            outcome="unsupported",
            interaction=None,
            conflict_type="Shadowing",
            anomaly_category="CAT_A_SYNTAX_ERROR",
        ),
        _record(
            row_index=3,
            conflicting=False,
            conflict_type=None,
            original_conflicting="No",
            interaction=False,
            explanation="NoConflict",
            legacy_type=None,
        ),
    ]
    subset = g3._model_compatible_subset(records)
    indices = {r.row_index for r in subset}
    assert indices == {0, 3}


def test_author_derived_alternative_from_formal_evidence():
    r = _record(
        anomaly_category="CAT_D_SUBSET_COLLISION",
        conflict_type="Shadowing",
        relation="subset",
        priority_dir="first_higher",
        explanation="Generalization",
        legacy_type="Generalization",
    )
    alt = g3._author_derived_alternative(r)
    assert alt is not None
    assert alt["alternative_type"] == "Generalization"
    assert alt["exploratory"] is True


@pytest.mark.parametrize("successes,total", [(0, 0), (5, 0)])
def test_wilson_not_estimable_on_empty(successes, total):
    lo, hi = g3.wilson_score_interval(successes, total)
    assert lo == g3.NOT_ESTIMABLE
    assert hi == g3.NOT_ESTIMABLE
