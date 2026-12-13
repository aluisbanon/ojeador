#!/usr/bin/env python3
"""Preferencias del usuario: decisiones suyas que el agente debe respetar.

Distinto de `prompts/lecciones.md`, a proposito. Las lecciones son reglas generales
de COMO jugar, se corrigen cuando fallan y duran. Esto son decisiones PUNTUALES sobre
jugadores y momentos concretos ("Boye esta listado a proposito", "no fiches delanteros
hasta J8") y caducan solas. Mezclarlas llenaria el fichero de reglas de ruido temporal.

El problema de un fichero asi no es escribirlo: es que se pudra. Una preferencia sobre
un jugador que ya vendiste sigue mandando sobre el agente para siempre. Por eso cada
entrada lleva fecha y hay un detector de obsolescencia (`caducadas`) que cruza el texto
con la plantilla real y con la jornada actual.

Uso:
    ./prefs.py add "Raphinha no se vende bajo ningun concepto"
    ./prefs.py list
    ./prefs.py rm 2
    ./prefs.py stale          # entradas probablemente caducadas
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import STATE  # noqa: E402

ARCHIVO = STATE / "preferencias.md"

CABECERA = """# Preferencias del usuario

Decisiones del usuario que el agente debe respetar como órdenes. Se añaden con `nota`
desde Telegram, se listan con `notas` y se borran con `borra N`.

**Prioridad:** estas preferencias mandan sobre el criterio propio del agente, PERO
ceden ante las reglas duras (no empezar jornada en negativo, no dejar huecos en el
once). Si una preferencia choca con una regla dura, gana la regla dura y el agente
lo explica en `notes` en vez de arruinar la jornada por obedecerla.

