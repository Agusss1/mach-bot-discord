"""Protección automática: anti-spam, anti-raid y anti-nuke."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from datetime import timedelta

import discord
from discord.ext import commands

from mach_seguridad import ui
from mach_seguridad.bot import MachSecurity
from mach_seguridad.detection.intel import POINTS
from mach_seguridad.detection.nuke import ACTION_LABELS
from mach_seguridad.detection.spam import MessageInfo

log = logging.getLogger("mach_seguridad.protection")
A = discord.AuditLogAction
NUKE_ACTIONS = {
    A.channel_delete: "channel_delete", A.channel_create: "channel_create", A.role_delete: "role_delete",
    A.role_create: "role_create", A.ban: "ban", A.kick: "kick", A.member_prune: "prune",
    A.webhook_create: "webhook_create", A.bot_add: "bot_add", A.guild_update: "guild_update",
    A.emoji_delete: "emoji_delete",
}
DANGEROUS = ("administrator", "manage_guild", "manage_roles", "manage_channels", "manage_webhooks",
             "ban_members", "kick_members", "mention_everyone")
RULE_ES = {"flood": "Flood", "duplicate": "Mensajes repetidos", "mentions": "Menciones masivas",
           "invite": "Invitación", "phishing": "Enlace de phishing", "caps": "Mayúsculas", "everyone": "@everyone"}


def _dangerous(perms: discord.Permissions | None) -> set[str]:
    return {p for p in DANGEROUS if perms is not None and getattr(perms, p, False)}


class Protection(commands.Cog):
    def __init__(self, bot: MachSecurity) -> None:
        self.bot = bot
        self._raid_tasks: dict[int, asyncio.Task] = {}
        self._locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)

    # ================================================================ anti-spam

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot or not isinstance(message.author, discord.Member):
            return
        cfg = await self.bot.cfg(message.guild.id)
        am = cfg["automod"]
        member = message.author
        if not am["enabled"] or member.guild_permissions.manage_messages:
            return
        if message.channel.id in am["ignored_channels"] or any(r.id in am["ignored_roles"] for r in member.roles):
            return
        content = message.content or ""
        info = MessageInfo(
            message.guild.id, message.channel.id, member.id, message.id, content,
            mentions=len({u.id for u in message.mentions if u.id != member.id}) + len(message.role_mentions),
            mentions_everyone=am.get("block_everyone", True) and ("@everyone" in content or "@here" in content)
            and not member.guild_permissions.mention_everyone,
        )
        violations = self.bot.spam.check(info, am, set(am["blocked_domains"]))
        if violations:
            await self._handle_spam(message, member, violations, am)

    async def _handle_spam(self, message: discord.Message, member: discord.Member, violations, am: dict) -> None:
        g = message.guild
        by_channel: dict[int, set[int]] = defaultdict(set)
        for v in violations:
            for ch, mid in v.message_ids:
                by_channel[ch].add(mid)
        for ch_id, ids in by_channel.items():
            ch = g.get_channel(ch_id) or g.get_thread(ch_id)
            if ch is None:
                continue
            try:
                if len(ids) == 1:
                    await ch.get_partial_message(next(iter(ids))).delete()
                else:
                    await ch.delete_messages([discord.Object(i) for i in ids], reason="MACH: anti-spam")
            except discord.HTTPException:
                pass
        severe = any(v.severe for v in violations)
        phishing = any(v.rule == "phishing" for v in violations)
        strikes = self.bot.strikes.hit((g.id, member.id), 600)
        rules = ", ".join(dict.fromkeys(RULE_ES[v.rule] for v in violations))
        detail = "; ".join(v.detail for v in violations)
        action = "Mensaje eliminado"
        if severe or len(strikes) >= 2:
            minutes = max(am["timeout_minutes"], 1440) if phishing else am["timeout_minutes"] * min(len(strikes), 6)
            if await self.bot.strike_timeout(member, minutes, rules):
                action = f"Aislado {minutes} min"
                await self.bot.case(g, "automod", user_id=member.id, automatic=True, reason=f"{rules}: {detail}",
                                    duration_s=minutes * 60)
        else:
            try:
                await message.channel.send(f"⚠️ {member.mention}, tu mensaje fue eliminado: **{rules}**.",
                                           delete_after=6, allowed_mentions=discord.AllowedMentions(users=True))
            except discord.HTTPException:
                pass
        await self.bot.log_event(g, ui.embed(
            f"Anti-spam · {rules}", detail, ui.RED if severe else ui.ORANGE, Usuario=ui.user_line(member),
            Canal=message.channel.mention, Acción=action,
            Contenido=(message.content[:300] + "…") if len(message.content) > 300 else message.content or None),
            alert=phishing, kind="phishing" if phishing else "spam", user_id=member.id,
            points=POINTS["phishing"] if phishing else POINTS["spam_grave"] if severe else POINTS["spam"])

    # ================================================================ anti-raid

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        g = member.guild
        cfg = (await self.bot.cfg(g.id))["antiraid"]
        if not cfg["enabled"] or member.bot:
            return
        now = time.monotonic()
        verdict = self.bot.raids.on_join(g.id, member.id, member.created_at, cfg, now)
        if verdict.raid_detected:
            await self._start_raid(g, cfg, verdict.joins_in_window, now)
        reason = None
        action = "none"
        if self.bot.raids.is_active(g.id, now):
            action, reason = cfg["raid_action"], "ingreso durante una incursión (raid)"
        elif verdict.new_account and cfg["new_account_action"] != "none":
            action = cfg["new_account_action"]
            reason = f"cuenta creada hace {verdict.account_age_days:.1f} días"
        if action == "none" or reason is None:
            return
        try:
            if action == "kick":
                try:
                    await member.send(embed=ui.embed(f"No pudiste entrar a {g.name}",
                                                     f"Motivo: {reason}. Intentá de nuevo más tarde.", ui.ORANGE))
                except discord.HTTPException:
                    pass
                await member.kick(reason=f"MACH anti-raid: {reason}")
            else:
                await member.timeout(timedelta(hours=1), reason=f"MACH anti-raid: {reason}")
        except discord.HTTPException:
            return
        await self.bot.case(g, "antiraid", user_id=member.id, automatic=True, reason=reason, details={"action": action})
        await self.bot.log_event(g, ui.embed("Anti-raid", reason, ui.ORANGE, Usuario=ui.user_line(member),
                                             Acción="Expulsado" if action == "kick" else "Aislado 1 h"),
                                 kind="raid_ingreso", user_id=member.id, points=POINTS["raid_ingreso"])

    async def _start_raid(self, g: discord.Guild, cfg: dict, joins: int, now: float) -> None:
        minutes = cfg["lockdown_minutes"]
        self.bot.raids.activate(g.id, now, minutes * 60)
        done = await self.bot.harden_guild(g, "incursión detectada") if cfg["auto_lockdown"] else []
        await self.bot.case(g, "antiraid", automatic=True, reason=f"Incursión: {joins} ingresos en {cfg['window_s']} s",
                            details={"joins": joins, "measures": done})
        await self.bot.log_event(g, ui.embed(
            "🚨 INCURSIÓN (RAID) DETECTADA",
            f"**{joins} ingresos en {cfg['window_s']} s.**\n" + "\n".join(f"• {d}" for d in done) +
            f"\n• Quien entre ahora: **{cfg['raid_action']}**\nSe levanta sola en {minutes} min "
            f"(o con `/panico activar:False`).", ui.RED), alert=True, kind="raid")
        auto = (await self.bot.cfg(g.id))["protocols"]["auto_raid"]
        if auto:
            await self.bot.activate_protocol(g, auto, "incursión (raid) detectada")
        old = self._raid_tasks.pop(g.id, None)
        if old:
            old.cancel()
        self._raid_tasks[g.id] = asyncio.create_task(self._end_raid_later(g, minutes))

    async def _end_raid_later(self, g: discord.Guild, minutes: int) -> None:
        await asyncio.sleep(minutes * 60)
        self.bot.raids.end(g.id)
        if (await self.bot.cfg(g.id))["antiraid"]["auto_lockdown"]:
            await self.bot.soften_guild(g)
        await self.bot.log_event(g, ui.embed("Incursión finalizada", "Se restauró la configuración previa.", ui.GREEN))

    # ================================================================ anti-nuke

    @commands.Cog.listener()
    async def on_audit_log_entry_create(self, entry: discord.AuditLogEntry) -> None:
        g = entry.guild
        cfg = (await self.bot.cfg(g.id))["antinuke"]
        executor_id = entry.user_id
        if not cfg["enabled"] or executor_id is None or await self.bot.is_trusted(g, executor_id):
            return
        if await self._protected_check(g, entry, executor_id):
            return
        action = NUKE_ACTIONS.get(entry.action)
        reverted = []
        if entry.action == A.role_update:
            added = _dangerous(getattr(entry.after, "permissions", None)) - _dangerous(getattr(entry.before, "permissions", None))
            if not added:
                return
            action = "dangerous_perm"
            role = g.get_role(entry.target.id) if entry.target else None
            if role and role < g.me.top_role:
                try:
                    await role.edit(permissions=entry.before.permissions, reason="MACH: permiso peligroso revertido")
                    reverted.append(f"Permisos de {role.mention} revertidos ({', '.join(sorted(added))})")
                except discord.HTTPException:
                    pass
        elif entry.action == A.member_role_update:
            roles = [g.get_role(r.id) for r in (getattr(entry.after, "roles", None) or [])]
            bad = [r for r in roles if r and _dangerous(r.permissions)]
            if not bad:
                return
            action = "dangerous_perm"
            target = g.get_member(entry.target.id) if entry.target else None
            removable = [r for r in bad if r < g.me.top_role]
            if target and removable and target.id != g.owner_id:
                try:
                    await target.remove_roles(*removable, reason="MACH: rol peligroso otorgado sin autorización")
                    reverted.append(f"Roles retirados a {target.mention}: {', '.join(r.mention for r in removable)}")
                except discord.HTTPException:
                    pass
        if action == "webhook_create" and (await self.bot.cfg(g.id))["antiwebhook"]["only_trusted_create"]:
            reverted += await self._delete_webhooks_by(g, executor_id)
        if action is None:
            return
        if action == "bot_add" and entry.target is not None:
            bot_member = g.get_member(entry.target.id)
            if bot_member and bot_member.id != self.bot.user.id:
                try:
                    await bot_member.kick(reason="MACH: bot agregado por un usuario sin confianza")
                    reverted.append(f"Bot {bot_member.mention} expulsado")
                except discord.HTTPException:
                    pass
        verdict = self.bot.nukes.record(g.id, executor_id, action, cfg)
        if not verdict.triggered and not reverted:
            return
        async with self._locks[g.id]:
            result = "—"
            if verdict.triggered:
                result = await self.bot.punish(g, executor_id, cfg["punishment"],
                                               f"anti-nuke: {ACTION_LABELS.get(action, action)}")
                if action == "webhook_create":
                    reverted += await self._delete_webhooks_by(g, executor_id)
            await self.bot.case(g, "antinuke", user_id=executor_id, automatic=True,
                                reason=f"{ACTION_LABELS.get(action, action)} ({verdict.count}/{verdict.limit} en {cfg['window_s']} s)",
                                details={"action": action, "result": result, "reverted": reverted})
            await self.bot.log_event(g, ui.embed(
                "🚨 ANTI-NUKE", f"<@{executor_id}> superó el límite de **{ACTION_LABELS.get(action, action)}**.",
                ui.RED, Ejecutor=f"<@{executor_id}> (`{executor_id}`)", Conteo=f"{verdict.count}/{verdict.limit}",
                Castigo=result, Revertido="\n".join(reverted) or None), alert=verdict.triggered,
                kind="nuke" if verdict.triggered else "permiso_peligroso", user_id=executor_id,
                points=POINTS["nuke"] if verdict.triggered else POINTS["permiso_peligroso"])
        if verdict.triggered:
            auto = (await self.bot.cfg(g.id))["protocols"]["auto_nuke"]
            if auto:
                await self.bot.activate_protocol(g, auto, f"intento de nuke ({ACTION_LABELS.get(action, action)})")

    # ================================================================ canales y roles protegidos

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        if channel.id in (await self.bot.cfg(channel.guild.id))["protected"]["channels"]:
            self.bot.deleted_cache[channel.id] = channel

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role) -> None:
        if role.id in (await self.bot.cfg(role.guild.id))["protected"]["roles"]:
            self.bot.deleted_cache[role.id] = role

    async def _protected_check(self, g: discord.Guild, entry: discord.AuditLogEntry, executor_id: int) -> bool:
        """Tocar un canal o rol protegido = castigo inmediato y restauración."""
        pc = (await self.bot.cfg(g.id))["protected"]
        tid = getattr(entry.target, "id", None)
        what = None
        restored = "—"
        if entry.action in (A.channel_delete, A.channel_update, A.overwrite_update, A.overwrite_delete,
                            A.overwrite_create) and tid in pc["channels"]:
            what = f"canal protegido <#{tid}>"
            if entry.action == A.channel_delete:
                restored = await self._restore(g, tid)
            elif entry.action == A.channel_update and getattr(entry.before, "name", None):
                ch = g.get_channel(tid)
                try:
                    await ch.edit(name=entry.before.name, reason="MACH: canal protegido")
                    restored = "Nombre restaurado"
                except (discord.HTTPException, AttributeError):
                    pass
        elif entry.action in (A.role_delete, A.role_update) and tid in pc["roles"]:
            what = f"rol protegido `{getattr(entry.before, 'name', None) or tid}`"
            if entry.action == A.role_delete:
                restored = await self._restore(g, tid)
            else:
                role = g.get_role(tid)
                kw = {k: getattr(entry.before, k) for k in ("name", "permissions", "color", "hoist", "mentionable")
                      if getattr(entry.before, k, None) is not None}
                try:
                    await role.edit(**kw, reason="MACH: rol protegido")
                    restored = "Cambios revertidos"
                except (discord.HTTPException, AttributeError):
                    pass
        elif entry.action == A.member_role_update:
            added = [r for r in (getattr(entry.after, "roles", None) or []) if r.id in pc["roles"]]
            target = g.get_member(tid) if tid else None
            if added and target:
                what = "asignación de rol protegido"
                try:
                    await target.remove_roles(*added, reason="MACH: rol protegido")
                    restored = f"Rol retirado a {target.mention}"
                except discord.HTTPException:
                    pass
        if what is None:
            return False
        result = await self.bot.punish(g, executor_id, (await self.bot.cfg(g.id))["antinuke"]["punishment"],
                                       f"tocó un {what}")
        await self.bot.case(g, "protegido", user_id=executor_id, automatic=True, reason=f"Modificó {what}",
                            details={"result": result, "restored": restored})
        await self.bot.log_event(g, ui.embed("🚨 RECURSO PROTEGIDO", f"<@{executor_id}> modificó un {what}.", ui.RED,
                                             Castigo=result, Restauración=restored), alert=True,
                                 kind="protegido", user_id=executor_id, points=POINTS["protegido"])
        return True

    async def _restore(self, g: discord.Guild, obj_id: int) -> str:
        for _ in range(10):
            if obj_id in self.bot.deleted_cache:
                break
            await asyncio.sleep(0.5)
        old = self.bot.deleted_cache.pop(obj_id, None)
        cfg = await self.bot.cfg(g.id)
        try:
            if isinstance(old, discord.abc.GuildChannel):
                new = await old.clone(reason="MACH: restauración de canal protegido")
                await new.edit(position=old.position)
                lst = cfg["protected"]["channels"]
                lst[lst.index(obj_id)] = new.id
                await self.bot.save_cfg(g.id, cfg)
                return f"Canal recreado: {new.mention}"
            if isinstance(old, discord.Role):
                new = await g.create_role(name=old.name, permissions=old.permissions, color=old.color,
                                          hoist=old.hoist, mentionable=old.mentionable,
                                          reason="MACH: restauración de rol protegido")
                lst = cfg["protected"]["roles"]
                lst[lst.index(obj_id)] = new.id
                await self.bot.save_cfg(g.id, cfg)
                return f"Rol recreado: {new.mention} (los miembros deben reasignarse)"
        except (discord.HTTPException, ValueError):
            pass
        return "⚠️ No se pudo restaurar"

    async def _delete_webhooks_by(self, g: discord.Guild, user_id: int) -> list[str]:
        try:
            hooks = [h for h in await g.webhooks() if h.user and h.user.id == user_id]
            for h in hooks:
                await h.delete(reason="MACH: webhooks creados en un ataque")
            return [f"{len(hooks)} webhooks eliminados"] if hooks else []
        except discord.HTTPException:
            return []


async def setup(bot: MachSecurity) -> None:
    await bot.add_cog(Protection(bot))
