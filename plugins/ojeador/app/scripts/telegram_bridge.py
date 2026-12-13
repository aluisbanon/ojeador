#!/usr/bin/env python3
"""Puente bidireccional de Telegram.

Dos capas, a propósito:

- **Rápida (sin modelo):** `estado`, `plan`, `ok N`, `no N`, `pausa`, `sigue`, `ayuda`.
  Aprobar una puja es un sí o un no sobre algo ya decidido y validado; no debe pasar
  por un LLM. Coste cero y respuesta inmediata.
- **Conversacional (con modelo):** cualquier otro texto se le pasa a `claude -p` (o a Codex si
  agent.motor es "codex": ver _chat_codex y scripts/motor.py) con la
  skill cargada. Puede leer y proponer, pero NO ejecutar: si propone acciones las deja
  en state/plan-latest.json, se validan con los guardrails y te las devuelve numeradas
  para que las apruebes con `ok N`.

Solo atiende mensajes del chat_id guardado en el Keychain. Cualquier otro se ignora.
"""
from __future__ import annotations

import hashlib
import json
import re
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from common import (ROOT, STATE, escape_md, eur, keychain, load_config, load_managers_index,
                    load_players_index, log, PAUSE_FILE, pending_lock, player_label, resolver_claude,
                    run_client, snapshot_dir,
                    AVISO_SESION, censurar, entorno_claude, fallo_de_sesion, limite_de_uso,
                    herramientas_prohibidas)

OFFSET_FILE = STATE / "telegram-offset.json"
SESSION_FILE = STATE / "chat-session.json"
SESSION_TTL_H = 6  # tras 6h sin hablar, empieza conversación nueva
API = "https://api.telegram.org/bot{token}/{method}"
MAX_LEN = 3800   # Telegram corta en 4096; dejo margen
LONG_POLL = 25   # segundos que Telegram retiene la conexión esperando mensajes

AYUDA = """*Comandos*
`estado` — saldo, exposición y riesgo
`plan` — propuestas pendientes, con botones ✅ Sí / ❌ No / ℹ️ Más info
`ok N` — te enseña la propuesta N y la ejecuta de verdad al confirmar (dinero real), igual que ✅ Sí
`ko N` (o `no N`) — la descarta, no hace nada
`rendimiento` — gana/pierde + plusvalía de tus fichajes reales
`bono` — proyección del bono de fin de jornada con puntos ya confirmados
`ficha <jugador>` — regularidad, €/punto, rango de precio, precio a 7 días, titularidad, calendario
`puja <jugador>` — si está en venta, cuánto pujaría cada rival y la puja que hace falta para ganarlo (solo calcula; para pujar de verdad escribe "puja por <jugador>")
`nota <texto>` — anota una decisión tuya que el agente debe respetar
`notas` — lista tus preferencias · `borra N` — elimina la N
`pausa` / `sigue` — freno de emergencia
`nuevo` — empieza conversación de cero
`ayuda` — esto

Cualquier otro texto se lo paso a la skill (tarda 1-3 min). Mantiene el hilo entre mensajes,
así que puedes decir "¿y ese otro?". Contesta corto; el porqué está en ℹ️ Más info. Puede
analizar y proponer, nunca ejecutar por su cuenta: lo que proponga vuelve con botones."""


# --------------------------------------------------------------------------- Telegram
def _api(token: str, method: str, _timeout: int = 40, **params):
    url = API.format(token=token, method=method)
    data = urllib.parse.urlencode(params).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=_timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as exc:
        # Telegram manda el 400 (Markdown desbalanceado, etc.) CON cuerpo JSON
        # util ({"ok": false, "description": "..."}), pero urlopen lo lanza como
        # excepcion en vez de devolverlo -- encontrado 2026-10-02 al perderse en
        # silencio la confirmacion de un `ko N` real. Sin esto, el reintento en
        # texto plano de enviar() nunca se llegaba a ejecutar para ESTE tipo de
        # fallo (solo cubria el caso, mas raro, de un 200 con ok:false). Se
        # devuelve el cuerpo igual que una respuesta normal para que ese
        # reintento ya existente sí se dispare.
        try:
            return json.loads(exc.read().decode())
        except Exception:  # noqa: BLE001
            return {"ok": False, "description": f"HTTP {exc.code}: {exc.reason}"}


def enviar(token: str, chat: str, texto: str, botones: list | None = None) -> int | None:
    """Manda `texto` (troceado si hace falta). `botones` va en el último trozo.
    Devuelve el message_id del último trozo enviado, o None."""
    mid = None
    trozos = [texto[i:i + MAX_LEN] for i in range(0, len(texto), MAX_LEN)] or [""]
    for i, trozo in enumerate(trozos):
        extra = {"reply_markup": teclado(botones)} if botones and i == len(trozos) - 1 else {}
        try:
            r = _api(token, "sendMessage", chat_id=chat, text=trozo,
                     parse_mode="Markdown", disable_web_page_preview="true", **extra)
        except Exception as exc:  # noqa: BLE001
            log(f"no pude enviar a Telegram: {exc!r}", level="ERROR")
            continue
        if r.get("ok"):
            mid = r["result"]["message_id"]
            continue
        # Markdown desbalanceado (p.ej. un '_' o '*' suelto en texto libre) hace
        # que Telegram rechace el mensaje ENTERO -- antes esto se ignoraba en
        # silencio y el trozo simplemente desaparecía. Reintento en texto plano
        # para que al menos llegue el contenido, y lo dejo anotado en el log.
        log(f"Telegram rechazó el mensaje ({r.get('description')}), reintento sin Markdown",
            level="WARN")
        try:
            r2 = _api(token, "sendMessage", chat_id=chat, text=trozo,
                      disable_web_page_preview="true", **extra)
            if r2.get("ok"):
                mid = r2["result"]["message_id"]
            else:
                log(f"reintento en texto plano también falló: {r2.get('description')}", level="ERROR")
        except Exception as exc:  # noqa: BLE001
            log(f"reintento en texto plano falló: {exc!r}", level="ERROR")
    return mid


# --------------------------------------------------------------------------- botones
# Botones bajo los mensajes (inline keyboard). Al pulsarlos llega un `callback_query`
# por el mismo getUpdates; se atiende en atender_boton(). `callback_data` tiene un
# tope de 64 bytes: va como "accion:n:huella" o "det:id".
def teclado(botones: list) -> str:
    """[[("texto", "callback_data"), ...], ...] -> reply_markup en JSON."""
    return json.dumps({"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in fila]
                                           for fila in botones]}, ensure_ascii=False)


def editar(token: str, chat: str, mid: int, texto: str, botones: list | None = None) -> None:
    """Reescribe un mensaje ya enviado. Sin `botones`, los quita."""
    extra = {"reply_markup": teclado(botones)} if botones else {}
    texto = texto[:MAX_LEN]
    r = _api(token, "editMessageText", chat_id=chat, message_id=mid, text=texto,
             parse_mode="Markdown", disable_web_page_preview="true", **extra)
    if not r.get("ok") and "not modified" not in (r.get("description") or ""):
        r = _api(token, "editMessageText", chat_id=chat, message_id=mid, text=texto,
                 disable_web_page_preview="true", **extra)
        if not r.get("ok"):
            log(f"no pude editar el mensaje {mid}: {r.get('description')}", level="WARN")


