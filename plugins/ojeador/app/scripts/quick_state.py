#!/usr/bin/env python3
"""Estado mínimo de Biwenger, pensado para inyectarse en CADA mensaje de la conversación.

Nivel 1 de verificación (el nivel 2, completo, es `verify_state.py` bajo demanda).
Aquí solo va lo que (a) cambia constantemente y (b) afecta a casi cualquier
respuesta: saldo real, pujas/ofertas pendientes, huecos en la alineación,
capitán, y cuánto falta para el inicio de la próxima jornada.

Se salta a propósito todo lo caro: no reconstruye la caja de los 9 rivales, no
pide sus plantillas, no valora repartos iniciales. Para eso, `verify_state.py`.

Diseñado para no romper nunca la conversación: si algo falla (API caída, sin
red, token caducado) imprime una línea avisando y sale con 0, en vez de
bloquear el mensaje del usuario.

Uso:  ./quick_state.py
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import mi_usuario, eur, load_config, run_client  # noqa: E402

ME = mi_usuario()
TZ = dt.timezone(dt.timedelta(hours=2))


def _d(node, *path, default=None):
    for key in path:
        if not isinstance(node, dict):
            return default
        node = node.get(key)
    return node if node is not None else default


def cj(cfg, *args):
    proc = run_client(cfg, list(args), timeout=30)
    if proc.returncode != 0:
        raise RuntimeError(f"{args}: {(proc.stderr or '')[:120]}")
    return json.loads(proc.stdout)


def main() -> int:
    try:
        cfg = load_config()
        market = cj(cfg, "market")
        team = cj(cfg, "team")
        season = cj(cfg, "season")
    except Exception as exc:  # noqa: BLE001
        print(f"[biwenger] no pude leer el estado ahora mismo ({exc!r}) -- "
              f"pedir los datos a mano antes de dar cifras.")
        return 0

    ahora = int(dt.datetime.now().timestamp())
    balance = _d(market, "data", "status", "balance", default=0)
    maxbid = _d(market, "data", "status", "maximumBid", default=0)

    # pujas salientes / ofertas entrantes pendientes
    salientes, entrantes = [], []
    for o in _d(market, "data", "offers", default=[]) or []:
        if o.get("status") != "waiting":
            continue
        (salientes if _d(o, "from", "id") == ME else entrantes).append(o)
    comprometido = sum(o.get("amount") or 0 for o in salientes)

    # proxima jornada que aun no ha arrancado = deadline duro de "no empezar en negativo"
    deadline, etiqueta = None, None
    for r in _d(season, "data", "rounds", default=[]) or []:
        ini = r.get("start")
        if isinstance(ini, int) and ini > ahora and (deadline is None or ini < deadline):
            deadline, etiqueta = ini, r.get("short") or r.get("name")

    lineup = _d(team, "data", "lineup", default={}) or {}
    ids = lineup.get("playersID") or []
    huecos = sum(1 for x in ids if x is None)
    n_plantilla = len(_d(team, "data", "players", default=[]) or [])
    en_venta = len(_d(team, "data", "market", default=[]) or [])

    out = [f"[biwenger · {dt.datetime.now(TZ).strftime('%d-%b %H:%M')}] "
           f"saldo {eur(balance)} · maxBid {eur(maxbid)} · plantilla {n_plantilla} · "
           f"en venta {en_venta}/5"]

    horas = None
    if deadline:
        horas = (deadline - ahora) / 3600
        aviso = "  ⚠️ NO se puede empezar en negativo" if balance - comprometido < 0 else ""
        out.append(f"  próxima jornada {etiqueta}: en {horas:.1f}h{aviso}")

    if salientes:
        det = ", ".join(f"{eur(o['amount'])} por {o.get('requestedPlayers')}" for o in salientes)
        out.append(f"  pujas mías pendientes: {det} (comprometido {eur(comprometido)}, "
                   f"peor caso {eur(balance - comprometido)})")
    if entrantes:
        det = ", ".join(f"{eur(o['amount'])} por {o.get('requestedPlayers')}" for o in entrantes)
        out.append(f"  ofertas recibidas sin responder: {det}")

    if huecos:
        out.append(f"  🚨 alineación con {huecos} hueco(s) vacío(s) = -{huecos*4} pts "
                   f"(cualquier jugador de esa posición lo evita, aunque sea lesionado o sin equipo)")
    # El capitan del objeto EN VIVO es el de la PROXIMA jornada, no el de la que se
    # esta jugando: al arrancar una jornada, Biwenger congela el capitan en la ronda
    # (se ve en `round-league`) y resetea el vivo a null. Por eso "sin capitan" no es
    # una emergencia por si solo -- de hecho L4 manda decidirlo a ultima hora.
    # Aviso graduado: informativo si falta mucho, alarma si el arranque esta encima.
    # (Error real del 2026-09-18: di por perdido el doblaje de J7 leyendo el vivo,
    # cuando la ronda tenia a Raphinha congelado correctamente.)
    if ids and not _d(lineup, "captain", "id"):
        if horas is None:
            out.append("  capitán de la próxima jornada: sin fijar")
        elif horas <= 3:
            out.append(f"  🚨 SIN CAPITÁN y la jornada arranca en {horas:.1f}h")
        elif horas <= 24:
            out.append(f"  ⚠️ capitán sin fijar, arranque en {horas:.1f}h "
                       f"(decidir en la última pasada)")
        else:
            out.append(f"  capitán de la próxima jornada: sin fijar "
                       f"(normal, faltan {horas:.0f}h)")

    out.extend(bloque_prefs())
    out.extend(bloque_jornada_activa())
    out.extend(bloque_aplazados())
    out.extend(bloque_rivales(balance))
    print("\n".join(out))
    return 0


CACHE_VERIFY = Path(__file__).resolve().parent.parent / "state" / "verify-latest.json"


def bloque_prefs() -> list[str]:
    """Preferencias del usuario que probablemente ya no aplican.

    El valor de un fichero de preferencias depende de que no se pudra: una nota sobre
    un jugador vendido seguiria mandando sobre el agente indefinidamente. `verify_state`
    las detecta cada hora y aqui solo se muestran.
    """
    try:
        r = json.loads(CACHE_VERIFY.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []
    viejas = r.get("prefs_caducadas") or []
    if not viejas:
        return []
    return [f"  📌 preferencia #{c['n']} quizá caducada: \"{c['texto'][:50]}\" "
            f"({c['motivos'][0]}) -> `borra {c['n']}`" for c in viejas[:3]]


def bloque_jornada_activa() -> list[str]:
    """Capitan y puntos de la jornada EN CURSO, del cache de verify_state.

    Hace falta porque `team.lineup` (el objeto en vivo) NO sirve para esto: al
    arrancar una jornada, Biwenger congela la alineacion y el capitan dentro de la
    ronda y deja el vivo a null, listo para la siguiente. Leer el vivo y concluir
    "no hay capitan" es un error real que cometi el 2026-09-18 -- J7 tenia a
    Raphinha perfectamente fijado.
    """
    try:
        r = json.loads(CACHE_VERIFY.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []
    ja = r.get("jornada_activa")
    if not ja:
        return []
    cap = ja.get("capitan_nombre") or "SIN capitán"
    pts = ja.get("puntos")
    extra = f" · {pts} pts" if isinstance(pts, int) else ""
    return [f"  {ja.get('nombre', 'jornada')} EN CURSO: capitán {cap}{extra}"]


def bloque_aplazados() -> list[str]:
    """Partidos aplazados dentro de la jornada en curso, del cache de verify_state.

    Un partido aplazado hace que sus jugadores cuenten como "no jugado": 0 puntos,
    aunque esten sanos y alineados (caso real del 2026-09-17). No se puede arreglar
    una vez arrancada la jornada, pero hay que saberlo para no atribuir la mala
    puntuacion a otra cosa -- y para no repetirlo en la siguiente alineacion.
    """
    try:
        r = json.loads(CACHE_VERIFY.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []
    ap = r.get("aplazados") or {}
    afect = ap.get("mis_afectados") or []
    if not afect:
        return []
    det = ", ".join(f"{a['nombre']}{' (EN EL ONCE)' if a.get('en_once') else ''}"
                    for a in afect)
    linea = [f"  ⚠️ partido APLAZADO: {det} → puntúan 0 esta jornada"]
    fechas = {a.get("nueva_fecha") for a in afect if a.get("nueva_fecha")}
    partidos = {a.get("partido") for a in afect if a.get("partido")}
    if fechas:
        linea.append(f"     jornada EXTRA el {', '.join(sorted(fechas))}: hay que ALINEAR "
                     f"otra vez y solo puntúan jugadores de {', '.join(sorted(partidos))}")
    return linea


def bloque_rivales(balance_real: int) -> list[str]:
    """Caja de los 9 managers leida del cache que deja `verify_state.py --save`
    en segundo plano -- aqui NO se recalcula nada (serian ~15 llamadas mas).

    Clave: se compara el saldo propio guardado contra el saldo REAL en vivo. Si
    no coinciden, el cache es viejo (hubo movimientos despues de generarlo) y se
    avisa en vez de soltar cifras caducadas como si fueran buenas -- justo el
    error que costo 4 intentos el 2026-09-15.
    """
    if not CACHE_VERIFY.exists():
        return ["  (caja de rivales: sin datos -- ejecutar verify_state.py --save)"]
    try:
        r = json.loads(CACHE_VERIFY.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return ["  (caja de rivales: cache ilegible)"]

    generado = r.get("_generado", 0)
    edad_min = (dt.datetime.now().timestamp() - generado) / 60

    if r.get("aborta"):
        return ["  🚨 caja de rivales NO disponible: la ultima verificacion fallo su "
                "auto-validacion. No usar cifras de rivales hasta arreglarlo."]

    managers = r.get("managers", {})
    mio = managers.get(str(ME)) or managers.get(ME) or {}
    if mio.get("caja") != balance_real:
        return [f"  ⚠️ caja de rivales DESACTUALIZADA (hace {edad_min:.0f} min): mi saldo "
                f"guardado ({eur(mio.get('caja'))}) ya no coincide con el real "
                f"({eur(balance_real)}). Hubo movimientos -- re-ejecutar verify_state.py "
                f"antes de fiarse de las cifras de rivales."]

    # Se ordena y se muestra por PUJA MÁXIMA, no por caja: con pujas a sobre cerrado
    # lo que importa es cuánto PUEDE poner un rival (caja + 25% del valor de plantilla),
    # y la caja sola lo infraestima por millones. El 2026-09-20, mirando quién podía
    # superar una puja de 7,85 M, por caja no llegaba nadie y por puja máxima podían
    # cinco. Se deja la caja entre paréntesis porque sigue marcando quién puede pagar
    # sin venderle nada a nadie.
    filas = sorted(managers.values(), key=lambda m: -(m.get("puja_maxima") or 0))
    resumen = " · ".join(
        f"{m['nombre'].split()[0]} {eur(m.get('puja_maxima') or 0)}"
        f"({eur(m.get('caja') or 0)})"
        for m in filas if m.get("nombre"))
    return [f"  liga, puja máx(caja) hace {edad_min:.0f} min: {resumen}"]


if __name__ == "__main__":
    sys.exit(main())
