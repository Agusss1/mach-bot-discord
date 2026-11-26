"""Componentes interactivos: asistente de configuración, bienvenida y aprobación."""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

import discord

from mach.bot.perms import Level, require_level
from mach.bot.ui import embeds
from mach.core import simtime
from mach.core.enums import SimulationStatus, TickTrigger
from mach.core.errors import MachError, ValidationError
from mach.engine.tick import TickStatus
from mach.services import clock as clock_svc
from mach.services import guilds as guild_svc
from mach.services.audit import Actor

if TYPE_CHECKING:
    from mach.bot.client import MachBot

log = logging.getLogger(__name__)

SPEED_PRESETS = [1, 7, 15, 30]
INTERVAL_PRESETS = [60, 180, 360, 720, 1440]
TIMEZONE_PRESETS = [
    "UTC",
    "America/Argentina/Buenos_Aires",
    "America/Santiago",
    "America/Bogota",
    "America/Mexico_City",
    "America/Sao_Paulo",
    "America/New_York",
    "Europe/Madrid",
    "Europe/London",
    "Europe/Berlin",
    "Europe/Moscow",
    "Asia/Shanghai",
    "Asia/Tokyo",
    "Africa/Cairo",
]
CUSTOM = "__custom__"


def actor_of(interaction: discord.Interaction) -> Actor:
    return Actor.user(interaction.user.id, str(interaction.user))


async def send_error(interaction: discord.Interaction, text: str) -> None:
    if interaction.response.is_done():
        await interaction.followup.send(embed=embeds.error_embed(text), ephemeral=True)
    else:
        await interaction.response.send_message(embed=embeds.error_embed(text), ephemeral=True)


# --------------------------------------------------------------------- modales

class StartDateModal(discord.ui.Modal, title="Fecha inicial de la partida"):
    day = discord.ui.TextInput(label="Día", placeholder="15", min_length=1, max_length=2)
    month = discord.ui.TextInput(label="Mes", placeholder="06", min_length=1, max_length=2)
    year = discord.ui.TextInput(label="Año (2000 en adelante)", placeholder="2014", min_length=4, max_length=4)

    def __init__(self, wizard: "SetupWizardView") -> None:
        super().__init__()
        self.wizard = wizard
        d = wizard.clock_start
        if d:
            self.day.default, self.month.default, self.year.default = f"{d.day:02d}", f"{d.month:02d}", str(d.year)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            value = simtime.build_sim_date(int(self.year.value), int(self.month.value), int(self.day.value))
        except ValueError:
            return await send_error(interaction, "Día, mes y año deben ser números.")
        except ValidationError as exc:
            return await send_error(interaction, str(exc))
        await self.wizard.apply(interaction, lambda s, a: clock_svc.set_start_date(s, self.wizard.guild_id, value, a))


class NumberModal(discord.ui.Modal):
    value = discord.ui.TextInput(label="Valor", max_length=6)

    def __init__(self, wizard: "SetupWizardView", kind: str) -> None:
        self.kind = kind
        title = "Días simulados por actualización" if kind == "speed" else "Frecuencia de actualización"
        super().__init__(title=title)
        self.wizard = wizard
        if kind == "speed":
            self.value.label = "Días simulados (1 a 365)"
            self.value.placeholder = "7"
        else:
            self.value.label = "Intervalo real (ej. 90m, 6h, 2d)"
            self.value.placeholder = "6h"

    async def on_submit(self, interaction: discord.Interaction) -> None:
        raw = self.value.value.strip().lower()
        try:
            if self.kind == "speed":
                days = int(raw)
                await self.wizard.apply(
                    interaction, lambda s, a: clock_svc.set_days_per_tick(s, self.wizard.guild_id, days, a)
                )
            else:
                minutes = parse_interval(raw)
                await self.wizard.apply(
                    interaction, lambda s, a: clock_svc.set_tick_interval(s, self.wizard.guild_id, minutes, a)
                )
        except ValueError:
            await send_error(interaction, "Valor no válido.")
        except MachError as exc:
            await send_error(interaction, str(exc))


