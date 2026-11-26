"""Presentación de la base histórica en Discord."""

from __future__ import annotations

from datetime import date

import discord

from mach.bot.ui.embeds import COLOR_MAIN, _footer
from mach.core.simtime import format_sim_date
from mach.knowledge.catalog import FACT_HEAD_OF_GOVERNMENT, FACT_HEAD_OF_STATE, INDICATORS
from mach.knowledge.query import ConflictView, DataPoint, FactView, Unknown
from mach.models import Country

SOURCE_SHORT = {
    "WB_WDI": "BM", "WB_WGI": "BM-WGI", "SIPRI_WB": "SIPRI", "IISS_WB": "IISS",
    "IMF_WEO": "FMI", "WIKIDATA": "Wikidata", "UCDP_ACD": "UCDP",
}
PCT_SUFFIX = {
    "%": "", "% PIB": " del PIB", "% fuerza laboral": " de la fuerza laboral", "% población": " de la población",
    "% del uso": " del uso", "% gasto público": " del gasto público",
}
ROLE_ES = {
    "side_a": "parte principal", "side_b": "parte principal", "side_a_ally": "participación secundaria",
    "side_b_ally": "participación secundaria", "location": "en su territorio",
}

SECTIONS = {
    "resumen": ("Resumen", ["population", "surface_km2", "gdp_usd", "gdp_per_capita_usd", "gdp_growth_pct",
                            "inflation_pct", "milex_usd", "armed_forces_personnel"]),
    "economia": ("Economía", ["gdp_usd", "gdp_per_capita_usd", "gdp_growth_pct", "inflation_pct", "unemployment_pct",
                              "gov_debt_pct_gdp", "gov_balance_pct_gdp", "gov_revenue_pct_gdp", "gov_expense_pct_gdp",
                              "current_account_pct_gdp", "exports_usd", "imports_usd", "industry_pct_gdp",
                              "manufacturing_pct_gdp", "resource_rents_pct_gdp", "oil_rents_pct_gdp"]),
    "militar": ("Fuerzas armadas", ["milex_usd", "milex_pct_gdp", "milex_pct_gov", "armed_forces_personnel",
                                    "armed_forces_pct_labor"]),
    "politica": ("Política y conflictos", ["wgi_political_stability", "wgi_government_effectiveness",
                                           "wgi_rule_of_law", "wgi_control_of_corruption", "wgi_regulatory_quality",
                                           "wgi_voice_accountability"]),
    "infra": ("Infraestructura y energía", ["urban_pct", "rail_km", "port_teu", "air_departures",
                                            "energy_use_per_capita", "energy_imports_pct", "electricity_access_pct"]),
}


def num(v: float, decimals: int = 0) -> str:
    s = f"{v:,.{decimals}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


def format_value(value: float, unit: str, indicator: str | None = None) -> str:
    if unit == "USD":
        a = abs(value)
        if a >= 1e12:
            return f"US$ {num(value / 1e12, 2)} billones"
        if a >= 1e9:
            return f"US$ {num(value / 1e9, 1)} mil millones"
        if a >= 1e6:
            return f"US$ {num(value / 1e6, 1)} millones"
        return f"US$ {num(value, 0)}"
    if unit in PCT_SUFFIX:
        return f"{num(value, 1)} %{PCT_SUFFIX[unit]}"
    if unit == "personas":
        if indicator == "armed_forces_personnel":
            return f"{num(value)} efectivos"
        return f"{num(value / 1e6, 1)} millones" if value >= 1e6 else f"{num(value)} habitantes"
    if unit == "puntaje 0-100":
        return f"{num(value, 0)}/100"
    return f"{num(value)} {unit}"


def point_line(p: DataPoint | Unknown, label: str | None = None) -> str:
    name = label or p.name_es
    if isinstance(p, Unknown):
        return f"**{name}:** *Sin datos*"
    marks = []
    if p.is_estimate:
        marks.append("≈ estimación")
    if p.is_stale:
        marks.append(f"⚠️ último dato {p.year}")
    meta = f"{p.year} · {SOURCE_SHORT.get(p.source_code, p.source_code)}"
    extra = f" ({', '.join(marks)})" if marks else ""
    return f"**{name}:** {format_value(p.value, p.unit, p.indicator)} · `{meta}`{extra}"


