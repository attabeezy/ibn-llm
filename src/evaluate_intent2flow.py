"""Evaluate the LLM intent parser against IBNBench Intent2Flow ground truth.

Implements the multi-tier semantic evaluation framework:
1. Schema Validity Rate
2. Literal Raw Exact Match
3. Safety-Critical Exact Match
4. Denotational Semantic Equivalence (⟦r_pred⟧ = ⟦r_exp⟧ ∧ A_pred ≡_A A_exp)
5. Field Precision, Recall, and F1
6. Error Taxonomy Breakdown

Supports:
- Live LLM calls via OpenRouter (--live)
- Offline replay via cached trace files (--trace <path> or --trace-dir <dir>)

Usage:
    python src/evaluate_intent2flow.py --controller Ryu [--limit 10] [--live]
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from typing import Any

from dataset import CONTROLLERS, DATA_DIR, load_intent2flow
from parser.intent_parser import translate_intent
from parser.semantic_evaluator import (
    SemanticEvaluationResult,
    evaluate_translation_semantics,
)

DEFAULT_TRACE_DIR = DATA_DIR / "intent2flow_traces"


def evaluate(
    controller: str,
    limit: int | None = None,
    live: bool = False,
    trace_path: Path | None = None,
    save_trace: bool = True,
) -> dict[str, Any]:
    df = load_intent2flow(controller)
    if limit:
        df = df.head(limit)

    DEFAULT_TRACE_DIR.mkdir(parents=True, exist_ok=True)
    target_trace = trace_path or (DEFAULT_TRACE_DIR / f"trace_{controller}.json")

    # Load cached predictions if not running in live mode and trace file exists
    cached_predictions: dict[int, dict] = {}
    if not live and target_trace.exists():
        try:
            with open(target_trace, "r", encoding="utf-8") as f:
                data = json.load(f)
                cached_predictions = {int(k): v for k, v in data.get("predictions", {}).items()}
            print(f"Loaded {len(cached_predictions)} cached predictions from {target_trace}")
        except Exception as e:
            print(f"Warning: could not read trace file {target_trace}: {e}")

    results: list[SemanticEvaluationResult] = []
    latencies: list[float] = []
    new_predictions: dict[int, dict] = dict(cached_predictions)

    print(f"\nEvaluating Intent2Flow on {controller} (n={len(df)}, live={live})...")

    for i, row in df.iterrows():
        intent = str(row["instruction"])
        expected = row["output_json"]

        t0 = time.perf_counter()
        schema_valid = True
        predicted: dict = {}

        if i in cached_predictions and not live:
            predicted = cached_predictions[i]
            latencies.append(0.0)
        else:
            try:
                predicted = translate_intent(intent, controller=controller)
                latencies.append(time.perf_counter() - t0)
            except Exception as e:
                schema_valid = False
                latencies.append(time.perf_counter() - t0)
                predicted = {"__error__": str(e)}

        new_predictions[i] = predicted

        sem_res = evaluate_translation_semantics(
            predicted=predicted,
            expected=expected,
            controller=controller,
            schema_valid=schema_valid,
        )
        results.append(sem_res)

        # Status string for progressive output
        if sem_res.raw_exact_match:
            status = "RAW_EXACT"
        elif sem_res.semantic_equivalence:
            status = "SEM_EQUIV"
        elif sem_res.safety_critical_match:
            status = "SAFETY_MATCH"
        else:
            status = f"REC={sem_res.field_recall:.2f}|{sem_res.error_type}"

        print(f"[{i + 1:3d}/{len(df)}] {status:<18} | {intent[:60]}")

    # Save predictions to trace if requested
    if save_trace and (live or not target_trace.exists()):
        try:
            with open(target_trace, "w", encoding="utf-8") as f:
                json.dump({"controller": controller, "predictions": new_predictions}, f, indent=2)
            print(f"Saved evaluation trace to {target_trace}")
        except Exception as e:
            print(f"Warning: could not write trace file {target_trace}: {e}")

    # Aggregations
    n = len(results)
    n_schema_valid = sum(1 for r in results if r.schema_valid)
    n_raw_exact = sum(1 for r in results if r.raw_exact_match)
    n_safety_match = sum(1 for r in results if r.safety_critical_match)
    n_sem_equiv = sum(1 for r in results if r.semantic_equivalence)

    avg_prec = sum(r.field_precision for r in results) / n if n else 0.0
    avg_rec = sum(r.field_recall for r in results) / n if n else 0.0
    avg_f1 = sum(r.field_f1 for r in results) / n if n else 0.0
    avg_latency = sum(latencies) / len(latencies) if latencies else 0.0

    # Error taxonomy count
    err_counts: dict[str, int] = {}
    for r in results:
        err_counts[r.error_type] = err_counts.get(r.error_type, 0) + 1

    print(f"\n=======================================================")
    print(f"=== Translation Evaluation Results: {controller} (n={n}) ===")
    print(f"=======================================================")
    print(f"Tier 1: Schema Validity Rate:         {n_schema_valid}/{n} ({100 * n_schema_valid / n:.1f}%)")
    print(f"Tier 2: Literal Raw Exact Match:      {n_raw_exact}/{n} ({100 * n_raw_exact / n:.1f}%)")
    print(f"Tier 3: Safety-Critical Match:        {n_safety_match}/{n} ({100 * n_safety_match / n:.1f}%)")
    print(f"Tier 4: Denotational Semantic Equiv:  {n_sem_equiv}/{n} ({100 * n_sem_equiv / n:.1f}%)")
    print(f"Tier 5: Field Metrics:")
    print(f"        - Precision:                  {avg_prec:.3f}")
    print(f"        - Recall:                     {avg_rec:.3f}")
    print(f"        - F1 Score:                   {avg_f1:.3f}")
    print(f"Average Request Latency:              {avg_latency:.2f}s")
    print(f"\nError Taxonomy Breakdown:")
    for err_name, cnt in sorted(err_counts.items()):
        print(f"  - {err_name:<24}: {cnt} ({100 * cnt / n:.1f}%)")

    return {
        "controller": controller,
        "n": n,
        "schema_valid": n_schema_valid / n if n else 0.0,
        "raw_exact_match": n_raw_exact / n if n else 0.0,
        "safety_critical_match": n_safety_match / n if n else 0.0,
        "semantic_equivalence": n_sem_equiv / n if n else 0.0,
        "field_precision": avg_prec,
        "field_recall": avg_rec,
        "field_f1": avg_f1,
        "avg_latency": avg_latency,
        "error_counts": err_counts,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--controller", default="Ryu", choices=CONTROLLERS)
    parser.add_argument("--limit", type=int, default=None, help="Evaluate only first N samples")
    parser.add_argument("--live", action="store_true", help="Make live OpenRouter LLM API calls")
    parser.add_argument("--trace", type=str, default=None, help="Path to custom trace JSON file")
    args = parser.parse_args()

    t_path = Path(args.trace) if args.trace else None
    evaluate(
        controller=args.controller,
        limit=args.limit,
        live=args.live,
        trace_path=t_path,
    )
