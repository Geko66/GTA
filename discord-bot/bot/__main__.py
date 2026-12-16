"""Arranque:  python -m bot            (conecta a Discord)
            python -m bot --check    (solo comprueba configuración, normativa y banco; sin red ni token)"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from .exam import load_bank
from .text import split_markdown


def check(community_dir: Path) -> int:
    exam_cfg, bank = load_bank(community_dir / "examen" / "preguntas.json")
    normativa = split_markdown((community_dir / "NORMATIVA.md").read_text(encoding="utf-8"))
    guia = split_markdown((community_dir / "GUIA_NUEVOS.md").read_text(encoding="utf-8"))
    print(f"Banco: {len(bank)} preguntas; examen de {exam_cfg.preguntas}, aprueba con {exam_cfg.aprobado}, "
          f"{exam_cfg.minutos_limite} min, espera {exam_cfg.horas_espera} h")
    print(f"Normativa: {len(normativa)} mensajes; guía: {len(guia)} mensajes")
    return 0


def main() -> int:
    if "--check" in sys.argv:
        here = Path(__file__).resolve().parent.parent
        return check(Path(os.environ.get("BOT_COMMUNITY_DIR", here.parent / "comunidad")))
    import discord

    from .app import DefinitiveBot
    from .config import Config
    from .store import Store

    discord.utils.setup_logging(level=logging.INFO)
    cfg = Config.from_env()
    exam_cfg, bank = load_bank(cfg.community_dir / "examen" / "preguntas.json")
    store = Store(cfg.data_dir / "bot.sqlite3")
    DefinitiveBot(cfg, store, exam_cfg, bank).run(cfg.token, log_handler=None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
