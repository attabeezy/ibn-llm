# Reproducing research_v1 offline

This is the G4 fresh-checkout reproduction path. It runs the frozen G2
independent validation corpus and the complete G3 measurement/audit over all 234
IBNBench FlowConflict pairs. It uses no API key, controller process, root
privilege, or network access at run time.

## 1. Environment

Use Python 3.12 with `uv`. The verified development environment is Ubuntu WSL 2
with Python 3.12.13, but any Python 3.12 environment with the locked dependencies
is acceptable. The workspace `.venv` is a Windows environment; from PowerShell,
enter WSL first:

```powershell
wsl -d Ubuntu
```

Then, inside WSL:

```bash
cd /mnt/c/Users/Dell/Projects/ibn-llm
export UV_PROJECT_ENVIRONMENT=/home/ubuntu/.venvs/ibn-llm
uv sync --locked --python 3.12
```

The base environment contains only the offline analysis dependencies
(`pandas`, `openpyxl`). The project sets `default-groups = []`, so an unqualified
`uv sync` does not install the dev tools either. Experimental LLM, controller, and
presentation packages are optional extras and are not needed for reproduction.

## 2. Retrieve the pinned benchmark snapshot

The four raw benchmark files are intentionally not tracked in Git. They must be
copied into `data/ibnbench/` from the pinned upstream revision:

- Repository: <https://github.com/Muhammadkamrul/NetIntent>
- Revision: `5d5a2377673893dc8a6585346e64272da43a54fc`
- Directory: `GitHub NetIntent/Datasets`
- Manifest: [docs/results/research_v1/inputs.json](results/research_v1/inputs.json)

Bash:

```bash
mkdir -p data/ibnbench
BASE='https://raw.githubusercontent.com/Muhammadkamrul/NetIntent/5d5a2377673893dc8a6585346e64272da43a54fc/GitHub%20NetIntent/Datasets'
for f in FlowConflict-Ryu.xlsx FlowConflict-ONOS.csv FlowConflict-ODL.csv FlowConflict-Floodlight.xlsx; do
  curl -fL "$BASE/$f" -o "data/ibnbench/$f"
done
sha256sum data/ibnbench/FlowConflict-Ryu.xlsx data/ibnbench/FlowConflict-ONOS.csv \
  data/ibnbench/FlowConflict-ODL.csv data/ibnbench/FlowConflict-Floodlight.xlsx
```

PowerShell:

```powershell
New-Item -ItemType Directory -Force -Path data/ibnbench | Out-Null
$base = 'https://raw.githubusercontent.com/Muhammadkamrul/NetIntent/5d5a2377673893dc8a6585346e64272da43a54fc/GitHub%20NetIntent/Datasets'
foreach ($f in 'FlowConflict-Ryu.xlsx','FlowConflict-ONOS.csv','FlowConflict-ODL.csv','FlowConflict-Floodlight.xlsx') {
  Invoke-WebRequest -Uri "$base/$f" -OutFile "data/ibnbench/$f"
}
Get-FileHash data/ibnbench/* -Algorithm SHA256
```

Required SHA-256 values:

| Controller | File | Rows | SHA-256 |
|---|---|---:|---|
| Ryu | `FlowConflict-Ryu.xlsx` | 50 | `b77f654bd83d605ab723e647621cedd60403297bf4310812293e4e04d056f661` |
| ONOS | `FlowConflict-ONOS.csv` | 74 | `1e2452c3bda9d77cdee547cc45bc9d2a3f06fed34c0e86b9a5dff1158f753637` |
| ODL | `FlowConflict-ODL.csv` | 60 | `9c7585ac8b1b41e95ae535f92f6bdf2c8a23039b6cebdf3a07ce6da983921e44` |
| Floodlight | `FlowConflict-Floodlight.xlsx` | 50 | `05f3f9ec99429e35b594dd0e2905d6936223427966a4aae80632e1bc329949d7` |

The runner checks these hashes before doing any analysis. A missing or changed
file exits with a clear preflight error.

## 3. Run the one reproduction command

```bash
uv run python scripts/run_research_validation.py --output docs/results/research_v1
```

The runner performs four steps:

1. preflight: Python version, frozen fixture hashes, and the four input hashes;
2. G2 validation over 64 vectors, 64 native encodings, 64 rejection inputs, and
   16,384 ordered reference pairs;
