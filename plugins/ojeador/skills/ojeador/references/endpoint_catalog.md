# Catálogo completo de endpoints de Biwenger (barrido 2026-10-10)

Sacado del código de la web oficial (bundle `cdn.biwenger.com/app/v631/es/app.js` + sus 30
módulos lazy). Cada llamada de la web tiene la forma `this.a.getPath("/ruta/{param}", {path,
query, body})` → `https://biwenger.as.com/api/v2/...` (con token), o `getProxyPath(...)` →
`https://cf.biwenger.com/api/v2/...` (CDN, sin token, con `CDN_HEADERS`). En total, **153
combinaciones método+ruta** (el barrido sacó 155, pero `/league/stats` y `/league/trophies`
resultaron ser rutas de páginas de la web, no endpoints de la API: corregido 2026-10-10).

Los GET se han probado en vivo contra la cuenta y la liga reales el 2026-10-10. Las escrituras
**no** se han probado (salvo el canje de racha): su body sale del código de la web, sin
verificar.

Leyenda: ✅ GET probado y funciona · ⚠️ GET probado con error · ✍️ escritura (no probada salvo
que se diga) · ⛔ no tocar nunca (admin de liga, pagos reales, borrar cuenta/liga; la regla del
usuario de 2026-09-15 prohíbe cambiar la configuración de la liga).

**Rehacer el barrido** (cuando Biwenger publique una versión nueva de la web, `v631` cambia):
descargar `https://cdn.biwenger.com/app/vNNN/es/app.js` (la versión sale del `index.html` de
`biwenger.as.com`), los `./*.js` que importa, y buscar con regex
`\.(get|post|put|delete)Path\("(/[^"]+)"`.

## ⭐ Lo más útil para la skill

1. **`GET /owners/league/clause` → todas las plantillas de la liga en una sola llamada.**
   Devuelve los 111 jugadores con dueño, cada uno con `owner.user`, `owner.price` (lo que pagó)
   y `owner.date` (cuándo lo compró). Sustituye a las 9 llamadas `GET /user/{id}` de
   `verify_state.py` y además da el **precio de compra** de cada jugador de cada rival.
   Jugadores sin `price` = reparto inicial.
   ⚠️ **2026-10-16 devolvió `data: []` (200)** con las 9 plantillas llenas, mientras
   `/owners/league` seguía dando los 111 ids. No se sabe si es temporal ni de qué depende:
   tratar una lista vacía como "sin dato". `verify_state.py` cae entonces a `owners-ids`.
2. **`GET /owners/history/{slug}`**: historial de traspasos de un jugador dentro de la liga
   (`amount` pagado, `playerPrice` de mercado ese día, `from`/`to`, fechas). Sirve para saber
   cuánto se pagó de verdad por un jugador concreto sin depender del tablón.
3. **`GET /league/{id}/report/{type}?mode=total|evolution[&param=]`**: estadísticas de la
   liga ya calculadas. Tipos válidos (de la web): `rounds` (jornadas ganadas + posición media),
   `roundPoints`, `month` (`param=YYYY-MM`), `standings` (posición media, liderato), `points`
   (media pts/jornada), `market` (nº operaciones), `purchases` y `sales` (desglose usuarios vs
   mercado; `param` = `clause|bid|loan|surprisePlayer|autoSale`), `summary` (resumen de 4).
   Otros tipos devuelven 500. **Son recuentos, no importes.**
4. **`GET /user/{id}/finances`**: `initialBalance`, ingresos (`purchase` = ventas, `bonus`,
   `rounds`), gastos y desglose de abonos (`bonusPoint`, `bonusFixed`, `bonusIdealLineup`,
   `bonusRoundMVP`). **Solo funciona con tu propio id: con un rival da 403.** Las cajas de los
   rivales siguen teniendo que reconstruirse con el ledger (`bid_budget_estimation.md`).
   Sirve para auto-validar ese ledger contra la cifra real propia.
5. **`GET /offers?type=bids|offers&limit&offset`**: historial paginado de tus pujas
   (`bids`) y de las ofertas recibidas (`offers`), con estado (`processed`, `waiting`…).
6. **`GET /account/searchForLinedUpPlayer/{playerId}?round=<id>&users=id,id,...`**: qué
   managers alinearon ese jugador en esa jornada.
7. **CDN `GET /rounds/la-liga/{roundId}/stats?score=1`**: once ideal de la jornada y
   `points[]` = **puntos medios que concede cada equipo real por posición**. Es un buen
   indicador de la dificultad del rival para la alineación.
