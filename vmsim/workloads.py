"""Repeatable cyclic and skewed (hot/cold) localities, with seeded read/write choices."""
import random
from .model import Reference


def cyclic_workload(counts, pages, seed=11, write_probability=0.30):
    if not counts or len(counts) != len(pages):
        raise ValueError("counts and pages must have the same nonzero length")
    if any(type(n) is not int or n <= 0 for n in [*counts, *pages]):
        raise ValueError("reference counts and page counts must be positive integers")
    if not 0 <= write_probability <= 1:
        raise ValueError("write probability must be between 0 and 1")
    rng = random.Random(seed)
    refs = []
    # One reference per unfinished PID in ascending order.
    for turn in range(max(counts)):
        for pid, (count, page_count) in enumerate(zip(counts, pages), 1):
            if turn < count:
                refs.append(Reference(pid, turn % page_count,
                                      "W" if rng.random() < write_probability else "R"))
    return refs


def skewed_workload(counts, hot_pages, cold_pages, hot_probability=0.80, seed=11,
                    write_probability=0.30):
    """Non-cyclic locality: each PID mostly reuses a small hot set.

    With probability ``hot_probability`` a reference picks a random page from the
    PID's hot set (pages 0..hot-1); otherwise it picks a random cold page
    (pages hot..hot+cold-1). Interleaving is the same ascending-PID round robin.
    """
    if not counts or not len(counts) == len(hot_pages) == len(cold_pages):
        raise ValueError("counts, hot pages and cold pages must have the same nonzero length")
    if any(type(n) is not int or n <= 0 for n in [*counts, *hot_pages]):
        raise ValueError("reference counts and hot page counts must be positive integers")
    if any(type(n) is not int or n < 0 for n in cold_pages):
        raise ValueError("cold page counts must be nonnegative integers")
    for name, p in (("hot probability", hot_probability), ("write probability", write_probability)):
        if not 0 <= p <= 1:
            raise ValueError(f"{name} must be between 0 and 1")
    rng = random.Random(seed)
    refs = []
    for turn in range(max(counts)):
        for pid, (count, hot, cold) in enumerate(zip(counts, hot_pages, cold_pages), 1):
            if turn < count:
                if cold == 0 or rng.random() < hot_probability:
                    page = rng.randrange(hot)
                else:
                    page = hot + rng.randrange(cold)
                refs.append(Reference(pid, page, "W" if rng.random() < write_probability else "R"))
    return refs


def phase_change():
    return [Reference(1, i % pages) for pages, length in [(2, 80), (8, 160), (2, 80)]
            for i in range(length)]


def anomaly():
    return [Reference(1, p) for p in [1, 2, 3, 4, 1, 2, 5, 1, 2, 3, 4, 5]]


def preset(name, seed=11, write_probability=0.30):
    if name == "phase":
        return phase_change(), {"phases": [[2, 80], [8, 160], [2, 80]], "write_probability": 0}
    if name == "anomaly":
        return anomaly(), {"write_probability": 0}
    if name == "skewed":
        counts, hot, cold, hot_probability = [150, 150, 150], [3, 3, 3], [9, 9, 9], 0.80
        return skewed_workload(counts, hot, cold, hot_probability, seed, write_probability), {
            "counts": counts, "hot_pages": hot, "cold_pages": cold,
            "hot_probability": hot_probability, "seed": seed,
            "write_probability": write_probability, "interleaving": "ascending-PID round robin"}
    settings = {"locality": ([120, 120], [2, 2]),
                "pressure": ([120, 120, 120], [6, 6, 6])}
    if name not in settings:
        raise ValueError("unknown workload")
    counts, pages = settings[name]
    return cyclic_workload(counts, pages, seed, write_probability), {
        "counts": counts, "pages": pages, "seed": seed,
        "write_probability": write_probability, "interleaving": "ascending-PID round robin"}