3. G3 strict analysis of all 234 benchmark pairs, diagnostic variants, and the
   fixed 5-pass x 100-repeat timing experiment;
4. deterministic-evidence check against the checked-in `pairs.csv`,
   `metrics.json`, `audit.csv`, and `variants.json` when a baseline is present.

Exit codes: `0` success, `1` a validation/accounting/evidence mismatch, `2` a
missing or hash-mismatched input or unsupported interpreter.

`--allow-evidence-change` disables only step 4; use it when intentionally
revising frozen evidence after a reviewed correctness repair.

## 4. Expected results

G2:

- 64/64 vectors, 64/64 encodings, 64/64 rejections, 16,384/16,384 reference pairs.

G3:

- 234 pairs accounted for: 224 analyzed, 10 rejected
  (5 malformed, 4 unsupported, 1 invalid semantics), 0 unknown context;
- binary precision 1.000, recall 0.952, F1 0.975 on 224 scored pairs;
- five-way type accuracy 0.683 (71/104);
- 42 anomaly rows with original payloads in `audit.csv`;
- variant 1 (strict vs legacy): 224 accepted strict versus 230 legacy;
- variant 2 (prerequisite-aware vs omitted): 224 both-accepted, 0 relation
  changes, 224/224 binary agreement;
- stage timing: warm-up plus 5 passes x 100 repeats per accepted pair.

Outputs:

| File | Content |
|---|---|
| `validation.json` | G2 outcomes, reference packet witnesses, provenance |
| `manifest.json` | G3 source/input/dependency provenance |
| `pairs.csv` | one row per benchmark pair with original labels and payloads |
| `metrics.json` | per-controller and aggregate metrics, Wilson intervals, matrices |
| `audit.csv` | every disagreement/rejection with row-level evidence |
| `variants.json` | the two required diagnostic ablations |
| `timing.json` | parse, detect, and combined stage timing |
| `inputs.json` | pinned upstream revision, filenames, rows, and hashes |
| [`docs/dataset_audit.md`](../dataset_audit.md) | generated narrative/audit tables |

## 5. Determinism

`pairs.csv`, `metrics.json`, `audit.csv`, `variants.json`, and the semantic
content of `validation.json` are deterministic given the same source, fixtures,
inputs, and environment. The runner compares the first four against the tracked
baseline when reproducing into the released output directory.

`timing.json` records measured durations and may vary by machine. `manifest.json`
and `validation.json` record environment, dependency-lock, and source-revision
provenance; those fields may differ across machines or revisions even when all
outcomes and counts agree.

## 6. Full test suite

The full suite includes experimental translation/controller integration tests,
so install the dev group before running it:

```bash
uv sync --locked --python 3.12 --group dev
uv run --no-sync python -m pytest -q -p no:cacheprovider --tb=short
```

No missing-data skips are permitted in the reproduction path. Tests requiring the
frozen benchmark still require the four pinned input files above.

Optional experimental extras:

```bash
uv sync --locked --python 3.12 --all-extras --group dev
```

This adds the LLM, live-controller, and presentation packages; it is not part of
the offline reproduction claim.

## 7. Optional G5 figure regeneration

The three release figures are generated from the frozen G3 artifacts, not from
hard-coded historical numbers:

```bash
uv sync --locked --python 3.12 --extra presentation
uv run --no-sync python scripts/make_release_figures.py
```

This writes `figures/fig_release_coverage.png`,
`figures/fig_release_label_matrix.png`, and `figures/fig_release_timing.png`.
The script checks that `pairs.csv` still has 234 rows and reads only
`metrics.json`, `timing.json`, and `pairs.csv`. The presentation extra is not part
of the offline reproduction command in Section 3.

## 8. Troubleshooting

- `Missing frozen input` or `Frozen input hash mismatch`: re-copy the exact file
  from the pinned upstream revision and recheck the table in Section 2.
- `Frozen G2 corpus failed validation`: the tracked fixture files are missing or
  changed; restore `tests/fixtures/research_v1/`.
- `Python 3.12 is required`: use the documented `uv` environment rather than the
  host's default Python.
- `Regenerated deterministic evidence differs`: inspect the diff. A real
  correctness change must be reviewed and the release evidence regenerated
  intentionally, not silently overwritten.
