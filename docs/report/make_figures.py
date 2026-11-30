"""Build the report-only figures from the saved results (run after run_demo.py).

Usage (from the project root):  python docs/report/make_figures.py
"""
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "figures"
COLORS = {"fifo": "#1f5fa8", "lru": "#c0392b", "clock": "#2e8b57"}
MARKERS = {"fifo": "o", "lru": "s", "clock": "^"}
plt.rcParams.update({"font.size": 10, "axes.titlesize": 11, "savefig.dpi": 200})


def rows(path):
    with (ROOT / path).open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def box(ax, x, y, w, h, text, color="#e8f0fb", edge="#1f5fa8", size=9, bold=False, style="round,pad=0.02"):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle=style,
                                facecolor=color, edgecolor=edge, linewidth=1.2))
    ax.text(x, y, text, ha="center", va="center", fontsize=size,
            fontweight="bold" if bold else "normal", wrap=True)


def arrow(ax, x1, y1, x2, y2, text=None, color="#333333", offset=(0.0, 0.0)):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                arrowprops=dict(arrowstyle="-|>", color=color, lw=1.2, shrinkA=0, shrinkB=0))
    if text:
        ax.text((x1 + x2) / 2 + offset[0], (y1 + y2) / 2 + offset[1], text, fontsize=8,
                ha="center", va="center", color=color,
                bbox=dict(facecolor="white", edgecolor="none", pad=0.5))


def architecture():
    fig, ax = plt.subplots(figsize=(10, 6.4))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 6.6)
    ax.axis("off")
    # Layer bands
    for y, label in [(5.85, "Input layer"), (4.35, "Control layer"), (2.6, "Simulation core"), (0.75, "Reporting layer")]:
        ax.text(0.05, y, label, rotation=90, ha="left", va="center", fontsize=8, color="#666666")
    box(ax, 2.1, 5.85, 2.9, 0.8, "CSV trace file\npid,page,op", "#fff6e0", "#b9770e")
    box(ax, 5.2, 5.85, 2.7, 0.8, "workloads.py\nseeded generator\n(cyclic, phase, skewed, anomaly)", "#fff6e0", "#b9770e", size=8)
    box(ax, 8.3, 5.85, 2.5, 0.8, "Command line\nrun / compare / generate", "#fff6e0", "#b9770e", size=8.5)
    box(ax, 2.1, 4.35, 2.9, 0.8, "traceio.py\nstrict validation\n(all rows before simulation)", size=8)
    box(ax, 6.7, 4.35, 4.4, 0.8, "cli.py  (argparse)\nargument checks, exit status 2 on error,\ndispatch to engine or experiment runner", size=8)
    box(ax, 4.0, 2.6, 3.6, 1.5, "", "#eef7ee", "#2e8b57")
    ax.text(4.0, 3.15, "engine.py  —  simulate()", ha="center", fontsize=9.5, fontweight="bold")
    ax.text(4.0, 2.5, "frame table (list of Frame | None)\npage table  {(pid, page) -> frame}\nper-process Counters, dirty/ref bits\nprocess completion + invariant checks",
            ha="center", va="center", fontsize=8)
    box(ax, 8.4, 3.1, 2.6, 0.75, "policies.py\nFIFO / LRU (OrderedDict)\nClock (hand + ref bits)", "#eef7ee", "#2e8b57", size=8)
    box(ax, 8.4, 2.0, 2.6, 0.75, "analysis.py\nWorkingSets: per-PID windows,\ndemand D, warnings", "#eef7ee", "#2e8b57", size=8)
    box(ax, 1.15, 2.6, 1.5, 0.9, "model.py\nReference\nFrame\nCounters", "#eef7ee", "#2e8b57", size=8)
    box(ax, 3.2, 0.75, 3.6, 0.85, "output.py\nsummary.json/csv, processes.csv,\nevents.csv, warnings.csv, trace.txt", "#f4ecf7", "#7d3c98", size=8)
    box(ax, 7.6, 0.75, 3.8, 0.85, "experiments.py\ncompare all policies x frame counts,\nFIFO anomaly check, PNG charts", "#f4ecf7", "#7d3c98", size=8)
    arrow(ax, 2.1, 5.45, 2.1, 4.75)
    arrow(ax, 5.2, 5.45, 3.4, 4.75, "saved trace", offset=(0.15, 0.05))
    arrow(ax, 8.3, 5.45, 7.6, 4.75)
    arrow(ax, 3.55, 4.35, 4.5, 4.35, "References")
    arrow(ax, 5.6, 3.95, 4.7, 3.35, "simulate()", offset=(0.55, 0.05))
    arrow(ax, 5.8, 3.1, 7.1, 3.1, "hit / insert / victim")
    arrow(ax, 5.8, 2.1, 7.1, 2.1, "record / evaluate")
    arrow(ax, 1.9, 2.6, 2.2, 2.6)
    arrow(ax, 3.4, 1.85, 3.2, 1.18, "RunResult", offset=(0.05, 0))
    arrow(ax, 6.6, 1.18, 5.4, 1.85, "one run per policy x F", offset=(0.6, -0.05))
    arrow(ax, 5.7, 0.75, 5.0, 0.75)
    fig.savefig(OUT / "fig_architecture.png", bbox_inches="tight")
    plt.close(fig)


