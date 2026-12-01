"""Anti-spam: decide si un mensaje infringe las reglas de automoderación."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from mach_seguridad.detection import links
from mach_seguridad.detection.window import WindowCounter


@dataclass
class MessageInfo:
    guild_id: int
    channel_id: int
    author_id: int
    message_id: int
    content: str
    mentions: int  # usuarios + roles mencionados
    mentions_everyone: bool = False
    attachments: int = 0


@dataclass
class Violation:
    rule: str  # flood | duplicate | mentions | invite | phishing | caps | everyone
    detail: str
    severe: bool = False
    message_ids: list[tuple[int, int]] = field(default_factory=list)  # (canal, mensaje) a borrar


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


class SpamDetector:
    def __init__(self) -> None:
        self.flood = WindowCounter()
        self.dupes = WindowCounter()

    def check(self, m: MessageInfo, cfg: dict, blocked_domains: set[str] | None = None,
              now: float | None = None) -> list[Violation]:
        out: list[Violation] = []
        key = (m.guild_id, m.author_id)
        text = m.content or ""
        ref = (m.channel_id, m.message_id)

        if cfg.get("block_phishing", True):
            for url in links.find_urls(text):
                reason = links.phishing_reason(url, text, blocked_domains)
                if reason:
                    out.append(Violation("phishing", reason, severe=True, message_ids=[ref]))
                    break
        if cfg.get("block_invites", True) and links.find_invites(text):
            out.append(Violation("invite", "invitación a otro servidor", message_ids=[ref]))
        if m.mentions >= cfg.get("max_mentions", 5):
            out.append(Violation("mentions", f"{m.mentions} menciones en un mensaje", severe=m.mentions >= 2 * cfg.get("max_mentions", 5),
                                 message_ids=[ref]))
        if m.mentions_everyone:
            out.append(Violation("everyone", "intento de mencionar a @everyone/@here", message_ids=[ref]))

        recent = self.flood.hit(key, cfg.get("window_s", 6), ref, now)
        if len(recent) > cfg.get("max_messages", 6):
            out.append(Violation("flood", f"{len(recent)} mensajes en {cfg.get('window_s', 6)} s",
                                 message_ids=list(recent)))
            self.flood.reset(key)

        n = _norm(text)
        if len(n) >= 3:
            same = self.dupes.hit((m.guild_id, m.author_id, n), cfg.get("duplicate_window_s", 30), ref, now)
            if len(same) >= cfg.get("max_duplicates", 3):
                out.append(Violation("duplicate", f"mismo mensaje repetido {len(same)} veces", message_ids=list(same)))
                self.dupes.reset((m.guild_id, m.author_id, n))

        letters = [c for c in text if c.isalpha()]
        if len(letters) >= cfg.get("caps_min_len", 15):
            ratio = sum(c.isupper() for c in letters) / len(letters)
            if ratio >= cfg.get("max_caps_ratio", 0.8):
                out.append(Violation("caps", f"{round(ratio * 100)} % en mayúsculas", message_ids=[ref]))
        return out
