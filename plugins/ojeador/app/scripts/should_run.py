#!/usr/bin/env python3
"""Decide si la pasada CONDICIONAL tiene algo que hacer. Exit 0 = sí, 1 = no.

El pase diario de las 20:30 cubre 37 de las 40 jornadas con fecha del calendario:
las que arrancan a las 00:00 (le sacan 3,5h) y a las 21:00 (30 min). Pero 3 jornadas
de la temporada empiezan a las 19:00-19:30, y ahí el pase de 20:30 llega DESPUÉS del
pitido inicial: la decisión del capitán caería en la heurística de emergencia de
`autofill_lineup.py` en vez de en criterio.

Duplicar la pasada todos los días para cubrir 3 ocasiones al año es un mal cambio:
con `dry_run: false` cada pasada extra es una ocasión más de equivocarse, y si la
pasada de la mañana elige capitán y la de la noche lo cambia son 4 créditos en vez
de 2 -- justo lo contrario de L4, que manda decidirlo a última hora.

Así que este guardián deja pasar la pasada condicional SOLO cuando hace falta de
verdad: **si la próxima jornada arranca antes de que llegue el siguiente pase
diario**. Los otros 362 días del año sale por la puerta sin gastar nada.

Uso:
    ./should_run.py                 # exit 0 si la pasada condicional debe correr
    ./should_run.py --explica       # además dice por qué
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load_config, paused, run_client, snapshot_dir  # noqa: E402

# Hora del pase diario (com.ojeador.daily) + margen para que termine.
PASE_DIARIO = (20, 30)
MARGEN_EJECUCION_MIN = 20


def proxima_jornada(cfg) -> tuple[float | None, str | None]:
    """(timestamp, nombre) del próximo arranque. Usa el digest si está, si no la API.

    Ojo: las rondas de recuperación sin fecha confirmada traen `start: 0`, no `null`
    -- hay que descartarlas explícitamente o se toman por una fecha de 1970.
    """
    rounds = None
    digest = snapshot_dir() / "season-digest.json"
    if digest.exists():
        try:
            rounds = (json.loads(digest.read_text(encoding="utf-8")).get("data")
                      or {}).get("rounds")
        except (json.JSONDecodeError, OSError):
            rounds = None
    if rounds is None:
        try:
            proc = run_client(cfg, ["season"], timeout=60)
            rounds = (json.loads(proc.stdout).get("data") or {}).get("rounds") or []
        except Exception:  # noqa: BLE001
            return None, None

    ahora = dt.datetime.now().timestamp()
    futuras = [r for r in rounds
               if isinstance(r.get("start"), (int, float)) and r["start"] > ahora]
    if not futuras:
        return None, None
    r = min(futuras, key=lambda x: x["start"])
    return r["start"], r.get("short") or r.get("name")


def siguiente_pase_diario(ahora: dt.datetime) -> dt.datetime:
    hoy = ahora.replace(hour=PASE_DIARIO[0], minute=PASE_DIARIO[1],
                        second=0, microsecond=0)
    if ahora < hoy:
        return hoy
    return hoy + dt.timedelta(days=1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--explica", action="store_true")
    args = ap.parse_args()

    def di(msg):
        if args.explica:
            print(msg)

    cfg = load_config()
    if paused():
        di("PAUSE activo: no corro")
        return 1

    ts, nombre = proxima_jornada(cfg)
    if ts is None:
        di("no hay ninguna jornada con fecha futura: no hace falta")
        return 1

    ahora = dt.datetime.now()
    arranque = dt.datetime.fromtimestamp(ts)
    pase = siguiente_pase_diario(ahora) + dt.timedelta(minutes=MARGEN_EJECUCION_MIN)

    if arranque <= pase:
        di(f"SÍ: {nombre} arranca {arranque:%a %d-%b %H:%M} y el pase diario no llega "
           f"hasta {pase:%a %d-%b %H:%M} -- corro yo ahora "
           f"({(arranque - ahora).total_seconds() / 3600:.1f}h de margen)")
        return 0

    di(f"no: {nombre} arranca {arranque:%a %d-%b %H:%M}, el pase diario de "
       f"{pase:%a %d-%b %H:%M} llega de sobra")
    return 1


if __name__ == "__main__":
    sys.exit(main())