class TimezoneModal(discord.ui.Modal, title="Zona horaria de referencia"):
    tz = discord.ui.TextInput(label="Nombre IANA", placeholder="America/Lima", max_length=64)

    def __init__(self, wizard: "SetupWizardView") -> None:
        super().__init__()
        self.wizard = wizard

    async def on_submit(self, interaction: discord.Interaction) -> None:
        name = self.tz.value.strip()
        await self.wizard.apply(interaction, lambda s, a: clock_svc.set_timezone(s, self.wizard.guild_id, name, a))


_INTERVAL_RE = re.compile(r"^(\d+)\s*([mhd]?)$")


def parse_interval(text: str) -> int:
    """'90m' -> 90, '6h' -> 360, '2d' -> 2880, '45' -> 45 minutos."""
    m = _INTERVAL_RE.match(text.strip().lower())
    if not m:
        raise ValidationError("Formato de intervalo no válido. Ejemplos: 90m, 6h, 2d.")
    n, unit = int(m.group(1)), m.group(2) or "m"
    return n * {"m": 1, "h": 60, "d": 1440}[unit]


# ---------------------------------------------------------------- asistente

class SetupWizardView(discord.ui.View):
    """Panel de configuración (mensaje efímero del administrador)."""

    def __init__(self, bot: "MachBot", guild_id: int, owner_id: int) -> None:
        super().__init__(timeout=900)
        self.bot = bot
        self.guild_id = guild_id
        self.owner_id = owner_id
        self.clock_start = None

    @classmethod
    async def build(cls, bot: "MachBot", guild_id: int, owner_id: int):
        view = cls(bot, guild_id, owner_id)
        async with bot.db.session() as s:
            guild = await guild_svc.get_guild(s, guild_id)
            clock = await clock_svc.get_clock(s, guild_id)
        view._populate(guild, clock)
        return view, embeds.setup_embed(guild, clock)

    def _populate(self, guild, clock) -> None:
        self.clear_items()
        self.clock_start = clock.start_date
        in_setup = clock.status_enum is SimulationStatus.SETUP
        finished = clock.status_enum is SimulationStatus.FINISHED

        speed = discord.ui.Select(placeholder="Velocidad: días simulados por actualización", row=0)
        for d in SPEED_PRESETS:
            speed.add_option(label=f"1 actualización = {d} día(s)", value=str(d), default=d == clock.days_per_tick)
        if clock.days_per_tick not in SPEED_PRESETS:
            speed.add_option(label=f"1 actualización = {clock.days_per_tick} día(s)", value=str(clock.days_per_tick), default=True)
        speed.add_option(label="Personalizado…", value=CUSTOM, emoji="✏️")
        speed.callback = self._on_speed
        speed.disabled = finished

        interval = discord.ui.Select(placeholder="Frecuencia real de actualización", row=1)
        for m in INTERVAL_PRESETS:
            interval.add_option(label=f"Cada {simtime.format_interval(m)}", value=str(m), default=m == clock.tick_interval_minutes)
        if clock.tick_interval_minutes not in INTERVAL_PRESETS:
            interval.add_option(
                label=f"Cada {simtime.format_interval(clock.tick_interval_minutes)}",
                value=str(clock.tick_interval_minutes), default=True,
            )
        interval.add_option(label="Personalizado…", value=CUSTOM, emoji="✏️")
        interval.callback = self._on_interval
        interval.disabled = finished

        tz = discord.ui.Select(placeholder="Zona horaria de referencia", row=2)
        for name in TIMEZONE_PRESETS:
            tz.add_option(label=name, value=name, default=name == clock.timezone)
        if clock.timezone not in TIMEZONE_PRESETS:
            tz.add_option(label=clock.timezone, value=clock.timezone, default=True)
        tz.add_option(label="Otra…", value=CUSTOM, emoji="✏️")
        tz.callback = self._on_tz
        tz.disabled = finished

        channel = discord.ui.ChannelSelect(
            placeholder="Canal de anuncios de MACH",
            channel_types=[discord.ChannelType.text, discord.ChannelType.news],
            min_values=0, max_values=1, row=3,
        )
        channel.callback = self._on_channel

        date_btn = discord.ui.Button(label="Fecha inicial", emoji="📅", style=discord.ButtonStyle.secondary, row=4, disabled=not in_setup)
        date_btn.callback = self._on_date
        for item in (speed, interval, tz, channel, date_btn):
            self.add_item(item)
        if in_setup:
            start = discord.ui.Button(label="Iniciar partida", emoji="▶️", style=discord.ButtonStyle.success, row=4)
            start.callback = self._on_start
            start_paused = discord.ui.Button(label="Iniciar en pausa", emoji="⏸️", style=discord.ButtonStyle.primary, row=4)
            start_paused.callback = self._on_start_paused
            self.add_item(start)
            self.add_item(start_paused)
        close = discord.ui.Button(label="Cerrar", style=discord.ButtonStyle.secondary, row=4)
        close.callback = self._on_close
        self.add_item(close)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await send_error(interaction, "Este panel pertenece a otro administrador. Abrí el tuyo con `/partida setup`.")
            return False
        async with self.bot.db.session() as s:
            guild = await guild_svc.get_guild(s, self.guild_id)
        try:
            require_level(interaction.user, guild, Level.ADMIN)
        except MachError as exc:
            await send_error(interaction, str(exc))
            return False
        return True

    async def on_error(self, interaction: discord.Interaction, error: Exception, item) -> None:
        if isinstance(error, MachError):
            return await send_error(interaction, str(error))
        log.exception("Error en asistente de configuración", exc_info=error)
        await send_error(interaction, "Ocurrió un error inesperado. Quedó registrado.")

    async def apply(self, interaction: discord.Interaction, op) -> None:
        """Ejecuta una operación de servicio y re-renderiza el panel."""
        try:
            async with self.bot.db.session() as s:
                await op(s, actor_of(interaction))
                guild = await guild_svc.get_guild(s, self.guild_id)
                clock = await clock_svc.get_clock(s, self.guild_id)
        except MachError as exc:
            return await send_error(interaction, str(exc))
        self._populate(guild, clock)
        await interaction.response.edit_message(embed=embeds.setup_embed(guild, clock), view=self)

    # -- callbacks
    async def _on_speed(self, interaction: discord.Interaction) -> None:
        value = interaction.data["values"][0]
        if value == CUSTOM:
            return await interaction.response.send_modal(NumberModal(self, "speed"))
        await self.apply(interaction, lambda s, a: clock_svc.set_days_per_tick(s, self.guild_id, int(value), a))

    async def _on_interval(self, interaction: discord.Interaction) -> None:
        value = interaction.data["values"][0]
        if value == CUSTOM:
            return await interaction.response.send_modal(NumberModal(self, "interval"))
        await self.apply(interaction, lambda s, a: clock_svc.set_tick_interval(s, self.guild_id, int(value), a))

    async def _on_tz(self, interaction: discord.Interaction) -> None:
        value = interaction.data["values"][0]
        if value == CUSTOM:
            return await interaction.response.send_modal(TimezoneModal(self))
        await self.apply(interaction, lambda s, a: clock_svc.set_timezone(s, self.guild_id, value, a))

    async def _on_channel(self, interaction: discord.Interaction) -> None:
        values = interaction.data.get("values", [])
        channel_id = int(values[0]) if values else None
        await self.apply(
            interaction, lambda s, a: guild_svc.set_announcement_channel(s, self.guild_id, channel_id, a)
        )

    async def _on_date(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(StartDateModal(self))

    async def _start(self, interaction: discord.Interaction, paused: bool) -> None:
        await self.apply(interaction, lambda s, a: clock_svc.start_game(s, self.guild_id, a, paused=paused))
        async with self.bot.db.session() as s:
            guild = await guild_svc.get_guild(s, self.guild_id)
            clock = await clock_svc.get_clock(s, self.guild_id)
        if clock.status_enum is not SimulationStatus.SETUP:
            await self.bot.announce(
                self.guild_id,
                embeds.status_embed(guild, clock, title="MACH | LA PARTIDA COMIENZA"),
            )

    async def _on_start(self, interaction: discord.Interaction) -> None:
        await self._start(interaction, paused=False)

    async def _on_start_paused(self, interaction: discord.Interaction) -> None:
        await self._start(interaction, paused=True)

    async def _on_close(self, interaction: discord.Interaction) -> None:
        self.stop()
        await interaction.response.edit_message(
            embed=embeds.message_embed("MACH | CONFIGURACIÓN", "Panel cerrado. Reabrilo con `/partida setup`."),
            view=None,
        )


class WelcomeView(discord.ui.View):
    """Vista persistente del mensaje de bienvenida (sobrevive a reinicios)."""

    def __init__(self, bot: "MachBot") -> None:
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Configurar MACH", emoji="⚙️", style=discord.ButtonStyle.primary, custom_id="mach:setup:open")
    async def open_setup(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await open_setup_panel(self.bot, interaction)


async def open_setup_panel(bot: "MachBot", interaction: discord.Interaction) -> None:
    assert interaction.guild is not None
    async with bot.db.session() as s:
        guild = await guild_svc.ensure_guild(s, interaction.guild.id, interaction.guild.name)
        require_level(interaction.user, guild, Level.ADMIN)
    view, embed = await SetupWizardView.build(bot, interaction.guild.id, interaction.user.id)
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


class TickApproveButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"mach:tick:approve:(?P<guild>[0-9]+):(?P<tick>[0-9]+)",
):
    """Botón persistente para aprobar una actualización pendiente."""

    def __init__(self, guild_id: int, tick_number: int) -> None:
        super().__init__(
            discord.ui.Button(
                label=f"Aprobar actualización #{tick_number}",
                emoji="✅",
                style=discord.ButtonStyle.success,
                custom_id=f"mach:tick:approve:{guild_id}:{tick_number}",
            )
        )
        self.guild_id = guild_id
        self.tick_number = tick_number

    @classmethod
    async def from_custom_id(cls, interaction, item, match):  # type: ignore[override]
        return cls(int(match["guild"]), int(match["tick"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        bot: MachBot = interaction.client  # type: ignore[assignment]
        if interaction.guild is None or interaction.guild.id != self.guild_id:
            return await send_error(interaction, "Este botón no corresponde a este servidor.")
        async with bot.db.session() as s:
            guild = await guild_svc.get_guild(s, self.guild_id)
        try:
            require_level(interaction.user, guild, Level.BATTLE_MASTER)
        except MachError as exc:
            return await send_error(interaction, str(exc))
        await interaction.response.defer()
        async with bot.scheduler.lock_for(self.guild_id):
            outcome = await bot.engine.run_tick(
                self.guild_id, TickTrigger.APPROVAL, actor_of(interaction), expected_tick=self.tick_number - 1
            )
        done = discord.ui.View()
        done.add_item(discord.ui.Button(label="Procesada" if outcome.status is TickStatus.COMPLETED else "Sin efecto", disabled=True))
        await interaction.edit_original_response(view=done)
        if outcome.status is TickStatus.COMPLETED:
            await bot.notifier.tick_completed(outcome)
        else:
            await interaction.followup.send(embed=embeds.error_embed(outcome.message or "Sin efecto."), ephemeral=True)
