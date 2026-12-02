"""Análisis de texto para estadísticas de actividad (lógica pura)."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

STOPWORDS = set("""
a al algo algun alguna algunas alguno algunos ante antes aqui asi aun aunque bien cada como con contra cual cuando
de del desde donde dos el ella ellas ello ellos en entre era eran eres es esa esas ese eso esos esta estaba estan
estar estas este esto estos esta estoy fue fueron ha hace hacer han hasta hay la las le les lo los mas me mi mia
mis mismo mucho muy nada ni no nos nosotros o os otra otro para pero poco por porque que quien se sea ser si
sido sin sobre solo son su sus tambien tan te tenia tengo ti tiene tienen todo todos tu tus un una uno unos y ya
yo vos sos tenes podes queres sabes estas hay ahi aca alla eso esto esa ese che re asi bueno ok xd jaja jajaja
the and for you that this with are was not but have has had they them their your from what when where which who
will would can could just like its it's dont don't im i'm get got all any been being did does doing out about
""".split())

URL = re.compile(r"https?://\S+|www\.\S+")
MENTION = re.compile(r"<(?:@[!&]?|#)\d+>")
CUSTOM_EMOJI = re.compile(r"<a?:(\w{2,32}):\d+>")
WORD = re.compile(r"[a-zñ]+(?:'[a-z]+)?")


def _fold(text: str) -> str:
    """minúsculas y sin tildes (pero conserva la ñ)."""
    text = text.lower().replace("ñ", "\0")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return text.replace("\0", "ñ")


def analyze(text: str) -> tuple[int, Counter, Counter]:
    """-> (cantidad de palabras, palabras relevantes, emojis personalizados)"""
    emojis = Counter(CUSTOM_EMOJI.findall(text or ""))
    clean = CUSTOM_EMOJI.sub(" ", MENTION.sub(" ", URL.sub(" ", text or "")))
    tokens = WORD.findall(_fold(clean))
    words = Counter(t for t in tokens if 3 <= len(t) <= 24 and t not in STOPWORDS
                    and not re.fullmatch(r"(.)\1+", t))  # "aaaa"
    return len(tokens), words, emojis


def bar(value: float, top: float, width: int = 14) -> str:
    if top <= 0:
        return ""
    full = value / top * width
    return "█" * int(full) + ("▌" if full - int(full) >= 0.5 else "")


def sparkline(values: list[int]) -> str:
    ticks = "▁▂▃▄▅▆▇█"
    top = max(values, default=0)
    return "".join(ticks[min(7, int(v / top * 7))] if top else ticks[0] for v in values)