def responder_boton(token: str, callback_id: str, aviso: str = "") -> None:
    """Quita el relojito del botón pulsado (Telegram lo exige)."""
    try:
        _api(token, "answerCallbackQuery", callback_query_id=callback_id, text=aviso[:190])
    except Exception as exc:  # noqa: BLE001
        log(f"answerCallbackQuery falló: {exc!r}", level="WARN")


def leer_offset() -> int:
    if OFFSET_FILE.exists():
        try:
            return int(json.loads(OFFSET_FILE.read_text(encoding="utf-8"))["offset"])
        except Exception:  # noqa: BLE001
            pass
    return 0


def guardar_offset(v: int) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    OFFSET_FILE.write_text(json.dumps({"offset": v}), encoding="utf-8")


# --------------------------------------------------------------------------- capa rápida
def _json(path: Path, default=None):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def cmd_estado(cfg: dict) -> str:
    import exposure
    from common import snapshot_dir

    def leer(n):
        return _json(snapshot_dir() / n, {}) or {}

    e = exposure.compute(leer("market.json"), leer("team.json"), leer("home.json"),
                         season=leer("season.json"))
    if not e.get("maximum_bid") and not e.get("balance"):
        return "No hay snapshot de hoy todavía. El pase de las 22:30 lo genera."
    lineas = [
        f"*Estado* — {snapshot_dir().name}",
        f"Saldo: {eur(e['balance'])}",
        f"Comprometido en pujas: {eur(e['committed'])}",
        f"Peor caso: {eur(e['worst_case_balance'])}",
        f"Colchón por ventas: {eur(e['cushion_after_haircut'])} (no garantizado)",
        f"Cubierto: {eur(e['covered_balance'])}",
        f"Puja máxima del juego: {eur(e['maximum_bid'])}",
    ]
    if e.get("hours_to_deadline") is not None:
        lineas.append(f"Quedan {e['hours_to_deadline']}h para el fin de {e['deadline_label']}")
    if e.get("risk_negative_at_kickoff"):
        lineas.append("\n🚨 *RIESGO DE EMPEZAR EN NEGATIVO*. Pon jugadores en venta.")
    if PAUSE_FILE.exists():
        lineas.append("\n⏸️ En pausa: no ejecutará nada.")
    return "\n".join(lineas)


TYPE_LABEL = {
    "bid": "💰 Puja",
    "cancel_bid": "↩️ Retirar puja",
    "sell": "🏷️ Poner en venta",
    "unsell": "↩️ Retirar de la venta",
    "respond_offer": "📩 Responder a una oferta",
    "lineup": "🧩 Cambiar alineación",
    "board_post": "📣 Mensaje en el tablón (lo leen los 9)",
    "chat_post": "💬 Mensaje de chat (con aviso al móvil)",
}


def cmd_bono(cfg: dict) -> str:
    import round_bonus
    p = round_bonus.project(cfg)
    players = load_players_index(cfg)
    return round_bonus.render(p, players)


def _script(nombre: str, *args: str, timeout: int = 300) -> str:
    p = subprocess.run([sys.executable, str(ROOT / "scripts" / nombre), *args],
                       capture_output=True, text=True, timeout=timeout)
    salida = (p.stdout or "").strip()
    if p.returncode != 0 and not salida:
        return f"⚠️ {nombre} falló: {(p.stderr or '').strip()[-300:]}"
    return salida or "Sin resultados."


def cmd_ficha(jugador: str) -> str:
    if not jugador.strip():
        return "Dime el jugador: `ficha pedri`"
    return _script("metricas.py", jugador)


def cmd_puja(jugador: str) -> str:
    if not jugador.strip():
        return "Dime el jugador: `puja pedri`"
    return _script("pujas.py", jugador)


def cmd_rendimiento(cfg: dict) -> str:
    import outcomes
    positions = outcomes.build_positions(cfg)
    outcomes.enrich_live_prices(cfg, positions)
    players = load_players_index(cfg)
    return outcomes.render(positions, players)


