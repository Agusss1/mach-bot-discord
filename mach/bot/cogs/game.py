"""/partida: configuración y estado de la partida del servidor."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from mach.bot.cogs.common import actor_of, authorize
from mach.bot.perms import Level
from mach.bot.ui import embeds
from mach.bot.ui.views import open_setup_panel
from mach.services import clock as clock_svc
from mach.services import guilds as guild_svc


@app_commands.guild_only()
class GameCog(commands.GroupCog, group_name="partida", group_description="Configuración y estado de la partida"):
    def __init__(self, bot) -> None:
        self.bot = bot
        super().__init__()

    @app_commands.command(name="setup", description="Abre el panel de configuración de la partida (administradores)")
    async def setup_cmd(self, interaction: discord.Interaction) -> None:
        await open_setup_panel(self.bot, interaction)

    @app_commands.command(name="estado", description="Muestra la fecha simulada, el estado y la próxima actualización")
    async def status(self, interaction: discord.Interaction) -> None:
        guild, clock = await authorize(self.bot, interaction, Level.PLAYER)
        await interaction.response.send_message(embed=embeds.status_embed(guild, clock))

    @app_commands.command(name="roles", description="Define los roles de administración y Battle Master de MACH")
    @app_commands.describe(
        battle_master="Rol que puede arbitrar, aprobar y operar el reloj",
        administracion="Rol con permisos administrativos sobre MACH (además de 'Gestionar servidor')",
        quitar_battle_master="Quitar el rol de Battle Master configurado",
        quitar_administracion="Quitar el rol de administración configurado",
    )
    async def roles(
        self,
        interaction: discord.Interaction,
        battle_master: discord.Role | None = None,
        administracion: discord.Role | None = None,
        quitar_battle_master: bool = False,
        quitar_administracion: bool = False,
    ) -> None:
        await authorize(self.bot, interaction, Level.ADMIN)
        gid = interaction.guild_id
        actor = actor_of(interaction)
        async with self.bot.db.session() as s:
            if battle_master or quitar_battle_master:
                await guild_svc.set_role(s, gid, "battle_master", None if quitar_battle_master else battle_master.id, actor)
            if administracion or quitar_administracion:
                await guild_svc.set_role(s, gid, "admin", None if quitar_administracion else administracion.id, actor)
            guild = await guild_svc.get_guild(s, gid)
            clock = await clock_svc.get_clock(s, gid)
        await interaction.response.send_message(embed=embeds.setup_embed(guild, clock), ephemeral=True)

    @app_commands.command(name="finalizar", description="Finaliza la partida de forma definitiva (administradores)")
    @app_commands.describe(confirmar="Escribí FINALIZAR para confirmar")
    async def finish(self, interaction: discord.Interaction, confirmar: str) -> None:
        await authorize(self.bot, interaction, Level.ADMIN)
        if confirmar.strip().upper() != "FINALIZAR":
            await interaction.response.send_message(
                embed=embeds.error_embed("Confirmación incorrecta. Escribí `FINALIZAR`."), ephemeral=True
            )
            return
        async with self.bot.db.session() as s:
            clock = await clock_svc.finish(s, interaction.guild_id, actor_of(interaction))
            guild = await guild_svc.get_guild(s, interaction.guild_id)
        await interaction.response.send_message(embed=embeds.status_embed(guild, clock, title="MACH | PARTIDA FINALIZADA"))


async def setup(bot) -> None:
    await bot.add_cog(GameCog(bot))
