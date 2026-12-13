#!/usr/bin/env python3
"""Ejecuta el plan del día aplicando los guardrails de config.json.

El plan lo escribe Claude; este script es el único que toca Biwenger de verdad.
Todo lo que no pase la validación se descarta, nunca se "arregla".

Uso:  apply_plan.py [--plan state/plan-latest.json] [--execute] [--dry-run]
"""
from __future__ import annotations

import argparse
from pathlib import Path
import json
import sys
import time

from common import (aviso_aceptado, STATE, append_ledger, die, eur, load_config, log, paused,
                    pending_lock, run_client, spent_today)

# type de acción -> argv del cliente (biwenger_client.py). Los ids son NUMÉRICOS.
ACTION_COMMANDS = {
    "bid":           lambda a: ["bid", str(a["player"]), str(a["amount"])]
                               + ([str(a["seller"])] if a.get("seller") is not None else []),
    "cancel_bid":    lambda a: ["cancel-bid", str(a["offer_id"])],
    "sell":          lambda a: ["sell", str(a["player"]), str(a["amount"])],
    "unsell":        lambda a: ["unsell", str(a["player"])],
    "respond_offer": lambda a: ["respond-offer", str(a["offer_id"]),
                                "accept" if a.get("accept") else "reject"],
    # El capitán es obligatorio: omitirlo BORRA el capitán actual (confirmado 2026-08-18).
    "lineup":        lambda a: ["lineup", str(a["formation"]),
                                ",".join(str(x) for x in a["players"])]
                               + ([str(a["captain"])] if a.get("captain") else []),
    # Mensaje en el tablón de la liga: lo leen los 9 managers (añadido 2026-10-22).
    "board_post":    lambda a: ["board-post", str(a["content"]), str(a.get("title") or "")],
    # Chat (Firebase, con aviso push): privado a `to_user` o, sin él, chat de la liga.
    "chat_post":     lambda a: ["chat-send", str(a["content"]),
                                str(a["to_user"]) if a.get("to_user") is not None else ""],
}

MONEY_ACTIONS = {"bid"}          # gastan caja
NEED_PLAYER = {"bid", "sell", "unsell"}
NEED_OFFER = {"cancel_bid", "respond_offer"}
# Coste corregido 2026-09-15: NO se cobra por guardar la alineación ni por incluir
# `captain`, solo por CAMBIAR de capitán (reenviar el mismo es gratis; ver
# api_reference.md). Se deja en 2 como cota superior conservadora porque aquí no se
# sabe si el plan cambia el capitán o no -- prefiero que el guardrail sobrestime el
# gasto antes que permitir un cambio de capitán sin contarlo.
CREDIT_COST = {"lineup": 2}


def load_plan(path) -> dict:
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        die(f"no hay plan en {path}")
    except json.JSONDecodeError as exc:
        die(f"plan ilegible: {exc}")
    if not isinstance(plan, dict) or not isinstance(plan.get("actions"), list):
        die("el plan debe ser un objeto con una lista 'actions'")
    return plan