8. **CDN `GET /competitions/la-liga`** (clasificación real de LaLiga), **`/teams/la-liga/{slug}`**
   (calendario, plantilla y valor del equipo) y **`/competitions/la-liga/availableVariables`**
   (las 39 fuentes de puntuación: `score1` AS, `score2` SofaScore, `score7`, `score8`).
9. Acciones masivas de mercado que la web ya tiene: `POST /market {type:"renew",price}`
   (renueva **todas** las ventas a la vez; `price` = `"salePrice"` (mantener el precio, la
   opción por defecto de la web), `"marketValue"`, `120`/`150`/`200` (% del valor) o
   `settings.maxPurchasePrice`; **no equivale a `relist.py`**, que solo renueva lo que caduca
   en 18h y uno a uno; sin probar: no se sabe si borra las ofertas vivas de los listados),
   `POST /market {type:"remove"}` (retirar todas),
   `POST /offers/remove` (retirar todas tus pujas), `POST /offers/rejectUnderVM` (rechazar
   todas las ofertas por debajo del valor de mercado) y contraoferta con
   `POST /offers {type:"counterOffer", to:<offerId>, amount}`.

10. **CDN `GET /competitions/la-liga/season/{seasonID}?score=1&lang=es`** (probado
   2026-10-10): temporadas anteriores completas. Los ids salen de `season.seasons[]`
   (`"2015"` = 2014/15 … `"2026"` = 2025/26, `"2027"` = la actual). Cliente: `past-season`
   (lista) / `past-season <id>`. Trae: `rounds[]` con todos los resultados (`games[].home/away`
   = `{id, score}`, sin nombre), `teams[]` (puntos del juego totales de cada equipo en casa y
   fuera: qué plantillas puntúan más), `lineups.ideal` (once ideal de la temporada con puntos),
   `topScorers` y `topGoalkeepers` (5 cada uno) y `stats` globales. **`players.mvp` y
   `players.profitable` vienen a `null` en temporadas pasadas**: solo se rellenan en la actual.

Errores encontrados al probar: `GET /account/devices` da 400 porque pide `type` y `token`
de un dispositivo de notificaciones push (interno, no aplica). `/league/stats` y
`/league/trophies` **no existen en la API**: son rutas de páginas de la web que la regex del
barrido capturó por error (por eso daban 400). `GET /news/all` solo funciona en
`biwenger.as.com` con token (en el CDN da 401). Los endpoints del CDN dan 403 si se mandan con
el `Authorization` de `biwenger.as.com`: hay que usar `authed=False` + `CDN_HEADERS`.

## Catálogo por área

### Cuenta

| Método | Path | Estado / uso | Módulo web |
|---|---|---|---|
| DELETE | `/account` | ⛔ borra la cuenta | settings |
| GET | `/account` | ✅ ya en cliente. `dailyStreak`, `credits`, `lastAccess` | main |
| PUT | `/account` | ✍️ datos personales de la cuenta | settings |
| POST | `/account/attribution` | interno (marketing) | main |
| GET | `/account/credits` | ✅ saldo de créditos (int) | main |
| POST | `/account/credits` | ✍️ `{action:"charge",reason,referenceID}` — gasta créditos | main |
| GET | `/account/credits/history` | ✅ `?limit&offset` → `[{date,reason,amount,reference}]` (p.ej. `captain` −2) | main |
| GET | `/account/credits/summary` | ✅ créditos ganados por motivo (`rewardedVideo`, `initial`, `promotion`…) | main |
| POST | `/account/dailyStreak/redeem` | ✍️ ✅ probado 2026-10-10. `{league}` → canjea 250.000 € | user |
| PUT | `/account/dailyStreak/update` | ⛔ solo admin de Biwenger (`{amount}`), no usar | admin |
| DELETE | `/account/devices` | interno (push) | main |
| GET | `/account/devices` | ⚠️ 400: pide `?type&token` de un dispositivo push (interno, no aplica) | main |
| POST | `/account/devices` | interno (push) | main |
| PUT | `/account/devices` | interno (push) | main |
| POST | `/account/question` | ✍️ responder/descartar mensajes in-app `{question,response}` | main,on-boarding |
| GET | `/account/searchForLinedUpPlayer/{playerID}` | ✅ `?round=<id>&users=id,id` → qué managers **alinearon** ese jugador en esa jornada | competition |
| GET | `/account/trophies/{accountID}` | ✅ palmarés por temporada/liga | stats |

