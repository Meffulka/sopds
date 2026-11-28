"""4.1: per-chat sliding window."""
from telebot.throttle import Throttle


def test_throttle_window():
    now = [0.0]
    t = Throttle(2, window=60, clock=lambda: now[0])
    assert t.allow(1) and t.allow(1) and not t.allow(1)
    assert t.allow(2)
    now[0] = 61
    assert t.allow(1)
