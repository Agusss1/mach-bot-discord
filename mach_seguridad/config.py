"""Configuración por servidor: valores por defecto, ajustes permitidos y validación."""

from __future__ import annotations

import copy
from typing import Any

DEFAULTS: dict[str, Any] = {
    "log_channel_id": None,
    "quarantine_role_id": None,
    "verified_role_id": None,
    "antinuke": {
        "enabled": True,
        "window_s": 10,
        "punishment": "quarantine",  # quarantine | kick | ban
        "limits": {
            "channel_delete": 3, "channel_create": 6, "role_delete": 3, "role_create": 6,
            "ban": 3, "kick": 5, "prune": 1, "webhook_create": 3, "bot_add": 1,
            "dangerous_perm": 1, "guild_update": 4, "emoji_delete": 5,
        },
    },
    "antiraid": {
        "enabled": True,
        "join_threshold": 8, "window_s": 15,
        "min_account_age_days": 3, "new_account_action": "none",  # none | timeout | kick
        "raid_action": "timeout",  # none | timeout | kick (a quienes entran durante la incursión)
        "auto_lockdown": True, "lockdown_minutes": 15,
    },
    "automod": {
        "enabled": True,
        "max_messages": 6, "window_s": 6, "max_duplicates": 3, "duplicate_window_s": 30,
        "max_mentions": 5, "block_invites": True, "block_phishing": True, "block_everyone": True,
        "max_caps_ratio": 0.8, "caps_min_len": 15, "timeout_minutes": 10,
        "ignored_channels": [], "ignored_roles": [], "blocked_domains": [],
    },
    "verification": {"enabled": False},
    "antibot": {
        "enabled": True, "threshold": 60,  # puntaje de cuenta sospechosa (0-100)
        "action": "quarantine",  # none | timeout | quarantine | kick
        "unverified_bots_alert": True,
    },
    "antiwebhook": {
        "enabled": True, "max_messages": 5, "window_s": 5,
        "only_trusted_create": False,  # solo usuarios de confianza pueden crear webhooks
    },
    "intel": {
        "enabled": True,
        "high_threshold": 50, "critical_threshold": 80,  # riesgo: alto -> revocar permisos; crítico -> cuarentena
        "coord_users": 3, "coord_window_s": 30, "multichannel": 4, "wave_size": 4,
        "anomaly_factor": 4.0, "anomaly_min": 40, "new_member_link_minutes": 10,
    },
    "protected": {"channels": [], "roles": []},
    "alerts": {"role_id": None},
    "stats": {"enabled": True, "utc_offset": -3},  # estadísticas de actividad; hora local (Argentina = -3)
    "tickets": {"category_id": None, "support_role_id": None, "log_channel_id": None, "counter": 0},
    "protocols": {
        "active": 0,
        "levels": {
            "1": ["alerta", "modo_lento"],
            "2": ["alerta", "modo_lento", "endurecer", "aislar_nuevos"],
            "3": ["alerta", "modo_lento", "endurecer", "aislar_nuevos", "bloqueo"],
        },
        "auto_raid": 0, "auto_nuke": 2, "auto_anomaly": 0, "auto_coord": 1,
    },
}

PROTOCOL_ACTIONS = {
    "alerta": "Avisar al equipo de seguridad",
    "modo_lento": "Modo lento de 30 s en todos los canales",
    "endurecer": "Verificación al máximo y pausar invitaciones",
    "aislar_nuevos": "Aislar a todo el que entre",
    "bloqueo": "Bloquear la escritura en todo el servidor",
}

