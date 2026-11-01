"""Run only the fixed G2 corpus; the combined G4 release runner is separate."""
from __future__ import annotations
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from research_validation.validation import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("docs/results/research_v1"))
    args = parser.parse_args()
    try:
        report = run(args.output)
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(f"G2 validation cannot complete: {error}", file=sys.stderr)
        return 2
    for name, counts in report["summary"].items():
        print(f"{name}: {counts['passed']}/{counts['total']} passed; {counts['failed']} failed")
    print(f"Evidence: {args.output / 'validation.json'}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
