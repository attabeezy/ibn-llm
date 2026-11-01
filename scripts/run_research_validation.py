"""G4 offline reproduction runner.

Runs the frozen G2 corpus and the G3 benchmark measurement/audit, regenerates
the structured evidence and docs/dataset_audit.md, and checks that missing or
hash-mismatched inputs fail before any analysis starts.

Usage (documented environment, Python 3.12):
    uv run python scripts/run_research_validation.py --output docs/results/research_v1

No API keys, controllers, root privileges, or network access are used.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from dataset import FLOW_CONFLICT_INPUTS  # noqa: E402
from research_validation.validation import FIXTURES, load_corpus, run as run_g2  # noqa: E402

EXPECTED_G2 = {
    "vectors": 64,
    "encodings": 64,
    "rejections": 64,
    "reference_pairs": 16384,
}
EXPECTED_G3_TOTAL = 234
DETERMINISTIC_FILES = ("pairs.csv", "metrics.json", "audit.csv", "variants.json")


class PreflightError(RuntimeError):
    """The environment, fixtures, or pinned inputs cannot support a run."""


class EvidenceError(RuntimeError):
    """The run completed but did not reproduce the required evidence."""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_g3_module():
    path = ROOT / "scripts" / "run_g3.py"
    spec = importlib.util.spec_from_file_location("run_g3", path)
    if spec is None or spec.loader is None:
        raise PreflightError(f"Cannot load G3 runner: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["run_g3"] = module
    spec.loader.exec_module(module)
    return module


def _load_baseline(output_dir: Path) -> dict[str, str]:
    return {
        name: _sha256(output_dir / name)
        for name in DETERMINISTIC_FILES
        if (output_dir / name).exists()
    }


def preflight(data_dir: Path | None = None, fixture_dir: Path | None = None) -> dict[str, str]:
    """Validate interpreter, frozen fixtures, and selected input files."""
    if sys.version_info[:2] != (3, 12):
        raise PreflightError(
            f"Python 3.12 is required; running {sys.version.split()[0]}. "
            "Use the documented uv environment."
        )

    fixture_dir = FIXTURES if fixture_dir is None else Path(fixture_dir)
    try:
        load_corpus(fixture_dir)
    except (ValueError, OSError, KeyError, TypeError) as error:
        raise PreflightError(f"Frozen G2 corpus failed validation: {error}") from error

    data_dir = ROOT / "data" / "ibnbench" if data_dir is None else Path(data_dir)
    verified: dict[str, str] = {}
    for controller, (filename, rows, expected_sha) in FLOW_CONFLICT_INPUTS.items():
        path = data_dir / filename
        if not path.exists():
            raise PreflightError(
                f"Missing frozen input for {controller}: {path}. "
                "Retrieve the pinned snapshot described in docs/REPRODUCE.md."
            )
        actual = _sha256(path)
        if actual != expected_sha:
            raise PreflightError(
                f"Frozen input hash mismatch for {controller}: {path} "
                f"(expected {expected_sha}, got {actual})."
            )
        verified[filename] = actual
        print(f"  OK  {controller}: {filename} ({rows} rows, sha256 {actual[:12]}...)")
    return verified


def _check_g2(report: dict) -> None:
    summary = report.get("summary", {})
    for section, expected in EXPECTED_G2.items():
        counts = summary.get(section, {})
        if counts.get("total") != expected:
            raise EvidenceError(
                f"G2 {section} total {counts.get('total')} != expected {expected}"
            )
        if counts.get("failed", 0) != 0:
            failed = [row["id"] for row in report.get(section, []) if not row["passed"]]
            raise EvidenceError(f"G2 {section} has {counts['failed']} failed cases: {failed[:5]}")
    if not report.get("passed"):
        raise EvidenceError("G2 validation did not pass")


def _check_g3(summary: dict, output_dir: Path) -> None:
    if summary.get("total") != EXPECTED_G3_TOTAL:
        raise EvidenceError(
            f"G3 accounted for {summary.get('total')} rows, expected {EXPECTED_G3_TOTAL}"
        )
    if summary.get("analyzed", 0) + summary.get("rejected", 0) != summary["total"]:
        raise EvidenceError("G3 analyzed + rejected does not equal total")

    required = ("manifest.json", "pairs.csv", "metrics.json", "audit.csv", "variants.json", "timing.json")
    missing = [name for name in required if not (output_dir / name).exists()]
    if missing:
        raise EvidenceError(f"G3 deliverables missing: {missing}")

    metrics = json.loads((output_dir / "metrics.json").read_text(encoding="utf-8"))
    aggregate = metrics["aggregate"]
    if aggregate["total"] != summary["total"]:
        raise EvidenceError("metrics.json total does not match the G3 run count")
    if aggregate["tp"] + aggregate["fp"] + aggregate["tn"] + aggregate["fn"] != aggregate["scored"]:
        raise EvidenceError("metrics.json confusion counts do not equal the scored denominator")

    timing = json.loads((output_dir / "timing.json").read_text(encoding="utf-8"))
    if not timing.get("available"):
        raise EvidenceError("timing.json is unavailable; the full timing experiment did not run")
    if timing.get("passes") != 5 or timing.get("repeats_per_pair") != 100:
        raise EvidenceError("timing.json does not record the fixed 5x100 measurement")


def _check_reproduced_files(baseline: dict[str, str], output_dir: Path) -> None:
    if not baseline:
        return
    changed = [
        name for name, digest in baseline.items()
        if _sha256(output_dir / name) != digest
    ]
    if changed:
        raise EvidenceError(
            "Regenerated deterministic evidence differs from the checked-in baseline: "
            f"{changed}. Inspect the change before replacing frozen release evidence."
        )


def run(output_dir: Path, *, allow_evidence_change: bool = False) -> dict:
    output_dir = Path(output_dir)
    print("G4 offline reproduction")
    print(f"  workspace: {ROOT}")
    print(f"  output:    {output_dir}")

    print("\n[1/4] Preflight: interpreter, fixtures, pinned inputs")
    preflight()

    baseline = {} if allow_evidence_change else _load_baseline(output_dir)

    print("\n[2/4] G2 independent validation")
    try:
        report = run_g2(output_dir)
    except (ValueError, OSError, KeyError, TypeError) as error:
        raise EvidenceError(f"G2 validation cannot complete: {error}") from error
    _check_g2(report)
    for name, counts in report["summary"].items():
        print(f"  {name}: {counts['passed']}/{counts['total']} passed")

    print("\n[3/4] G3 benchmark measurement and audit")
    g3 = _load_g3_module()
    summary = g3.run(output_dir, audit_md_path=ROOT / "docs" / "dataset_audit.md")
    _check_g3(summary, output_dir)

    print("\n[4/4] Deterministic evidence check")
    _check_reproduced_files(baseline, output_dir)
    if baseline:
        print("  deterministic files match the checked-in baseline")
    else:
        print("  no baseline present; wrote a new evidence set")

    aggregate = summary["metrics"]["aggregate"]
    print("\n=== G4 COMPLETE ===")
    print(f"  G2: {sum(c['passed'] for c in report['summary'].values())} checks passed")
    print(
        f"  G3: {summary['total']} pairs; analyzed {summary['analyzed']}; "
        f"rejected {summary['rejected']}"
    )
    print(
        f"  Binary: P={aggregate['precision']} R={aggregate['recall']} "
        f"F1={aggregate['f1']}; type accuracy={aggregate['type_accuracy']}"
    )
    print(f"  Evidence: {output_dir}")
    return {"g2": report, "g3": summary}


def main(output_dir: Path, *, allow_evidence_change: bool = False) -> int:
    try:
        run(output_dir, allow_evidence_change=allow_evidence_change)
    except PreflightError as error:
        print(f"G4 preflight failed: {error}", file=sys.stderr)
        return 2
    except EvidenceError as error:
        print(f"G4 evidence check failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="G4: reproduce the frozen research-v1 evidence offline.")
    parser.add_argument(
        "--output",
        default="docs/results/research_v1",
        help="Output directory for G2/G3 artifacts (default: docs/results/research_v1)",
    )
    parser.add_argument(
        "--allow-evidence-change",
        action="store_true",
        help="Do not fail when regenerated deterministic files differ from the checked-in baseline.",
    )
    args = parser.parse_args()
    raise SystemExit(main(Path(args.output), allow_evidence_change=args.allow_evidence_change))
