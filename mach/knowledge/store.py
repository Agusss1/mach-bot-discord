"""Escritura de la base de conocimientos (importaciones y snapshot)."""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from mach.core.simtime import utcnow
from mach.knowledge.catalog import INDICATORS, SOURCES
from mach.knowledge.records import ImportResult
from mach.models import Country, FactCountry, HistoricalFact, ImportBatch, Indicator, KnowledgeSource, Observation

CHUNK = 5000


async def ensure_catalog(session: AsyncSession) -> None:
    for s in SOURCES.values():
        await session.merge(
            KnowledgeSource(code=s.code, name=s.name, publisher=s.publisher, url=s.url,
                            license=s.license, reliability=s.reliability, notes=s.notes or None)
        )
    for i in INDICATORS.values():
        await session.merge(
            Indicator(code=i.code, domain=i.domain, name_es=i.name_es, unit=i.unit, description=i.description or None)
        )
    await session.flush()


async def known_countries(session: AsyncSession) -> dict[str, str]:
    rows = await session.execute(select(Country.iso3, Country.name_en))
    return {iso: name for iso, name in rows}


async def apply_result(session: AsyncSession, result: ImportResult, origin: str = "api") -> ImportBatch:
    """Aplica un resultado de importación de forma atómica e idempotente:
    las observaciones y hechos de las fuentes que reemplaza se sustituyen completos."""
    await ensure_catalog(session)
    batch = ImportBatch(source_code=result.source_code, importer=result.importer, origin=origin, details=result.details)
    session.add(batch)
    await session.flush()

    for c in result.countries:
        await session.merge(Country(**c.__dict__))
    await session.flush()

    if result.replaces_sources:
        await session.execute(delete(Observation).where(Observation.source_code.in_(result.replaces_sources)))
        fact_ids = select(HistoricalFact.id).where(HistoricalFact.source_code.in_(result.replaces_sources))
        await session.execute(delete(FactCountry).where(FactCountry.fact_id.in_(fact_ids)))
        await session.execute(delete(HistoricalFact).where(HistoricalFact.source_code.in_(result.replaces_sources)))

    rows = [
        {
            "country_iso3": o.country_iso3, "indicator_code": o.indicator_code,
            "period_start": o.period_start, "period_end": o.period_end, "value": o.value, "unit": o.unit,
            "source_code": o.source_code, "source_series": o.source_series, "retrieved_at": o.retrieved_at,
            "reliability": o.reliability, "is_estimate": o.is_estimate, "notes": o.notes, "batch_id": batch.id,
        }
        for o in result.observations
    ]
    for i in range(0, len(rows), CHUNK):
        await session.execute(Observation.__table__.insert(), rows[i:i + CHUNK])

    for f in result.facts:
        fact = HistoricalFact(
            kind=f.kind, title=f.title[:400], start_date=f.start_date, end_date=f.end_date,
            date_precision=f.date_precision, attributes=f.attributes, source_code=f.source_code,
            external_id=f.external_id, retrieved_at=f.retrieved_at, reliability=f.reliability, batch_id=batch.id,
        )
        session.add(fact)
        await session.flush()
        for iso3, role in dict.fromkeys(f.countries):
            session.add(FactCountry(fact_id=fact.id, country_iso3=iso3, role=role))

    batch.rows = len(rows) + len(result.facts) + len(result.countries)
    batch.status = "completed"
    batch.finished_at = utcnow()
    await session.flush()
    return batch
