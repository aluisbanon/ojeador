#!/bin/bash
# Pipeline diario del agente de Biwenger: snapshot -> decide -> ejecuta -> avisa.
# Pensado para launchd, así que todo con rutas absolutas y sin depender del shell.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 1

PY="${BIWENGER_PYTHON:-/usr/bin/python3}"
# Resolución robusta: launchd no hereda el PATH interactivo.
CLAUDE="$($PY -c 'import sys;sys.path.insert(0,"scripts");from common import load_config,resolver_claude;print(resolver_claude(load_config()))')"

ARGS=("$@")  # para relanzarse igual tras el límite de uso de Claude
MODE="scheduled"
PLAN_ONLY=0
REPORT_ONLY=0
SOLO_SI_HACE_FALTA=0
EXTRA=()
for arg in "$@"; do
  case "$arg" in
    --now)       MODE="on-demand" ;;
    --solo-si-hace-falta) SOLO_SI_HACE_FALTA=1; MODE="condicional" ;;
    --plan-only)   PLAN_ONLY=1 ;;
    --report-only) REPORT_ONLY=1 ;;
    --execute)   EXTRA+=("--execute") ;;
    --dry-run)   EXTRA+=("--dry-run") ;;
    *) echo "argumento desconocido: $arg" >&2; exit 64 ;;
  esac
done

# Pasada CONDICIONAL: solo sigue si la proxima jornada arranca antes de que llegue
# el pase diario de las 20:30 (las 3 jornadas de la temporada que empiezan a las
# 19:00-19:30). Los demas dias sale aqui sin gastar nada. Ver scripts/should_run.py.
if [ "$SOLO_SI_HACE_FALTA" -eq 1 ]; then
  if ! "$PY" scripts/should_run.py --explica; then
    echo "=== $(date -Iseconds) · pasada condicional: no hace falta, salgo ==="
    exit 0
  fi
  echo "--- pasada condicional ACTIVADA: el pase de 20:30 llegaria tarde ---"
fi

avisar() {  # $1 = texto. Aviso inmediato por Telegram; si falla no frena la pasada.
  "$PY" -c 'import sys;sys.path.insert(0,"scripts");import notify;from common import load_config;notify.send(sys.argv[1],load_config())' "$1" >/dev/null 2>&1 || true
}

# Claude no ha dejado plan. Si es el límite de uso de la suscripción (visto en real el
# 2026-12-09: 429 "session limit, resets 1:40pm" a las 13:00) y se reinicia en menos de
# REINTENTO_MAX_MIN (270 por defecto: desde las 13:00 el reintento cae antes de las 17:35 y
# llega a la ejecución de las 18:00), espera SIN el lock y se relanza entera, con foto nueva.
# Antes el agente se quedaba un día entero sin decidir y watch.py lo avisaba a las 26h, cada hora.
# Un solo reintento por pasada (BIWENGER_REINTENTO) y nunca en las pasadas a mano (--now).
latido_decision() {  # epoch de la última decisión buena (0 si no hay)
  "$PY" -c 'import json;print(int((json.load(open("state/heartbeat.json")).get("decision") or {}).get("ts") or 0))' 2>/dev/null || echo 0
}

sin_plan() {
  local motivo espera objetivo hora antes
  motivo="$("$PY" scripts/explain_claude_log.py --corto "logs/claude-$TODAY.json" 2>/dev/null)"
  if [ -z "${BIWENGER_REINTENTO:-}" ] && [ "$MODE" != "on-demand" ]; then
    espera="$("$PY" scripts/explain_claude_log.py --espera "logs/claude-$TODAY.json" 2>/dev/null)"
    if [ -n "$espera" ]; then
      objetivo="${espera%% *}"; hora="${espera##* }"
      cp "logs/claude-$TODAY.json" "logs/claude-$TODAY-limite.json" 2>/dev/null
      avisar "*Biwenger* · $motivo. Hoy no he podido decidir todavía: lo reintento solo a las $hora."
      echo "--- límite de uso de Claude: suelto el lock y reintento a las $hora ---"
      antes="$(latido_decision)"
      trap - EXIT
      rmdir "$LOCK" 2>/dev/null
      # Bucle por reloj de pared y no un `sleep` largo: aguanta que el Mac se suspenda.
      while [ "$(date +%s)" -lt "$objetivo" ]; do sleep 60; done
      # Auditoría 2026-12-10 (Codex): mientras esperaba pudo decidir otra pasada (a mano), y
      # tras una suspensión larga el reintento llegaría tarde. En los dos casos, no se repite.
      if [ "$(latido_decision)" != "$antes" ]; then
        echo "=== $(date -Iseconds) · otra pasada ya decidió mientras esperaba: no reintento ==="
        exit 0
      fi
      if [ "$(date +%s)" -gt $((objetivo + 1800)) ]; then
        echo "=== $(date -Iseconds) · el reintento llega más de 30 min tarde: lo descarto ===" >&2
        avisar "*Biwenger* · ❌ El reintento tras el límite de uso de Claude llegó tarde y no se ha hecho. Hoy no hay decisión nueva."
        exit 1
      fi
      echo "=== $(date -Iseconds) · reintento tras el límite de uso ==="
      BIWENGER_REINTENTO=1 exec /bin/bash "$ROOT/scripts/run_daily.sh" "${ARGS[@]+"${ARGS[@]}"}"
    fi
  fi
  if [ "$MODE" != "on-demand" ]; then
    avisar "*Biwenger* · ❌ El agente no ha podido decidir hoy: $motivo. Detalle en logs/launchd.err.log."
  fi
  exit 1
}

