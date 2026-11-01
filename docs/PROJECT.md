# Reproducible Pairwise SDN Rule Analysis

**Updated:** 2026-10-30

**Status:** G1–G5 implemented and reviewed; the local release package is complete.

**Title:** *Reproducible Pairwise Flow-Rule Analysis Across Four SDN Controller Formats*

This is the project overview and current work tracker. [docs/RESEARCH.md](RESEARCH.md) is the authoritative research contract: it fixes the technical scope, experiment budget, acceptance criteria, and change-control rules. If an older document disagrees with that contract, the contract takes precedence.

## What this project does

Network rules decide which traffic to match and what to do with it. Two rules can overlap, send the same traffic to different places, repeat each other, or cause one rule to take precedence over another.

We are building and evaluating an offline tool that compares **exactly two rules**. It reads supported Ryu, ONOS, OpenDaylight, or Floodlight rule formats, converts them into a common representation, and explains their relationship. If it cannot interpret a rule reliably within the declared scope, it reports why.

The research contribution is a bounded study of rule normalization and measurement: which meanings the four format readers preserve, how the checker behaves, and how its answers agree or disagree with the existing IBNBench annotations. The overlap and priority logic builds on established rule-analysis methods.

An interaction flag is a reason to inspect two rules. It does not establish that the operator's intent is violated or that installing a rule would be unsafe.

## The goal and finish line

Deliver one complete research package:

- A written specification aligned with the implementation.
- Four format readers with explicit support and rejection rules.
- Independent validation against a fixed corpus.
- Results and an audit accounting for every pair in the frozen benchmark.
- One documented reproduction command and a manuscript whose claims match the evidence.

**We finish when G1-G5 pass.** Completion does not depend on perfect benchmark accuracy, improved five-way classification, live deployment, an LLM model, or conference acceptance. Lower corrected scores are valid findings; unresolved correctness defects in advertised features block completion.

The broader English-to-network automation system remains future work.

## Research questions

| Question | What we will establish |
|---|---|
| RQ1: Do supported controller encodings preserve the same rule meaning, and does the checker match an independent reference? | Correctness within the declared model and fixed validation corpus. |
| RQ2: How does the checker agree with original IBNBench labels, and what explains disagreements? | Benchmark-specific agreement, coverage, and reproducible observations about label/model differences. |
| RQ3: What do normalization and strict rejection change, and what does offline checking cost? | Two fixed diagnostic comparisons and separate parsing, checking, and combined timing measurements. |

## Fixed release scope

