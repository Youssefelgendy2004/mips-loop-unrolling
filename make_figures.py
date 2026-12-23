#!/usr/bin/env python3
"""Builds the paper figures (PDF for LaTeX, PNG for other uses) from results/raw_results.csv.
"""
import csv
import os
import collections

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
FIG = os.path.join(HERE, "paper", "figures")
os.makedirs(FIG, exist_ok=True)

plt.rcParams.update({
    "font.family": "serif",
    "font.size": 8,
    "axes.labelsize": 8,
    "axes.titlesize": 9,
    "legend.fontsize": 7,
    "xtick.labelsize": 7,
    "ytick.labelsize": 7,
    "figure.dpi": 160,
    "axes.grid": True,
    "grid.alpha": 0.3,
    "grid.linewidth": 0.5,
})

BENCH = [("sum", "Summation"), ("copy", "Copy"), ("eadd", "Element-wise add")]
STYLE = {1: dict(color="#1f4e79", marker="o", ls="-", label="U = 1 (baseline)"),
         2: dict(color="#c55a11", marker="s", ls="--", label="U = 2"),
         4: dict(color="#548235", marker="^", ls="-.", label="U = 4")}


def load():
    rows = list(csv.DictReader(open(os.path.join(HERE, "results", "raw_results.csv"))))
    for r in rows:
        for k in ("n", "U", "ic_kernel", "ic_total", "bytes_kernel", "ic_static_kernel",
                  "dyn_setup", "dyn_elem", "dyn_cntl", "dyn_cleanup"):
            r[k] = int(r[k])
        for k in ("time_ns_kernel", "speedup_kernel", "code_growth_pct", "ic_per_elem"):
            r[k] = float(r[k])
    return rows


def shared_legend(fig, handles, labels, ncol=4, y=0.005):
    fig.legend(handles, labels, loc="lower center", ncol=ncol, frameon=False,
               bbox_to_anchor=(0.5, y), fontsize=6.2, handlelength=1.8,
               columnspacing=1.2, handletextpad=0.5)


def save(fig, name):
    for ext in ("pdf", "png"):
        fig.savefig(os.path.join(FIG, "%s.%s" % (name, ext)), bbox_inches="tight")
    plt.close(fig)
    print("  paper/figures/%s.{pdf,png}" % name)


def fig_ic_vs_n(rows):
    fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.3))
    for ax, (k, title) in zip(axes, BENCH):
        for U in (1, 2, 4):
            xs = [r["n"] for r in rows if r["bench"] == k and r["U"] == U and r["n"] > 0]
            ys = [r["ic_kernel"] for r in rows if r["bench"] == k and r["U"] == U and r["n"] > 0]
            ax.plot(xs, ys, **{kk: vv for kk, vv in STYLE[U].items() if kk != "label"},
                    ms=2.5, lw=1.1, label=STYLE[U]["label"])
        ax.set_xscale("log")
        ax.set_ylim(bottom=0)
        ax.set_title(title)
        ax.set_xlabel("array length n")
        if ax is axes[0]:
            ax.set_ylabel("kernel instructions executed")
    h, l = axes[0].get_legend_handles_labels()
    fig.tight_layout(rect=[0, 0.12, 1, 1])
    shared_legend(fig, h, l, ncol=3)
    save(fig, "instructions vs n")


def fig_speedup(rows):
    fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.3), sharey=True)
    for ax, (k, title) in zip(axes, BENCH):
        for U in (2, 4):
            xs = sorted({r["n"] for r in rows if r["bench"] == k and r["U"] == U and r["n"] > 0})
            ys = [next(r["speedup_kernel"] for r in rows
                       if r["bench"] == k and r["U"] == U and r["n"] == n) for n in xs]
            ax.plot(xs, ys, **{kk: vv for kk, vv in STYLE[U].items() if kk != "label"},
                    ms=2.5, lw=1.1, label=STYLE[U]["label"])
        ax.axhline(1.0, color="0.35", lw=0.8)
        ax.set_xscale("log")
        ax.set_title(title)
        ax.set_xlabel("array length n")
        if ax is axes[0]:
            ax.set_ylabel("speedup vs. U = 1")
    h, l = axes[0].get_legend_handles_labels()
    h.append(matplotlib.lines.Line2D([], [], color="0.35", lw=0.8))
    l.append("no change")
    fig.tight_layout(rect=[0, 0.12, 1, 1])
    shared_legend(fig, h, l, ncol=3)
    save(fig, "speedup")


def fig_crossover(rows):
    """small-n zoom: the sawtooth caused by leftover elements"""
    fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.2), sharey=True)
    for ax, (k, title) in zip(axes, BENCH):
        for U in (2, 4):
            xs = [n for n in range(1, 26) if any(r["bench"] == k and r["U"] == U and r["n"] == n for r in rows)]
            ys = [next(r["speedup_kernel"] for r in rows
                       if r["bench"] == k and r["U"] == U and r["n"] == n) for n in xs]
            ax.plot(xs, ys, **{kk: vv for kk, vv in STYLE[U].items() if kk != "label"},
                    ms=3, lw=1.0, label=STYLE[U]["label"])
        ax.axhline(1.0, color="0.35", lw=0.8)
        ax.axvline(8, color="0.75", lw=0.6, ls=":")
        ax.set_title(title)
        ax.set_xlabel("array length n (small arrays)")
        if ax is axes[0]:
            ax.set_ylabel("speedup vs. U = 1")
    h, l = axes[0].get_legend_handles_labels()
    fig.tight_layout(rect=[0, 0.12, 1, 1])
    shared_legend(fig, h, l, ncol=3)
    save(fig, "crossover")