### Manager

| Método | Path | Estado / uso | Módulo web |
|---|---|---|---|
| GET | `/user` | ✅ ya en cliente | main,market |
| POST | `/user` | unirse a liga | league-add |
| PUT | `/user` | ✍️ ya en cliente (alineación) | settings,user |
| DELETE | `/user/{id}` | ⛔ expulsar/abandonar liga | settings |
| GET | `/user/{id}` | ✅ plantilla de un rival `?fields=*,players(id,owner),lineup` — `owner.price` = precio que pagó | main |
| PUT | `/user/{id}` | admin (roles/trofeos) | settings,user |
| POST | `/user/{id}/fillLineup` | ✅ probado 2026-10-10 con body `{}`: **no guarda nada**, solo devuelve la alineación que sugiere Biwenger (formación, jugadores y capitán sugerido). En la práctica es una lectura | main |
| GET | `/user/{id}/finances` | ✅ solo **tu** id (rival → 403): `initialBalance`, ingresos/gastos desglosados, bonus por tipo | user |
| POST | `/user/{id}/restorePassword` | admin | settings |
| GET | `/user/{id}/roundLineup` | ✅ `?round=<id>` → `fillers` (sustitutos de jornada) | main |
| PUT | `/user/{id}/roundLineup` | ✍️ **función premium "Cambios en la alineación durante la jornada", se paga con créditos** (los mismos del capitán, que no se recargan). Dos formas: `{round,lineup}` o cambio de un jugador `{round,zone,lineupPosition,out,in,playingAs}`. No probar sin decisión expresa del usuario | main |
| GET | `/user/{id}/seasonSummary` | ✅ resumen de temporada: mejor jugador por posición, eventos, compras/ventas totales | on-boarding |
| GET | `/user/{id}/seasonSummary/{season}` | ✅ igual para una temporada anterior (`season` = id de `season.seasons[]`, p.ej. `2026`) | on-boarding |

### Liga

| Método | Path | Estado / uso | Módulo web |
|---|---|---|---|
| GET | `/home` | ✅ ya en cliente | main |
| GET | `/league` | ✅ ya en cliente | main |
| POST | `/league` | crear liga | league-add |
| POST | `/league/import` | importar liga | league-add |
| GET | `/league/official` | ✅ ligas oficiales disponibles | league-add |
| DELETE | `/league/{id}` | ⛔ | settings |
| GET | `/league/{id}` | ✅ igual que `/league` para otra liga | main |
| PUT | `/league/{id}` | ⛔ ajustes de liga — PROHIBIDO (regla del usuario 2026-09-15) | main |
| POST | `/league/{id}/activate` | reactivar liga | main |
| GET | `/league/{id}/board` | ✅ ya en cliente (`board`) | league-board |
| POST | `/league/{id}/board` | ✍️ publicar en el tablón `{title,content}` (texto plano; título opcional). En cliente (`board-post`) y en el ejecutor como `board_post`, siempre con `ok N`. **Probado en vivo 2026-10-22**: sale como "MENSAJE" con candado y papelera. **No hay menciones**: `@Nombre` queda como texto normal, sin color ni aviso al otro manager (el código de la web no tiene menciones de usuario en el tablón; las shortcodes `[button]`/`[followButtons]` son solo de los avisos de Biwenger). Para avisar a alguien de verdad haría falta el chat (`/messages/*`, servicio aparte, sin investigar) | league-board |
| DELETE | `/league/{id}/board/{postID}` | ✍️ borrar post. `postID` = `"{date}-{author.id}"` (los items no traen `id`). En cliente: `board-mine <miId>` + `board-delete <postID>` | league-board |
| PUT | `/league/{id}/board/{postID}` | ✍️ fijar post `{fixed}` | league-board |
| POST | `/league/{id}/bonus` | ⛔ admin: abonos manuales | settings |
| POST | `/league/{id}/clone` | ⛔ admin | league-add |
| PUT | `/league/{id}/points` | ⛔ admin: editar puntos | settings |
| GET | `/league/{id}/recoverUsers` | admin | settings |
| PUT | `/league/{id}/recoverUsers` | ⛔ admin | settings |
| GET | `/league/{id}/report/{type}` | ✅ **estadísticas de liga** — ver sección propia | league |
| PUT | `/league/{id}/reset` | ⛔ admin | settings |
| POST | `/league/{id}/transfer` | ⛔ admin: traspasos forzados | settings |

### Mercado

