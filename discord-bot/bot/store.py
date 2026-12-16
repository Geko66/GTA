"""Registro persistente en SQLite: intentos de examen, tickets y ajustes del servidor."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    score INTEGER,
    total INTEGER NOT NULL,
    questions TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (status IN
        ('en_curso', 'aprobado', 'suspendido', 'caducado', 'interrumpido')),
    ignored INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS attempts_user ON attempts (user_id);
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    category TEXT NOT NULL,
    subject TEXT NOT NULL,
    channel_id INTEGER UNIQUE,
    opened_at TEXT NOT NULL,
    closed_at TEXT,
    closed_by INTEGER
);
CREATE INDEX IF NOT EXISTS tickets_user ON tickets (user_id);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

FAILED = ("suspendido", "caducado")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _dt(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


class Store:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    # --- examen ---
    def start_attempt(self, user_id: int, question_ids: list[str], now: datetime | None = None) -> int:
        cur = self.db.execute(
            "INSERT INTO attempts (user_id, started_at, total, questions, status) VALUES (?, ?, ?, ?, 'en_curso')",
            (user_id, _iso(now or utcnow()), len(question_ids), ",".join(question_ids)))
        self.db.commit()
        return int(cur.lastrowid)

    def last_questions(self, user_id: int) -> set[str]:
        """Preguntas del último intento terminado del usuario (para no repetirlas en el siguiente)."""
        row = self.db.execute(
            "SELECT questions FROM attempts WHERE user_id = ? AND status != 'en_curso' ORDER BY id DESC LIMIT 1",
            (user_id,)).fetchone()
        return {q for q in row[0].split(",") if q} if row else set()

    def finish_attempt(self, attempt_id: int, score: int | None, status: str, now: datetime | None = None) -> None:
        if status not in ("aprobado", "suspendido", "caducado", "interrumpido"):
            raise ValueError(status)
        self.db.execute(
            "UPDATE attempts SET finished_at = ?, score = ?, status = ? WHERE id = ? AND status = 'en_curso'",
            (_iso(now or utcnow()), score, status, attempt_id))
        self.db.commit()

    def last_failure(self, user_id: int) -> datetime | None:
        row = self.db.execute(
            "SELECT MAX(finished_at) FROM attempts WHERE user_id = ? AND ignored = 0 AND status IN (?, ?)",
            (user_id, *FAILED)).fetchone()
        return _dt(row[0])

    def reset_cooldown(self, user_id: int) -> int:
        cur = self.db.execute(
            "UPDATE attempts SET ignored = 1 WHERE user_id = ? AND ignored = 0 AND status IN (?, ?)",
            (user_id, *FAILED))
        self.db.commit()
        return cur.rowcount

    def attempts(self, user_id: int, limit: int = 10) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM attempts WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, limit)).fetchall()

    def interrupt_running(self, now: datetime | None = None) -> int:
        """Al arrancar: los exámenes que quedaron a medias (reinicio del bot) no cuentan como suspenso."""
        cur = self.db.execute(
            "UPDATE attempts SET status = 'interrumpido', finished_at = ? WHERE status = 'en_curso'",
            (_iso(now or utcnow()),))
        self.db.commit()
        return cur.rowcount

    # --- tickets ---
    def open_ticket(self, user_id: int, category: str, subject: str, now: datetime | None = None) -> int:
        cur = self.db.execute(
            "INSERT INTO tickets (user_id, category, subject, opened_at) VALUES (?, ?, ?, ?)",
            (user_id, category, subject, _iso(now or utcnow())))
        self.db.commit()
        return int(cur.lastrowid)

    def set_ticket_channel(self, ticket_id: int, channel_id: int) -> None:
        self.db.execute("UPDATE tickets SET channel_id = ? WHERE id = ?", (channel_id, ticket_id))
        self.db.commit()

    def drop_ticket(self, ticket_id: int) -> None:
        """Deshace un ticket cuyo canal no se pudo crear."""
        self.db.execute("DELETE FROM tickets WHERE id = ? AND channel_id IS NULL", (ticket_id,))
        self.db.commit()

    def ticket_by_channel(self, channel_id: int) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM tickets WHERE channel_id = ?", (channel_id,)).fetchone()

    def open_tickets_of(self, user_id: int) -> int:
        return self.db.execute(
            "SELECT COUNT(*) FROM tickets WHERE user_id = ? AND closed_at IS NULL", (user_id,)).fetchone()[0]

    def close_ticket(self, ticket_id: int, closed_by: int, now: datetime | None = None) -> bool:
        cur = self.db.execute(
            "UPDATE tickets SET closed_at = ?, closed_by = ? WHERE id = ? AND closed_at IS NULL",
            (_iso(now or utcnow()), closed_by, ticket_id))
        self.db.commit()
        return cur.rowcount == 1

    # --- ajustes (IDs de canales, roles y mensajes creados por /setup) ---
    def get(self, key: str) -> str | None:
        row = self.db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def set(self, key: str, value: str) -> None:
        self.db.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value))
        self.db.commit()
