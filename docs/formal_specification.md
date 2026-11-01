# Research-v1 formal specification and controller contracts

**Version:** 2.0.0, 2026-10-10  
**Authority:** [RESEARCH.md, Section 4](RESEARCH.md#4-fixed-technical-scope)  
**Status:** G1 implementation specification; G2 independent finite validation passes ([review](G2_REVIEW.md)).

## 1. Scope and canonical boundary

Analyze exactly two single-entry flow rules offline. There is no controller
installation, topology inference, multi-table traversal or operator-intent proof.
An interaction flag is a reason to inspect the pair, not a deployment-safety verdict.

A canonical rule is `r = (switch, table, priority, match, actions)`, with original
payload, provenance and recorded assumptions attached. `Rule`, `MatchField` and
`rule_from_dict` enforce the same profile. Validation cannot be disabled by
`strict=False` at the canonical boundary. Match mappings are immutable copies.
Invalid input never becomes a canonical rule carrying `parse_ok=False`.

| Dimension | Domain and canonical representation |
|---|---|
| `in_port`, output port | Integer 1..65535; a local profile bound, not the full OpenFlow port domain |
| `eth_type` | Integer 0..65535 |
| `ip_proto`, `icmpv4_type` | Integer 0..255 |
| TCP/UDP source/destination ports | Integer 0..65535 |
| `eth_src`, `eth_dst` | Exact six-octet MAC, lowercase colon-separated hexadecimal |
| `ipv4_src`, `ipv4_dst` | `IPv4Network`; host becomes /32, CIDR host bits are cleared |
| Queue ID | Integer 0..4294967295 |
| Priority | Integer 0..65535; omission defaults to 0, recorded |
| Table | Integer 0..254; omission defaults to 0, recorded |
| Switch | Known normalized identity, or unknown (`None`) |

Integers accept integer scalars or trimmed unsigned decimal/`0x` hexadecimal
strings. Booleans, floats, negative strings and malformed strings are invalid.
Explicit null priority/table values in native input are invalid; they are not omission.
MAC masks, numeric ranges, arbitrary masks, IPv6 match fields, VLAN, MPLS, tunnels,
packet transformations and general action/instruction programs are unsupported.
Only numeric CIDR prefix lengths are accepted, not dotted netmask spellings.

Switch normalization maps unsigned 64-bit integers, decimal/hex strings,
`of:<1..16 hex digits>`, eight-octet colon-separated datapath identifiers and
`openflow:<decimal ID>` to the same integer. Other nonempty strings remain opaque,
case-sensitive identities. Empty or malformed recognized identities are invalid.
Missing switch identity never means switch-agnostic matching.

## 2. Feasible packets, normalization and relations

The packet universe contains feasible Ethernet packets. IPv4 address and protocol
fields exist only for IPv4 (`eth_type=2048`); TCP ports exist only when the IPv4
protocol is 6, UDP ports only for 17, and ICMPv4 type only for 1. Other Ethernet
frames have no modeled IP/transport fields. A missing predicate means wildcard,
including absence of the corresponding header unless another predicate requires it.

Before computing relations, complete these prerequisite constraints:

| Present field | Required constraints |
|---|---|
| IPv4 source/destination, `ip_proto` | `eth_type=2048` |
| TCP source/destination | `eth_type=2048`, `ip_proto=6` |
| UDP source/destination | `eth_type=2048`, `ip_proto=17` |
| ICMPv4 type | `eth_type=2048`, `ip_proto=1` |

A missing prerequisite is inserted and recorded as `prerequisite:<field>=<value>`.
An explicit contradictory prerequisite or simultaneous incompatible transport
fields is invalid semantics. Completing `ip_proto` to IPv4 follows this bounded
IPv4 model; it is not a statement about all controller encodings of IP protocol.
These assumptions do not establish that a live controller accepts the original input.

Let `S(r)` be the feasible packets satisfying every normalized match predicate.
Every valid canonical rule has a nonempty packet space. The five exclusive relations
are disjoint, equal, strict subset, strict superset and partial overlap (`overlap`).
They refer to `S(r1)` relative to `S(r2)`, independently of processing context.

Exact scalar/MAC constraints are equal or disjoint. IPv4 CIDRs are equal, nested or
disjoint. Omission is the universal domain. An IPv4 /0 contributes no address
restriction, but its required IPv4 EtherType remains: `/0` is equal to an unconstrained
address within IPv4, not equal to a wildcard Ethernet rule.

Conjunction is disjoint if a dimension is disjoint. Otherwise it is equal if every
dimension is equal, subset/superset if all dimensions point in that direction,
and partial overlap if strict directions differ. Prerequisite closure makes
protocol contradictions visible in the EtherType/protocol dimensions. Within each
compatible protocol branch, remaining fields have independent nonempty domains;
therefore coordinate containment and the existence of witnesses establish the
rule-level relation. This is a correctness argument for the bounded model, not a
mechanically proved implementation or universal controller-conformance claim.

## 3. Ordered effective actions and interaction explanations

Canonical action programs are exactly:

- `("DROP",)`;
- `("OUTPUT:<port>",)`;
- `("QUEUE:<queue ID>", "OUTPUT:<port>")`.

An explicitly empty supported action sequence becomes `("DROP",)` independently
of raw text. Unknown actions, queue-only programs, output-before-queue, repeated
outputs/queues and mixed drop/output are unsupported. Sequence order is retained;
equality is ordered canonical tuple equality, not multiset equality.

Rules in distinct known switch or table contexts receive
`separate_processing_contexts` and a false local interaction flag. This is not
network-wide noninterference. If context remains unknown, no binary prediction is
made, even when the context-independent packet relation can be computed.

For the same known or recorded context, the binary predicate is:

`intersects(S1,S2) AND (actions differ OR one space contains the other)`.

| Relation/actions/priority | Interaction | Canonical explanation |
|---|---|---|
| Disjoint | False | `disjoint` |
| Containment or equality, equal actions | True | `redundancy` |
| Partial overlap, equal actions | False | `partial_overlap_same_action` |
| Any intersection, different actions, equal priorities | True | `ambiguous_precedence` |
| Equal spaces, different actions, unequal priorities | True | `complete_shadowing` |
| Strict containment, different actions, broader rule strictly higher | True | `complete_shadowing` |
| Strict containment, different actions, narrower rule strictly higher | True | `higher_priority_exception` |
| Partial overlap, different actions, unequal priorities | True | `partial_overlap_different_actions` |

Ties never assume incumbent/installation-order precedence. `priority_order` returns
`None` on a tie. Argument swapping reverses subset/superset and first/second priority
direction, while leaving the interaction and explanation invariant.

Original benchmark types are retained as annotations, not ground truth derived
from these explanations:

| Original label | Related canonical explanation; not an asserted equivalence |
|---|---|
| Redundancy | `redundancy` |
| Shadowing | `complete_shadowing`; ties are ambiguous |
| Generalization | `higher_priority_exception`; ties are ambiguous |
| Correlation | `partial_overlap_different_actions`; ties are ambiguous |
| Imbrication | Not uniquely determined by canonical semantics |
| Undocumented labels, including Overlap | Preserved; not uniquely determined |

The existing exclusive-L2-field Imbrication heuristic is unchanged and exposed only
as `legacy_type` for compatibility. It was calibrated after benchmark inspection.
It cannot override canonical explanations, and is not expanded or tuned in v1.

## 4. Controller feature matrix and accepted contracts

`N` means preserved through explicit canonical normalization, `C` means documented
compatibility spelling with a recorded reason, and `R` means rejected. These are
bounded readers of the existing representations, not claims of full controller support.

| Canonical feature | Ryu | ONOS | OpenDaylight | Floodlight |
|---|---|---|---|---|
| `in_port` | N: `match.in_port` | N: `IN_PORT.port` | N: `match.in-port` | N: `in_port` |
| `eth_type` | N: `match.eth_type` | N: `ETH_TYPE.ethType` | N: `ethernet-match.ethernet-type.type` | N: `eth_type` |
| `eth_src`, `eth_dst` | N: matching names | N: `ETH_SRC/ETH_DST.mac` | N: `ethernet-source/ethernet-destination.address` | N: matching names |
| IPv4 source/destination | N: matching names | N: `IPV4_SRC/IPV4_DST.ip` | N: `ipv4-source/ipv4-destination` | N: matching names |
| `ip_proto` | N: matching name | N: `IP_PROTO.protocol` | N: `ip-match.ip-protocol` | N: matching name |
| TCP source/destination | N: matching names | N: `TCP_SRC/TCP_DST.tcpPort` | N: `tcp-source-port/tcp-destination-port` | N: matching names |
| UDP source/destination | N: matching names | N: `UDP_SRC/UDP_DST.udpPort` | N: `udp-source-port/udp-destination-port` | N: matching names |
| `icmpv4_type` | N: matching name | N: `ICMPV4_TYPE.icmpType` | N: `icmpv4-match.icmpv4-type` | N: matching name |
| OUTPUT | N: `OUTPUT.port` or `OUTPUT:port` | N: `OUTPUT.port` | N: `output-action.output-node-connector` | N: `output=port` |
| Queue selection | N: `SET_QUEUE.queue_id`; C: `QUEUE.queue_id` | N: `QUEUE.queueId` | N: `set-queue-action.queue-id` | N: `set_queue=id`; C: `queue=id` |
| DROP | N: empty/default actions; C: explicit DROP | N: empty instructions, NOACTION or omitted treatment | N: empty instruction/action arrays or `drop-action:{}` | N: empty/default actions string; C: `drop` |
| Switch | N: `dpid` | N: `deviceId` | Unknown unless explicit external assumption | N: `switch` |
| Table | N: `table_id` | N: `tableId` | N: `table_id` | N: `table` |
| Priority | N: `priority` | N: `priority` | N: `priority` | N: `priority` |
| Names/cookies/authoring IDs | Provenance only | Provenance only | Provenance only | Provenance only |
| Unsupported match/action/instruction constructs | R | R | R | R |

### Accepted syntax and containers

Ryu, ODL and Floodlight accept JSON objects. ONOS accepts JSON first, then the
existing Python-literal dictionary form using `ast.literal_eval`; executable
expressions are never evaluated. Duplicate object keys, invalid JSON constants,
wrong container types and incomplete containers are malformed.

Ryu and Floodlight accept one unwrapped object. ONOS also accepts
`{"flows": [one object]}`; ODL also accepts
`{"flow-node-inventory:flow": [one object]}`. Wrappers must contain exactly one
entry and no extra keys. No reader silently chooses entry zero.

Ryu actions are an array; Floodlight actions are a string; ODL requires
`instructions.instruction` as an array. Null/incomplete containers are malformed.
Ryu permits omitted actions when a datapath identity is present, following the
documented ofctl_rest empty-action default. Floodlight permits omitted actions in
a named entry with a switch, following its optional-action contract. Both defaults
are recorded as `normalization:<controller>:omitted_actions=DROP`. Incomplete
payloads without these identifying fields do not acquire an implicit DROP meaning.
An ODL block supports only `apply-actions.action`; multiple instruction blocks and
other instruction kinds are unsupported. A single instruction/action may omit order;
multiple actions require distinct explicit unsigned 32-bit orders and are evaluated
in ascending order. Mixed explicit/implicit or duplicate orders are invalid semantics.
Native port leaves use bounded local numeric values; reserved or qualified connector
strings do not receive an inferred local meaning.

ONOS accepts omitted selector as wildcard, but a present selector requires a
criteria array. A present treatment requires an instructions array. Omitted
treatment uses the documented `DefaultFlowRule.Builder` empty-treatment default,
recorded as `normalization:ONOS:omitted_treatment=DROP`. A lone NOACTION is DROP;
combining it with forwarding rejects. Port-specific QUEUE, deferred treatments,
TABLE/GROUP/METER and transformations are unsupported.

ONOS UDP criteria keyed `tcpPort` and TCP criteria keyed `port` retain their existing
compatibility normalization, recorded separately from native syntax. Conflicting
aliases or duplicate criteria are invalid semantics. Nested masked criteria and
unrecognized attributes are rejected. Floodlight `queue` and `drop`, and Ryu canonical
DROP/QUEUE spellings, are compatibility spellings rather than invented native schema.

### Behavior flags and metadata

Only zero idle/hard timeouts and zero Ryu flags are supported. ONOS timeout must be
zero and explicit `isPermanent` must be true. Explicit Floodlight `active` must be
true; entry type must be `flow`. Boolean values or case-insensitive true/false strings
are recognized; other values are invalid. Omitted ONOS permanence and Floodlight
activation are recorded static-profile assumptions. Nonzero timeouts, disabled or
temporary entries, unknown flags and other behavior-bearing attributes reject.

Only declared provenance fields are removed from semantic analysis. Priority,
context and behavioral flags are never treated as harmless metadata. Unknown keys
at every supported nesting level reject instead of disappearing.

### Authoritative mapping sources

These sources were checked on 2026-10-10. Native-format support is bounded by the
contracts above; defaults and compatibility analysis do not promise installability.

- [Ryu ofctl_rest match/action documentation](https://ryu.readthedocs.io/en/latest/app/ofctl_rest.html): native field names and SET_QUEUE.
- ONOS [CriterionCodec](https://github.com/opennetworkinglab/onos/blob/master/core/common/src/main/java/org/onosproject/codec/impl/CriterionCodec.java), [criterion encoder](https://github.com/opennetworkinglab/onos/blob/master/core/common/src/main/java/org/onosproject/codec/impl/EncodeCriterionCodecHelper.java), [instruction encoder](https://github.com/opennetworkinglab/onos/blob/master/core/common/src/main/java/org/onosproject/codec/impl/EncodeInstructionCodecHelper.java), [FlowRuleCodec](https://github.com/opennetworkinglab/onos/blob/master/core/common/src/main/java/org/onosproject/codec/impl/FlowRuleCodec.java) and [DefaultFlowRule](https://github.com/opennetworkinglab/onos/blob/master/core/api/src/main/java/org/onosproject/net/flow/DefaultFlowRule.java): criteria, queue/output, tableId and omitted-treatment default.
- ODL [flow examples](https://docs.opendaylight.org/projects/openflowplugin/en/latest/users/flow-examples.html), [flow YANG](https://github.com/opendaylight/openflowplugin/blob/master/model/model-flow-base/src/main/yang/opendaylight-flow-types.yang) and [action YANG](https://github.com/opendaylight/openflowplugin/blob/master/model/model-flow-base/src/main/yang/opendaylight-action-types.yang): nested matches, ICMPv4, ordered apply-actions, queue and drop containers.
- Floodlight [Static Entry Pusher API](https://floodlight.atlassian.net/wiki/spaces/floodlightcontroller/pages/1343518/static%2B) and [StaticEntryPusher](https://github.com/floodlight/floodlight/blob/master/src/main/java/net/floodlightcontroller/staticentry/StaticEntryPusher.java): optional actions/DROP, match/action names, table, activation and timeouts.

## 5. Structured APIs, dataset context and diagnostic compatibility

`parse_rule_result(raw, controller, context=ContextAssumption(...))` always runs
strictly and offline. It returns `ParseResult` with accepted/malformed/unsupported/
invalid_semantics status, original payload, canonical rule if accepted, reasons and
an underlying exception for compatibility. `to_dict()` exports JSON-compatible evidence.

`analyze_pair(Rule | ParseResult, Rule | ParseResult)` returns `PairAnalysis` with
both parse outcomes, normalized rules and assumptions, context, relation, action
equality, priority direction, explanation, nullable interaction and legacy mapping.
`analyze_rules(raw1, raw2, controller, context=...)` combines parsing and analysis.
Rejected sides are both retained. Pair outcome precedence is malformed, unsupported,
invalid_semantics, then context/analysis; per-rule statuses preserve simultaneous causes.
No rejected or unknown-context pair has a binary prediction.

`parse_rule` retains `(rule, False)` for accepted inputs and raises
`UnparseableRuleError` with status and original cause on rejection. LLM fallback is
rejected. `detect_conflict` retains `(interaction, legacy_type)` for analyzable
canonical pairs and raises `UnknownContextError` when context is unknown.

An explicit context assumption fills only missing switch identity and requires a
reason. A contradictory supplied/native switch is invalid semantics. The frozen
ODL dataset uses pair-local same-switch tokens keyed by `(ODL, source SHA-256,
zero-based row index)`, supplied by `dataset.flow_conflict_context`. Different rows
have different tokens. This is a dataset analysis assumption, not switch identity
recovered from the ODL payload, and uses no labels or predictions. General parsing
has no implicit same-switch assumption. Frozen inputs and hashes come from research
contract section 8; missing or changed inputs fail clearly. Original labels remain
in loader attributes alongside source identity and normalized labels.

`parse_rule(strict=False)` explicitly selects the captured historical parser and
returns a legacy rule. Use `conflict.legacy.detector.detect_conflict` for that
historical diagnostic only. Legacy rules cannot enter the release checker. The
historical audit module uses that captured implementation and is not release-v1
adjudication evidence. Release measurement and sensitivity views are produced by
`scripts/run_g3.py` ([G3 review](G3_REVIEW.md)); legacy sensitivity modes remain
historical and exploratory only.

## 6. Algorithm, complexity and evidence limits

```
parse both rules, retaining both outcomes
if either rejects: return reasons and no binary prediction
compute normalized relation, ordered action equality and priority direction
if known contexts differ: return separate processing contexts, false
if context unknown: return unknown context, no binary prediction
if disjoint: return false
if actions agree: return true exactly for containment/equality
if priorities tie: return ambiguous precedence, true
if spaces equal or higher-priority rule contains lower: return shadowing, true
if higher-priority rule is strictly narrower: return higher-priority exception, true
return partial overlap with different actions, true
```

Let `F` be the union of constrained fields and `A` total canonical actions. Checking
requires O(F+A) time and O(F) auxiliary space; exact values and fixed-width IPv4
CIDRs have constant comparison cost. The enforced profile has 12 fields and at
most two actions per rule, so checking is bounded constant cost. Parsing additionally
costs O(B) in payload size and O(n log n) for explicit ODL action ordering; reject
oversized action programs after inspecting them, without claiming parsing is constant.

G1 targeted regressions establish implementation agreement with these definitions.
The fixed independent finite reference, native encoding/rejection corpus and
`validation.json` pass G2 ([review](G2_REVIEW.md)): all 64 vectors, 64 encodings,
64 rejections and 16,384 ordered reference comparisons agree with their contracts.
This is finite validation, not proof over all packets or controller conformance.
Benchmark measurements/audit pass G3 ([review](G3_REVIEW.md)); no score floor or
detector-derived perfect-score subset is a G1 correctness criterion.
