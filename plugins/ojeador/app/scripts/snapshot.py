#!/usr/bin/env python3
"""Congela el estado de Biwenger del día en data/YYYY-MM-DD/.

Cada subcomando del cliente se guarda en su propio fichero. Si un subcomando
falla, se anota el error y se sigue: un snapshot parcial vale mas que ninguno.
"""
from __future__ import annotations

import datetime as dt
import json
import shutil
import sys

from common import DATA, log, load_config, run_client, snapshot_dir, today


def capture(cfg: dict, out_dir) -> dict:
    report = {"day": today(), "ok": [], "failed": {}}
    for subcmd, filename in cfg["snapshot"]["commands"].items():
        if subcmd.startswith("_"):
            continue
        try:
            proc = run_client(cfg, [subcmd])
        except Exception as exc:  # noqa: BLE001
            report["failed"][subcmd] = repr(exc)
            log(f"snapshot {subcmd}: excepción {exc!r}", level="ERROR")
            continue
        if proc.returncode != 0:
            report["failed"][subcmd] = (proc.stderr or "").strip()[:500]
            log(f"snapshot {subcmd}: rc={proc.returncode}", level="ERROR")
            continue
        payload = proc.stdout.strip()
        try:
            parsed = json.loads(payload)
        except json.JSONDecodeError:
            # El cliente imprime texto legible: lo guardamos envuelto.
            parsed = {"_raw": payload}
        (out_dir / filename).write_text(
            json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        report["ok"].append(subcmd)
        log(f"snapshot {subcmd} -> {filename}")
    return report


def prune(keep_days: int) -> None:
    cutoff = (dt.date.today() - dt.timedelta(days=keep_days)).isoformat()
    for child in sorted(DATA.glob("20*-*-*")):
        if child.is_dir() and child.name < cutoff:
            shutil.rmtree(child, ignore_errors=True)
            log(f"purgado snapshot antiguo {child.name}")


def destilar_season(out_dir) -> None:
    """Deja un `season-digest.json` pequeño al lado del `season.json` completo.

    `season.json` pesa ~426 KB porque incluye los 380 partidos de la temporada con
    sus fechas. De todo eso, para decidir solo hacen falta: el calendario de rondas
    sin partidos (4,5 KB) y los partidos de las rondas que importan ahora (la activa,
    la siguiente y cualquiera con un aplazado). El resto es lastre que se paga en
    contexto en cada ejecucion sin aportar nada.

    El fichero completo se sigue guardando: si alguna vez hace falta el calendario
    entero, esta ahi.
    """
    src = out_dir / "season.json"
    if not src.exists():
        return
    try:
        rounds = (json.loads(src.read_text(encoding="utf-8")).get("data") or {}).get("rounds") or []
    except (json.JSONDecodeError, OSError):
        return

    ahora = dt.datetime.now().timestamp()
    futuras = [r for r in rounds if isinstance(r.get("start"), int) and r["start"] > ahora]
    siguiente = min(futuras, key=lambda r: r["start"])["id"] if futuras else None
    relevantes = {siguiente}
    for r in rounds:
        if r.get("status") == "active":
            relevantes.add(r.get("id"))
        if any(g.get("status") == "postponed" for g in (r.get("games") or [])):
            relevantes.add(r.get("id"))

    # Fechas legibles junto a los timestamps: el agente no tiene permitido `date -r`
    # y en la pasada del 2026-09-17 gastó turnos intentando convertirlos (visto en
    # permission_denials). Darselo ya hecho elimina la friccion.
    def legible(ts):
        # Una ronda de recuperacion sin fecha confirmada trae `start: 0` (NO null),
        # que formateado da "1970-01-01" y es una fecha falsa que puede despistar.
        if not isinstance(ts, (int, float)) or ts <= 0:
            return "sin fecha confirmada"
        return dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M (%a)")

    out, aplazados = [], []
    for r in rounds:
        fila = {k: v for k, v in r.items() if k != "games"}
        fila["n_games"] = len(r.get("games") or [])
        fila["start_legible"] = legible(r.get("start"))
        fila["end_legible"] = legible(r.get("end"))
        if r.get("id") in relevantes:
            fila["games"] = r.get("games") or []
        out.append(fila)
        for g in (r.get("games") or []):
            if g.get("status") == "postponed":
                aplazados.append({
                    "ronda": r.get("name"), "ronda_id": r.get("id"), "part": r.get("part"),
                    "estado_ronda": r.get("status"), "date": g.get("date"),
                    "date_legible": legible(g.get("date")),
                    "equipos": [(g.get("home") or {}).get("id"), (g.get("away") or {}).get("id")],
                })

    digest = {
        "_nota": ("Destilado de season.json. `games` solo viene en la ronda activa, la "
                  "siguiente y las que tengan partidos aplazados; en el resto esta "
                  "`n_games`. Para el calendario completo, season.json."),
        "ahora_legible": legible(ahora),
        "siguiente_ronda_id": siguiente,
        "siguiente_ronda_start_legible": next(
            (legible(r.get("start")) for r in rounds if r.get("id") == siguiente), None),
        "rondas_cerradas": sum(1 for r in rounds if r.get("status") == "finished"),
        "aplazados": aplazados,
        "rounds": out,
    }
    (out_dir / "season-digest.json").write_text(
        json.dumps({"data": digest}, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    cfg = load_config()
    out_dir = snapshot_dir()
    out_dir.mkdir(parents=True, exist_ok=True)

    report = capture(cfg, out_dir)
    destilar_season(out_dir)
    (out_dir / "_snapshot.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    prune(int(cfg["snapshot"].get("keep_days", 400)))

    if not report["ok"]:
        log("snapshot vacío: ningún subcomando respondió", level="ERROR")
        return 2
    if report["failed"]:
        log(f"snapshot parcial, fallaron: {', '.join(report['failed'])}", level="WARN")
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
