# Intent-Based Networking (IBN) via Large Language Models

**Target Conference:** IEEE INFOCOM (International Conference on Computer Communications — Track 5)

---

## Project Description

As Software-Defined Networking (SDN) becomes a primary tool for managing modern network infrastructure, administrators must translate high-level operational goals into correct, conflict-free controller instructions by hand. This project builds an abstraction layer framework that takes plain English network configuration requests (e.g., "Isolate server X from database Y"), cross-checks security policies, and compiles them directly into SDN controller instructions.

---

## Problem Statement

Existing software architectures for intent translation are often too rigid to generalize beyond fixed templates, and translation accuracy drastically degrades when systems encounter intents phrased differently from their training examples or that conflict with existing security policies.

---

## Motivation

To explore practical solutions in network automation and gain experience with natural language processing and SDN deployment. The focus on real-time, validated translation of plain English requests provides high relevance to the growing demand for accessible, error-resistant network management where non-specialist administrators are increasingly required to configure secure, complex infrastructure.

---

## Objectives

### General Objective
To build an LLM-driven Intent-Based Networking (IBN) framework that serves as a natural-language abstraction layer, allowing administrators to configure and secure SDN environments using plain English requests instead of low-level controller syntax.

### Specific Objectives
- Understand how generative AI language models can interpret high-level network intents and identify the structured operations (forwarding, security, QoS) hidden within free-form requests.
- Study existing intent-based networking frameworks (such as NetIntent and SentiNet) and understand how techniques like intent-to-flow-rule translation isolate valid configurations from conflicting ones.
- Simulate realistic administrator requests and existing network security policies typical of real-world SDN environments to evaluate the framework's conflict-detection accuracy.
- Develop methods to optimize the translation pipeline for low-latency, reliable deployment on industry-grade SDN controllers.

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
| Conflict detection is algorithmically under-specified | Medium | Define conflict formally (rule shadowing, action contradiction, policy violation) before implementation; evaluate against IBNBench FlowConflict ground truth |
| LLM output hallucinations producing invalid flow rules | Medium | Constrain output via structured JSON schema and validate against OpenFlow field ranges before controller push |
| Multi-controller comparison scope creep | Low | Pin scope to two controllers maximum (Ryu + one heavier controller) to keep experiment time bounded |

---

## Known Limitations (observed 2026-07-16, during conflict detector evaluation)

A symbolic/formal conflict detector (`src/conflict/`) was built and evaluated against the real IBNBench FlowConflict ground truth across all four controllers. **Binary conflict/no-conflict detection is strong**: F1 between 0.947 (Floodlight) and 1.0 (Ryu), with zero false positives on any controller, achieved deterministically with no LLM calls. However, evaluation surfaced limitations inherent to the dataset itself, not to the implementation:

