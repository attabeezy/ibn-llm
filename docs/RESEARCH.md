# Research Contract: Pairwise SDN Rule Analysis and an IBNBench Audit

**Version:** 1.0, 2026-10-10  
**State:** Scope fixed; G1–G5 pass local review; the local release package is complete.
**Title:** *Reproducible Pairwise Flow-Rule Analysis Across Four SDN Controller Formats*  
**Authority:** This document defines the research release. [PROJECT.md](PROJECT.md) is its overview and current work tracker. Earlier direction records and the root manuscript draft were superseded and removed during documentation consolidation; historical measurements remain historical evidence. Section 10 records closure of the local release package.

## 1. The line we are drawing

Finish one offline research artifact that accepts two flow rules in a supported controller representation, either rejects unsupported semantics with a reason or produces a deterministic explanation of their packet-space, action, and priority relationship. Evaluate that artifact against a fixed validation corpus and every row of the existing 234-pair IBNBench FlowConflict snapshot. Release the implementation, specification, row-level evidence, reproducibility instructions, and one manuscript that describes exactly that result.

The contribution is a **bounded normalization and measurement study**: which common rule semantics the four parsers preserve, what a deterministic baseline reports, and how those reports agree or disagree with the benchmark. Established overlap and priority logic is the foundation; it is not presented as a new conflict-detection algorithm.

**The finish line is all five gates in Section 7 passing.** It does not depend on a particular F1, perfect five-way classification, a live network, an LLM model, or conference acceptance. A lower corrected score is an acceptable research result. A known correctness defect in an advertised feature is not.

## 2. Why this is the smallest substantial project

The repository contains a usable pure-Python match-space engine, four format adapters, 234 real benchmark pairs, an audit generator, and a test suite. The expensive part is making their assumptions agree and producing trustworthy evidence. That is a finite task with a tangible output.

The CCNC review export questions reproducibility, incremental novelty, benchmark dependence, classification explanations, and deployment claims. The local comprehensive review recommends a narrower symbolic baseline and dataset audit. This contract addresses those concerns by specifying and measuring the component we actually have. Translation and operational deployment become separate future studies; their validation is no longer a prerequisite for finishing this release.

This choice does not establish that the result will be accepted at a particular venue. The final manuscript can be a compact empirical paper or technical report if its findings do not justify a larger systems claim. Venue requirements cannot silently become new implementation requirements.

## 3. Research questions and permitted claims

| Question | Evidence required | Claim permitted at completion |
|---|---|---|
| RQ1: Within the declared profile, do controller encodings normalize to the same rule semantics, and does pairwise analysis match an independent reference? | Feature contracts, equivalent encodings, rejection cases, fixed vectors, finite packet-enumeration reference | Correctness on the declared model and validation corpus; bounded format coverage |
| RQ2: How well does that baseline agree with the original FlowConflict annotations, and what explains disagreement? | Every source row accounted for; raw scores, complete disagreement registry, explicit sensitivity policies | Benchmark-specific agreement and reproducible observations about annotation/model mismatch |
| RQ3: What do semantic normalization and strict rejection change, and what does the offline analysis cost? | Two fixed diagnostic variants; stage-specific timing on the same machine and inputs | Measured effects of those two choices, coverage, and local pairwise runtime |

We may say **formally specified** once the written definitions and implementation agree. We may say **validated against an independent finite reference** once that experiment passes. We do not claim a mechanically proved implementation, universal OpenFlow conformance, or production safety.

An overlap with different actions can be an intentional policy exception. Redundancy can be harmless. A flagged interaction is not, by itself, evidence that an operator's intent is violated. The manuscript must distinguish these concepts.

## 4. Fixed technical scope

### 4.1 Input and context

- Exactly two rules, each containing exactly one flow entry.
- Existing Ryu, ONOS, OpenDaylight, and Floodlight representations, with documented accepted wrapper shapes. Multiple entries in a wrapper are rejected rather than taking the first silently.
- A single table per comparison. No traversal through tables, topology, or controller state.
- Switch identity and table identity are explicit context. Missing ODL switch identity must be supplied by a documented dataset-context assumption; it cannot be described as recovered from the flow payload.
- Omitted table means table 0. Omitted priority means 0 under this analysis profile. Canonical integers and switch identities use one documented normalization. Unknown context is reported as unknown unless a recorded assumption supplies it.
- Distinct known switch/table contexts are reported as separate processing contexts, not as evidence of network-wide noninterference.
- Strict parsing is the default for the release evaluation. Invalid or unsupported input produces a structured outcome, never an ordinary `no interaction` decision.

### 4.2 Match profile

