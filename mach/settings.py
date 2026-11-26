"""Configuración de proceso (variables de entorno).

La configuración *de partida* vive en la base de datos, por servidor.
Aquí solo hay parámetros técnicos del proceso.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    discord_token: str | None
    database_url: str
    scheduler_interval_seconds: int
    max_catchup_ticks: int
    max_consecutive_tick_failures: int
    dev_guild_id: int | None
    log_level: str


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    return int(raw) if raw not in (None, "") else default


def normalize_database_url(url: str) -> str:
    """Los hostings (Railway, Render, Heroku…) entregan URLs `postgres://` o
    `postgresql://`; SQLAlchemy async necesita el driver explícito."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url[len(prefix):]
    return url


def load_settings() -> Settings:
    load_dotenv()
    dev_guild = os.getenv("DEV_GUILD_ID")
    return Settings(
        discord_token=os.getenv("DISCORD_TOKEN") or None,
        database_url=normalize_database_url(
            os.getenv("DATABASE_URL") or "sqlite+aiosqlite:///data/mach.db"
        ),
        scheduler_interval_seconds=_int("SCHEDULER_INTERVAL_SECONDS", 30),
        max_catchup_ticks=_int("MAX_CATCHUP_TICKS", 3),
        max_consecutive_tick_failures=_int("MAX_CONSECUTIVE_TICK_FAILURES", 3),
        dev_guild_id=int(dev_guild) if dev_guild else None,
        log_level=os.getenv("LOG_LEVEL", "INFO"),
    )
