"""Consulta temporal de la base histórica.

Reglas:
  * Nunca se devuelven datos posteriores a la fecha consultada (sin anacronismos).
  * Si no hay dato para el período, se devuelve el último disponible marcado
    como desactualizado, o ``Unknown`` explícito. No se interpola ni se inventa.
  * Cada valor incluye fuente, serie, fecha de consulta, confiabilidad y si es estimación.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from mach.knowledge.catalog import (
    FACT_ARMED_CONFLICT, FACT_HEAD_OF_GOVERNMENT, FACT_HEAD_OF_STATE, INDICATORS, SOURCES, source_priority,
)
from mach.models import Country, FactCountry, HistoricalFact, ImportBatch, KnowledgeSource, Observation

# Más allá de esta antigüedad el dato se informa pero se marca como muy desactualizado.
STALE_WARNING_YEARS = 3


@dataclass
class DataPoint:
    indicator: str
    name_es: str
    unit: str
    value: float
    period_start: date
    period_end: date
    source_code: str
    source_series: str
    retrieved_at: datetime
    reliability: str
    is_estimate: bool
    notes: str | None
    stale_years: int = 0
    alternatives: list["DataPoint"] = field(default_factory=list)

    @property
    def year(self) -> int:
        return self.period_start.year

    @property
    def source_name(self) -> str:
        s = SOURCES.get(self.source_code)
        return f"{s.publisher} · {s.name}" if s else self.source_code

    @property
    def is_stale(self) -> bool:
        return self.stale_years > 0


@dataclass
class Unknown:
    indicator: str
    name_es: str
    unit: str
    reason: str


@dataclass
class ConflictView:
    """Un conflicto UCDP tal como era en un año concreto."""

    conflict_id: str
    title: str
    year: int
    intensity: str
    incompatibility: str
    type: str
    roles: list[str]  # rol del país consultado ese año
    source_code: str
    is_projection: bool = False  # año posterior a la cobertura de UCDP


@dataclass
class FactView:
    kind: str
    title: str
    start_date: date | None
    end_date: date | None
    date_precision: str
    source_code: str
    reliability: str
    attributes: dict
    roles: list[str]


def _to_point(o: Observation, at: date) -> DataPoint:
    ind = INDICATORS[o.indicator_code]
    stale = 0 if o.period_start <= at <= o.period_end else max(0, at.year - o.period_end.year)
    return DataPoint(
        indicator=o.indicator_code, name_es=ind.name_es, unit=o.unit, value=o.value,
        period_start=o.period_start, period_end=o.period_end, source_code=o.source_code,
        source_series=o.source_series, retrieved_at=o.retrieved_at, reliability=o.reliability,
        is_estimate=o.is_estimate, notes=o.notes, stale_years=stale,
    )


class KnowledgeBase:
    """Acceso de solo lectura. Recibe una sesión ya abierta (la del llamador)."""

    def __init__(self, session: AsyncSession) -> None:
        self.s = session

    # ---------------------------------------------------------------- países

    async def get_country(self, iso3: str) -> Country | None:
        return await self.s.get(Country, iso3.upper())

    async def find_countries(self, text: str, limit: int = 25) -> list[Country]:
        q = select(Country).order_by(Country.name_es).limit(limit)
        text = (text or "").strip()
        if text:
            like = f"%{text}%"
            q = q.where(or_(Country.name_es.ilike(like), Country.name_en.ilike(like), Country.iso3.ilike(text)))
        return list(await self.s.scalars(q))

    async def resolve_country(self, text: str) -> Country | None:
        """ISO3 exacto o nombre (es/en) sin ambigüedad."""
        c = await self.get_country(text) if len(text.strip()) == 3 else None
        if c:
            return c
        matches = await self.find_countries(text, limit=5)
        exact = [m for m in matches if text.strip().lower() in (m.name_es.lower(), m.name_en.lower())]
        if exact:
            return exact[0]
        return matches[0] if len(matches) == 1 else None

    # ----------------------------------------------------------- indicadores

    async def value(self, iso3: str, indicator: str, at: date) -> DataPoint | Unknown:
        ind = INDICATORS[indicator]
        rows = list(
            await self.s.scalars(
                select(Observation).where(
                    Observation.country_iso3 == iso3,
                    Observation.indicator_code == indicator,
                    Observation.period_start <= at,
                )
            )
        )
        if not rows:
            return Unknown(indicator, ind.name_es, ind.unit, "Sin datos en las fuentes registradas hasta esta fecha.")
        latest: dict[str, Observation] = {}
        for o in rows:
            cur = latest.get(o.source_code)
            if cur is None or o.period_start > cur.period_start:
                latest[o.source_code] = o
        priority = source_priority(indicator)
        points = [_to_point(o, at) for o in latest.values()]
        points.sort(key=lambda p: (p.stale_years, p.is_estimate,
                                   priority.index(p.source_code) if p.source_code in priority else 99))
        best, rest = points[0], points[1:]
        best.alternatives = rest
        return best

    async def values(self, iso3: str, indicators: list[str], at: date) -> dict[str, DataPoint | Unknown]:
        return {i: await self.value(iso3, i, at) for i in indicators}

    async def series(self, iso3: str, indicator: str, until: date, years: int = 8) -> list[DataPoint]:
        """Serie de la fuente prioritaria disponible, hasta ``until`` inclusive."""
        priority = source_priority(indicator)
        for src in priority:
            rows = list(
                await self.s.scalars(
                    select(Observation).where(
                        Observation.country_iso3 == iso3, Observation.indicator_code == indicator,
                        Observation.source_code == src, Observation.period_start <= until,
                    ).order_by(Observation.period_start.desc()).limit(years)
                )
            )
            if rows:
                return [_to_point(o, until) for o in reversed(rows)]
        return []

    # -------------------------------------------------------------- hechos

    async def _facts(self, iso3: str, kind: str, at: date, roles: list[str] | None = None) -> list[FactView]:
        q = (
            select(HistoricalFact, FactCountry.role)
            .join(FactCountry, FactCountry.fact_id == HistoricalFact.id)
            .where(
                FactCountry.country_iso3 == iso3,
                HistoricalFact.kind == kind,
                or_(HistoricalFact.start_date.is_(None), HistoricalFact.start_date <= at),
                or_(HistoricalFact.end_date.is_(None), HistoricalFact.end_date >= at),
            )
        )
        if roles:
            q = q.where(FactCountry.role.in_(roles))
        merged: dict[int, FactView] = {}
        for fact, role in (await self.s.execute(q)).all():
            fv = merged.get(fact.id)
            if fv is None:
                merged[fact.id] = FactView(fact.kind, fact.title, fact.start_date, fact.end_date, fact.date_precision,
                                           fact.source_code, fact.reliability, fact.attributes or {}, [role])
            else:
                fv.roles.append(role)
        return sorted(merged.values(), key=lambda f: (f.start_date or date.min))

    async def leaders(self, iso3: str, at: date) -> dict[str, list[FactView]]:
        """Jefes de Estado y de Gobierno en funciones en la fecha."""
        return {
            FACT_HEAD_OF_STATE: await self._facts(iso3, FACT_HEAD_OF_STATE, at),
            FACT_HEAD_OF_GOVERNMENT: await self._facts(iso3, FACT_HEAD_OF_GOVERNMENT, at),
        }

    async def conflicts(self, iso3: str, at: date) -> tuple[list[ConflictView], str | None]:
        """Conflictos armados (UCDP) en los que el país participa en el año de la fecha.

        Devuelve (lista, aviso de cobertura). Más allá del último año de UCDP solo se
        listan los conflictos activos al cierre de la cobertura, marcados como no confirmados.
        """
        q = (
            select(HistoricalFact)
            .join(FactCountry, FactCountry.fact_id == HistoricalFact.id)
            .where(FactCountry.country_iso3 == iso3, HistoricalFact.kind == FACT_ARMED_CONFLICT)
            .distinct()
        )
        facts = list(await self.s.scalars(q))
        coverage = max((int(f.attributes.get("coverage_end_year", 0)) for f in facts), default=None)
        if coverage is None:
            coverage = await self._ucdp_coverage()
        year, note, projection = at.year, None, False
        if coverage and at.year > coverage:
            note = (f"UCDP cubre hasta {coverage}: se muestran los conflictos de {coverage} "
                    f"sin confirmar que continúen en {at.year}.")
            year, projection = coverage, True
        out = []
        for f in facts:
            y = (f.attributes.get("years") or {}).get(str(year))
            if not y or iso3 not in y.get("participants", {}):
                continue
            if projection and f.end_date is not None:
                continue
            territory = f.attributes.get("territory")
            out.append(ConflictView(
                conflict_id=f.attributes.get("conflict_id", ""),
                title=f"{y['side_a']} vs. {y['side_b']}" + (f" ({territory})" if territory else ""),
                year=year, intensity=y.get("intensity", ""),
                incompatibility=f.attributes.get("incompatibility", ""), type=f.attributes.get("type", ""),
                roles=y["participants"][iso3], source_code=f.source_code, is_projection=projection,
            ))
        out.sort(key=lambda c: ("guerra" not in c.intensity, c.title))
        return out, note

    async def _ucdp_coverage(self) -> int | None:
        row = await self.s.scalar(
            select(HistoricalFact.attributes).where(HistoricalFact.source_code == "UCDP_ACD").limit(1)
        )
        return int(row.get("coverage_end_year")) if row else None

    # --------------------------------------------------------------- fuentes

    async def sources_status(self) -> list[tuple[KnowledgeSource, int, ImportBatch | None]]:
        from sqlalchemy import func

        out = []
        for src in await self.s.scalars(select(KnowledgeSource).order_by(KnowledgeSource.code)):
            n_obs = await self.s.scalar(select(func.count()).select_from(Observation)
                                        .where(Observation.source_code == src.code)) or 0
            n_facts = await self.s.scalar(select(func.count()).select_from(HistoricalFact)
                                          .where(HistoricalFact.source_code == src.code)) or 0
            last = await self.s.scalar(
                select(func.max(Observation.retrieved_at)).where(Observation.source_code == src.code)
            ) or await self.s.scalar(
                select(func.max(HistoricalFact.retrieved_at)).where(HistoricalFact.source_code == src.code)
            )
            out.append((src, n_obs + n_facts, last))
        return out
