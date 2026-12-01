"""Embeds con estilo consistente."""

from __future__ import annotations

import discord

RED = discord.Color.from_rgb(220, 53, 69)
ORANGE = discord.Color.from_rgb(240, 140, 30)
GREEN = discord.Color.from_rgb(40, 167, 69)
BLUE = discord.Color.from_rgb(52, 120, 200)
GREY = discord.Color.from_rgb(110, 115, 125)


def embed(title: str, description: str = "", color: discord.Color = BLUE, **fields) -> discord.Embed:
    e = discord.Embed(title=f"🛡️ {title}", description=description[:4000], color=color,
                      timestamp=discord.utils.utcnow())
    for name, value in fields.items():
        if value not in (None, ""):
            e.add_field(name=name.replace("_", " "), value=str(value)[:1024], inline=True)
    e.set_footer(text="MACH · Seguridad")
    return e


def ok(text: str) -> discord.Embed:
    return embed("Listo", text, GREEN)


def error(text: str) -> discord.Embed:
    return embed("No se pudo", text, RED)


def user_line(user: discord.abc.User | discord.Object | None) -> str:
    if user is None:
        return "desconocido"
    return f"{getattr(user, 'mention', '')} (`{user.id}`)"
