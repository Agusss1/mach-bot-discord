"""Verifica la capa de Discord sin conectarse: comandos, vistas y permisos."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import discord
import pytest

from mach.bot.perms import Level, level_of
from mach.bot.ui.views import parse_interval
from mach.core.errors import ValidationError
from mach.models import Guild
from mach.settings import Settings


@pytest.fixture
async def bot(db):
    from mach.bot.client import COGS, MachBot

    settings = Settings(None, db.url, 30, 3, 3, None, "INFO")
    b = MachBot(settings, db)
    for ext in COGS:
        await b.load_extension(ext)
    yield b


async def test_command_tree_is_valid(bot):
    payloads = [c.to_dict(bot.tree) for c in bot.tree.get_commands()]
    names = {p["name"] for p in payloads}
    assert {"partida", "tiempo", "autonomia", "auditoria", "pais", "fuentes"} <= names
    pais = next(p for p in payloads if p["name"] == "pais")
    assert {o["name"] for o in pais["options"]} == {"perfil", "dato"}
    for p in payloads:
        assert len(p["description"]) <= 100
        for opt in p.get("options", []):
            assert len(opt["description"]) <= 100, opt["name"]
            assert opt["name"] == opt["name"].lower()
    tiempo = next(p for p in payloads if p["name"] == "tiempo")
    assert {o["name"] for o in tiempo["options"]} == {
        "pausar", "reanudar", "ciclo", "avanzar", "retroceder", "fijar-fecha", "historial"
    }


async def test_setup_view_builds(bot, db):
    from mach.bot.ui.views import SetupWizardView
    from tests.conftest import make_guild

    await make_guild(db, 5, "Test")
    view, embed = await SetupWizardView.build(bot, 5, owner_id=1)
    assert embed.title.startswith("MACH | CONFIGURACIÓN")
    assert len(view.children) <= 25
    labels = [getattr(c, "label", None) for c in view.children]
    assert "Iniciar partida" in labels


def test_parse_interval():
    assert parse_interval("90m") == 90
    assert parse_interval("6h") == 360
    assert parse_interval("2d") == 2880
    with pytest.raises(ValidationError):
        parse_interval("seis horas")


def _member(manage=False, roles=()):
    m = MagicMock(spec=discord.Member)  # isinstance(m, discord.Member) es True
    m.guild_permissions = discord.Permissions(manage_guild=manage)
    m.roles = [SimpleNamespace(id=r) for r in roles]
    return m


def test_permission_levels():
    g = Guild(guild_id=1, admin_role_id=10, battle_master_role_id=20)
    assert level_of(_member(manage=True), g) is Level.ADMIN
    assert level_of(_member(roles=[10]), g) is Level.ADMIN
    assert level_of(_member(roles=[20]), g) is Level.BATTLE_MASTER
    assert level_of(_member(roles=[99]), g) is Level.PLAYER
