"""/autonomia y /auditoria."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from mach.bot.cogs.common import actor_of, authorize
from mach.bot.perms import Level
from mach.bot.ui import embeds
from mach.core.enums import DOMAIN_LABELS_ES, MODE_LABELS_ES, AutonomyDomain, AutonomyMode
from mach.services import audit
from mach.services import autonomy as autonomy_svc

DOMAIN_CHOICES = [app_commands.Choice(name=DOMAIN_LABELS_ES[d], value=d.value) for d in AutonomyDomain]
MODE_CHOICES = [app_commands.Choice(name=MODE_LABELS_ES[m], value=m.value) for m in AutonomyMode]


@app_commands.guild_only()
class AutonomyCog(commands.GroupCog, group_name="autonomia", group_description="Autonomía de MACH en este servidor"):
    def __init__(self, bot) -> None:
        self.bot = bot
        super().__init__()

    @app_commands.command(name="ver", description="Muestra qué puede resolver MACH automáticamente")
    async def show(self, interaction: discord.Interaction) -> None:
        await authorize(self.bot, interaction, Level.PLAYER)
        async with self.bot.db.session() as s:
            policy = await autonomy_svc.get_all(s, interaction.guild_id)
        await interaction.response.send_message(embed=embeds.autonomy_embed(policy), ephemeral=True)

    @app_commands.command(name="configurar", description="Cambia el nivel de autonomía de un dominio (administradores)")
    @app_commands.choices(dominio=DOMAIN_CHOICES, modo=MODE_CHOICES)
    async def configure(
        self, interaction: discord.Interaction, dominio: app_commands.Choice[str], modo: app_commands.Choice[str]
    ) -> None:
        await authorize(self.bot, interaction, Level.ADMIN)
        domain, mode = AutonomyDomain(dominio.value), AutonomyMode(modo.value)
        async with self.bot.db.session() as s:
            await autonomy_svc.set_mode(s, interaction.guild_id, domain, mode, actor_of(interaction))
            policy = await autonomy_svc.get_all(s, interaction.guild_id)
        await interaction.response.send_message(embed=embeds.autonomy_embed(policy), ephemeral=True)


class AuditCog(commands.Cog):
    def __init__(self, bot) -> None:
        self.bot = bot

    @app_commands.command(name="auditoria", description="Registro de operaciones de la partida (Battle Master)")
    @app_commands.guild_only()
    async def audit_log(self, interaction: discord.Interaction, cantidad: app_commands.Range[int, 1, 30] = 15) -> None:
        await authorize(self.bot, interaction, Level.BATTLE_MASTER)
        async with self.bot.db.session() as s:
            entries = await audit.recent(s, interaction.guild_id, cantidad)
        await interaction.response.send_message(embed=embeds.audit_embed(entries), ephemeral=True)


async def setup(bot) -> None:
    await bot.add_cog(AutonomyCog(bot))
    await bot.add_cog(AuditCog(bot))
