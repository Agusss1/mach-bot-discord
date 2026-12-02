"""Inteligencia algorítmica: riesgo por usuario, cuentas sospechosas, actividad coordinada y anomalías.

Todo es lógica pura (sin Discord) para poder probarlo con tests.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone

# ------------------------------------------------------------------ riesgo

HALF_LIFE_H = 12.0  # cada 12 h el riesgo acumulado se reduce a la mitad
LEVELS = ((80, "crítico", "🟥"), (50, "alto", "🟧"), (25, "medio", "🟨"), (0, "bajo", "🟩"))

# Puntos de riesgo por tipo de evento
POINTS = {
    "spam": 10, "spam_grave": 25, "phishing": 40, "invite": 8, "multicanal": 20, "link_nuevo": 10,
    "coordinado": 30, "cuenta_sospechosa": 0,  # (usa el puntaje de la cuenta)
    "raid_ingreso": 15, "ingreso_coordinado": 25, "nuke": 60, "permiso_peligroso": 35,
    "webhook_abuso": 35, "protegido": 60, "advertencia": 15, "aislamiento": 20,
}


def decayed(points: float, age_h: float, half_life_h: float = HALF_LIFE_H) -> float:
    return points * math.pow(0.5, max(age_h, 0) / half_life_h)


def risk_score(events: list[tuple[float, float]], half_life_h: float = HALF_LIFE_H) -> int:
    """events = [(puntos, antigüedad_en_horas)] -> 0..100"""
    return min(100, round(sum(decayed(p, a, half_life_h) for p, a in events)))


def risk_level(score: int) -> tuple[str, str]:
    for lo, name, icon in LEVELS:
        if score >= lo:
            return name, icon
    return "bajo", "🟩"


# ------------------------------------------------------------------ anti-bot

_SEQ = re.compile(r"\d{3,}$")
_GENERIC = re.compile(r"^(user|usuario|discord|nitro|free|gift|admin|mod|support|soporte)[\W_]*\d*$", re.I)


@dataclass
class AccountReport:
    score: int
    factors: list[str] = field(default_factory=list)


def account_risk(created_at: datetime, *, has_avatar: bool, name: str, global_name: str | None,
                 now: datetime | None = None, has_badges: bool = False) -> AccountReport:
    """Probabilidad (0-100) de que una cuenta sea automatizada o descartable."""
    now = now or datetime.now(timezone.utc)
    age_d = (now - created_at).total_seconds() / 86400
    score, f = 0, []
    if age_d < 1:
        score += 45; f.append(f"cuenta creada hace {age_d * 24:.0f} h")
    elif age_d < 7:
        score += 30; f.append(f"cuenta de {age_d:.0f} días")
    elif age_d < 30:
        score += 12; f.append(f"cuenta de {age_d:.0f} días")
    if not has_avatar:
        score += 20; f.append("sin foto de perfil")
    if not global_name:
        score += 8; f.append("sin nombre visible")
    if _SEQ.search(name):
        score += 12; f.append("nombre terminado en números")
    if _GENERIC.match(name) or _GENERIC.match(global_name or "x"):
        score += 15; f.append("nombre genérico o de estafa")
    letters = [c for c in name if c.isalpha()]
    if len(letters) >= 8 and sum(c.lower() in "aeiou" for c in letters) / len(letters) < 0.15:
        score += 10; f.append("nombre aleatorio")
    if has_badges:
        score -= 20
    return AccountReport(max(0, min(100, score)), f)


def name_skeleton(name: str) -> str:
    """'raider_123' y 'Raider-987' -> 'raider' (para detectar oleadas con nombres en serie)."""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[\d\W_]+", "", s)


# ------------------------------------------------------------------ actividad coordinada

def normalize_text(text: str) -> str:
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"<@[!&]?\d+>", "", s)
    return re.sub(r"[\W_]+", "", s)


class Coordination:
    """Mismo contenido enviado por varias cuentas distintas en poco tiempo."""

    def __init__(self) -> None:
        self._seen: dict[tuple[int, str], deque] = defaultdict(deque)
        self._fired: dict[tuple[int, str], float] = {}

    def add(self, guild_id: int, key: str, user_id: int, ref: tuple[int, int], now: float,
            window: float, min_users: int) -> list[tuple[int, tuple[int, int]]] | None:
        """Devuelve [(user, (canal, msg))] la primera vez que se supera el umbral; luego, cada nuevo caso."""
        if len(key) < 6:
            return None
        k = (guild_id, key)
        q = self._seen[k]
        q.append((now, user_id, ref))
        while q and q[0][0] <= now - window:
            q.popleft()
        users = {u for _, u, _ in q}
        if len(users) < min_users:
            return None
        fired = self._fired.get(k)
        self._fired[k] = now
        if fired is not None and now - fired < window:
            return [(user_id, ref)]
        return [(u, r) for _, u, r in q]


class MultiChannel:
    """Un usuario que escribe en muchos canales distintos en segundos."""

    def __init__(self) -> None:
        self._q: dict[tuple[int, int], deque] = defaultdict(deque)

    def add(self, guild_id: int, user_id: int, channel_id: int, now: float, window: float = 10) -> int:
        q = self._q[(guild_id, user_id)]
        q.append((now, channel_id))
        while q and q[0][0] <= now - window:
            q.popleft()
        return len({c for _, c in q})


class JoinWave:
    """Ingresos con nombres en serie (raider1, raider2...)."""

    def __init__(self) -> None:
        self._q: dict[int, deque] = defaultdict(deque)

    def add(self, guild_id: int, user_id: int, name: str, now: float, window: float = 120) -> list[int]:
        sk = name_skeleton(name)
        q = self._q[guild_id]
        q.append((now, user_id, sk))
        while q and q[0][0] <= now - window:
            q.popleft()
        if len(sk) < 3:
            return []
        return [u for _, u, s in q if s == sk]


# ------------------------------------------------------------------ anomalías

class ActivityBaseline:
    """Media móvil exponencial de mensajes por minuto; avisa si hay un pico anormal."""

    def __init__(self, alpha: float = 0.1, warmup: int = 15) -> None:
        self.alpha, self.warmup = alpha, warmup
        self._minute: dict[int, int] = {}
        self._count: dict[int, int] = defaultdict(int)
        self._avg: dict[int, float] = {}
        self._seen: dict[int, int] = defaultdict(int)

    def add(self, guild_id: int, now: float, factor: float, minimum: int) -> tuple[int, float] | None:
        """Registra un mensaje. Al cerrar un minuto anómalo devuelve (mensajes, promedio)."""
        minute = int(now // 60)
        cur = self._minute.get(guild_id)
        result = None
        if cur is None:
            self._minute[guild_id] = minute
        elif minute != cur:
            n = self._count[guild_id]
            avg = self._avg.get(guild_id, float(n))
            if self._seen[guild_id] >= self.warmup and n >= minimum and n > factor * max(avg, 1.0):
                result = (n, avg)
            # minutos vacíos intermedios bajan el promedio
            for _ in range(min(minute - cur - 1, 60)):
                avg = avg * (1 - self.alpha)
            self._avg[guild_id] = avg * (1 - self.alpha) + n * self.alpha
            self._seen[guild_id] += 1
            self._minute[guild_id], self._count[guild_id] = minute, 0
        self._count[guild_id] += 1
        return result

    def average(self, guild_id: int) -> float:
        return self._avg.get(guild_id, 0.0)
