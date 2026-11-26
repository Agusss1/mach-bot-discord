"""/pais y /fuentes: consulta de la base histórica a la fecha de la partida."""

from __future__ import annotations

from datetime import date

import discord
from discord import app_commands
from discord.ext import commands

from mach.bot.cogs.common import authorize
from mach.bot.perms import Level, level_of
from mach.bot.ui import knowledge_embeds as kemb
from mach.core import simtime
from mach.core.enums import SimulationStatus
from mach.core.errors import MachError, ValidationError
from mach.knowledge.catalog import DOMAIN_LABELS_ES, INDICATORS
from mach.knowledge.query import KnowledgeBase


def game_date(clock) -> date:
    return clock.start_date if clock.status_enum is SimulationStatus.SETUP else clock.current_date


async def build_profile(bot, iso3: str, at: date, section: str):
    _, indicators = kemb.SECTIONS[section]
    async with bot.db.session() as s:
        kb = KnowledgeBase(s)
        country = await kb.get_country(iso3)
        if country is None:
            raise MachError("País no encontrado en la base histórica.")
        values = await kb.values(iso3, indicators, at)
        leaders = await kb.leaders(iso3, at) if section in ("resumen", "politica") else None
        conflicts = await kb.conflicts(iso3, at) if section in ("resumen", "politica") else None
    return kemb.profile_embed(country, at, section, values, leaders, conflicts)


class ProfileView(discord.ui.View):
    def __init__(self, bot, iso3: str, at: date, section: str = "resumen") -> None:
        super().__init__(timeout=600)
        self.bot, self.iso3, self.at = bot, iso3, at
        for key, (label, _) in kemb.SECTIONS.items():
            btn = discord.ui.Button(
                label=label, custom_id=f"profile:{key}",
                style=discord.ButtonStyle.primary if key == section else discord.ButtonStyle.secondary,
            )
            btn.callback = self._make_cb(key)
            self.add_item(btn)

    def _make_cb(self, key: str):
        async def cb(interaction: discord.Interaction) -> None:
            embed = await build_profile(self.bot, self.iso3, self.at, key)
            await interaction.response.edit_message(embed=embed, view=ProfileView(self.bot, self.iso3, self.at, key))
        return cb


async def _resolve_date(bot, interaction: discord.Interaction, fecha: str | None) -> date:
    guild, clock = await authorize(bot, interaction, Level.PLAYER)
    current = game_date(clock)
    if not fecha:
        return current
    value = simtime.parse_sim_date(fecha)
    if value > current and level_of(interaction.user, guild) < Level.BATTLE_MASTER:
        raise ValidationError("Solo el Battle Master puede consultar fechas posteriores a la fecha de la partida.")
    return value


async def _resolve_country(bot, text: str):
    async with bot.db.session() as s:
        country = await KnowledgeBase(s).resolve_country(text)
    if country is None:
        raise ValidationError(f"No encontré el país `{text}`. Elegilo de la lista que aparece al escribir.")
    return country


@app_commands.guild_only()
class KnowledgeCog(commands.GroupCog, group_name="pais", group_description="Datos históricos de los países"):
    def __init__(self, bot) -> None:
        self.bot = bot
        super().__init__()

    async def country_autocomplete(self, interaction: discord.Interaction, current: str):
        async with self.bot.db.session() as s:
            rows = await KnowledgeBase(s).find_countries(current, limit=25)
        return [app_commands.Choice(name=f"{c.name_es} ({c.iso3})"[:100], value=c.iso3) for c in rows]

    async def indicator_autocomplete(self, interaction: discord.Interaction, current: str):
        cur = (current or "").lower()
        out = []
        for ind in INDICATORS.values():
            label = f"{DOMAIN_LABELS_ES[ind.domain]}: {ind.name_es} ({ind.unit})"
            if cur in label.lower() or cur in ind.code:
                out.append(app_commands.Choice(name=label[:100], value=ind.code))
        return out[:25]

    @app_commands.command(name="perfil", description="Perfil histórico de un país a la fecha de la partida")
    @app_commands.describe(pais="País", fecha="Otra fecha dd/mm/aaaa (Battle Master puede consultar el futuro)")
    @app_commands.autocomplete(pais=country_autocomplete)
    async def profile(self, interaction: discord.Interaction, pais: str, fecha: str | None = None) -> None:
        at = await _resolve_date(self.bot, interaction, fecha)
        country = await _resolve_country(self.bot, pais)
        embed = await build_profile(self.bot, country.iso3, at, "resumen")
        await interaction.response.send_message(embed=embed, view=ProfileView(self.bot, country.iso3, at))

    @app_commands.command(name="dato", description="Un indicador con su fuente, alternativas y evolución")
    @app_commands.describe(pais="País", indicador="Indicador", fecha="Otra fecha dd/mm/aaaa")
    @app_commands.autocomplete(pais=country_autocomplete, indicador=indicator_autocomplete)
    async def datapoint(self, interaction: discord.Interaction, pais: str, indicador: str, fecha: str | None = None) -> None:
        if indicador not in INDICATORS:
            raise ValidationError("Indicador desconocido. Elegilo de la lista.")
        at = await _resolve_date(self.bot, interaction, fecha)
        country = await _resolve_country(self.bot, pais)
        async with self.bot.db.session() as s:
            kb = KnowledgeBase(s)
            point = await kb.value(country.iso3, indicador, at)
            series = await kb.series(country.iso3, indicador, at)
        await interaction.response.send_message(embed=kemb.datapoint_embed(country, at, point, series))


class SourcesCog(commands.Cog):
    def __init__(self, bot) -> None:
        self.bot = bot

    @app_commands.command(name="fuentes", description="Fuentes de la base histórica y su estado")
    @app_commands.guild_only()
    async def sources(self, interaction: discord.Interaction) -> None:
        async with self.bot.db.session() as s:
            rows = await KnowledgeBase(s).sources_status()
        await interaction.response.send_message(embed=kemb.sources_embed(rows), ephemeral=True)


async def setup(bot) -> None:
    await bot.add_cog(KnowledgeCog(bot))
    await bot.add_cog(SourcesCog(bot))
