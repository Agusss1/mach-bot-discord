"""Anti-raid: detecta oleadas de ingresos y cuentas recién creadas."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from mach_seguridad.detection.window import WindowCounter


@dataclass
class JoinVerdict:
    raid_detected: bool  # se acaba de superar el umbral
    joins_in_window: int
    new_account: bool
    account_age_days: float


class RaidMonitor:
    def __init__(self) -> None:
        self.joins = WindowCounter()
        self.active_until: dict[int, float] = {}

    def is_active(self, guild_id: int, now: float) -> bool:
        return self.active_until.get(guild_id, 0) > now

    def activate(self, guild_id: int, now: float, seconds: float) -> None:
        self.active_until[guild_id] = now + seconds

    def end(self, guild_id: int) -> None:
        self.active_until.pop(guild_id, None)
        self.joins.reset(guild_id)

    def on_join(self, guild_id: int, member_id: int, created_at: datetime, cfg: dict,
                now: float, utc_now: datetime | None = None) -> JoinVerdict:
        recent = self.joins.hit(guild_id, cfg.get("window_s", 15), member_id, now)
        age = ((utc_now or datetime.now(timezone.utc)) - created_at) / timedelta(days=1)
        detected = (len(recent) >= cfg.get("join_threshold", 8) and not self.is_active(guild_id, now))
        return JoinVerdict(detected, len(recent), age < cfg.get("min_account_age_days", 3), age)
