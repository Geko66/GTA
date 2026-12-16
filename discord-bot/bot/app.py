"""Capa de Discord: /setup, panel del examen, tickets y comandos de staff.

La lógica (examen, registro, textos) vive en exam.py, store.py y text.py y tiene pruebas propias;
aquí solo se traduce a interacciones de Discord. El bot solo actúa en el servidor configurado.
"""
from __future__ import annotations

import asyncio
import io
import json
import logging
from datetime import timedelta

import discord
from discord import app_commands

from . import config as C
from .config import Config
from .exam import ExamConfig, ExamSession, Question, build_exam, cooldown_until
from .store import Store, utcnow
from .text import LogLine, split_markdown, ticket_channel_name, transcript

log = logging.getLogger("definitiverp")

TICKET_TYPES: dict[str, tuple[str, str, str]] = {
    "soporte": ("Soporte", "🛠️", "Dudas y problemas técnicos"),
    "reporte": ("Reporte", "🚨", "Denunciar a un jugador (adjunta un clip si puedes)"),
    "apelacion": ("Apelación", "⚖️", "Recurrir una sanción"),
    "trabajo": ("Solicitud de trabajo", "💼", "Policía, médicos, mecánico, abogado…"),
}
BRAND = discord.Color.from_rgb(88, 101, 242)
LETTERS = "ABCDEFGH"
NO_PINGS = discord.AllowedMentions.none()


class NotStaff(app_commands.CheckFailure):
    pass


def is_staff(bot: "DefinitiveBot", member: discord.abc.User) -> bool:
    if not isinstance(member, discord.Member):
        return False
    if member.guild_permissions.administrator:
        return True
    staff = bot.role(member.guild, "staff", C.ROLE_STAFF)
    return staff is not None and staff in member.roles


def staff_only():
    def predicate(interaction: discord.Interaction) -> bool:
        if not is_staff(interaction.client, interaction.user):  # type: ignore[arg-type]
            raise NotStaff()
        return True
    return app_commands.check(predicate)


class Tree(app_commands.CommandTree):
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.guild_id == self.client.cfg.guild_id  # type: ignore[attr-defined]

    async def on_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        if isinstance(error, NotStaff):
            msg = "Este comando es solo para el staff."
        elif isinstance(error, app_commands.CheckFailure):
            msg = "No puedes usar este comando aquí."
        else:
            log.exception("Error en un comando", exc_info=error)
            msg = "Ha ocurrido un error. Avisa al staff."
        await reply(interaction, msg)


async def reply(interaction: discord.Interaction, content: str | None = None, **kw) -> None:
    """Responde en privado tanto si la interacción ya tiene respuesta como si no."""
    kw.setdefault("ephemeral", True)
    kw.setdefault("allowed_mentions", NO_PINGS)
    if interaction.response.is_done():
        await interaction.followup.send(content, **kw)
    else:
        await interaction.response.send_message(content, **kw)