| Método | Path | Estado / uso | Módulo web |
|---|---|---|---|
| DELETE | `/market` | ✍️ ya en cliente. La web lo manda como `?player=<id>` en query | market |
| GET | `/market` | ✅ ya en cliente | main |
| POST | `/market` | ✍️ ya en cliente (vender). También `{type:"renew",price}` renueva **todas** tus ventas (`price`: `"salePrice"`, `"marketValue"`, `120`/`150`/`200` % o `maxPurchasePrice`; ver punto 9) y `{type:"remove"}` las retira todas | main,market |
| POST | `/market/bids` | ✍️/lectura `{player,user?}` → pujas visibles de un jugador (solo si `marketShowBids`, desactivado aquí) | main |
| POST | `/market/surprisePlayer` | ✍️ comprar "sobre" sorpresa `{type,funds:"balance"|"credits"}` | market |
| GET | `/offers` | ✅ **historial de tus pujas/ofertas** — `?type=bids|offers&limit&offset&sort&q&user` | market |
| POST | `/offers` | ✍️ ya en cliente. También contraoferta: `{type:"counterOffer",to:<offerId>,amount}`. La hace el **vendedor** sobre una oferta recibida: si el comprador la acepta, **es una venta**. Sin probar | market |
| POST | `/offers/reject` | ✍️ sin probar. Body `{offers:[id,...]}` rechaza esas. ⚠️ **Sin body rechaza TODAS las ofertas recibidas** (así lo usa la web en "rechazar todas"): mandar siempre la lista | main |
| POST | `/offers/rejectUnderVM` | ✍️ sin probar. Sin body: rechaza todas las recibidas por debajo del valor de mercado. Acepta también `{offers:[id,...]}` | main |
| POST | `/offers/remove` | ✅ probado 2026-10-10: **sin body** retira **todas** tus pujas abiertas (la web nunca manda selección). Respuesta vacía | main |
| DELETE | `/offers/{id}` | ✍️ ya en cliente | market |
| PUT | `/offers/{id}` | ✍️ ya en cliente (aceptar/rechazar con `{status}`). ✅ **Editar importe de tu puja probado 2026-10-10**: body completo como al crearla `{type:"purchase",amount,requestedPlayers[,to]}`; mantiene el mismo id. Útil para L19 (subir sin cancelar y repujar) | main,market |

### Propiedad de jugadores

| Método | Path | Estado / uso | Módulo web |
|---|---|---|---|
| GET | `/owners/history/{slug}` | ✅ historial de traspasos de un jugador **en tu liga** (`amount`, `playerPrice`, `from`, `to`, fechas) | competition,settings |
| GET | `/owners/league` | ✅ lista de ids de jugadores con dueño en la liga (CLI `owners-ids`; respaldo cuando `/clause` viene vacío) | competition,market |
| GET | `/owners/league/clause` | ✅ ⭐ **todas las plantillas de la liga en 1 llamada**: `[{id, owner:{user, price, date, clause}}]` | competition,market |
| GET | `/owners/player/{id}/clause` | cláusula (desactivadas en esta liga) | market |
| PUT | `/owners/player/{id}/clause` | ✍️ subir cláusula (desactivadas) | market |
| GET | `/owners/player/{slug}` | ✅ dueño actual de un jugador `{date, price, user}` | competition,settings |
| GET | `/owners/team/{slug}` | ✅ dueños en tu liga de los jugadores de un equipo real | competition |

### Jugadores

| Método | Path | Estado / uso | Módulo web |
|---|---|---|---|
| POST | `/players/favorites` | ✍️ marcar favorito `{player,type,config}`. La web solo lo activa si la liga es premium (`isPremium`), no oficial y con `settings.favoritesAllow`: **en la liga no está activo**, no se puede probar aquí | main |
| DELETE | `/players/favorites/{id}` | ✍️ | main |
| POST | `/players/find/{competition}` | búsqueda (usado al importar ligas) | league-add |
| GET | `/players/stats` | ✅ vacío sin parámetros (puntuación custom) | custom-score |
| POST | `/players/{competition}` | — | admin |
| GET | `/players/{competition}/inactive` | ✅ 2.294 jugadores que ya no están en LaLiga | competition,market |
| PUT | `/players/{competition}/{id}` | — | admin |
| GET | `/players/{competition}/{slug}` | ✅ ya en cliente (`player`) | main |

### Jornadas

