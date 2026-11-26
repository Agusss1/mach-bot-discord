"""/tiempo: operaciones sobre el reloj de la partida (con auditoría)."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands
from sqlalchemy import select

from mach.bot.cogs.common import actor_of, authorize
from mach.bot.perms import Level
from mach.bot.ui import embeds
from mach.core import simtime
from mach.core.enums import TickTrigger
from mach.engine.tick import TickStatus
from mach.models import TickRun
from mach.services import clock as clock_svc
from mach.services import guilds as guild_svc


@app_commands.guild_only()
class TimeCog(commands.GroupCog, group_name="tiempo", group_description="Reloj interno de la partida"):
    def __init__(self, bot) -> None:
        self.bot = bot
        super().__init__()

    async def _reply_status(self, interaction: discord.Interaction, title: str, note: str | None = None) -> None:
        async with self.bot.db.session() as s:
            guild = await guild_svc.get_guild(s, interaction.guild_id)
            clock = await clock_svc.get_clock(s, interaction.guild_id)
        embed = embeds.status_embed(guild, clock, title=title)
        if note:
            embed.add_field(name="Registro", value=note, inline=False)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="pausar", description="Pausa la partida (Battle Master)")
    @app_commands.describe(motivo="Motivo (queda en la auditoría)")
    async def pause(self, interaction: discord.Interaction, motivo: str | None = None) -> None:
        await authorize(self.bot, interaction, Level.BATTLE_MASTER)
        async with self.bot.db.session() as s:
            await clock_svc.pause(s, interaction.guild_id, actor_of(interaction), motivo)
        await self._reply_status(interaction, "MACH | PARTIDA PAUSADA", f"Pausada por {interaction.user.mention}")

    @app_commands.command(name="reanudar", description="Reanuda la partida (Battle Master)")
    async def resume(self, interaction: discord.Interaction) -> None:
        await authorize(self.bot, interaction, Level.BATTLE_MASTER)
        async with self.bot.db.session() as s:
            await clock_svc.resume(s, interaction.guild_id, actor_of(interaction))
        await self._reply_status(interaction, "MACH | PARTIDA REANUDADA", f"Reanudada por {interaction.user.mention}")

    @app_commands.command(name="ciclo", description="Ejecuta ahora una actualización completa (Battle Master)")
    @app_commands.describe(dias="Días simulados a procesar (por defecto, la velocidad configurada)")
    async def tick(self, interaction: discord.Interaction, dias: app_commands.Range[int, 1, 3650] | None = None) -> None:
        await authorize(self.bot, interaction, Level.BATTLE_MASTER)
        await interaction.response.defer()
        async with self.bot.scheduler.lock_for(interaction.guild_id):
            outcome = await self.bot.engine.run_tick(
                interaction.guild_id, TickTrigger.MANUAL, actor_of(interaction), days=dias
            )
        if outcome.status is TickStatus.COMPLETED:
            async with self.bot.db.session() as s:
                clock = await clock_svc.get_clock(s, interaction.guild_id)
            await interaction.followup.send(embed=embeds.tick_embed(outcome, clock))
        else:
            await interaction.followup.send(embed=embeds.error_embed(outcome.message or "Sin efecto."), ephemeral=True)

    @app_commands.command(name="avanzar", description="Corrige la fecha hacia adelante SIN procesar sistemas (administradores)")
    @app_commands.describe(dias="Días a adelantar", motivo="Motivo (queda en la auditoría)")
    async def advance(self, interaction: discord.Interaction, dias: app_commands.Range[int, 1, 3650], motivo: str | None = None) -> None:
        await authorize(self.bot, interaction, Level.ADMIN)
        async with self.bot.db.session() as s:
            await clock_svc.shift_date(s, interaction.guild_id, dias, actor_of(interaction), motivo)
        await self._reply_status(
            interaction, "MACH | FECHA ADELANTADA",
            f"+{dias} día(s) por {interaction.user.mention}. Corrección administrativa: no se procesaron reformas ni movimientos.",
        )

    @app_commands.command(name="retroceder", description="Corrige la fecha hacia atrás (administradores)")
    @app_commands.describe(dias="Días a retroceder", motivo="Motivo (queda en la auditoría)")
    async def rewind(self, interaction: discord.Interaction, dias: app_commands.Range[int, 1, 3650], motivo: str | None = None) -> None:
        await authorize(self.bot, interaction, Level.ADMIN)
        async with self.bot.db.session() as s:
            await clock_svc.shift_date(s, interaction.guild_id, -dias, actor_of(interaction), motivo)
        await self._reply_status(
            interaction, "MACH | FECHA RETROCEDIDA",
            f"-{dias} día(s) por {interaction.user.mention}. Los acontecimientos ya registrados no se deshacen.",
        )

    @app_commands.command(name="fijar-fecha", description="Fija la fecha simulada actual (administradores)")
    @app_commands.describe(fecha="Fecha en formato dd/mm/aaaa", motivo="Motivo (queda en la auditoría)")
    async def set_date(self, interaction: discord.Interaction, fecha: str, motivo: str | None = None) -> None:
        await authorize(self.bot, interaction, Level.ADMIN)
        value = simtime.parse_sim_date(fecha)
        async with self.bot.db.session() as s:
            await clock_svc.set_current_date(s, interaction.guild_id, value, actor_of(interaction), motivo)
        await self._reply_status(interaction, "MACH | FECHA FIJADA", f"Fijada en {simtime.format_sim_date(value)} por {interaction.user.mention}")

    @app_commands.command(name="historial", description="Últimas actualizaciones procesadas")
    async def history(self, interaction: discord.Interaction, cantidad: app_commands.Range[int, 1, 25] = 10) -> None:
        await authorize(self.bot, interaction, Level.PLAYER)
        async with self.bot.db.session() as s:
            runs = list(
                await s.scalars(
                    select(TickRun).where(TickRun.guild_id == interaction.guild_id)
                    .order_by(TickRun.tick_number.desc()).limit(cantidad)
                )
            )
        await interaction.response.send_message(embed=embeds.history_embed(runs), ephemeral=True)


async def setup(bot) -> None:
    await bot.add_cog(TimeCog(bot))
