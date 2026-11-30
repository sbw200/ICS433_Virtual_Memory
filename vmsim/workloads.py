"""Repeatable workloads. Processes take turns in ascending PID order (round robin)."""
import random
from .model import Reference

INTERLEAVING = "ascending-PID round robin"


def check_probability(name, p):
    if not 0 <= p <= 1:
        raise ValueError(f"{name} must be between 0 and 1")


def round_robin(counts, next_page, seed, write_probability):
    """Give each unfinished PID one reference per turn. next_page(rng, pid, turn) picks the page."""
    rng = random.Random(seed)
    refs = []
    for turn in range(max(counts)):
        for pid, count in enumerate(counts, 1):
            if turn < count:
                page = next_page(rng, pid, turn)
                op = "W" if rng.random() < write_probability else "R"
                refs.append(Reference(pid, page, op))
    return refs


def cyclic_workload(counts, pages, seed=11, write_probability=0.30):
    """Each PID loops over its pages: 0, 1, ..., pages-1, 0, 1, ..."""
    if not counts or len(counts) != len(pages):
        raise ValueError("counts and pages must have the same nonzero length")
    if any(type(n) is not int or n <= 0 for n in list(counts) + list(pages)):
        raise ValueError("reference counts and page counts must be positive integers")
    check_probability("write probability", write_probability)

    def next_page(rng, pid, turn):
        return turn % pages[pid - 1]

    return round_robin(counts, next_page, seed, write_probability)


def skewed_workload(counts, hot_pages, cold_pages, hot_probability=0.80, seed=11,
                    write_probability=0.30):
    """Each PID mostly reuses a small hot set (pages 0 to hot-1).

    With probability hot_probability the page is a random hot page, otherwise a
    random cold page (pages hot to hot+cold-1).
    """
    if not counts or not len(counts) == len(hot_pages) == len(cold_pages):
        raise ValueError("counts, hot pages and cold pages must have the same nonzero length")
    if any(type(n) is not int or n <= 0 for n in list(counts) + list(hot_pages)):
        raise ValueError("reference counts and hot page counts must be positive integers")
    if any(type(n) is not int or n < 0 for n in cold_pages):
        raise ValueError("cold page counts must be nonnegative integers")
    check_probability("hot probability", hot_probability)
    check_probability("write probability", write_probability)

    def next_page(rng, pid, turn):
        hot, cold = hot_pages[pid - 1], cold_pages[pid - 1]
        if cold == 0 or rng.random() < hot_probability:
            return rng.randrange(hot)
        return hot + rng.randrange(cold)

    return round_robin(counts, next_page, seed, write_probability)


def phase_change():
    """One process: 2 pages, then 8 pages, then back to 2 pages."""
    return [Reference(1, i % pages) for pages, length in [(2, 80), (8, 160), (2, 80)]
            for i in range(length)]


def anomaly():
    """The classic reference string that shows Belady's anomaly under FIFO."""
    return [Reference(1, p) for p in [1, 2, 3, 4, 1, 2, 5, 1, 2, 3, 4, 5]]


def cyclic(counts, pages, seed, write_probability):
    """Cyclic trace plus the settings saved next to it."""
    refs = cyclic_workload(counts, pages, seed, write_probability)
    return refs, {"counts": counts, "pages": pages, "seed": seed,
                  "write_probability": write_probability, "interleaving": INTERLEAVING}


def skewed(counts, hot, cold, hot_probability, seed, write_probability):
    """Skewed trace plus the settings saved next to it."""
    refs = skewed_workload(counts, hot, cold, hot_probability, seed, write_probability)
    return refs, {"counts": counts, "hot_pages": hot, "cold_pages": cold,
                  "hot_probability": hot_probability, "seed": seed,
                  "write_probability": write_probability, "interleaving": INTERLEAVING}


def preset(name, seed=11, write_probability=0.30):
    """Built-in workloads used in the report."""
    if name == "locality":
        return cyclic([120, 120], [2, 2], seed, write_probability)
    if name == "pressure":
        return cyclic([120, 120, 120], [6, 6, 6], seed, write_probability)
    if name == "skewed":
        return skewed([150, 150, 150], [3, 3, 3], [9, 9, 9], 0.80, seed, write_probability)
    if name == "phase":
        return phase_change(), {"phases": [[2, 80], [8, 160], [2, 80]], "write_probability": 0}
    if name == "anomaly":
        return anomaly(), {"write_probability": 0}
    raise ValueError("unknown workload")
