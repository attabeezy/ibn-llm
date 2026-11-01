"""G2 corpus checks, production/reference comparison, and deterministic evidence."""
from __future__ import annotations
from collections import Counter
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys

from conflict.detector import analyze_pair
from conflict.parse_rule import ContextAssumption, parse_rule_result
from conflict.results import ParseResult
from conflict.rule import ContractViolationError, UnsupportedFeatureError, rule_from_dict
from research_validation import reference

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures/research_v1"
SEMANTIC_KEYS = ("outcome", "context", "relation", "action_equal", "priority", "interaction", "explanation")
FAMILIES = ("match_relations", "wildcard_cidr", "prerequisites", "actions", "priority", "context", "invalid_domains", "unsupported")
CONTROLLERS = ("Ryu", "ONOS", "ODL", "Floodlight")
COUNTS = dict(vectors=64, equivalent_rules=16, encodings=64, rejections=64, reference_rules=128, reference_pairs=16384)
FILES = {"vectors.json", "equivalents.json", "rejections.json", "reference_rules.json", "universe.json"}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_corpus(directory: Path = FIXTURES) -> dict:
    """Validate frozen bytes and independent structural/coverage requirements."""
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    require(manifest["counts"] == COUNTS, "Manifest must retain the fixed G2 budget")
    require(manifest["families"] == list(FAMILIES), "Manifest must retain all eight families")
    require(set(manifest["files"]) == FILES, "Missing or unexpected fixture files")
    for name, expected_hash in manifest["files"].items():
        require(digest(directory / name) == expected_hash, f"Fixture hash mismatch: {name}")
    corpus = {name.removesuffix(".json"): json.loads((directory / name).read_text(encoding="utf-8")) for name in FILES}
    corpus["manifest"] = manifest
    corpus["hashes"] = {**manifest["files"], "manifest.json": digest(directory / "manifest.json")}
    require(len(corpus["vectors"]) == 64, "Expected exactly 64 vectors")
    require(Counter(c["family"] for c in corpus["vectors"]) == Counter({f: 8 for f in FAMILIES}), "Expected eight vectors per family")
    require(len(corpus["equivalents"]) == 16, "Expected exactly 16 equivalent rules")
    require(len(corpus["rejections"]) == 64, "Expected exactly 64 native rejections")
    require(Counter(c["controller"] for c in corpus["rejections"]) == Counter({c: 16 for c in CONTROLLERS}), "Expected 16 rejections per controller")
    require(len(corpus["reference_rules"]) == 128, "Expected exactly 128 reference rules")
    ids = []
    fields = set()
    actions = set()
    for case in corpus["equivalents"]:
        require(set(case["expected"]) == {"dpid", "table_id", "priority", "match", "actions"}, "Incomplete equivalent-rule expectation")
        require(len(case["encodings"]) == 4 and {e["controller"] for e in case["encodings"]} == set(CONTROLLERS), "Each equivalent rule needs all four encodings")
        fields.update(case["expected"]["match"])
        actions.add(tuple(a.split(":")[0] for a in case["expected"]["actions"]))
        ids.extend(e["id"] for e in case["encodings"])
        for encoding in case["encodings"]:
            require(isinstance(encoding["raw"], str), "Native payload must be literal text")
            require(isinstance(encoding["expected_assumptions"], list), "Missing encoding assumptions")
    require(fields == {"in_port", "eth_src", "eth_dst", "eth_type", "ipv4_src", "ipv4_dst", "ip_proto", "tcp_src", "tcp_dst", "udp_src", "udp_dst", "icmpv4_type"}, "Incomplete advertised field coverage")
    require(actions == {("DROP",), ("OUTPUT",), ("QUEUE", "OUTPUT")}, "Incomplete effective-action coverage")
    for key in ("vectors", "equivalents", "rejections", "reference_rules"):
        ids.extend(case["id"] for case in corpus[key])
    require(len(ids) == len(set(ids)), "Duplicate fixture ID")
    for case in corpus["vectors"]:
        expected = case["expected"]
        if expected["outcome"] in ("analyzed", "unknown_context"):
            require(set(expected) == set(SEMANTIC_KEYS), f"Incomplete vector expectation: {case['id']}")
        else:
            require(expected["outcome"] in ("unsupported", "invalid_semantics"), "Invalid canonical rejection status")
            require(len(expected["parse_statuses"]) == 2 and expected["interaction"] is None, "Incomplete rejection expectation")
    for controller in CONTROLLERS:
        require(Counter(c["expected_status"] for c in corpus["rejections"] if c["controller"] == controller) == Counter(malformed=4, invalid_semantics=4, unsupported=8), "Unexpected rejection coverage")
    return corpus


