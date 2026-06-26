"""Evaluate the LLM intent parser against IBNBench Intent2Flow ground truth.

Usage:
    python src/evaluate_intent2flow.py --controller Ryu [--limit 10]
"""

import argparse
import json
import time

from dataset import load_intent2flow
from parser.intent_parser import translate_intent


def flow_rule_match(predicted: dict, expected: dict) -> bool:
    """Exact-match comparison of two flow rule dicts (key/value level)."""
    return predicted == expected


def soft_match(predicted: dict, expected: dict) -> float:
    """Field-level F1: fraction of expected key-value pairs present in predicted."""
    def flatten(d: dict, prefix: str = "") -> dict:
        out = {}
        for k, v in d.items():
            key = f"{prefix}.{k}" if prefix else k
            if isinstance(v, dict):
                out.update(flatten(v, key))
            elif isinstance(v, list):
                for i, item in enumerate(v):
                    if isinstance(item, dict):
                        out.update(flatten(item, f"{key}[{i}]"))
                    else:
                        out[f"{key}[{i}]"] = item
            else:
                out[key] = v
        return out

    exp_flat = flatten(expected)
    pred_flat = flatten(predicted)
    if not exp_flat:
        return 1.0
    matches = sum(1 for k, v in exp_flat.items() if pred_flat.get(k) == v)
    return matches / len(exp_flat)


def evaluate(controller: str, limit: int | None = None) -> None:
    df = load_intent2flow(controller)
    if limit:
        df = df.head(limit)

    exact = 0
    soft_scores = []
    errors = []
    latencies = []

    for i, row in df.iterrows():
        intent = row["instruction"]
        expected = row["output_json"]

        t0 = time.perf_counter()
        try:
            predicted = translate_intent(intent, controller=controller)
        except Exception as e:
            errors.append((i, str(e)))
            soft_scores.append(0.0)
            latencies.append(time.perf_counter() - t0)
            continue
        latencies.append(time.perf_counter() - t0)

        em = flow_rule_match(predicted, expected)
        sm = soft_match(predicted, expected)
        if em:
            exact += 1
        soft_scores.append(sm)

        status = "EXACT" if em else f"SOFT={sm:.2f}"
        print(f"[{i+1:3d}/{len(df)}] {status} | {intent[:60]}")

    n = len(df)
    print(f"\n=== Results ({controller}, n={n}) ===")
    print(f"Exact match:      {exact}/{n} ({100*exact/n:.1f}%)")
    print(f"Avg soft match:   {sum(soft_scores)/n:.3f}")
    print(f"Avg latency:      {sum(latencies)/n:.2f}s")
    print(f"Parse errors:     {len(errors)}")
    if errors:
        for idx, msg in errors[:3]:
            print(f"  Sample {idx}: {msg[:120]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--controller", default="Ryu", choices=["Ryu", "ONOS", "ODL", "Floodlight"])
    parser.add_argument("--limit", type=int, default=None, help="Evaluate only first N samples")
    args = parser.parse_args()
    evaluate(args.controller, args.limit)