# Parámetros numéricos ajustables por comando: clave -> (ruta, mínimo, máximo, etiqueta)
TUNABLES: dict[str, tuple[tuple[str, ...], float, float, str]] = {
    "nuke_ventana": (("antinuke", "window_s"), 3, 120, "Anti-nuke: ventana (segundos)"),
    "nuke_canales_borrados": (("antinuke", "limits", "channel_delete"), 1, 50, "Anti-nuke: canales borrados"),
    "nuke_roles_borrados": (("antinuke", "limits", "role_delete"), 1, 50, "Anti-nuke: roles borrados"),
    "nuke_baneos": (("antinuke", "limits", "ban"), 1, 50, "Anti-nuke: baneos"),
    "nuke_expulsiones": (("antinuke", "limits", "kick"), 1, 50, "Anti-nuke: expulsiones"),
    "nuke_webhooks": (("antinuke", "limits", "webhook_create"), 1, 50, "Anti-nuke: webhooks creados"),
    "raid_ingresos": (("antiraid", "join_threshold"), 3, 100, "Anti-raid: ingresos para activar"),
    "raid_ventana": (("antiraid", "window_s"), 5, 300, "Anti-raid: ventana (segundos)"),
    "raid_edad_cuenta": (("antiraid", "min_account_age_days"), 0, 365, "Anti-raid: edad mínima de cuenta (días)"),
    "raid_bloqueo_minutos": (("antiraid", "lockdown_minutes"), 1, 1440, "Anti-raid: duración del bloqueo (min)"),
    "spam_mensajes": (("automod", "max_messages"), 3, 30, "Anti-spam: mensajes por ventana"),
    "spam_ventana": (("automod", "window_s"), 2, 60, "Anti-spam: ventana (segundos)"),
    "spam_repetidos": (("automod", "max_duplicates"), 2, 20, "Anti-spam: mensajes repetidos"),
    "spam_menciones": (("automod", "max_mentions"), 2, 50, "Anti-spam: menciones por mensaje"),
    "bot_umbral": (("antibot", "threshold"), 10, 100, "Anti-bot: puntaje para actuar (0-100)"),
    "webhook_mensajes": (("antiwebhook", "max_messages"), 2, 50, "Anti-webhook: mensajes por ventana"),
    "riesgo_alto": (("intel", "high_threshold"), 10, 100, "Riesgo: alto (revoca permisos)"),
    "riesgo_critico": (("intel", "critical_threshold"), 20, 100, "Riesgo: crítico (cuarentena)"),
    "coord_usuarios": (("intel", "coord_users"), 2, 20, "Coordinado: cuentas con el mismo mensaje"),
    "anomalia_factor": (("intel", "anomaly_factor"), 2, 20, "Anomalía: veces sobre lo normal"),
    "spam_aislamiento_min": (("automod", "timeout_minutes"), 1, 10080, "Anti-spam: aislamiento (min)"),
}

MODULES = {"antinuke": "Anti-nuke", "antiraid": "Anti-raid", "automod": "Anti-spam y enlaces",
           "verification": "Verificación",
           "antibot": "Anti-bot", "antiwebhook": "Anti-webhook", "intel": "Inteligencia (riesgo y patrones)",
           "stats": "Estadísticas de actividad"}


def merged(stored: dict | None) -> dict:
    """Defaults + lo guardado (merge profundo; claves desconocidas se ignoran)."""
    out = copy.deepcopy(DEFAULTS)

    def _merge(dst: dict, src: dict) -> None:
        for k, v in src.items():
            if k not in dst:
                continue
            if isinstance(dst[k], dict) and isinstance(v, dict):
                _merge(dst[k], v)
            else:
                dst[k] = v

    _merge(out, stored or {})
    return out


def set_path(cfg: dict, path: tuple[str, ...], value: Any) -> None:
    node = cfg
    for k in path[:-1]:
        node = node.setdefault(k, {})
    node[path[-1]] = value


def get_path(cfg: dict, path: tuple[str, ...]) -> Any:
    node = cfg
    for k in path:
        node = node[k]
    return node


def tune(cfg: dict, key: str, value: float) -> tuple[Any, Any]:
    path, lo, hi, label = TUNABLES[key]
    if not lo <= value <= hi:
        raise ValueError(f"{label}: el valor debe estar entre {lo:g} y {hi:g}.")
    old = get_path(cfg, path)
    set_path(cfg, path, int(value) if float(value).is_integer() else value)
    return old, get_path(cfg, path)


def parse_duration(text: str) -> int:
    """'30s', '10m', '2h', '7d' -> segundos."""
    import re

    m = re.fullmatch(r"\s*(\d+)\s*([smhd])\s*", (text or "").lower())
    if not m:
        raise ValueError("Duración no válida. Ejemplos: 30m, 2h, 7d.")
    return int(m.group(1)) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)]
