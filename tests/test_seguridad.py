"""MACH Seguridad: detección, configuración, auditoría, persistencia y comandos."""

from datetime import datetime, timedelta, timezone

import pytest

from mach_seguridad import audit, config, db
from mach_seguridad.detection import links
from mach_seguridad.detection.captcha import CaptchaStore
from mach_seguridad.detection.nuke import NukeMonitor
from mach_seguridad.detection.raid import RaidMonitor
from mach_seguridad.detection.spam import MessageInfo, SpamDetector

AM = config.DEFAULTS["automod"]


def msg(i, content="hola", author=1, mentions=0, everyone=False, channel=10):
    return MessageInfo(1, channel, author, i, content, mentions, everyone)


@pytest.mark.parametrize("url,bad", [
    ("https://discord.com/channels/1/2", False), ("https://discord.gift/abc", False),
    ("https://steamcommunity.com/id/x", False), ("https://youtube.com/watch?v=1", False),
    ("https://dlscord.com/nitro", True), ("https://discorcl-gift.com", True), ("https://steamcomunity.com/trade", True),
    ("https://discord-nitro-free.xyz/claim", True), ("https://xn--dscord-9ya.com", True),
])
def test_phishing(url, bad):
    assert (links.phishing_reason(url) is not None) == bad


def test_phishing_bait_and_blocklist():
    assert links.phishing_reason("https://bit.ly/x", "FREE NITRO for everyone") is not None
    assert links.phishing_reason("https://malo.com/a", "", {"malo.com"}) == "dominio bloqueado (malo.com)"
    assert links.find_invites("entrá a discord.gg/abc123 ya") and not links.find_invites("discord.com/channels/1")


def test_spam_rules():
    d = SpamDetector()
    rules = lambda vs: {v.rule for v in vs}  # noqa: E731
    assert rules(d.check(msg(1, "mirá https://dlscord.gift/x"), AM)) == {"phishing"}
    assert "invite" in rules(d.check(msg(2, "discord.gg/raid"), AM))
    assert "mentions" in rules(d.check(msg(3, "@a @b", mentions=6), AM))
    assert "everyone" in rules(d.check(msg(4, "@everyone", everyone=True), AM))
    assert "caps" in rules(d.check(msg(5, "ESTO ES UN GRITO MUY FUERTE"), AM))


def test_flood_and_duplicates_collect_messages_to_delete():
    d = SpamDetector()
    out = [d.check(msg(i, f"mensaje {i}", author=2, channel=10 + i % 2), AM, now=100 + i * 0.1) for i in range(7)]
    flood = [v for v in out[-1] if v.rule == "flood"][0]
    assert len(flood.message_ids) == 7 and {c for c, _ in flood.message_ids} == {10, 11}
    d2 = SpamDetector()
    res = [d2.check(msg(i, "compren mi servidor", author=3), AM, now=200 + i * 3) for i in range(3)]
    assert [v.rule for v in res[-1]] == ["duplicate"] and len(res[-1][0].message_ids) == 3
    # usuarios distintos no se suman entre sí
    d3 = SpamDetector()
    assert all(not d3.check(msg(i, f"hola {i}", author=i), AM, now=300) for i in range(20))


def test_raid_detection_once_and_new_accounts():
    r, cfg = RaidMonitor(), config.DEFAULTS["antiraid"]
    now_utc = datetime(2026, 12, 1, tzinfo=timezone.utc)
    verdicts = [r.on_join(1, i, now_utc - timedelta(days=400), cfg, now=10 + i, utc_now=now_utc) for i in range(8)]
    assert [v.raid_detected for v in verdicts] == [False] * 7 + [True]
    r.activate(1, 17, 600)
    assert not r.on_join(1, 99, now_utc, cfg, now=18, utc_now=now_utc).raid_detected  # ya activa
    assert r.on_join(2, 1, now_utc - timedelta(hours=5), cfg, now=0, utc_now=now_utc).new_account
    assert not r.on_join(3, 1, now_utc - timedelta(days=30), cfg, now=0, utc_now=now_utc).new_account


