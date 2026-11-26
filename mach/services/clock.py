"""Reloj de partida: configuración temporal y operaciones administrativas.

El procesamiento de ciclos (ticks) vive en mach.engine.tick. Aquí solo se
modifica la configuración y la fecha, siempre dejando registro de auditoría.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from mach.core import simtime
from mach.core.enums import SimulationStatus
from mach.core.errors import InvalidStateError, NotConfiguredError, ValidationError
from mach.core.simtime import utcnow
from mach.models import GameClock, Guild
from mach.services import audit
from mach.services.audit import Actor


async def get_clock(session: AsyncSession, guild_id: int) -> GameClock:
    clock = await session.get(GameClock, guild_id)
    if clock is None:
        raise NotConfiguredError("Este servidor todavía no tiene una partida registrada.")
    return clock


def _ensure_not_finished(clock: GameClock) -> None:
    if clock.status_enum is SimulationStatus.FINISHED:
        raise InvalidStateError("La partida está finalizada. No se puede modificar su reloj.")


# --- Configuración (asistente de setup y ajustes posteriores) -------------------

async def set_start_date(session: AsyncSession, guild_id: int, value: date, actor: Actor) -> GameClock:
    clock = await get_clock(session, guild_id)
    if clock.status_enum is not SimulationStatus.SETUP:
        raise InvalidStateError(
            "La fecha inicial solo se puede cambiar antes de iniciar la partida. "
            "Para corregir la fecha actual usá `/tiempo fijar-fecha`."
        )
    simtime.validate_sim_date(value)
    old = clock.start_date
    clock.start_date = value
    clock.current_date = value
    await audit.record(
        session, guild_id, actor, "clock.start_date",
        {"old": old.isoformat(), "new": value.isoformat()}, sim_date=value,
    )
    return clock


async def set_days_per_tick(session: AsyncSession, guild_id: int, days: int, actor: Actor) -> GameClock:
    clock = await get_clock(session, guild_id)
    _ensure_not_finished(clock)
    simtime.validate_days_per_tick(days)
    old = clock.days_per_tick
    clock.days_per_tick = days
    await audit.record(
        session, guild_id, actor, "clock.days_per_tick", {"old": old, "new": days},
        sim_date=clock.current_date,
    )
    return clock


async def set_tick_interval(
    session: AsyncSession, guild_id: int, minutes: int, actor: Actor, now: datetime | None = None
) -> GameClock:
    clock = await get_clock(session, guild_id)
    _ensure_not_finished(clock)
    simtime.validate_tick_interval(minutes)
    old = clock.tick_interval_minutes
    clock.tick_interval_minutes = minutes
    # Si la partida está corriendo, la nueva frecuencia se aplica desde ahora.
    if clock.status_enum is SimulationStatus.ACTIVE:
        clock.next_tick_at = (now or utcnow()) + timedelta(minutes=minutes)
    await audit.record(
        session, guild_id, actor, "clock.tick_interval", {"old": old, "new": minutes},
        sim_date=clock.current_date,
    )
    return clock


async def set_timezone(session: AsyncSession, guild_id: int, tz_name: str, actor: Actor) -> GameClock:
    clock = await get_clock(session, guild_id)
    _ensure_not_finished(clock)
    simtime.validate_timezone(tz_name)
    old = clock.timezone
    clock.timezone = tz_name
    await audit.record(
        session, guild_id, actor, "clock.timezone", {"old": old, "new": tz_name},
        sim_date=clock.current_date,
    )
    return clock


# --- Ciclo de vida ------------------------------------------------------------

async def start_game(
    session: AsyncSession, guild_id: int, actor: Actor, now: datetime | None = None, paused: bool = False
) -> GameClock:
    clock = await get_clock(session, guild_id)
    if clock.status_enum is not SimulationStatus.SETUP:
        raise InvalidStateError("La partida ya fue iniciada.")
    now = now or utcnow()
    guild = await session.get(Guild, guild_id)
    assert guild is not None
    guild.setup_completed = True
    guild.setup_completed_at = now
    clock.current_date = clock.start_date
    if paused:
        clock.status = SimulationStatus.PAUSED.value
        clock.next_tick_at = None
    else:
        clock.status = SimulationStatus.ACTIVE.value
        clock.next_tick_at = now + timedelta(minutes=clock.tick_interval_minutes)
    await audit.record(
        session, guild_id, actor, "game.started",
        {
            "start_date": clock.start_date.isoformat(),
            "days_per_tick": clock.days_per_tick,
            "tick_interval_minutes": clock.tick_interval_minutes,
            "timezone": clock.timezone,
            "status": clock.status,
        },
        sim_date=clock.current_date,
    )
    return clock


async def pause(session: AsyncSession, guild_id: int, actor: Actor, reason: str | None = None) -> GameClock:
    clock = await get_clock(session, guild_id)
    if clock.status_enum is not SimulationStatus.ACTIVE:
        raise InvalidStateError("Solo se puede pausar una partida activa.")
    clock.status = SimulationStatus.PAUSED.value
    clock.next_tick_at = None
    clock.awaiting_approval_tick = None
    await audit.record(
        session, guild_id, actor, "game.paused", {"reason": reason}, sim_date=clock.current_date
    )
    return clock


async def resume(
    session: AsyncSession, guild_id: int, actor: Actor, now: datetime | None = None
) -> GameClock:
    clock = await get_clock(session, guild_id)
    if clock.status_enum is not SimulationStatus.PAUSED:
        raise InvalidStateError("Solo se puede reanudar una partida pausada.")
    clock.status = SimulationStatus.ACTIVE.value
    clock.consecutive_failures = 0
    clock.next_tick_at = (now or utcnow()) + timedelta(minutes=clock.tick_interval_minutes)
    await audit.record(session, guild_id, actor, "game.resumed", sim_date=clock.current_date)
    return clock


async def finish(session: AsyncSession, guild_id: int, actor: Actor) -> GameClock:
    clock = await get_clock(session, guild_id)
    _ensure_not_finished(clock)
    old = clock.status
    clock.status = SimulationStatus.FINISHED.value
    clock.next_tick_at = None
    clock.awaiting_approval_tick = None
    await audit.record(
        session, guild_id, actor, "game.finished", {"previous_status": old}, sim_date=clock.current_date
    )
    return clock


# --- Correcciones de fecha (no procesan sistemas) ------------------------------

async def shift_date(
    session: AsyncSession, guild_id: int, days: int, actor: Actor, reason: str | None = None
) -> GameClock:
    """Adelanta (days>0) o retrocede (days<0) la fecha sin ejecutar un ciclo.

    Es una corrección administrativa: no procesa reformas ni movimientos, y no
    deshace acontecimientos ya registrados. Para avanzar procesando, usar un
    ciclo manual (mach.engine.tick.TickEngine.run_tick con ``days``).
    """
    if days == 0:
        raise ValidationError("La cantidad de días no puede ser cero.")
    if abs(days) > simtime.MAX_MANUAL_SHIFT_DAYS:
        raise ValidationError("El ajuste máximo es de 10 años por operación.")
    clock = await get_clock(session, guild_id)
    _ensure_not_finished(clock)
    if clock.status_enum is SimulationStatus.SETUP:
        raise InvalidStateError("La partida todavía no comenzó. Cambiá la fecha inicial en `/partida setup`.")
    new = clock.current_date + timedelta(days=days)
    simtime.validate_sim_date(new)
    old = clock.current_date
    clock.current_date = new
    await audit.record(
        session, guild_id, actor, "clock.advanced" if days > 0 else "clock.rewound",
        {"old": old.isoformat(), "new": new.isoformat(), "days": days, "reason": reason},
        sim_date=new,
    )
    return clock


async def set_current_date(
    session: AsyncSession, guild_id: int, value: date, actor: Actor, reason: str | None = None
) -> GameClock:
    clock = await get_clock(session, guild_id)
    _ensure_not_finished(clock)
    if clock.status_enum is SimulationStatus.SETUP:
        raise InvalidStateError("La partida todavía no comenzó. Cambiá la fecha inicial en `/partida setup`.")
    simtime.validate_sim_date(value)
    old = clock.current_date
    if value == old:
        raise ValidationError("La partida ya se encuentra en esa fecha.")
    clock.current_date = value
    await audit.record(
        session, guild_id, actor, "clock.date_set",
        {"old": old.isoformat(), "new": value.isoformat(), "days": (value - old).days, "reason": reason},
        sim_date=value,
    )
    return clock
