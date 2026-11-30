"""Shared structures used by all replacement policies."""
from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class Reference:
    pid: int
    page: int
    op: str = "R"

    def __post_init__(self):
        if type(self.pid) is not int or self.pid <= 0:
            raise ValueError("PID must be a positive integer")
        if type(self.page) is not int or self.page < 0:
            raise ValueError("page must be a nonnegative integer")
        if self.op not in ("R", "W"):
            raise ValueError("operation must be uppercase R or W")

    @property
    def key(self):
        return (self.pid, self.page)


@dataclass
class Frame:
    pid: int
    page: int
    dirty: bool = False
    referenced: bool = True

    @property
    def key(self):
        return (self.pid, self.page)


@dataclass
class Counters:
    references: int = 0
    hits: int = 0
    faults: int = 0
    page_ins: int = 0
    eviction_writebacks: int = 0
    completion_flushes: int = 0

    def report(self):
        result = asdict(self)
        result["hit_rate"] = self.hits / self.references if self.references else None
        result["fault_rate"] = self.faults / self.references if self.references else None
        return result
