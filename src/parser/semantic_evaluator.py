"""Semantic evaluation engine for intent-to-flow translation.

Implements the formal evaluation framework demanded by the CCNC 2027 technical review:
1. Partitions fields into Safety-Critical (packet match fields, actions) and
   Non-Derivable Metadata (arbitrary priority constants, synthetic flow names, active flags).
2. Computes Denotational Semantic Equivalence using the formal detector engine:
   ⟦r_pred⟧ = ⟦r_exp⟧ ∧ A_pred ≡_A A_exp.
3. Evaluates Field Precision, Recall, and F1 (replacing unilateral recall).
4. Classifies discrepancies into a structured Error Taxonomy.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal

from conflict.detector import match_space_relation, same_action
from conflict.parse_rule import parse_rule
from conflict.rule import Rule, rule_from_dict

TranslationErrorType = Literal[
    "NONE",
    "SCHEMA_ERROR",
    "MISSING_MATCH_FIELD",
    "WRONG_MATCH_VALUE",
    "ACTION_MISMATCH",
    "METADATA_DISCREPANCY",
]

# Controller-specific metadata fields not derivable from intent text
METADATA_FIELDS = {
    "Ryu": {"priority", "table_id"},
    "ONOS": {"priority", "timeout", "isPermanent"},
    "ODL": {"priority", "id", "flow-name", "table_id", "hard-timeout", "idle-timeout"},
    "Floodlight": {"priority", "name", "active"},
}


@dataclass
class SemanticEvaluationResult:
    schema_valid: bool
    raw_exact_match: bool
    safety_critical_match: bool
    semantic_equivalence: bool
    field_precision: float
    field_recall: float
    field_f1: float
    error_type: TranslationErrorType
    error_details: str


def _flatten_dict(v: Any, prefix: str = "") -> dict[str, Any]:
    """Flatten nested dicts and lists into dot-notated key-value mappings."""
    out: dict[str, Any] = {}
    if isinstance(v, dict):
        for k, sub in v.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            out.update(_flatten_dict(sub, key))
    elif isinstance(v, list):
        for i, item in enumerate(v):
            out.update(_flatten_dict(item, f"{prefix}[{i}]"))
    else:
        out[prefix] = v
    return out


def field_precision_recall(predicted: dict, expected: dict) -> tuple[float, float, float]:
    """Compute precision, recall, and F1 across flattened key-value pairs."""
    pred_flat = _flatten_dict(predicted)
    exp_flat = _flatten_dict(expected)

    if not exp_flat:
        return (1.0, 1.0, 1.0) if not pred_flat else (0.0, 1.0, 0.0)
    if not pred_flat:
        return (0.0, 0.0, 0.0)

    matches = sum(1 for k, v in pred_flat.items() if k in exp_flat and exp_flat[k] == v)
    prec = matches / len(pred_flat) if pred_flat else 0.0
    rec = matches / len(exp_flat) if exp_flat else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    return prec, rec, f1


def _to_canonical_rule(d: dict, controller: str) -> Rule | None:
    """Safely map any controller rule dict into a canonical Rule object."""
    try:
        raw_str = json.dumps(d)
        rule, _ = parse_rule(raw_str, controller=controller)
        return rule
    except Exception:
        # Fallback to direct dictionary adaptation
        try:
            return rule_from_dict(d, controller=controller)
        except Exception:
            return None


def partition_rule(rule_dict: dict, controller: str) -> tuple[dict, dict]:
    """Split rule dictionary into (safety_critical_dict, metadata_dict)."""
    meta_keys = METADATA_FIELDS.get(controller, set())

    # Deep copy / filtering
    safety: dict[str, Any] = {}
    metadata: dict[str, Any] = {}

    def filter_dict(d: dict, target_safety: dict, target_meta: dict) -> None:
        for k, v in d.items():
            if k in meta_keys:
                target_meta[k] = v
            elif isinstance(v, dict):
                s_sub: dict[str, Any] = {}
                m_sub: dict[str, Any] = {}
                filter_dict(v, s_sub, m_sub)
                if s_sub:
                    target_safety[k] = s_sub
                if m_sub:
                    target_meta[k] = m_sub
            elif isinstance(v, list) and v and isinstance(v[0], dict):
                s_list = []
                m_list = []
                for item in v:
                    s_sub = {}
                    m_sub = {}
                    filter_dict(item, s_sub, m_sub)
                    s_list.append(s_sub)
                    m_list.append(m_sub)
                target_safety[k] = s_list
                target_meta[k] = m_list
            else:
                target_safety[k] = v

    filter_dict(rule_dict, safety, metadata)
    return safety, metadata


def evaluate_translation_semantics(
    predicted: dict,
    expected: dict,
    controller: str,
    schema_valid: bool = True,
) -> SemanticEvaluationResult:
    """Perform multi-tier semantic evaluation of a single predicted flow rule."""
    if not schema_valid:
        return SemanticEvaluationResult(
            schema_valid=False,
            raw_exact_match=False,
            safety_critical_match=False,
            semantic_equivalence=False,
            field_precision=0.0,
            field_recall=0.0,
            field_f1=0.0,
            error_type="SCHEMA_ERROR",
            error_details="Prediction failed controller JSON schema validation.",
        )

    # Tier 2: Literal Raw Exact Match
    raw_em = (predicted == expected)

    # Tier 3: Safety-Critical Exact Match (partitioning metadata)
    pred_safe, pred_meta = partition_rule(predicted, controller)
    exp_safe, exp_meta = partition_rule(expected, controller)
    safe_em = (pred_safe == exp_safe)

    # Tier 4: Denotational Packet & Action Semantic Equivalence
    r_pred = _to_canonical_rule(predicted, controller)
    r_exp = _to_canonical_rule(expected, controller)

    sem_equiv = False
    error_type: TranslationErrorType = "NONE"
    error_details = ""

    if r_pred is not None and r_exp is not None:
        rel = match_space_relation(r_pred, r_exp)
        act_eq = same_action(r_pred, r_exp)
        sem_equiv = (rel == "equal" and act_eq)

        if not sem_equiv:
            if rel != "equal":
                # Check whether fields are missing or values differ
                pred_keys = set(r_pred.match.keys())
                exp_keys = set(r_exp.match.keys())
                if exp_keys - pred_keys:
                    error_type = "MISSING_MATCH_FIELD"
                    error_details = f"Missing match field(s): {exp_keys - pred_keys}"
                elif pred_keys - exp_keys:
                    error_type = "WRONG_MATCH_VALUE"
                    error_details = f"Spurious match field(s): {pred_keys - exp_keys}"
                else:
                    error_type = "WRONG_MATCH_VALUE"
                    diff_vals = [k for k in exp_keys if r_pred.match[k].value != r_exp.match[k].value]
                    error_details = f"Differing field constraint(s): {diff_vals}"
            elif not act_eq:
                error_type = "ACTION_MISMATCH"
                error_details = f"Action mismatch: pred={r_pred.actions} vs exp={r_exp.actions}"
    else:
        # Canonical rule conversion failure
        error_type = "SCHEMA_ERROR"
        error_details = "Could not map rule into canonical formal representation."

    # If semantically equivalent but literal raw_em is False, discrepancy is metadata
    if sem_equiv and not raw_em:
        error_type = "METADATA_DISCREPANCY"
        error_details = f"Semantic match achieved; non-derivable metadata differed ({exp_meta.keys()})."
    elif raw_em:
        error_type = "NONE"
        error_details = "Perfect literal exact match."

    # Tier 5: Field-level precision, recall, and F1
    prec, rec, f1 = field_precision_recall(predicted, expected)

    return SemanticEvaluationResult(
        schema_valid=schema_valid,
        raw_exact_match=raw_em,
        safety_critical_match=safe_em or sem_equiv,
        semantic_equivalence=sem_equiv,
        field_precision=prec,
        field_recall=rec,
        field_f1=f1,
        error_type=error_type,
        error_details=error_details,
    )
