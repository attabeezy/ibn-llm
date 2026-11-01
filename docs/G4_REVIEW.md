# G4 reproduce review

**Reviewed:** 2026-10-30  
**Decision:** G4 passes local reproduction review. G5 was completed subsequently on 2026-10-30; see [G5_REVIEW.md](G5_REVIEW.md).  
**Source:** working-tree changes based on `8eb5e62789cce4719ea1a879415b77845a27b606`;
no new commit was created. G5 records the final release revision.

## Acceptance evidence

| Requirement | Evidence and outcome |
|---|---|
| One runner | [`scripts/run_research_validation.py`](../scripts/run_research_validation.py) runs G2, then G3, then checks deterministic evidence. `--output` defaults to `docs/results/research_v1`. |
| Documented fresh-checkout path | [`docs/REPRODUCE.md`](REPRODUCE.md): environment, pinned input retrieval, one command, expected results, determinism rules, tests, and troubleshooting. |
| Bounded offline dependencies | [`pyproject.toml`](../pyproject.toml): base dependencies are `pandas` and `openpyxl`; LLM, controller, and presentation packages are optional extras. The reproduction path imports none of them. |
| Pinned inputs and input manifest | [`docs/results/research_v1/inputs.json`](results/research_v1/inputs.json): upstream revision `5d5a2377673893dc8a6585346e64272da43a54fc`, selected filenames, row counts, and SHA-256 hashes. The four upstream bytes were fetched and matched before review. |
| Missing/hash-mismatched inputs fail clearly | Preflight raises a named failure with the file path and expected/actual hash before G2 or G3 analysis begins. Covered by `tests/test_reproduction.py`. |
| Deterministic outcomes/counts reproduce | The runner compares regenerated `pairs.csv`, `metrics.json`, `audit.csv`, and `variants.json` against the tracked baseline. The final run matched all four. |
| No keys, API calls, controllers, root, or hidden local files | Reproduction imports no LLM/controller modules and uses no network service. Data files are the only required external inputs and are hash-pinned. |
| One-command run | `uv run python scripts/run_research_validation.py --output docs/results/research_v1` completed with exit code 0. |

## Reproduced results

- G2: 64/64 vectors, 64/64 encodings, 64/64 rejections, 16,384/16,384 reference pairs.
- G3: 234 pairs; 224 analyzed; 10 rejected (5 malformed, 4 unsupported, 1 invalid semantics); 0 unknown context.
- Binary: precision 1.000, recall 0.952, F1 0.975 on 224 scored pairs.
- Five-way type accuracy: 0.683 (71/104).
- Audit: 42 anomaly rows with original payloads.
- Variant 1: 224 strict accepted versus 230 legacy accepted; 6 diagnostic prediction changes.
- Variant 2: 224 both-accepted; 0 relation changes; 224/224 binary agreement.
- Timing: full warm-up + 5 passes x 100 repeats per accepted pair; machine/timing fields may vary by host.

## Verification

In Ubuntu WSL, Python 3.12.13:

```bash
cd /mnt/c/Users/Dell/Projects/ibn-llm
export UV_PROJECT_ENVIRONMENT=/home/ubuntu/.venvs/ibn-llm
uv sync --locked --python 3.12
uv run --no-sync python scripts/run_research_validation.py --output docs/results/research_v1
uv sync --locked --python 3.12 --group dev
uv run --no-sync python -m pytest -q -p no:cacheprovider --tb=short
```

The full suite passed **225 tests with no skips**. The G4 reproduction command
completed with the deterministic baseline check intact. A separate fresh-checkout
copy containing only non-ignored project files plus the four pinned inputs, with
no `.git` directory, also ran the documented command successfully. Its base
environment installed six packages (`pandas`, `openpyxl`, and transitive
dependencies), confirming that the LLM/controller/presentation extras are not on
the reproduction path.

No API calls, controller processes, root privileges, or dependency changes were
required by the runner. Existing unrelated workspace edits were preserved.

## Limits and next gate

G4 proves that the release evidence is reproducible from the pinned snapshot and
the tracked fixtures. It does not add new scientific results, adjudicate benchmark
labels, or establish universal controller conformance. Timing values remain
machine-dependent by design.

G5 followed G4: the manuscript was revised against the frozen G3 evidence, the
three required figures were generated, the PDF was built, claims beyond the
evidence were removed, and the closure record was written. See
[G5_REVIEW.md](G5_REVIEW.md).
