"""Registro de eventos del servidor en el canal de registros."""

from __future__ import annotations

import discord
from discord.ext import commands

from mach_seguridad import ui
from mach_seguridad.bot import MachSecurity


class Logs(commands.Cog):
    def __init__(self, bot: MachSecurity) -> None:
        self.bot = bot

    async def _log(self, guild: discord.Guild | None, e: discord.Embed) -> None:
        if guild is not None:
            await self.bot.log_event(guild, e)

    @commands.Cog.listener()
    async def on_message_delete(self, m: discord.Message) -> None:
        if m.guild is None or m.author.bot:
            return
        cfg = await self.bot.cfg(m.guild.id)
        if m.channel.id == cfg.get("log_channel_id"):
            return
        files = ", ".join(a.filename for a in m.attachments) or None
        await self._log(m.guild, ui.embed("Mensaje eliminado", (m.content or "*sin texto*")[:1500], ui.GREY,
                                          Autor=ui.user_line(m.author), Canal=m.channel.mention, Adjuntos=files))

    @commands.Cog.listener()
    async def on_bulk_message_delete(self, messages: list[discord.Message]) -> None:
        if messages and messages[0].guild:
            await self._log(messages[0].guild, ui.embed("Borrado masivo", f"{len(messages)} mensajes en "
                                                        f"{messages[0].channel.mention}", ui.GREY))

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if after.guild is None or after.author.bot or before.content == after.content:
            return
        await self._log(after.guild, ui.embed("Mensaje editado", f"[Ir al mensaje]({after.jump_url})", ui.GREY,
                                              Autor=ui.user_line(after.author), Antes=before.content[:500] or "—",
                                              Después=after.content[:500] or "—"))

    @commands.Cog.listener()
    async def on_member_join(self, m: discord.Member) -> None:
        age = (discord.utils.utcnow() - m.created_at).days
        await self._log(m.guild, ui.embed("Ingreso", ui.user_line(m), ui.ORANGE if age < 7 else ui.GREEN,
                                          Cuenta_creada=f"<t:{int(m.created_at.timestamp())}:R>" + (" ⚠️ nueva" if age < 7 else ""),
                                          Miembros=m.guild.member_count))

    @commands.Cog.listener()
    async def on_member_remove(self, m: discord.Member) -> None:
        roles = ", ".join(r.mention for r in m.roles[1:]) or None
        await self._log(m.guild, ui.embed("Salida", ui.user_line(m), ui.GREY, Roles=roles))

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member) -> None:
        added = [r for r in after.roles if r not in before.roles]
        removed = [r for r in before.roles if r not in after.roles]
        if added or removed:
            await self._log(after.guild, ui.embed("Roles modificados", ui.user_line(after), ui.BLUE,
                                                  Agregados=", ".join(r.mention for r in added) or None,
                                                  Quitados=", ".join(r.mention for r in removed) or None))
        if before.nick != after.nick:
            await self._log(after.guild, ui.embed("Apodo cambiado", ui.user_line(after), ui.GREY,
                                                  Antes=before.nick or "—", Después=after.nick or "—"))

    @commands.Cog.listener()
    async def on_member_ban(self, g: discord.Guild, user: discord.User) -> None:
        await self._log(g, ui.embed("Baneo", ui.user_line(user), ui.RED))

    @commands.Cog.listener()
    async def on_member_unban(self, g: discord.Guild, user: discord.User) -> None:
        await self._log(g, ui.embed("Desbaneo", ui.user_line(user), ui.GREEN))

    @commands.Cog.listener()
    async def on_guild_channel_create(self, ch: discord.abc.GuildChannel) -> None:
        await self._log(ch.guild, ui.embed("Canal creado", f"{ch.mention} (`{ch.name}`)", ui.BLUE))

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, ch: discord.abc.GuildChannel) -> None:
        await self._log(ch.guild, ui.embed("Canal eliminado", f"`#{ch.name}`", ui.ORANGE))

    @commands.Cog.listener()
    async def on_guild_role_create(self, r: discord.Role) -> None:
        await self._log(r.guild, ui.embed("Rol creado", r.mention, ui.BLUE))

    @commands.Cog.listener()
    async def on_guild_role_delete(self, r: discord.Role) -> None:
        await self._log(r.guild, ui.embed("Rol eliminado", f"`@{r.name}`", ui.ORANGE))


async def setup(bot: MachSecurity) -> None:
    await bot.add_cog(Logs(bot))
