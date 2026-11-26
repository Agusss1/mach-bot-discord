"""Lógica pura del calendario simulado (sin base de datos ni Discord)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from mach.core.errors import ValidationError

MIN_SIM_DATE = date(2000, 1, 1)
MAX_SIM_DATE = date(2100, 12, 31)
# Hasta dónde llega la cobertura prevista de la base histórica.
HISTORICAL_COVERAGE_END = date(2026, 12, 31)

MIN_DAYS_PER_TICK = 1
MAX_DAYS_PER_TICK = 365
MIN_TICK_INTERVAL_MINUTES = 5
MAX_TICK_INTERVAL_MINUTES = 60 * 24 * 30
MAX_MANUAL_SHIFT_DAYS = 365 * 10

MONTHS_ES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
    "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]

_DMY = re.compile(r"^\s*(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})\s*$")
_YMD = re.compile(r"^\s*(\d{4})-(\d{1,2})-(\d{1,2})\s*$")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_sim_date(text: str) -> date:
    """Acepta dd/mm/aaaa (también con - o .) o aaaa-mm-dd."""
    m = _DMY.match(text)
    if m:
        d, mo, y = (int(g) for g in m.groups())
    else:
        m = _YMD.match(text)
        if not m:
            raise ValidationError(
                f"Fecha no reconocida: `{text}`. Usá el formato dd/mm/aaaa (ej. 15/06/2014)."
            )
        y, mo, d = (int(g) for g in m.groups())
    try:
        value = date(y, mo, d)
    except ValueError:
        raise ValidationError(f"La fecha `{text}` no existe en el calendario.") from None
    validate_sim_date(value)
    return value


def build_sim_date(year: int, month: int, day: int) -> date:
    try:
        value = date(year, month, day)
    except ValueError:
        raise ValidationError(f"La fecha {day:02d}/{month:02d}/{year} no existe.") from None
    validate_sim_date(value)
    return value


def validate_sim_date(value: date) -> None:
    if value < MIN_SIM_DATE:
        raise ValidationError("La fecha simulada no puede ser anterior al 01/01/2000.")
    if value > MAX_SIM_DATE:
        raise ValidationError("La fecha simulada no puede ser posterior al 31/12/2100.")


def validate_days_per_tick(days: int) -> None:
    if not MIN_DAYS_PER_TICK <= days <= MAX_DAYS_PER_TICK:
        raise ValidationError(
            f"Los días simulados por actualización deben estar entre {MIN_DAYS_PER_TICK} y {MAX_DAYS_PER_TICK}."
        )


def validate_tick_interval(minutes: int) -> None:
    if not MIN_TICK_INTERVAL_MINUTES <= minutes <= MAX_TICK_INTERVAL_MINUTES:
        raise ValidationError(
            "La frecuencia de actualización debe estar entre 5 minutos y 30 días reales."
        )


def validate_timezone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValidationError(
            f"Zona horaria desconocida: `{name}`. Usá un nombre IANA, ej. America/Argentina/Buenos_Aires."
        ) from None


def format_sim_date(value: date) -> str:
    return value.strftime("%d/%m/%Y")


def format_sim_date_long(value: date) -> str:
    return f"{value.day} de {MONTHS_ES[value.month - 1]} de {value.year}"


@dataclass(frozen=True)
class Elapsed:
    years: int
    months: int
    days: int
    total_days: int

    def human(self) -> str:
        if self.total_days == 0:
            return "Sin tiempo transcurrido"
        parts = []
        if self.years:
            parts.append(f"{self.years} año" + ("s" if self.years != 1 else ""))
        if self.months:
            parts.append(f"{self.months} mes" + ("es" if self.months != 1 else ""))
        if self.days or not parts:
            parts.append(f"{self.days} día" + ("s" if self.days != 1 else ""))
        sign = "-" if self.total_days < 0 else ""
        return sign + ", ".join(parts) + f" ({abs(self.total_days)} días)"


def add_months(value: date, months: int) -> date:
    """Suma meses de calendario recortando el día al último del mes (31/01 + 1 = 28/02)."""
    idx = value.year * 12 + (value.month - 1) + months
    y, m = divmod(idx, 12)
    m += 1
    last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day
    return date(y, m, min(value.day, last))


def elapsed_between(start: date, end: date) -> Elapsed:
    total = (end - start).days
    a, b = (start, end) if total >= 0 else (end, start)
    months = (b.year - a.year) * 12 + (b.month - a.month)
    anchor = add_months(a, months)
    if anchor > b:
        months -= 1
        anchor = add_months(a, months)
    years, months = divmod(months, 12)
    return Elapsed(years, months, (b - anchor).days, total)


def format_interval(minutes: int) -> str:
    if minutes % (60 * 24) == 0:
        d = minutes // (60 * 24)
        return f"{d} día" + ("s" if d != 1 else "")
    if minutes % 60 == 0:
        h = minutes // 60
        return f"{h} hora" + ("s" if h != 1 else "")
    return f"{minutes} minutos"


def next_due_after_tick(
    previous_due: datetime | None,
    interval_minutes: int,
    now: datetime,
    max_catchup: int,
) -> tuple[datetime, int]:
    """Calcula el próximo vencimiento tras procesar una actualización programada.

    Mantiene la cadencia anclada al vencimiento anterior (sin deriva). Si la
    partida quedó demasiado atrasada (p. ej. el bot estuvo caído), recupera como
    máximo ``max_catchup`` ciclos y después realinea al presente, devolviendo
    cuántos ciclos se omitieron.
    """
    interval = timedelta(minutes=interval_minutes)
    if previous_due is None:
        return now + interval, 0
    nxt = previous_due + interval
    if nxt > now:
        return nxt, 0
    behind = int((now - nxt) / interval) + 1  # ciclos que siguen vencidos
    if behind <= max_catchup:
        return nxt, 0
    return now + interval, behind
