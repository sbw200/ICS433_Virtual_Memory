"""Compare identical traces and visualize fault counts and pressure windows."""
from pathlib import Path
from .engine import simulate
from .analysis import WINDOW, FAULT_THRESHOLD
from .output import save_run, write_csv, write_json


def plotting():
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as error:
        raise ValueError("Charts require matplotlib. Run: python -m pip install -r requirements.txt") from error
    return plt


def find_fifo_increases(rows):
    fifo = sorted((r for r in rows if r["policy"] == "fifo"), key=lambda r: r["frames"])
    return [{"smaller_frames": a["frames"], "larger_frames": b["frames"],
             "smaller_faults": a["faults"], "larger_faults": b["faults"]}
            for a, b in zip(fifo, fifo[1:]) if b["faults"] > a["faults"]]


def compare(refs, frame_counts, destination, settings, window=WINDOW, threshold=FAULT_THRESHOLD):
    if not frame_counts or any(type(f) is not int or f <= 0 for f in frame_counts):
        raise ValueError("comparison frame counts must be positive integers")
    plt = plotting()  # Fail before creating output if dependencies are missing.
    rows = []
    destination = Path(destination)
    for frames in sorted(set(frame_counts)):
        for policy in ("fifo", "lru", "clock"):
            result = simulate(refs, frames, policy, window, threshold)
            rows.append(result.summary)
            save_run(result, destination / f"{policy}_F{frames}", settings)
    write_csv(destination / "comparison.csv", rows)
    increases = find_fifo_increases(rows)
    write_json(destination / "fifo_anomalies.json", {
        "interpretation": "Observed fault increases at adjacent tested frame counts only.",
        "increases": increases})
    fig, ax = plt.subplots(figsize=(8, 4.5), layout="constrained")
    styles = {"fifo": {"linestyle": "-", "marker": "o", "markersize": 9, "markerfacecolor": "none"},
              "lru": {"linestyle": "--", "marker": "s", "markersize": 6},
              "clock": {"linestyle": ":", "marker": "x", "markersize": 7}}
    for policy in ("fifo", "lru", "clock"):
        selected = [r for r in rows if r["policy"] == policy]
        ax.plot([r["frames"] for r in selected], [r["faults"] for r in selected],
                label=policy.upper(), **styles[policy])
    ax.set(xlabel="Physical frames", ylabel="Page faults", title=f"Policy comparison: {settings['trace_file']}")
    ax.set_xticks(sorted(set(frame_counts)))
    ax.grid(alpha=.25)
    ax.legend()
    fig.savefig(destination / "fault_comparison.png", dpi=160)
    plt.close(fig)
    return rows


def plot_pressure(result, path):
    plt = plotting()
    fig, axes = plt.subplots(3, 1, figsize=(10, 8), sharex=True, layout="constrained")
    for process in result.processes:
        pid = process["pid"]
        events = [e for e in result.events if pid in e["processes_pre"]]
        x = [e["step"] for e in events]
        for ax, key in zip(axes[:2], ["working_set", "window_fault_rate"]):
            ax.plot(x, [e["processes_pre"][pid][key] for e in events], label=f"P{pid}")
    x = [e["step"] for e in result.events]
    axes[0].plot(x, [e["demand_pre"] for e in result.events], "k--", label="Total demand")
    axes[0].axhline(result.summary["frames"], color="gray", linestyle=":", label="Frames")
    axes[1].axhline(result.summary["fault_threshold"], color="gray", linestyle=":", label="Fault threshold")
    axes[2].step(x, [int(e["system_warning_pre"]) for e in result.events], where="post", color="#bb3c3c")
    axes[0].set_ylabel("Pages")
    axes[1].set_ylabel("Window fault rate")
    axes[1].set_ylim(-.04, 1.04)
    axes[2].set(xlabel="Global reference index", ylabel="Pressure warning", yticks=[0, 1], ylim=(-.1, 1.1))
    for ax in axes:
        ax.grid(alpha=.2)
    axes[0].legend(loc="upper right")
    axes[1].legend(loc="upper right")
    fig.suptitle(f"{result.summary['policy'].upper()}, F={result.summary['frames']} — simulated pressure")
    fig.savefig(path, dpi=160)
    plt.close(fig)