def _huella(a: dict) -> str:
    """Identifica una propuesta concreta: si el plan cambia y el número N pasa a ser
    otra acción, un botón viejo no puede aprobarla por error."""
    # Auditoría 2026-11-19: incluye TODO lo que cambia el efecto (alineación, capitán, aceptar o
    # rechazar), para que un botón viejo no apruebe una acción distinta con el mismo número.
    clave = {k: a.get(k) for k in ("type", "player", "amount", "seller", "offer_id", "accept",
                                   "formation", "players", "captain", "to_user", "title", "content")}
    return hashlib.sha1(json.dumps(clave, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:8]


def _num_es(n: float, decimales: int = 0) -> str:
    """1234567.8 -> '1.234.568' ; con decimales usa coma: 8.5 -> '8,5'."""
    txt = f"{abs(n):,.{decimales}f}"
    return txt.replace(",", "X").replace(".", ",").replace("X", ".")


def diferencia_mercado(importe, valor, *, compro: bool) -> str | None:
    """«🟢 −120.000 € (−8,5 %) vs mercado 1.410.000 €».

    Verde = bueno para mí: pagar MENOS que el valor de mercado (pujas) o cobrar MÁS
    (ofertas que recibo). Rojo = lo contrario. Blanco = igual. Sin valor: None.
    """
    if not isinstance(importe, (int, float)) or not isinstance(valor, (int, float)) or valor <= 0:
        return None
    dif = importe - valor
    if dif == 0:
        return f"⚪ igual que el mercado ({eur(valor)})"
    bueno = dif < 0 if compro else dif > 0
    signo = "+" if dif > 0 else "−"
    pct = dif * 100 / valor
    return (f"{'🟢' if bueno else '🔴'} {signo}{_num_es(dif)} € ({signo}{_num_es(pct, 1)} %) "
            f"vs mercado {eur(valor)}")


def _valor_mercado(players: dict, pids) -> int | None:
    total = 0
    for pid in pids:
        precio = (players.get(str(pid)) or {}).get("price")
        if not isinstance(precio, int):
            return None
        total += precio
    return total or None


def _leer_ofertas(team: dict) -> dict:
    """offer_id -> {amount, players} de las ofertas que me hacen (no mis pujas)."""
    data = (team or {}).get("data") or {}
    yo, out = data.get("id"), {}
    for o in data.get("offers") or []:
        if o.get("id") is None or (o.get("from") or {}).get("id") == yo \
                or (o.get("to") or {}).get("id") != yo:
            continue
        out[int(o["id"])] = {"amount": o.get("amount"),
                             "players": [int(x) for x in (o.get("requestedPlayers") or [])]}
    return out


def _indice_reciente(horas: int) -> bool:
    """¿El índice de precios se actualizó de verdad hace ≤ `horas`? Si la API falló,
    load_players_index devuelve la caché vieja sin decirlo."""
    import datetime as _dt
    try:
        ts = json.loads((STATE / "players-index.json").read_text(encoding="utf-8"))["_ts"]
        edad = _dt.datetime.now() - _dt.datetime.fromisoformat(ts)
        return edad.total_seconds() <= horas * 3600
    except Exception:  # noqa: BLE001
        return False


def _ofertas_recibidas(cfg: dict) -> dict:
    """Las del snapshot de hoy (el que usó el plan). Solo lectura."""
    try:
        nombre = cfg["snapshot"]["commands"].get("team", "team.json")
        return _leer_ofertas(json.loads((snapshot_dir() / nombre).read_text(encoding="utf-8")))
    except Exception:  # noqa: BLE001
        return {}


def _ofertas_en_vivo(cfg: dict) -> dict:
    """Para ofertas que llegaron después del snapshot. Solo lectura."""
    try:
        proc = run_client(cfg, ["team"], timeout=30)
        return _leer_ofertas(json.loads(proc.stdout)) if proc.returncode == 0 else {}
    except Exception:  # noqa: BLE001
        return {}


def _describir(a: dict, players: dict, managers: dict) -> tuple[str, str]:
    """(línea corta para el mensaje, detalle para "Más info")."""
    corta = [f"*{a['n']}.* {TYPE_LABEL.get(a['type'], a['type'])}"]
    detalle = []
    pid = a.get("player")
    oferta = a.get("_oferta") or {}
    es_oferta = a["type"] == "respond_offer"
    precios_ok = bool(a.get("_precios_frescos", True))
    if es_oferta and oferta.get("players"):
        # Siempre lo de la oferta REAL (por offer_id), que es lo que se ejecuta.
        corta.append(escape_md(", ".join(player_label(players, x) for x in oferta["players"])))
    elif pid is not None:
        corta.append(escape_md(player_label(players, pid)))
    elif a["type"] == "lineup":
        # Auditoría 2026-12-13: lo que se aprueba es esto, no el motivo que redacta el modelo.
        corta.append(escape_md(str(a.get("formation") or "¿formación?")))
        cap = a.get("captain")
        corta.append(f"capitán: {escape_md(player_label(players, cap))}" if cap else "sin capitán")
        once = a.get("players") or []
        detalle.append(f"Once ({len(once)}): " + escape_md(", ".join(player_label(players, x) for x in once)))
    elif a.get("reason"):
        # Sin jugador (p. ej. retirar una puja: solo trae la oferta), el principio
        # del motivo es lo único que dice de qué va.
        frase = re.split(r"(?<=[.;:])\s", a["reason"], maxsplit=1)[0]
        corta.append(escape_md(frase if len(frase) <= 90 else frase[:87] + "…"))
    if es_oferta and oferta.get("amount"):
        corta.append(f"*{eur(oferta['amount'])}*")
    elif a.get("amount"):
        corta.append(f"*{eur(a['amount'])}*")
    sin_precio = "⚠️ sin precio de mercado actualizado"
    if a["type"] == "bid" and pid is not None:
        dif = diferencia_mercado(a.get("amount"), _valor_mercado(players, [pid]), compro=True)
        if dif:
            corta.append(dif if precios_ok else sin_precio)
    if es_oferta and a.get("offer_id"):
        corta.append("✅ aceptar" if a.get("accept") else "❌ rechazar")
        if not oferta:
            corta.append("⚠️ no encuentro esta oferta en Biwenger")
        else:
            otro_jugador = pid is not None and int(pid) not in (oferta.get("players") or [])
            otro_importe = bool(a.get("amount")) and a.get("amount") != oferta.get("amount")
            if otro_jugador or otro_importe:
                corta.append("⚠️ el plan no coincide con la oferta real: revisa antes de aprobar")
            else:
                dif = diferencia_mercado(oferta.get("amount"),
                                         _valor_mercado(players, oferta.get("players") or []),
                                         compro=False)
                if dif:
                    corta.append(dif if precios_ok else sin_precio)

    if a["type"] == "bid":
        seller = a.get("seller")
        if seller:
            nombre = managers.get(str(seller)) or f"manager #{seller}"
            corta.append(f"🔒 de {escape_md(nombre)}")
            detalle.append("Sin hora fija: se resuelve cuando él acepte o rechace tu puja.")
        else:
            corta.append("🆓 cierra 07:00")
            detalle.append("Jugador libre (sin dueño): se resuelve en el cierre de las *07:00*.")

    if a["type"] == "chat_post":
        dest = a.get("to_user")
        if dest is not None:
            nombre = managers.get(str(dest)) or f"manager #{dest}"
            corta.append(f"🔒 a {escape_md(nombre)}")
            detalle.append("Privado: no se puede borrar de su lado.")
        else:
            corta.append("👥 chat de la liga")
        detalle.append(escape_md(a.get("content") or ""))

    if a["type"] == "board_post":
        # El texto entero, tal cual se publicará: lo que se aprueba es esto.
        if a.get("title"):
            detalle.append(f"Título: *{escape_md(a['title'])}*")
        detalle.append(escape_md(a.get("content") or ""))

    if a.get("offer_id") and a["type"] != "bid":
        detalle.append(f"Oferta `#{a['offer_id']}`")
    if a.get("reason"):
        detalle.append(f"_Por qué:_ {escape_md(a['reason'])}")
    return " · ".join(corta), "\n".join(d for d in detalle if d)


def _botones_accion(a: dict, abierto: bool) -> list:
    n, h = a["n"], _huella(a)
    info = ("🔼 Menos", f"menos:{n}:{h}") if abierto else ("ℹ️ Más info", f"info:{n}:{h}")
    return [[("✅ Sí", f"si:{n}:{h}"), ("❌ No", f"no:{n}:{h}")], [info]]


def _contexto_plan(cfg: dict):
    p = _json(STATE / "pending.json", {}) or {}
    acciones = p.get("acciones") or []
    # Con pujas u ofertas, el valor de mercado tiene que ser el de hoy: índice de ≤6 h.
    con_precio = any(a["type"] in ("bid", "respond_offer") for a in acciones)
    players = load_players_index(cfg, max_age_hours=6 if con_precio else 24) if acciones else {}
    managers = load_managers_index(cfg) if any(a["type"] in ("bid", "chat_post") for a in acciones) else {}
    frescos = _indice_reciente(6) if con_precio else True
    for a in acciones:
        # Solo para mostrarlo: no entra en _huella ni se guarda en pending.json.
        a["_precios_frescos"] = frescos
    respuestas = [a for a in acciones if a["type"] == "respond_offer" and a.get("offer_id")]
    if respuestas:
        ofertas = _ofertas_recibidas(cfg)
        if any(int(a["offer_id"]) not in ofertas for a in respuestas):
            ofertas = {**_ofertas_en_vivo(cfg), **ofertas}
        for a in respuestas:
            # Solo para mostrarla: no entra en _huella ni se guarda en pending.json.
            a["_oferta"] = ofertas.get(int(a["offer_id"]))
    return p, acciones, players, managers


def mensajes_plan(cfg: dict) -> list[dict]:
    """Una cabecera y un mensaje corto por propuesta, con ✅ Sí / ❌ No / ℹ️ Más info."""
    p, acciones, players, managers = _contexto_plan(cfg)
    if not acciones:
        return [{"texto": "No hay propuestas pendientes ahora mismo."}]
    out = [{"texto": f"📋 *{len(acciones)} propuesta(s) pendiente(s)* — {p.get('day', '')}"}]
    for a in acciones:
        corta, _ = _describir(a, players, managers)
        out.append({"texto": corta, "botones": _botones_accion(a, abierto=False)})
    return out


def pedir_confirmacion(cfg: dict, n: int) -> str | list[dict]:
    """`ok N` escrito: enseña la acción N tal como está AHORA y pide confirmarla con un botón
    atado a su huella. Auditoría 2026-12-13: si la lista cambiaba entre ver el plan y escribir
    `ok 1`, se ejecutaba la nueva acción 1 sin verla."""
    _p, acciones, players, managers = _contexto_plan(cfg)
    a = next((x for x in acciones if x["n"] == n), None)
    if not a:
        return f"No hay ninguna acción {n}. Manda `plan` para ver las pendientes."
    corta, detalle = _describir(a, players, managers)
    completo = corta + ("\n\n" + detalle if detalle else "")
    h = _huella(a)
    return [{"texto": f"{completo}\n\n⚠️ *¿Ejecutar de verdad?* Es dinero real.",
             "botones": [[("✅ Confirmar", f"conf:{n}:{h}"), ("↩️ Cancelar", f"cancelar:{n}:{h}")]]}]


def cmd_plan(cfg: dict) -> str:
    """Versión en texto (sin botones), con el detalle completo."""
    p, acciones, players, managers = _contexto_plan(cfg)
    if not acciones:
        return "No hay propuestas pendientes ahora mismo."
    bloques = [f"*Propuestas pendientes* — {p.get('day','')}"]
    for a in acciones:
        corta, detalle = _describir(a, players, managers)
        bloques.append(corta + ("\n" + detalle if detalle else ""))
    bloques.append("Responde `ok N` para ejecutarla de verdad (te la enseño y confirmas con un botón), "
                   "o `ko N` (o `no N`) para descartarla.")
    return "\n\n".join(bloques)


def cmd_decidir(cfg: dict, n: int, aprobar: bool, huella: str | None = None,
                automatico: bool = False) -> str:
    # Todo el ciclo leer-modificar-escribir de pending.json bajo el mismo lock que
    # usa la fase 2 automatica (auto_confirm_pending.py) -- sin esto, un `ok N`
    # manual justo cuando corre la aprobacion automatica podia pisarse con ella
    # (condicion de carrera real, ver common.pending_lock).
    with pending_lock():
        p = _json(STATE / "pending.json", {}) or {}
        acciones = p.get("acciones") or []
        elegida = next((a for a in acciones if a["n"] == n), None)
        if not elegida:
            return f"No hay ninguna acción {n}. Manda `plan` para ver las pendientes."
        # La lista pudo cambiar (plan nuevo) entre que se eligió la acción y ahora:
        # se ejecuta solo si sigue siendo la misma, y lo automático nunca aprueba
        # lo que exige un `ok N` humano.
        if huella is not None and _huella(elegida) != huella:
            return f"La acción {n} ha cambiado desde que la viste. Manda `plan` para ver las pendientes."
        if automatico and elegida.get("status") == "needs_confirm":
            return f"La acción {n} necesita tu `ok {n}`: no se aprueba sola."

        nombre = elegida["type"]
        if elegida.get("player") is not None:
            nombre = f"{TYPE_LABEL.get(elegida['type'], elegida['type'])} · " \
                     f"{player_label(load_players_index(cfg), elegida['player'])}"

        restantes = [a for a in acciones if a["n"] != n]
        if not aprobar:
            (STATE / "pending.json").write_text(
                json.dumps({**p, "acciones": restantes}, ensure_ascii=False, indent=2), encoding="utf-8")
            return f"❌ Descartada: {nombre}"

        accion = {k: v for k, v in elegida.items() if k not in ("n", "status", "cmd", "stdout", "stderr")}
        tmp = STATE / "plan-aprobado.json"
        tmp.write_text(json.dumps({"day": p.get("day"), "summary": f"aprobado por Telegram: acción {n}",
                                   "actions": [accion]}, ensure_ascii=False), encoding="utf-8")

        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "apply_plan.py"),
             "--plan", str(tmp), "--execute", "--approved"],
            capture_output=True, text=True, cwd=str(ROOT), timeout=180)
        try:
            res = json.loads(proc.stdout.strip().splitlines()[-1])
        except Exception:  # noqa: BLE001
            return f"Fallo al ejecutar la acción {n}:\n```\n{(proc.stderr or proc.stdout)[-600:]}\n```"

        if res.get("executed"):
            (STATE / "pending.json").write_text(
                json.dumps({**p, "acciones": restantes}, ensure_ascii=False, indent=2), encoding="utf-8")
            return f"✅ Ejecutada de verdad: {nombre}"
        if res.get("rejected"):
            return f"❌ Rechazada por los guardrails: {escape_md(res['rejected'][0]['why'])}"
        if res.get("failed"):
            f = res["failed"][0]
            return f"❌ Falló al llamar a Biwenger: `{(f.get('stderr') or f.get('stdout') or '')[:300]}`"
        return f"No se ejecutó nada (¿sigues en pausa? manda `sigue`). Detalle: `{json.dumps(res)[:300]}`"


