"""Moderación con casos numerados por servidor."""

from __future__ import annotations

from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

from mach_seguridad import db, ui
from mach_seguridad.bot import MachSecurity, UserError
from mach_seguridad.config import parse_duration

ACTION_ES = {"warn": "Advertencia", "timeout": "Aislamiento", "untimeout": "Fin de aislamiento", "kick": "Expulsión",
             "ban": "Baneo", "unban": "Desbaneo", "purge": "Limpieza", "quarantine": "Cuarentena",
             "unquarantine": "Fin de cuarentena", "automod": "Anti-spam", "antinuke": "Anti-nuke",
             "antiraid": "Anti-raid", "lockdown": "Bloqueo", "panic": "Pánico"}


def check_target(interaction: discord.Interaction, member: discord.Member) -> None:
    g = interaction.guild
    if member.id == interaction.user.id:
        raise UserError("No podés aplicarte una sanción a vos mismo.")
    if member.id == g.owner_id:
        raise UserError("No se puede sancionar al dueño del servidor.")
    if interaction.user.id != g.owner_id and member.top_role >= interaction.user.top_role:
        raise UserError("Su rol es igual o superior al tuyo.")
    if member.top_role >= g.me.top_role:
        raise UserError("Su rol está por encima del mío. Subí el rol de MACH.")


