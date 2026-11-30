"""CSV/JSON output and a readable frame-by-frame trace."""
import csv
import hashlib
import json
import platform
from pathlib import Path
from . import __version__
from .analysis import WINDOW, FAULT_THRESHOLD


def write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def csv_cell(value):
    """Lists and dicts are stored as JSON text; missing values as N/A."""
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True)
    if value is None:
        return "N/A"
    return value


def write_csv(path, rows, fields=None):
    if fields is None:
        fields = list(rows[0]) if rows else []
    with Path(path).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: csv_cell(value) for key, value in row.items()})


def metadata(trace_path, window=WINDOW, threshold=FAULT_THRESHOLD):
    path = Path(trace_path)
    result = {"trace_file": path.name,
              "trace_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
              "simulator_version": __version__, "python_version": platform.python_version(),
              "working_set_window": window, "fault_rate_window": window,
              "fault_threshold": threshold, "allocation": "global, lowest free frame",
              "cleanup": "immediately after last reference; sample before cleanup"}
    sidecar = path.with_suffix(".json")
    if sidecar.exists():
        result["workload_metadata"] = json.loads(sidecar.read_text(encoding="utf-8"))
    return result


EVENT_FIELDS = ["step", "pid", "page", "op", "result", "frame", "victim",
                "eviction_writebacks", "frames", "policy_state", "occupied_frames",
                "utilization", "demand_pre", "system_warning_pre", "processes_pre",
                "completed_pid", "freed_frames", "completion_flushes", "demand_post",
                "system_warning_post", "processes_post", "occupied_frames_post"]
PROCESS_FIELDS = ["pid", "references", "hits", "faults", "page_ins", "eviction_writebacks",
                  "completion_flushes", "hit_rate", "fault_rate"]


def frame_text(index, frame):
    """Example: 2:P1/5*(r=1) means frame 2 holds PID 1 page 5, dirty, reference bit 1."""
    if frame is None:
        return f"{index}:empty"
    dirty = "*" if frame["dirty"] else ""
    return f"{index}:P{frame['pid']}/{frame['page']}{dirty}(r={int(frame['referenced'])})"


def trace_lines(result):
    for e in result.events:
        frames = " | ".join(frame_text(i, f) for i, f in enumerate(e["frames"]))
        victim = e["victim"]
        evicted = f" evict=P{victim['pid']}/{victim['page']}" if victim else ""
        yield (f"{e['step']:4} P{e['pid']} page={e['page']} {e['op']} {e['result']:5} "
               f"frame={e['frame']}{evicted} [{frames}] D={e['demand_pre']} "
               f"warning={e['system_warning_pre']} policy={e['policy_state']}")
        if e["completed_pid"] is not None:
            yield (f"     COMPLETE P{e['completed_pid']}: freed={e['freed_frames']} "
                   f"flushes={e['completion_flushes']} D_after={e['demand_post']}")


def save_run(result, destination, settings):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    write_json(destination / "summary.json", {**result.summary, "settings": settings})
    write_csv(destination / "summary.csv", [result.summary])
    write_csv(destination / "processes.csv", result.processes, PROCESS_FIELDS)
    write_csv(destination / "events.csv", result.events, EVENT_FIELDS)
    write_csv(destination / "warnings.csv", result.warnings,
              ["step", "stage", "pid", "warning", "demand"])
    (destination / "trace.txt").write_text(
        "Frames are sampled before completion cleanup. * = dirty, r = reference bit.\n"
        + "\n".join(trace_lines(result)) + "\n", encoding="utf-8")


def print_summary(result):
    s = result.summary
    rate = f"{s['fault_rate']:.2%}" if s["fault_rate"] is not None else "N/A"
    print(f"{s['policy'].upper():5} frames={s['frames']} references={s['references']} "
          f"hits={s['hits']} faults={s['faults']} fault_rate={rate} "
          f"eviction_writes={s['eviction_writebacks']} completion_flushes={s['completion_flushes']}")
