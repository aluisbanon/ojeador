#!/usr/bin/env python3
"""Configuración inicial de El Ojeador. La usa /ojeador:configurar.

    configurar.py estado                 qué falta por configurar (JSON)
    configurar.py ligas                  tus ligas de Biwenger (necesita credenciales)
    configurar.py liga <league_id>       elige la liga y guarda tu id de manager y su puntuación
    configurar.py nombre "<nombre>"      cómo quieres que te llame
    configurar.py presupuesto <euros> [jugadores]   caja y plantilla con las que arrancó tu liga
                                         (por defecto 20.000.000 y 15)
    configurar.py motor <claude|codex>   qué modelo usan el modo automático y el chat de Telegram:
                                         Claude (Claude Code) o ChatGPT (Codex)
    configurar.py aceptar                registra que aceptas AVISO-LEGAL.md (versión vigente)
    configurar.py retirar                retira la aceptación: vuelve a solo consulta

Las credenciales NUNCA pasan por aquí: las guardas tú en el Llavero con
`security add-generic-password` (ver el comando /ojeador:configurar).
"""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import AVISO_LEGAL_VERSION, ROOT, aviso_aceptado, keychain, load_config, run_client  # noqa: E402
from reglas_liga import reglas_de, sin_probar  # noqa: E402

CONFIG = ROOT / "config.json"


def guardar(cfg: dict) -> None:
    cfg.get("agent", {}).pop("client_python", None)
    cfg.get("agent", {}).pop("client_script", None)
    CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    CONFIG.chmod(0o600)


def cliente(cfg: dict, *args: str) -> dict:
    proc = run_client(cfg, list(args), timeout=60)
    if proc.returncode != 0:
        print(json.dumps({"error": (proc.stderr or proc.stdout).strip()[-400:]}, ensure_ascii=False))
        sys.exit(1)
    return json.loads(proc.stdout)


