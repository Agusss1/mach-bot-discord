"""Anti-nuke: limita acciones destructivas por ejecutor en una ventana de tiempo."""

from __future__ import annotations

from dataclasses import dataclass

from mach_seguridad.detection.window import WindowCounter

ACTION_LABELS = {
    "channel_delete": "borrado de canales",
    "channel_create": "creación de canales",
    "role_delete": "borrado de roles",
    "role_create": "creación de roles",
    "ban": "baneos",
    "kick": "expulsiones",
    "prune": "purga de miembros",
    "webhook_create": "creación de webhooks",
    "bot_add": "agregado de bots",
    "dangerous_perm": "concesión de permisos peligrosos",
    "guild_update": "cambios en la configuración del servidor",
    "emoji_delete": "borrado de emojis",
}


@dataclass
class NukeVerdict:
    triggered: bool
    action: str
    count: int
    limit: int


class NukeMonitor:
    def __init__(self) -> None:
        self.counter = WindowCounter()

    def record(self, guild_id: int, executor_id: int, action: str, cfg: dict,
               now: float | None = None) -> NukeVerdict:
        limit = int(cfg.get("limits", {}).get(action, 0) or 0)
        if limit <= 0:
            return NukeVerdict(False, action, 0, 0)
        hits = self.counter.hit((guild_id, executor_id, action), cfg.get("window_s", 10), None, now)
        triggered = len(hits) >= limit
        if triggered:
            self.counter.reset((guild_id, executor_id, action))
        return NukeVerdict(triggered, action, len(hits), limit)
