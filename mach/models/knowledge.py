"""Base de conocimientos histórica (2000-2026).

Compartida entre todos los servidores y de SOLO LECTURA para las partidas:
las divergencias de una partida respecto de la historia se guardan en tablas
de estado de esa partida (etapas 4+), nunca aquí.

Cada dato conserva su procedencia: fuente, serie original, fecha de consulta,
confiabilidad y unidad. No se guardan valores inventados ni interpolados.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from mach.core.simtime import utcnow
from mach.db.base import Base, UTCDateTime


class KnowledgeSource(Base):
    __tablename__ = "kb_sources"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    publisher: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(300))
    license: Mapped[str] = mapped_column(String(120))
    reliability: Mapped[str] = mapped_column(String(16))  # alta | media | baja
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class Country(Base):
    __tablename__ = "kb_countries"

    iso3: Mapped[str] = mapped_column(String(3), primary_key=True)
    iso2: Mapped[str | None] = mapped_column(String(2), nullable=True)
    name_es: Mapped[str] = mapped_column(String(120))
    name_en: Mapped[str] = mapped_column(String(120))
    region: Mapped[str | None] = mapped_column(String(120), nullable=True)
    income_level: Mapped[str | None] = mapped_column(String(80), nullable=True)
    capital: Mapped[str | None] = mapped_column(String(120), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_code: Mapped[str] = mapped_column(ForeignKey("kb_sources.code"))


class Indicator(Base):
    __tablename__ = "kb_indicators"

    code: Mapped[str] = mapped_column(String(48), primary_key=True)
    domain: Mapped[str] = mapped_column(String(24))  # economy | military | demography | geography | governance | energy | infrastructure
    name_es: Mapped[str] = mapped_column(String(160))
    unit: Mapped[str] = mapped_column(String(48))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class Observation(Base):
    """Valor de un indicador para un país y período, según una fuente."""

    __tablename__ = "kb_observations"
    __table_args__ = (
        UniqueConstraint("country_iso3", "indicator_code", "period_start", "source_code"),
        Index("ix_kb_obs_lookup", "country_iso3", "indicator_code", "period_start"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    country_iso3: Mapped[str] = mapped_column(String(3))
    indicator_code: Mapped[str] = mapped_column(ForeignKey("kb_indicators.code"))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(48))
    source_code: Mapped[str] = mapped_column(ForeignKey("kb_sources.code"))
    source_series: Mapped[str] = mapped_column(String(64))  # código de serie original
    retrieved_at: Mapped[datetime] = mapped_column(UTCDateTime)
    reliability: Mapped[str] = mapped_column(String(16))
    is_estimate: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    batch_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class HistoricalFact(Base):
    """Hecho histórico con período de validez: gobiernos, conflictos, tratados…"""

    __tablename__ = "kb_facts"
    __table_args__ = (UniqueConstraint("source_code", "external_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    title: Mapped[str] = mapped_column(String(400))
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)  # None = vigente / sin fin conocido
    date_precision: Mapped[str] = mapped_column(String(8), default="day")  # day | month | year
    attributes: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    source_code: Mapped[str] = mapped_column(ForeignKey("kb_sources.code"))
    external_id: Mapped[str] = mapped_column(String(120))
    retrieved_at: Mapped[datetime] = mapped_column(UTCDateTime)
    reliability: Mapped[str] = mapped_column(String(16))
    batch_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class FactCountry(Base):
    __tablename__ = "kb_fact_countries"

    fact_id: Mapped[int] = mapped_column(ForeignKey("kb_facts.id", ondelete="CASCADE"), primary_key=True)
    country_iso3: Mapped[str] = mapped_column(String(3), primary_key=True, index=True)
    role: Mapped[str] = mapped_column(String(32), primary_key=True)


class ImportBatch(Base):
    """Auditoría de cada importación."""

    __tablename__ = "kb_import_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_code: Mapped[str] = mapped_column(String(32), index=True)
    importer: Mapped[str] = mapped_column(String(48))
    origin: Mapped[str] = mapped_column(String(16))  # api | snapshot
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="running")
    rows: Mapped[int] = mapped_column(Integer, default=0)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class KnowledgeMeta(Base):
    __tablename__ = "kb_meta"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
