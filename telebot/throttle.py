"""Per-chat sliding-window limit for file deliveries (single bot replica, in memory)."""
import time
from collections import defaultdict, deque


class Throttle:
    def __init__(self, limit: int, window: float = 60.0, clock=time.monotonic):
        self.limit = limit
        self.window = window
        self._clock = clock
        self._hits = defaultdict(deque)

    def allow(self, chat_id: int) -> bool:
        """Record a hit and return True, or return False when the chat is over the limit."""
        if self.limit <= 0:
            return True
        now = self._clock()
        hits = self._hits[chat_id]
        while hits and now - hits[0] >= self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            return False
        hits.append(now)
        return True
