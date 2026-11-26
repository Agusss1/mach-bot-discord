"""Base histórica: reglas de consulta con datos sintéticos controlados."""

from datetime import date, datetime, timezone

import pytest

from mach.knowledge import snapshot, store
from mach.knowledge.query import KnowledgeBase, Unknown
from mach.knowledge.records import CountryRec, FactRec, ImportResult, ObservationRec

RET = datetime(2026, 11, 1, tzinfo=timezone.utc)


def obs(iso, ind, year, value, src="WB_WDI", estimate=False, unit="USD"):
    return ObservationRec(iso, ind, year, value, unit, src, "TEST", RET, "alta", estimate)


@pytest.fixture
async def kb_db(db):
    wb = ImportResult("WB_WDI", "test-wb", replaces_sources=["WB_WDI"])
    wb.countries = [
        CountryRec("AAA", "AA", "Atlantis", "Atlantis", "Región", None, "Capital", 0.0, 0.0, "WB_WDI"),
        CountryRec("BBB", "BB", "Borduria", "Borduria", "Región", None, None, None, None, "WB_WDI"),
    ]
    wb.observations = [
        obs("AAA", "gdp_usd", 2005, 100.0), obs("AAA", "gdp_usd", 2006, 110.0), obs("AAA", "gdp_usd", 2010, 150.0),
        obs("AAA", "inflation_pct", 2006, 5.0, unit="%"),
    ]
    imf = ImportResult("IMF_WEO", "test-imf", replaces_sources=["IMF_WEO"])
    imf.observations = [
        obs("AAA", "gdp_usd", 2006, 111.0, src="IMF_WEO"),
        obs("AAA", "gdp_usd", 2008, 130.0, src="IMF_WEO", estimate=True),
        obs("AAA", "inflation_pct", 2007, 6.0, src="IMF_WEO", unit="%"),
    ]
    facts = ImportResult("WIKIDATA", "test-wd", replaces_sources=["WIKIDATA", "UCDP_ACD"])
    facts.facts = [
        FactRec("head_of_state", "Presidenta Uno", date(2000, 1, 1), date(2007, 5, 31), "WIKIDATA", "s1", RET, "media",
                [("AAA", "head_of_state")]),
        FactRec("head_of_state", "Presidente Dos", date(2007, 6, 1), None, "WIKIDATA", "s2", RET, "media",
                [("AAA", "head_of_state")]),
        FactRec("armed_conflict", "AAA vs BBB", date(2004, 3, 1), None, "UCDP_ACD", "c1", RET, "alta",
                [("AAA", "side_a"), ("BBB", "side_b"), ("BBB", "side_b_ally")],
                {"conflict_id": "1", "coverage_end_year": 2025, "years": {
                    "2004": {"side_a": "Gov AAA", "side_b": "Rebeldes", "intensity": "menor",
                             "participants": {"AAA": ["side_a", "location"]}},
                    "2012": {"side_a": "Gov AAA", "side_b": "Gov BBB", "intensity": "guerra (1.000+)",
                             "participants": {"AAA": ["side_a"], "BBB": ["side_b"]}},
                    "2025": {"side_a": "Gov AAA", "side_b": "Gov BBB", "intensity": "menor",
                             "participants": {"AAA": ["side_a"], "BBB": ["side_b"]}},
                }}),
    ]
    async with db.session() as s:
        for r in (wb, imf, facts):
            await store.apply_result(s, r)
    return db


async def test_no_future_data(kb_db):
    async with kb_db.session() as s:
        kb = KnowledgeBase(s)
        v = await kb.value("AAA", "gdp_usd", date(2004, 6, 1))
        assert isinstance(v, Unknown)  # el primer dato es de 2005: nunca se muestra antes
        v = await kb.value("AAA", "gdp_usd", date(2006, 6, 1))
        assert v.value == 110.0 and v.source_code == "WB_WDI" and not v.is_stale  # prioridad BM
        assert [a.source_code for a in v.alternatives] == ["IMF_WEO"]


