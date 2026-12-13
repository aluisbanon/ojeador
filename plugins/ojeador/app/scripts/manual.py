#!/usr/bin/env python3
"""Ejecuta una acción de escritura EN NOMBRE DEL USUARIO y la registra en el ledger.

Por qué existe: cuando el usuario y yo hacemos algo desde la conversación (listar a
un jugador, fijar capitán, pujar), no quedaba rastro en state/ledger.jsonl. El agente
automático se encontraba estado inexplicado y tenía que deducirlo. Caso real del
2026-09-17, de sus propias notas:

    "Detecto que Mariano y Boyé están listados en venta desde hoy a las 20:06
     -- no lo hice yo en esta sesión (no hay traza en el ledger)"

Funcionó por diligencia, pero es frágil: otro día podría leer un cambio deliberado
del usuario como un error y revertirlo. Con esto toda acción queda atribuida, y
review.py puede distinguir lo que decidió el agente de lo que decidimos nosotros.

Uso (siempre desde la raíz del proyecto):

    ./scripts/manual.py sell 5697 5650000    --motivo "..."
    ./scripts/manual.py unsell 5697          --motivo "..."
    ./scripts/manual.py bid 41091 155000     --motivo "..." [--vendedor 66666666]
    ./scripts/manual.py cancel-bid 2567558063 --motivo "..."
    ./scripts/manual.py captain 26930        --motivo "..."

`--motivo` es obligatorio: un ledger sin el porqué no sirve para auditar después.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import PAUSE_FILE, append_ledger, eur, load_config, log, paused, run_client  # noqa: E402

ACCIONES = {
    "sell":       {"args": 2, "tipo": "sell"},
    "unsell":     {"args": 1, "tipo": "unsell"},
    "bid":        {"args": 2, "tipo": "bid"},
    "cancel-bid": {"args": 1, "tipo": "cancel_bid"},
    "captain":    {"args": 1, "tipo": "lineup"},
}


def set_captain(cfg, captain_id: int):
    """El capitán se fija reenviando la alineación actual sin tocar nada más."""
    sys.path.insert(0, str(Path(cfg["agent"]["client_script"]).parent))
    from biwenger_client import BiwengerClient  # noqa: PLC0415

    c = BiwengerClient()
    lu = c.get_my_team()["data"]["lineup"]
    ids = [x for x in (lu.get("playersID") or []) if x]
    if not ids:
        raise RuntimeError("la alineación está vacía, no la toco desde aquí")
    return c.set_lineup(lu.get("type"), ids, captain_id=captain_id)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("accion", choices=sorted(ACCIONES))
    ap.add_argument("valores", nargs="+")
    ap.add_argument("--motivo", required=True,
                    help="por qué se hace (obligatorio: el ledger sin motivo no audita)")
    ap.add_argument("--vendedor", help="user.id del vendedor, solo en bid a otro manager")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--aunque-este-en-pausa", action="store_true",
                    help="ejecutar aun con state/PAUSE activo (accion explicita tuya)")
    args = ap.parse_args()

    # PAUSE es el freno de emergencia de los automatismos. Este script lo lanza una
    # persona, asi que no lo bloquea del todo: pero tampoco lo ignora en silencio.
    # Si frenaste el sistema, que una accion manual pase sin mas seria una sorpresa.
    if paused() and not args.aunque_este_en_pausa:
        log(f"state/PAUSE activo ({PAUSE_FILE}). Esta accion NO se ejecuta.", level="ERROR")
        log("Si de verdad la quieres ahora, repite con --aunque-este-en-pausa "
            "(o manda `sigue` por Telegram para reanudar todo).", level="ERROR")
        return 1

    spec = ACCIONES[args.accion]
    if len(args.valores) != spec["args"]:
        ap.error(f"'{args.accion}' espera {spec['args']} valor(es), "
                 f"recibí {len(args.valores)}")

    cfg = load_config()
    pid = int(args.valores[0])
    amount = int(args.valores[1]) if spec["args"] > 1 else 0

    cmd = [args.accion, *args.valores]
    if args.accion == "bid" and args.vendedor:
        cmd.append(str(args.vendedor))

    etiqueta = f"{args.accion} {pid}" + (f" por {eur(amount)}" if amount else "")
    if args.dry_run:
        log(f"[dry-run] {etiqueta} :: {args.motivo}")
        return 0

    try:
        if args.accion == "captain":
            out = json.dumps(set_captain(cfg, pid))[:400]
            rc = 0
        else:
            proc = run_client(cfg, cmd, timeout=90)
            out, rc = (proc.stdout or "")[:400], proc.returncode
            if rc != 0:
                raise RuntimeError((proc.stderr or "")[:300])
    except Exception as exc:  # noqa: BLE001
        append_ledger({
            "ts": dt.datetime.now().isoformat(timespec="seconds"),
            "type": spec["tipo"], "player": pid, "amount": amount,
            "actor": "usuario (sesion interactiva)",
            "reason": args.motivo, "status": "failed", "cmd": cmd,
            "stderr": str(exc)[:300],
        })
        log(f"FALLÓ {etiqueta}: {str(exc)[:200]}", level="ERROR")
        return 1

    append_ledger({
        "ts": dt.datetime.now().isoformat(timespec="seconds"),
        "type": spec["tipo"], "player": pid, "amount": amount,
        "actor": "usuario (sesion interactiva)",
        "reason": args.motivo, "status": "executed", "cmd": cmd, "stdout": out,
    })
    log(f"OK {etiqueta} — registrado en el ledger como acción del usuario")
    return 0


if __name__ == "__main__":
    sys.exit(main())