# --------------------------------------------------------------------------- capa conversacional
def _motor() -> str:
    """"claude" o "codex" (agent.motor de config.json)."""
    import motor  # noqa: PLC0415
    return motor.motor()


def _sesion_vigente() -> str | None:
    """session_id de la conversación en curso, si no ha caducado."""
    import datetime as _dt
    d = _json(SESSION_FILE)
    if not d or not d.get("session_id"):
        return None
    if d.get("motor", "claude") != _motor():
        return None
    try:
        ultimo = _dt.datetime.fromisoformat(d["ts"])
    except Exception:  # noqa: BLE001
        return None
    if (_dt.datetime.now() - ultimo).total_seconds() > SESSION_TTL_H * 3600:
        return None
    return d["session_id"]


def _guardar_sesion(session_id: str | None) -> None:
    import datetime as _dt
    if not session_id:
        return
    STATE.mkdir(parents=True, exist_ok=True)
    SESSION_FILE.write_text(
        json.dumps({"session_id": session_id, "ts": _dt.datetime.now().isoformat(timespec="seconds"),
                    "motor": _motor()}),
        encoding="utf-8")


def olvidar_sesion() -> None:
    try:
        if SESSION_FILE.exists():
            SESSION_FILE.unlink()
    except OSError:
        SESSION_FILE.write_text("{}", encoding="utf-8")


PROMPT_CHAT = """Estás respondiendo por Telegram al usuario sobre su liga de Biwenger.
Usa la skill `ojeador`. El snapshot de hoy está en `data/` y tu exposición económica
la da `./scripts/exposure.py` (SOLO tu propia cuenta). Para datos frescos: `./scripts/bw
<subcomando>` (solo lectura). Para saldo/`puja_maxima` de los 9 managers de la liga (p.ej. si
pregunta "balance de los managers"), usa `skill/scripts/.venv/bin/python scripts/verify_state.py`
-- OJO, tiene que ser exactamente con el Python del venv, ni `./scripts/verify_state.py` ni
`python3 scripts/verify_state.py` funcionan (ese script hace `import requests` directo y el
Python del sistema no lo tiene instalado). Es el único que calcula la caja real de los rivales
con el método del ledger, no lo estimes a mano. Para preguntas sobre mercado/rentabilidad
("quién puede salir rentable", "quién sube") usa `./scripts/mercado.py` (señal de precio ya
calculada, L10) en vez de cruzar precios a mano.
Para saber si un jugador está EN VENTA ahora mismo usa `./scripts/mercado.py` o `./scripts/bw
pujas <jugador>`: van en vivo y traen nombres. NO lo decidas con `data/<hoy>/market.json` (es
de la última pasada, puede tener horas, y solo trae ids) ni con `bw market` a ojo (solo ids).
Si no reconoces el nombre que escribe (erratas, "tsias…", nombres a medias), búscalo entre los
que están en venta antes de decir que no está.

Su mensaje:
{mensaje}

Responde en español en DOS partes:
1. Lo primero, la respuesta CORTA: 1-3 líneas con la conclusión o la recomendación y su cifra
   clave. Es lo único que verá de entrada.
2. Después, en una línea sola, exactamente `---MÁS---`, y debajo el detalle: los datos y el
   razonamiento de por qué (máximo unas 15 líneas). Se le muestra solo si pulsa "Más info".
Si la pregunta no necesita explicación, omite la marca y el detalle. Sin markdown complejo:
como mucho *negrita* y `código`.

Recuerda dos reglas de esta liga que es fácil equivocar:
- Una puja por un jugador **de otro manager** NO cierra a las 07:00: se resuelve cuando ese
  manager acepte o rechace. Solo las pujas por jugadores **sin dueño** cierran a las 07:00.
- No se puede EMPEZAR una jornada con saldo negativo (0 puntos). Mejor un jugador menos (-4).

NO ejecutes ninguna acción sobre la cuenta. Si tu respuesta implica actuar (pujar, vender,
retirar puja, responder oferta, alineación, mensaje en el tablón o en el chat), escribe esas acciones en `state/plan-latest.json`
con el formato de `prompts/daily.md` y dilo al final en una línea: "He preparado N acciones".
Él las aprobará luego. Si no hay que actuar, no toques ese fichero."""


