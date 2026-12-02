"""Persistencia (SQLAlchemy async). Cada fila lleva guild_id: los servidores no se mezclan."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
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


class Event(Base):
    """Registro detallado: cada detección, alerta o acción de administrador."""

    __tablename__ = "mach_seguridad_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger, index=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    points: Mapped[int] = mapped_column(Integer, default=0)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTC, default=utcnow, index=True)


class StatUser(Base):
    """Mensajes por día, usuario y canal (solo conteos: no se guarda el contenido)."""

    __tablename__ = "mach_stats_user"
    guild_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    channel_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    messages: Mapped[int] = mapped_column(Integer, default=0)
    words: Mapped[int] = mapped_column(Integer, default=0)


class StatHour(Base):
    __tablename__ = "mach_stats_hour"
    guild_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    hour: Mapped[int] = mapped_column(Integer, primary_key=True)
    messages: Mapped[int] = mapped_column(Integer, default=0)


class StatWord(Base):
    """Palabras (y emojis como ':nombre:') por día."""

    __tablename__ = "mach_stats_word"
    guild_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    word: Mapped[str] = mapped_column(String(40), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)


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


async def add_event(s: AsyncSession, guild_id: int, kind: str, user_id: int | None = None, points: int = 0,
                    detail: str | None = None) -> Event:
    ev = Event(guild_id=guild_id, kind=kind, user_id=user_id, points=points, detail=(detail or "")[:1000])
    s.add(ev)
    await s.flush()
    return ev


async def risk_events(s: AsyncSession, guild_id: int, user_id: int, days: int = 7) -> list[Event]:
    since = utcnow() - timedelta(days=days)
    return list(await s.scalars(select(Event).where(Event.guild_id == guild_id, Event.user_id == user_id,
                                                    Event.created_at >= since).order_by(Event.id.desc())))


async def risky_users(s: AsyncSession, guild_id: int, days: int = 7) -> dict[int, list[Event]]:
    since = utcnow() - timedelta(days=days)
    out: dict[int, list[Event]] = {}
    for ev in await s.scalars(select(Event).where(Event.guild_id == guild_id, Event.points > 0,
                                                  Event.user_id.is_not(None), Event.created_at >= since)):
        out.setdefault(ev.user_id, []).append(ev)
    return out


async def recent_events(s: AsyncSession, guild_id: int, kind: str | None = None, user_id: int | None = None,
                        limit: int = 15) -> list[Event]:
    q = select(Event).where(Event.guild_id == guild_id)
    if kind:
        q = q.where(Event.kind == kind)
    if user_id:
        q = q.where(Event.user_id == user_id)
    return list(await s.scalars(q.order_by(Event.id.desc()).limit(limit)))


async def event_stats(s: AsyncSession, guild_id: int, days: int) -> dict[str, int]:
    since = utcnow() - timedelta(days=days)
    rows = await s.execute(select(Event.kind, func.count()).where(Event.guild_id == guild_id, Event.created_at >= since)
                           .group_by(Event.kind))
    return {k: n for k, n in rows}


async def case_stats(s: AsyncSession, guild_id: int, days: int) -> dict[str, int]:
    since = utcnow() - timedelta(days=days)
    rows = await s.execute(select(Case.action, func.count()).where(Case.guild_id == guild_id, Case.created_at >= since)
                           .group_by(Case.action))
    return {k: n for k, n in rows}


async def reset_risk(s: AsyncSession, guild_id: int, user_id: int) -> int:
    evs = await risk_events(s, guild_id, user_id, days=30)
    for ev in evs:
        ev.points = 0
    return len(evs)


# ---------------------------------------------------------------- estadísticas de actividad

def _insert(s: AsyncSession, model):
    if s.bind.dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    return insert(model)


async def flush_stats(s: AsyncSession, users: dict, hours: dict, words: dict) -> None:
    """Suma los contadores acumulados en memoria (upsert)."""
    if users:
        q = _insert(s, StatUser)
        q = q.on_conflict_do_update(index_elements=["guild_id", "day", "user_id", "channel_id"],
                                    set_={"messages": StatUser.messages + q.excluded.messages,
                                          "words": StatUser.words + q.excluded.words})
        await s.execute(q, [{"guild_id": g, "day": d, "user_id": u, "channel_id": c, "messages": m, "words": w}
                            for (g, d, u, c), (m, w) in users.items()])
    if hours:
        q = _insert(s, StatHour)
        q = q.on_conflict_do_update(index_elements=["guild_id", "day", "hour"],
                                    set_={"messages": StatHour.messages + q.excluded.messages})
        await s.execute(q, [{"guild_id": g, "day": d, "hour": h, "messages": m} for (g, d, h), m in hours.items()])
    if words:
        q = _insert(s, StatWord)
        q = q.on_conflict_do_update(index_elements=["guild_id", "day", "word"],
                                    set_={"count": StatWord.count + q.excluded.count})
        await s.execute(q, [{"guild_id": g, "day": d, "word": w, "count": n} for (g, d, w), n in words.items()])


def _since(days: int) -> str:
    return (utcnow() - timedelta(days=days - 1)).strftime("%Y-%m-%d")


async def stats_users(s: AsyncSession, guild_id: int, days: int, limit: int = 10) -> list[tuple[int, int, int]]:
    rows = await s.execute(select(StatUser.user_id, func.sum(StatUser.messages), func.sum(StatUser.words))
                           .where(StatUser.guild_id == guild_id, StatUser.day >= _since(days))
                           .group_by(StatUser.user_id).order_by(func.sum(StatUser.messages).desc()).limit(limit))
    return [(u, int(m), int(w)) for u, m, w in rows]


async def stats_channels(s: AsyncSession, guild_id: int, days: int, user_id: int | None = None,
                         limit: int = 5) -> list[tuple[int, int]]:
    q = select(StatUser.channel_id, func.sum(StatUser.messages)).where(StatUser.guild_id == guild_id,
                                                                        StatUser.day >= _since(days))
    if user_id:
        q = q.where(StatUser.user_id == user_id)
    rows = await s.execute(q.group_by(StatUser.channel_id).order_by(func.sum(StatUser.messages).desc()).limit(limit))
    return [(c, int(m)) for c, m in rows]


async def stats_totals(s: AsyncSession, guild_id: int, days: int, user_id: int | None = None) -> tuple[int, int, int]:
    """-> (mensajes, palabras, usuarios activos)"""
    q = select(func.coalesce(func.sum(StatUser.messages), 0), func.coalesce(func.sum(StatUser.words), 0),
               func.count(func.distinct(StatUser.user_id))).where(StatUser.guild_id == guild_id,
                                                                   StatUser.day >= _since(days))
    if user_id:
        q = q.where(StatUser.user_id == user_id)
    m, w, u = (await s.execute(q)).one()
    return int(m), int(w), int(u)


async def stats_days(s: AsyncSession, guild_id: int, days: int, user_id: int | None = None) -> dict[str, int]:
    q = select(StatUser.day, func.sum(StatUser.messages)).where(StatUser.guild_id == guild_id,
                                                                 StatUser.day >= _since(days))
    if user_id:
        q = q.where(StatUser.user_id == user_id)
    return {d: int(m) for d, m in await s.execute(q.group_by(StatUser.day))}


async def stats_hours(s: AsyncSession, guild_id: int, days: int) -> dict[int, int]:
    rows = await s.execute(select(StatHour.hour, func.sum(StatHour.messages))
                           .where(StatHour.guild_id == guild_id, StatHour.day >= _since(days)).group_by(StatHour.hour))
    return {h: int(m) for h, m in rows}


async def stats_words(s: AsyncSession, guild_id: int, days: int, emojis: bool = False,
                      limit: int = 10) -> list[tuple[str, int]]:
    cond = StatWord.word.like(":%") if emojis else StatWord.word.not_like(":%")
    rows = await s.execute(select(StatWord.word, func.sum(StatWord.count))
                           .where(StatWord.guild_id == guild_id, StatWord.day >= _since(days), cond)
                           .group_by(StatWord.word).order_by(func.sum(StatWord.count).desc()).limit(limit))
    return [(w, int(n)) for w, n in rows]


async def prune_stats(s: AsyncSession, keep_days: int = 120) -> None:
    from sqlalchemy import delete

    cut = _since(keep_days)
    for model in (StatUser, StatHour, StatWord):
        await s.execute(delete(model).where(model.day < cut))