def estado(cfg: dict) -> dict:
    liga = cfg.get("liga") or {}
    n = cfg.get("notify") or {}
    return {
        "credenciales_biwenger": bool(keychain("ojeador-biwenger-email")
                                      and keychain("ojeador-biwenger-password")),
        "liga": liga.get("nombre") or None,
        "league_id": liga.get("league_id"),
        "user_id": liga.get("user_id"),
        "nombre_usuario": (cfg.get("usuario") or {}).get("nombre") or None,
        "aviso_legal_aceptado": aviso_aceptado(cfg),
        "aviso_legal_version_vigente": AVISO_LEGAL_VERSION,
        "modo_prudente_dry_run": bool((cfg.get("guardrails") or {}).get("dry_run", True)),
        "telegram": bool(keychain(n.get("keychain_bot_token", "")) and keychain(n.get("keychain_chat_id", ""))),
        "motor_automatico": "codex" if (cfg.get("agent") or {}).get("motor") == "codex" else "claude",
        "reglas_sin_probar": sin_probar(liga.get("reglas") or {}),
    }


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    cmd, args = sys.argv[1], sys.argv[2:]
    cfg = load_config()

    if cmd == "estado":
        print(json.dumps(estado(cfg), ensure_ascii=False, indent=2))
    elif cmd == "ligas":
        cuenta = cliente(cfg, "account")
        ligas = ((cuenta.get("data") or {}).get("leagues")) or []
        print(json.dumps([{"league_id": l.get("id"), "nombre": l.get("name"),
                           "mi_equipo": (l.get("user") or {}).get("name"),
                           "user_id": (l.get("user") or {}).get("id")} for l in ligas],
                         ensure_ascii=False, indent=2))
    elif cmd == "liga":
        if not args:
            print("uso: configurar.py liga <league_id>")
            return 1
        cuenta = cliente(cfg, "account")
        ligas = ((cuenta.get("data") or {}).get("leagues")) or []
        elegida = next((l for l in ligas if str(l.get("id")) == args[0]), None)
        if not elegida:
            print(json.dumps({"error": f"no estás en la liga {args[0]}"}, ensure_ascii=False))
            return 1
        cfg.setdefault("liga", {}).update(league_id=elegida["id"], nombre=elegida.get("name"),
                                          user_id=(elegida.get("user") or {}).get("id"))
        guardar(cfg)  # el cliente ya pide esta liga a partir de aquí
        # La caché del token recuerda la liga anterior: se borra para que no se mezclen.
        cache = ROOT / "skill" / ".token_cache.json"
        if cache.exists():
            cache.unlink()
        league = cliente(load_config(), "league")
        ajustes = ((league.get("data") or {}).get("settings")) or {}
        score = ajustes.get("scoreID") or (league.get("data") or {}).get("scoreID") or 1
        cfg["liga"]["score_id"] = str(score)
        # Arranque de la liga: fecha del reparto inicial (jugadores con dueño sin precio pagado)
        owners = cliente(load_config(), "owners").get("data") or []
        fechas = [(o.get("owner") or {}).get("date") for o in owners
                  if (o.get("owner") or {}).get("date") and "price" not in (o.get("owner") or {})]
        fechas = fechas or [(o.get("owner") or {}).get("date") for o in owners if (o.get("owner") or {}).get("date")]
        if fechas:
            inicio = min(fechas)
            cfg["liga"]["inicio_ts"] = inicio
            cfg["liga"]["fecha_precios"] = int(dt.datetime.fromtimestamp(inicio).strftime("%y%m%d"))
        cfg["liga"].setdefault("presupuesto_inicial", 20_000_000)
        cfg["liga"].setdefault("plantilla_inicial", 15)
        # Reglas de la liga (2026-12-13): cuáles no se han probado con El Ojeador.
        r = run_client(load_config(), ["league-settings"], timeout=60)
        try:
            cfg["liga"]["reglas"] = reglas_de(json.loads(r.stdout)) if r.returncode == 0 else {}
        except ValueError:
            cfg["liga"]["reglas"] = {}
        guardar(cfg)
        # Histórico completo del tablón desde el inicio de la liga: sin él no cuadra la caja de
        # los rivales (verify_state aborta). Lo hace el recolector la primera vez con cada liga.
        lc = load_config()
        harvester = Path(lc["agent"]["client_script"]).parent / "ledger_harvester.py"
        r = subprocess.run([lc["agent"]["client_python"], str(harvester)], capture_output=True,
                           text=True, timeout=600)
        historico = (r.stdout.strip().splitlines() or ["(sin salida)"])[-1]
        print(json.dumps({**cfg["liga"], "historico_tablon": historico,
                          "reglas_sin_probar": sin_probar(cfg["liga"].get("reglas") or {})},
                         ensure_ascii=False, indent=2))
    elif cmd == "nombre":
        cfg.setdefault("usuario", {})["nombre"] = " ".join(args).strip()
        guardar(cfg)
        print("ok")
    elif cmd == "presupuesto":
        if not args:
            print("uso: configurar.py presupuesto <euros> [jugadores]")
            return 1
        cfg.setdefault("liga", {})["presupuesto_inicial"] = int(args[0].replace(".", ""))
        if len(args) > 1:
            cfg["liga"]["plantilla_inicial"] = int(args[1])
        guardar(cfg)
        print(json.dumps(cfg["liga"], ensure_ascii=False, indent=2))
    elif cmd == "motor":
        eleccion = (args[0].strip().lower() if args else "")
        eleccion = {"chatgpt": "codex"}.get(eleccion, eleccion)
        if eleccion not in ("claude", "codex"):
            print("Uso: configurar.py motor claude   (Claude Code)  ·  configurar.py motor codex   (ChatGPT)")
            return 1
        if eleccion == "codex":
            import motor  # noqa: PLC0415
            problema = motor.comprobar_aislamiento(cfg)
            if problema:
                print(f"No cambio a ChatGPT: {problema}.")
                return 1
        cfg.setdefault("agent", {})["motor"] = eleccion
        guardar(cfg)
        print("Listo: el modo automático y el chat de Telegram usarán "
              + ("ChatGPT (Codex). Comprueba que has iniciado sesión con `codex login`."
                 if eleccion == "codex" else "Claude (Claude Code)."))
    elif cmd == "aceptar":
        cfg["aviso_legal"] = {"aceptado": dt.datetime.now().isoformat(timespec="seconds"),
                              "version": AVISO_LEGAL_VERSION}
        guardar(cfg)
        print(json.dumps(cfg["aviso_legal"], ensure_ascii=False))
    elif cmd == "retirar":
        cfg["aviso_legal"] = {"aceptado": None, "version": None}
        guardar(cfg)
        print("Aceptación retirada: El Ojeador vuelve a solo consulta.")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
