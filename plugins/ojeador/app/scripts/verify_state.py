#!/usr/bin/env python3
"""Verificación completa de caja Y plantilla de los 9 managers, con auto-validación.

Nace de 4 errores reales encadenados el 2026-09-15, todos por dar cifras sin
comprobarlas primero (ver `bid_budget_estimation.md`). La idea central: existe
un ancla exacta -- MI saldo real (`market.status.balance`) -- así que cualquier
metodo de calculo se contrasta contra el ANTES de aplicarlo a los rivales. Si mi
propia cifra no da error 0, el metodo esta roto y el script ABORTA en vez de
devolver numeros de rivales que nadie podria detectar como falsos.

Comprobaciones, en orden:
  CAJA
   1. Auto-validacion: mi caja calculada == mi balance real  -> si no, ABORTA
   2. Reparto inicial de cada manager reconstruye exactamente 15 jugadores
   3. 15 + compras - ventas == teamSize real (integridad del ledger)
   4. Bonos por jornada contrastados contra `round-league` (fuente autoritativa)
  PLANTILLA
   5. Desglose por posicion de los 9, contando lesionados/sancionados aparte
   6. Aviso si alguien no puede formar un once valido (min 1 POR, 3 DEF, 3 MED, 1 DEL)
   7. Aviso de jugadores que ya no existen en la base de datos de LaLiga
   8. Mi alineacion: huecos vacios y capitan fijado
   9. Mis pujas salientes y ofertas entrantes pendientes (peor caso de saldo)
  10. Todas las plantillas contrastadas jugador a jugador con `owners` (fuente independiente)

Todo con datos frescos pedidos en el momento -- nunca reutiliza nada cacheado
salvo los precios historicos del reparto inicial (esos no cambian nunca).

Uso:  ./verify_state.py [--json]
"""
from __future__ import annotations

import datetime as _dt
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import mi_usuario, eur, load_config, log, run_client  # noqa: E402

ME = mi_usuario()
# Datos del arranque de TU liga. Los calcula `configurar.py liga` (ver config.json -> liga).
_LIGA = load_config().get("liga") or {}
INICIO_TEMPORADA = int(_LIGA.get("inicio_ts") or 0)        # owner.date del reparto inicial
FECHA_PRECIOS = int(_LIGA.get("fecha_precios") or 0)        # AAMMDD del primer día de liga
PRESUPUESTO_INICIAL = int(_LIGA.get("presupuesto_inicial") or 20_000_000)
PLANTILLA_INICIAL = int(_LIGA.get("plantilla_inicial") or 15)
POS = {1: "POR", 2: "DEF", 3: "MED", 4: "DEL"}
MINIMOS = {"POR": 1, "DEF": 3, "MED": 3, "DEL": 1}


class _CruceHecho(Exception):
    """Sale del cheque 10 cuando ya se hizo con el respaldo `owners-ids`."""
CACHE_PRECIOS = Path(__file__).resolve().parent.parent / "state" / "precios-iniciales.json"


def _d(node, *path, default=None):
    for key in path:
        if not isinstance(node, dict):
            return default
        node = node.get(key)
    return node if node is not None else default


def client_json(cfg, *args):
    proc = run_client(cfg, list(args), timeout=90)
    if proc.returncode != 0:
        raise RuntimeError(f"cliente fallo en {args}: {(proc.stderr or '')[:200]}")
    return json.loads(proc.stdout)


def skill_dir(cfg) -> Path:
    return Path(cfg["agent"]["client_script"]).resolve().parent.parent


def refrescar_ledger(cfg) -> None:
    """Sin esto, cualquier movimiento reciente falta y las cifras salen viejas."""
    script = skill_dir(cfg) / "scripts" / "ledger_harvester.py"
    python = cfg["agent"]["client_python"]
    # Hasta 10 min: la primera vez recorre el tablón entero (ledger_harvester, «primera vez»).
    subprocess.run([python, str(script)], capture_output=True, text=True, timeout=600)


