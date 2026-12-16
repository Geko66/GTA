"""Utilidades de texto sin dependencias de Discord: trocear Markdown, nombres de canal y transcripciones."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime

DISCORD_LIMIT = 2000


def strip_comments(md: str) -> str:
    return re.sub(r"<!--.*?-->\s*", "", md, flags=re.S).strip()


def split_markdown(md: str, limit: int = DISCORD_LIMIT) -> list[str]:
    """Trocea en mensajes de como mucho `limit` caracteres, cortando antes de los títulos y,
    si un apartado no cabe, entre párrafos o líneas."""
    md = strip_comments(md)
    sections = [s.strip() for s in re.split(r"\n(?=#{1,3} )", md) if s.strip()]
    chunks: list[str] = []
    for sec in sections:
        for piece in _fit(sec, limit):
            if chunks and len(chunks[-1]) + 2 + len(piece) <= limit and not piece.startswith("## "):
                chunks[-1] += "\n\n" + piece
            else:
                chunks.append(piece)
    return chunks


def _fit(text: str, limit: int) -> list[str]:
    if len(text) <= limit:
        return [text]
    out: list[str] = []
    cur = ""
    for sep, parts in (("\n\n", text.split("\n\n")),):
        for part in parts:
            for line in ([part] if len(part) <= limit else _hard_split(part, limit)):
                if cur and len(cur) + len(sep) + len(line) > limit:
                    out.append(cur)
                    cur = line
                else:
                    cur = f"{cur}{sep}{line}" if cur else line
    if cur:
        out.append(cur)
    return out


def _hard_split(text: str, limit: int) -> list[str]:
    lines, out, cur = text.split("\n"), [], ""
    for line in lines:
        while len(line) > limit:
            out.append(line[:limit])
            line = line[limit:]
        if cur and len(cur) + 1 + len(line) > limit:
            out.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    if cur:
        out.append(cur)
    return out


def channel_slug(name: str, max_len: int = 20) -> str:
    """Nombre seguro para un canal de Discord: minúsculas ASCII, números y guiones."""
    ascii_ = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_).strip("-")
    return slug[:max_len].strip("-") or "usuario"


def ticket_channel_name(number: int, category: str, username: str) -> str:
    return f"ticket-{number:04d}-{channel_slug(category, 12)}-{channel_slug(username)}"


@dataclass(frozen=True)
class LogLine:
    when: datetime
    author: str
    content: str
    attachments: tuple[str, ...] = ()


def transcript(header: list[str], lines: list[LogLine]) -> str:
    out = [*header, "=" * 60]
    for ln in lines:
        stamp = ln.when.strftime("%Y-%m-%d %H:%M UTC")
        body = ln.content if ln.content else ""
        for url in ln.attachments:
            body += f"\n    [adjunto] {url}"
        out.append(f"[{stamp}] {ln.author}: {body}".rstrip())
    return "\n".join(out) + "\n"
