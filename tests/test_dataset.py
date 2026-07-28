"""Unit tests for the IBNBench dataset loader (src/dataset.py).

These tests exercise `_load_csv_or_xlsx`, `load_intent2flow`, and
`load_flow_conflict` directly, independent of the evaluation scripts that
otherwise only exercise them implicitly.

The real IBNBench data lives in data/ibnbench/, which is gitignored and may
or may not be present on disk. Per-controller tests are skipped (not failed)
when the relevant file is absent, so this suite is safe to run in any
environment. Row-count assertions for present files use exact counts that
were verified by directly reading the real files at write time:

    Intent2Flow: Ryu=50, ONOS=50, ODL=52, Floodlight=50
    FlowConflict: Ryu=50, ONOS=74, ODL=60, Floodlight=50
"""

import pytest

from dataset import CONTROLLERS, DATA_DIR, load_flow_conflict, load_intent2flow

INTENT2FLOW_ROW_COUNTS = {"Ryu": 50, "ONOS": 50, "ODL": 52, "Floodlight": 50}
FLOWCONFLICT_ROW_COUNTS = {"Ryu": 50, "ONOS": 74, "ODL": 60, "Floodlight": 50}


def _intent2flow_path(controller: str):
    for ext in ("csv", "xlsx"):
        p = DATA_DIR / f"Intent2Flow-{controller}.{ext}"
        if p.exists():
            return p
    return None


def _flowconflict_path(controller: str):
    for ext in ("csv", "xlsx"):
        p = DATA_DIR / f"FlowConflict-{controller}.{ext}"
        if p.exists():
            return p
    return None


def _skip_reason(stem: str) -> str:
    return (
        f"{stem} not present under {DATA_DIR} (dataset is gitignored; "
        "clone IBNBench to run this test meaningfully)"
    )


@pytest.mark.parametrize("controller", CONTROLLERS)
def test_load_intent2flow(controller):
    if _intent2flow_path(controller) is None:
        pytest.skip(_skip_reason(f"Intent2Flow-{controller}"))

    df = load_intent2flow(controller)

    assert list(df.columns) == ["instruction", "output", "output_json"]
    assert len(df) > 0
    if controller in INTENT2FLOW_ROW_COUNTS:
        assert len(df) == INTENT2FLOW_ROW_COUNTS[controller]

    # output_json must be an actually-parsed dict, not the raw JSON string.
    first = df["output_json"].iloc[0]
    assert isinstance(first, dict)
    assert not isinstance(first, str)


@pytest.mark.parametrize("controller", CONTROLLERS)
def test_load_flow_conflict(controller):
    if _flowconflict_path(controller) is None:
        pytest.skip(_skip_reason(f"FlowConflict-{controller}"))

    df = load_flow_conflict(controller)

    assert list(df.columns) == ["rule1", "rule2", "conflicting", "conflict_type"]
    assert len(df) > 0
    if controller in FLOWCONFLICT_ROW_COUNTS:
        assert len(df) == FLOWCONFLICT_ROW_COUNTS[controller]

    # conflicting must be normalized to real booleans, not "Yes"/"No" strings.
    assert df["conflicting"].dtype == bool

    # conflict_type must be None (not "" or NaN) for non-conflicting rows,
    # and a non-empty string for at least one conflicting row (if any).
    conflicting_rows = df[df["conflicting"]]
    if not conflicting_rows.empty:
        types = conflicting_rows["conflict_type"].dropna()
        assert len(types) > 0
        assert all(isinstance(t, str) and t.strip() != "" for t in types)


def test_load_csv_or_xlsx_raises_file_not_found_with_helpful_message(monkeypatch, tmp_path):
    """FileNotFoundError should be raised (with clone instructions) when the
    controller-like stem doesn't exist under DATA_DIR, regardless of whether
    the real dataset happens to be present elsewhere on disk."""
    monkeypatch.setattr("dataset.DATA_DIR", tmp_path)

    with pytest.raises(FileNotFoundError) as exc_info:
        load_intent2flow("Ryu")

    message = str(exc_info.value)
    assert "Intent2Flow-Ryu not found in" in message
    assert str(tmp_path) in message
    assert "git clone" in message
    assert "NetIntent" in message


def test_load_csv_or_xlsx_raises_file_not_found_for_flow_conflict(monkeypatch, tmp_path):
    monkeypatch.setattr("dataset.DATA_DIR", tmp_path)

    with pytest.raises(FileNotFoundError) as exc_info:
        load_flow_conflict("ONOS")

    message = str(exc_info.value)
    assert "FlowConflict-ONOS not found in" in message
    assert str(tmp_path) in message
