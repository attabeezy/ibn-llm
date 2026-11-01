# G1 implementation review

**Reviewed:** 2026-10-10  
**Decision:** G1 passes local implementation/specification review. G2-G5 remain open.  
**Source:** working-tree changes based on `8eb5e62789cce4719ea1a879415b77845a27b606`; no new commit was created. The final release revision is recorded at G5.

## Acceptance evidence

| G1 requirement | Reviewed artifacts and evidence |
|---|---|
| Written profile agrees with executable decisions | [Formal specification v2](formal_specification.md), [canonical model](../src/conflict/rule.py), [checker](../src/conflict/detector.py) and [targeted regressions](../tests/test_g1_profile.py) |
| Supported domains and prerequisites enforced at one canonical boundary | Both direct `Rule` construction and dictionary adaptation validate fields/actions/context; immutable match copies prevent ordinary post-construction bypass. Boundaries, contradictions, protocol separation and /0 semantics have regressions. |
| Ordered action programs and corrected precedence | Empty/explicit DROP equality, queue/output order, action bounds, equal-match shadowing, ties, argument swaps and same-action partial overlap are covered. |
| Four controller readers and explicit unsupported semantics | [Adapters](../src/conflict/parse_rule.py) reject unknown top-level/nested constructs, unsupported flags and invalid wrappers. Tests compare each of the 12 advertised fields across all four formats and all three effective actions. The specification links authoritative native mappings. |
| Structured outcomes retain evidence | [Result types](../src/conflict/results.py) preserve both original inputs, parse statuses, reasons, normalized rules, assumptions, contexts and relation/action/priority evidence. Rejections and unknown context have no binary prediction. Serialization and compatibility exception causes are tested. |
| Explicit dataset context policy | [Dataset policy](../src/dataset.py) pins selected paths/hashes and preserves original labels. Missing ODL switch identity receives a label-independent, hash-bound pair-local assumption; general parsing leaves it unknown. Conflicting supplied context rejects. |
| Bounded complexity stated correctly | Specification states O(F+A) checking time and O(F) auxiliary space, constant only under the enforced 12-field/two-action bound. Parsing and action-order sorting have separate costs. |
| Historical behavior does not silently enter release analysis | [Captured legacy implementation](../src/conflict/legacy/) is explicitly diagnostic. Legacy rules cannot enter the canonical checker. The old audit remains historical, and affected scientific score floors/exact taxonomy counts are replaced with semantic/accounting checks. |

Controller omission policy was resolved from primary documentation/source, not from
benchmark labels: Ryu's documented empty-action default requires a supplied native
datapath identity; Floodlight's optional actions default requires a named entry and
switch; ONOS's omitted treatment uses its builder's empty treatment. These are
recorded normalizations. Incomplete/null action containers remain rejected. Static
profile assumptions for omitted ONOS permanence/Floodlight activation are explicit.

The legacy exclusive-L2 Imbrication mapping is unchanged, including partial-overlap
ties, and cannot override the canonical ambiguous-precedence explanation. No
benchmark-driven heuristic tuning was performed.

## Verification

In the existing Ubuntu WSL environment, Python 3.12.13:

```bash
cd /mnt/c/Users/Dell/Projects/ibn-llm
/home/ubuntu/.venvs/ibn-llm/bin/python -m pytest -q -p no:cacheprovider --tb=short
```

**197 passed, no skips.** The suite includes experimental-module compatibility tests
and all 234 frozen benchmark rows receive explicit outcomes in the accounting
regressions. Dataset hashes are checked before loading. This review inspected the
specification, implementation, mapping coverage and rejection behavior; passing
historical tests alone was not used to close G1.

No API calls, running controllers, root privileges or dependency changes were
needed. The live prototype only required replacing canonical dataclass serialization
with `Rule.to_dict`; its operational behavior remains outside release evidence.
Existing unrelated workspace edits were preserved.

## Remaining gates and limits

These targeted G1 tests are not the fixed G2 corpus and do not establish independent
correctness. G2 still requires 64 canonical pair vectors, 64 native equivalent
encodings, 64 rejection inputs and 16,384 ordered reference comparisons. Native
mapping citations and the current profile are ready for that work.

No final benchmark scores, audit reports, diagnostic experiment results, timing
artifacts, reproduction runner or revised manuscript were generated. Those remain
G3-G5. The historical audit/evaluation sensitivity modes are not release-v1
adjudication evidence. Unsupported or malformed benchmark inputs are recorded
coverage outcomes, not a reason to weaken the profile or assert their labels wrong.