| Feature | Release support |
|---|---|
| `in_port` | Exact positive integer in the deliberately bounded local range 1..65535; this is a profile limit, not a claim about the full OpenFlow port domain |
| `eth_src`, `eth_dst` | Exact 48-bit MAC, with a single normalized representation |
| `eth_type` | Exact unsigned 16-bit value |
| `ipv4_src`, `ipv4_dst` | IPv4 host or CIDR prefix, canonicalized consistently; omission is wildcard |
| `ip_proto` | Exact unsigned 8-bit value |
| `tcp_src`, `tcp_dst`, `udp_src`, `udp_dst` | Exact unsigned 16-bit port |
| `icmpv4_type` | Exact unsigned 8-bit value |
| Numeric ranges, arbitrary masks, IPv6, VLAN, MPLS, tunnel fields | Rejected for this release |

Dependent fields must have a single consistent interpretation. IPv4 addresses imply IPv4 EtherType; TCP/UDP ports imply the corresponding IP protocol and IPv4 EtherType; ICMPv4 type implies ICMPv4 and IPv4 EtherType. Missing prerequisites are inserted as **recorded analysis assumptions**, not described as evidence that a live controller accepts the original payload. Contradictory prerequisites are rejected. The original payload is retained alongside the normalized rule.

The normalized packet universe contains feasible packets; TCP, UDP, and ICMP fields cannot independently describe impossible protocol combinations. Normalization must be applied before relation computation. The reference interpreter must implement the same written packet model independently.

### 4.3 Actions, metadata, and priority

Support precisely three effective actions: **DROP**, **OUTPUT(port)**, and **QUEUE(queue_id) followed by OUTPUT(port)**. Output ports use the local bounded range above; queue IDs are unsigned 32-bit integers. There is at most one output and at most one preceding queue selection. Queue-only, repeated output, output-before-queue, mixed drop/output, unknown actions, and packet transformations are rejected. Equivalent controller spellings are normalized under explicit contracts.

An empty supported action sequence normalizes to DROP. Missing action containers require a controller-specific interpretation in the contract; absence must not automatically be equated with an explicit drop when the payload is incomplete. Action order is preserved. Multiset sorting cannot establish queue/output equivalence.

Priority is an unsigned 16-bit integer. Table IDs are restricted to 0..254. Names, cookies, and authoring IDs may be retained for provenance without participating in packet matching. `active`, timeouts, and similar behavior-affecting flags require an explicit supported value or rejection; they are not universally harmless metadata. Priority, table, and datapath are never discarded as safety-irrelevant metadata.

Equal-priority overlapping rules with different effective actions receive an **ambiguous precedence** explanation. The analysis must not claim that installation order determines a real switch's choice.

### 4.4 Output and taxonomy

Every result contains: parse status, rejection/assumption reasons, context, normalized rule pair, one of the five match relations (disjoint/equal/subset/superset/partial overlap), effective-action equality, priority comparison, and a derived interaction explanation.

The fixed binary **interaction flag** is true when, within the same assumed or known context:

1. packet spaces intersect and effective actions differ; or
2. one packet space contains the other, including equality, and effective actions agree (redundancy).

It is false for disjoint packet spaces and for partial overlap with agreeing actions. Unknown/rejected input has no binary prediction. This preserves the baseline's intended anomaly task while making its distinction from deployment safety explicit.

Explanations distinguish redundancy, complete shadowing under strictly higher priority, a specific higher-priority exception (generalization), partial overlap with different actions, and ambiguous equal-priority precedence. Equal match spaces with unequal priorities and different actions are shadowing, never generalization.

**Imbrication is a benchmark annotation, not a new semantic primitive in this release.** The exclusive-L2-field heuristic was calibrated after inspecting benchmark labels. Preserve that history; do not expand or tune it. A mapping table relates the original benchmark types to canonical explanations, with `not uniquely determined` where appropriate. The corrected paper reports raw binary agreement and label/explanation disagreements. Historical five-way scores may appear only as clearly dated background; improved five-way accuracy is not a release gate.

## 5. Repository assessment as of 2026-10-10

This assessment inspected 34 Python files (5,541 lines) across `src/`, `scripts/`, and `tests/`, the exploration notebook, dependency/configuration files, project records, specifications, manuscript source, audit artifacts, and both local review documents. It included direct reads of raw benchmark feature inventories and file hashes. It did **not** execute the test suite, rerun model calls, reproduce latency, or start a controller. Existing scores and test-pass claims remain reported historical results.

### 5.1 Entire-codebase disposition