def workflow():
    fig, ax = plt.subplots(figsize=(10, 11))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 12.2)
    ax.axis("off")
    c = 4.2
    step = "#e8f0fb"
    dec = "#fff6e0"
    box(ax, c, 11.7, 3.2, 0.5, "Start: python -m vmsim run ...", "#dddddd", "#555555", bold=True)
    box(ax, c, 10.85, 4.4, 0.7, "Validate arguments and the whole CSV trace\n(header, 3 fields, digits, R/W)", step)
    box(ax, 8.4, 10.85, 2.6, 0.7, "Print error naming row/argument\nexit status 2, no output files", "#fbe3e3", "#c0392b", size=8)
    box(ax, c, 9.95, 4.4, 0.6, "Initialise empty frames, page table, policy,\ncounters, per-PID windows; precompute last refs", step, size=8.5)
    box(ax, c, 9.05, 3.6, 0.6, "Next reference (pid, page, op)\nlook up (pid, page) in page table", dec, "#b9770e", size=8.5)
    # hit branch (left) and fault branch (right)
    box(ax, 1.65, 7.95, 2.3, 0.95, "HIT\nset reference bit;\nW sets dirty;\nLRU moves to MRU end", "#eef7ee", "#2e8b57", size=8)
    box(ax, 6.2, 8.05, 3.4, 0.7, "FAULT: count fault + page-in\nfree frame available?", dec, "#b9770e", size=8.5)
    box(ax, 4.7, 6.9, 2.4, 0.7, "use lowest-index\nfree frame", step, size=8.5)
    box(ax, 8.2, 6.9, 3.0, 0.95, "policy.victim(): FIFO oldest,\nLRU least recent, Clock scan;\ndirty victim -> 1 write-back\n(charged to owner); unmap", step, size=8)
    box(ax, 6.2, 5.75, 3.6, 0.6, "load page into frame (dirty if W),\nmap in page table, policy.insert()", step, size=8.5)
    box(ax, c, 4.75, 5.0, 0.65, "Record page + fault flag in this PID's window;\nre-evaluate D and every active PID's warning", step, size=8.5)
    box(ax, c, 3.85, 5.0, 0.6, "Snapshot event (frames, policy state, D, warnings)\n— sampled BEFORE cleanup; assert invariants", step, size=8.5)
    box(ax, c, 2.95, 3.6, 0.55, "Last reference of this PID?", dec, "#b9770e", size=8.5)
    box(ax, 8.4, 2.95, 2.8, 0.95, "Completion: flush dirty pages\n(completion flushes), free frames,\ndrop policy metadata, remove from D,\nre-evaluate warnings (cleanup)", "#eef7ee", "#2e8b57", size=7.6)
    box(ax, c, 2.05, 3.0, 0.5, "More references?", dec, "#b9770e", size=8.5)
    box(ax, c, 1.1, 5.0, 0.6, "Aggregate totals, utilisation; write summary/process/\nevent/warning CSV+JSON, trace.txt, optional chart", "#f4ecf7", "#7d3c98", size=8.5)
    box(ax, c, 0.35, 1.6, 0.4, "End", "#dddddd", "#555555", bold=True)
    arrow(ax, c, 11.45, c, 11.2)
    arrow(ax, 6.4, 10.85, 7.1, 10.85, "invalid", "#c0392b", offset=(0, 0.18))
    arrow(ax, c, 10.5, c, 10.25, "valid", offset=(0.35, 0))
    arrow(ax, c, 9.65, c, 9.35)
    arrow(ax, 3.0, 8.75, 1.9, 8.43, "resident", offset=(-0.35, 0.12))
    arrow(ax, 6.0, 9.05, 6.2, 8.4, "absent", offset=(0.45, 0.05))
    arrow(ax, 5.6, 7.7, 4.9, 7.25, "yes", offset=(-0.15, 0.1))
    arrow(ax, 6.9, 7.7, 7.6, 7.38, "no", offset=(0.15, 0.1))
    arrow(ax, 4.9, 6.55, 5.6, 6.05)
    arrow(ax, 8.0, 6.42, 7.2, 6.05)
    arrow(ax, 6.0, 5.45, 5.2, 5.08)
    arrow(ax, 1.65, 7.47, 2.6, 5.08)
    arrow(ax, c, 4.42, c, 4.15)
    arrow(ax, c, 3.55, c, 3.23)
    arrow(ax, 6.0, 2.95, 7.0, 2.95, "yes", offset=(0, 0.15))
    arrow(ax, c, 2.67, c, 2.3, "no", offset=(0.25, 0))
    arrow(ax, 8.4, 2.47, 5.7, 2.1)
    ax.plot([2.7, 0.2, 0.2, 1.2], [2.05, 2.05, 9.05, 9.05], color="#333333", lw=1.2)
    arrow(ax, 1.2, 9.05, 2.4, 9.05)
    ax.text(0.35, 5.5, "yes", fontsize=8, color="#333333")
    arrow(ax, c, 1.8, c, 1.4, "no", offset=(0.25, 0))
    arrow(ax, c, 0.8, c, 0.55)
    fig.savefig(OUT / "fig_workflow.png", bbox_inches="tight")
    plt.close(fig)