PROMPT_SEGUIMIENTO = """{mensaje}

(Sigue las mismas reglas: respuesta corta de 1-3 líneas, luego `---MÁS---` y el detalle del
porqué; no ejecutes acciones; si hay que actuar escribe el plan en `state/plan-latest.json`
y dilo.)"""


def _chat_codex(cfg: dict, mensaje: str) -> list:
    """Chat con ChatGPT (Codex). Codex no escribe nada: devuelve la respuesta y las acciones, y
    aquí se guardan como plan pendiente, igual que si las hubiera escrito Claude."""
    import motor  # noqa: PLC0415
    sesion = _sesion_vigente()
    prompt = (PROMPT_SEGUIMIENTO if sesion else PROMPT_CHAT).format(mensaje=mensaje)
    r = motor.chat(cfg, prompt, sesion)
    if "error" in r:
        if r["error"].startswith(("🔑", "⚠️")):
            return r["error"]
        return f"ChatGPT no ha podido responder: {r['error']}. Los comandos sin modelo siguen funcionando."
    _guardar_sesion(r.get("hilo") or sesion)
    mensajes = [mensaje_con_detalle(r["texto"])]
    if r["acciones"]:
        motor.guardar_plan(motor.plan_desde_respuesta({"actions": r["acciones"], "summary": r["resumen"]}))
        subprocess.run([sys.executable, str(ROOT / "scripts" / "apply_plan.py"), "--dry-run"],
                       capture_output=True, text=True, cwd=str(ROOT), timeout=180)
        mensajes += mensajes_plan(cfg)
    return mensajes


def cmd_chat(cfg: dict, mensaje: str) -> str:
    if _motor() == "codex":
        return _chat_codex(cfg, mensaje)
    claude = resolver_claude(cfg)

    plan_antes = (STATE / "plan-latest.json").read_text(encoding="utf-8") \
        if (STATE / "plan-latest.json").exists() else ""

    # `Edit` ademas de `Write`: `state/plan-latest.json` casi siempre EXISTE ya, y
    # sobre un fichero existente el modelo tira de Edit. Sin el, se quedaba sin poder
    # guardar el plan y lo reportaba como "permiso de escritura denegado" (2026-09-19).
    # `bw squad` y `review.py` evitan que tenga que iterar jugador a jugador.
    # `verify_state.py` anadido el 2026-09-26 (mismo bug que en run_daily.sh, aqui se
    # me habia pasado): sin el, una pregunta por Telegram como "balance de los
    # managers" no tiene forma de calcular la puja_maxima real de los rivales --
    # exposure.py y review.py solo ven tu propia cuenta.
    # CORREGIDO el mismo dia: el primer intento (`./scripts/verify_state.py` /
    # `python3 scripts/verify_state.py`) no funciona nunca -- ese script hace
    # `import requests` de forma directa (a diferencia del resto, que delegan en
    # biwenger_client.py por subproceso) y el `python3` del sistema no tiene
    # `requests` instalado (probado en real: ModuleNotFoundError). Hace falta el
    # Python del venv del proyecto, la misma invocacion que manda SKILL.md como
    # "paso previo obligatorio" -- confirmado en real que el modelo SI la usa
    # cuando carga la skill, asi que hay que permitir exactamente esa.
    # `mercado.py` anadido el mismo dia: preguntas tipo "quien puede salir rentable"
    # mapean directo a la senal de precio de L10, que este script ya precalcula --
    # sin permiso tendria que reconstruirla a mano cruzando bw market + all-players.
    #
    # REVERTIDO el 2026-09-28: el acotado a "ROOT/**" del 2026-09-27 usaba una
    # sintaxis que Claude Code NO soporta para Read/Write/Edit/Glob/Grep -- solo
    # Bash admite patrones "(prefijo:*)" via --allowed-tools. Probado en real con
    # una llamada minima a `claude -p`: "Write(/ruta/**)" deniega SIEMPRE sin
    # avisar de que el patron es invalido. Es la causa real de que el bot no
    # pudiera guardar el `.env` de un usuario el 2026-09-27 (el mensaje de "permiso
    # denegado" que vio en el chat) y de que el pase diario tampoco pudiera
    # escribir su plan dos dias seguidos (mismo bug, en run_daily.sh). Vuelven
    # sin acotar. Para el acotado de rutas de verdad hace falta otro mecanismo
    # (permisos en .claude/settings.json, pendiente de investigar) -- no volver a
    # poner un patron "Tool(ruta)" sin probarlo antes con una llamada real.
    venv_py = ROOT / "skill" / "scripts" / ".venv" / "bin" / "python"
    verify_script = ROOT / "scripts" / "verify_state.py"
    # 2026-11-16 (auditoría de seguridad): el modelo solo puede escribir el plan. La sintaxis
    # buena es Edit(./ruta), relativa al cwd (ROOT); cubre también Write y crear el archivo.
    # Probado con una llamada real a `claude -p`: escribe en state/, se le deniega scripts/ y
    # fuera de ROOT. Así un texto malicioso (chat de la liga, nombres) no puede cambiar el
    # código, config.json ni la aceptación del aviso legal.
    allowed = ("Read,Glob,Grep,Edit(./state/plan-latest.json),"
               "Bash(date:*),Bash(TZ=Europe/Madrid date:*),"
               "Bash(TZ='Europe/Madrid' date:*),Bash(./scripts/bw:*),Bash(scripts/bw:*),"
               "Bash(./scripts/exposure.py:*),Bash(python3 scripts/exposure.py:*),"
               "Bash(./scripts/review.py:*),"
               f"Bash({venv_py} {verify_script}:*),"
               "Bash(skill/scripts/.venv/bin/python scripts/verify_state.py:*),"
               "Bash(./skill/scripts/.venv/bin/python ./scripts/verify_state.py:*),"
               "Bash(./scripts/mercado.py:*),Bash(python3 scripts/mercado.py:*)")

    def construir(sesion: str | None) -> list[str]:
        texto_prompt = (PROMPT_SEGUIMIENTO if sesion else PROMPT_CHAT).format(mensaje=mensaje)
        c = [claude, "-p", texto_prompt, "--output-format", "json",
             "--allowed-tools", allowed, "--disallowed-tools", herramientas_prohibidas(),
             "--add-dir", str(ROOT)]
        if sesion:
            c += ["--resume", sesion]
        if cfg["agent"].get("claude_model"):
            c += ["--model", cfg["agent"]["claude_model"]]
        return c

    sesion = _sesion_vigente()
    try:
        proc = subprocess.run(construir(sesion), capture_output=True, text=True,
                              cwd=str(ROOT), timeout=600, env=entorno_claude())
    except FileNotFoundError:
        return ("No encuentro el binario de `claude` desde el agente de launchd.\n"
                "Pon la ruta que te dé `which claude` en `agent.claude_bin` de `config.json`.")
    if proc.returncode != 0 and fallo_de_sesion(proc.stdout + proc.stderr):
        # Sin sesión de Claude no sirve reintentar, y se perdería el hilo de la conversación.
        log("Claude sin sesión (token o login caducado)", level="ERROR")
        return AVISO_SESION
    if proc.returncode != 0:
        # Límite de uso de la suscripción: reintentar ahora no sirve y tampoco hay que perder el hilo.
        try:
            lim = limite_de_uso(json.loads(proc.stdout))
        except (json.JSONDecodeError, TypeError):
            lim = None
        if lim:
            log(f"Claude sin cupo: {' '.join(censurar(lim['texto']).split())[:120]}", level="WARN")
            hasta = lim["reinicio"].strftime(" hasta las %H:%M") if lim["reinicio"] else ""
            return (f"⏳ Claude se ha quedado sin cupo de la suscripción{hasta}. Los comandos sin "
                    "modelo siguen funcionando; vuelve a preguntarme después.")
    if sesion and proc.returncode != 0:
        # La sesión pudo expirar o perderse: reintento una vez desde cero.
        log("--resume falló, empiezo conversación nueva", level="WARN")
        olvidar_sesion()
        proc = subprocess.run(construir(None), capture_output=True, text=True,
                              cwd=str(ROOT), timeout=600, env=entorno_claude())

    try:
        salida = json.loads(proc.stdout)
        texto = salida.get("result") or "(sin respuesta)"
        _guardar_sesion(salida.get("session_id"))
    except Exception:  # noqa: BLE001
        log(f"salida rara del modelo: {censurar((proc.stderr or proc.stdout)[-500:])}", level="WARN")
        return "El modelo no respondió bien (el detalle está en el registro del bot). Prueba otra vez."

    # ¿Ha propuesto acciones? Validarlas y dejarlas pendientes de aprobación.
    plan_despues = (STATE / "plan-latest.json").read_text(encoding="utf-8") \
        if (STATE / "plan-latest.json").exists() else ""
    mensajes = [mensaje_con_detalle(texto)]
    if plan_despues and plan_despues != plan_antes:
        subprocess.run([sys.executable, str(ROOT / "scripts" / "apply_plan.py"), "--dry-run"],
                       capture_output=True, text=True, cwd=str(ROOT), timeout=180)
        mensajes += mensajes_plan(cfg)
    return mensajes


