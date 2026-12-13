"""Utilidades compartidas. Solo stdlib: debe correr con el python3 del sistema."""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # carpeta de instalación (~/.ojeador)
DATA = ROOT / "data"
STATE = ROOT / "state"
LOGS = ROOT / "logs"
PAUSE_FILE = STATE / "PAUSE"


def load_config() -> dict:
    """Lee `config.json` de la carpeta de instalación (por defecto ~/.ojeador).

    Las rutas del cliente se calculan siempre desde aquí: así la instalación se puede
    mover de carpeta o de máquina sin tocar el config.
    """
    with open(ROOT / "config.json", encoding="utf-8") as fh:
        cfg = json.load(fh)
    agent = cfg.setdefault("agent", {})
    agent["client_python"] = str(ROOT / "skill" / "scripts" / ".venv" / "bin" / "python")
    agent["client_script"] = str(ROOT / "skill" / "scripts" / "biwenger_client.py")
    return cfg


def mi_usuario(cfg: dict | None = None) -> int:
    """Tu id de manager en la liga. Lo guarda `/ojeador:configurar` en config.json."""
    cfg = cfg or load_config()
    uid = (cfg.get("liga") or {}).get("user_id")
    if not uid:
        cache = ROOT / "skill" / ".token_cache.json"
        if cache.exists():
            try:
                uid = json.loads(cache.read_text(encoding="utf-8")).get("user_id")
            except (OSError, json.JSONDecodeError):
                uid = None
    if not uid:
        die("Falta tu id de manager: ejecuta /ojeador:configurar")
    return int(uid)


def score_id(cfg: dict | None = None) -> str:
    """Sistema de puntuación de tu liga (league.settings.scoreID). Por defecto 1 (AS)."""
    cfg = cfg or load_config()
    return str((cfg.get("liga") or {}).get("score_id") or "1")


def nombre_usuario(cfg: dict | None = None) -> str:
    cfg = cfg or load_config()
    return (cfg.get("usuario") or {}).get("nombre") or "el usuario"


AVISO_LEGAL_VERSION = "1.0"


def aviso_aceptado(cfg: dict | None = None) -> bool:
    """True si el usuario aceptó el AVISO-LEGAL.md vigente (lo registra /ojeador:configurar)."""
    cfg = cfg or load_config()
    av = cfg.get("aviso_legal") or {}
    return bool(av.get("aceptado")) and av.get("version") == AVISO_LEGAL_VERSION


def modo_prudente(cfg: dict | None = None) -> bool:
    """True si El Ojeador no debe tocar la cuenta por su cuenta: dry_run activo (lo que
    viene por defecto) o aviso legal sin aceptar. Lo manual con tu `ok N` sí se ejecuta."""
    cfg = cfg or load_config()
    return bool((cfg.get("guardrails") or {}).get("dry_run", True)) or not aviso_aceptado(cfg)


def today() -> str:
    return _dt.date.today().isoformat()


def snapshot_dir(day: str | None = None) -> Path:
    return DATA / (day or today())


