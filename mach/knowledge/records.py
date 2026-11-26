"""Registros normalizados que producen los importadores (independientes de la BD)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any


@dataclass
class CountryRec:
    iso3: str
    iso2: str | None
    name_es: str
    name_en: str
    region: str | None
    income_level: str | None
    capital: str | None
    latitude: float | None
    longitude: float | None
    source_code: str


@dataclass
class ObservationRec:
    country_iso3: str
    indicator_code: str
    year: int
    value: float
    unit: str
    source_code: str
    source_series: str
    retrieved_at: datetime
    reliability: str
    is_estimate: bool = False
    notes: str | None = None

    @property
    def period_start(self) -> date:
        return date(self.year, 1, 1)

    @property
    def period_end(self) -> date:
        return date(self.year, 12, 31)


@dataclass
class FactRec:
    kind: str
    title: str
    start_date: date | None
    end_date: date | None
    source_code: str
    external_id: str
    retrieved_at: datetime
    reliability: str
    countries: list[tuple[str, str]] = field(default_factory=list)  # (iso3, rol)
    attributes: dict[str, Any] = field(default_factory=dict)
    date_precision: str = "day"


@dataclass
class ImportResult:
    source_code: str
    importer: str
    countries: list[CountryRec] = field(default_factory=list)
    observations: list[ObservationRec] = field(default_factory=list)
    facts: list[FactRec] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)
    # Fuentes cuyas observaciones/hechos se reemplazan completos con este resultado
    replaces_sources: list[str] = field(default_factory=list)
