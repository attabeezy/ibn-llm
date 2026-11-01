"""Fixed G2 acceptance and tests that the harness detects damaged evidence."""
import ast
import copy
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from research_validation import reference
from research_validation.validation import FIXTURES, load_corpus, validate


@pytest.fixture(scope="module")
def corpus():
    return load_corpus()


@pytest.fixture(scope="module")
def report(corpus):
    return validate(corpus)


def test_fixed_g2_acceptance(report):
    assert report["passed"], {
        section: [r["id"] for r in report[section] if not r["passed"]]
        for section in report["summary"]
    }
    assert {name: counts["total"] for name, counts in report["summary"].items()} == {
        "vectors": 64, "encodings": 64, "rejections": 64, "reference_pairs": 16384}
    assert all(counts["failed"] == 0 for counts in report["summary"].values())
    assert len(report["reference_rules"]) == 128
    assert all(rule["packet_count"] > 0 for rule in report["reference_rules"])
    assert all(row["swap_passed"] for row in report["reference_pairs"])


def test_packet_universe_has_feasible_headers(corpus):
    packets = reference.packets(corpus["universe"])
    assert len(packets) == 183
    for packet in packets:
        protocol = packet.get("ip_proto")
        assert ("ipv4_dst" in packet) == (packet["eth_type"] == 2048)
        assert ("tcp_dst" in packet) == (protocol == 6)
        assert ("udp_dst" in packet) == (protocol == 17)
        assert ("icmpv4_type" in packet) == (protocol == 1)


def test_reference_set_algebra_with_known_witnesses(corpus):
    universe = reference.packets(corpus["universe"])
    def rule(match, actions=None, priority=0):
        return dict(dpid=1, table_id=0, priority=priority, match=match,
                    actions=["DROP"] if actions is None else actions)
    wildcard = rule({})
    ipv4 = rule({"eth_type": 2048, "ipv4_dst": "0.0.0.0/0"})
    arp = rule({"eth_type": 2054})
    spaces = [reference.matching_packets(r, universe) for r in (wildcard, ipv4, arp)]
    assert len(spaces[0]) == 183 and len(spaces[1]) == 180 and len(spaces[2]) == 3
    assert reference.compare(ipv4, wildcard, spaces[1], spaces[0])["relation"] == "subset"
    assert reference.compare(ipv4, arp, spaces[1], spaces[2])["relation"] == "disjoint"
    first = rule({"in_port": 1})
    second = rule({"eth_type": 2048, "ip_proto": 6, "tcp_dst": 80})
    left = reference.matching_packets(first, universe)
    right = reference.matching_packets(second, universe)
    assert left & right and left - right and right - left
    result = reference.compare(first, second, left, right)
    assert result["relation"] == "overlap" and result["interaction"] is False


def test_reference_imports_only_standard_library():
    tree = ast.parse(Path(reference.__file__).read_text(encoding="utf-8"))
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            modules.add(node.module.split(".")[0])
    assert modules <= {"__future__", "ipaddress", "itertools"}


def test_incorrect_expectation_is_reported(corpus):
    damaged = copy.deepcopy(corpus)
    damaged["vectors"][0]["expected"]["interaction"] = False
    result = validate(damaged)
    assert not result["passed"]
    assert result["summary"]["vectors"]["failed"] == 1
    assert "interaction" in result["vectors"][0]["mismatches"]


def mutate_fixture(tmp_path, name, mutation, update_hash=True):
    target = tmp_path / "corpus"
    shutil.copytree(FIXTURES, target)
    path = target / name
    data = json.loads(path.read_text(encoding="utf-8"))
    mutation(data)
    path.write_text(json.dumps(data), encoding="utf-8")
    if update_hash:
        manifest_path = target / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["files"][name] = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return target


def test_incomplete_corpus_fails_even_with_updated_hash(tmp_path):
    target = mutate_fixture(tmp_path, "vectors.json", lambda rows: rows.pop())
    with pytest.raises(ValueError, match="64 vectors"):
        load_corpus(target)


def test_duplicate_ids_fail(tmp_path):
    target = mutate_fixture(tmp_path, "vectors.json", lambda rows: rows[1].update(id=rows[0]["id"]))
    with pytest.raises(ValueError, match="Duplicate fixture ID"):
        load_corpus(target)


def test_changed_fixture_bytes_fail(tmp_path):
    target = mutate_fixture(tmp_path, "vectors.json", lambda rows: rows[0].update(description="changed"), update_hash=False)
    with pytest.raises(ValueError, match="hash mismatch"):
        load_corpus(target)


def test_missing_fixture_fails(tmp_path):
    target = tmp_path / "corpus"
    shutil.copytree(FIXTURES, target)
    (target / "universe.json").unlink()
    with pytest.raises(FileNotFoundError):
        load_corpus(target)


def test_deterministic_outcomes(corpus, report):
    assert validate(corpus) == report
