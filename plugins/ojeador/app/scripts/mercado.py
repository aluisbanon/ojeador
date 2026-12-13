#!/usr/bin/env python3
"""El mercado con las dos señales que importan: rendimiento y DIRECCIÓN del precio.

Complementa a `bw squad` (que hace lo mismo con tu plantilla). Existe por L10: las
tendencias de precio persisten el ~95% de los días, así que al comprar hay que preferir
lo que sube — y hasta ahora el agente no tenía forma de ver eso del mercado sin pedir
la ficha de cada jugador uno a uno.

La señal NO es la variación media de varios días: eso esconde los giros. Es el
incremento diario y su derivada (ver L9 regla 4 y L10).

Uso:
    ./mercado.py                    # mercado con señales, ordenado por racha reciente
    ./mercado.py --max-precio 8000000
    ./mercado.py --persistencia     # vuelve a medir el 94,8% con datos de hoy
    ./mercado.py --json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from common import score_id, load_config, run_client  # noqa: E402

POS = {1: "POR", 2: "DEF", 3: "MED", 4: "DEL"}
SCORE_ID = score_id()  # sistema de puntuación de tu liga (config.json)


def cj(cfg, *args):
    p = run_client(cfg, list(args), timeout=90)
    if p.returncode != 0:
        raise RuntimeError(f"{args}: {(p.stderr or '')[:160]}")
    return json.loads(p.stdout)


def senal_precio(prices) -> tuple[str, float | None, int | None]:
    """(señal, % vs pico de 15 días, incremento de hoy)."""
    if not prices or len(prices) < 3:
        return "?", None, None
    hoy = prices[-1][1] - prices[-2][1]
    ayer = prices[-2][1] - prices[-3][1]
    pico = max(x[1] for x in prices[-15:])
    vs = (prices[-1][1] - pico) / pico * 100 if pico else None
    if hoy < 0 <= ayer:
        s = "GIRO-HOY"
    elif hoy < 0:
        s = "cayendo"
    elif 0 < hoy < ayer:
        s = "frenando"
    elif hoy > 0:
        s = "subiendo"
    else:
        s = "plano"
    return s, vs, hoy


def medir_persistencia(cfg, muestra=60) -> dict:
    """Re-mide el dato que sostiene L10, para que no se convierta en folclore.

    Si esta cifra cayera mucho (digamos por debajo del 80%), L10 habria dejado de ser
    valida y habria que revisarla en vez de seguir aplicandola por inercia.
    """
    allp = cj(cfg, "all-players")["data"]["players"]
    caros = sorted((v for v in allp.values() if (v.get("price") or 0) > 1_000_000),
                   key=lambda v: -(v.get("price") or 0))[:muestra]
    mismo = distinto = 0
    rachas = []
    for i in caros:
        try:
            pr = cj(cfg, "player", i["slug"])["data"].get("prices") or []
        except Exception:  # noqa: BLE001
            continue
        d = [pr[k][1] - pr[k - 1][1] for k in range(1, len(pr))][-60:]
        d = [x for x in d if x != 0]
        if len(d) < 10:
            continue
        r = 1
        for k in range(1, len(d)):
            if (d[k] > 0) == (d[k - 1] > 0):
                mismo += 1
                r += 1
            else:
                distinto += 1
                rachas.append(r)
                r = 1
        rachas.append(r)
    tot = mismo + distinto
    return {"muestra": len(caros), "observaciones": tot,
            "persistencia_pct": round(mismo / tot * 100, 1) if tot else None,
            "racha_media_dias": round(sum(rachas) / len(rachas), 1) if rachas else None}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-precio", type=int, default=None)
    ap.add_argument("--persistencia", action="store_true")
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args()
    cfg = load_config()

    if args.persistencia:
        r = medir_persistencia(cfg)
        print(json.dumps(r, ensure_ascii=False, indent=2) if args.as_json else
              f"persistencia de la tendencia: {r['persistencia_pct']}% "
              f"({r['observaciones']} observaciones, {r['muestra']} jugadores)\n"
              f"racha media en la misma dirección: {r['racha_media_dias']} días\n"
              f"\n(L10 se apoya en esta cifra; si baja del 80% hay que revisarla)")
        return 0

    mk = cj(cfg, "market")["data"]
    allp = cj(cfg, "all-players")["data"]["players"]
    team = cj(cfg, "team")["data"]
    mios = {p["id"] for p in team.get("players", [])}

    filas = []
    for s in mk.get("sales") or []:
        pid = s["player"]["id"] if isinstance(s.get("player"), dict) else s.get("player")
        i = allp.get(str(pid)) or {}
        if not i:
            continue
        u = s.get("user")
        suelo = (s.get("price") or 0) if u is None else (i.get("price") or 0)
        if args.max_precio and suelo > args.max_precio:
            continue
        try:
            d = cj(cfg, "player", i["slug"])["data"]
        except Exception:  # noqa: BLE001
            continue
        pts = [x for x in [(r.get("points") or {}).get(SCORE_ID)
                           for r in (d.get("reports") or [])] if x is not None]
        m3 = sum(pts[-3:]) / len(pts[-3:]) if pts else 0.0
        sen, vs, hoy = senal_precio(d.get("prices") or [])
        filas.append({
            "id": pid, "nombre": i.get("name"), "pos": POS.get(i.get("position")),
            "suelo": suelo, "valor": i.get("price"), "media3": round(m3, 1),
            "puntos": i.get("points") or 0, "senal": sen, "vs_pico_15d": vs,
            "incremento_hoy": hoy, "estado": i.get("status"),
            "vendedor": u["name"] if u else None, "libre": u is None,
            "mio": pid in mios,
        })

    orden = {"subiendo": 0, "frenando": 1, "plano": 2, "GIRO-HOY": 3, "cayendo": 4, "?": 5}
    filas.sort(key=lambda f: (orden.get(f["senal"], 9), -f["media3"]))

    if args.as_json:
        print(json.dumps(filas, ensure_ascii=False, indent=2))
        return 0

    print(f"\n{'POS':4}{'jugador':17}{'suelo':>9}{'med3':>6}{'tot':>5} "
          f"{'señal':10}{'hoy':>9}{'vsPico':>8}  origen")
    for f in filas:
        if f["mio"]:
            continue
        vs = f"{f['vs_pico_15d']:+7.1f}%" if f["vs_pico_15d"] is not None else "      ?"
        inc = f"{f['incremento_hoy']:+9,}".replace(",", ".") if f["incremento_hoy"] is not None else "        ?"
        sen = "⚠️GIRO" if f["senal"] == "GIRO-HOY" else f["senal"]
        origen = "LIBRE 07:00" if f["libre"] else f"de {f['vendedor'][:16]}"
        mal = "" if f["estado"] == "ok" else f" ⚠️{f['estado']}"
        print(f"{f['pos'] or '?':4}{(f['nombre'] or '?')[:15]:17}{f['suelo']/1e6:8.2f}M"
              f"{f['media3']:6.1f}{f['puntos']:5} {sen:10}{inc}{vs}  {origen}{mal}")
    print("\nL10: la dirección de hoy se mantiene ~95% de los días (racha media 14 días).")
    print("Al comprar, prefiere `subiendo`; desconfía de `cayendo` aunque esté barato.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