| Area and files | Assessment | Required treatment in this release |
|---|---|---|
| `src/conflict/rule.py` | Small reusable canonical structure. Numeric normalization lacks domain bounds; malformed numeric strings can survive; action types/order are unchecked; DROP differs by raw-text content; missing table is treated as table-agnostic; advertised unsupported IPv6 is accepted as a field. | Repair against Section 4; enforce the bounded profile once at the canonical boundary. |
| `src/conflict/detector.py` | Useful CIDR and field-relation machinery. No implied protocol prerequisites; action multiset equality loses ordering; equal-space classification depends on which argument is higher; tie assumption is broader than evidence; complexity claim assumes an action bound not enforced by input. | Preserve the relation engine; correct semantics, explanations, and invalid/unknown handling. |
| `src/conflict/parse_rule.py` | Four useful adapters. Strict defaults off; ONOS MAC criteria advertised in the matrix are absent; ONOS table is discarded; ODL only checks some nested constructs; unknown instructions can be ignored; Ryu/Floodlight unsupported actions survive; wrappers take entry zero. ONOS accepts Python literals but not general JSON boolean/null syntax. | Freeze accepted syntax, preserve supported context, reject unsupported nested semantics and ambiguous wrappers. Accept JSON and the existing documented ONOS literal form deterministically. |
| `src/dataset.py` | Practical CSV/XLSX loading and label normalization. CSV precedence is implicit; malformed/unknown binary labels become false; no dataset identity or content hashes; optional label columns are tolerated. | Pin exact inputs; validate label values; retain source identities and original labels. |
| `src/evaluate_conflict.py` | Counts and Wilson intervals are useful. Strict parsing is not enabled; unknown labels collapse into `None` in the matrix; parser failures disappear from accuracy denominators; results are primarily console output; interval confidence argument is unused. | Export complete structured results, explicit coverage, original-label categories, stage timing, and correctly named 95% Wilson intervals. |
| `src/audit_dataset.py` | Row-level registry is valuable. Adjudication uses the detector's own relations and sometimes its predicted type; mismatch-dependent exclusions can make filtered accuracy circular. Report text/category counts are partly hard-coded. | Rebuild the audit as evidence and sensitivity analysis; independent reference and unresolved cases remain explicit; generate every reported number. |
| `src/parser/intent_parser.py` | Useful translation prototype with structural checks and mocked API tests. Schemas leave match/action content largely unconstrained; decoding settings claimed in the methodology are absent from the call; prompts were adjusted after benchmark inspection. | Retain as experimental future-work code; no translation result required in the new paper. |
| `src/parser/semantic_evaluator.py` | Useful field metrics, but packet/action equality ignores switch/table/priority; loose parsing and direct-dictionary fallback can erase native semantics; schema validity defaults true; safety match merges literal and semantic metrics. | Exclude from release evidence. Repair only in a separately scoped translation study. |
| `src/evaluate_intent2flow.py` | Replay/live scaffolding exists, but cache misses make paid calls even without `--live`; cached errors may count schema-valid; cached latency is zero; traces do not record full generation provenance. No saved translation traces were found locally. | Exclude from reproduction commands; no API spend in this release. |
| `src/controller/runtime.py` | Useful in-memory simulator, not independent OpenFlow validation. Uses the canonical engine; priority defaults differ; unknown actions can be ignored; queue-only treatment is incomplete; mutable table state and synthesized packets are not a physical dataplane. | Retain as explicitly experimental simulation; not the correctness oracle or operational evidence. |
| `src/controller/live_pipeline.py` | Integration prototype. Native non-Ryu payloads bypass format adapters; validation is permissive; candidate is passed in the detector's incumbent position; read-back verifies an ID only; some table operations default to table 0; installation reports success even when verification is false; no transactional restoration on replacement. | Exclude deployment/safety claims; no required repair for this release. |
| `src/controller/demo_app.py`, `demo_topo.py` | Real Ryu/Mininet actuator/topology scaffolding. Actuator does not enforce conflict checks itself; background learning flows are outside the gate; requested tables are not passed through installation; no barrier/error acknowledgment proving successful installation. | Preserve as a prototype, outside the release claim. |
| `scripts/run_demo.py` | Separates offline rejection and live forwarding scenarios. Failure/skip paths can still reach `DEMO COMPLETE`; ping can succeed via learning-switch behavior; textual flow/ping checks do not prove the checked policy caused forwarding. | Not an acceptance experiment. |
| `scripts/run_operational_validation.py`, `data/operational_validation_audit.json` | Live LLM calls plus simulated rule installation and synthetic packets; useful orchestration trace, not live network evidence. | Label as simulation history and remove physical-plane claims from the paper. |
| `src/verify_llm_access.py`, `verify_ryu.py`, `.env.example` | Convenience probes; API probe performs a call at script execution. `.env.example` omits the actual `OPENROUTER_API_KEY` used by the code. | No release dependency on these probes or API keys. |
| `tests/test_conflict.py`, `test_formal_semantics.py` | Useful unit examples but include assumptions under dispute, including action order invariance. Some tests bypass normalization. No independent oracle or comprehensive prerequisite/boundary coverage. | Update tests to the written profile and fixed corpus; retain useful examples. |
| `tests/test_parse_rule.py`, `test_parser_contracts.py` | Real malformed-row and UDP-key fixtures are useful; per-controller happy paths and a few unknown-field cases exist. Unsupported actions, nested instructions, wrappers, field bounds, and every advertised construct are not fully exercised. | Extend to the finite acceptance corpus below. |
| `tests/test_conflict_regression.py`, `test_benchmark_audit.py` | Historic metric floors and exact anomaly counts guard old results; subset-perfect checks use the same audit/detector logic. Some missing-data cases skip, while audit tests require the real data. | Replace scientific score gates with correctness, accounting, and regenerated-result consistency gates. Historic changes must be explained, not suppressed. |
| `tests/test_parser.py`, `test_translation_semantics.py`, `test_operational_validation.py` | Useful structural, metric, and simulated integration tests; mocked translation/emulator checks cannot establish model accuracy or deployment behavior. Some assertions lock in questionable safety partitioning. | Keep as experimental tests; exclude from evidence supporting the new paper. |
| `scripts/make_figures.py`, `make_diagrams.py`, `make_slides.py`, `figures/` | Plotting/presentation utilities are reusable; results are hard-coded. Narratives still assert ceilings, broad formal verification, and outdated venue/date information. | Generate only the required new figures from result files; mark old presentation assets historical. Rebuilding a deck is not required. |
| `notebooks/01_ibnbench_exploration.ipynb` | Useful exploratory loader; later narrative still reports ODL as 1,763 pairs and bases novelty/feasibility on that mistaken count. | Historical exploration, not an authoritative result source. |
| `pyproject.toml`, `uv.lock`, `.gitignore`, README/project records, legacy direction/root manuscript records (since removed), `docs/ieee-submission/main.tex` | At assessment time, the dependency lock existed, but the default environment coupled offline analysis to Ryu/eventlet and presentation tools. Docs/audit registry were ignored and status tables contradicted each other. Manuscript still asserts universal/physical safety; audit prose disagrees with its tables. | Provide an offline installation path, track release artifacts, and replace current-facing claims/statuses. Current project records now live in `docs/`; manuscript and evaluation repairs remain open. |
| Package `__init__.py` files and `tests/.gitkeep` | No substantive runtime logic requiring repair. | Keep. |