class Moderation(commands.Cog):
    def __init__(self, bot: MachSecurity) -> None:
        self.bot = bot

    async def _done(self, interaction, action: str, user: discord.abc.User, reason: str | None,
                    duration_s: int | None = None, color=ui.ORANGE, dm: bool = True) -> None:
        case = await self.bot.case(interaction.guild, action, user_id=user.id, moderator_id=interaction.user.id,
                                   reason=reason, duration_s=duration_s)
        dur = f"{duration_s // 60} min" if duration_s else None
        e = ui.embed(f"Caso #{case.number} · {ACTION_ES[action]}", color=color, Usuario=ui.user_line(user),
                     Moderador=interaction.user.mention, Duración=dur, Motivo=reason or "Sin motivo")
        pts = {"warn": ("advertencia", 15), "timeout": ("aislamiento", 20)}.get(action)
        await self.bot.log_event(interaction.guild, e, kind=pts[0] if pts else f"mod_{action}", user_id=user.id,
                                 points=pts[1] if pts else 0)
        if dm and isinstance(user, (discord.Member, discord.User)):
            try:
                await user.send(embed=ui.embed(f"{ACTION_ES[action]} en {interaction.guild.name}", color=color,
                                               Motivo=reason or "Sin motivo", Duración=dur))
            except discord.HTTPException:
                pass
        await interaction.followup.send(embed=e) if interaction.response.is_done() else \
            await interaction.response.send_message(embed=e)

    @app_commands.command(name="advertir", description="Registra una advertencia")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    async def warn(self, interaction: discord.Interaction, usuario: discord.Member, motivo: str) -> None:
        check_target(interaction, usuario)
        await self._done(interaction, "warn", usuario, motivo, color=ui.ORANGE)

    @app_commands.command(name="aislar", description="Aísla (timeout) a un miembro. Ej: 10m, 2h, 7d")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    async def timeout(self, interaction: discord.Interaction, usuario: discord.Member, duracion: str,
                      motivo: str | None = None) -> None:
        check_target(interaction, usuario)
        try:
            secs = parse_duration(duracion)
        except ValueError as exc:
            raise UserError(str(exc)) from None
        if secs > 28 * 86400:
            raise UserError("Discord permite aislar como máximo 28 días.")
        await usuario.timeout(timedelta(seconds=secs), reason=f"{interaction.user}: {motivo or '-'}")
        await self._done(interaction, "timeout", usuario, motivo, secs)

    @app_commands.command(name="desaislar", description="Quita el aislamiento")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    async def untimeout(self, interaction: discord.Interaction, usuario: discord.Member) -> None:
        await usuario.timeout(None, reason=f"{interaction.user}")
        await self._done(interaction, "untimeout", usuario, None, color=ui.GREEN, dm=False)

    @app_commands.command(name="expulsar", description="Expulsa a un miembro")
    @app_commands.guild_only()
    @app_commands.default_permissions(kick_members=True)
    async def kick(self, interaction: discord.Interaction, usuario: discord.Member, motivo: str | None = None) -> None:
        check_target(interaction, usuario)
        try:
            await usuario.send(embed=ui.embed(f"Expulsado de {interaction.guild.name}", color=ui.RED, Motivo=motivo or "Sin motivo"))
        except discord.HTTPException:
            pass
        await usuario.kick(reason=f"{interaction.user}: {motivo or '-'}")
        await self._done(interaction, "kick", usuario, motivo, color=ui.RED, dm=False)

    @app_commands.command(name="banear", description="Banea a un usuario (también si no está en el servidor)")
    @app_commands.guild_only()
    @app_commands.default_permissions(ban_members=True)
    @app_commands.describe(borrar_dias="Borrar sus mensajes de los últimos N días (0-7)")
    async def ban(self, interaction: discord.Interaction, usuario: discord.User, motivo: str | None = None,
                  borrar_dias: app_commands.Range[int, 0, 7] = 0) -> None:
        member = interaction.guild.get_member(usuario.id)
        if member:
            check_target(interaction, member)
            try:
                await member.send(embed=ui.embed(f"Baneado de {interaction.guild.name}", color=ui.RED, Motivo=motivo or "Sin motivo"))
            except discord.HTTPException:
                pass
        await interaction.guild.ban(usuario, reason=f"{interaction.user}: {motivo or '-'}",
                                    delete_message_seconds=borrar_dias * 86400)
        await self._done(interaction, "ban", usuario, motivo, color=ui.RED, dm=False)

    @app_commands.command(name="desbanear", description="Quita un baneo (por ID de usuario)")
    @app_commands.guild_only()
    @app_commands.default_permissions(ban_members=True)
    async def unban(self, interaction: discord.Interaction, usuario_id: str, motivo: str | None = None) -> None:
        if not usuario_id.isdigit():
            raise UserError("Pasá el ID numérico del usuario.")
        try:
            user = await self.bot.fetch_user(int(usuario_id))
            await interaction.guild.unban(user, reason=f"{interaction.user}: {motivo or '-'}")
        except discord.NotFound:
            raise UserError("Ese usuario no existe o no está baneado.") from None
        await self._done(interaction, "unban", user, motivo, color=ui.GREEN, dm=False)

    @app_commands.command(name="limpiar", description="Borra mensajes recientes del canal")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    async def purge(self, interaction: discord.Interaction, cantidad: app_commands.Range[int, 1, 500],
                    usuario: discord.User | None = None) -> None:
        await interaction.response.defer(thinking=True)
        check = (lambda m: m.author.id == usuario.id) if usuario else (lambda m: True)
        deleted = await interaction.channel.purge(limit=cantidad, check=check, reason=f"{interaction.user}")
        await self.bot.case(interaction.guild, "purge", user_id=usuario.id if usuario else None,
                            moderator_id=interaction.user.id, details={"deleted": len(deleted), "channel": interaction.channel_id})
        await self.bot.log_event(interaction.guild, ui.embed("Limpieza", f"{len(deleted)} mensajes en {interaction.channel.mention} por {interaction.user.mention}", ui.GREY))
        await interaction.followup.send(embed=ui.ok(f"{len(deleted)} mensajes borrados."))

    @app_commands.command(name="historial", description="Casos de un usuario")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    async def history(self, interaction: discord.Interaction, usuario: discord.User) -> None:
        async with self.bot.db.session() as s:
            cases = await db.user_cases(s, interaction.guild_id, usuario.id, 20)
        lines = [f"`#{c.number}` **{ACTION_ES.get(c.action, c.action)}**{' 🤖' if c.automatic else ''} · "
                 f"<t:{int(c.created_at.timestamp())}:d> · {c.reason or 'sin motivo'}"[:200] for c in cases]
        warns = sum(c.action == "warn" for c in cases)
        await interaction.response.send_message(embed=ui.embed(
            f"Historial de {usuario}", "\n".join(lines) or "Sin casos.", ui.BLUE, Advertencias=warns,
            Total=len(cases)))

    @app_commands.command(name="caso", description="Detalle de un caso")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    async def case(self, interaction: discord.Interaction, numero: int) -> None:
        async with self.bot.db.session() as s:
            c = await db.get_case(s, interaction.guild_id, numero)
        if c is None:
            raise UserError("No existe ese caso.")
        await interaction.response.send_message(embed=ui.embed(
            f"Caso #{c.number} · {ACTION_ES.get(c.action, c.action)}", color=ui.BLUE,
            Usuario=f"<@{c.user_id}>" if c.user_id else None,
            Moderador=f"<@{c.moderator_id}>" if c.moderator_id else ("MACH 🤖" if c.automatic else None),
            Fecha=f"<t:{int(c.created_at.timestamp())}:F>", Motivo=c.reason or "Sin motivo",
            Detalles=", ".join(f"{k}: {v}" for k, v in (c.details or {}).items() if k != "previous_roles") or None),
            )


async def setup(bot: MachSecurity) -> None:
    await bot.add_cog(Moderation(bot))
