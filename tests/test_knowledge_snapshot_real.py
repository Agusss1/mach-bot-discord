"""Verificaciones contra el snapshot real del repositorio (hechos históricos conocidos)."""

from datetime import date

import pytest

from mach.bot.ui import knowledge_embeds as kemb
from mach.knowledge import snapshot
from mach.knowledge.catalog import INDICATORS
from mach.knowledge.query import KnowledgeBase

pytestmark = pytest.mark.skipif(snapshot.read_manifest() is None, reason="sin snapshot")


@pytest.fixture(scope="module")
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def real(db):
    await snapshot.load_snapshot(db)
    return db


def _names(facts):
    return {f.title for f in facts}


async def test_known_historical_facts(real):
    async with real.session() as s:
        kb = KnowledgeBase(s)
        # Argentina, diciembre de 2001: Ramón Puerta asumió el 21/12 y Rodríguez Saá el 23/12.
        assert "Ramón Puerta" in _names((await kb.leaders("ARG", date(2001, 12, 22)))["head_of_state"])
        assert "Adolfo Rodríguez Saá" in _names((await kb.leaders("ARG", date(2001, 12, 25)))["head_of_state"])
        assert "Angela Merkel" in _names((await kb.leaders("DEU", date(2014, 6, 15)))["head_of_government"])
        # Colombia: conflicto con las FARC activo en 2005
        c, _ = await kb.conflicts("COL", date(2005, 1, 1))
        assert any("FARC" in x.title for x in c)
        # Rusia-Ucrania con intensidad de guerra en 2022
        c, _ = await kb.conflicts("UKR", date(2022, 6, 1))
        assert any("Russia" in x.title and "guerra" in x.intensity for x in c)
        # Sin anacronismos: en 2008 no hay ningún dato de períodos posteriores
        for ind in INDICATORS:
            v = await kb.value("BRA", ind, date(2008, 7, 1))
            if hasattr(v, "period_start"):
                assert v.period_start <= date(2008, 7, 1)


async def test_profile_embeds_fit_discord_limits(real):
    async with real.session() as s:
        kb = KnowledgeBase(s)
        countries = [c.iso3 for c in await kb.find_countries("", limit=300)]
    assert len(countries) >= 200
    for iso3 in ["ARG", "USA", "CHN", "RUS", "UKR", "NGA", "IND", "COD", "SYR", "TUV"]:
        for at in (date(2000, 1, 1), date(2014, 6, 15), date(2026, 11, 25)):
            for section in kemb.SECTIONS:
                _, inds = kemb.SECTIONS[section]
                async with real.session() as s:
                    kb = KnowledgeBase(s)
                    country = await kb.get_country(iso3)
                    e = kemb.profile_embed(country, at, section, await kb.values(iso3, inds, at),
                                           await kb.leaders(iso3, at), await kb.conflicts(iso3, at))
                assert len(e) <= 6000, (iso3, at, section, len(e))
                assert all(len(f.value) <= 1024 and len(f.name) <= 256 for f in e.fields)


def test_number_format():
    assert kemb.format_value(526_319_673_731, "USD") == "US$ 526,3 mil millones"
    assert kemb.format_value(5.05e12, "USD") == "US$ 5,05 billones"
    assert kemb.format_value(105_650, "personas", "armed_forces_personnel") == "105.650 efectivos"
    assert kemb.format_value(46_234_830, "personas", "population") == "46,2 millones"
    assert kemb.format_value(4.25, "% PIB") == "4,2 % del PIB" or kemb.format_value(4.25, "% PIB") == "4,3 % del PIB"
