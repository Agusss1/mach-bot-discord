"""Auditoría. Todas las operaciones que modifican una partida pasan por aquí."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mach.core.enums import ActorType
from mach.models import AuditEntry


@dataclass(frozen=True)
class Actor:
    type: ActorType
    id: str | None = None
    name: str | None = None

    @classmethod
    def user(cls, user_id: int, name: str | None = None) -> "Actor":
        return cls(ActorType.USER, str(user_id), name)

    @classmethod
    def system(cls) -> "Actor":
        return cls(ActorType.SYSTEM)

    @classmethod
    def scheduler(cls) -> "Actor":
        return cls(ActorType.SCHEDULER)

    def mention(self) -> str:
        if self.type is ActorType.USER and self.id:
            return f"<@{self.id}>"
        return "MACH (sistema)" if self.type is ActorType.SYSTEM else "MACH (planificador)"


async def record(
    session: AsyncSession,
    guild_id: int,
    actor: Actor,
    action: str,
    details: dict[str, Any] | None = None,
    sim_date: date | None = None,
) -> AuditEntry:
    entry = AuditEntry(
        guild_id=guild_id,
        actor_type=actor.type.value,
        actor_id=actor.id,
        action=action,
        details=details or {},
        sim_date=sim_date,
    )
    session.add(entry)
    await session.flush()
    return entry


async def recent(session: AsyncSession, guild_id: int, limit: int = 15) -> list[AuditEntry]:
    rows = await session.scalars(
        select(AuditEntry)
        .where(AuditEntry.guild_id == guild_id)
        .order_by(AuditEntry.id.desc())
        .limit(limit)
    )
    return list(rows)
