"""Victim selection only; the engine owns mapping and dirty-page accounting."""
from collections import OrderedDict


class OrderedPolicy:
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
    def __init__(self, frame_count):
        self.hand = 0
        self.frame_count = frame_count

    def hit(self, index, frames):
        frames[index].referenced = True

    def insert(self, index, frames):
        frames[index].referenced = True
        self.hand = (index + 1) % self.frame_count

    def remove(self, index):
        # The engine clears the frame. Completion must not reset the hand.
        pass

    def victim(self, frames):
        # Called only when full. At most F clears then one victim selection.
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
