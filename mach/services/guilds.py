"""Alta y configuración general de servidores (partidas)."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from mach.core.enums import SimulationStatus
from mach.core.errors import NotConfiguredError
from mach.core.simtime import MIN_SIM_DATE
from mach.models import GameClock, Guild
from mach.services import audit
from mach.services.audit import Actor

DEFAULT_DAYS_PER_TICK = 7
DEFAULT_TICK_INTERVAL_MINUTES = 360
DEFAULT_TIMEZONE = "UTC"


async def ensure_guild(session: AsyncSession, guild_id: int, name: str = "") -> Guild:
    """Crea la partida del servidor si no existe (idempotente)."""
    guild = await session.get(Guild, guild_id)
    if guild is None:
        guild = Guild(guild_id=guild_id, name=name or "", rules={})
        session.add(guild)
        session.add(
            GameClock(
                guild_id=guild_id,
                start_date=MIN_SIM_DATE,
                current_date=MIN_SIM_DATE,
                days_per_tick=DEFAULT_DAYS_PER_TICK,
                tick_interval_minutes=DEFAULT_TICK_INTERVAL_MINUTES,
                timezone=DEFAULT_TIMEZONE,
                status=SimulationStatus.SETUP.value,
            )
        )
        await session.flush()
        await audit.record(session, guild_id, Actor.system(), "guild.registered", {"name": name})
    else:
        if name and guild.name != name:
            guild.name = name
        if guild.left_at is not None:
            guild.left_at = None
            await audit.record(session, guild_id, Actor.system(), "guild.rejoined")
    return guild


async def get_guild(session: AsyncSession, guild_id: int) -> Guild:
    guild = await session.get(Guild, guild_id)
    if guild is None:
        raise NotConfiguredError("Este servidor todavía no tiene una partida registrada.")
    return guild


async def mark_left(session: AsyncSession, guild_id: int) -> None:
    from mach.core.simtime import utcnow

    guild = await session.get(Guild, guild_id)
    if guild is not None:
        guild.left_at = utcnow()
        await audit.record(session, guild_id, Actor.system(), "guild.left")


async def set_announcement_channel(
    session: AsyncSession, guild_id: int, channel_id: int | None, actor: Actor
) -> None:
    guild = await get_guild(session, guild_id)
    old = guild.announcement_channel_id
    guild.announcement_channel_id = channel_id
    await audit.record(
        session, guild_id, actor, "guild.announcement_channel",
        {"old": str(old) if old else None, "new": str(channel_id) if channel_id else None},
    )


async def set_role(
    session: AsyncSession, guild_id: int, kind: str, role_id: int | None, actor: Actor
) -> None:
    if kind not in ("admin", "battle_master"):
        raise ValueError(kind)
    guild = await get_guild(session, guild_id)
    attr = f"{kind}_role_id"
    old = getattr(guild, attr)
    setattr(guild, attr, role_id)
    await audit.record(
        session, guild_id, actor, f"guild.role.{kind}",
        {"old": str(old) if old else None, "new": str(role_id) if role_id else None},
    )