def validate(actions: list, g: dict, balance: int | None, on_sale: int = 0,
             max_bid_api: int | None = None, exp: dict | None = None,
             ventas: dict | None = None,
             libres: dict | None = None,
             team: dict | None = None) -> tuple[list, list]:
    """Devuelve (aceptadas, rechazadas). Una acción rechazada nunca se ejecuta."""
    accepted, rejected = [], []
    # null en config = sin tope diario ni fijo (2026-10-16): manda maximumBid, que es
    # dinámico, más la exposición. Un tope fijo impedía pujar por una estrella.
    budget_left = (int(g["max_daily_spend_eur"]) - spent_today()
                   if g.get("max_daily_spend_eur") else None)
    exp = exp or {}
    # Peor caso: todas mis pujas salientes aceptadas. Las pujas a otro manager se
    # resuelven cuando él quiera, así que ese dinero está gastado desde ya.
    worst = exp.get("worst_case_balance")
    cushion = int(exp.get("cushion_after_haircut") or 0)
    hours_left = exp.get("hours_to_deadline")
    hard_window = float(g.get("hard_zero_window_hours", 24))
    # Segundo plazo (2026-10-16, ver exposure.py): una puja a un libre cuyo corte cae
    # después del arranque se mide contra la primera jornada tras el corte. Dos cuentas
    # separadas: `worst` (lo que puede cobrarse antes del arranque) y `worst_libre`
    # (todo), para que dos pujas del mismo plan no se escapen entre ellas.
    libre = exp.get("libre") or {}
    worst_libre = libre.get("worst_case_balance", worst)
    cushion_libre = int(libre.get("cushion_after_haircut") or 0) if libre else cushion
    hours_libre = libre.get("hours_to_deadline", hours_left)
    deadline_ts = exp.get("deadline_ts")
    libres = libres or {}
    # Colchón recalculado por puja (2026-10-16): solo ventas que dejan un once posible,
    # contando como plantilla a los jugadores que en el peor caso entran.
    nuevos_j9, nuevos_todos, extra_ventas = [], [], []
    sale_slots = int(g.get("max_players_on_sale", 5)) - on_sale
    credits_left = int(g.get("max_credits_per_run", 2))
    plantilla_actual = (ventas or {}).get("plantilla", 0)

    def reject(a, why):
        rejected.append({"action": a, "why": why})

    for raw in actions:
        if not isinstance(raw, dict):
            reject(raw, "no es un objeto")
            continue
        # Auditoría 2026-12-13: los campos internos (`_sin_capitan`, `_needs_confirm`…) los pone
        # solo este validador. Si vinieran del modelo (un plan con `_sin_capitan: true` no
        # contaría los créditos de la alineación), se quitan.
        a = {k: v for k, v in raw.items() if not str(k).startswith("_")}
        kind = a.get("type")

        if kind not in g["allowed_actions"]:
            reject(a, f"tipo no permitido: {kind}")
            continue
        if kind not in ACTION_COMMANDS:
            reject(a, f"sin comando de cliente para {kind}")
            continue

        # --- identificadores ---
        if kind in NEED_PLAYER:
            try:
                a["player"] = int(a["player"])
            except (KeyError, TypeError, ValueError):
                reject(a, "falta 'player' o no es un id numérico (los slugs no valen)")
                continue
        if kind in NEED_OFFER:
            try:
                a["offer_id"] = int(a["offer_id"])
            except (KeyError, TypeError, ValueError):
                reject(a, "falta 'offer_id' numérico")
                continue

        # --- tablón y chat: hacia fuera, así que SIEMPRE con `ok N` a mano ---
        if kind == "chat_post" and a.get("to_user") is not None:
            try:
                a["to_user"] = int(a["to_user"])
            except (TypeError, ValueError):
                reject(a, "'to_user' debe ser el user id numérico del manager")
                continue
        if kind in ("board_post", "chat_post"):
            content = a.get("content")
            if not isinstance(content, str) or not content.strip():
                reject(a, "falta 'content' (el texto del mensaje)")
                continue
            max_chars = int(g.get("board_max_chars", 500))
            if len(content) > max_chars:
                reject(a, f"mensaje demasiado largo ({len(content)} > {max_chars} caracteres)")
                continue
            if any(x.get("type") == kind for x in accepted):
                reject(a, f"solo un {kind} por plan")
                continue
            a["_needs_confirm"] = True

        # --- importes ---
        amount = 0
        if kind in MONEY_ACTIONS or "amount" in a:
            try:
                amount = int(a.get("amount") or 0)
            except (TypeError, ValueError):
                reject(a, "'amount' no es un entero")
                continue
            if amount < 0:
                reject(a, "'amount' negativo")
                continue

        if kind in MONEY_ACTIONS:
            if amount <= 0:
                reject(a, "una puja necesita 'amount' > 0")
                continue
            if g.get("max_bid_eur") and amount > int(g["max_bid_eur"]):
                reject(a, f"puja {eur(amount)} > tope {eur(g['max_bid_eur'])}")
                continue
            if budget_left is not None and amount > budget_left:
                reject(a, f"excede el presupuesto diario restante ({eur(budget_left)})")
                continue
            # El saldo puede ser negativo (Biwenger lo permite). El techo real
            # que impone el juego es maximumBid, no el balance.
            if max_bid_api is None:
                reject(a, "no sé la puja máxima que permite el juego ahora mismo: no pujo a ciegas")
                continue
            if max_bid_api is not None:
                share = float(g.get("max_share_of_maximum_bid") or 1.0)
                techo = int(max_bid_api * share)
                if amount > max_bid_api:
                    reject(a, f"puja {eur(amount)} > puja máxima que permite el juego ({eur(max_bid_api)})")
                    continue
                if amount > techo:
                    reject(a, f"puja {eur(amount)} > {int(share*100)}% de la puja máxima ({eur(techo)})")
                    continue
            # No empezar jornada en negativo: 0 puntos. Peor que salir con uno menos.
            # Libre = sin `seller` y con `user: null` en el mercado. Si su corte cae
            # después del arranque, no puede cobrarse antes: no cuenta para esta jornada.
            until = libres.get(a["player"]) if a.get("seller") is None else None
            tras_arranque = (isinstance(until, int) and deadline_ts is not None
                             and until > deadline_ts)
            c_j9, c_libre = cushion, cushion_libre
            if team is not None:
                import exposure  # noqa: PLC0415
                corte = exp.get("proximo_corte")
                c_j9 = exposure.colchon(team, deadline_ts, corte,
                                        list(exp.get("entrantes_j9") or []) + nuevos_j9 + [a["player"]],
                                        extra_ventas)["cushion"]
                c_libre = exposure.colchon(team, libre.get("deadline_ts", deadline_ts), corte,
                                           list(exp.get("entrantes_todos") or []) + nuevos_todos + [a["player"]],
                                           extra_ventas)["cushion"]
            plazos = [(worst_libre, c_libre, hours_libre, libre.get("deadline_label"))]
            if not tras_arranque:
                plazos.insert(0, (worst, c_j9, hours_left, exp.get("deadline_label")))
            fallo = None
            for w, c, h, label in plazos:
                if w is None:
                    continue
                w_after = w - amount
                if h is not None and h <= hard_window and w_after < 0:
                    fallo = (f"faltan {h}h para el cierre de {label} "
                             f"y dejaría {eur(w_after)} sin tiempo de vender")
                elif w_after + c < 0:
                    fallo = (f"riesgo de empezar {label} en negativo: peor caso {eur(w_after)} "
                             f"y solo {eur(c)} recuperable de lo que tienes en venta")
                if fallo:
                    break
            if fallo:
                reject(a, fallo)
                continue
            if worst is not None and not tras_arranque:
                worst -= amount
                nuevos_j9.append(a["player"])
            nuevos_todos.append(a["player"])
            if worst_libre is not None:
                worst_libre -= amount
            a["_plazo"] = libre.get("deadline_label") if tras_arranque else exp.get("deadline_label")

            if budget_left is not None:
                budget_left -= amount

        # --- reglas propias de la liga ---
        if kind == "sell":
            if sale_slots <= 0:
                reject(a, f"ya hay {int(g.get('max_players_on_sale', 5))} jugadores en venta (cupo lleno)")
                continue
            if amount <= 0:
                reject(a, "vender necesita 'amount' (precio >= valor de mercado)")
                continue
            sale_slots -= 1
            extra_ventas.append((a["player"], amount))

        # --- aceptar una venta: la acción más irreversible del sistema ---
        # Sin esto, la regla maestra del usuario (L2: "no se vende a nadie si no se ha
        # fichado") era solo texto en el prompt. Aquí se vuelve barrera.
        if kind == "respond_offer" and a.get("accept") and ventas:
            info = (ventas.get("ofertas") or {}).get(a["offer_id"])
            if info is None:
                reject(a, f"oferta {a['offer_id']} no está en el snapshot: no puedo "
                          f"comprobar a quién vendes ni por cuánto")
                continue

            pids = info["players"]
            tras_venta = plantilla_actual - len(pids)
            # Auditoría 2026-12-13: el umbral de confirmación se mide con el importe REAL de la
            # oferta, no con el `amount` del plan (lo escribe el modelo y puede faltar o ser 0).
            amount = max(amount, int(info.get("amount") or 0))

            # (1) nunca dejar la plantilla sin poder formar un once
            if tras_venta < 11:
                reject(a, f"aceptar dejaría la plantilla en {tras_venta} jugadores: "
                          f"hueco vacío garantizado (-4 por hueco)")
                continue

            # (2) L2/L7: no bajar de 12 salvo que la caja lo exija de verdad
            if tras_venta < 12 and (balance is None or balance >= 0):
                reject(a, f"aceptar dejaría {tras_venta} jugadores (sin banquillo) y el "
                          f"saldo no es negativo: primero el recambio dentro (L2/L7)")
                continue

            # (3) L9: no malvender... salvo para salir de negativo (jerarquía del usuario)
            valores = ventas.get("valores") or {}
            if any(p not in valores for p in pids):
                reject(a, "no tengo el valor de mercado de algún jugador de la oferta: no vendo a ciegas")
                continue
            valor = sum(valores[p] for p in pids)
            estados = ventas.get("estados") or {}
            lesionados = bool(pids) and all(estados.get(p) == "injured" for p in pids)
            if valor and info["amount"] < valor:
                if balance is not None and balance < 0:
                    log(f"venta por debajo del valor ({eur(info['amount'])} < "
                        f"{eur(valor)}) PERMITIDA: saldo negativo ({eur(balance)}), "
                        f"la regla dura de no arrancar en negativo manda", level="WARN")
                elif lesionados and info["amount"] >= valor * 0.98:
                    # Un lesionado que ya se quiere vender se acepta a <=2% del valor:
                    # su precio es frágil y un retraso en la vuelta lo hunde en un día.
                    log(f"venta por debajo del valor ({eur(info['amount'])} < "
                        f"{eur(valor)}) PERMITIDA: lesionado a <=2% del valor",
                        level="WARN")
                else:
                    reject(a, f"oferta {eur(info['amount'])} por debajo del valor de "
                              f"mercado ({eur(valor)}) y el saldo no es negativo: "
                              f"déjala expirar (L9)")
                    continue

            plantilla_actual = tras_venta

        if kind == "lineup":
            if not isinstance(a.get("players"), list) or not a["players"]:
                reject(a, "'players' debe ser una lista de ids")
                continue
            if not a.get("formation"):
                reject(a, "falta 'formation' (p.ej. '4-3-3')")
                continue
            # Guardar sin `captain` BORRA el capitán existente, así que se exige
            # mientras HAYA uno. Si no hay (estado normal al empezar jornada), dejarlo
            # vacío es legítimo y gratis: L4 manda decidir el capitán a última hora.
            if not a.get("captain"):
                if g.get("lineup_requires_captain", True) and (ventas or {}).get("capitan_actual"):
                    reject(a, "falta 'captain' y ahora mismo SÍ hay uno fijado: "
                              "guardar sin él lo borraría")
                    continue
                a["_sin_capitan"] = True
            if g.get("lineup_requires_confirm", True):
                a["_needs_confirm"] = True

        cost = 0 if a.get("_sin_capitan") else CREDIT_COST.get(kind, 0)
        if cost:
            if cost > credits_left:
                reject(a, f"excede el límite de créditos por ejecución ({g.get('max_credits_per_run', 2)})")
                continue
            credits_left -= cost

        if amount >= int(g["confirm_above_eur"]):
            a["_needs_confirm"] = True

        a["_amount"] = amount
        accepted.append(a)

        if len(accepted) >= int(g["max_actions_per_run"]):
            log(f"alcanzado max_actions_per_run={g['max_actions_per_run']}", level="WARN")
            break

    return accepted, rejected


