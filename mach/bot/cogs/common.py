from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from mach.bot.perms import Level, require_guild, require_level
from mach.models import GameClock, Guild
from mach.services import clock as clock_svc
from mach.services import guilds as guild_svc
from mach.services.audit import Actor

if TYPE_CHECKING:
    from mach.bot.client import MachBot


def actor_of(interaction: discord.Interaction) -> Actor:
    return Actor.user(interaction.user.id, str(interaction.user))


async def authorize(bot: "MachBot", interaction: discord.Interaction, level: Level) -> tuple[Guild, GameClock]:
    """Registra la partida si hace falta, verifica permisos y devuelve su estado."""
    g = require_guild(interaction)
    async with bot.db.session() as s:
        guild = await guild_svc.ensure_guild(s, g.id, g.name)
        clock = await clock_svc.get_clock(s, g.id)
    require_level(interaction.user, guild, level)
    return guild, clock
