import random
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from bot.exam import ExamConfig, ExamSession, Question, build_exam, cooldown_until, load_bank, pick_questions
from bot.store import Store
from bot.text import LogLine, channel_slug, split_markdown, strip_comments, ticket_channel_name, transcript

COMMUNITY = Path(__file__).resolve().parents[2] / "comunidad"
BANK = COMMUNITY / "examen" / "preguntas.json"
T0 = datetime(2026, 12, 16, 18, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def bank():
    return load_bank(BANK)


# ---------- banco y examen ----------
def test_real_bank_loads_with_100_plus(bank):
    cfg, qs = bank
    assert len(qs) >= 100
    assert (cfg.preguntas, cfg.aprobado, cfg.horas_espera, cfg.minutos_limite) == (10, 8, 24, 15)
    assert cfg.no_repetir


def test_exam_has_unique_questions_and_keeps_correct_answer(bank):
    cfg, qs = bank
    by_id = {q.id: q for q in qs}
    for seed in range(50):
        exam = build_exam(qs, cfg, random.Random(seed))
        assert len(exam) == cfg.preguntas
        assert len({p.qid for p in exam}) == cfg.preguntas
        for p in exam:
            orig = by_id[p.qid]
            assert p.opciones[p.correcta] == orig.opciones[orig.correcta]
            assert sorted(p.opciones) == sorted(orig.opciones)


def test_exam_covers_every_category(bank):
    cfg, qs = bank
    cats = {q.categoria for q in qs}
    assert len(cats) <= cfg.preguntas
    for seed in range(30):
        exam = build_exam(qs, cfg, random.Random(seed))
        by_id = {q.id: q for q in qs}
        assert {by_id[p.qid].categoria for p in exam} == cats


def test_exams_vary_and_options_are_shuffled(bank):
    cfg, qs = bank
    sets = {frozenset(p.qid for p in build_exam(qs, cfg, random.Random(s))) for s in range(20)}
    assert len(sets) == 20
    positions = Counter(p.correcta for s in range(40) for p in build_exam(qs, cfg, random.Random(s)))
    assert all(positions[i] > 40 for i in range(4))


def test_previous_questions_are_avoided(bank):
    cfg, qs = bank
    first = {p.qid for p in build_exam(qs, cfg, random.Random(1))}
    for seed in range(30):
        second = {p.qid for p in build_exam(qs, cfg, random.Random(seed), avoid=first)}
        assert not first & second


def test_avoid_falls_back_when_bank_too_small():
    qs = [Question(f"q{i}", "c", "1.1", f"p{i}", ("a", "b"), 0, "e") for i in range(4)]
    cfg = ExamConfig(3, 2, 24, 15, True)
    picked = pick_questions(qs, 3, {"q0", "q1"}, random.Random(0))
    assert len({q.id for q in picked}) == 3


def test_load_bank_rejects_bad_data(tmp_path):
    bad = tmp_path / "b.json"
    bad.write_text('{"config": {"preguntas_por_examen": 5, "aciertos_para_aprobar": 4, '
                   '"horas_de_espera_si_suspende": 24}, "preguntas": [{"id": "x", "categoria": "c", '
                   '"norma": "1.1", "pregunta": "p", "opciones": ["a", "b"], "correcta": 2, "explicacion": "e"}]}',
                   encoding="utf-8")
    with pytest.raises(ValueError):
        load_bank(bad)


def make_session(bank, n=None):
    cfg, qs = bank
    exam = build_exam(qs, cfg, random.Random(7))
    return ExamSession(1, 1, exam, T0, T0 + timedelta(minutes=15))


def test_session_scoring_and_stale_answers(bank):
    s = make_session(bank)
    assert not s.answer(1, 0)              # no es la pregunta actual
    assert not s.answer(0, 9)              # opción inexistente
    for i, q in enumerate(s.questions):
        right = q.correcta if i < 7 else (q.correcta + 1) % 4
        assert s.answer(i, right)
        assert not s.answer(i, right)      # doble pulsación
    assert s.finished and s.score == 7
    assert s.normas_a_repasar() == sorted({q.norma for q in s.questions[7:]},
                                          key=lambda x: tuple(map(int, x.split("."))))
    assert not s.answer(10, 0)


def test_session_expiry(bank):
    s = make_session(bank)
    assert not s.expired(T0 + timedelta(minutes=14, seconds=59))
    assert s.expired(T0 + timedelta(minutes=15))


def test_cooldown():
    assert cooldown_until(None, 24) is None
    assert cooldown_until(T0, 24) == T0 + timedelta(hours=24)


# ---------- registro ----------
def test_store_attempt_lifecycle():
    st = Store(":memory:")
    a = st.start_attempt(5, ["q1", "q2"], T0)
    assert st.last_failure(5) is None
    assert st.last_questions(5) == set()                     # en curso: no cuenta
    st.finish_attempt(a, 1, "suspendido", T0 + timedelta(minutes=5))
    assert st.last_failure(5) == T0 + timedelta(minutes=5)
    assert st.last_questions(5) == {"q1", "q2"}
    st.finish_attempt(a, 2, "aprobado")                      # ya terminado: no se reescribe
    assert st.attempts(5)[0]["status"] == "suspendido"
    assert st.reset_cooldown(5) == 1
    assert st.last_failure(5) is None
    with pytest.raises(ValueError):
        st.finish_attempt(a, 0, "otro")


def test_store_interrupt_running_does_not_count_as_failure():
    st = Store(":memory:")
    st.start_attempt(5, ["q1"], T0)
    assert st.interrupt_running() == 1
    assert st.last_failure(5) is None
    assert st.attempts(5)[0]["status"] == "interrumpido"


def test_store_tickets():
    st = Store(":memory:")
    t1 = st.open_ticket(9, "soporte", "a", T0)
    t2 = st.open_ticket(9, "reporte", "b", T0)
    assert (t1, t2) == (1, 2) and st.open_tickets_of(9) == 2
    st.set_ticket_channel(t1, 111)
    assert st.ticket_by_channel(111)["id"] == t1
    assert st.close_ticket(t1, 9) and not st.close_ticket(t1, 9)
    assert st.open_tickets_of(9) == 1
    st.drop_ticket(t2)
    assert st.open_tickets_of(9) == 0


def test_store_settings_and_file(tmp_path):
    st = Store(tmp_path / "sub" / "bot.sqlite3")
    st.set("k", "1")
    st.set("k", "2")
    st.close()
    assert Store(tmp_path / "sub" / "bot.sqlite3").get("k") == "2"


# ---------- textos ----------
def test_split_real_normativa_within_limit_and_lossless():
    md = (COMMUNITY / "NORMATIVA.md").read_text(encoding="utf-8")
    chunks = split_markdown(md)
    assert all(len(c) <= 2000 for c in chunks)
    assert "<!--" not in "".join(chunks)
    norm = lambda s: "".join(s.split())
    assert norm("".join(chunks)) == norm(strip_comments(md))


def test_split_huge_paragraph():
    md = "## T\n\n" + ("palabra " * 1000)
    chunks = split_markdown(md, limit=500)
    assert all(len(c) <= 500 for c in chunks)
    assert "".join(chunks).replace("\n", "").replace(" ", "") == md.replace("\n", "").replace(" ", "")


def test_channel_names():
    assert channel_slug("José Ñúñez!!") == "jose-nunez"
    assert channel_slug("💀💀") == "usuario"
    name = ticket_channel_name(7, "apelacion", "Isma_99")
    assert name == "ticket-0007-apelacion-isma-99"
    assert len(ticket_channel_name(123456, "x" * 50, "y" * 50)) <= 100


def test_transcript():
    out = transcript(["Ticket #0001"], [LogLine(T0, "a (1)", "hola", ("https://x/y.png",)),
                                         LogLine(T0, "b (2)", "")])
    assert "Ticket #0001" in out and "[2026-12-16 18:00 UTC] a (1): hola" in out
    assert "[adjunto] https://x/y.png" in out and out.endswith("\n")
