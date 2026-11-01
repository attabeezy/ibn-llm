"""Generate conceptual architecture/flow diagrams for the narrative slides.

These are schematic diagrams (boxes + arrows), not data plots -- they let the
"diagram left / short bullets right" slide layout replace dense bullet-only
text. Aggregate numbers used in the discussion diagram are simple averages of
the historical per-controller measurements summarized in docs/PROJECT.md.
"""

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from pathlib import Path

FIGDIR = Path(__file__).resolve().parent.parent / "figures"
FIGDIR.mkdir(exist_ok=True)

NAVY = "#1F2A44"
ACCENT = "#4C72B0"   # translation / LLM
GREEN = "#55A868"    # symbolic / detection
ORANGE = "#DD8452"   # warning / typical-systems
RED = "#C44E52"
GRAY = "#8A8A8A"
LIGHTBG = "#F2F4F8"

plt.rcParams.update({
    "font.size": 13,
    "figure.dpi": 200,
    "savefig.bbox": "tight",
})


def new_ax(figsize, xlim, ylim):
    fig, ax = plt.subplots(figsize=figsize)
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.axis("off")
    ax.set_aspect("auto")
    return fig, ax


def box(ax, x, y, w, h, text, facecolor="white", edgecolor=NAVY, textcolor=NAVY,
        fontsize=13, fontweight="normal", lw=2.0, ha="center"):
    patch = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.12,rounding_size=0.15",
                            linewidth=lw, edgecolor=edgecolor, facecolor=facecolor, zorder=2)
    ax.add_patch(patch)
    tx = x + w / 2 if ha == "center" else x + 0.25
    ax.text(tx, y + h / 2, text, ha=ha, va="center", fontsize=fontsize,
            color=textcolor, fontweight=fontweight, zorder=3, linespacing=1.5)
    return patch


def arrow(ax, start, end, color=NAVY, lw=2.2):
    ax.annotate("", xy=end, xytext=start,
                arrowprops=dict(arrowstyle="-|>", color=color, lw=lw, mutation_scale=22),
                zorder=1)


def save(fig, name):
    path = FIGDIR / name
    fig.savefig(path)
    plt.close(fig)
    print(f"wrote {path}")


# --- Diagram 1: Introduction -- the IBN pipeline, two sub-problems --------
def diagram1_intro():
    fig, ax = new_ax((9, 5.0), (0, 12.5), (0, 6.5))

    ax.text(6.25, 5.9, "Two Sub-Problems, One Pipeline", ha="center", fontsize=17,
            fontweight="bold", color=NAVY)

    box(ax, 0.2, 2.6, 2.0, 2.0, "Natural-\nLanguage\nIntent", fontsize=13)
    arrow(ax, (2.2, 3.6), (2.7, 3.6))

    box(ax, 2.7, 2.6, 2.1, 2.0, "LLM\nTranslator", facecolor=ACCENT, edgecolor=ACCENT,
        textcolor="white", fontweight="bold", fontsize=13)
    ax.text(3.75, 2.2, "Sub-problem 1:\nTranslation", ha="center", va="top", fontsize=12,
            color=ACCENT, fontweight="bold")
    arrow(ax, (4.8, 3.6), (5.3, 3.6))

    box(ax, 5.3, 2.6, 1.9, 2.0, "Structured\nFlow Rule", fontsize=13)
    arrow(ax, (7.2, 3.6), (7.7, 3.6))

    box(ax, 7.7, 2.6, 2.3, 2.0, "Symbolic\nConflict\nDetector", facecolor=GREEN, edgecolor=GREEN,
        textcolor="white", fontweight="bold", fontsize=13)
    ax.text(8.85, 2.2, "Sub-problem 2:\nConflict Detection", ha="center", va="top", fontsize=12,
            color=GREEN, fontweight="bold")
    arrow(ax, (10.0, 3.6), (10.5, 3.6))

    box(ax, 10.5, 2.35, 1.9, 2.5, "Validated,\nNon-\nConflicting\nConfig", fontsize=12.5)

    save(fig, "diag1_intro.png")