def test_nuke_threshold_per_executor_and_action():
    n, cfg = NukeMonitor(), config.DEFAULTS["antinuke"]
    assert [n.record(1, 7, "channel_delete", cfg, now=i).triggered for i in range(3)] == [False, False, True]
    assert not n.record(1, 8, "channel_delete", cfg, now=3).triggered  # otro ejecutor
    assert not n.record(1, 7, "channel_delete", cfg, now=30).triggered  # ventana vencida
    assert n.record(1, 7, "bot_add", cfg, now=31).triggered  # límite 1
    assert not n.record(1, 7, "desconocida", cfg, now=31).triggered


def test_captcha():
    import random

    c = CaptchaStore(max_attempts=2)
    q = c.new(1, 5, random.Random(3))
    a, op, b = q.removeprefix("¿Cuánto es ").removesuffix("?").split()
    answer = int(a) + int(b) if op == "+" else int(a) * int(b)
    assert c.check(1, 5, "x") == "wrong" and c.check(1, 5, str(answer)) == "ok"
    c.new(1, 6)
    assert c.check(1, 6, "-1") == "wrong" and c.check(1, 6, "-1") == "locked"
    assert c.check(1, 7, "3") == "expired"


def test_config_merge_and_tune():
    cfg = config.merged({"antiraid": {"join_threshold": 20}, "basura": 1})
    assert cfg["antiraid"]["join_threshold"] == 20 and cfg["antiraid"]["window_s"] == 15 and "basura" not in cfg
    assert config.DEFAULTS["antiraid"]["join_threshold"] == 8  # los defaults no se mutan
    assert config.tune(cfg, "nuke_baneos", 5) == (3, 5)
    with pytest.raises(ValueError):
        config.tune(cfg, "spam_mensajes", 1000)
    assert config.parse_duration("2h") == 7200
    with pytest.raises(ValueError):
        config.parse_duration("dos horas")


def test_security_audit():
    weak = audit.GuildFacts(0, False, False, {"mention_everyone", "send_messages"},
                            [audit.RoleInfo("Admin", 10, {"administrator"}), audit.RoleInfo("Bot", 2, set(), managed=True)],
                            bot_top_position=2, bot_perms={"send_messages"}, log_channel=False,
                            modules={"antinuke": False, "antiraid": False, "automod": False})
    strong = audit.GuildFacts(3, True, True, {"send_messages"}, [audit.RoleInfo("Admin", 5, {"administrator"})],
                              bot_top_position=9, bot_perms={"administrator"}, log_channel=True,
                              modules={"antinuke": True, "antiraid": True, "automod": True})
    w, s = audit.run_audit(weak), audit.run_audit(strong)
    assert w.score < 20 and s.score == 100
    assert any("Admin" in c.advice for c in w.checks if not c.ok)


async def test_cases_numbered_per_guild_and_isolated(tmp_path):
    database = db.Database(f"sqlite+aiosqlite:///{tmp_path / 's.db'}")
    await database.create_all()
    async with database.session() as s:
        a1 = await db.add_case(s, 1, "warn", user_id=5)
        a2 = await db.add_case(s, 1, "ban", user_id=5)
        b1 = await db.add_case(s, 2, "warn", user_id=5)
        s.add(db.TrustedUser(guild_id=1, user_id=9, added_by=1))
    assert (a1.number, a2.number, b1.number) == (1, 2, 1)
    async with database.session() as s:
        assert [c.action for c in await db.user_cases(s, 1, 5)] == ["ban", "warn"]
        assert len(await db.user_cases(s, 2, 5)) == 1
        assert await db.trusted_ids(s, 1) == {9} and await db.trusted_ids(s, 2) == set()
        row = await db.get_settings(s, 1)
        row.settings = {"automod": {"max_messages": 9}}
    async with database.session() as s:
        assert config.merged((await db.get_settings(s, 1)).settings)["automod"]["max_messages"] == 9
    await database.dispose()


