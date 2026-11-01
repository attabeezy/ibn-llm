# G3 measure-and-audit review

**Reviewed:** 2026-10-30  
**Decision:** G3 passes local measurement/audit review. G4-G5 remain open.  
**Source:** working-tree changes based on `8eb5e62789cce4719ea1a879415b77845a27b606`;
no new commit was created. The generated manifest and timing provenance record
implementation hashes, frozen input hashes, dependency lock hash, environment,
and timer. G5 records the final release revision.

## Acceptance evidence

| Requirement | Evidence and outcome |
|---|---|
| All 234 frozen pairs accounted for | [pairs.csv](results/research_v1/pairs.csv): 234 rows; Ryu 50 / ONOS 74 / ODL 60 / Floodlight 50; outcomes analyzed 224, rejected 10 (malformed 5, unsupported 4, invalid_semantics 1), unknown context 0 |
| Original labels preserved | `original_conflicting` / `original_type` retained alongside normalized labels; no silent repair or LLM fallback |
| Counts and denominators reconcile | [metrics.json](results/research_v1/metrics.json): analyzed+rejected=234; rejected category sum=10; TP+FP+TN+FN=scored=224; per-controller totals sum to 234 |
| Disagreements and rejections documented with payloads | [audit.csv](results/research_v1/audit.csv): 42 anomaly rows with original `rule1`/`rule2`, assumptions, relation/action/priority evidence, and neutral reasons; narrative in [dataset_audit.md](dataset_audit.md) |
| Label × explanation matrix | Aggregate and per-controller matrices in `metrics.json`; rendered in generated audit §3 |
| Coverage / all-row success / not estimable | Coverage, rejected categories, and all-row fractions reported; undefined precision/recall/F1 emit `not estimable` |
| Sensitivity views | Original-label baseline; a priori model-compatible subset (no agreement filter); author-derived/exploratory alternatives from formal relation evidence only |
| Variant 1: strict vs legacy | [variants.json](results/research_v1/variants.json): strict 224 accepted / legacy 230; 6 prediction changes (diagnostic permissive path only) |
| Variant 2: prereq vs omitted | Same file: `complete_prerequisites=False` ablation; 224 both-accepted; 0 relation changes; binary agreement 224/224; 3 rows had prerequisite insertion in the baseline |
| Stage timing | [timing.json](results/research_v1/timing.json): warm-up over all 224 accepted pairs; 5×100 repeats; parse / detect / combined stats; machine/OS/interpreter/lock/revision/input hashes/`time.perf_counter` recorded |
| Narrative from structured results | Regenerated [dataset_audit.md](dataset_audit.md) written only from `pairs`/`metrics` |
| Provenance | [manifest.json](results/research_v1/manifest.json) schema `g3.2`; frozen Section 8 input hashes match |

Binary metrics (aggregate): precision 1.000 [0.963, 1.000], recall 0.952 [0.892, 0.979],
F1 0.975, 5-way type accuracy 0.683 (71/104). Poor type agreement does not fail this
gate. Combined offline mean ≈0.70 ms per accepted pair on the recorded WSL host.

## Verification

In Ubuntu WSL, Python 3.12.13:

```bash
cd /mnt/c/Users/Dell/Projects/ibn-llm
export UV_PROJECT_ENVIRONMENT=/home/ubuntu/.venvs/ibn-llm
uv run --no-sync python scripts/run_g3.py --output docs/results/research_v1
uv run --no-sync python -m pytest -q -p no:cacheprovider --tb=short
```

**217 passed, no skips**, including [tests/test_g3_measurement.py](../tests/test_g3_measurement.py)
for omitted-prerequisite construction, matrix shape, reconciliation helpers,
`not estimable` metrics, sensitivity selection, and anomaly typing. The full 5×100
timing loop is not re-executed inside pytest.

No API calls, controller processes, root privileges, or dependency changes were
required. Existing unrelated workspace edits were preserved.

## Limits and next gate

This gate freezes benchmark accounting and diagnostic/timing evidence for the
declared profile. It does not prove universal controller conformance, adjudicate
benchmark labels as ground truth, or ship a fresh-checkout reproduction command.

Variant 2 found no relation or binary-prediction change among both-accepted rows on
this snapshot; that is a recorded ablation result, not a claim that prerequisite
completion is never material. Author-derived alternative labels remain exploratory.

G4 is next: one offline runner (`scripts/run_research_validation.py`),
`docs/REPRODUCE.md`, and deterministic reproduction from a fresh checkout with the
pinned data snapshot. Figures generated from these G3 artifacts remain G5 packaging.
