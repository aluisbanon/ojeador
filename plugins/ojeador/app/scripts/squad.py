#!/usr/bin/env python3
"""Plantilla propia enriquecida en UNA llamada: posición, precio, estado y racha.

Existe por lo que se vio en los `permission_denials` de la pasada del 2026-09-17: el
agente necesitaba esto y no lo tenía, así que intentó (a) un bucle `for` sobre
`bw player`, (b) escribir un script temporal y ejecutarlo. Las dos cosas están
bloqueadas a propósito, así que gastó turnos y dejó un fichero huérfano sin poder
borrarlo. Darle el dato hecho es más barato que ampliarle los permisos.

Incluye lo que hace falta para aplicar las reglas aprobadas:
  - racha real leída de `reports[].points["1"]` (scoreID de esta liga, ver L5)
  - `status`/`fitness` para marcar los 0 garantizados
  - si su equipo tiene el partido APLAZADO en la ronda relevante (L8)
  - si está en el once y si es el capitán
  - si está listado en venta

Uso:  ./squad.py [--json]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from common import score_id, load_config, run_client  # noqa: E402

POS = {1: "POR", 2: "DEF", 3: "MED", 4: "DEL"}
SCORE_ID = score_id()  # sistema de puntuación de tu liga (config.json)


def cj(cfg, *args):
    proc = run_client(cfg, list(args), timeout=90)
    if proc.returncode != 0:
        raise RuntimeError(f"{args}: {(proc.stderr or '')[:200]}")
    return json.loads(proc.stdout)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args()

    cfg = load_config()
    team = cj(cfg, "team")["data"]
    db = cj(cfg, "all-players")["data"]
    allp, teams = db.get("players") or {}, db.get("teams") or {}
    season = cj(cfg, "season")["data"]

    tn = lambda i: (teams.get(str(i)) or {}).get("name") or f"#{i}"

    # Qué equipos JUEGAN en la ronda activa. Se calcula en positivo a propósito:
    # un partido aplazado se mueve a una ronda nueva (`part`+1), así que buscar
    # `postponed` DENTRO de la ronda activa no lo encuentra -- la J6 activa no tenía
    # el Levante-Athletic, estaba ya en la part 3. Lo fiable es: si tu equipo no
    # tiene partido en la ronda activa, no puntúas (L8).
    rondas = season.get("rounds") or []
    activa = next((r for r in rondas if r.get("status") == "active"), None)
    juegan = set()
    if activa:
        for g in activa.get("games") or []:
            if g.get("status") == "postponed":
                continue
            for lado in ("home", "away"):
                tid = (g.get(lado) or {}).get("id")
                if tid is not None:
                    juegan.add(tid)

    lineup = team.get("lineup") or {}
    once = [x for x in (lineup.get("playersID") or []) if x]
    capitan = (lineup.get("captain") or {}).get("id")
    listados = {m.get("playerID"): m.get("price") for m in (team.get("market") or [])}

    filas = []
    for p in team.get("players") or []:
        pid = p["id"]
        i = allp.get(str(pid)) or {}
        slug = i.get("slug")
        pts_ronda = []
        if slug:
            try:
                d = cj(cfg, "player", slug)["data"]
                pts_ronda = [(r.get("points") or {}).get(SCORE_ID)
                             for r in (d.get("reports") or [])]
            except Exception:  # noqa: BLE001
                pass
        # Señal de INFLEXIÓN, no solo tendencia. Una media de 7 días esconde un giro:
        # el 2026-09-21 Mariano marcaba +5,0% a 7 días y ya había hecho techo el día
        # anterior (incrementos +110k -> +70k -> +20k -> +10k -> -30k). Con la media
        # se concluyó "activo que sube" y se estuvo a punto de bloquear una venta
        # justo en el pico. Lo que manda es el incremento DIARIO y su derivada.
        prec = []
        try:
            prec = (cj(cfg, "player", slug)["data"].get("prices") or []) if slug else []
        except Exception:  # noqa: BLE001
            prec = []
        senal, vs_pico = "", None
        if len(prec) >= 3:
            hoy_d = prec[-1][1] - prec[-2][1]
            ayer_d = prec[-2][1] - prec[-3][1]
            pico = max(x[1] for x in prec[-15:])
            vs_pico = (prec[-1][1] - pico) / pico * 100 if pico else None
            if hoy_d < 0 <= ayer_d:
                senal = "GIRO-HOY"
            elif hoy_d < 0:
                senal = "cayendo"
            elif 0 < hoy_d < ayer_d:
                senal = "frenando"
            elif hoy_d > 0:
                senal = "subiendo"
            else:
                senal = "plano"

        l3 = [x for x in pts_ronda[-3:] if x is not None]
        l5 = [x for x in pts_ronda[-5:] if x is not None]
        estado = i.get("status")
        motivo_cero = None
        if estado in ("injured", "sanctioned"):
            motivo_cero = estado
        elif juegan and i.get("teamID") not in juegan:
            motivo_cero = "su equipo NO juega esta jornada"
        elif not pts_ronda:
            motivo_cero = "sin minutos esta temporada"

        filas.append({
            "id": pid, "nombre": i.get("name"), "pos": POS.get(i.get("position")),
            "equipo": tn(i.get("teamID")), "precio": i.get("price"),
            "incremento": i.get("priceIncrement"),
            "puntos_totales": i.get("points"), "estado": estado,
            "ultimas_jornadas": pts_ronda[-6:],
            "media3": round(sum(l3) / len(l3), 1) if l3 else None,
            "media5": round(sum(l5) / len(l5), 1) if l5 else None,
            "en_once": pid in once, "es_capitan": pid == capitan,
            "listado_a": listados.get(pid),
            "senal_precio": senal, "vs_pico_15d": round(vs_pico, 1) if vs_pico is not None else None,
            "puntua_cero_por": motivo_cero,
        })

    filas.sort(key=lambda f: (f["pos"] or "Z", -(f["media3"] or -1)))
    out = {
        "plantilla": len(filas), "en_once": len(once),
        "formacion": lineup.get("type"), "capitan_id": capitan,
        "listados": len(listados),
        "cero_garantizado": [f["nombre"] for f in filas if f["puntua_cero_por"]],
        "jugadores": filas,
    }

    if args.as_json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    print(f"plantilla {out['plantilla']} · once {out['en_once']} · formación "
          f"{out['formacion']} · listados {out['listados']}/5")
    print(f"{'POS':4}{'jugador':18}{'equipo':12}{'precio':>9}{'vs pico':>9} "
          f"{'señal':10}{'med3':>6} estado")
    for f in filas:
        marcas = ("C" if f["es_capitan"] else " ") + ("*" if f["en_once"] else " ")
        ult = " ".join(f"{x:>3}" if x is not None else " --" for x in f["ultimas_jornadas"])
        nota = f["puntua_cero_por"] or ""
        venta = f"  [venta {f['listado_a']}]" if f["listado_a"] else ""
        vp = f"{f['vs_pico_15d']:+7.1f}%" if f.get('vs_pico_15d') is not None else "       ?"
        sen = f['senal_precio'] or ""
        if sen == "GIRO-HOY":
            sen = "⚠️GIRO"
        print(f"{f['pos'] or '?':4}{(f['nombre'] or '?')[:16]:18}{f['equipo'][:10]:12}"
              f"{(f['precio'] or 0)/1e6:8.2f}M{vp} {sen:10}"
              f"{f['media3'] if f['media3'] is not None else 0:6.1f} {marcas} {nota}{venta}")
    if out["cero_garantizado"]:
        print(f"\n0 garantizado: {', '.join(out['cero_garantizado'])}")
    print("\nC = capitán, * = en el once")
    return 0


if __name__ == "__main__":
    sys.exit(main())