### 5.2 What raw data inspection changes

The raw snapshot has 50 Ryu, 74 ONOS, 60 ODL, and 50 Floodlight pairs. Direct syntax inspection found four malformed ODL rule strings. Across the two rules per pair, queue-action occurrences are Ryu 30, ONOS 32, ODL 51, Floodlight 25. IPv6 and VLAN transformations also occur. Therefore queue/output is included in the bounded profile; unsupported transformations remain visible as coverage losses. The prior 230 scored pairs are not a promised acceptance count after strict validation.

Historical binary F1 0.976, raw type accuracy 68.6%, and adjudicated type accuracy 93.0% are **reported baselines**, not newly reproduced results. The audit narrative's 72%/100% statements contradict its own table. Correctness changes, strict rejection, and taxonomy changes may alter all of these numbers.

## 6. Fixed experiment budget

Freeze fixture contents and the analysis policy before the final benchmark run. This is retrospective validation on an already inspected benchmark; do not call it preregistered, unseen, or an untouched test split.

### 6.1 Independent correctness evidence

Produce the following finite corpus, with expected outputs reviewed from the written definitions rather than copied from `detect_conflict`:

1. **64 canonical pair vectors:** eight cases in each family: match relations; wildcard/CIDR boundaries; protocol prerequisites/contradictions; action normalization/order; priority/equality; switch/table context; invalid field/domain values; unsupported constructs. Some vectors expect rejection. A manifest assigns each case exactly one family while recording additional coverage tags.
2. **16 equivalent-rule fixtures encoded in all four formats:** 64 native encodings. Together they cover every supported match field, all three effective actions, default/context handling, and known scalar/hex/CIDR normalizations. Parsing must produce the documented canonical meaning for every encoding. Native field mappings must be backed by a controller schema or authoritative format documentation; do not invent encodings to make a test pass. If an advertised mapping cannot be supported, record the blocker and use the explicit scope-change process in Section 10 rather than quietly narrowing the matrix.
3. **16 rejection fixtures per controller:** 64 native inputs covering unknown fields/actions, unsupported nested instructions, invalid bounds, inconsistent prerequisites, malformed or multiple-entry wrappers, and behavior-affecting flags outside the profile.
4. **One finite independent reference experiment:** 128 frozen valid canonical rules, all 16,384 ordered pairs including self-pairs, over a published reduced packet universe. Vary ingress, IPv4 destination, protocol and destination port; include wildcard, equal/containing/overlapping spaces, both priorities/ties, and all three actions. Other fields are fixed and are covered by the vector/encoding fixtures. Enumerate packets directly and derive set relations; do not import detector relation/action helpers, the audit adjudicator, or the switch emulator. Verify all supported pair results and argument-swap invariants.

