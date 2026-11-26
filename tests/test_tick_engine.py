import asyncio
from datetime import date, timedelta

from sqlalchemy import func, select

from mach.core.enums import AutonomyDomain, AutonomyMode, SimulationStatus, TickTrigger
from mach.engine.tick import TickEngine, TickStatus
from mach.engine.systems import default_systems
from mach.models import AuditEntry, GameEvent, TickRun
from mach.scheduler import TickScheduler
from mach.services import autonomy, clock
from mach.services.audit import Actor
from tests.conftest import ADMIN, T0, make_guild


async def start(db, gid, start_date=date(2007, 12, 20), days=7, minutes=60):
    await make_guild(db, gid)
    async with db.session() as s:
        await clock.set_start_date(s, gid, start_date, ADMIN)
        await clock.set_days_per_tick(s, gid, days, ADMIN)
        await clock.set_tick_interval(s, gid, minutes, ADMIN)
        await clock.start_game(s, gid, ADMIN, now=T0)


async def get_clock(db, gid):
    async with db.session() as s:
        return await clock.get_clock(s, gid)


async def test_scheduler_tick_advances_date_and_logs(db, engine):
    await start(db, 1)
    sched = TickScheduler(engine)
    assert await sched.run_once(T0 + timedelta(minutes=30)) == []  # no vencido
    outcomes = await sched.run_once(T0 + timedelta(minutes=61))
    assert [o.status for o in outcomes] == [TickStatus.COMPLETED]
    o = outcomes[0]
    assert (o.sim_from, o.sim_to) == (date(2007, 12, 20), date(2007, 12, 27))
    c = await get_clock(db, 1)
    assert c.current_date == date(2007, 12, 27) and c.tick_number == 1
    assert c.next_tick_at == T0 + timedelta(minutes=120)
    # segundo ciclo cruza el año nuevo -> acontecimiento de crónica
    outcomes = await sched.run_once(T0 + timedelta(minutes=121))
    assert [e.title for e in outcomes[0].events] == ["Comienza el año 2008"]


async def test_same_tick_cannot_run_twice(db, engine):
    await start(db, 1)
    now = T0 + timedelta(minutes=61)
    first = await engine.run_tick(1, TickTrigger.SCHEDULER, Actor.scheduler(), expected_tick=0, now=now)
    second = await engine.run_tick(1, TickTrigger.SCHEDULER, Actor.scheduler(), expected_tick=0, now=now)
    assert first.status is TickStatus.COMPLETED
    assert second.status is TickStatus.DUPLICATE
    async with db.session() as s:
        assert await s.scalar(select(func.count()).select_from(TickRun)) == 1


async def test_concurrent_duplicate_ticks(db, engine):
    """Dos tareas simultáneas para el mismo ciclo: solo una se aplica."""
    await start(db, 1)
    now = T0 + timedelta(minutes=61)
    results = await asyncio.gather(
        *[engine.run_tick(1, TickTrigger.SCHEDULER, Actor.scheduler(), expected_tick=0, now=now) for _ in range(4)]
    )
    assert sum(r.status is TickStatus.COMPLETED for r in results) == 1
    c = await get_clock(db, 1)
    assert c.tick_number == 1 and c.current_date == date(2007, 12, 27)


async def test_guild_isolation(db, engine):
    await start(db, 1, start_date=date(2001, 1, 1), days=30)
    await start(db, 2, start_date=date(2020, 6, 1), days=1)
    async with db.session() as s:
        await autonomy.set_mode(s, 2, AutonomyDomain.TIME_UPDATES, AutonomyMode.DISABLED, ADMIN)
    sched = TickScheduler(engine)
    outcomes = await sched.run_once(T0 + timedelta(minutes=61))
    assert [o.guild_id for o in outcomes] == [1]
    c1, c2 = await get_clock(db, 1), await get_clock(db, 2)
    assert c1.current_date == date(2001, 1, 31)
    assert c2.current_date == date(2020, 6, 1) and c2.tick_number == 0
    async with db.session() as s:
        assert await autonomy.get_mode(s, 1, AutonomyDomain.TIME_UPDATES) is AutonomyMode.AUTOMATIC
        g2_ticks = await s.scalar(select(func.count()).select_from(TickRun).where(TickRun.guild_id == 2))
        assert g2_ticks == 0


