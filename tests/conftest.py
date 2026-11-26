from __future__ import annotations

from datetime import datetime, timezone

import pytest

from mach.db import Database
from mach.engine.systems import default_systems
from mach.engine.tick import TickEngine
from mach.services import guilds
from mach.services.audit import Actor

T0 = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
ADMIN = Actor.user(111, "admin")


@pytest.fixture
async def db(tmp_path):
    database = Database(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    await database.create_all()
    yield database
    await database.dispose()


@pytest.fixture
def engine(db):
    return TickEngine(db, default_systems(), max_catchup=3, max_consecutive_failures=3)


async def make_guild(db, guild_id: int, name: str = "G") -> None:
    async with db.session() as s:
        await guilds.ensure_guild(s, guild_id, name)
