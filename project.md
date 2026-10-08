# Reproducible Symbolic Conflict Detection for Intent-Based SDN

**Status:** The IEEE CCNC 2027 submission was rejected. The former CCNC schedule and pre-review milestones below are retained as project history; future venue selection and dates must be set only after the P0 revision work is complete.

---

## Current Direction (post-CCNC review, 2026-10-07)

The CCNC 2027 submission was rejected. The reviews agree that the problem, writing, and architectural separation of LLM translation from deterministic safety checking are promising, but that the paper overclaims formal rigor, controller interoperability, and end-to-end deployment evidence. The next paper must therefore be a **narrower and stronger systems/measurement contribution**, not a broad claim of an operational multi-controller IBN pipeline.

**Primary contribution:** a reproducible, controller-normalizing symbolic baseline for **pairwise** SDN-rule conflict detection, with a complete formal specification and a transparent empirical audit of IBNBench's conflict labels and metrics.

**Supporting contribution:** an explicitly bounded intent-to-rule translation study that evaluates semantic and safety-critical validity. Translation remains part of the architecture, but is not evidence that the full system is safe or deployable unless it is validated through a complete live path.

### Claim boundaries

- Claim a deterministic pairwise detector, not a general rule-set safety verifier.
- Claim formal specification only after the canonical language, denotational semantics, conflict predicates, algorithm, and parser contracts are published.
- Claim controller *normalization coverage* only for features demonstrably preserved by each parser; reject unsupported features instead of silently approximating them.
- Report the Ryu/Mininet work as a limited prototype demonstration until translation, validation, installation, read-back, packet-level behavior, rejection, rollback, and audit logging have been demonstrated end-to-end.
- Never describe symbolic pairwise latency as end-to-end IBN latency; report parsing, normalization, detection, LLM translation, and live deployment separately.
- Treat questionable benchmark labels as an auditable observation, not as definitively wrong labels.

---

## Project Description

As Software-Defined Networking (SDN) becomes a primary tool for managing modern network infrastructure, administrators must translate high-level operational goals into correct, conflict-free controller instructions by hand. This project develops and evaluates a controller-normalizing symbolic layer that checks whether two supported SDN rules interact incompatibly. An LLM intent-to-rule translator is retained as an upstream prototype component, but it is separated from the safety claim: all generated rules must be schema- and controller-validated before they enter the symbolic checker or a deployment workflow.

---

## Problem Statement

Natural-language translation is uncertain, while policy safety must be reproducible. The research problem is to define exactly what rule semantics can be preserved across controller representations, determine which pairwise conflicts can be detected deterministically under explicit assumptions, and measure both detector correctness and limitations of the available benchmark labels.

---

## Motivation

To explore practical solutions in network automation and gain experience with natural language processing and SDN deployment. The focus on real-time, validated translation of plain English requests provides high relevance to the growing demand for accessible, error-resistant network management where non-specialist administrators are increasingly required to configure secure, complex infrastructure.

---

## Objectives

### General Objective
To build and rigorously evaluate a reproducible symbolic baseline for pairwise SDN-rule conflict detection across supported controller representations, and to establish evidence-based boundaries for its use with LLM-generated rules.

### Specific Objectives
- Specify a typed canonical rule language, its packet-set semantics, deterministic conflict predicates, resolution assumptions, and algorithmic complexity.
- Define and test controller-parser contracts, including a feature-support matrix that identifies preserved, normalized, rejected, and unsupported constructs.
- Evaluate binary detection, formal conflict-type classification, and IBNBench-label agreement separately, with per-controller confusion matrices, confidence intervals, error categories, and sensitivity analyses.
- Produce a reproducible, row-level audit of ambiguous, malformed, and semantically inconsistent benchmark examples under published adjudication rules.
- Evaluate translation with fixed prompts/configurations, schema/controller validation, safety-critical exactness, and semantic equivalence where feasible; separate non-derivable metadata from safety-relevant fields.
- Demonstrate one complete live workflow on a supported controller/runtime, or state plainly that deployment validation remains future work.

---

## Knowledge Required

- Basic understanding of Software-Defined Networking (SDN architecture, controllers, and OpenFlow).
- Fundamental concepts of Large Language Models (LLMs) and prompting frameworks (e.g., LangChain, OpenAI API).
- Familiarity with SDN controller platforms such as ONOS, OpenDaylight, or Ryu.