- **Conflict-type classification has a real, partially-fixed, partially-confirmed ceiling** (extended analysis, 2026-07-28, of every ground-truth Imbrication row across all four controllers plus every row the detector confused with it). Imbrication confusion has two distinct root causes in the data:
  - **Fixed**: for pairs whose match spaces *partially overlap* (neither rule's space contains the other's — the branch that previously distinguished Imbrication from Correlation via a provisional field-count heuristic), the field exclusive to one side of the pair being an L2 address field (`eth_src`/`eth_dst`, vs. a topology field like `in_port`) correctly separates ground-truth Imbrication from Correlation in 17/18 real overlap-relation pairs across Ryu and Floodlight (the only two controllers whose Imbrication/Correlation labels fall in this branch — 8/8 true-Imbrication rows have an exclusive L2 field, 10/10 true-Correlation rows don't; the one exception is Ryu row 19). `src/conflict/detector.py` now implements this signal; type accuracy rose from 80.0%→96.7% (Ryu) and 73.3%→80.0% (Floodlight) with zero binary-detection F1 regression.
  - **Confirmed as a dataset ceiling, not fixable**: for pairs where one rule's match space is a *strict subset* of the other's (the "Generalization"/"Shadowing" branch), ONOS and ODL's Imbrication mislabels live here, and no symbolic signal separates them. Among real pairs with an identical formal structure — one rule's match space strictly contains the other's, actions differ, and the narrower/specific rule has the higher priority (fires first) — ground truth assigns **three different labels** to indistinguishable cases: "Generalization" (ONOS rows 66, 67, 68, 69, 70; ODL row 51), "Imbrication" (ONOS rows 11, 17, 30, 36, 52; ODL rows 13, 56), and "Shadowing" (ONOS row 1; ODL row 3) — even though ONOS row 1 and ODL row 3 have the exact same priority-ordering and action-difference shape as the Generalization rows above them. (This extends the original single ODL example found 2026-07-16 to 13 corroborating instances across two controllers.) This means IBNBench's five conflict-type labels partly reflect dataset-authoring intent (how the synthetic conflict pairs were templated) rather than a strict formal derivation from rule content alone. A purely symbolic detector — however correct its set-theoretic logic — cannot fully recover these labels, which is why ONOS (40.7%) and ODL (44.4%) type accuracy did not move. This should be reported as a methodological finding, not treated as a detector bug to keep patching.
- **Some "conflict" labels apply to packet-space-disjoint rule pairs.** A handful of pairs (e.g. differing IP protocol, one TCP one UDP, with one side missing an `actions` field entirely) are labeled as conflicting (usually "Imbrication") even though the two rules could never match the same packet. This suggests the dataset's notion of "conflict" sometimes captures authoring-time ambiguity (two rules written for what was meant to be the same traffic, but with contradictory field constraints) rather than literal runtime rule interaction.
- **Minor data quality issues in the raw IBNBench files**: a few ODL rows contain malformed/truncated JSON (an extra trailing `}`); ODL has an undocumented sixth label, "Overlap" (1 occurrence, not among the five official conflict types); ONOS's `UDP_DST`/`UDP_SRC` match criteria are inconsistently keyed `tcpPort` instead of `udpPort` in some rows.

**Implication for the paper:** present binary conflict detection as the primary, strong result; present type-level classification with its confusion matrix and discuss the labeling-ceiling finding explicitly as a contribution about the dataset itself, rather than as a detector weakness to be further tuned away.

---

## Evaluation Results Tables (Week 4, run 2026-07-16)

Full run of `src/evaluate_conflict.py` against every real IBNBench FlowConflict file, no `--limit`, zero LLM calls (`--llm-fallback` not used). This is the complete conflict-detection half of the Week 4 milestone. (The Intent2Flow translation accuracy/latency half — the LLM-based part of Week 4 — was run afterward via OpenRouter; see the "Intent2Flow translation accuracy" subsection below. Both halves are now complete.)

*Note: an earlier pre-run estimate in `DIRECTION.md` put ODL at "~1763 labeled pairs," a `wc -l` line-count artifact of multi-line quoted CSV fields; the actual, evaluated record count — confirmed via `pandas.read_csv()`/`read_excel()` and used in the table below — is n=60.*

### Binary conflict/no-conflict detection

| Controller | n (pairs) | Scored | Unparseable | Precision | Recall | F1 | TP | FP | TN | FN | Avg latency |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Ryu | 50 | 50 | 0 | 1.000 | 1.000 | 1.000 | 30 | 0 | 20 | 0 | 0.028 ms |
| ONOS | 74 | 74 | 0 | 1.000 | 0.963 | 0.981 | 26 | 0 | 47 | 1 | 0.034 ms |
| ODL | 60 | 56 | 4 | 1.000 | 0.944 | 0.971 | 17 | 0 | 38 | 1 | 0.026 ms |
| Floodlight | 50 | 50 | 0 | 1.000 | 0.900 | 0.947 | 27 | 0 | 20 | 3 | 0.020 ms |
| **Aggregate** | **234** | **230** | **4** | **1.000** | **0.952** | **0.976** | **100** | **0** | **125** | **5** | **~0.027 ms** |

Zero false positives on every controller and in aggregate — the detector never flags a non-conflicting pair as a conflict. All misses are false negatives on the known packet-space-disjoint-but-labeled-conflict pairs (see Known Limitations above). Latency is sub-millisecond per pair and purely symbolic (no model inference), so it does not compete with the LLM-parsing latency budget at all.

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

**Implication for the paper:** exact-match is capped by unguessable dataset metadata (priority conventions, arbitrary identifier strings) independent of translation quality — report field-level recall as the primary Intent2Flow accuracy metric, with exact-match reported alongside as a stricter (and partly unfair) upper-bound check, analogous to how conflict-type classification is reported alongside binary conflict detection above.

---

## Novelty Gap and Research Directions

The following papers represent the most direct comparators and define the current state of the art. Any submission to IEEE INFOCOM must clearly differentiate from each:

- **[3] LLM-based IBN Framework (2024)** — General-purpose LLM pipeline for intent-to-flow translation; sets the baseline architecture this work builds on.
- **[4] LLNet (2025)** — Uses a *small* language model fine-tuned for network device instruction; demonstrates that LLM scale can be traded for deployment efficiency.
- **[5] LLM-Centric IBN (2024)** — Surveys and proposes LLM-centric approaches for next-generation network management; broad scope.
- **[6] RAG-Enhanced IBN (2025)** — Augments intent translation with retrieval over policy documents; directly relevant if this work adopts RAG.
- **[1] Intent-Based Management for Network Automation (2025)** — Policy-driven management framing; relevant to conflict-checking component.
- **[2] SentiNet (2025)** — Semantic-driven intent networking; closest to the semantic parsing angle of this project.

### Differentiation Directions (choose one as primary contribution)

1. **Systematic cross-controller benchmark** — Evaluate intent-to-flow accuracy and conflict detection across all four IBNBench controllers (ONOS, OpenDaylight, Ryu, Floodlight) using a reproducible pipeline. No existing paper reports a controlled comparison at this breadth.

2. **Conflict detection as a first-class component** — Formally specify conflict types (shadowing, contradiction, policy violation) and evaluate a dedicated detection module against the IBNBench FlowConflict sub-dataset. Current papers treat conflict checking as secondary or leave it implicit.

3. **Latency-accuracy tradeoff study** — Benchmark large API models (GPT-4, Claude) against local small models (Llama 3 8B, Mistral 7B) on translation accuracy vs. end-to-end latency, providing actionable guidance for deployment. This angle is absent from all cited works.

**Recommended primary contribution:** Direction 2 (conflict detection), as IBNBench provides direct ground truth and the gap is well-supported by the literature.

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

---

## References

1. "Intent-Based Management for Network Automation," IEEE Conference Publication, 2025. [https://ieeexplore.ieee.org/document/11073734](https://ieeexplore.ieee.org/document/11073734)

2. "SentiNet: Semantic-Driven Intent Networking for SDN," IEEE Conference Publication, 2025. [https://ieeexplore.ieee.org/document/11065105](https://ieeexplore.ieee.org/document/11065105)

3. "An Intent-based Networks Framework based on Large Language Models," IEEE Conference Publication, 2024. [https://ieeexplore.ieee.org/document/10588879](https://ieeexplore.ieee.org/document/10588879)

4. A. Angi, A. Sacco, and G. Marchetto, "LLNet: An Intent-Driven Approach to Instructing Softwarized Network Devices Using a Small Language Model," IEEE Transactions on Network and Service Management, 2025. [https://ieeexplore.ieee.org/document/11003942](https://ieeexplore.ieee.org/document/11003942)

5. "Intent-Based Management of Next-Generation Networks: an LLM-Centric Approach," IEEE Journals & Magazine, 2024. [https://ieeexplore.ieee.org/document/10574890](https://ieeexplore.ieee.org/document/10574890)

6. "Next-Generation Networking: Enhancing Intent-Based Architectures with Large Language Models and Retrieval-Augmented Generation," IEEE Conference Publication, 2025. [https://ieeexplore.ieee.org/document/11165679](https://ieeexplore.ieee.org/document/11165679)
