from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mach.core.simtime import utcnow
from mach.db.base import Base, UTCDateTime


class Guild(Base):
    """Un servidor de Discord = una partida geopolítica."""

    __tablename__ = "guilds"

    guild_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(200), default="")
    setup_completed: Mapped[bool] = mapped_column(Boolean, default=False)
    setup_completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    announcement_channel_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    admin_role_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    battle_master_role_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # Reglas particulares del servidor, extensibles sin migraciones (etapas futuras).
    rules: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    joined_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # Si MACH sale del servidor, los datos se conservan (no se borran).
    left_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    clock: Mapped["GameClock"] = relationship(back_populates="guild", uselist=False)  # noqa: F821