| Método | Path | Estado / uso | Módulo web |
|---|---|---|---|
| GET | `/rounds/group/{groupID}/{roundID}` | — | league-group |
| GET | `/rounds/league` | ✅ jornada activa: standings con alineación de cada manager | main |
| GET | `/rounds/league/{roundID}` | ✅ ya en cliente (`round-league`) | main |
| GET | `/rounds/{competition}` | ✅ CDN — jornada actual con `mvp` e `idealLineup` | main |
| GET | `/rounds/{competition}/{roundID}` | ✅ CDN — `next` = próxima jornada con partidos | question |
| GET | `/rounds/{competition}/{roundID}/stats` | ✅ CDN — once ideal, puntos medios **concedidos por cada equipo por posición** (`points[]`), eventos | stats |

### LaLiga (CDN)

| Método | Path | Estado / uso | Módulo web |
|---|---|---|---|
| GET | `/competitions` | ✅ CDN — catálogo de deportes/competiciones | main |
| GET | `/competitions/{slug}` | ✅ CDN — info + **clasificación real de LaLiga** (`standings`) | competition |
| GET | `/competitions/{slug}/availableVariables` | ✅ CDN — 39 variables de puntuación (`score1` AS, `score2` SofaScore, `score7`, `score8`…) | custom-score |
| GET | `/competitions/{slug}/data` | ✅ ya en cliente (`all-players`) | main |
| GET | `/competitions/{slug}/market` | ✅ ya en cliente (`market-evolution`) | main |
| GET | `/competitions/{slug}/season` | ✅ ya en cliente (`season`); trae también `topScorers`, `topGoalkeepers`, `lineups` | main |
| GET | `/competitions/{slug}/season/{seasonID}` | ✅ CDN `?score=1&lang=es` — temporada anterior completa (ver punto 10) | main |
| GET | `/competitions/{slug}/templates` | admin | admin |
| GET | `/teams/{competition}/{slug}` | ✅ CDN — equipo real: partidos, plantilla, evolución de valor (`teamValues`) | main |

### Porras/retos/torneos

| Método | Path | Estado / uso | Módulo web |
|---|---|---|---|
| GET | `/challenges` | ✅ retos (vacío en esta liga) | challenges |
| POST | `/challenges` | — | challenges |
| DELETE | `/challenges/{id}` | — | challenges |
| PUT | `/challenges/{id}` | — | challenges |
| GET | `/polls` | ✅ porras/quinielas de la liga | question |
| POST | `/polls` | ✍️ crear | question |
| DELETE | `/polls/{id}` | ✍️ | question |
| GET | `/polls/{id}` | ✅ | main,question |
| POST | `/polls/{id}` | ✍️ votar porra | question |
| GET | `/tournaments` | ✅ (vacío) | tournaments |
| POST | `/tournaments` | — | tournaments |
| DELETE | `/tournaments/{id}` | — | tournaments |
| GET | `/tournaments/{id}` | — | tournaments |
| PUT | `/tournaments/{id}` | — | tournaments |
| PUT | `/tournaments/{id}/reset` | — | tournaments |

### Pagos/créditos

| Método | Path | Estado / uso | Módulo web |
|---|---|---|---|
| POST | `/purchases/coupon/{partner}` | — | league-add |
| GET | `/purchases/coupon/{partner}/{code}` | — | league-add |
| GET | `/purchases/credits/packs` | ✅ packs de créditos (dinero real) | main |
| GET | `/purchases/removeAds` | ✅ precio de quitar anuncios (CDN) / con token, hasta cuándo está pagado. Sin uso para la skill | main |
| GET | `/purchases/shop` | ✅ CDN — tienda de merchandising (15 productos). Sin uso para la skill | iap |
| POST | `/purchases/transaction` | ⛔ pagos reales | iap |
| PUT | `/purchases/transaction/{id}` | ⛔ pagos reales | iap |

### Autenticación

| Método | Path | Estado / uso | Módulo web |
|---|---|---|---|
| POST | `/auth/activate` | auth | main |
| POST | `/auth/login` | ✅ ya en cliente | main |
| POST | `/auth/otp` | auth | settings |
| POST | `/auth/recover` | auth | main |
| POST | `/auth/signup` | auth | main |

### Otros

