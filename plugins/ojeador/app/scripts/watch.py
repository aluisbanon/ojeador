#!/usr/bin/env python3
"""Vigilancia ligera del mercado, cada hora, sin modelo y sin ejecutar nada.

Refresca market/team/home, calcula la exposición (exposure.py) y compara contra
la pasada anterior (state/watch-last.json). Solo manda Telegram si hay algo
nuevo desde la última vez:

  - una oferta nueva recibida sobre un jugador tuyo en venta
  - el riesgo de empezar la jornada en negativo pasa de False a True
  - cualquier movimiento de mercado de cualquier manager (compra/venta), sin
    umbral de importe por ahora
  - una venta tuya a punto de expirar (<3h) sin resolver
  - la racha diaria (`account.dailyStreak`) llega a 5: canjea SOLO el premio
    de 250.000€ (`redeem-streak`, POST /account/dailyStreak/redeem) y avisa del
    resultado, incluso en el bootstrap. Es la unica escritura de este script,
    aprobada por el usuario el 2026-10-10. Si el canje falla, avisa para hacerlo
    a mano.
  - quedan pocas horas para que cierre la alineación de la jornada (mismo
    instante que el riesgo de negativo: el primer partido de la ronda activa)
    y no hay capitán fijado, o la alineación tiene menos de 11 jugadores

La primera vez que corre no manda avisos de "todo lo que ya existía": se limita
a fijar la base (bootstrap) para no soltar un aluvión de mensajes con el
histórico completo del tablón.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exposure  # noqa: E402
import notify  # noqa: E402
from common import (LOGS, ROOT, STATE, escape_md, eur, load_config, load_managers_index,  # noqa: E402
                    load_players_index, log, modo_prudente, motivo_claude, player_label,
                    run_client)

WATCH_STATE = STATE / "watch-last.json"
EXPIRING_SOON_HOURS = 3
LINEUP_WARNING_HOURS = 6


UMBRAL_LATIDO_H = 26.0   # un dia + 2h de margen: no chilla por un retraso
# El latido viejo se avisa una vez y luego cada REPETIR_LATIDO_H, no en cada pasada horaria:
# el 2026-12-09/10 llegó el mismo aviso cada hora toda la noche (30h, 31h, 32h...).
REPETIR_LATIDO_H = 12.0
AVISOS_POR_MENSAJE = 20
AVISO_CADUCA_H = 24.0  # sin Telegram configurado se acumularían y llegarían todos de golpe
# Se envían primero: son los que tienen hora límite.
URGENTES = ("🚨", "⏳", "🧩")
PLIST_DIARIO = ROOT / "launchd" / "com.ojeador.daily.plist.tpl"


def _d(node, *path, default=None):
    for key in path:
        if not isinstance(node, dict):
            return default
        node = node.get(key)
    return node if node is not None else default


def fetch(cfg: dict, subcmd: str) -> dict:
    try:
        proc = run_client(cfg, [subcmd])
    except Exception as exc:  # noqa: BLE001
        log(f"watch: {subcmd} excepcion {exc!r}", level="ERROR")
        return {}
    if proc.returncode != 0:
        log(f"watch: {subcmd} fallo rc={proc.returncode}: {(proc.stderr or '')[:300]}", level="ERROR")
        return {}
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        log(f"watch: {subcmd} devolvio JSON invalido", level="ERROR")
        return {}


def load_state() -> dict:
    if WATCH_STATE.exists():
        try:
            return json.loads(WATCH_STATE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"bootstrapped": False, "board_seen": [], "offers_seen": [],
            "risk_negative": False, "sales_warned": [], "streak_alerted": False,
            "lineup_alerted_for": None}


def save_state(state: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    WATCH_STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def marcar_visto(vistos: dict, clave) -> bool:
    """Anota `clave` como la más reciente de `vistos`; True si no se había visto nunca.

    `vistos` es un dict usado como conjunto CON orden, para que al recortar con `[-N:]`
    caiga siempre lo que lleva más tiempo sin aparecer. Con un `set` el orden es arbitrario:
    al pasar de 200 ofertas se olvidaba en cada pasada alguna oferta viva y se reenviaba
    como nueva cada hora. Lo ya visto que sigue apareciendo también pasa al final: así nunca
    se olvida algo que Biwenger todavía devuelve.
    """
    nueva = clave not in vistos
    vistos.pop(clave, None)
    vistos[clave] = None
    return nueva


def texto_ajeno(texto, maximo: int) -> str:
    """Nombre o mensaje escrito por otra persona: una sola línea, corto y sin formato.

    Sin esto podrían colar enlaces camuflados o una línea que imite un aviso del bot. Va siempre
    fuera de negritas: dentro de ellas Telegram no admite escapes.
    """
    return escape_md(" ".join(str(texto or "").split())[:maximo])


def pendientes_vigentes(state: dict, ahora_ts: float) -> list[dict]:
    """Avisos sin entregar que siguen valiendo; ignora entradas dañadas y las de más de un día."""
    cola = state.get("avisos_pendientes")
    return [a for a in (cola if isinstance(cola, list) else [])
            if isinstance(a, dict) and isinstance(a.get("texto"), str)
            and isinstance(a.get("ts"), (int, float)) and 0 <= ahora_ts - a["ts"] < AVISO_CADUCA_H * 3600]


def enviar_cola(state: dict, extra: list[str], cfg: dict) -> tuple[int, int]:
    """Envía `avisos_pendientes` (y `extra`, que no se guarda); devuelve (enviados, sin enviar).

    Cada aviso sale de la cola guardada solo cuando Telegram confirma su mensaje: antes se daba
    por avisado sin mirar el resultado, y una caída de red o pasar de 20 avisos los perdía.
    Cada lote cabe en un solo mensaje de Telegram: si notify.send tuviera que partirlo, un fallo a
    medias repetiría lo entregado y el corte podría separar un escape de su carácter.
    """
    cabecera = "*Biwenger · aviso*"
    ahora = dt.datetime.now()
    cola = [(a, a["texto"] if ahora.timestamp() - a["ts"] < 1800 else
             f"{a['texto']} (aviso de {_cuando(dt.datetime.fromtimestamp(a['ts']), ahora)})")
            for a in state.get("avisos_pendientes", [])]
    cola += [(None, texto) for texto in extra]
    cola.sort(key=lambda par: not par[1].startswith(URGENTES))
    enviados = 0
    while enviados < len(cola):
        mensaje, n = cabecera, 0
        for _, texto in cola[enviados:enviados + AVISOS_POR_MENSAJE]:
            if n and len(mensaje) + 1 + len(texto) > notify.MAX_LEN:
                break
            mensaje += "\n" + texto
            n += 1
        if not notify.send(mensaje, cfg):
            break
        enviados += n
        state["avisos_pendientes"] = [a for a, _ in cola[enviados:] if a is not None]
        save_state(state)
    return enviados, len(cola) - enviados


def board_movements(home: dict, players_idx: dict) -> list[dict]:
    """Aplana el tablon en movimientos individuales: compra libre o traspaso."""
    board = _d(home, "data", "league", "board", default=[]) or []
    out = []
    for item in board:
        itype = item.get("type")
        date = item.get("date")
        if itype == "market":
            for c in item.get("content", []):
                to = c.get("to")
                if not to:
                    continue
                key = f"market|{date}|{c.get('player')}|{to.get('id')}"
                nombre = player_label(players_idx, c.get("player"))
                out.append({"key": key, "text": f"🔁 {texto_ajeno(to.get('name'), 60)} fichó a {nombre} "
                                                 f"por {eur(c.get('amount'))}"})
        elif itype == "transfer":
            for c in item.get("content", []):
                frm, to = c.get("from"), c.get("to")
                if not frm:
                    continue
                key = f"transfer|{date}|{c.get('player')}|{frm.get('id')}"
                nombre = player_label(players_idx, c.get("player"))
                counterpart = f" a {texto_ajeno(to.get('name'), 60)}" if to else " (venta al mercado)"
                out.append({"key": key, "text": f"🔁 {texto_ajeno(frm.get('name'), 60)} vendió a {nombre}"
                                                 f"{counterpart} por {eur(c.get('amount'))}"})
    return out


GANGA_GAP_PCT_MIN = 0.5  # % minimo de gap para avisar, evita ruido de gaps de 0,0-0,4%


def oportunidades_suelo_desfasado(market: dict, players_idx: dict) -> list[dict]:
    """Libres cuyo suelo (fijo desde que se listaron) se quedo por debajo de su valor
    en vivo -- comprarlos al suelo ya seria comprarlos con plusvalia asegurada hoy
    mismo. Ver `references/market_analysis.md` ("Suelo desfasado") y L14.

    Solo cuenta si ademas sigue subiendo (`priceIncrement > 0`): un gap positivo con
    el jugador ya girado a la baja es una foto fija, no una ganga que vaya a crecer
    (mismo criterio de L10).
    """
    sales = _d(market, "data", "sales", default=[]) or []
    out = []
    for s in sales:
        if s.get("user"):  # solo libres, no listados de otro manager (ahi el precio
            continue       # pedido esta inflado a proposito, no desfasado a tu favor
        pid = s.get("player", {}).get("id")
        info = players_idx.get(str(pid)) or {}
        valor_vivo = info.get("price")
        suelo = s.get("price")
        inc = info.get("priceIncrement") or 0
        if not (isinstance(valor_vivo, int) and isinstance(suelo, int) and suelo > 0):
            continue
        gap = valor_vivo - suelo
        gap_pct = gap / suelo * 100
        if gap_pct < GANGA_GAP_PCT_MIN or inc <= 0:
            continue
        key = f"ganga|{pid}|{s.get('date')}"
        nombre = player_label(players_idx, pid)
        out.append({"key": key, "text": (
            f"💰 *Suelo desfasado*: {nombre} listado a {eur(suelo)}, ya vale "
            f"{eur(valor_vivo)} en vivo (+{gap_pct:.1f}%, sube {eur(inc)}/día) — "
            f"comprarlo al suelo ya es plusvalía asegurada hoy.")})
    return out


VERIFY_STALE_HOURS = 3.0  # corre cada hora (:05); 3h de margen antes de avisar


def aviso_verify_stale() -> str | None:
    """Avisa si `com.ojeador.verify` (cada hora, `--quiet`) lleva
    demasiado sin refrescar `state/verify-latest.json`.

    Agujero detectado auditando el pipeline el 2026-09-26: ese job corre con
    `--quiet`, así que **nunca escribe nada en sus logs ni en Telegram pase lo
    que pase** -- ni al funcionar bien (silencio por diseño) ni si lleva días
    fallando en cada pasada (mismo silencio, indistinguible desde fuera sin
    mirar el fichero a mano). Mismo problema de fondo que motivó
    `aviso_latido()` para la pasada de decisión: nada avisaba de lo que NO
    pasaba. Aquí se aplica el mismo remedio: mirar cuándo se generó por
    última vez y avisar si se queda viejo.
    """
    path = STATE / "verify-latest.json"
    if not path.exists():
        return ("🫥 `com.ojeador.verify` nunca ha generado "
                "`state/verify-latest.json` -- comprueba que el job esté cargado "
                "(`launchctl list | grep biwenger.verify`).")
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return "🫥 `state/verify-latest.json` ilegible: no sé de cuándo es el último cálculo."
    generado = d.get("_generado")
    if not isinstance(generado, (int, float)):
        return None  # version antigua sin marca de tiempo, no se puede juzgar
    horas = (dt.datetime.now().timestamp() - generado) / 3600
    if horas < VERIFY_STALE_HOURS:
        return None
    return (f"🫥 La caja de los rivales (`verify_state.py`) lleva *{horas:.1f}h* sin "
            f"refrescarse -- debería correr cada hora. Revisa `logs/verify.err.log` "
            f"y `launchctl list | grep biwenger.verify`.")


def aviso_latido() -> str | None:
    """Avisa si el agente lleva demasiado tiempo sin DECIDIR.

    Agujero detectado en la auditoria del 2026-09-17: si launchd falla, el portatil
    esta apagado a las 20:30 o el cliente deja de autenticar, el agente simplemente
    no corre y NADIE se entera. El sistema era ciego a su propio silencio: todo lo
    demas avisa de lo que pasa, nada avisaba de lo que NO pasa.

    Se mira SOLO la clave `decision`. El informe de las 07:30 lleva su propia clave
    a proposito: si compartieran marca, el informe la mantendria fresca cada manana y
    taparia que las pasadas de decision llevan dias muertas.
    """
    path = STATE / "heartbeat.json"
    if not path.exists():
        return ("🫥 No hay registro de ninguna ejecucion del agente "
                "(`state/heartbeat.json` no existe). Si acabas de instalarlo es normal; "
                "si no, el pase diario nunca ha llegado al final.")
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return "🫥 `state/heartbeat.json` ilegible: no se cuando corrio el agente."

    dec = (d or {}).get("decision")
    if not isinstance(dec, dict):
        inf = (d or {}).get("informe") or {}
        extra = (f" El informe si corre (ultimo: {inf.get('iso', '?')[:16]}), "
                 f"asi que el problema esta en la pasada de decision, no en launchd."
                 if inf else "")
        return ("🫥 El agente no ha DECIDIDO nunca: no hay marca `decision` en el "
                f"latido.{extra}")

    horas = _horas_desde(dec)
    if horas < UMBRAL_LATIDO_H:
        return None
    inf = (d or {}).get("informe") or {}
    ahora = dt.datetime.now()
    fallo = _fallo_ultimo_claude(dec.get("ts"))
    if fallo:
        cuando, motivo = fallo
        pista = f" Intento fallido {_cuando(cuando, ahora)}: {motivo}."
    elif inf and _horas_desde(inf) < UMBRAL_LATIDO_H:
        pista = (" El informe diario SI corre, asi que launchd funciona: mira "
                 "`logs/launchd.err.log`, el plan o la autenticacion del cliente.")
    else:
        pista = " Revisa `launchctl list | grep biwenger`."
    ts = dec.get("ts")
    ultima = (_cuando(dt.datetime.fromtimestamp(ts), ahora) if isinstance(ts, (int, float))
              else dec.get("iso", "?")[:16])
    proximo = _proximo_pase(ahora)
    return (f"🫥 El agente lleva *{horas:.0f}h* sin decidir (última decisión: {ultima})."
            f"{pista}" + (f" Próximo intento: {proximo}." if proximo else ""))


_MESES_ES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def _cuando(t: dt.datetime, ahora: dt.datetime) -> str:
    """'hoy a las 13:00', 'ayer a las 13:00' o 'el 8-dic a las 13:05' (el aviso del 10-dic
    decía «Último intento: sin cupo» sin fecha y parecía que faltaba cupo en ese momento)."""
    dias = (ahora.date() - t.date()).days
    dia = {0: "hoy", 1: "ayer"}.get(dias, f"el {t.day}-{_MESES_ES[t.month - 1]}")
    return f"{dia} a las {t:%H:%M}"


def _horas_diarias() -> list[tuple[int, int]]:
    """[(13, 0)] según el plist del repo (antes el texto decía 20:30 a fuego y era falso)."""
    try:
        import plistlib
        import re
        # Sin comentarios: el del plist lleva "--", que launchd acepta pero no es XML válido.
        xml = re.sub(r"<!--.*?-->", "", PLIST_DIARIO.read_text(encoding="utf-8"), flags=re.S)
        horas = plistlib.loads(xml.encode()).get("StartCalendarInterval")
        horas = horas if isinstance(horas, list) else [horas]
        return sorted((int(h["Hour"]), int(h.get("Minute", 0))) for h in horas)
    except Exception:  # noqa: BLE001
        return []


def _proximo_pase(ahora: dt.datetime) -> str | None:
    for dias in (0, 1):
        for h, m in _horas_diarias():
            t = (ahora + dt.timedelta(days=dias)).replace(hour=h, minute=m, second=0, microsecond=0)
            if t > ahora:
                return f"{'hoy' if dias == 0 else 'mañana'} a las {t:%H:%M}"
    return None


def _fallo_ultimo_claude(desde_ts) -> tuple[dt.datetime, str] | None:
    """Cuándo y por qué falló la última llamada del pase diario, si es posterior a la última
    decisión buena."""
    motivo_codex = STATE / "motor-motivo.txt"  # lo deja motor.py si ChatGPT (Codex) falla
    if motivo_codex.exists():
        mtime = motivo_codex.stat().st_mtime
        if not isinstance(desde_ts, (int, float)) or mtime > desde_ts:
            texto = motivo_codex.read_text(encoding="utf-8").strip()
            if texto:
                return dt.datetime.fromtimestamp(mtime), texto
    logs = sorted(LOGS.glob("claude-????-??-??.json"))
    if not logs:
        return None
    ultimo = logs[-1]
    mtime = ultimo.stat().st_mtime
    if isinstance(desde_ts, (int, float)) and mtime <= desde_ts:
        return None
    try:
        motivo = motivo_claude(json.loads(ultimo.read_text(encoding="utf-8")))
    except Exception:  # noqa: BLE001 -- un log raro no puede tumbar el resto de avisos
        return None
    return (dt.datetime.fromtimestamp(mtime), motivo) if motivo else None


def toca_avisar_latido(state: dict, ahora_ts: float) -> bool:
    """Primer aviso de un latido viejo: sí. Después, solo cada REPETIR_LATIDO_H."""
    previo = state.get("latido_avisado_ts")
    if isinstance(previo, (int, float)) and ahora_ts - previo < REPETIR_LATIDO_H * 3600:
        return False
    state["latido_avisado_ts"] = ahora_ts
    return True


def _horas_desde(h) -> float:
    ts = (h or {}).get("ts")
    if not isinstance(ts, (int, float)):
        return 1e9
    return (dt.datetime.now().timestamp() - ts) / 3600


def main() -> int:
    cfg = load_config()
    state = load_state()

    market = fetch(cfg, "market")
    team = fetch(cfg, "team")
    home = fetch(cfg, "home")
    account = fetch(cfg, "account")
    season = fetch(cfg, "season")
    if not market or not team or not home:
        log("watch: snapshot incompleto (fallo algún endpoint), no comparo esta pasada", level="WARN")
        return 1

    exp = exposure.compute(market, team, home, season=season)
    bootstrapping = not state.get("bootstrapped", False)
    # max_age_hours=2, no el defecto de 24: el escaneo de "suelo desfasado" (C2)
    # necesita el `price` en vivo, que se mueve a diario -- una cache de hasta 24h
    # podia arrastrar el precio de ayer y dar gaps falsos o, peor, esconder uno real
    # (visto en real el 2026-09-25: cache de las 02:12 seguia con el valor de Yamal
    # de antes del corte, y el escaneo no detectaba nada). Refresca la cache
    # compartida para todos los scripts, no solo para watch.py.
    players_idx = load_players_index(cfg, max_age_hours=2)
    alerts: list[str] = []

    # A) ofertas nuevas recibidas sobre jugadores mios en venta
    seen_offers = dict.fromkeys(state.get("offers_seen", []))
    for off in _d(team, "data", "offers", default=[]) or []:
        if off.get("status") != "waiting" or off.get("to") is None:
            continue
        oid = off.get("id")
        if oid is None or not marcar_visto(seen_offers, oid):
            continue
        if not bootstrapping:
            nombres = ", ".join(player_label(players_idx, pid)
                                for pid in (off.get("requestedPlayers") or []))
            alerts.append(f"📩 Nueva oferta recibida: {eur(off.get('amount'))} "
                          f"por {nombres or 'jugador desconocido'}")

    # B) riesgo de negativo al empezar jornada: solo en el flanco de subida
    was_risk = bool(state.get("risk_negative", False))
    is_risk = bool(exp["risk_negative_at_kickoff"])
    if is_risk and not was_risk and not bootstrapping:
        alerts.append(f"🚨 RIESGO DE EMPEZAR {exp.get('deadline_label') or 'la jornada'} EN NEGATIVO "
                      f"— peor caso {eur(exp['covered_balance'])}, quedan {exp['hours_to_deadline']}h")

    # C) movimientos de cualquier manager en el tablon, sin umbral de importe
    seen_board = dict.fromkeys(state.get("board_seen", []))
    for mv in board_movements(home, players_idx):
        if not marcar_visto(seen_board, mv["key"]):
            continue
        if not bootstrapping:
            alerts.append(mv["text"])

    # C2) libres con el suelo desfasado de su valor real -- L14 / market_analysis.md
    for op in oportunidades_suelo_desfasado(market, players_idx):
        if not marcar_visto(seen_board, op["key"]):
            continue
        if not bootstrapping:
            alerts.append(op["text"])

    # C3) mensajes nuevos en el chat (privados + chat de la liga), añadido 2026-10-22.
    # El chat va por Firebase, no por /home: sin esto, una respuesta de un manager a un
    # `chat_post` solo se veía abriendo la app. La primera vez (sin `chat_seen`) solo
    # fija la base, sin avisar de lo antiguo.
    chat_seen = dict.fromkeys(state.get("chat_seen", []))
    chat_base = "chat_seen" not in state
    chat_activo = bool((cfg.get("chat") or {}).get("firebase_api_key"))
    inbox = fetch(cfg, "chat-inbox") if chat_activo else []
    nuevos_chat = []
    for hilo in inbox if isinstance(inbox, list) else []:
        for m in hilo.get("messages") or []:
            key = f"{hilo.get('channel')}:{m.get('date')}:{m.get('from')}"
            if not marcar_visto(chat_seen, key):
                continue
            if not m.get("mine") and not chat_base and not bootstrapping:
                nuevos_chat.append((hilo, m))
    if nuevos_chat:
        managers = load_managers_index(cfg)
        for hilo, m in nuevos_chat:
            autor = managers.get(str(m.get("from"))) or hilo.get("name") or f"manager #{m.get('from')}"
            autor = texto_ajeno(autor, 60)
            texto = texto_ajeno(m.get("content"), 400)
            if hilo.get("kind") == "private":
                alerts.append(f"💬 {autor} te escribe por privado: «{texto}»")
            else:
                alerts.append(f"💬 Chat de la liga · {autor}: «{texto}»")

    # D) ventas propias a punto de expirar sin resolver
    warned_sales = dict.fromkeys(state.get("sales_warned", []))
    now_ts = int(dt.datetime.now().timestamp())
    for sale in exp.get("sales_detail", []):
        pid = sale.get("player")
        until = sale.get("until")
        if not isinstance(until, int):
            continue
        venta = f"{pid}|{until}"  # no solo el jugador: si se renueva la venta, vuelve a avisar
        if venta in warned_sales:
            marcar_visto(warned_sales, venta)  # sigue en venta: que no caiga en el recorte
            continue
        hours_left = (until - now_ts) / 3600
        if 0 < hours_left <= EXPIRING_SOON_HOURS:
            marcar_visto(warned_sales, venta)
            if not bootstrapping:
                nombre = player_label(players_idx, pid)
                alerts.append(f"⏳ La venta de {nombre} expira en {hours_left:.1f}h sin resolver")

    # E) racha diaria llega a 5: se canjea sola (regla del usuario 2026-10-10).
    # El canje resetea la racha a 0 en Biwenger. Si falla, se avisa una sola vez
    # (streak_alerted) para canjear a mano y se reintenta en cada pasada.
    streak_alerted = bool(state.get("streak_alerted", False))
    streak = _d(account, "data", "account", "dailyStreak")
    streak_alert = None
    if isinstance(streak, int):
        if streak >= 5 and modo_prudente(cfg):
            if not streak_alerted:
                streak_alert = ("🎁 Racha de 5: ya puedes canjear 250.000€ en la app "
                                "(en modo prudente El Ojeador no lo canjea solo).")
                streak_alerted = True
        elif streak >= 5:
            res = fetch(cfg, "redeem-streak")
            balance = _d(res, "data", "balance")
            if _d(res, "status") == 200:
                log(f"watch: premio de racha canjeado, saldo {balance}")
                streak_alert = ("🎁 *Racha de 5 → premio canjeado automáticamente* (+250.000€)"
                                + (f", saldo ahora {eur(balance)}" if isinstance(balance, int) else ""))
                streak_alerted = False
            elif not streak_alerted:
                streak_alert = (f"⚠️ Racha de {streak} pero el canje automático del premio "
                                f"ha fallado — canjéalo a mano en la app (ver logs).")
                streak_alerted = True
        else:
            streak_alerted = False

    # F) alineacion/capitan sin confirmar a pocas horas del cierre (mismo
    # instante que el riesgo de negativo: el primer partido de la ronda activa).
    # Se avisa una vez por ronda (identificada por su deadline_ts) mientras siga
    # sin resolver; si se soluciona o cambia de ronda, se rearma solo.
    lineup_alert = None
    lineup = _d(team, "data", "lineup", default={}) or {}
    hours_left = exp.get("hours_to_deadline")
    deadline_ts = exp.get("deadline_ts")
    if hours_left is not None and 0 < hours_left <= LINEUP_WARNING_HOURS:
        captain = lineup.get("captain")
        players_ids = lineup.get("playersID") or []
        problemas = []
        if not captain:
            problemas.append("sin capitán")
        if len(players_ids) < 11:
            problemas.append(f"solo {len(players_ids)} jugadores en el once (deberían ser 11)")
        if problemas and state.get("lineup_alerted_for") != deadline_ts and not bootstrapping:
            lineup_alert = (f"🧩 Quedan {hours_left}h para el cierre de "
                            f"{exp.get('deadline_label') or 'la jornada'} y tu alineación "
                            f"tiene un problema: {', '.join(problemas)}.")
        if problemas:
            state["lineup_alerted_for"] = deadline_ts
        else:
            state["lineup_alerted_for"] = None
    elif hours_left is None or hours_left > LINEUP_WARNING_HOURS:
        state["lineup_alerted_for"] = None

    # Guardados antes de enviar y fuera al confirmarse el envío (enviar_cola). Sin tope de
    # cantidad, que podría tirar un urgente: los limita AVISO_CADUCA_H.
    nuevos = [] if bootstrapping else alerts + [a for a in (streak_alert, lineup_alert) if a]
    ts = dt.datetime.now().timestamp()
    pendientes = pendientes_vigentes(state, ts) + [{"ts": ts, "texto": a} for a in nuevos]

    state.update({
        "bootstrapped": True,
        "avisos_pendientes": pendientes,
        "offers_seen": list(seen_offers)[-200:],
        "board_seen": list(seen_board)[-500:],
        "chat_seen": list(chat_seen)[-500:],
        "sales_warned": list(warned_sales)[-50:],
        "risk_negative": is_risk,
        "streak_alerted": streak_alerted,
        "last_check": dt.datetime.now().isoformat(timespec="seconds"),
    })
    save_state(state)

    if bootstrapping:
        if streak_alert:
            notify.send(streak_alert, cfg)
        notify.send("👀 *Biwenger · vigilancia activada* — a partir de ahora aviso "
                    "por hora solo si hay algo nuevo (ofertas, movimientos de mercado, "
                    "riesgo de negativo, mensajes de chat, ventas a punto de expirar, canje automático de la racha de 5, "
                    "alineación/capitán sin confirmar cerca del cierre).", cfg)
        log("watch: primera pasada (bootstrap), base fijada" + (" (con aviso de racha)" if streak_alert else " sin avisos"))
        return 0

    latido = aviso_latido()
    if latido is None:
        if state.pop("latido_avisado_ts", None) is not None:  # al día: el próximo fallo se avisa ya
            save_state(state)
    elif toca_avisar_latido(state, dt.datetime.now().timestamp()):
        state["avisos_pendientes"].append({"ts": ts, "texto": latido})
        save_state(state)
    verify_stale = aviso_verify_stale()  # se recalcula en cada pasada: no hace falta guardarlo
    extra = [verify_stale] if verify_stale else []

    if not state["avisos_pendientes"] and not extra:
        log("watch: sin novedades")
        return 0

    enviados, sin_enviar = enviar_cola(state, extra, cfg)
    log(f"watch: {enviados} aviso(s) enviados"
        + (f" (fallo Telegram: {sin_enviar} sin enviar, se reintentan en la próxima pasada)" if sin_enviar else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
