"""Cliente de Discord de MACH. Es solo una interfaz: la lógica vive en services/ y engine/."""

from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from mach.bot.ui import embeds
from mach.bot.ui.views import TickApproveButton, WelcomeView
from mach.core.errors import MachError
from mach.db import Database
from mach.engine.systems import default_systems
from mach.engine.tick import TickEngine, TickOutcome
from mach.scheduler import TickScheduler
from mach.services import clock as clock_svc
from mach.services import guilds as guild_svc
from mach.settings import Settings

log = logging.getLogger(__name__)

COGS = ("mach.bot.cogs.game", "mach.bot.cogs.time", "mach.bot.cogs.autonomy", "mach.bot.cogs.knowledge")


class DiscordNotifier:
    """Publica en el canal de anuncios de cada partida los resultados del motor."""

    def __init__(self, bot: "MachBot") -> None:
        self.bot = bot

    async def tick_completed(self, outcome: TickOutcome) -> None:
        async with self.bot.db.session() as s:
            clock = await clock_svc.get_clock(s, outcome.guild_id)
        await self.bot.announce(outcome.guild_id, embeds.tick_embed(outcome, clock))

    async def tick_awaiting_approval(self, guild_id: int, tick_number: int) -> None:
        async with self.bot.db.session() as s:
            clock = await clock_svc.get_clock(s, guild_id)
        view = discord.ui.View(timeout=None)
        view.add_item(TickApproveButton(guild_id, tick_number))
        await self.bot.announce(guild_id, embeds.approval_embed(clock, tick_number), view=view)

    async def tick_failed(self, outcome: TickOutcome) -> None:
        text = outcome.message or "Error al procesar la actualización."
        if outcome.auto_paused:
            text += "\nLa partida fue **pausada automáticamente** tras fallos consecutivos. Revisá `/auditoria` y reanudá con `/tiempo reanudar`."
        await self.bot.announce(outcome.guild_id, embeds.message_embed("MACH | ACTUALIZACIÓN FALLIDA", text, embeds.COLOR_ERR))


class MachBot(commands.Bot):
    def __init__(self, settings: Settings, db: Database) -> None:
        intents = discord.Intents.default()  # no requiere intents privilegiados
        super().__init__(command_prefix=commands.when_mentioned, intents=intents, help_command=None)
        self.settings = settings
        self.db = db
        self.engine = TickEngine(
            db,
            default_systems(),
            max_catchup=settings.max_catchup_ticks,
            max_consecutive_failures=settings.max_consecutive_tick_failures,
        )
        self.notifier = DiscordNotifier(self)
        self.scheduler = TickScheduler(self.engine, self.notifier, settings.scheduler_interval_seconds)
        self.tree.on_error = self.on_app_command_error  # type: ignore[assignment]

    async def setup_hook(self) -> None:
        for ext in COGS:
            await self.load_extension(ext)
        self.add_view(WelcomeView(self))
        self.add_dynamic_items(TickApproveButton)
        if self.settings.dev_guild_id:
            guild = discord.Object(id=self.settings.dev_guild_id)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()
        self.scheduler.start()

    async def close(self) -> None:
        await self.scheduler.stop()
        await super().close()
        await self.db.dispose()

    # ------------------------------------------------------------ eventos

    async def on_ready(self) -> None:
        log.info("MACH conectado como %s en %d servidores", self.user, len(self.guilds))
        for g in self.guilds:
            async with self.db.session() as s:
                await guild_svc.ensure_guild(s, g.id, g.name)

    async def on_guild_join(self, guild: discord.Guild) -> None:
        async with self.db.session() as s:
            await guild_svc.ensure_guild(s, guild.id, guild.name)
        channel = guild.system_channel or next(
            (c for c in guild.text_channels if c.permissions_for(guild.me).send_messages), None
        )
        if channel is None:
            return
        embed = embeds.message_embed(
            "MACH | MOTOR DE SIMULACIÓN GEOPOLÍTICA",
            "Este servidor ahora es una **partida independiente**.\n\n"
            "Un administrador debe configurar la fecha histórica inicial, la velocidad de la "
            "simulación y la frecuencia de actualización.\n\n"
            "Presioná **Configurar MACH** o usá `/partida setup`.",
        )
        try:
            await channel.send(embed=embed, view=WelcomeView(self))
        except discord.HTTPException:
            log.warning("No se pudo enviar la bienvenida en guild %s", guild.id)

    async def on_guild_remove(self, guild: discord.Guild) -> None:
        async with self.db.session() as s:
            await guild_svc.mark_left(s, guild.id)

    async def on_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        original = getattr(error, "original", error)
        if isinstance(original, MachError):
            text = str(original)
        elif isinstance(error, app_commands.CheckFailure):
            text = "No tenés permisos para usar este comando."
        else:
            log.exception("Error en comando", exc_info=original)
            text = "Ocurrió un error inesperado. Quedó registrado para revisión."
        embed = embeds.error_embed(text)
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)

    # ------------------------------------------------------------ utilidades

    async def announce(self, guild_id: int, embed: discord.Embed, view: discord.ui.View | None = None) -> None:
        """Publica en el canal de anuncios configurado (o el canal del sistema)."""
        async with self.db.session() as s:
            guild_row = await guild_svc.get_guild(s, guild_id)
        dguild = self.get_guild(guild_id)
        if dguild is None:
            return
        channel = None
        if guild_row.announcement_channel_id:
            channel = dguild.get_channel(guild_row.announcement_channel_id)
        channel = channel or dguild.system_channel
        if channel is None or not isinstance(channel, discord.abc.Messageable):
            log.info("Guild %s sin canal de anuncios disponible", guild_id)
            return
        try:
            kwargs = {"embed": embed}
            if view is not None:
                kwargs["view"] = view
            await channel.send(**kwargs)
        except discord.HTTPException:
            log.warning("No se pudo publicar en el canal de anuncios de guild %s", guild_id)