def log(msg: str, *, level: str = "INFO") -> None:
    stamp = _dt.datetime.now().isoformat(timespec="seconds")
    line = f"{stamp} [{level}] {msg}"
    print(line, flush=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    with open(LOGS / f"{today()}.log", "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def die(msg: str, code: int = 1) -> "typing.NoReturn":  # noqa: F821
    log(msg, level="ERROR")
    sys.exit(code)


SECRETS_FILE = ROOT / "state" / "secrets.env"


def keychain(service: str) -> str | None:
    """Lee un secreto: primero del Keychain de macOS, si no de `state/secrets.env`.

    El fallback a fichero NO es un parche: es lo que hace que esto funcione en una
    maquina headless. El Keychain de login solo se puede leer con una sesion grafica
    desbloqueada, asi que por SSH (o tras un reinicio en el que nadie inicia sesion en
    pantalla) devuelve "User interaction is not allowed" y los jobs se quedan mudos
    sin avisar. Comprobado en un Mac sin pantalla usado como servidor.

    Formato del fichero, una linea por secreto:  servicio=valor
    Debe tener permisos 600: si estan mas abiertos, se ignora y se avisa.
    """
    try:
        out = subprocess.run(
            ["security", "find-generic-password", "-s", service, "-w"],
            capture_output=True, text=True, timeout=15,
        )
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    if not SECRETS_FILE.exists():
        return None
    modo = SECRETS_FILE.stat().st_mode & 0o077
    if modo:
        log(f"{SECRETS_FILE} tiene permisos demasiado abiertos ({oct(modo)}): "
            f"lo ignoro. Arreglalo con chmod 600.", level="ERROR")
        return None
    for linea in SECRETS_FILE.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, _, valor = linea.partition("=")
        if clave.strip() == service:
            return valor.strip() or None
    return None


def run_client(cfg: dict, args: list[str], *, timeout: int = 120) -> subprocess.CompletedProcess:
    """Invoca el cliente de Biwenger de la skill con su propio venv."""
    agent = cfg["agent"]
    python = agent["client_python"]
    script = agent["client_script"]
    if not os.path.exists(python):
        python = sys.executable
    cmd = [python, script, *args]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                          cwd=os.path.dirname(script) or None)


CANDIDATOS_CLAUDE = [
    "/opt/homebrew/bin/claude",
    "/usr/local/bin/claude",
    "~/.claude/local/claude",
    "~/.npm-global/bin/claude",
    "~/.local/bin/claude",
    "~/.nvm/versions/node/*/bin/claude",
    "/opt/cowork/claude-bin/claude",
]


# Token de larga duración (`claude setup-token`), PROPIO de este proyecto. Si está en el Llavero
# (o en state/secrets.env), Claude lo usa en vez de la sesión normal de Claude Code, que puede
# caducar sola en un Mac que nadie usa a diario.
TOKEN_CLAUDE = "ojeador-claude-token"


def token_claude() -> str:
    # Al copiarlo del Terminal a veces se cuela un espacio donde se partía la línea.
    return "".join((keychain(TOKEN_CLAUDE) or "").split())


def entorno_claude() -> dict:
    """Entorno para lanzar `claude -p`. SCRUB: los comandos que lance Claude no heredan sus credenciales."""
    env = dict(os.environ, CLAUDE_CODE_SUBPROCESS_ENV_SCRUB="1")
    token = token_claude()
    if token:
        env["CLAUDE_CODE_OAUTH_TOKEN"] = token
    return env


# Lo que Claude NO puede leer aunque tenga Read/Glob/Grep: claves del proyecto, del sistema y de
# tus otras herramientas. Probado con una llamada real a `claude -p`.
_SECRETOS_PROHIBIDOS = ["./skill/.env", "./state/secrets.env", "./skill/.token_cache.json",
                        "~/.ssh/**", "~/Library/**", "~/.claude/**", "~/.claude.json", "~/.config/**",
                        "~/.aws/**", "~/.gnupg/**", "~/.netrc", "~/.docker/**", "~/.kube/**",
                        "~/.codex/**"]


def herramientas_prohibidas() -> str:
    return ",".join(f"{h}({r})" for h in ("Read", "Glob", "Grep") for r in _SECRETOS_PROHIBIDOS)


def fallo_de_sesion(texto: str) -> bool:
    t = (texto or "").lower()
    return any(x in t for x in ("failed to authenticate", "oauth", "not logged in", "invalid api key",
                                "please run /login", "authentication_error"))


AVISO_SESION = ("🔑 Claude ha perdido la sesión en este Mac y no puedo usar el modelo. Los comandos sin "
                "modelo siguen funcionando. Arreglo: renovar el token con `claude setup-token` "
                "(README, apartado «Sesión de Claude»).")


# Límite de uso de la suscripción (visto en real el 2026-12-09 a las 13:00): `claude -p` responde
# `api_error_status: 429`, `api_error: usage_limit_reached` y en `result`
# "You've hit your session limit · resets 1:40pm (Europe/Madrid)". El token del agente es de la
# misma cuenta que tu uso diario de Claude, así que comparten cupo.
_RESET = re.compile(r"resets?\s+(?:at\s+)?(?:(?P<mes>[A-Za-z]{3})[a-z]*\s+(?P<dia>\d{1,2}),?\s+(?:at\s+)?)?"
                    r"(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ampm>am|pm)", re.IGNORECASE)
_MESES = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun",
                                      "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def limite_de_uso(salida: dict, ahora: _dt.datetime | None = None) -> dict | None:
    """Si `claude -p --output-format json` falló por el límite de uso, dice cuándo se reinicia.

    Devuelve {"texto": <mensaje de Claude>, "reinicio": datetime | None} o None si el fallo es
    otro. `reinicio` es None si no se entiende la hora (p. ej. un formato nuevo de mensaje).
    """
    if not isinstance(salida, dict):
        return None
    texto = str(salida.get("result") or "")
    t = texto.lower()
    por_campo = salida.get("api_error") == "usage_limit_reached" or salida.get("api_error_status") == 429
    por_texto = bool(salida.get("is_error")) and ("hit your" in t and "limit" in t or "usage limit" in t)
    if not (por_campo or por_texto):
        return None
    return {"texto": texto, "reinicio": hora_de_reinicio(texto, ahora)}


def hora_de_reinicio(texto: str, ahora: _dt.datetime | None = None) -> _dt.datetime | None:
    """'resets 1:40pm' -> la próxima vez que el reloj marque 13:40 (hora local del Mac)."""
    m = _RESET.search(texto or "")
    if not m:
        return None
    ahora = ahora or _dt.datetime.now()
    hora12, minuto = int(m["h"]), int(m["m"] or 0)
    if not (1 <= hora12 <= 12 and 0 <= minuto <= 59):  # 'resets 1:99pm' (auditoría 2026-12-10)
        return None
    h = hora12 % 12 + (12 if m["ampm"].lower() == "pm" else 0)
    try:
        if m["mes"]:
            mes = _MESES.get(m["mes"][:3].lower())
            if not mes:
                return None
            cand = ahora.replace(month=mes, day=int(m["dia"]), hour=h, minute=minuto, second=0, microsecond=0)
            if cand < ahora - _dt.timedelta(days=1):  # 'resets Jan 3' visto en diciembre
                cand = cand.replace(year=cand.year + 1)
            return cand
    except ValueError:  # 'resets Feb 30, 1pm'
        return None
    cand = ahora.replace(hour=h, minute=minuto, second=0, microsecond=0)
    return cand if cand > ahora else cand + _dt.timedelta(days=1)


def motivo_claude(salida: dict) -> str | None:
    """Motivo corto y legible de por qué falló `claude -p`, o None si no hay fallo."""
    if not isinstance(salida, dict):
        return None
    fallo = bool(salida.get("is_error")) or salida.get("terminal_reason") == "api_error"
    lim = limite_de_uso(salida)
    if lim:
        cuando = lim["reinicio"].strftime(" (reinicio a las %H:%M)") if lim["reinicio"] else ""
        return f"⏳ Claude se quedó sin cupo de la suscripción{cuando}"
    texto = f"{salida.get('result') or ''} {' '.join(map(str, salida.get('errors') or []))}"
    if fallo and fallo_de_sesion(texto):
        return "🔑 Claude sin sesión: renovar el token (README, «Sesión de Claude»)"
    return f"error de Claude ({salida.get('terminal_reason') or salida.get('subtype') or '?'})" if fallo else None


_SECRETOS = re.compile(r"sk-ant-[A-Za-z0-9_-]+|\b\d{6,}:[A-Za-z0-9_-]{30,}")


def censurar(texto: str) -> str:
    """Tapa tokens de Claude y de Telegram antes de registrar un error."""
    return _SECRETOS.sub("[oculto]", texto or "")


def resolver_claude(cfg: dict) -> str:
    """Ruta al binario de claude, resistente al PATH recortado de launchd.

    launchd no hereda tu PATH interactivo: si `claude` vive en un directorio que
    tu .zshrc añade (nvm, npm-global), `which` falla dentro del agente aunque
    funcione en tu terminal. Por eso se prueban rutas conocidas.
    """
    from glob import glob
    from shutil import which

    candidato = (cfg.get("agent") or {}).get("claude_bin") or ""
    if candidato and os.path.exists(os.path.expanduser(candidato)):
        return os.path.expanduser(candidato)

    hallado = which("claude")
    if hallado:
        return hallado

    for patron in CANDIDATOS_CLAUDE:
        for ruta in glob(os.path.expanduser(patron)):
            if os.access(ruta, os.X_OK):
                return ruta
    return "claude"


def append_ledger(entry: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    entry = {"ts": _dt.datetime.now().isoformat(timespec="seconds"), **entry}
    with open(STATE / "ledger.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_ledger(days: int = 7) -> list[dict]:
    path = STATE / "ledger.jsonl"
    if not path.exists():
        return []
    cutoff = (_dt.date.today() - _dt.timedelta(days=days)).isoformat()
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if row.get("ts", "") >= cutoff:
            rows.append(row)
    return rows


# Solo estas acciones SACAN dinero de la caja. Listar un jugador (`sell`) no gasta
# nada -- es una entrada potencial -- y `unsell`/`cancel_bid`/`lineup` tampoco.
TIPOS_QUE_GASTAN = {"bid"}


def spent_today() -> int:
    """Dinero realmente comprometido hoy, para el tope de gasto diario.

    BUG corregido el 2026-09-19: sumaba el `amount` de TODAS las entradas, incluidos
    los `sell`. Como `relist.py` republica los listados cada 3h y cada republicacion
    escribe un `sell` con el precio pedido, el presupuesto diario se consumia solo:
    ese dia figuraban 11,39 M "gastados" de los que 11,02 M eran simples relistados
    de Mariano y Boye. Consecuencia real: una puja legitima de 7,85 M quedo bloqueada
    por "excede el presupuesto diario". Cuanto mas valiosos los listados, antes se
    bloqueaba el agente -- y en silencio.
    """
    total = 0
    for row in read_ledger(days=1):
        if (row.get("ts", "").startswith(today())
                and row.get("status") == "executed"
                and row.get("type") in TIPOS_QUE_GASTAN):
            total += int(row.get("amount") or 0)
    return total


def paused() -> bool:
    return PAUSE_FILE.exists()


PENDING_LOCK = STATE / ".pending.lock"
PENDING_LOCK_TTL_MIN = 5  # ninguna aprobacion real tarda tanto; un lock mas viejo esta huerfano


class pending_lock:
    """Bloqueo mutex sobre `state/pending.json` -- mismo patron mkdir+TTL que el
    lock de `run_daily.sh`, pero en Python para poder compartirlo entre
    `telegram_bridge.py` (ok N/ko N manuales, proceso persistente) y
    `auto_confirm_pending.py` (fase 2 automatica, lanzada por separado por
    launchd). Sin esto, un `ok N` humano y la aprobacion automatica podian
    pisarse el mismo `pending.json` a la vez (leer-modificar-escribir sin
    sincronizar) -- encontrado auditando el pipeline el 2026-09-26, nunca vino
    a la luz porque nadie habia mandado un comando manual justo en el minuto
    exacto en que corria la fase 2, pero era una condicion de carrera real.

    Uso:
        with pending_lock():
            ...leer, modificar y escribir pending.json...
    """

    def __init__(self, timeout_s: float = 20.0) -> None:
        self.timeout_s = timeout_s

    def __enter__(self) -> "pending_lock":
        import time
        deadline = time.monotonic() + self.timeout_s
        while True:
            if (PENDING_LOCK.exists()
                    and (_dt.datetime.now().timestamp() - PENDING_LOCK.stat().st_mtime)
                    > PENDING_LOCK_TTL_MIN * 60):
                try:
                    PENDING_LOCK.rmdir()
                except OSError:
                    pass
            try:
                PENDING_LOCK.mkdir(parents=True)
                return self
            except FileExistsError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(
                        f"no pude coger el lock de pending.json en {self.timeout_s}s "
                        f"-- otra pasada lo tiene cogido de verdad") from None
                time.sleep(0.2)

    def __exit__(self, *exc) -> None:
        try:
            PENDING_LOCK.rmdir()
        except OSError:
            pass


def eur(n) -> str:
    try:
        return f"{int(n):,}".replace(",", ".") + " €"
    except (TypeError, ValueError):
        return str(n)


# --------------------------------------------------------------------------- Telegram helpers

_MD_ESCAPE = {c: f"\\{c}" for c in ("_", "*", "`", "[")}


def escape_md(text) -> str:
    """Escapa los 4 caracteres especiales del Markdown 'legacy' de Telegram.

    Sin esto, un `reason` generado por el modelo que contenga un `_` o `*` suelto
    (razonable en texto libre: "priceIncrement", "_mejor opción_"...) desbalancea
    los marcadores y Telegram rechaza el mensaje entero con 400 "can't parse
    entities" -- que hasta ahora se tragaba en silencio (ver `enviar`), y es la
    causa más probable de los mensajes cortados/incompletos.
    """
    if text is None:
        return ""
    s = str(text)
    return "".join(_MD_ESCAPE.get(ch, ch) for ch in s)


_POS_LABEL = {1: "POR", 2: "DEF", 3: "MED", 4: "DEL"}


def load_players_index(cfg: dict, max_age_hours: int = 24) -> dict:
    """id (str) -> {name, position, team, price}. Cachea en state/players-index.json.

    `all-players` es la base completa (500+ jugadores, ~1.5MB) -- no tiene sentido
    pedirla en cada mensaje, así que se cachea con un TTL generoso (los nombres y
    equipos casi nunca cambian intra-día).
    """
    path = STATE / "players-index.json"
    cached = None
    if path.exists():
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
            ts = _dt.datetime.fromisoformat(cached.get("_ts", ""))
            if (_dt.datetime.now() - ts).total_seconds() < max_age_hours * 3600:
                return cached["players"]
        except Exception:  # noqa: BLE001
            cached = None

    try:
        proc = run_client(cfg, ["all-players"], timeout=60)
        raw = json.loads(proc.stdout) if proc.returncode == 0 else None
    except Exception:  # noqa: BLE001
        raw = None

    if not raw:
        return (cached or {}).get("players", {})

    data = raw.get("data") or {}
    players_raw = data.get("players") or {}
    teams_raw = data.get("teams") or {}
    idx = {}
    for pid, p in players_raw.items():
        tid = p.get("teamID") or p.get("team")
        team = teams_raw.get(str(tid)) or {}
        idx[pid] = {
            "name": p.get("name"),
            "position": _POS_LABEL.get(p.get("position"), "?"),
            "team": team.get("name") if isinstance(team, dict) else None,
            "price": p.get("price"),
            "priceIncrement": p.get("priceIncrement"),
        }
    STATE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"_ts": _dt.datetime.now().isoformat(timespec="seconds"),
                                "players": idx}, ensure_ascii=False), encoding="utf-8")
    return idx


def player_label(idx: dict, pid) -> str:
    p = idx.get(str(pid)) or {}
    if not p.get("name"):
        return f"jugador #{pid}"
    extra = " · ".join(x for x in (p.get("position"), p.get("team")) if x)
    return f"{p['name']} ({extra})" if extra else p["name"]


def load_managers_index(cfg: dict) -> dict:
    """id (str) -> nombre del manager, vía la clasificación de la liga (9 entradas, barato)."""
    try:
        proc = run_client(cfg, ["league"], timeout=30)
        raw = json.loads(proc.stdout) if proc.returncode == 0 else None
    except Exception:  # noqa: BLE001
        raw = None
    if not raw:
        return {}
    standings = ((raw.get("data") or {}).get("standings")) or []
    return {str(m["id"]): m.get("name") for m in standings if m.get("id") is not None}