The reference experiment validates a reduced finite model, not every possible IPv4 packet or controller behavior. The specification supplies the general definitions and a short correctness argument for field conjunction, CIDR relations, and the derived interaction predicate. A theorem prover and a new formal-verification framework are outside scope.

Once these exact corpora cover the stated families, further random tests or larger generated datasets are optional future work. Repairing a failed case reuses its identity; it does not add a new experiment requirement.

### 6.2 Benchmark, audit, and two diagnostic variants

Use all 234 source pairs, with no `--limit`, no LLM fallback, and no silent repair. Each row has exactly one outcome: analyzed, malformed, unsupported, invalid semantics, or unknown context. Preserve all original labels, including undocumented labels. Report any deterministic compatibility normalization, such as the existing ONOS UDP `tcpPort` alias, separately from accepted native syntax.

Every valid pair using only the declared profile and a supplied or recorded context must be analyzed. Blanket rejection, dropping a supported feature, or choosing exclusions because a prediction disagrees with its label cannot satisfy the coverage gate.

Report per controller and aggregate: total and analyzed counts, coverage, rejected categories, TP/FP/TN/FN on analyzed pairs, binary precision/recall/F1, 95% Wilson intervals for precision/recall, and a complete original-label versus canonical-explanation matrix. Undefined metrics are `not estimable`, never manufactured as zero or one. Rejection is reported separately; an additional all-row success/coverage view prevents selective exclusion from disappearing.

Audit every disagreement and rejected row using stable `(controller, source SHA-256, zero-based row index)` identifiers, original payloads/labels, normalization assumptions, relation/action/priority evidence, and a neutral reason. Disagreement categories are not synonymous with incorrect annotations. Leave unresolved cases unresolved.

Sensitivity views are limited to: **original labels**, **a model-compatible subset defined without seeing detector agreement**, and **alternative labels justified by the independent reference or explicit written evidence**. Where independent adjudication is unavailable, label the view author-derived and exploratory. Never assign a new expected type by copying the detector prediction. Never present filtered perfect agreement as proof that the detector has no deficiencies.

Run exactly two diagnostic variants on the same frozen inputs:

- strict normalized baseline versus legacy permissive parsing: quantify newly rejected/changed rows and assumptions; permissive output is diagnostic, not safe input;
- prerequisite-aware baseline versus omitted prerequisite completion: quantify changes in relations and binary agreement among rows accepted by both variants.

These are ablations of the existing component, not a new model competition. No extra LLM baseline, dataset, controller, or tuning sweep is required.

### 6.3 Runtime measurement

Record machine/OS, interpreter, dependency lock, source revision, input hashes, and timer. Measure parsing/normalization separately from pairwise detection and from their combined offline time. After one warm-up pass, collect five passes, each with 100 repeated evaluations per accepted pair; report per-call mean, median and p95, plus repetition counts. File loading and console output remain outside the timed region and are named as exclusions. If no rows are accepted, report unavailable timing rather than inventing a measurement.

There is no runtime target and no cross-paper speedup claim. Large-rule-set scaling, insertion workloads, network throughput, and end-to-end IBN latency are outside this experiment.

## 7. Five work packages and acceptance gates

