#!/usr/bin/env python3
"""
Harvester del tablon de Biwenger -> ledger persistente de la skill.

Problema que resuelve: `GET /home` solo devuelve una ventana rodante de ~8
entradas del tablon de la liga (compras, ventas, bonus). Si nadie consulta el
endpoint antes de que un evento salga de esa ventana, se pierde para siempre
-- en particular el bonus `dailyStreak` (250.000 EUR cada vez que un manager
canjea la racha de 5 dias) y las ventas de rivales (a diferencia de una compra, una
venta no se puede reconstruir despues consultando la plantilla actual del
rival, porque el jugador ya no esta ahi).

Este script esta pensado para ejecutarse con frecuencia (via launchd, ver
com.ojeador.ledgerharvester.plist) y simplemente:
  1. Pide el tablon actual.
  2. Fusiona cualquier entrada nueva (market/transfer/bonus/roundFinished) en
     data/ledger.json, de forma idempotente (no duplica si ya estaba).
  3. Registra qué anadio, para poder auditar despues.

No decide nada ni ejecuta ninguna accion sobre la cuenta -- es un proceso de
solo lectura, seguro de correr tantas veces como se quiera.
"""
from __future__ import annotations

import fcntl
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from biwenger_client import BiwengerClient  # noqa: E402

SKILL_DIR = Path(__file__).resolve().parent.parent
LEDGER_PATH = SKILL_DIR / "data" / "ledger.json"
LOG_DIR = SKILL_DIR / "logs"
LOCK_PATH = SKILL_DIR / "logs" / ".harvester.lock"


