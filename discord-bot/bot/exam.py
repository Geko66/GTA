"""Lógica del examen de whitelist, sin dependencias de Discord."""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path


@dataclass(frozen=True)
class Question:
    id: str
    categoria: str
    norma: str
    pregunta: str
    opciones: tuple[str, ...]
    correcta: int
    explicacion: str


@dataclass(frozen=True)
class ExamConfig:
    preguntas: int
    aprobado: int
    horas_espera: int
    minutos_limite: int
    barajar: bool
    no_repetir: bool = True


@dataclass(frozen=True)
class Presented:
    """Una pregunta tal como se muestra: opciones ya barajadas y posición de la correcta."""
    qid: str
    norma: str
    pregunta: str
    opciones: tuple[str, ...]
    correcta: int


def load_bank(path: Path) -> tuple[ExamConfig, list[Question]]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    c = data["config"]
    cfg = ExamConfig(
        preguntas=int(c["preguntas_por_examen"]),
        aprobado=int(c["aciertos_para_aprobar"]),
        horas_espera=int(c["horas_de_espera_si_suspende"]),
        minutos_limite=int(c.get("minutos_para_terminar", 15)),
        barajar=bool(c.get("barajar_opciones", True)),
        no_repetir=bool(c.get("no_repetir_preguntas_del_intento_anterior", True)),
    )
    qs: list[Question] = []
    seen: set[str] = set()
    for raw in data["preguntas"]:
        q = Question(
            id=str(raw["id"]), categoria=str(raw["categoria"]), norma=str(raw["norma"]),
            pregunta=str(raw["pregunta"]), opciones=tuple(str(o) for o in raw["opciones"]),
            correcta=int(raw["correcta"]), explicacion=str(raw["explicacion"]),
        )
        if q.id in seen:
            raise ValueError(f"id de pregunta repetido: {q.id}")
        if len(q.opciones) < 2 or not 0 <= q.correcta < len(q.opciones):
            raise ValueError(f"{q.id}: opciones o respuesta correcta no válidas")
        seen.add(q.id)
        qs.append(q)
    if not 0 < cfg.aprobado <= cfg.preguntas <= len(qs):
        raise ValueError("configuración del examen incoherente con el banco de preguntas")
    if cfg.horas_espera < 0 or cfg.minutos_limite <= 0:
        raise ValueError("tiempos del examen no válidos")
    return cfg, qs


def pick_questions(bank: list[Question], n: int, avoid: set[str], rng: random.Random) -> list[Question]:
    """Elige n preguntas al azar: primero una de cada categoría (en orden aleatorio) para que el examen
    toque toda la normativa, y el resto al azar. Evita las de `avoid` (intento anterior) si quedan bastantes."""
    pool = [q for q in bank if q.id not in avoid]
    if len(pool) < n:
        pool = list(bank)
    by_cat: dict[str, list[Question]] = {}
    for q in pool:
        by_cat.setdefault(q.categoria, []).append(q)
    cats = list(by_cat)
    rng.shuffle(cats)
    chosen = [rng.choice(by_cat[c]) for c in cats[:n]]
    taken = {q.id for q in chosen}
    rest = [q for q in pool if q.id not in taken]
    chosen += rng.sample(rest, n - len(chosen))
    rng.shuffle(chosen)
    return chosen


def build_exam(bank: list[Question], cfg: ExamConfig, rng: random.Random | None = None,
               avoid: set[str] | None = None) -> list[Presented]:
    rng = rng or random.SystemRandom()
    chosen = pick_questions(bank, cfg.preguntas, avoid or set(), rng)
    out = []
    for q in chosen:
        order = list(range(len(q.opciones)))
        if cfg.barajar:
            rng.shuffle(order)
        out.append(Presented(
            qid=q.id, norma=q.norma, pregunta=q.pregunta,
            opciones=tuple(q.opciones[i] for i in order), correcta=order.index(q.correcta),
        ))
    return out


@dataclass
class ExamSession:
    user_id: int
    attempt_id: int
    questions: list[Presented]
    started_at: datetime
    deadline: datetime
    answers: list[int] = field(default_factory=list)

    @property
    def index(self) -> int:
        return len(self.answers)

    @property
    def finished(self) -> bool:
        return len(self.answers) >= len(self.questions)

    @property
    def current(self) -> Presented:
        return self.questions[self.index]

    def expired(self, now: datetime) -> bool:
        return now >= self.deadline

    def answer(self, q_index: int, option: int) -> bool:
        """Registra la respuesta a la pregunta q_index. Devuelve False si no es la pregunta actual
        (botón antiguo o pulsado dos veces) o la opción no existe."""
        if self.finished or q_index != self.index or not 0 <= option < len(self.current.opciones):
            return False
        self.answers.append(option)
        return True

    @property
    def score(self) -> int:
        return sum(1 for q, a in zip(self.questions, self.answers) if a == q.correcta)

    def normas_a_repasar(self) -> list[str]:
        fallos = {q.norma for q, a in zip(self.questions, self.answers) if a != q.correcta}
        return sorted(fallos, key=lambda s: tuple(int(p) for p in s.split(".")))


def cooldown_until(last_fail: datetime | None, hours: int) -> datetime | None:
    """Momento a partir del cual se puede repetir el examen, o None si no hay espera."""
    return None if last_fail is None else last_fail + timedelta(hours=hours)
