"""Presentación: embeds de MACH. Sin lógica de negocio."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import discord

from mach.core.enums import (
    DOMAIN_LABELS_ES,
    MODE_LABELS_ES,
    STATUS_LABELS_ES,
    AutonomyDomain,
    AutonomyMode,
    SimulationStatus,
    TickTrigger,
)
from mach.core.simtime import (
    HISTORICAL_COVERAGE_END,
    elapsed_between,
    format_interval,
    format_sim_date,
    format_sim_date_long,
)
from mach.engine.tick import TickOutcome
from mach.models import AuditEntry, GameClock, Guild

COLOR_MAIN = discord.Color.from_rgb(32, 102, 148)
COLOR_OK = discord.Color.from_rgb(46, 139, 87)
COLOR_WARN = discord.Color.from_rgb(214, 152, 32)
COLOR_ERR = discord.Color.from_rgb(178, 34, 34)
COLOR_IDLE = discord.Color.from_rgb(110, 110, 120)

STATUS_ICON = {
    SimulationStatus.SETUP: "🛠️",
    SimulationStatus.ACTIVE: "🟢",
    SimulationStatus.PAUSED: "⏸️",
    SimulationStatus.FINISHED: "🏁",
}
STATUS_COLOR = {
    SimulationStatus.SETUP: COLOR_WARN,
    SimulationStatus.ACTIVE: COLOR_OK,
    SimulationStatus.PAUSED: COLOR_IDLE,
    SimulationStatus.FINISHED: COLOR_MAIN,
}
MODE_ICON = {
    AutonomyMode.AUTOMATIC: "🤖",
    AutonomyMode.REQUIRES_APPROVAL: "🧑‍⚖️",
    AutonomyMode.EVALUATION_ONLY: "🔍",
    AutonomyMode.DISABLED: "⛔",
}
TRIGGER_LABEL = {
    TickTrigger.SCHEDULER: "Programada",
    TickTrigger.MANUAL: "Manual",
    TickTrigger.APPROVAL: "Aprobada",
}


def _ts(dt: datetime, style: str = "F") -> str:
    return f"<t:{int(dt.timestamp())}:{style}>"


def _local(dt: datetime, tz: str) -> str:
    return dt.astimezone(ZoneInfo(tz)).strftime("%d/%m/%Y %H:%M") + f" ({tz})"


def _footer(embed: discord.Embed, text: str = "") -> discord.Embed:
    embed.set_footer(text="MACH · Motor de simulación geopolítica" + (f" · {text}" if text else ""))
    return embed


def next_update_text(clock: GameClock) -> str:
    status = clock.status_enum
    if status is SimulationStatus.SETUP:
        return "La partida no comenzó"
    if status is SimulationStatus.PAUSED:
        return "En pausa"
    if status is SimulationStatus.FINISHED:
        return "—"
    if clock.awaiting_approval_tick:
        return f"⏳ Ciclo #{clock.awaiting_approval_tick} esperando aprobación"
    if clock.next_tick_at is None:
        return "Sin programar"
    return f"{_ts(clock.next_tick_at)} · {_ts(clock.next_tick_at, 'R')}\n{_local(clock.next_tick_at, clock.timezone)}"


def status_embed(guild: Guild, clock: GameClock, title: str = "MACH | ESTADO DE LA PARTIDA") -> discord.Embed:
    status = clock.status_enum
    e = discord.Embed(title=title, color=STATUS_COLOR[status])
    e.description = f"**{guild.name or 'Partida'}**"
    e.add_field(
        name="📅 Fecha simulada",
        value=f"**{format_sim_date(clock.current_date)}**\n{format_sim_date_long(clock.current_date)}",
        inline=True,
    )
    e.add_field(name="Estado", value=f"{STATUS_ICON[status]} {STATUS_LABELS_ES[status]}", inline=True)
    e.add_field(name="Ciclo", value=f"#{clock.tick_number}", inline=True)
    e.add_field(name="🕒 Próxima actualización", value=next_update_text(clock), inline=False)
    e.add_field(
        name="⏩ Velocidad",
        value=f"1 actualización = **{clock.days_per_tick} día(s)** simulados\ncada **{format_interval(clock.tick_interval_minutes)}** reales",
        inline=True,
    )
    e.add_field(
        name="⌛ Tiempo simulado transcurrido",
        value=f"{elapsed_between(clock.start_date, clock.current_date).human()}\nDesde {format_sim_date(clock.start_date)}",
        inline=True,
    )
    e.add_field(name="🌐 Zona horaria", value=clock.timezone, inline=True)
    if clock.current_date > HISTORICAL_COVERAGE_END:
        e.add_field(
            name="⚠️ Fuera de cobertura histórica",
            value="La fecha supera el período 2000-2026: MACH trabajará solo con el estado de la partida.",
            inline=False,
        )
    return _footer(e, f"Servidor {guild.guild_id}")


def setup_embed(guild: Guild, clock: GameClock) -> discord.Embed:
    started = clock.status_enum is not SimulationStatus.SETUP
    e = discord.Embed(
        title="MACH | CONFIGURACIÓN DE LA PARTIDA",
        color=COLOR_MAIN if started else COLOR_WARN,
        description=(
            "Ajustá la configuración temporal con los menús y botones. Los cambios se guardan al instante "
            "y quedan registrados en la auditoría."
            + ("" if started else "\nCuando esté lista, presioná **Iniciar partida**.")
        ),
    )
    e.add_field(
        name="📅 Fecha inicial",
        value=f"**{format_sim_date(clock.start_date)}**" + (" (fija: partida iniciada)" if started else ""),
        inline=True,
    )
    e.add_field(name="⏩ Días por actualización", value=f"**{clock.days_per_tick}**", inline=True)
    e.add_field(name="🔁 Frecuencia", value=f"cada **{format_interval(clock.tick_interval_minutes)}**", inline=True)
    e.add_field(name="🌐 Zona horaria", value=clock.timezone, inline=True)
    e.add_field(
        name="📣 Canal de anuncios",
        value=f"<#{guild.announcement_channel_id}>" if guild.announcement_channel_id else "Sin definir (canal del sistema)",
        inline=True,
    )
    e.add_field(
        name="Estado",
        value=f"{STATUS_ICON[clock.status_enum]} {STATUS_LABELS_ES[clock.status_enum]}",
        inline=True,
    )
    roles = []
    roles.append(f"Administración: <@&{guild.admin_role_id}>" if guild.admin_role_id else "Administración: permiso *Gestionar servidor*")
    roles.append(f"Battle Master: <@&{guild.battle_master_role_id}>" if guild.battle_master_role_id else "Battle Master: sin rol asignado")
    e.add_field(name="🛡️ Roles (`/partida roles`)", value="\n".join(roles), inline=False)
    return _footer(e)


def tick_embed(outcome: TickOutcome, clock: GameClock) -> discord.Embed:
    assert outcome.sim_from and outcome.sim_to and outcome.trigger
    e = discord.Embed(title=f"MACH | ACTUALIZACIÓN #{outcome.tick_number}", color=COLOR_MAIN)
    e.add_field(
        name="Período simulado",
        value=f"{format_sim_date(outcome.sim_from)} → **{format_sim_date(outcome.sim_to)}**",
        inline=False,
    )
    e.add_field(name="📅 Fecha actual", value=format_sim_date_long(clock.current_date), inline=True)
    e.add_field(name="Tipo", value=TRIGGER_LABEL[outcome.trigger], inline=True)
    e.add_field(name="🕒 Próxima actualización", value=next_update_text(clock), inline=False)
    if outcome.events:
        lines = [f"• `{format_sim_date(ev.sim_date)}` {ev.title}" for ev in outcome.events[:10]]
        if len(outcome.events) > 10:
            lines.append(f"… y {len(outcome.events) - 10} más")
        e.add_field(name="📰 Acontecimientos", value="\n".join(lines), inline=False)
    else:
        e.add_field(name="📰 Acontecimientos", value="Sin acontecimientos registrados en este período.", inline=False)
    if outcome.skipped_cycles:
        e.add_field(
            name="⚠️ Realineación",
            value=f"Se omitieron {outcome.skipped_cycles} actualización(es) atrasada(s) tras una interrupción.",
            inline=False,
        )
    return _footer(e, f"Ciclo {outcome.tick_number}")


def approval_embed(clock: GameClock, tick_number: int) -> discord.Embed:
    e = discord.Embed(
        title=f"MACH | ACTUALIZACIÓN #{tick_number} PENDIENTE",
        color=COLOR_WARN,
        description=(
            "La actualización programada está lista, pero este servidor requiere aprobación "
            "para avanzar el tiempo. Un administrador o el Battle Master puede aprobarla."
        ),
    )
    e.add_field(name="📅 Fecha actual", value=format_sim_date(clock.current_date), inline=True)
    e.add_field(name="⏩ Avance", value=f"{clock.days_per_tick} día(s)", inline=True)
    return _footer(e)


def autonomy_embed(policy: dict[AutonomyDomain, AutonomyMode]) -> discord.Embed:
    e = discord.Embed(
        title="MACH | AUTONOMÍA DEL SERVIDOR",
        color=COLOR_MAIN,
        description="Qué puede resolver MACH por sí mismo en **este** servidor.",
    )
    for domain in AutonomyDomain:
        mode = policy[domain]
        e.add_field(name=DOMAIN_LABELS_ES[domain], value=f"{MODE_ICON[mode]} {MODE_LABELS_ES[mode]}", inline=False)
    e.add_field(
        name="Nota",
        value="Las reformas y movimientos militares se incorporan en etapas siguientes; su configuración ya se respeta.",
        inline=False,
    )
    return _footer(e)


ACTION_LABELS = {
    "guild.registered": "Servidor registrado",
    "guild.rejoined": "MACH volvió al servidor",
    "guild.left": "MACH salió del servidor",
    "guild.announcement_channel": "Canal de anuncios",
    "guild.role.admin": "Rol de administración",
    "guild.role.battle_master": "Rol de Battle Master",
    "clock.start_date": "Fecha inicial",
    "clock.days_per_tick": "Velocidad",
    "clock.tick_interval": "Frecuencia",
    "clock.timezone": "Zona horaria",
    "clock.advanced": "Fecha adelantada",
    "clock.rewound": "Fecha retrocedida",
    "clock.date_set": "Fecha fijada",
    "game.started": "Partida iniciada",
    "game.paused": "Partida pausada",
    "game.resumed": "Partida reanudada",
    "game.finished": "Partida finalizada",
    "tick.completed": "Actualización completada",
    "tick.failed": "Actualización fallida",
    "tick.awaiting_approval": "Actualización pendiente",
    "tick.realigned": "Reloj realineado",
    "autonomy.set": "Autonomía",
}


def _audit_detail(entry: AuditEntry) -> str:
    d = entry.details or {}
    if "old" in d and "new" in d:
        return f"{d['old']} → {d['new']}"
    if entry.action == "tick.completed":
        return f"#{d.get('tick')} {d.get('from')} → {d.get('to')}"
    if d.get("reason"):
        return str(d["reason"])
    return ""


def audit_embed(entries: list[AuditEntry]) -> discord.Embed:
    e = discord.Embed(title="MACH | REGISTRO DE AUDITORÍA", color=COLOR_IDLE)
    if not entries:
        e.description = "Sin registros."
        return _footer(e)
    lines = []
    for entry in entries:
        actor = f"<@{entry.actor_id}>" if entry.actor_type == "user" and entry.actor_id else entry.actor_type
        label = ACTION_LABELS.get(entry.action, entry.action)
        detail = _audit_detail(entry)
        sim = f" · 📅 {format_sim_date(entry.sim_date)}" if entry.sim_date else ""
        lines.append(
            f"`#{entry.id}` {_ts(entry.created_at, 'd')} **{label}** {('— ' + detail) if detail else ''}\n"
            f"  por {actor}{sim}"
        )
    e.description = "\n".join(lines)[:4000]
    return _footer(e)


def history_embed(runs) -> discord.Embed:
    e = discord.Embed(title="MACH | HISTORIAL DE ACTUALIZACIONES", color=COLOR_IDLE)
    if not runs:
        e.description = "Todavía no se ejecutaron actualizaciones."
        return _footer(e)
    lines = []
    for r in runs:
        trig = TRIGGER_LABEL.get(TickTrigger(r.trigger), r.trigger)
        n_events = len((r.summary or {}).get("events", []))
        lines.append(
            f"`#{r.tick_number}` {format_sim_date(r.sim_from)} → **{format_sim_date(r.sim_to)}** · {trig} · "
            f"{n_events} acontecimiento(s) · {_ts(r.started_at, 'f')}"
        )
    e.description = "\n".join(lines)[:4000]
    return _footer(e)


def message_embed(title: str, text: str, color: discord.Color = COLOR_MAIN) -> discord.Embed:
    return _footer(discord.Embed(title=title, description=text, color=color))


def error_embed(text: str) -> discord.Embed:
    return message_embed("MACH | OPERACIÓN NO PERMITIDA", text, COLOR_ERR)