latido() {  # $1 = clave ("decision" o "informe"). Marca que la pasada acabo.
  # Claves SEPARADAS a proposito: si el informe de las 07:30 sobrescribiera la misma
  # marca, mantendria el latido siempre fresco y enmascararia que las pasadas de
  # DECISION llevan dias muertas -- que es justo lo que se quiere detectar.
  "$PY" - "$1" <<'PYLAT'
import json, sys, time, datetime, pathlib
clave = sys.argv[1]
p = pathlib.Path("state/heartbeat.json")
try:
    d = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(d, dict):
        d = {}
except Exception:
    d = {}
d[clave] = {"ts": int(time.time()),
            "iso": datetime.datetime.now().isoformat(timespec="seconds")}
p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
PYLAT
}

mkdir -p logs state data
LOCK="state/.run.lock"
# El lock es un mkdir con trap EXIT, pero si el proceso muere de golpe (reinicio,
# SIGKILL, batería) el directorio queda huérfano y TODAS las ejecuciones futuras
# fallan con exit 75 en silencio: la automatización se muere sin avisar. Demostrado
# el 2026-09-17. Por eso un lock de más de LOCK_TTL_MIN minutos se considera muerto:
# ninguna pasada legítima dura tanto (la más larga medida fue de 9 minutos y hay un
# timeout de 900s).
LOCK_TTL_MIN="${LOCK_TTL_MIN:-30}"
if [ -d "$LOCK" ] && [ -z "$(find "$LOCK" -maxdepth 0 -mmin -"$LOCK_TTL_MIN" 2>/dev/null)" ]; then
  echo "lock huérfano de más de ${LOCK_TTL_MIN} min, lo retiro y sigo" >&2
  rmdir "$LOCK" 2>/dev/null
fi
if ! mkdir "$LOCK" 2>/dev/null; then
  echo "ya hay una ejecución en curso ($LOCK)" >&2
  exit 75
fi
trap 'rmdir "$LOCK" 2>/dev/null' EXIT

echo "=== $(date -Iseconds) · run_daily ($MODE) ==="

echo "--- fase 1: snapshot ---"
# --- 1. Snapshot -------------------------------------------------------------
"$PY" scripts/snapshot.py || { echo "snapshot falló, abortando"; exit 1; }

# --- 2. Decisión (Claude Code headless) --------------------------------------
TODAY="$(date +%F)"
PROMPT="$(sed "s/<HOY>/$TODAY/g" prompts/daily.md)"

# Correcciones que el usuario ha aprobado tras revisar pasadas anteriores. Van al
# final para que pesen sobre cualquier instruccion general de arriba.
if [ -s prompts/lecciones.md ]; then
  PROMPT="$PROMPT

$(sed "s/<HOY>/$TODAY/g" prompts/lecciones.md)"
fi

# Preferencias del usuario: van las ULTIMAS a proposito. Son ordenes suyas sobre
# jugadores concretos y pesan sobre el criterio del agente, aunque ceden ante las
# reglas duras (eso lo dice el propio bloque).
PREFS="$("$PY" -c 'import sys;sys.path.insert(0,"scripts");import prefs;print(prefs.texto_para_prompt())')"
if [ -n "$PREFS" ]; then
  PROMPT="$PROMPT

$PREFS"
fi

if [ "$REPORT_ONLY" -eq 1 ]; then
  echo "--- modo informe: sin modelo, solo snapshot + exposición ---"
  "$PY" scripts/report_only.py
  "$PY" scripts/notify.py || true
  latido "informe"
  echo "=== fin $(date -Iseconds) ==="
  exit 0
fi

