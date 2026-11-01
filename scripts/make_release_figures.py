"""Generate the three G5 release figures from frozen G3 evidence."""

import csv
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "docs" / "results" / "research_v1"
FIGDIR = ROOT / "figures"
CONTROLLERS = ["Ryu", "ONOS", "ODL", "Floodlight"]

plt.rcParams.update(
    {
        "font.size": 9,
        "axes.titlesize": 10,
        "axes.labelsize": 9,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "legend.fontsize": 8,
        "figure.dpi": 300,
        "savefig.bbox": "tight",
        "axes.spines.top": False,
        "axes.spines.right": False,
    }
)


def load_json(name):
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def save(fig, name):
    path = FIGDIR / name
    FIGDIR.mkdir(exist_ok=True)
    fig.savefig(path, dpi=300)
    plt.close(fig)
    print(f"wrote {path}")


def coverage_and_outcomes(metrics):
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.1))
    x = np.arange(len(CONTROLLERS))
    width = 0.62

    analyzed = [metrics[c]["analyzed"] for c in CONTROLLERS]
    rejected = {
        "malformed": [metrics[c]["rejected_categories"].get("malformed", 0) for c in CONTROLLERS],
        "unsupported": [metrics[c]["rejected_categories"].get("unsupported", 0) for c in CONTROLLERS],
        "invalid semantics": [
            metrics[c]["rejected_categories"].get("invalid_semantics", 0) for c in CONTROLLERS
        ],
    }
    colors = {"analyzed": "#4C72B0", "malformed": "#C44E52", "unsupported": "#DD8452", "invalid semantics": "#8172B3"}
    bottom = np.zeros(len(CONTROLLERS))
    for label, values in {"analyzed": analyzed, **rejected}.items():
        axes[0].bar(x, values, width, bottom=bottom, label=label, color=colors[label])
        bottom += np.array(values)
    for xi, total in zip(x, bottom):
        axes[0].annotate(f"{int(total)}", (xi, total), ha="center", va="bottom", fontsize=7)
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(CONTROLLERS)
    axes[0].set_ylabel("Rule pairs")
    axes[0].set_title("(a) Coverage and rejection outcomes")
    axes[0].legend(loc="upper center", ncol=2, frameon=False, fontsize=7)
    axes[0].set_ylim(0, max(bottom) * 1.25)

    tp = [metrics[c]["tp"] for c in CONTROLLERS]
    tn = [metrics[c]["tn"] for c in CONTROLLERS]
    fn = [metrics[c]["fn"] for c in CONTROLLERS]
    fp = [metrics[c]["fp"] for c in CONTROLLERS]
    outcome_colors = {"TP": "#2E7D32", "TN": "#66BB6A", "FN": "#C62828", "FP": "#EF9A9A"}
    bottom = np.zeros(len(CONTROLLERS))
    for label, values in {"TP": tp, "TN": tn, "FN": fn, "FP": fp}.items():
        axes[1].bar(x, values, width, bottom=bottom, label=label, color=outcome_colors[label])
        bottom += np.array(values)
    for xi, total in zip(x, bottom):
        axes[1].annotate(f"{int(total)}", (xi, total), ha="center", va="bottom", fontsize=7)
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(CONTROLLERS)
    axes[1].set_ylabel("Analyzed pairs")
    axes[1].set_title("(b) Binary outcomes on analyzed pairs")
    axes[1].legend(loc="upper center", ncol=4, frameon=False, fontsize=7)
    axes[1].set_ylim(0, max(bottom) * 1.3)

    fig.tight_layout()
    save(fig, "fig_release_coverage.png")


def label_explanation_matrix(metrics):
    matrix = metrics["aggregate"]["label_explanation_matrix"]
    counts = np.array(matrix["counts"], dtype=int)
    rows = matrix["rows"]
    columns = matrix["columns"]
    short_columns = [
        "ambiguous\nprecedence",
        "complete\nshadowing",
        "disjoint",
        "higher-priority\nexception",
        "partial overlap,\ndifferent actions",
        "redundancy",
        "separate\ncontexts",
    ]

    fig, ax = plt.subplots(figsize=(7.4, 4.1))
    image = ax.imshow(counts, cmap="Blues", aspect="auto")
    ax.set_xticks(np.arange(len(columns)))
    ax.set_xticklabels(short_columns, rotation=32, ha="right")
    ax.set_yticks(np.arange(len(rows)))
    ax.set_yticklabels(rows)
    ax.set_xlabel("Canonical explanation")
    ax.set_ylabel("Original benchmark label")
    ax.set_title("Original labels versus canonical explanations (224 analyzed pairs)")
    for i in range(counts.shape[0]):
        for j in range(counts.shape[1]):
            value = counts[i, j]
            if value:
                ax.text(
                    j,
                    i,
                    str(value),
                    ha="center",
                    va="center",
                    fontsize=7,
                    color="white" if value > counts.max() * 0.55 else "black",
                )
    fig.colorbar(image, ax=ax, fraction=0.03, pad=0.02, label="Pairs")
    fig.tight_layout()
    save(fig, "fig_release_label_matrix.png")


def stage_timing(timing):
    stages = [
        ("Parsing and\nnormalization", timing["parse_normalization_ms"]),
        ("Pairwise\ndetection", timing["pairwise_detection_ms"]),
        ("Combined", timing["combined_ms"]),
    ]
    stats = ["mean_ms", "median_ms", "p95_ms"]
    labels = ["Mean", "Median", "P95"]
    colors = ["#4C72B0", "#DD8452", "#55A868"]
    x = np.arange(len(stages))
    width = 0.25

    fig, ax = plt.subplots(figsize=(5.2, 3.3))
    for offset, (stat, label, color) in zip((-width, 0.0, width), zip(stats, labels, colors)):
        values = [stage[1][stat] for stage in stages]
        bars = ax.bar(x + offset, values, width, label=label, color=color)
        for bar, value in zip(bars, values):
            ax.annotate(
                f"{value:.3f}",
                (bar.get_x() + bar.get_width() / 2, value),
                ha="center",
                va="bottom",
                fontsize=6.5,
                rotation=90,
            )
    ax.set_yscale("log")
    ax.set_xticks(x)
    ax.set_xticklabels([stage[0] for stage in stages])
    ax.set_ylabel("Per-call time (ms, log scale)")
    ax.set_title("Stage timing (5 passes x 100 repeats per accepted pair)")
    ax.legend(loc="upper center", ncol=3, frameon=False, fontsize=7)
    ax.set_ylim(0.02, 8)
    fig.tight_layout()
    save(fig, "fig_release_timing.png")


def main():
    metrics = load_json("metrics.json")
    timing = load_json("timing.json")
    with (RESULTS / "pairs.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if len(rows) != 234:
        raise RuntimeError(f"expected 234 frozen pairs, found {len(rows)}")
    coverage_and_outcomes(metrics)
    label_explanation_matrix(metrics)
    stage_timing(timing)


if __name__ == "__main__":
    main()
