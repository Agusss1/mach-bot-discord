"""Persistencia (SQLAlchemy async). Cada fila lleva guild_id: los servidores no se mezclan."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Integer, String, Text, UniqueConstraint, event, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTC(TypeDecorator):
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, v, d):
        return v.astimezone(timezone.utc) if v else v

    def process_result_value(self, v, d):
        return v.replace(tzinfo=timezone.utc) if v and v.tzinfo is None else v


class Base(DeclarativeBase):
    pass


class GuildSettings(Base):
    __tablename__ = "mach_seguridad_guilds"
    guild_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    settings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    state: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # bloqueos activos, niveles previos
    updated_at: Mapped[datetime] = mapped_column(UTC, default=utcnow, onupdate=utcnow)


class TrustedUser(Base):
    __tablename__ = "mach_seguridad_trusted"
    guild_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    added_by: Mapped[int] = mapped_column(BigInteger)
    added_at: Mapped[datetime] = mapped_column(UTC, default=utcnow)


class Case(Base):
    """Caso de moderación o incidente de seguridad, numerado por servidor."""

    __tablename__ = "mach_seguridad_cases"
    __table_args__ = (UniqueConstraint("guild_id", "number"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger, index=True)
    number: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(32))
    user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    moderator_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    automatic: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTC, default=utcnow)


class Database:
    def __init__(self, url: str) -> None:
        self.engine = create_async_engine(url)
        if self.engine.dialect.name == "sqlite":
            @event.listens_for(self.engine.sync_engine, "connect")
            def _pragmas(conn, _):  # pragma: no cover
                cur = conn.cursor()
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA busy_timeout=5000")
                cur.close()
        self.sessionmaker = async_sessionmaker(self.engine, expire_on_commit=False)

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self.sessionmaker() as s, s.begin():
            yield s

    async def create_all(self) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def dispose(self) -> None:
        await self.engine.dispose()


# ---------------------------------------------------------------- servicios

async def get_settings(s: AsyncSession, guild_id: int) -> GuildSettings:
    row = await s.get(GuildSettings, guild_id)
    if row is None:
        row = GuildSettings(guild_id=guild_id, settings={}, state={})
        s.add(row)
        await s.flush()
    return row


async def add_case(s: AsyncSession, guild_id: int, action: str, *, user_id: int | None = None,
                   moderator_id: int | None = None, reason: str | None = None, automatic: bool = False,
                   duration_s: int | None = None, details: dict | None = None) -> Case:
    number = (await s.scalar(select(func.max(Case.number)).where(Case.guild_id == guild_id)) or 0) + 1
    case = Case(guild_id=guild_id, number=number, action=action, user_id=user_id, moderator_id=moderator_id,
                reason=reason, automatic=automatic, duration_s=duration_s, details=details or {})
    s.add(case)
    await s.flush()
    return case


async def user_cases(s: AsyncSession, guild_id: int, user_id: int, limit: int = 15) -> list[Case]:
    return list(await s.scalars(select(Case).where(Case.guild_id == guild_id, Case.user_id == user_id)
                                .order_by(Case.number.desc()).limit(limit)))


async def get_case(s: AsyncSession, guild_id: int, number: int) -> Case | None:
    return await s.scalar(select(Case).where(Case.guild_id == guild_id, Case.number == number))


async def trusted_ids(s: AsyncSession, guild_id: int) -> set[int]:
    return set(await s.scalars(select(TrustedUser.user_id).where(TrustedUser.guild_id == guild_id)))