async def test_stale_and_estimates(kb_db):
    async with kb_db.session() as s:
        kb = KnowledgeBase(s)
        # 2008: BM no tiene dato (último 2006); FMI tiene 2008 pero es estimación.
        v = await kb.value("AAA", "gdp_usd", date(2008, 3, 1))
        assert v.year == 2008 and v.is_estimate and v.source_code == "IMF_WEO"
        stale = [a for a in v.alternatives if a.source_code == "WB_WDI"][0]
        assert stale.is_stale and stale.stale_years == 2
        # 2009: ninguna fuente tiene 2009 -> el dato más reciente, marcado desactualizado
        v = await kb.value("AAA", "gdp_usd", date(2009, 3, 1))
        assert v.is_stale and v.year == 2008
        v = await kb.value("AAA", "inflation_pct", date(2007, 1, 1))
        assert v.value == 6.0 and v.source_code == "IMF_WEO"  # el BM no tiene 2007
        assert isinstance(await kb.value("BBB", "gdp_usd", date(2010, 1, 1)), Unknown)


async def test_series_never_exceeds_date(kb_db):
    async with kb_db.session() as s:
        series = await KnowledgeBase(s).series("AAA", "gdp_usd", date(2009, 1, 1))
    assert [p.year for p in series] == [2005, 2006]


async def test_leaders_at_date(kb_db):
    async with kb_db.session() as s:
        kb = KnowledgeBase(s)
        assert [f.title for f in (await kb.leaders("AAA", date(2007, 5, 31)))["head_of_state"]] == ["Presidenta Uno"]
        assert [f.title for f in (await kb.leaders("AAA", date(2007, 6, 1)))["head_of_state"]] == ["Presidente Dos"]
        assert (await kb.leaders("BBB", date(2007, 6, 1)))["head_of_state"] == []


async def test_conflicts_by_year(kb_db):
    async with kb_db.session() as s:
        kb = KnowledgeBase(s)
        c, note = await kb.conflicts("BBB", date(2004, 6, 1))
        assert c == [] and note is None  # BBB no participaba en 2004
        c, _ = await kb.conflicts("BBB", date(2012, 6, 1))
        assert c[0].title == "Gov AAA vs. Gov BBB" and c[0].roles == ["side_b"]
        c, _ = await kb.conflicts("AAA", date(2004, 6, 1))
        assert c[0].title == "Gov AAA vs. Rebeldes"
        c, note = await kb.conflicts("AAA", date(2026, 6, 1))
        assert c[0].is_projection and "2025" in note


async def test_reimport_is_idempotent(kb_db):
    from sqlalchemy import func, select

    from mach.models import Observation

    async with kb_db.session() as s:
        before = await s.scalar(select(func.count()).select_from(Observation))
    again = ImportResult("IMF_WEO", "test-imf", replaces_sources=["IMF_WEO"])
    again.observations = [obs("AAA", "gdp_usd", 2006, 112.0, src="IMF_WEO")]
    async with kb_db.session() as s:
        await store.apply_result(s, again)
        after = await s.scalar(select(func.count()).select_from(Observation))
        v = await KnowledgeBase(s).value("AAA", "gdp_usd", date(2006, 6, 1))
    assert after == before - 2  # las 3 filas previas del FMI se reemplazan por 1
    assert v.alternatives[0].value == 112.0


async def test_snapshot_roundtrip(kb_db, tmp_path):
    from mach.db import Database

    manifest = await snapshot.export_snapshot(kb_db, tmp_path)
    other = Database(f"sqlite+aiosqlite:///{tmp_path / 'other.db'}")
    await other.create_all()
    assert await snapshot.load_snapshot(other, tmp_path) is True
    assert await snapshot.load_snapshot(other, tmp_path) is False  # misma versión: no recarga
    async with other.session() as s:
        assert await snapshot.counts(s) == {k: v for k, v in manifest["tables"].items()}
        v = await KnowledgeBase(s).value("AAA", "gdp_usd", date(2006, 6, 1))
        assert v.value == 110.0
        c, _ = await KnowledgeBase(s).conflicts("BBB", date(2012, 1, 1))
        assert len(c) == 1
    await other.dispose()
    # exportar dos veces produce la misma versión (archivos reproducibles)
    assert (await snapshot.export_snapshot(kb_db, tmp_path))["version"] == manifest["version"]
