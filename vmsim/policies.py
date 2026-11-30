"""Replacement policies. They only choose victims; the engine updates the page table and dirty pages."""
from collections import OrderedDict


class OrderedPolicy:
    """FIFO and LRU. Frames are kept oldest first; LRU moves a frame to the end on a hit."""

    def __init__(self, frame_count, lru=False):
        self.order = OrderedDict()
        self.lru = lru

    def hit(self, index, frames):
        if self.lru:
            self.order.move_to_end(index)

    def insert(self, index, frames):
        self.order[index] = None

    def remove(self, index):
        del self.order[index]

    def victim(self, frames):
        return next(iter(self.order))

    def state(self):
        return {"order_oldest_first": list(self.order)}


class Clock:
    """Second chance: the hand skips (and clears) frames whose reference bit is set."""

    def __init__(self, frame_count):
        self.hand = 0
        self.frame_count = frame_count

    def hit(self, index, frames):
        frames[index].referenced = True

    def insert(self, index, frames):
        frames[index].referenced = True
        self.hand = (index + 1) % self.frame_count

    def remove(self, index):
        # Nothing to do: the engine empties the frame, and the hand stays where it is.
        pass

    def victim(self, frames):
        # Only called when memory is full, so this loop always stops.
        while frames[self.hand].referenced:
            frames[self.hand].referenced = False
            self.hand = (self.hand + 1) % self.frame_count
        return self.hand

    def state(self):
        return {"hand": self.hand}


def make_policy(name, frame_count):
    if name == "fifo":
        return OrderedPolicy(frame_count)
    if name == "lru":
        return OrderedPolicy(frame_count, lru=True)
    if name == "clock":
        return Clock(frame_count)
    raise ValueError("policy must be fifo, lru, or clock")
