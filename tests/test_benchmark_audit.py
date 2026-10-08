"""Unit and regression tests for the IBNBench formal dataset audit (src/audit_dataset.py).
"""

import pytest

from audit_dataset import (
    audit_row,
    compute_metrics,
    run_full_audit,
    wilson_score_interval,
)
from dataset import DATA_DIR, load_flow_conflict
from evaluate_conflict import evaluate


class TestWilsonScoreInterval:
    """Verifies binomial confidence interval math."""

    def test_zero_total_returns_zero(self):
        assert wilson_score_interval(0, 0) == (0.0, 0.0)

    def test_perfect_score_interval(self):
        lo, hi = wilson_score_interval(100, 100)
        assert lo > 0.95
        assert hi == pytest.approx(1.0)

    def test_fifty_percent_interval(self):
        lo, hi = wilson_score_interval(50, 100)
        assert 0.39 < lo < 0.41
        assert 0.59 < hi < 0.61


class TestAuditTaxonomyAgainstRealData:
    """Tests that the audit engine properly categorizes all benchmark rows."""

    @pytest.fixture(scope="class")
    @classmethod
    def full_audit(cls):
        return run_full_audit()

    def test_category_a_identifies_four_odl_syntax_errors(self, full_audit):
        cat_a = [r for r in full_audit if r.anomaly_category == "CAT_A_SYNTAX_ERROR"]
        assert len(cat_a) == 4
        assert all(r.controller == "ODL" for r in cat_a)
        assert {r.row_idx for r in cat_a} == {8, 38, 40, 49}

    def test_category_b_explains_all_five_false_negatives(self, full_audit):
        cat_b = [r for r in full_audit if r.anomaly_category == "CAT_B_DISJOINT_CONFLICT"]
        assert len(cat_b) == 5
        # 1 in ONOS, 1 in ODL, 3 in Floodlight
        onos_b = [r for r in cat_b if r.controller == "ONOS"]
        odl_b = [r for r in cat_b if r.controller == "ODL"]
        fl_b = [r for r in cat_b if r.controller == "Floodlight"]

        assert len(onos_b) == 1 and onos_b[0].row_idx == 13
        assert len(odl_b) == 1 and odl_b[0].row_idx == 16
        assert len(fl_b) == 3 and {r.row_idx for r in fl_b} == {25, 26, 29}

        # Each row must be physically disjoint
        for r in cat_b:
            assert r.match_space_relation == "disjoint"
            assert r.adjudicated_conflicting is False

    def test_category_c_identifies_undocumented_overlap_label(self, full_audit):
        cat_c = [r for r in full_audit if r.anomaly_category == "CAT_C_UNDOCUMENTED_LABEL"]
        assert len(cat_c) == 1
        assert cat_c[0].controller == "ODL"
        assert cat_c[0].row_idx == 55
        assert cat_c[0].benchmark_type == "Overlap"

    def test_category_d_identifies_subset_label_collisions(self, full_audit):
        cat_d = [r for r in full_audit if r.anomaly_category == "CAT_D_SUBSET_COLLISION"]
        assert len(cat_d) == 16
        onos_d = [r for r in cat_d if r.controller == "ONOS"]
        assert {r.row_idx for r in onos_d} == {1, 11, 17, 30, 36, 52, 72, 73}
        odl_d = [r for r in cat_d if r.controller == "ODL"]
        assert {r.row_idx for r in odl_d} == {3, 13, 53, 54, 56}
        fl_d = [r for r in cat_d if r.controller == "Floodlight"]
        assert {r.row_idx for r in fl_d} == {18, 21, 28}

    def test_category_e_identifies_equal_match_correlations(self, full_audit):
        cat_e = [r for r in full_audit if r.anomaly_category == "CAT_E_EQUAL_CORRELATION"]
        assert len(cat_e) == 10
        onos_e = [r for r in cat_e if r.controller == "ONOS"]
        assert {r.row_idx for r in onos_e} == {15, 19, 32, 40, 42, 49, 57}
        odl_e = [r for r in cat_e if r.controller == "ODL"]
        assert {r.row_idx for r in odl_e} == {26, 34, 37}

    def test_category_f_identifies_cross_layer_ambiguity(self, full_audit):
        cat_f = [r for r in full_audit if r.anomaly_category == "CAT_F_CROSS_LAYER_AMBIGUITY"]
        assert len(cat_f) == 1
        assert cat_f[0].controller == "Ryu"
        assert cat_f[0].row_idx == 19

    def test_unambiguous_subset_achieves_perfect_metrics(self, full_audit):
        unambiguous = [r for r in full_audit if r.anomaly_category == "WELL_FORMED"]
        metrics = compute_metrics(unambiguous, target="raw")
        assert metrics["precision"] == 1.0
        assert metrics["recall"] == 1.0
        assert metrics["f1"] == 1.0
        assert metrics["type_accuracy"] == 1.0


class TestEvaluationModes:
    """Verifies that evaluate_conflict runs properly in all three modes."""

    def test_evaluate_raw_mode_ryu(self):
        res = evaluate(controller="Ryu", mode="raw", limit=20)
        assert res["scored"] == 20
        assert res["precision"] == 1.0
        assert res["recall"] == 1.0
        assert res["f1"] == 1.0

    def test_evaluate_unambiguous_mode_ryu(self):
        res = evaluate(controller="Ryu", mode="unambiguous", limit=20)
        assert res["scored"] == 19  # row 19 is Category F, so excluded
        assert res["precision"] == 1.0
        assert res["recall"] == 1.0
        assert res["f1"] == 1.0

    def test_evaluate_adjudicated_mode_ryu(self):
        res = evaluate(controller="Ryu", mode="adjudicated", limit=20)
        assert res["scored"] == 20
        assert res["precision"] == 1.0
        assert res["recall"] == 1.0
        assert res["f1"] == 1.0
