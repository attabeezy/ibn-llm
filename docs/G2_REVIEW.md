# G2 independent validation review

**Reviewed:** 2026-10-10  
**Decision:** G2 passes local corpus/reference review. G3 later passed separately; G4-G5 remain open.  
**Source:** working-tree changes based on `8eb5e62789cce4719ea1a879415b77845a27b606`;
no new commit was created. The generated report records hashes of the implementation,
validation harness, specification, corpus, and dependency lock. G5 records the final
release revision.

## Acceptance evidence

| Requirement | Evidence and outcome |
|---|---|
| Frozen vectors | [Corpus manifest](../tests/fixtures/research_v1/manifest.json), [vectors](../tests/fixtures/research_v1/vectors.json): 64/64 pass, exactly eight per required family |
| Equivalent native meanings | [Equivalent fixtures](../tests/fixtures/research_v1/equivalents.json): 16 meanings, 64/64 encodings pass; all twelve fields, all three actions, context/defaults and canonical normalization covered |
| Strict rejection contracts | [Rejections](../tests/fixtures/research_v1/rejections.json): 64/64 pass, sixteen per controller; expected status, original input, nonempty reasons and no rule/prediction checked |
| Independent finite experiment | [Interpreter](../src/research_validation/reference.py), [128 frozen rules](../tests/fixtures/research_v1/reference_rules.json), [universe](../tests/fixtures/research_v1/universe.json): 16,384/16,384 ordered comparisons pass, including 128 self-pairs and every swap check |
| Complete structured evidence | [validation.json](results/research_v1/validation.json): per-case/pair expected and observed outcomes, mismatch registries, packet witnesses, hashes and source/environment provenance |
| Harness integrity | [Tests](../tests/test_research_validation.py) verify incorrect expectations fail, changed/missing/incomplete corpora and duplicate IDs fail, feasible headers, direct packet witnesses, independent imports and deterministic outcomes |

Expected vector outcomes were authored from the written definitions before the
first production run. Review checked the five relation cases, IPv4 /0/host/prefix
semantics, implicit prerequisites and contradictions, ordered action programs,
priority ties/equal-space shadowing, switch/table context, and rejected domains.
Native fixture mappings follow the G1 authoritative mapping contracts; no mapping
was invented or benchmark annotation used to choose an expectation.

The reference accepts plain normalized JSON dictionaries and imports only standard
library modules. It does not use `Rule`, production normalization, detector relation
or action helpers, audit adjudication, or the controller emulator. It evaluates each
predicate against packets with explicit header presence, then derives relations
using set algebra and explanations using higher-priority set containment. The
production adapter and checker are invoked separately by the validation harness.

All 128 reference rules have packet witnesses. The 183-packet universe distinguishes
the ingress, destination-prefix, protocol and destination-port boundaries used by
the frozen rules. Non-IPv4 packets distinguish Ethernet wildcard from IPv4 /0;
TCP/UDP/ICMP fields exist only in their feasible protocol branch. Other supported
fields are fixed here and validated by the vectors and native fixtures.

## Verification

In Ubuntu WSL, Python 3.12.13:

```bash
cd /mnt/c/Users/Dell/Projects/ibn-llm
/home/ubuntu/.venvs/ibn-llm/bin/python scripts/validate_g2.py --output docs/results/research_v1
/home/ubuntu/.venvs/ibn-llm/bin/python -m pytest -q -p no:cacheprovider --tb=short
```

**207 passed, no skips.** All required validation counts pass. A repeated G2 run
produces byte-identical `validation.json` in the same source/environment state.
No production semantic repairs or fixture expectation corrections were necessary.
No API calls, controller processes, root privileges, dependency changes, or
benchmark scoring/timing were involved. Existing unrelated workspace edits were
preserved.

## Limits and next gate

This establishes independent finite-reference agreement on the published corpus,
not mechanically proved implementation correctness, universal controller
conformance, or live installability. It is retrospective validation on an already
inspected project's model, not an untouched test split or an external reviewer
endorsement. The authoring record and corpus policy are in the
[fixture README](../tests/fixtures/research_v1/README.md).

G3 measurement/audit later passed ([G3 review](G3_REVIEW.md)). The G2 CLI remains
available; the combined fresh-checkout runner is a G4 deliverable.