# Motor del modelo (agent.motor en config.json): "claude" (por defecto) o "codex" (ChatGPT).
MOTOR="$("$PY" -c 'import sys;sys.path.insert(0,"scripts");from motor import motor;print(motor())' 2>/dev/null || echo claude)"
if [ "$MOTOR" = "codex" ]; then
# --- 2 bis. Decisión con ChatGPT (Codex) ------------------------------------------------
# Ver scripts/motor.py: Codex solo lee (y dentro de tu usuario, solo esta carpeta), sin
# internet ni escritura. motor.py le saca antes los datos, y guarda él el plan que devuelve.
PROMPT_FILE="state/.prompt-decision.md"
printf '%s\n' "$PROMPT" > "$PROMPT_FILE"
PLAN_ANTES="$(stat -f %m state/plan-latest.json 2>/dev/null || echo 0)"
rm -f state/motor-motivo.txt
echo "--- fase 2: decidiendo con ChatGPT (Codex) (tarda unos minutos) ---"
"$PY" scripts/motor.py diario "$PROMPT_FILE" > "logs/codex-$TODAY.log" 2>&1
MOTOR_RC=$?
rm -f "$PROMPT_FILE"
echo "--- fase 2 terminada (rc=$MOTOR_RC) ---"
PLAN_DESPUES="$(stat -f %m state/plan-latest.json 2>/dev/null || echo 0)"
if [ "$MOTOR_RC" -ne 0 ] || [ "$PLAN_DESPUES" = "$PLAN_ANTES" ] || [ ! -s state/plan-latest.json ]; then
  MOTIVO="$(cat state/motor-motivo.txt 2>/dev/null)"
  [ -z "$MOTIVO" ] && MOTIVO="ChatGPT (Codex) no dejó un plan nuevo"
  echo "ChatGPT (Codex) no dejó un plan NUEVO (rc=$MOTOR_RC): no se reutiliza el anterior. $MOTIVO" >&2
  if [ "$MODE" != "on-demand" ]; then
    avisar "*Biwenger* · ❌ El agente no ha podido decidir hoy: $MOTIVO. Detalle en logs/codex-$TODAY.log."
  fi
  exit 1
fi
else
# --- 2. Decisión con Claude Code (por defecto) ----------------------------------------------
# Herramientas permitidas: lectura de ficheros, la hora y el wrapper de solo
# lectura scripts/bw. Sin Bash libre no puede ejecutar acciones aunque quiera.
# Solo lectura. `exposure.py` y `review.py` se permiten porque el prompt le dice
# expresamente que los use y estaban denegados (visto en permission_denials del
# 2026-09-17: pedia exposure.py y se lo bloqueaba). Tampoco puede escribir scripts
# temporales, asi que `bw squad` existe para que no lo necesite.
# `verify_state.py` anadido el 2026-09-26 (bug real encontrado auditando el
# pipeline): el mandato "vigilancia de fichajes importantes" (L15) le pide
# calcular la puja_maxima real de los rivales (metodo del ledger, L12/L13/L14),
# pero ese calculo SOLO lo hace verify_state.py -- ni exposure.py (solo mi
# propia cuenta) ni scoreboard.py/mercado.py lo dan. Sin esto el mandato era
# papel mojado: pedia un analisis que el agente no tenia forma de ejecutar.
# CORREGIDO el mismo dia: el primer permiso anadido (`./scripts/verify_state.py`)
# no servia de nada -- ese script (a diferencia de exposure.py/mercado.py, que
# delegan en biwenger_client.py por subproceso) hace `import requests` de forma
# DIRECTA, asi que necesita el Python del venv del proyecto, no el `python3` del
# sistema (que no tiene `requests` instalado y revienta con ModuleNotFoundError,
# probado en real). La unica invocacion que funciona es la que ya manda
# SKILL.md como "paso previo obligatorio": el binario exacto del venv.
# REVERTIDO el 2026-09-28: el intento de acotar Read/Write/Glob/Grep a "$ROOT/**"
# (2026-09-27) usaba una sintaxis que Claude Code NO soporta para estas
# herramientas -- solo Bash admite patrones "(prefijo:*)" via --allowed-tools; el
# resto solo se puede permitir entero o nada. Probado en real con una llamada
# minima a `claude -p`: "Write(/ruta/**)" deniega SIEMPRE, sin avisar de que el
# patron es invalido. Consecuencia real: el pase diario de decision (13:00) no
# pudo escribir `state/plan-latest.json` los dias 27 y 28 de septiembre --
# "actions": [] los dos dias por pura suerte (era la decision correcta de todos
# modos), pero la automatizacion real llevaba dos dias sin poder persistir
# ninguna decision nueva. Vuelven sin acotar. Para el acotado de rutas de verdad
# hace falta otro mecanismo (permisos en .claude/settings.json, pendiente de
# investigar) -- no volver a poner un patron "Tool(ruta)" sin probarlo antes con
# una llamada real a `claude -p`.
# 2026-11-16: el modelo solo escribe el plan (Edit(./ruta) relativo al cwd, probado en real).
ALLOWED="Read,Glob,Grep,Edit(./state/plan-latest.json),Bash(date:*),Bash(TZ=Europe/Madrid date:*),Bash(TZ='Europe/Madrid' date:*),Bash(./scripts/bw:*),Bash(scripts/bw:*),Bash(./scripts/exposure.py:*),Bash(./scripts/review.py:*),Bash(./scripts/scoreboard.py:*),Bash(./scripts/mercado.py:*),Bash($ROOT/skill/scripts/.venv/bin/python $ROOT/scripts/verify_state.py:*),Bash(skill/scripts/.venv/bin/python scripts/verify_state.py:*),Bash(./skill/scripts/.venv/bin/python ./scripts/verify_state.py:*)"

