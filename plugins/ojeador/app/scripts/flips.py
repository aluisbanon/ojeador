#!/usr/bin/env python3
"""Candidatos a FLIP: comprar barato lo que sube y revenderlo al mercado a goteo.

Idea del usuario (2026-09-17): fichar jugadores baratos cuyo valor sube (o al menos
no cae), listarlos al dia siguiente y aceptar solo si el mercado ofrece por encima
del valor. Si ofrece menos, no se acepta y se sigue listado.

MEDIDO CON DATOS REALES (15 ofertas del mercado en el ledger, 13 unicas):

    ratio oferta/valor:  84,4 · 96,1 · 98,5 · 99,4 · 100,4 · 101,0 · 102,1
                         102,4 · 102,5 · 102,5 · 102,6 · 102,7 · 103,9
    mediana 102,1%   techo 103,9%   por encima del valor: 9 de 13

De ahi salen las dos conclusiones que gobiernan este script:

1. **El ruido de las ofertas da como maximo ~+4%.** En un jugador de 150.000 € son
   6.000 €. Es un goteo de verdad, no una mina: el margen por si solo no justifica
   gastar una de las 5 plazas de venta durante dias.
2. **El motor real es la REVALORIZACION.** Un jugador que sube un 3% diario aporta
   mas en tres dias que todo el ruido de las ofertas. Por eso aqui se rankea por
   tendencia medida sobre `prices[]`, no por lo barato que sea.

Y la restriccion que manda sobre todo: **pujar el suelo**. Si hay que pagar un +10%
para ganar la subasta (L1b), el margen desaparece. Un flip solo tiene sentido al
suelo, y perder la puja no cuesta nada (el dinero vuelve), asi que una puja al suelo
es una opcion gratis: se lanzan varias y se gana alguna.

Uso:  ./flips.py [--max-precio 600000] [--json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from common import load_config, run_client  # noqa: E402

POS = {1: "POR", 2: "DEF", 3: "MED", 4: "DEL"}
RATIO_MEDIANO = 1.021    # oferta tipica del mercado sobre el valor
RATIO_TECHO = 1.039      # mejor oferta observada


def cj(cfg, *args):
    proc = run_client(cfg, list(args), timeout=90)
    if proc.returncode != 0:
        raise RuntimeError(f"{args}: {(proc.stderr or '')[:200]}")
    return json.loads(proc.stdout)


def tendencia(prices, dias):
    """% de variacion en los ultimos `dias` puntos de `prices` ([[YYMMDD, precio]])."""
    if not prices or len(prices) < dias + 1:
        return None
    ini, fin = prices[-(dias + 1)][1], prices[-1][1]
    if not ini:
        return None
    return (fin - ini) / ini * 100


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-precio", type=int, default=600_000,
                    help="techo de precio del candidato (def. 600.000)")
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args()

    cfg = load_config()
    mk = cj(cfg, "market")["data"]
    team = cj(cfg, "team")["data"]
    allp = cj(cfg, "all-players")["data"]["players"]

    balance = (mk.get("status") or {}).get("balance") or 0
    comprometido = sum(
        o.get("amount") or 0 for o in (team.get("offers") or [])
        if o.get("status") == "waiting" and (o.get("from") or {}).get("id"))
    gastable = balance - comprometido
    listados = len(team.get("market") or [])
    huecos = 5 - listados
    mios = {p["id"] for p in (team.get("players") or [])}

    cands = []
    for s in mk.get("sales") or []:
        pid = s["player"]["id"] if isinstance(s.get("player"), dict) else s.get("player")
        if pid in mios:
            continue
        i = allp.get(str(pid)) or {}
        valor = i.get("price") or 0
        if not valor or valor > args.max_precio:
            continue
        dueno = s.get("user")
        # suelo real: libre -> precio de listado; de un manager -> su valor de mercado
        suelo = (s.get("price") or 0) if dueno is None else valor
        if suelo > gastable:
            continue

        prices = []
        try:
            prices = cj(cfg, "player", i["slug"])["data"].get("prices") or []
        except Exception:  # noqa: BLE001
            pass

        t1, t3, t7 = tendencia(prices, 1), tendencia(prices, 3), tendencia(prices, 7)
        venta_tipica = valor * RATIO_MEDIANO
        venta_techo = valor * RATIO_TECHO
        cands.append({
            "id": pid, "nombre": i.get("name"), "pos": POS.get(i.get("position")),
            "estado": i.get("status"), "puntos": i.get("points"),
            "suelo": suelo, "valor": valor, "incremento": i.get("priceIncrement"),
            "libre": dueno is None, "vendedor": (dueno or {}).get("name"),
            "t1": t1, "t3": t3, "t7": t7,
            "margen_tipico": round(venta_tipica - suelo),
            "margen_techo": round(venta_techo - suelo),
            "trampa": (t3 is not None and t3 < 0),
        })

    # ranking: primero los que suben (t3), luego por margen
    cands.sort(key=lambda c: (-(c["t3"] if c["t3"] is not None else -99),
                              -c["margen_tipico"]))

    out = {"caja_gastable": gastable, "listados": listados, "huecos_venta": huecos,
           "candidatos": cands}
    if args.as_json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    print(f"\ncaja gastable {gastable:,} € · listados {listados}/5 "
          f"· huecos libres {huecos}".replace(",", "."))
    if huecos <= 0:
        print("  ⚠️ SIN hueco de venta: un flip no se podria listar. Nada que hacer.")
    print(f"\n{'POS':4}{'jugador':18}{'suelo':>9}{'valor':>9}"
          f"{'1d':>7}{'3d':>7}{'7d':>7}{'margen':>9}  origen")
    for c in cands:
        f = lambda v: f"{v:+6.1f}%" if v is not None else "     ?"
        origen = "LIBRE 07:00" if c["libre"] else f"de {c['vendedor'][:14]}"
        marca = " ⚠️cae" if c["trampa"] else ""
        print(f"{c['pos'] or '?':4}{(c['nombre'] or '?')[:16]:18}"
              f"{c['suelo']/1e6:8.2f}M{c['valor']/1e6:8.2f}M"
              f"{f(c['t1'])}{f(c['t3'])}{f(c['t7'])}"
              f"{c['margen_tipico']:>+9,}  {origen}{marca}".replace(",", "."))
    if not cands:
        print("  (ninguno: nada barato en el mercado que quepa en la caja)")
    print(f"\nmargen = venta esperada al {RATIO_MEDIANO:.3f} del valor (mediana real "
          f"del mercado) menos el suelo de puja.")
    print("Pujar SIEMPRE el suelo + unos miles: pagar prima destruye el margen (L1a).")
    print("Perder la puja no cuesta nada, así que varias pujas al suelo son gratis.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
