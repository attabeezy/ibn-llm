"""G4 reproduction path: preflight, deterministic evidence, and offline imports."""
from __future__ import annotations

import hashlib
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

from research_validation import validation

ROOT = Path(__file__).resolve().parents[1]


def _load_script(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


runner = _load_script("run_research_validation")
g3 = _load_script("run_g3")


def test_preflight_accepts_pinned_inputs():
    verified = runner.preflight()
    assert set(verified) == {
        "FlowConflict-Ryu.xlsx",
        "FlowConflict-ONOS.csv",
        "FlowConflict-ODL.csv",
        "FlowConflict-Floodlight.xlsx",
    }


def test_preflight_rejects_missing_input(tmp_path):
    with pytest.raises(runner.PreflightError, match="Missing frozen input"):
        runner.preflight(data_dir=tmp_path)


def test_preflight_rejects_hash_mismatch(tmp_path):
    (tmp_path / "FlowConflict-Ryu.xlsx").write_bytes(b"not the frozen snapshot")
    with pytest.raises(runner.PreflightError, match="hash mismatch"):
        runner.preflight(data_dir=tmp_path)


def test_deterministic_file_check_detects_change(tmp_path):
    for name in runner.DETERMINISTIC_FILES:
        (tmp_path / name).write_text(name, encoding="utf-8")
    baseline = runner._load_baseline(tmp_path)
    assert set(baseline) == set(runner.DETERMINISTIC_FILES)
    runner._check_reproduced_files(baseline, tmp_path)

    (tmp_path / "metrics.json").write_text("changed", encoding="utf-8")
    with pytest.raises(runner.EvidenceError, match="differs"):
        runner._check_reproduced_files(baseline, tmp_path)


def test_g3_programmatic_run_writes_complete_evidence(tmp_path):
    summary = g3.run(
        tmp_path,
        audit_md_path=tmp_path / "dataset_audit.md",
        timing_enabled=False,
    )
    assert summary["total"] == 234
    assert summary["analyzed"] == 224
    assert summary["rejected"] == 10
    assert summary["metrics"]["aggregate"]["scored"] == 224
    for name in ("manifest.json", "pairs.csv", "metrics.json", "audit.csv", "variants.json", "timing.json"):
        assert (tmp_path / name).exists(), name
    assert (tmp_path / "dataset_audit.md").exists()
    timing = (tmp_path / "timing.json").read_text(encoding="utf-8")
    assert "skipped by caller" in timing


def test_reproduction_imports_no_optional_runtime_modules():
    code = r"""
import importlib.util
import sys
from pathlib import Path

root = Path(sys.argv[1])
sys.path.insert(0, str(root / "src"))
path = root / "scripts" / "run_research_validation.py"
spec = importlib.util.spec_from_file_location("run_research_validation_probe", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
bad = sorted({"openai", "dotenv", "ryu", "eventlet", "pptx", "matplotlib"} & set(sys.modules))
if bad:
    print("optional modules imported: " + ", ".join(bad))
    raise SystemExit(1)
"""
    result = subprocess.run(
        [sys.executable, "-c", code, str(ROOT)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_provenance_tolerates_missing_git(monkeypatch):
    def missing_git(*args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(validation.subprocess, "check_output", missing_git)
    assert validation.provenance()["source_revision"] == "unknown"


def test_manifest_records_runner_and_input_provenance(tmp_path):
    summary = g3.run(
        tmp_path,
        audit_md_path=tmp_path / "dataset_audit.md",
        timing_enabled=False,
    )
    manifest = summary["manifest"]
    assert manifest["schema_version"] == "g3.3"
    assert manifest["output_dir"] == tmp_path.as_posix()
    assert "scripts/run_research_validation.py" in manifest["source_file_sha256"]
    assert "scripts/run_g3.py" in manifest["source_file_sha256"]
    assert manifest["input_manifest_sha256"] == hashlib.sha256(
        (ROOT / "docs" / "results" / "research_v1" / "inputs.json").read_bytes()
    ).hexdigest()
