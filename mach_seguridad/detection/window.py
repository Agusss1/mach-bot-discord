"""Contador de eventos en ventana deslizante (en memoria, por clave)."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Any, Hashable


class WindowCounter:
    def __init__(self) -> None:
        self._events: dict[Hashable, deque[tuple[float, Any]]] = defaultdict(deque)

    def hit(self, key: Hashable, window: float, payload: Any = None, now: float | None = None) -> list[Any]:
        """Registra un evento y devuelve los payloads dentro de la ventana (incluido este)."""
        now = time.monotonic() if now is None else now
        q = self._events[key]
        q.append((now, payload))
        while q and q[0][0] <= now - window:
            q.popleft()
        return [p for _, p in q]

    def count(self, key: Hashable, window: float, now: float | None = None) -> int:
        now = time.monotonic() if now is None else now
        q = self._events.get(key)
        if not q:
            return 0
        while q and q[0][0] <= now - window:
            q.popleft()
        return len(q)

    def reset(self, key: Hashable) -> None:
        self._events.pop(key, None)

    def prune(self, max_age: float, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        for k in [k for k, q in self._events.items() if not q or q[-1][0] <= now - max_age]:
            del self._events[k]