def _snapshot_json(cfg: dict, key: str, default: str):
    from common import snapshot_dir
    path = snapshot_dir() / cfg["snapshot"]["commands"].get(key, default)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


IMPRESCINDIBLES = ("market", "team", "home", "season")
SNAPSHOT_LOCK = STATE / ".snapshot.lock"
RUN_LOCK = STATE / ".run.lock"


def _faltan_imprescindibles(cfg: dict) -> list[str]:
    """Los imprescindibles que no están o no son una respuesta buena de la API (status
    200 y `data`). "_raw" = el cliente imprimió texto (un error), no datos."""
    faltan = []
    for k in IMPRESCINDIBLES:
        d = _snapshot_json(cfg, k, f"{k}.json")
        if not isinstance(d, dict) or d.get("status") != 200 or not d.get("data"):
            faltan.append(k)
    return faltan


def asegurar_snapshot_de_hoy(cfg: dict) -> bool:
    """Valida contra la foto del día; si no está completa, saca una nueva antes.

    Entre las 00:00 y la pasada de la mañana no había foto del día: la puja máxima salía
    "desconocida" y se rechazaba toda puja pedida por el chat (20-nov, Vinícius). Ahora
    se saca una foto COMPLETA con snapshot.py (la misma de run_daily). Nada de mezclar
    datos de ayer ni lecturas sueltas en vivo. Si después falta algún imprescindible o
    no es válido, no se ejecuta nada. Con la pasada diaria en marcha no se saca otra
    (es ella quien llama, con su foto recién sacada) y dos capturas a la vez se
    excluyen con un lock."""
    import subprocess
    import time
    if not _faltan_imprescindibles(cfg):
        return True

    def no_ejecuto(motivo: str) -> bool:
        log(f"apply_plan: {motivo}: NO ejecuto nada", level="ERROR")
        print(json.dumps({"error": f"{motivo}; no se ejecuta nada"}, ensure_ascii=False))
        return False

    if RUN_LOCK.exists():
        # La pasada diaria acaba de sacar su foto y me llama ella: como siempre (sus
        # guardarraíles tratan lo que falte), sin una captura que pise la suya.
        log(f"apply_plan: foto del día incompleta ({', '.join(_faltan_imprescindibles(cfg))}) "
            "durante la pasada diaria; sigo con los guardarraíles de siempre", level="WARN")
        return True
    # Lock huérfano (proceso muerto de golpe): ninguna captura dura 10 min.
    if SNAPSHOT_LOCK.exists() and time.time() - SNAPSHOT_LOCK.stat().st_mtime > 600:
        SNAPSHOT_LOCK.rmdir()
    try:
        SNAPSHOT_LOCK.mkdir(parents=True)
    except FileExistsError:
        return no_ejecuto("otra captura de la foto del día está en marcha")
    try:
        log("apply_plan: la foto del día falta o está incompleta; saco una nueva antes de validar")
        try:
            rc = subprocess.run([sys.executable, str(Path(__file__).with_name("snapshot.py"))],
                                capture_output=True, text=True, timeout=180).returncode
        except subprocess.TimeoutExpired:
            rc = -1
    finally:
        SNAPSHOT_LOCK.rmdir()
    faltan = _faltan_imprescindibles(cfg)
    if rc != 0 or faltan:
        return no_ejecuto(f"foto del día incompleta (rc={rc}, faltan {', '.join(faltan) or '—'})")
    return True


