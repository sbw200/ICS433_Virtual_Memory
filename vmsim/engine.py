"""Runs a trace through one replacement policy with global, demand-paged memory."""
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
    frames = [None] * frame_count   # physical memory: a Frame or None (free)
    page_table = {}                 # (PID, page) -> frame index
    counts = {pid: Counters() for pid in sorted({r.pid for r in refs})}
    last_step = {r.pid: step for step, r in enumerate(refs, 1)}  # when each PID finishes
    analysis = WorkingSets(frame_count, window, threshold)
    events, used_per_step = [], []

    def check_invariants():
        occupied = {f.key: i for i, f in enumerate(frames) if f is not None}
        assert occupied == page_table
        assert len(occupied) == sum(f is not None for f in frames)  # no page loaded twice
        assert len(occupied) <= frame_count
        for c in counts.values():
            assert c.hits + c.faults == c.references
            assert c.page_ins == c.faults

    def handle_hit(ref, c):
        c.hits += 1
        index = page_table[ref.key]
        frames[index].referenced = True
        if ref.op == "W":
            frames[index].dirty = True
        policy.hit(index, frames)
        return index

    def handle_fault(ref, c):
        """Load the page into the lowest free frame, or evict a victim if memory is full."""
        c.faults += 1
        c.page_ins += 1
        victim, writeback = None, 0
        if None in frames:
            index = frames.index(None)
        else:
            index = policy.victim(frames)
            old = frames[index]
            victim = {"pid": old.pid, "page": old.page, "dirty": old.dirty}
            if old.dirty:
                counts[old.pid].eviction_writebacks += 1  # charged to the page owner
                writeback = 1
            del page_table[old.key]
            policy.remove(index)
        frames[index] = Frame(ref.pid, ref.page, dirty=ref.op == "W")
        page_table[ref.key] = index
        policy.insert(index, frames)
        return index, victim, writeback

    def release(pid, c):
        """Free every frame of a finished process. Dirty pages are flushed."""
        freed, flushes = [], 0
        for i, f in enumerate(frames):
            if f is not None and f.pid == pid:
                if f.dirty:
                    c.completion_flushes += 1
                    flushes += 1
                del page_table[f.key]
                policy.remove(i)
                frames[i] = None
                freed.append(i)
        analysis.finish(pid)
        return freed, flushes

    for step, ref in enumerate(refs, 1):
        c = counts[ref.pid]
        c.references += 1

        # 1. Hit or fault.
        fault = ref.key not in page_table
        if fault:
            index, victim, writeback = handle_fault(ref, c)
        else:
            index, victim, writeback = handle_hit(ref, c), None, 0

        # 2. Update working sets and warnings, then record the state before cleanup.
        analysis.record(ref, fault)
        demand = analysis.evaluate(step, "reference")
        occupancy = Counter(f.pid for f in frames if f is not None)
        used = sum(occupancy.values())
        used_per_step.append(used)
        event = {"step": step, "pid": ref.pid, "page": ref.page, "op": ref.op,
                 "result": "FAULT" if fault else "HIT", "frame": index,
                 "victim": victim, "eviction_writebacks": writeback,
                 "frames": [asdict(f) if f else None for f in frames],
                 "policy_state": policy.state(), "occupied_frames": used,
                 "utilization": used / frame_count, "demand_pre": demand,
                 "system_warning_pre": any(analysis.warnings.values()),
                 "processes_pre": analysis.snapshot(occupancy)}
        check_invariants()

        # 3. If this was the process's last reference, free its frames.
        finished = last_step[ref.pid] == step
        freed, flushes = release(ref.pid, c) if finished else ([], 0)
        demand_after = analysis.evaluate(step, "cleanup")
        occupancy_after = Counter(f.pid for f in frames if f is not None)
        event.update({"completed_pid": ref.pid if finished else None,
                      "freed_frames": freed, "completion_flushes": flushes,
                      "demand_post": demand_after,
                      "system_warning_post": any(analysis.warnings.values()),
                      "processes_post": analysis.snapshot(occupancy_after),
                      "occupied_frames_post": sum(occupancy_after.values())})
        check_invariants()
        events.append(event)

    # Totals are sums over processes, so the system fault rate is total faults / total references.
    every = counts.values()
    total = Counters(references=sum(c.references for c in every),
                     hits=sum(c.hits for c in every),
                     faults=sum(c.faults for c in every),
                     page_ins=sum(c.page_ins for c in every),
                     eviction_writebacks=sum(c.eviction_writebacks for c in every),
                     completion_flushes=sum(c.completion_flushes for c in every))

    summary = {"policy": policy_name, "frames": frame_count, **total.report(),
               "window": window, "fault_threshold": threshold,
               "mean_utilization": sum(used_per_step) / (len(refs) * frame_count) if refs else None,
               "peak_utilization": max(used_per_step) / frame_count if refs else None,
               "warning_reference_steps": sum(e["system_warning_pre"] for e in events),
               "warning_on_transitions": sum(t["warning"] for t in analysis.transitions),
               "final_occupied_frames": sum(f is not None for f in frames)}
    assert summary["final_occupied_frames"] == 0
    processes = [{"pid": pid, **c.report()} for pid, c in counts.items()]
    return RunResult(summary, processes, events, analysis.transitions)