class DefinitiveBot(discord.Client):
    def __init__(self, cfg: Config, store: Store, exam_cfg: ExamConfig, bank: list[Question]):
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True  # para la transcripción de los tickets
        super().__init__(intents=intents, allowed_mentions=NO_PINGS)
        self.cfg, self.store, self.exam_cfg, self.bank = cfg, store, exam_cfg, bank
        self.tree = Tree(self)
        self.sessions: dict[int, ExamSession] = {}

    # ---------- arranque ----------
    async def setup_hook(self) -> None:
        n = self.store.interrupt_running()
        if n:
            log.info("%d examen(es) a medias marcados como interrumpidos (no cuentan como suspenso)", n)
        self.add_view(ExamPanel(self))
        self.add_view(TicketPanel(self))
        self.add_view(TicketControls(self))
        guild = discord.Object(id=self.cfg.guild_id)
        for cmd in (setup_command, WhitelistGroup(), ExamenGroup(), TicketGroup()):
            self.tree.add_command(cmd, guild=guild)
        await self.tree.sync(guild=guild)

    async def on_ready(self) -> None:
        log.info("Conectado como %s (%s)", self.user, self.user.id if self.user else "?")
        for g in list(self.guilds):
            await self._leave_if_foreign(g)

    async def on_guild_join(self, guild: discord.Guild) -> None:
        await self._leave_if_foreign(guild)

    async def _leave_if_foreign(self, guild: discord.Guild) -> None:
        if guild.id != self.cfg.guild_id:
            log.warning("Saliendo de un servidor ajeno: %s", guild.id)
            await guild.leave()

    # ---------- utilidades ----------
    def role(self, guild: discord.Guild, key: str, name: str) -> discord.Role | None:
        rid = self.store.get(f"role:{key}")
        return (guild.get_role(int(rid)) if rid else None) or discord.utils.get(guild.roles, name=name)

    def channel(self, guild: discord.Guild, key: str, name: str) -> discord.abc.GuildChannel | None:
        cid = self.store.get(f"ch:{key}")
        ch = guild.get_channel(int(cid)) if cid else None
        return ch or discord.utils.get(guild.channels, name=name)

    async def log_to(self, guild: discord.Guild, key: str, name: str, **kw) -> bool:
        ch = self.channel(guild, key, name)
        if not isinstance(ch, discord.TextChannel):
            log.warning("No encuentro el canal de registro #%s", name)
            return False
        try:
            await ch.send(allowed_mentions=NO_PINGS, **kw)
            return True
        except discord.HTTPException:
            log.exception("No he podido escribir en #%s", name)
            return False

    def in_home(self, interaction: discord.Interaction) -> bool:
        return interaction.guild_id == self.cfg.guild_id and isinstance(interaction.user, discord.Member)

    # ---------- examen ----------
    def question_embed(self, s: ExamSession) -> discord.Embed:
        q = s.current
        opts = "\n".join(f"**{LETTERS[i]}.** {o}" for i, o in enumerate(q.opciones))
        e = discord.Embed(
            title=f"Examen de whitelist · Pregunta {s.index + 1} de {len(s.questions)}",
            description=f"**{q.pregunta}**\n\n{opts}\n\n⏱️ Termina {discord.utils.format_dt(s.deadline, 'R')}",
            color=BRAND)
        e.set_footer(text="Pulsa la letra de tu respuesta. No se puede volver atrás.")
        return e

    async def start_exam(self, interaction: discord.Interaction) -> None:
        if not self.in_home(interaction):
            return await reply(interaction, "Esto solo funciona en el servidor de DefinitiveRP.")
        member: discord.Member = interaction.user  # type: ignore[assignment]
        wl = self.role(member.guild, "whitelist", C.ROLE_WHITELIST)
        if wl is None:
            return await reply(interaction, "El examen aún no está configurado. Avisa al staff (falta `/setup`).")
        if wl in member.roles:
            return await reply(interaction, "Ya tienes la whitelist. ¡Nos vemos en la ciudad!")
        now = utcnow()
        s = self.sessions.get(member.id)
        if s and not s.expired(now):
            return await reply(interaction, embed=self.question_embed(s), view=QuestionView(self, s))
        if s:
            await self.expire(s, member.guild)
        until = cooldown_until(self.store.last_failure(member.id), self.exam_cfg.horas_espera)
        if until and until > now:
            return await reply(
                interaction, f"Podrás repetir el examen {discord.utils.format_dt(until, 'R')} "
                             f"({discord.utils.format_dt(until, 'f')}). Mientras, repasa la normativa.")
        avoid = self.store.last_questions(member.id) if self.exam_cfg.no_repetir else set()
        questions = build_exam(self.bank, self.exam_cfg, avoid=avoid)
        attempt = self.store.start_attempt(member.id, [q.qid for q in questions], now)
        s = ExamSession(member.id, attempt, questions, now, now + timedelta(minutes=self.exam_cfg.minutos_limite))
        self.sessions[member.id] = s
        log.info("Examen %d iniciado por %s", attempt, member.id)
        await reply(interaction, embed=self.question_embed(s), view=QuestionView(self, s))

    async def expire(self, s: ExamSession, guild: discord.Guild | None) -> None:
        if self.sessions.get(s.user_id) is not s:
            return
        self.sessions.pop(s.user_id, None)
        self.store.finish_attempt(s.attempt_id, None, "caducado")
        log.info("Examen %d caducado", s.attempt_id)
        if guild:
            await self.log_to(guild, "log_whitelist", C.CH_LOG_WHITELIST,
                              content=f"⏱️ <@{s.user_id}> no terminó el examen a tiempo (intento {s.attempt_id}).")

    async def finish_exam(self, interaction: discord.Interaction, s: ExamSession) -> None:
        member: discord.Member = interaction.user  # type: ignore[assignment]
        self.sessions.pop(s.user_id, None)
        cfg = self.exam_cfg
        score, total = s.score, len(s.questions)
        passed = score >= cfg.aprobado
        self.store.finish_attempt(s.attempt_id, score, "aprobado" if passed else "suspendido")
        log.info("Examen %d terminado: %d/%d", s.attempt_id, score, total)
        if passed:
            e = discord.Embed(
                title="✅ ¡Aprobado!",
                description=(f"Has acertado **{score} de {total}**. Ya tienes el rol **Whitelist**.\n\n"
                             "Para entrar al servidor abre **Discord en el ordenador antes que FiveM**: "
                             "el servidor comprueba tu rol al conectarte."),
                color=discord.Color.green())
        else:
            until = cooldown_until(utcnow(), cfg.horas_espera)
            repaso = ", ".join(s.normas_a_repasar())
            e = discord.Embed(
                title="❌ No has aprobado",
                description=(f"Has acertado **{score} de {total}** y hacen falta **{cfg.aprobado}**.\n\n"
                             f"Repasa estos apartados de la normativa: **{repaso}**.\n"
                             f"Podrás repetirlo {discord.utils.format_dt(until, 'R')}, con otras preguntas."),
                color=discord.Color.red())
        await interaction.response.edit_message(embed=e, view=None)
        role_ok = True
        if passed:
            wl = self.role(member.guild, "whitelist", C.ROLE_WHITELIST)
            try:
                if wl is None:
                    role_ok = False
                else:
                    await member.add_roles(wl, reason=f"Examen de whitelist aprobado ({score}/{total})")
            except discord.HTTPException:
                role_ok = False
            if not role_ok:
                log.error("No he podido dar el rol Whitelist a %s", member.id)
                await reply(interaction, "Has aprobado, pero no he podido darte el rol. El staff ya está avisado.")
        icon = "✅" if passed else "❌"
        extra = "" if role_ok else " · ⚠️ **no se pudo dar el rol: revisa la jerarquía de roles del bot**"
        await self.log_to(member.guild, "log_whitelist", C.CH_LOG_WHITELIST,
                          content=f"{icon} {member.mention} ({member.id}): {score}/{total}{extra}")

    # ---------- tickets ----------
    async def open_ticket(self, interaction: discord.Interaction, kind: str, subject: str, detail: str) -> None:
        member: discord.Member = interaction.user  # type: ignore[assignment]
        guild = member.guild
        if self.store.open_tickets_of(member.id) >= C.MAX_OPEN_TICKETS_PER_USER:
            return await reply(interaction, "Ya tienes demasiados tickets abiertos. Cierra alguno antes.")
        await interaction.response.defer(ephemeral=True, thinking=True)
        label, emoji, _ = TICKET_TYPES[kind]
        category = self.channel(guild, "cat_tickets", C.CAT_TICKETS)
        staff = self.role(guild, "staff", C.ROLE_STAFF)
        participant = discord.PermissionOverwrite(
            view_channel=True, send_messages=True, attach_files=True, embed_links=True, read_message_history=True)
        overwrites: dict = {guild.default_role: discord.PermissionOverwrite(view_channel=False),
                            guild.me: participant, member: participant}
        if staff:
            overwrites[staff] = participant
        tid = self.store.open_ticket(member.id, kind, subject)
        try:
            ch = await guild.create_text_channel(
                ticket_channel_name(tid, kind, member.name),
                category=category if isinstance(category, discord.CategoryChannel) else None,
                overwrites=overwrites, topic=f"Ticket #{tid:04d} · {label}",
                reason=f"Ticket #{tid} de {member.id}")
        except discord.HTTPException:
            self.store.drop_ticket(tid)
            log.exception("No he podido crear el canal del ticket %d", tid)
            return await reply(interaction, "No he podido crear el ticket. Avisa al staff.")
        self.store.set_ticket_channel(tid, ch.id)
        e = discord.Embed(title=f"{emoji} Ticket #{tid:04d} · {label}", description=f"**{subject}**\n\n{detail}",
                          color=BRAND)
        e.set_author(name=member.display_name, icon_url=member.display_avatar.url)
        e.set_footer(text="El staff te responderá aquí. Cuando esté resuelto, pulsa «Cerrar ticket».")
        mention = f"{member.mention} {staff.mention}" if staff else member.mention
        await ch.send(mention, embed=e, view=TicketControls(self),
                      allowed_mentions=discord.AllowedMentions(users=[member], roles=[staff] if staff else False))
        log.info("Ticket %d abierto por %s", tid, member.id)
        await reply(interaction, f"Ticket creado: {ch.mention}")

    async def close_ticket(self, interaction: discord.Interaction) -> None:
        if not self.in_home(interaction):
            return await reply(interaction, "Esto solo funciona en el servidor de DefinitiveRP.")
        member: discord.Member = interaction.user  # type: ignore[assignment]
        ch = interaction.channel
        t = self.store.ticket_by_channel(interaction.channel_id or 0)
        if t is None or t["closed_at"] or not isinstance(ch, discord.TextChannel):
            return await reply(interaction, "Este canal no es un ticket abierto.")
        if member.id != t["user_id"] and not is_staff(self, member):
            return await reply(interaction, "Solo quien abrió el ticket o el staff pueden cerrarlo.")
        if not self.store.close_ticket(t["id"], member.id):
            return await reply(interaction, "Este ticket ya se está cerrando.")
        await interaction.response.send_message("🔒 Cerrando el ticket y guardando la transcripción…",
                                                allowed_mentions=NO_PINGS)
        label = TICKET_TYPES.get(t["category"], (t["category"],))[0]
        lines = []
        async for m in ch.history(limit=None, oldest_first=True):
            text = m.content or ""
            for emb in m.embeds:
                text += " " + " | ".join(x for x in (emb.title, emb.description) if x)
            lines.append(LogLine(m.created_at, f"{m.author} ({m.author.id})", text.strip(),
                                 tuple(a.url for a in m.attachments)))
        header = [f"Ticket #{t['id']:04d} · {label}", f"Asunto: {t['subject']}",
                  f"Abierto por: {t['user_id']} el {t['opened_at']}",
                  f"Cerrado por: {member} ({member.id}) el {utcnow().isoformat()}"]
        data = transcript(header, lines).encode("utf-8")
        fname = f"ticket-{t['id']:04d}.txt"
        ok = await self.log_to(
            member.guild, "log_tickets", C.CH_LOG_TICKETS,
            content=f"🔒 Ticket #{t['id']:04d} · {label} · de <@{t['user_id']}> · cerrado por {member.mention}",
            file=discord.File(io.BytesIO(data), filename=fname))
        if not ok:
            await ch.send("⚠️ No he podido guardar la transcripción en el registro: el canal no se borra. "
                          "El staff puede borrarlo a mano.")
            return
        owner = member.guild.get_member(t["user_id"])
        if owner:
            try:
                await owner.send(f"Tu ticket #{t['id']:04d} ({label}) se ha cerrado. Te dejo la conversación.",
                                 file=discord.File(io.BytesIO(data), filename=fname))
            except discord.HTTPException:
                pass  # mensajes privados desactivados
        log.info("Ticket %d cerrado por %s", t["id"], member.id)
        await asyncio.sleep(5)
        try:
            await ch.delete(reason=f"Ticket #{t['id']} cerrado por {member.id}")
        except discord.HTTPException:
            log.exception("No he podido borrar el canal del ticket %d", t["id"])

    # ---------- /setup ----------
    async def ensure_role(self, guild: discord.Guild, key: str, name: str, color: discord.Color,
                          hoist: bool, done: list[str]) -> discord.Role:
        role = self.role(guild, key, name)
        if role is None:
            role = await guild.create_role(name=name, permissions=discord.Permissions.none(), color=color,
                                           hoist=hoist, mentionable=False, reason="/setup de DefinitiveRP")
            done.append(f"creado el rol **{name}**")
        self.store.set(f"role:{key}", str(role.id))
        return role

    async def ensure_category(self, guild: discord.Guild, key: str, name: str, overwrites: dict,
                              done: list[str]) -> discord.CategoryChannel:
        cid = self.store.get(f"ch:{key}")
        cat = guild.get_channel(int(cid)) if cid else None
        if not isinstance(cat, discord.CategoryChannel):
            cat = discord.utils.get(guild.categories, name=name)
        if cat is None:
            cat = await guild.create_category(name, overwrites=overwrites, reason="/setup de DefinitiveRP")
            done.append(f"creada la categoría **{name}**")
        self.store.set(f"ch:{key}", str(cat.id))
        return cat

    async def ensure_text(self, guild: discord.Guild, key: str, name: str, category: discord.CategoryChannel,
                          overwrites: dict, topic: str, done: list[str]) -> discord.TextChannel:
        cid = self.store.get(f"ch:{key}")
        ch = guild.get_channel(int(cid)) if cid else None
        if not isinstance(ch, discord.TextChannel):
            ch = discord.utils.get(guild.text_channels, name=name)
        if ch is None:
            ch = await guild.create_text_channel(name, category=category, overwrites=overwrites, topic=topic,
                                                 reason="/setup de DefinitiveRP")
            done.append(f"creado {ch.mention}")
        self.store.set(f"ch:{key}", str(ch.id))
        return ch

    async def publish_text(self, ch: discord.TextChannel, key: str, chunks: list[str]) -> None:
        """Publica (o actualiza) un documento largo troceado en varios mensajes."""
        old = json.loads(self.store.get(f"msgs:{key}") or "[]")
        if len(old) == len(chunks):
            try:
                for mid, text in zip(old, chunks):
                    msg = await ch.fetch_message(int(mid))
                    if msg.content != text:
                        await msg.edit(content=text, allowed_mentions=NO_PINGS)
                return
            except discord.NotFound:
                pass
        for mid in old:
            try:
                await (await ch.fetch_message(int(mid))).delete()
            except discord.HTTPException:
                pass
        new = []
        for text in chunks:
            new.append((await ch.send(text, allowed_mentions=NO_PINGS, suppress_embeds=True)).id)
        self.store.set(f"msgs:{key}", json.dumps(new))

    async def publish_panel(self, ch: discord.TextChannel, key: str, embed: discord.Embed,
                            view: discord.ui.View) -> None:
        mid = self.store.get(f"panel:{key}")
        if mid:
            try:
                msg = await ch.fetch_message(int(mid))
                await msg.edit(embed=embed, view=view)
                return
            except discord.NotFound:
                pass
        msg = await ch.send(embed=embed, view=view, allowed_mentions=NO_PINGS)
        self.store.set(f"panel:{key}", str(msg.id))

    async def run_setup(self, guild: discord.Guild) -> list[str]:
        done: list[str] = []
        staff = await self.ensure_role(guild, "staff", C.ROLE_STAFF, discord.Color.orange(), True, done)
        wl = await self.ensure_role(guild, "whitelist", C.ROLE_WHITELIST, discord.Color.green(), False, done)
        me = guild.me
        bot_ow = discord.PermissionOverwrite(view_channel=True, send_messages=True, embed_links=True,
                                             attach_files=True, read_message_history=True)
        read_only = discord.PermissionOverwrite(view_channel=True, send_messages=False, add_reactions=False,
                                                create_public_threads=False, create_private_threads=False,
                                                send_messages_in_threads=False)
        hidden = discord.PermissionOverwrite(view_channel=False)
        staff_ow = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True,
                                               attach_files=True)
        public = {guild.default_role: read_only, me: bot_ow}
        private = {guild.default_role: hidden, me: bot_ow, staff: staff_ow}

        info = await self.ensure_category(guild, "cat_info", C.CAT_INFO, public, done)
        normativa = await self.ensure_text(guild, "normativa", C.CH_NORMATIVA, info, public,
                                           "Normativa del servidor. Léela antes del examen.", done)
        guia = await self.ensure_text(guild, "guia", C.CH_GUIA, info, public,
                                      "Cómo entrar, controles y trabajos.", done)
        wl_ch = await self.ensure_text(guild, "whitelist", C.CH_WHITELIST, info, public,
                                       "Examen de whitelist.", done)
        soporte = await self.ensure_text(guild, "soporte", C.CH_SOPORTE, info, public,
                                         "Abre un ticket para hablar con el staff.", done)
        await self.ensure_category(guild, "cat_tickets", C.CAT_TICKETS, private, done)
        staff_cat = await self.ensure_category(guild, "cat_staff", C.CAT_STAFF, private, done)
        await self.ensure_text(guild, "log_whitelist", C.CH_LOG_WHITELIST, staff_cat, private,
                               "Resultados del examen de whitelist.", done)
        await self.ensure_text(guild, "log_tickets", C.CH_LOG_TICKETS, staff_cat, private,
                               "Transcripciones de los tickets cerrados.", done)

        docs = self.cfg.community_dir
        await self.publish_text(normativa, "normativa",
                                split_markdown((docs / "NORMATIVA.md").read_text(encoding="utf-8")))
        await self.publish_text(guia, "guia", split_markdown((docs / "GUIA_NUEVOS.md").read_text(encoding="utf-8")))
        ec = self.exam_cfg
        exam_embed = discord.Embed(
            title="📝 Examen de whitelist",
            description=(f"Para jugar en DefinitiveRP hay que aprobar un examen sobre la {normativa.mention}.\n\n"
                         f"• **{ec.preguntas} preguntas** tipo test, elegidas al azar entre más de "
                         f"{len(self.bank) // 10 * 10}: cada examen es distinto.\n"
                         f"• Apruebas con **{ec.aprobado} aciertos**. Tienes **{ec.minutos_limite} minutos**.\n"
                         f"• Si suspendes, puedes repetirlo a las **{ec.horas_espera} horas**.\n\n"
                         "Al aprobar recibes el rol **Whitelist** y ya puedes entrar al servidor."),
            color=BRAND)
        await self.publish_panel(wl_ch, "exam", exam_embed, ExamPanel(self))
        tickets_embed = discord.Embed(
            title="🎫 Soporte",
            description="Elige el tipo de ticket. Se abrirá un canal privado entre tú y el staff.\n\n" +
                        "\n".join(f"{emoji} **{label}**: {desc}" for label, emoji, desc in TICKET_TYPES.values()),
            color=BRAND)
        await self.publish_panel(soporte, "tickets", tickets_embed, TicketPanel(self))

        if wl.position >= me.top_role.position:
            done.append("⚠️ **Sube el rol del bot por encima de «Whitelist»** (Ajustes del servidor → Roles), "
                        "o no podrá dar la whitelist")
        return done


