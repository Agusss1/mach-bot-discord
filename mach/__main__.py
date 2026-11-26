"""Punto de entrada: python -m mach"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

from mach.settings import load_settings


def run_migrations(database_url: str) -> None:
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parent.parent
    cfg = Config()  # sin archivo: no reconfigura el logging de la aplicación
    cfg.set_main_option("script_location", str(root / "migrations"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(cfg, "head")


def main() -> None:
    settings = load_settings()
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if not settings.discord_token:
        sys.exit("Falta DISCORD_TOKEN (ver .env.example).")
    if settings.database_url.startswith("sqlite"):
        Path("data").mkdir(exist_ok=True)
    run_migrations(settings.database_url)

    from mach.bot.client import MachBot
    from mach.db import Database
    from mach.knowledge.snapshot import load_snapshot

    async def load_knowledge() -> None:
        db = Database(settings.database_url)
        try:
            await load_snapshot(db)  # solo carga si la versión cambió
        finally:
            await db.dispose()

    asyncio.run(load_knowledge())

    async def runner() -> None:
        bot = MachBot(settings, Database(settings.database_url))
        async with bot:
            await bot.start(settings.discord_token)

    import discord

    try:
        asyncio.run(runner())
    except discord.LoginFailure:
        sys.exit("Discord rechazó el token (inválido o regenerado). Revisá DISCORD_TOKEN.")


if __name__ == "__main__":
    main()
