"""python -m mach_seguridad"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path

import discord
from dotenv import load_dotenv


def main() -> None:
    load_dotenv()
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        sys.exit("Falta DISCORD_TOKEN (ver .env.example).")
    from mach_seguridad.bot import MachSecurity
    from mach_seguridad.db import Database

    url = os.getenv("SECURITY_DATABASE_URL", "sqlite+aiosqlite:///data/seguridad.db")
    if url.startswith(("postgres://", "postgresql://")):
        url = "postgresql+asyncpg://" + url.split("://", 1)[1]
    if url.startswith("sqlite"):
        Path("data").mkdir(exist_ok=True)
    dev = os.getenv("DEV_GUILD_ID")

    async def run() -> None:
        async with MachSecurity(Database(url), int(dev) if dev else None) as bot:
            await bot.start(token)

    try:
        asyncio.run(run())
    except discord.PrivilegedIntentsRequired:
        sys.exit("Activá en el Developer Portal (Bot → Privileged Gateway Intents): SERVER MEMBERS y MESSAGE CONTENT.")
    except discord.LoginFailure:
        sys.exit("Discord rechazó el token. Revisá DISCORD_TOKEN.")


if __name__ == "__main__":
    main()
