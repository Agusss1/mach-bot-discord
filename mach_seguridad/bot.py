"""Cliente de MACH: estado compartido y acciones de protección."""

from __future__ import annotations

import logging
import time
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

from mach_seguridad import config as cfgmod
from mach_seguridad import db, ui
from mach_seguridad.detection import intel
from mach_seguridad.detection.captcha import CaptchaStore
from mach_seguridad.detection.nuke import NukeMonitor
from mach_seguridad.detection.raid import RaidMonitor
from mach_seguridad.detection.spam import SpamDetector
from mach_seguridad.detection.window import WindowCounter

log = logging.getLogger("mach.seguridad")
COGS = ["mach_seguridad.cogs.security", "mach_seguridad.cogs.moderation", "mach_seguridad.cogs.protection",
        "mach_seguridad.cogs.logs", "mach_seguridad.cogs.verification",
        "mach_seguridad.cogs.intel", "mach_seguridad.cogs.dashboard", "mach_seguridad.cogs.tickets", "mach_seguridad.cogs.demo", "mach_seguridad.cogs.stats",
        "mach_seguridad.cogs.help"]
DANGEROUS = ("administrator", "manage_guild", "manage_roles", "manage_channels", "manage_webhooks",
             "ban_members", "kick_members", "mention_everyone", "moderate_members")


DESCRIPTION = "Sistema avanzado de seguridad y protección para servidores de Discord."


class UserError(Exception):
    """Error esperable: se muestra al usuario."""


