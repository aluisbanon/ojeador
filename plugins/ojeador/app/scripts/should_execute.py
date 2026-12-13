#!/usr/bin/env python3
"""Decide si TOCA lanzar la fase 2 (ejecución real del plan) AHORA MISMO.

Horario pedido por el usuario (2026-09-24): la fase 1 (`daily`, decide y
simula) corre a hora fija, 13:00. La fase 2 (ejecución real) en cambio debe
correr:

  - **Como mucho 2 horas antes de que arranque la jornada**, los días en que
    arranca una jornada -- para tener la información más fresca posible sin
    pasarse del margen que pide L4 (capitán/once decididos a última hora).
  - **A una hora de reserva fija** (`FALLBACK_HOUR`), los días sin arranque
    de jornada, con margen de sobra hasta el corte de las 07:00 del día
    siguiente.

El arranque de jornada varía de día en día (12:00, 19:00, 21:00...), así que
esto no se puede expresar con una hora fija de launchd (`StartCalendarInterval`
solo admite horas concretas, no "2h antes de X"). Por eso
`com.ojeador.execute` llama a este gate cada 15 minutos y aquí se
decide si "toca" de verdad -- una marca en `state/execute-ran.json` evita
repetir la misma pasada más de una vez el mismo día.

Uso:
    ./should_execute.py            # exit 0 = toca ejecutar ahora, 1 = no
    ./should_execute.py --explica  # además dice por qué
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import STATE, load_config  # noqa: E402
from should_run import proxima_jornada  # noqa: E402

MARGEN_HORAS = 2
FALLBACK_HOUR = 23  # dias sin jornada arrancando: ejecutar sobre las 23:00
MARK = STATE / "execute-ran.json"


def _ya_corrio_hoy(today: str) -> bool:
    if not MARK.exists():
        return False
    try:
        return json.loads(MARK.read_text(encoding="utf-8")).get("day") == today
    except (json.JSONDecodeError, OSError):
        return False


def _marcar_hoy(today: str) -> None:
    MARK.parent.mkdir(parents=True, exist_ok=True)
    MARK.write_text(json.dumps({"day": today, "ts": int(dt.datetime.now().timestamp())}),
                    encoding="utf-8")


def limpiar_marca_hoy() -> None:
    """Borra la marca de "ya ejecute hoy" para que la proxima pasada (15 min
    despues) vuelva a intentarlo. Uso real: la fase 1 (13:00) puede no haber
    corrido todavia cuando toca por horario la fase 2 (jornada con arranque muy
    temprano, objetivo -2h anterior a las 13:00) -- sin esto, la marca se
    quedaria puesta sin haber aprobado nada de verdad y el plan del dia se
    quedaria sin ejecutar hasta el dia siguiente. Ver auto_confirm_pending.py.
    """
    try:
        MARK.unlink(missing_ok=True)
    except OSError:
        pass


def proximo_disparo_texto(cfg: dict) -> str:
    """Describe CUÁNDO tocará la fase 2, sin marcar nada (solo lectura -- para
    avisos, no para decidir). Añadido 2026-09-28: el aviso de Telegram decía
    siempre "~30 min" fuera cual fuera la hora real, y con la ventana variable
    (2026-09-24) eso es falso la mayoría de los días -- confundió al usuario un
    lunes sin jornada, donde en realidad tocaba a las 23:00, no en 30 min.
    """
    ahora = dt.datetime.now()
    hoy = ahora.strftime("%Y-%m-%d")
    ts, nombre = proxima_jornada(cfg)
    if ts is not None:
        arranque = dt.datetime.fromtimestamp(ts)
        if arranque.strftime("%Y-%m-%d") == hoy:
            objetivo = arranque - dt.timedelta(hours=MARGEN_HORAS)
            if ahora < objetivo:
                return f"hoy a las {objetivo:%H:%M} (2h antes de {nombre}, {arranque:%H:%M})"
            return f"en la próxima pasada (~15 min) -- ya tocaba desde las {objetivo:%H:%M}"
    if ahora.hour < FALLBACK_HOUR:
        return f"hoy a las {FALLBACK_HOUR}:00 (sin jornada arrancando hoy)"
    return "en la próxima pasada (~15 min)"


def toca_ahora(cfg: dict, explica: bool = False) -> bool:
    """True si TOCA POR HORARIO lanzar la fase 2 ahora. Marca el día como hecho si es así.

    Ojo: esto NO mira `state/PAUSE` a propósito -- esa decisión (ejecutar de
    verdad vs. solo avisar) es de `auto_confirm_pending.py`, para que un
    `pausa` a mitad de la ventana siga generando el aviso explícito de "en
    pausa, no se ha tocado nada" en vez de un silencio total.
    """
    def di(msg):
        if explica:
            print(msg)

    ahora = dt.datetime.now()
    hoy = ahora.strftime("%Y-%m-%d")

    if _ya_corrio_hoy(hoy):
        di("ya se ejecutó la fase 2 hoy, no repito")
        return False

    ts, nombre = proxima_jornada(cfg)
    if ts is not None:
        arranque = dt.datetime.fromtimestamp(ts)
        if arranque.strftime("%Y-%m-%d") == hoy:
            objetivo = arranque - dt.timedelta(hours=MARGEN_HORAS)
            if ahora >= objetivo:
                di(f"SÍ: {nombre} arranca hoy a las {arranque:%H:%M}, tocaba desde las "
                   f"{objetivo:%H:%M} -- ejecuto")
                _marcar_hoy(hoy)
                return True
            di(f"{nombre} arranca hoy a las {arranque:%H:%M}, aún no tocan las -2h "
               f"({objetivo:%H:%M})")
            return False

    if ahora.hour >= FALLBACK_HOUR:
        di(f"sin jornada arrancando hoy, hora de reserva ({FALLBACK_HOUR}:00) alcanzada -- ejecuto")
        _marcar_hoy(hoy)
        return True
    di(f"sin jornada arrancando hoy, aún no son las {FALLBACK_HOUR}:00")
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--explica", action="store_true")
    args = ap.parse_args()
    cfg = load_config()
    return 0 if toca_ahora(cfg, explica=args.explica) else 1


if __name__ == "__main__":
    sys.exit(main())