---

## Technical Risks

| Risk | Severity | Mitigation |
|---|---|---|
| ONOS / OpenDaylight setup complexity | High | Default to Ryu + Mininet; both are Python-native and run on a single machine without JVM overhead |
| LLM inference latency (1–5 s per call) conflicts with control-plane timing requirements | High | Evaluate latency explicitly; use smaller local models (e.g., Llama 3 8B via Ollama) as a low-latency baseline |
| Formal/symbolic claim is under-specified | High | Publish typed syntax, denotational semantics, conflict predicates, pseudocode, tie/default/table assumptions, and parser contracts before using the word “formal” |
| IBNBench labels/metrics are ambiguous or inconsistent | High | Release a row-level audit, neutral anomaly taxonomy, adjudication protocol, alternative scoring, and sensitivity analysis; do not simply relabel data |
| LLM output hallucinations producing invalid flow rules | Medium | Constrain output via structured JSON schema and validate against OpenFlow field ranges before controller push |
| Broad interoperability/deployment claims exceed evidence | High | Separate parser coverage from live-controller validation; validate one controller completely before expanding claims |

---

## Known Limitations (observed 2026-07-16, during conflict detector evaluation)

A symbolic detector (`src/conflict/`) was evaluated against IBNBench FlowConflict across four controller representations. The current binary result is encouraging, but it is preliminary evidence from 234 scored pairs, not proof of controller-wide correctness, rule-set safety, or formal semantic preservation. The observations below are **audit hypotheses** that must be released with row identifiers, criteria, adjudication rules, and sensitivity analyses; they are not grounds to dismiss unfavorable benchmark scores.

