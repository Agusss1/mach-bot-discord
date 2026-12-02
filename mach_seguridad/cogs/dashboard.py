"""Centro de operaciones: /panel, /estadisticas, /riesgo, /eventos, /protocolo, /protegidos."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from mach_seguridad import audit, db, ui
from mach_seguridad import config as cfgmod
from mach_seguridad.bot import MachSecurity, UserError
from mach_seguridad.detection import intel

KIND_ES = {
    "spam": "Spam", "phishing": "Phishing", "raid": "Incursiones", "raid_ingreso": "Ingresos en raid",
    "nuke": "Intentos de nuke", "permiso_peligroso": "Permisos peligrosos", "protegido": "Recursos protegidos",
    "cuenta_sospechosa": "Cuentas sospechosas", "bot_no_verificado": "Bots no verificados",
    "webhook_abuso": "Abuso de webhooks", "webhook_cambio": "Cambios de webhooks", "coordinacion": "Ataques coordinados",
    "coordinado": "Mensajes coordinados", "oleada": "Oleadas de cuentas", "ingreso_coordinado": "Ingresos en oleada",
    "multicanal": "Spam multicanal", "link_nuevo": "Enlaces de recién llegados", "anomalia": "Anomalías de actividad",
    "protocolo": "Protocolos", "protocolo_ingreso": "Aislados por protocolo", "advertencia": "Advertencias",
    "aislamiento": "Aislamientos", "admin": "Comandos de admins",
}
THREATS = ("spam", "phishing", "raid", "nuke", "permiso_peligroso", "protegido", "cuenta_sospechosa", "webhook_abuso",
           "coordinacion", "oleada", "multicanal", "anomalia", "bot_no_verificado")
KIND_CHOICES = [app_commands.Choice(name=v, value=k) for k, v in KIND_ES.items()][:25]
ON, OFF = "🟢", "🔴"


def _bar(n: int, top: int, width: int = 12) -> str:
    return "█" * max(1, round(width * n / top)) if top else ""


async def ranking(bot: MachSecurity, g: discord.Guild, limit: int = 10) -> list[tuple[int, int]]:
    async with bot.db.session() as s:
        users = await db.risky_users(s, g.id)
    now = discord.utils.utcnow()
    scored = [(uid, intel.risk_score([(e.points, (now - e.created_at).total_seconds() / 3600) for e in evs]))
              for uid, evs in users.items()]
    return sorted([x for x in scored if x[1] > 0], key=lambda x: -x[1])[:limit]


async def panel_embed(bot: MachSecurity, g: discord.Guild) -> discord.Embed:
    from mach_seguridad.cogs.security import guild_facts
    cfg = await bot.cfg(g.id)
    report = audit.run_audit(guild_facts(bot, g, cfg))
    async with bot.db.session() as s:
        day = await db.event_stats(s, g.id, 1)
        week = await db.event_stats(s, g.id, 7)
        cases = await s.scalars(db.select(db.Case).where(db.Case.guild_id == g.id).order_by(db.Case.number.desc()).limit(5))
        cases = list(cases)
    level = cfg["protocols"]["active"]
    threat_day = sum(day.get(k, 0) for k in THREATS)
    threat_week = sum(week.get(k, 0) for k in THREATS)
    state = "🚨 PROTOCOLO NIVEL %d ACTIVO" % level if level else ("🟠 Amenazas en las últimas 24 h" if threat_day else "🟢 Todo en calma")
    e = ui.embed(f"Centro de operaciones · {g.name}", f"**Estado:** {state}\n**Puntaje de seguridad:** "
                 f"{report.score}/100", ui.RED if level else ui.ORANGE if threat_day else ui.GREEN)
    e.add_field(name="Módulos", value="\n".join(f"{ON if cfg[k]['enabled'] else OFF} {v}"
                                                for k, v in cfgmod.MODULES.items()), inline=True)
    e.add_field(name="Amenazas", value=f"24 h: **{threat_day}**\n7 días: **{threat_week}**\n" + "\n".join(
        f"• {KIND_ES[k]}: {week[k]}" for k in sorted(THREATS, key=lambda k: -week.get(k, 0)) if week.get(k))[:1000]
        or "Sin amenazas", inline=True)
    top = await ranking(bot, g, 5)
    e.add_field(name="Usuarios de mayor riesgo", value="\n".join(
        f"{intel.risk_level(sc)[1]} <@{u}> · {sc}" for u, sc in top) or "Nadie", inline=True)
    e.add_field(name="Últimos incidentes", value="\n".join(
        f"`#{c.number}` {c.action} {f'<@{c.user_id}>' if c.user_id else ''} · <t:{int(c.created_at.timestamp())}:R>"
        for c in cases) or "Ninguno", inline=False)
    prot = cfg["protected"]
    e.add_field(name="Protegidos", value=f"{len(prot['channels'])} canales · {len(prot['roles'])} roles", inline=True)
    e.add_field(name="Equipo de alertas", value=f"<@&{cfg['alerts']['role_id']}>" if cfg["alerts"]["role_id"]
                else "@here", inline=True)
    return e


class PanelView(discord.ui.View):
    def __init__(self, bot: MachSecurity) -> None:
        super().__init__(timeout=900)
        self.bot = bot

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(embed=ui.error("Solo administradores."), ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Actualizar", emoji="🔄", style=discord.ButtonStyle.secondary)
    async def refresh(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.edit_message(embed=await panel_embed(self.bot, interaction.guild), view=self)

    @discord.ui.button(label="Estadísticas", emoji="📊", style=discord.ButtonStyle.primary)
    async def stats(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.send_message(embed=await stats_embed(self.bot, interaction.guild, 7))

    @discord.ui.button(label="Protocolo nivel 2", emoji="🚨", style=discord.ButtonStyle.danger)
    async def protocol(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.defer()
        done = await self.bot.activate_protocol(interaction.guild, 2, "activado desde el panel", interaction.user.mention)
        await interaction.followup.send(embed=ui.ok("\n".join(done) or "Ya había un protocolo igual o mayor activo."))

    @discord.ui.button(label="Desactivar protocolo", emoji="✅", style=discord.ButtonStyle.success)
    async def off(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.defer()
        ok = await self.bot.deactivate_protocol(interaction.guild, interaction.user.mention)
        await interaction.followup.send(embed=ui.ok("Protocolo desactivado." if ok else "No había protocolo activo."))


async def stats_embed(bot: MachSecurity, g: discord.Guild, days: int) -> discord.Embed:
    async with bot.db.session() as s:
        ev = await db.event_stats(s, g.id, days)
        cs = await db.case_stats(s, g.id, days)
    threats = {k: ev[k] for k in THREATS if ev.get(k)}
    top = max(threats.values(), default=0)
    e = ui.embed(f"Estadísticas de amenazas · {days} días", "\n".join(
        f"`{KIND_ES[k]:<24}` {_bar(n, top)} **{n}**" for k, n in sorted(threats.items(), key=lambda x: -x[1]))
        or "No se detectaron amenazas en este período. 🟢", ui.BLUE)
    e.add_field(name="Total de amenazas", value=str(sum(threats.values())), inline=True)
    e.add_field(name="Sanciones", value="\n".join(f"{k}: {n}" for k, n in sorted(cs.items(), key=lambda x: -x[1]))
                or "Ninguna", inline=True)
    e.add_field(name="Acciones de admins", value=str(ev.get("admin", 0)), inline=True)
    return e


async def _respond(interaction: discord.Interaction, embed: discord.Embed, view: discord.ui.View | None = None) -> None:
    kw = {"embed": embed} | ({"view": view} if view else {})
    if interaction.response.is_done():
        await interaction.followup.send(**kw)
    else:
        await interaction.response.send_message(**kw)


class Dashboard(commands.Cog):
    def __init__(self, bot: MachSecurity) -> None:
        self.bot = bot

    @app_commands.command(name="panel", description="Centro de operaciones: estado, amenazas, riesgo e incidentes")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def panel(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        await _respond(interaction, await panel_embed(self.bot, interaction.guild), PanelView(self.bot))

    @app_commands.command(name="estadisticas", description="Amenazas detectadas y sanciones")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.choices(periodo=[app_commands.Choice(name="24 horas", value=1),
                                   app_commands.Choice(name="7 días", value=7),
                                   app_commands.Choice(name="30 días", value=30)])
    async def stats(self, interaction: discord.Interaction, periodo: app_commands.Choice[int] | None = None) -> None:
        await interaction.response.defer(thinking=True)
        await _respond(interaction, await stats_embed(self.bot, interaction.guild, periodo.value if periodo else 7))

    @app_commands.command(name="eventos", description="Registro detallado de eventos de seguridad")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.choices(tipo=KIND_CHOICES)
    async def events(self, interaction: discord.Interaction, tipo: app_commands.Choice[str] | None = None,
                     usuario: discord.User | None = None, cantidad: app_commands.Range[int, 1, 25] = 15) -> None:
        await interaction.response.defer(thinking=True)
        async with self.bot.db.session() as s:
            evs = await db.recent_events(s, interaction.guild.id, tipo.value if tipo else None,
                                         usuario.id if usuario else None, cantidad)
        lines = [f"<t:{int(e.created_at.timestamp())}:R> **{KIND_ES.get(e.kind, e.kind)}**"
                 f"{f' · <@{e.user_id}>' if e.user_id else ''}{f' · +{e.points}' if e.points else ''}\n"
                 f"└ {(e.detail or '').replace(chr(10), ' ')[:140]}" for e in evs]
        await _respond(interaction, ui.embed("Registro de eventos" + (f" · {tipo.name}" if tipo else ""),
                                             "\n".join(lines)[:4000] or "Sin eventos.", ui.GREY))

    # ------------------------------------------------------------ riesgo

    riesgo = app_commands.Group(name="riesgo", description="Puntuación de riesgo y perfiles",
                                guild_only=True, default_permissions=discord.Permissions(moderate_members=True))

    @riesgo.command(name="usuario", description="Perfil de riesgo de un usuario")
    async def risk_user(self, interaction: discord.Interaction, usuario: discord.User) -> None:
        await interaction.response.defer(thinking=True)
        g = interaction.guild
        score, evs = await self.bot.risk(g.id, usuario.id)
        async with self.bot.db.session() as s:
            cases = await db.user_cases(s, g.id, usuario.id, 5)
        name, icon = intel.risk_level(score)
        member = g.get_member(usuario.id)
        e = ui.embed(f"Perfil de riesgo · {usuario}", f"{icon} **{score}/100 · riesgo {name}**",
                     ui.RED if score >= 50 else ui.ORANGE if score >= 25 else ui.GREEN)
        e.set_thumbnail(url=usuario.display_avatar.url)
        rep = intel.account_risk(usuario.created_at, has_avatar=usuario.avatar is not None, name=usuario.name,
                                 global_name=usuario.global_name, has_badges=bool(usuario.public_flags.value))
        e.add_field(name="Cuenta", value=f"Creada <t:{int(usuario.created_at.timestamp())}:R>\n"
                    f"Sospecha de bot: **{rep.score}/100**" + (f"\nEntró <t:{int(member.joined_at.timestamp())}:R>"
                                                                if member and member.joined_at else ""), inline=True)
        counts: dict[str, int] = {}
        for ev in evs:
            if ev.points:
                counts[ev.kind] = counts.get(ev.kind, 0) + 1
        e.add_field(name="Factores (7 días)", value="\n".join(f"• {KIND_ES.get(k, k)} ×{n}" for k, n in counts.items())
                    or "Ninguno", inline=True)
        e.add_field(name="Historial de incidentes", value="\n".join(
            f"`#{c.number}` {c.action} · {(c.reason or '')[:60]}" for c in cases) or "Sin casos", inline=False)
        await _respond(interaction, e)

    @riesgo.command(name="ranking", description="Usuarios con más riesgo acumulado")
    async def risk_top(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        top = await ranking(self.bot, interaction.guild, 15)
        await _respond(interaction, ui.embed("Ranking de riesgo", "\n".join(
            f"{i}. {intel.risk_level(sc)[1]} <@{u}> · **{sc}**/100" for i, (u, sc) in enumerate(top, 1))
            or "Nadie tiene riesgo acumulado. 🟢", ui.ORANGE))

    @riesgo.command(name="reiniciar", description="Pone en cero el riesgo de un usuario (falso positivo)")
    async def risk_reset(self, interaction: discord.Interaction, usuario: discord.User) -> None:
        async with self.bot.db.session() as s:
            await db.reset_risk(s, interaction.guild.id, usuario.id)
        self.bot._escalated.pop((interaction.guild.id, usuario.id), None)
        await self.bot.record(interaction.guild, "admin", interaction.user.id, 0, f"Riesgo reiniciado a {usuario}")
        await _respond(interaction, ui.ok(f"Riesgo de {usuario.mention} en 0."))

    # ------------------------------------------------------------ protocolos

    protocolo = app_commands.Group(name="protocolo", description="Protocolos de emergencia",
                                   guild_only=True, default_permissions=discord.Permissions(manage_guild=True))
    LEVELS = [app_commands.Choice(name=f"Nivel {i}", value=i) for i in (1, 2, 3)]

    @protocolo.command(name="activar", description="Activa un protocolo de emergencia")
    @app_commands.choices(nivel=LEVELS)
    async def p_on(self, interaction: discord.Interaction, nivel: app_commands.Choice[int], motivo: str = "manual") -> None:
        await interaction.response.defer(thinking=True)
        done = await self.bot.activate_protocol(interaction.guild, nivel.value, motivo, interaction.user.mention)
        await _respond(interaction, ui.embed(f"Protocolo nivel {nivel.value} activado", "\n".join(f"• {d}" for d in done)
                                             or "Ya hay un protocolo igual o mayor activo.", ui.RED))

    @protocolo.command(name="desactivar", description="Termina el protocolo y restaura todo")
    async def p_off(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        ok = await self.bot.deactivate_protocol(interaction.guild, interaction.user.mention)
        await _respond(interaction, ui.ok("Protocolo desactivado y todo restaurado." if ok else "No había protocolo activo."))

    @protocolo.command(name="ver", description="Qué hace cada nivel y cuándo se activa solo")
    async def p_show(self, interaction: discord.Interaction) -> None:
        pc = (await self.bot.cfg(interaction.guild.id))["protocols"]
        active = f"nivel {pc['active']}" if pc["active"] else "ninguno"
        e = ui.embed("Protocolos de emergencia", f"Activo: **{active}**")
        for lvl in ("1", "2", "3"):
            e.add_field(name=f"Nivel {lvl}", value="\n".join(f"• {cfgmod.PROTOCOL_ACTIONS[a]}" for a in pc["levels"][lvl])
                        or "Sin acciones", inline=False)
        auto = {"auto_raid": "Raid", "auto_nuke": "Nuke", "auto_anomaly": "Anomalía", "auto_coord": "Ataque coordinado"}
        e.add_field(name="Activación automática", value="\n".join(
            f"{v}: {f'nivel {pc[k]}' if pc[k] else 'no'}" for k, v in auto.items()), inline=False)
        await _respond(interaction, e)

    @protocolo.command(name="configurar", description="Agrega o quita una acción de un nivel")
    @app_commands.choices(nivel=LEVELS, accion=[app_commands.Choice(name=v, value=k)
                                                for k, v in cfgmod.PROTOCOL_ACTIONS.items()])
    async def p_cfg(self, interaction: discord.Interaction, nivel: app_commands.Choice[int],
                    accion: app_commands.Choice[str], incluir: bool) -> None:
        cfg = await self.bot.cfg(interaction.guild.id)
        acts = cfg["protocols"]["levels"][str(nivel.value)]
        if incluir and accion.value not in acts:
            acts.append(accion.value)
        elif not incluir and accion.value in acts:
            acts.remove(accion.value)
        await self.bot.save_cfg(interaction.guild.id, cfg)
        await _respond(interaction, ui.ok(f"Nivel {nivel.value}: {', '.join(acts) or 'sin acciones'}"))

    @protocolo.command(name="automatico", description="Qué nivel se activa solo ante cada amenaza (0 = ninguno)")
    @app_commands.choices(amenaza=[app_commands.Choice(name=n, value=v) for n, v in
                                   (("Raid", "auto_raid"), ("Nuke", "auto_nuke"), ("Anomalía", "auto_anomaly"),
                                    ("Ataque coordinado", "auto_coord"))])
    async def p_auto(self, interaction: discord.Interaction, amenaza: app_commands.Choice[str],
                     nivel: app_commands.Range[int, 0, 3]) -> None:
        cfg = await self.bot.cfg(interaction.guild.id)
        cfg["protocols"][amenaza.value] = nivel
        await self.bot.save_cfg(interaction.guild.id, cfg)
        await _respond(interaction, ui.ok(f"{amenaza.name}: {f'nivel {nivel}' if nivel else 'sin protocolo automático'}"))

    @protocolo.command(name="equipo", description="Rol del equipo de seguridad que recibe las alertas")
    async def p_team(self, interaction: discord.Interaction, rol: discord.Role | None = None) -> None:
        cfg = await self.bot.cfg(interaction.guild.id)
        cfg["alerts"]["role_id"] = rol.id if rol else None
        await self.bot.save_cfg(interaction.guild.id, cfg)
        await _respond(interaction, ui.ok(f"Las alertas mencionarán a {rol.mention if rol else '@here'}."))

    # ------------------------------------------------------------ protegidos

    protegidos = app_commands.Group(name="protegidos", description="Canales y roles críticos",
                                    guild_only=True, default_permissions=discord.Permissions(administrator=True))

    async def _toggle(self, interaction: discord.Interaction, kind: str, obj) -> None:
        cfg = await self.bot.cfg(interaction.guild.id)
        lst = cfg["protected"][kind]
        if obj.id in lst:
            lst.remove(obj.id)
            msg = f"{obj.mention} ya no está protegido."
        else:
            lst.append(obj.id)
            msg = (f"{obj.mention} protegido: si alguien sin confianza lo borra o modifica, "
                   "se lo castiga al instante y se restaura.")
        await self.bot.save_cfg(interaction.guild.id, cfg)
        await _respond(interaction, ui.ok(msg))

    @protegidos.command(name="canal", description="Protege (o desprotege) un canal crítico")
    async def prot_ch(self, interaction: discord.Interaction, canal: discord.abc.GuildChannel) -> None:
        await self._toggle(interaction, "channels", canal)

    @protegidos.command(name="rol", description="Protege (o desprotege) un rol crítico")
    async def prot_role(self, interaction: discord.Interaction, rol: discord.Role) -> None:
        if rol >= interaction.guild.me.top_role:
            raise UserError("Ese rol está por encima del mío: no podría restaurarlo. Subí mi rol primero.")
        await self._toggle(interaction, "roles", rol)

    @protegidos.command(name="ver", description="Lista de canales y roles protegidos")
    async def prot_show(self, interaction: discord.Interaction) -> None:
        p = (await self.bot.cfg(interaction.guild.id))["protected"]
        await _respond(interaction, ui.embed("Recursos protegidos", "", ui.BLUE,
                                             Canales="\n".join(f"<#{c}>" for c in p["channels"]) or "Ninguno",
                                             Roles="\n".join(f"<@&{r}>" for r in p["roles"]) or "Ninguno"))


async def setup(bot: MachSecurity) -> None:
    await bot.add_cog(Dashboard(bot))