| Método | Path | Estado / uso | Módulo web |
|---|---|---|---|
| POST | `/draft` | — | draft |
| DELETE | `/draft/{id}` | — | draft |
| GET | `/draft/{id}` | — | draft |
| POST | `/draft/{id}` | — | draft |
| GET | `/messages/auth-token` | ✅ token propio de Firebase para el chat (probado 2026-10-22, ver nota "Chat" abajo) | chat |
| POST | `/messages/block` | — | chat |
| POST | `/messages/markAsRead` | — | chat |
| POST | `/messages/notify` | — | chat |
| POST | `/messages/unblock` | — | chat |
| GET | `/news/all` | ✅ noticias `?players=id,id&limit` (necesita token) | main |
| GET | `/news/blog` | ✅ CDN (vacío) | main |
| GET | `/news/{id}` | ✅ CDN, **obligatorio** `?fields=*,players(id),teams(id)` (sin él da 500). El `id` sale de `/news/all` → `articles[]` | main |
| POST | `/tools/deepLink` | — | main |
| GET | `/tools/inAppMessage/{id}` | — | question |
| POST | `/tools/logError` | — | main |
| GET | `/tools/urlShortener/{slug}` | — | on-boarding |

### Grupos de ligas (no aplica)

| Método | Path | Estado / uso | Módulo web |
|---|---|---|---|
| POST | `/league/group` | — | league-group |
| GET | `/league/group/{id}` | — | league-group |
| PUT | `/league/group/{id}` | — | league-group |
| POST | `/league/group/{id}/add` | — | league-group |
| GET | `/league/group/{id}/admins` | — | league-group |
| POST | `/league/group/{id}/board` | — | league-group |
| POST | `/league/group/{id}/cloneSettings` | — | league-group |
| POST | `/league/group/{id}/finishPhase` | — | league-group |
| POST | `/league/group/{id}/kickOut` | — | league-group |
| GET | `/league/group/{id}/levelGraph` | — | league-group |
| POST | `/league/group/{id}/moveUser` | — | league-group |
| POST | `/league/group/{id}/poll` | — | league-group |
| POST | `/league/group/{id}/resetLeagues` | — | league-group |
| GET | `/league/group/{id}/tournaments` | — | league-group |

### Admin Biwenger

| Método | Path | Estado / uso | Módulo web |
|---|---|---|---|
| PUT | `/matches/{competition}/{gameID}` | — | admin |
| GET | `/ratings/match/{id}` | — | admin |
| POST | `/ratings/match/{id}` | — | admin |

## Chat (investigado 2026-10-22, solo lectura)

El chat **no va por la API de Biwenger**: es Firebase Firestore del proyecto `ideatic-comuniame`
(la clave web pública de Firebase de Biwenger no se incluye: ponla en `config.json` → `chat.firebase_api_key` si quieres usar el chat). Flujo, probado en vivo:

1. `GET /messages/auth-token` → `data.token` (custom token de Firebase). **Secreto: no imprimir.**
2. `POST https://identitytoolkit.googleapis.com/v1/accounts:signInWithCustomToken?key=<apiKey>`
   `{token, returnSecureToken: true}` con `Origin/Referer: https://biwenger.as.com` → `idToken` (200 OK).
3. Firestore REST `.../databases/(default)/documents/...` con `Authorization: Bearer <idToken>`.

Esquema (del módulo `chat` de la web):
- `accounts/{accountId}` → `{channels: {<canalId>: {name, read, blocked?, deleted?}}}`. Mi `accountId`
  es 7654321 (≠ user id 11111111). Hoy da **404**: nunca he usado el chat.
- Canal de liga: `channels/l-{league.settings.secret}`. `secret` solo sale pidiendo
  `GET /league/{id}?fields=*,settings,group`. **Es el código de invitación de la liga: no imprimirlo.**
  En la liga da **404**: nadie ha escrito nunca en el chat de la liga.
- Privado: `channels/u-{idMenor}-{idMayor}` (user ids de la liga). Solo entre managers de una liga común.
- Doc de canal: `{createdAt, last (serverTimestamp), messages: [{uid, content, date(ms), type?, replyTo?}],
  subscribers? ([accountId, accountId] en privados)}`. `uid` = mi user id en canal de liga; en privado,
  la posición (0/1) de mi id dentro de `u-a-b`.
- Enviar = `messages: arrayUnion(msg)` + `last: serverTimestamp()` sobre el doc del canal (si no existe,
  crearlo, y en privado añadir el canal a `accounts/{ambos}.channels` con `{name, read}`).
- **Aviso push**: lo pide la web aparte, `POST /messages/notify {entity: "user"|"league", id: <userId o
  leagueId destino>, from: <mi userId>}` (la web lo limita a 1 cada 10 min por canal).
- `POST /messages/markAsRead`, `/messages/block|unblock {entity, id}`.