class MachSecurity(commands.Bot):
    def __init__(self, database: db.Database, dev_guild_id: int | None = None) -> None:
        intents = discord.Intents.default()
        intents.members = True  # privilegiado: ingresos (anti-raid) y roles
        intents.message_content = True  # privilegiado: anti-spam y enlaces
        intents.moderation = True  # baneos y eventos del registro de auditoría (anti-nuke)
        super().__init__(command_prefix=commands.when_mentioned, intents=intents, help_command=None,
                         allowed_mentions=discord.AllowedMentions.none())
        self.db = database
        self.dev_guild_id = dev_guild_id
        self.spam = SpamDetector()
        self.raids = RaidMonitor()
        self.nukes = NukeMonitor()
        self.captchas = CaptchaStore()
        self.strikes = WindowCounter()
        self.coordination = intel.Coordination()
        self.multichannel = intel.MultiChannel()
        self.joinwave = intel.JoinWave()
        self.baseline = intel.ActivityBaseline()
        self.webhook_rate = WindowCounter()
        self.deleted_cache: dict[int, discord.abc.Snowflake] = {}  # canales/roles protegidos recién borrados
        self._escalated: dict[tuple[int, int], int] = {}
        self._cfg: dict[int, dict] = {}
        self._trusted: dict[int, set[int]] = {}
        self.tree.on_error = self._on_app_error  # type: ignore[assignment]

    async def setup_hook(self) -> None:
        await self.db.create_all()
        for ext in COGS:
            await self.load_extension(ext)
        if self.dev_guild_id:
            g = discord.Object(self.dev_guild_id)
            self.tree.copy_global_to(guild=g)
            await self.tree.sync(guild=g)
        else:
            await self.tree.sync()

    async def on_ready(self) -> None:
        log.info("MACH conectado como %s en %d servidores", self.user, len(self.guilds))
        try:  # descripción pública del bot (perfil y "Acerca de mí")
            app = await self.application_info()
            if app.description != DESCRIPTION:
                await app.edit(description=DESCRIPTION)
                log.info("Descripción del bot actualizada")
        except (discord.HTTPException, AttributeError) as exc:
            log.warning("No pude actualizar la descripción: %s", exc)

    async def _on_app_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        err = getattr(error, "original", error)
        if isinstance(err, UserError):
            text = str(err)
        elif isinstance(err, discord.Forbidden):
            text = "Me faltan permisos o mi rol está por debajo del objetivo. Revisá `/seguridad auditoria`."
        elif isinstance(error, app_commands.MissingPermissions):
            text = "No tenés permisos para usar este comando."
        else:
            log.exception("Error en comando", exc_info=err)
            text = "Ocurrió un error inesperado."
        send = interaction.followup.send if interaction.response.is_done() else interaction.response.send_message
        await send(embed=ui.error(text), ephemeral=True)

    # ------------------------------------------------------------ configuración

    async def cfg(self, guild_id: int) -> dict:
        if guild_id not in self._cfg:
            async with self.db.session() as s:
                row = await db.get_settings(s, guild_id)
                self._cfg[guild_id] = cfgmod.merged(row.settings)
        return self._cfg[guild_id]

    async def save_cfg(self, guild_id: int, cfg: dict) -> None:
        async with self.db.session() as s:
            row = await db.get_settings(s, guild_id)
            row.settings = cfg
        self._cfg[guild_id] = cfgmod.merged(cfg)

    async def state(self, guild_id: int) -> dict:
        async with self.db.session() as s:
            return dict((await db.get_settings(s, guild_id)).state or {})

    async def save_state(self, guild_id: int, state: dict) -> None:
        async with self.db.session() as s:
            (await db.get_settings(s, guild_id)).state = state

    async def is_trusted(self, guild: discord.Guild, user_id: int) -> bool:
        if user_id in (guild.owner_id, self.user.id):
            return True
        if guild.id not in self._trusted:
            async with self.db.session() as s:
                self._trusted[guild.id] = await db.trusted_ids(s, guild.id)
        return user_id in self._trusted[guild.id]

    def invalidate_trusted(self, guild_id: int) -> None:
        self._trusted.pop(guild_id, None)

    # ------------------------------------------------------------ registro

    async def log_event(self, guild: discord.Guild, embed: discord.Embed, alert: bool = False, *,
                        kind: str | None = None, user_id: int | None = None, points: int = 0) -> None:
        """Escribe en el canal de registros. Con `kind`, además queda en el registro de eventos (y suma riesgo)."""
        if kind:
            await self.record(guild, kind, user_id, points, f"{embed.title or ''} · {embed.description or ''}"[:900])
        cfg = await self.cfg(guild.id)
        cid = cfg.get("log_channel_id")
        channel = guild.get_channel(cid) if cid else None
        if channel is None:
            return
        try:
            content = None
            if alert:
                rid = cfg["alerts"].get("role_id")
                content = f"<@&{rid}>" if rid and guild.get_role(rid) else "@here"
            await channel.send(content=content, embed=embed,
                               allowed_mentions=discord.AllowedMentions(everyone=alert, roles=alert))
        except discord.HTTPException:
            log.warning("No pude escribir en el canal de registros de %s", guild.id)

    # ------------------------------------------------------------ riesgo

    async def record(self, guild: discord.Guild, kind: str, user_id: int | None = None, points: int = 0,
                     detail: str | None = None) -> None:
        async with self.db.session() as s:
            await db.add_event(s, guild.id, kind, user_id, points, detail)
        if points > 0 and user_id:
            await self._check_risk(guild, user_id)

    async def risk(self, guild_id: int, user_id: int) -> tuple[int, list[db.Event]]:
        async with self.db.session() as s:
            evs = await db.risk_events(s, guild_id, user_id)
        now = discord.utils.utcnow()
        score = intel.risk_score([(e.points, (now - e.created_at).total_seconds() / 3600) for e in evs])
        return score, evs

    async def _check_risk(self, guild: discord.Guild, user_id: int) -> None:
        cfg = await self.cfg(guild.id)
        ic = cfg["intel"]
        if not ic["enabled"]:
            return
        score, evs = await self.risk(guild.id, user_id)
        key = (guild.id, user_id)
        level = 2 if score >= ic["critical_threshold"] else 1 if score >= ic["high_threshold"] else 0
        if level <= self._escalated.get(key, 0):
            if level == 0:
                self._escalated.pop(key, None)
            return
        self._escalated[key] = level
        member = guild.get_member(user_id)
        if member is None or await self.is_trusted(guild, user_id) or not self.can_act_on(guild, member):
            return
        reasons = ", ".join(dict.fromkeys(e.kind for e in evs[:8]))
        if level == 2:
            result = await self.punish(guild, user_id, "quarantine", f"riesgo crítico ({score}/100)")
            title, color = "🟥 RIESGO CRÍTICO", ui.RED
        else:
            removed = await self.revoke_dangerous(member, f"riesgo alto ({score}/100)")
            result = f"Permisos peligrosos revocados: {removed}" if removed else "En observación (sin permisos peligrosos)"
            title, color = "🟧 Riesgo alto", ui.ORANGE
        await self.case(guild, "riesgo", user_id=user_id, automatic=True, reason=f"Riesgo {score}/100: {reasons}",
                        details={"score": score, "result": result})
        await self.log_event(guild, ui.embed(title, f"{member.mention} acumuló **{score}/100** de riesgo.", color,
                                             Usuario=ui.user_line(member), Motivos=reasons, Acción=result),
                             alert=level == 2)

    async def revoke_dangerous(self, member: discord.Member, reason: str) -> str:
        bad = [r for r in member.roles[1:] if not r.managed and r < member.guild.me.top_role
               and any(getattr(r.permissions, p) for p in DANGEROUS)]
        if not bad:
            return ""
        try:
            await member.remove_roles(*bad, reason=f"MACH: {reason}")
        except discord.HTTPException:
            return ""
        return ", ".join(r.name for r in bad)

    # ------------------------------------------------------------ protocolos de emergencia

    async def activate_protocol(self, guild: discord.Guild, level: int, reason: str, by: str = "automático") -> list[str]:
        cfg = await self.cfg(guild.id)
        pc = cfg["protocols"]
        if level <= pc["active"]:
            return []
        actions = pc["levels"].get(str(level), [])
        done: list[str] = []
        if "modo_lento" in actions:
            n = await self.slowmode(guild, 30)
            done.append(f"Modo lento en {n} canales")
        if "endurecer" in actions:
            done += await self.harden_guild(guild, reason)
        if "bloqueo" in actions:
            done.append(f"Bloqueo en {await self.lockdown(guild, None, reason)} canales")
        if "aislar_nuevos" in actions:
            done.append("Todo el que entre será aislado")
        pc["active"] = level
        await self.save_cfg(guild.id, cfg)
        await self.case(guild, "protocolo", automatic=by == "automático", reason=f"Nivel {level}: {reason}",
                        details={"actions": done})
        await self.log_event(guild, ui.embed(f"🚨 PROTOCOLO DE EMERGENCIA · NIVEL {level}",
                                             f"Motivo: {reason}\nActivado por: {by}\n" + "\n".join(f"• {d}" for d in done) +
                                             "\nSe desactiva con `/protocolo desactivar`.", ui.RED),
                             alert="alerta" in actions, kind="protocolo")
        return done

    async def deactivate_protocol(self, guild: discord.Guild, by: str) -> bool:
        cfg = await self.cfg(guild.id)
        if not cfg["protocols"]["active"]:
            return False
        await self.slowmode(guild, None)
        await self.unlock(guild)
        if "hardened_at" in await self.state(guild.id):
            await self.soften_guild(guild)
        cfg["protocols"]["active"] = 0
        await self.save_cfg(guild.id, cfg)
        await self.log_event(guild, ui.embed("Protocolo desactivado", f"Por {by}. Se restauró todo.", ui.GREEN),
                             kind="protocolo")
        return True

    async def slowmode(self, guild: discord.Guild, seconds: int | None) -> int:
        """Pone modo lento guardando el valor previo; con None lo restaura."""
        state = await self.state(guild.id)
        prev: dict = state.setdefault("slowmode", {})
        n = 0
        if seconds is None:
            for cid, old in list(prev.items()):
                ch = guild.get_channel(int(cid))
                if isinstance(ch, discord.TextChannel):
                    try:
                        await ch.edit(slowmode_delay=old, reason="MACH: fin del protocolo")
                        n += 1
                    except discord.HTTPException:
                        pass
            prev.clear()
        else:
            for ch in guild.text_channels:
                if str(ch.id) in prev or ch.slowmode_delay >= seconds:
                    continue
                old = ch.slowmode_delay
                try:
                    await ch.edit(slowmode_delay=seconds, reason="MACH: protocolo de emergencia")
                    prev[str(ch.id)] = old
                    n += 1
                except discord.HTTPException:
                    pass
        await self.save_state(guild.id, state)
        return n

    async def case(self, guild: discord.Guild, action: str, **kw) -> db.Case:
        async with self.db.session() as s:
            return await db.add_case(s, guild.id, action, **kw)

    # ------------------------------------------------------------ acciones

    def can_act_on(self, guild: discord.Guild, member: discord.Member) -> bool:
        return member.id != guild.owner_id and member.top_role < guild.me.top_role

    async def quarantine(self, member: discord.Member, reason: str) -> list[int] | None:
        """Quita los roles (salvo gestionados) y aplica el rol de cuarentena. Devuelve roles previos."""
        guild = member.guild
        qid = (await self.cfg(guild.id)).get("quarantine_role_id")
        qrole = guild.get_role(qid) if qid else None
        if not self.can_act_on(guild, member):
            return None
        previous = [r.id for r in member.roles[1:] if not r.managed]
        keep = [r for r in member.roles[1:] if r.managed]
        try:
            await member.edit(roles=keep + ([qrole] if qrole else []), reason=f"MACH: {reason}")
            if not qrole:
                await member.timeout(timedelta(days=7), reason=f"MACH: {reason}")
        except discord.HTTPException:
            return None
        return previous

    async def punish(self, guild: discord.Guild, user_id: int, mode: str, reason: str) -> str:
        """Castiga a un ejecutor peligroso. Devuelve una descripción de lo hecho."""
        member = guild.get_member(user_id)
        if member is None:
            try:
                member = await guild.fetch_member(user_id)
            except discord.HTTPException:
                member = None
        if member is not None and not self.can_act_on(guild, member):
            return "⚠️ No pude actuar: su rol está por encima del mío o es el dueño."
        try:
            if member is not None and member.bot and mode == "quarantine":
                mode = "kick"  # un bot malicioso se expulsa
            if mode == "ban":
                await guild.ban(discord.Object(user_id), reason=f"MACH: {reason}", delete_message_seconds=0)
                return "Baneado"
            if mode == "kick" and member is not None:
                await member.kick(reason=f"MACH: {reason}")
                return "Expulsado"
            if member is not None:
                previous = await self.quarantine(member, reason)
                if previous is not None:
                    await self.case(guild, "quarantine", user_id=user_id, automatic=True, reason=reason,
                                    details={"previous_roles": previous})
                    return "Puesto en cuarentena (roles retirados)"
        except discord.HTTPException as exc:
            return f"⚠️ Falló el castigo: {exc.text if hasattr(exc, 'text') else exc}"
        return "⚠️ No se pudo castigar"

    async def strike_timeout(self, member: discord.Member, minutes: int, reason: str) -> bool:
        if member.guild_permissions.administrator or not self.can_act_on(member.guild, member):
            return False
        try:
            await member.timeout(timedelta(minutes=minutes), reason=f"MACH: {reason}")
            return True
        except discord.HTTPException:
            return False

    async def lockdown(self, guild: discord.Guild, channels: list[discord.abc.GuildChannel] | None,
                       reason: str) -> int:
        """Impide escribir a @everyone. Guarda el permiso previo para restaurarlo exactamente."""
        state = await self.state(guild.id)
        locked = state.setdefault("locked", {})
        n = 0
        targets = channels or [c for c in guild.channels if isinstance(c, (discord.TextChannel, discord.ForumChannel, discord.VoiceChannel))]
        for ch in targets:
            if str(ch.id) in locked:
                continue
            ow = ch.overwrites_for(guild.default_role)
            locked[str(ch.id)] = [ow.send_messages, ow.send_messages_in_threads, ow.create_public_threads, ow.connect]
            ow.update(send_messages=False, send_messages_in_threads=False, create_public_threads=False)
            if isinstance(ch, discord.VoiceChannel):
                ow.update(connect=False)
            try:
                await ch.set_permissions(guild.default_role, overwrite=ow, reason=f"MACH bloqueo: {reason}")
                n += 1
            except discord.HTTPException:
                locked.pop(str(ch.id), None)
        await self.save_state(guild.id, state)
        return n

    async def unlock(self, guild: discord.Guild, channels: list[discord.abc.GuildChannel] | None = None) -> int:
        state = await self.state(guild.id)
        locked = state.get("locked", {})
        ids = [str(c.id) for c in channels] if channels else list(locked)
        n = 0
        for cid in ids:
            prev = locked.pop(cid, None)
            ch = guild.get_channel(int(cid))
            if prev is None or ch is None:
                continue
            ow = ch.overwrites_for(guild.default_role)
            ow.update(send_messages=prev[0], send_messages_in_threads=prev[1], create_public_threads=prev[2],
                      connect=prev[3] if len(prev) > 3 else ow.connect)
            try:
                await ch.set_permissions(guild.default_role, overwrite=None if ow.is_empty() else ow,
                                         reason="MACH: fin del bloqueo")
                n += 1
            except discord.HTTPException:
                pass
        state["locked"] = locked
        await self.save_state(guild.id, state)
        return n

    async def harden_guild(self, guild: discord.Guild, reason: str) -> list[str]:
        """Modo pánico: pausa invitaciones y sube la verificación (guardando lo previo)."""
        done = []
        state = await self.state(guild.id)
        if "prev_verification" not in state:
            state["prev_verification"] = guild.verification_level.value
        try:
            await guild.edit(verification_level=discord.VerificationLevel.highest, invites_disabled=True,
                             reason=f"MACH: {reason}")
            done += ["Verificación al máximo", "Invitaciones pausadas"]
        except discord.HTTPException:
            done.append("⚠️ No pude cambiar la configuración del servidor (falta Gestionar servidor)")
        state["hardened_at"] = time.time()
        await self.save_state(guild.id, state)
        return done

    async def soften_guild(self, guild: discord.Guild) -> None:
        state = await self.state(guild.id)
        prev = state.pop("prev_verification", None)
        try:
            await guild.edit(verification_level=discord.VerificationLevel(prev if prev is not None else 2),
                             invites_disabled=False, reason="MACH: fin del modo protegido")
        except discord.HTTPException:
            pass
        state.pop("hardened_at", None)
        await self.save_state(guild.id, state)
