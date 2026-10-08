"""Generate result figures for the IBN-LLM slide deck.

All numbers below are copied verbatim from research.md (paper draft, section 6)
and project.md (evaluation results tables, run 2026-07-16, with the 2026-07-28
Imbrication-calibration update to Ryu/Floodlight type accuracy). Nothing here is
recomputed from raw data -- these are the finalized, reported experiment results.
"""

import matplotlib.pyplot as plt
import numpy as np
from pathlib import Path

FIGDIR = Path(__file__).resolve().parent.parent / "figures"
FIGDIR.mkdir(exist_ok=True)

CONTROLLERS = ["Ryu", "ONOS", "OpenDaylight", "Floodlight"]
COLORS = {
    "Ryu": "#4C72B0",
    "ONOS": "#DD8452",
    "OpenDaylight": "#55A868",
    "Floodlight": "#C44E52",
}
PALETTE = [COLORS[c] for c in CONTROLLERS]

plt.rcParams.update({
    "font.size": 15,
    "axes.titlesize": 20,
    "axes.labelsize": 16,
    "xtick.labelsize": 14,
    "ytick.labelsize": 14,
    "legend.fontsize": 13,
    "figure.dpi": 200,
    "savefig.bbox": "tight",
    "axes.spines.top": False,
    "axes.spines.right": False,
})

FIGSIZE = (10, 5.6)


def save(fig, name):
    path = FIGDIR / name
    fig.savefig(path)
    plt.close(fig)
    print(f"wrote {path}")


# --- Fig 1: Binary conflict detection precision/recall/F1 -----------------
def fig1_binary_detection():
    precision = [1.000, 1.000, 1.000, 1.000]
    recall = [1.000, 0.963, 0.944, 0.900]
    f1 = [1.000, 0.981, 0.971, 0.947]
    agg = {"precision": 1.000, "recall": 0.952, "f1": 0.976}

    labels = CONTROLLERS + ["Aggregate"]
    precision_all = precision + [agg["precision"]]
    recall_all = recall + [agg["recall"]]
    f1_all = f1 + [agg["f1"]]

    x = np.arange(len(labels))
    width = 0.25

    fig, ax = plt.subplots(figsize=FIGSIZE)
    bars1 = ax.bar(x - width, precision_all, width, label="Precision", color="#4C72B0")
    bars2 = ax.bar(x, recall_all, width, label="Recall", color="#DD8452")
    bars3 = ax.bar(x + width, f1_all, width, label="F1", color="#55A868")

    for bars in (bars1, bars2, bars3):
        for b in bars:
            ax.annotate(f"{b.get_height():.3f}", (b.get_x() + b.get_width() / 2, b.get_height()),
                        ha="center", va="bottom", fontsize=10.5)

    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylim(0.85, 1.02)
    ax.set_ylabel("Score")
    ax.set_title("Binary Conflict Detection: Precision / Recall / F1")
    ax.legend(loc="lower left", ncol=3)
    ax.axvline(len(CONTROLLERS) - 0.5, color="gray", linestyle=":", linewidth=1)
    save(fig, "fig1_binary_detection.png")


# --- Fig 2: TP/FP/TN/FN stacked bars ---------------------------------------
def fig2_confusion_breakdown():
    tp = [30, 26, 17, 27]
    fp = [0, 0, 0, 0]
    tn = [20, 47, 38, 20]
    fn = [0, 1, 1, 3]

    x = np.arange(len(CONTROLLERS))
    fig, ax = plt.subplots(figsize=FIGSIZE)

    bottom = np.zeros(len(CONTROLLERS))
    for values, label, color in [
        (tp, "True Positive", "#2E7D32"),
        (tn, "True Negative", "#66BB6A"),
        (fn, "False Negative", "#C62828"),
        (fp, "False Positive", "#EF9A9A"),
    ]:
        bars = ax.bar(x, values, bottom=bottom, label=label, color=color)
        for b, v in zip(bars, values):
            if v > 0:
                ax.annotate(str(v), (b.get_x() + b.get_width() / 2, b.get_y() + v / 2),
                            ha="center", va="center", fontsize=12, color="white" if label != "False Positive" else "black")
        bottom += np.array(values)

    ax.set_xticks(x)
    ax.set_xticklabels(CONTROLLERS)
    ax.set_ylabel("Rule pairs")
    ax.set_title("Conflict Detection Outcomes per Controller (234 pairs total)")
    ax.legend(loc="upper right", framealpha=0.9)
    save(fig, "fig2_confusion_breakdown.png")


