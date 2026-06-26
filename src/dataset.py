import json
import pandas as pd
from pathlib import Path

DATA_DIR = Path(__file__).parent.parent / "data" / "ibnbench"

CONTROLLERS = ["Ryu", "ONOS", "ODL", "Floodlight"]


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
    df = _load_csv_or_xlsx(f"FlowConflict-{controller}")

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

    df["conflicting"] = df["conflicting"].str.strip().str.lower() == "yes"
    df["conflict_type"] = df.get("conflict_type", pd.Series(dtype=str)).where(
        df.get("conflict_type", pd.Series(dtype=str)).notna()
        & (df.get("conflict_type", pd.Series(dtype=str)).str.strip() != ""),
        other=None,
    )
    return df[["rule1", "rule2", "conflicting", "conflict_type"]]
