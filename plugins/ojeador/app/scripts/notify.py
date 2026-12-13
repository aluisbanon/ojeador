#!/usr/bin/env python3
"""Manda el resumen del día por Telegram. Lee el token del Keychain."""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.parse
import urllib.request

from common import STATE, escape_md, eur, keychain, load_config, load_players_index, log, player_label
import telegram_bridge  # noqa: E402 -- reutiliza mensajes_plan()/cmd_plan() para no duplicar el render


def render(s: dict, cfg: dict | None = None) -> str | None:
    """None = no hay nada que mandar (a propósito: sin ruido de simulación).

    Solo se manda un mensaje cuando pasa algo real: se ejecutó/falló algo de
    verdad, hay riesgo de negativo, o hay propuestas nuevas esperando tu OK/KO
    (y en ese caso es un aviso corto, no el volcado completo -- el detalle
    completo ya lo da `plan` en el bot cuando lo pides).
    """
    players = load_players_index(cfg) if cfg else {}
    executed = s.get("executed") or []
    failed = s.get("failed") or []
    pendientes = s.get("pendientes") or s.get("simulated") or s.get("needs_confirm") or []
    e = s.get("exposure") or {}
    risk = bool(e.get("risk_negative_at_kickoff"))

    if s.get("paused"):
        return f"⏸️ *Biwenger · {s.get('day','')}* — en pausa, no se ha tocado nada."

    if not executed and not failed and not pendientes and not risk:
        return None  # informe rutinario sin nada accionable: silencio a propósito

    def act(r):
        nombre = player_label(players, r["player"]) if r.get("player") is not None else ""
        return (f"• {r['type']} {escape_md(nombre)} {eur(r.get('_amount', 0))} "
               f"— {escape_md((r.get('reason') or '')[:300])}")

    lines = [f"*Biwenger · {s.get('day','')}*"]
    if s.get("balance") is not None:
        lines.append(f"Saldo: {eur(s['balance'])}")

    if risk:
        lines.append(f"🚨 *RIESGO DE EMPEZAR {e.get('deadline_label') or 'la jornada'} EN NEGATIVO* "
                     f"— quedan {e.get('hours_to_deadline')}h. Pon jugadores en venta.")

    def block(title, rows, fmt):
        if rows:
            lines.append("")
            lines.append(f"*{title}*")
            lines.extend(fmt(r) for r in rows[:10])

    block("✅ Ejecutado de verdad", executed, act)
    block("❌ Falló al ejecutar", failed, act)

    if pendientes:
        lines.append("")
        # Detalle completo en el propio aviso (2026-09-26, a petición del usuario: no
        # debería hacer falta mandar `plan` aparte para verlas) -- reutiliza el mismo
        # render que usa el comando `plan` del bot (ya trae su propia cabecera "N
        # propuestas pendientes"), así no hay dos formatos distintos que mantener
        # sincronizados ni una cabecera duplicada.
        # Las propuestas van después, una por mensaje con botones ✅ Sí / ❌ No /
        # ℹ️ Más info (ver main y telegram_bridge.mensajes_plan); aquí solo el aviso.
        lines.append(f"📋 *{len(pendientes)} propuesta(s) nueva(s)*: te las mando abajo con botones.")
        lines.append("")
        try:
            from should_execute import proximo_disparo_texto
            cuando = proximo_disparo_texto(cfg) if cfg else "en la próxima pasada"
        except Exception:  # noqa: BLE001
            cuando = "en la próxima pasada"
        lines.append(f"⏱️ Si no dices nada, la fase 2 las ejecutará de verdad **{cuando}**. "
                     "Manda `pausa` ahora si quieres frenarlo del todo, o pulsa ❌ No en "
                     "la que quieras descartar.")

    return "\n".join(lines)


MAX_LEN = 3800  # Telegram corta en 4096; dejo margen


def _post(token: str, chat: str, text: str, markdown: bool) -> tuple[bool, str]:
    params = {"chat_id": chat, "text": text, "disable_web_page_preview": "true"}
    if markdown:
        params["parse_mode"] = "Markdown"
    payload = urllib.parse.urlencode(params).encode()
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=payload), timeout=20) as resp:
            body = json.loads(resp.read().decode())
            return bool(body.get("ok")), body.get("description", "")
    except urllib.error.HTTPError as exc:
        # Mismo bug que en telegram_bridge.py (2026-10-02): Telegram manda el 400
        # de Markdown desbalanceado CON cuerpo JSON util, pero urlopen lo lanza
        # como excepcion -- sin esto, send() lo capturaba en su except generico
        # y el reintento en texto plano de mas abajo nunca llegaba a correr.
        try:
            body = json.loads(exc.read().decode())
            return bool(body.get("ok")), body.get("description", f"HTTP {exc.code}")
        except Exception:  # noqa: BLE001
            return False, f"HTTP {exc.code}: {exc.reason}"


