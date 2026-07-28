# IBN-LLM: Intent-Based Networking via Large Language Models

An LLM-driven framework that translates plain English network configuration requests into SDN controller flow rules, with a focus on conflict detection. Targeting IEEE INFOCOM 2027.

## Setup (WSL2 / Linux)

```bash
sudo apt update && sudo apt install -y python3 python3-pip python3-venv git mininet
curl -LsSf https://astral.sh/uv/install.sh | sh  # if uv isn't installed yet
uv sync
cp .env.example .env  # fill in API keys
```

This creates a `.venv` and installs dependencies exactly as pinned in `uv.lock`. Run subsequent commands via `uv run <command>` (e.g. `uv run pytest`) or activate the environment with `source .venv/bin/activate`.

## Get the data

The IBNBench dataset is not tracked in this repo (`data/ibnbench/` is gitignored). Clone it and copy the datasets in:

```bash
git clone https://github.com/Muhammadkamrul/NetIntent /tmp/netintent
cp -r '/tmp/netintent/GitHub NetIntent/Datasets/'* data/ibnbench/
```

`src/dataset.py` expects `Intent2Flow-{Controller}` and `FlowConflict-{Controller}` CSV/XLSX files (for `Controller` in `Ryu`, `ONOS`, `ODL`, `Floodlight`) directly under `data/ibnbench/`.

## Run the evaluations

### Conflict detection

`src/evaluate_conflict.py` scores the symbolic conflict detector against the FlowConflict ground truth:

```bash
python src/evaluate_conflict.py --controller ODL
```

Flags:
- `--controller {Ryu,ONOS,ODL,Floodlight}` (default `ODL`)
- `--limit N` — evaluate only the first N pairs
- `--llm-fallback` — allow the rule parser to fall back to an LLM for unparseable rule strings

To reproduce results across all four controllers:

```bash
for c in Ryu ONOS ODL Floodlight; do
    python src/evaluate_conflict.py --controller "$c"
done
```

### Intent-to-flow translation

`src/evaluate_intent2flow.py` scores LLM translation of natural-language intents into flow rules against the Intent2Flow ground truth:

```bash
python src/evaluate_intent2flow.py --controller Ryu
```

Flags:
- `--controller {Ryu,ONOS,ODL,Floodlight}` (default `Ryu`)
- `--limit N` — evaluate only the first N samples

This calls the LLM API configured in `.env`, so it will incur API usage. To reproduce results across all four controllers:

```bash
for c in Ryu ONOS ODL Floodlight; do
    python src/evaluate_intent2flow.py --controller "$c"
done
```

## Run tests

From the repo root:

```bash
pytest
```

## Notes

`research.md` and `docs/` (slide deck) are intentionally excluded from this repo via `.gitignore` — they're draft materials, not a missing feature.

## Verify Environment

```bash
# SDN controller
python src/verify_ryu.py

# LLM API
python src/verify_llm_access.py

# Mininet (requires sudo)
sudo mn --test pingall
```

**Known issue:** `python src/verify_ryu.py` currently fails on Python 3.12 (this project's pinned interpreter, see `pyproject.toml`). Ryu 4.34's `eventlet` dependency is structurally incompatible with Python 3.12: `eventlet<=0.33.3` needs `ssl.wrap_socket`, removed in 3.12, while `eventlet>=0.34` fixes that but drops `ALREADY_HANDLED`, which `ryu.app.wsgi` requires — no released `eventlet` version satisfies both. This blocks any live Ryu import (including the demo below) until either Ryu is upgraded/patched upstream or the project moves to Python <=3.11.

## Live demo (Ryu/Mininet)

A single command runs the project's flow-translation-to-installation pipeline
against a real Ryu controller and Mininet network, end to end:

```bash
sudo uv run python scripts/run_demo.py
```

What it does:

- **Scenario A (conflict blocked):** a real Shadowing conflict pair from
  `data/ibnbench/FlowConflict-Ryu.xlsx` is parsed with
  `conflict/parse_rule.py::parse_rule()` and checked with
  `conflict/detector.py::detect_conflict()` *before* any install is
  attempted. The script prints the detected conflict and refuses to install
  the second rule. This half needs no live switch and also runs (with a
  clear message) if you omit `sudo`.
- **Scenario B (successful install):** a non-conflicting pair of flow rules
  is checked by the same detector, clears, and is installed into a real Open
  vSwitch instance via `controller/demo_app.py`'s small REST API
  (`POST /demo/flows/<dpid>`, built on `ryu.app.wsgi` the same way Ryu's own
  `simple_switch_rest_13.py` example does). The install is verified two
  ways: an `ovs-ofctl dump-flows` capture showing the installed entries, and
  a real `ping` between two Mininet hosts.

`src/controller/demo_app.py` is the Ryu app (an L2 learning-switch baseline
plus the REST install endpoint); `src/controller/demo_topo.py` is the
3-host/1-switch Mininet topology it runs against.

This demo uses `conflict/parse_rule.py` directly rather than calling the
LLM (`parser/intent_parser.py::translate_intent()`) live, to keep the
Ryu/Mininet process wiring simple and avoid mixing Ryu's eventlet event loop
with LLM API calls in a demo script.

Scenario A (the conflict-detection-before-install logic) requires no live
switch and runs regardless of the Ryu/Python-3.12 issue above. Scenario B's
live install+ping step needs a working `ryu-manager` process and will hit
the same blocker until it's resolved.
