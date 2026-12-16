#!/usr/bin/env python3
"""Pruebas de la traducción, sin entrar en el juego.

  A. Los archivos traducidos solo cambian texto entre comillas respecto al original
     (misma estructura de código; compara con <servidor>/i18n-backup/).
  B. Cada es.json tiene las mismas claves y los mismos marcadores (%s, {x}) que su en.json.
  C. Cobertura: recursos con carpeta locales/ que no traen español.
  D. Interfaces web (HTML/JS sin compilar) con posibles textos en inglés.

A, B y C son pruebas (fallan con código de salida 1). D es un informe orientativo.
La sintaxis Lua/JS se comprueba aparte (ver README).

Uso:  python3 i18n/check_es.py serverdata/Qbox_XXXX.base
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from apply_es import FIXES, replace  # misma carpeta: las correcciones de código conocidas

STR = re.compile(r"'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"")
JS_TPL = re.compile(r"`(?:[^`\\]|\\.)*`")         # plantillas de JS (pueden ocupar varias líneas)
HTML_TXT = re.compile(r">[^<>]*<")                  # texto visible entre etiquetas
PH = re.compile(r"%[sdif]|\{\w*\}")
EN = re.compile(r"\b(the|of|your|you|press|players?|loading|close|cancel|confirm|submit|success|failed?|"
                r"please|select|enter|search|back|next|money|bank|cash|time|distance|price)\b", re.I)
# Textos de la prueba D que el jugador no ve (revisados a mano).
D_IGNORE = {
    "[cfx-default]/[test]/example-loadscreen/index.html": None,          # ejemplo, no se usa
    "[qbx]/qbx_storerobbery/html/script.js": {"PINbutton enter"},          # clases CSS
    "[standalone]/loadscreen/html/index.html": {"Please copy & report the errors below."},  # panel de errores
    "[voice]/pma-voice/voice-ui/public/index.html": None,                  # <noscript>
}


def flat(d: dict, p: str = "") -> dict:
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out.update(flat(v, p + k + "."))
        else:
            out[p + k] = v
    return out


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    server = Path(sys.argv[1]).resolve()
    res, bak = server / "resources", server / "i18n-backup"
    fails = 0

    print("== A. Solo cambia texto entre comillas ==")
    if not bak.is_dir():
        print("  (sin copias en i18n-backup: nada que comparar)")
    for o in sorted(p for p in bak.rglob("*") if p.is_file()) if bak.is_dir() else []:
        rel = o.relative_to(bak)
        n = res / rel if not rel.parts[0] == "resources" else server / rel
        if not n.exists():
            continue
        a, b = o.read_text(encoding="utf-8"), n.read_text(encoding="utf-8")
        key = rel.as_posix().removeprefix("resources/")
        for mode, old, new in FIXES.get(key, []):  # una corrección de código no cuenta como fallo
            a = replace(a, mode, old, new)
        def skel(t: str) -> str:
            if o.suffix in (".html", ".htm"):
                t = HTML_TXT.sub("><", t)
            if o.suffix in (".js", ".html", ".htm"):
                t = JS_TPL.sub("T", t)
            return STR.sub("S", t)
        if o.suffix == ".json":  # se pueden añadir claves, nunca quitar
            fix = lambda t: json.loads(re.sub(r",(\s*[}\]])", r"\1", t))
            ok = flat(fix(a)).keys() <= flat(json.loads(b)).keys()
        else:
            ok = skel(a) == skel(b) and a.count("\n") == b.count("\n")
        fails += not ok
        print(f"  {'OK   ' if ok else 'FALLO'} {rel.as_posix()}")

    print("\n== B. es.json frente a en.json ==")
    missing_total = 0
    for es in sorted(res.rglob("locales/es.json")):
        en = es.with_name("en.json")
        if not en.exists():
            continue
        try:
            e = flat(json.loads(en.read_text(encoding="utf-8")))
            s = flat(json.loads(es.read_text(encoding="utf-8")))
        except json.JSONDecodeError as exc:
            fails += 1
            print(f"  FALLO {es.relative_to(res).as_posix()}: JSON no válido ({exc})")
            continue
        falt, sobra = sorted(set(e) - set(s)), sorted(set(s) - set(e))
        ph = [k for k in e if k in s and PH.findall(str(e[k])) != PH.findall(str(s[k]))]
        # FALLO = rompe algo (formato distinto). Claves que faltan: ox_lib muestra el inglés (AVISO).
        bad = bool(ph)
        fails += bad
        missing_total += len(falt)
        if bad or falt or sobra:
            print(f"  {'FALLO' if bad else 'AVISO'} {es.parent.parent.relative_to(res).as_posix()}: "
                  f"faltan={falt[:5]} sobran={sobra[:5]} marcadores distintos={ph[:5]}")
    print(f"  (solo se listan los que tienen diferencias; textos que saldrán en inglés: {missing_total})")

    print("\n== C. Recursos con traducciones pero sin español ==")
    sin = 0
    for d in sorted(res.rglob("locales")):
        if not d.is_dir() or "node_modules" in d.parts or not any(d.iterdir()):
            continue
        if not any(f.name.split(".")[0].lower() in ("es", "es-es", "es_es") for f in d.iterdir()):
            sin += 1
            print(f"  SIN ES {d.parent.relative_to(res).as_posix()}")
    fails += sin
    print(f"  recursos sin español: {sin}")

    print("\n== D. Interfaces web con posibles textos en inglés (orientativo) ==")
    for p in sorted(res.rglob("*")):
        if p.suffix.lower() not in (".html", ".js") or "node_modules" in p.parts or ".min." in p.name:
            continue
        if p.stat().st_size > 150_000 or ("dist" in p.parts or "build" in p.parts):
            continue  # bundles compilados: su idioma se revisa a mano
        t = p.read_text(encoding="utf-8", errors="replace")
        if p.suffix == ".html":
            t = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", "", t)
            cands = re.findall(r">\s*([^<>{}]{3,80}?)\s*<", t)
        else:
            cands = re.findall(r"[\"'`]([A-Za-z][^\"'`\n]{2,80})[\"'`]", t)
        cands = sorted({c.strip() for c in cands if EN.search(c) and " " in c.strip()
                        and not re.search(r"[#.]\w+\s*[{>]|^\w+\(|https?:|\.(png|js|css|ogg)|^Error|Failed to", c)})
        rel_d = p.relative_to(res).as_posix()
        if rel_d in D_IGNORE:
            cands = [] if D_IGNORE[rel_d] is None else [c for c in cands if c not in D_IGNORE[rel_d]]
        if cands:
            print(f"  {rel_d}: {len(cands)} -> {cands[:4]}")

    print(f"\nResultado: {'OK' if not fails else f'{fails} fallo(s)'}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
