"""Detección de invitaciones y enlaces de phishing."""

from __future__ import annotations

import re
from urllib.parse import urlparse

INVITE_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:discord(?:app)?\.com/invite|discord\.gg|dsc\.gg|discord\.me|discord\.io|invite\.gg)"
    r"/[a-z0-9-]+", re.I)
URL_RE = re.compile(r"https?://[^\s<>()\"']+|(?:www\.)[^\s<>()\"']+", re.I)

OFFICIAL = {
    "discord.com", "discord.gg", "discordapp.com", "discordapp.net", "discord.media", "discord.gift",
    "discord.new", "discordstatus.com", "discord.dev", "discord.co",
    "steampowered.com", "steamcommunity.com", "steamstatic.com", "steam-chat.com",
}
BRANDS = ("discord", "steam", "roblox", "epicgames")
SCAM_WORDS = ("gift", "nitro", "free", "claim", "promo", "airdrop", "verify", "login", "giveaway", "bonus",
              "reward", "gratis", "regalo")
BAIT = re.compile(r"free\s*nitro|nitro\s*(gratis|free|gift)|steam\s*gift|regalo.*nitro|airdrop|"
                  r"claim\s*(your)?\s*(gift|prize|nitro)|giveaway.*nitro", re.I)


def domain_of(url: str) -> str:
    if not url.lower().startswith(("http://", "https://")):
        url = "http://" + url
    host = (urlparse(url).hostname or "").lower().rstrip(".")
    return host[4:] if host.startswith("www.") else host


def _registrable(host: str) -> str:
    parts = host.split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def _distance(a: str, b: str) -> int:
    if abs(len(a) - len(b)) > 2:
        return 3
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def find_invites(text: str) -> list[str]:
    return INVITE_RE.findall(text or "")


def find_urls(text: str) -> list[str]:
    return URL_RE.findall(text or "")


def phishing_reason(url: str, text: str = "", blocked: set[str] | None = None) -> str | None:
    """Motivo por el que el enlace parece phishing, o None."""
    host = domain_of(url)
    if not host:
        return None
    reg = _registrable(host)
    if blocked and (host in blocked or reg in blocked):
        return f"dominio bloqueado ({reg})"
    if reg in OFFICIAL or host in OFFICIAL:
        return None
    if "xn--" in host:
        return f"dominio con caracteres engañosos ({host})"
    labels = {o.split(".")[0] for o in OFFICIAL}
    tokens = [t for t in re.split(r"[-_.]", host.removesuffix("." + reg.split(".")[-1]))
              if t and not any(lb in t for lb in labels)]  # la marca literal la evalúa otra regla
    for official in OFFICIAL:
        olabel = official.split(".")[0]
        if len(olabel) < 6:
            continue
        threshold = 1 if len(olabel) <= 8 else 2
        for tok in tokens:
            # parecido al nombre completo, o a un fragmento del mismo largo (discorcl-gift, dlscordapp)
            windows = {tok} | {tok[i:i + n] for n in (len(olabel) - 1, len(olabel), len(olabel) + 1)
                               for i in range(0, max(1, len(tok) - n + 1))}
            if any(w != olabel and _distance(w, olabel) <= (threshold if w == tok else 1) for w in windows if len(w) >= 5):
                return f"imita a {official} ({reg})"
    if any(b in host for b in BRANDS) and any(w in host for w in SCAM_WORDS):
        return f"usa una marca conocida con palabras de estafa ({reg})"
    if BAIT.search(text or ""):
        return f"enlace con señuelo típico de estafa ({reg})"
    return None
