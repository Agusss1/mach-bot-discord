"""UCDP/PRIO Armed Conflict Dataset (descarga CSV oficial).

UCDP identifica países con códigos Gleditsch-Ward (GW). La correspondencia
GW → ISO3 se construye con la lista oficial de estados de Gleditsch y los
nombres del Banco Mundial; los códigos sin correspondencia se informan, no se
adivinan.
"""

from __future__ import annotations

import csv
import io
import logging
import re
import unicodedata
import zipfile
from collections import defaultdict
from datetime import date

from mach.core.simtime import utcnow
from mach.knowledge.catalog import COVERAGE_START_YEAR, FACT_ARMED_CONFLICT, SOURCES
from mach.knowledge.http import fetch_bytes
from mach.knowledge.records import FactRec, ImportResult

log = logging.getLogger(__name__)
UCDP_VERSION = "26.1"
UCDP_URL = f"https://ucdp.uu.se/downloads/ucdpprio/ucdp-prio-acd-{UCDP_VERSION.replace('.', '')}-csv.zip"
GW_STATES_URLS = [
    "http://ksgleditsch.com/data/iisystem.dat",
    "http://ksgleditsch.com/data/microstatessystem.dat",
]

# Nombres de la lista Gleditsch-Ward que no coinciden con los del Banco Mundial.
GW_NAME_TO_ISO3 = {
    "united states of america": "USA",
    "russia (soviet union)": "RUS",
    "iran (persia)": "IRN",
    "turkey (ottoman empire)": "TUR",
    "korea, people's republic of": "PRK",
    "korea, republic of": "KOR",
    "congo, democratic republic of (zaire)": "COD",
    "congo": "COG",
    "yemen (arab republic of yemen)": "YEM",
    "myanmar (burma)": "MMR",
    "cambodia (kampuchea)": "KHM",
    "sri lanka (ceylon)": "LKA",
    "vietnam, democratic republic of": "VNM",
    "zimbabwe (rhodesia)": "ZWE",
    "macedonia (former yugoslav republic of)": "MKD",
    "serbia": "SRB",
    "bosnia-herzegovina": "BIH",
    "tanzania/tanganyika": "TZA",
    "madagascar (malagasy)": "MDG",
    "burkina faso (upper volta)": "BFA",
    "cote d'ivoire": "CIV",
    "gambia": "GMB",
    "egypt": "EGY",
    "syria": "SYR",
    "laos": "LAO",
    "kyrgyz republic": "KGZ",
    "italy/sardinia": "ITA",
    "germany (prussia)": "DEU",
    "east timor": "TLS",
    "surinam": "SUR",
    "belarus (byelorussia)": "BLR",
    "kosovo": "XKX",
    "taiwan": "TWN",
    "bahamas": "BHS",
    "german federal republic": "DEU",
    "czech republic": "CZE",
    "slovakia": "SVK",
    "rumania": "ROU",
    "cote divoire": "CIV",
    "somalia": "SOM",
    # GW 345 cubre Yugoslavia / Serbia y Montenegro hasta 2006; UCDP lo usa para Serbia.
    "yugoslavia": "SRB",
}

INCOMPATIBILITY = {"1": "territorio", "2": "gobierno", "3": "gobierno y territorio"}
CONFLICT_TYPE = {"1": "extrasistémico", "2": "interestatal", "3": "interno", "4": "interno internacionalizado"}
INTENSITY = {"1": "menor (25-999 muertes/año)", "2": "guerra (1.000+ muertes/año)"}


def _norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower().strip()
    return re.sub(r"\s+", " ", s)


def build_gw_map(countries: dict[str, str]) -> tuple[dict[int, str], list[str]]:
    """countries: iso3 -> nombre en inglés (Banco Mundial)."""
    by_name = {_norm(n): iso for iso, n in countries.items()}
    raw = "\n".join(fetch_bytes(u).decode("latin-1") for u in GW_STATES_URLS)
    mapping: dict[int, str] = {}
    unmatched = []
    for line in raw.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        gw, name = int(parts[0]), parts[2].strip()
        key = _norm(name)
        iso = GW_NAME_TO_ISO3.get(key) or by_name.get(key)
        if iso is None:
            # Coincidencia por nombre sin paréntesis ("Iran (Persia)" -> "iran")
            base = re.sub(r"\s*\(.*?\)", "", key).strip()
            iso = by_name.get(base)
        if iso and iso in countries:
            mapping.setdefault(gw, iso)
        else:
            unmatched.append(f"{gw}:{name}")
    return mapping, unmatched


