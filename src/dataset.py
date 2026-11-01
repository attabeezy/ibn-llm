import json
import hashlib
import pandas as pd
from pathlib import Path

DATA_DIR = Path(__file__).parent.parent / "data" / "ibnbench"

CONTROLLERS = ["Ryu", "ONOS", "ODL", "Floodlight"]

# Research contract section 8. Alternate CSV/XLSX copies are not substitutes.
FLOW_CONFLICT_INPUTS = {
    "Ryu": ("FlowConflict-Ryu.xlsx", 50, "b77f654bd83d605ab723e647621cedd60403297bf4310812293e4e04d056f661"),
    "ONOS": ("FlowConflict-ONOS.csv", 74, "1e2452c3bda9d77cdee547cc45bc9d2a3f06fed34c0e86b9a5dff1158f753637"),
    "ODL": ("FlowConflict-ODL.csv", 60, "9c7585ac8b1b41e95ae535f92f6bdf2c8a23039b6cebdf3a07ce6da983921e44"),
    "Floodlight": ("FlowConflict-Floodlight.xlsx", 50, "05f3f9ec99429e35b594dd0e2905d6936223427966a4aae80632e1bc329949d7"),
}


def flow_conflict_context(controller: str, source_sha256: str, row_index: int):
    """Label-independent, pair-local same-switch assumption for frozen ODL rows.

    This identity is not recovered from a flow payload and cannot be reused to
    compare different rows. Other formats retain their supplied switch context.
    """
    from conflict.parse_rule import ContextAssumption
    _, count, expected_hash = FLOW_CONFLICT_INPUTS[controller]
    if source_sha256 != expected_hash:
        raise ValueError("Context policy requires the frozen source SHA-256")
    if isinstance(row_index, bool) or not isinstance(row_index, int) or not 0 <= row_index < count:
        raise ValueError("Context policy requires a valid zero-based source row")
    if controller != "ODL":
        return None
    identity = f"ibnbench:ODL:{source_sha256}:{row_index}"
    return ContextAssumption(identity, f"IBNBench pair-local same switch; source={source_sha256}; row={row_index}")


def _load_csv_or_xlsx(stem: str) -> pd.DataFrame:
    for ext in ("csv", "xlsx"):
        path = DATA_DIR / f"{stem}.{ext}"
        if path.exists():
            return pd.read_csv(path) if ext == "csv" else pd.read_excel(path)
    raise FileNotFoundError(
        f"{stem} not found in {DATA_DIR}. "
        "Clone IBNBench: git clone https://github.com/Muhammadkamrul/NetIntent /tmp/netintent "
        "&& cp -r '/tmp/netintent/GitHub NetIntent/Datasets/'* data/ibnbench/"
    )


def load_intent2flow(controller: str) -> pd.DataFrame:
    """Return Intent2Flow dataset for one controller as a DataFrame with columns: instruction, output."""
    assert controller in CONTROLLERS, f"controller must be one of {CONTROLLERS}"
    df = _load_csv_or_xlsx(f"Intent2Flow-{controller}")
    df["output_json"] = df["output"].apply(lambda x: json.loads(x) if isinstance(x, str) else x)
    return df


def load_flow_conflict(controller: str) -> pd.DataFrame:
    """Return FlowConflict dataset for one controller.

    Columns: rule1, rule2, conflicting (bool), conflict_type (str or None).
    """
    assert controller in CONTROLLERS, f"controller must be one of {CONTROLLERS}"
    filename, count, expected_hash = FLOW_CONFLICT_INPUTS[controller]
    path = DATA_DIR / filename
    if not path.exists():
        raise FileNotFoundError(f"FlowConflict-{controller} not found in {DATA_DIR}; required frozen input: {filename}")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != expected_hash:
        raise ValueError(f"Frozen input hash mismatch: {filename}")
    df = pd.read_csv(path) if path.suffix == ".csv" else pd.read_excel(path)
    if len(df) != count:
        raise ValueError(f"Frozen input row count mismatch: {filename}")

    # Normalise column names across controllers
    col_map = {}
    for col in df.columns:
        lc = col.lower()
        if "rule 1" in lc or "flow rule 1" in lc:
            col_map[col] = "rule1"
        elif "rule 2" in lc or "flow rule 2" in lc:
            col_map[col] = "rule2"
        elif "conflicting" in lc:
            col_map[col] = "conflicting"
        elif "type" in lc and "conflict" in lc:
            col_map[col] = "conflict_type"
    df = df.rename(columns=col_map)

    required = {"rule1", "rule2", "conflicting", "conflict_type"}
    if not required <= set(df.columns):
        raise ValueError(f"Missing FlowConflict columns: {required - set(df.columns)}")
    original_labels = df[["conflicting", "conflict_type"]].to_dict("records")
    labels = df["conflicting"].str.strip().str.lower()
    if not labels.isin(["yes", "no"]).all():
        raise ValueError("FlowConflict binary labels must be Yes/No")
    df["conflicting"] = labels == "yes"
    df["conflict_type"] = df.get("conflict_type", pd.Series(dtype=str)).astype(object).where(
        df.get("conflict_type", pd.Series(dtype=str)).notna()
        & (df.get("conflict_type", pd.Series(dtype=str)).str.strip() != ""),
        other=None,
    )
    result = df[["rule1", "rule2", "conflicting", "conflict_type"]]
    result.attrs.update(source_path=str(path), source_sha256=digest, original_labels=original_labels)
    return result