def send(text: str, cfg: dict) -> bool:
    n = cfg.get("notify", {})
    if n.get("channel") != "telegram":
        print(text)
        return True
    token = keychain(n["keychain_bot_token"])
    chat = keychain(n["keychain_chat_id"])
    if not token or not chat:
        log("faltan credenciales de Telegram en el Keychain; imprimo por consola", level="WARN")
        print(text)
        return False

    ok_total = True
    for i in range(0, len(text), MAX_LEN):
        trozo = text[i:i + MAX_LEN]
        try:
            ok, desc = _post(token, chat, trozo, markdown=True)
            if not ok:
                # Markdown desbalanceado -> Telegram rechaza el mensaje entero (antes
                # se perdía en silencio). Reintento en texto plano para que llegue igual.
                log(f"Telegram rechazó el Markdown ({desc}), reintento en texto plano", level="WARN")
                ok, desc2 = _post(token, chat, trozo, markdown=False)
                if not ok:
                    log(f"reintento en texto plano también falló: {desc2}", level="ERROR")
        except Exception as exc:  # noqa: BLE001
            log(f"Telegram falló: {exc!r}", level="ERROR")
            ok = False
        if not ok:
            print(trozo)
            ok_total = False
    return ok_total


def buscar_chat(cfg: dict) -> int:
    """Muestra el chat_id de los chats privados que han escrito al bot, sin enseñar el token
    (abrir la URL de getUpdates en el navegador lo deja en el historial)."""
    token = keychain(cfg["notify"]["keychain_bot_token"])
    if not token:
        print("Primero guarda el token del bot en el Llavero (paso 1 de /ojeador:telegram).")
        return 1
    with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getUpdates", timeout=30) as r:
        datos = json.loads(r.read().decode())
    vistos = {}
    for u in datos.get("result", []):
        c = (u.get("message") or {}).get("chat") or {}
        if c.get("type") == "private":
            vistos[c["id"]] = c.get("first_name") or c.get("username") or ""
    if not vistos:
        print("No veo ningún mensaje privado. Escribe cualquier cosa a tu bot y vuelve a probar.")
        return 1
    for cid, nombre in vistos.items():
        print(f"chat_id: {cid}  ({nombre})")
    return 0


def main() -> int:
    cfg = load_config()
    if len(sys.argv) > 1 and sys.argv[1] == "--buscar-chat":
        return buscar_chat(cfg)
    if len(sys.argv) > 2 and sys.argv[1] == "--prueba":
        return 0 if send(" ".join(sys.argv[2:]), cfg) else 1
    path = STATE / "last-run.json"
    if not path.exists():
        log("no hay last-run.json que notificar", level="WARN")
        return 1
    summary = json.loads(path.read_text(encoding="utf-8"))
    texto = render(summary, cfg)
    if texto is None:
        log("notify: nada accionable, no mando nada (mensajes de simulación desactivados)")
        return 0
    ok = send(texto, cfg)
    if summary.get("pendientes") or summary.get("simulated") or summary.get("needs_confirm"):
        ok = enviar_propuestas(cfg) and ok
    return 0 if ok else 1


def enviar_propuestas(cfg: dict) -> bool:
    """Una propuesta por mensaje, con botones. Si no hay Telegram, en texto."""
    n = cfg.get("notify", {})
    token = keychain(n.get("keychain_bot_token", "")) if n.get("channel") == "telegram" else None
    chat = keychain(n.get("keychain_chat_id", "")) if token else None
    if not token or not chat:
        print(telegram_bridge.cmd_plan(cfg))
        return token is None and n.get("channel") != "telegram"
    for m in telegram_bridge.mensajes_plan(cfg)[1:]:   # la cabecera ya va en el resumen
        telegram_bridge.enviar(token, chat, m["texto"], m.get("botones"))
    return True


if __name__ == "__main__":
    sys.exit(main())