**G1 and G2 pass local review on 2026-10-10; G3, G4 and G5 pass local review on 2026-10-30.** The [G1 review record](G1_REVIEW.md) links the corrected specification, canonical model, structured checker, four adapters and dataset-context policy. The [G2 review record](G2_REVIEW.md) links the frozen validation corpus, independent finite interpreter and [validation report](results/research_v1/validation.json): 64 vectors, 64 equivalent encodings, 64 rejections and 16,384 ordered reference pairs pass. The [G3 review record](G3_REVIEW.md) links [manifest](results/research_v1/manifest.json), [pairs](results/research_v1/pairs.csv), [metrics](results/research_v1/metrics.json), [audit](results/research_v1/audit.csv), [variants](results/research_v1/variants.json), [timing](results/research_v1/timing.json) and regenerated [dataset_audit.md](dataset_audit.md): all 234 rows accounted for, both diagnostic variants and stage timing recorded. The [G4 review record](G4_REVIEW.md) links the [reproduction guide](REPRODUCE.md), [input manifest](results/research_v1/inputs.json), offline dependency split, one-command fresh-checkout reproduction and 225-test verification with no skips. The [G5 review record](G5_REVIEW.md) links the revised manuscript, built PDF, three generated figures and claim-to-evidence map. The assessment in Section 5 remains a historical record of the pre-repair codebase. Existing artifacts can be reused, but file existence does not close a gate.

| Gate | Work and named deliverables | Exact acceptance condition |
|---|---|---|
| G1: Define and implement | Correct `docs/formal_specification.md`, feature matrix, `src/conflict/`, and dataset-context policy | Section 4 is represented consistently in definitions, pseudocode, parser contracts and executable decisions. Unknown/unsupported semantics are explicit. General complexity is stated in fields/actions, with constant cost claimed only under enforced profile bounds. |
| G2: Validate independently | Versioned fixtures under `tests/fixtures/research_v1/`; reference interpreter and `docs/results/research_v1/validation.json` | All 64 vectors, 64 encodings, 64 rejections, and 16,384 reference pairs have recorded outcomes consistent with their contracts; all equivalent encodings succeed; all rejection fixtures reject; no unexplained supported-case failure or required case silently skipped. |
| G3: Measure and audit | `docs/results/research_v1/manifest.json`, `pairs.csv`, `metrics.json`, `audit.csv`, `variants.json`, `timing.json`; regenerated `docs/dataset_audit.md` | All 234 rows accounted for; original labels unchanged; counts/denominators reconcile; every disagreement/rejection documented; both variants and fixed timing run recorded; narrative/tables generated from the same structured results. Poor agreement does not fail this gate. |
| G4: Reproduce | One runner `scripts/run_research_validation.py`; `docs/REPRODUCE.md`; bounded offline dependencies; tracked spec, fixtures, reports and input manifest | **Pass 2026-10-30.** A fresh checkout with the documented pinned data snapshot can run `uv run python scripts/run_research_validation.py --output docs/results/research_v1` without keys, API calls, controllers, root, hidden local traces or missing-data skips. Deterministic outcomes/counts reproduce; timings may vary. Missing/hash-mismatched inputs fail clearly. |
| G5: Write and close | Revised `docs/ieee-submission/main.tex` and built PDF; generated evidence figures; synchronized current-facing README and `docs/PROJECT.md`; closure record in this document | Every numeric claim traces to G3 or is explicitly historical; contribution/limitations match scope; related work acknowledges established rule analysis and benchmark provenance; physical/universal-safety and certified-leakage claims removed. One complete claim-to-evidence review is recorded and all five gate artifact links are populated. | **Pass 2026-10-30 - [review](G5_REVIEW.md)** |

Raw benchmark files may remain externally distributed if needed, provided the exact source revision, selected file paths, SHA-256 hashes and retrieval instructions reproduce the frozen bytes. The audit and generated results must be distributed with the release, not hidden inside the ignored dataset directory. No public push or submission is required to mark the local research work complete.

Dependency work is limited to making the offline runner installable and reproducible. Optional controller/LLM/presentation dependencies may be separated from that path. Resolving the experimental Ryu environment is not a gate.

Work order is **G1 -> G2 -> G3 -> G4 -> G5**. Do not rewrite final results prose before correctness and scoring are frozen. G1–G5 are complete; the closure record is in Section 10. Do not start another translation or deployment experiment without a new scope decision.

## 8. Fixed inputs and reproducibility manifest

The existing loader chooses CSV before XLSX. Freeze the following four input files; their hashes were read directly during this assessment:

| Controller | Selected source file | Rows | SHA-256 |
|---|---|---:|---|
| Ryu | `data/ibnbench/FlowConflict-Ryu.xlsx` | 50 | `b77f654bd83d605ab723e647621cedd60403297bf4310812293e4e04d056f661` |
| ONOS | `data/ibnbench/FlowConflict-ONOS.csv` | 74 | `1e2452c3bda9d77cdee547cc45bc9d2a3f06fed34c0e86b9a5dff1158f753637` |
| ODL | `data/ibnbench/FlowConflict-ODL.csv` | 60 | `9c7585ac8b1b41e95ae535f92f6bdf2c8a23039b6cebdf3a07ce6da983921e44` |
| Floodlight | `data/ibnbench/FlowConflict-Floodlight.xlsx` | 50 | `05f3f9ec99429e35b594dd0e2905d6936223427966a4aae80632e1bc329949d7` |

