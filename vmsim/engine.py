"""Sequential, deterministic global-replacement simulation."""
from collections import Counter
from dataclasses import asdict, dataclass
from .model import Frame, Counters, Reference
from .policies import make_policy
from .analysis import WorkingSets, WINDOW, FAULT_THRESHOLD


@dataclass
class RunResult:
    summary: dict
    processes: list
    events: list
    warnings: list


def simulate(references, frame_count, policy_name, window=WINDOW, threshold=FAULT_THRESHOLD):
    if type(frame_count) is not int or frame_count <= 0:
        raise ValueError("frame count must be a positive integer")
    refs = list(references)
    if any(not isinstance(r, Reference) for r in refs):
        raise ValueError("trace must contain validated Reference objects")
    policy = make_policy(policy_name, frame_count)
    frames = [None] * frame_count
    page_table = {}  # (PID, virtual page) -> physical frame index
    counts = {pid: Counters() for pid in sorted({r.pid for r in refs})}
    last = {r.pid: i for i, r in enumerate(refs, 1)}
    analysis = WorkingSets(frame_count, window, threshold)
    events, occupancies = [], []

    def check_invariants():
        occupied = {f.key: i for i, f in enumerate(frames) if f is not None}
        assert occupied == page_table
        assert len(occupied) == sum(f is not None for f in frames)
        assert len(occupied) <= frame_count
        for c in counts.values():
            assert c.hits + c.faults == c.references
            assert c.page_ins == c.faults

    for step, ref in enumerate(refs, 1):
        c = counts[ref.pid]
        c.references += 1
        fault = ref.key not in page_table
        victim, writeback = None, 0
        if not fault:
            c.hits += 1
            index = page_table[ref.key]
            frames[index].referenced = True
            frames[index].dirty |= ref.op == "W"
            policy.hit(index, frames)
        else:
            c.faults += 1
            c.page_ins += 1
            index = next((i for i, f in enumerate(frames) if f is None), None)
            if index is None:
                index = policy.victim(frames)
                old = frames[index]
                victim = {"pid": old.pid, "page": old.page, "dirty": old.dirty}
                if old.dirty:
                    counts[old.pid].eviction_writebacks += 1
                    writeback = 1
                del page_table[old.key]
                policy.remove(index)
            frames[index] = Frame(ref.pid, ref.page, ref.op == "W")
            page_table[ref.key] = index
            policy.insert(index, frames)

        analysis.record(ref, fault)
        demand = analysis.evaluate(step, "reference")
        occupancy = Counter(f.pid for f in frames if f is not None)
        used = sum(occupancy.values())
        occupancies.append(used)
        event = {"step": step, "pid": ref.pid, "page": ref.page, "op": ref.op,
                 "result": "FAULT" if fault else "HIT", "frame": index,
                 "victim": victim, "eviction_writebacks": writeback,
                 "frames": [asdict(f) if f else None for f in frames],
                 "policy_state": policy.state(), "occupied_frames": used,
                 "utilization": used / frame_count, "demand_pre": demand,
                 "system_warning_pre": any(analysis.warnings.values()),
                 "processes_pre": analysis.snapshot(occupancy)}
        check_invariants()

        freed, flushes = [], 0
        if last[ref.pid] == step:
            for i, f in enumerate(frames):
                if f is not None and f.pid == ref.pid:
                    if f.dirty:
                        c.completion_flushes += 1
                        flushes += 1
                    del page_table[f.key]
                    policy.remove(i)
                    frames[i] = None
                    freed.append(i)
            analysis.finish(ref.pid)
        demand_post = analysis.evaluate(step, "cleanup")
        post_occupancy = Counter(f.pid for f in frames if f is not None)
        event.update({"completed_pid": ref.pid if last[ref.pid] == step else None,
                      "freed_frames": freed, "completion_flushes": flushes,
                      "demand_post": demand_post,
                      "system_warning_post": any(analysis.warnings.values()),
                      "processes_post": analysis.snapshot(post_occupancy),
                      "occupied_frames_post": sum(post_occupancy.values())})
        check_invariants()
        events.append(event)

    total = Counters(**{field: sum(getattr(c, field) for c in counts.values())
                        for field in Counters.__dataclass_fields__})
    summary = {"policy": policy_name, "frames": frame_count, **total.report(),
               "window": window, "fault_threshold": threshold,
               "mean_utilization": sum(occupancies) / (len(refs) * frame_count) if refs else None,
               "peak_utilization": max(occupancies) / frame_count if refs else None,
               "warning_reference_steps": sum(e["system_warning_pre"] for e in events),
               "warning_on_transitions": sum(t["warning"] for t in analysis.transitions),
               "final_occupied_frames": sum(f is not None for f in frames)}
    assert summary["final_occupied_frames"] == 0
    return RunResult(summary, [{"pid": p, **c.report()} for p, c in counts.items()],
                     events, analysis.transitions)