"""


def _leer() -> list[str]:
    if not ARCHIVO.exists():
        return []
    return [l for l in ARCHIVO.read_text(encoding="utf-8").splitlines()
            if l.strip().startswith("- ")]


def _guardar(entradas: list[str]) -> None:
    ARCHIVO.parent.mkdir(parents=True, exist_ok=True)
    ARCHIVO.write_text(CABECERA + "\n".join(entradas) + "\n", encoding="utf-8")


def anadir(texto: str) -> int:
    texto = " ".join((texto or "").split())
    if not texto:
        raise ValueError("la nota está vacía")
    entradas = _leer()
    entradas.append(f"- [{dt.date.today().isoformat()}] {texto}")
    _guardar(entradas)
    return len(entradas)


def listar() -> list[str]:
    return _leer()


def borrar(n: int) -> str:
    entradas = _leer()
    if not 1 <= n <= len(entradas):
        raise IndexError(f"no existe la nota {n} (hay {len(entradas)})")
    fuera = entradas.pop(n - 1)
    _guardar(entradas)
    return fuera


def texto_para_prompt() -> str:
    """Bloque que se anexa al prompt del agente. Vacio si no hay preferencias."""
    entradas = _leer()
    if not entradas:
        return ""
    return ("\n## Preferencias del usuario (órdenes suyas, por encima de tu criterio)\n\n"
            "Son decisiones que ha tomado él sobre jugadores o momentos concretos. "
            "Respétalas. Solo ceden ante las reglas duras (no empezar jornada en "
            "negativo, no dejar huecos en el once); si alguna choca con una de esas, "
            "gana la regla dura y lo explicas en `notes`.\n\n"
            + "\n".join(entradas) + "\n")


def _norm(t: str) -> str:
    """Sin acentos y en minusculas: el usuario escribe desde el movil y pone 'Boye'
    donde la API dice 'Boye' con tilde. Comparar en crudo generaria falsos avisos."""
    return "".join(c for c in unicodedata.normalize("NFD", t or "")
                   if unicodedata.category(c) != "Mn").lower()


def caducadas(nombres_plantilla: set[str], jornada_actual: int | None = None) -> list[dict]:
    """Entradas que probablemente ya no aplican.

    Dos señales, ambas baratas y sin falsos negativos peligrosos (en la duda NO se
    marca: una preferencia viva borrada por error es peor que una caducada de más):
      - menciona a un jugador que ya no está en la plantilla
      - lleva "hasta JN" y esa jornada ya pasó
    """
    fuera = []
    for i, linea in enumerate(_leer(), start=1):
        cuerpo = re.sub(r"^- \[\d{4}-\d{2}-\d{2}\]\s*", "", linea)
        motivos = []

        # "hasta J8" / "hasta la J8" ya pasada
        m = re.search(r"hasta\s+(?:la\s+)?J\s*(\d{1,2})", cuerpo, re.I)
        if m and jornada_actual is not None and int(m.group(1)) < jornada_actual:
            motivos.append(f"decía 'hasta J{m.group(1)}' y vamos por la J{jornada_actual}")

        # nombres propios que ya no tienes: palabras capitalizadas de >3 letras
        vivos = {_norm(n) for n in nombres_plantilla}
        conocidos = {_norm(n): n for n in _NOMBRES_VISTOS}
        candidatos = {p.strip(".,;:") for p in re.findall(r"\b[A-ZÁÉÍÓÚÑ][\wáéíóúñ'-]{3,}", cuerpo)}
        for nombre in candidatos:
            clave = _norm(nombre)
            if clave in vivos:
                continue
            # Solo se marca si coincide con alguien REAL de la base que ya no tienes.
            # Una palabra cualquiera en mayuscula no basta: en la duda no se marca,
            # porque borrar una preferencia viva es peor que arrastrar una caducada.
            if clave in conocidos:
                motivos.append(f"menciona a «{conocidos[clave]}», que ya no está en la plantilla")

        if motivos:
            fuera.append({"n": i, "texto": cuerpo, "motivos": motivos})
    return fuera


# Se rellena desde fuera (verify_state) con todos los jugadores que han pasado por la
# plantilla, para no marcar como caducada una palabra en mayuscula cualquiera.
_NOMBRES_VISTOS: set[str] = set()


def fijar_nombres_historicos(nombres: set[str]) -> None:
    global _NOMBRES_VISTOS  # noqa: PLW0603
    _NOMBRES_VISTOS = set(nombres)


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add"); a.add_argument("texto", nargs="+")
    sub.add_parser("list")
    r = sub.add_parser("rm"); r.add_argument("n", type=int)
    sub.add_parser("stale")
    args = ap.parse_args()

    if args.cmd == "add":
        n = anadir(" ".join(args.texto))
        print(f"anotada como #{n}")
    elif args.cmd == "list":
        e = listar()
        if not e:
            print("(sin preferencias)")
        for i, l in enumerate(e, 1):
            print(f"{i}. {re.sub(r'^- ', '', l)}")
    elif args.cmd == "rm":
        print("borrada:", borrar(args.n))
    elif args.cmd == "stale":
        import json  # noqa: PLC0415
        from common import load_config, run_client  # noqa: PLC0415
        cfg = load_config()
        team = json.loads(run_client(cfg, ["team"], timeout=60).stdout)["data"]
        allp = json.loads(run_client(cfg, ["all-players"], timeout=90).stdout)["data"]["players"]
        vivos = {(allp.get(str(p["id"])) or {}).get("name") for p in team.get("players", [])}
        vivos = {n for n in vivos if n}
        fijar_nombres_historicos({v.get("name") for v in allp.values() if v.get("name")})
        season = json.loads(run_client(cfg, ["season"], timeout=60).stdout)["data"]
        jornada = None
        for r in season.get("rounds") or []:
            if r.get("status") == "active":
                m = re.search(r"(\d+)", r.get("short") or r.get("name") or "")
                jornada = int(m.group(1)) if m else None
        for c in caducadas(vivos, jornada):
            print(f"#{c['n']}: {c['texto']}")
            for m in c["motivos"]:
                print(f"    -> {m}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
