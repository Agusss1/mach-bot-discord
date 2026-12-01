"""/seguridad, /confianza, /bloqueo, /panico, /cuarentena"""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from mach_seguridad import audit, db, ui
from mach_seguridad import config as cfgmod
from mach_seguridad.bot import MachSecurity, UserError
from mach_seguridad.detection.nuke import ACTION_LABELS

TUNE_CHOICES = [app_commands.Choice(name=v[3][:100], value=k) for k, v in cfgmod.TUNABLES.items()][:25]
MODULE_CHOICES = [app_commands.Choice(name=v, value=k) for k, v in cfgmod.MODULES.items()]
ON = "🟢 Activo"
OFF = "🔴 Inactivo"


def guild_facts(bot: MachSecurity, guild: discord.Guild, cfg: dict) -> audit.GuildFacts:
    perms = lambda p: {n for n, v in p if v}  # noqa: E731
    return audit.GuildFacts(
        verification_level=guild.verification_level.value,
        mfa_required=guild.mfa_level.value >= 1,
        content_filter_all=guild.explicit_content_filter == discord.ContentFilter.all_members,
        everyone_perms=perms(guild.default_role.permissions),
        roles=[audit.RoleInfo(r.name, r.position, perms(r.permissions), r.managed, len(r.members))
               for r in guild.roles if not r.is_default()],
        bot_top_position=guild.me.top_role.position,
        bot_perms=perms(guild.me.guild_permissions),
        log_channel=bool(cfg.get("log_channel_id") and guild.get_channel(cfg["log_channel_id"])),
        modules={k: cfg[k]["enabled"] for k in ("antinuke", "antiraid", "automod")},
    )


def status_embed(guild: discord.Guild, cfg: dict, score: int | None = None) -> discord.Embed:
    e = ui.embed(f"Seguridad de {guild.name}", "Estado de la protección de este servidor.", ui.BLUE)
    an, ar, am = cfg["antinuke"], cfg["antiraid"], cfg["automod"]
    e.add_field(name="Anti-nuke", value=f"{ON if an['enabled'] else OFF}\nCastigo: **{an['punishment']}**\n"
                f"Ventana: {an['window_s']} s", inline=True)
    e.add_field(name="Anti-raid", value=f"{ON if ar['enabled'] else OFF}\n{ar['join_threshold']} ingresos/"
                f"{ar['window_s']} s\nCuenta mínima: {ar['min_account_age_days']} días", inline=True)
    e.add_field(name="Anti-spam", value=f"{ON if am['enabled'] else OFF}\n{am['max_messages']} msj/{am['window_s']} s\n"
                f"Invitaciones: {'bloqueadas' if am['block_invites'] else 'permitidas'}", inline=True)
    e.add_field(name="Verificación", value=ON if cfg["verification"]["enabled"] else OFF, inline=True)
    e.add_field(name="Registros", value=f"<#{cfg['log_channel_id']}>" if cfg.get("log_channel_id") else "Sin canal",
                inline=True)
    e.add_field(name="Cuarentena", value=f"<@&{cfg['quarantine_role_id']}>" if cfg.get("quarantine_role_id")
                else "Sin rol", inline=True)
    limits = ", ".join(f"{ACTION_LABELS.get(k, k)}: {v}" for k, v in an["limits"].items())
    e.add_field(name="Límites anti-nuke (por ventana)", value=limits, inline=False)
    if score is not None:
        e.add_field(name="Puntaje de seguridad", value=f"**{score}/100** · detalle en `/seguridad auditoria`",
                    inline=False)
    return e


