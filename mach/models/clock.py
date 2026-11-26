from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Date, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mach.core.enums import SimulationStatus, TickRunStatus
from mach.core.simtime import utcnow
from mach.db.base import Base, UTCDateTime


class GameClock(Base):
    """Reloj interno y persistente de la partida (independiente de la fecha real)."""

    __tablename__ = "game_clocks"

    guild_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("guilds.guild_id", ondelete="CASCADE"), primary_key=True
    )
    start_date: Mapped[date] = mapped_column(Date)
    current_date: Mapped[date] = mapped_column(Date)
    days_per_tick: Mapped[int] = mapped_column(Integer, default=7)
    tick_interval_minutes: Mapped[int] = mapped_column(Integer, default=360)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    status: Mapped[str] = mapped_column(String(16), default=SimulationStatus.SETUP.value)
    tick_number: Mapped[int] = mapped_column(Integer, default=0)
    next_tick_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_tick_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # Ciclo vencido a la espera de aprobación (autonomía "requiere aprobación").
    awaiting_approval_tick: Mapped[int | None] = mapped_column(Integer, nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    # Bloqueo optimista: dos escrituras concurrentes sobre el reloj no pueden ganar ambas.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    guild: Mapped["Guild"] = relationship(back_populates="clock")  # noqa: F821

    __mapper_args__ = {"version_id_col": version}

    @property
    def status_enum(self) -> SimulationStatus:
        return SimulationStatus(self.status)


class TickRun(Base):
    """Registro auditable de cada ciclo de simulación completado.

    La restricción única (guild_id, tick_number) garantiza que un mismo ciclo
    no pueda ejecutarse dos veces, aunque haya reinicios o tareas duplicadas.
    """

    __tablename__ = "tick_runs"
    __table_args__ = (UniqueConstraint("guild_id", "tick_number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    guild_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("guilds.guild_id", ondelete="CASCADE"), index=True
    )
    tick_number: Mapped[int] = mapped_column(Integer)
    trigger: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default=TickRunStatus.COMPLETED.value)
    sim_from: Mapped[date] = mapped_column(Date)
    sim_to: Mapped[date] = mapped_column(Date)
    actor_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
