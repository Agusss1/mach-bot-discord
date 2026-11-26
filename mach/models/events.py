from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Date, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from mach.core.simtime import utcnow
from mach.db.base import Base, UTCDateTime


class GameEvent(Base):
    """Acontecimiento de la partida (crónica). Lo generan los sistemas en cada ciclo.

    ``dedupe_key`` es única por servidor: un acontecimiento no puede registrarse
    dos veces aunque un sistema se ejecute de nuevo.
    """

    __tablename__ = "game_events"
    __table_args__ = (UniqueConstraint("guild_id", "dedupe_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    guild_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("guilds.guild_id", ondelete="CASCADE"), index=True
    )
    tick_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sim_date: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(48))
    title: Mapped[str] = mapped_column(String(256))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    dedupe_key: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
