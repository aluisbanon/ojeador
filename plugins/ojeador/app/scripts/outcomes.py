#!/usr/bin/env python3
"""Seguimiento minimo de rentabilidad de fichajes reales.

Version minima (2026-09-11), acordada con el usuario: gana/pierde + plusvalia.
Los puntos por jornada se dejan para una segunda vuelta, una vez esto este
validado contra 2-3 casos reales.

Fuente de verdad: el ledger de la skill (data/ledger.json, construido por
ledger_harvester.py a partir del tablon REAL de Biwenger) -- cubre todas las
compras/ventas reales de mi cuenta sin importar que script las ejecuto, a
diferencia de state/ledger.jsonl (el log del propio proyecto), que solo
registra lo que paso por apply_plan.py y se usa aqui unicamente para
recuperar la `reason` dada en su momento, cuando la haya.

No hace llamadas caras por su cuenta salvo cuando se pide el precio vivo de
lo que sigue en cartera -- pensado para invocarse bajo demanda (comando
`rendimiento` en Telegram), no colgado del watch de cada hora.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import mi_usuario, STATE, eur, load_config, load_players_index, log, player_label, run_client  # noqa: E402

ME = mi_usuario()
PROJECT_LEDGER = STATE / "ledger.jsonl"


def _skill_ledger_path(cfg: dict) -> Path:
    script = Path(cfg["agent"]["client_script"]).resolve()
    return script.parent.parent / "data" / "ledger.json"


def load_skill_ledger(cfg: dict) -> dict:
    path = _skill_ledger_path(cfg)
    if not path.exists():
        return {"entries": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def load_reasons() -> dict:
    """player_id -> lista de acciones ejecutadas por el proyecto (para recuperar `reason`)."""
    out: dict[int, list[dict]] = {}
    if not PROJECT_LEDGER.exists():
        return out
    for line in PROJECT_LEDGER.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if row.get("status") != "executed" or row.get("player") is None:
            continue
        out.setdefault(row["player"], []).append(row)
    return out


def find_reason(reasons: dict, player_id: int, amount: int) -> str:
    for row in reasons.get(player_id, []):
        if row.get("amount") == amount or row.get("_amount") == amount:
            return row.get("reason") or ""
    return ""


def build_positions(cfg: dict) -> list[dict]:
    ledger = load_skill_ledger(cfg)
    entries = list(ledger.get("entries", {}).values())
    reasons = load_reasons()

    buys = sorted([e for e in entries if e.get("user_id") == ME and e.get("type") in ("market", "transfer_buy")],
                 key=lambda e: e["date"])
    sells = sorted([e for e in entries if e.get("user_id") == ME and e.get("type") == "transfer"],
                   key=lambda e: e["date"])

    sells_by_player: dict[int, list[dict]] = {}
    for s in sells:
        sells_by_player.setdefault(s["player"], []).append(s)

    positions = []
    for b in buys:
        pid = b["player"]
        candidatas = [s for s in sells_by_player.get(pid, []) if s["date"] > b["date"]]
        reason = find_reason(reasons, pid, b["amount"])
        if candidatas:
            s = candidatas[0]
            sells_by_player[pid].remove(s)
            positions.append({
                "player": pid, "estado": "vendido",
                "precio_compra": b["amount"], "fecha_compra": b["date"],
                "precio_venta": s["amount"], "fecha_venta": s["date"],
                "resultado": s["amount"] - b["amount"],
                "razon": reason,
            })
        else:
            positions.append({
                "player": pid, "estado": "en_cartera",
                "precio_compra": b["amount"], "fecha_compra": b["date"],
                "razon": reason,
            })

    # Ventas sin compra emparejada = jugadores de la plantilla inicial aleatoria
    # (nunca comprados en el mercado, así que no hay coste real que restar).
    for pid, restantes in sells_by_player.items():
        for s in restantes:
            positions.append({
                "player": pid, "estado": "vendido_sin_compra",
                "precio_venta": s["amount"], "fecha_venta": s["date"],
                "razon": find_reason(reasons, pid, s["amount"]),
            })
    return positions


def enrich_live_prices(cfg: dict, positions: list[dict]) -> None:
    """Solo para lo que sigue en cartera. Una llamada real por jugador -- caro, por eso
    no se hace en cada pasada del watch, solo cuando alguien pide el informe."""
    for p in positions:
        if p["estado"] != "en_cartera":
            continue
        try:
            proc = run_client(cfg, ["player", str(p["player"])])
            if proc.returncode != 0:
                continue
            data = json.loads(proc.stdout)
            p["precio_actual"] = data["data"]["price"]
            p["resultado"] = p["precio_actual"] - p["precio_compra"]
        except Exception as exc:  # noqa: BLE001
            log(f"outcomes: no pude refrescar precio de {p['player']}: {exc!r}", level="WARN")


def render(positions: list[dict], players: dict) -> str:
    if not positions:
        return ("Sin fichajes reales registrados todavía — se rellena solo en cuanto haya "
                "una compra real en el ledger.")
    lines = ["*Rendimiento de fichajes reales* (versión mínima: gana/pierde + plusvalía, "
            "sin puntos todavía)"]
    for p in sorted(positions, key=lambda x: x.get("fecha_compra") or x.get("fecha_venta"), reverse=True):
        nombre = player_label(players, p["player"])
        if p["estado"] == "vendido_sin_compra":
            lines.append(f"⚪ {nombre}: vendido por {eur(p['precio_venta'])} "
                        f"(de la plantilla inicial, sin coste de compra registrado)")
        elif p["estado"] == "vendido":
            signo = "🟢" if p["resultado"] >= 0 else "🔴"
            lines.append(f"{signo} {nombre}: compra {eur(p['precio_compra'])} → "
                        f"venta {eur(p['precio_venta'])} = **{eur(p['resultado'])}**")
        else:
            actual = p.get("precio_actual")
            if actual is None:
                lines.append(f"⏳ {nombre}: en cartera, compra {eur(p['precio_compra'])} "
                            f"(precio actual no consultado esta vez)")
            else:
                signo = "🟢" if p["resultado"] >= 0 else "🔴"
                lines.append(f"{signo} {nombre}: en cartera, compra {eur(p['precio_compra'])} "
                            f"→ vale ahora {eur(actual)} = **{eur(p['resultado'])}** (no realizado)")
        if p.get("razon"):
            lines.append(f"    _{p['razon'][:150]}_")
    return "\n".join(lines)


def main() -> int:
    cfg = load_config()
    positions = build_positions(cfg)
    enrich_live_prices(cfg, positions)
    players = load_players_index(cfg)
    print(render(positions, players))
    return 0


if __name__ == "__main__":
    sys.exit(main())