@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
class Security(commands.GroupCog, group_name="seguridad", group_description="Configuración de seguridad"):
    def __init__(self, bot: MachSecurity) -> None:
        self.bot = bot
        super().__init__()

    @app_commands.command(name="setup", description="Crea el canal de registros y el rol de cuarentena")
    async def setup(self, interaction: discord.Interaction) -> None:
        g = interaction.guild
        await interaction.response.defer(ephemeral=True, thinking=True)
        cfg = await self.bot.cfg(g.id)
        notes = []
        log_ch = g.get_channel(cfg.get("log_channel_id") or 0)
        if log_ch is None:
            log_ch = await g.create_text_channel(
                "mach-registros", reason="MACH setup",
                overwrites={g.default_role: discord.PermissionOverwrite(view_channel=False),
                            g.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, embed_links=True)})
            notes.append(f"Canal de registros creado: {log_ch.mention} (solo visible para administradores)")
        cfg["log_channel_id"] = log_ch.id
        qrole = g.get_role(cfg.get("quarantine_role_id") or 0)
        if qrole is None:
            qrole = await g.create_role(name="Cuarentena", permissions=discord.Permissions.none(),
                                        color=discord.Color.dark_grey(), reason="MACH setup")
            notes.append(f"Rol de cuarentena creado: {qrole.mention}")
        cfg["quarantine_role_id"] = qrole.id
        failed = 0
        for ch in g.channels:
            if isinstance(ch, discord.CategoryChannel) or ch.overwrites_for(qrole).view_channel is False:
                continue
            try:
                await ch.set_permissions(qrole, view_channel=False, send_messages=False, connect=False,
                                         reason="MACH: rol de cuarentena")
            except discord.HTTPException:
                failed += 1
        for cat in g.categories:
            try:
                await cat.set_permissions(qrole, view_channel=False, reason="MACH: rol de cuarentena")
            except discord.HTTPException:
                failed += 1
        notes.append("Cuarentena aplicada a todos los canales" + (f" ({failed} fallaron)" if failed else ""))
        try:
            pos = max(1, g.me.top_role.position - 1)
            await qrole.edit(position=pos, reason="MACH: cuarentena por encima de roles comunes")
        except discord.HTTPException:
            notes.append("⚠️ No pude subir el rol de cuarentena; movelo justo debajo del rol de MACH")
        await self.bot.save_cfg(g.id, cfg)
        report = audit.run_audit(guild_facts(self.bot, g, await self.bot.cfg(g.id)))
        e = status_embed(g, await self.bot.cfg(g.id), report.score)
        e.description = "\n".join(f"• {n}" for n in notes) + \
            "\n\n**Importante:** mové el rol de MACH lo más arriba posible en la lista de roles."
        await interaction.followup.send(embed=e, ephemeral=True)

    @app_commands.command(name="estado", description="Estado de todos los módulos de protección")
    async def status(self, interaction: discord.Interaction) -> None:
        cfg = await self.bot.cfg(interaction.guild_id)
        report = audit.run_audit(guild_facts(self.bot, interaction.guild, cfg))
        await interaction.response.send_message(embed=status_embed(interaction.guild, cfg, report.score), ephemeral=True)

    @app_commands.command(name="auditoria", description="Revisa la configuración del servidor y da recomendaciones")
    async def audit_cmd(self, interaction: discord.Interaction) -> None:
        cfg = await self.bot.cfg(interaction.guild_id)
        r = audit.run_audit(guild_facts(self.bot, interaction.guild, cfg))
        color = ui.GREEN if r.score >= 80 else ui.ORANGE if r.score >= 50 else ui.RED
        lines = [("✅ " if c.ok else "❌ ") + c.title + ("" if c.ok or not c.advice else f"\n  ↳ {c.advice}")
                 for c in r.checks]
        await interaction.response.send_message(
            embed=ui.embed(f"Auditoría de seguridad: {r.score}/100", "\n".join(lines), color), ephemeral=True)

    @app_commands.command(name="modulo", description="Activa o desactiva un módulo")
    @app_commands.choices(modulo=MODULE_CHOICES)
    async def module(self, interaction: discord.Interaction, modulo: app_commands.Choice[str], activado: bool) -> None:
        cfg = await self.bot.cfg(interaction.guild_id)
        cfg[modulo.value]["enabled"] = activado
        await self.bot.save_cfg(interaction.guild_id, cfg)
        await self.bot.log_event(interaction.guild, ui.embed(
            "Configuración", f"{interaction.user.mention} {'activó' if activado else 'desactivó'} **{modulo.name}**", ui.GREY))
        await interaction.response.send_message(embed=ui.ok(f"{modulo.name}: {'activado' if activado else 'desactivado'}."), ephemeral=True)

    @app_commands.command(name="ajustar", description="Ajusta un umbral de detección")
    @app_commands.choices(parametro=TUNE_CHOICES)
    async def tune(self, interaction: discord.Interaction, parametro: app_commands.Choice[str], valor: float) -> None:
        cfg = await self.bot.cfg(interaction.guild_id)
        try:
            old, new = cfgmod.tune(cfg, parametro.value, valor)
        except ValueError as exc:
            raise UserError(str(exc)) from None
        await self.bot.save_cfg(interaction.guild_id, cfg)
        await interaction.response.send_message(embed=ui.ok(f"{parametro.name}: {old} → **{new}**"), ephemeral=True)

    @app_commands.command(name="castigo", description="Qué hacer con quien intente destruir el servidor")
    @app_commands.choices(accion=[app_commands.Choice(name="Cuarentena (quitar roles)", value="quarantine"),
                                  app_commands.Choice(name="Expulsar", value="kick"),
                                  app_commands.Choice(name="Banear", value="ban")])
    async def punishment(self, interaction: discord.Interaction, accion: app_commands.Choice[str]) -> None:
        cfg = await self.bot.cfg(interaction.guild_id)
        cfg["antinuke"]["punishment"] = accion.value
        await self.bot.save_cfg(interaction.guild_id, cfg)
        await interaction.response.send_message(embed=ui.ok(f"Castigo anti-nuke: **{accion.name}**."), ephemeral=True)

    @app_commands.command(name="registros", description="Canal donde MACH informa todo")
    async def logs(self, interaction: discord.Interaction, canal: discord.TextChannel) -> None:
        cfg = await self.bot.cfg(interaction.guild_id)
        cfg["log_channel_id"] = canal.id
        await self.bot.save_cfg(interaction.guild_id, cfg)
        await interaction.response.send_message(embed=ui.ok(f"Registros en {canal.mention}."), ephemeral=True)

    @app_commands.command(name="ignorar", description="Excluye un canal o rol del anti-spam (o lo vuelve a incluir)")
    async def ignore(self, interaction: discord.Interaction, canal: discord.TextChannel | None = None,
                     rol: discord.Role | None = None) -> None:
        if not canal and not rol:
            raise UserError("Indicá un canal o un rol.")
        cfg = await self.bot.cfg(interaction.guild_id)
        msgs = []
        for obj, key in ((canal, "ignored_channels"), (rol, "ignored_roles")):
            if obj is None:
                continue
            lst = cfg["automod"][key]
            if obj.id in lst:
                lst.remove(obj.id)
                msgs.append(f"{obj.mention} vuelve a estar protegido")
            else:
                lst.append(obj.id)
                msgs.append(f"{obj.mention} queda excluido del anti-spam")
        await self.bot.save_cfg(interaction.guild_id, cfg)
        await interaction.response.send_message(embed=ui.ok("\n".join(msgs)), ephemeral=True)

    @app_commands.command(name="dominio", description="Bloquea o desbloquea un dominio de enlaces")
    async def domain(self, interaction: discord.Interaction, dominio: str) -> None:
        d = dominio.lower().strip().removeprefix("https://").removeprefix("http://").removeprefix("www.").split("/")[0]
        if "." not in d:
            raise UserError("Dominio no válido. Ejemplo: sitio-malo.com")
        cfg = await self.bot.cfg(interaction.guild_id)
        lst = cfg["automod"]["blocked_domains"]
        (lst.remove if d in lst else lst.append)(d)
        await self.bot.save_cfg(interaction.guild_id, cfg)
        await interaction.response.send_message(embed=ui.ok(f"`{d}` {'bloqueado' if d in lst else 'desbloqueado'}."), ephemeral=True)


