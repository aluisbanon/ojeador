#!/usr/bin/env python3
"""Marcador: ¿está funcionando la automatización?

review.py dice QUÉ se hizo. Esto dice SI SIRVIÓ. La prioridad declarada del usuario
es el equilibrio entre puntos a corto plazo y valor de mercado, así que mide las dos
cosas y las compara con la liga, no en absoluto:

  - puntos por jornada propios frente a la media y al mejor de la liga
  - posición en la clasificación y cómo se mueve
  - valor de plantilla + caja = patrimonio, y su evolución
  - cuántos huecos de 0 puntos garantizados arrastras (el coste oculto)

Uso:  ./scoreboard.py [--json]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / "skill" / "scripts" / ".venv" / "bin" / "python"
CLIENT = ROOT / "skill" / "scripts" / "biwenger_client.py"
sys.path.insert(0, str(ROOT / "scripts"))
from common import mi_usuario  # noqa: E402
YO = mi_usuario()


def cli(cmd):
    out = subprocess.run([str(PY), str(CLIENT), cmd], capture_output=True, text=True)
    return json.loads(out.stdout)["data"] if out.stdout.strip() else {}


def eur(n):
    return f"{int(n):,} €".replace(",", ".") if n is not None else "?"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args()

    league = cli("league")
    team = cli("team")
    market = cli("market")
    allp = cli("all-players").get("players", {})

    standings = league.get("standings") or []
    if not standings:
        print("no pude leer la clasificación")
        return 1

    # `standings[].played` NO es el número de jornadas (devolvía 1 con 7 disputadas).
    # La fuente fiable es el calendario: `rounds[].status` vale 'finished', 'active'
    # o 'pending'. Ojo, hay jornadas aplazadas que aparecen como entradas aparte
    # ("Jornada 1 (aplazada)", "Jornada 6 (aplazada)"), así que hay que contar
    # entradas cerradas y no fiarse del número de la jornada.
    season = cli("season")
    rounds = season.get("rounds") or []
    jugadas = sum(1 for r in rounds if r.get("status") == "finished") or 1
    en_curso = next((r.get("name") for r in rounds if r.get("status") == "active"), None)

    filas = []
    for s in standings:
        pts = s.get("points") or 0
        tv = s.get("teamValue") or 0
        filas.append({
            "id": s.get("id"), "nombre": s.get("name"), "pos": s.get("position"),
            "puntos": pts, "por_jornada": pts / jugadas,
            "valor_plantilla": tv,
        })
    yo = next((f for f in filas if f["id"] == YO), None)
    if not yo:
        print("no me encuentro en la clasificación")
        return 1

    balance = (market.get("status") or {}).get("balance") or 0
    yo["caja"] = balance
    yo["patrimonio"] = yo["valor_plantilla"] + balance

    otros = [f for f in filas if f["id"] != YO]
    media_pj = sum(f["por_jornada"] for f in filas) / len(filas)
    mejor = max(filas, key=lambda f: f["por_jornada"])
    media_valor = sum(f["valor_plantilla"] for f in filas) / len(filas)

    # coste oculto: slots que puntúan 0 seguro. Un partido aplazado cuenta igual
    # que una lesión: el jugador está sano pero su partido no se juega (L8).
    aplazados = []
    tids_aplazados = {}
    for r in rounds:
        for g in (r.get("games") or []):
            if g.get("status") == "postponed":
                for lado in ("home", "away"):
                    tid = (g.get(lado) or {}).get("id")
                    if tid is not None:
                        tids_aplazados[tid] = r.get("name")
    for p in team.get("players", []):
        i = allp.get(str(p["id"])) or {}
        if i.get("teamID") in tids_aplazados:
            aplazados.append((i.get("name"), "partido aplazado"))

    muertos = []
    for p in team.get("players", []):
        i = allp.get(str(p["id"])) or {}
        if i.get("status") in ("injured", "sanctioned"):
            muertos.append((i.get("name"), i.get("status")))
    n_jug = len(team.get("players", []))

    datos = {
        "jornadas_cerradas": jugadas, "en_curso": en_curso, "yo": yo,
        "media_liga_por_jornada": media_pj, "mejor": mejor,
        "media_valor_plantilla": media_valor,
        "plantilla": n_jug, "slots_muertos": muertos, "aplazados": aplazados,
    }
    if args.as_json:
        print(json.dumps(datos, ensure_ascii=False, indent=2))
        return 0

    print(f"\n=== MARCADOR · {jugadas} jornadas cerradas ===")
    if en_curso:
        print(f"    ({en_curso} en curso, sus puntos aún no cuentan aquí)")
    print()
    print(f"  Posición            {yo['pos']}º de {len(filas)}")
    print(f"  Puntos totales      {yo['puntos']}")
    print(f"  Puntos/jornada      {yo['por_jornada']:.1f}"
          f"   (media liga {media_pj:.1f}, mejor {mejor['por_jornada']:.1f}"
          f" · {mejor['nombre']})")
    d = yo["por_jornada"] - media_pj
    print(f"  {'Por ENCIMA' if d >= 0 else 'Por DEBAJO'} de la media en {abs(d):.1f} pts/jornada")
    print()
    print(f"  Valor plantilla     {eur(yo['valor_plantilla'])}"
          f"   (media liga {eur(media_valor)})")
    print(f"  Caja                {eur(yo['caja'])}")
    print(f"  PATRIMONIO          {eur(yo['patrimonio'])}")
    print()
    print("  --- clasificación ---")
    for f in sorted(filas, key=lambda x: x["pos"] or 99):
        marca = " <- YO" if f["id"] == YO else ""
        print(f"  {f['pos']:2}. {f['nombre'][:22]:24}{f['puntos']:5} pts "
              f"({f['por_jornada']:5.1f}/j)  plantilla {eur(f['valor_plantilla']):>14}{marca}")
    print()
    print("  --- coste oculto ---")
    print(f"  plantilla: {n_jug} jugadores"
          + ("  (sin banquillo: cualquier baja es -4)" if n_jug <= 11 else ""))
    cero = muertos + aplazados
    if cero:
        print(f"  slots que puntúan 0 seguro: {len(cero)} -> "
              + ", ".join(f"{n} ({s})" for n, s in cero))
        print(f"  coste estimado: ~{len(cero)} x la media de un titular, esta jornada")
    else:
        print("  ningún jugador lesionado, sancionado ni con partido aplazado")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
