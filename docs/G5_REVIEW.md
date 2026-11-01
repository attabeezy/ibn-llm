# G5 write-and-close review

**Reviewed:** 2026-10-30  
**Decision:** G5 passes local manuscript and closure review. G1-G5 are complete.  
**Source:** working tree based on `8eb5e62789cce4719ea1a879415b77845a27b606`; no release commit was created in this session.

## Acceptance evidence

| Requirement | Evidence and outcome |
|---|---|
| Revised manuscript | [`docs/ieee-submission/main.tex`](ieee-submission/main.tex) is rewritten around the frozen G3 evidence. It removes the old LLM-translation, live-actuation, 100% recall, adjudicated-tier, and cross-paper speedup claims. Translation and deployment are explicitly outside the paper's evidence. |
| Built PDF | [`docs/ieee-submission/main.pdf`](ieee-submission/main.pdf) was rebuilt from the revised source: 5 pages, no errors, no overfull boxes, two non-blocking underfull-box warnings. |
| Three evidence figures | [`scripts/make_release_figures.py`](../scripts/make_release_figures.py) reads only `metrics.json`, `timing.json`, and `pairs.csv` and writes `figures/fig_release_coverage.png`, `figures/fig_release_label_matrix.png`, and `figures/fig_release_timing.png`. |
| Synchronized current-facing docs | [`README.md`](../README.md) and [`docs/PROJECT.md`](PROJECT.md) now report G1-G5 complete, the final manuscript/PDF, the three release figures, and the closure record. |
| Closure record | [`docs/RESEARCH.md`, Section 10](RESEARCH.md#10-completion-and-change-control) records the release revision, environment/input manifest, runner command, gate links, validation totals, benchmark results, and manuscript/PDF version. |
| Claim-to-evidence review | Table 1 below maps every quantitative claim in the manuscript to a G2/G3 artifact or a named reproduction result. |

## Reproduced results used by the manuscript

- G2: 64/64 vectors, 64/64 equivalent encodings, 64/64 rejections, 16,384/16,384 ordered reference pairs.
- G3: 234 pairs; 224 analyzed; 10 rejected (5 malformed, 4 unsupported, 1 invalid semantics); 0 unknown context.
- Binary agreement with original labels: TP 99, FP 0, TN 120, FN 5; precision 1.000 [0.963, 1.000], recall 0.952 [0.892, 0.979], F1 0.975.
- Five-way label agreement: 0.683 (71/104).
- Anomaly flags: 42/234 (A=10, B=5, C=1, D=15, E=10, F=1; 192 unflagged).
- Variant 1: strict 224 accepted/10 rejected, legacy 230/4, 6 changed predictions.
- Variant 2: 3 prerequisite insertions, 0 relation changes, 224/224 binary agreement.
- Timing: parse mean 0.724 ms, detection mean 0.047 ms, combined mean 0.772 ms; 5 passes x 100 repeats per accepted pair.
- Reproduction: one-command run passed; full offline suite passed 225 tests with no skips.

## Claim-to-evidence map

| Manuscript claim | Evidence |
|---|---|
| 64 vectors, 64 encodings, 64 rejections, 16,384 ordered pairs pass | `docs/results/research_v1/validation.json`; `docs/G2_REVIEW.md` |
| 234 pairs, 224 analyzed, 10 rejected, 0 unknown context | `metrics.json`, `pairs.csv`; `docs/results/research_v1/manifest.json` |
| Precision 1.000 [0.963, 1.000], recall 0.952 [0.892, 0.979], F1 0.975 | `metrics.json` aggregate block |
| Five-way label agreement 0.683 (71/104) | `metrics.json` aggregate block; label/explanation matrix |
| Five binary false negatives have disjoint match spaces | `pairs.csv` outcome/relation rows; `audit.csv` Category B rows |
| 42 anomaly flags and category counts | `audit.csv`; `docs/dataset_audit.md` Section 4 |
| Model-compatible subset 223; precision 1.000, recall 0.951, F1 0.975, type 0.689 (71/103) | `metrics.json` `sensitivity.model_compatible_subset` |
| 25 exploratory alternative labels | `metrics.json` `sensitivity.alternative_labels` |
| Strict versus legacy: 224/10, 230/4, 6 changed predictions | `variants.json` `variant_1_strict_vs_legacy` |
| Prerequisite ablation: 3 insertions, 0 relation/binary changes | `variants.json` `variant_2_prereq_aware_vs_omitted` |
| Timing values and 5 x 100 protocol | `timing.json`; `docs/results/research_v1/manifest.json` |
| One-command reproduction and 225 tests | `scripts/run_research_validation.py`; `docs/G4_REVIEW.md`; final local run |

## Verification commands

Figure generation (requires the presentation extra for `matplotlib`):

```bash
uv sync --locked --python 3.12 --extra presentation
uv run --no-sync python scripts/make_release_figures.py
```

Manuscript build (Windows MiKTeX 26.5; `latexmk` was unavailable because Perl is
not installed, so `pdflatex` was run twice for cross-references):

```powershell
pdflatex -interaction=nonstopmode -halt-on-error main.tex
pdflatex -interaction=nonstopmode -halt-on-error main.tex
```

Full offline suite:

```bash
uv sync --locked --python 3.12 --group dev
uv run --no-sync python -m pytest -q -p no:cacheprovider
```

The final suite run passed 225 tests with no skips. The PDF build produced no
errors and no overfull boxes. The two underfull-box warnings are typographic and
do not affect content or references.

## Limits recorded in the manuscript

The paper states that the evidence covers one frozen 234-pair snapshot, one host,
one marked finite corpus, and original benchmark annotations that are not
independently adjudicated. It states that the ODL context tokens are a dataset
assumption, that Imbrication is not uniquely determined by canonical semantics,
and that pairwise checking is not whole-network verification. Translation, live
controller installation, and packet-level operational validation are explicitly
outside the paper. The manuscript does not claim universal controller conformance
or deployment safety.

## Closure

G5 closes the local research package. The authoritative status and closure record
are in [`docs/RESEARCH.md`](RESEARCH.md). The release is complete when these files
are committed by the project owner; this review does not create a commit.