# --- Diagram 2: Problem -- typical bundled systems vs. this work ----------
def diagram2_problem():
    fig, ax = new_ax((9, 6.4), (0, 15.5), (0, 8.8))

    ax.text(0.2, 8.4, "Typical IBN Systems", fontsize=15, fontweight="bold", color=ORANGE,
            va="top")
    y = 5.2
    box(ax, 2.4, y, 1.8, 1.8, "Intent", fontsize=13)
    arrow(ax, (4.35, y + 0.9), (5.15, y + 0.9))
    box(ax, 5.15, y - 0.1, 4.7, 2.0,
        "Single LLM:\nTranslate +\nCheck Conflicts\n(implicit, no formal spec)",
        facecolor=ORANGE, edgecolor=ORANGE, textcolor="white", fontsize=11.5, fontweight="bold")
    arrow(ax, (9.95, y + 0.9), (10.65, y + 0.9))
    box(ax, 10.65, y, 1.8, 1.8, "Config\n(unverified)", fontsize=12.5)

    ax.plot([0.1, 15.4], [4.35, 4.35], linestyle="--", color=GRAY, linewidth=1.2)

    ax.text(0.2, 3.95, "This Work", fontsize=15, fontweight="bold", color=NAVY, va="top")
    y = 0.5
    box(ax, 2.4, y, 1.5, 2.0, "Intent", fontsize=12.5)
    arrow(ax, (4.05, y + 1.0), (4.55, y + 1.0))
    box(ax, 4.55, y, 1.9, 2.0, "LLM\nTranslator", facecolor=ACCENT, edgecolor=ACCENT,
        textcolor="white", fontsize=12, fontweight="bold")
    arrow(ax, (6.6, y + 1.0), (7.1, y + 1.0))
    box(ax, 7.1, y, 1.7, 2.0, "Flow\nRule", fontsize=12.5)
    arrow(ax, (8.95, y + 1.0), (9.45, y + 1.0))
    box(ax, 9.45, y, 2.3, 2.0, "Symbolic\nDetector", facecolor=GREEN, edgecolor=GREEN,
        textcolor="white", fontsize=12, fontweight="bold")
    arrow(ax, (11.9, y + 1.0), (12.4, y + 1.0))
    box(ax, 12.4, y, 2.1, 2.0, "Verified\nConfig", fontsize=12.5)

    save(fig, "diag2_problem.png")


# --- Diagram 3: System design -- two-branch architecture -------------------
def diagram3_system_design():
    fig, ax = new_ax((9, 6.6), (0, 13), (0, 9))

    box(ax, 4.0, 7.3, 5.0, 1.2, "IBN Pipeline", fontsize=15, fontweight="bold")
    arrow(ax, (5.7, 7.3), (3.4, 6.4))
    arrow(ax, (7.3, 7.3), (9.6, 6.4))

    box(ax, 0.3, 3.3, 5.9, 3.0,
        "Intent-to-Flow Translation (LLM)\n\n"
        "•  Claude Haiku 4.5 (OpenRouter)\n"
        "•  Per-controller few-shot\n"
        "•  JSON-schema constrained",
        facecolor="white", edgecolor=ACCENT, textcolor=NAVY, fontsize=12, ha="left", lw=2.4)

    box(ax, 6.8, 3.3, 5.9, 3.0,
        "Symbolic Conflict Detection\n\n"
        "•  Canonical Rule objects\n"
        "•  Set-overlap + priority + action\n"
        "•  5 formal conflict types",
        facecolor="white", edgecolor=GREEN, textcolor=NAVY, fontsize=12, ha="left", lw=2.4)

    ax.text(3.25, 1.9, "src/parser/intent_parser.py", fontsize=10.5, color=GRAY, ha="center", style="italic")
    ax.text(9.75, 1.9, "src/conflict/detector.py", fontsize=10.5, color=GRAY, ha="center", style="italic")

    save(fig, "diag3_system_design.png")


# --- Diagram 4: Evaluation methodology -- dataset -> two eval tracks -------
def diagram4_methodology():
    fig, ax = new_ax((9, 6.6), (0, 13), (0, 9))

    box(ax, 2.3, 7.3, 8.4, 1.3,
        "IBNBench  —  4 SDN Controllers\n(Ryu, ONOS, OpenDaylight, Floodlight)",
        fontsize=13.5, fontweight="bold")
    arrow(ax, (5.7, 7.3), (3.4, 6.4))
    arrow(ax, (7.3, 7.3), (9.6, 6.4))

    box(ax, 0.3, 3.3, 5.9, 3.0,
        "Intent2Flow  (~205 samples)\n\n"
        "•  Exact match\n"
        "•  Field-level soft match\n"
        "•  End-to-end latency",
        facecolor="white", edgecolor=ACCENT, textcolor=NAVY, fontsize=12.5, ha="left", lw=2.4)

    box(ax, 6.8, 3.3, 5.9, 3.0,
        "FlowConflict  (234 pairs)\n\n"
        "•  Binary conflict / no-conflict\n"
        "•  5-way conflict-type\n    classification",
        facecolor="white", edgecolor=GREEN, textcolor=NAVY, fontsize=12.5, ha="left", lw=2.4)

    save(fig, "diag4_methodology.png")