def read_balance(cfg: dict) -> int | None:
    """Saldo real: market.data.status.balance es la fuente fiable."""
    market = _snapshot_json(cfg, "market", "market.json") or {}
    status = (market.get("data") or {}).get("status") or {}
    if isinstance(status.get("balance"), int):
        return status["balance"]
    account = _snapshot_json(cfg, "account", "account.json") or {}
    node = account.get("data", account) if isinstance(account, dict) else {}
    for key in ("balance", "cash", "money", "saldo"):
        if isinstance(node, dict) and isinstance(node.get(key), int):
            return node[key]
    return None


def read_max_bid(cfg: dict) -> int | None:
    """Puja máxima que el juego te permite ahora mismo (market.data.status.maximumBid)."""
    market = _snapshot_json(cfg, "market", "market.json") or {}
    status = (market.get("data") or {}).get("status") or {}
    return status["maximumBid"] if isinstance(status.get("maximumBid"), int) else None


def read_libres(cfg: dict) -> dict:
    """Jugadores sin dueño en el mercado -> `until` (corte en que se resuelve su puja)."""
    market = _snapshot_json(cfg, "market", "market.json") or {}
    out = {}
    for sale in (market.get("data") or {}).get("sales") or []:
        pid = (sale.get("player") or {}).get("id")
        if pid is not None and not sale.get("user"):
            out[int(pid)] = sale.get("until")
    return out