async def test_approval_flow(db, engine):
    await start(db, 1)
    async with db.session() as s:
        await autonomy.set_mode(s, 1, AutonomyDomain.TIME_UPDATES, AutonomyMode.REQUIRES_APPROVAL, ADMIN)

    notified = []

    class Rec:
        async def tick_completed(self, o): notified.append(("done", o.tick_number))
        async def tick_awaiting_approval(self, g, t): notified.append(("await", t))
        async def tick_failed(self, o): notified.append(("fail", o))

    sched = TickScheduler(engine, Rec())
    now = T0 + timedelta(minutes=61)
    await sched.run_once(now)
    await sched.run_once(now + timedelta(seconds=30))  # no debe re-notificar
    assert notified == [("await", 1)]
    assert (await get_clock(db, 1)).tick_number == 0
    o = await engine.run_tick(1, TickTrigger.APPROVAL, ADMIN, expected_tick=0, now=now)
    assert o.status is TickStatus.COMPLETED
    again = await engine.run_tick(1, TickTrigger.APPROVAL, ADMIN, expected_tick=0, now=now)
    assert again.status is TickStatus.DUPLICATE
    c = await get_clock(db, 1)
    assert c.awaiting_approval_tick is None and c.tick_number == 1


async def test_manual_tick_with_custom_days_while_paused(db, engine):
    await start(db, 1, start_date=date(2010, 1, 1))
    async with db.session() as s:
        await clock.pause(s, 1, ADMIN)
    o = await engine.run_tick(1, TickTrigger.MANUAL, ADMIN, days=90, now=T0)
    assert o.status is TickStatus.COMPLETED and o.sim_to == date(2010, 4, 1)
    c = await get_clock(db, 1)
    assert c.status_enum is SimulationStatus.PAUSED and c.next_tick_at is None


async def test_paused_and_setup_games_are_not_scheduled(db, engine):
    await make_guild(db, 9)  # en setup
    await start(db, 1)
    async with db.session() as s:
        await clock.pause(s, 1, ADMIN)
    assert await TickScheduler(engine).run_once(T0 + timedelta(days=3)) == []
    o = await engine.run_tick(9, TickTrigger.MANUAL, ADMIN, now=T0)
    assert o.status is TickStatus.INVALID_STATE


async def test_failure_rolls_back_and_auto_pauses(db):
    class Boom:
        name, order = "boom", 1

        async def run(self, ctx):
            await ctx.emit_event("x", "no debería persistir")
            raise RuntimeError("fallo simulado")

    eng = TickEngine(db, [Boom()], max_consecutive_failures=2)
    await start(db, 1)
    now = T0 + timedelta(minutes=61)
    o1 = await eng.run_tick(1, TickTrigger.SCHEDULER, Actor.scheduler(), expected_tick=0, now=now)
    assert o1.status is TickStatus.FAILED and not o1.auto_paused
    c = await get_clock(db, 1)
    assert c.tick_number == 0 and c.current_date == date(2007, 12, 20)  # rollback total
    o2 = await eng.run_tick(1, TickTrigger.SCHEDULER, Actor.scheduler(), expected_tick=0, now=now)
    assert o2.auto_paused
    assert (await get_clock(db, 1)).status_enum is SimulationStatus.PAUSED
    async with db.session() as s:
        assert await s.scalar(select(func.count()).select_from(GameEvent)) == 0
        fails = await s.scalar(select(func.count()).select_from(AuditEntry).where(AuditEntry.action == "tick.failed"))
        assert fails == 2


async def test_catchup_after_downtime(db, engine):
    await start(db, 1, minutes=60)
    sched = TickScheduler(engine)
    # bot caído 10 horas: recupera ciclos hasta el máximo y luego se realinea
    now = T0 + timedelta(hours=10, minutes=1)
    total = 0
    for _ in range(10):
        total += len(await sched.run_once(now))
    c = await get_clock(db, 1)
    assert c.tick_number == total
    assert total <= 1 + 3 + 1  # nunca procesa las 10 horas atrasadas
    assert c.next_tick_at > now
    async with db.session() as s:
        realigned = await s.scalar(select(func.count()).select_from(AuditEntry).where(AuditEntry.action == "tick.realigned"))
    assert realigned == 1


async def test_persistence_across_restart(tmp_path):
    from mach.db import Database

    url = f"sqlite+aiosqlite:///{tmp_path / 'p.db'}"
    db1 = Database(url)
    await db1.create_all()
    await start(db1, 1)
    await TickEngine(db1, default_systems()).run_tick(1, TickTrigger.MANUAL, ADMIN, now=T0)
    await db1.dispose()

    db2 = Database(url)  # "reinicio" del proceso
    c = await get_clock(db2, 1)
    assert c.tick_number == 1 and c.current_date == date(2007, 12, 27)
    assert c.status_enum is SimulationStatus.ACTIVE
    await db2.dispose()
