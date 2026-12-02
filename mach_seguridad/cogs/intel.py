"""Inteligencia: anti-bot, anti-webhook, actividad coordinada, análisis de comportamiento y anomalías."""

from __future__ import annotations

import logging
import re
import time
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

from mach_seguridad import ui
from mach_seguridad.bot import MachSecurity
from mach_seguridad.detection import intel
from mach_seguridad.detection.links import domain_of, find_urls, phishing_reason

log = logging.getLogger("mach_seguridad.intel")
LINK = re.compile(r"https?://|discord(?:\.gg|app\.com/invite|\.com/invite)/", re.I)


class Intel(commands.Cog):
    def __init__(self, bot: MachSecurity) -> None:
        self.bot = bot
        self._anomaly_alerted: dict[int, float] = {}

    # ================================================================ mensajes

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        g = message.guild
        if g is None:
            return
        if message.webhook_id:
            await self._webhook_message(message)
            return
        if message.author.bot or not isinstance(message.author, discord.Member):
            return
        cfg = await self.bot.cfg(g.id)
        ic = cfg["intel"]
        if not ic["enabled"]:
            return
        now = time.monotonic()
        member = message.author
        # anomalías: picos de actividad del servidor
        spike = self.bot.baseline.add(g.id, now, ic["anomaly_factor"], ic["anomaly_min"])
        if spike and now - self._anomaly_alerted.get(g.id, -1e9) > 600:
            self._anomaly_alerted[g.id] = now
            n, avg = spike
            await self.bot.log_event(g, ui.embed(
                "📈 Actividad anormal", f"**{n} mensajes en un minuto** (lo normal es ~{avg:.0f}).\n"
                "Puede ser una incursión o spam coordinado.", ui.ORANGE), kind="anomalia")
            if cfg["protocols"]["auto_anomaly"]:
                await self.bot.activate_protocol(g, cfg["protocols"]["auto_anomaly"], "actividad anormal")
        if member.guild_permissions.manage_messages or await self.bot.is_trusted(g, member.id):
            return
        if message.channel.id in cfg["automod"]["ignored_channels"]:
            return
        # actividad coordinada: mismo mensaje desde varias cuentas
        key = intel.normalize_text(message.content or "") or "".join(a.filename for a in message.attachments)
        hits = self.bot.coordination.add(g.id, key[:200], member.id, (message.channel.id, message.id), now,
                                         ic["coord_window_s"], ic["coord_users"])
        if hits:
            await self._coordinated(g, cfg, hits, message.content)
            return
        # comportamiento: escribir en muchos canales en segundos
        chans = self.bot.multichannel.add(g.id, member.id, message.channel.id, now)
        if chans == ic["multichannel"]:
            await self.bot.strike_timeout(member, 10, "mensajes en muchos canales a la vez")
            await self.bot.log_event(g, ui.embed("Comportamiento sospechoso", f"{member.mention} escribió en "
                                                 f"{chans} canales en 10 s. Aislado 10 min.", ui.ORANGE,
                                                 Usuario=ui.user_line(member)),
                                     kind="multicanal", user_id=member.id, points=intel.POINTS["multicanal"])
        # comportamiento: cuenta recién llegada que publica enlaces
        if member.joined_at and LINK.search(message.content or "") and \
                discord.utils.utcnow() - member.joined_at < timedelta(minutes=ic["new_member_link_minutes"]):
            await self.bot.record(g, "link_nuevo", member.id, intel.POINTS["link_nuevo"],
                                  f"Enlace a minutos de entrar: {', '.join(domain_of(u) for u in find_urls(message.content))[:200]}")

    async def _coordinated(self, g: discord.Guild, cfg: dict, hits, content: str) -> None:
        users = {u for u, _ in hits}
        for _, (ch_id, msg_id) in hits:
            ch = g.get_channel(ch_id) or g.get_thread(ch_id)
            if ch:
                try:
                    await ch.get_partial_message(msg_id).delete()
                except discord.HTTPException:
                    pass
        acted = []
        for uid in users:
            m = g.get_member(uid)
            if m and await self.bot.strike_timeout(m, 30, "actividad coordinada"):
                acted.append(m.mention)
            await self.bot.record(g, "coordinado", uid, intel.POINTS["coordinado"], f"Mensaje coordinado: {content[:200]}")
        if len(hits) > 1:  # primera detección: alerta completa
            await self.bot.log_event(g, ui.embed(
                "🕸️ ACTIVIDAD COORDINADA", f"**{len(users)} cuentas** enviaron el mismo mensaje en "
                f"{cfg['intel']['coord_window_s']} s.", ui.RED, Cuentas=", ".join(f"<@{u}>" for u in users)[:1000],
                Acción=f"Mensajes borrados · aislados 30 min: {len(acted)}", Contenido=content[:300] or None),
                alert=True, kind="coordinacion")
            auto = cfg["protocols"]["auto_coord"]
            if auto:
                await self.bot.activate_protocol(g, auto, "actividad coordinada")

    # ================================================================ anti-webhook

    async def _webhook_message(self, message: discord.Message) -> None:
        g = message.guild
        cfg = await self.bot.cfg(g.id)
        wc = cfg["antiwebhook"]
        if not wc["enabled"]:
            return
        n = self.bot.webhook_rate.hit((g.id, message.webhook_id), wc["window_s"], message.id)
        content = message.content or ""
        bad = None
        if len(n) > wc["max_messages"]:
            bad = f"{len(n)} mensajes en {wc['window_s']} s"
        elif "@everyone" in content or "@here" in content:
            bad = "mención masiva desde un webhook"
        elif any(phishing_reason(u, content, set(cfg["automod"]["blocked_domains"])) for u in find_urls(content)):
            bad = "enlace malicioso desde un webhook"
        if not bad:
            return
        creator = None
        try:
            hook = await self.bot.fetch_webhook(message.webhook_id)
            creator = hook.user
            await hook.delete(reason=f"MACH anti-webhook: {bad}")
            result = "Webhook eliminado"
        except discord.HTTPException:
            result = "⚠️ No pude eliminar el webhook"
        try:
            await message.delete()
        except discord.HTTPException:
            pass
        self.bot.webhook_rate.reset((g.id, message.webhook_id))
        await self.bot.case(g, "antiwebhook", user_id=creator.id if creator else None, automatic=True, reason=bad)
        await self.bot.log_event(g, ui.embed("🚨 ANTI-WEBHOOK", f"Webhook **{message.author.name}** en "
                                             f"{message.channel.mention}: {bad}.", ui.RED, Acción=result,
                                             Creador=ui.user_line(creator) if creator else None),
                                 alert=True, kind="webhook_abuso", user_id=creator.id if creator else None,
                                 points=intel.POINTS["webhook_abuso"] if creator else 0)

    @commands.Cog.listener()
    async def on_webhooks_update(self, channel: discord.abc.GuildChannel) -> None:
        await self.bot.record(channel.guild, "webhook_cambio", None, 0, f"Webhooks modificados en #{channel.name}")

    # ================================================================ anti-bot y oleadas

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        g = member.guild
        cfg = await self.bot.cfg(g.id)
        if member.bot:
            if cfg["antibot"]["enabled"] and cfg["antibot"]["unverified_bots_alert"] and not member.public_flags.verified_bot:
                await self.bot.log_event(g, ui.embed("Bot no verificado", f"Entró {member.mention}, un bot sin "
                                                     "verificar por Discord. Revisá quién lo agregó.", ui.ORANGE),
                                         kind="bot_no_verificado", user_id=member.id)
            return
        if cfg["protocols"]["active"] and "aislar_nuevos" in cfg["protocols"]["levels"].get(str(cfg["protocols"]["active"]), []):
            if await self.bot.strike_timeout(member, 60, "protocolo de emergencia activo"):
                await self.bot.record(g, "protocolo_ingreso", member.id, 0, "Aislado al entrar (protocolo)")
            return
        ab = cfg["antibot"]
        if ab["enabled"]:
            rep = intel.account_risk(member.created_at, has_avatar=member.avatar is not None, name=member.name,
                                     global_name=member.global_name, has_badges=bool(member.public_flags.value))
            if rep.score >= ab["threshold"]:
                await self._suspicious(member, rep, ab["action"])
        ic = cfg["intel"]
        if ic["enabled"]:
            wave = self.bot.joinwave.add(g.id, member.id, member.name, time.monotonic())
            if len(wave) >= ic["wave_size"]:
                await self._wave(g, wave, member.name)

    async def _suspicious(self, member: discord.Member, rep: intel.AccountReport, action: str) -> None:
        g = member.guild
        done = "Solo registrado"
        try:
            if action == "kick":
                await member.kick(reason=f"MACH anti-bot: cuenta sospechosa ({rep.score}/100)")
                done = "Expulsado"
            elif action == "timeout":
                await member.timeout(timedelta(hours=6), reason="MACH anti-bot: cuenta sospechosa")
                done = "Aislado 6 h"
            elif action == "quarantine":
                done = "En cuarentena" if await self.bot.quarantine(member, "anti-bot: cuenta sospechosa") is not None \
                    else "⚠️ No pude ponerlo en cuarentena"
        except discord.HTTPException:
            done = "⚠️ Falló la acción"
        if action != "none":
            await self.bot.case(g, "antibot", user_id=member.id, automatic=True,
                                reason=f"Cuenta sospechosa {rep.score}/100: {', '.join(rep.factors)}")
        await self.bot.log_event(g, ui.embed("🤖 Anti-bot · cuenta sospechosa", f"{member.mention} · puntaje "
                                             f"**{rep.score}/100**", ui.ORANGE, Usuario=ui.user_line(member),
                                             Señales="\n".join(rep.factors) or None, Acción=done),
                                 kind="cuenta_sospechosa", user_id=member.id, points=rep.score // 3)

    async def _wave(self, g: discord.Guild, ids: list[int], name: str) -> None:
        acted = 0
        for uid in ids:
            m = g.get_member(uid)
            if m and await self.bot.strike_timeout(m, 60, "oleada de cuentas con nombres en serie"):
                acted += 1
            await self.bot.record(g, "ingreso_coordinado", uid, intel.POINTS["ingreso_coordinado"],
                                  f"Oleada de nombres '{intel.name_skeleton(name)}'")
        if len(ids) == (await self.bot.cfg(g.id))["intel"]["wave_size"]:
            await self.bot.log_event(g, ui.embed("🕸️ Oleada coordinada de cuentas",
                                                 f"Entraron {len(ids)} cuentas con nombres en serie "
                                                 f"(`{intel.name_skeleton(name)}…`). Aisladas: {acted}.", ui.RED),
                                     alert=True, kind="oleada")

    # ================================================================ auditoría de administradores

    @commands.Cog.listener()
    async def on_app_command_completion(self, interaction: discord.Interaction, command: app_commands.Command) -> None:
        if interaction.guild is None or command.qualified_name in ("ayuda", "help", "panel"):
            return
        opts = " ".join(f"{o['name']}:{o.get('value', '')}" for o in
                        _flat_options((interaction.data or {}).get("options", [])))
        await self.bot.record(interaction.guild, "admin", interaction.user.id, 0,
                              f"/{command.qualified_name} {opts}".strip())


def _flat_options(opts: list[dict]) -> list[dict]:
    out = []
    for o in opts:
        if "options" in o:
            out += _flat_options(o["options"])
        else:
            out.append(o)
    return out


async def setup(bot: MachSecurity) -> None:
    await bot.add_cog(Intel(bot))