def _gw_list(value: str) -> list[int]:
    return [int(x) for x in re.findall(r"\d+", value or "")]


def import_ucdp(known_countries: set[str] | None = None, country_names: dict[str, str] | None = None) -> ImportResult:
    retrieved = utcnow()
    result = ImportResult("UCDP_ACD", "ucdp", replaces_sources=["UCDP_ACD"])
    gw_map, unmatched_states = build_gw_map(country_names or {})
    data = fetch_bytes(UCDP_URL)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        rows = list(csv.DictReader(io.TextIOWrapper(zf.open(name), encoding="utf-8-sig")))
    rows = [r for r in rows if int(r["year"]) >= COVERAGE_START_YEAR]
    last_year = max(int(r["year"]) for r in rows)

    by_conflict: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_conflict[r["conflict_id"]].append(r)

    unmapped_gw: set[int] = set()
    roles_fields = (("gwno_a", "side_a"), ("gwno_a_2nd", "side_a_ally"),
                    ("gwno_b", "side_b"), ("gwno_b_2nd", "side_b_ally"), ("gwno_loc", "location"))
    for cid, crs in by_conflict.items():
        crs.sort(key=lambda r: int(r["year"]))
        first, last = crs[0], crs[-1]
        first_year = int(first["year"])
        ep_start = first["start_date2"] or first["start_date"]
        start = date.fromisoformat(ep_start) if ep_start and ep_start[:4] == str(first_year) else date(first_year, 1, 1)
        if last["ep_end"] == "1" and last["ep_end_date"]:
            end, precision = date.fromisoformat(last["ep_end_date"]), "day"
        elif int(last["year"]) >= last_year:
            end, precision = None, "year"  # activo en el último año cubierto
        else:
            end, precision = date(int(last["year"]), 12, 31), "year"

        # Participantes y contrapartes cambian año a año: se guardan por año.
        years: dict[str, dict] = {}
        all_countries: list[tuple[str, str]] = []
        for r in crs:
            participants: dict[str, list[str]] = {}
            for field_, role in roles_fields:
                for gw in _gw_list(r[field_]):
                    iso = gw_map.get(gw)
                    if iso is None:
                        unmapped_gw.add(gw)
                        continue
                    participants.setdefault(iso, [])
                    if role not in participants[iso]:
                        participants[iso].append(role)
                    if (iso, role) not in all_countries:
                        all_countries.append((iso, role))
            years[r["year"]] = {
                "intensity": INTENSITY.get(r["intensity_level"], r["intensity_level"]),
                "side_a": r["side_a"],
                "side_b": r["side_b"],
                "side_a_2nd": r["side_a_2nd"] or None,
                "side_b_2nd": r["side_b_2nd"] or None,
                "participants": participants,
            }
        target = last["territory_name"] or "control del gobierno"
        result.facts.append(
            FactRec(
                kind=FACT_ARMED_CONFLICT,
                title=f"{last['side_a']} vs. {last['side_b']} ({target})",
                start_date=start,
                end_date=end,
                date_precision=precision,
                source_code="UCDP_ACD",
                external_id=f"ucdp-acd:{cid}",
                retrieved_at=retrieved,
                reliability=SOURCES["UCDP_ACD"].reliability,
                countries=all_countries,
                attributes={
                    "conflict_id": cid,
                    "location": last["location"],
                    "territory": last["territory_name"] or None,
                    "incompatibility": INCOMPATIBILITY.get(last["incompatibility"], last["incompatibility"]),
                    "type": CONFLICT_TYPE.get(last["type_of_conflict"], last["type_of_conflict"]),
                    "years": years,
                    "coverage_end_year": last_year,
                    "ucdp_version": UCDP_VERSION,
                },
            )
        )
    result.details = {
        "conflicts": len(result.facts),
        "coverage_end_year": last_year,
        "unmapped_gw_codes": sorted(unmapped_gw),
        "gw_states_unmatched": len(unmatched_states),
    }
    log.info("UCDP: %d conflictos desde %d; GW sin mapear: %s", len(result.facts), COVERAGE_START_YEAR, sorted(unmapped_gw))
    return result
