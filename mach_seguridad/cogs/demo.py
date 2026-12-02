"""Comando secreto de demostración: -demostracion321345

Presentación paginada de MACH con pruebas EN VIVO de sus detectores (no son capturas: se ejecutan al momento).
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import discord
from discord.ext import commands

from mach_seguridad import audit, ui
from mach_seguridad.bot import MachSecurity
from mach_seguridad.detection import intel
from mach_seguridad.detection.links import phishing_reason

TRIGGER = "-demostracion321345"
PURPLE = discord.Color.from_rgb(124, 77, 255)


def _ms(t0: float) -> str:
    return f"{(time.perf_counter() - t0) * 1000:.2f} ms"


def build_pages(bot: MachSecurity, guild: discord.Guild) -> list[discord.Embed]:
    from mach_seguridad.cogs.security import guild_facts

    pages: list[discord.Embed] = []

    def page(title: str, desc: str, color=PURPLE) -> discord.Embed:
        e = discord.Embed(title=title, description=desc, color=color)
        pages.append(e)
        return e

    # 1 · portada
    e = page("🛡️ MACH · Demostración",
             "**Sistema avanzado de seguridad y protección para servidores de Discord.**\n\n"
             "La mayoría de los bots de seguridad hacen *una* cosa: cuentan acciones y banean cuando se pasa un "
             "límite. MACH funciona como un **centro de operaciones**: varias capas de defensa que se comunican "
             "entre sí, un **sistema de riesgo** que aprende de cada usuario y **protocolos de emergencia** que "
             "se activan solos.\n\n"
             "Esta demostración **ejecuta los detectores reales en vivo**: los resultados que vas a ver se "
             "calculan ahora mismo, no son capturas.")
    e.add_field(name="Capas de defensa", value="Anti-nuke · Anti-raid · Anti-spam · Anti-phishing\n"
                "Anti-bot · Anti-webhook · Inteligencia · Protocolos", inline=False)
    e.add_field(name="Navegación", value="Usá los botones ◀️ ▶️ para recorrer las secciones.", inline=False)

    # 2 · anti-nuke
    e = page("💣 1 · Anti-Nuke: el servidor no se puede destruir",
             "**Qué hace:** frena a cualquiera (incluso un administrador comprometido) que intente borrar canales "
             "o roles, banear o expulsar en masa, crear webhooks, agregar bots o darse permisos peligrosos.\n\n"
             "**Cómo lo hace:**\n"
             "• Escucha el **registro de auditoría en tiempo real** (no consulta cada X segundos: reacciona al "
             "evento en milisegundos).\n"
             "• Cuenta acciones por ejecutor en una **ventana deslizante** con límites distintos por tipo de acción.\n"
             "• Al superar el límite: **cuarentena, expulsión o baneo** del atacante.\n"
             "• **Revierte** el daño: quita permisos peligrosos recién otorgados, expulsa bots no autorizados y "
             "borra los webhooks del atacante.\n"
             "• **Canales y roles protegidos**: tocarlos = castigo inmediato y **restauración automática**.")
    e.add_field(name="✅ Por qué es mejor", value=(
        "Muchos bots solo banean *después* del daño. MACH además **deshace** lo que se pueda, recrea "
        "recursos críticos y, si quiere, activa un **protocolo de emergencia** que cierra el servidor mientras "
        "el equipo reacciona."), inline=False)

    # 3 · anti-phishing en vivo
    tests = ["https://discord.com/channels/@me", "https://discorcl-gift.com/nitro", "https://dlscordapp.com/login",
             "https://steamcommunlty.ru/trade", "https://xn--dscord-9ya.com", "https://github.com/discord",
             "https://discord-nitro-free.xyz", "https://store.steampowered.com"]
    t0 = time.perf_counter()
    lines = []
    for url in tests:
        r = phishing_reason(url, "")
        lines.append(f"{'🚫' if r else '✅'} `{url.split('//')[1][:32]}` → {r or 'legítimo'}")
    took = _ms(t0)
    e = page("🎣 2 · Anti-Phishing · PRUEBA EN VIVO",
             "**Qué hace:** detecta enlaces de estafa aunque **nunca se hayan visto antes**.\n\n"
             "**Cómo lo hace:** no depende solo de una lista negra. Compara cada dominio con las marcas oficiales "
             "usando **distancia de edición** (detecta `dlscord`, `discorcl`), revisa **fragmentos** del dominio, "
             "detecta **punycode** (letras falsas como `ı` o `ѕ`) y combinaciones de marca + palabras de estafa "
             "(`nitro`, `gift`, `free`…).\n\n" + "\n".join(lines))
    e.add_field(name="Resultado", value=f"{len(tests)} enlaces analizados en **{took}**", inline=True)
    e.add_field(name="✅ Por qué es mejor", value="Las listas negras siempre van un paso atrás. El análisis "
                "estructural atrapa dominios creados **hace 5 minutos**, sin falsos positivos en sitios reales "
                "como GitHub o Steam.", inline=False)

    # 4 · anti-raid y anti-bot en vivo
    now = datetime.now(timezone.utc)
    sample = [("usuario_real", now - timedelta(days=1200), True, "Usuario Real"),
              ("user84213", now - timedelta(hours=2), False, None),
              ("freenitro_9921", now - timedelta(days=3), False, None)]
    lines = []
    for name, created, avatar, gname in sample:
        rep = intel.account_risk(created, has_avatar=avatar, name=name, global_name=gname, now=now)
        lines.append(f"{'🚫' if rep.score >= 60 else '⚠️' if rep.score >= 30 else '✅'} `{name}` · **{rep.score}/100**"
                     f"{' · ' + ', '.join(rep.factors[:3]) if rep.factors else ''}")
    wave = intel.JoinWave()
    for i, n in enumerate(["raider_101", "Raider-202", "raider303", "maria", "RAIDER_404"]):
        hits = wave.add(0, i, n, now=float(i))
    e = page("🚪 3 · Anti-Raid + Anti-Bot · PRUEBA EN VIVO",
             "**Qué hace:** detecta entradas masivas y cuentas automatizadas **en el momento en que entran**.\n\n"
             "**Cómo lo hace:**\n"
             "• **Anti-raid:** si entran muchas cuentas en pocos segundos, pausa invitaciones, sube la verificación "
             "y aísla a los que siguen entrando. Se levanta solo.\n"
             "• **Anti-bot:** cada cuenta recibe un **puntaje de 0 a 100** según su edad, foto, nombre visible y "
             "patrones de nombre.\n"
             "• **Oleadas:** reconoce cuentas con **nombres en serie** aunque cambien mayúsculas o símbolos.\n\n"
             "**Puntaje de cuentas de ejemplo:**\n" + "\n".join(lines) +
             f"\n\n**Oleada simulada:** `raider_101`, `Raider-202`, `raider303`, `maria`, `RAIDER_404` → "
             f"**{len(hits)} cuentas de la misma oleada** detectadas (`maria` queda afuera).")
    e.add_field(name="✅ Por qué es mejor", value="La mayoría solo mira la edad de la cuenta. MACH **combina "
                "varias señales** y detecta oleadas que un umbral fijo no ve.", inline=False)

    # 5 · inteligencia y riesgo
    coord = intel.Coordination()
    key = intel.normalize_text("¡NITRO GRATIS! entrá ya @everyone")
    res = None
    for uid in (1, 2, 3):
        res = coord.add(0, key, uid, (0, uid), float(uid), 30, 3)
    s_now = intel.risk_score([(40, 0), (25, 0)])
    s_12 = intel.risk_score([(40, 12), (25, 12)])
    s_48 = intel.risk_score([(40, 48), (25, 48)])
    e = page("🧠 4 · Inteligencia algorítmica · PRUEBA EN VIVO",
             "**Qué hace:** analiza el **comportamiento**, no solo mensajes sueltos.\n\n"
             "**Puntuación de riesgo por usuario (0-100):** cada incidente suma puntos que **se reducen a la mitad "
             "cada 12 h**. Así, quien se equivocó una vez no queda marcado para siempre, pero quien acumula "
             "señales en poco tiempo sube rápido.\n"
             f"• Phishing + spam grave ahora → **{s_now}/100** {intel.risk_level(s_now)[1]}\n"
             f"• Lo mismo hace 12 h → **{s_12}/100** {intel.risk_level(s_12)[1]}\n"
             f"• Hace 48 h → **{s_48}/100** {intel.risk_level(s_48)[1]}\n"
             "🟧 **Riesgo alto:** le quita permisos peligrosos · 🟥 **crítico:** cuarentena automática.\n\n"
             "**Actividad coordinada:** 3 cuentas mandan *“¡NITRO GRATIS! entrá ya @everyone”* → "
             f"{'**detectado como ataque coordinado** ✅' if res else 'no detectado'} (se borran todos los mensajes "
             "y se aíslan las cuentas).\n\n"
             "**También detecta:** alguien que escribe en muchos canales a la vez, recién llegados que publican "
             "links y **picos anormales de actividad** comparados con lo normal del servidor.")
    e.add_field(name="✅ Por qué es mejor", value="Otros bots reaccionan a reglas fijas. MACH **recuerda**, "
                "**correlaciona** y **escala** la respuesta según el historial de cada usuario.", inline=False)

    # 6 · defensa automatizada
    e = page("⚙️ 5 · Defensa automatizada y protocolos",
             "**Protocolos de emergencia configurables por niveles:**\n"
             "• **Nivel 1:** alerta al equipo y modo lento en todos los canales.\n"
             "• **Nivel 2:** + verificación al máximo, invitaciones pausadas y aislamiento de cada nueva entrada.\n"
             "• **Nivel 3:** + bloqueo total de escritura.\n\n"
             "Se activan **solos** ante un raid, un nuke, una anomalía o un ataque coordinado (configurable), y al "
             "desactivarlos **todo vuelve exactamente como estaba**: MACH guarda los permisos previos de cada canal.\n\n"
             "**Además:** cuarentena con devolución de roles, revocación de permisos ante riesgo, alertas "
             "instantáneas que mencionan al **rol del equipo de seguridad**, y anti-webhook que elimina webhooks "
             "que spamean o mandan estafas.")
    e.add_field(name="✅ Por qué es mejor", value="Un “modo pánico” que rompe los permisos es peor que el "
                "ataque. MACH **restaura todo con precisión** y escala de a niveles en vez de todo o nada.", inline=False)

    # 7 · centro de operaciones + auditoría en vivo
    cfg = bot._cfg.get(guild.id)
    score = None
    if cfg is not None:
        try:
            score = audit.run_audit(guild_facts(bot, guild, cfg)).score
        except Exception:  # noqa: BLE001
            score = None
    e = page("📡 6 · Centro de operaciones",
             "`/panel` · **dashboard** con estado, módulos, amenazas de 24 h y 7 días, usuarios de mayor riesgo e "
             "incidentes, con botones para actuar.\n"
             "`/estadisticas` · gráfico de amenazas detectadas y sanciones.\n"
             "`/eventos` · **registro detallado** filtrable por tipo y usuario.\n"
             "`/riesgo usuario` · **perfil de riesgo** con historial de incidentes.\n"
             "`/historial` y `/caso` · historial de sanciones numerado.\n"
             "**Auditoría de administradores:** cada comando que usa un admin queda registrado.\n"
             "`/seguridad auditoria` · revisa la configuración del servidor y da un **puntaje de 0 a 100** con "
             "recomendaciones concretas.")
    if score is not None:
        e.add_field(name="Puntaje de seguridad de ESTE servidor (en vivo)", value=f"**{score}/100**", inline=False)
    e.add_field(name="✅ Por qué es mejor", value="Todo queda **medido y explicado**: sabés qué pasó, a quién, "
                "por qué y qué hizo MACH. Nada es una caja negra.", inline=False)

    # 8 · comparación y cierre
    e = page("🏆 Por qué MACH",
             "```\n"
             "                         Bot típico    MACH\n"
             "Anti-nuke con reversión      ✗          ✓\n"
             "Recursos protegidos          ✗          ✓\n"
             "Phishing sin lista negra     ✗          ✓\n"
             "Puntaje de cuentas (bots)    ~          ✓\n"
             "Riesgo por usuario           ✗          ✓\n"
             "Ataques coordinados          ✗          ✓\n"
             "Anomalías de actividad       ✗          ✓\n"
             "Protocolos por niveles       ✗          ✓\n"
             "Restauración exacta          ~          ✓\n"
             "Dashboard y estadísticas     ~          ✓\n"
             "Auditoría de admins          ~          ✓\n"
             "Tickets de soporte           ~          ✓\n"
             "```\n"
             "**MACH no espera a que el daño ocurra: lo anticipa, lo frena, lo revierte y lo documenta.**\n\n"
             "Empezá con `/seguridad setup` · Guía completa: `/ayuda`", ui.GREEN)
    for i, p in enumerate(pages, 1):
        p.set_footer(text=f"MACH · Demostración · {i}/{len(pages)}")
    return pages


class DemoView(discord.ui.View):
    def __init__(self, pages: list[discord.Embed], author_id: int) -> None:
        super().__init__(timeout=900)
        self.pages, self.i, self.author_id = pages, 0, author_id
        self._sync()

    def _sync(self) -> None:
        self.prev.disabled = self.i == 0
        self.next.disabled = self.i == len(self.pages) - 1

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Solo quien inició la demostración puede pasar las páginas.",
                                                    ephemeral=True)
            return False
        return True

    @discord.ui.button(emoji="◀️", style=discord.ButtonStyle.secondary)
    async def prev(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        self.i -= 1
        self._sync()
        await interaction.response.edit_message(embed=self.pages[self.i], view=self)

    @discord.ui.button(emoji="▶️", style=discord.ButtonStyle.primary)
    async def next(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        self.i += 1
        self._sync()
        await interaction.response.edit_message(embed=self.pages[self.i], view=self)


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
        pages = build_pages(self.bot, message.guild)
        await message.channel.send(embed=pages[0], view=DemoView(pages, author.id))


async def setup(bot: MachSecurity) -> None:
    await bot.add_cog(Demo(bot))