async def test_command_tree(tmp_path):
    from mach_seguridad.bot import COGS, MachSecurity

    bot = MachSecurity(db.Database(f"sqlite+aiosqlite:///{tmp_path / 't.db'}"))
    for ext in COGS:
        await bot.load_extension(ext)
    payloads = [c.to_dict(bot.tree) for c in bot.tree.get_commands()]
    names = {p["name"] for p in payloads}
    assert {"seguridad", "confianza", "bloqueo", "panico", "cuarentena-liberar", "advertir", "aislar", "desaislar",
            "expulsar", "banear", "desbanear", "limpiar", "historial", "caso", "verificacion", "ayuda", "help",
            "panel", "estadisticas", "eventos", "riesgo", "protocolo", "protegidos", "ticket", "actividad"} <= names
    for p in payloads:
        assert len(p["description"]) <= 100
        for o in p.get("options", []):
            assert len(o["description"]) <= 100 and o["name"] == o["name"].lower()
            for sub in o.get("options", []) or []:
                assert len(sub.get("description", "")) <= 100
    assert len(names) <= 100


LEGIT = ["https://google.com", "https://github.com/discord", "https://reddit.com/r/discordapp", "https://twitch.tv",
         "https://store.steampowered.com", "https://cdn.discordapp.com/x.png", "https://media.discordapp.net/a",
         "https://discordjs.guide", "https://disco-records.com", "https://steamdeck.com", "https://mercadolibre.com.ar",
         "https://discordpy.readthedocs.io", "https://top.gg", "https://steamdb.info", "https://discord.js.org"]
SCAMS = ["https://discorcl-gift.com", "https://dliscord.com", "https://disc0rd-nitro.com", "https://steamcommunlty.ru",
         "https://discordapp.gift-promo.ru", "https://dlscordapp.com", "https://discord-nitro-free.xyz",
         "https://steam-giveaway.ru", "https://xn--dscord-9ya.com"]


def test_phishing_regression_lists():
    assert [u for u in LEGIT if links.phishing_reason(u)] == []
    assert [u for u in SCAMS if not links.phishing_reason(u)] == []


def test_help_pages_fit_discord():
    from mach_seguridad.cogs.help import PAGES, page

    for key in PAGES:
        e = page(key)
        assert len(e.description) <= 4096 and len(e) <= 6000


# ---------------------------------------------------------------- inteligencia

from datetime import datetime, timedelta, timezone

from mach_seguridad.detection import intel


def test_risk_score_decay_and_levels():
    assert intel.risk_score([(40, 0), (40, 0)]) == 80
    assert intel.risk_score([(40, 12)]) == 20  # vida media 12 h
    assert intel.risk_score([(100, 0), (100, 0)]) == 100
    assert intel.risk_level(85)[0] == "crítico" and intel.risk_level(55)[0] == "alto"
    assert intel.risk_level(30)[0] == "medio" and intel.risk_level(3)[0] == "bajo"


def test_account_risk():
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    bot = intel.account_risk(now - timedelta(hours=3), has_avatar=False, name="user48213", global_name=None, now=now)
    real = intel.account_risk(now - timedelta(days=900), has_avatar=True, name="agustin", global_name="Agus", now=now)
    assert bot.score >= 80 and bot.factors
    assert real.score == 0


def test_name_skeleton_and_wave():
    assert intel.name_skeleton("Raider_123") == intel.name_skeleton("raider-987") == "raider"
    w = intel.JoinWave()
    for i in range(3):
        assert len(w.add(1, i, f"raider{i}", now=float(i))) == i + 1
    assert len(w.add(1, 9, "maria", now=4.0)) == 1


def test_coordination():
    c = intel.Coordination()
    key = intel.normalize_text("FREE NITRO @everyone discord.gift/abc")
    assert c.add(1, key, 1, (5, 1), 0, 30, 3) is None
    assert c.add(1, key, 1, (5, 2), 1, 30, 3) is None  # misma cuenta no cuenta doble
    assert c.add(1, key, 2, (5, 3), 2, 30, 3) is None
    hits = c.add(1, key, 3, (6, 4), 3, 30, 3)
    assert {u for u, _ in hits} == {1, 2, 3}
    assert c.add(1, key, 4, (6, 5), 4, 30, 3) == [(4, (6, 5))]
    assert c.add(2, key, 1, (7, 1), 4, 30, 3) is None  # otro servidor


