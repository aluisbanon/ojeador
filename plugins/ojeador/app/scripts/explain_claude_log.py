#!/usr/bin/env python3
"""Traduce el JSON de salida de `claude -p` a un motivo legible.

    explain_claude_log.py LOG            -> motivo detallado (para logs/launchd.err.log)
    explain_claude_log.py --espera LOG   -> si el fallo es el límite de uso y se reinicia dentro de
                                            REINTENTO_MAX_MIN, imprime "<epoch objetivo> <HH:MM>"
                                            (reinicio + 5 min); si no, no imprime nada
    explain_claude_log.py --corto LOG    -> una línea para Telegram
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import censurar, fallo_de_sesion, limite_de_uso, motivo_claude  # noqa: E402

MARGEN_MIN = 5


def _cargar(ruta: str):
    try:
        return json.load(open(ruta, encoding="utf-8"))
    except Exception:
        return None


def espera(d, ahora: dt.datetime | None = None, max_min: int | None = None) -> tuple[int, str] | None:
    ahora = ahora or dt.datetime.now()
    lim = limite_de_uso(d, ahora)
    if not lim or not lim["reinicio"]:
        return None
    max_min = int(os.environ.get("REINTENTO_MAX_MIN", "270")) if max_min is None else max_min
    objetivo = lim["reinicio"] + dt.timedelta(minutes=MARGEN_MIN)
    if objetivo <= ahora or objetivo - ahora > dt.timedelta(minutes=max_min):
        return None
    return int(objetivo.timestamp()), objetivo.strftime("%H:%M")


def main(argv: list[str]) -> int:
    modo = argv[1] if len(argv) > 2 and argv[1].startswith("--") else ""
    d = _cargar(argv[-1])
    if modo == "--espera":
        e = espera(d)
        if e:
            print(f"{e[0]} {e[1]}")
        return 0
    if modo == "--corto":
        print(motivo_claude(d) or "sin motivo legible en el log de Claude")
        return 0

    if d is None:
        print("  (no hay log legible)")
        return 0
    print(f"  terminal_reason: {d.get('terminal_reason')}")
    print(f"  subtype: {d.get('subtype')}")
    if d.get("api_error") or d.get("api_error_status"):
        print(f"  api_error: {d.get('api_error_status')} {d.get('api_error')}")
    if d.get("is_error") and d.get("result"):
        print(f"  result: {' '.join(censurar(str(d.get('result'))).split())[:300]}")
    for e in (d.get("errors") or [])[:3]:
        print(f"  error: {e}")
    for pd in (d.get("permission_denials") or [])[:5]:
        print(f"  PERMISO DENEGADO: {json.dumps(pd, ensure_ascii=False)}")
    if not d.get("permission_denials") and d.get("terminal_reason") == "aborted_streaming":
        print("  pista: suele ser una herramienta fuera de --allowed-tools")
    motivo = motivo_claude(d)
    if motivo and not motivo.startswith("error de Claude"):
        print(f"  {motivo}")
    elif fallo_de_sesion(f"{d.get('result') or ''} {' '.join(map(str, d.get('errors') or []))}"):
        print("  🔑 Claude sin sesión: renovar el token (README, «Sesión de Claude»)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