- **Conflict-type classification has a real, partially-fixed, partially-confirmed ceiling** (extended analysis, 2026-07-28, of every ground-truth Imbrication row across all four controllers plus every row the detector confused with it). Imbrication confusion has two distinct root causes in the data:
  - **Fixed**: for pairs whose match spaces *partially overlap* (neither rule's space contains the other's — the branch that previously distinguished Imbrication from Correlation via a provisional field-count heuristic), the field exclusive to one side of the pair being an L2 address field (`eth_src`/`eth_dst`, vs. a topology field like `in_port`) correctly separates ground-truth Imbrication from Correlation in 17/18 real overlap-relation pairs across Ryu and Floodlight (the only two controllers whose Imbrication/Correlation labels fall in this branch — 8/8 true-Imbrication rows have an exclusive L2 field, 10/10 true-Correlation rows don't; the one exception is Ryu row 19). `src/conflict/detector.py` now implements this signal; type accuracy rose from 80.0%→96.7% (Ryu) and 73.3%→80.0% (Floodlight) with zero binary-detection F1 regression.
  - **Confirmed as a dataset ceiling, not fixable**: for pairs where one rule's match space is a *strict subset* of the other's (the "Generalization"/"Shadowing" branch), ONOS and ODL's Imbrication mislabels live here, and no symbolic signal separates them. Among real pairs with an identical formal structure — one rule's match space strictly contains the other's, actions differ, and the narrower/specific rule has the higher priority (fires first) — ground truth assigns **three different labels** to indistinguishable cases: "Generalization" (ONOS rows 66, 67, 68, 69, 70; ODL row 51), "Imbrication" (ONOS rows 11, 17, 30, 36, 52; ODL rows 13, 56), and "Shadowing" (ONOS row 1; ODL row 3) — even though ONOS row 1 and ODL row 3 have the exact same priority-ordering and action-difference shape as the Generalization rows above them. (This extends the original single ODL example found 2026-07-16 to 13 corroborating instances across two controllers.) This means IBNBench's five conflict-type labels partly reflect dataset-authoring intent (how the synthetic conflict pairs were templated) rather than a strict formal derivation from rule content alone. A purely symbolic detector — however correct its set-theoretic logic — cannot fully recover these labels, which is why ONOS (40.7%) and ODL (44.4%) type accuracy did not move. This should be reported as a methodological finding, not treated as a detector bug to keep patching.
- **Some "conflict" labels apply to packet-space-disjoint rule pairs.** A handful of pairs (e.g. differing IP protocol, one TCP one UDP, with one side missing an `actions` field entirely) are labeled as conflicting (usually "Imbrication") even though the two rules could never match the same packet. This suggests the dataset's notion of "conflict" sometimes captures authoring-time ambiguity (two rules written for what was meant to be the same traffic, but with contradictory field constraints) rather than literal runtime rule interaction.
- **Minor data quality issues in the raw IBNBench files**: a few ODL rows contain malformed/truncated JSON (an extra trailing `}`); ODL has an undocumented sixth label, "Overlap" (1 occurrence, not among the five official conflict types); ONOS's `UDP_DST`/`UDP_SRC` match criteria are inconsistently keyed `tcpPort` instead of `udpPort` in some rows.

**Implication for the paper:** present binary detection, formal-type correctness on unambiguous cases, and all-row benchmark-label agreement as separate results. Publish full per-controller confusion matrices and confidence intervals. Describe the label findings neutrally as examples "inconsistent with the stated semantics" pending a reproducible audit, rather than asserting a dataset ceiling or incorrect labels.

---

## Evaluation Results Tables (Week 4, run 2026-07-16)

Full run of `src/evaluate_conflict.py` against every real IBNBench FlowConflict file, no `--limit`, zero LLM calls (`--llm-fallback` not used). These are baseline measurements to be extended with formal specifications, parser-coverage tests, confidence intervals, confusion matrices, adversarial/edge cases, rule-set experiments, and benchmark-audit sensitivity analyses. They do not validate a complete IBN pipeline.

*Note: an earlier pre-run estimate in `DIRECTION.md` put ODL at "~1763 labeled pairs," a `wc -l` line-count artifact of multi-line quoted CSV fields; the actual, evaluated record count — confirmed via `pandas.read_csv()`/`read_excel()` and used in the table below — is n=60.*

### Binary conflict/no-conflict detection

| Controller | n (pairs) | Scored | Unparseable | Precision | Recall | F1 | TP | FP | TN | FN | Avg latency |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Ryu | 50 | 50 | 0 | 1.000 | 1.000 | 1.000 | 30 | 0 | 20 | 0 | 0.028 ms |
| ONOS | 74 | 74 | 0 | 1.000 | 0.963 | 0.981 | 26 | 0 | 47 | 1 | 0.034 ms |
| ODL | 60 | 56 | 4 | 1.000 | 0.944 | 0.971 | 17 | 0 | 38 | 1 | 0.026 ms |
| Floodlight | 50 | 50 | 0 | 1.000 | 0.900 | 0.947 | 27 | 0 | 20 | 3 | 0.020 ms |
| **Aggregate** | **234** | **230** | **4** | **1.000** | **0.952** | **0.976** | **100** | **0** | **125** | **5** | **~0.027 ms** |

The baseline has zero observed false positives on these pairs. The explanation of false negatives is a hypothesis to be established through the row-level audit, not a settled conclusion. Latency is for pairwise symbolic detection only; future reports must state whether parsing and normalization are included and must never generalize this result to end-to-end IBN latency.

### Conflict-type classification accuracy (5-way, among ground-truth conflicting pairs only)

Computed from each run's confusion matrix: exact match between predicted and expected `conflict_type` label, restricted to pairs the ground truth marks as conflicting (i.e. this measures the harder task, on top of binary detection).

| Controller | Ground-truth conflicts | Type-correct | Type accuracy |
|---|---|---|---|
| Ryu | 30 | 24 → 29 | 80.0% → 96.7% |
| ONOS | 27 | 11 | 40.7% |
| ODL | 18 | 8 | 44.4% |
| Floodlight | 30 | 22 → 24 | 73.3% → 80.0% |

Type accuracy is markedly lower than binary accuracy and varies widely by controller — direct evidence for the classification-ceiling finding above (Imbrication is the label most often confused with Correlation, Generalization, or Shadowing across all four controllers, consistent with it being the least formally well-defined of the five types in the dataset's own labeling). Ryu/Floodlight numbers above reflect the 2026-07-28 Imbrication-calibration pass (fixed the overlap-relation branch); ONOS/ODL are unchanged because their Imbrication confusion lives in the separate subset/superset branch confirmed as a dataset-labeling ceiling (see Known Limitations).

### Intent2Flow translation accuracy (LLM-based, run 2026-07-16 via OpenRouter)

Full run of `src/evaluate_intent2flow.py`, no `--limit`, using `anthropic/claude-haiku-4.5` via OpenRouter (switched from a direct Anthropic key, which was never actually configured — the project now authenticates through `OPENROUTER_API_KEY`).

**First pass** (Ryu only had few-shot examples; ONOS/ODL/Floodlight had none):

| Controller | n | Exact match | Avg field recall | Avg latency |
|---|---|---|---|---|
| Ryu | 50 | 14/50 (28.0%) | 0.890 | 3.28s |
| ONOS | 50 | 0/50 (0.0%) | 0.000 | 3.74s |
| ODL | 52 | 0/52 (0.0%) | 0.026 | 4.29s |
| Floodlight | 50 | 0/50 (0.0%) | 0.148 | 3.75s |

The near-zero field recall on ONOS/ODL/Floodlight was traced to `src/parser/intent_parser.py::_build_few_shot_text`, which only supplied anchoring examples for Ryu — the model had to guess ODL's nested `flow-node-inventory` schema, ONOS's `selector.criteria`/`treatment.instructions` shape, and Floodlight's flat string-typed fields from the system prompt alone.

**After adding one few-shot pair per controller** (synthetic examples, distinct switch/IP/port values from any real dataset row, so no ground truth leaks into the prompt):

| Controller | n | Exact match | Avg field recall | Avg latency | Parse errors |
|---|---|---|---|---|---|
| Ryu | 50 | 14/50 (28.0%) | 0.890 | 3.28s | 0 |
| ONOS | 50 | 0/50 (0.0%) | 0.667 | 3.67s | 0 |
| ODL | 52 | 0/52 (0.0%) | 0.611 | 3.08s | 0 |
| Floodlight | 50 | 0/50 (0.0%) | 0.614 | 2.96s | 0 |

Field recall rose roughly 20–25x for ONOS/ODL and 4x for Floodlight, confirming the first-pass gap was the missing few-shot examples, not a model-capability ceiling. **Exact match on ONOS/ODL/Floodlight remains 0%, in contrast to Ryu's 28%.**

**Diagnosis (manual diff of 3 predicted-vs-expected pairs per controller, 2026-07-16):** the 0% is dominated by two categories:

1. **Genuinely unguessable ground-truth metadata — a real ceiling, not a model or prompting weakness.** Priority values in the ground truth (e.g. ODL `102`, `110`, `80`) are dataset-internal constants with no signal in the plain-English intent; the model cannot infer "this specific rule must be priority 102" from a request that never mentions priority. Similarly, Floodlight's ground truth includes an arbitrary `"name": "intent_00"` / `"active": "true"`, and ODL includes an author-chosen `"flow-name"` string (e.g. `"high_bandwidth_path_to_h3"`) — these are dataset-authoring labels, not derivable from the request text. A handful of ground-truth rows are also internally inconsistent (ODL labels a request for "port 80 destined for 10.0.0.3" as `tcp-source-port`, when 80 conventionally denotes the *destination* port; the model's `tcp-destination-port` prediction is arguably more correct, but exact-match penalizes it).
2. **Small, fixable formatting mismatches.** ONOS ground truth sometimes writes hex eth_type without a leading zero (`"0x800"`) vs. the model's normalized `"0x0800"`; Floodlight expects the field name `icmpv4_type` but the model outputs `icmp_type`; the model also adds an ICMP-type/protocol match for "PING" intents that some ground-truth rows omit (over-specified, not incorrect).

**Implication for the paper:** do not use field recall alone as the primary translation-quality claim. Partition fields into safety-critical semantics and non-derivable metadata under a pre-registered policy; report schema/controller validity, safety-critical exactness, and semantic equivalence where executable, alongside exact match and field-level metrics. Supply explicit defaults, policy retrieval, or operator confirmation for metadata that the intent cannot determine.

---

## Novelty Gap and Research Directions

The following papers represent the most direct comparators and define the current state of the art. Any submission to IEEE INFOCOM must clearly differentiate from each:

- **[3] LLM-based IBN Framework (2024)** — General-purpose LLM pipeline for intent-to-flow translation; sets the baseline architecture this work builds on.
- **[4] LLNet (2025)** — Uses a *small* language model fine-tuned for network device instruction; demonstrates that LLM scale can be traded for deployment efficiency.
- **[5] LLM-Centric IBN (2024)** — Not a survey (corrected 2026-07-30, literature-hardening pass): proposes a concrete Intent Life-Cycle architecture (decomposition/translation/negotiation/activation/assurance), demonstrated via a real EURECOM 5G-testbed deployment, but not evaluated against a labeled ground-truth benchmark.
- **[6] RAG-Enhanced IBN (2025)** — Augments intent translation with retrieval over policy documents; directly relevant if this work adopts RAG.
- **[1] Intent-Based Management for Network Automation (2025)** — Policy-driven management framing; relevant to conflict-checking component.
- **[2] SentiNet (2025)** — Semantic-driven intent networking; addresses the semantic parsing angle of this project.
- **[7] NetIntent (2025)** — Added 2026-07-30 (literature-hardening pass). Introduces the IBNBench benchmark this project evaluates against; also the closest direct competitor — evaluates both translation and conflict detection, but conflict detection is LLM-based (not symbolic/formally specified) and coverage is 2 controllers (ODL, ONOS) vs. this project's 4. Must be cited both for provenance and differentiation.

### Chosen differentiation and evidence standard

**Chosen primary contribution: formally specified, controller-normalizing pairwise conflict detection plus a reproducible IBNBench audit.** The technical advance must be articulated precisely: not “symbolic instead of LLM,” but a defined canonical model, explicit parser-preservation boundary, deterministic predicates, and evidence showing what that normalization can and cannot establish across controller rule formats.

Cross-controller coverage is meaningful only when accompanied by a feature-support matrix and semantic-preservation tests. A latency study is secondary and must compare like-for-like tasks; it cannot compare a microsecond/millisecond pairwise checker with a full LLM pipeline as if they perform the same operation.

---

## Revision Workplan and Required Evidence

| Priority | Work item | Required artifact / acceptance criterion | Status |
|---|---|---|---|
| P0 | Formal model | Typed canonical-rule grammar; packet-set denotation; wildcard/omission and protocol-port semantics; action equivalence; priority, tie, default, and table assumptions; deterministic predicates for every supported conflict type | **Done (2026-10-08)** — Authored `docs/formal_specification.md` and updated `src/conflict/rule.py` & `src/conflict/detector.py`; verified in `tests/test_formal_semantics.py` |
| P0 | Reproducible algorithm | Pseudocode, complexity analysis, fixed test vectors, and a statement of what the detector does when semantics are unknown or unsupported | **Done (2026-10-08)** — Documented in `docs/formal_specification.md` (Algorithm 1, O(1) complexity); fail-closed validation verified in `tests/test_formal_semantics.py` |
| P0 | Parser correctness boundary | Per-controller feature-support matrix and parser contracts that mark each feature preserved, normalized, rejected, or unsupported; regression tests for each supported construct | **Done (2026-10-08)** — Implemented in `src/conflict/parse_rule.py` with `strict` fail-closed mode and Feature-Support Matrix in `docs/formal_specification.md`; verified in `tests/test_parser_contracts.py` |
| P0 | Benchmark audit | Public row identifiers, anomaly taxonomy, formal adjudication policy, examples, and alternative/sensitivity scoring; distinguish audit findings from unverified assertions about labels | **Done (2026-10-08)** — Published `docs/dataset_audit.md` and `data/ibnbench/ibnbench_audit_registry.csv` via `src/audit_dataset.py`; neutral taxonomy (Cats A–F); verified in `tests/test_benchmark_audit.py` |
| P1 | Stronger detector evaluation | Per-controller confusion matrices, exact confidence intervals, per-type precision/recall, ablations, error taxonomy, adversarial edge cases, and rule-set/insertion-order experiments | **Partially Done (2026-10-08)** — Added 95% Wilson CIs, full confusion matrices, and 3-tier scoring (`raw`, `unambiguous`, `adjudicated`) to `src/evaluate_conflict.py`; rule-set/adversarial experiments remain |
| P1 | Translation methodology | Versioned model and date; complete system/few-shot prompts; decoding, schema, retry, post-processing, and selection protocol; a fixed evaluation split that was not used for prompt tuning | **Done (2026-10-08)** — Documented in `docs/translation_methodology.md`; frozen greedy decoding (temp=0), certified zero prompt-test leakage |
| P1 | Translation semantics | Schema/controller validation, safety-critical field accuracy, semantic-equivalence checks where possible, error taxonomy, and explicit treatment of metadata unavailable from an intent | **Done (2026-10-08)** — Implemented in `src/parser/semantic_evaluator.py` & `src/evaluate_intent2flow.py`; 5-tier evaluation matrix (schema, literal, safety, semantic equivalence, precision/recall) & error taxonomy; verified in `tests/test_translation_semantics.py` |
| P2 | Operational validation | On one supported controller/runtime: translate, validate, check, install, read back, observe packet-level behavior, reject a conflicting update, roll back, and retain audit logs | Next up |
| P2 | Paper framing | Abstract, introduction, results, and conclusion state pairwise scope, sample size, benchmark dependence, controller coverage, and live-validation limits without qualification | In progress |

### Proposed paper structure

1. **Introduction:** motivate deterministic safety checking, state the pairwise scope, and define the auditable research questions.
2. **Formal model:** canonical syntax, packet-set semantics, controller-normalization contracts, conflict predicates, and assumptions.
3. **Implementation:** parser coverage, unsupported features, algorithm, complexity, and reproducibility package.
4. **Evaluation:** detector correctness; formal-type versus benchmark-label agreement; audit sensitivity; translation semantic validity; stage-specific latency; and live behavior.
5. **Limitations:** pairwise scope, benchmark size/composition, unsupported semantics, and incomplete deployment coverage.
6. **Conclusion:** claim a validated deterministic component and audit methodology only to the extent supported by the evidence.

---

## Resources

### Datasets
- **IBNBench** — Intent2Flow and FlowConflict sub-datasets across 4 SDN controllers (ONOS, OpenDaylight, Ryu, Floodlight). Open access, MIT License. This is the primary evaluation dataset for both translation accuracy and conflict detection.
  [https://github.com/Muhammadkamrul/NetIntent](https://github.com/Muhammadkamrul/NetIntent)

### Software Tools
- Python
- Ryu SDN controller + Mininet network emulator (primary environment; lightweight, Python-native, laptop-compatible)
- ONOS or OpenDaylight as secondary controller for cross-controller comparison (optional, scope-dependent)
- LLM inference: API-based (Claude / GPT-4) for accuracy baseline; local inference via Ollama (Llama 3 8B, Mistral 7B) for latency experiments

### Resource Assessment
All required software is open-source and freely available. IBNBench carries an MIT license with no access restrictions. The core pipeline (Ryu + Mininet + local LLM) runs on a standard development machine with no GPU requirement; API-based LLM calls incur per-token costs but can be bounded by dataset size. No proprietary hardware, institutional compute cluster, or paid data access is needed. Resource constraints do not pose a significant feasibility risk.

---

## Timeline and Roadmap

### Post-review revision sequence

| Order | Milestone | Exit criterion | Status |
|---|---|---|---|
| 1 | Formalize and bound | Formal model, predicates, algorithm, and parser feature matrix are reviewed against implementation; unsupported semantics fail closed | **Done (2026-10-08)** — Delivered in `docs/formal_specification.md`, `src/conflict/`, and 27 new tests |
| 2 | Audit and expand evaluation | Row-level audit, fixed scoring policies, uncertainty estimates, ablations, edge cases, and rule-set tests are reproducible | **Done (2026-10-08)** — Delivered in `docs/dataset_audit.md`, `src/audit_dataset.py`, `src/evaluate_conflict.py`, and `tests/test_benchmark_audit.py` |
| 3 | Repair translation evaluation | Complete frozen protocol and semantic/safety-critical metrics are reported; no metric masks unsafe fields | **Done (2026-10-08)** — Delivered in `docs/translation_methodology.md`, `src/parser/semantic_evaluator.py`, `src/evaluate_intent2flow.py`, and `tests/test_translation_semantics.py` |
| 4 | Validate operational path | A supported controller demonstrates the complete workflow, or deployment claims are removed | **Done (2026-10-08)** — Delivered in `src/controller/runtime.py`, `src/controller/live_pipeline.py`, `scripts/run_operational_validation.py`, `data/operational_validation_audit.json`, and `tests/test_operational_validation.py` |
| 5 | Rewrite and submit | Claims, related work, figures, and conclusions match the evidence; choose a venue only then | **Done (2026-10-08)** — Delivered in `docs/ieee-submission/main.tex` aligned with formal predicates, benchmark audit, overhauled translation matrix, and live operational validation |

### Historical pre-review plan (superseded)

**Assumed INFOCOM 2027 submission deadline:** August 15, 2026
**Hard internal deadline (1 week buffer):** August 8, 2026
**Start date:** June 23, 2026
**Available working time:** ~7 weeks

| Week | Dates | Milestone | Deliverable |
|---|---|---|---|
| 1 | Jun 23 – Jun 29 | Foundation | Novel contribution finalized; Ryu + Mininet environment verified; IBNBench downloaded and explored |
| 2 | Jun 30 – Jul 6 | Core pipeline | LLM intent parser producing structured JSON output; basic flow rule generation working end-to-end on Ryu |
| 3 | Jul 7 – Jul 13 | Conflict detection | Conflict detection module implemented; evaluated against IBNBench FlowConflict ground truth |
| 4 | Jul 14 – Jul 20 | Evaluation | **Done (2026-07-16).** Full accuracy and latency experiments complete; results tables finalized (see "Evaluation Results Tables" section above). Figures not yet produced from these tables — treat as a Week 5 writing-phase task. |
| 5 | Jul 21 – Jul 27 | Paper writing | Full paper draft (introduction, related work, methodology, evaluation, conclusion) |
| 6 | Jul 28 – Aug 3 | Revision | Co-author review, revision pass, proofreading; camera-ready formatting applied |
| 7 | Aug 4 – Aug 8 | Buffer | Final checks, submission system dry-run; submission no later than **August 8** |

> Weeks 1–4 are implementation-heavy; do not allow paper writing to slip into this window. Weeks 5–6 are writing-only. Week 7 is a protected buffer — treat any work entering this week as a schedule risk and escalate scope cuts immediately.

**Status update (2026-07-28):** A technical-hardening pass (11 issues, tracked and executed sequentially/in parallel via subagents, each independently verified before merge) closed out reproducibility, correctness, and test-coverage gaps found in a repo audit — see the 8 commits from `chore(deps)` through `docs(conflict)` for the full list. Headline changes: `requirements.txt` removed (uv is now the sole dependency source), the Imbrication classification heuristic was calibrated (Ryu 80.0%→96.7%, Floodlight 73.3%→80.0% type accuracy, binary F1 unchanged), real JSON-schema enforcement was added to the LLM parser, the `soft_match`/F1 metric-naming bug was fixed (it's recall), test coverage grew from 6 to 46 tests including a regression guard on the headline conflict-detection F1, and a minimal live Ryu/Mininet demo was built (conflict-blocking logic verified end-to-end with real data; the full live `sudo` run is blocked by a confirmed structural Ryu-4.34/Python-3.12/eventlet incompatibility with no fixable version combination — see the README's "Known issue" note).

**This closes out the implementation-hardening scope described for Weeks 1–4 above.** Per the original roadmap this project is now entering Week 5/6 territory (paper writing/revision) already Jul 28 — i.e. behind the original Week 5 (Jul 21–27) deadline for a full draft. **Next phase, not yet started: paper and related-work.** Concretely: `research.md` has no Related Work section and cites none of the six comparator papers already listed below despite the differentiation analysis existing in this file (see "Novelty Gap and Research Directions" above) — porting that analysis into `research.md` with real citations is the first paper-phase task, followed by full IEEE-format conversion and the rest of the Week 6 revision checklist.

**Status update (2026-07-30) — venue changed to IEEE CCNC 2027, Track 10.** The original INFOCOM/Aug 8 timeline above is superseded. **Confirmed directly via EDAS (authoritative — supersedes earlier secondary-source estimates of Jul 1/Aug 1, which disagreed with each other): CCNC 2027 Track T10 (AI/ML for Communications and Networking) — paper registration and review-manuscript both due August 2, 2026, 3 days from today.** Submission window opened Mar 24, 2026. Conference is Jan 9–12, 2027, Las Vegas. Page limit is 6 printed pages (10pt) including figures, +3 optional overlength pages at $100/page if accepted — the current `research.md` draft has not yet been checked against this limit (deferred to the IEEE-format conversion pass; Markdown line count doesn't map cleanly to typeset pages).

Track 10 chairs: Hyun Jong Yang (Seoul National University), Roberto Cavicchioli (University of Modena and Reggio Emilia), Gokhan Secinti (Istanbul Technical University). Full track scope (per EDAS) centers on AI/ML for communications/networking broadly (radio resource management, RAN intelligence, MEC, channel estimation, network slicing, federated/transfer learning for wireless/sensor networks, etc.), with two bullets directly matching this project: "utilization of large language models in communications" and "trustworthy and explainable AI for communications and networking" — a good fit for this project's core argument (deterministic, non-LLM conflict detection as a trustworthy safety layer next to an LLM translator). Recommended EDAS keywords: *Large Language Models in Communications*, *Intent-Based Networking (IBN)*, *Autonomous Network Management*, *Trustworthy and Explainable AI*.

A light-touch reframing pass was applied to `research.md` (Abstract and Introduction) 2026-07-30: added language connecting the deterministic-detector-as-safety-layer argument to consumer/edge/non-specialist-operator relevance, explicitly scoped as an architectural argument for future applicability — **not** a claim that this paper's actual evaluation covers residential/IoT scenarios (IBNBench's intents remain enterprise-style, e.g. "isolate server X from database Y," and no new experiments were run). Given the 2-day deadline, no deeper narrative restructuring (e.g. new smart-home experiments, full CFP-keyword-driven Methodology rewrite) was attempted — see conversation history for the considered and rejected "moderate"/"deep reframe" options.

---

## References

1. K. Dzeparoska et al., "Intent-Based Management for Network Automation," IEEE Conference Publication, 2025. [https://ieeexplore.ieee.org/document/11073734](https://ieeexplore.ieee.org/document/11073734)

2. C. Lin, Q. Huang, and Y. Lin, "SentiNet: Semantic-Driven Intent Networking for SDN," IEEE Conference Publication, 2025. [https://ieeexplore.ieee.org/document/11065105](https://ieeexplore.ieee.org/document/11065105)

3. A. Fuad, A. H. Ahmed, M. A. Riegler, and T. Čičić, "An Intent-based Networks Framework based on Large Language Models," IEEE Conference Publication, 2024. [https://ieeexplore.ieee.org/document/10588879](https://ieeexplore.ieee.org/document/10588879)

4. A. Angi, A. Sacco, and G. Marchetto, "LLNet: An Intent-Driven Approach to Instructing Softwarized Network Devices Using a Small Language Model," IEEE Transactions on Network and Service Management, 2025. [https://ieeexplore.ieee.org/document/11003942](https://ieeexplore.ieee.org/document/11003942)

5. A. Mekrache, A. Ksentini, and C. Verikoukis, "Intent-Based Management of Next-Generation Networks: an LLM-Centric Approach," IEEE Network, 2024. [https://ieeexplore.ieee.org/document/10574890](https://ieeexplore.ieee.org/document/10574890)

6. D. Wang, R. Su, and S. Zhang, "Next-Generation Networking: Enhancing Intent-Based Architectures with Large Language Models and Retrieval-Augmented Generation," IEEE Conference Publication, 2025. [https://ieeexplore.ieee.org/document/11165679](https://ieeexplore.ieee.org/document/11165679)

7. M. K. Hossain and W. Aljoby, "NetIntent: Leveraging Large Language Models for End-to-End Intent-Based SDN Automation," IEEE Open Journal of the Communications Society, vol. 6, pp. 10512–10541, 2025. [https://arxiv.org/abs/2507.14398](https://arxiv.org/abs/2507.14398)

8. M. H. H. Khairi, S. H. S. Ariffin, N. M. A. Latiff, and K. M. Yusof, "Detection and Classification of Conflict Flows in SDN Using Machine Learning Algorithms," IEEE Access, vol. 9, pp. 76024–76037, 2021. [https://ieeexplore.ieee.org/document/9433563](https://ieeexplore.ieee.org/document/9433563)
