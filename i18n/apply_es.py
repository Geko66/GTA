#!/usr/bin/env python3
"""Aplica la traducción al español a un servidor Qbox desplegado con txAdmin.

Hace tres cosas:
  1. Pone el idioma en español en ox.cfg y server.cfg (ox:locale, qb_locale,
     illenium-appearance:locale).
  2. Copia los es.json de i18n/locales/ a los recursos que no traen español.
  3. Traduce los textos que algunos recursos tienen escritos en el código
     (carreras, marcador, minijuegos, menú de clima, teléfono NPWD...).

Es idempotente: lo ya traducido se deja como está. Si un recurso se actualizó y
alguna cadena ya no existe, ese archivo NO se modifica y se avisa (nada a medias).
Antes de modificar un archivo guarda el original en <servidor>/i18n-backup/.

Uso, desde la raíz del repositorio en la máquina con Docker:
  # Probar sin cambiar nada:
  python3 i18n/apply_es.py serverdata/Qbox_XXXX.base --container fivem --dry-run
  # Aplicar (los archivos los crea el contenedor como root, por eso se escribe con docker cp):
  python3 i18n/apply_es.py serverdata/Qbox_XXXX.base --container fivem
  # Sin Docker (si tienes permiso de escritura sobre los archivos):
  python3 i18n/apply_es.py /ruta/al/servidor
Después, reinicia el servidor desde txAdmin.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCALES_DIR = HERE / "locales"

Q, RAW = "q", "r"  # q = cadena exacta entre comillas (' o "), r = fragmento literal

CONVARS = [
    ("ox.cfg", r'^(\s*setr\s+ox:locale\s+)"[^"]*"', "es"),
    ("server.cfg", r'^(\s*setr\s+qb_locale\s+)"[^"]*"', "es"),
    ("server.cfg", r'^(\s*setr\s+illenium-appearance:locale\s+)"[^"]*"', "es-ES"),
]

# Rutas relativas a resources/. Solo textos que ve el jugador o el admin;
# los mensajes de consola y los códigos internos (p. ej. los de ultra-voltlab) no se tocan.
CODE = {
    "[qbx]/qbx_streetraces/server/main.lua": [
        (Q, "You Have Not Started A Race!", "¡No has iniciado ninguna carrera!"),
        (Q, "The Race Has Already Started", "La carrera ya ha empezado"),
        (Q, "Race Has Stopped, You Got Back $%s", "La carrera se ha detenido, recuperas $%s"),
        (Q, "Race Stopped!", "¡Carrera detenida!"),
        (Q, "You joined the race for $%s", "Te has unido a la carrera por $%s"),
        (Q, "You won the race and received $%s", "Has ganado la carrera y recibes $%s"),
        (Q, "You do not have enough cash", "No tienes suficiente efectivo"),
        (RAW, " joined the race", " se ha unido a la carrera"),
        (Q, "Start A Street Race", "Iniciar una carrera callejera"),
        (Q, "The Stake Amount For The Race.", "La cantidad apostada en la carrera."),
        (Q, "You Are Already In A Race", "Ya estás en una carrera"),
        (Q, "Stop The Race You Created", "Detener la carrera que has creado"),
        (Q, "Get Out Of A Race. (You Will NOT Get Your Money Back!)", "Salir de una carrera. (¡NO recuperarás tu dinero!)"),
        (Q, "You Are Not In A Race", "No estás en ninguna carrera"),
        (RAW, "/stoprace To Stop The Race", "/stoprace para detener la carrera"),
        (Q, "You Have Stepped Out Of The Race! And You Lost Your Money", "¡Has abandonado la carrera y has perdido tu dinero!"),
        (Q, "Start The Race", "Empezar la carrera"),
        (Q, "You Have Not Started A Race", "No has iniciado ninguna carrera"),
    ],
    "[qbx]/qbx_streetraces/client/main.lua": [
        (RAW, "[~g~H~w~] To Join The Race (~g~$", "[~g~H~w~] Para unirte a la carrera (~g~$"),
        (Q, "Race Will Start Soon", "La carrera empezará pronto"),
        (RAW, "Race start in ~g~", "La carrera empieza en ~g~"),
        (RAW, "Race Is Over! The Winner Is ", "¡Carrera terminada! Gana "),
        (RAW, "Race Made For $", "Carrera creada por $"),
        (Q, "End Position Is Too Close", "La meta está demasiado cerca"),
        (Q, "You Need To Drop A Marker", "Tienes que marcar un punto en el mapa"),
    ],
    "[qbx]/qbx_scoreboard/config/server.lua": [
        (Q, "Store Robbery", "Atraco a tienda"),
        (Q, "Bank Robbery", "Atraco a banco"),
        (Q, "Jewelry", "Joyería"),
        (Q, "Pacific Bank", "Banco Pacific"),
        (Q, "Paleto Bay Bank", "Banco de Paleto Bay"),
    ],
    "[qbx]/qbx_scoreboard/client/main.lua": [
        (Q, "Open Scoreboard", "Abrir marcador"),
    ],
    "[qbx]/qbx_scoreboard/html/ui.html": [
        (RAW, "<p>SERVER INFO</p>", "<p>INFO DEL SERVIDOR</p>"),
    ],
    "[qbx]/qbx_scoreboard/html/app.js": [
        (RAW, "<p>Total Players</p>", "<p>Jugadores totales</p>"),
    ],
    "[standalone]/safecracker/client.lua": [
        (Q, "Safe opened..", "Caja fuerte abierta."),
        (Q, "Safe opening failed..", "No has conseguido abrir la caja fuerte."),
    ],
    "[standalone]/mhacking/mhacking.lua": [
        (Q, "Navigate with ~y~W,A,S,D~s~ and confirm with ~y~SPACE~s~ for the left code block.",
            "Muévete con ~y~W,A,S,D~s~ y confirma con ~y~ESPACIO~s~ en el bloque de código izquierdo."),
        (Q, "Use the ~y~Arrow Keys~s~ and ~y~ENTER~s~ for the right code block",
            "Usa las ~y~flechas~s~ y ~y~INTRO~s~ en el bloque de código derecho"),
    ],
    # hack.html no declara charset: tildes como entidad HTML o escape \u de JavaScript.
    "[standalone]/mhacking/hack.html": [
        (RAW, '<span class="flash">Starting Hack...</span><br /><span class="small">Find the constant code blocks</span>',
              '<span class="flash">Iniciando hackeo...</span><br /><span class="small">Encuentra los bloques de c&oacute;digo constantes</span>'),
        (RAW, "text('Success')", "text('\\u00c9xito')"),
        (RAW, "setBigMsg('Success')", "setBigMsg('\\u00c9xito')"),
        (RAW, "text('Failure')", "text('Fallo')"),
        (RAW, "setBigMsg('Failure')", "setBigMsg('Fallo')"),
    ],
    "[qbx]/qbx_idcard/main/server.lua": [
        (Q, "You showed your idcard", "Has mostrado tu documento de identidad"),
        (Q, "You are showing your ID Card to the closest player", "Estás mostrando tu documento de identidad al jugador más cercano"),
    ],
    "[qbx]/qbx_binoculars/client/main.lua": [
        (Q, "Close Binoculars", "Cerrar prismáticos"),
    ],
    "[qbx]/qbx_chat_theme/server/join-messages.lua": [
        (Q, "^2%s joined the server", "^2%s se ha unido al servidor"),
        (Q, "^1%s left the server (%s)", "^1%s ha salido del servidor (%s)"),
    ],
    "[standalone]/ultra-voltlab/client.lua": [
        (Q, "Abort Hack", "Abortar hackeo"),
        (Q, "Confirm selection (Irrevertible)", "Confirmar selección (irreversible)"),
    ],
    "[standalone]/Renewed-Weathersync/client/admin.lua": [
        (RAW, "label = 'Blizzard'", "label = 'Ventisca'"),
        (RAW, "label = 'Clear'", "label = 'Despejado'"),
        (RAW, "label = 'Clearing'", "label = 'Despejando'"),
        (RAW, "label = 'Clouds'", "label = 'Nublado'"),
        (RAW, "label = 'Extra Sunny'", "label = 'Muy soleado'"),
        (RAW, "label = 'Foggy'", "label = 'Niebla'"),
        (RAW, "label = 'Neutral'", "label = 'Neutro'"),
        (RAW, "label = 'Overcast'", "label = 'Cubierto'"),
        (RAW, "label = 'Rain'", "label = 'Lluvia'"),
        (RAW, "label = 'Smog'", "label = 'Contaminación'"),
        (RAW, "label = 'Snow'", "label = 'Nieve'"),
        (RAW, "label = 'Snowlight'", "label = 'Nieve ligera'"),
        (RAW, "label = 'Thunder'", "label = 'Tormenta'"),
        (RAW, "label = 'Xmas'", "label = 'Navidad'"),
        (Q, "Weather %s", "Clima: %s"),
        (Q, "Lasting for %s minutes", "Dura %s minutos"),
        (Q, "%s Minutes Remaining", "Quedan %s minutos"),
        (Q, "Change Weather Type", "Cambiar tipo de clima"),
        (Q, "Change Weather", "Cambiar clima"),
        (Q, "Select Weather", "Seleccionar clima"),
        (Q, "Change Duration", "Cambiar duración"),
        (Q, "Duration in minutes", "Duración en minutos"),
        (Q, "Remove Weather Event", "Eliminar evento de clima"),
        (Q, "Starting in %s minutes", "Empieza en %s minutos"),
        (Q, "Upcomming Weather: %s", "Próximo clima: %s"),
        (Q, "Current Weather: %s", "Clima actual: %s"),
        (Q, "Weather Management", "Gestión del clima"),
    ],
    "[standalone]/Renewed-Weathersync/server/time.lua": [
        (Q, "Set the current time", "Establecer la hora actual"),
        (Q, "set the Hour", "establecer la hora"),
        (Q, "set the Minute", "establecer el minuto"),
        (Q, "Set the current time to noon (12:00)", "Poner la hora a mediodía (12:00)"),
        (Q, "Set the current time to morning (9:00)", "Poner la hora por la mañana (9:00)"),
        (Q, "Set the current time to evening (18:00)", "Poner la hora por la tarde (18:00)"),
        (Q, "Set the current time to night (23:00)", "Poner la hora por la noche (23:00)"),
        (Q, "Set milliseconds per game second (default %s)", "Milisegundos por segundo de juego (por defecto %s)"),
        (Q, "Milliseconds per game second", "Milisegundos por segundo de juego"),
        (Q, "Freeze / unfreeze time", "Congelar / descongelar la hora"),
        (Q, "Freeze time? (1 = yes, 0 = no)", "¿Congelar la hora? (1 = sí, 0 = no)"),
    ],
    "[standalone]/Renewed-Weathersync/server/weather.lua": [
        (Q, "View and set the current weather forecast", "Ver y cambiar la previsión del clima"),
        (Q, "Enable or disable the power blackout", "Activar o desactivar el apagón"),
    ],
    "[npwd]/npwd/config.json": [
        (RAW, '"defaultLanguage": "en"', '"defaultLanguage": "es"'),
    ],
}


def count(text: str, mode: str, s: str) -> int:
    if mode == Q:
        return text.count("'" + s + "'") + text.count('"' + s + '"')
    return text.count(s)


def replace(text: str, mode: str, en: str, es: str) -> str:
    if mode == Q:
        return text.replace("'" + en + "'", "'" + es + "'").replace('"' + en + '"', '"' + es + '"')
    return text.replace(en, es)


class Writer:
    def __init__(self, server: Path, container: str | None, cdir: str | None, dry: bool):
        self.server, self.container, self.cdir, self.dry = server, container, cdir, dry

    def _backup(self, rel: str) -> None:
        if self.container:
            sh = 'b="$1"; s="$2"; [ -e "$s" ] || exit 0; [ -e "$b" ] || { mkdir -p "$(dirname "$b")" && cp "$s" "$b"; }'
            subprocess.run(["docker", "exec", self.container, "sh", "-c", sh, "sh",
                            f"{self.cdir}/i18n-backup/{rel}", f"{self.cdir}/{rel}"], check=True)
        else:
            src, dst = self.server / rel, self.server / "i18n-backup" / rel
            if src.exists() and not dst.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)

    def write(self, rel: str, content: str) -> None:
        if self.dry:
            return
        self._backup(rel)
        data = content.encode("utf-8")
        if self.container:
            fd, tmp = tempfile.mkstemp()
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(data)
                os.chmod(tmp, 0o644)
                subprocess.run(["docker", "cp", tmp, f"{self.container}:{self.cdir}/{rel}"], check=True)
            finally:
                os.unlink(tmp)
        else:
            (self.server / rel).write_bytes(data)


def main() -> int:
    ap = argparse.ArgumentParser(description="Traduce al español un servidor Qbox (txAdmin).")
    ap.add_argument("server", type=Path, help="carpeta del servidor de txAdmin (la que contiene server.cfg y resources/)")
    ap.add_argument("--container", help="nombre del contenedor Docker (escribe con docker cp)")
    ap.add_argument("--container-dir", help="ruta de esa carpeta dentro del contenedor (por defecto /opt/cfx/txData/<nombre>)")
    ap.add_argument("--dry-run", action="store_true", help="solo informa, no cambia nada")
    ap.add_argument("--force-locales", action="store_true", help="sobrescribe es.json existentes que sean distintos")
    a = ap.parse_args()

    server = a.server.resolve()
    if not (server / "server.cfg").exists() or not (server / "resources").is_dir():
        print(f"ERROR: {server} no parece una carpeta de servidor (falta server.cfg o resources/)")
        return 2
    cdir = a.container_dir or (f"/opt/cfx/txData/{server.name}" if a.container else None)
    w = Writer(server, a.container, cdir, a.dry_run)
    problems = 0
    print(("SIMULACIÓN (--dry-run): no se cambia nada\n" if a.dry_run else ""))

    print("== 1. Idioma (convars) ==")
    by_file: dict[str, list[tuple[str, str]]] = {}
    for f, pat, val in CONVARS:
        by_file.setdefault(f, []).append((pat, val))
    for f, rules in by_file.items():
        p = server / f
        if not p.exists():
            print(f"  AVISO  {f} no existe"); problems += 1; continue
        text = orig = p.read_text(encoding="utf-8")
        for pat, val in rules:
            rx = re.compile(pat, re.M)
            if not rx.search(text):
                print(f"  AVISO  {f}: no encuentro la línea {pat}"); problems += 1; continue
            text = rx.sub(lambda m: f'{m.group(1)}"{val}"', text)
        if text != orig:
            w.write(f, text); print(f"  cambiado     {f}")
        else:
            print(f"  ya estaba    {f}")

    print("\n== 2. Archivos es.json ==")
    for src in sorted(LOCALES_DIR.rglob("es.json")):
        rel_res = src.relative_to(LOCALES_DIR).as_posix()
        rel = f"resources/{rel_res}"
        content = src.read_text(encoding="utf-8")
        json.loads(content)
        target = server / rel
        if not target.parent.is_dir():
            print(f"  no instalado {rel_res}"); continue
        if target.exists():
            if target.read_text(encoding="utf-8") == content:
                print(f"  ya está      {rel_res}"); continue
            if not a.force_locales:
                print(f"  AVISO  {rel_res}: ya existe un es.json distinto (usa --force-locales para sobrescribirlo)")
                continue
        w.write(rel, content); print(f"  copiado      {rel_res}")

    print("\n== 3. Textos en el código ==")
    total = 0
    for rel_res, pairs in CODE.items():
        rel = f"resources/{rel_res}"
        p = server / rel
        if not p.exists():
            print(f"  no instalado {rel_res}"); continue
        text = p.read_text(encoding="utf-8")
        pending, missing = [], []
        for mode, en, es in pairs:
            if count(text, mode, en):
                pending.append((mode, en, es))
            elif not count(text, mode, es):
                missing.append(en)
        if missing:
            print(f"  NO APLICADO  {rel_res}: no encuentro {missing} (¿recurso actualizado?)"); problems += 1; continue
        if not pending:
            print(f"  ya traducido {rel_res}"); continue
        n = 0
        for mode, en, es in pending:
            n += count(text, mode, en)
            text = replace(text, mode, en, es)
        if rel.endswith(".json"):
            json.loads(text)
        w.write(rel, text); total += n
        print(f"  traducido    {rel_res} ({n} textos)")

    print(f"\nHecho. Textos traducidos ahora: {total}. Avisos: {problems}.")
    if not a.dry_run:
        print("Reinicia el servidor desde txAdmin para que se apliquen los cambios.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
