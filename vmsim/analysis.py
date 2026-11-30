"""Per-process working sets over a sliding window, and a simple pressure (thrashing) warning."""
from collections import deque

# Defaults from the approved proposal. Both can be overridden per run.
WINDOW = 20
FAULT_THRESHOLD = 0.50


def check_settings(window, threshold):
    if type(window) is not int or window <= 0:
        raise ValueError("window must be a positive integer")
    is_number = isinstance(threshold, (int, float)) and not isinstance(threshold, bool)
    if not is_number or not 0 < threshold <= 1:
        raise ValueError("fault threshold must be greater than 0 and at most 1")


class WorkingSets:
    def __init__(self, frame_count, window=WINDOW, threshold=FAULT_THRESHOLD):
        check_settings(window, threshold)
        self.frame_count = frame_count
        self.window = window
        self.threshold = threshold
        self.pages = {}
        self.faults = {}
        self.active = set()
        self.warnings = {}
        self.transitions = []

    def record(self, ref, fault):
        if ref.pid not in self.pages:
            self.pages[ref.pid] = deque(maxlen=self.window)
            self.faults[ref.pid] = deque(maxlen=self.window)
            self.warnings[ref.pid] = False
        self.active.add(ref.pid)
        self.pages[ref.pid].append(ref.page)
        self.faults[ref.pid].append(int(fault))

    def evaluate(self, step, stage):
        """Turn each PID's warning on or off. Returns total demand D."""
        # D = sum of the working-set sizes of all running processes.
        demand = sum(len(set(self.pages[p])) for p in self.active)
        for pid in sorted(self.warnings):
            faults = self.faults[pid]
            window_full = len(faults) == self.window
            on = (pid in self.active and window_full
                  and demand > self.frame_count
                  and sum(faults) / len(faults) >= self.threshold)
            if on != self.warnings[pid]:
                self.transitions.append({"step": step, "stage": stage, "pid": pid,
                                         "warning": on, "demand": demand})
                self.warnings[pid] = on
        return demand

    def finish(self, pid):
        self.active.remove(pid)

    def snapshot(self, occupancy):
        return {pid: {"working_set": len(set(self.pages[pid])),
                      "window_references": len(self.pages[pid]),
                      "window_fault_rate": sum(self.faults[pid]) / len(self.faults[pid]),
                      "resident_frames": occupancy.get(pid, 0),
                      "warning": self.warnings[pid]}
                for pid in sorted(self.active)}
