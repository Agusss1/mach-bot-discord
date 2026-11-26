"""FMI - World Economic Outlook (API DataMapper)."""

from __future__ import annotations

import logging

from mach.core.simtime import utcnow
from mach.knowledge.catalog import COVERAGE_END_YEAR, COVERAGE_START_YEAR, INDICATORS, SOURCES
from mach.knowledge.http import fetch_json
from mach.knowledge.records import CountryRec, ImportResult, ObservationRec

log = logging.getLogger(__name__)
API = "https://www.imf.org/external/datamapper/api/v1"
# Códigos del FMI que difieren de ISO 3166-1 alfa-3 / Banco Mundial.
IMF_TO_ISO3 = {"UVK": "XKX"}
# Países que el FMI cubre y el Banco Mundial no.
EXTRA_NAMES_ES = {"TWN": "Taiwán"}


def import_imf(known_countries: set[str] | None = None) -> ImportResult:
    """``known_countries``: ISO3 de países ya registrados (para descartar agregados)."""
    retrieved = utcnow()
    result = ImportResult("IMF_WEO", "imf", replaces_sources=["IMF_WEO"])
    imf_countries = fetch_json(f"{API}/countries")["countries"]
    known = set(known_countries or ())
    for code, meta in imf_countries.items():
        iso3 = IMF_TO_ISO3.get(code, code)
        if iso3 not in known and code in EXTRA_NAMES_ES:
            label = (meta or {}).get("label") or code
            result.countries.append(
                CountryRec(iso3, None, EXTRA_NAMES_ES[code], label, None, None, None, None, None, "IMF_WEO")
            )
            known.add(iso3)
    current_year = retrieved.year
    per_series = {}
    for ind in INDICATORS.values():
        for s in ind.series:
            if s.source != "IMF_WEO":
                continue
            values = fetch_json(f"{API}/{s.series}")["values"].get(s.series, {})
            n = 0
            for code, by_year in values.items():
                iso3 = IMF_TO_ISO3.get(code, code)
                if iso3 not in known:
                    continue  # agregados regionales u economías no registradas
                for year_s, v in by_year.items():
                    year = int(year_s)
                    if v is None or not COVERAGE_START_YEAR <= year <= COVERAGE_END_YEAR:
                        continue
                    estimate = year >= current_year - 1
                    result.observations.append(
                        ObservationRec(
                            country_iso3=iso3, indicator_code=ind.code, year=year,
                            value=float(v) * s.scale, unit=ind.unit,
                            source_code="IMF_WEO", source_series=s.series, retrieved_at=retrieved,
                            reliability=SOURCES["IMF_WEO"].reliability if not estimate else "media",
                            is_estimate=estimate,
                            notes="Puede ser estimación o proyección del FMI" if estimate else None,
                        )
                    )
                    n += 1
            per_series[s.series] = n
            log.info("FMI %s: %d valores", s.series, n)
    result.details = {"series": per_series, "extra_countries": [c.iso3 for c in result.countries]}
    return result