Alternate XLSX copies for ONOS/ODL are not interchangeable input without an explicit equivalence check. Updating upstream data is a new study; it cannot silently change release v1 counts or acceptance cases. The four-controller coverage claim refers to representations in this snapshot, not live controller versions. The pinned upstream revision and retrieval instructions are recorded in [results/research_v1/inputs.json](results/research_v1/inputs.json) and [REPRODUCE.md](REPRODUCE.md); the runner rejects missing or hash-mismatched files before analysis.

Minimum final figures: one per-controller coverage/outcome figure, one original-label/explanation matrix figure, and one stage timing figure. Produce them from G3 artifacts. No presentation deck, dashboard, or graphical application is required.

## 9. What is outside the finish line

Deferred work includes LLM prompting and model comparisons, translation safety evaluation, new translation traces, RAG, local models, live Ryu/Mininet, ONOS/ODL deployment, full operational rollback, transactional updates, whole-rule-set safety, topology/reachability, multi-table pipelines, IPv6/VLAN/MPLS, general action programs, scale studies, new datasets, a new UI, a new slide deck, and venue-specific experiments.

Existing experimental modules stay available, but are excluded from release claims and required reproduction commands. Their known defects are listed in Section 5 so they do not become surprise prerequisites. An unrelated prototype defect does not reopen G1-G5.

## 10. Completion and change control

At closure, record the release source revision, environment/data manifest, runner command, each gate's artifact paths, validation totals, final benchmark coverage/results, and manuscript version here. All five gates must be checked against evidence by someone reading the artifacts; commit messages saying `done` are insufficient.

### Release v1 closure record (2026-10-30)

- **Source revision:** working tree based on `8eb5e62789cce4719ea1a879415b77845a27b606`; no release commit was created in this session. The project owner commits the closure.
- **Environment:** Ubuntu WSL 2, Python 3.12.13, `uv` 0.11.28; lock hash recorded in [manifest.json](results/research_v1/manifest.json) and [validation.json](results/research_v1/validation.json).
- **Inputs:** upstream revision `5d5a2377673893dc8a6585346e64272da43a54fc`, four files and SHA-256 hashes in [inputs.json](results/research_v1/inputs.json). The runner rejects missing or changed bytes before analysis.
- **Runner:** `uv run python scripts/run_research_validation.py --output docs/results/research_v1`; guide in [REPRODUCE.md](REPRODUCE.md).
- **G1:** [formal specification](formal_specification.md), [G1 review](G1_REVIEW.md).
- **G2:** [validation.json](results/research_v1/validation.json): 64/64 vectors, 64/64 encodings, 64/64 rejections, 16,384/16,384 reference pairs; [G2 review](G2_REVIEW.md).
- **G3:** [manifest.json](results/research_v1/manifest.json), [pairs.csv](results/research_v1/pairs.csv), [metrics.json](results/research_v1/metrics.json), [audit.csv](results/research_v1/audit.csv), [variants.json](results/research_v1/variants.json), [timing.json](results/research_v1/timing.json), [dataset_audit.md](dataset_audit.md). 234 pairs: 224 analyzed, 10 rejected (5 malformed, 4 unsupported, 1 invalid semantics), 0 unknown context; precision 1.000 [0.963, 1.000], recall 0.952 [0.892, 0.979], F1 0.975; five-way label agreement 0.683 (71/104); 42 anomaly flags; [G3 review](G3_REVIEW.md).
- **G4:** [run_research_validation.py](../scripts/run_research_validation.py), [REPRODUCE.md](REPRODUCE.md), base dependencies `pandas` and `openpyxl`, fresh-checkout run without `.git`, 225 tests passing with no skips; [G4 review](G4_REVIEW.md).
- **G5:** revised [main.tex](ieee-submission/main.tex) and five-page [main.pdf](ieee-submission/main.pdf); release figures [coverage](../figures/fig_release_coverage.png), [label matrix](../figures/fig_release_label_matrix.png), [timing](../figures/fig_release_timing.png); generator [make_release_figures.py](../scripts/make_release_figures.py); claim-to-evidence map in [G5 review](G5_REVIEW.md).
- **Manuscript version:** release-v1, 2026-10-30, *Reproducible Pairwise Flow-Rule Analysis Across Four SDN Controller Formats*.

Only these conditions block closure: an unresolved advertised-profile correctness failure, silent unsupported semantics, missing required validation/evaluation rows, irreproducible deterministic outputs, inconsistent accounting, or manuscript claims beyond evidence. A small benchmark, imperfect label agreement, unsupported rows, or modest novelty are limitations to report, not reasons to grow the scope.

