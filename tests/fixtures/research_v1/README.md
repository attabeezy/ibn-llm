# Frozen G2 corpus: research_v1.g2.1

Expectations were authored from `docs/formal_specification.md` v2.0.0 and
`docs/RESEARCH.md` section 6.1 before the first production validation run. The
authoring utility imports only the Python standard library and never invokes the
detector, parser, audit adjudicator, emulator, or benchmark loader. This is
retrospective validation, not preregistration or an unseen benchmark split.

`manifest.json` assigns every vector exactly one family, identifies source
contracts, fixes counts and hashes all five data files. Additional tags record
overlapping coverage. Validate the checked-in JSON; normal runs do not regenerate
it. `scripts/freeze_g2_corpus.py` is an authoring record, not a step in reproduction.
Any correction must preserve case identity and record its justification here.

## Expected outcomes and native meanings

The 64 vector expectations follow the relation/action/priority/context tables in
the specification. Eight cases occupy each required family. Rejected canonical
inputs carry expected per-side statuses and no interaction prediction.

The 16 equivalent meanings include twelve field-focused fixtures and four combined
fixtures. Every meaning has four literal native payloads and explicit expected
canonical context, match, action sequence, priority, table, and assumption list.
Native mappings and omission defaults follow the authoritative sources linked in
the specification's section 4 and the manifest; compatibility spellings are not
presented as native schema. ODL receives the explicit fixture switch assumption,
not an identity recovered from its payload. ONOS and ODL single-entry wrappers,
ONOS literal syntax, and ODL ordering independent of array position are exercised.

Each controller's 16 rejection cases comprise four malformed, four invalid
semantics, and eight unsupported cases. Ryu/Floodlight multiple-entry arrays reject
as malformed rather than being accepted wrappers. ONOS/ODL multi-entry wrappers
also reject. Exact explanatory prose is not frozen, but status, retained payload,
nonempty reasons, absent normalized rule, and absent binary prediction are required.

## Finite reference universe

`universe.json` publishes all varying and fixed dimensions. Enumeration yields
183 feasible packets: three non-IPv4 packets, and 180 IPv4 packets (three ingress
ports, six destinations, and ten protocol/transport alternatives). IPv4 protocols
1 and 253 contribute one packet each; TCP and UDP contribute four destination-port
choices each. Other header fields are fixed. Non-IPv4 packets have no IP/transport
fields; only TCP packets have TCP fields, only UDP packets have UDP fields, and only
ICMPv4 packets have the modeled ICMP type.

`reference_rules.json` freezes 32 match templates crossed with four behavior
configurations. The templates are four wildcard/ingress, eight destination, eight
protocol/port, and twelve conjunction predicates. Prerequisites are spelled out
explicitly. Every rule has a witness; the destination choices distinguish every
prefix boundary used here. The action/priority cross product contains DROP/0,
OUTPUT(1)/10, OUTPUT(2)/10, and QUEUE(0) then OUTPUT(1)/20. All 128 self-pairs and
all directional pairs are included: 16,384 total.

The reference evaluates plain dictionaries directly against enumerated packets.
It derives relations by set algebra, action equality by ordered list comparison,
and interaction/explanation from the written predicate and containment of the
higher-priority packet set. Production normalization is never used to prepare the
oracle input. All other supported fields, context cases, domain errors, and
normalization are exercised by the vectors and native fixtures rather than the
reduced reference experiment.

## Execution and acceptance

In the documented WSL Python 3.12 environment:

```bash
/home/ubuntu/.venvs/ibn-llm/bin/python scripts/validate_g2.py --output docs/results/research_v1
/home/ubuntu/.venvs/ibn-llm/bin/python -m pytest -q -p no:cacheprovider --tb=short
```

The CLI exits 0 on full agreement, 1 on recorded mismatches, and 2 when fixture or
execution errors prevent completion. No missing-data skips or external services
are allowed. `validation.json` records every required outcome, swap checks, packet
witness indices, input hashes, and source/environment provenance. It contains no
timestamp; identical source, corpus and environment reproduce identical bytes.

Agreement supports the published finite corpus, not universal controller
conformance, live installability, or proof over every IPv4 packet. G3 benchmark
measurements are recorded under `docs/results/research_v1/`; the G4 combined
reproduction runner is `scripts/run_research_validation.py`, documented in
`docs/REPRODUCE.md`.
