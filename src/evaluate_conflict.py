"""Evaluate the symbolic conflict detector against IBNBench FlowConflict ground truth.

Usage:
    python src/evaluate_conflict.py --controller ODL [--limit 20] [--llm-fallback]

Unlike evaluate_intent2flow.py (which defaults to Ryu), this defaults to ODL
as the reference FlowConflict controller. Real per-controller pair counts
(confirmed via pandas, not raw line-count): Ryu 50, ONOS 74, ODL 60,
Floodlight 50 -- ONOS is actually the largest, not ODL; an earlier "~1763"
estimate for ODL was a wc -l line-count artifact of multi-line quoted CSV
fields (see DIRECTION.md).
"""

import argparse
import time

from conflict.detector import detect_conflict
from conflict.parse_rule import UnparseableRuleError, parse_rule
from dataset import load_flow_conflict


def evaluate(controller: str, limit: int | None = None, llm_fallback: bool = False) -> None:
    df = load_flow_conflict(controller)
    if limit:
        df = df.head(limit)

    tp = fp = tn = fn = 0
    unparseable = 0
    llm_fallback_used = 0
    latencies = []
    confusion: dict[str | None, dict[str | None, int]] = {}

    for i, row in df.iterrows():
        try:
            r1, used_fallback1 = parse_rule(row["rule1"], controller=controller, llm_fallback=llm_fallback)
            r2, used_fallback2 = parse_rule(row["rule2"], controller=controller, llm_fallback=llm_fallback)
        except UnparseableRuleError as e:
            unparseable += 1
            print(f"[{i + 1:4d}/{len(df)}] UNPARSEABLE | {e}")
            continue
        if used_fallback1 or used_fallback2:
            llm_fallback_used += 1

        t0 = time.perf_counter()
        pred_conflict, pred_type = detect_conflict(r1, r2)
        latencies.append(time.perf_counter() - t0)

        exp_conflict, exp_type = row["conflicting"], row["conflict_type"]
        if pred_conflict and exp_conflict:
            tp += 1
        elif pred_conflict and not exp_conflict:
            fp += 1
        elif not pred_conflict and not exp_conflict:
            tn += 1
        else:
            fn += 1
        confusion.setdefault(pred_type, {}).setdefault(exp_type, 0)
        confusion[pred_type][exp_type] += 1

        status = "MATCH" if pred_conflict == exp_conflict else "MISMATCH"
        print(f"[{i + 1:4d}/{len(df)}] {status} pred={pred_type} exp={exp_type}")

    n_scored = tp + fp + tn + fn
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0

    print(f"\n=== Results ({controller}, n={len(df)}, scored={n_scored}) ===")
    print(f"Precision: {precision:.3f}  Recall: {recall:.3f}  F1: {f1:.3f}")
    print(f"TP={tp} FP={fp} TN={tn} FN={fn}")
    print(f"Unparseable pairs (excluded): {unparseable}")
    if llm_fallback:
        print(f"LLM-fallback pairs: {llm_fallback_used}")
    avg_latency_ms = sum(latencies) / len(latencies) * 1000 if latencies else 0.0
    print(f"Avg detector latency: {avg_latency_ms:.4f} ms")
    print("Confusion matrix (predicted -> expected: count):")
    for pred_t, row_counts in confusion.items():
        print(f"  {pred_t}: {row_counts}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--controller", default="ODL", choices=["Ryu", "ONOS", "ODL", "Floodlight"])
    parser.add_argument("--limit", type=int, default=None, help="Evaluate only first N pairs")
    parser.add_argument(
        "--llm-fallback",
        action="store_true",
        help="Allow parse_rule to fall back to an LLM for unparseable rule strings",
    )
    args = parser.parse_args()
    evaluate(args.controller, args.limit, args.llm_fallback)
