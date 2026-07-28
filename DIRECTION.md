# Research Contribution Direction

**Status:** Decided — Dir 2 (Conflict Detection), confirmed 2026-07-16 after building and evaluating a symbolic conflict detector against the real IBNBench FlowConflict data.

---

## Dataset Findings (pre-run analysis from GitHub)

### Intent2Flow
- ~50 samples per controller across Ryu, ONOS, ODL, Floodlight (~200 total)
- Schema: `instruction` (natural language) → `output` (controller-specific JSON flow rule)
- Intents appear template-generated with variation in protocol, port, IP, switch

### FlowConflict
- ODL: 60 labeled pairs (the earlier "~1763" figure was a raw `wc -l` line-count of `FlowConflict-ODL.csv`, which overcounts because the CSV has multi-line quoted fields — rule JSON strings with embedded newlines — so one logical row spans many physical lines; the true record count, confirmed via both `pandas.read_csv()` and `read_excel()`, is 60)
- ONOS: ~74 labeled pairs
- Ryu, Floodlight: xlsx format (run notebook to confirm sizes)
- Schema: Rule 1 + Rule 2 → Conflicting (Yes/No) + Type of Conflict
- Conflict types: **Shadowing, Imbrication, Correlation, Redundancy, Generalization**

---

## Candidate Directions

| Direction | Feasibility | Novelty | Decision |
|-----------|-------------|---------|----------|
| Dir 1: Cross-controller benchmark | Risky (4 controllers needed) | Medium | — |
| Dir 2: Conflict detection (primary) | Yes | High | **Recommended** |
| Dir 3: Latency/accuracy tradeoff | Yes | Medium | Runner-up |

---

## Chosen Direction

**[ ] Dir 1 — Cross-controller benchmark**  
**[x] Dir 2 — Conflict detection as first-class component** ← recommended, chosen  
**[ ] Dir 3 — Latency/accuracy tradeoff study**

*Check one box above after reviewing the notebook output and deciding.*

---

## Justification

Direction 2 was confirmed after implementing a symbolic, formal conflict detector (`src/conflict/`) and evaluating it against the real IBNBench FlowConflict data across all four controllers: binary conflict/no-conflict detection achieves F1 between 0.947 and 1.0 with zero false positives anywhere, deterministically and without any LLM calls — a strong, clearly novel result relative to prior work, which treats conflict checking as secondary or implicit. Cross-controller benchmarking (Dir 1) remained a secondary consideration only, since it would have added scope without a comparable ground-truth evaluation angle. See `project.md`'s Known Limitations section for the caveats found during evaluation (conflict-*type* classification has a real ceiling, independent of implementation quality).