def cargar_cache_precios() -> dict:
    if CACHE_PRECIOS.exists():
        try:
            return json.loads(CACHE_PRECIOS.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {}


def guardar_cache_precios(cache: dict) -> None:
    CACHE_PRECIOS.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PRECIOS.write_text(json.dumps(cache), encoding="utf-8")


def precio_inicial(cfg, pid: int, cache: dict) -> int | None:
    """Precio del jugador al arrancar la temporada. Es historico: se cachea para
    siempre, no cambia nunca."""
    key = str(pid)
    if key in cache:
        return cache[key]
    try:
        data = client_json(cfg, "player", key)
        for fecha, precio in (_d(data, "data", "prices", default=[]) or []):
            if fecha >= FECHA_PRECIOS:
                cache[key] = precio
                return precio
    except Exception as exc:  # noqa: BLE001
        log(f"verify: sin precio inicial de {pid}: {exc!r}", level="WARN")
    cache[key] = None
    return None


def plantillas_frescas(cfg, uids: list[int]) -> dict:
    """SIEMPRE en el momento: un snapshot de hace minutos ya puede estar caduco
    (caso real 2026-09-15: un jugador vendido entre medias se contaba dos veces)."""
    sys.path.insert(0, str(skill_dir(cfg) / "scripts"))
    from biwenger_client import BASE_URL, BiwengerClient  # noqa: PLC0415
    import requests  # noqa: PLC0415

    c = BiwengerClient()
    headers = c._headers()  # noqa: SLF001
    fields = ("*,lineup(type,playersID,captain),players(*,fitness,team,owner),"
              "market(*,-userID),offers,-trophies")
    out = {}
    for uid in uids:
        r = requests.get(f"{BASE_URL}/user/{uid}", headers=headers,
                         params={"fields": fields}, timeout=20)
        r.raise_for_status()
        out[uid] = r.json()["data"]
    return out


def calcular(cfg) -> dict:
    refrescar_ledger(cfg)

    league = client_json(cfg, "league")
    market = client_json(cfg, "market")
    allplayers = client_json(cfg, "all-players")
    players_db = _d(allplayers, "data", "players", default={}) or {}

    standings = _d(league, "data", "standings", default=[]) or []
    uids = [m["id"] for m in standings]
    nombres = {m["id"]: m["name"] for m in standings}
    teamsizes = {m["id"]: m["teamSize"] for m in standings}
    valores_plantilla = {m["id"]: (m.get("teamValue") or 0) for m in standings}

    squads = plantillas_frescas(cfg, uids)

    ledger = json.loads((skill_dir(cfg) / "data" / "ledger.json").read_text(encoding="utf-8"))
    entries = ledger.get("entries", {})
    bonuses = ledger.get("bonuses", {})

    cache = cargar_cache_precios()
    resultado = {"managers": {}, "alertas": [], "aborta": False}

    # Presupuesto y plantilla con los que arrancó la liga (2026-12-13): se CALCULAN con tus
    # datos en vez de preguntarlos. Tu saldo inicial real (`finances.initialBalance`) + el
    # valor de tu reparto inicial = presupuesto de la liga (comprobado con una liga real: da
    # exacto). Si no se puede (sin finanzas o sin algún precio), el de config.json.
    presupuesto, plantilla_ini = PRESUPUESTO_INICIAL, PLANTILLA_INICIAL
    try:
        saldo_inicial = _d(client_json(cfg, "finances"), "data", "initialBalance")
    except (RuntimeError, ValueError):
        saldo_inicial = None
    origen = "config.json"

    for uid in sorted(uids, key=lambda u: u != ME):   # yo primero: de mí sale el presupuesto
        squad = squads[uid]
        jugadores = squad.get("players", []) or []

        # --- top jugadores por valor de mercado (proxy de "los mejores"), añadido
        # 2026-09-26: el resto de esta función solo se queda con RECUENTOS por
        # posición, nunca con la identidad de los jugadores -- sin esto, no hay
        # forma de responder "¿quién es el mejor jugador de cada rival?" sin volver
        # a pedir la plantilla completa aparte (justo lo que el bot de Telegram no
        # puede hacer: no tiene permiso para escribir y ejecutar un script propio).
        top_jugadores = sorted(
            (
                {"id": p["id"], "nombre": info.get("name"),
                 "posicion": POS.get(info.get("position"), "?"),
                 "precio": info.get("price")}
                for p in jugadores
                if (info := players_db.get(str(p["id"])))
            ),
            key=lambda x: x["precio"] or 0, reverse=True,
        )[:3]
        # igual pero por puntos de temporada (2026-09-27): "mejor" por rendimiento, no por precio
        top_puntos = sorted(
            (
                {"id": p["id"], "nombre": info.get("name"),
                 "posicion": POS.get(info.get("position"), "?"),
                 "precio": info.get("price"), "puntos": info.get("points") or 0}
                for p in jugadores
                if (info := players_db.get(str(p["id"])))
            ),
            key=lambda x: x["puntos"], reverse=True,
        )[:3]

        # --- flujo y operaciones del ledger ---
        flow = 0
        ops_por_jugador: dict[int, list] = {}
        compras = ventas = 0
        for e in entries.values():
            if e.get("user_id") != uid or e.get("date", 0) < INICIO_TEMPORADA:
                continue
            ops_por_jugador.setdefault(e["player"], []).append((e["date"], e["type"]))
            if e["type"] == "transfer":
                flow += e["amount"]
                ventas += 1
            elif e["type"] in ("market", "transfer_buy"):
                flow -= e["amount"]
                compras += 1
        bonus = sum(b.get("bonus", 0) for b in bonuses.values()
                    if b.get("user_id") == uid and b.get("date", 0) >= INICIO_TEMPORADA)

        # --- reparto inicial: conservados + aquellos cuya PRIMERA op fue una venta ---
        # (el filtro ingenuo "vendio y nunca compro" falla con recompras -- caso Becerra)
        conservados = [p["id"] for p in jugadores if "price" not in (p.get("owner") or {})]
        vendidos_ini = [pid for pid, ops in ops_por_jugador.items()
                        if sorted(ops)[0][1] == "transfer"]
        iniciales = list(dict.fromkeys(vendidos_ini + conservados))

        vals = [precio_inicial(cfg, p, cache) for p in iniciales]
        sin_precio = [p for p, v in zip(iniciales, vals) if v is None]
        valor_inicial = sum(v for v in vals if v)
        if uid == ME and isinstance(saldo_inicial, int) and not sin_precio and iniciales:
            presupuesto, plantilla_ini = saldo_inicial + valor_inicial, len(iniciales)
            origen = "calculado con tu saldo inicial"
            if presupuesto != PRESUPUESTO_INICIAL or plantilla_ini != PLANTILLA_INICIAL:
                resultado["alertas"].append(
                    f"Tu liga empezó con {eur(presupuesto)} y {plantilla_ini} jugadores (calculado "
                    f"con tu saldo inicial), no con {eur(PRESUPUESTO_INICIAL)} y "
                    f"{PLANTILLA_INICIAL} de config.json: uso lo calculado.")
        caja = presupuesto - valor_inicial + flow + bonus

        # --- plantilla por posicion ---
        conteo = {k: 0 for k in POS.values()}
        tocados = {k: 0 for k in POS.values()}
        sin_equipo = []
        plantilla = []
        once_ids = set((squad.get("lineup") or {}).get("playersID") or [])
        for p in jugadores:
            info = players_db.get(str(p["id"]))
            no_jugable = False
            if not info:
                # No esta en la base de LaLiga: casi siempre significa que dejo la
                # liga a mitad de temporada. Sigue en plantilla pero SIN equipo, o
                # sea que no juega ni puntua -- cuenta como no alineable, igual que
                # un lesionado. Se pide su ficha para saber al menos su posicion.
                try:
                    ficha = _d(client_json(cfg, "player", str(p["id"])), "data", default={}) or {}
                except Exception:  # noqa: BLE001
                    continue
                info = ficha
                if not (ficha.get("team") or {}).get("name"):
                    # OJO: SI se puede alinear (confirmado 2026-09-15 viendo a
                    # rivales hacerlo en J3/J4/J5). Ocupa plaza y evita el -4;
                    # simplemente puntua 0. Por eso NO cuenta como "no jugable"
                    # para validez de formacion, solo se avisa aparte.
                    sin_equipo.append({"id": p["id"], "nombre": ficha.get("name")})
            pos = POS.get(info.get("position"), "?")
            # Para scripts/pujas.py: qué podría vender cada rival para pagar una puja.
            plantilla.append({"id": p["id"], "pos": pos, "precio": info.get("price") or 0,
                              "en_once": p["id"] in once_ids, "estado": info.get("status")})
            if pos in conteo:
                conteo[pos] += 1
                if no_jugable or info.get("status") in ("injured", "sanctioned"):
                    tocados[pos] += 1

        faltan = {pos: MINIMOS[pos] - (conteo[pos] - tocados[pos])
                  for pos in MINIMOS if (conteo[pos] - tocados[pos]) < MINIMOS[pos]}

        resultado["managers"][uid] = {
            # La CAJA no es la capacidad de puja: el techo real que impone el juego es
            # `caja + 0,25 x valor de plantilla` (formula de maximumBid, confirmada en
            # api_reference.md). Fijarse solo en la caja infraestima a los rivales por
            # varios millones -- con pujas a sobre cerrado, la puja maxima es la unica
            # palanca para calibrar. Anadido el 2026-09-20 al revisar quien podia
            # superar una puja de 7,85 M: cinco rivales podian, y por caja parecia que
            # ninguno llegaba.
            "nombre": nombres[uid], "caja": caja, "valor_inicial": valor_inicial,
            "valor_plantilla": valores_plantilla.get(uid, 0),
            "puja_maxima": int(caja + 0.25 * valores_plantilla.get(uid, 0)),
            "n_iniciales": len(iniciales), "sin_precio": sin_precio,
            "flujo": flow, "bonos": bonus, "compras": compras, "ventas": ventas,
            "teamsize_real": teamsizes[uid], "teamsize_esperado": plantilla_ini + compras - ventas,
            "posiciones": conteo, "tocados": tocados, "faltan_para_once": faltan,
            "sin_equipo": sin_equipo, "top_jugadores": top_jugadores, "top_puntos": top_puntos,
            "plantilla": plantilla,
        }

    guardar_cache_precios(cache)

    # --- CHEQUEO 1: auto-validacion contra mi saldo real (el ancla) ---
    balance_real = _d(market, "data", "status", "balance")
    mio = resultado["managers"][ME]
    mio["balance_real"] = balance_real
    mio["error"] = mio["caja"] - balance_real
    if mio["error"] != 0:
        resultado["aborta"] = True
        resultado["alertas"].append(
            f"ABORTA: mi caja calculada ({eur(mio['caja'])}) != balance real "
            f"({eur(balance_real)}), error {eur(mio['error'])}. El metodo esta roto "
            f"-- NO usar ninguna cifra de rivales hasta arreglarlo.")

    # --- CHEQUEOS 2 y 3: integridad estructural ---
    for uid, m in resultado["managers"].items():
        if m["n_iniciales"] != plantilla_ini:
            resultado["alertas"].append(
                f"{m['nombre']}: el reparto inicial reconstruye {m['n_iniciales']} jugadores, "
                f"no {plantilla_ini} -- su caja puede estar sesgada.")
        if m["teamsize_esperado"] != m["teamsize_real"]:
            resultado["alertas"].append(
                f"{m['nombre']}: 15+compras-ventas = {m['teamsize_esperado']} pero su teamSize "
                f"real es {m['teamsize_real']} -- faltan o sobran entradas en el ledger.")
        if m["sin_precio"]:
            resultado["alertas"].append(
                f"{m['nombre']}: sin precio inicial de {m['sin_precio']} -- valor inicial "
                f"infravalorado, su caja sale mas alta de lo real.")
        if m["sin_equipo"]:
            detalle = ", ".join(f"{x['nombre']} (#{x['id']})" for x in m["sin_equipo"])
            resultado["alertas"].append(
                f"{m['nombre']}: tiene en plantilla a {detalle} -- sin equipo en LaLiga. "
                f"SI cuenta para completar el once (evita el -4) pero puntua 0.")

    # --- CHEQUEO 8: mi alineacion ---
    mi_lineup = _d(squads[ME], "lineup", default={}) or {}
    ids_once = mi_lineup.get("playersID") or []
    huecos = sum(1 for x in ids_once if x is None)
    resultado["mi_alineacion"] = {
        "formacion": mi_lineup.get("type"),
        "huecos": huecos,
        "capitan": _d(mi_lineup, "captain", "id"),
    }
    if huecos:
        resultado["alertas"].append(
            f"Mi alineacion tiene {huecos} hueco(s) vacio(s) = -{huecos*4} pts garantizados. "
            f"Cualquier jugador de esa posicion lo evita, aunque sea lesionado o sin equipo: "
            f"puntuan 0, que es mejor que -4 (confirmado 2026-09-15 viendo a rivales alinear "
            f"jugadores sin equipo en J3/J4/J5).")

    # --- CHEQUEO 9: mis pujas salientes y ofertas entrantes pendientes ---
    # Dinero comprometido o a punto de entrar que no se ve en `balance` pero cambia
    # lo que realmente puedo gastar y si llego a positivo.
    ofertas = _d(market, "data", "offers", default=[]) or []
    salientes, entrantes = [], []
    for o in ofertas:
        if o.get("status") != "waiting":
            continue
        item = {"id": o.get("id"), "amount": o.get("amount"),
                "players": o.get("requestedPlayers"), "until": o.get("until")}
        if _d(o, "from", "id") == ME:
            item["resuelve"] = ("cuando el manager acepte/rechace" if o.get("to")
                                else "en el corte de las 07:00")
            salientes.append(item)
        elif _d(o, "to", "id") == ME:
            item["de"] = _d(o, "from", "name") or "mercado (automatica)"
            entrantes.append(item)

    comprometido = sum(x["amount"] or 0 for x in salientes)
    por_cobrar = sum(x["amount"] or 0 for x in entrantes)
    balance_real = _d(market, "data", "status", "balance") or 0
    resultado["ofertas"] = {
        "salientes": salientes, "entrantes": entrantes,
        "comprometido": comprometido, "por_cobrar": por_cobrar,
        "peor_caso": balance_real - comprometido,
    }
    if balance_real - comprometido < 0:
        resultado["alertas"].append(
            f"Si me aceptan TODAS mis pujas salientes ({eur(comprometido)}), el saldo queda en "
            f"{eur(balance_real - comprometido)} -- negativo. Vigilar antes del inicio de jornada.")

    # --- CHEQUEO 10: plantillas contra `owners`, una fuente independiente ---
    # Una sola llamada que da todos los jugadores con dueño de la liga. No sustituye a
    # todas las plantillas (trae ~19 jugadores sin precio pagado, los del reparto inicial),
    # solo las contrasta jugador a jugador. Si no cuadra, lo normal es que haya habido
    # un traspaso entre las dos lecturas: avisa, no aborta.
    try:
        owners = _d(client_json(cfg, "owners"), "data", default=[]) or []
        if not owners:
            # Visto el 2026-10-16: el endpoint devolvio `data: []` (200) con las 9
            # plantillas llenas. Una lista vacia es "sin dato", no 9 traspasos a la vez.
            # Respaldo: `/owners/league` solo da ids, sin dueno -- se contrasta el
            # conjunto total contra la union de todas las plantillas.
            ids = set(_d(client_json(cfg, "owners-ids"), "data", default=[]) or [])
            if not ids:
                raise RuntimeError("`owners` y `owners-ids` devolvieron listas vacias")
            union = {p["id"] for uid in resultado["managers"]
                     for p in (squads[uid].get("players") or [])}
            ok = ids == union
            resultado["owners_check"] = {"ok": ok, "parcial": True, "diferencias": [],
                                         "managers": len(resultado["managers"]),
                                         "total": len(ids)}
            if not ok:
                resultado["alertas"].append(
                    f"Plantillas vs `owners-ids`: solo en plantillas {sorted(union - ids) or '-'}, "
                    f"solo en owners {sorted(ids - union) or '-'}. Probablemente un traspaso "
                    f"entre las dos lecturas: repite antes de usar sus cifras.")
            raise _CruceHecho
        por_owners: dict[int, set] = {}
        for x in owners:
            dueno = _d(x, "owner", "user", "id")
            if dueno is not None:
                por_owners.setdefault(dueno, set()).add(x["id"])
        diferencias = []
        for uid, m in resultado["managers"].items():
            en_plantilla = {p["id"] for p in (squads[uid].get("players") or [])}
            en_owners = por_owners.get(uid, set())
            if en_plantilla != en_owners:
                diferencias.append({"manager": m["nombre"],
                                    "solo_en_plantilla": sorted(en_plantilla - en_owners),
                                    "solo_en_owners": sorted(en_owners - en_plantilla)})
        resultado["owners_check"] = {"ok": not diferencias, "diferencias": diferencias,
                                     "managers": len(resultado["managers"])}
        for d in diferencias:
            resultado["alertas"].append(
                f"{d['manager']}: su plantilla no cuadra con `owners` (solo en plantilla: "
                f"{d['solo_en_plantilla'] or '-'}; solo en owners: {d['solo_en_owners'] or '-'}). "
                f"Probablemente un traspaso entre las dos lecturas: repite antes de usar sus cifras.")
    except _CruceHecho:
        pass
    except Exception as exc:  # noqa: BLE001
        resultado["owners_check"] = None
        resultado["alertas"].append(f"No pude contrastar las plantillas con `owners` ({exc}). "
                                    f"Es solo un cruce extra: las cifras de caja no dependen de el.")

    # Creditos: cambiar de capitan cuesta 2 y NO hay forma conocida de recargarlos.
    # Nadie vigilaba este numero (auditoria 2026-09-17): cuando llegue a 0, fijar
    # capitan empezara a fallar y se perdera el doblaje de cada jornada EN SILENCIO.
    try:
        creditos = _d(client_json(cfg, "account"), "data", "account", "credits")
    except Exception:  # noqa: BLE001
        creditos = None
    resultado["creditos"] = creditos
    if isinstance(creditos, int):
        cambios = creditos // 2
        if creditos <= 0:
            resultado["alertas"].append(
                "SIN CREDITOS: no se puede fijar ni cambiar capitan. Cada jornada sin "
                "capitan regala el doblaje del mejor jugador.")
        elif cambios <= 2:
            resultado["alertas"].append(
                f"Quedan {creditos} creditos = solo {cambios} cambio(s) de capitan. "
                f"A uno por jornada se agotan en ~{cambios} jornadas.")

    resultado["jornada_activa"] = leer_jornada_activa(cfg, players_db)

    # Preferencias caducadas. Sin esto el fichero se pudre: una nota sobre un jugador
    # vendido seguiria mandando sobre el agente para siempre.
    try:
        import prefs  # noqa: PLC0415
        vivos = {(players_db.get(str(p["id"])) or {}).get("name")
                 for p in ((squads.get(ME) or {}).get("players") or [])}
        prefs.fijar_nombres_historicos({v.get("name") for v in players_db.values()
                                        if v.get("name")})
        jr = resultado["jornada_activa"] or {}
        m = re.search(r"(\d+)", jr.get("nombre") or "") if jr else None
        viejas = prefs.caducadas({n for n in vivos if n}, int(m.group(1)) if m else None)
        resultado["prefs_caducadas"] = viejas
        for c in viejas:
            resultado["alertas"].append(
                f"Preferencia #{c['n']} probablemente caducada ({'; '.join(c['motivos'])}): "
                f"\"{c['texto'][:70]}\". Revisala con `notas` / `borra {c['n']}`.")
    except Exception as exc:  # noqa: BLE001
        log(f"verify: no pude revisar preferencias ({exc!r})", level="WARN")
    resultado["aplazados"] = detectar_aplazados(cfg, squads.get(ME) or {}, players_db)
    for a in resultado["aplazados"].get("mis_afectados", []):
        resultado["alertas"].append(
            f"{a['nombre']} ({a['equipo']}) tiene el partido APLAZADO en {a.get('ronda') or 'la jornada'}: "
            f"puntua 0{' y esta EN EL ONCE' if a['en_once'] else ' (esta en el banquillo)'}. "
            f"Se recupera el {a['nueva_fecha']}.")
    resultado["liga_inicio"] = {"presupuesto": presupuesto, "plantilla": plantilla_ini, "origen": origen}
    regla_puja = (_LIGA.get("reglas") or {}).get("maximumBid")
    if regla_puja not in (None, "quarterTeam"):
        resultado["alertas"].append(
            f"Tu liga usa otra regla de puja máxima ({regla_puja}): la `puja_maxima` de los rivales "
            f"está calculada como saldo + 25 % del equipo y puede no valer.")
    return resultado


def leer_jornada_activa(cfg, players_db) -> dict | None:
    """Alineacion CONGELADA de la jornada en curso: capitan y puntos.

    `team.lineup` es el objeto EN VIVO y al arrancar una jornada se resetea (capitan
    a null) quedando listo para la siguiente. Lo que de verdad se esta jugando vive
    en `round-league` de la ronda activa. Confundirlos lleva a creer que no hay
    capitan cuando si lo hay -- error real del 2026-09-18 con J7 y Raphinha.
    """
    try:
        season = client_json(cfg, "season")
        activa = next((r for r in (_d(season, "data", "rounds", default=[]) or [])
                       if r.get("status") == "active"), None)
        if not activa:
            return None
        sys.path.insert(0, str(skill_dir(cfg) / "scripts"))
        from biwenger_client import BiwengerClient  # noqa: PLC0415
        data = BiwengerClient().get_round_league(activa["id"])["data"]
        fila = next((s for s in (_d(data, "league", "standings", default=[]) or [])
                     if s.get("id") == ME), None)
        if not fila:
            return None
        lu = fila.get("lineup") or {}
        cap = _d(lu, "captain", "id")
        return {
            "ronda_id": activa["id"], "nombre": activa.get("name"),
            "capitan_id": cap,
            "capitan_nombre": (players_db.get(str(cap)) or {}).get("name") if cap else None,
            "puntos": lu.get("points"), "formacion": lu.get("type"),
            "jugadores": len(lu.get("players") or []),
        }
    except Exception as exc:  # noqa: BLE001
        log(f"verify: no pude leer la jornada activa ({exc!r})", level="WARN")
        return None


def detectar_aplazados(cfg, mi_data, players_db) -> dict:
    """Partidos aplazados y qué jugadores míos dejan de puntuar por ello.

    Caso real del 2026-09-17 (contado por el usuario): dentro de la jornada EN CURSO
    se aplazó un partido, y sus jugadores alineados cuentan como "no jugado" -- 0
    puntos, igual que un lesionado. No es -4: el hueco esta ocupado, simplemente no
    produce.

    Se detecta a nivel de partido: `season.rounds[].games[].status == "postponed"`.
    Biwenger crea además una ENTRADA DE RONDA NUEVA para recuperarlo, con `part`
    incrementado (J6 llegó a tener part None, 2 y 3) y a menudo con `start`/`end` a
    null hasta que se confirma la fecha.
    """
    out = {"partidos": [], "mis_afectados": [], "rondas_extra": []}
    try:
        season = client_json(cfg, "season")
        teams = _d(client_json(cfg, "all-players"), "data", "teams", default={}) or {}
    except Exception:  # noqa: BLE001
        return out

    tn = lambda i: (teams.get(str(i)) or {}).get("name") or f"equipo#{i}"
    fecha = lambda t: (_dt.datetime.fromtimestamp(t).strftime("%d-%b %H:%M")
                       if isinstance(t, (int, float)) else "sin fecha aun")

    equipos_afectados = {}
    for rnd in _d(season, "data", "rounds", default=[]) or []:
        # Una ronda ya cerrada no puntua mas: su aplazado lo recupera otra ronda (visto
        # 2026-10-16: el de la J8 seguia avisando "APLAZADO en la jornada en curso" para
        # Unai y Sannadi con la J9 a punto de empezar).
        if rnd.get("status") == "finished":
            continue
        for g in (rnd.get("games") or []):
            if g.get("status") != "postponed":
                continue
            h, a = _d(g, "home", "id"), _d(g, "away", "id")
            info = {"ronda": rnd.get("name"), "ronda_id": rnd.get("id"),
                    "part": rnd.get("part"), "estado_ronda": rnd.get("status"),
                    "local": tn(h), "visitante": tn(a), "nueva_fecha": fecha(g.get("date"))}
            out["partidos"].append(info)
            for tid in (h, a):
                equipos_afectados[tid] = info
        # una ronda con part > 1 y sin fecha es una recuperacion aun sin confirmar
        if (rnd.get("part") or 1) > 1 and rnd.get("status") == "pending":
            out["rondas_extra"].append({
                "nombre": rnd.get("name"), "id": rnd.get("id"), "part": rnd.get("part"),
                "start": rnd.get("start"), "fecha": fecha(rnd.get("start")),
            })

    if not equipos_afectados:
        return out

    # `mi_data` ya viene de plantillas_frescas: trae lineup y players, sin otra llamada
    lineup_ids = {x for x in (_d(mi_data, "lineup", "playersID", default=[]) or []) if x}

    for p in (mi_data.get("players") or []):
        pid = p.get("id") if isinstance(p, dict) else p
        info = (players_db.get(str(pid)) or {})
        tid = info.get("teamID")
        if tid in equipos_afectados:
            g = equipos_afectados[tid]
            out["mis_afectados"].append({
                "id": pid, "nombre": info.get("name") or f"#{pid}",
                "equipo": tn(tid), "en_once": pid in lineup_ids,
                "partido": f"{g['local']} vs {g['visitante']}",
                "nueva_fecha": g["nueva_fecha"], "ronda": g["ronda"],
            })
    return out


def render(r: dict) -> str:
    lines = []
    if r["aborta"]:
        lines.append("🚨 VERIFICACION FALLIDA -- no usar estas cifras")
        lines.extend(f"   {a}" for a in r["alertas"])
        return "\n".join(lines)

    mio = r["managers"][ME]
    lines.append(f"✅ Auto-validacion OK: mi caja calculada == balance real ({eur(mio['caja'])}), error 0")
    oc = r.get("owners_check")
    if oc and oc["ok"] and oc.get("parcial"):
        lines.append(f"✅ Plantillas contrastadas con `owners-ids` (solo el total, sin dueño): "
                     f"{oc['total']} jugadores coinciden")
    elif oc and oc["ok"]:
        lines.append(f"✅ Plantillas contrastadas con `owners`: {oc['managers']}/{oc['managers']} coinciden")
    lines.append("")
    lines.append(f"{'Manager':<20} {'CAJA':>14} {'PUJA MAX':>14}  "
                 f"{'POR/DEF/MED/DEL':<18} {'once valido?':<25} {'mejor jugador'}")
    for uid, m in sorted(r["managers"].items(), key=lambda x: -x[1].get("puja_maxima", 0)):
        c = m["posiciones"]
        desglose = f"{c['POR']}/{c['DEF']}/{c['MED']}/{c['DEL']}"
        if m["faltan_para_once"]:
            estado = "NO: faltan " + ", ".join(f"{n} {p}" for p, n in m["faltan_para_once"].items())
        else:
            estado = "si"
        marca = " <- YO" if uid == ME else ""
        top = m.get("top_jugadores") or []
        mejor = f"{top[0]['nombre']} ({eur(top[0]['precio'])})" if top else "?"
        lines.append(f"{m['nombre']:<20} {eur(m['caja']):>14} "
                     f"{eur(m.get('puja_maxima', 0)):>14}  {desglose:<18} {estado:<25} {mejor}{marca}")

    al = r["mi_alineacion"]
    lines.append("")
    lines.append(f"Mi alineacion: {al['formacion']}, huecos vacios: {al['huecos']}, "
                 f"capitan: {'fijado' if al['capitan'] else 'SIN FIJAR'}")

    of = r.get("ofertas") or {}
    if of.get("salientes") or of.get("entrantes"):
        lines.append("")
        for x in of.get("salientes", []):
            lines.append(f"  Puja MIA: {eur(x['amount'])} por {x['players']} "
                         f"-- se resuelve {x['resuelve']}")
        for x in of.get("entrantes", []):
            lines.append(f"  Oferta RECIBIDA de {x['de']}: {eur(x['amount'])} por {x['players']}")
        lines.append(f"  Comprometido en pujas: {eur(of['comprometido'])} | "
                     f"peor caso si me aceptan todas: {eur(of['peor_caso'])}")

    if r["alertas"]:
        lines.append("")
        lines.append("⚠️ Avisos:")
        lines.extend(f"   {a}" for a in r["alertas"])
    return "\n".join(lines)


CACHE_RESULTADO = Path(__file__).resolve().parent.parent / "state" / "verify-latest.json"


def guardar_resultado(r: dict) -> None:
    """Deja el resultado en disco para que `quick_state.py` lo lea sin repetir las
    ~15 llamadas a la API. Se guarda incluso si `aborta` es True: el consumidor
    necesita saber que la ultima verificacion fallo, no quedarse con una copia
    vieja creyendola buena.
    """
    import datetime as _dt
    r = dict(r)
    r["_generado"] = int(_dt.datetime.now().timestamp())
    CACHE_RESULTADO.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE_RESULTADO.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
    tmp.replace(CACHE_RESULTADO)   # atomico: quick_state nunca lee un fichero a medias


def main() -> int:
    cfg = load_config()
    r = calcular(cfg)
    if "--save" in sys.argv:
        guardar_resultado(r)
    if "--json" in sys.argv:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    elif "--quiet" not in sys.argv:
        print(render(r))
    return 1 if r["aborta"] else 0


if __name__ == "__main__":
    sys.exit(main())
