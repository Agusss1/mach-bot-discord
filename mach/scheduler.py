"""Planificador: revisa periódicamente qué partidas tienen una actualización
vencida y la procesa según la autonomía de cada servidor.

No depende de Discord: avisa a través de un ``TickNotifier``.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from datetime import datetime
from typing import Protocol

from mach.core.enums import AutonomyMode, TickTrigger
from mach.core.simtime import utcnow
from mach.engine.tick import TickEngine, TickOutcome, TickStatus
from mach.services.audit import Actor

log = logging.getLogger(__name__)


class TickNotifier(Protocol):
    async def tick_completed(self, outcome: TickOutcome) -> None: ...
    async def tick_awaiting_approval(self, guild_id: int, tick_number: int) -> None: ...
    async def tick_failed(self, outcome: TickOutcome) -> None: ...


class NullNotifier:
    async def tick_completed(self, outcome: TickOutcome) -> None:
        pass

    async def tick_awaiting_approval(self, guild_id: int, tick_number: int) -> None:
        pass

    async def tick_failed(self, outcome: TickOutcome) -> None:
        pass


class TickScheduler:
    def __init__(self, engine: TickEngine, notifier: TickNotifier | None = None, interval_seconds: int = 30):
        self.engine = engine
        self.notifier: TickNotifier = notifier or NullNotifier()
        self.interval_seconds = interval_seconds
        self._task: asyncio.Task | None = None
        # Evita que dos tareas del mismo proceso procesen a la vez la misma partida.
        self._locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)

    def lock_for(self, guild_id: int) -> asyncio.Lock:
        return self._locks[guild_id]

    async def run_once(self, now: datetime | None = None) -> list[TickOutcome]:
        now = now or utcnow()
        outcomes: list[TickOutcome] = []
        for guild_id, tick_number, mode, awaiting in await self.engine.due_clocks(now):
            try:
                if mode is AutonomyMode.AUTOMATIC:
                    async with self.lock_for(guild_id):
                        outcome = await self.engine.run_tick(
                            guild_id, TickTrigger.SCHEDULER, Actor.scheduler(),
                            expected_tick=tick_number, now=now,
                        )
                    outcomes.append(outcome)
                    if outcome.status is TickStatus.COMPLETED:
                        await self.notifier.tick_completed(outcome)
                    elif outcome.status is TickStatus.FAILED:
                        await self.notifier.tick_failed(outcome)
                elif mode in (AutonomyMode.REQUIRES_APPROVAL, AutonomyMode.EVALUATION_ONLY):
                    if awaiting != tick_number + 1 and await self.engine.request_approval(guild_id, tick_number):
                        await self.notifier.tick_awaiting_approval(guild_id, tick_number + 1)
                # DISABLED: el tiempo solo avanza manualmente.
            except Exception:
                log.exception("Error del planificador en guild %s", guild_id)
        return outcomes

    async def _loop(self) -> None:
        while True:
            try:
                await self.run_once()
            except Exception:
                log.exception("Error en el ciclo del planificador")
            await asyncio.sleep(self.interval_seconds)

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop(), name="mach-tick-scheduler")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
