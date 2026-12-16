"""Configuración leída de variables de entorno. El token nunca se registra ni se muestra."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# Nombres de roles y canales que crea /setup (se buscan por nombre: /setup es idempotente).
ROLE_STAFF = "Staff"
ROLE_WHITELIST = "Whitelist"
CAT_INFO = "DefinitiveRP"
CAT_TICKETS = "Tickets"
CAT_STAFF = "Staff"
CH_NORMATIVA = "normativa"
CH_GUIA = "guia-nuevos"
CH_WHITELIST = "whitelist"
CH_SOPORTE = "soporte"
CH_LOG_WHITELIST = "registro-whitelist"
CH_LOG_TICKETS = "registro-tickets"

MAX_OPEN_TICKETS_PER_USER = 2


@dataclass(frozen=True)
class Config:
    token: str = field(repr=False)
    guild_id: int
    data_dir: Path
    community_dir: Path

    @classmethod
    def from_env(cls) -> "Config":
        token = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
        if not token:
            raise SystemExit("Falta DISCORD_BOT_TOKEN en el entorno")
        guild = os.environ.get("DISCORD_GUILD_ID", "").strip()
        if not guild.isdigit():
            raise SystemExit("DISCORD_GUILD_ID debe ser el ID numérico del servidor de Discord")
        here = Path(__file__).resolve().parent.parent
        return cls(
            token=token,
            guild_id=int(guild),
            data_dir=Path(os.environ.get("BOT_DATA_DIR", here / "data")),
            community_dir=Path(os.environ.get("BOT_COMMUNITY_DIR", here.parent / "comunidad")),
        )
