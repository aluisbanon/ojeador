#!/usr/bin/env python3
"""Post-mortem de las acciones automaticas: que decidio, que ejecuto y como acabo.

No basta con saber que una accion se ejecuto: una puja ejecutada puede haberse
perdido igual. Este script cruza el ledger (la decision) con los snapshots de
data/ y el estado de ahora (el resultado real).

    ./scripts/review.py              # ultimos 3 dias
    ./scripts/review.py --since 2026-09-15
    ./scripts/review.py --json
"""
import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "skill" / "scripts" / ".venv" / "bin" / "python"
CLIENT = ROOT / "skill" / "scripts" / "biwenger_client.py"
POS = {1: "POR", 2: "DEF", 3: "MED", 4: "DEL"}


def cli(cmd):
    out = subprocess.run([str(PY), str(CLIENT), cmd], capture_output=True, text=True)
    return json.loads(out.stdout)["data"] if out.stdout.strip() else {}


def snapshot(day, name):
    p = ROOT / "data" / day / name
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text())["data"]
    except (json.JSONDecodeError, KeyError):
        return None


def squad_ids(team):
    return {p["id"] for p in (team or {}).get("players", [])} if team else set()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", help="YYYY-MM-DD (por defecto: hace 3 dias)")
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args()

    since = args.since or (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%d")

    ledger = ROOT / "state" / "ledger.jsonl"
    entries = []
    if ledger.exists():
        for line in ledger.read_text().splitlines():
            if not line.strip():
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if e.get("ts", "")[:10] >= since:
                entries.append(e)

    team_now = cli("team")
    market_now = cli("market")
    allp = cli("all-players").get("players", {})
    now_ids = squad_ids(team_now)
    balance_now = (market_now.get("status") or {}).get("balance")

    name = lambda pid: (allp.get(str(pid), {}) or {}).get("name") or f"#{pid}"

    # pujas todavia vivas: no son ni ganadas ni perdidas
    pending_out = set()
    for o in (team_now.get("offers") or []):
        if o.get("status") == "waiting" and (o.get("from") or {}).get("id"):
            for pid in o.get("requestedPlayers") or []:
                pending_out.add(pid)

    results = []
    for e in entries:
        if e.get("status") != "executed":
            continue  # dry_run o failed: no hubo efecto real
        typ, pid = e.get("type"), e.get("player")
        veredicto, detalle = "?", ""

        if typ == "bid":
            if pid in now_ids:
                veredicto, detalle = "GANADA", f"{name(pid)} esta en plantilla"
            elif pid in pending_out:
                veredicto, detalle = "viva", "pendiente de resolverse"
            else:
                veredicto = "PERDIDA"
                detalle = f"{name(pid)} no entro (puja al minimo: {e.get('amount',0)/1e6:.2f}M)"
        elif typ == "sell":
            still = any(m.get("playerID") == pid for m in (team_now.get("market") or []))
            if pid in now_ids:
                veredicto = "listado" if still else "listado expirado"
                detalle = f"{name(pid)} sigue en plantilla, sin vender"
            else:
                veredicto, detalle = "VENDIDO", f"{name(pid)} ya no esta"
        elif typ == "respond_offer":
            ok = '"status": "processed"' in (e.get("stdout") or "")
            veredicto = "aceptada y cobrada" if ok else "respondida"
            detalle = e.get("reason", "")[:60]
        elif typ == "cancel_bid":
            veredicto, detalle = "cancelada", ""
        elif typ == "chat_post":
            veredicto, detalle = "mensaje de chat enviado", (e.get("reason") or "")[:60]
        elif typ == "board_post":
            veredicto, detalle = "publicado en el tablon", (e.get("reason") or "")[:60]
        elif typ == "unsell":
            veredicto, detalle = "retirado del mercado", name(pid) if pid else ""
        elif typ == "lineup":
            cap_now = ((team_now.get("lineup") or {}).get("captain") or {}).get("id")
            if pid and cap_now == pid:
                veredicto, detalle = "capitan vigente", f"{name(pid)} sigue siendo capitan"
            elif pid:
                veredicto, detalle = "capitan sustituido", f"ahora es {name(cap_now)}"
            else:
                veredicto = "alineacion guardada"

        results.append({
            "ts": e.get("ts"), "tipo": typ, "jugador": name(pid) if pid else "-",
            "importe": e.get("amount"), "veredicto": veredicto, "detalle": detalle,
            "motivo": e.get("reason", ""),
            # sin `actor` es del agente: el campo se introdujo el 2026-09-17 y las
            # entradas antiguas son todas suyas.
            "actor": e.get("actor") or "agente",
        })
    results.sort(key=lambda r: r["ts"] or "")

    # efecto neto: snapshot del primer dia vs ahora
    first = snapshot(since, "team.json")
    first_mk = snapshot(since, "market.json")
    neto = {}
    if first is not None:
        antes, ahora = squad_ids(first), now_ids
        neto = {
            "plantilla_antes": len(antes), "plantilla_ahora": len(ahora),
            "entraron": [name(p) for p in ahora - antes],
            "salieron": [name(p) for p in antes - ahora],
        }
    if first_mk:
        b0 = (first_mk.get("status") or {}).get("balance")
        if b0 is not None and balance_now is not None:
            neto["caja_antes"], neto["caja_ahora"] = b0, balance_now
            neto["delta_caja"] = balance_now - b0

    if args.as_json:
        print(json.dumps({"desde": since, "acciones": results, "neto": neto},
                         ensure_ascii=False, indent=2))
        return

    print(f"\n=== REVISION DE ACCIONES AUTOMATICAS desde {since} ===\n")
    if not results:
        print("  (ninguna accion ejecutada de verdad en el periodo)\n")
    for r in results:
        quien = "agente" if r["actor"] == "agente" else (
            "relist" if "relist" in r["actor"] else "TÚ")
        print(f"  {r['ts'][5:16]}  [{quien:6}] {r['tipo']:14} {r['jugador'][:16]:18} "
              f"{(r['importe'] or 0)/1e6:6.2f}M  -> {r['veredicto']}")
        if r["detalle"]:
            print(f"                          {r['detalle']}")
    if neto:
        print("\n--- EFECTO NETO ---")
        if "plantilla_antes" in neto:
            print(f"  plantilla: {neto['plantilla_antes']} -> {neto['plantilla_ahora']}")
            if neto["entraron"]:
                print(f"  entraron : {', '.join(neto['entraron'])}")
            if neto["salieron"]:
                print(f"  salieron : {', '.join(neto['salieron'])}")
        if "delta_caja" in neto:
            print(f"  caja     : {neto['caja_antes']:,} -> {neto['caja_ahora']:,} "
                  f"({neto['delta_caja']:+,})".replace(",", "."))

    # estado de riesgo ahora mismo
    lu = [x for x in ((team_now.get("lineup") or {}).get("playersID") or []) if x]
    cap = (team_now.get("lineup") or {}).get("captain")
    n = len(now_ids)
    print("\n--- ESTADO AHORA ---")
    print(f"  plantilla {n} | once {len(lu)} | capitan "
          f"{'SIN FIJAR  <-- riesgo' if not cap else 'fijado'}")
    if n <= 11:
        print(f"  sin banquillo: cualquier venta o baja deja hueco (-4)")
    inj = [name(p["id"]) for p in (team_now.get("players") or [])
           if (allp.get(str(p["id"])) or {}).get("status") in ("injured", "sanctioned")]
    if inj:
        print(f"  puntuan 0 seguro: {', '.join(inj)}")
    print()


if __name__ == "__main__":
    sys.exit(main())