def read_players_on_sale(cfg: dict) -> int:
    """Cuántos jugadores propios tengo listados ahora mismo (cupo máximo 5)."""
    team = _snapshot_json(cfg, "team", "team.json") or {}
    listed = (team.get("data") or {}).get("market")
    return len(listed) if isinstance(listed, list) else 0


def read_ventas(cfg: dict) -> dict:
    """Contexto para poder validar `respond_offer`, la acción más irreversible.

    Hasta el 2026-09-17 `respond_offer` NO tenía NINGUNA validación: la regla maestra
    del usuario ("no se vende a nadie si no se ha fichado", L2) vivía solo en el prompt,
    o sea que era un consejo y no una barrera. Esto trae los datos que hacen falta para
    convertirla en barrera: cuántos jugadores tengo, qué jugador lleva cada oferta y
    cuánto vale de verdad en el mercado.
    """
    team = _snapshot_json(cfg, "team", "team.json") or {}
    data = team.get("data") or {}
    jugadores = data.get("players") or []

    # Solo las ofertas ENTRANTES (alguien quiere MI jugador). Las salientes son mis
    # pujas y comparten el mismo array `offers`: confundirlas haría que la validación
    # descontase de mi plantilla un jugador que ni es mío.
    yo = data.get("id")
    ofertas = {}
    for o in data.get("offers") or []:
        oid = o.get("id")
        if oid is None:
            continue
        de = (o.get("from") or {}).get("id")
        para = (o.get("to") or {}).get("id")
        if de == yo or para != yo:
            continue          # saliente: no es una venta mía
        ofertas[int(oid)] = {"amount": o.get("amount") or 0,
                             "players": [int(p) for p in (o.get("requestedPlayers") or [])]}

    # `all-players` no se guarda en el snapshot (1,5 MB), así que se pide aquí. Es una
    # lectura y este script ya corre fuera del contexto del modelo, no cuesta nada.
    valores, estados = {}, {}
    try:
        proc = run_client(cfg, ["all-players"], timeout=90)
        if proc.returncode == 0:
            raw = (json.loads(proc.stdout).get("data") or {}).get("players") or {}
            for pid, info in raw.items():
                if str(pid).isdigit() and isinstance((info or {}).get("price"), int):
                    valores[int(pid)] = info["price"]
                    estados[int(pid)] = (info or {}).get("status")
    except Exception as exc:  # noqa: BLE001
        log(f"apply_plan: sin valores de mercado para validar ventas ({exc!r})",
            level="WARN")

    capitan = ((data.get("lineup") or {}).get("captain") or {}).get("id")
    return {"plantilla": len(jugadores), "ofertas": ofertas, "valores": valores,
            "estados": estados, "capitan_actual": capitan}


