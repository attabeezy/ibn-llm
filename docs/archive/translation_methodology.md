# Intent-to-Flow Translation Methodology and Evaluation Protocol

**Status:** Normative Technical Specification  
**Version:** 1.0.0 (Post-CCNC Revision)  
**Target:** Safe, Validated Intent Compilation for SDN Controllers  

---

## 1. Scope and Design Principles

Natural language intent translation maps unstructured operator intent into structured controller instructions. Because generative language models are inherently stochastic, translation is treated strictly as an **untrusted upstream compiler**:
1. **Safety Separation**: A generated flow rule is never installed or deemed safe based on language generation alone; it must pass JSON schema validation and deterministic symbolic conflict gating.
2. **Field Partitioning**: Evaluation decouples safety-critical semantics (match criteria, forwarding actions) from non-derivable authoring metadata (arbitrary priority numbers, synthetic rule names).
3. **Denotational Semantic Equivalence**: Translation correctness is evaluated by packet-set inclusion ($[[r_{\text{pred}}]] = [[r_{\text{exp}}]]$) and action multiset equality ($A_{\text{pred}} \equiv_A A_{\text{exp}}$), rather than syntactic string or key equality.

---

## 2. Frozen Model and Generation Protocol

To ensure reproducible evaluation, the translation pipeline operates under a frozen, deterministic configuration:

| Parameter | Specification | Rationale |
|---|---|---|
| **Model Identifier** | `anthropic/claude-haiku-4.5` (via OpenRouter API) | Lightweight, low-latency instruction model |
| **API Route** | `https://openrouter.ai/api/v1` | Standard OpenAI-compatible API interface |
| **Sampling Temperature** | `0.0` | Eliminates decoding randomness for deterministic reproduction |
| **Top-p / Nucleus** | `1.0` | Standard greedy decoding at temperature 0.0 |
| **Max Tokens** | `512` | Sufficient for single flow rule JSON payload |
| **Response Format** | `{"type": "json_object"}` | Guarantees syntactically valid JSON output |
| **Schema Enforcement** | `_validate_schema` (in `src/parser/intent_parser.py`) | Enforces per-controller structural schemas |
| **Evaluation Split** | All 202 benchmark rows across 4 controllers | Complete evaluation with no cherry-picking |

---

## 3. Prompt Construction and Contamination Guard

### 3.1 System Prompt
```text
You are an SDN flow rule compiler. Given a plain English network intent and a target controller, output a single valid JSON flow rule for that controller. Output ONLY the JSON object — no explanation, no markdown fences.
```

### 3.2 Few-Shot In-Context Examples
The translation prompt supplies exactly two few-shot examples per controller to anchor the target schema. 

**Zero-Contamination Verification**:
Every few-shot example was synthesized with parameters chosen to be strictly disjoint from the IBNBench Intent2Flow test set:
- Switch datapaths: switch 2 and switch 3 (distinct from common test switch 1).
- IP addresses: `10.0.0.5` (never appears as target destination in benchmark rows).
- Ports: `53` (DNS), `2` (distinct from common test port 80 / 443 / ICMP).
- Formal Verification: No test intent string or flow rule appears in `FEW_SHOT_EXAMPLES`.

---

## 4. Field Partitioning Policy

Flow rule attributes are partitioned into two orthogonal classes:

### 4.1 Class 1: Safety-Critical Semantics
Attributes that determine which packets match and how they are transformed:
- **Match Header Fields**: `in_port`, `eth_type`, `eth_src`, `eth_dst`, `ip_proto`, `ipv4_src`, `ipv4_dst`, `tcp_src`, `tcp_dst`, `udp_src`, `udp_dst`, `icmpv4_type`.
- **Forwarding Instructions**: Output port numbers (`OUTPUT:port`), queue IDs (`QUEUE:qid`), packet drop directives (`DROP`).
- **Target Datapath**: Switch DPID when explicitly mentioned in the request.

### 4.2 Class 2: Non-Derivable Metadata
Attributes that represent dataset-authoring artifacts or controller-internal housekeeping:
- **Priority**: Dataset authors assigned arbitrary integers (e.g., `102`, `110`, `80`, `200`) without explicit priority mention in the English intent (e.g., *"In switch 1, forward PING to 10.0.0.1 through port 3"* contains zero signal indicating priority 102).
- **Rule Names and Identifiers**: Author-chosen labels (`"flow-name": "h1_ping"`, `"name": "intent_00"`, `"id": "1"`).
- **Control Flags**: Controller-specific boilerplate (`"active": "true"`, `"isPermanent": "true"`, `"timeout": 0`).
- **Table ID**: Omitted table defaults to Table 0.

### 4.3 Default Assignment Policy
When metadata fields cannot be derived from natural language intent:
1. **Priority Default**: Unspecified priorities default to `100` (or `0` for default catch-all rules).
2. **Table Default**: Unspecified flow tables default to Table `0`.
3. **Identifier Default**: Generated deterministically as `intent_<hash[:8]>`.

---

## 5. Multi-Tier Translation Evaluation Matrix

Translation performance is evaluated across five complementary tiers:

```mermaid
flowchart TD
    T1["Tier 1: Schema Validity Rate\n(JSON Schema Compliance)"]
    T2["Tier 2: Literal Raw Exact Match\n(Historical Baseline: Bit-for-Bit Equality)"]
    T3["Tier 3: Safety-Critical Exact Match\n(Exact Match on Match + Action Fields)"]
    T4["Tier 4: Denotational Semantic Equivalence\n(⟦r_pred⟧ = ⟦r_exp⟧ ∧ A_pred ≡_A A_exp)"]
    T5["Tier 5: Field-Level Precision, Recall, and F1\n(Structured Key-Value Attribute Fidelity)"]

    T1 --> T2 --> T3 --> T4 --> T5
```

1. **Tier 1: Schema Validity Rate**: $\frac{N_{\text{valid}}}{N_{\text{total}}}$, measuring the model's ability to produce structurally valid rules for each controller.
2. **Tier 2: Literal Exact Match**: $r_{\text{pred}} == r_{\text{exp}}$, measuring raw dictionary identity.
3. **Tier 3: Safety-Critical Match**: Equality of parsed safety-critical fields after stripping metadata.
4. **Tier 4: Denotational Semantic Equivalence**:
   $$\text{Semantic Equivalence} \iff [[r_{\text{pred}}]] = [[r_{\text{exp}}]] \land A_{\text{pred}} \equiv_A A_{\text{exp}}$$
   Computed via the formal conflict detector's packet-set denotation and action multiset equivalence.
5. **Tier 5: Structured Precision, Recall, and F1**:
   $$\mathrm{Precision} = \frac{|K_{\text{pred}} \cap K_{\text{exp}}|}{|K_{\text{pred}}|}, \quad \mathrm{Recall} = \frac{|K_{\text{pred}} \cap K_{\text{exp}}|}{|K_{\text{exp}}|}$$

---

## 6. Error Taxonomy

When semantic equivalence is not achieved, discrepancies are classified into:
1. `SCHEMA_ERROR`: Output violates JSON schema or fails canonical parsing.
2. `MISSING_MATCH_FIELD`: Required traffic discriminator (e.g. `tcp_dst`) omitted.
3. `WRONG_MATCH_VALUE`: Incorrect IP subnet, protocol number, or port.
4. `ACTION_MISMATCH`: Divergent forwarding port, missing queue, or incorrect drop.
5. `METADATA_DISCREPANCY`: Match and action semantics match 100%, differing only in non-derivable metadata.
