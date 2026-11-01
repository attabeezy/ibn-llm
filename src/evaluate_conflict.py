"""Evaluate the symbolic conflict detector against IBNBench FlowConflict ground truth.

Supports:
- Three evaluation tiers: 'raw' (default), 'unambiguous', and 'adjudicated'.
- Exact 95% Wilson score confidence intervals for Precision and Recall.
- Per-controller confusion matrices (predicted -> expected).
- LLM fallback (optional, off by default).

Usage:
    python src/evaluate_conflict.py --controller ODL [--mode {raw,unambiguous,adjudicated}] [--ci] [--limit 20]
"""

from __future__ import annotations

import argparse
import math
import time
from typing import Literal

from conflict.detector import CONFLICT_TYPES, analyze_pair
from conflict.parse_rule import UnparseableRuleError, parse_rule
from dataset import CONTROLLERS, load_flow_conflict, flow_conflict_context


def wilson_score_interval(successes: int, total: int, confidence: float = 0.95) -> tuple[float, float]:
    """Compute the Wilson score confidence interval for a binomial proportion."""
    if total == 0:
        return 0.0, 0.0
    z = 1.95996  # 95% confidence
    p_hat = successes / total
    denom = 1.0 + (z**2) / total
    center = (p_hat + (z**2) / (2 * total)) / denom
    margin = (z * math.sqrt((p_hat * (1 - p_hat) / total) + (z**2) / (4 * total**2))) / denom
    return max(0.0, center - margin), min(1.0, center + margin)


