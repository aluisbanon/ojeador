#!/usr/bin/env python3
"""Proyección del bono de fin de jornada, usando puntos YA confirmados de
partidos ya acabados dentro de la ronda activa.

Fórmula validada contra 24/27 bonos reales históricos (2026-09-11, ver
`bid_budget_estimation.md`):

    bono = 500.000€ fijo + puntos_de_la_ronda × 50.000€

(3 excepciones conocidas y sin explicar del todo -- una parece un castigo por
estar en negativo, dos parecen el bonus de "Super Pica"; ver la referencia.)

Esto da un SUELO creciente durante la jornada, no la cifra final: los
titulares que todavía no han jugado se excluyen del cómputo (podrían sumar o
restar puntos). Pensado para consulta bajo demanda (comando `bono` en
Telegram), no para colgarse del watch de cada hora -- cada llamada hace una
petición por titular (~11).

⚠️ SIN VERIFICAR EN VIVO todavía (escrito 2026-09-11 antes de que empezara la
Jornada 5): no está confirmado si `reports[]` se actualiza en tiempo real
según van acabando los partidos de la ronda activa, ni si el capitán duplica
puntos en este cómputo. Primera prueba real pendiente para esta noche.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import score_id, mi_usuario, eur, load_config, load_players_index, log, player_label, run_client  # noqa: E402

BONUS_FIXED = 500_000
BONUS_PER_POINT = 50_000
SCORE_ID = score_id()  # sistema de puntuación de tu liga (config.json)
ME = mi_usuario()


def _d(node, *path, default=None):
    for key in path:
        if not isinstance(node, dict):
            return default
        node = node.get(key)
    return node if node is not None else default


def fetch(cfg: dict, subcmd: str, *args: str) -> dict:
    try:
        proc = run_client(cfg, [subcmd, *args])
    except Exception as exc:  # noqa: BLE001
        log(f"round_bonus: {subcmd} excepcion {exc!r}", level="ERROR")
        return {}
    if proc.returncode != 0:
        log(f"round_bonus: {subcmd} fallo rc={proc.returncode}: {(proc.stderr or '')[:300]}",
            level="ERROR")
        return {}
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {}


def active_round(season: dict, now: int) -> dict | None:
    """La ronda con el `start` mas reciente que ya ha pasado -- no distingue
    'en curso' de 'ya terminada del todo', para eso esta el propio computo de
    puntos confirmados (si todos los titulares ya tienen partido finished, ya
    esta completo aunque el `status` de la ronda siga sin decir 'finished')."""
    rounds = _d(season, "data", "rounds", default=[]) or []
    started = [r for r in rounds if isinstance(r.get("start"), int) and r["start"] <= now]
    if not started:
        return None
    return max(started, key=lambda r: r["start"])


def player_round_points(cfg: dict, player_id: int, round_id: int) -> dict:
    """`points=None` significa "de verdad no lo sé todavía" (partido sin acabar o
    sin encontrar) -- una vez el partido está `finished`, la ausencia del campo
    de puntos cuenta como 0 (no jugó / no puntuó), NO como pendiente. Bug real
    encontrado probando esto contra J4 (ya acabada): 4 titulares que sí habían
    jugado y sacaron 0 se contaban como "pendientes" por error."""
    data = fetch(cfg, "player", str(player_id))
    reports = _d(data, "data", "reports", default=[]) or []
    for r in reports:
        if _d(r, "match", "round", "id") == round_id:
            status = _d(r, "match", "status")
            if status != "finished":
                return {"status": status, "points": None}
            pts = _d(r, "points", SCORE_ID)
            return {"status": status, "points": pts if pts is not None else 0}
    return {"status": "not_found", "points": None}


def project(cfg: dict) -> dict:
    """Usa el once REAL bloqueado al inicio de la ronda (`round-league` ->
    `lineup.players`), NUNCA `team.lineup` en vivo. Bug real encontrado y
    corregido 2026-09-12: `team.lineup` es el objeto EN VIVO, que Biwenger va
    actualizando segun compras/ventas posteriores al kickoff (rellena huecos
    con jugadores nuevos de la misma posicion si puede, o los deja `None` si
    no hay uno que encaje) -- NO representa el once que realmente puntua esa
    jornada. Un jugador vendido DESPUES del kickoff (ej. Bright Ede, Barja en
    J5, vendidos aposta esa misma noche para financiar otro fichaje) sigue
    puntuando con normalidad para esa ronda ya bloqueada; el "hueco vacio" que
    se veia en `team.lineup` era un artefacto de la vista en vivo, no una
    penalizacion real de -4 puntos."""
    now = int(dt.datetime.now().timestamp())
    season = fetch(cfg, "season")
    if not season:
        return {"error": "no pude leer season fresco"}

    rnd = active_round(season, now)
    if not rnd:
        return {"error": "no hay ninguna jornada activa todavía"}

    rl = fetch(cfg, "round-league", str(rnd["id"]))
    standings = _d(rl, "data", "league", "standings", default=[]) or []
    me = next((m for m in standings if m.get("id") == ME), None)
    if not me:
        return {"error": f"no encontré mi entrada en round-league {rnd['id']}"}

    lineup = me.get("lineup") or {}
    players_ids = lineup.get("players") or []
    if not players_ids:
        return {"error": "no hay alineación bloqueada para esta ronda todavía"}

    if lineup.get("count") is False:
        return {
            "round_id": rnd["id"], "round_label": rnd.get("short") or rnd.get("name"),
            "puntos_confirmados": None, "titulares_pendientes": 0,
            "titulares_total": len(players_ids), "huecos_vacios": 0,
            "bono_minimo_proyectado": 0, "detalle": [],
            "aviso": "lineup.count=False para esta ronda -- el bono seria 0€ pase lo que pase "
                     "(visto antes en 2 casos reales, causa exacta sin confirmar)",
        }

    captain_id = _d(lineup, "captain", "id")

    confirmados = 0
    detalle = []
    pendientes = 0
    for pid in players_ids:
        info = player_round_points(cfg, pid, rnd["id"])
        es_capitan = pid == captain_id
        if info["status"] == "finished" and info["points"] is not None:
            pts_reales = info["points"] * 2 if es_capitan else info["points"]
            confirmados += pts_reales
            detalle.append({"player": pid, "es_capitan": es_capitan, **info, "points_reales": pts_reales})
        else:
            pendientes += 1
            detalle.append({"player": pid, "es_capitan": es_capitan, **info, "points_reales": None})

    bono_minimo = BONUS_FIXED + confirmados * BONUS_PER_POINT

    return {
        "round_id": rnd["id"],
        "round_label": rnd.get("short") or rnd.get("name"),
        "puntos_confirmados": confirmados,
        "titulares_pendientes": pendientes,
        "titulares_total": len(players_ids),
        "huecos_vacios": 0,
        "bono_minimo_proyectado": bono_minimo,
        "detalle": detalle,
    }


def render(p: dict, players: dict) -> str:
    if p.get("error"):
        return f"No puedo proyectar el bono: {p['error']}"
    if p.get("aviso"):
        return f"*Proyección de bono · {p['round_label']}*\n🚨 {p['aviso']}"

    lines = [
        f"*Proyección de bono · {p['round_label']}*",
        f"Puntos confirmados (partidos ya acabados): {p['puntos_confirmados']}",
        f"Titulares con partido aún pendiente: {p['titulares_pendientes']}/{p['titulares_total']}",
        f"Bono mínimo proyectado: *{eur(p['bono_minimo_proyectado'])}*",
    ]
    if p.get("huecos_vacios"):
        lines.append(f"🚨 {p['huecos_vacios']} hueco(s) vacío(s) en el once -- "
                     f"−4 pts garantizados por hueco, ya incluido arriba")
    if p["titulares_pendientes"] > 0:
        lines.append("_(suelo creciente -- los pendientes pueden sumar o restar al cierre)_")
    lines.append("")
    lines.append("_⚠️ Sin verificar en vivo todavía -- primera vez que se usa de verdad._")

    pendientes_nombres = [player_label(players, d["player"]) + (" (capitán)" if d.get("es_capitan") else "")
                          for d in p["detalle"] if d["player"] is not None and d["status"] != "finished"]
    if pendientes_nombres:
        lines.append("")
        lines.append("Pendientes: " + ", ".join(pendientes_nombres))

    return "\n".join(lines)


def main() -> int:
    cfg = load_config()
    p = project(cfg)
    players = load_players_index(cfg)
    print(render(p, players))
    return 0


if __name__ == "__main__":
    sys.exit(main())
