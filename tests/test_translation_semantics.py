"""Unit tests for the translation semantic evaluation engine (src/parser/semantic_evaluator.py).
"""

from pathlib import Path
from unittest.mock import patch
import pytest

from parser.semantic_evaluator import (
    evaluate_translation_semantics,
    field_precision_recall,
    partition_rule,
)
from evaluate_intent2flow import evaluate


class TestFieldPartitioning:
    """Verifies that metadata fields are safely decoupled from safety-critical fields."""

    def test_ryu_partitioning(self):
        rule = {
            "dpid": 1,
            "table_id": 0,
            "priority": 100,
            "match": {"ipv4_dst": "10.0.0.1", "tcp_dst": 80},
            "actions": [{"type": "OUTPUT", "port": 2}],
        }
        safety, meta = partition_rule(rule, "Ryu")
        assert "priority" in meta
        assert "table_id" in meta
        assert "match" in safety
        assert "actions" in safety
        assert safety["match"] == {"ipv4_dst": "10.0.0.1", "tcp_dst": 80}

    def test_odl_partitioning_strips_flow_name(self):
        rule = {
            "flow-node-inventory:flow": [
                {
                    "id": "1",
                    "priority": 102,
                    "flow-name": "h1_ping",
                    "match": {"ipv4-destination": "10.0.0.1/32"},
                    "instructions": {},
                }
            ]
        }
        safety, meta = partition_rule(rule, "ODL")
        flow_meta = meta["flow-node-inventory:flow"][0]
        flow_safe = safety["flow-node-inventory:flow"][0]
        assert "flow-name" in flow_meta
        assert "id" in flow_meta
        assert "priority" in flow_meta
        assert "match" in flow_safe

    def test_floodlight_partitioning_strips_name_and_active(self):
        rule = {
            "switch": "00:00:00:00:00:00:00:01",
            "name": "intent_00",
            "active": "true",
            "priority": "100",
            "ipv4_dst": "10.0.0.1",
            "actions": "output=2",
        }
        safety, meta = partition_rule(rule, "Floodlight")
        assert "name" in meta
        assert "active" in meta
        assert "priority" in meta
        assert safety["ipv4_dst"] == "10.0.0.1"
        assert safety["actions"] == "output=2"


class TestFieldPrecisionRecall:
    """Verifies structured precision, recall, and F1 calculations."""

    def test_perfect_match(self):
        d1 = {"a": 1, "b": {"c": 2}}
        d2 = {"a": 1, "b": {"c": 2}}
        prec, rec, f1 = field_precision_recall(d1, d2)
        assert prec == 1.0 and rec == 1.0 and f1 == 1.0

    def test_partial_recall(self):
        # predicted missing field b
        pred = {"a": 1}
        exp = {"a": 1, "b": 2}
        prec, rec, f1 = field_precision_recall(pred, exp)
        assert prec == 1.0
        assert rec == 0.5
        assert f1 == pytest.approx(2 / 3)

    def test_extra_hallucinated_field(self):
        # predicted extra field c
        pred = {"a": 1, "c": 3}
        exp = {"a": 1}
        prec, rec, f1 = field_precision_recall(pred, exp)
        assert prec == 0.5
        assert rec == 1.0
        assert f1 == pytest.approx(2 / 3)


class TestSemanticEquivalenceEvaluation:
    """Verifies that denotational equivalence is recognized across syntactic differences."""

    def test_identical_rule_is_semantically_equivalent(self):
        r = {
            "dpid": 1,
            "table_id": 0,
            "priority": 100,
            "match": {"ipv4_dst": "10.0.0.1", "eth_type": 2048},
            "actions": [{"type": "OUTPUT", "port": 2}],
        }
        res = evaluate_translation_semantics(r, r, "Ryu")
        assert res.raw_exact_match is True
        assert res.semantic_equivalence is True
        assert res.safety_critical_match is True
        assert res.error_type == "NONE"

    def test_metadata_discrepancy_still_semantically_equivalent(self):
        # Expected has priority 102 (authoring constant), predicted has 100
        pred = {
            "dpid": 1,
            "table_id": 0,
            "priority": 100,
            "match": {"ipv4_dst": "10.0.0.1", "eth_type": 2048},
            "actions": [{"type": "OUTPUT", "port": 2}],
        }
        exp = {
            "dpid": 1,
            "table_id": 0,
            "priority": 102,
            "match": {"ipv4_dst": "10.0.0.1", "eth_type": 2048},
            "actions": [{"type": "OUTPUT", "port": 2}],
        }
        res = evaluate_translation_semantics(pred, exp, "Ryu")
        assert res.raw_exact_match is False
        assert res.semantic_equivalence is True
        assert res.safety_critical_match is True
        assert res.error_type == "METADATA_DISCREPANCY"

    def test_wrong_action_fails_semantic_equivalence(self):
        pred = {
            "dpid": 1,
            "table_id": 0,
            "priority": 100,
            "match": {"ipv4_dst": "10.0.0.1", "eth_type": 2048},
            "actions": [{"type": "OUTPUT", "port": 3}],
        }
        exp = {
            "dpid": 1,
            "table_id": 0,
            "priority": 100,
            "match": {"ipv4_dst": "10.0.0.1", "eth_type": 2048},
            "actions": [{"type": "OUTPUT", "port": 2}],
        }
        res = evaluate_translation_semantics(pred, exp, "Ryu")
        assert res.semantic_equivalence is False
        assert res.error_type == "ACTION_MISMATCH"

    def test_wrong_ip_fails_semantic_equivalence(self):
        pred = {
            "dpid": 1,
            "table_id": 0,
            "priority": 100,
            "match": {"ipv4_dst": "10.0.0.2", "eth_type": 2048},
            "actions": [{"type": "OUTPUT", "port": 2}],
        }
        exp = {
            "dpid": 1,
            "table_id": 0,
            "priority": 100,
            "match": {"ipv4_dst": "10.0.0.1", "eth_type": 2048},
            "actions": [{"type": "OUTPUT", "port": 2}],
        }
        res = evaluate_translation_semantics(pred, exp, "Ryu")
        assert res.semantic_equivalence is False
        assert res.error_type == "WRONG_MATCH_VALUE"


class TestEvaluatorCLIReplay:
    """Tests the evaluate function using cached/mocked predictions."""

    @patch("evaluate_intent2flow.translate_intent")
    def test_evaluate_cli_dry_run(self, mock_translate):
        mock_translate.return_value = {
            "dpid": 1,
            "table_id": 0,
            "priority": 100,
            "match": {"eth_type": 2048, "ipv4_dst": "10.0.0.1"},
            "actions": [{"type": "OUTPUT", "port": 3}],
        }
        res = evaluate(controller="Ryu", limit=3, live=True, save_trace=False)
        assert res["n"] == 3
        assert res["schema_valid"] == 1.0
        assert "Tier 1: Schema Validity Rate" not in res  # dictionary returns structured keys
        assert res["field_recall"] > 0.0
