#!/usr/bin/env python3
"""Renueva los listados de venta que están a punto de caducar.

Biwenger caduca cada listado a las 48h. El agente solo decide una vez al día
(20:30), así que un listado que expira de madrugada se queda fuera del mercado
hasta la noche siguiente: hasta 24h sin recibir ofertas.

Eso no es cosmético. La estrategia aprobada por el usuario (L2 en
prompts/lecciones.md) es "primero se gana la puja, después se vende", y depende
por completo de tener ofertas vivas encima de la mesa como opción de caja. Sin
listados no hay ofertas, sin ofertas no hay cobertura, y sin cobertura el agente
no puede fichar nada bueno aunque aparezca.

Qué hace: si un listado caduca dentro de las próximas VENTANA_H horas, lo vuelve
a publicar al valor de mercado actual del jugador.

Límites de seguridad, deliberados:
  - SOLO renueva lo que ya estaba listado. Nunca lista a nadie por su cuenta:
    decidir quién es prescindible es del agente o del usuario, no de este job.
  - Nunca acepta ni rechaza ofertas. Relistar no vende nada.
  - Reprecia al valor de mercado actual. Si el jugador ha subido, el listado
    nuevo sube con él (y si ha bajado, baja): mantener un precio viejo por
    encima del valor solo consigue que nadie oferte.
  - Respeta state/PAUSE.

Uso:  ./relist.py [--dry-run] [--ventana H]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import notify  # noqa: E402
from common import (modo_prudente,   # noqa: E402
    PAUSE_FILE, append_ledger, eur, load_config, load_players_index, log,
    paused, player_label, run_client,
)

VENTANA_H = 18.0   # margen: cubre el hueco entre dos pasadas diarias del agente


def cj(cfg, *args):
    proc = run_client(cfg, list(args), timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(f"{args}: {(proc.stderr or '')[:200]}")
    return json.loads(proc.stdout)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--ventana", type=float, default=VENTANA_H,
                    help=f"horas de antelación para renovar (def. {VENTANA_H})")
    args = ap.parse_args()

    cfg = load_config()
    if modo_prudente(cfg):
        args.dry_run = True
    if paused():
        log(f"PAUSE activo ({PAUSE_FILE}), no toco nada")
        return 0

    team = cj(cfg, "team")["data"]
    listados = team.get("market") or []
    if not listados:
        log("no hay nada listado, nada que renovar")
        return 0

    idx = load_players_index(cfg)
    ahora = dt.datetime.now().timestamp()
    limite = ahora + args.ventana * 3600

    candidatos = [m for m in listados
                  if isinstance(m.get("until"), (int, float)) and m["until"] <= limite]
    if not candidatos:
        prox = min(m["until"] for m in listados
                   if isinstance(m.get("until"), (int, float)))
        log(f"nada por renovar; el primero caduca en {(prox - ahora) / 3600:.1f}h")
        return 0

    # El precio del índice está cacheado hasta 24h y los valores se mueven a diario,
    # así que para repreciar hay que pedir la base fresca. Solo se hace si de verdad
    # hay algo que renovar, que es como mucho una vez al día.
    precios = {}
    try:
        raw = cj(cfg, "all-players")["data"]["players"]
        precios = {int(pid): (info or {}).get("price") for pid, info in raw.items()
                   if str(pid).isdigit()}
    except Exception as exc:  # noqa: BLE001
        log(f"no pude refrescar precios ({str(exc)[:80]}); uso el precio del listado",
            level="WARN")

    renovados, avisos = [], []
    for m in candidatos:
        pid = m.get("playerID")
        until = m["until"]
        nombre = player_label(idx, pid)
        valor = precios.get(int(pid)) or m.get("price")
        if not valor:
            avisos.append(f"{nombre}: sin valor de mercado, lo dejo como está")
            continue

        cuando = dt.datetime.fromtimestamp(until).strftime("%d-%b %H:%M")
        if args.dry_run:
            log(f"[dry-run] renovaría {nombre} a {eur(valor)} (caducaba {cuando})")
            renovados.append((nombre, valor, m.get("price"), cuando))
            continue

        try:
            run_client(cfg, ["sell", str(pid), str(int(valor))], timeout=60)
        except Exception as exc:  # noqa: BLE001
            avisos.append(f"{nombre}: falló el relistado ({str(exc)[:80]})")
            continue

        renovados.append((nombre, valor, m.get("price"), cuando))
        append_ledger({
            "ts": dt.datetime.now().isoformat(timespec="seconds"),
            "type": "sell", "player": pid, "amount": int(valor),
            "actor": "relist.py",
            "reason": (f"Relistado automático: su listado caducaba el {cuando} "
                       f"(dentro de la ventana de {args.ventana:g}h). Republicado a su "
                       f"valor de mercado actual ({eur(valor)}) para no perder el flujo "
                       f"de ofertas del que depende L2."),
            "status": "executed", "cmd": ["sell", str(pid), str(int(valor))],
        })
        log(f"renovado {nombre} a {eur(valor)} (caducaba {cuando})")

    if not renovados and not avisos:
        return 0

    lineas = ["*Biwenger · listados renovados*", ""]
    for nombre, valor, antes, cuando in renovados:
        cambio = ""
        if antes and int(antes) != int(valor):
            cambio = f" (antes {eur(antes)})"
        lineas.append(f"· {nombre} → {eur(valor)}{cambio}, caducaba {cuando}")
    if avisos:
        lineas += ["", "Avisos:"] + [f"· {a}" for a in avisos]
    lineas += ["", "_Relistar no vende nada: solo mantiene vivo el flujo de ofertas._"]
    if not args.dry_run:
        notify.send("\n".join(lineas), cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