def _label(ind: str) -> str:
    i = INDICATORS[ind]
    if ind in ("milex_pct_gdp", "milex_pct_gov"):
        return "Gasto militar"
    return i.name_es


def leaders_lines(leaders: dict[str, list[FactView]]) -> list[str]:
    hos = leaders.get(FACT_HEAD_OF_STATE, [])
    hog = leaders.get(FACT_HEAD_OF_GOVERNMENT, [])
    lines = []
    hos_names = {f.title for f in hos}
    hog_names = {f.title for f in hog}
    if hos_names and hos_names == hog_names:
        for f in hos:
            lines.append(f"**Jefe de Estado y de Gobierno:** {f.title} · desde {format_sim_date(f.start_date)}")
    else:
        for f in hos:
            lines.append(f"**Jefe de Estado:** {f.title} · desde {format_sim_date(f.start_date)}")
        for f in hog:
            lines.append(f"**Jefe de Gobierno:** {f.title} · desde {format_sim_date(f.start_date)}")
    if not lines:
        lines.append("**Gobierno:** *Sin datos de mandatarios para esta fecha*")
    return lines


def conflict_lines(conflicts: list[ConflictView], note: str | None, limit: int = 8) -> list[str]:
    if not conflicts:
        lines = ["Sin participación en conflictos armados registrados por UCDP ese año."]
    else:
        lines = []
        for c in conflicts[:limit]:
            roles = ", ".join(dict.fromkeys(ROLE_ES.get(r, r) for r in c.roles))
            icon = "🔴" if "guerra" in c.intensity else "🟠"
            lines.append(f"{icon} {c.title[:120]} — *{c.intensity}*; {roles}")
        if len(conflicts) > limit:
            lines.append(f"… y {len(conflicts) - limit} más")
    if note:
        lines.append(f"⚠️ {note}")
    return lines


def profile_embed(
    country: Country, at: date, section: str, values: dict[str, DataPoint | Unknown],
    leaders: dict[str, list[FactView]] | None = None,
    conflicts: tuple[list[ConflictView], str | None] | None = None,
) -> discord.Embed:
    title, indicators = SECTIONS[section]
    e = discord.Embed(
        title=f"MACH | {country.name_es.upper()} — {title}",
        color=COLOR_MAIN,
        description=f"Datos históricos vigentes al **{format_sim_date(at)}** (fecha de la partida). "
                    f"No se muestran datos posteriores.",
    )
    if country.iso2 and len(country.iso2) == 2 and country.iso2.isalpha():
        e.set_thumbnail(url=f"https://flagcdn.com/w80/{country.iso2.lower()}.png")
    if section == "resumen":
        geo = []
        if country.capital:
            geo.append(f"**Capital:** {country.capital}")
        if country.region:
            geo.append(f"**Región:** {country.region}")
        if geo:
            e.add_field(name="🌍 País", value="\n".join(geo), inline=False)
        if leaders is not None:
            e.add_field(name="🏛️ Gobierno", value="\n".join(leaders_lines(leaders))[:1024], inline=False)
        e.add_field(name="📊 Indicadores clave",
                    value="\n".join(point_line(values[i], _label(i)) for i in indicators)[:1024], inline=False)
        if conflicts is not None:
            cs, note = conflicts
            e.add_field(name="⚔️ Conflictos armados", value="\n".join(conflict_lines(cs, note, 3))[:1024], inline=False)
    else:
        lines = [point_line(values[i], _label(i) + (" (% PIB)" if i == "milex_pct_gdp" else
                                                    " (% gasto público)" if i == "milex_pct_gov" else ""))
                 for i in indicators]
        chunk, chunks = [], []
        for line in lines:
            if sum(len(x) + 1 for x in chunk) + len(line) > 1000:
                chunks.append(chunk)
                chunk = []
            chunk.append(line)
        if chunk:
            chunks.append(chunk)
        label = "📊 Gobernanza (Banco Mundial, 0-100: mayor es mejor)" if section == "politica" else "📊 Indicadores"
        for n, ch in enumerate(chunks):
            e.add_field(name=label if n == 0 else "​", value="\n".join(ch), inline=False)
        if section == "politica":
            if leaders is not None:
                e.add_field(name="🏛️ Gobierno", value="\n".join(leaders_lines(leaders))[:1024], inline=False)
            if conflicts is not None:
                cs, note = conflicts
                e.add_field(name="⚔️ Conflictos armados (UCDP)", value="\n".join(conflict_lines(cs, note))[:1024],
                            inline=False)
        if section == "militar":
            e.add_field(
                name="ℹ️ Alcance",
                value="Las fuentes abiertas estructuradas cubren gasto y personal. El inventario de equipamiento "
                      "(blindados, aviación, flota) todavía no está cargado: MACH no lo inventa.",
                inline=False,
            )
    e.add_field(
        name="Leyenda",
        value="`año · fuente` · ≈ estimación · ⚠️ dato desactualizado · *Sin datos* = no hay información verificable",
        inline=False,
    )
    return _footer(e, "Datos históricos reales: todavía no reflejan cambios ocurridos en la partida")


