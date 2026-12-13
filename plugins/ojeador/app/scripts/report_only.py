#!/usr/bin/env python3
"""Informe sin modelo: exposición económica y estado, a partir del snapshot.

No invoca a Claude. Su única razón de ser es que el aviso de la mañana no gaste
cuota: contar cómo quedó el cierre es aritmética, no un juicio.
"""
from __future__ import annotations

import json
import sys

import exposure
from common import STATE, eur, load_config, log, paused, snapshot_dir


def leer(nombre: str):
    p = snapshot_dir() / nombre
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def main() -> int:
    cfg = load_config()
    exp = exposure.compute(leer("market.json"), leer("team.json"), leer("home.json"),
                           season=leer("season.json"))

    partes = []
    if exp["committed"]:
        partes.append(f"{len(exp['committed_detail'])} puja(s) pendiente(s) por {eur(exp['committed'])}")
    if exp["sales_detail"]:
        partes.append(f"{len(exp['sales_detail'])} jugador(es) en venta")
    if exp["hours_to_deadline"] is not None:
        partes.append(f"{exp['hours_to_deadline']}h hasta el fin de {exp['deadline_label']}")

    resumen = "Informe automático (sin análisis). " + " · ".join(partes) if partes else \
              "Informe automático (sin análisis). Nada pendiente."

    if exp["risk_negative_at_kickoff"]:
        resumen += (f" ATENCIÓN: en el peor caso empiezas {exp['deadline_label']} en negativo "
                    f"({eur(exp['covered_balance'])}). Pon jugadores en venta o retira alguna puja.")

    salida = {
        "day": snapshot_dir().name,
        "dry_run": True,
        "paused": paused(),
        "balance": exp["balance"],
        "players_on_sale": len(exp["sales_detail"]),
        "maximum_bid": exp["maximum_bid"],
        "exposure": exp,
        "summary": resumen,
        "executed": [], "simulated": [], "needs_confirm": [], "failed": [], "rejected": [],
    }
    (STATE / "last-run.json").write_text(json.dumps(salida, ensure_ascii=False, indent=2), encoding="utf-8")
    log("informe generado sin usar el modelo")
    print(json.dumps(salida, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
