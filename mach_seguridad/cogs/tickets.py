"""Tickets de soporte: panel con botón, canal privado por ticket, cierre con transcripción."""

from __future__ import annotations

import io
import re

import discord
from discord import app_commands
from discord.ext import commands

from mach_seguridad import ui
from mach_seguridad.bot import MachSecurity, UserError

TOPIC = re.compile(r"ticket:(\d+)")
CATEGORIES = {"ayuda": ("❓", "Ayuda con el bot"), "error": ("🐞", "Reportar un error"),
              "sugerencia": ("💡", "Sugerencia"), "otro": ("📩", "Otro")}


def ticket_owner(channel: discord.abc.GuildChannel) -> int | None:
    m = TOPIC.search(getattr(channel, "topic", None) or "")
    return int(m.group(1)) if m else None


def is_staff(member: discord.Member, cfg: dict) -> bool:
    rid = cfg["tickets"]["support_role_id"]
    return member.guild_permissions.manage_channels or any(r.id == rid for r in member.roles)


class TicketModal(discord.ui.Modal, title="Abrir ticket de soporte"):
    asunto = discord.ui.TextInput(label="Asunto", max_length=100, placeholder="Ej: el anti-raid no se activa")
    detalle = discord.ui.TextInput(label="Contanos qué pasa", style=discord.TextStyle.paragraph, max_length=1500,
                                   placeholder="Qué intentaste, qué esperabas y qué pasó. ID del servidor si aplica.")

    def __init__(self, kind: str) -> None:
        super().__init__()
        self.kind = kind

    async def on_submit(self, interaction: discord.Interaction) -> None:
        bot: MachSecurity = interaction.client  # type: ignore[assignment]
        g, user = interaction.guild, interaction.user
        cfg = await bot.cfg(g.id)
        tc = cfg["tickets"]
        for ch in g.text_channels:
            if ticket_owner(ch) == user.id:
                return await interaction.response.send_message(
                    embed=ui.error(f"Ya tenés un ticket abierto: {ch.mention}"), ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        tc["counter"] += 1
        n = tc["counter"]
        await bot.save_cfg(g.id, cfg)
        category = g.get_channel(tc["category_id"] or 0)
        support = g.get_role(tc["support_role_id"] or 0)
        overwrites = {
            g.default_role: discord.PermissionOverwrite(view_channel=False),
            user: discord.PermissionOverwrite(view_channel=True, send_messages=True, attach_files=True,
                                              read_message_history=True),
            g.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True,
                                              read_message_history=True, embed_links=True, attach_files=True),
        }
        if support:
            overwrites[support] = discord.PermissionOverwrite(view_channel=True, send_messages=True,
                                                              read_message_history=True, attach_files=True)
        emoji, label = CATEGORIES[self.kind]
        ch = await g.create_text_channel(
            f"ticket-{n:04d}-{user.name}"[:90], category=category if isinstance(category, discord.CategoryChannel) else None,
            overwrites=overwrites, topic=f"{emoji} {label} · ticket:{user.id}", reason=f"Ticket #{n} de {user}")
        view = discord.ui.View(timeout=None)
        view.add_item(CloseButton())
        e = ui.embed(f"Ticket #{n:04d} · {label}", f"**{self.asunto.value}**\n\n{self.detalle.value}", ui.BLUE,
                     Usuario=user.mention, Categoría=f"{emoji} {label}")
        e.set_footer(text="MACH · Soporte — un miembro del equipo te responderá pronto")
        await ch.send(content=f"{user.mention} {support.mention if support else ''}", embed=e, view=view,
                      allowed_mentions=discord.AllowedMentions(users=True, roles=True))
        await interaction.followup.send(embed=ui.ok(f"Ticket creado: {ch.mention}"), ephemeral=True)
        await _log(bot, g, ui.embed("Ticket abierto", f"#{n:04d} · {label} · {ch.mention}", ui.BLUE,
                                    Usuario=ui.user_line(user), Asunto=self.asunto.value))


class OpenSelect(discord.ui.DynamicItem[discord.ui.Select], template=r"mach:ticket:open"):
    def __init__(self) -> None:
        super().__init__(discord.ui.Select(
            custom_id="mach:ticket:open", placeholder="📩 Elegí el motivo para abrir un ticket",
            options=[discord.SelectOption(label=l, value=k, emoji=e) for k, (e, l) in CATEGORIES.items()]))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):  # type: ignore[override]
        return cls()

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(TicketModal(self.item.values[0]))
        try:  # resetea la selección del menú
            await interaction.message.edit(view=_panel_view())
        except discord.HTTPException:
            pass


class CloseButton(discord.ui.DynamicItem[discord.ui.Button], template=r"mach:ticket:close"):
    def __init__(self) -> None:
        super().__init__(discord.ui.Button(label="Cerrar ticket", emoji="🔒", style=discord.ButtonStyle.danger,
                                           custom_id="mach:ticket:close"))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):  # type: ignore[override]
        return cls()

    async def callback(self, interaction: discord.Interaction) -> None:
        await close_ticket(interaction)


def _panel_view() -> discord.ui.View:
    v = discord.ui.View(timeout=None)
    v.add_item(OpenSelect())
    return v


async def _log(bot: MachSecurity, g: discord.Guild, e: discord.Embed, file: discord.File | None = None) -> None:
    cfg = await bot.cfg(g.id)
    ch = g.get_channel(cfg["tickets"]["log_channel_id"] or cfg.get("log_channel_id") or 0)
    if ch:
        try:
            await ch.send(embed=e, **({"file": file} if file else {}))
        except discord.HTTPException:
            pass


