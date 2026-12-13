#!/usr/bin/env python3
"""Fase 2 del pipeline diario: aprueba de verdad lo que sigue pendiente tras la
ventana de revisión, salvo que el usuario haya frenado el sistema.

Por qué existe (pedido del usuario, 2026-09-23): antes, `run_daily.sh` decidía
Y ejecutaba en la misma pasada -- cero margen para revisar antes de que se
tocara dinero real. Ahora el pipeline se parte en dos:

  1. `run_daily.sh --plan-only` (fase 1, "explica el plan"): decide y simula.
     Cada acción se guarda en `state/pending.json` y Telegram avisa de que hay
     propuestas nuevas, con el detalle completo, revisables con `plan` y
     descartables una a una con `ko N`.
  2. Este script (fase 2, "ejecuta el plan"), lanzado por launchd cada 15 min
     (ver `com.ojeador.execute.plist`) pero solo actuando cuando
     `should_execute.toca_ahora()` dice que toca de verdad: aprueba lo que
     siga en `pending.json` -- lo que el usuario no haya descartado a mano con
     `ko N` en el hueco entre medias -- usando el mismo camino de ejecución
     real que `ok N` (`telegram_bridge.cmd_decidir`), así que pasa por los
     mismos guardrails de `apply_plan.py`.

Si `state/PAUSE` está activo (el usuario mandó `pausa` tras ver el plan), no
aprueba nada y lo dice por Telegram -- ese es el frenazo de emergencia que
pedía el usuario.

**No todo lo pendiente se aprueba solo (2026-09-26, corregido tras auditoría):**
un ítem que `apply_plan.py` marcó como `needs_confirm` (puja por encima de
`confirm_above_eur` o un cambio de alineación/capitán, con
`lineup_requires_confirm`) existe PRECISAMENTE para exigir una aprobación
humana explícita -- antes de esta corrección, la fase 2 los trataba igual que
cualquier propuesta normal y los aprobaba solos pasada la ventana, vaciando de
contenido esos dos guardrails. Ahora se dejan tal cual en `pending.json` y se
avisa aparte de que siguen esperando un `ok N` a mano.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import notify  # noqa: E402
import telegram_bridge as tb  # noqa: E402
from common import aviso_aceptado, STATE, load_config, log, paused, pending_lock  # noqa: E402
from should_execute import limpiar_marca_hoy, toca_ahora  # noqa: E402


# Auditoría 2026-12-13: lo automático no aprueba propuestas viejas. Si la pasada diaria falla,
# la cola de ayer seguiría en disco y se ejecutaría otro día con decisiones de otro momento.
# 24 h cubre el caso más largo legítimo (plan de las 17:00 para una jornada de mediodía).
CADUCIDAD_S = 24 * 3600


def cola_vigente(p: dict, ahora: float | None = None) -> bool:
    """True si la cola la generó apply_plan hace menos de CADUCIDAD_S. Sin hora, no vale."""
    generado = p.get("generado")
    if not isinstance(generado, (int, float)):
        return False
    return 0 <= (ahora if ahora is not None else time.time()) - generado <= CADUCIDAD_S


def main() -> int:
    cfg = load_config()

    if not toca_ahora(cfg):
        return 0  # no toca todavia (o ya corrio hoy, o esta en pausa): silencio, sin gastar nada

    path = STATE / "pending.json"

    # Los guardrails de apply_plan.py validan contra el snapshot en disco, que a
    # estas alturas puede tener bastante rato (la ventana de revision entre fase 1
    # y fase 2, ahora variable). Lo refresco antes de aprobar nada. Si el refresco
    # falla, NO sigo con datos viejos -- aprobar dinero real sobre un snapshot que
    # no se sabe de cuando es exactamente el riesgo que este paso existe para
    # evitar (corregido 2026-09-26: antes seguia adelante igual con un simple
    # aviso en el log). Se reintentara solo en la proxima pasada de 15 min.
    try:
        snap = subprocess.run([sys.executable, str(HERE / "snapshot.py")],
                              capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        log("auto_confirm_pending: snapshot.py se colgo (>60s), ABORTO esta pasada "
            "sin tocar nada -- reintento en 15 min", level="ERROR")
        limpiar_marca_hoy()
        return 1
    if snap.returncode != 0:
        log(f"auto_confirm_pending: snapshot fallo (rc={snap.returncode}), ABORTO esta "
            f"pasada sin tocar nada -- reintento en 15 min: {(snap.stderr or '')[:200]}",
            level="ERROR")
        limpiar_marca_hoy()
        return 1

    if not path.exists():
        # La fase 1 (13:00) puede no haber corrido todavia -- p.ej. jornada con
        # arranque tan temprano que el objetivo de -2h cae antes de las 13:00.
        # No lo cuento como "hecho": quito la marca para que la proxima pasada
        # (15 min) lo vuelva a intentar en cuanto exista un plan que aprobar.
        log("auto_confirm_pending: no hay pending.json todavia (¿fase 1 aun no corrio "
            "hoy?), reintento en 15 min")
        limpiar_marca_hoy()
        return 0

    try:
        p = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        log("auto_confirm_pending: pending.json ilegible, no toco nada", level="ERROR")
        return 1

    acciones = p.get("acciones") or []
    if not acciones:
        log("auto_confirm_pending: pending.json sin acciones, nada que hacer")
        return 0

    if not cola_vigente(p):
        log(f"auto_confirm_pending: las {len(acciones)} propuesta(s) pendientes son de hace más de "
            f"24 h: no se aprueban solas (quedan para `ok N`). Reintento en 15 min por si llega "
            f"un plan nuevo", level="WARN")
        limpiar_marca_hoy()
        return 0

    if paused():
        log(f"auto_confirm_pending: state/PAUSE activo, NO se aprueba nada "
            f"({len(acciones)} accion(es) se quedan pendientes)", level="WARN")
        notify.send(f"⏸️ *Fase 2 · en pausa* — {len(acciones)} propuesta(s) del plan de hoy "
                    f"se quedan SIN ejecutar porque mandaste `pausa`. Mándalas a mano con "
                    f"`ok N` cuando quieras, o `sigue` para reanudar el automatismo.", cfg)
        return 0

    # Modo prudente (lo que trae El Ojeador por defecto): con guardrails.dry_run=true
    # nada se aprueba solo. Las propuestas esperan a que el usuario mande `ok N`.
    if (cfg.get("guardrails") or {}).get("dry_run", True) or not aviso_aceptado(cfg):
        log(f"auto_confirm_pending: modo prudente, {len(acciones)} propuesta(s) esperan tu ok")
        notify.send(f"🔒 *{len(acciones)} propuesta(s) esperan tu `ok N`.* El Ojeador está en "
                    f"modo prudente y no ejecuta nada sin tu aprobación (`plan` para verlas).", cfg)
        return 0

    # Separa lo que se auto-aprueba (propuestas normales, `dry_run`) de lo que
    # exige un `ok N` humano explicito (`needs_confirm`: puja grande o cambio de
    # alineacion/capitan) -- ver docstring. No toca estas ultimas para nada.
    autoaprobables = [a for a in acciones if a.get("status") != "needs_confirm"]
    requieren_ok = [a for a in acciones if a.get("status") == "needs_confirm"]

    resultados = []
    try:
        # cmd_decidir reescribe pending.json quitando cada accion que SI se
        # ejecuta, asi que releo la lista viva en cada vuelta en vez de fiarme de
        # la copia inicial -- y todo bajo el mismo lock que usan `ok N`/`ko N`
        # manuales, para no pisarnos con un mensaje de Telegram que llegue a la
        # vez (condicion de carrera real, ver common.pending_lock).
        objetivo = {a["n"]: tb._huella(a) for a in autoaprobables}
        while objetivo:
            with pending_lock():
                vivo = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
                pendientes_vivas = [a for a in (vivo.get("acciones") or []) if a["n"] in objetivo]
            if not pendientes_vivas:
                break
            n = pendientes_vivas[0]["n"]
            huella = objetivo.pop(n)
            # Con la huella y automatico=True: si el plan cambió y el número N es ahora
            # otra acción (o una que pide confirmación), no se ejecuta.
            resumen = tb.cmd_decidir(cfg, n, aprobar=True, huella=huella, automatico=True)  # ya bloquea internamente su propio tramo
            resultados.append(resumen)
            log(f"auto_confirm_pending: {resumen}")
    except Exception as exc:  # noqa: BLE001
        # Si algo revienta a mitad del bucle, que quede constancia por Telegram en
        # vez de morir en silencio en el log de launchd (encontrado auditando el
        # 2026-09-26: antes una excepcion aqui no avisaba de nada).
        log(f"auto_confirm_pending: fallo a mitad de ejecucion: {exc!r}", level="ERROR")
        notify.send(f"⚠️ *Fase 2 · fallo a mitad de ejecución* — {len(resultados)} acción(es) "
                    f"ya procesadas, el resto se reintentará. Detalle: `{exc!r}`"[:600], cfg)
        return 1

    lineas = ["🤖 *Fase 2 · plan ejecutado*", ""]
    if resultados:
        lineas.extend(f"• {r}" for r in resultados)
    else:
        lineas.append("(nada que aprobar)")
    if requieren_ok:
        lineas.append("")
        lineas.append(f"🔒 *{len(requieren_ok)} propuesta(s) siguen esperando tu `ok N` explícito* "
                      f"(puja grande o cambio de alineación/capitán) — no se aprueban solas.")
    notify.send("\n".join(lineas), cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