@app_commands.guild_only()
class Trust(commands.GroupCog, group_name="confianza", group_description="Usuarios de confianza (exentos del anti-nuke)"):
    def __init__(self, bot: MachSecurity) -> None:
        self.bot = bot
        super().__init__()

    async def _owner_only(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != interaction.guild.owner_id:
            raise UserError("Solo el dueño del servidor puede gestionar la lista de confianza.")

    @app_commands.command(name="agregar", description="Exime a un usuario o bot del anti-nuke (solo el dueño)")
    async def add(self, interaction: discord.Interaction, usuario: discord.User) -> None:
        await self._owner_only(interaction)
        async with self.bot.db.session() as s:
            await s.merge(db.TrustedUser(guild_id=interaction.guild_id, user_id=usuario.id, added_by=interaction.user.id))
        self.bot.invalidate_trusted(interaction.guild_id)
        await self.bot.log_event(interaction.guild, ui.embed("Confianza", f"{usuario.mention} agregado a la lista de confianza", ui.ORANGE))
        await interaction.response.send_message(embed=ui.ok(f"{usuario.mention} es de confianza."), ephemeral=True)

    @app_commands.command(name="quitar", description="Quita a un usuario de la lista de confianza (solo el dueño)")
    async def remove(self, interaction: discord.Interaction, usuario: discord.User) -> None:
        await self._owner_only(interaction)
        async with self.bot.db.session() as s:
            row = await s.get(db.TrustedUser, (interaction.guild_id, usuario.id))
            if row:
                await s.delete(row)
        self.bot.invalidate_trusted(interaction.guild_id)
        await interaction.response.send_message(embed=ui.ok(f"{usuario.mention} ya no es de confianza."), ephemeral=True)

    @app_commands.command(name="ver", description="Lista de usuarios de confianza")
    @app_commands.default_permissions(manage_guild=True)
    async def show(self, interaction: discord.Interaction) -> None:
        async with self.bot.db.session() as s:
            ids = await db.trusted_ids(s, interaction.guild_id)
        text = "\n".join(f"<@{i}>" for i in ids) or "Nadie (además del dueño)."
        await interaction.response.send_message(embed=ui.embed("Usuarios de confianza", text), ephemeral=True)


@app_commands.guild_only()
@app_commands.default_permissions(manage_channels=True)
class Lockdown(commands.GroupCog, group_name="bloqueo", group_description="Bloquear canales"):
    def __init__(self, bot: MachSecurity) -> None:
        self.bot = bot
        super().__init__()

    @app_commands.command(name="activar", description="Nadie puede escribir (un canal o todo el servidor)")
    async def on(self, interaction: discord.Interaction, canal: discord.TextChannel | None = None,
                 motivo: str = "bloqueo manual") -> None:
        await interaction.response.defer(thinking=True)
        n = await self.bot.lockdown(interaction.guild, [canal] if canal else None, motivo)
        await self.bot.case(interaction.guild, "lockdown", moderator_id=interaction.user.id, reason=motivo,
                            details={"channels": n})
        await self.bot.log_event(interaction.guild, ui.embed("Bloqueo activado", f"{n} canales · por {interaction.user.mention}\nMotivo: {motivo}", ui.ORANGE))
        await interaction.followup.send(embed=ui.embed("Bloqueo activado", f"🔒 {n} canal(es) bloqueado(s).\nMotivo: {motivo}", ui.ORANGE))

    @app_commands.command(name="desactivar", description="Restaura los permisos previos al bloqueo")
    async def off(self, interaction: discord.Interaction, canal: discord.TextChannel | None = None) -> None:
        await interaction.response.defer(thinking=True)
        n = await self.bot.unlock(interaction.guild, [canal] if canal else None)
        await self.bot.log_event(interaction.guild, ui.embed("Bloqueo levantado", f"{n} canales · por {interaction.user.mention}", ui.GREEN))
        await interaction.followup.send(embed=ui.embed("Bloqueo levantado", f"🔓 {n} canal(es) restaurado(s).", ui.GREEN))


class Emergency(commands.Cog):
    def __init__(self, bot: MachSecurity) -> None:
        self.bot = bot

    @app_commands.command(name="panico", description="Emergencia: bloquea todo, pausa invitaciones y sube la verificación")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    async def panic(self, interaction: discord.Interaction, activar: bool) -> None:
        g = interaction.guild
        await interaction.response.defer(thinking=True)
        if activar:
            n = await self.bot.lockdown(g, None, "modo pánico")
            done = await self.bot.harden_guild(g, "modo pánico")
            await self.bot.case(g, "panic", moderator_id=interaction.user.id, reason="modo pánico")
            text = f"🔒 {n} canales bloqueados\n" + "\n".join(f"• {d}" for d in done) + \
                "\n\nDesactivalo con `/panico activar:False` cuando pase el peligro."
            await self.bot.log_event(g, ui.embed("MODO PÁNICO ACTIVADO", f"Por {interaction.user.mention}\n{text}", ui.RED), alert=True)
            await interaction.followup.send(embed=ui.embed("MODO PÁNICO ACTIVADO", text, ui.RED))
        else:
            n = await self.bot.unlock(g)
            await self.bot.soften_guild(g)
            await self.bot.log_event(g, ui.embed("Modo pánico desactivado", f"Por {interaction.user.mention}", ui.GREEN))
            await interaction.followup.send(embed=ui.embed("Modo pánico desactivado",
                                                           f"🔓 {n} canales restaurados, invitaciones reactivadas.", ui.GREEN))

    @app_commands.command(name="cuarentena-liberar", description="Libera a alguien de la cuarentena y le devuelve sus roles")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    async def release(self, interaction: discord.Interaction, usuario: discord.Member) -> None:
        g = interaction.guild
        cfg = await self.bot.cfg(g.id)
        async with self.bot.db.session() as s:
            cases = [c for c in await db.user_cases(s, g.id, usuario.id, 50) if c.action == "quarantine"]
        prev = [g.get_role(r) for r in (cases[0].details.get("previous_roles", []) if cases else [])]
        roles = [r for r in prev if r and r < g.me.top_role and not r.managed]
        keep = [r for r in usuario.roles[1:] if r.id != cfg.get("quarantine_role_id")]
        await usuario.edit(roles=list(dict.fromkeys(keep + roles)), reason=f"Liberado por {interaction.user}")
        await self.bot.case(g, "unquarantine", user_id=usuario.id, moderator_id=interaction.user.id)
        await interaction.response.send_message(embed=ui.ok(f"{usuario.mention} liberado; {len(roles)} roles restaurados."))


async def setup(bot: MachSecurity) -> None:
    for cog in (Security, Trust, Lockdown, Emergency):
        await bot.add_cog(cog(bot))