# --- Diagram 5: Discussion -- where the ceilings are -----------------------
def diagram5_discussion():
    metrics = [
        ("Binary Conflict Detection (F1)", 97.6, GREEN, "Near-ceiling — no LLM needed"),
        ("Translation Soft-Match", 69.6, ACCENT, "Primary capability signal"),
        ("Conflict-Type Classification", 59.6, ORANGE, "Benchmark labeling ceiling"),
        ("Translation Exact-Match", 7.0, RED, "Benchmark metadata ceiling"),
    ]
    fig, ax = plt.subplots(figsize=(9, 6.3))
    y = [i * 1.4 for i in range(len(metrics))][::-1]
    labels = [m[0] for m in metrics]
    values = [m[1] for m in metrics]
    colors = [m[2] for m in metrics]
    notes = [m[3] for m in metrics]

    bars = ax.barh(y, values, color=colors, height=0.7)
    for yi, v, note, color in zip(y, values, notes, colors):
        ax.text(v + 2.5, yi, f"{v:.1f}%", va="center", fontsize=13, fontweight="bold")
        ax.text(0, yi - 0.62, note, va="center", ha="left", fontsize=11, color=color, fontweight="bold")

    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=13)
    ax.set_ylim(min(y) - 1.0, max(y) + 1.0)
    ax.set_xlim(0, 112)
    ax.set_xlabel("Average across 4 controllers (%)")
    ax.spines[["top", "right"]].set_visible(False)
    save(fig, "diag5_discussion.png")


# --- Diagram 6: Conclusion -- summary cards converging to outcome ----------
def diagram6_conclusion():
    fig, ax = new_ax((9, 6.6), (0, 13), (0, 9))

    box(ax, 0.3, 4.2, 5.9, 3.4,
        "Symbolic Conflict Detection\n\n"
        "✓  First-class, separately evaluated\n"
        "✓  F1 = 0.976, zero false positives\n"
        "✓  Sub-ms latency, no LLM needed",
        facecolor="white", edgecolor=GREEN, textcolor=NAVY, fontsize=12, ha="left", lw=2.4)

    box(ax, 6.8, 4.2, 5.9, 3.4,
        "LLM Intent Translation\n\n"
        "✓  Soft-match = primary metric\n"
        "✓  0.611–0.890 across controllers\n"
        "✓  Exact-match gap ≠ capability",
        facecolor="white", edgecolor=ACCENT, textcolor=NAVY, fontsize=12, ha="left", lw=2.4)

    arrow(ax, (3.25, 4.2), (5.9, 2.3))
    arrow(ax, (9.75, 4.2), (7.1, 2.3))

    box(ax, 3.6, 0.5, 5.8, 1.6, "Robust, Formally-Verified\nIBN Pipeline",
        facecolor=NAVY, edgecolor=NAVY, textcolor="white", fontsize=13.5, fontweight="bold")

    save(fig, "diag6_conclusion.png")


# --- Diagram 7: Novelty -- prior work vs. this work -------------------------
def diagram7_novelty():
    fig, ax = new_ax((9, 6.6), (0, 13), (0, 8.6))

    ax.text(6.5, 8.1, "differentiator", ha="center", fontsize=11, color=NAVY, style="italic")
    arrow(ax, (5.4, 7.75), (7.1, 7.75), color=NAVY, lw=3)

    box(ax, 0.3, 0.6, 5.9, 6.9,
        "Prior Work\n\n"
        "•  Conflict checking secondary\n    or implicit\n"
        "•  Often single-controller scope\n"
        "•  No dedicated conflict-\n    detection evaluation",
        facecolor=LIGHTBG, edgecolor=GRAY, textcolor=NAVY, fontsize=12, ha="left", lw=2.0)

    box(ax, 6.8, 0.6, 5.9, 6.9,
        "This Work\n\n"
        "•  Conflict detection = first-\n    class component\n"
        "•  4-controller benchmark\n    (Ryu, ONOS, ODL, FL)\n"
        "•  Dedicated FlowConflict\n    evaluation, 234 pairs",
        facecolor="white", edgecolor=NAVY, textcolor=NAVY, fontsize=12, fontweight="bold", ha="left", lw=2.6)

    save(fig, "diag7_novelty.png")


if __name__ == "__main__":
    diagram1_intro()
    diagram2_problem()
    diagram3_system_design()
    diagram4_methodology()
    diagram5_discussion()
    diagram6_conclusion()
    diagram7_novelty()