MARCA_DETALLE = "---MÁS---"
DETALLES_FILE = STATE / "telegram-detalles.json"
MAX_DETALLES = 60


def mensaje_con_detalle(texto: str) -> dict:
    """Parte la respuesta del modelo en lo corto y el detalle ("Más info")."""
    corto, _, detalle = texto.partition(MARCA_DETALLE)
    corto, detalle = corto.strip(), detalle.strip()
    if not detalle:
        return {"texto": corto or texto}
    import time
    clave = format(int(time.time() * 1000) % 36 ** 8, "x")
    guardados = _json(DETALLES_FILE, {}) or {}
    guardados[clave] = {"corto": corto, "detalle": detalle}
    guardados = dict(list(guardados.items())[-MAX_DETALLES:])
    STATE.mkdir(parents=True, exist_ok=True)
    DETALLES_FILE.write_text(json.dumps(guardados, ensure_ascii=False), encoding="utf-8")
    return {"texto": corto, "botones": [[("ℹ️ Más info", f"det:{clave}")]]}


def cmd_nota(texto: str) -> str:
    """`nota <texto>`: registra una decision del usuario para que el agente la respete.

    Existe porque el agente ve QUE cambia el estado pero nunca POR QUE. Si retiras a
    un jugador del mercado a proposito, sin esto el agente puede volver a listarlo al
    dia siguiente (L2 le manda tener el cupo lleno). Una nota lo evita.
    """
    import prefs  # noqa: PLC0415
    try:
        n = prefs.anadir(texto)
    except ValueError:
        return "Escribe qué anotar: `nota Raphinha no se vende bajo ningún concepto`"
    return (f"✅ anotado como #{n}. El agente lo respetará en cada pasada.\n"
            f"Míralas con `notas`, quítala con `borra {n}`.")


def cmd_notas() -> str:
    import prefs  # noqa: PLC0415
    e = prefs.listar()
    if not e:
        return ("No hay preferencias. Añade una con "
                "`nota <texto>`, por ejemplo:\n`nota Boyé está listado a propósito`")
    import re as _re  # noqa: PLC0415
    lineas = [f"{i}. {_re.sub(r'^- ', '', l)}" for i, l in enumerate(e, 1)]
    return "*Tus preferencias*\n" + "\n".join(lineas) + "\n\n_Quita una con_ `borra N`"


def cmd_borra(n: str) -> str:
    import prefs  # noqa: PLC0415
    try:
        fuera = prefs.borrar(int(n))
    except (ValueError, IndexError) as exc:
        return f"No pude borrarla: {exc}. Mira `notas` para ver los números."
    return f"🗑️ borrada: {fuera.lstrip('- ')}"


# --------------------------------------------------------------------------- despacho
_CONECTORES_ORDEN = ("por", "a", "al", "el", "la", "los", "las", "de", "del", "para",
                     "con", "contra", "sobre", "que", "si", "también", "tambien")


def comando_jugador(texto: str) -> tuple[str, str] | None:
    """("ficha"|"puja", jugador) si el mensaje es el comando rápido a secas
    (`puja valverde`, `ficha raúl garcía`); None si es una frase para el agente.

    Caso real 2026-11-01: "Puja por Tsitaishvili…" y "Puja por Valverde" eran
    ÓRDENES de pujar, pero empezaban por "puja " y caían en la calculadora de
    `pujas.py`, que buscaba al jugador "por Valverde", no lo encontraba y
    contestaba como si no estuviera en el mercado. Una frase (conector detrás del
    comando, pregunta o más de 3 palabras) va ahora al agente, que prepara la puja."""
    t = (texto or "").strip()
    bajo = t.lower()
    for cmd in ("ficha", "puja"):
        for pref in (f"{cmd} ", f"/{cmd} "):
            if bajo.startswith(pref):
                resto = t[len(pref):].strip()
                palabras = resto.lower().split()
                if (not palabras or palabras[0] in _CONECTORES_ORDEN or "?" in resto
                        or len(palabras) > 3
                        or (any(c.isdigit() for c in resto) and not resto.isdigit())):
                    return None
                return cmd, resto
    return None


def es_conversacional(texto: str) -> bool:
    """True si el mensaje va a invocar al modelo (y por tanto tardará)."""
    t = (texto or "").strip().lower()
    if t in ("ayuda", "help", "/start", "/help", "estado", "/estado", "status", "plan",
             "/plan", "pendientes", "pausa", "/pausa", "stop", "sigue", "/sigue",
             "reanuda", "nuevo", "/nuevo", "reset", "olvida", "rendimiento", "/rendimiento",
             "bono", "/bono", "notas", "/notas", "preferencias"):
        return False
    if t.startswith(("nota ", "/nota ", "borra ", "/borra ")) or comando_jugador(t):
        return False
    partes = t.split()
    if len(partes) == 2 and partes[0] in ("ok", "si", "sí", "no", "ko") and partes[1].isdigit():
        return False
    return True