The exact definitions and field mappings are governed by [RESEARCH.md, Section 4](RESEARCH.md#4-fixed-technical-scope).

| Area | Included in release v1 |
|---|---|
| Inputs | Two rules, one flow entry per rule, in the four existing controller formats. |
| Context | One table per comparison; explicit or recorded switch/table assumptions. Omitted table defaults to 0 and omitted priority to 0 under the analysis profile. |
| Matches | Exact ingress port, MAC addresses, EtherType, IP protocol, TCP/UDP ports and ICMPv4 type; IPv4 hosts/CIDR prefixes; wildcard omission. |
| Actions | DROP, one OUTPUT, or one queue selection followed by one OUTPUT. Order is preserved. |
| Validation | Enforced field bounds, consistent protocol prerequisites, explicit treatment of behavior-affecting flags, and rejection of unsupported constructs. |
| Results | Parse outcome, assumptions/rejection reasons, normalized rules, packet-space relation, action equality, priority comparison, and interaction explanation. |

Missing protocol prerequisites may be completed as recorded analysis assumptions. Contradictory prerequisites are rejected. Analysis assumptions do not prove that a live controller accepts the original payload.

Priority, table, and switch identity affect behavior and remain part of the analysis. Equal-priority overlap with different actions is reported as ambiguous precedence; we do not assume a real switch resolves it by installation order.

Imbrication remains an original benchmark label. The existing exclusive-L2-field heuristic was calibrated using benchmark inspection and will not be expanded or tuned for this release. We report original-label versus canonical-explanation disagreements, without promising perfect recovery of the benchmark's five-way taxonomy.

## What we already have

The repository contains the canonical rule structure, match-space engine, four format adapters, dataset loaders, evaluation and audit code, specifications, tests, and a manuscript draft. These are a starting point; their existence does not close the new acceptance gates.

The 2026-10-10 codebase assessment found repairs needed in:

- Field bounds, implied protocol constraints, action ordering, DROP normalization, and equal-match/priority explanations.
- Strict parsing, unsupported actions and nested instructions, wrapper handling, and preservation of controller fields/context.
- Complete evaluation accounting, independent validation, audit policies, generated reports, and release packaging.

The full assessment, including deferred prototype issues, is in [RESEARCH.md, Section 5](RESEARCH.md#5-repository-assessment-as-of-2026-10-10).

The existing suite passed **102 tests with no skips** in WSL on 2026-10-10. That demonstrates current execution readiness; it does not demonstrate that the newly identified semantic defects are fixed.

## Frozen dataset and historical evidence

The release uses the existing **234-pair IBNBench FlowConflict snapshot**. Selected files and their SHA-256 hashes are fixed in [RESEARCH.md, Section 8](RESEARCH.md#8-fixed-inputs-and-reproducibility-manifest).

| Controller format | Selected file under `data/ibnbench/` | Pairs |
|---|---|---:|
| Ryu | `FlowConflict-Ryu.xlsx` | 50 |
| ONOS | `FlowConflict-ONOS.csv` | 74 |
| OpenDaylight | `FlowConflict-ODL.csv` | 60 |
| Floodlight | `FlowConflict-Floodlight.xlsx` | 50 |
| **Total** | | **234** |

Historical evaluation reported binary precision 1.000, recall 0.952, and F1 0.976 on **230 scored pairs**, with four unparseable pairs. Raw five-way type accuracy was reported as 68.6%; the later audit table reported 93.0% under adjudication. These are historical results, not validated release-v1 outcomes. Current audit prose contains conflicting percentages that must be corrected.

Strict parsing and semantic repairs may change coverage and scores. We will preserve original labels, account for rejected rows, and document disagreements neutrally. Neither detector output nor author inspection alone establishes that benchmark annotations are wrong. This is retrospective work on an already inspected dataset, not an untouched test split.

## Fixed validation and experiment budget

The release requires exactly:

- **64 canonical pair vectors**, covering the eight families defined in the research contract.
- **16 equivalent-rule fixtures in four formats:** 64 native encodings.
- **16 rejection fixtures per controller:** 64 native rejection inputs.
- **128 frozen rules and all 16,384 ordered pairs** checked against an independent interpreter over a published reduced packet universe.
- **All 234 benchmark pairs**, each assigned an explicit analyzed, malformed, unsupported, invalid-semantics, or unknown-context outcome.
- **Two diagnostic variants:** strict versus legacy permissive parsing; prerequisite-aware analysis versus omitted prerequisite completion.
- **Stage timing:** one warm-up pass, then five passes with 100 repeated evaluations per accepted pair.
- **Three generated figures:** coverage/outcomes, original-label/explanation matrix, and stage timing.

The reduced reference experiment supports finite validation, not universal controller conformance. Every valid pair inside the declared profile must be analyzed; exclusions cannot be chosen to improve scores.

Report per-controller and aggregate coverage, confusion counts, binary metrics, 95% Wilson intervals for precision/recall, and label/explanation matrices. Every disagreement and rejection must have row-level evidence. Alternative scoring remains a sensitivity analysis, with unresolved cases and author-derived decisions identified explicitly.

The detailed protocol is fixed in [RESEARCH.md, Section 6](RESEARCH.md#6-fixed-experiment-budget).

## Workplan and current status

Work proceeds in order. **G1–G5 pass local review.** The [G1 review record](G1_REVIEW.md) links implementation/specification evidence. The [G2 review record](G2_REVIEW.md) links the frozen corpus, independent finite reference, complete validation report and regression verification. The [G3 review record](G3_REVIEW.md) links the 234-row measurement/audit artifacts, diagnostic variants and stage timing. The [G4 review record](G4_REVIEW.md) links the one-command reproduction path, pinned input manifest, offline dependency split, fresh-checkout determinism check and 225-test verification with no skips. The [G5 review record](G5_REVIEW.md) links the revised manuscript, built PDF, three generated figures and claim-to-evidence map. The table summarizes the authoritative acceptance criteria in [RESEARCH.md, Section 7](RESEARCH.md#7-five-work-packages-and-acceptance-gates).

| Gate | Required deliverables | Completion condition | Status |
|---|---|---|---|
| **G1: Define and implement** | Corrected formal specification, feature matrix, canonical model, detector, four parsers, and dataset-context policy. | Definitions and executable behavior agree with the fixed profile; unsupported or unknown semantics are explicit. | **Pass - [review](G1_REVIEW.md), 2026-10-10** |
| **G2: Validate independently** | Fixed fixtures, independent reference interpreter, and `validation.json`. | Required vectors, encodings, rejections, and 16,384 reference comparisons meet their contracts; no unexplained supported-case failure or silent skip. | **Pass - [review](G2_REVIEW.md), 2026-10-10** |
| **G3: Measure and audit** | Manifest, pair outcomes, metrics, audit, diagnostic variants, timing, and generated audit report under `docs/results/research_v1/`. | All 234 rows accounted for; labels preserved; counts reconcile; required experiments recorded; every reported number traces to structured results. | **Pass - [review](G3_REVIEW.md), 2026-10-30** |
| **G4: Reproduce** | `scripts/run_research_validation.py`, `docs/REPRODUCE.md`, offline dependencies, and distributed evidence artifacts. | A fresh checkout with pinned inputs reproduces deterministic results through one command without API keys, controllers, root, or hidden local files. | **Pass - [review](G4_REVIEW.md), 2026-10-30** |
| **G5: Write and close** | Revised manuscript and PDF, generated figures, synchronized current-facing documentation, and closure record. | Claims match the evidence; each gate has artifact links and a recorded review. | **Pass - [review](G5_REVIEW.md), 2026-10-30** |

The release command is available:

```bash
uv run python scripts/run_research_validation.py --output docs/results/research_v1
```

**Closure:** the five-page manuscript, PDF, release figures and claim-to-evidence review are recorded in [G5_REVIEW.md](G5_REVIEW.md) and [RESEARCH.md, Section 10](RESEARCH.md#10-completion-and-change-control). The project owner commits the release; no commit was created during local review.

G2 validation and G3 measurement remain available separately for targeted work:

```bash
uv run --no-sync python scripts/validate_g2.py --output docs/results/research_v1
uv run --no-sync python scripts/run_g3.py --output docs/results/research_v1
```

## Development environment: WSL ready

Verified on 2026-10-10:

- Ubuntu runs under WSL 2 and can read/write the shared workspace.
- The Linux environment at `/home/ubuntu/.venvs/ibn-llm` uses Python **3.12.13**.
- `uv sync --locked --python 3.12` succeeds using that environment.
- Core imports match the dependency lock.
- Dataset hashes and row counts match the frozen snapshot.
- The existing test suite passes: **102 passed, no skips**.

The workspace's `.venv` is a Windows environment. WSL's default `python3` is 3.14.4. Use the separate Linux environment explicitly.

From PowerShell:

```powershell
wsl -d Ubuntu
```

Then inside WSL:

```bash
cd /mnt/c/Users/Dell/Projects/ibn-llm
export UV_PROJECT_ENVIRONMENT=/home/ubuntu/.venvs/ibn-llm
uv sync --locked --python 3.12
uv run --no-sync python --version
uv sync --locked --python 3.12 --group dev
uv run --no-sync python -m pytest -q -p no:cacheprovider
```

Use the same `uv run --no-sync python ...` prefix for offline development after synchronization. The base sync is sufficient for the G4 reproduction command; the dev group supplies test-only dependencies. G4 reproduction was re-verified on 2026-10-30: 225 tests passed with no skips, and the one-command path reproduced the tracked deterministic evidence. See [G4_REVIEW.md](G4_REVIEW.md). The G5 manuscript was built on 2026-10-30 as a five-page PDF from the frozen evidence; figure generation uses the optional presentation extra. See [G5_REVIEW.md](G5_REVIEW.md).

Live Ryu still fails to import through eventlet. Mininet and Open vSwitch tools are present, but live deployment is outside release v1. Windows MiKTeX provides `pdflatex`; `latexmk` requires Perl, so the release PDF was built with two `pdflatex` passes.

## Deferred work

Separate future studies may address:

- English-to-rule translation, model comparisons, prompting, RAG, and translation safety.
- Real controller installation, packet observation, rejection, transactional updates, rollback, and operational audit logs.
- Whole-rule-set safety, evolving policies, topology/reachability, and multiple-table pipelines.
- IPv6, VLAN/MPLS, arbitrary masks/ranges, general action programs, scale studies, or new datasets.
- A new interface, slide deck, or venue-specific experiments.

Existing translation, simulation, and deployment prototypes are historical/experimental code. Their limitations must not become surprise prerequisites for this release.

## Completion rules and project history

The IEEE CCNC 2027 submission was rejected. The earlier INFOCOM/CCNC dates and Week 1-7 plan are superseded. We have no new submission deadline or selected venue. Earlier detailed plans and measurements remain available in Git history and the local research records; they are not current completion criteria.

The closure record in [RESEARCH.md, Section 10](RESEARCH.md#10-completion-and-change-control) records the source revision, environment/input manifest, runner command, gate artifact links, validation results, benchmark coverage/results, and manuscript version.

New ideas go into future work. Changing the profile, dataset, controller count, validation corpus, research questions, or required experiments requires an explicit scope-change decision and a version update to the research contract. Correctness repairs within the fixed scope are ordinary work.

**The finish line stays fixed: a validated bounded checker, an honest account of every frozen benchmark pair, reproducible evidence, and a manuscript that claims exactly that.**