# --- Fig 3: Conflict-type classification accuracy --------------------------
def fig3_type_classification():
    acc = [96.7, 40.7, 44.4, 80.0]
    x = np.arange(len(CONTROLLERS))

    fig, ax = plt.subplots(figsize=FIGSIZE)
    bars = ax.bar(x, acc, color=PALETTE, width=0.55)
    for b, v in zip(bars, acc):
        ax.annotate(f"{v:.1f}%", (b.get_x() + b.get_width() / 2, v), ha="center", va="bottom", fontsize=13)

    ax.axhline(97.6, color="black", linestyle="--", linewidth=1.5, label="Aggregate binary F1 = 97.6%")
    ax.set_xticks(x)
    ax.set_xticklabels(CONTROLLERS)
    ax.set_ylabel("5-way type accuracy (%)")
    ax.set_ylim(0, 108)
    ax.set_title("Conflict-Type Classification Accuracy vs. Binary Detection")
    ax.legend(loc="upper center")
    save(fig, "fig3_type_classification.png")


# --- Fig 4: Field recall before vs after few-shot fix -----------------------
def fig4_softmatch_fewshot():
    before = [0.890, 0.000, 0.026, 0.148]
    after = [0.890, 0.667, 0.611, 0.614]

    x = np.arange(len(CONTROLLERS))
    width = 0.35

    fig, ax = plt.subplots(figsize=FIGSIZE)
    b1 = ax.bar(x - width / 2, before, width, label="Before per-controller few-shot", color="#B0B0B0")
    b2 = ax.bar(x + width / 2, after, width, label="After per-controller few-shot", color="#4C72B0")

    for bars in (b1, b2):
        for b in bars:
            ax.annotate(f"{b.get_height():.3f}", (b.get_x() + b.get_width() / 2, b.get_height()),
                        ha="center", va="bottom", fontsize=11)

    ax.set_xticks(x)
    ax.set_xticklabels(CONTROLLERS)
    ax.set_ylabel("Field-level recall")
    ax.set_ylim(0, 1.05)
    ax.set_title("Intent2Flow Field Recall: Effect of Per-Controller Few-Shot Examples")
    ax.legend(loc="upper center", ncol=2, bbox_to_anchor=(0.5, -0.12), frameon=False)
    fig.subplots_adjust(bottom=0.2)
    save(fig, "fig4_softmatch_fewshot.png")


# --- Fig 5: Exact-match vs field recall (final) -----------------------------
def fig5_exact_vs_soft():
    exact = [28.0, 0.0, 0.0, 0.0]
    soft = [89.0, 66.7, 61.1, 61.4]

    x = np.arange(len(CONTROLLERS))
    width = 0.35

    fig, ax = plt.subplots(figsize=FIGSIZE)
    b1 = ax.bar(x - width / 2, exact, width, label="Exact match", color="#C44E52")
    b2 = ax.bar(x + width / 2, soft, width, label="Field-level recall", color="#55A868")

    for bars in (b1, b2):
        for b in bars:
            ax.annotate(f"{b.get_height():.1f}%", (b.get_x() + b.get_width() / 2, b.get_height()),
                        ha="center", va="bottom", fontsize=11)

    ax.set_xticks(x)
    ax.set_xticklabels(CONTROLLERS)
    ax.set_ylabel("Accuracy (%)")
    ax.set_ylim(0, 100)
    ax.set_title("Intent2Flow Translation: Exact Match vs. Field Recall")
    ax.legend(loc="upper right")
    save(fig, "fig5_exact_vs_soft.png")


# --- Fig 6: Latency comparison (log scale) ---------------------------------
def fig6_latency():
    detection_ms = [0.028, 0.034, 0.026, 0.020]
    translation_s = [3.28, 3.67, 3.08, 2.96]
    translation_ms = [t * 1000 for t in translation_s]

    x = np.arange(len(CONTROLLERS))
    width = 0.35

    fig, ax = plt.subplots(figsize=FIGSIZE)
    b1 = ax.bar(x - width / 2, detection_ms, width, label="Conflict detection (symbolic)", color="#55A868")
    b2 = ax.bar(x + width / 2, translation_ms, width, label="Intent translation (LLM)", color="#DD8452")

    ax.set_yscale("log")
    for b, v in zip(b1, detection_ms):
        ax.annotate(f"{v:.3f} ms", (b.get_x() + b.get_width() / 2, v), ha="center", va="bottom", fontsize=10.5)
    for b, v, s in zip(b2, translation_ms, translation_s):
        ax.annotate(f"{s:.2f} s", (b.get_x() + b.get_width() / 2, v), ha="center", va="bottom", fontsize=10.5)

    ax.set_xticks(x)
    ax.set_xticklabels(CONTROLLERS)
    ax.set_ylabel("Latency (ms, log scale)")
    ax.set_ylim(0.01, 2e4)
    ax.set_title("Per-Request Latency: Conflict Detection vs. Intent Translation")
    ax.legend(loc="upper center", ncol=2, bbox_to_anchor=(0.5, -0.12), frameon=False)
    fig.subplots_adjust(bottom=0.2)
    save(fig, "fig6_latency.png")


if __name__ == "__main__":
    fig1_binary_detection()
    fig2_confusion_breakdown()
    fig3_type_classification()
    fig4_softmatch_fewshot()
    fig5_exact_vs_soft()
    fig6_latency()