AVISO_CREDENCIALES = (
    "🔒 Por seguridad, tus credenciales de Biwenger *no se guardan por Telegram*: los mensajes "
    "se quedan en los servidores de Telegram. Guárdalas en tu Mac con `/ojeador:configurar` "
    "(se escriben en el Llavero sin que nadie las vea).\n\n"
    "Si me has mandado tu email o tu contraseña, *borra ese mensaje* del chat y, por si acaso, "
    "cambia la contraseña en Biwenger.")


def cmd_login(cfg: dict, resto: str) -> str:
    """`/login` ya no guarda nada (auditoría 2026-11-16): solo explica cómo hacerlo en el Mac."""
    return AVISO_CREDENCIALES


_PATRON_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# Ampliado 2026-09-27 tras probar variantes reales: "contraseña/password" no
# bastaba, alguien puede decir "usuario y clave" sin usar ninguna de esas dos
# palabras ni escribir un email con @.
_PISTA_CREDENCIAL = re.compile(
    r"contrase[ñn]a|password|\busuario\b|\buser\b|\bclave\b|credencial", re.IGNORECASE)
# Falso positivo real 2026-10-22: "Prepara un privado a Rival E (user 66666666)..."
# se cortaba por la palabra "user". Quien pasa credenciales sueltas escribe un mensaje
# CORTO ("mi usuario es X y la clave Y"); "user/usuario" seguido de un número es un id.
_PISTA_MAX_PALABRAS = 12
_ID_NUMERICO = re.compile(r"\b(user|usuario)\s*(id)?\s*[:#]?\s*\d+", re.IGNORECASE)


def _parece_credencial(t: str) -> bool:
    if _PATRON_EMAIL.search(t):
        return True
    limpio = _ID_NUMERICO.sub("", t)
    return bool(_PISTA_CREDENCIAL.search(limpio)) and len(t.split()) <= _PISTA_MAX_PALABRAS


def despachar(cfg: dict, texto: str) -> str | list[dict]:
    """Texto suelto o lista de mensajes {"texto", "botones"?}."""
    t = (texto or "").strip()
    bajo = t.lower()

    if bajo in ("/login", "login") or bajo.startswith("/login ") or bajo.startswith("login "):
        return cmd_login(cfg, texto.split(" ", 1)[1] if " " in texto else "")
    # Caso real 2026-09-27: alguien mandó su email y su contraseña como texto
    # suelto, en dos mensajes, en vez de `/login email contraseña` en uno. Cayó
    # en la capa conversacional (lenta, sin permiso para escribir el .env) y se
    # quedó bloqueado, con la contraseña ya expuesta en el chat para nada. Antes
    # de llegar ahí, si el mensaje huele a un intento de compartir credenciales
    # fuera de formato, se corta aquí -- gratis, al instante, sin pasar por el
    # modelo -- y se le recuerda el formato correcto.
    if not bajo.startswith("/") and _parece_credencial(t):
        return AVISO_CREDENCIALES
    if bajo in ("ayuda", "help", "/start", "/help"):
        return AYUDA
    if bajo in ("estado", "/estado", "status"):
        return cmd_estado(cfg)
    if bajo in ("plan", "/plan", "pendientes"):
        return mensajes_plan(cfg)
    if bajo in ("rendimiento", "/rendimiento"):
        return cmd_rendimiento(cfg)
    if bajo in ("bono", "/bono"):
        return cmd_bono(cfg)
    if bajo in ("pausa", "/pausa", "stop"):
        PAUSE_FILE.parent.mkdir(parents=True, exist_ok=True)
        PAUSE_FILE.touch()
        return "⏸️ En pausa. No ejecutará nada hasta que mandes `sigue`."
    if bajo in ("notas", "/notas", "preferencias"):
        return cmd_notas()
    if bajo.startswith("nota ") or bajo.startswith("/nota "):
        return cmd_nota(texto.split(" ", 1)[1] if " " in texto else "")
    if bajo.startswith("borra ") or bajo.startswith("/borra "):
        return cmd_borra(bajo.split()[-1])
    rapido = comando_jugador(t)
    if rapido:
        cmd, jugador = rapido
        return cmd_ficha(jugador) if cmd == "ficha" else cmd_puja(jugador)
    if bajo in ("nuevo", "/nuevo", "reset", "olvida"):
        olvidar_sesion()
        return "🧹 Conversación reiniciada. El siguiente mensaje empieza de cero."
    if bajo in ("sigue", "/sigue", "reanuda"):
        if PAUSE_FILE.exists():
            try:
                PAUSE_FILE.unlink()
            except OSError as exc:
                return f"No pude quitar el freno: `{exc}`. Bórralo a mano: `rm {PAUSE_FILE}`"
        return "▶️ Reanudado."

    partes = bajo.split()
    if len(partes) == 2 and partes[0] in ("ok", "si", "sí", "no", "ko") and partes[1].isdigit():
        if partes[0] in ("no", "ko"):
            return cmd_decidir(cfg, int(partes[1]), aprobar=False)
        return pedir_confirmacion(cfg, int(partes[1]))

    return cmd_chat(cfg, t)


# Modo "developer": el histórico vive FUERA de `ROOT` a propósito (2026-09-27,
# pedido del usuario). `Read` de la capa conversacional está acotado a
# `ROOT/**` (ver `cmd_chat`) -- si el histórico viviera dentro, cualquiera con
# acceso al bot (tú o quien uses esta misma instalación, p.ej. un amigo con su
# propia copia) podría pedirle al modelo "enséñame el log" y lo leería, porque
# caería dentro de lo permitido. Fuera de `ROOT`, ni tu propia sesión
# conversacional puede leerlo -- solo acceso directo por terminal a la Mac.
ADMIN_DIR = Path.home() / ".ojeador-admin" / ROOT.name
HISTORIAL = ADMIN_DIR / "chat-history.jsonl"
HISTORIAL_MAX_RESPUESTA = 1500  # trunca respuestas largas para no disparar el tamaño del fichero


