#!/usr/bin/env python3
"""Exposición económica real: qué puedo gastar sin arriesgarme a empezar jornada en negativo.

Reglas de la liga (confirmadas por el usuario, 2026-08-30):
- Una puja por un jugador CON dueño se resuelve cuando ese manager acepta o rechaza,
  no en el corte de las 07:00. Puede caer en cualquier momento: el dinero comprometido
  hay que darlo por gastado desde que se puja.
- Una puja por un jugador SIN dueño (lo vende la liga) sí se resuelve a las 07:00.
- El saldo puede ser negativo entre jornadas, pero NO se puede EMPEZAR una jornada en
  negativo: no se puntúa (0 puntos). Es preferible salir con un jugador menos (-4) que
  puntuar 0.
- Las jornadas son estrictamente secuenciales: ninguna empieza hasta que termina la activa
  (incluidas las aplazadas). Por eso basta con mirar la jornada activa de `home.data.events`
  para saber la fecha límite; no hace falta calendario completo.
- Al terminar la jornada se ingresan los puntos + bonus ANTES de que arranque la siguiente.
  Ese ingreso NO se cuenta aquí a propósito: es una previsión, y el objetivo del cálculo es
  el suelo garantizado, no el escenario probable. Si sobra margen, mejor.
- Poner un jugador en venta NO garantiza ingresar: si nadie puja, en el corte de las 07:00
  el motor del mercado te OFRECE entre -5% y +5% de su valor, y sigue siendo tuya la decisión
  de aceptarla. Por tanto una venta listada solo cuenta como colchón si queda al menos un
  corte de las 07:00 antes de la fecha límite Y alguien (tú o el agente) acepta la oferta.

Dos plazos (2026-10-16): una puja por un jugador SIN dueño no se cobra hasta el corte de su
venta (`until`). Si ese corte cae DESPUÉS del arranque de la próxima jornada, esa puja no
puede dejarte en negativo en ella: su plazo real es la primera jornada que arranca después
del corte. Por eso hay dos techos:
- `puja_maxima_ahora`: para pujas que pueden cobrarse antes del arranque (a managers, o a
  libres cuyo corte cae antes). Plazo = próxima jornada.
- `puja_maxima_libre`: para pujas a libres cuyo corte cae después del arranque. Plazo =
  primera jornada tras el corte, contando TODAS las pujas (las de managers también).
Sin esto, el agente diario (20:30) quedaba bloqueado cada día de jornada para fichar libres.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

# La oferta del mercado va de -5% a +5% del valor. Uso el suelo (-5%) más un
# margen de prudencia: el ingreso no está garantizado hasta que se acepta.
SALE_HAIRCUT = 0.95

# Formaciones que admite Biwenger (DEF, MED, DEL), siempre con 1 portero.
FORMACIONES = [(3, 4, 3), (3, 5, 2), (4, 3, 3), (4, 4, 2), (4, 5, 1), (5, 3, 2), (5, 4, 1)]
PLAYERS_INDEX = Path(__file__).resolve().parent.parent / "state" / "players-index.json"


def _posiciones() -> dict:
    """id -> 'POR'/'DEF'/'MED'/'DEL', de state/players-index.json (se refresca a diario)."""
    try:
        raw = json.loads(PLAYERS_INDEX.read_text(encoding="utf-8")).get("players") or {}
        return {int(k): v.get("position") for k, v in raw.items() if str(k).isdigit()}
    except Exception:  # noqa: BLE001
        return {}


def once_posible(ids, posiciones: dict) -> bool:
    c = {"POR": 0, "DEF": 0, "MED": 0, "DEL": 0}
    for pid in ids:
        pos = posiciones.get(pid)
        if pos in c:
            c[pos] += 1
    return c["POR"] >= 1 and any(c["DEF"] >= d and c["MED"] >= m and c["DEL"] >= f
                                 for d, m, f in FORMACIONES)


def colchon(team: dict, deadline, corte, entrantes=(), extra_ventas=(),
            posiciones: dict | None = None) -> dict:
    """Lo que puedo cobrar vendiendo antes de `deadline` SIN dejar el once incompleto.

    Hasta el 2026-10-16 se sumaban todos los listados a tiempo. Ese día, con Koke,
    Francho, Berrocal y Ortiz listados, el techo para Isco salía 9,17M, pero vender los
    cuatro dejaba solo 3 DEF y 4 MED: hueco en el once (-4). Ahora se elige la
    combinación de ventas de más valor que deja un once posible. `entrantes` son los
    jugadores de pujas que en el peor caso se ganan (cuentan como plantilla) y
    `extra_ventas` (pid, precio) los listados que el plan pone antes de pujar.
    """
    posiciones = _posiciones() if posiciones is None else posiciones
    recoverable, sales_detail, hay_corte = _recuperable(team, deadline, corte)
    ventas = [(d["player"], d["price"]) for d in sales_detail if d["a_tiempo"]]
    if hay_corte:
        ventas += [(int(pid), int(price)) for pid, price in extra_ventas]
    ventas = list(dict(reversed(ventas)).items())[::-1]   # un relistado no cuenta dos veces
    plantilla = [p.get("id") for p in _d(team, "data", "players", default=[]) or []]
    plantilla += [int(x) for x in entrantes if x is not None]

    if not posiciones:
        # Sin posiciones no puedo comprobar el once: comportamiento anterior, avisado.
        bruto = sum(p for _, p in ventas)
        return {"cushion": int(bruto * SALE_HAIRCUT), "vendibles": [v[0] for v in ventas],
                "recoverable": bruto, "sales_detail": sales_detail,
                "hay_corte": hay_corte, "sin_posiciones": True}

    mejor, elegidas = 0, []
    n = len(ventas)
    for mask in range(1 << min(n, 10)):     # máximo 5 listados (+ los del plan): trivial
        sel = [ventas[i] for i in range(n) if mask >> i & 1]
        valor = sum(p for _, p in sel)
        if valor <= mejor:
            continue
        fuera = {pid for pid, _ in sel}
        if once_posible([x for x in plantilla if x not in fuera], posiciones):
            mejor, elegidas = valor, [pid for pid, _ in sel]
    return {"cushion": int(mejor * SALE_HAIRCUT), "vendibles": elegidas,
            "recoverable": sum(p for _, p in ventas), "sales_detail": sales_detail,
            "hay_corte": hay_corte, "sin_posiciones": False}


def _proximo_corte(now: int) -> int:
    """Timestamp del próximo cierre de mercado (07:00 hora local)."""
    ahora = dt.datetime.fromtimestamp(now)
    corte = ahora.replace(hour=7, minute=0, second=0, microsecond=0)
    if ahora >= corte:
        corte += dt.timedelta(days=1)
    return int(corte.timestamp())


def _d(node, *path, default=None):
    for key in path:
        if not isinstance(node, dict):
            return default
        node = node.get(key)
    return node if node is not None else default


def compute(market: dict, team: dict, home: dict, now: int | None = None,
           season: dict | None = None) -> dict:
    now = now or int(dt.datetime.now().timestamp())
    me = _d(home, "data", "user", "id")

    balance = _d(market, "data", "status", "balance", default=0)
    maximum_bid = _d(market, "data", "status", "maximumBid")

    # Dinero comprometido: mis pujas salientes pendientes. Las de managers pueden
    # ejecutarse ya; las de libres, en el corte de su venta (`until`).
    committed, committed_detail = 0, []
    libres = []  # (amount, until) de pujas a jugadores sin dueño
    entrantes = []  # (players, until o None si es a un manager)
    for off in _d(market, "data", "offers", default=[]) or []:
        if off.get("status") != "waiting" or off.get("type") != "purchase":
            continue
        if me is not None and _d(off, "from", "id") != me:
            continue
        amount = int(off.get("amount") or 0)
        committed += amount
        if not off.get("to"):
            libres.append((amount, off.get("until")))
        entrantes.append((off.get("requestedPlayers") or [],
                          None if off.get("to") else off.get("until")))
        committed_detail.append({
            "offer_id": off.get("id"),
            "amount": amount,
            "players": off.get("requestedPlayers"),
            "to": _d(off, "to", "name"),
            "resuelve": "cuando el manager acepte/rechace" if off.get("to") else "en el corte de las 07:00",
        })

    # Fecha límite: inicio de la próxima jornada que todavía no ha arrancado --
    # es el instante exacto en que se aplica "no puedes EMPEZAR en negativo".
    # Fuente preferida: `season.rounds` (fechas reales confirmadas por API,
    # encontrado 2026-09-11 inspeccionando el tráfico real de la web -- ver
    # `get_season_calendar` en biwenger_client.py). Si no está disponible, cae a
    # `home.events`, pero ojo: su `end` no es fiable mientras el round esté
    # `pending` (a veces sale idéntico al `start`, no la fecha real de cierre) --
    # solo como último recurso.
    deadline, deadline_label = None, None
    rounds = _d(season, "data", "rounds", default=None)
    if rounds:
        for rnd in rounds:
            start = rnd.get("start")
            if isinstance(start, int) and start > now and (deadline is None or start < deadline):
                deadline, deadline_label = start, rnd.get("short") or rnd.get("name")
    else:
        for ev in _d(home, "data", "events", default=[]) or []:
            if ev.get("type") != "round":
                continue
            end = ev.get("end")
            if isinstance(end, int) and (deadline is None or end < deadline):
                deadline, deadline_label = end, ev.get("short") or ev.get("name")

    corte = _proximo_corte(now)

    # Una puja a un libre cuyo corte cae DESPUÉS del arranque no se cobra antes de él.
    def _antes(until, limite):
        return limite is None or not isinstance(until, int) or until <= limite

    tardias = sum(a for a, u in libres if not _antes(u, deadline))
    worst = balance - committed + tardias            # al arrancar la próxima jornada
    entrantes_j9 = [p for ps, u in entrantes if _antes(u, deadline) for p in ps]
    entrantes_todos = [p for ps, _ in entrantes for p in ps]
    posiciones = _posiciones()
    c1 = colchon(team, deadline, corte, entrantes_j9, posiciones=posiciones)
    recoverable, sales_detail, hay_corte_a_tiempo = c1["recoverable"], c1["sales_detail"], c1["hay_corte"]
    cushion = c1["cushion"]
    covered = worst + cushion

    hours_left = round((deadline - now) / 3600, 1) if deadline else None

    # Segundo plazo: primera jornada que arranca después del próximo corte. Si el corte
    # es antes del arranque, coincide con el primero y no aporta nada.
    deadline_libre, label_libre = deadline, deadline_label
    if deadline is not None and corte > deadline:
        deadline_libre, label_libre = None, None
        for rnd in rounds or []:
            start = rnd.get("start")
            if isinstance(start, int) and start > corte and (deadline_libre is None or start < deadline_libre):
                deadline_libre, label_libre = start, rnd.get("short") or rnd.get("name")
        if deadline_libre is None:   # sin calendario: no me arriesgo, mismo plazo estricto
            deadline_libre, label_libre = deadline, deadline_label
    if deadline_libre == deadline:
        worst_libre, cushion_libre = worst, cushion
    else:
        # Todas las pujas: las de managers pueden caer ya y las de libres en el corte.
        worst_libre = balance - committed
        cushion_libre = colchon(team, deadline_libre, corte, entrantes_todos,
                                posiciones=posiciones)["cushion"]
    hours_libre = round((deadline_libre - now) / 3600, 1) if deadline_libre else None
    techo_libre = _techo_efectivo(worst_libre, cushion_libre, hours_libre, maximum_bid, label_libre)

    # El colchón depende de la posición del fichaje: si entra un MED, puedo vender otro
    # MED sin dejar hueco. Techo por posición, con un jugador ficticio (id -1) entrando.
    por_posicion = {}
    if posiciones:
        for pos in ("POR", "DEF", "MED", "DEL"):
            pos_x = {**posiciones, -1: pos}
            c_a = colchon(team, deadline, corte, entrantes_j9 + [-1], posiciones=pos_x)["cushion"]
            c_l = (colchon(team, deadline_libre, corte, entrantes_todos + [-1], posiciones=pos_x)["cushion"]
                   if deadline_libre != deadline else c_a)
            por_posicion[pos] = {
                "ahora": _techo_efectivo(worst, c_a, hours_left, maximum_bid, deadline_label).get("puja_maxima_ahora"),
                "libre": _techo_efectivo(worst_libre, c_l, hours_libre, maximum_bid, label_libre).get("puja_maxima_ahora"),
            }

    return {
        "balance": balance,
        "maximum_bid": maximum_bid,
        "committed": committed,
        "committed_detail": committed_detail,
        "committed_libres_tras_arranque": tardias,
        "worst_case_balance": worst,
        "recoverable_listed": recoverable,
        "cushion_after_haircut": cushion,
        "covered_balance": covered,
        "colchon_no_garantizado": True,
        "deadline_ts": deadline,
        "deadline_label": deadline_label,
        "hours_to_deadline": hours_left,
        "proximo_corte": corte,
        "corte_antes_del_limite": hay_corte_a_tiempo,
        "risk_negative_at_kickoff": covered < 0,
        "sales_detail": sales_detail,
        "vendibles_sin_hueco": c1["vendibles"],
        "colchon_sin_posiciones": c1["sin_posiciones"],
        "entrantes_j9": entrantes_j9,
        "entrantes_todos": entrantes_todos,
        **_techo_efectivo(worst, cushion, hours_left, maximum_bid, deadline_label),
        "libre": {
            "deadline_ts": deadline_libre,
            "deadline_label": label_libre,
            "hours_to_deadline": hours_libre,
            "worst_case_balance": worst_libre,
            "cushion_after_haircut": cushion_libre,
            "aplica_a": "pujas a jugadores sin dueño cuyo corte cae después de "
                        f"{deadline_label}" if deadline_libre != deadline else "igual que puja_maxima_ahora",
        },
        "puja_maxima_libre": techo_libre.get("puja_maxima_ahora"),
        "puja_maxima_por_posicion": por_posicion,
        "limite_que_ata_libre": techo_libre.get("limite_que_ata"),
    }


def _recuperable(team: dict, deadline, corte) -> tuple[int, list, bool]:
    """Ventas listadas que dan tiempo a cobrar antes de `deadline`.

    Una venta solo aporta colchón si da tiempo a que el mercado genere la oferta
    (siguiente corte de las 07:00) y a aceptarla antes de la fecha límite.
    """
    hay_corte_a_tiempo = deadline is None or corte <= deadline
    recoverable, sales_detail = 0, []
    for sale in _d(team, "data", "market", default=[]) or []:
        price = int(sale.get("price") or 0)
        until = sale.get("until")
        listado_vivo = deadline is None or not isinstance(until, int) or until >= corte
        a_tiempo = hay_corte_a_tiempo and listado_vivo
        if a_tiempo:
            recoverable += price
        sales_detail.append({"player": sale.get("playerID"), "price": price,
                             "until": until, "a_tiempo": a_tiempo,
                             "nota": "requiere aceptar la oferta del mercado"})
    return recoverable, sales_detail, hay_corte_a_tiempo


def _techo_efectivo(worst, cushion, hours_left, maximum_bid, etiqueta) -> dict:
    """Cuanto es lo maximo que se puede pujar AHORA, y que limite lo decide.

    Hay cuatro topes solapados (exposicion, max_bid_eur, 80% de maximumBid y gasto
    diario) y hasta la auditoria del 2026-09-17 no habia forma de saber cual ataba.
    Medido ese dia: el que manda es la EXPOSICION (dinamica, ~1,2M), y max_bid_eur
    (8M) era solo un backstop; desde 2026-10-16 esta en null y manda maximumBid. Exponerlo evita discutir
    sobre topes que en realidad nunca entran en juego.
    """
    try:
        from common import load_config  # noqa: PLC0415
        g = (load_config() or {}).get("guardrails") or {}
    except Exception:  # noqa: BLE001
        g = {}
    candidatos = []
    if worst is not None:
        # Dentro de la ventana dura no vale el colchon de las ventas: tiene que salir
        # del dinero real, porque no hay tiempo de cobrar nada.
        dentro = hours_left is not None and hours_left <= float(g.get("hard_zero_window_hours", 24))
        candidatos.append((worst if dentro else worst + cushion,
                           f"exposicion ({'ventana dura de ' + str(etiqueta) if dentro else 'con colchon de ventas'})"))
    if g.get("max_bid_eur"):
        candidatos.append((int(g["max_bid_eur"]), "max_bid_eur"))
    if maximum_bid:
        share = float(g.get("max_share_of_maximum_bid") or 1.0)
        candidatos.append((int(maximum_bid * share),
                           "maximumBid" if share >= 1 else f"{int(share*100)}% de maximumBid"))
    if not candidatos:
        return {}
    techo, quien = min(candidatos, key=lambda x: x[0])
    return {"puja_maxima_ahora": max(techo, 0), "limite_que_ata": quien,
            "topes_ordenados": [{"tope": t, "limite": q}
                                for t, q in sorted(candidatos, key=lambda x: x[0])]}


def main() -> int:
    from common import load_config, snapshot_dir
    cfg = load_config()
    d = snapshot_dir()
    def rd(name):
        p = d / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    print(json.dumps(compute(rd("market.json"), rd("team.json"), rd("home.json"),
                             season=rd("season.json")),
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