MODEL_ARG=()
MODEL="$("$PY" -c 'import json;print(json.load(open("config.json"))["agent"].get("claude_model",""))')"
[ -n "$MODEL" ] && MODEL_ARG=(--model "$MODEL")

# Token propio de Claude (README, «Sesión de Claude»): si existe, no depende de la sesión normal de Claude Code.
CLAUDE_TOKEN="$("$PY" -c 'import sys;sys.path.insert(0,"scripts");from common import token_claude;print(token_claude())' 2>/dev/null || true)"
if [ -n "$CLAUDE_TOKEN" ]; then export CLAUDE_CODE_OAUTH_TOKEN="$CLAUDE_TOKEN"; fi
unset CLAUDE_TOKEN
export CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1

TIMEOUT_BIN="$(command -v timeout || command -v gtimeout || true)"
DISALLOWED="$("$PY" -c 'import sys;sys.path.insert(0,"scripts");from common import herramientas_prohibidas;print(herramientas_prohibidas())')"
RUN=("$CLAUDE" -p "$PROMPT" --output-format json --allowed-tools "$ALLOWED" --disallowed-tools "$DISALLOWED" --add-dir "$ROOT" "${MODEL_ARG[@]+"${MODEL_ARG[@]}"}")
[ -n "$TIMEOUT_BIN" ] && RUN=("$TIMEOUT_BIN" "${CLAUDE_TIMEOUT:-900}" "${RUN[@]}")

# Huella del plan ANTES de llamar a Claude: si Claude falla (p. ej. sesión caducada) el plan de
# ayer seguiría en disco y se daría por bueno (auditoría 2026-11-19). Solo vale un plan NUEVO.
PLAN_ANTES="$(stat -f %m state/plan-latest.json 2>/dev/null || echo 0)"
echo "--- fase 2: decidiendo (tarda unos minutos) ---"
"${RUN[@]}" > "logs/claude-$TODAY.json" 2> "logs/claude-$TODAY.err"
CLAUDE_RC=$?
echo "--- fase 2 terminada (rc=$CLAUDE_RC) ---"

PLAN_DESPUES="$(stat -f %m state/plan-latest.json 2>/dev/null || echo 0)"
if [ "$CLAUDE_RC" -ne 0 ] || [ "$PLAN_DESPUES" = "$PLAN_ANTES" ]; then
  echo "Claude no dejó un plan NUEVO (rc=$CLAUDE_RC): no se reutiliza el anterior. Motivo:" >&2
  "$PY" scripts/explain_claude_log.py "logs/claude-$TODAY.json" >&2 || true
  sin_plan
fi
if [ ! -s state/plan-latest.json ]; then
  echo "Claude no dejó plan-latest.json (rc=$CLAUDE_RC). Motivo:" >&2
  "$PY" scripts/explain_claude_log.py "logs/claude-$TODAY.json" >&2 || true
  sin_plan
fi
fi  # fin de la decisión con Claude

# Guarda el plan del día para poder auditar después
cp state/plan-latest.json "data/$TODAY/plan.json" 2>/dev/null || true

echo "--- fase 3: ejecución ---"
# --- 3. Ejecución ------------------------------------------------------------
if [ "$PLAN_ONLY" -eq 1 ]; then
  "$PY" scripts/apply_plan.py --dry-run
else
  "$PY" scripts/apply_plan.py "${EXTRA[@]+"${EXTRA[@]}"}"
fi

# --- 4. Aviso ----------------------------------------------------------------
"$PY" scripts/notify.py || true

# --- 5. Latido ---------------------------------------------------------------
# Marca de "la pasada llego al final". Sin esto el sistema es ciego a su propio
# silencio: si launchd falla, el portatil esta apagado o el cliente no autentica,
# NADIE se enteraria de que el agente lleva dias sin decidir (auditoria 2026-09-17).
# watch.py compara esta marca con la hora actual y avisa si se queda vieja.
# OJO: `last-run.json` ya lo usan apply_plan/report_only/notify para el RESULTADO
# del plan. Esto es otra cosa -- solo el latido -- asi que va a su propio fichero.
latido "decision"

echo "=== fin $(date -Iseconds) ==="
