from datetime import date, datetime, timedelta, timezone

import pytest

from mach.core import simtime
from mach.core.errors import ValidationError


@pytest.mark.parametrize(
    "text,expected",
    [
        ("01/01/2000", date(2000, 1, 1)),
        ("15/06/2014", date(2014, 6, 15)),
        ("25-11-2026", date(2026, 11, 25)),
        ("2008-01-01", date(2008, 1, 1)),
    ],
)
def test_parse_valid(text, expected):
    assert simtime.parse_sim_date(text) == expected


@pytest.mark.parametrize("text", ["31/12/1999", "30/02/2010", "hola", "2010/13/01"])
def test_parse_invalid(text):
    with pytest.raises(ValidationError):
        simtime.parse_sim_date(text)


def test_elapsed():
    e = simtime.elapsed_between(date(2000, 1, 31), date(2001, 3, 1))
    assert (e.years, e.months, e.days) == (1, 1, 1)
    assert e.total_days == (date(2001, 3, 1) - date(2000, 1, 31)).days
    assert simtime.elapsed_between(date(2010, 5, 5), date(2010, 5, 5)).human() == "Sin tiempo transcurrido"
    assert "-" in simtime.elapsed_between(date(2010, 5, 5), date(2010, 5, 1)).human()


def test_next_due_keeps_cadence_without_drift():
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    nxt, skipped = simtime.next_due_after_tick(t0, 60, t0 + timedelta(seconds=40), 3)
    assert nxt == t0 + timedelta(minutes=60) and skipped == 0


def test_next_due_catchup_then_realign():
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    # 2 ciclos atrasados (<= 3): se recuperan
    nxt, skipped = simtime.next_due_after_tick(t0, 60, t0 + timedelta(minutes=150), 3)
    assert nxt == t0 + timedelta(minutes=60) and skipped == 0
    # 10 ciclos atrasados (> 3): se realinea al presente
    now = t0 + timedelta(minutes=600)
    nxt, skipped = simtime.next_due_after_tick(t0, 60, now, 3)
    assert nxt == now + timedelta(minutes=60) and skipped == 10


def test_validators():
    with pytest.raises(ValidationError):
        simtime.validate_days_per_tick(0)
    with pytest.raises(ValidationError):
        simtime.validate_tick_interval(1)
    with pytest.raises(ValidationError):
        simtime.validate_timezone("Marte/Olympus")
    simtime.validate_timezone("America/Argentina/Buenos_Aires")


def test_add_months_clamps():
    assert simtime.add_months(date(2000, 1, 31), 1) == date(2000, 2, 29)
    assert simtime.add_months(date(2001, 12, 15), 1) == date(2002, 1, 15)
    assert simtime.add_months(date(2001, 3, 31), -1) == date(2001, 2, 28)


def test_normalize_database_url():
    from mach.settings import normalize_database_url as n

    assert n("postgres://u:p@h:5432/db") == "postgresql+asyncpg://u:p@h:5432/db"
    assert n("postgresql://u:p@h/db") == "postgresql+asyncpg://u:p@h/db"
    assert n("postgresql+asyncpg://u@h/db") == "postgresql+asyncpg://u@h/db"
    assert n("sqlite+aiosqlite:///data/mach.db") == "sqlite+aiosqlite:///data/mach.db"
