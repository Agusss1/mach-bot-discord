"""Banco Mundial: países (nombres en español) + WDI + WGI + SIPRI/IISS vía WDI."""

from __future__ import annotations

import logging

from mach.core.simtime import utcnow
from mach.knowledge.catalog import COVERAGE_END_YEAR, COVERAGE_START_YEAR, INDICATORS, SOURCES
from mach.knowledge.http import fetch_json
from mach.knowledge.records import CountryRec, ImportResult, ObservationRec

log = logging.getLogger(__name__)
API = "https://api.worldbank.org/v2"
WB_SOURCES = {"WB_WDI", "WB_WGI", "SIPRI_WB", "IISS_WB"}


def _countries(lang: str) -> list[dict]:
    data = fetch_json(f"{API}/{lang}/country?format=json&per_page=500")
    return [c for c in data[1] if c["region"]["id"] != "NA"]  # "NA" = agregados regionales


def fetch_countries() -> list[CountryRec]:
    es = {c["id"]: c for c in _countries("es")}
    en = {c["id"]: c for c in _countries("en")}
    out = []
    for iso3, c in en.items():
        ces = es.get(iso3, c)

        def _f(v):
            try:
                return float(v)
            except (TypeError, ValueError):
                return None

        out.append(
            CountryRec(
                iso3=iso3,
                iso2=c.get("iso2Code") or None,
                name_es=ces["name"],
                name_en=c["name"],
                region=ces["region"]["value"] or None,
                income_level=ces["incomeLevel"]["value"] or None,
                capital=c.get("capitalCity") or None,
                latitude=_f(c.get("latitude")),
                longitude=_f(c.get("longitude")),
                source_code="WB_WDI",
            )
        )
    return out


def fetch_series(series: str, wgi: bool) -> list[dict]:
    src = "source=3&" if wgi else ""
    url = (f"{API}/country/all/indicator/{series}?{src}format=json"
           f"&date={COVERAGE_START_YEAR}:{COVERAGE_END_YEAR}&per_page=20000")
    data = fetch_json(url)
    if len(data) < 2 or data[1] is None:
        raise RuntimeError(f"La serie {series} no devolvió datos: {data[0]}")
    return data[1]


def import_worldbank(known_countries: set[str] | None = None) -> ImportResult:
    retrieved = utcnow()
    result = ImportResult("WB_WDI", "worldbank", replaces_sources=sorted(WB_SOURCES))
    result.countries = fetch_countries()
    valid = {c.iso3 for c in result.countries}
    per_series = {}
    for ind in INDICATORS.values():
        for s in ind.series:
            if s.source not in WB_SOURCES:
                continue
            rows = fetch_series(s.series, wgi=s.source == "WB_WGI")
            n = 0
            for r in rows:
                iso3 = r.get("countryiso3code")
                if r["value"] is None or iso3 not in valid:
                    continue
                result.observations.append(
                    ObservationRec(
                        country_iso3=iso3,
                        indicator_code=ind.code,
                        year=int(r["date"]),
                        value=float(r["value"]) * s.scale,
                        unit=ind.unit,
                        source_code=s.source,
                        source_series=s.series,
                        retrieved_at=retrieved,
                        reliability=SOURCES[s.source].reliability,
                        is_estimate=False,
                        notes="Estimación modelada de la OIT" if s.series == "SL.UEM.TOTL.ZS" else None,
                    )
                )
                n += 1
            per_series[s.series] = n
            log.info("Banco Mundial %s: %d valores", s.series, n)
    result.details = {"countries": len(result.countries), "series": per_series}
    return result
