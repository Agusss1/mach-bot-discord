from datetime import date, timedelta

import pytest
from sqlalchemy import select

from mach.core.enums import SimulationStatus
from mach.core.errors import InvalidStateError, ValidationError
from mach.models import AuditEntry
from mach.services import clock
from tests.conftest import ADMIN, T0, make_guild


async def test_setup_and_start(db):
    await make_guild(db, 1)
    async with db.session() as s:
        await clock.set_start_date(s, 1, date(2014, 6, 15), ADMIN)
        await clock.set_days_per_tick(s, 1, 7, ADMIN)
        await clock.set_tick_interval(s, 1, 360, ADMIN)
        await clock.set_timezone(s, 1, "America/Argentina/Buenos_Aires", ADMIN)
        c = await clock.start_game(s, 1, ADMIN, now=T0)
        assert c.status_enum is SimulationStatus.ACTIVE
        assert c.current_date == date(2014, 6, 15)
        assert c.next_tick_at == T0 + timedelta(hours=6)
    async with db.session() as s:
        with pytest.raises(InvalidStateError):
            await clock.set_start_date(s, 1, date(2015, 1, 1), ADMIN)


async def test_rejects_dates_before_2000(db):
    await make_guild(db, 1)
    async with db.session() as s:
        with pytest.raises(ValidationError):
            await clock.set_start_date(s, 1, date(1999, 12, 31), ADMIN)


async def test_pause_resume_finish(db):
    await make_guild(db, 1)
    async with db.session() as s:
        await clock.start_game(s, 1, ADMIN, now=T0)
        await clock.pause(s, 1, ADMIN)
        c = await clock.get_clock(s, 1)
        assert c.status_enum is SimulationStatus.PAUSED and c.next_tick_at is None
        with pytest.raises(InvalidStateError):
            await clock.pause(s, 1, ADMIN)
        await clock.resume(s, 1, ADMIN, now=T0)
        assert c.next_tick_at == T0 + timedelta(minutes=c.tick_interval_minutes)
        await clock.finish(s, 1, ADMIN)
        with pytest.raises(InvalidStateError):
            await clock.shift_date(s, 1, 5, ADMIN)


async def test_shift_and_set_date_are_audited(db):
    await make_guild(db, 1)
    async with db.session() as s:
        await clock.set_start_date(s, 1, date(2008, 1, 1), ADMIN)
        await clock.start_game(s, 1, ADMIN, now=T0)
        await clock.shift_date(s, 1, 30, ADMIN, reason="ajuste")
        await clock.shift_date(s, 1, -10, ADMIN)
        c = await clock.set_current_date(s, 1, date(2009, 3, 3), ADMIN)
        assert c.current_date == date(2009, 3, 3)
        with pytest.raises(ValidationError):
            await clock.shift_date(s, 1, -4000, ADMIN)  # antes de 2000
    async with db.session() as s:
        actions = list(await s.scalars(select(AuditEntry.action).where(AuditEntry.guild_id == 1)))
    for a in ("guild.registered", "clock.start_date", "game.started", "clock.advanced", "clock.rewound", "clock.date_set"):
        assert a in actions
