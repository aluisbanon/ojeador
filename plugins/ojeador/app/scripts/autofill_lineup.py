#!/usr/bin/env python3
"""Corrige automáticamente la alineación antes de que arranque la jornada.

Hace dos cosas, ambas con pérdida garantizada si no se hacen:

  A) RELLENAR HUECOS (gratis, a cualquier hora)
     Un hueco vacío en el once son -4 pts seguros. Cualquier jugador de esa
     posición lo evita: incluso uno lesionado o sin equipo puntúa 0, y 0 > -4
     (confirmado 2026-09-15 viendo a rivales alinear jugadores sin equipo).
     Reenviando el capitán actual sin cambiarlo, guardar NO cuesta créditos
     (corregido 2026-09-15, ver api_reference.md) -- por eso se puede hacer
     tantas veces como haga falta.

  B) PONER CAPITÁN si falta y quedan menos de 2h (cuesta 2 créditos)
     Quedarse sin capitán cuesta el bonus de toda la jornada, muchísimo más que
     2 créditos. Solo actúa en la ventana final para no gastar de más si el
     usuario pensaba elegirlo él.

Límites de seguridad, deliberados:
  - SOLO rellena huecos vacíos. Nunca saca a nadie del once ya puesto.
  - Nunca cambia un capitán que ya exista (eso es decisión del usuario, y
    costaría créditos). Solo pone uno si NO hay ninguno.
  - Si no hay ningún jugador disponible de la posición que falta, no inventa
    nada: avisa y se queda como está.
  - Respeta state/PAUSE, el freno de emergencia del proyecto.
  - Avisa por Telegram de todo lo que hace.

Uso:  ./autofill_lineup.py [--dry-run]
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import notify  # noqa: E402
from common import modo_prudente, PAUSE_FILE, eur, load_config, log, player_label, load_players_index, run_client  # noqa: E402

VENTANA_CAPITAN_H = 2.0     # margen antes del inicio de jornada para fijar capitán
POS = {1: "POR", 2: "DEF", 3: "MED", 4: "DEL"}
# Un 11 estándar de Biwenger se lista en orden: POR, DEF..., MED..., DEL...
# La formación dice cuántos de cada uno, así se sabe qué posición toca cada hueco.


def _d(node, *path, default=None):
    for key in path:
        if not isinstance(node, dict):
            return default
        node = node.get(key)
    return node if node is not None else default


def cj(cfg, *args):
    proc = run_client(cfg, list(args), timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(f"{args}: {(proc.stderr or '')[:200]}")
    return json.loads(proc.stdout)


def posiciones_de_formacion(formacion: str) -> list[str]:
    """'4-3-3' -> ['POR','DEF','DEF','DEF','DEF','MED','MED','MED','DEL','DEL','DEL']"""
    partes = [int(x) for x in formacion.split("-")]
    orden = ["DEF", "MED", "DEL"]
    out = ["POR"]
    for etiqueta, n in zip(orden, partes):
        out.extend([etiqueta] * n)
    return out


def equipos_de_la_proxima_ronda(season) -> set:
    """Ids de equipo que disputan la ronda relevante (la activa, o la siguiente).

    En una jornada normal juegan los 20 equipos y esto no filtra nada. Importa en las
    RONDAS EXTRA por partido aplazado, que tienen 1-2 partidos: ahi solo puntuan los
    jugadores de esos equipos concretos (verificado con la J1 aplazada, round 4937:
    solo 6 de 11 alineados eran elegibles). Doblar con el capitan a alguien cuyo equipo
    no juega es doblar cero -- ver L8 en prompts/lecciones.md.

    Devuelve set() vacio si no se puede determinar, y entonces el llamante no filtra.
    """
    rounds = _d(season, "data", "rounds", default=[]) or []
    rnd = next((r for r in rounds if r.get("status") == "active"), None)
    if rnd is None:
        ahora = dt.datetime.now().timestamp()
        futuras = [r for r in rounds if isinstance(r.get("start"), int) and r["start"] > ahora]
        rnd = min(futuras, key=lambda r: r["start"]) if futuras else None
    if rnd is None:
        return set()
    def equipos_de(games):
        out = set()
        for g in games:
            for lado in ("home", "away"):
                tid = (g.get(lado) or {}).get("id")
                if tid is not None:
                    out.add(tid)
        return out

    games = rnd.get("games") or []
    # Un partido `postponed` no se juega en ESTA ronda: se recupera en otra, asi que
    # sus equipos no cuentan aqui.
    equipos = equipos_de([g for g in games if g.get("status") != "postponed"])
    if not equipos:
        # Caso de la RONDA DE RECUPERACION: su unico partido puede seguir marcado
        # `postponed` hasta que Biwenger lo reactiva. Si lo excluyesemos, el filtro
        # quedaria vacio y no filtrariamos nada -- justo en la ronda donde mas importa.
        equipos = equipos_de(games)
    return equipos


def main() -> int:
    dry = "--dry-run" in sys.argv
    cfg = load_config()
    if modo_prudente(cfg):
        dry = True

    if PAUSE_FILE.exists():
        log("autofill: state/PAUSE presente, no toco nada")
        return 0

    try:
        team = cj(cfg, "team")
        season = cj(cfg, "season")
        allp = _d(cj(cfg, "all-players"), "data", "players", default={}) or {}
    except Exception as exc:  # noqa: BLE001
        log(f"autofill: no pude leer el estado ({exc!r}), no hago nada", level="ERROR")
        return 0

    lineup = _d(team, "data", "lineup", default={}) or {}
    formacion = lineup.get("type")
    once = list(lineup.get("playersID") or [])
    capitan = _d(lineup, "captain", "id")
    if not formacion or not once:
        log("autofill: no hay alineación guardada, no hago nada")
        return 0

    ahora = int(dt.datetime.now().timestamp())
    proxima, etiqueta = None, None
    for r in _d(season, "data", "rounds", default=[]) or []:
        ini = r.get("start")
        if isinstance(ini, int) and ini > ahora and (proxima is None or ini < proxima):
            proxima, etiqueta = ini, r.get("short") or r.get("name")
    horas = (proxima - ahora) / 3600 if proxima else None

    def ficha(pid):
        p = allp.get(str(pid))
        if p:
            return p
        try:  # jugadores fuera de la base de LaLiga (dejaron la liga)
            return _d(cj(cfg, "player", str(pid)), "data", default={}) or {}
        except Exception:  # noqa: BLE001
            return {}

    def tiene_equipo(p) -> bool:
        """Ojo: `all-players` da el equipo como `teamID` (int) y `get_player` como
        objeto `team` con `name`. Hay que aceptar las dos formas o se concluye que
        NADIE tiene equipo (bug real detectado al probar esto el 2026-09-15).
        Sin equipo = dejó LaLiga = no puede puntuar."""
        t = p.get("team")
        if isinstance(t, dict):
            return bool(t.get("name"))
        return bool(t or p.get("teamID"))

    def jugable(p) -> bool:
        return p.get("status") not in ("injured", "sanctioned") and tiene_equipo(p)

    def media_reciente(pid):
        """Media de los ultimos partidos jugados DE VERDAD (L23): solo cuenta reports
        con puntos reales (clave '1' presente), no simplemente las ultimas 3 entradas
        de reports[] -- una entrada con el diccionario de puntos vacio es un partido sin
        aportar nada real, no un dato que promediar (caso real: Villares, L24).
        Devuelve (media, jugados_de_los_ultimos_3). jugados=0 si no hay dato real."""
        try:
            data = _d(cj(cfg, "player", str(pid)), "data", default={}) or {}
        except Exception:  # noqa: BLE001
            return 0.0, 0
        reales = [r for r in (data.get("reports") or []) if "1" in (r.get("points") or {})]
        ultimos = reales[-3:]
        if not ultimos:
            return 0.0, 0
        media = sum(r["points"]["1"] for r in ultimos) / len(ultimos)
        return media, len(ultimos)

    acciones = []

    # ---------- A) rellenar huecos ----------
    plantilla = [p["id"] for p in (_d(team, "data", "players", default=[]) or [])]
    slots = posiciones_de_formacion(formacion)
    if len(slots) == len(once):
        for i, pid in enumerate(once):
            if pid is not None:
                continue
            necesito = slots[i]
            # candidatos: de esa posición, en plantilla, no ya alineados
            cands = []
            for cand in plantilla:
                if cand in once:
                    continue
                p = ficha(cand)
                if POS.get(p.get("position")) != necesito:
                    continue
                cands.append((jugable(p), p.get("points") or 0, cand, p.get("name")))
            if not cands:
                acciones.append(f"⚠️ hueco de {necesito} sin cubrir: no tienes ningún "
                                f"{necesito} libre en plantilla")
                continue
            # primero los que pueden puntuar, luego por puntos
            cands.sort(key=lambda x: (x[0], x[1]), reverse=True)
            ok, pts, elegido, nombre = cands[0]
            once[i] = elegido
            nota = "" if ok else " (no puede puntuar, pero evita el -4)"
            acciones.append(f"🧩 hueco de {necesito} relleno con {nombre} ({pts} pts){nota}")

    # ---------- B) capitán si falta y queda poco ----------
    # El capitán no se hereda entre jornadas: cada una arranca sin él. Se espera a
    # última hora a proposito (puede aparecer uno mejor o lesionarse el previsto), y
    # esto es solo la red de seguridad para que un olvido no cueste el doblaje.
    poner_capitan = None
    if not capitan and horas is not None and horas <= VENTANA_CAPITAN_H:
        equipos_que_juegan = equipos_de_la_proxima_ronda(season)
        elegibles = []
        for pid in once:
            if pid is None:
                continue
            p = ficha(pid)
            if not jugable(p):
                continue
            # En una jornada extra por aplazamiento solo juegan 1-2 partidos: doblar
            # a alguien cuyo equipo no juega es doblar cero. La elegibilidad manda
            # sobre los puntos (ver L8 en prompts/lecciones.md).
            juega = (not equipos_que_juegan
                     or _d(p, "team", "id", default=p.get("teamID")) in equipos_que_juegan)
            duda = p.get("status") == "doubt"
            media, jugados = media_reciente(pid)
            # "viable" (L24): sin duda Y con minutos reales recientes -- un sano que no
            # juega no es alternativa viable, y la duda sin alternativa no descarta sola.
            viable = (not duda) and jugados >= 1
            elegibles.append((juega, viable, media, pid, p.get("name"), duda, jugados))
        # los que juegan siempre por delante; entre esos, alternativa viable antes que
        # duda o sin minutos reales (L24); dentro de cada grupo, el de mejor racha (L4:
        # racha reciente, NUNCA puntos totales de temporada)
        con_partido = [e for e in elegibles if e[0]]
        if con_partido:
            elegibles = con_partido
        if elegibles:
            elegibles.sort(key=lambda e: (e[1], e[2]), reverse=True)
            juega, viable, media, poner_capitan, nombre, duda, jugados = elegibles[0]
            avisos = []
            if equipos_que_juegan and not juega:
                avisos.append("su equipo NO juega esta ronda, no había alternativa")
            if duda:
                avisos.append("en duda" + ("" if jugados else ", sin alternativa viable"))
            extra = f" ⚠️ {'; '.join(avisos)}" if avisos else ""
            acciones.append(f"👑 sin capitán y quedan {horas:.1f}h para {etiqueta}: "
                            f"pongo a {nombre} (media3 real {media:.1f} en {jugados} de "
                            f"sus últimos partidos jugados){extra} — cuesta 2 créditos")
        else:
            acciones.append("⚠️ sin capitán y nadie elegible en el once (todos lesionados "
                            "o sin equipo)")

    if not acciones:
        log("autofill: alineación correcta, nada que hacer")
        return 0

    # Un solo PUT con todo. El capitán SIEMPRE se reenvía: omitirlo lo borraría, y
    # reenviar el mismo es gratis (corregido 2026-09-15).
    capitan_final = poner_capitan or capitan
    resumen = "*Biwenger · alineación corregida*\n" + "\n".join(acciones)

    if dry:
        print("[dry-run] no ejecuto. Haría:")
        print(resumen)
        print(f"  PUT lineup {formacion} {once} captain={capitan_final}")
        return 0

    if None in once and not poner_capitan:
        # Solo quedan huecos imposibles de cubrir: no merece la pena escribir.
        log("autofill: nada ejecutable, solo aviso")
        notify.send(resumen, cfg)
        return 0

    try:
        sys.path.insert(0, str(Path(cfg["agent"]["client_script"]).resolve().parent))
        from biwenger_client import BiwengerClient  # noqa: PLC0415
        c = BiwengerClient()
        c.set_lineup(formacion, once, capitan_final)
    except Exception as exc:  # noqa: BLE001
        log(f"autofill: FALLO al guardar: {exc!r}", level="ERROR")
        notify.send(f"🚨 No pude corregir la alineación: `{exc!r}`", cfg)
        return 1

    log("autofill: " + " | ".join(acciones))
    notify.send(resumen, cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
