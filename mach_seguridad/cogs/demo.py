"""Comando secreto de demostración: -demostracion321345

Presentación en un solo embed de MACH con pruebas EN VIVO de sus detectores (no son capturas: se ejecutan al momento).
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import discord
from discord.ext import commands

from mach_seguridad import audit
from mach_seguridad.bot import MachSecurity
from mach_seguridad.detection import intel
from mach_seguridad.detection.links import phishing_reason

TRIGGER = "-demostracion321345"
PURPLE = discord.Color.from_rgb(124, 77, 255)


def _ms(t0: float) -> str:
    return f"{(time.perf_counter() - t0) * 1000:.2f} ms"


def build_single(bot: MachSecurity, guild: discord.Guild) -> discord.Embed:
    """Toda la demostración en UN embed (Discord permite máx. 6000 caracteres por mensaje)."""
    from mach_seguridad.cogs.security import guild_facts

    now = datetime.now(timezone.utc)
    # --- pruebas en vivo
    t0 = time.perf_counter()
    urls = ["discord.com", "discorcl-gift.com", "dlscordapp.com", "steamcommunlty.ru", "xn--dscord-9ya.com",
            "github.com", "discord-nitro-free.xyz", "store.steampowered.com"]
    phish = [(u, phishing_reason("https://" + u)) for u in urls]
    took = _ms(t0)
    bad = [u for u, r in phish if r]
    good = [u for u, r in phish if not r]
    accounts = [(n, intel.account_risk(c, has_avatar=a, name=n, global_name=g, now=now).score) for n, c, a, g in (
        ("usuario_real", now - timedelta(days=1200), True, "Usuario Real"),
        ("user84213", now - timedelta(hours=2), False, None),
        ("freenitro_9921", now - timedelta(days=3), False, None))]
    wave = intel.JoinWave()
    for i, n in enumerate(["raider_101", "Raider-202", "raider303", "maria", "RAIDER_404"]):
        hits = wave.add(0, i, n, now=float(i))
    coord = intel.Coordination()
    key = intel.normalize_text("¡NITRO GRATIS! entrá ya @everyone")
    res = [coord.add(0, key, u, (0, u), float(u), 30, 3) for u in (1, 2, 3)][-1]
    r0, r12, r48 = (intel.risk_score([(40, h), (25, h)]) for h in (0, 12, 48))
    score = None
    cfg = bot._cfg.get(guild.id)
    if cfg is not None:
        try:
            score = audit.run_audit(guild_facts(bot, guild, cfg)).score
        except Exception:  # noqa: BLE001
            score = None

    e = discord.Embed(
        title="🛡️ MACH · Demostración en vivo",
        description=(
            "**Sistema avanzado de seguridad y protección para servidores de Discord.**\n"
            "La mayoría de los bots de seguridad solo cuentan acciones y banean al pasar un límite. MACH es un "
            "**centro de operaciones**: capas de defensa conectadas, **riesgo por usuario** que aprende y "
            "**protocolos de emergencia** automáticos. Los resultados de abajo **se calculan ahora mismo** con "
            "los detectores reales."),
        color=PURPLE)
    e.add_field(name="💣 Anti-Nuke", inline=False, value=(
        "Lee el **registro de auditoría en tiempo real** y cuenta acciones por usuario. Si alguien (aunque sea "
        "admin) borra canales/roles o banea en masa: **cuarentena, expulsión o baneo**, y **revierte el daño** "
        "(permisos, bots, webhooks). Los **canales y roles protegidos** se **recrean solos**.\n"
        "**➜ Mejor:** otros banean después del daño; MACH además lo **deshace**."))
    e.add_field(name=f"🎣 Anti-Phishing · {len(urls)} enlaces en {took}", inline=False, value=(
        "Detecta estafas **nuevas** sin lista negra: imitaciones de marcas (distancia de edición), letras "
        "falsas (punycode) y marca + palabras de estafa.\n"
        f"🚫 {', '.join(f'`{u}`' for u in bad)}\n✅ {', '.join(f'`{u}`' for u in good)}"))
    e.add_field(name="🚪 Anti-Raid + Anti-Bot", inline=False, value=(
        "Ingresos masivos → pausa invitaciones, sube la verificación y aísla a los que entran. Cada cuenta "
        "nueva recibe un **puntaje 0-100** (edad, foto, nombre).\n"
        + " · ".join(f"{'🚫' if sc >= 60 else '✅'} `{n}` **{sc}**" for n, sc in accounts) +
        f"\nOleada `raider_101, Raider-202, raider303, maria, RAIDER_404` → **{len(hits)} detectadas** "
        "(`maria` no)."))
    e.add_field(name="🧠 Inteligencia algorítmica", inline=False, value=(
        "**Riesgo por usuario 0-100** que se reduce a la mitad cada 12 h: "
        f"ahora **{r0}** 🟧 → 12 h **{r12}** 🟨 → 48 h **{r48}** 🟩. Alto = le quita permisos · "
        "crítico = cuarentena.\n"
        f"3 cuentas mandan el mismo “NITRO GRATIS” → {'**ataque coordinado detectado** ✅' if res else 'no detectado'}. "
        "También: spam multicanal, links de recién llegados y **picos anormales de actividad**."))
    e.add_field(name="⚙️ Defensa automatizada", inline=False, value=(
        "**Protocolos por niveles** (1: modo lento · 2: + verificación máxima, sin invitaciones, aislar nuevos · "
        "3: + bloqueo total) que se activan solos ante raid, nuke o anomalías, y al apagarlos **restauran todo "
        "exactamente como estaba**. Alertas al rol del equipo, anti-webhook y revocación de permisos.\n"
        "**➜ Mejor:** escala de a niveles y no rompe tus permisos."))
    e.add_field(name="📡 Centro de operaciones", inline=False, value=(
        "`/panel` dashboard · `/estadisticas` · `/eventos` registro detallado · `/riesgo` perfiles · "
        "`/historial` sanciones · auditoría de admins · `/seguridad auditoria` puntaje 0-100 · `/ticket` soporte."
        + (f"\nPuntaje de seguridad de **este servidor**: **{score}/100**" if score is not None else "")))
    e.add_field(name="🏆 Por qué MACH", inline=False, value=(
        "**MACH no espera a que el daño ocurra: lo anticipa, lo frena, lo revierte y lo documenta.**\n"
        "Empezá con `/seguridad setup` · Guía completa: `/ayuda`"))
    e.set_footer(text="MACH · Seguridad")
    return e


class Demo(commands.Cog):
    def __init__(self, bot: MachSecurity) -> None:
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot or (message.content or "").strip().lower() != TRIGGER:
            return
        author = message.author
        if not (author.guild_permissions.manage_guild or await self.bot.is_owner(author)):
            return  # secreto: para el resto no existe
        await self.bot.cfg(message.guild.id)  # carga la configuración para la auditoría en vivo
        try:
            await message.delete()
        except discord.HTTPException:
            pass
        await message.channel.send(embed=build_single(self.bot, message.guild))


async def setup(bot: MachSecurity) -> None:
    await bot.add_cog(Demo(bot))
