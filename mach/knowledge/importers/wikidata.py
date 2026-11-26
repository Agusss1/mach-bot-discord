"""Wikidata: jefes de Estado y de Gobierno con fechas de inicio y fin (2000-2026).

Usa la propiedad "cargo del jefe de Estado/Gobierno" del país (P1906/P1313) y las
declaraciones "cargo ocupado" (P39) de cada persona con sus calificadores de
inicio (P580) y fin (P582). Solo se importan mandatos con fecha de inicio.
"""

from __future__ import annotations

import logging
from datetime import date

from mach.core.simtime import utcnow
from mach.knowledge.catalog import FACT_HEAD_OF_GOVERNMENT, FACT_HEAD_OF_STATE, SOURCES
from mach.knowledge.http import sparql
from mach.knowledge.records import FactRec, ImportResult

log = logging.getLogger(__name__)
ENDPOINT = "https://query.wikidata.org/sparql"

ROLES = {
    FACT_HEAD_OF_STATE: ("P1906", "Jefe de Estado"),
    FACT_HEAD_OF_GOVERNMENT: ("P1313", "Jefe de Gobierno"),
}

QUERY = """SELECT ?iso ?office ?officeLabel ?person ?personLabel ?start ?end ?stmt WHERE {{
  ?country wdt:P298 ?iso ; wdt:{prop} ?office .
  ?person p:P39 ?stmt . ?stmt ps:P39 ?office ; pq:P580 ?start .
  OPTIONAL {{ ?stmt pq:P582 ?end }}
  FILTER(?start <= "2026-12-31T00:00:00Z"^^xsd:dateTime)
  FILTER(!BOUND(?end) || ?end >= "2000-01-01T00:00:00Z"^^xsd:dateTime)
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "es,en". }}
}}"""


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:  # fechas con año/mes 00 o fuera de rango
        return None


def _qid(uri: str) -> str:
    return uri.rsplit("/", 1)[-1]


def import_wikidata(known_countries: set[str] | None = None) -> ImportResult:
    retrieved = utcnow()
    result = ImportResult("WIKIDATA", "wikidata", replaces_sources=["WIKIDATA"])
    known = set(known_countries or ())
    counts = {}
    for kind, (prop, label) in ROLES.items():
        rows = sparql(ENDPOINT, QUERY.format(prop=prop))
        seen = set()
        n = 0
        for r in rows:
            iso3 = r["iso"]["value"]
            if known and iso3 not in known:
                continue
            stmt = r["stmt"]["value"].rsplit("/", 1)[-1]
            key = f"{kind}:{stmt}"
            if key in seen:
                continue
            seen.add(key)
            start = _parse_date(r["start"]["value"])
            end = _parse_date(r.get("end", {}).get("value"))
            if start is None:
                continue
            person = r["personLabel"]["value"]
            if person.startswith("Q") and person[1:].isdigit():
                continue  # sin etiqueta legible
            result.facts.append(
                FactRec(
                    kind=kind,
                    title=person,
                    start_date=start,
                    end_date=end,
                    source_code="WIKIDATA",
                    external_id=key,
                    retrieved_at=retrieved,
                    reliability=SOURCES["WIKIDATA"].reliability,
                    countries=[(iso3, kind)],
                    attributes={
                        "role": label,
                        "office": r.get("officeLabel", {}).get("value"),
                        "office_qid": _qid(r["office"]["value"]),
                        "person_qid": _qid(r["person"]["value"]),
                    },
                )
            )
            n += 1
        counts[kind] = n
        log.info("Wikidata %s: %d mandatos", kind, n)
    result.details = {"facts": counts}
    return result