def execute(cfg: dict, action: dict, dry_run: bool, approved: bool = False) -> dict:
    argv = ACTION_COMMANDS[action["type"]](action)
    # La puerta de confirmación va ANTES que la simulación (corregido 2026-10-22): la
    # fase 1 corre con --dry-run, y si aquí salía "dry_run" para todo, la fase 2
    # (auto_confirm_pending.py, que solo respeta status == "needs_confirm") aprobaba
    # sola alineaciones/capitán y pujas grandes. Pasó de verdad el 6, 9 y 15-oct.
    if action.get("_needs_confirm") and not approved:
        log(f"PENDIENTE DE CONFIRMAR  {' '.join(argv)}", level="WARN")
        return {"status": "needs_confirm", "cmd": argv}
    if dry_run:
        log(f"DRY-RUN  {' '.join(argv)}")
        return {"status": "dry_run", "cmd": argv}
    proc = run_client(cfg, argv, timeout=90)
    ok = proc.returncode == 0
    log(f"{'EJECUTADO' if ok else 'FALLÓ'}  {' '.join(argv)}", level="INFO" if ok else "ERROR")
    return {
        "status": "executed" if ok else "failed",
        "cmd": argv,
        "stdout": (proc.stdout or "").strip()[:400],
        "stderr": (proc.stderr or "").strip()[:400],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", default=str(STATE / "plan-latest.json"))
    ap.add_argument("--execute", action="store_true", help="fuerza ejecución real")
    ap.add_argument("--dry-run", action="store_true", help="fuerza simulación")
    ap.add_argument("--approved", action="store_true",
                    help="el usuario ya aprobó estas acciones: salta la puerta de confirmación")
    args = ap.parse_args()

    cfg = load_config()
    g = cfg["guardrails"]

    dry_run = bool(g.get("dry_run", True))
    if args.execute:
        dry_run = False
    if args.dry_run:
        dry_run = True

    if paused():
        log("state/PAUSE presente: no se ejecuta nada", level="WARN")
        dry_run = True

    if not aviso_aceptado(cfg):
        log("Aviso legal sin aceptar: solo simulación. Acéptalo con /ojeador:configurar",
            level="WARN")
        dry_run = True

    from pathlib import Path
    plan = load_plan(Path(args.plan))
    if not asegurar_snapshot_de_hoy(cfg):
        return 1
    balance = read_balance(cfg)
    on_sale = read_players_on_sale(cfg)
    max_bid_api = read_max_bid(cfg)

    import exposure
    exp = exposure.compute(_snapshot_json(cfg, "market", "market.json") or {},
                           _snapshot_json(cfg, "team", "team.json") or {},
                           _snapshot_json(cfg, "home", "home.json") or {},
                           season=_snapshot_json(cfg, "season", "season.json") or {})
    if exp.get("risk_negative_at_kickoff"):
        log(f"ALERTA: en el peor caso empiezas {exp['deadline_label']} en negativo "
            f"({eur(exp['covered_balance'])} incluso vendiendo lo listado)", level="ERROR")

    ventas = read_ventas(cfg)
    accepted, rejected = validate(plan["actions"], g, balance, on_sale,
                                  max_bid_api, exp, ventas, read_libres(cfg),
                                  _snapshot_json(cfg, "team", "team.json") or None)

    for item in rejected:
        log(f"RECHAZADA: {item['why']} :: {json.dumps(item['action'], ensure_ascii=False)[:200]}", level="WARN")

    results = []
    for action in accepted:
        outcome = execute(cfg, action, dry_run, args.approved)
        append_ledger({
            "type": action["type"],
            "player": action.get("player"),
            "amount": action.get("_amount", 0),
            "reason": action.get("reason", ""),
            **outcome,
        })
        results.append({**action, **outcome})

    summary = {
        "day": plan.get("day"),
        "dry_run": dry_run,
        "paused": paused(),
        "balance": balance,
        "players_on_sale": on_sale,
        "maximum_bid": max_bid_api,
        "exposure": exp,
        "summary": plan.get("summary", ""),
        "executed": [r for r in results if r["status"] == "executed"],
        "simulated": [r for r in results if r["status"] == "dry_run"],
        "needs_confirm": [r for r in results if r["status"] == "needs_confirm"],
        "failed": [r for r in results if r["status"] == "failed"],
        "rejected": rejected,
    }
    pendientes = [
        {"n": i + 1, **{k: v for k, v in r.items() if not k.startswith("_")}}
        for i, r in enumerate(results)
        if r["status"] in ("dry_run", "needs_confirm")
    ]
    # Ojo: al ejecutar una acción ya aprobada NO se reescribe la lista de
    # pendientes, o aprobar la 1 borraría la 2 y la 3. De esa lista se encarga
    # quien aprueba (telegram_bridge), quitando solo la que se ejecutó.
    if not args.approved:
        with pending_lock():  # el mismo lock que `ok N` y la fase automática
            (STATE / "pending.json").write_text(
                json.dumps({"day": plan.get("day"), "generado": int(time.time()),
                            "acciones": pendientes}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
    summary["pendientes"] = pendientes

    (STATE / "last-run.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
