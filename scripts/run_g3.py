"""G3 measurement and audit runner.

Produces the following under --output (default: docs/results/research_v1/):
  manifest.json   - source hashes, environment, run provenance
  pairs.csv       - one row per benchmark pair: outcome, relation, explanation, labels
  metrics.json    - per-controller and aggregate binary+type metrics with Wilson CIs
  audit.csv       - row-level anomaly registry for every disagreement and rejection
  variants.json   - two diagnostic variants (strict-vs-legacy, prereq-vs-no-prereq)
  timing.json     - stage timing: parse, detect, combined (5 passes x 100 repeats)

Also regenerates docs/dataset_audit.md from the structured results.

Usage (WSL, Python 3.12 environment):
    uv run --no-sync python scripts/run_g3.py --output docs/results/research_v1
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import platform
import subprocess
import sys
import time
from collections import Counter
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any, Literal

# ---------------------------------------------------------------------------
# Ensure src/ is on the path
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from conflict.detector import analyze_pair
from conflict.parse_rule import parse_rule_result
from conflict.results import PairAnalysis
from dataset import CONTROLLERS, FLOW_CONFLICT_INPUTS, flow_conflict_context, load_flow_conflict

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

Outcome = Literal["analyzed", "malformed", "unsupported", "invalid_semantics", "unknown_context"]

TIMING_PASSES = 5
TIMING_REPEATS = 100
NOT_ESTIMABLE = "not estimable"
_OFFICIAL_TYPES = frozenset({"Redundancy", "Shadowing", "Generalization", "Correlation", "Imbrication"})
_REJECT_OUTCOMES = frozenset({"malformed", "unsupported", "invalid_semantics"})

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def wilson_score_interval(successes: int, total: int) -> tuple[float, float] | tuple[str, str]:
    if total == 0:
        return NOT_ESTIMABLE, NOT_ESTIMABLE
    z = 1.95996  # 95%
    p_hat = successes / total
    denom = 1.0 + (z**2) / total
    center = (p_hat + (z**2) / (2 * total)) / denom
    margin = (z * math.sqrt((p_hat * (1 - p_hat) / total) + (z**2) / (4 * total**2))) / denom
    return max(0.0, center - margin), min(1.0, center + margin)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _metric_or_ne(value: float | None) -> float | str:
    if value is None:
        return NOT_ESTIMABLE
    return value


# ---------------------------------------------------------------------------
# Per-pair result record
# ---------------------------------------------------------------------------


@dataclass
class PairRecord:
    controller: str
    source_sha256: str
    row_index: int          # zero-based
    original_conflicting: str   # raw string from benchmark ("Yes"/"No")
    original_type: str | None   # raw conflict_type string
    conflicting: bool           # normalised boolean
    conflict_type: str | None   # normalised
    rule1: str                  # original payload
    rule2: str                  # original payload
    outcome: Outcome
    relation: str | None        # match-space relation (or None if not reached)
    action_equal: bool | None
    priority_dir: str | None
    explanation: str | None
    legacy_type: str | None
    interaction: bool | None    # detector prediction (None = no prediction)
    parse_reasons: str          # semicolon-joined rejection reasons
    assumptions: str            # semicolon-joined normalisation assumptions
    anomaly_category: str       # WELL_FORMED or CAT_X_...
    anomaly_reason: str


# ---------------------------------------------------------------------------
# Anomaly classification (strict-mode; uses canonical relations)
# ---------------------------------------------------------------------------


def _classify_anomaly(
    outcome: Outcome,
    bm_conf: bool,
    bm_type: str | None,
    interaction: bool | None,
    relation: str | None,
    action_equal: bool | None,
    priority_dir: str | None,
    explanation: str | None,
    legacy_type: str | None,
) -> tuple[str, str]:
    """Return (anomaly_category, anomaly_reason).

    Type disagreements compare benchmark labels to the 5-way legacy_type mapping.
    The fine-grained canonical explanation is recorded in the reason text.
    """

    if outcome in _REJECT_OUTCOMES:
        return "CAT_A_SYNTAX_ERROR", f"Pair rejected during parsing: outcome={outcome}"

    if interaction is None:
        return "CAT_A_SYNTAX_ERROR", "No prediction: pair had unknown context or was rejected"

    if relation == "disjoint" and bm_conf:
        return (
            "CAT_B_DISJOINT_CONFLICT",
            "Disjoint packet spaces (e.g. differing ip_proto/L4 ports) labelled conflicting in benchmark.",
        )

    if bm_type is not None and bm_type not in _OFFICIAL_TYPES:
        return (
            "CAT_C_UNDOCUMENTED_LABEL",
            f"Benchmark uses undocumented label {bm_type!r} outside the 5 official conflict types.",
        )

    if relation in ("subset", "superset") and not action_equal and bm_conf:
        specific_is_higher = (
            (relation == "subset" and priority_dir == "first_higher")
            or (relation == "superset" and priority_dir == "second_higher")
        )
        expected = "Generalization" if specific_is_higher else "Shadowing"
        if bm_type != expected:
            return (
                "CAT_D_SUBSET_COLLISION",
                f"Strict subset/superset containment; expected {expected!r} but labelled {bm_type!r}.",
            )

    if relation == "equal" and bm_conf and bm_type == "Correlation":
        adj = "Redundancy" if action_equal else "Shadowing"
        return (
            "CAT_E_EQUAL_CORRELATION",
            f"Identical match spaces labelled 'Correlation' (which requires partial overlap); should be {adj!r}.",
        )

    # CAT_F: 5-way type disagreement on partial overlap (same taxonomy as bm_type).
    if relation == "overlap" and bm_conf and bm_type is not None and bm_type != legacy_type:
        return (
            "CAT_F_CROSS_LAYER_AMBIGUITY",
            f"Partial overlap; benchmark has {bm_type!r}, mapped type {legacy_type!r}, "
            f"canonical explanation is {explanation!r}.",
        )

    if interaction != bm_conf:
        return (
            "DISAGREEMENT",
            f"Binary disagreement: predicted={interaction}, benchmark={bm_conf}; "
            f"type pred={legacy_type} explanation={explanation} bm={bm_type}.",
        )

    return "WELL_FORMED", "Consistent with stated formal semantics."


def _author_derived_alternative(r: PairRecord) -> dict[str, Any] | None:
    """Alternative label justified by formal relation evidence (author-derived/exploratory)."""
    if r.outcome != "analyzed" or not r.conflicting:
        return None
    if r.anomaly_category == "CAT_D_SUBSET_COLLISION":
        specific_is_higher = (
            (r.relation == "subset" and r.priority_dir == "first_higher")
            or (r.relation == "superset" and r.priority_dir == "second_higher")
        )
        alt = "Generalization" if specific_is_higher else "Shadowing"
        return {
            "controller": r.controller,
            "row_index": r.row_index,
            "original_type": r.conflict_type,
            "alternative_type": alt,
            "justification": "author-derived from formal subset/superset + priority evidence",
            "exploratory": True,
        }
    if r.anomaly_category == "CAT_E_EQUAL_CORRELATION":
        alt = "Redundancy" if r.action_equal else "Shadowing"
        return {
            "controller": r.controller,
            "row_index": r.row_index,
            "original_type": r.conflict_type,
            "alternative_type": alt,
            "justification": "author-derived from equal match-space formal evidence",
            "exploratory": True,
        }
    return None


# ---------------------------------------------------------------------------
# Run one controller in strict mode (default)
# ---------------------------------------------------------------------------


def _run_controller_strict(
    controller: str,
    *,
    complete_prerequisites: bool = True,
) -> list[PairRecord]:
    df = load_flow_conflict(controller)
    sha = df.attrs["source_sha256"]
    orig_labels = df.attrs["original_labels"]
    records: list[PairRecord] = []

    for i, row in df.iterrows():
        bm_conf: bool = row["conflicting"]
        bm_type: str | None = row["conflict_type"]
        orig = orig_labels[i]
        context = flow_conflict_context(controller, sha, int(i))
        raw1 = str(row["rule1"])
        raw2 = str(row["rule2"])

        pr1 = parse_rule_result(
            raw1, controller=controller, context=context,
            complete_prerequisites=complete_prerequisites,
        )
        pr2 = parse_rule_result(
            raw2, controller=controller, context=context,
            complete_prerequisites=complete_prerequisites,
        )

        if pr1.status != "accepted" or pr2.status != "accepted":
            status_rank = {"malformed": 0, "unsupported": 1, "invalid_semantics": 2}
            statuses = [s for s in (pr1.status, pr2.status) if s != "accepted"]
            worst = min(statuses, key=lambda s: status_rank.get(s, 99))
            reasons = "; ".join(
                f"rule{idx+1}: {reason}"
                for idx, pr in enumerate([pr1, pr2])
                for reason in pr.reasons
                if pr.status != "accepted"
            )
            records.append(PairRecord(
                controller=controller, source_sha256=sha, row_index=int(i),
                original_conflicting=str(orig["conflicting"]),
                original_type=str(orig["conflict_type"]) if orig["conflict_type"] is not None else None,
                conflicting=bm_conf, conflict_type=bm_type,
                rule1=raw1, rule2=raw2,
                outcome=worst, relation=None, action_equal=None, priority_dir=None,
                explanation=None, legacy_type=None, interaction=None,
                parse_reasons=reasons, assumptions="",
                anomaly_category="CAT_A_SYNTAX_ERROR",
                anomaly_reason=f"Pair rejected during parsing: {reasons}",
            ))
            continue

        try:
            analysis: PairAnalysis = analyze_pair(pr1, pr2)
        except Exception as exc:
            records.append(PairRecord(
                controller=controller, source_sha256=sha, row_index=int(i),
                original_conflicting=str(orig["conflicting"]),
                original_type=str(orig["conflict_type"]) if orig["conflict_type"] is not None else None,
                conflicting=bm_conf, conflict_type=bm_type,
                rule1=raw1, rule2=raw2,
                outcome="invalid_semantics", relation=None, action_equal=None, priority_dir=None,
                explanation=None, legacy_type=None, interaction=None,
                parse_reasons=str(exc), assumptions="",
                anomaly_category="CAT_A_SYNTAX_ERROR",
                anomaly_reason=f"Analysis error: {exc}",
            ))
            continue

        outcome_val: Outcome = analysis.outcome  # type: ignore[assignment]
        relation = analysis.relation
        action_equal = analysis.action_equal
        priority_dir = analysis.priority
        explanation = analysis.explanation
        legacy_type = analysis.legacy_type
        interaction = analysis.interaction

        reasons = "; ".join(analysis.reasons) if analysis.reasons else ""
        assumptions_list: list[str] = []
        for pr in analysis.parses:
            if pr.rule:
                assumptions_list.extend(pr.rule.assumptions)
        assumptions_str = "; ".join(assumptions_list)

        cat, reason = _classify_anomaly(
            outcome_val, bm_conf, bm_type, interaction,
            relation, action_equal, priority_dir, explanation, legacy_type,
        )

        records.append(PairRecord(
            controller=controller, source_sha256=sha, row_index=int(i),
            original_conflicting=str(orig["conflicting"]),
            original_type=str(orig["conflict_type"]) if orig["conflict_type"] is not None else None,
            conflicting=bm_conf, conflict_type=bm_type,
            rule1=raw1, rule2=raw2,
            outcome=outcome_val, relation=relation, action_equal=action_equal,
            priority_dir=priority_dir, explanation=explanation, legacy_type=legacy_type,
            interaction=interaction, parse_reasons=reasons, assumptions=assumptions_str,
            anomaly_category=cat, anomaly_reason=reason,
        ))

    return records


# ---------------------------------------------------------------------------
# Metrics computation
# ---------------------------------------------------------------------------


def _label_key(label: str | None) -> str:
    return label if label is not None else "(none)"


def _build_label_explanation_matrix(records: list[PairRecord]) -> dict[str, Any]:
    """Complete original-label vs canonical-explanation contingency (analyzed rows)."""
    analyzed = [r for r in records if r.outcome == "analyzed"]
    counts: dict[str, dict[str, int]] = {}
    for r in analyzed:
        row_key = _label_key(r.conflict_type)
        col_key = _label_key(r.explanation)
        counts.setdefault(row_key, {})
        counts[row_key][col_key] = counts[row_key].get(col_key, 0) + 1
    row_labels = sorted(counts)
    col_labels = sorted({c for row in counts.values() for c in row})
    matrix = [[counts.get(row, {}).get(col, 0) for col in col_labels] for row in row_labels]
    return {
        "row_variable": "original_conflict_type",
        "column_variable": "canonical_explanation",
        "rows": row_labels,
        "columns": col_labels,
        "counts": matrix,
        "n_analyzed": len(analyzed),
    }


def _compute_metrics(records: list[PairRecord]) -> dict:
    """Compute binary + type metrics, coverage, and rejection breakdown."""
    tp = fp = tn = fn = 0
    type_correct = type_total = 0
    scored = 0
    rejected = 0
    unknown_ctx = 0
    separate_ctx = 0
    rejected_categories: Counter[str] = Counter()

    for r in records:
        if r.outcome in _REJECT_OUTCOMES:
            rejected += 1
            rejected_categories[r.outcome] += 1
            continue
        if r.outcome == "unknown_context":
            unknown_ctx += 1
        if r.interaction is None:
            continue

        if r.explanation == "separate_processing_contexts":
            separate_ctx += 1

        scored += 1
        pred = r.interaction
        exp = r.conflicting

        if pred and exp:
            tp += 1
        elif pred and not exp:
            fp += 1
        elif not pred and not exp:
            tn += 1
        else:
            fn += 1

        if exp and r.conflict_type is not None:
            type_total += 1
            if r.legacy_type == r.conflict_type:
                type_correct += 1

    prec = tp / (tp + fp) if (tp + fp) else None
    rec = tp / (tp + fn) if (tp + fn) else None
    f1 = (2 * prec * rec / (prec + rec)) if (prec is not None and rec is not None and prec + rec > 0) else None
    prec_ci = wilson_score_interval(tp, tp + fp)
    rec_ci = wilson_score_interval(tp, tp + fn)
    type_acc = type_correct / type_total if type_total else None
    total = len(records)
    analyzed = sum(1 for r in records if r.outcome == "analyzed")

    return {
        "total": total,
        "analyzed": analyzed,
        "coverage": analyzed / total if total else NOT_ESTIMABLE,
        "rejected": rejected,
        "rejected_categories": dict(rejected_categories),
        "unknown_context": unknown_ctx,
        "separate_contexts": separate_ctx,
        "scored": scored,
        "all_row_success": {
            "analyzed_fraction": analyzed / total if total else NOT_ESTIMABLE,
            "scored_fraction": scored / total if total else NOT_ESTIMABLE,
            "rejected_fraction": rejected / total if total else NOT_ESTIMABLE,
        },
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
        "precision": _metric_or_ne(prec),
        "precision_ci_lo": prec_ci[0],
        "precision_ci_hi": prec_ci[1],
        "recall": _metric_or_ne(rec),
        "recall_ci_lo": rec_ci[0],
        "recall_ci_hi": rec_ci[1],
        "f1": _metric_or_ne(f1),
        "type_total": type_total,
        "type_correct": type_correct,
        "type_accuracy": _metric_or_ne(type_acc),
        "label_explanation_matrix": _build_label_explanation_matrix(records),
    }


def _model_compatible_subset(records: list[PairRecord]) -> list[PairRecord]:
    """A priori subset: analyzed pairs with official/absent type labels (no agreement filter)."""
    selected: list[PairRecord] = []
    for r in records:
        if r.outcome != "analyzed":
            continue
        if r.conflicting and r.conflict_type is not None and r.conflict_type not in _OFFICIAL_TYPES:
            continue
        selected.append(r)
    return selected


def _build_sensitivity_views(all_records: list[PairRecord]) -> dict[str, Any]:
    original = _compute_metrics(all_records)
    # Strip nested matrices from nested views to keep size bounded; keep matrix on original only.
    compatible_recs = _model_compatible_subset(all_records)
    compatible = _compute_metrics(compatible_recs)
    alternatives = [a for r in all_records if (a := _author_derived_alternative(r)) is not None]

    def _strip_matrix(m: dict) -> dict:
        return {k: v for k, v in m.items() if k != "label_explanation_matrix"}

    return {
        "original_labels": {
            "description": "Baseline scoring against preserved original benchmark labels.",
            "n": original["total"],
            "metrics": _strip_matrix(original),
        },
        "model_compatible_subset": {
            "description": (
                "A priori subset: analyzed pairs whose conflict_type is absent or one of the "
                "five official types. Defined without filtering on detector agreement."
            ),
            "n": len(compatible_recs),
            "selection_rule": "outcome==analyzed AND (not conflicting OR conflict_type in official five OR conflict_type is None)",
            "metrics": _strip_matrix(compatible),
        },
        "alternative_labels": {
            "description": (
                "Author-derived alternative type labels justified by formal relation evidence. "
                "Exploratory; not independent-reference adjudication. Never copies detector "
                "prediction as the new expected type without written relation evidence."
            ),
            "n": len(alternatives),
            "rows": alternatives,
        },
    }


def _compute_all_metrics(all_records: list[PairRecord]) -> dict:
    result: dict = {}
    result["aggregate"] = _compute_metrics(all_records)
    for controller in CONTROLLERS:
        recs = [r for r in all_records if r.controller == controller]
        result[controller] = _compute_metrics(recs)
    result["sensitivity"] = _build_sensitivity_views(all_records)
    return result


# ---------------------------------------------------------------------------
# Diagnostic variants
# ---------------------------------------------------------------------------


def _run_legacy_variant(controller: str) -> list[dict]:
    """Run using the legacy permissive parse_rule; diagnostic only."""
    df = load_flow_conflict(controller)
    results = []

    for i, row in df.iterrows():
        bm_conf = row["conflicting"]
        bm_type = row["conflict_type"]
        try:
            from conflict.legacy.parse_rule import parse_rule as legacy_parse
            from conflict.legacy.detector import detect_conflict as legacy_detect
            r1, _ = legacy_parse(row["rule1"], controller=controller)
            r2, _ = legacy_parse(row["rule2"], controller=controller)
            pred_conf, pred_type = legacy_detect(r1, r2)
            results.append({
                "controller": controller, "row_index": int(i),
                "outcome": "analyzed", "interaction": pred_conf, "legacy_type": pred_type,
                "bm_conflicting": bm_conf, "bm_type": bm_type,
            })
        except Exception as exc:
            results.append({
                "controller": controller, "row_index": int(i),
                "outcome": "rejected", "interaction": None, "legacy_type": None,
                "bm_conflicting": bm_conf, "bm_type": bm_type,
                "reason": str(exc),
            })
    return results


def _run_omitted_prereq_variant() -> list[PairRecord]:
    """Diagnostic ablation: parse/analyze without inserting eth_type/ip_proto prerequisites."""
    records: list[PairRecord] = []
    for controller in CONTROLLERS:
        records.extend(_run_controller_strict(controller, complete_prerequisites=False))
    return records


def _build_variants(all_strict: list[PairRecord]) -> dict:
    """Run legacy mode and omitted-prereq mode; compare with strict baseline."""
    strict_map = {(r.controller, r.row_index): r for r in all_strict}
    legacy_rows: list[dict] = []
    for controller in CONTROLLERS:
        legacy_rows.extend(_run_legacy_variant(controller))
    legacy_map = {(r["controller"], r["row_index"]): r for r in legacy_rows}

    strict_accepted = sum(1 for r in all_strict if r.outcome == "analyzed")
    strict_rejected = sum(1 for r in all_strict if r.outcome != "analyzed")
    legacy_accepted = sum(1 for r in legacy_rows if r["outcome"] == "analyzed")
    legacy_rejected = sum(1 for r in legacy_rows if r["outcome"] == "rejected")

    changed_rows: list[dict] = []
    for key, s in strict_map.items():
        leg = legacy_map.get(key)
        if leg is None:
            continue
        if s.interaction != leg.get("interaction"):
            changed_rows.append({
                "controller": s.controller, "row_index": s.row_index,
                "strict_outcome": s.outcome, "strict_interaction": s.interaction,
                "legacy_outcome": leg["outcome"], "legacy_interaction": leg.get("interaction"),
            })

    omitted = _run_omitted_prereq_variant()
    omitted_map = {(r.controller, r.row_index): r for r in omitted}
    both_accepted: list[dict] = []
    relation_changed = 0
    binary_agree = 0
    binary_disagree = 0
    for key, s in strict_map.items():
        o = omitted_map.get(key)
        if o is None:
            continue
        if s.outcome == "analyzed" and o.outcome == "analyzed":
            rel_changed = s.relation != o.relation
            if rel_changed:
                relation_changed += 1
            if s.interaction == o.interaction:
                binary_agree += 1
            else:
                binary_disagree += 1
            both_accepted.append({
                "controller": s.controller,
                "row_index": s.row_index,
                "prereq_relation": s.relation,
                "omitted_relation": o.relation,
                "relation_changed": rel_changed,
                "prereq_interaction": s.interaction,
                "omitted_interaction": o.interaction,
                "binary_agree": s.interaction == o.interaction,
                "had_prerequisite_assumption": "prerequisite:" in s.assumptions,
            })

    prereq_rows = [r for r in all_strict if "prerequisite:" in r.assumptions]
    omitted_accepted = sum(1 for r in omitted if r.outcome == "analyzed")
    omitted_rejected = sum(1 for r in omitted if r.outcome != "analyzed")

    return {
        "variant_1_strict_vs_legacy": {
            "description": "Strict normalized baseline vs legacy permissive parsing (diagnostic only; permissive output is not safe input).",
            "strict_accepted": strict_accepted,
            "strict_rejected": strict_rejected,
            "legacy_accepted": legacy_accepted,
            "legacy_rejected": legacy_rejected,
            "rows_with_changed_prediction": len(changed_rows),
            "changed_rows_sample": changed_rows[:20],
        },
        "variant_2_prereq_aware_vs_omitted": {
            "description": (
                "Prerequisite-aware baseline versus omitted prerequisite completion. "
                "Omitted mode uses complete_prerequisites=False (diagnostic ablation only)."
            ),
            "prereq_aware_accepted": strict_accepted,
            "prereq_aware_rejected": strict_rejected,
            "omitted_accepted": omitted_accepted,
            "omitted_rejected": omitted_rejected,
            "rows_with_prerequisite_inserted": len(prereq_rows),
            "both_accepted": len(both_accepted),
            "relation_changed_among_both_accepted": relation_changed,
            "binary_agree_among_both_accepted": binary_agree,
            "binary_disagree_among_both_accepted": binary_disagree,
            "binary_agreement_rate": (
                binary_agree / len(both_accepted) if both_accepted else NOT_ESTIMABLE
            ),
            "changed_relation_sample": [r for r in both_accepted if r["relation_changed"]][:20],
        },
    }


# ---------------------------------------------------------------------------
# Stage timing
# ---------------------------------------------------------------------------


def _run_timing(all_strict: list[PairRecord], provenance: dict) -> dict:
    """Warm-up + 5 passes x TIMING_REPEATS per accepted pair; parse + detect + combined."""
    accepted = [r for r in all_strict if r.outcome == "analyzed"]
    if not accepted:
        return {
            "available": False,
            "note": "No accepted pairs; timing unavailable.",
            "provenance": provenance,
        }

    data: list[tuple[str, str, str, object]] = []
    for controller in CONTROLLERS:
        df = load_flow_conflict(controller)
        sha = df.attrs["source_sha256"]
        for i, row in df.iterrows():
            if any(
                r.controller == controller and r.row_index == int(i) and r.outcome == "analyzed"
                for r in accepted
            ):
                ctx = flow_conflict_context(controller, sha, int(i))
                data.append((row["rule1"], row["rule2"], controller, ctx))

    if not data:
        return {
            "available": False,
            "note": "No accepted row data found for timing.",
            "provenance": provenance,
        }

    def _parse_only(raw1, raw2, controller, ctx):
        pr1 = parse_rule_result(raw1, controller=controller, context=ctx)
        pr2 = parse_rule_result(raw2, controller=controller, context=ctx)
        return pr1, pr2

    def _detect(pr1, pr2):
        return analyze_pair(pr1, pr2)

    # One warm-up pass over all timed pairs
    for raw1, raw2, controller, ctx in data:
        try:
            pr1, pr2 = _parse_only(raw1, raw2, controller, ctx)
            _detect(pr1, pr2)
        except Exception:
            pass

    parse_times: list[float] = []
    detect_times: list[float] = []
    combined_times: list[float] = []

    for _pass in range(TIMING_PASSES):
        for raw1, raw2, controller, ctx in data:
            for _rep in range(TIMING_REPEATS):
                t0 = time.perf_counter()
                try:
                    pr1, pr2 = _parse_only(raw1, raw2, controller, ctx)
                    t1 = time.perf_counter()
                    _detect(pr1, pr2)
                    t2 = time.perf_counter()
                    parse_times.append((t1 - t0) * 1000)
                    detect_times.append((t2 - t1) * 1000)
                    combined_times.append((t2 - t0) * 1000)
                except Exception:
                    pass

    def _stats(times: list[float]) -> dict:
        if not times:
            return {"available": False}
        times_sorted = sorted(times)
        n = len(times_sorted)
        mean = sum(times_sorted) / n
        median = times_sorted[n // 2]
        p95 = times_sorted[int(n * 0.95)]
        return {
            "n": n,
            "mean_ms": round(mean, 6),
            "median_ms": round(median, 6),
            "p95_ms": round(p95, 6),
            "repetitions": n,
        }

    return {
        "available": True,
        "methodology": (
            f"Warm-up: 1 pass over all {len(data)} accepted pairs. "
            f"Measurement: {TIMING_PASSES} passes x {TIMING_REPEATS} repeats per accepted pair. "
            "Exclusions: file loading, console output."
        ),
        "provenance": provenance,
        "timer": "time.perf_counter",
        "pairs_timed": len(data),
        "passes": TIMING_PASSES,
        "repeats_per_pair": TIMING_REPEATS,
        "parse_normalization_ms": _stats(parse_times),
        "pairwise_detection_ms": _stats(detect_times),
        "combined_ms": _stats(combined_times),
    }


# ---------------------------------------------------------------------------
# Generate docs/dataset_audit.md from structured results
# ---------------------------------------------------------------------------


def _generate_audit_md(all_records: list[PairRecord], metrics: dict, output_path: Path) -> None:
    anomalies = [r for r in all_records if r.anomaly_category != "WELL_FORMED"]
    total = len(all_records)
    cat_counts: dict[str, int] = {}
    for r in all_records:
        cat_counts[r.anomaly_category] = cat_counts.get(r.anomaly_category, 0) + 1

    agg = metrics["aggregate"]

    def _fmt(v) -> str:
        if v == NOT_ESTIMABLE or v is None:
            return NOT_ESTIMABLE
        if isinstance(v, float) and math.isnan(v):
            return NOT_ESTIMABLE
        if isinstance(v, float):
            return f"{v:.3f}"
        return str(v)

    def _fmt_ci(lo, hi) -> str:
        if lo == NOT_ESTIMABLE or hi == NOT_ESTIMABLE:
            return f"[{NOT_ESTIMABLE}, {NOT_ESTIMABLE}]"
        if isinstance(lo, float) and isinstance(hi, float):
            return f"[{lo:.3f}, {hi:.3f}]"
        return f"[{lo}, {hi}]"

    md: list[str] = []
    md.append("# IBNBench FlowConflict Dataset Audit & Sensitivity Analysis")
    md.append("")
    md.append(
        "**Status:** G4-reproducible G3 structured evidence; generated by "
        "`scripts/run_research_validation.py` via `scripts/run_g3.py`  "
    )
    md.append(f"**Total Pairs:** {total} across 4 controllers (Ryu: 50, ONOS: 74, ODL: 60, Floodlight: 50)  ")
    md.append("**Evaluation Scope:** Pairwise conflict detection (binary + 5-way type classification)  ")
    md.append("")
    md.append("> [!IMPORTANT]")
    md.append("> This file is generated from `docs/results/research_v1/pairs.csv` and `metrics.json`.")
    md.append("> Do not edit manually; rerun `scripts/run_research_validation.py` to refresh.")
    md.append("")
    md.append("---")
    md.append("")

    md.append("## 1. Aggregate Results")
    md.append("")
    md.append("| Metric | Value |")
    md.append("|---|---|")
    md.append(f"| Total pairs | {agg['total']} |")
    md.append(f"| Analyzed | {agg['analyzed']} |")
    md.append(f"| Coverage | {_fmt(agg['coverage'])} |")
    md.append(f"| Rejected (malformed/unsupported/invalid) | {agg['rejected']} |")
    rej = agg.get("rejected_categories", {})
    md.append(
        f"| Rejected categories | malformed={rej.get('malformed', 0)}, "
        f"unsupported={rej.get('unsupported', 0)}, "
        f"invalid_semantics={rej.get('invalid_semantics', 0)} |"
    )
    md.append(f"| Unknown context | {agg['unknown_context']} |")
    md.append(f"| Scored (binary prediction made) | {agg['scored']} |")
    all_row = agg["all_row_success"]
    md.append(
        f"| All-row success view | analyzed={_fmt(all_row['analyzed_fraction'])}, "
        f"scored={_fmt(all_row['scored_fraction'])}, "
        f"rejected={_fmt(all_row['rejected_fraction'])} |"
    )
    md.append(f"| TP | {agg['tp']} |")
    md.append(f"| FP | {agg['fp']} |")
    md.append(f"| TN | {agg['tn']} |")
    md.append(f"| FN | {agg['fn']} |")
    md.append(f"| Precision | {_fmt(agg['precision'])} {_fmt_ci(agg['precision_ci_lo'], agg['precision_ci_hi'])} |")
    md.append(f"| Recall | {_fmt(agg['recall'])} {_fmt_ci(agg['recall_ci_lo'], agg['recall_ci_hi'])} |")
    md.append(f"| F1 | {_fmt(agg['f1'])} |")
    md.append(f"| 5-way type accuracy | {_fmt(agg['type_accuracy'])} ({agg['type_correct']}/{agg['type_total']}) |")
    md.append("")

    md.append("## 2. Per-Controller Results")
    md.append("")
    md.append("| Controller | Total | Analyzed | Rejected | Scored | Prec | Recall | F1 | Type Acc |")
    md.append("|---|---|---|---|---|---|---|---|---|")
    for c in CONTROLLERS:
        cm = metrics[c]
        md.append(
            f"| {c} | {cm['total']} | {cm['analyzed']} | {cm['rejected']} | {cm['scored']} "
            f"| {_fmt(cm['precision'])} | {_fmt(cm['recall'])} | {_fmt(cm['f1'])} "
            f"| {_fmt(cm['type_accuracy'])} ({cm['type_correct']}/{cm['type_total']}) |"
        )
    md.append("")

    md.append("## 3. Original-Label vs Canonical-Explanation Matrix")
    md.append("")
    matrix = agg["label_explanation_matrix"]
    cols = matrix["columns"]
    header = "| Original label | " + " | ".join(f"`{c}`" for c in cols) + " |"
    sep = "|---|" + "|".join(["---"] * len(cols)) + "|"
    md.append(header)
    md.append(sep)
    for row_label, row_counts in zip(matrix["rows"], matrix["counts"]):
        md.append("| `" + row_label + "` | " + " | ".join(str(n) for n in row_counts) + " |")
    md.append("")
    md.append(f"Analyzed pairs in matrix: {matrix['n_analyzed']}")
    md.append("")

    md.append("## 4. Anomaly Taxonomy")
    md.append("")
    md.append("| Category | Count |")
    md.append("|---|---|")
    for cat, cnt in sorted(cat_counts.items()):
        md.append(f"| `{cat}` | {cnt} |")
    md.append(f"| **Total flagged** | {len(anomalies)} / {total} ({len(anomalies)/total*100:.1f}%) |")
    md.append("")

    md.append("## 5. Anomaly Registry")
    md.append("")
    md.append("| Controller | Row | Outcome | Relation | Benchmark | Prediction | Category | Reason |")
    md.append("|---|---|---|---|---|---|---|---|")
    for r in anomalies:
        bm = f"{r.conflicting} ({r.conflict_type})"
        pred = f"{r.interaction} ({r.legacy_type})"
        reason = r.anomaly_reason.replace("|", "\\|")[:120]
        md.append(
            f"| {r.controller} | {r.row_index} | {r.outcome} | {r.relation} | "
            f"{bm} | {pred} | `{r.anomaly_category}` | {reason} |"
        )
    md.append("")

    sens = metrics.get("sensitivity", {})
    md.append("## 6. Sensitivity Views")
    md.append("")
    mc = sens.get("model_compatible_subset", {})
    alt = sens.get("alternative_labels", {})
    md.append(
        f"- **Original labels:** baseline on all {sens.get('original_labels', {}).get('n', total)} rows."
    )
    md.append(
        f"- **Model-compatible subset:** {mc.get('n', 0)} analyzed pairs with official/absent type labels "
        "(selected a priori, without detector-agreement filtering)."
    )
    md.append(
        f"- **Alternative labels:** {alt.get('n', 0)} author-derived/exploratory alternatives "
        "from formal relation evidence (not independent-reference adjudication)."
    )
    md.append("")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(md), encoding="utf-8")
    print(f"  dataset_audit.md written to {output_path}")


# ---------------------------------------------------------------------------
# Environment / manifest helpers
# ---------------------------------------------------------------------------


def _get_env_info() -> dict:
    try:
        rev = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=str(ROOT), stderr=subprocess.DEVNULL
        ).decode().strip()
    except Exception:
        rev = "unknown"

    try:
        # `uv --version` prints e.g. "uv 0.11.28"; `uv version` prints the project version.
        uv_ver = subprocess.check_output(
            ["uv", "--version"], cwd=str(ROOT), stderr=subprocess.DEVNULL
        ).decode().strip()
    except Exception:
        uv_ver = "unknown"

    lock_path = ROOT / "uv.lock"
    lock_hash = _sha256(lock_path) if lock_path.exists() else "missing"

    return {
        "python_version": sys.version,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "os": f"{platform.system()} {platform.release()}",
        "source_revision": rev,
        "uv_version": uv_ver,
        "uv_lock_sha256": lock_hash,
        "timer": "time.perf_counter",
    }


def _build_manifest(output_dir: Path, env: dict, input_hashes: dict[str, str]) -> dict:
    source_paths = [
        ("conflict/rule.py", ROOT / "src" / "conflict" / "rule.py"),
        ("conflict/detector.py", ROOT / "src" / "conflict" / "detector.py"),
        ("conflict/parse_rule.py", ROOT / "src" / "conflict" / "parse_rule.py"),
        ("conflict/results.py", ROOT / "src" / "conflict" / "results.py"),
        ("dataset.py", ROOT / "src" / "dataset.py"),
        ("research_validation/validation.py", ROOT / "src" / "research_validation" / "validation.py"),
        ("research_validation/reference.py", ROOT / "src" / "research_validation" / "reference.py"),
        ("scripts/run_g3.py", ROOT / "scripts" / "run_g3.py"),
        ("scripts/run_research_validation.py", ROOT / "scripts" / "run_research_validation.py"),
    ]
    src_files = {name: _sha256(path) for name, path in source_paths if path.exists()}

    try:
        output_label = output_dir.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        output_label = output_dir.as_posix()

    input_manifest = ROOT / "docs" / "results" / "research_v1" / "inputs.json"
    manifest: dict = {
        "schema_version": "g3.3",
        "environment": env,
        "source_file_sha256": src_files,
        "input_sha256": input_hashes,
        "output_dir": output_label,
        "g3_deliverables": [
            "manifest.json", "pairs.csv", "metrics.json",
            "audit.csv", "variants.json", "timing.json",
        ],
    }
    if input_manifest.exists():
        manifest["input_manifest_sha256"] = _sha256(input_manifest)
        manifest["input_manifest"] = input_manifest.relative_to(ROOT).as_posix()
    return manifest


def reconcile_counts(all_records: list[PairRecord], metrics: dict) -> list[str]:
    """Return human-readable reconciliation errors (empty means OK)."""
    errors: list[str] = []
    if len(all_records) != 234:
        errors.append(f"expected 234 pairs, got {len(all_records)}")
    agg = metrics["aggregate"]
    if agg["total"] != len(all_records):
        errors.append("aggregate.total != len(records)")
    if agg["analyzed"] + agg["rejected"] + agg["unknown_context"] != agg["total"]:
        # unknown_context may overlap with non-rejected; check analyzed+rejected <= total
        if agg["analyzed"] + agg["rejected"] > agg["total"]:
            errors.append("analyzed+rejected exceeds total")
    rejected_sum = sum(agg.get("rejected_categories", {}).values())
    if rejected_sum != agg["rejected"]:
        errors.append("rejected_categories sum != rejected")
    if agg["tp"] + agg["fp"] + agg["tn"] + agg["fn"] != agg["scored"]:
        errors.append("confusion counts != scored")
    per_ctrl = sum(metrics[c]["total"] for c in CONTROLLERS)
    if per_ctrl != len(all_records):
        errors.append("per-controller totals != aggregate")
    return errors


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def run(
    output_dir: Path,
    *,
    audit_md_path: Path | None = None,
    timing_enabled: bool = True,
) -> dict:
    """Execute G3 and return structured evidence.

    Raises RuntimeError for missing/hash-mismatched inputs or inconsistent
    accounting. The default path records the full stage-timing experiment.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"G3 runner - output: {output_dir}")

    print("\n[1/7] Validating frozen inputs...")
    input_hashes: dict[str, str] = {}
    for controller, (filename, count, expected_sha) in FLOW_CONFLICT_INPUTS.items():
        path = ROOT / "data" / "ibnbench" / filename
        if not path.exists():
            raise RuntimeError(f"Missing frozen input: {path}")
        actual = _sha256(path)
        if actual != expected_sha:
            raise RuntimeError(
                f"Frozen input hash mismatch: {filename} "
                f"(expected {expected_sha}, got {actual})"
            )
        input_hashes[filename] = actual
        print(f"  OK  {filename} ({count} rows)")

    print("\n[2/7] Running strict analysis over all 234 pairs...")
    all_records: list[PairRecord] = []
    for controller in CONTROLLERS:
        print(f"  {controller}...", end="", flush=True)
        recs = _run_controller_strict(controller)
        all_records.extend(recs)
        analyzed = sum(1 for r in recs if r.outcome == "analyzed")
        rejected = sum(1 for r in recs if r.outcome != "analyzed")
        print(f"  {analyzed} analyzed, {rejected} not-analyzed")

    print(f"  Total records: {len(all_records)}")

    print("\n[3/7] Writing pairs.csv...")
    pairs_path = output_dir / "pairs.csv"
    fieldnames = [f.name for f in fields(PairRecord)]
    with pairs_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in all_records:
            writer.writerow(asdict(r))
    print(f"  pairs.csv: {len(all_records)} rows")

    print("\n[4/7] Computing metrics...")
    metrics = _compute_all_metrics(all_records)
    recon_errors = reconcile_counts(all_records, metrics)
    if recon_errors:
        for err in recon_errors:
            print(f"  RECONCILIATION ERROR: {err}", file=sys.stderr)
        raise RuntimeError("G3 accounting does not reconcile: " + "; ".join(recon_errors))
    metrics_path = output_dir / "metrics.json"
    metrics_path.write_text(json.dumps(metrics, indent=2, default=str), encoding="utf-8")
    agg = metrics["aggregate"]

    def _fmt_num(v):
        if v == NOT_ESTIMABLE or v is None:
            return NOT_ESTIMABLE
        if isinstance(v, float) and math.isnan(v):
            return NOT_ESTIMABLE
        return f"{v:.3f}"

    print(
        f"  Aggregate: scored={agg['scored']}/{agg['total']}, "
        f"P={_fmt_num(agg['precision'])}, "
        f"R={_fmt_num(agg['recall'])}, "
        f"F1={_fmt_num(agg['f1'])}"
    )

    print("\n[5/7] Writing audit.csv...")
    audit_path = output_dir / "audit.csv"
    anomalies = [r for r in all_records if r.anomaly_category != "WELL_FORMED"]
    with audit_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in anomalies:
            writer.writerow(asdict(r))
    print(f"  audit.csv: {len(anomalies)} anomaly rows (with original payloads)")

    print("\n[6/7] Running diagnostic variants...")
    variants = _build_variants(all_records)
    variants_path = output_dir / "variants.json"
    variants_path.write_text(json.dumps(variants, indent=2, default=str), encoding="utf-8")
    v1 = variants["variant_1_strict_vs_legacy"]
    print(f"  Variant 1 (strict vs legacy): {v1['rows_with_changed_prediction']} rows changed prediction")
    v2 = variants["variant_2_prereq_aware_vs_omitted"]
    print(
        f"  Variant 2 (prereq): both_accepted={v2['both_accepted']}, "
        f"relation_changed={v2['relation_changed_among_both_accepted']}, "
        f"binary_agree={v2['binary_agree_among_both_accepted']}"
    )

    print("\n[7/7] Stage timing...")
    env = _get_env_info()
    timing_provenance = {
        "machine": env["machine"],
        "os": env["os"],
        "platform": env["platform"],
        "python_version": env["python_version"],
        "source_revision": env["source_revision"],
        "uv_version": env["uv_version"],
        "uv_lock_sha256": env["uv_lock_sha256"],
        "input_sha256": input_hashes,
        "timer": env["timer"],
    }
    if timing_enabled:
        timing = _run_timing(all_records, timing_provenance)
    else:
        timing = {
            "available": False,
            "note": "Timing skipped by caller; full reproduction must leave timing enabled.",
            "provenance": timing_provenance,
        }
    timing_path = output_dir / "timing.json"
    timing_path.write_text(json.dumps(timing, indent=2, default=str), encoding="utf-8")
    if timing.get("available"):
        ct = timing["combined_ms"]
        print(f"  Combined: mean={ct['mean_ms']:.4f}ms median={ct['median_ms']:.4f}ms p95={ct['p95_ms']:.4f}ms")
    else:
        print(f"  {timing.get('note', 'Timing unavailable')}")

    manifest = _build_manifest(output_dir, env, input_hashes)
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")

    audit_output = Path(audit_md_path) if audit_md_path else ROOT / "docs" / "dataset_audit.md"
    print(f"\nRegenerating {audit_output}...")
    _generate_audit_md(all_records, metrics, audit_output)

    analyzed = sum(1 for r in all_records if r.outcome == "analyzed")
    rejected = sum(1 for r in all_records if r.outcome != "analyzed")

    print("\n=== G3 COMPLETE ===")
    print(f"  Output: {output_dir}")
    print("  Deliverables: manifest.json, pairs.csv, metrics.json, audit.csv, variants.json, timing.json")
    print(f"  dataset_audit.md regenerated at {audit_output}")
    print(f"  All {len(all_records)} benchmark rows accounted for.")
    print(f"  Analyzed: {analyzed}  |  Not-analyzed (rejected/unknown): {rejected}")

    return {
        "records": all_records,
        "total": len(all_records),
        "analyzed": analyzed,
        "rejected": rejected,
        "metrics": metrics,
        "variants": variants,
        "timing": timing,
        "manifest": manifest,
        "audit_md_path": audit_output,
    }


def main(output_dir: Path) -> int:
    try:
        run(output_dir)
    except RuntimeError as error:
        print(f"G3 cannot complete: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="G3: Measure and audit all 234 IBNBench FlowConflict pairs.")
    parser.add_argument(
        "--output",
        default="docs/results/research_v1",
        help="Output directory for G3 artifacts (default: docs/results/research_v1)",
    )
    args = parser.parse_args()
    raise SystemExit(main(Path(args.output)))
