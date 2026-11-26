"""Catálogo de fuentes e indicadores.

Un *indicador* es un concepto (p. ej. "inflación"). Cada concepto puede
alimentarse de varias series de distintas fuentes; el orden de ``series`` es la
prioridad de fuente al consultar. Todas las series fueron verificadas contra la
API oficial correspondiente.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SourceDef:
    code: str
    name: str
    publisher: str
    url: str
    license: str
    reliability: str  # alta | media | baja
    notes: str = ""


@dataclass(frozen=True)
class SeriesDef:
    source: str
    series: str
    scale: float = 1.0  # multiplicador para llevar a la unidad del indicador


@dataclass(frozen=True)
class IndicatorDef:
    code: str
    domain: str
    name_es: str
    unit: str
    series: tuple[SeriesDef, ...]
    description: str = ""


SOURCES: dict[str, SourceDef] = {
    s.code: s
    for s in [
        SourceDef("WB_WDI", "World Development Indicators", "Banco Mundial",
                  "https://data.worldbank.org", "CC BY 4.0", "alta"),
        SourceDef("WB_WGI", "Worldwide Governance Indicators", "Banco Mundial",
                  "https://www.worldbank.org/en/publication/worldwide-governance-indicators", "CC BY 4.0", "media",
                  "Índices compuestos basados en percepciones; incluyen intervalo de confianza."),
        SourceDef("SIPRI_WB", "SIPRI Military Expenditure (vía Banco Mundial)", "SIPRI",
                  "https://www.sipri.org/databases/milex", "CC BY 4.0 (distribución Banco Mundial)", "alta",
                  "Datos de SIPRI distribuidos por la API del Banco Mundial."),
        SourceDef("IISS_WB", "The Military Balance (vía Banco Mundial)", "IISS",
                  "https://www.iiss.org/publications/the-military-balance", "CC BY 4.0 (distribución Banco Mundial)", "media",
                  "Personal de las fuerzas armadas; la serie del Banco Mundial termina en 2020."),
        SourceDef("IMF_WEO", "World Economic Outlook", "Fondo Monetario Internacional",
                  "https://www.imf.org/external/datamapper", "Uso libre con atribución", "alta",
                  "Los años recientes pueden ser estimaciones o proyecciones del FMI."),
        SourceDef("WIKIDATA", "Wikidata", "Wikimedia Foundation",
                  "https://www.wikidata.org", "CC0", "media",
                  "Base colaborativa; cargos y fechas pueden tener errores u omisiones."),
        SourceDef("UCDP_ACD", "UCDP/PRIO Armed Conflict Dataset", "Uppsala Conflict Data Program",
                  "https://ucdp.uu.se/downloads/", "CC BY 4.0", "alta",
                  "Conflictos con al menos 25 muertes en combate por año; datos anuales."),
    ]
}

_WB = "WB_WDI"
_IMF = "IMF_WEO"


def _ind(code, domain, name, unit, *series, description=""):
    return IndicatorDef(code, domain, name, unit, tuple(series), description)


INDICATORS: dict[str, IndicatorDef] = {
    i.code: i
    for i in [
        # Economía
        _ind("gdp_usd", "economy", "PIB (US$ corrientes)", "USD",
             SeriesDef(_WB, "NY.GDP.MKTP.CD"), SeriesDef(_IMF, "NGDPD", 1e9)),
        _ind("gdp_per_capita_usd", "economy", "PIB per cápita (US$ corrientes)", "USD",
             SeriesDef(_WB, "NY.GDP.PCAP.CD"), SeriesDef(_IMF, "NGDPDPC")),
        _ind("gdp_growth_pct", "economy", "Crecimiento del PIB real", "%",
             SeriesDef(_WB, "NY.GDP.MKTP.KD.ZG"), SeriesDef(_IMF, "NGDP_RPCH")),
        _ind("inflation_pct", "economy", "Inflación (precios al consumidor)", "%",
             SeriesDef(_WB, "FP.CPI.TOTL.ZG"), SeriesDef(_IMF, "PCPIPCH")),
        _ind("unemployment_pct", "economy", "Desempleo", "% fuerza laboral",
             SeriesDef(_IMF, "LUR"), SeriesDef(_WB, "SL.UEM.TOTL.ZS"),
             description="La serie del Banco Mundial es una estimación modelada de la OIT."),
        _ind("gov_debt_pct_gdp", "economy", "Deuda pública bruta", "% PIB",
             SeriesDef(_IMF, "GGXWDG_NGDP")),
        _ind("gov_balance_pct_gdp", "economy", "Resultado fiscal del gobierno general", "% PIB",
             SeriesDef(_IMF, "GGXCNL_NGDP")),
        _ind("gov_revenue_pct_gdp", "economy", "Ingresos del gobierno central (sin donaciones)", "% PIB",
             SeriesDef(_WB, "GC.REV.XGRT.GD.ZS")),
        _ind("gov_expense_pct_gdp", "economy", "Gasto del gobierno central", "% PIB",
             SeriesDef(_WB, "GC.XPN.TOTL.GD.ZS")),
        _ind("current_account_pct_gdp", "economy", "Cuenta corriente", "% PIB",
             SeriesDef(_IMF, "BCA_NGDPD")),
        _ind("exports_usd", "economy", "Exportaciones de bienes y servicios", "USD",
             SeriesDef(_WB, "NE.EXP.GNFS.CD")),
        _ind("imports_usd", "economy", "Importaciones de bienes y servicios", "USD",
             SeriesDef(_WB, "NE.IMP.GNFS.CD")),
        _ind("industry_pct_gdp", "economy", "Industria (incl. construcción)", "% PIB",
             SeriesDef(_WB, "NV.IND.TOTL.ZS")),
        _ind("manufacturing_pct_gdp", "economy", "Manufactura", "% PIB",
             SeriesDef(_WB, "NV.IND.MANF.ZS")),
        _ind("resource_rents_pct_gdp", "economy", "Rentas de recursos naturales", "% PIB",
             SeriesDef(_WB, "NY.GDP.TOTL.RT.ZS")),
        _ind("oil_rents_pct_gdp", "economy", "Rentas del petróleo", "% PIB",
             SeriesDef(_WB, "NY.GDP.PETR.RT.ZS")),
        # Energía
        _ind("energy_use_per_capita", "energy", "Uso de energía per cápita", "kg equiv. petróleo",
             SeriesDef(_WB, "EG.USE.PCAP.KG.OE")),
        _ind("energy_imports_pct", "energy", "Importaciones netas de energía", "% del uso",
             SeriesDef(_WB, "EG.IMP.CONS.ZS"), description="Valores negativos = exportador neto."),
        _ind("electricity_access_pct", "energy", "Acceso a electricidad", "% población",
             SeriesDef(_WB, "EG.ELC.ACCS.ZS")),
        # Fuerzas armadas
        _ind("milex_usd", "military", "Gasto militar", "USD", SeriesDef("SIPRI_WB", "MS.MIL.XPND.CD")),
        _ind("milex_pct_gdp", "military", "Gasto militar", "% PIB", SeriesDef("SIPRI_WB", "MS.MIL.XPND.GD.ZS")),
        _ind("milex_pct_gov", "military", "Gasto militar", "% gasto público", SeriesDef("SIPRI_WB", "MS.MIL.XPND.ZS")),
        _ind("armed_forces_personnel", "military", "Personal de las fuerzas armadas", "personas",
             SeriesDef("IISS_WB", "MS.MIL.TOTL.P1"),
             description="Incluye fuerzas paramilitares si su entrenamiento y organización son militares."),
        _ind("armed_forces_pct_labor", "military", "Personal militar", "% fuerza laboral",
             SeriesDef("IISS_WB", "MS.MIL.TOTL.TF.ZS")),
        # Demografía y geografía
        _ind("population", "demography", "Población", "personas", SeriesDef(_WB, "SP.POP.TOTL")),
        _ind("urban_pct", "demography", "Población urbana", "% población", SeriesDef(_WB, "SP.URB.TOTL.IN.ZS")),
        _ind("surface_km2", "geography", "Superficie", "km²", SeriesDef(_WB, "AG.SRF.TOTL.K2")),
        # Infraestructura
        _ind("rail_km", "infrastructure", "Red ferroviaria", "km", SeriesDef(_WB, "IS.RRS.TOTL.KM")),
        _ind("port_teu", "infrastructure", "Tráfico portuario de contenedores", "TEU", SeriesDef(_WB, "IS.SHP.GOOD.TU")),
        _ind("air_departures", "infrastructure", "Despegues de aerolíneas registradas", "vuelos",
             SeriesDef(_WB, "IS.AIR.DPRT")),
        # Gobernanza (0-100, mayor = mejor)
        _ind("wgi_political_stability", "governance", "Estabilidad política y ausencia de violencia", "puntaje 0-100",
             SeriesDef("WB_WGI", "GOV_WGI_PV.SC")),
        _ind("wgi_government_effectiveness", "governance", "Efectividad del gobierno", "puntaje 0-100",
             SeriesDef("WB_WGI", "GOV_WGI_GE.SC")),
        _ind("wgi_rule_of_law", "governance", "Estado de derecho", "puntaje 0-100",
             SeriesDef("WB_WGI", "GOV_WGI_RL.SC")),
        _ind("wgi_control_of_corruption", "governance", "Control de la corrupción", "puntaje 0-100",
             SeriesDef("WB_WGI", "GOV_WGI_CC.SC")),
        _ind("wgi_regulatory_quality", "governance", "Calidad regulatoria", "puntaje 0-100",
             SeriesDef("WB_WGI", "GOV_WGI_RQ.SC")),
        _ind("wgi_voice_accountability", "governance", "Voz y rendición de cuentas", "puntaje 0-100",
             SeriesDef("WB_WGI", "GOV_WGI_VA.SC")),
    ]
}

DOMAIN_LABELS_ES = {
    "economy": "Economía",
    "energy": "Energía",
    "military": "Fuerzas armadas",
    "demography": "Demografía",
    "geography": "Geografía",
    "infrastructure": "Infraestructura",
    "governance": "Gobernanza",
}

# Hechos históricos
FACT_HEAD_OF_STATE = "head_of_state"
FACT_HEAD_OF_GOVERNMENT = "head_of_government"
FACT_ARMED_CONFLICT = "armed_conflict"

COVERAGE_START_YEAR = 2000
COVERAGE_END_YEAR = 2026


def source_priority(indicator: str) -> list[str]:
    return [s.source for s in INDICATORS[indicator].series]
