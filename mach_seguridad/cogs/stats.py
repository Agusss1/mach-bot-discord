"""/actividad: estadísticas de mensajes, usuarios, canales, horarios, palabras y emojis."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import commands, tasks

from mach_seguridad import db, ui
from mach_seguridad.bot import MachSecurity
from mach_seguridad.detection.textstats import analyze, bar, sparkline

log = logging.getLogger("mach_seguridad.stats")
PERIODS = [app_commands.Choice(name="Hoy", value=1), app_commands.Choice(name="7 días", value=7),
           app_commands.Choice(name="30 días", value=30), app_commands.Choice(name="90 días", value=90)]
MEDALS = ["🥇", "🥈", "🥉"]


def _fmt(n: int) -> str:
    return f"{n:,}".replace(",", ".")


class Stats(commands.Cog):
    def __init__(self, bot: MachSecurity) -> None:
        self.bot = bot
        self._users: dict = defaultdict(lambda: [0, 0])
        self._hours: dict = defaultdict(int)
        self._words: dict = defaultdict(int)
        self.flush.start()
        self.prune.start()

    async def cog_unload(self) -> None:
        self.flush.cancel()
        self.prune.cancel()
        await self._flush()

    # ------------------------------------------------------------ recolección

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot or message.webhook_id:
            return
        sc = (await self.bot.cfg(message.guild.id))["stats"]
        if not sc["enabled"]:
            return
        local = message.created_at.astimezone(timezone(timedelta(hours=sc["utc_offset"])))
        day, g = local.strftime("%Y-%m-%d"), message.guild.id
        n_words, words, emojis = analyze(message.content or "")
        rec = self._users[(g, day, message.author.id, message.channel.id)]
        rec[0] += 1
        rec[1] += n_words
        self._hours[(g, day, local.hour)] += 1
        for w, c in words.items():
            self._words[(g, day, w)] += c
        for e, c in emojis.items():
            self._words[(g, day, f":{e}:"[:40])] += c

    async def _flush(self) -> None:
        users, hours, words = dict(self._users), dict(self._hours), dict(self._words)
        self._users.clear(), self._hours.clear(), self._words.clear()
        if not (users or hours or words):
            return
        try:
            async with self.bot.db.session() as s:
                await db.flush_stats(s, {k: tuple(v) for k, v in users.items()}, hours, words)
        except Exception:  # noqa: BLE001
            log.exception("No pude guardar estadísticas")

    @tasks.loop(seconds=60)
    async def flush(self) -> None:
        await self._flush()

    @tasks.loop(hours=24)
    async def prune(self) -> None:
        async with self.bot.db.session() as s:
            await db.prune_stats(s)

    @prune.before_loop
    async def _wait(self) -> None:
        await self.bot.wait_until_ready()

    # ------------------------------------------------------------ comandos

    actividad = app_commands.Group(name="actividad", description="Estadísticas de actividad del servidor",
                                   guild_only=True)

    async def _send(self, interaction: discord.Interaction, e: discord.Embed) -> None:
        await interaction.followup.send(embed=e)

    @actividad.command(name="servidor", description="Resumen: mensajes, usuarios, canales, horarios y palabras")
    @app_commands.choices(periodo=PERIODS)
    async def server(self, interaction: discord.Interaction, periodo: app_commands.Choice[int] | None = None) -> None:
        await interaction.response.defer(thinking=True)
        await self._flush()
        g, days = interaction.guild, periodo.value if periodo else 7
        label = periodo.name if periodo else "7 días"
        async with self.bot.db.session() as s:
            msgs, words, active = await db.stats_totals(s, g.id, days)
            top = await db.stats_users(s, g.id, days, 5)
            chans = await db.stats_channels(s, g.id, days)
            hours = await db.stats_hours(s, g.id, days)
            per_day = await db.stats_days(s, g.id, days)
            tw = await db.stats_words(s, g.id, days, limit=8)
            te = await db.stats_words(s, g.id, days, emojis=True, limit=5)
        if not msgs:
            return await self._send(interaction, ui.embed("Actividad", "Todavía no hay mensajes registrados en este "
                                                          "período. MACH empieza a contar desde que entró.", ui.GREY))
        e = ui.embed(f"Actividad de {g.name} · {label}", "", ui.BLUE)
        e.description = (f"💬 **{_fmt(msgs)}** mensajes · 📝 **{_fmt(words)}** palabras · 👥 **{active}** usuarios "
                         f"activos\n📊 Promedio: **{_fmt(round(msgs / days))}** mensajes por día · "
                         f"**{words / msgs:.1f}** palabras por mensaje")
        if days > 1:
            today = datetime.now(timezone(timedelta(hours=(await self.bot.cfg(g.id))["stats"]["utc_offset"]))).date()
            series = [per_day.get((today - timedelta(days=i)).strftime("%Y-%m-%d"), 0) for i in range(days - 1, -1, -1)]
            best = max(per_day.items(), key=lambda x: x[1])
            e.add_field(name="Mensajes por día", value=f"`{sparkline(series)}`\nDía récord: **{best[0][8:]}/{best[0][5:7]}**"
                        f" con **{_fmt(best[1])}**", inline=False)
        e.add_field(name="🏆 Quién escribe más", value="\n".join(
            f"{MEDALS[i] if i < 3 else f'`{i + 1}.`'} <@{u}> · **{_fmt(m)}** ({m * 100 / msgs:.0f}%)"
            for i, (u, m, _) in enumerate(top)), inline=True)
        e.add_field(name="📍 Canales más activos", value="\n".join(
            f"<#{c}> · **{_fmt(m)}**" for c, m in chans), inline=True)
        if hours:
            peak = max(hours, key=hours.get)
            e.add_field(name="🕐 Horario", value=f"`{sparkline([hours.get(h, 0) for h in range(24)])}`\n"
                        f"`0h          12h        23h`\nHora pico: **{peak}:00–{peak}:59**", inline=False)
        e.add_field(name="🔤 Palabras más usadas", value=" · ".join(f"**{w}** {_fmt(n)}" for w, n in tw) or "—",
                    inline=False)
        if te:
            e.add_field(name="😀 Emojis más usados", value=" · ".join(
                f"{discord.utils.get(g.emojis, name=w.strip(':')) or w} {_fmt(n)}" for w, n in te), inline=False)
        await self._send(interaction, e)

    @actividad.command(name="ranking", description="Usuarios que más escriben")
    @app_commands.choices(periodo=PERIODS)
    async def ranking(self, interaction: discord.Interaction, periodo: app_commands.Choice[int] | None = None) -> None:
        await interaction.response.defer(thinking=True)
        await self._flush()
        days = periodo.value if periodo else 7
        async with self.bot.db.session() as s:
            top = await db.stats_users(s, interaction.guild.id, days, 15)
        if not top:
            return await self._send(interaction, ui.embed("Ranking", "Sin mensajes en este período.", ui.GREY))
        hi = top[0][1]
        e = ui.embed(f"Ranking de actividad · {periodo.name if periodo else '7 días'}", "\n".join(
            f"{MEDALS[i] if i < 3 else f'`{i + 1:>2}.`'} <@{u}>\n`{bar(m, hi):<15}` **{_fmt(m)}** msj · {_fmt(w)} palabras"
            for i, (u, m, w) in enumerate(top)), ui.BLUE)
        await self._send(interaction, e)

    @actividad.command(name="palabras", description="Palabras y emojis más usados en el servidor")
    @app_commands.choices(periodo=PERIODS)
    async def words(self, interaction: discord.Interaction, periodo: app_commands.Choice[int] | None = None) -> None:
        await interaction.response.defer(thinking=True)
        await self._flush()
        g, days = interaction.guild, periodo.value if periodo else 7
        async with self.bot.db.session() as s:
            tw = await db.stats_words(s, g.id, days, limit=20)
            te = await db.stats_words(s, g.id, days, emojis=True, limit=10)
        if not tw:
            return await self._send(interaction, ui.embed("Palabras", "Sin datos en este período.", ui.GREY))
        hi = tw[0][1]
        e = ui.embed(f"Palabras más usadas · {periodo.name if periodo else '7 días'}", "\n".join(
            f"`{i:>2}. {w:<14}` `{bar(n, hi, 12):<13}` **{_fmt(n)}**" for i, (w, n) in enumerate(tw, 1)), ui.BLUE)
        e.set_footer(text="MACH · Se ignoran palabras comunes (de, que, el…), links y menciones")
        if te:
            e.add_field(name="Emojis del servidor", value=" · ".join(
                f"{discord.utils.get(g.emojis, name=w.strip(':')) or w} **{_fmt(n)}**" for w, n in te), inline=False)
        await self._send(interaction, e)

    @actividad.command(name="usuario", description="Estadísticas de un usuario")
    @app_commands.choices(periodo=PERIODS)
    async def user(self, interaction: discord.Interaction, usuario: discord.Member | None = None,
                   periodo: app_commands.Choice[int] | None = None) -> None:
        await interaction.response.defer(thinking=True)
        await self._flush()
        g, days, u = interaction.guild, periodo.value if periodo else 30, usuario or interaction.user
        async with self.bot.db.session() as s:
            msgs, words, _ = await db.stats_totals(s, g.id, days, u.id)
            total, _, _ = await db.stats_totals(s, g.id, days)
            everyone = await db.stats_users(s, g.id, days, 100000)
            chans = await db.stats_channels(s, g.id, days, u.id, 3)
            per_day = await db.stats_days(s, g.id, days, u.id)
        rank = next((i for i, (uid, _, _) in enumerate(everyone, 1) if uid == u.id), None)
        e = ui.embed(f"Actividad de {u.display_name} · {periodo.name if periodo else '30 días'}", "", ui.BLUE)
        e.set_thumbnail(url=u.display_avatar.url)
        if not msgs:
            e.description = "No escribió en este período."
            return await self._send(interaction, e)
        e.description = (f"💬 **{_fmt(msgs)}** mensajes ({msgs * 100 / total:.1f}% del servidor)\n"
                         f"🏆 Puesto **#{rank}** de {len(everyone)}\n📝 **{_fmt(words)}** palabras · "
                         f"**{words / msgs:.1f}** por mensaje\n📅 Activo **{len(per_day)}** de {days} días")
        e.add_field(name="Canales favoritos", value="\n".join(f"<#{c}> · {_fmt(m)}" for c, m in chans), inline=True)
        if per_day:
            best = max(per_day.items(), key=lambda x: x[1])
            e.add_field(name="Su mejor día", value=f"{best[0][8:]}/{best[0][5:7]} · **{_fmt(best[1])}** mensajes", inline=True)
        await self._send(interaction, e)


async def setup(bot: MachSecurity) -> None:
    await bot.add_cog(Stats(bot))
