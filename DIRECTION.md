# Research Contribution Direction

**Status:** Pending final decision (fill in after running `notebooks/01_ibnbench_exploration.ipynb`)

---

## Dataset Findings (pre-run analysis from GitHub)

### Intent2Flow
- ~50 samples per controller across Ryu, ONOS, ODL, Floodlight (~200 total)
- Schema: `instruction` (natural language) → `output` (controller-specific JSON flow rule)
- Intents appear template-generated with variation in protocol, port, IP, switch

### FlowConflict
- ODL: ~1763 labeled pairs (largest)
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
**[ ] Dir 2 — Conflict detection as first-class component** ← recommended  
**[ ] Dir 3 — Latency/accuracy tradeoff study**

*Check one box above after reviewing the notebook output and deciding.*

---

## Justification (fill in after deciding)

> _Write 1–2 sentences explaining why this direction was chosen over the alternatives, citing specific dataset properties or setup constraints that made it the best fit._