def evaluate(
    controller: str,
    mode: Literal["raw", "unambiguous", "adjudicated"] = "raw",
    limit: int | None = None,
    show_ci: bool = False,
    llm_fallback: bool = False,
) -> dict:
    df = load_flow_conflict(controller)
    if llm_fallback:
        raise ValueError("LLM fallback is excluded from the offline analysis profile")
    if mode != "raw":
        print("Historical exploratory sensitivity mode; not research-v1 audit evidence.")
    if limit:
        df = df.head(limit)

    # Optional integration with audit registry for unambiguous / adjudicated modes
    audited_map = {}
    if mode in ("unambiguous", "adjudicated"):
        from audit_dataset import audit_row

        for idx, row in df.iterrows():
            audited = audit_row(
                controller=controller,
                row_idx=idx,
                raw_r1=row["rule1"],
                raw_r2=row["rule2"],
                bm_conf=row["conflicting"],
                raw_bm_type=row["conflict_type"],
            )
            audited_map[idx] = audited

    tp = fp = tn = fn = 0
    unparseable = 0
    excluded_ambiguous = 0
    llm_fallback_used = 0
    latencies = []
    
    type_labels = sorted(list(CONFLICT_TYPES)) + [None]
    confusion: dict[str | None, dict[str | None, int]] = {
        p: {e: 0 for e in type_labels} for p in type_labels
    }

    type_correct = 0
    type_total = 0

    for i, row in df.iterrows():
        if mode == "unambiguous":
            audited = audited_map[i]
            if audited.anomaly_category != "WELL_FORMED":
                excluded_ambiguous += 1
                continue

        try:
            context = flow_conflict_context(controller, df.attrs["source_sha256"], int(i))
            r1, used_fallback1 = parse_rule(row["rule1"], controller=controller, llm_fallback=llm_fallback, context=context)
            r2, used_fallback2 = parse_rule(row["rule2"], controller=controller, llm_fallback=llm_fallback, context=context)
        except UnparseableRuleError as e:
            unparseable += 1
            print(f"[{i + 1:4d}/{len(df)}] UNPARSEABLE | {e}")
            continue
        if used_fallback1 or used_fallback2:
            llm_fallback_used += 1

        t0 = time.perf_counter()
        result = analyze_pair(r1, r2)
        if result.interaction is None:
            unparseable += 1
            print(f"[{i + 1:4d}/{len(df)}] {result.outcome.upper()} | {result.reasons}")
            continue
        pred_conflict, pred_type = result.interaction, result.legacy_type
        latencies.append(time.perf_counter() - t0)

        if mode == "adjudicated":
            audited = audited_map[i]
            exp_conflict = audited.adjudicated_conflicting
            exp_type = audited.adjudicated_type
        else:
            exp_conflict, exp_type = row["conflicting"], row["conflict_type"]

        if pred_conflict and exp_conflict:
            tp += 1
        elif pred_conflict and not exp_conflict:
            fp += 1
        elif not pred_conflict and not exp_conflict:
            tn += 1
        else:
            fn += 1

        if exp_conflict:
            type_total += 1
            if pred_type == exp_type:
                type_correct += 1

        pred_key = pred_type if pred_type in CONFLICT_TYPES else None
        exp_key = exp_type if exp_type in CONFLICT_TYPES else None
        confusion.setdefault(pred_key, {}).setdefault(exp_key, 0)
        confusion[pred_key][exp_key] += 1

        status = "MATCH" if pred_conflict == exp_conflict else "MISMATCH"
        print(f"[{i + 1:4d}/{len(df)}] {status} pred={pred_type} exp={exp_type}")

    n_scored = tp + fp + tn + fn
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    type_acc = type_correct / type_total if type_total else 0.0

    prec_ci = wilson_score_interval(tp, tp + fp)
    rec_ci = wilson_score_interval(tp, tp + fn)

    print(f"\n=== Results ({controller}, mode={mode}, n={len(df)}, scored={n_scored}) ===")
    if show_ci:
        print(f"Precision: {precision:.3f} (95% CI [{prec_ci[0]:.3f}, {prec_ci[1]:.3f}])")
        print(f"Recall:    {recall:.3f} (95% CI [{rec_ci[0]:.3f}, {rec_ci[1]:.3f}])")
    else:
        print(f"Precision: {precision:.3f}  Recall: {recall:.3f}  F1: {f1:.3f}")
    print(f"F1:        {f1:.3f}")
    print(f"5-Way Conflict-Type Accuracy: {type_acc * 100:.1f}% ({type_correct}/{type_total})")
    print(f"TP={tp} FP={fp} TN={tn} FN={fn}")
    print(f"Unparseable pairs (excluded): {unparseable}")
    if mode == "unambiguous":
        print(f"Ambiguous pairs (excluded): {excluded_ambiguous}")
    if llm_fallback:
        print(f"LLM-fallback pairs: {llm_fallback_used}")
    avg_latency_ms = sum(latencies) / len(latencies) * 1000 if latencies else 0.0
    print(f"Avg detector latency: {avg_latency_ms:.4f} ms")

    print("\nConfusion matrix (rows: Predicted, cols: Expected):")
    cols = [t for t in sorted(list(CONFLICT_TYPES)) if t is not None] + [None]
    header = "Pred \\ Exp       " + "  ".join(f"{str(c):>14}" for c in cols)
    print(header)
    for p in cols:
        row_str = f"{str(p):<16}" + "  ".join(f"{confusion.get(p, {}).get(c, 0):>14d}" for c in cols)
        print(row_str)

    return {
        "controller": controller,
        "mode": mode,
        "n": len(df),
        "scored": n_scored,
        "unparseable_pairs": unparseable,
        "excluded_ambiguous": excluded_ambiguous,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "precision": precision,
        "precision_ci": prec_ci,
        "recall": recall,
        "recall_ci": rec_ci,
        "f1": f1,
        "type_accuracy": type_acc,
        "confusion": confusion,
        "avg_latency_ms": avg_latency_ms,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--controller", default="ODL", choices=CONTROLLERS)
    parser.add_argument("--mode", default="raw", choices=["raw", "unambiguous", "adjudicated"])
    parser.add_argument("--limit", type=int, default=None, help="Evaluate only first N pairs")
    parser.add_argument("--ci", action="store_true", help="Print 95% Wilson confidence intervals")
    parser.add_argument(
        "--llm-fallback",
        action="store_true",
        help="Allow parse_rule to fall back to an LLM for unparseable rule strings",
    )
    args = parser.parse_args()
    evaluate(
        controller=args.controller,
        mode=args.mode,
        limit=args.limit,
        show_ci=args.ci,
        llm_fallback=args.llm_fallback,
    )
