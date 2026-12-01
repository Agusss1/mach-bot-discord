"""Desafíos de verificación simples (sin imágenes) con expiración."""

from __future__ import annotations

import random
import time


class CaptchaStore:
    def __init__(self, ttl: float = 300, max_attempts: int = 3) -> None:
        self.ttl, self.max_attempts = ttl, max_attempts
        self._pending: dict[tuple[int, int], tuple[int, float, int]] = {}

    def new(self, guild_id: int, user_id: int, rng: random.Random | None = None) -> str:
        r = rng or random.SystemRandom()
        a, b = r.randint(2, 19), r.randint(2, 9)
        op = r.choice(["+", "×"])
        answer = a + b if op == "+" else a * b
        self._pending[(guild_id, user_id)] = (answer, time.monotonic() + self.ttl, 0)
        return f"¿Cuánto es {a} {op} {b}?"

    def check(self, guild_id: int, user_id: int, value: str) -> str:
        """'ok' | 'wrong' | 'expired' | 'locked'"""
        key = (guild_id, user_id)
        item = self._pending.get(key)
        if item is None or item[1] < time.monotonic():
            self._pending.pop(key, None)
            return "expired"
        answer, exp, attempts = item
        try:
            ok = int(value.strip()) == answer
        except ValueError:
            ok = False
        if ok:
            del self._pending[key]
            return "ok"
        attempts += 1
        if attempts >= self.max_attempts:
            del self._pending[key]
            return "locked"
        self._pending[key] = (answer, exp, attempts)
        return "wrong"
