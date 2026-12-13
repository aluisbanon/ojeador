#!/usr/bin/env python3
"""Revisión del histórico de preguntas del bot de Telegram (`state/chat-history.jsonl`).

Pensado para dos cosas, sobre todo cuando el bot lo usa otra persona además de ti
(2026-09-27): detectar si tiene dudas repetidas de cómo funciona (mismo tipo de
pregunta una y otra vez) y detectar fallos reales (`error: true`, o respuestas que
huelen a bloqueo/permiso denegado) para ir mejorando el sistema con datos, no a
ciegas.

    ./scripts/chat_review.py                 # últimos 7 días, resumen + errores
    ./scripts/chat_review.py --dias 30
    ./scripts/chat_review.py --todo           # vuelca todas las entradas, sin resumir
    ./scripts/chat_review.py --json
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Modo "developer": mismo sitio que escribe telegram_bridge.py, FUERA de la
# carpeta del proyecto a proposito (2026-09-27) -- ninguna sesion conversacional
# del bot puede leerlo, solo acceso directo por terminal. Ver
# `registrar_historico()` en telegram_bridge.py para el porque completo.
HISTORIAL = Path.home() / ".ojeador-admin" / ROOT.name / "chat-history.jsonl"

# Señales de texto en la respuesta que sugieren un fallo aunque `error` no esté
# marcado (p.ej. un permiso denegado que el propio modelo reporta en su texto,
# no una excepción de Python).
PISTAS_FALLO = ("no pude", "no tengo permiso", "me pide un permiso", "se rompió",
                "fallo al ejecutar", "no encuentro el binario", "bloquea")


def cargar(dias: int) -> list[dict]:
    if not HISTORIAL.exists():
        return []
    desde = datetime.now() - timedelta(days=dias)
    out = []
    for linea in HISTORIAL.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(linea)
        except json.JSONDecodeError:
            continue
        try:
            ts = datetime.fromisoformat(e.get("ts", ""))
        except ValueError:
            continue
        if ts >= desde:
            out.append(e)
    return out


def parece_fallo(e: dict) -> bool:
    if e.get("error"):
        return True
    return any(p in (e.get("respuesta") or "").lower() for p in PISTAS_FALLO)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias", type=int, default=7)
    ap.add_argument("--todo", action="store_true", help="vuelca todas las entradas, sin resumir")
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args()

    entradas = cargar(args.dias)
    if args.as_json:
        print(json.dumps(entradas, ensure_ascii=False, indent=2))
        return 0

    if not entradas:
        print(f"Sin preguntas registradas en los últimos {args.dias} días "
              f"({HISTORIAL} no existe o está vacío).")
        return 0

    if args.todo:
        for e in entradas:
            marca = " ⚠️ FALLO" if parece_fallo(e) else ""
            print(f"[{e['ts']}] ({e['tipo']}){marca}")
            print(f"  P: {e['pregunta']}")
            print(f"  R: {(e['respuesta'] or '')[:300]}")
            print()
        return 0

    fallos = [e for e in entradas if parece_fallo(e)]
    rapidas = sum(1 for e in entradas if e["tipo"] == "rapida")
    conv = len(entradas) - rapidas

    print(f"Últimos {args.dias} días: {len(entradas)} pregunta(s) "
          f"({rapidas} rápidas, {conv} conversacionales)")
    print(f"Fallos detectados: {len(fallos)}")

    if fallos:
        print("\n⚠️ Preguntas con fallo o bloqueo:")
        for e in fallos:
            print(f"  [{e['ts']}] {e['pregunta']!r}")
            print(f"    → {(e['respuesta'] or '')[:200]}")

    print(f"\nPara ver el detalle completo: ./scripts/chat_review.py --todo --dias {args.dias}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