async def close_ticket(interaction: discord.Interaction, motivo: str | None = None) -> None:
    bot: MachSecurity = interaction.client  # type: ignore[assignment]
    ch = interaction.channel
    owner_id = ticket_owner(ch)
    if owner_id is None:
        raise UserError("Este canal no es un ticket.")
    cfg = await bot.cfg(interaction.guild_id)
    if interaction.user.id != owner_id and not is_staff(interaction.user, cfg):
        return await interaction.response.send_message(embed=ui.error("Solo el autor o el equipo de soporte."), ephemeral=True)
    await interaction.response.send_message(embed=ui.embed("Cerrando ticket…", "Se guarda la transcripción y el canal "
                                                           "se elimina en unos segundos.", ui.ORANGE))
    lines = [f"Transcripción de #{ch.name} · {interaction.guild.name}", ""]
    async for m in ch.history(limit=1000, oldest_first=True):
        text = m.content + "".join(f"\n  [{e.title or ''}] {e.description or ''}" for e in m.embeds)
        text += "".join(f"\n  [adjunto] {a.url}" for a in m.attachments)
        lines.append(f"[{m.created_at:%Y-%m-%d %H:%M}] {m.author}: {text}")
    data = "\n".join(lines).encode()
    e = ui.embed("Ticket cerrado", f"#{ch.name}", ui.GREY, Autor=f"<@{owner_id}>",
                 Cerrado_por=interaction.user.mention, Motivo=motivo)
    await _log(bot, interaction.guild, e, discord.File(io.BytesIO(data), f"{ch.name}.txt"))
    owner = interaction.guild.get_member(owner_id)
    if owner:
        try:
            await owner.send(embed=ui.embed(f"Tu ticket en {interaction.guild.name} fue cerrado",
                                            "Te dejamos la transcripción. ¡Gracias por escribirnos!", ui.BLUE),
                             file=discord.File(io.BytesIO(data), f"{ch.name}.txt"))
        except discord.HTTPException:
            pass
    import asyncio
    await asyncio.sleep(5)
    try:
        await ch.delete(reason=f"Ticket cerrado por {interaction.user}")
    except discord.HTTPException:
        pass


class Tickets(commands.Cog):
    def __init__(self, bot: MachSecurity) -> None:
        self.bot = bot
        bot.add_dynamic_items(OpenSelect, CloseButton)

    ticket = app_commands.Group(name="ticket", description="Tickets de soporte", guild_only=True)

    @ticket.command(name="panel", description="Publica el panel para abrir tickets de soporte")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def panel(self, interaction: discord.Interaction, canal: discord.TextChannel, equipo: discord.Role,
                    categoria: discord.CategoryChannel | None = None,
                    registros: discord.TextChannel | None = None) -> None:
        g = interaction.guild
        await interaction.response.defer(thinking=True)
        if categoria is None:
            categoria = discord.utils.get(g.categories, name="Tickets") or await g.create_category(
                "Tickets", overwrites={g.default_role: discord.PermissionOverwrite(view_channel=False),
                                       g.me: discord.PermissionOverwrite(view_channel=True, manage_channels=True)},
                reason="MACH tickets")
        cfg = await self.bot.cfg(g.id)
        cfg["tickets"].update(category_id=categoria.id, support_role_id=equipo.id,
                              log_channel_id=registros.id if registros else None)
        await self.bot.save_cfg(g.id, cfg)
        e = ui.embed("Soporte de MACH", "¿Necesitás ayuda con el bot, encontraste un error o tenés una idea?\n\n"
                     "**Elegí un motivo en el menú** y se abrirá un canal privado con el equipo de soporte.\n\n"
                     "❓ Ayuda con el bot · 🐞 Reportar un error · 💡 Sugerencia · 📩 Otro", ui.BLUE)
        await canal.send(embed=e, view=_panel_view())
        await interaction.followup.send(embed=ui.ok(
            f"Panel publicado en {canal.mention}.\nLos tickets se crean en **{categoria.name}** y los ve {equipo.mention}."))

    @ticket.command(name="cerrar", description="Cierra este ticket (guarda la transcripción)")
    async def close(self, interaction: discord.Interaction, motivo: str | None = None) -> None:
        await close_ticket(interaction, motivo)

    @ticket.command(name="agregar", description="Suma a alguien a este ticket")
    async def add(self, interaction: discord.Interaction, usuario: discord.Member) -> None:
        await self._member(interaction, usuario, True)

    @ticket.command(name="quitar", description="Saca a alguien de este ticket")
    async def remove(self, interaction: discord.Interaction, usuario: discord.Member) -> None:
        await self._member(interaction, usuario, False)

    async def _member(self, interaction: discord.Interaction, usuario: discord.Member, add: bool) -> None:
        if ticket_owner(interaction.channel) is None:
            raise UserError("Este canal no es un ticket.")
        if not is_staff(interaction.user, await self.bot.cfg(interaction.guild_id)):
            raise UserError("Solo el equipo de soporte.")
        await interaction.channel.set_permissions(
            usuario, overwrite=discord.PermissionOverwrite(view_channel=True, send_messages=True,
                                                           read_message_history=True) if add else None)
        await interaction.response.send_message(embed=ui.ok(
            f"{usuario.mention} {'agregado al' if add else 'quitado del'} ticket."))


async def setup(bot: MachSecurity) -> None:
    await bot.add_cog(Tickets(bot))