def test_multichannel():
    m = intel.MultiChannel()
    assert [m.add(1, 1, ch, float(ch)) for ch in range(4)] == [1, 2, 3, 4]
    assert m.add(1, 1, 99, 100.0) == 1


def test_activity_anomaly():
    b = intel.ActivityBaseline(warmup=5)
    t = 0.0
    for minute in range(10):  # 5 mensajes por minuto
        for i in range(5):
            assert b.add(1, minute * 60 + i, 4.0, 40) is None
    for i in range(100):  # pico de 100 mensajes en el minuto 10
        b.add(1, 600 + i * 0.5, 4.0, 40)
    spike = b.add(1, 660, 4.0, 40)
    assert spike and spike[0] == 100


async def test_events_and_stats(tmp_path):
    d = db.Database(f"sqlite+aiosqlite:///{tmp_path / 'e.db'}")
    await d.create_all()
    async with d.session() as s:
        await db.add_event(s, 1, "spam", 10, 10)
        await db.add_event(s, 1, "phishing", 10, 40)
        await db.add_event(s, 1, "admin", 20, 0, "/panel")
        await db.add_event(s, 2, "spam", 10, 10)
    async with d.session() as s:
        assert await db.event_stats(s, 1, 1) == {"spam": 1, "phishing": 1, "admin": 1}
        assert set((await db.risky_users(s, 1))) == {10}
        assert len(await db.risk_events(s, 1, 10)) == 2
        await db.reset_risk(s, 1, 10)
    async with d.session() as s:
        assert await db.risky_users(s, 1) == {}
    await d.dispose()


def test_demo_single_embed():
    from unittest.mock import MagicMock

    from mach_seguridad.cogs.demo import build_single

    bot = MagicMock()
    bot._cfg = {}
    e = build_single(bot, MagicMock(id=1))
    assert len(e) <= 6000 and len(e.description) <= 4096
    assert all(len(f.value) <= 1024 for f in e.fields)
    assert "🚫" in e.fields[1].value and "`github.com`" in e.fields[1].value


def test_text_analyze():
    from mach_seguridad.detection.textstats import analyze, sparkline

    n, words, emojis = analyze("Hola <@123> che, ¿jugamos Minecraft? https://x.com/a <:pepe:111> minecraft MAÑANA aaaa")
    assert words["minecraft"] == 2 and words["mañana"] == 1 and words["hola"] == 1
    assert "che" not in words and "aaaa" not in words and "https" not in words and "123" not in words
    assert emojis["pepe"] == 1 and n >= 6
    assert len(sparkline([0, 5, 10])) == 3


async def test_activity_stats(tmp_path):
    from mach_seguridad.db import _since

    d = db.Database(f"sqlite+aiosqlite:///{tmp_path / 's.db'}")
    await d.create_all()
    day = _since(1)
    for _ in range(2):  # dos flushes se suman
        async with d.session() as s:
            await db.flush_stats(s, {(1, day, 10, 100): (3, 12), (1, day, 20, 100): (1, 4), (2, day, 10, 5): (9, 9)},
                                 {(1, day, 22): 4}, {(1, day, "minecraft"): 2, (1, day, ":pepe:"): 1})
    async with d.session() as s:
        assert await db.stats_totals(s, 1, 7) == (8, 32, 2)
        assert await db.stats_users(s, 1, 7) == [(10, 6, 24), (20, 2, 8)]
        assert await db.stats_channels(s, 1, 7) == [(100, 8)]
        assert await db.stats_hours(s, 1, 7) == {22: 8}
        assert await db.stats_words(s, 1, 7) == [("minecraft", 4)]
        assert await db.stats_words(s, 1, 7, emojis=True) == [(":pepe:", 2)]
        assert await db.stats_days(s, 1, 7, 10) == {day: 6}
        await db.prune_stats(s)
    await d.dispose()