def canonical_parse(data):
    raw = json.dumps(data, sort_keys=True)
    try:
        return ParseResult("canonical", raw, "accepted", rule_from_dict({**data, "raw": raw}))
    except UnsupportedFeatureError as error:
        return ParseResult("canonical", raw, "unsupported", reasons=(str(error),), error=error)
    except ContractViolationError as error:
        return ParseResult("canonical", raw, "invalid_semantics", reasons=(str(error),), error=error)


def differences(expected, observed):
    return {key: dict(expected=value, observed=observed.get(key)) for key, value in expected.items() if observed.get(key) != value}


def semantics(result):
    return {key: getattr(result, key) for key in SEMANTIC_KEYS}


def record(case_id, expected, observed, mismatches=None, **extra):
    mismatch = differences(expected, observed) if mismatches is None else mismatches
    return dict(id=case_id, expected=expected, observed=observed, passed=not mismatch, mismatches=mismatch, **extra)


def swapped(expected):
    return {**expected, "relation": {"subset": "superset", "superset": "subset"}.get(expected["relation"], expected["relation"]),
            "priority": {"first_higher": "second_higher", "second_higher": "first_higher"}.get(expected["priority"], expected["priority"])}


def validate(corpus: dict) -> dict:
    """Compute every outcome without stopping after a semantic mismatch."""
    vectors, encodings, rejections, pairs = [], [], [], []
    for case in corpus["vectors"]:
        first, second = canonical_parse(case["first"]), canonical_parse(case["second"])
        result = analyze_pair(first, second)
        observed = {**semantics(result), "parse_statuses": [first.status, second.status]}
        mismatch = differences(case["expected"], observed)
        for name, parsed in (("first", first), ("second", second)):
            required = case.get(f"{name}_assumptions", [])
            if required and (parsed.rule is None or not set(required) <= set(parsed.rule.assumptions)):
                mismatch[f"{name}_assumptions"] = dict(expected=required, observed=list(parsed.rule.assumptions) if parsed.rule else [])
            if parsed.status != "accepted" and (parsed.rule is not None or not parsed.reasons):
                mismatch[f"{name}_rejection_evidence"] = "Rejected input requires reasons and no rule"
        vectors.append(record(case["id"], case["expected"], observed, mismatch, evidence=result.to_dict(), family=case["family"]))
    for case in corpus["equivalents"]:
        for encoding in case["encodings"]:
            ctx = ContextAssumption(**encoding["context"]) if encoding["context"] else None
            parsed = parse_rule_result(encoding["raw"], encoding["controller"], context=ctx)
            wanted = dict(status="accepted", **case["expected"], assumptions=encoding["expected_assumptions"])
            observed = dict(status=parsed.status)
            if parsed.rule:
                data = parsed.rule.to_dict()
                observed.update({key: data[key] for key in case["expected"]})
                observed["assumptions"] = sorted(data["assumptions"])
            mismatch = differences(wanted, observed)
            if parsed.raw != encoding["raw"] or parsed.rule and parsed.rule.raw != encoding["raw"]:
                mismatch["raw_preservation"] = "Payload was changed"
            encodings.append(record(encoding["id"], wanted, observed, mismatch, evidence=parsed.to_dict()))
    for case in corpus["rejections"]:
        parsed = parse_rule_result(case["raw"], case["controller"])
        pair = analyze_pair(parsed, parsed)
        wanted = dict(status=case["expected_status"], outcome=case["expected_status"], interaction=None, rule=None, has_reasons=True, raw=case["raw"])
        observed = dict(status=parsed.status, outcome=pair.outcome, interaction=pair.interaction,
                        rule=parsed.rule.to_dict() if parsed.rule else None, has_reasons=bool(parsed.reasons), raw=parsed.raw)
        rejections.append(record(case["id"], wanted, observed, evidence=parsed.to_dict()))
    packet_list = reference.packets(corpus["universe"])
    require(len(packet_list) == 183, "The frozen universe must enumerate 183 packets")
    require(len({json.dumps(packet, sort_keys=True) for packet in packet_list}) == 183, "Duplicate packet in frozen universe")
    frozen = corpus["reference_rules"]
    spaces = [reference.matching_packets(case["rule"], packet_list) for case in frozen]
    require(all(spaces), "A frozen reference rule lacks a packet witness")
    production = [rule_from_dict(case["rule"], controller="canonical") for case in frozen]
    for case, rule in zip(frozen, production):
        require(all(rule.to_dict()[key] == value for key, value in case["rule"].items()),
                f"Reference input must be explicitly normalized: {case['id']}")
    results = [[analyze_pair(a, b) for b in production] for a in production]
    for i, first in enumerate(frozen):
        for j, second in enumerate(frozen):
            wanted = reference.compare(first["rule"], second["rule"], spaces[i], spaces[j])
            observed = semantics(results[i][j])
            mismatch = differences(wanted, observed)
            swap_mismatch = differences(swapped(observed), semantics(results[j][i]))
            if swap_mismatch:
                mismatch["argument_swap"] = swap_mismatch
            pairs.append(record(f"pair:{first['id']}:{second['id']}", wanted, observed, mismatch,
                                first=first["id"], second=second["id"], swap_passed=not swap_mismatch))
    sections = dict(vectors=vectors, encodings=encodings, rejections=rejections, reference_pairs=pairs)
    totals = {name: dict(total=len(rows), passed=sum(r["passed"] for r in rows), failed=sum(not r["passed"] for r in rows)) for name, rows in sections.items()}
    return dict(schema_version="research_v1.g2.1", passed=all(t["failed"] == 0 for t in totals.values()),
                summary=totals, corpus=corpus["manifest"], fixture_hashes=corpus["hashes"],
                universe=dict(definition=corpus["universe"], packet_count=len(packet_list), packets=packet_list),
                reference_rules=[{**case, "packet_count": len(space), "packet_indices": sorted(space)} for case, space in zip(frozen, spaces)],
                independence="Reference imports only Python standard library, consumes frozen normalized rules, and enumerates feasible packets; no production helpers, benchmark labels, audit, or emulator.",
                limitations="Finite published packet universe and frozen corpus; not universal controller conformance or proof over all IPv4 packets.", **sections)


def provenance() -> dict:
    paths = sorted(list((ROOT / "src/conflict").glob("*.py")) + list((ROOT / "src/research_validation").glob("*.py")) +
                   [ROOT / "scripts/validate_g2.py", ROOT / "scripts/freeze_g2_corpus.py", ROOT / "tests/test_research_validation.py",
                    FIXTURES / "README.md", ROOT / "docs/formal_specification.md", ROOT / "docs/RESEARCH.md", ROOT / "uv.lock", ROOT / "pyproject.toml"])
    def git(*args):
        try:
            return subprocess.check_output(["git", *args], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
        except (OSError, subprocess.CalledProcessError):
            return "unknown"
    return dict(python=sys.version, platform=platform.platform(), source_revision=git("rev-parse", "HEAD"),
                source_hashes={p.relative_to(ROOT).as_posix(): digest(p) for p in paths},
                lock_sha256=digest(ROOT / "uv.lock"))


def run(output: Path, fixture_directory: Path = FIXTURES) -> dict:
    report = validate(load_corpus(fixture_directory))
    report["provenance"] = provenance()
    output.mkdir(parents=True, exist_ok=True)
    target = output / "validation.json"
    temporary = output / "validation.json.tmp"
    temporary.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    temporary.replace(target)
    return report
