"""Recorridos completos del bot con un Discord simulado (sin red ni token)."""
from datetime import timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from bot import app as appmod
from bot.app import DefinitiveBot, QuestionView, TicketPanel, is_staff
from bot.config import Config
from bot.exam import load_bank
from bot.store import Store, utcnow

COMMUNITY = Path(__file__).resolve().parents[2] / "comunidad"
GID = 1000


@pytest.fixture
async def env():
    cfg = Config(token="x", guild_id=GID, data_dir=Path("."), community_dir=COMMUNITY)
    exam_cfg, bank = load_bank(COMMUNITY / "examen" / "preguntas.json")
    bot = DefinitiveBot(cfg, Store(":memory:"), exam_cfg, bank)
    bot.log_to = AsyncMock(return_value=True)

    wl, staff = MagicMock(spec=discord.Role), MagicMock(spec=discord.Role)
    wl.id, staff.id = 5, 6
    guild = MagicMock(spec=discord.Guild)
    guild.id = GID
    guild.get_role.side_effect = lambda rid: {5: wl, 6: staff}.get(rid)
    guild.get_member.return_value = None
    bot.store.set("role:whitelist", "5")
    bot.store.set("role:staff", "6")
    yield bot, guild, wl, staff
    await bot.close()


def make_member(guild, uid, roles=(), admin=False):
    m = MagicMock(spec=discord.Member)
    m.id, m.name, m.guild, m.roles = uid, f"user{uid}", guild, list(roles)
    m.mention = f"<@{uid}>"
    m.guild_permissions = discord.Permissions(administrator=admin)
    m.add_roles = AsyncMock()
    return m


def make_interaction(member, channel=None):
    it = MagicMock()
    it.guild_id, it.user, it.guild, it.client = GID, member, member.guild, None
    it.channel = channel
    it.channel_id = channel.id if channel else None
    done = {"v": False}
    it.response.is_done.side_effect = lambda: done["v"]

    def responder():  # como en Discord: tras la primera respuesta, is_done() pasa a True
        async def f(*a, **k):
            done["v"] = True
        return AsyncMock(side_effect=f)

    for name in ("send_message", "edit_message", "send_modal", "defer"):
        setattr(it.response, name, responder())
    it.followup.send = AsyncMock()
    return it


def sent_view(it) -> QuestionView:
    return it.response.send_message.call_args.kwargs["view"]


def button(view, option):
    return [c for c in view.children if c.custom_id.endswith(f":{option}")][0]


async def answer_all(bot, member, view, wrong=0):
    """Responde a todas las preguntas: las `wrong` primeras mal, el resto bien."""
    for i in range(len(view.session.questions)):
        s = view.session
        q = s.current
        opt = (q.correcta + 1) % len(q.opciones) if i < wrong else q.correcta
        it = make_interaction(member)
        await button(view, opt).callback(it)
        if not s.finished:
            view = it.response.edit_message.call_args.kwargs["view"]
    return it


async def test_pass_gives_whitelist_role(env):
    bot, guild, wl, _ = env
    m = make_member(guild, 42)
    it = make_interaction(m)
    await bot.start_exam(it)
    view = sent_view(it)
    assert len(view.session.questions) == 10 and len(view.children) == 4
    last = await answer_all(bot, m, view, wrong=2)
    m.add_roles.assert_awaited_once()
    assert m.add_roles.call_args.args[0] is wl
    assert bot.store.attempts(42)[0]["status"] == "aprobado"
    assert "Aprobado" in last.response.edit_message.call_args.kwargs["embed"].title
    assert 42 not in bot.sessions


async def test_fail_sets_cooldown_and_next_exam_has_new_questions(env):
    bot, guild, _, _ = env
    m = make_member(guild, 43)
    it = make_interaction(m)
    await bot.start_exam(it)
    first = {q.qid for q in sent_view(it).session.questions}
    last = await answer_all(bot, m, sent_view(it), wrong=3)
    m.add_roles.assert_not_awaited()
    assert bot.store.attempts(43)[0]["status"] == "suspendido"
    assert "Repasa" in last.response.edit_message.call_args.kwargs["embed"].description

    again = make_interaction(m)
    await bot.start_exam(again)
    assert "Podrás repetir" in again.response.send_message.call_args.args[0]

    bot.store.reset_cooldown(43)
    third = make_interaction(m)
    await bot.start_exam(third)
    assert not first & {q.qid for q in sent_view(third).session.questions}


async def test_already_whitelisted_and_restart_reuses_session(env):
    bot, guild, wl, _ = env
    it = make_interaction(make_member(guild, 44, roles=[wl]))
    await bot.start_exam(it)
    assert "Ya tienes la whitelist" in it.response.send_message.call_args.args[0]

    m = make_member(guild, 45)
    a, b = make_interaction(m), make_interaction(m)
    await bot.start_exam(a)
    await bot.start_exam(b)
    assert sent_view(a).session is sent_view(b).session
    assert len(bot.store.attempts(45)) == 1


async def test_stale_button_and_foreign_session(env):
    bot, guild, _, _ = env
    m = make_member(guild, 46)
    it = make_interaction(m)
    await bot.start_exam(it)
    view = sent_view(it)
    await button(view, 0).callback(make_interaction(m))
    stale = make_interaction(m)
    await button(view, 1).callback(stale)
    assert "ya está respondida" in stale.response.send_message.call_args.args[0]
    other = make_interaction(make_member(guild, 99))
    await button(view, 0).callback(other)
    assert "ya no está activo" in other.response.edit_message.call_args.kwargs["content"]
    assert bot.sessions[46].index == 1


