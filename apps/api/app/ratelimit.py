"""Requests per second, per API key.

A sliding one-second window kept in memory, so it holds for one API process.
A real deployment would keep the counters in a shared store or at the gateway.
Rejected requests do not count.

A secret key drives the console, which loads several things at once, so it
gets more room. A restricted key, the kind an agent holds, gets less: a loop
in an agent should hit a wall, not the database. TRILHO_RATE_LIMIT sets one
limit for every key; 0 turns the limit off.
"""

from __future__ import annotations

import math
import os
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass

WINDOW_SECONDS = 1.0
LIMITS = {"secret": 100, "restricted": 25}

_lock = threading.Lock()
_hits: dict[str, deque[float]] = defaultdict(deque)


@dataclass(frozen=True)
class Decision:
    allowed: bool
    limit: int
    remaining: int
    retry_after: int  # seconds, for the Retry-After header


def limit(kind: str) -> int:
    override = os.environ.get("TRILHO_RATE_LIMIT")
    return int(override) if override is not None else LIMITS[kind]


def hit(key_id: str, kind: str, now: float | None = None) -> Decision:
    cap = limit(kind)
    if cap <= 0:
        return Decision(True, 0, 0, 0)
    now = time.monotonic() if now is None else now
    with _lock:
        window = _hits[key_id]
        while window and window[0] <= now - WINDOW_SECONDS:
            window.popleft()
        if len(window) >= cap:
            wait = window[0] + WINDOW_SECONDS - now
            return Decision(False, cap, 0, max(1, math.ceil(wait)))
        window.append(now)
        return Decision(True, cap, cap - len(window), 0)


def reset() -> None:
    with _lock:
        _hits.clear()
