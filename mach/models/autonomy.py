from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from mach.core.simtime import utcnow
from mach.db.base import Base, UTCDateTime


class AutonomyPolicy(Base):
    """Nivel de autonomía de MACH para un dominio, en un servidor concreto.

    Si no hay fila para un dominio se aplica el valor por defecto
    (ver mach.services.autonomy.DEFAULT_POLICY). No existe política global.
    """

    __tablename__ = "autonomy_policies"

    guild_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("guilds.guild_id", ondelete="CASCADE"), primary_key=True
    )
    domain: Mapped[str] = mapped_column(String(40), primary_key=True)
    mode: Mapped[str] = mapped_column(String(24))
    updated_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