# ---------- vistas ----------
class ExamPanel(discord.ui.View):
    def __init__(self, bot: DefinitiveBot):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Hacer el examen", emoji="📝", style=discord.ButtonStyle.primary,
                       custom_id="dr:exam:start")
    async def start(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await self.bot.start_exam(interaction)


class QuestionView(discord.ui.View):
    def __init__(self, bot: DefinitiveBot, session: ExamSession):
        remaining = (session.deadline - utcnow()).total_seconds()
        super().__init__(timeout=max(1.0, remaining))
        self.bot, self.session, self.q_index = bot, session, session.index
        for i in range(len(session.current.opciones)):
            b = discord.ui.Button(label=LETTERS[i], style=discord.ButtonStyle.secondary,
                                  custom_id=f"dr:exam:{session.attempt_id}:{self.q_index}:{i}")
            b.callback = self._make_callback(i)
            self.add_item(b)

    def _make_callback(self, option: int):
        async def callback(interaction: discord.Interaction) -> None:
            bot, s = self.bot, self.bot.sessions.get(interaction.user.id)
            if s is None or s is not self.session:
                return await interaction.response.edit_message(
                    content="Este examen ya no está activo.", embed=None, view=None)
            if s.expired(utcnow()):
                await bot.expire(s, interaction.guild)
                return await interaction.response.edit_message(
                    content="⏱️ Se acabó el tiempo: el examen cuenta como no aprobado.", embed=None, view=None)
            if not s.answer(self.q_index, option):
                return await reply(interaction, "Esa pregunta ya está respondida.")
            self.stop()
            if s.finished:
                await bot.finish_exam(interaction, s)
            else:
                await interaction.response.edit_message(embed=bot.question_embed(s), view=QuestionView(bot, s))
        return callback

    async def on_timeout(self) -> None:
        s = self.bot.sessions.get(self.session.user_id)
        if s is self.session and not s.finished and s.index == self.q_index:
            await self.bot.expire(s, self.bot.get_guild(self.bot.cfg.guild_id))


class TicketPanel(discord.ui.View):
    def __init__(self, bot: DefinitiveBot):
        super().__init__(timeout=None)
        self.bot = bot
        for kind, (label, emoji, _) in TICKET_TYPES.items():
            b = discord.ui.Button(label=label, emoji=emoji, style=discord.ButtonStyle.secondary,
                                  custom_id=f"dr:ticket:open:{kind}")
            b.callback = self._make_callback(kind)
            self.add_item(b)

    def _make_callback(self, kind: str):
        async def callback(interaction: discord.Interaction) -> None:
            if not self.bot.in_home(interaction):
                return await reply(interaction, "Esto solo funciona en el servidor de DefinitiveRP.")
            if self.bot.store.open_tickets_of(interaction.user.id) >= C.MAX_OPEN_TICKETS_PER_USER:
                return await reply(interaction, "Ya tienes demasiados tickets abiertos. Cierra alguno antes.")
            await interaction.response.send_modal(TicketModal(self.bot, kind))
        return callback


class TicketModal(discord.ui.Modal):
    def __init__(self, bot: DefinitiveBot, kind: str):
        super().__init__(title=f"Nuevo ticket: {TICKET_TYPES[kind][0]}"[:45], timeout=900)
        self.bot, self.kind = bot, kind
        self.subject = discord.ui.TextInput(label="Asunto", max_length=100)
        self.detail = discord.ui.TextInput(label="Cuéntanos qué pasa", style=discord.TextStyle.paragraph,
                                           max_length=1500)
        self.add_item(self.subject)
        self.add_item(self.detail)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.bot.open_ticket(interaction, self.kind, self.subject.value.strip(), self.detail.value.strip())


class TicketControls(discord.ui.View):
    def __init__(self, bot: DefinitiveBot):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Cerrar ticket", emoji="🔒", style=discord.ButtonStyle.danger,
                       custom_id="dr:ticket:close")
    async def close(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await self.bot.close_ticket(interaction)


# ---------- comandos ----------
@app_commands.command(name="setup", description="Crea o actualiza roles, canales, normativa y paneles")
@app_commands.default_permissions(administrator=True)
@app_commands.guild_only()
async def setup_command(interaction: discord.Interaction) -> None:
    bot: DefinitiveBot = interaction.client  # type: ignore[assignment]
    if not isinstance(interaction.user, discord.Member) or not interaction.user.guild_permissions.administrator:
        return await reply(interaction, "Solo un administrador puede usar /setup.")
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        done = await bot.run_setup(interaction.user.guild)
    except discord.Forbidden:
        log.exception("/setup sin permisos")
        return await reply(interaction, "Me faltan permisos (Gestionar roles y Gestionar canales).")
    wl = bot.role(interaction.user.guild, "whitelist", C.ROLE_WHITELIST)
    summary = "\n".join(f"• {d}" for d in done) or "• Todo estaba ya creado; normativa y paneles actualizados."
    await reply(interaction, f"**/setup terminado**\n{summary}\n\n"
                             f"ID del rol Whitelist para txAdmin: `{wl.id if wl else '?'}`\n"
                             "Recuerda dar el rol **Staff** a tu equipo.")


class WhitelistGroup(app_commands.Group):
    def __init__(self):
        super().__init__(name="whitelist", description="Gestión de la whitelist (staff)", guild_only=True)

    async def _change(self, interaction: discord.Interaction, usuario: discord.Member, add: bool, motivo: str):
        bot: DefinitiveBot = interaction.client  # type: ignore[assignment]
        wl = bot.role(usuario.guild, "whitelist", C.ROLE_WHITELIST)
        if wl is None:
            return await reply(interaction, "No existe el rol Whitelist: usa /setup.")
        reason = f"{'Dada' if add else 'Quitada'} por {interaction.user.id}: {motivo}"[:500]
        try:
            await (usuario.add_roles if add else usuario.remove_roles)(wl, reason=reason)
        except discord.HTTPException:
            return await reply(interaction, "No he podido cambiar el rol (¿jerarquía de roles?).")
        verb = "dado" if add else "quitado"
        await bot.log_to(usuario.guild, "log_whitelist", C.CH_LOG_WHITELIST,
                         content=f"🛡️ {interaction.user.mention} ha {verb} la whitelist a {usuario.mention}: {motivo}")
        await reply(interaction, f"Whitelist {'dada a' if add else 'quitada a'} {usuario.mention}.")

    @app_commands.command(name="dar", description="Da la whitelist a un usuario sin examen")
    @app_commands.describe(usuario="Usuario", motivo="Por qué")
    @staff_only()
    async def dar(self, interaction: discord.Interaction, usuario: discord.Member, motivo: str) -> None:
        await self._change(interaction, usuario, True, motivo)

    @app_commands.command(name="quitar", description="Quita la whitelist a un usuario")
    @app_commands.describe(usuario="Usuario", motivo="Por qué")
    @staff_only()
    async def quitar(self, interaction: discord.Interaction, usuario: discord.Member, motivo: str) -> None:
        await self._change(interaction, usuario, False, motivo)


class ExamenGroup(app_commands.Group):
    def __init__(self):
        super().__init__(name="examen", description="Examen de whitelist (staff)", guild_only=True)

    @app_commands.command(name="estado", description="Últimos intentos de examen de un usuario")
    @staff_only()
    async def estado(self, interaction: discord.Interaction, usuario: discord.Member) -> None:
        bot: DefinitiveBot = interaction.client  # type: ignore[assignment]
        rows = bot.store.attempts(usuario.id)
        if not rows:
            return await reply(interaction, f"{usuario.mention} no ha hecho el examen.")
        lines = []
        for r in rows:
            parts = [r["started_at"][:16].replace("T", " ") + " UTC", r["status"]]
            if r["score"] is not None:
                parts.append(f"{r['score']}/{r['total']}")
            if r["ignored"]:
                parts.append("espera anulada")
            lines.append("• " + " · ".join(parts))
        until = cooldown_until(bot.store.last_failure(usuario.id), bot.exam_cfg.horas_espera)
        wait = (f"\nPodrá repetir {discord.utils.format_dt(until, 'R')}." if until and until > utcnow() else "")
        await reply(interaction, f"Intentos de {usuario.mention}:\n" + "\n".join(lines) + wait)

    @app_commands.command(name="reiniciar", description="Anula la espera de 24 h de un usuario")
    @staff_only()
    async def reiniciar(self, interaction: discord.Interaction, usuario: discord.Member) -> None:
        bot: DefinitiveBot = interaction.client  # type: ignore[assignment]
        s = bot.sessions.pop(usuario.id, None)
        if s:
            bot.store.finish_attempt(s.attempt_id, None, "interrumpido")
        n = bot.store.reset_cooldown(usuario.id)
        await bot.log_to(usuario.guild, "log_whitelist", C.CH_LOG_WHITELIST,
                         content=f"🔄 {interaction.user.mention} ha anulado la espera del examen de {usuario.mention}")
        await reply(interaction, f"Espera anulada para {usuario.mention} ({n} intento(s) suspendido(s)).")


class TicketGroup(app_commands.Group):
    def __init__(self):
        super().__init__(name="ticket", description="Tickets de soporte", guild_only=True)

    @app_commands.command(name="cerrar", description="Cierra este ticket")
    async def cerrar(self, interaction: discord.Interaction) -> None:
        await interaction.client.close_ticket(interaction)  # type: ignore[attr-defined]

    @app_commands.command(name="agregar", description="Añade a otra persona a este ticket (staff)")
    @staff_only()
    async def agregar(self, interaction: discord.Interaction, usuario: discord.Member) -> None:
        bot: DefinitiveBot = interaction.client  # type: ignore[assignment]
        t = bot.store.ticket_by_channel(interaction.channel_id or 0)
        ch = interaction.channel
        if t is None or t["closed_at"] or not isinstance(ch, discord.TextChannel):
            return await reply(interaction, "Este canal no es un ticket abierto.")
        await ch.set_permissions(usuario, view_channel=True, send_messages=True, attach_files=True,
                                 read_message_history=True, reason=f"Añadido por {interaction.user.id}")
        await interaction.response.send_message(f"{usuario.mention} se ha unido al ticket.",
                                                allowed_mentions=discord.AllowedMentions(users=[usuario]))

