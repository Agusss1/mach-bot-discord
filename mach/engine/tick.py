"""Motor de ciclos (ticks) de simulación. No depende de Discord.

Cada ciclo:
  1. Bloquea lógicamente el reloj de la partida (bloqueo optimista por versión).
  2. Ejecuta, en orden, los sistemas registrados (reformas, movimientos, economía…)
     sobre la ventana de tiempo simulado [sim_from, sim_to).
  3. Avanza la fecha, registra el TickRun y la auditoría.

Todo ocurre en UNA transacción: o el ciclo se aplica completo o no se aplica.
Idempotencia: ``expected_tick`` + restricción única (guild_id, tick_number) +
versión del reloj impiden ejecutar dos veces el mismo ciclo.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from mach.core import simtime
from mach.core.enums import AutonomyDomain, AutonomyMode, SimulationStatus, TickRunStatus, TickTrigger
from mach.core.errors import ValidationError
from mach.core.simtime import utcnow
from mach.db import Database
from mach.models import GameClock, GameEvent, TickRun
from mach.services import audit, autonomy
from mach.services.audit import Actor

log = logging.getLogger(__name__)


class TickStatus(StrEnum):
    COMPLETED = "completed"
    DUPLICATE = "duplicate"  # otro proceso/tarea ya ejecutó este ciclo
    NOT_DUE = "not_due"
    INVALID_STATE = "invalid_state"
    FAILED = "failed"


@dataclass
class EmittedEvent:
    kind: str
    title: str
    sim_date: date
    payload: dict[str, Any]


@dataclass
class TickContext:
    """Lo que recibe cada sistema durante un ciclo."""

    session: AsyncSession
    guild_id: int
    tick_number: int
    sim_from: date
    sim_to: date
    trigger: TickTrigger
    now: datetime
    autonomy: dict[AutonomyDomain, AutonomyMode]
    summary: dict[str, Any] = field(default_factory=dict)
    events: list[EmittedEvent] = field(default_factory=list)
    _seq: int = 0

    @property
    def days(self) -> int:
        return (self.sim_to - self.sim_from).days

    async def emit_event(
        self,
        kind: str,
        title: str,
        payload: dict[str, Any] | None = None,
        sim_date: date | None = None,
        dedupe_key: str | None = None,
    ) -> None:
        """Registra un acontecimiento de la partida (deduplicado por servidor)."""
        self._seq += 1
        key = dedupe_key or f"tick:{self.tick_number}:{kind}:{self._seq}"
        when = sim_date or self.sim_to
        exists = await self.session.scalar(
            select(GameEvent.id).where(GameEvent.guild_id == self.guild_id, GameEvent.dedupe_key == key)
        )
        if exists:
            return
        self.session.add(
            GameEvent(
                guild_id=self.guild_id,
                tick_number=self.tick_number,
                sim_date=when,
                kind=kind,
                title=title,
                payload=payload or {},
                dedupe_key=key,
            )
        )
        self.events.append(EmittedEvent(kind, title, when, payload or {}))


class TickSystem(Protocol):
    """Un sistema de simulación que se ejecuta en cada ciclo.

    Etapas futuras (reformas, movimientos militares, economía, diplomacia…)
    se integran implementando esta interfaz y registrándose en el motor.
    """

    name: str
    order: int

    async def run(self, ctx: TickContext) -> None: ...


@dataclass
class TickOutcome:
    status: TickStatus
    guild_id: int
    tick_number: int | None = None
    trigger: TickTrigger | None = None
    sim_from: date | None = None
    sim_to: date | None = None
    next_tick_at: datetime | None = None
    events: list[EmittedEvent] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)
    skipped_cycles: int = 0
    auto_paused: bool = False
    message: str | None = None


class TickEngine:
    def __init__(
        self,
        db: Database,
        systems: list[TickSystem] | None = None,
        max_catchup: int = 3,
        max_consecutive_failures: int = 3,
    ) -> None:
        self.db = db
        self._systems: list[TickSystem] = []
        self.max_catchup = max_catchup
        self.max_consecutive_failures = max_consecutive_failures
        for s in systems or []:
            self.register(s)

    def register(self, system: TickSystem) -> None:
        if any(s.name == system.name for s in self._systems):
            raise ValueError(f"Sistema duplicado: {system.name}")
        self._systems.append(system)
        self._systems.sort(key=lambda s: s.order)

    @property
    def systems(self) -> list[TickSystem]:
        return list(self._systems)

    # ------------------------------------------------------------------ ticks

    async def run_tick(
        self,
        guild_id: int,
        trigger: TickTrigger,
        actor: Actor,
        *,
        expected_tick: int | None = None,
        days: int | None = None,
        now: datetime | None = None,
    ) -> TickOutcome:
        """Ejecuta un ciclo. ``expected_tick`` es el número de ciclo que el
        llamador vio como último completado; si cambió, no se hace nada."""
        now = now or utcnow()
        try:
            async with self.db.session() as session:
                outcome = await self._run_in_session(
                    session, guild_id, trigger, actor, expected_tick, days, now
                )
            return outcome
        except (StaleDataError, IntegrityError):
            log.info("Ciclo duplicado descartado (guild=%s, expected=%s)", guild_id, expected_tick)
            return TickOutcome(TickStatus.DUPLICATE, guild_id, message="El ciclo ya fue procesado.")
        except ValidationError as exc:
            return TickOutcome(TickStatus.INVALID_STATE, guild_id, message=str(exc))
        except Exception as exc:  # fallo de un sistema: se revierte todo el ciclo
            log.exception("Fallo procesando ciclo de guild %s", guild_id)
            return await self._register_failure(guild_id, trigger, exc)

    async def _run_in_session(
        self,
        session: AsyncSession,
        guild_id: int,
        trigger: TickTrigger,
        actor: Actor,
        expected_tick: int | None,
        days: int | None,
        now: datetime,
    ) -> TickOutcome:
        clock = await session.get(GameClock, guild_id)
        if clock is None:
            return TickOutcome(TickStatus.INVALID_STATE, guild_id, message="Partida no registrada.")
        status = clock.status_enum

        if expected_tick is not None and clock.tick_number != expected_tick:
            return TickOutcome(TickStatus.DUPLICATE, guild_id, message="El ciclo ya fue procesado.")

        if trigger is TickTrigger.MANUAL:
            if status not in (SimulationStatus.ACTIVE, SimulationStatus.PAUSED):
                return TickOutcome(
                    TickStatus.INVALID_STATE, guild_id,
                    message="La partida debe estar iniciada (activa o pausada) para ejecutar un ciclo.",
                )
        else:
            if status is not SimulationStatus.ACTIVE:
                return TickOutcome(TickStatus.INVALID_STATE, guild_id, message="La partida no está activa.")
            if trigger is TickTrigger.SCHEDULER and (clock.next_tick_at is None or clock.next_tick_at > now):
                return TickOutcome(TickStatus.NOT_DUE, guild_id)
            if trigger is TickTrigger.APPROVAL and clock.awaiting_approval_tick != clock.tick_number + 1:
                return TickOutcome(
                    TickStatus.DUPLICATE, guild_id, message="No hay una actualización pendiente de aprobación."
                )

        span = days if days is not None else clock.days_per_tick
        if span is None or span < 1:
            raise ValidationError("Un ciclo debe avanzar al menos un día simulado.")
        if days is not None and days > simtime.MAX_MANUAL_SHIFT_DAYS:
            raise ValidationError("Un ciclo manual no puede superar 10 años simulados.")

        tick_number = clock.tick_number + 1
        sim_from = clock.current_date
        sim_to = sim_from + timedelta(days=span)
        simtime.validate_sim_date(sim_to)

        ctx = TickContext(
            session=session,
            guild_id=guild_id,
            tick_number=tick_number,
            sim_from=sim_from,
            sim_to=sim_to,
            trigger=trigger,
            now=now,
            autonomy=await autonomy.get_all(session, guild_id),
        )
        for system in self._systems:
            await system.run(ctx)

        skipped = 0
        clock.current_date = sim_to
        clock.tick_number = tick_number
        clock.last_tick_at = now
        clock.consecutive_failures = 0
        if trigger in (TickTrigger.SCHEDULER, TickTrigger.APPROVAL):
            clock.next_tick_at, skipped = simtime.next_due_after_tick(
                clock.next_tick_at, clock.tick_interval_minutes, now, self.max_catchup
            )
            clock.awaiting_approval_tick = None

        session.add(
            TickRun(
                guild_id=guild_id,
                tick_number=tick_number,
                trigger=trigger.value,
                status=TickRunStatus.COMPLETED.value,
                sim_from=sim_from,
                sim_to=sim_to,
                actor_id=actor.id,
                started_at=now,
                finished_at=utcnow(),
                summary={
                    **ctx.summary,
                    "events": [e.title for e in ctx.events],
                    "skipped_cycles": skipped,
                },
            )
        )
        await audit.record(
            session, guild_id, actor, "tick.completed",
            {
                "tick": tick_number,
                "trigger": trigger.value,
                "from": sim_from.isoformat(),
                "to": sim_to.isoformat(),
                "events": len(ctx.events),
                "skipped_cycles": skipped,
            },
            sim_date=sim_to,
        )
        if skipped:
            await audit.record(
                session, guild_id, Actor.system(), "tick.realigned",
                {"skipped_cycles": skipped, "reason": "Actualizaciones atrasadas por encima del máximo de recuperación"},
                sim_date=sim_to,
            )
        await session.flush()  # dispara IntegrityError/StaleDataError dentro del try

        return TickOutcome(
            TickStatus.COMPLETED,
            guild_id,
            tick_number=tick_number,
            trigger=trigger,
            sim_from=sim_from,
            sim_to=sim_to,
            next_tick_at=clock.next_tick_at,
            events=ctx.events,
            summary=ctx.summary,
            skipped_cycles=skipped,
        )

    async def _register_failure(self, guild_id: int, trigger: TickTrigger, exc: Exception) -> TickOutcome:
        auto_paused = False
        try:
            async with self.db.session() as session:
                clock = await session.get(GameClock, guild_id)
                if clock is None:
                    return TickOutcome(TickStatus.FAILED, guild_id, message=str(exc))
                clock.consecutive_failures += 1
                await audit.record(
                    session, guild_id, Actor.system(), "tick.failed",
                    {"trigger": trigger.value, "error": f"{type(exc).__name__}: {exc}"[:500],
                     "consecutive_failures": clock.consecutive_failures},
                    sim_date=clock.current_date,
                )
                if (
                    clock.consecutive_failures >= self.max_consecutive_failures
                    and clock.status_enum is SimulationStatus.ACTIVE
                ):
                    clock.status = SimulationStatus.PAUSED.value
                    clock.next_tick_at = None
                    clock.awaiting_approval_tick = None
                    auto_paused = True
                    await audit.record(
                        session, guild_id, Actor.system(), "game.paused",
                        {"reason": f"{clock.consecutive_failures} fallos consecutivos al procesar ciclos"},
                        sim_date=clock.current_date,
                    )
        except Exception:  # pragma: no cover - la base está caída
            log.exception("No se pudo registrar el fallo del ciclo (guild %s)", guild_id)
        return TickOutcome(
            TickStatus.FAILED, guild_id, trigger=trigger, auto_paused=auto_paused,
            message=f"Error interno al procesar el ciclo ({type(exc).__name__}).",
        )

    # ------------------------------------------------------- planificación

    async def due_clocks(self, now: datetime) -> list[tuple[int, int, AutonomyMode, int | None]]:
        """Partidas activas con actualización vencida: (guild, tick, modo, pendiente)."""
        async with self.db.session() as session:
            rows = (
                await session.execute(
                    select(GameClock.guild_id, GameClock.tick_number, GameClock.awaiting_approval_tick).where(
                        GameClock.status == SimulationStatus.ACTIVE.value,
                        GameClock.next_tick_at.is_not(None),
                        GameClock.next_tick_at <= now,
                    )
                )
            ).all()
            result = []
            for guild_id, tick_number, awaiting in rows:
                mode = await autonomy.get_mode(session, guild_id, AutonomyDomain.TIME_UPDATES)
                result.append((guild_id, tick_number, mode, awaiting))
            return result

    async def request_approval(self, guild_id: int, expected_tick: int) -> bool:
        """Marca el próximo ciclo como pendiente de aprobación. True si es nuevo."""
        try:
            async with self.db.session() as session:
                clock = await session.get(GameClock, guild_id)
                if clock is None or clock.tick_number != expected_tick:
                    return False
                if clock.awaiting_approval_tick == expected_tick + 1:
                    return False
                clock.awaiting_approval_tick = expected_tick + 1
                await audit.record(
                    session, guild_id, Actor.scheduler(), "tick.awaiting_approval",
                    {"tick": expected_tick + 1}, sim_date=clock.current_date,
                )
            return True
        except StaleDataError:
            return False
