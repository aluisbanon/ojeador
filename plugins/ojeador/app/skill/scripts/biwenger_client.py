"""
Cliente NO OFICIAL para la web de Biwenger. El Ojeador no tiene relación con
Biwenger ni con LaLiga: usa la misma API que la web con TU cuenta, bajo tu
responsabilidad (ver AVISO-LEGAL.md). Las órdenes que cambian tu cuenta (pujar,
vender, alinear, escribir) solo se envían si aceptaste el aviso legal.

Uso como libreria:
    from biwenger_client import BiwengerClient
    client = BiwengerClient()
    market = client.get_market()

Uso como CLI (imprime JSON a stdout):
    python biwenger_client.py account
    python biwenger_client.py league
    python biwenger_client.py team
    python biwenger_client.py market
    python biwenger_client.py home
    python biwenger_client.py season           # calendario completo con fechas reales
    python biwenger_client.py board [offset] [limit]  # pagina del tablon completo (no solo ~8)
    python biwenger_client.py board-post <mensaje> [titulo]  # PUBLICA en el tablon (lo ven todos)
    python biwenger_client.py board-mine <myUserId> [limit]  # mis mensajes, con su postId
    python biwenger_client.py board-delete <postId>           # borra un mensaje propio
    python biwenger_client.py chat-inbox [n]                 # todas mis conversaciones (solo lectura)
    python biwenger_client.py chat-read [toUserId] [n]       # chat de la liga, o privado con toUserId
    python biwenger_client.py chat-send <mensaje> [toUserId]  # ENVÍA (con aviso push); privado no se borra
    python biwenger_client.py round-league <roundId>  # resultado real de una jornada (todos los managers)
    python biwenger_client.py market-evolution
    python biwenger_client.py player <id_o_slug>
    python biwenger_client.py all-players
    python biwenger_client.py owners                   # todas las plantillas de la liga + precio pagado
    python biwenger_client.py owners-ids               # solo ids con dueño (respaldo de owners)
    python biwenger_client.py owner-history <slug>     # traspasos de un jugador en la liga
    python biwenger_client.py report <type> [total|evolution] [param]  # estadisticas de liga
    python biwenger_client.py finances                 # tus ingresos/gastos reales desglosados
    python biwenger_client.py offers-history [bids|offers] [limit] [offset]
    python biwenger_client.py lined-up <playerId> <roundId> <userId,...>
    python biwenger_client.py round-stats <roundId>    # once ideal + pts concedidos por equipo/posicion
    python biwenger_client.py laliga-standings         # clasificacion real de LaLiga
    python biwenger_client.py real-team <slug>         # equipo real: calendario, plantilla, valor
    python biwenger_client.py past-season [seasonId]   # sin id: lista de temporadas; con id: esa temporada completa

Comandos de escritura (modifican tu cuenta de verdad):
    python biwenger_client.py bid <playerId> <amount> [sellerUserId]
    python biwenger_client.py cancel-bid <offerId>
    python biwenger_client.py sell <playerId> <price>
    python biwenger_client.py unsell <playerId>
    python biwenger_client.py respond-offer <offerId> accept|reject
    python biwenger_client.py lineup <formation> <id,id,...> <captainId>
    python biwenger_client.py redeem-streak [leagueId]  # canjea el premio de racha diaria (5/5)

Credenciales: del Llavero de macOS (servicios `ojeador-biwenger-email` y
`ojeador-biwenger-password`, los guarda /ojeador:configurar). Si no están,
de `state/secrets.env` (permisos 600) o de un `.env` con BIWENGER_EMAIL y
BIWENGER_PASSWORD. Nunca se piden por CLI ni se imprimen en stdout/stderr.

El token de sesion se cachea en .token_cache.json (mismo directorio) para no
tener que hacer login en cada ejecucion. Si una peticion devuelve 401, el
cliente re-hace login automaticamente y reintenta la peticion una vez.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Optional

import requests
from dotenv import load_dotenv
import os

SKILL_DIR = Path(__file__).resolve().parent.parent
INSTALL_DIR = SKILL_DIR.parent  # ~/.ojeador
ENV_PATH = SKILL_DIR / ".env"
TOKEN_CACHE_PATH = SKILL_DIR / ".token_cache.json"
CONFIG_PATH = INSTALL_DIR / "config.json"
SECRETS_PATH = INSTALL_DIR / "state" / "secrets.env"
AVISO_LEGAL_VERSION = "1.0"

# Ritmo prudente: como mínimo este tiempo entre peticiones, para no cargar los
# servidores de Biwenger más que una persona usando la web.
MIN_SECONDS_BETWEEN_REQUESTS = 0.5
_ultima_peticion = 0.0


def _config() -> dict:
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _secreto(servicio: str) -> Optional[str]:
    """Llavero de macOS y, si no, state/secrets.env (solo con permisos 600)."""
    try:
        out = subprocess.run(["security", "find-generic-password", "-s", servicio, "-w"],
                             capture_output=True, text=True, timeout=15)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    if SECRETS_PATH.exists() and not (SECRETS_PATH.stat().st_mode & 0o077):
        for linea in SECRETS_PATH.read_text(encoding="utf-8").splitlines():
            clave, _, valor = linea.strip().partition("=")
            if clave.strip() == servicio and valor.strip():
                return valor.strip()
    return None


def _firebase_key() -> str:
    clave = (_config().get("chat") or {}).get("firebase_api_key") or ""
    if not clave:
        raise RuntimeError("El chat de la liga está desactivado: falta chat.firebase_api_key "
                           "en config.json (ver README, sección Chat).")
    return clave


class AvisoLegalNoAceptado(RuntimeError):
    pass


def exigir_aviso_legal() -> None:
    """Bloquea cualquier escritura en la cuenta si no se aceptó el aviso legal vigente."""
    av = _config().get("aviso_legal") or {}
    if not (av.get("aceptado") and av.get("version") == AVISO_LEGAL_VERSION):
        raise AvisoLegalNoAceptado(
            "El Ojeador no envía órdenes a tu cuenta (pujar, vender, alinear, escribir) "
            "hasta que aceptes el aviso legal. Léelo en AVISO-LEGAL.md y acéptalo con "
            "/ojeador:configurar.")

BASE_URL = "https://biwenger.as.com/api/v2"
CDN_URL = "https://cf.biwenger.com/api/v2"
COMPETITION = "la-liga"

# Chat: va por Firebase Firestore, no por la API de Biwenger (investigado 2026-10-22, ver
# references/endpoint_catalog.md, sección "Chat"). Config pública de la propia web.
# La clave web de Firebase es de Biwenger: no se distribuye con El Ojeador. Si quieres
# las funciones de chat, ponla en config.json -> chat.firebase_api_key (ver README).

FIRESTORE_DOCS = ("projects/ideatic-comuniame/databases/(default)/documents")
FIRESTORE_URL = f"https://firestore.googleapis.com/v1/{FIRESTORE_DOCS}"
FIREBASE_HEADERS = {"Origin": "https://biwenger.as.com", "Referer": "https://biwenger.as.com/"}

# El Ojeador se identifica tal cual es en cada petición (no se hace pasar por un navegador).
# cf.biwenger.com rechaza el User-Agent genérico de `requests`, pero acepta este.
USER_AGENT = "Mozilla/5.0 (compatible; Ojeador/1.0; +https://github.com/aluisbanon/ojeador)"
CDN_HEADERS = {
    "User-Agent": USER_AGENT,
    "Referer": "https://biwenger.as.com/",
    "Accept": "application/json, text/plain, */*",
}

load_dotenv(ENV_PATH)


class BiwengerAuthError(RuntimeError):
    pass


_SEGMENTO = __import__("re").compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,80}")


def _seg(valor) -> str:
    """Un trozo de ruta de la URL (id, slug, tipo de informe): solo letras, números, - y _.
    Auditoría 2026-12-13 (Codex): `owner-history ../../messages/auth-token` llevaba la petición,
    con tu sesión, a otro endpoint. Con esto, ni `..`, ni `/`, ni `?` ni `#`."""
    texto = str(valor)
    if not _SEGMENTO.fullmatch(texto):
        raise ValueError(f"identificador no válido: {texto[:40]!r}")
    return texto


class BiwengerClient:
    def __init__(self, league_id: Optional[int] = None):
        self.email = _secreto("ojeador-biwenger-email") or os.environ.get("BIWENGER_EMAIL")
        self.password = _secreto("ojeador-biwenger-password") or os.environ.get("BIWENGER_PASSWORD")
        if not self.email or not self.password:
            raise BiwengerAuthError(
                "Faltan tus credenciales de Biwenger: ejecuta /ojeador:configurar"
            )
        if league_id is None:
            league_id = (_config().get("liga") or {}).get("league_id")

        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        self.token: Optional[str] = None
        self.user_id: Optional[int] = None
        self.league_id: Optional[int] = league_id

        self._load_cached_token()
        if not self.token:
            self.login()

    # -- auth -----------------------------------------------------------

    def _load_cached_token(self) -> None:
        if not TOKEN_CACHE_PATH.exists():
            return
        try:
            cache = json.loads(TOKEN_CACHE_PATH.read_text())
        except (json.JSONDecodeError, OSError):
            return
        self.token = cache.get("token")
        self.user_id = cache.get("user_id")
        if self.league_id is None:
            self.league_id = cache.get("league_id")

    def _save_cached_token(self) -> None:
        cache = {
            "token": self.token,
            "user_id": self.user_id,
            "league_id": self.league_id,
        }
        TOKEN_CACHE_PATH.write_text(json.dumps(cache))
        try:
            TOKEN_CACHE_PATH.chmod(0o600)
        except OSError:
            pass

    def login(self) -> None:
        resp = self.session.post(
            f"{BASE_URL}/auth/login",
            json={"email": self.email, "password": self.password},
            headers={"Content-Type": "application/json"},
            timeout=15,
        )
        if resp.status_code != 200:
            raise BiwengerAuthError(
                f"Login fallido (status {resp.status_code}): {resp.text[:300]}"
            )
        data = resp.json()
        token = data.get("token") or data.get("data", {}).get("token")
        if not token:
            raise BiwengerAuthError(f"Respuesta de login sin token: {data}")
        self.token = token

        # Descubrir user_id y league_id via /account, salvo que ya se haya
        # fijado league_id explicitamente en el constructor.
        account = self._request("GET", f"{BASE_URL}/account", authed=True, _skip_401_retry=True)
        leagues = account.get("data", {}).get("leagues", [])
        if leagues:
            if self.league_id is not None:
                match = next((l for l in leagues if l.get("id") == self.league_id), None)
                if match is None:
                    raise BiwengerAuthError(
                        f"Tu cuenta ya no está en la liga {self.league_id}: no sigo para no actuar en otra. "
                        "Revisa league_id en config.json.")
            else:
                match = leagues[0]
            self.league_id = match.get("id")
            self.user_id = match.get("user", {}).get("id")

        self._save_cached_token()

    # -- HTTP core --------------------------------------------------------

    def _headers(self) -> dict:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "X-Lang": "es",
        }
        if self.league_id:
            headers["X-League"] = str(self.league_id)
        if self.user_id:
            headers["X-User"] = str(self.user_id)
        return headers

    def _request(
        self,
        method: str,
        url: str,
        authed: bool = True,
        _skip_401_retry: bool = False,
        **kwargs,
    ) -> Any:
        global _ultima_peticion
        from urllib.parse import unquote, urlsplit
        if any(t in (".", "..") for t in unquote(urlsplit(url).path).split("/")):
            raise ValueError("ruta de la URL con «.» o «..»: no se envía")
        if method.upper() != "GET" and not url.endswith("/auth/login"):
            exigir_aviso_legal()
        espera = MIN_SECONDS_BETWEEN_REQUESTS - (time.monotonic() - _ultima_peticion)
        if espera > 0:
            time.sleep(espera)
        _ultima_peticion = time.monotonic()
        headers = kwargs.pop("headers", {})
        if authed:
            headers = {**self._headers(), **headers}
        resp = self.session.request(method, url, headers=headers, timeout=15, **kwargs)

        if resp.status_code == 401 and authed and not _skip_401_retry:
            self.token = None
            if TOKEN_CACHE_PATH.exists():
                TOKEN_CACHE_PATH.unlink()
            self.login()
            headers = {**self._headers(), **kwargs.pop("headers", {})}
            resp = self.session.request(method, url, headers=headers, timeout=15, **kwargs)

        resp.raise_for_status()
        if resp.content:
            return resp.json()
        return None

    # -- endpoints propios de la liga (biwenger.as.com, requieren token) --

    def get_account(self) -> Any:
        return self._request("GET", f"{BASE_URL}/account")

    def get_league(self) -> Any:
        return self._request(
            "GET", f"{BASE_URL}/league", params={"fields": "*,standings,group", "include": "all"}
        )

    def get_league_settings(self) -> Any:
        """Reglas de la liga (`settings`, `scoreID`, `type`…). Sin `settings.secret`: es el
        código de invitación de la liga y no debe salir nunca de aquí."""
        if self.league_id is None:
            self.get_account()
        resp = self._request("GET", f"{BASE_URL}/league/{self.league_id}",
                             params={"fields": "*,settings"})
        data = (resp or {}).get("data") or {}
        ajustes = {k: v for k, v in (data.get("settings") or {}).items() if k != "secret"}
        return {"data": {k: data.get(k) for k in ("id", "scoreID", "mode", "type", "marketMode")}
                | {"settings": ajustes}}

    def get_home(self) -> Any:
        return self._request("GET", f"{BASE_URL}/home")

    def get_round_league(self, round_id: int) -> Any:
        """Resultado real de UNA jornada ya jugada para TODOS los managers de la liga.

        Encontrado inspeccionando el trafico real de la web con Claude in Chrome
        (2026-09-12), verificado al 100% contra 3 jornadas ya conocidas por otra
        via (ledger). `data.league.standings[]` trae, por manager,
        `lineup: {points, position, captain, players, bonuses}` -- el desglose
        REAL del bono economico de esa jornada:
          bonuses.bonusFixed        -- 500.000 fijo, siempre
          bonuses.bonusPoint        -- 50.000 x puntos de esa jornada, siempre
          bonuses.bonusIdealLineup  -- [importe, ?] solo si aplica (criterio sin confirmar)
          bonuses.bonusRoundMVP     -- 500.000 solo si aplica (probable "Super Pica")
        La formula simple (fijo+puntos) NO es el bono completo -- verificado con
        datos reales que puede quedarse ~16% corto si el manager tiene ademas
        `bonusIdealLineup`/`bonusRoundMVP` esa jornada. Usar SIEMPRE esta llamada
        en vez de estimar con la formula simple cuando se necesite el bono exacto
        de una jornada ya resuelta.
        """
        return self._request("GET", f"{BASE_URL}/rounds/league/{_seg(round_id)}")

    def get_board_page(self, offset: int = 0, limit: int = 8) -> Any:
        """Una página del tablón COMPLETO de la liga (no la ventana de ~8 de `/home`).

        Encontrado inspeccionando el trafico real de la web con Claude in Chrome
        (2026-09-11): `GET /league/{leagueId}/board?offset=N&limit=M`. Paginacion
        por offset simple (pagina N -> offset = N*limit), sin cursor ni campo
        `hasMore`/`total` -- el fin del historico se detecta porque la respuesta
        trae MENOS elementos de los pedidos (o vacia). Verificado que llega hasta
        antes del inicio de la Jornada 1 (creacion de la liga) sin cortes.
        Mismo formato de item que `home.data.league.board[]`, asi que
        `ledger_harvester.merge_board()` funciona igual sin cambios.
        """
        return self._request(
            "GET", f"{BASE_URL}/league/{self.league_id}/board",
            params={"offset": offset, "limit": limit},
        )

    def post_board(self, content: str, title: str = "") -> Any:
        """Publica un mensaje en el tablón de la liga (lo leen TODOS los managers).

        `POST /league/{id}/board` con `{title, content}`, sacado del formulario de la
        web (2026-10-22, módulo `league-board`): título opcional en un input de texto
        y mensaje en un textarea, ambos texto plano. En el tablón sale como
        `type: "text"`. Es una acción hacia fuera: apply_plan.py exige siempre `ok N`.
        """
        return self._request(
            "POST", f"{BASE_URL}/league/{self.league_id}/board",
            json={"title": title, "content": content},
        )

    def delete_board_post(self, post_id: str) -> Any:
        """Borra un mensaje propio del tablón. `post_id` es `"{date}-{authorId}"`
        (así lo construye la web: no hay campo `id` en los items del tablón)."""
        return self._request(
            "DELETE", f"{BASE_URL}/league/{self.league_id}/board/{_seg(post_id)}",
        )

    def find_my_board_posts(self, my_user_id: int, limit: int = 20) -> list[dict]:
        """Mis mensajes de texto entre los últimos `limit` del tablón, con su
        `post_id` ya construido para poder borrarlos."""
        page = self.get_board_page(0, limit)
        items = page.get("data", page) if isinstance(page, dict) else page
        mios = []
        for it in items or []:
            if it.get("type") == "text" and (it.get("author") or {}).get("id") == my_user_id:
                mios.append({**it, "post_id": f"{it.get('date')}-{my_user_id}"})
        return mios

    # -- chat (Firebase) --------------------------------------------------------------

    def _firebase_auth(self) -> dict:
        """Cabeceras con un idToken de Firebase. El custom token sale de
        `GET /messages/auth-token` y se canjea en identitytoolkit. Nunca se imprime."""
        if getattr(self, "_fb_headers", None):
            return self._fb_headers
        r = self._request("GET", f"{BASE_URL}/messages/auth-token")
        token = (r.get("data") or r).get("token")
        resp = self.session.post(
            "https://identitytoolkit.googleapis.com/v1/accounts:signInWithCustomToken",
            params={"key": _firebase_key()}, json={"token": token, "returnSecureToken": True},
            headers=FIREBASE_HEADERS, timeout=15)
        resp.raise_for_status()
        self._fb_headers = {**FIREBASE_HEADERS, "Authorization": f"Bearer {resp.json()['idToken']}"}
        return self._fb_headers

    @staticmethod
    def _fs_value(v: Any) -> dict:
        if isinstance(v, bool):
            return {"booleanValue": v}
        if isinstance(v, int):
            return {"integerValue": str(v)}
        if isinstance(v, str):
            return {"stringValue": v}
        if isinstance(v, list):
            return {"arrayValue": {"values": [BiwengerClient._fs_value(x) for x in v]}}
        if isinstance(v, dict):
            return {"mapValue": {"fields": {k: BiwengerClient._fs_value(x) for k, x in v.items()}}}
        raise TypeError(f"tipo no soportado en Firestore: {type(v)}")

    @staticmethod
    def _fs_plain(v: dict) -> Any:
        k, x = next(iter(v.items()))
        if k == "mapValue":
            return {kk: BiwengerClient._fs_plain(vv) for kk, vv in (x.get("fields") or {}).items()}
        if k == "arrayValue":
            return [BiwengerClient._fs_plain(i) for i in x.get("values", [])]
        if k == "integerValue":
            return int(x)
        return x

    def _my_league_user(self) -> dict:
        """Mi usuario EN ESTA LIGA ({id, name}), sacado de `account.leagues[]`."""
        d = self.get_account()
        d = d.get("data", d)
        for lg in d.get("leagues") or []:
            if lg.get("id") == self.league_id and lg.get("user"):
                return lg["user"]
        raise RuntimeError(f"no encuentro mi usuario en la liga {self.league_id}")

    def _chat_channel(self, to_user_id: int | None) -> tuple[str, int, int]:
        """(canalId, mi user id, uid que me toca en ese canal). Privado: `u-{menor}-{mayor}`
        y el uid es mi POSICIÓN (0/1) en ese id; liga: `l-{settings.secret}` y el uid es
        mi user id. El `secret` es el código de invitación de la liga: no se imprime."""
        me = self._my_league_user()["id"]
        if to_user_id is not None:
            if int(to_user_id) == me:
                raise ValueError("no puedo mandarme un privado a mí mismo")
            a, b = sorted((me, int(to_user_id)))
            return f"u-{a}-{b}", me, (0 if a == me else 1)
        lg = self._request("GET", f"{BASE_URL}/league/{self.league_id}",
                           params={"fields": "*,settings,group"})
        secret = (lg.get("data", lg).get("settings") or {})["secret"]
        return f"l-{secret}", me, me

    def chat_read(self, to_user_id: int | None = None, last: int = 20) -> dict:
        """Últimos mensajes del chat de la liga (sin `to_user_id`) o de un privado."""
        canal, me, _ = self._chat_channel(to_user_id)
        r = self.session.get(f"{FIRESTORE_URL}/channels/{canal}", headers=self._firebase_auth(), timeout=15)
        if r.status_code == 404:
            return {"exists": False, "messages": []}
        r.raise_for_status()
        doc = self._fs_plain({"mapValue": {"fields": r.json().get("fields", {})}})
        ids = canal[2:].split("-") if canal.startswith("u-") else None
        msgs = []
        for m in doc.get("messages", [])[-last:]:
            uid = m.get("uid")
            autor = int(ids[uid]) if ids and isinstance(uid, int) and uid <= 50 else uid
            msgs.append({"from": autor, "mine": autor == me, "date": m.get("date"),
                         "content": m.get("content")})
        return {"exists": True, "messages": msgs}

    def chat_inbox(self, last: int = 10) -> list[dict]:
        """Todas mis conversaciones (privados de `accounts/{yo}.channels` + chat de la
        liga), con sus últimos `last` mensajes. El canal de liga sale como `"liga"`, nunca
        con su id real (lleva el código de invitación). Solo lectura."""
        auth = self._firebase_auth()
        me = self._my_league_user()["id"]
        cuenta = (self.get_account().get("data") or {})["account"]["id"]
        r = self.session.get(f"{FIRESTORE_URL}/accounts/{cuenta}", headers=auth, timeout=15)
        canales = {}
        if r.status_code == 200:
            canales = self._fs_plain({"mapValue": {"fields": r.json().get("fields", {})}}).get("channels", {})
        elif r.status_code != 404:
            r.raise_for_status()
        salida = []
        privados = [k for k, v in canales.items() if k.startswith("u-") and not (v or {}).get("deleted")]
        for canal in privados:
            otro = next(int(x) for x in canal[2:].split("-") if int(x) != me)
            hilo = self.chat_read(otro, last)
            salida.append({"channel": canal, "kind": "private", "with_user": otro,
                           "name": (canales[canal] or {}).get("name"), **hilo})
        salida.append({"channel": "liga", "kind": "league", "with_user": None,
                       "name": None, **self.chat_read(None, last)})
        return salida

    def chat_send(self, content: str, to_user_id: int | None = None, notify: bool = True) -> dict:
        """Manda un mensaje al chat de la liga o un privado, igual que la web:
        - canal existente: `messages` arrayUnion + `last` serverTimestamp.
        - canal nuevo: lo crea con `{createdAt, last, messages:[msg]}`; si es privado, con
          `subscribers` (accountIds en texto) y el canal apuntado en `accounts/{ambos}`.
        - luego pide el aviso push con `POST /messages/notify`.
        Un privado NO se puede borrar del lado del otro. Hacia fuera: confirmar antes."""
        exigir_aviso_legal()
        import time
        if not content or not content.strip():
            raise ValueError("mensaje vacío")
        canal, me, uid = self._chat_channel(to_user_id)
        auth = self._firebase_auth()
        doc_name = f"{FIRESTORE_DOCS}/channels/{canal}"
        msg = {"uid": uid, "content": content, "date": int(time.time() * 1000)}
        existe = self.session.get(f"{FIRESTORE_URL}/channels/{canal}", headers=auth, timeout=15)
        if existe.status_code not in (200, 404):
            existe.raise_for_status()
        sello = [{"fieldPath": "last", "setToServerValue": "REQUEST_TIME"}]

        if existe.status_code == 200:
            writes = [{
                "transform": {"document": doc_name, "fieldTransforms": sello + [
                    {"fieldPath": "messages", "appendMissingElements": {"values": [self._fs_value(msg)]}}]},
                "currentDocument": {"exists": True},
            }]
        else:
            campos = {"messages": [msg]}
            writes = []
            if to_user_id is not None:
                mi_nombre = self._my_league_user().get("name", "")
                otro = self._request("GET", f"{BASE_URL}/user/{int(to_user_id)}",
                                     params={"fields": "id,name,icon,account"})
                otro = otro.get("data", otro)
                mi_cuenta = (self.get_account().get("data") or {})["account"]["id"]
                su_cuenta = otro["account"]["id"] if isinstance(otro.get("account"), dict) else otro["account"]
                campos["subscribers"] = [str(mi_cuenta), str(su_cuenta)]
                ahora = int(time.time() * 1000)
                for cuenta, nombre in ((mi_cuenta, otro.get("name", "")), (su_cuenta, mi_nombre)):
                    writes.append({
                        "update": {"name": f"{FIRESTORE_DOCS}/accounts/{cuenta}",
                                   "fields": {"channels": self._fs_value({canal: {"name": nombre, "read": ahora}})}},
                        "updateMask": {"fieldPaths": [f"channels.`{canal}`.name", f"channels.`{canal}`.read"]},
                    })
            writes.append({
                "update": {"name": doc_name, "fields": {k: self._fs_value(v) for k, v in campos.items()}},
                "updateTransforms": sello + [{"fieldPath": "createdAt", "setToServerValue": "REQUEST_TIME"}],
                "currentDocument": {"exists": False},
            })
        r = self.session.post(f"https://firestore.googleapis.com/v1/{FIRESTORE_DOCS}:commit",
                              json={"writes": writes}, headers=auth, timeout=15)
        if not r.ok:
            raise RuntimeError(f"Firestore commit {r.status_code}: {r.text[:300]}")
        aviso = None
        if notify:
            aviso = self._request("POST", f"{BASE_URL}/messages/notify", json={
                "entity": "user" if to_user_id is not None else "league",
                "id": int(to_user_id) if to_user_id is not None else self.league_id,
                "from": me})
        return {"sent": True, "created": existe.status_code == 404,
                "private": to_user_id is not None, "to": to_user_id, "notify": aviso}

    def get_season_calendar(self, competition: str = COMPETITION) -> Any:
        """Calendario completo de la temporada: las ~40 jornadas con fecha real de
        inicio/fin y partidos (`data.rounds[]`, cada una con `start`/`end`/`games[]`
        en Unix timestamp). Encontrado inspeccionando el tráfico real de la web
        (Claude in Chrome, 2026-09-11) -- `home.data.events` solo expone la jornada
        activa, y su `end` es poco fiable mientras está `pending` (a veces sale
        igual que `start`, no la fecha real de cierre). Los ids de las jornadas
        aplazadas NO son un offset lineal del número de jornada (ej. "J1 aplazada"
        es el id 4937, "J6 aplazada" el 5125, fuera de la secuencia 4899+N) --
        usar siempre el `id`/`status`/`part` de esta lista, nunca derivarlo.
        """
        return self._request("GET", f"{BASE_URL}/competitions/{_seg(competition)}/season")

    def get_my_team(self) -> Any:
        fields = "*,lineup(type,playersID,captain),players(*,fitness,team,owner),market(*,-userID),offers,-trophies"
        return self._request("GET", f"{BASE_URL}/user", params={"fields": fields})

    def set_lineup(self, formation: str, player_ids: list[int], captain_id: int | None = None) -> Any:
        lineup = {"type": formation, "playersID": player_ids}
        if captain_id is not None:
            lineup["captain"] = captain_id
        body = {"lineup": lineup}
        return self._request(
            "PUT", f"{BASE_URL}/user", params={"fields": "*,lineup(type,playersID,captain)"}, json=body
        )

    def redeem_daily_streak(self, league_id: int | None = None) -> Any:
        """Canjea el premio de racha diaria (account.dailyStreak >= 5, 250.000 EUR) en una liga
        con settings.bonusDailyStreak. Endpoint sacado del bundle web (DailyStreakRedeemModal).
        Pone dailyStreak a 0; devuelve el user de la liga con el balance actualizado."""
        return self._request(
            "POST", f"{BASE_URL}/account/dailyStreak/redeem",
            json={"league": league_id or self.league_id},
        )

    def get_market(self) -> Any:
        """Jugadores en venta de la liga, ofertas recibidas, balance y puja maxima."""
        return self._request("GET", f"{BASE_URL}/market")

    def put_player_on_market(self, player_id: int, price: int) -> Any:
        return self._request("POST", f"{BASE_URL}/market", json={"player": player_id, "price": price})

    def remove_player_from_market(self, player_id: int) -> Any:
        """Anula el listado de venta de un jugador propio (204 sin contenido)."""
        return self._request("DELETE", f"{BASE_URL}/market", json={"player": player_id})

    def place_offer(self, to_user_id: int | None, amount: int, requested_players: list[int]) -> Any:
        """Puja a sobre cerrado. `to_user_id=None` = jugador libre (sin dueno).

        Biwenger rechaza la peticion si "to" viene como 0 o null en el body --
        tiene que estar AUSENTE por completo cuando el jugador no tiene dueno.
        Confirmado con 3 pujas reales fallidas el 2026-09-10 mientras
        `resolve_seller` devolvia 0 en vez de None para jugadores libres.
        """
        body = {
            "type": "purchase",
            "amount": amount,
            "requestedPlayers": requested_players,
        }
        if to_user_id is not None:
            body["to"] = to_user_id
        return self._request("POST", f"{BASE_URL}/offers", json=body)

    def respond_offer(self, offer_id: int, accept: bool) -> Any:
        status = "accepted" if accept else "rejected"
        return self._request("PUT", f"{BASE_URL}/offers/{_seg(offer_id)}", json={"status": status})

    def delete_offer(self, offer_id: int) -> Any:
        """Retira una puja propia todavia pendiente (status 'waiting')."""
        return self._request("DELETE", f"{BASE_URL}/offers/{_seg(offer_id)}")


    def resolve_seller(self, player_id: int) -> int | None:
        """userId del vendedor de un jugador listado en el mercado.

        Devuelve None cuando el jugador no tiene dueno (la propia liga lo
        vende: `sales[].user` viene a null) -- NO 0. `place_offer` depende de
        que sea None para omitir la clave "to" del body; con 0, Biwenger
        rechaza la peticion (confirmado con 3 pujas reales fallidas el
        2026-09-10). Lanza si el jugador no esta en venta.
        """
        market = self.get_market() or {}
        for sale in (market.get("data") or {}).get("sales") or []:
            if int((sale.get("player") or {}).get("id", -1)) == int(player_id):
                user = sale.get("user")
                return int(user["id"]) if user else None
        raise ValueError(f"el jugador {player_id} no esta en venta ahora mismo")

    def bid(self, player_id: int, amount: int, seller_user_id: int | None = None) -> Any:
        """Puja a sobre cerrado por un jugador listado. Resuelve el vendedor si hace falta."""
        if seller_user_id is None:
            seller_user_id = self.resolve_seller(player_id)
        return self.place_offer(seller_user_id, amount, [int(player_id)])

    # -- endpoints de datos de jugadores/competicion (cf.biwenger.com, sin token) --

    def get_all_players(self) -> Any:
        """Base de datos completa de jugadores de LaLiga (id, slug, precio, puntos...)."""
        return self._request(
            "GET",
            f"{CDN_URL}/competitions/{COMPETITION}/data",
            authed=False,
            headers=CDN_HEADERS,
            params={"lang": "es", "score": "1"},
        )

    def get_player(self, id_or_slug: str) -> Any:
        """Ficha de un jugador: historial de puntos, precios, calendario, noticias,
        y `analysis` (compras/ventas/uso, rankings -- ver docstring de la clase o
        api_reference.md para el detalle de cada campo).
        """
        fields = (
            "*,team,fitness,reports(points,home,events,status,"
            "match(*,round,home,away),star),prices,competition,seasons,news,threads,analysis"
        )
        return self._request(
            "GET",
            f"{CDN_URL}/players/{COMPETITION}/{_seg(id_or_slug)}",
            authed=False,
            headers=CDN_HEADERS,
            params={"fields": fields, "score": "1", "lang": "es"},
        )

    def get_market_evolution(self) -> Any:
        """Evolucion global del mercado + mayores subidas/bajadas de precio (ups/downs)."""
        return self._request(
            "GET",
            f"{CDN_URL}/competitions/{COMPETITION}/market",
            authed=False,
            headers=CDN_HEADERS,
            params={"interval": "day", "includeValues": "true"},
        )

    # -- endpoints del barrido 2026-10-10 (references/endpoint_catalog.md) --

    def get_league_owners(self) -> Any:
        """Todos los jugadores con dueño en la liga: [{id, owner:{user, price, date, clause}}].
        `price` = lo que pagó el dueño actual; sin `price` = reparto inicial."""
        return self._request("GET", f"{BASE_URL}/owners/league/clause")

    def get_league_owner_ids(self) -> Any:
        """Solo los ids de los jugadores con dueño en la liga, sin decir de quién.
        Respaldo de `get_league_owners`: el 2026-10-16 `/owners/league/clause` devolvió
        `data: []` mientras este seguía dando los 111 ids."""
        return self._request("GET", f"{BASE_URL}/owners/league")

    def get_owner_history(self, slug: str) -> Any:
        """Historial de traspasos de un jugador dentro de la liga (amount, playerPrice, from, to)."""
        return self._request("GET", f"{BASE_URL}/owners/history/{_seg(slug)}")

    def get_league_report(self, report_type: str, mode: str = "total", param: str | None = None) -> Any:
        """Estadisticas de liga: rounds, roundPoints, month (param=YYYY-MM), standings, points,
        market, purchases, sales (param=clause|bid|loan|surprisePlayer|autoSale), summary."""
        params = {"mode": mode}
        if param:
            params["param"] = param
        return self._request(
            "GET", f"{BASE_URL}/league/{self.league_id}/report/{_seg(report_type)}", params=params
        )

    def get_my_finances(self) -> Any:
        """Saldo inicial, ingresos y gastos desglosados. Solo el propio usuario (rival -> 403)."""
        return self._request("GET", f"{BASE_URL}/user/{self.user_id}/finances")

    def get_offers_history(self, kind: str = "bids", limit: int = 50, offset: int = 0) -> Any:
        """Historial de tus pujas (`bids`) u ofertas recibidas (`offers`), con su estado."""
        return self._request(
            "GET", f"{BASE_URL}/offers", params={"type": kind, "limit": limit, "offset": offset}
        )

    def get_lined_up_by(self, player_id: int, round_id: int, user_ids: list[int]) -> Any:
        """Que managers de `user_ids` alinearon a `player_id` en la jornada `round_id`."""
        return self._request(
            "GET", f"{BASE_URL}/account/searchForLinedUpPlayer/{_seg(player_id)}",
            params={"round": round_id, "users": ",".join(map(str, user_ids))},
        )

    def get_round_stats(self, round_id: int | str) -> Any:
        """Once ideal y puntos medios concedidos por cada equipo real por posicion (`points[]`)."""
        return self._request(
            "GET", f"{CDN_URL}/rounds/{COMPETITION}/{_seg(round_id)}/stats",
            authed=False, headers=CDN_HEADERS, params={"score": "1", "lang": "es"},
        )

    def get_laliga_standings(self) -> Any:
        """Clasificacion real de LaLiga (`data.standings`)."""
        return self._request(
            "GET", f"{CDN_URL}/competitions/{COMPETITION}", authed=False, headers=CDN_HEADERS
        )

    def get_real_team(self, slug: str) -> Any:
        """Equipo real: partidos, plantilla y evolucion de valor (`teamValues`)."""
        return self._request(
            "GET", f"{CDN_URL}/teams/{COMPETITION}/{_seg(slug)}", authed=False, headers=CDN_HEADERS
        )

    def get_past_seasons(self) -> list:
        """Temporadas disponibles `[{id, name}]` ("2026" = 2025/26). Salen de la temporada actual."""
        data = self._request(
            "GET", f"{CDN_URL}/competitions/{COMPETITION}/season", authed=False,
            headers=CDN_HEADERS, params={"score": "1", "lang": "es"},
        )["data"]
        return [{"id": s.get("id"), "name": s.get("name")} for s in data.get("seasons") or []]

    def get_past_season(self, season_id: int | str) -> Any:
        """Temporada completa: `rounds` (resultados), `teams` (puntos por equipo casa/fuera),
        `lineups.ideal`, `topScorers`, `topGoalkeepers`. En temporadas pasadas `players` es null."""
        return self._request(
            "GET", f"{CDN_URL}/competitions/{COMPETITION}/season/{_seg(season_id)}", authed=False,
            headers=CDN_HEADERS, params={"score": "1", "lang": "es"},
        )


def _cli() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    cmd = sys.argv[1]
    args = sys.argv[2:]
    client = BiwengerClient()

    def need(n: int, usage: str) -> None:
        if len(args) < n:
            print(f"Uso: python biwenger_client.py {usage}")
            sys.exit(1)

    # --- lectura ---
    if cmd == "account":
        result = client.get_account()
    elif cmd == "league":
        result = client.get_league()
    elif cmd == "league-settings":
        result = client.get_league_settings()
    elif cmd == "home":
        result = client.get_home()
    elif cmd == "season":
        result = client.get_season_calendar()
    elif cmd == "board":
        offset = int(args[0]) if args else 0
        limit = int(args[1]) if len(args) > 1 else 8
        result = client.get_board_page(offset, limit)
    elif cmd == "round-league":
        need(1, "round-league <roundId>")
        result = client.get_round_league(int(args[0]))
    elif cmd == "team":
        result = client.get_my_team()
    elif cmd == "market":
        result = client.get_market()
    elif cmd == "market-evolution":
        result = client.get_market_evolution()
    elif cmd == "all-players":
        result = client.get_all_players()
    elif cmd == "player":
        need(1, "player <id_o_slug>")
        result = client.get_player(args[0])

    elif cmd == "owners":
        result = client.get_league_owners()
    elif cmd == "owners-ids":
        result = client.get_league_owner_ids()
    elif cmd == "owner-history":
        need(1, "owner-history <slug>")
        result = client.get_owner_history(args[0])
    elif cmd == "report":
        need(1, "report <type> [total|evolution] [param]")
        result = client.get_league_report(args[0], args[1] if len(args) > 1 else "total",
                                          args[2] if len(args) > 2 else None)
    elif cmd == "finances":
        result = client.get_my_finances()
    elif cmd == "offers-history":
        result = client.get_offers_history(args[0] if args else "bids",
                                           int(args[1]) if len(args) > 1 else 50,
                                           int(args[2]) if len(args) > 2 else 0)
    elif cmd == "lined-up":
        need(3, "lined-up <playerId> <roundId> <userId,userId,...>")
        result = client.get_lined_up_by(int(args[0]), int(args[1]), [int(x) for x in args[2].split(",")])
    elif cmd == "round-stats":
        need(1, "round-stats <roundId>")
        result = client.get_round_stats(args[0])
    elif cmd == "laliga-standings":
        result = client.get_laliga_standings()
    elif cmd == "real-team":
        need(1, "real-team <slug>")
        result = client.get_real_team(args[0])
    elif cmd == "past-season":
        result = client.get_past_season(args[0]) if args else client.get_past_seasons()

    # --- escritura (modifican la cuenta) ---
    elif cmd == "bid":
        need(2, "bid <playerId> <amount> [sellerUserId]")
        seller = int(args[2]) if len(args) > 2 else None
        result = client.bid(int(args[0]), int(args[1]), seller)
    elif cmd == "cancel-bid":
        need(1, "cancel-bid <offerId>")
        result = client.delete_offer(int(args[0]))
    elif cmd == "sell":
        need(2, "sell <playerId> <price>")
        result = client.put_player_on_market(int(args[0]), int(args[1]))
    elif cmd == "redeem-streak":
        result = client.redeem_daily_streak(int(args[0]) if args else None)
    elif cmd == "board-post":
        need(1, "board-post <mensaje> [titulo]")
        result = client.post_board(args[0], args[1] if len(args) > 1 else "")
    elif cmd == "board-delete":
        need(1, "board-delete <postId>   (postId = '<date>-<authorId>', ver board-mine)")
        result = client.delete_board_post(args[0])
    elif cmd == "board-mine":
        need(1, "board-mine <myUserId> [limit]")
        result = client.find_my_board_posts(int(args[0]), int(args[1]) if len(args) > 1 else 20)
    elif cmd == "chat-inbox":
        result = client.chat_inbox(int(args[0]) if args else 10)
    elif cmd == "chat-read":
        result = client.chat_read(int(args[0]) if args else None, int(args[1]) if len(args) > 1 else 20)
    elif cmd == "chat-send":
        need(1, "chat-send <mensaje> [toUserId]   (sin toUserId = chat de la liga, lo leen todos)")
        result = client.chat_send(args[0], int(args[1]) if len(args) > 1 and args[1] else None)
    elif cmd == "unsell":
        need(1, "unsell <playerId>")
        result = client.remove_player_from_market(int(args[0]))
    elif cmd == "respond-offer":
        need(2, "respond-offer <offerId> accept|reject")
        decision = args[1].lower()
        if decision not in ("accept", "reject"):
            print("La decision debe ser 'accept' o 'reject'")
            sys.exit(1)
        result = client.respond_offer(int(args[0]), decision == "accept")
    elif cmd == "lineup":
        # El capitan es OPCIONAL pero con cuidado: omitirlo BORRA el capitan que hubiera
        # (confirmado 2026-08-18). Reenviar el MISMO capitan que ya estaba es gratis;
        # solo cambiarlo cuesta 2 creditos (corregido 2026-09-15). Y guardar sin capitan
        # cuando NO habia ninguno tambien es gratis (confirmado por el usuario 2026-09-17),
        # que es lo que permite ajustar el once pronto y decidir el capitan al final.
        # Quien decide si se puede omitir es apply_plan.py, que sabe si hay capitan.
        need(2, "lineup <formation> <id,id,...> [captainId]")
        player_ids = [int(x) for x in args[1].split(",") if x.strip()]
        capitan = int(args[2]) if len(args) > 2 and args[2].strip() else None
        result = client.set_lineup(args[0], player_ids, capitan)

    else:
        print(f"Comando desconocido: {cmd}")
        print(__doc__)
        sys.exit(1)

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        _cli()
    except AvisoLegalNoAceptado as e:
        print(f"⛔ {e}", file=sys.stderr)
        sys.exit(3)
