"""Valida el banco de preguntas del examen de whitelist.

Uso:  python comunidad/examen/validar.py
Comprueba la estructura, que cada respuesta correcta existe, que no hay duplicados, que cada
pregunta cita un apartado que existe en NORMATIVA.md y que el banco da para exámenes variados.
Termina con código 1 si hay algún FALLO.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

AQUI = Path(__file__).resolve().parent
BANCO = AQUI / "preguntas.json"
NORMATIVA = AQUI.parent / "NORMATIVA.md"
CAMPOS = {"id", "categoria", "norma", "pregunta", "opciones", "correcta", "explicacion"}


def main() -> int:
    fallos, avisos = [], []
    datos = json.loads(BANCO.read_text(encoding="utf-8"))
    cfg, preguntas = datos["config"], datos["preguntas"]
    apartados = set(re.findall(r"^###\s+(\d+\.\d+)\b", NORMATIVA.read_text(encoding="utf-8"), re.M))

    n, aprobado = cfg["preguntas_por_examen"], cfg["aciertos_para_aprobar"]
    if not 0 < aprobado <= n:
        fallos.append(f"config: aciertos_para_aprobar={aprobado} fuera de 1..{n}")
    minimo = max(3 * n, int(cfg.get("minimo_preguntas_en_el_banco", 0)))
    if len(preguntas) < minimo:
        fallos.append(f"banco: {len(preguntas)} preguntas; hacen falta al menos {minimo}")
    if cfg.get("no_repetir_preguntas_del_intento_anterior") and len(preguntas) < 2 * n:
        fallos.append("banco: no da para dos exámenes seguidos sin repetir preguntas")

    ids, textos = Counter(), Counter()
    for i, p in enumerate(preguntas):
        pid = p.get("id", f"#{i}")
        if set(p) != CAMPOS:
            fallos.append(f"{pid}: campos {sorted(set(p) ^ CAMPOS)} sobran o faltan")
            continue
        ids[pid] += 1
        textos[p["pregunta"].strip().lower()] += 1
        ops = p["opciones"]
        if len(ops) != 4 or len({o.strip().lower() for o in ops}) != 4 or not all(o.strip() for o in ops):
            fallos.append(f"{pid}: hacen falta 4 opciones distintas y no vacías")
        if not isinstance(p["correcta"], int) or not 0 <= p["correcta"] < len(ops):
            fallos.append(f"{pid}: 'correcta'={p['correcta']!r} no es un índice de opción")
        if p["norma"] not in apartados:
            fallos.append(f"{pid}: cita el apartado {p['norma']}, que no existe en NORMATIVA.md")
        if any(len(o) > 80 for o in ops):
            avisos.append(f"{pid}: alguna opción pasa de 80 caracteres (Discord la cortaría en un botón)")
        if len(p["pregunta"]) > 256:
            avisos.append(f"{pid}: la pregunta pasa de 256 caracteres")

    fallos += [f"id repetido: {k}" for k, v in ids.items() if v > 1]
    fallos += [f"pregunta repetida: {k[:50]}" for k, v in textos.items() if v > 1]

    pos = Counter(p["correcta"] for p in preguntas)
    cats = Counter(p["categoria"] for p in preguntas)
    sin_pregunta = sorted(apartados - {p["norma"] for p in preguntas}, key=lambda s: tuple(map(int, s.split("."))))

    print(f"Banco: {len(preguntas)} preguntas · examen de {n}, aprueba con {aprobado}")
    print("Por categoría: " + ", ".join(f"{k} {v}" for k, v in sorted(cats.items())))
    print("Posición de la correcta: " + ", ".join(f"{chr(65 + k)} {v}" for k, v in sorted(pos.items())))
    print("Apartados de la normativa sin pregunta: " + (", ".join(sin_pregunta) or "ninguno"))
    for a in avisos:
        print("AVISO ", a)
    for f in fallos:
        print("FALLO ", f)
    print("RESULTADO:", "OK" if not fallos else f"{len(fallos)} fallo(s)")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
