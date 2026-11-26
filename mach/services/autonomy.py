"""Autonomía configurable por servidor (nunca global)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mach.core.enums import AutonomyDomain, AutonomyMode
from mach.models import AutonomyPolicy
from mach.services import audit
from mach.services.audit import Actor

# Valores conservadores: MACH evalúa, pero las decisiones que cambian el estado
# de la partida requieren aprobación hasta que el administrador decida otra cosa.
DEFAULT_POLICY: dict[AutonomyDomain, AutonomyMode] = {
    AutonomyDomain.REFORM_EVALUATION: AutonomyMode.AUTOMATIC,
    AutonomyDomain.REFORM_APPROVAL: AutonomyMode.REQUIRES_APPROVAL,
    AutonomyDomain.MILITARY_RESOLUTION: AutonomyMode.REQUIRES_APPROVAL,
    AutonomyDomain.CONSEQUENCE_APPLICATION: AutonomyMode.REQUIRES_APPROVAL,
    AutonomyDomain.TIME_UPDATES: AutonomyMode.AUTOMATIC,
}


async def get_mode(session: AsyncSession, guild_id: int, domain: AutonomyDomain) -> AutonomyMode:
    row = await session.get(AutonomyPolicy, (guild_id, domain.value))
    return AutonomyMode(row.mode) if row else DEFAULT_POLICY[domain]


async def get_all(session: AsyncSession, guild_id: int) -> dict[AutonomyDomain, AutonomyMode]:
    result = dict(DEFAULT_POLICY)
    rows = await session.scalars(select(AutonomyPolicy).where(AutonomyPolicy.guild_id == guild_id))
    for row in rows:
        result[AutonomyDomain(row.domain)] = AutonomyMode(row.mode)
    return result


async def set_mode(
    session: AsyncSession,
    guild_id: int,
    domain: AutonomyDomain,
    mode: AutonomyMode,
    actor: Actor,
) -> AutonomyMode:
    row = await session.get(AutonomyPolicy, (guild_id, domain.value))
    old = AutonomyMode(row.mode) if row else DEFAULT_POLICY[domain]
    if row is None:
        row = AutonomyPolicy(guild_id=guild_id, domain=domain.value, mode=mode.value, updated_by=actor.id)
        session.add(row)
    else:
        row.mode = mode.value
        row.updated_by = actor.id
    await audit.record(
        session, guild_id, actor, "autonomy.set",
        {"domain": domain.value, "old": old.value, "new": mode.value},
    )
    return old