New ideas enter a future-work list. Changing the field/action profile, corpus size, dataset, research questions, controller count, or required experiment list requires an explicit scope-change decision with the user and a version update to this contract. Correctness repairs inside the fixed profile are ordinary work. Additional work requested by a future venue is a separately scoped revision, not an automatic extension of release v1.

**We stop when the bounded component is correct on its stated validation evidence, every frozen benchmark row has an honest outcome, another researcher can reproduce the results, and the manuscript claims exactly that.**

## 11. Local evidence consulted

- Current project records: [PROJECT.md](PROJECT.md), [README.md](../README.md). The superseded direction and root manuscript were inspected before their removal; the retained manuscript and archived submission preserve the paper context.
- Specifications: [formal_specification.md](formal_specification.md), [archived translation_methodology.md](archive/translation_methodology.md), [dataset_audit.md](dataset_audit.md).
- Primary rejection record: [CCNC_Review.pdf](reviews/CCNC_Review.pdf). The comprehensive review is a secondary revision assessment: [CCNC_Comprehensive_Review.pdf](reviews/CCNC_Comprehensive_Review.pdf).
- Manuscript: [`ieee-submission/main.tex`](ieee-submission/main.tex).
- Implementation and tests: [`src/`](../src/), [`scripts/`](../scripts/), [`tests/`](../tests/); exploration: [`01_ibnbench_exploration.ipynb`](../notebooks/01_ibnbench_exploration.ipynb).
- Packaging: [`pyproject.toml`](../pyproject.toml), [`uv.lock`](../uv.lock), [`.gitignore`](../.gitignore).

These are local sources reviewed on 2026-10-10. This document does not assert independent verification of the cited literature or reproduction of the historical experiments.

## 12. WSL readiness check, 2026-10-10

**Ready to begin G1 in the existing WSL environment.** This is a separate environment check performed after the static codebase assessment above; it does not close the research gates.

| Check | Observed result |
|---|---|
| WSL | Ubuntu starts under WSL 2; `/etc/os-release` reports Ubuntu 26.04 LTS |
| Workspace | `/mnt/c/Users/Dell/Projects/ibn-llm` is accessible and writable |
| Linux environment | `/home/ubuntu/.venvs/ibn-llm`, Python 3.12.13, with Linux `uv` 0.11.28 |
| Dependency synchronization | `UV_PROJECT_ENVIRONMENT=/home/ubuntu/.venvs/ibn-llm uv sync --locked --python 3.12` succeeded; installed greenlet changed from 3.3.2 to locked 3.5.3, and uv removed the unneeded pip package |
| Core imports | pandas, openpyxl, pytest, matplotlib, openai and dotenv import successfully; their distribution versions match `uv.lock` |
| Frozen data | All four selected input hashes match Section 8; loader returns 50/74/60/50 pairs |
| Existing test suite | Direct Linux-environment invocation of `python -m pytest -q -p no:cacheprovider`: **102 passed, no skips, in 9.08 seconds** |
| Controller tools | Mininet 2.3.0 and `ovs-ofctl` are present; no network topology was started |
| Live Ryu | Import fails in eventlet threading code: `eventlet.green.thread` lacks `daemon_threads_allowed`; the live-controller prototype remains blocked and outside release v1 |
| Paper tools | `pdflatex` and `latexmk` are available on Windows through MiKTeX; neither was found on the WSL PATH. A fresh manuscript build was not attempted in this check |

The project-root `.venv` is a **Windows** virtual environment. The default WSL `python3` is **3.14.4**. Neither is the environment used for the checks above. Use the separate Linux environment explicitly to avoid replacing or mixing the Windows environment.

From PowerShell, enter WSL:

```powershell
wsl -d Ubuntu
```

Then, in the WSL shell:

```bash
cd /mnt/c/Users/Dell/Projects/ibn-llm
export UV_PROJECT_ENVIRONMENT=/home/ubuntu/.venvs/ibn-llm
uv sync --locked --python 3.12
uv run --no-sync python --version
uv sync --locked --python 3.12 --group dev
uv run --no-sync python -m pytest -q -p no:cacheprovider
```

Run offline experiment commands through the same `uv run --no-sync python ...` prefix after synchronization. No API key, sudo, running controller, or Ryu import is needed for G1-G5. The G4 fresh-checkout reproduction runner and guide and the G5 manuscript/figures are now available; this earlier check establishes that development can begin in the existing environment. Passing today's tests does not establish that the specification/implementation defects in Section 5 are fixed.