def datapoint_embed(country: Country, at: date, point: DataPoint | Unknown, series: list[DataPoint]) -> discord.Embed:
    ind = INDICATORS[point.indicator]
    e = discord.Embed(title=f"MACH | {country.name_es} — {ind.name_es}", color=COLOR_MAIN,
                      description=f"Consulta al **{format_sim_date(at)}** · unidad: {ind.unit}")
    if isinstance(point, Unknown):
        e.add_field(name="Resultado", value=f"*Sin datos.* {point.reason}", inline=False)
    else:
        e.add_field(name="Valor", value=point_line(point, ind.name_es), inline=False)
        meta = [
            f"**Fuente:** {point.source_name}",
            f"**Serie original:** `{point.source_series}`",
            f"**Período:** {format_sim_date(point.period_start)} – {format_sim_date(point.period_end)}",
            f"**Confiabilidad:** {point.reliability}",
            f"**Consultado:** {format_sim_date(point.retrieved_at.date())}",
        ]
        if point.notes:
            meta.append(f"**Nota:** {point.notes}")
        e.add_field(name="Procedencia", value="\n".join(meta), inline=False)
        if point.alternatives:
            e.add_field(name="Otras fuentes", value="\n".join(point_line(a, SOURCE_SHORT.get(a.source_code, a.source_code))
                                                              for a in point.alternatives), inline=False)
    if series:
        e.add_field(name="Evolución (hasta la fecha de la partida)",
                    value="\n".join(f"`{p.year}` {format_value(p.value, p.unit, p.indicator)}"
                                    + (" ≈" if p.is_estimate else "") for p in series)[:1024], inline=False)
    if ind.description:
        e.add_field(name="Definición", value=ind.description, inline=False)
    return _footer(e)


def sources_embed(rows) -> discord.Embed:
    e = discord.Embed(title="MACH | FUENTES DE LA BASE HISTÓRICA", color=COLOR_MAIN,
                      description="Toda la información histórica proviene de estas fuentes. "
                                  "Cada dato conserva su fuente, serie, fecha de consulta y confiabilidad.")
    for src, n, last in rows:
        status = f"{num(n)} registros · consultado {format_sim_date(last.date())}" if n and last else \
            "⚠️ Sin datos importados todavía"
        e.add_field(
            name=f"{src.publisher} — {src.name}",
            value=f"{status}\nConfiabilidad: {src.reliability} · Licencia: {src.license}\n{src.url}"
                  + (f"\n*{src.notes}*" if src.notes else ""),
            inline=False,
        )
    return _footer(e)