def skewed_sweep():
    data = rows("results/skewed_sweep/comparison.csv")
    fig, (a, b) = plt.subplots(1, 2, figsize=(10, 3.9), layout="constrained")
    for policy in ("fifo", "lru", "clock"):
        sel = sorted((r for r in data if r["policy"] == policy), key=lambda r: int(r["frames"]))
        x = [int(r["frames"]) for r in sel]
        kw = dict(color=COLORS[policy], marker=MARKERS[policy], markersize=4.5, label=policy.upper())
        a.plot(x, [int(r["faults"]) for r in sel], **kw)
        b.plot(x, [int(r["eviction_writebacks"]) for r in sel], **kw)
    a.set(xlabel="Physical frames (F)", ylabel="Page faults (count)", title="(a) Page faults, 450 references")
    b.set(xlabel="Physical frames (F)", ylabel="Dirty eviction write-backs (count)", title="(b) Eviction write-backs")
    for ax in (a, b):
        ax.set_xticks(range(1, 17))
        ax.grid(alpha=.3)
        ax.legend()
        ax.axvline(9, color="gray", linestyle=":", lw=1)
    a.text(9.2, 420, "combined hot sets\n= 9 pages", fontsize=8, color="gray")
    fig.savefig(OUT / "fig_skewed_sweep.png")
    plt.close(fig)


def cyclic_rates():
    fig, ax = plt.subplots(figsize=(7.5, 3.6), layout="constrained")
    styles = {"locality": ("#1f5fa8", "o"), "pressure": ("#c0392b", "s"),
              "phase": ("#2e8b57", "^")}
    for name, (color, marker) in styles.items():
        sel = [r for r in rows(f"results/{name}/comparison.csv") if r["policy"] == "lru"]
        ax.plot([int(r["frames"]) for r in sel], [100 * float(r["fault_rate"]) for r in sel],
                color=color, marker=marker, label=name)
    ax.set(xlabel="Physical frames (F)", ylabel="System fault rate (%)", xticks=[2, 3, 4, 8], ylim=(0, 105),
           title="Cyclic workloads: system fault rate (FIFO, LRU and Clock identical)")
    ax.grid(alpha=.3)
    ax.legend()
    fig.savefig(OUT / "fig_workload_rates.png")
    plt.close(fig)


def sensitivity():
    fig, ax = plt.subplots(figsize=(10, 3.4), layout="constrained")
    for i, (w, color) in enumerate([(10, "#2e8b57"), (20, "#1f5fa8"), (40, "#c0392b")]):
        events = rows(f"results/sensitivity/lru_F4_W{w}/events.csv")
        x = [int(e["step"]) for e in events]
        y = [(1 if e["system_warning_pre"] == "True" else 0) * 0.8 + 2 * i for e in events]
        ax.step(x, y, where="post", color=color, label=f"W = {w}")
        ax.fill_between(x, 2 * i, y, step="post", color=color, alpha=.15)
    for edge in (80.5, 240.5):
        ax.axvline(edge, color="black", linestyle="--", lw=1)
    ax.text(40, 5.3, "2-page phase", ha="center", fontsize=9)
    ax.text(160, 5.3, "8-page phase (pressure)", ha="center", fontsize=9)
    ax.text(280, 5.3, "2-page recovery", ha="center", fontsize=9)
    ax.set(xlabel="Global reference index", yticks=[0.4, 2.4, 4.4], yticklabels=["W = 10", "W = 20", "W = 40"],
           ylim=(-0.3, 5.8), xlim=(0, 321), title="System pressure warning (shaded = on), phase trace, LRU, F = 4, T = 0.50")
    ax.grid(axis="x", alpha=.3)
    fig.savefig(OUT / "fig_sensitivity.png")
    plt.close(fig)


def per_process():
    fig, ax = plt.subplots(figsize=(7.5, 3.4), layout="constrained")
    width = 0.26
    for i, policy in enumerate(("fifo", "lru", "clock")):
        data = rows(f"results/skewed/{policy}_F8/processes.csv")
        xs = [int(r["pid"]) + (i - 1) * width for r in data]
        bars = ax.bar(xs, [int(r["faults"]) for r in data], width, color=COLORS[policy], label=policy.upper())
        ax.bar_label(bars, fontsize=7)
    ax.set(xlabel="Process (PID)", ylabel="Page faults (count)", xticks=[1, 2, 3], ylim=(0, 100),
           title="Per-process faults, skewed workload, F = 8")
    ax.grid(axis="y", alpha=.3)
    ax.legend(ncol=3, loc="upper center")
    fig.savefig(OUT / "fig_per_process.png")
    plt.close(fig)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    architecture()
    workflow()
    skewed_sweep()
    cyclic_rates()
    sensitivity()
    per_process()
    print("figures written to", OUT)


if __name__ == "__main__":
    main()
