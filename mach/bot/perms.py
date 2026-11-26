"""Control de permisos en Discord.

Niveles:
  * Administrador: permiso "Gestionar servidor" de Discord o el rol de
    administración de MACH configurado para el servidor.
  * Battle Master: administrador o rol de Battle Master configurado.
"""

from __future__ import annotations

from enum import IntEnum

import discord

from mach.core.errors import MachError, PermissionDenied
from mach.models import Guild


class Level(IntEnum):
    PLAYER = 0
    BATTLE_MASTER = 1
    ADMIN = 2


def level_of(member: discord.Member | discord.User, guild_row: Guild | None) -> Level:
    if not isinstance(member, discord.Member):
        return Level.PLAYER
    perms = member.guild_permissions
    role_ids = {r.id for r in member.roles}
    if perms.administrator or perms.manage_guild:
        return Level.ADMIN
    if guild_row and guild_row.admin_role_id and guild_row.admin_role_id in role_ids:
        return Level.ADMIN
    if guild_row and guild_row.battle_master_role_id and guild_row.battle_master_role_id in role_ids:
        return Level.BATTLE_MASTER
    return Level.PLAYER


def require_level(member: discord.Member | discord.User, guild_row: Guild | None, needed: Level) -> None:
    if level_of(member, guild_row) < needed:
        who = "administradores" if needed is Level.ADMIN else "administradores o el Battle Master"
        raise PermissionDenied(f"Esta operación está reservada a {who} de la partida.")


def require_guild(interaction: discord.Interaction) -> discord.Guild:
    if interaction.guild is None:
        raise MachError("Este comando solo puede usarse dentro de un servidor.")
    return interaction.guild