def log(msg: str) -> None:
    import datetime as dt

    stamp = dt.datetime.now().isoformat(timespec="seconds")
    line = f"{stamp} {msg}"
    print(line, flush=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOG_DIR / "harvester.log", "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def load_ledger() -> dict:
    if not LEDGER_PATH.exists():
        return {"entries": {}, "bonuses": {}}
    with open(LEDGER_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def save_ledger(ledger: dict) -> None:
    tmp = LEDGER_PATH.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(ledger, fh, ensure_ascii=False, indent=2)
    tmp.replace(LEDGER_PATH)


def _duplicate(entries: dict, player: int, user_id: int, amount: int, date: int) -> bool:
    """Coincidencia por contenido (no por clave exacta), tolerancia +-15min.

    El tablon, el campo `owner.date` de un jugador, y el timestamp `modified`
    de una oferta aceptada pueden diferir varios minutos para el mismo evento
    real (confirmado: una venta propia registrada manualmente al aceptar una
    oferta, vs la misma venta tal como la publica despues el tablon, llegaron
    a diferir 238s -- muy por encima de una tolerancia de pocos segundos, lo
    que produjo una entrada duplicada real el 2026-09-02). Ademas, a lo largo
    de la sesion se han usado distintos prefijos de clave (`market|`,
    `transfer|`, `sale|`, `transfer_buy|`) para el mismo tipo de movimiento,
    asi que comparar por contenido (no por clave exacta) es imprescindible.
    15 minutos cubre con margen cualquier desfase visto hasta ahora entre
    fuentes para el mismo evento, sin ser tan amplio como para confundir dos
    ventas reales distintas del mismo jugador el mismo dia (raro, pero se
    compara tambien el importe exacto como filtro adicional).
    """
    for e in entries.values():
        if (
            e.get("player") == player
            and e.get("user_id") == user_id
            and e.get("amount") == amount
            and abs(e.get("date", 0) - date) <= 900
        ):
            return True
    return False


def merge_board(ledger: dict, board: list[dict]) -> int:
    entries = ledger.setdefault("entries", {})
    bonuses = ledger.setdefault("bonuses", {})
    added = 0

    for item in board:
        itype = item.get("type")
        date = item.get("date")

        if itype == "market":
            for c in item.get("content", []):
                to = c.get("to")
                if not to:
                    continue
                player, uid, amount = c["player"], to["id"], c["amount"]
                if _duplicate(entries, player, uid, amount, date):
                    continue
                key = f"market|{date}|{player}|{uid}"
                entries[key] = {
                    "date": date, "type": "market", "player": player,
                    "user_id": uid, "user": to.get("name"), "amount": amount,
                }
                added += 1

        elif itype == "transfer":
            for c in item.get("content", []):
                player, amount = c["player"], c["amount"]
                frm, to = c.get("from"), c.get("to")
                if frm and not _duplicate(entries, player, frm["id"], amount, date):
                    key = f"transfer|{date}|{player}|{frm['id']}"
                    entries[key] = {
                        "date": date, "type": "transfer", "player": player,
                        "user_id": frm["id"], "user": frm.get("name"), "amount": amount,
                    }
                    added += 1
                if to and not _duplicate(entries, player, to["id"], amount, date):
                    key = f"transfer_buy|{date}|{player}|{to['id']}"
                    entries[key] = {
                        "date": date, "type": "transfer_buy", "player": player,
                        "user_id": to["id"], "user": to.get("name"), "amount": amount,
                    }
                    added += 1

        elif itype == "bonus":
            for c in item.get("content", []):
                user = c.get("user", {})
                uid = user.get("id")
                key = f"bonus|{date}|{c.get('reason')}|{uid}"
                if key in bonuses:
                    continue
                bonuses[key] = {
                    "date": date, "type": c.get("reason"), "user_id": uid,
                    "user": user.get("name"), "bonus": c.get("amount"),
                }
                added += 1

        elif itype == "roundFinished":
            content = item.get("content", {})
            round_obj = content.get("round") or {}
            rid = round_obj.get("id")
            rname = round_obj.get("name") or f"Jornada (id {rid})"
            for r in content.get("results", []):
                user = r.get("user", {})
                uid = user.get("id")
                key = f"{rid}|{uid}"
                if key in bonuses:
                    continue
                # Esquema unico, SIEMPRE: "round" = nombre legible, "round_id" =
                # int. Bug real detectado 2026-09-12: una version anterior de
                # este bloque guardaba "round" como el id numerico y omitia
                # "round_id" del todo -- cualquier lectura que filtrara por
                # `'round_id' in v` descartaba en silencio esas entradas (asi
                # se perdieron J3/J4/J6 de un analisis, aunque el dato SI
                # estaba en el ledger). Ver bid_budget_estimation.md.
                bonuses[key] = {
                    "date": date, "round": rname, "round_id": rid, "user_id": uid,
                    "user": user.get("name"), "points": r.get("points"),
                    "bonus": r.get("bonus") or 0, "reason": r.get("reason"),
                }
                added += 1

    return added


def backfill_full(client: BiwengerClient, ledger: dict, page_size: int = 50,
                  max_pages: int = 200) -> tuple[int, int]:
    """Recorre TODO el historico del tablon via `GET /league/{id}/board?offset=&limit=`
    (encontrado inspeccionando trafico real de la web, 2026-09-11 -- ver
    `BiwengerClient.get_board_page`). Sin cursor ni `hasMore`: se para cuando una
    pagina vuelve mas corta que `page_size` (o vacia). Devuelve (paginas, anadidos).
    """
    offset = 0
    added_total = 0
    pages = 0
    while pages < max_pages:
        resp = client.get_board_page(offset, page_size)
        page = resp.get("data") or []
        pages += 1
        added_total += merge_board(ledger, page)
        log(f"backfill: pagina {pages} (offset={offset}) -> {len(page)} entradas, "
            f"{added_total} anadidas hasta ahora")
        if len(page) < page_size:
            break
        offset += page_size
    return pages, added_total


def main() -> int:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    lockfile = open(LOCK_PATH, "w")
    try:
        fcntl.flock(lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log("ya hay una ejecucion en curso, salgo")
        return 75

    full = "--full" in sys.argv

    try:
        client = BiwengerClient()
        if full or client.league_id is None:
            client.get_account()  # asegura login y league_id resuelto
        ledger = load_ledger()
        # Instalación nueva o cambio de liga (2026-12-13): `/home` solo trae los ~8 últimos
        # movimientos, así que sin recorrer el tablón entero la caja de los rivales no cuadra
        # y verify_state aborta. Se hace solo la primera vez (o al cambiar de liga).
        hecho = ledger.get("backfill") or {}
        if hecho.get("league_id") not in (None, client.league_id):
            viejo = LEDGER_PATH.with_name(f"ledger-liga-{hecho['league_id']}.json")
            LEDGER_PATH.replace(viejo)
            log(f"cambio de liga: el histórico anterior queda en {viejo.name}")
            ledger, hecho = {"entries": {}, "bonuses": {}}, {}
        if not hecho:
            if not full:
                client.get_account()
            full = True
            log("primera vez con esta liga: recorro el tablón entero desde el inicio")
        before = len(ledger.get("entries", {})) + len(ledger.get("bonuses", {}))

        if full:
            pages, added = backfill_full(client, ledger)
            after = len(ledger.get("entries", {})) + len(ledger.get("bonuses", {}))
            import time as _time
            ledger["backfill"] = {"ts": int(_time.time()), "league_id": client.league_id, "paginas": pages}
            save_ledger(ledger)
            log(f"backfill completo: {pages} paginas, {added} nuevas fusionadas "
                f"(ledger {before} -> {after})")
            return 0

        home = client.get_home()
        board = (home.get("data", {}).get("league", {}) or {}).get("board", [])
        if not board:
            log("tablon vacio o sin datos, nada que hacer")
            return 0

        added = merge_board(ledger, board)
        after = len(ledger.get("entries", {})) + len(ledger.get("bonuses", {}))

        if added:
            save_ledger(ledger)
            log(f"tablon: {len(board)} entradas revisadas, {added} nuevas fusionadas "
                f"(ledger {before} -> {after})")
        else:
            log(f"tablon: {len(board)} entradas revisadas, nada nuevo")
        return 0
    except Exception as exc:  # noqa: BLE001
        log(f"ERROR: {exc!r}")
        return 1
    finally:
        fcntl.flock(lockfile, fcntl.LOCK_UN)
        lockfile.close()


if __name__ == "__main__":
    sys.exit(main())