def registrar_historico(chat: str, texto: str, respuesta: str, conversacional: bool,
                        error: bool = False) -> None:
    """Deja constancia de cada pregunta y respuesta en `~/.ojeador-admin/<instalacion>/chat-history.jsonl`.

    Pedido por el usuario (2026-09-27), pensando en compartir el bot con otra
    persona: quiere poder revisar despues si tiene dudas de como funciona, o si
    algo fallo, para ir mejorando el sistema con datos reales en vez de a ciegas
    -- pero en modo "developer": solo accesible por terminal directo a la Mac,
    fuera del alcance de lo que cualquier sesion conversacional (la tuya o la de
    quien use otra copia de este proyecto) puede leer. Un fichero por
    instalacion (namespaced por `ROOT.name`), no se mezcla entre bots.
    """
    import datetime as _dt
    entrada = {
        "ts": _dt.datetime.now().isoformat(timespec="seconds"),
        "chat_id": chat,
        "pregunta": texto[:500],
        "tipo": "conversacional" if conversacional else "rapida",
        "respuesta": (respuesta or "")[:HISTORIAL_MAX_RESPUESTA],
        "error": error,
    }
    try:
        HISTORIAL.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with open(os.open(HISTORIAL, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a", encoding="utf-8") as f:
            f.write(json.dumps(entrada, ensure_ascii=False) + "\n")
    except OSError as exc:
        log(f"no pude escribir en chat-history.jsonl: {exc!r}", level="WARN")


def atender_boton(cfg: dict, token: str, chat: str, cq: dict) -> None:
    """Pulsación de un botón. Sí pide confirmación (es dinero real); No descarta;
    Más info / Menos despliegan o recogen el porqué."""
    msg = cq.get("message") or {}
    mid = msg.get("message_id")
    partes = (cq.get("data") or "").split(":")
    accion = partes[0]
    log(f"telegram <- botón {cq.get('data')}")

    if accion in ("det", "det-"):
        d = (_json(DETALLES_FILE, {}) or {}).get(partes[1] if len(partes) > 1 else "")
        if not d:
            responder_boton(token, cq["id"], "Ese detalle ya no está guardado.")
            editar(token, chat, mid, msg.get("text") or "")
            return
        responder_boton(token, cq["id"])
        if accion == "det":
            editar(token, chat, mid, f"{d['corto']}\n\n{d['detalle']}",
                   [[("🔼 Menos", f"det-:{partes[1]}")]])
        else:
            editar(token, chat, mid, d["corto"], [[("ℹ️ Más info", f"det:{partes[1]}")]])
        return

    if len(partes) != 3 or not partes[1].isdigit():
        responder_boton(token, cq["id"])
        return
    n, huella = int(partes[1]), partes[2]
    _p, acciones, players, managers = _contexto_plan(cfg)
    a = next((x for x in acciones if x["n"] == n), None)
    if not a or _huella(a) != huella:
        responder_boton(token, cq["id"], "Ya no está pendiente.")
        editar(token, chat, mid, (msg.get("text") or "") + "\n\n— ya no está pendiente —")
        return
    corta, detalle = _describir(a, players, managers)
    completo = corta + ("\n\n" + detalle if detalle else "")

    if accion == "info":
        responder_boton(token, cq["id"])
        editar(token, chat, mid, completo, _botones_accion(a, abierto=True))
    elif accion in ("menos", "cancelar"):
        responder_boton(token, cq["id"])
        editar(token, chat, mid, corta, _botones_accion(a, abierto=False))
    elif accion == "si":
        responder_boton(token, cq["id"])
        editar(token, chat, mid, f"{completo}\n\n⚠️ *¿Ejecutar de verdad?* Es dinero real.",
               [[("✅ Confirmar", f"conf:{n}:{huella}"), ("↩️ Cancelar", f"cancelar:{n}:{huella}")]])
    elif accion in ("conf", "no"):
        responder_boton(token, cq["id"], "Ejecutando…" if accion == "conf" else "Descartada")
        editar(token, chat, mid, f"{corta}\n\n⏳ …")
        resultado = cmd_decidir(cfg, n, aprobar=accion == "conf", huella=huella)
        editar(token, chat, mid, f"{corta}\n\n{resultado}")
        registrar_historico(chat, f"[botón {accion} {n}]", resultado, False)
    else:
        responder_boton(token, cq["id"])


def _mandar(token: str, chat: str, respuesta) -> None:
    if isinstance(respuesta, list):
        for m in respuesta:
            enviar(token, chat, m["texto"], m.get("botones"))
    else:
        enviar(token, chat, respuesta)


def una_pasada(cfg: dict, token: str, chat: str, espera: int = 0) -> int:
    """Recoge y atiende los mensajes pendientes.

    `espera` > 0 activa el long polling: Telegram retiene la conexión hasta que
    llegue un mensaje, así que la respuesta es inmediata en vez de esperar al
    siguiente sondeo.
    """
    try:
        r = _api(token, "getUpdates", _timeout=espera + 15,
                 offset=leer_offset(), timeout=espera)
    except Exception as exc:  # noqa: BLE001
        log(f"getUpdates falló: {exc!r}", level="ERROR")
        return 1
    if not r.get("ok"):
        log(f"getUpdates: {r.get('description')}", level="ERROR")
        return 1

    for upd in r.get("result", []):
        guardar_offset(upd["update_id"] + 1)
        cq = upd.get("callback_query")
        if cq:
            origen = ((cq.get("message") or {}).get("chat") or {}).get("id")
            # En un chat privado el id del chat es el de la persona: así un grupo
            # (donde cualquiera puede pulsar) nunca vale.
            if str(origen) != str(chat) or str((cq.get("from") or {}).get("id")) != str(chat):
                log(f"botón ignorado de chat ajeno: {origen}", level="WARN")
                continue
            try:
                atender_boton(cfg, token, chat, cq)
            except Exception as exc:  # noqa: BLE001
                log(f"error atendiendo botón: {exc!r}", level="ERROR")
                responder_boton(token, cq["id"], "Se rompió algo, mira el log.")
            continue
        msg = upd.get("message") or {}
        if (str((msg.get("chat") or {}).get("id")) != str(chat)
                or (msg.get("chat") or {}).get("type") != "private"
                or str((msg.get("from") or {}).get("id")) != str(chat)):
            log(f"mensaje ignorado de chat ajeno: {(msg.get('chat') or {}).get('id')}", level="WARN")
            continue
        texto = msg.get("text")
        if not texto:
            continue
        # La contraseña de `/login email contraseña` -- o de un intento suelto
        # fuera de formato, mismo caso real que motivó el aviso de arriba -- no
        # debe quedar en NINGUN log en texto plano, ni el de launchd ni el
        # historico "developer" (2026-09-27). Se usa esta version redactada
        # para todo lo que no sea el propio despachar(), que sigue recibiendo
        # el texto real.
        bajo_t = texto.strip().lower()
        es_login = (bajo_t.startswith(("/login ", "login "))
                   or (not bajo_t.startswith("/")
                       and (_PATRON_EMAIL.search(texto) or _PISTA_CREDENCIAL.search(texto))))
        texto_log = "<posible credencial redactada>" if es_login else texto
        log(f"telegram <- {texto_log[:120]}")
        conversacional = es_conversacional(texto)
        if conversacional:
            hilo = "" if _sesion_vigente() is None else " (sigo el hilo)"
            enviar(token, chat, f"⏳ Mirándolo{hilo}… tardo 1-3 min.")
        error = False
        try:
            respuesta = despachar(cfg, texto)
        except Exception as exc:  # noqa: BLE001
            respuesta = f"Se rompió algo procesando eso: `{exc!r}`"
            log(f"error despachando: {exc!r}", level="ERROR")
            error = True
        plano = "\n\n".join(m["texto"] for m in respuesta) if isinstance(respuesta, list) else respuesta
        registrar_historico(chat, texto_log, plano, conversacional, error=error)
        _mandar(token, chat, respuesta)
    return 0


def main() -> int:
    import time

    cfg = load_config()
    token = keychain(cfg["notify"]["keychain_bot_token"])
    chat = keychain(cfg["notify"]["keychain_chat_id"])
    if not token or not chat:
        log("sin credenciales de Telegram en el Keychain", level="ERROR")
        return 1

    if "--daemon" not in sys.argv:
        return una_pasada(cfg, token, chat)

    log("puente en modo demonio (long polling)")
    fallos = 0
    while True:
        rc = una_pasada(cfg, token, chat, espera=LONG_POLL)
        if rc == 0:
            fallos = 0
            continue
        # Backoff ante caídas de red: 5s, 10s, 20s... hasta 5 min.
        fallos = min(fallos + 1, 6)
        time.sleep(min(5 * (2 ** (fallos - 1)), 300))


if __name__ == "__main__":
    sys.exit(main())