# label offsets (points) for the U=2 / U=4 markers of panel (a), chosen so that no
# label overlaps another label, a marker or a line
LABEL_OFFSET = {("copy", 2): (-5, 6), ("eadd", 2): (5, -6), ("sum", 2): (5, -6),
                ("copy", 4): (-6, 0), ("eadd", 4): (-6, 3), ("sum", 4): (-6, -3)}


def fig_tradeoff(rows):
    """two panels: the (code, speed) frontier and the cost of each step"""
    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(7.0, 2.4),
                                  gridspec_kw={"width_ratios": [1.15, 1]})
    marks = {"sum": "o", "copy": "s", "eadd": "^"}
    colors = {"sum": "#1f4e79", "copy": "#c55a11", "eadd": "#548235"}
    N = 128
    for k, lbl in BENCH:
        xs, ys = [], []
        for U in (1, 2, 4):
            r = next(r for r in rows if r["bench"] == k and r["U"] == U and r["n"] == N)
            xs.append(r["code_growth_pct"])
            ys.append(r["speedup_kernel"])
        ax.plot(xs, ys, marker=marks[k], color=colors[k], lw=1.2, ms=4, label=lbl)
        for U, x, y in zip((2, 4), xs[1:], ys[1:]):
            ax.annotate("U=%d" % U, (x, y), textcoords="offset points",
                        xytext=LABEL_OFFSET[(k, U)], fontsize=5.8, color=colors[k],
                        ha="right" if LABEL_OFFSET[(k, U)][0] < 0 else "left", va="center")
    ax.annotate("U=1 (all)", (0, 1.0), textcoords="offset points", xytext=(6, -2),
                fontsize=5.8, color="0.25", va="center")
    ax.set_xlim(-8, 185)
    ax.set_xlabel("kernel code-size growth (%)")
    ax.set_ylabel("speedup at n = %d" % N)
    ax.set_title("(a) trade-off frontier", fontsize=8)
    ax.legend(frameon=True, framealpha=0.95, loc="upper left", fontsize=6)

    # panel (b): percentage points of code per percentage point of speedup
    width = 0.26
    for i, (k, lbl) in enumerate(BENCH):
        base = next(r for r in rows if r["bench"] == k and r["U"] == 1 and r["n"] == 1000)
        vals = []
        for U in (2, 4):
            r = next(r for r in rows if r["bench"] == k and r["U"] == U and r["n"] == 1000)
            vals.append(r["code_growth_pct"] / (100 * (r["speedup_kernel"] - 1)))
        ax2.bar([0 + (i - 1) * width, 1 + (i - 1) * width], vals, width * 0.92,
                color=colors[k], label=lbl, edgecolor="white", linewidth=0.5)
    ax2.set_xticks([0, 1], ["U = 2", "U = 4"])
    ax2.set_xlabel("unrolling factor (n = 1000)")
    ax2.set_ylabel("code points per speed point")
    ax2.set_title("(b) cost of the speedup", fontsize=8)
    ax2.legend(frameon=True, framealpha=0.95, fontsize=5.6, loc="upper right")
    fig.tight_layout()
    save(fig, "tradeoff")


def fig_breakdown(rows):
    roles = [("dyn_setup", "setup", "#8faadc"),
             ("dyn_cntl", "loop control", "#f4b183"),
             ("dyn_elem", "element work", "#a9d18e"),
             ("dyn_cleanup", "leftover elements", "#c00000")]
    fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.4), sharey=True)
    for ax, (k, title) in zip(axes, BENCH):
        labels, bottoms = [], [0, 0, 0]
        data = [[next(r for r in rows if r["bench"] == k and r["U"] == U and r["n"] == 64)[key]
                 for U in (1, 2, 4)] for key, _, _ in roles]
        for (key, lbl, col), vals in zip(roles, data):
            ax.bar([0, 1, 2], vals, 0.62, bottom=bottoms, color=col, label=lbl,
                   edgecolor="white", linewidth=0.6)
            bottoms = [b + v for b, v in zip(bottoms, vals)]
        ax.set_xticks([0, 1, 2], ["U = 1", "U = 2", "U = 4"])
        ax.set_title("%s (n = 64)" % title)
        if ax is axes[0]:
            ax.set_ylabel("instructions executed")
    axes[0].set_ylim(0, 570)
    h, l = axes[0].get_legend_handles_labels()
    fig.tight_layout(rect=[0, 0.14, 1, 1])
    shared_legend(fig, h, l)
    save(fig, "breakdown")


def fig_residual(rows):
    fig, ax = plt.subplots(figsize=(3.4, 2.4))
    for k, lbl in BENCH:
        for U in (2, 4):
            xs = sorted({r["n"] for r in rows if r["bench"] == k and r["U"] == U and 0 < r["n"] <= 200})
            ys = [next(r["ic_per_elem"] for r in rows
                       if r["bench"] == k and r["U"] == U and r["n"] == n) for n in xs]
            ax.plot(xs, ys, marker="o", ms=2, lw=0.9, alpha=0.85,
                    color={"sum": "#1f4e79", "copy": "#c55a11", "eadd": "#548235"}[k],
                    ls="-" if U == 2 else ":", label="%s, U=%d" % (lbl, U))
    ax.set_xlabel("array length n")
    ax.set_ylabel("kernel instructions per element")
    ax.legend(frameon=True, framealpha=0.9, fontsize=5.2, ncol=2, loc="upper right")
    fig.tight_layout()
    save(fig, "per element")


if __name__ == "__main__":
    rows = load()
    print("figures:")
    fig_ic_vs_n(rows)
    fig_speedup(rows)
    fig_crossover(rows)
    fig_tradeoff(rows)
    fig_breakdown(rows)
    fig_residual(rows)