async def test_expired_exam_counts_as_failure(env):
    bot, guild, _, _ = env
    m = make_member(guild, 47)
    it = make_interaction(m)
    await bot.start_exam(it)
    view = sent_view(it)
    view.session.deadline = utcnow() - timedelta(seconds=1)
    late = make_interaction(m)
    await button(view, 0).callback(late)
    assert "Se acabó el tiempo" in late.response.edit_message.call_args.kwargs["content"]
    assert bot.store.attempts(47)[0]["status"] == "caducado"
    assert bot.store.last_failure(47) is not None


async def test_foreign_guild_is_rejected(env):
    bot, guild, _, _ = env
    it = make_interaction(make_member(guild, 48))
    it.guild_id = 777
    await bot.start_exam(it)
    assert "solo funciona" in it.response.send_message.call_args.args[0]
    assert 48 not in bot.sessions


async def test_staff_detection(env):
    bot, guild, _, staff = env
    assert is_staff(bot, make_member(guild, 1, roles=[staff]))
    assert is_staff(bot, make_member(guild, 2, admin=True))
    assert not is_staff(bot, make_member(guild, 3))


class FakeHistory:
    def __init__(self, msgs):
        self.msgs = msgs

    def __call__(self, **_):
        return self

    def __aiter__(self):
        self._it = iter(self.msgs)
        return self

    async def __anext__(self):
        try:
            return next(self._it)
        except StopIteration:
            raise StopAsyncIteration


_channel_ids = iter(range(10_000, 20_000))


async def open_ticket(bot, guild, member):
    ch = MagicMock(spec=discord.TextChannel)
    ch.id = next(_channel_ids)
    ch.mention = f"<#{ch.id}>"
    ch.send = AsyncMock()
    ch.delete = AsyncMock()
    guild.create_text_channel = AsyncMock(return_value=ch)
    it = make_interaction(member)
    await bot.open_ticket(it, "soporte", "No puedo entrar", "Me sale un error al conectar")
    return ch, it


async def test_ticket_open_and_close_by_owner(env, monkeypatch):
    bot, guild, _, staff = env
    monkeypatch.setattr(appmod.asyncio, "sleep", AsyncMock())
    m = make_member(guild, 50)
    ch, it = await open_ticket(bot, guild, m)
    kwargs = guild.create_text_channel.call_args.kwargs
    assert guild.create_text_channel.call_args.args[0] == "ticket-0001-soporte-user50"
    assert kwargs["overwrites"][guild.default_role].view_channel is False
    assert kwargs["overwrites"][m].view_channel and kwargs["overwrites"][staff].view_channel
    assert "Ticket creado" in it.followup.send.call_args.args[0]
    assert bot.store.ticket_by_channel(ch.id)["user_id"] == 50

    msg = MagicMock()
    msg.created_at, msg.author, msg.content, msg.embeds, msg.attachments = utcnow(), m, "hola", [], []
    ch.history = FakeHistory([msg])
    close = make_interaction(m, channel=ch)
    await bot.close_ticket(close)
    log_kwargs = bot.log_to.call_args.kwargs
    assert log_kwargs["file"].filename == "ticket-0001.txt"
    ch.delete.assert_awaited_once()
    assert bot.store.open_tickets_of(50) == 0


async def test_ticket_close_permissions_and_limits(env, monkeypatch):
    bot, guild, _, staff = env
    monkeypatch.setattr(appmod.asyncio, "sleep", AsyncMock())
    owner = make_member(guild, 51)
    ch, _ = await open_ticket(bot, guild, owner)
    ch.history = FakeHistory([])

    intruder = make_interaction(make_member(guild, 52), channel=ch)
    await bot.close_ticket(intruder)
    assert "Solo quien abrió" in intruder.response.send_message.call_args.args[0]
    ch.delete.assert_not_awaited()

    await bot.close_ticket(make_interaction(make_member(guild, 53, roles=[staff]), channel=ch))
    ch.delete.assert_awaited_once()

    # límite de tickets abiertos
    await open_ticket(bot, guild, owner)
    await open_ticket(bot, guild, owner)
    panel = TicketPanel(bot)
    it = make_interaction(owner)
    await panel.children[0].callback(it)
    assert "demasiados tickets" in it.response.send_message.call_args.args[0]
    it.response.send_modal.assert_not_awaited()


async def test_ticket_not_deleted_if_transcript_fails(env, monkeypatch):
    bot, guild, _, _ = env
    monkeypatch.setattr(appmod.asyncio, "sleep", AsyncMock())
    m = make_member(guild, 54)
    ch, _ = await open_ticket(bot, guild, m)
    ch.history = FakeHistory([])
    bot.log_to = AsyncMock(return_value=False)
    await bot.close_ticket(make_interaction(m, channel=ch))
    ch.delete.assert_not_awaited()
    assert "no se borra" in ch.send.call_args.args[0]


async def test_ticket_channel_failure_rolls_back(env):
    bot, guild, _, _ = env
    m = make_member(guild, 55)
    guild.create_text_channel = AsyncMock(side_effect=discord.HTTPException(MagicMock(status=500), "x"))
    it = make_interaction(m)
    await bot.open_ticket(it, "reporte", "a", "b")
    assert bot.store.open_tickets_of(55) == 0
    assert "No he podido crear" in it.followup.send.call_args.args[0]


async def test_commands_are_registered(env):
    bot, _, _, _ = env
    from bot.app import ExamenGroup, TicketGroup, WhitelistGroup, setup_command
    g = discord.Object(id=GID)
    for cmd in (setup_command, WhitelistGroup(), ExamenGroup(), TicketGroup()):
        bot.tree.add_command(cmd, guild=g)
    names = {c.qualified_name for c in bot.tree.walk_commands(guild=g)}
    assert {"setup", "whitelist dar", "whitelist quitar", "examen estado", "examen reiniciar",
            "ticket cerrar", "ticket agregar"} <= names
