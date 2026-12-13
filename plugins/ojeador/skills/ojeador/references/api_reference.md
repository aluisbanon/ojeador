# API no oficial de Biwenger — referencia de endpoints

Biwenger no publica una API oficial. Todo lo de aquí viene de: (a) inspeccionar el
comportamiento real de `biwenger.as.com` con las credenciales del usuario (verificado el
2026-08-13, cuenta `tu@email`, liga la liga id `1234567`), y (b) el código
fuente de proyectos de terceros que ya hicieron ingeniería inversa de esta API:
[pablopb3/biwenger-api](https://github.com/pablopb3/biwenger-api) (Go) y
[jbujalance/biwenger-java-api](https://github.com/jbujalance/biwenger-java-api) (Java).
`angelmohi/biw-api` mencionado originalmente no existe / no es público (404).

El cliente Python de `scripts/biwenger_client.py` implementa todo lo de aquí — es la fuente
de la verdad ejecutable. Este documento explica el *por qué* de cada endpoint y sus
peculiaridades, para poder depurarlo o ampliarlo sin volver a redescubrir todo desde cero.

**Nota de estabilidad:** es una API no documentada y puede cambiar sin aviso. Los ejemplos de
petición confirmados debajo se verificaron el 2026-08-13; si algo empieza a devolver 400/403
sin haber cambiado el código, lo primero es sospechar de la API, no del cliente.

> **Barrido completo (2026-10-10):** `references/endpoint_catalog.md` lista los 155
> endpoints que usa la web oficial, con estado probado/no probado y los más útiles destacados
> (todas las plantillas de la liga con precio pagado en 1 llamada, historial de traspasos por
> jugador, estadísticas de liga, finanzas propias). Mira ahí antes de investigar con Chrome.

## Dos hosts distintos

| Host | Requiere token | Para qué |
|------|-----------------|----------|
| `biwenger.as.com/api/v2` | Sí (`Authorization: Bearer`) | Todo lo específico de tu cuenta y tu liga: login, plantilla, mercado de tu liga, ofertas, alineación. |
| `cf.biwenger.com/api/v2` | No, pero requiere headers de navegador | Base de datos global de jugadores/competición (LaLiga): ficha de jugador, listado completo, evolución de mercado agregada. Va detrás de Cloudflare. |

## Autenticación (`biwenger.as.com`)

```
POST /api/v2/auth/login
Body: {"email": "...", "password": "..."}
→ {"token": "<jwt-like string>"}
```

- Requiere que la cuenta tenga **contraseña nativa** configurada en Biwenger. Las cuentas
  logueadas solo por Facebook/Google no tienen password propio hasta que el usuario lo
  establece en Ajustes → Seguridad.
- El token se manda en todas las peticiones siguientes como `Authorization: Bearer <token>`.
- No hay endpoint de refresh conocido — cuando el token caduca, las peticiones devuelven
  `401` y hay que volver a hacer login con email+password. El cliente Python hace esto
  automáticamente (ver "Renovación automática" abajo).

### Descubrir `userId` y `leagueId` sin usar el navegador

Los proyectos de terceros piden capturar `x-user`/`x-league`/`x-version` a mano desde las
DevTools del navegador. **No hace falta**: justo después de login, un `GET /api/v2/account`
devuelve la lista de ligas del usuario, y cada liga trae `user.id` (tu id de manager en esa
liga) y `id` (el id de la liga). El cliente hace esto automáticamente en `login()` y cachea
ambos valores.

```
GET /api/v2/account
Headers: Authorization: Bearer <token>
→ data.leagues[]: { id (=leagueId), name, user: { id (=userId), balance, ... } }
```

Para esta cuenta: `leagueId=1234567` (la liga), `userId=11111111` ("Mi Equipo").
Si en el futuro el usuario está en varias ligas de Biwenger, `BiwengerClient(league_id=...)`
permite fijar cuál usar explícitamente.

### Headers en peticiones autenticadas

```
Authorization: Bearer <token>
X-League: <leagueId>      (para peticiones que dependen de la liga activa)
X-User: <userId>
X-Lang: es
Content-Type: application/json
```

## Endpoints de cuenta/liga (`biwenger.as.com`, requieren token)

| Método | Path | Para qué | Notas |
|--------|------|----------|-------|
| GET | `/api/v2/account` | Perfil + lista de ligas del usuario | Fuente de `userId`/`leagueId`. Incluye datos sensibles (email, teléfono) — no volcar tal cual al usuario sin motivo. |
| GET | `/api/v2/league?fields=*,standings,group&include=all` | Clasificación de la liga: puntos, posición, valor de plantilla de cada manager | `standings[]` trae `id` (userId del rival), `name`, `points`, `teamValue`, `teamValueInc`, `position`. **No trae la plantilla de cada rival** — para eso hace falta `/api/v2/user/{id}` (ver abajo, no confirmado con datos reales todavía). |
| GET | `/api/v2/home` | Feed de la liga: tablón (`board`) con altas/bajas de jugadores del mundo real, entradas de usuarios nuevos, y próximos eventos (inicio de jornada) | `data.league.board[]` con `type: "playerMovements"` es útil para detectar lesiones/vueltas recientes de jugadores, pero **no es el tablón de fichajes entre managers** (eso es el market/offers, ver abajo). |
| GET | `/api/v2/user?fields=*,lineup(type,playersID,captain),players(*,fitness,team,owner),market(*,-userID),offers,-trophies` | Tu plantilla completa: jugadores propios (con precio de compra en `owner`), alineación actual (incluido capitán), tus jugadores en venta, ofertas | Este es el endpoint "mi equipo". **`captain` no aparece si no lo pides explícitamente en `fields`** — con solo `lineup(type,playersID)` el campo ni se muestra ni sale como `null`; hay que pedir `lineup(type,playersID,captain)` para verlo. |
| PUT | `/api/v2/user?fields=*` | Cambiar tu alineación **y designar capitán** | Body: `{"lineup": {"type": "4-3-3", "playersID": [...], "captain": <playerId>}}`. Confirmado y probado el 2026-08-14: el capitán se guarda de verdad, la respuesta lo devuelve como `"captain": {"id": <playerId>}`. Coherente con `lineupCaptain: true` en `league.settings` (ver más abajo). Igual que con `lineup`, hay que pedir `lineup(...,captain)` en el `fields` de la query para que la respuesta lo confirme — si no, la petición puede haber funcionado igualmente pero no lo verás en la respuesta. **⚠️ Coste en créditos — CORREGIDO 2026-09-15, la versión anterior de esta nota era errónea:**
el cargo de 2 créditos **NO es por incluir `captain_id`, es por CAMBIAR de capitán**.
Comprobado con pruebas aisladas contando créditos antes/después:
- Guardar con el **mismo** capitán que ya estaba puesto → **0 créditos** (12→12).
- Guardar **sin** la clave `captain` → **0 créditos**, pero **borra el capitán** por completo
  (el campo desaparece de la respuesta; esto sí sigue siendo cierto).
- Guardar el once **sin capitán cuando no había ninguno** → **0 créditos** (confirmado por el
  usuario 2026-09-17). Es lo que permite ajustar el once desde el arranque de la jornada
  anterior y dejar la decisión del capitán para el final sin coste intermedio.
- Guardar con un capitán **distinto**, incluida la transición "sin capitán" → alguien →
  **2 créditos**.

**Por qué la nota anterior decía lo contrario:** las pruebas de 2026-08-16/18 y una del
2026-09-15 concluyeron "cobra aunque el capitán no cambie", pero la secuencia usada era
guardar primero SIN `captain_id` (lo que borra el capitán) y luego CON él — así que el segundo
guardado sí era un cambio real `null` → `id` y el cargo era correcto. La prueba limpia (capitán
ya puesto, se reenvía el mismo, sin borrado intermedio) da 0 créditos.

**DÓNDE mirar el capitán según la jornada (error real del 2026-09-18, leer esto antes de
concluir que falta capitán):**

| Qué quieres saber | Dónde está | Qué NO sirve |
|---|---|---|
| Capitán de la jornada EN CURSO | `round-league` de la ronda `active` → `standings[].lineup.captain` | `team.lineup.captain`, que ya está a `null` |
| Capitán de la PRÓXIMA jornada | `team.lineup.captain` (el objeto en vivo) | — |

Al arrancar una jornada, Biwenger **congela** la alineación y el capitán dentro de la ronda y
**resetea el objeto en vivo a `null`**, listo para la siguiente. Los dos estados coexisten y
dicen cosas distintas. El 2026-09-18 di por perdido el doblaje de J7 leyendo el objeto en vivo,
cuando la ronda 4905 tenía a Raphinha guardado correctamente (`count: true`, 11 jugadores).

Consecuencia práctica: **`team.lineup.captain == null` NO significa "se perdió el capitán"**.
Significa "aún no hay capitán para la próxima". Si hay una jornada en curso, comprueba siempre
la ronda antes de alarmarte o de gastar 2 créditos re-fijando lo que ya está puesto.

**El capitán NO se hereda entre jornadas** (regla de la liga, confirmada por el usuario
2026-09-17). Cada jornada nueva arranca **sin capitán** y hay que volver a fijarlo — incluidas
las jornadas extra por partido aplazado. Encontrar `lineup.captain: null` al empezar jornada es
el estado normal, no un borrado accidental.

**La ventana de edición se abre en cuanto arranca la jornada anterior**: desde ese momento se
puede cambiar el once y queda guardado para la jornada siguiente. Eso separa dos decisiones con
criterios opuestos:
- **El once, pronto**: reenviar el capitán existente sale a 0 créditos, así que se puede
  reajustar tantas veces como haga falta.
- **El capitán, a última hora** (recomendación del usuario): puede aparecer un candidato mejor
  o lesionarse el previsto, y como cambiarlo cuesta otros 2 créditos, decidir pronto y
  rectificar cuesta el doble. Fijarlo con días de antelación no aporta nada.

Confirmado además desde el lado de la app con Claude in Chrome (2026-09-15): dos guardados
reales consecutivos desde la interfaz sin cambiar capitán → 12→12→12 créditos, y el código del
bundle (`serializeLineup()` + `confirmSpending()`) muestra la comprobación explícita
`if (newCaptainId && (!oldCaptain || newCaptainId != oldCaptain.id))` — solo entonces se pide
confirmación de gasto. El body de la app es idéntico al nuestro, con `captain` como **entero
plano** (`"captain": 31027`), no `{"id": 31027}`, y añade `reservesID`. URL real:
`PUT /api/v2/user?fields=*,lineup(date)`.

**Consecuencia práctica (importante, invierte la recomendación anterior):** editar la
alineación es **gratis tantas veces como haga falta**, siempre que se reenvíe el capitán actual
sin cambiarlo. Solo hay que "pagar" cuando de verdad se quiere otro capitán. Cualquier
automatismo que rellene huecos debe: leer el capitán actual fresco, incluirlo tal cual en el
PUT, y así operar sin coste. |
| GET | `/api/v2/market` | Mercado de tu liga: jugadores en venta por otros managers, ofertas recibidas, tu balance y puja máxima permitida | `data.sales[]`: `{player: {id}, price, user}` — `user: null` cuando el vendedor es la propia liga (jugador sin dueño), no un manager. `data.status`: `{balance, maximumBid}`. `data.offers[]`: **tus propias pujas pendientes** (ver sección "Visibilidad de pujas" abajo) — `{id, amount, created, until, status, type, from, to, requestedPlayers}`. |
| POST | `/api/v2/market` | Poner un jugador tuyo a la venta | Body correcto y confirmado en vivo 2026-08-16: `{"player": <playerId>, "price": <importe absoluto, entero>}`. **Corrige la doc anterior** (`{"type":"team","price":"100"}`, tomada sin verificar de un proyecto de terceros con bugs) — ese body no incluye ningún identificador de jugador y provoca un `400 "User market size exhausted"` engañoso (parece un error de cupo de 5, pero en realidad es un fallo de payload: la petición nunca llega a identificar qué jugador vender). El precio debe ser `>=` al valor de mercado actual del jugador (`400 "Low sell price"` si no). Respuesta de éxito: `204` sin contenido. |
| POST | `/api/v2/offers` | Pujar por un jugador (a sobre cerrado, con o sin dueño) | Body: `{"type": "purchase", "amount": <precio>, "requestedPlayers": [<playerId>]}`, más `"to": <userId del vendedor>` **solo si el jugador tiene dueño**. **Bug real confirmado y corregido 2026-09-10:** para un jugador libre (`sales[].user` es `null`), `resolve_seller()` devolvía `0` en vez de `None`, y `place_offer()` mandaba `"to": 0` en el body — Biwenger rechaza la petición con eso (3 pujas reales fallidas el mismo día antes de arreglarlo). La clave `"to"` tiene que estar **ausente del todo** cuando no hay vendedor, no `0` ni `null`. Verificado con una puja real sobre un jugador libre tras el fix: `200` con `{"toID": 0, "id": ..., "status": "waiting", ...}` — cancelada acto seguido con `DELETE /offers/{id}` para no dejar nada comprometido. **Suelo Y techo de precio, CONFIRMADO de forma aislada 2026-09-11** (con el bug del `"to":0` ya arreglado, variando solo el importe): Biwenger valida el rango del `amount` server-side y devuelve `400` con un mensaje explícito si se sale — probado con una puja de 100.000€ sobre un jugador libre listado a 150.000€: `{"status":400,"message":"Invalid amount","userMessage":"¡La oferta no puede ser inferior a 150.000 € ni superior a 18.773.686 €!","meta":100000}`. Es decir: **`suelo <= amount <= tu maximumBid`**, sin excepción. Consecuencia importante: si el suelo de un jugador ya supera tu `maximumBid`, **es matemáticamente imposible pujar por él** — no hay "puja mínima" posible, el rango válido está invertido. No es un problema de competencia con otros managers, es un muro duro del propio juego.

**⚠️ El "suelo" no es el mismo número siempre (explicado por el usuario 2026-09-11, pendiente de una prueba real aislada por tipo):**
- **Jugador libre**: suelo = precio del listado (`sales[].price`), que se fija en el momento de publicarse y **no se mueve** mientras el jugador siga en venta (hasta 48h / 2 cortes de las 07:00, luego desaparece) — aunque el valor de mercado real del jugador seguiría cambiando día a día si no estuviera listado.
- **Jugador de otro manager**: suelo = el **valor de mercado actual** del jugador ese día (`player.price`, vía `GET /player/{id}`), no necesariamente el precio que pida el vendedor — se puede ofertar por debajo de su pedido, nunca por debajo del valor de mercado vivo.

Metodología completa y las implicaciones de calcular una puja con esto en `bid_budget_estimation.md`. |
| PUT | `/api/v2/offers/{offerId}` | Aceptar/rechazar una oferta recibida | Body: `{"status": "accepted"}` o `{"status": "rejected"}` |
| DELETE | `/api/v2/market` | Retirar un jugador propio de la venta (anular el listado) | Body: `{"player": <playerId>}`. Confirmado y probado el 2026-08-20: responde `204` sin contenido y el jugador desaparece de `market[]`. **Ojo con la forma de la URL**: `DELETE /api/v2/market/{playerId}` (id en la ruta) devuelve `404` — el id va en el body, igual que al listar. Funciona también sobre listados ya `expired`. No consume créditos. **Las ofertas automáticas ya generadas siguen apareciendo en `offers[]` tras anular el listado** — no se borran solas al instante; presumiblemente caducan, pero se pueden rechazar explícitamente con `PUT /offers/{id}` si se quiere dejar limpio. |
| DELETE | `/api/v2/offers/{offerId}` | Retirar una puja propia todavía pendiente (`status: "waiting"`) | Confirmado y probado el 2026-08-14: responde `200` con body `null` (sin contenido). Verificado retirando una puja real y comprobando que desaparece de `market.data.offers[]`. No consumió créditos (`account.credits` igual antes/después). |

### Límite de 5 jugadores en venta simultáneos, independiente del límite de pujas

Confirmado por el usuario 2026-08-16 y verificado en vivo: el límite real es **máximo 5
jugadores propios listados en venta a la vez** (`GET /user` → `data.market[]`), y es un
**contador independiente** del límite de pujas de compra abiertas (`POST /offers`) — no
comparten cupo. La sospecha inicial de que ambos compartían un cupo combinado de 5 era
incorrecta: fue un diagnóstico erróneo causado por el bug de payload de arriba (el `400
"User market size exhausted"` saltaba con solo 1 venta real activa, mucho antes del límite
real de 5, precisamente porque el body no identificaba ningún jugador). Con el body corregido
(`{"player": id, "price": importe}`), listar hasta 5 jugadores funciona con normalidad aunque
haya pujas de compra abiertas en paralelo — probado con 2 ventas + 4 pujas simultáneas sin
error.

### Pendiente de confirmar con datos reales

- ~~**Plantilla de un rival concreto**~~ **Confirmado y funciona** (2026-08-13):
  `GET /api/v2/user/{rivalUserId}?fields=*,lineup,players,market,offers` con el mismo header
  `X-League` que usas para tu propia cuenta. Devuelve `name, role, icon, points, joinDate,
  lastAccess, id, market[], players[] (solo {id}, sin precio de compra), offers[]`. **No
  devuelve `lineup` ni `balance` ni `status`** aunque se pidan explícitamente en `fields` — el
  servidor los omite del todo (no aparecen ni como `null`) para cuentas que no son la tuya,
  coherente con `balance: "hidden"`. Usar esto para el flujo 5 ("medir a un rival") en vez de
  navegador.
- ~~**Tablón de transacciones entre managers**~~ **Confirmado con datos reales** (primer cierre
  de la liga, 2026-08-14, ~07:06): `home.board` gana dos tipos de entrada nuevos en cuanto se
  resuelve un cierre con movimiento:
  - **`type: "market"`** — compras resueltas de jugadores libres (sin dueño). Una entrada por
    cierre con `content[]` = lista de `{player, to: {id, name, icon} (comprador), amount}`.
    **Confirma la regla del usuario**: solo aparece el comprador ganador y el importe pagado,
    nunca las pujas perdedoras de los demás. Ejemplo real:
    ```json
    {"type": "market", "date": 1786683972, "content": [
      {"player": 34127, "to": {"id": 88888888, "name": "Rival G"}, "amount": 1008000}
    ]}
    ```
  - **`type: "transfer"`** — ventas resueltas de jugadores que SÍ tenían dueño (uno de tus
    propios jugadores puestos a la venta, comprados por el mercado o por otro manager).
    `content[]` = lista de `{player, from: {id, name, icon} (vendedor), amount}` — aquí el
    ausente es `to` en vez de `from` (el comprador no se identifica en esta entrada, solo el
    vendedor y el importe recibido). Ejemplo real:
    ```json
    {"type": "transfer", "date": 1786685654, "content": [
      {"player": 27625, "from": {"id": 88888888, "name": "Rival G"}, "amount": 153900}
    ]}
    ```
  - Ambos tipos son justo lo necesario para reconstruir caja de rival según
    `bid_budget_estimation.md`: suma `amount` de las entradas `transfer` donde el rival es
    `from` (ingreso), resta `amount` de las entradas `market` donde el rival es `to` (gasto).
  - **Ingreso por jornada — confirmado por el usuario 2026-08-17** (no visible vía API, lo
    consultó en los ajustes de administración de la liga; el `type` real de la entrada del
    tablón cuando se pague sigue sin observarse, documentar en cuanto se vea):
    - **Abono fijo por jornada finalizada: 500.000€** (por manager, una vez por jornada,
      independiente de los puntos).
    - **Abono por punto conseguido: 50.000€/punto**, sobre el total de puntos del manager esa
      jornada (no confirmado si el x2 del capitán se aplica antes o después de este cálculo).
    - **Extra — jugador en el Once Ideal de la jornada: +300.000€** por cada jugador propio
      incluido en el once ideal real de esa jornada.
    - **Extra — alinear al MVP de la jornada: +500.000€** — solo cuenta si el MVP estaba en
      TU once titular, no basta con poseerlo.
    - Fórmula estimada: `ingreso ≈ 500.000 + (puntos_totales × 50.000) + (300.000 ×
      jugadores_en_once_ideal) + (500.000 si MVP alineado)`. Sigue siendo una **estimación
      mínima**: la API no expone el bonus de Superpica (+3 pts/jugador, ver sección de abajo)
      ni si un jugador propio entró en el once ideal o fue MVP — esos datos solo se ven en la
      app.
- **Oferta automática del mercado cuando nadie puja**: confirmada con datos reales el mismo
  cierre. Cuando ninguna puja externa llega a un jugador que TÚ tienes puesto a la venta, te
  aparece una entrada en tu propio `market.data.offers[]` (o `/user` → `offers[]`) con
  `"from": null` (no viene de un manager, viene del propio motor del mercado) y
  `"to": {tu id}`, importe dentro de aprox. ±5-8% del precio listado, `status: "waiting"` — hay
  que aceptarla/rechazarla como cualquier otra oferta vía `PUT /offers/{id}`, no se ejecuta
  sola. Ejemplo real: jugador listado a 550.000€, oferta automática de 506.700€ (`from: null`).
- **Mecánica de cierre diario de pujas (07:00)**: regla del juego confirmada por el usuario, y
  desde el 2026-08-13 **también confirmada empíricamente en la API**: una puja real colocada
  por el usuario a las 20:53 tenía `until: 1786683600` → `2026-08-14 07:00:00` exacto (ver
  sección "Visibilidad de pujas" abajo). Las ventas propias (`data.market[]` en `/user`) usan
  en cambio una ventana de ~48h desde el momento de publicarlas, no necesariamente atada al
  mismo corte de las 07:00 — no se ha confirmado todavía si eso significa que una venta puede
  resolverse en más de un corte diario o si solo expira el listado tras 48h sin comprador.

## Visibilidad de pujas (`bids`) — solo las tuyas, nunca las de otros managers

**Nota de vocabulario (2026-08-13):** el modelo de datos de Biwenger no tiene un objeto "Bid"
separado — una puja es un `Offer` con `type: "purchase"`. La palabra "bids" solo existe como
**contador derivado**, no como estructura de datos propia; para leer el contenido real de una
puja hay que mirar el array `offers[]`, no buscar la palabra "bid" literal en la respuesta.

Comprobado el 2026-08-13 con pujas reales del usuario ya colocadas en el juego (no desde este
cliente): existen dos sitios donde la API expone pujas, y ambos **solo muestran tus propias
pujas pendientes**, nunca las de otros managers sobre el mismo jugador — coherente con
`marketShowBids: false`.

- `GET /api/v2/account` (o `/home`) → `data.leagues[].user.status` = `{"offers": N, "bids": M}`
  — dos contadores, no uno. Ejemplo real: `{"offers": 0, "bids": 2}`. Por los datos cruzados
  abajo, la lectura más probable es: **`bids`** = cuántas entradas de `offers[]` tienen
  `from.id == tu userId` (pujas que **tú has enviado**, lo que coloquialmente llamamos "puja");
  **`offers`** = cuántas tienen `to.id == tu userId` (ofertas de compra que **otros te han
  enviado** sobre tus propios jugadores, pendientes de que aceptes/rechaces vía
  `PUT /offers/{id}`). No confirmado al 100% porque el usuario no tiene ninguna oferta recibida
  todavía (`offers: 0`) para verlo con `to` poblado — si en el futuro recibe una, confirmar que
  aparece en `offers[]` con `to.id == su userId` y actualizar esta nota.
- `GET /api/v2/market` → `data.offers[]`: el array real y completo — mezcla ambas direcciones
  (enviadas y recibidas), distinguibles solo por `from`/`to`. Ejemplo real observado (una puja
  **enviada** por el usuario, `from` = él mismo):
  ```json
  {
    "id": 11111111, "amount": 700000, "created": 1786647222, "until": 1786683600,
    "status": "waiting", "type": "purchase", "from": {"id": 11111111, "name": "Mi Equipo"},
    "to": null, "requestedPlayers": [34127]
  }
  ```
  `to: null` cuando la puja es sobre un jugador libre (sin dueño); tendría el `id` del manager
  vendedor si fuera una puja sobre un jugador con dueño.
  - **Ojo con la documentación de terceros**: pablopb3/biwenger-api llama a este mismo array
    `GetReceivedOffers` en su código, asumiendo que siempre representa la dirección "entrada".
    Con datos reales de esta cuenta se ve que es incompleto — el array mezcla ambas
    direcciones. Filtrar siempre por `from`/`to` en vez de asumir el nombre del método de un
    proyecto de terceros.
- **No existe ningún campo observado** (ni en `sales[]`, ni en la ficha de jugador, ni en
  ningún otro endpoint probado, con o sin `fields=*` explícito) que muestre el número de pujas
  de otros managers sobre un jugador del mercado, ni su importe — respuesta directa a "¿se
  puede comprobar si hay pujas de otros en un jugador del mercado?": **no, la API no expone eso
  a nivel de jugador**, por diseño de la liga (`marketShowBids: false`).
- **Comprobado también a nivel de manager rival** (2026-08-13/14, vía
  `GET /api/v2/user/{rivalId}?fields=*,offers,market`, censo completo de los **8 rivales** de
  la liga): el campo `offers[]` de un rival **sí se devuelve** (a diferencia de
  `balance`/`status`, que se omiten del todo). Como referencia cruzada de que el endpoint no
  devuelve listas vacías genéricas por privacidad: el campo `market[]` de los rivales con
  ventas conocidas (Rival G, Rival E, y luego Rival A) sí devolvió sus
  ventas reales y verificables.
  - **Intento fallido de confirmación definitiva (2026-08-14):** Rival G ganó 3 pujas
    reales (Peque, Mendy, Guridi) que se resolvieron en el cierre de las 07:00 del 14 de
    agosto. Mi última comprobación de su `offers[]` **antes** de ese cierre fue a las 01:15:46
    (salió vacío); no volví a comprobar hasta después de la resolución (07:06:12), momento en
    el que sus pujas ganadoras ya habían pasado de "pendientes" a compra completada (visible
    solo vía `home.board`, no vía `offers[]`). **No pillé la ventana en la que su puja estaba
    realmente pendiente** — así que esto NO confirma ni desmiente si el campo es fiable para
    rivales. Sigue exactamente igual de abierto que antes: podría ser un dato real que
    simplemente no comprobé a tiempo, o podría estar oculto por diseño incluso durante la
    ventana de espera. Confirmarlo de verdad requeriría comprobar `offers[]` de un rival justo
    después de que coloque una puja y antes del siguiente cierre — no algo garantizable sin
    vigilancia casi continua entre cierres.
  - Lo único reconstruible indirectamente después de que una puja se resuelva es, vía el
    tablón (`home.board`), el importe que pagó el comprador ganador — ver más abajo.
## Suplentes (`reservesID`): existen en la estructura pero están bloqueados (2026-09-15)

La alineación tiene **4 slots de suplentes** (`lineup.reservesID` / `lineup.reserves`, ambos
`[null, null, null, null]`), pero la liga los tiene desactivados
(`settings.lineupReserves: false`). Probado si se podían forzar por API con dos formatos:

- `reservesID: [31228]` → `200`, **ignorado en silencio**
- `reservesID: [31228, null, null, null]` (respetando los 4 slots) → `200`, **ignorado también**

En ambos casos el servidor acepta la petición sin error y deja los 4 slots en `null`. Es una
restricción del servidor según el ajuste de liga, no un problema de formato — **no hay forma
de sortearlo desde el cliente**. (La app manda `reservesID: []` siempre en su
`serializeLineup()`, coherente con esto.)

Consecuencia práctica: no se puede usar el banquillo como red de seguridad ante bajas en esta
liga. La única protección contra huecos en el once es rellenarlos activamente
(`scripts/autofill_lineup.py`). **Y la vía de activar el ajuste queda descartada por regla del
usuario: nunca se toca la configuración de la liga (ver SKILL.md).**

## Reglas de la liga confirmadas vía `GET /api/v2/account` → `data.leagues[].settings`

Verificado en vivo contra la liga el 2026-08-13 (no una respuesta de ejemplo de terceros):

```json
{
  "privacy": "private",
  "superPicaExtraPoints": true,
  "clause": "disabled",
  "balance": "hidden",
  "marketShowBids": false,
  "loans": "disabled",
  "maxPurchasePrice": 0,
  "auctions": false,
  "lineupCaptain": true,
  "customScore": ""
}
```

Lecturas relevantes para el resto de la skill:

- **`balance: "hidden"`** — confirma por qué el saldo en efectivo de los rivales no es legible
  directamente vía API y hay que reconstruirlo con el tablón (ver
  `bid_budget_estimation.md`).
- **`clause: "disabled"`** — **no hay cláusulas de rescisión en esta liga.** Ignorar cualquier
  análisis o recomendación que asuma cláusulas — no aplica aquí.
- **`marketShowBids: false`** — confirma la mecánica de puja a sobre cerrado (no ves las pujas
  de los demás) que describió el usuario.
- **`loans: "disabled"`** — no hay cesiones de jugadores.
- **`customScore: ""`** (vacío) — el sistema de puntuación **no** es una fórmula totalmente a
  medida importada por la liga; usa uno de los presets de Biwenger (`scoreID: 1`) con al menos
  un modificador activado encima: **`superPicaExtraPoints: true`** (puntos extra en la
  "Superpica", modo de puntuación específico de Biwenger — confirmar con el usuario o
  documentación de Biwenger qué mecánica exacta añade antes de asumir su efecto en un cálculo
  de puntos). Esto acota (no resuelve del todo) la pregunta abierta sobre si `scoreID: 1` es el
  estándar de Biwenger: es un preset base + un modificador conocido, no una fórmula opaca.
- **`auctions: false`** — esto es una función distinta de Biwenger (subastas en vivo
  programadas); que esté desactivada no contradice la mecánica de cierre diario a las 07:00 que
  describió el usuario, que aplica al mercado normal, no a este modo de subasta.

## Endpoints de datos de LaLiga (`cf.biwenger.com`, sin token)

Van detrás de Cloudflare: **el User-Agent por defecto de `requests`/`urllib` devuelve 403**.
El Ojeador manda su propio `User-Agent` (`compatible; Ojeador/1.0`), que se identifica
como lo que es y sí se acepta, más `Referer: https://biwenger.as.com/` (ver `CDN_HEADERS`
en `biwenger_client.py`). No lo cambies por el de un navegador. `curl` con su UA por defecto sí funciona sin
headers extra, lo cual llevó a una falsa pista al depurar esto — solo Python estaba siendo
bloqueado.

| Método | Path | Para qué | Notas |
|--------|------|----------|-------|
| GET | `/api/v2/players/la-liga/{slug}?fields=...` | Ficha de un jugador: historial de puntos jornada a jornada, historial de precio, próximo calendario con dificultad estimada, noticias | Usa el **slug** del jugador (p.ej. `ferland-mendy`), no el id numérico — con id numérico da `400`. El campo anidado `reports.status(status,statusText)` también da `400` en la versión actual de la API (el campo `status` real ya viene plano como string, no como objeto) — usar `reports(points,home,events,status,match(*,round,home,away),star)`, sin sub-selección en `status`. |
| GET | `/api/v2/competitions/la-liga/data?lang=es&score=1` | Base de datos completa de jugadores de LaLiga (precio, puntos totales, posición, equipo, **slug** — necesario para poder pedir la ficha individual de arriba) | 559 jugadores a fecha 2026-08-13. `data.players` es un diccionario `{id: {...}}`, no una lista. **`score` DEBE ser `1`, no `2`** — ver aviso crítico más abajo ("El parámetro `score` importa de verdad"). |
| GET | `/api/v2/competitions/la-liga/market?interval=day&includeValues=true` | Evolución agregada del valor total del mercado + `ups`/`downs`: jugadores que más suben/bajan de precio recientemente | Ideal como primer filtro para el flujo "Análisis de mercado" (infra/sobrevalorados) antes de mirar jugador a jugador. |

**Buscar un jugador por nombre cuando el usuario lo escribe de oído (2026-09-14):** el campo
`name` en `data.players` no tiene búsqueda difusa — si el nombre exacto no aparece, antes de
decir "no encontrado" probar: (a) sin tildes/acentos, (b) formas cortas vs. largas del nombre
de pila (`Sergio` ↔ `Sergi`, `Miguel` ↔ `Mikel`), (c) solo el apellido. Caso real: "Sergio
Cañós" no existía, el nombre real en la base era "Sergi Canós" — se encontró a la segunda
probando la variante corta del nombre.

## Bonus "Superpica" no visible en la API (descubierto 2026-08-17)

El bonus de **Superpica** (+3 puntos, ligado al ajuste `superPicaExtraPoints: true` de
`league.settings`) **no aparece en ningún campo de `GET /players/la-liga/{slug}` → `reports[]`**
— ni en `points{}`, ni en `rawStats`, ni en `events[]` — comprobado pidiendo `reports(*)` sin
restricción de campos y también el jugador completo con `fields=*`, sin que aparezca en
ningún sitio. Verificado con un caso real: Mariano (J1, Alavés 3-0 Getafe) — la app mostró
"3 picas = 10 pts + 1 gol = +3 pts + Superpica = +3 pts" (16 total), mientras que
`points["1"]` de la API daba **13** (coincide exactamente con picas+gol, 10+3, sin el bonus
de Superpica sumado). **Conclusión: el `scoreID` de la liga sigue siendo correcto (no hay que
dudar de él), pero el número que da la API para un jugador es la puntuación *base*, no la
puntuación final que cuenta de verdad si ese jugador se lleva la Superpica esa jornada** — el
bonus se calcula aparte (probablemente comparando a todos los jugadores de la liga esa
jornada) y no hay endpoint conocido que lo exponga. Al citar puntos de un jugador desde la
API, avisar de que puede quedarse corto en +3 si ganó la Superpica, sin forma de confirmarlo
desde aquí.

## Fórmula de `maximumBid` (confirmada 2026-08-17)

`market.data.status.maximumBid` = **saldo en caja (`balance`) + 25% del valor total de tu
plantilla (`teamValue`)**, menos el importe de cualquier puja propia todavía pendiente
(`status: waiting`) — se resta euro a euro nada más colocar la puja, no solo al resolverse.
Confirmado con datos reales propios (varios días distintos, ratio siempre ~25.0-25.9% del
`teamValue`) y con fuentes externas sobre las reglas estándar de Biwenger. Con esto se puede
estimar la puja máxima real de un rival: `20M − teamValue(rival)` (caja estimada, ver
`bid_budget_estimation.md`) `+ 0.25 × teamValue(rival)` — da una cota bastante más generosa
que fijarse solo en la caja estimada, porque el valor de la plantilla actúa como línea de
crédito adicional, igual que en tu propia cuenta.

## Reglas de puntuación custom de la liga

`league.scoreID` = `1` para la liga. Los proyectos de terceros no documentan qué sistema
de puntuación corresponde a cada `scoreID`, y esta API no expone la fórmula de puntuación en
sí (solo los puntos ya calculados por jugador/jornada).

## ⚠️ CRÍTICO: el parámetro `score` de las llamadas al CDN importa de verdad (2026-09-07)

**`biwenger_client.py` estuvo pidiendo `score=2` en `get_all_players()` y `get_player()`
durante toda la sesión, cuando la liga usa `scoreID: 1`.** Esto no es un detalle cosmético:
`score=1` y `score=2` son **fórmulas de puntuación distintas**, no la misma fórmula con
distinta etiqueta — verificado en directo pidiendo el mismo jugador (Aihen, id 17200) con
ambos valores: `score=2` daba 3 puntos, `score=1` daba 2. La diferencia no es un simple
desfase constante: para algunos jugadores los puntos con `score=1` son **más bajos**
(Turrientes 17→8, Facundo Bernal 17→8, Bright Ede 10→2, Mariano 46→33, Unai Simón 27→20) y
para otros son **más altos** (Rafael Garrido 11→20) — cada `scoreID` pondera de forma distinta
las categorías de eventos (goles, paradas, entradas, etc.), probablemente con pesos distintos
por posición. **Esto significa que cualquier comparación de puntos, elección de capitán, o
recomendación de fichaje/venta basada en `points` durante toda la sesión anterior a este
descubrimiento pudo estar usando la fórmula equivocada.**

**Detectado por el usuario**, no de forma proactiva — comparó los puntos que le daba la app
para Aihen y De Haas (2 en ambos casos) contra lo que yo reportaba (3), y no coincidía.

**Corregido:** ambos parámetros cambiados a `score=1` en `biwenger_client.py`
(`get_all_players` y `get_player`). **Regla para el futuro: nunca asumir que un parámetro de
la API de scoring es "solo un filtro" o "probablemente el estándar" sin verificarlo contra
`league.scoreID` primero** — la única forma segura de confirmar el `scoreID` correcto es
copiarlo literalmente de `GET /account` → `leagues[].scoreID`, nunca hardcodear un valor visto
en un ejemplo o documentación de terceros.

## Renovación automática de token

`BiwengerClient` cachea el token en `.token_cache.json` (gitignored) junto a `user_id` y
`league_id`, para no repetir login en cada ejecución. Si una petición devuelve `401`, borra el
token cacheado, vuelve a hacer login, y reintenta la petición original una vez. Si el segundo
intento también falla, deja que la excepción suba (probablemente password incorrecta o cuenta
bloqueada, no un problema de token caducado).

## Corrección: cómo se resuelve realmente una puja (usuario, 2026-08-30)

La doc anterior daba por hecho que **todas** las pujas se resuelven en el corte de las 07:00.
No es así — son dos mecánicas distintas:

- **Jugador sin dueño** (`sales[].user: null`, lo vende la propia liga): sobre cerrado con
  resolución en el corte diario de las **07:00**. Aquí sí manda el reloj.
- **Jugador de otro manager**: la oferta **no se resuelve a las 07:00** aunque expire el plazo
  de mercado. Se resuelve **cuando ese manager la acepta o la rechaza**, en el momento que él
  decida. El campo `until` de la oferta marca la caducidad del listado, no un momento de
  resolución automática.

Consecuencia operativa: el dinero de una puja dirigida a un manager está **comprometido desde
que se coloca** y puede salir de la caja sin aviso previo. Para cualquier cálculo de saldo
disponible hay que restarlo ya, no esperar al corte.

## Regla dura: no se puede EMPEZAR una jornada en negativo (usuario, 2026-08-30)

Empezar una jornada con saldo negativo significa **no puntuar: 0 puntos**. Salir con un jugador
menos penaliza **-4 puntos**. El orden de prioridad es inequívoco: **mejor un hueco en el once
que un saldo negativo al arranque**.

Quedarse en negativo *entre* jornadas es aceptable siempre que haya jugadores listados en venta
que cubran el agujero y cuyo listado expire antes del inicio de la siguiente jornada.

`scripts/exposure.py` (en la raíz del proyecto) calcula esto: saldo − pujas salientes
pendientes + lo recuperable de las ventas listadas con un 10% de descuento, contra la fecha
límite de la jornada activa.

## Ficha de jugador: bloque `analysis` (compras/ventas/uso, ranking global) — resuelto 2026-09-11

Encontrado igual que los dos anteriores, inspeccionando tráfico real con Claude in Chrome
(pestaña "Estadísticas" de la ficha de un jugador en la app). **No es un endpoint nuevo**: es
un campo más del mismo `GET /players/{competition}/{slug}` (vía `cf.biwenger.com`, sin auth)
que ya usa `get_player()` — solo hacía falta pedirlo explícitamente en `fields`. Ya integrado
(`fields=...,analysis`).

```json
"analysis": {
  "purchases": 22,
  "sales": 1,
  "owned": 100,
  "ranking": {"global": 3, "position": 2, "lastSeason": 390}
}
```

Verificado con 2 jugadores de posiciones distintas (Aubameyang y un portero) comparando el
JSON contra lo que muestra la pantalla — coincide exacto en ambos. **Es un dato global de toda
la base de Biwenger, no de la liga**: confirmado por los propios tooltips de la app
(extraídos del bundle JS) y porque la llamada funciona sin `Authorization`/`X-League`/`X-User`
— si dependiera de tu liga necesitaría saber quién eres.

Mapeo campo → significado real (de los tooltips de la app, no una suposición):
- `purchases` → "Compras %": % de **usuarios** que han pujado por él en el mercado en 24h.
- `sales` → "Ventas %": % de **ligas** donde su dueño lo ha puesto en venta en 24h.
- `owned` → "Uso %": % de **ligas** donde al menos un equipo lo tiene en plantilla.

⚠️ `purchases` mide usuarios pero `sales`/`owned` miden ligas — inconsistencia real de la
propia API/UI de Biwenger, no un error de lectura. Los tres vienen ya como entero 0-100, sin
dividir entre nada.

Metodología de uso (cómo pesa esto en una recomendación) en `player_scoring.md`.

## ⚠️ `cf.biwenger.com/rounds/{competition}` da valores INESTABLES justo tras un partido (2026-09-12)

Investigado con Claude in Chrome tras detectar que `get_player()` → `reports[]` no reflejaba
puntos de un partido ya acabado (Sevilla 1-0 Valencia, Jornada 5) mientras la propia app sí
mostraba puntos ("Kochorashvili: 6 pts, 2 Picas"). El endpoint público
`GET https://cf.biwenger.com/api/v2/rounds/{competition}?score=1&lang=es[&v=631]` sí trae esos
datos casi al momento (antes que `get_player()`), con un array `reports[]` por partido que
incluye `points`, `picas`, `breakdown` — pero **repitiendo la misma llamada varias veces
seguidas con cache-busting (forzando respuesta sin caché) dio valores completamente distintos
para el mismo jugador en cuestión de segundos: 9, 2, 3, 4, 5, 6, 5, 2, 8, 9, 9, 4**. Con el
parámetro `v=631` (versión del bundle de la app, no relacionado con la liga) las respuestas
fueron estables en 6 durante 4 repeticiones — pero no hay garantía de que ese sea ya el valor
definitivo, ni de que `v=631` siga siendo válido cuando cambie la versión de la app.

**Se descartó la hipótesis de un modificador de liga** (`superPicaExtraPoints`, confirmado
`true` en la configuración de la liga) como causa — el endpoint es público y genérico de
toda la competición, sin `X-League` ni parámetro de liga en la query, así que no puede aplicar
nada específico de una liga concreta. La inestabilidad es un problema del propio servidor/CDN
mientras termina de procesar y propagar el resultado del partido, no un dato que le falte a la
petición.

**Conclusión práctica: NO usar este endpoint para calcular nada financiero o de puntos
mientras un partido acaba de terminar** (ventana de al menos varios minutos, sin confirmar
cuánto exactamente). Preferir siempre `get_player()` → `reports[]` (autenticado, por jugador)
aunque tarde más en reflejar el resultado — un dato con retraso pero estable es más útil que
uno rápido pero que puede estar equivocado. `scripts/round_bonus.py` usa este segundo enfoque
a propósito por este motivo.

**`POST /offers` NO soporta pujar por varios jugadores en una sola oferta (probado 2026-09-12):**
aunque `requestedPlayers` es un array, mandar 2 ids (`[id1, id2]`) en un `purchase` devuelve
`500 "Unexpected error"` — un fallo real del servidor, no un `400` de validación limpio como
los que da el suelo/techo de precio. Probado con dos jugadores libres baratos (no con nada
importante) para no arriesgar nada real. Conclusión: para pujar por varios jugadores a la vez,
mandar **una oferta separada por cada uno** — logra el mismo resultado práctico, solo que como
dos llamadas en vez de una.

## Resultado real de una jornada, todos los managers de golpe: resuelto 2026-09-12

Encontrado igual que los anteriores, inspeccionando tráfico real con Claude in Chrome (pestaña
"Jornada" de la app, tabla "Puntuaciones" con columna "Jor."). Verificado al 100% contra 3
jornadas ya conocidas por otra vía (coincide exacto con J1=36, J2=50, J1-aplazada=20).

```
GET /api/v2/rounds/league/{roundId}
```

Cabeceras normales (`Authorization`, `X-League`, `X-User`). `{roundId}` es el id interno de la
jornada (mapeo real conocido: 4899=J1, 4900=J2, 4937=J1 aplazada, 4901=J3, 4902=J4, 4904=J6,
4903=J5, 5125=J6 aplazada). Respuesta: `data.league.standings[]`, un objeto por manager con
`points` (total de temporada, no confundir) y `lineup: {type, points, position, captain,
players, bonuses, count}` — `lineup.points` es el total de ESA jornada concreta, y
`lineup.bonuses` el desglose económico real (ver `bid_budget_estimation.md` para la fórmula
completa derivada de esto: `bonusFixed`, `bonusPoint`, `bonusIdealLineup`, `bonusRoundMVP`, y
`lineup.count: false` que anula el bono a 0€).

Wrapper: `BiwengerClient.get_round_league(round_id)` / CLI `biwenger_client.py round-league
<roundId>`. Sirve para (a) obtener el resultado exacto de una jornada ya jugada para los 9
managers de una sola llamada, y (b) rellenar retroactivamente cualquier jornada que el
harvester se hubiera perdido en su momento (aunque en la práctica, revisado 2026-09-12, el
ledger ya tenía las 6 jornadas jugadas hasta ahora capturadas vía `/home` — ver el bug de
esquema corregido en `bid_budget_estimation.md`).

## Tablón COMPLETO (histórico entero, no solo la ventana de `/home`): resuelto 2026-09-11

Encontrado igual que el calendario, inspeccionando tráfico real con Claude in Chrome
(scroll en el tablón de la portada de la liga, forzando la carga de entradas antiguas):

```
GET /api/v2/league/{leagueId}/board?offset=N&limit=M
```

Mismas cabeceras de siempre (`Authorization`, `X-League`, `X-User`). Paginación por **offset
simple** (página N → `offset = N × limit`), **sin cursor ni campo `hasMore`/`total`** — el fin
del histórico se detecta porque la respuesta trae menos elementos de los pedidos (o vacía).
Verificado con `limit=50`: acepta tamaños de página grandes sin problema (no hace falta ir de
8 en 8). Mismo formato de item que `home.data.league.board[]` (`type: transfer/market/bonus/
roundFinished/bettingPool/...`), así que `ledger_harvester.merge_board()` funciona igual sin
tocarlo.

**Cobertura real confirmada:** scroll manual en la web y backfill por API llegan ambos hasta
antes del inicio de la Jornada 1 (creación de la liga, 13-14 ago 2026) sin cortes ni errores.

Wrapper: `BiwengerClient.get_board_page(offset, limit)` / CLI `biwenger_client.py board
[offset] [limit]`. Backfill completo automatizado: `ledger_harvester.py --full` (pagina todo
el histórico y fusiona con el ledger existente, idempotente). Ver `bid_budget_estimation.md`
para el resultado del primer backfill real (destapó un duplicado de datos ya existente).

## Calendario de jornadas CON fechas: resuelto 2026-09-11

**Ya no aplica la limitación de más abajo.** Encontrado inspeccionando el tráfico real de la
web con Claude in Chrome (sesión paralela, 2026-09-11): `GET
/api/v2/competitions/{slug}/season` (ej. `la-liga`) devuelve `data.rounds[]` con las ~40
jornadas de la temporada, cada una con `id`, `name`, `short`, `status`, **`start` y `end` en
Unix timestamp reales**, y `games[]` (partidos individuales, también con `date`). Verificado en
vivo con el cliente propio ya autenticado (headers normales, nada especial) — `200 OK`, 40
jornadas. Ejemplo real: J5 `start: 2026-09-11 21:00, end: 2026-09-15 16:00`; "Jornada 6
(aplazada)" `id: 5125, start: 2026-09-15 19:00` — coincide exacto con lo que el usuario ya
sabía por la app.

**Ojo con los ids de jornadas aplazadas: no siguen un offset lineal.** Las regulares van
`id = 4898 + número_de_jornada` (4899=J1 … 4936=J38), pero una aplazada aparece como entrada
aparte con `part: 2` y un id fuera de esa secuencia (J1 aplazada = 4937, J6 aplazada = 5125) —
nunca derivar el id, usar siempre el `id` real que trae la lista.

**`rounds[].status` vale `finished`, `active` o `pending`** (confirmado 2026-09-17). Úsalo en
vez de comparar timestamps a mano: `active` es la jornada en curso y hay **como máximo una**.

**Para contar jornadas disputadas, cuenta ENTRADAS `finished`, no números de jornada.** Una
aplazada es una entrada propia, así que el recuento y el número de la jornada se desincronizan:
el 2026-09-17 había **7 entradas `finished`** (J1, J2, J1 aplazada, J3, J4, J5 y la J6
original) con la "J6 aplazada" como `active`. Dividir los puntos acumulados por el número de la
última jornada da una media por jornada equivocada.

**`league.standings[].played` NO es el número de jornadas jugadas**: devolvía `1` con 7
disputadas. No lo uses para nada; deriva las jornadas del calendario.

### Partidos aplazados a mitad de jornada (2026-09-17)

`rounds[].games[].status` vale `pending`, `preview`, `firstTime`, `finished` o
**`postponed`**. Un partido `postponed` dentro de la jornada en curso hace que sus jugadores
cuenten como **"no jugado": 0 puntos**, aunque estén sanos y alineados (confirmado por el
usuario en la J6 de 2026). No es −4 — el hueco está ocupado, simplemente no produce.

`games[].home` / `away` son `{id, score}`: solo el **id de equipo**, sin nombre. Para saber a
qué jugadores tuyos afecta hay que cruzar ese id con el `teamID` de `all-players`, cuyo mapa
`data.teams` sí tiene los nombres.

Biwenger **crea una entrada de ronda nueva** para recuperar el partido, con el `part`
incrementado y normalmente **`start`/`end` a `null`** hasta que se confirma la fecha. Caso
real: la J6 de 2026 acabó repartida en tres entradas — `part: None` (1 partido), `part: 2`
(8 partidos) y `part: 3` (1 partido, Levante–Athletic, al 21-oct). Consecuencia: una ronda
`pending` con `start: null` **no sirve como fecha límite** para la regla de saldo no negativo;
usa siempre el `start` real más próximo en el futuro.

Instrumentado en `verify_state.py` (`detectar_aplazados()`), que deja el resultado en
`state/verify-latest.json` → `aplazados`, y se muestra en el estado de cada mensaje vía
`quick_state.py`.

**La ronda de recuperación es una JORNADA COMPLETA con alineación propia** (regla de la liga,
confirmada por el usuario 2026-09-17, y verificada con datos reales). Hay que **volver a
alinear** para ella: no es que la alineación de la jornada original cobre más tarde.

Verificado sobre la J1 aplazada (`round-league` de la ronda **4937**, 4 partidos):

```
lineup: {type: "4-3-3", points: 20, position: 2, captain: {id: 18256},
         players: [...11 ids...], count: true,
         bonuses: {bonusPoint: 1000000, bonusFixed: 500000}}
```

- Alineación propia y distinta, **capitán propio**, `count: true`, y **bonus económico
  completo** pagado como en cualquier jornada.
- **Solo puntúan los jugadores cuyos equipos disputan esos partidos.** En esa ronda solo
  **6 de mis 11** eran elegibles (jugaban Osasuna, Real Sociedad, Betis y Barcelona; no
  jugaban Racing, Deportivo, Málaga, Alavés ni Sevilla). Los inelegibles aportan 0 y **no**
  penalizan con −4: el hueco está ocupado.

Consecuencias operativas: el capitán de una ronda extra debe ser un jugador **elegible**
(doblar a quien no juega es doblar cero), y una ronda extra con pocos partidos convierte a los
jugadores de esos equipos concretos en los únicos capaces de puntuar — oportunidad de mercado
si se detecta con antelación.

Wrapper: `BiwengerClient.get_season_calendar()` / CLI `biwenger_client.py season`. Integrado en
`exposure.py` (2026-09-11): el cálculo del plazo para el riesgo de saldo negativo ahora usa
esto como fuente principal (inicio de la próxima jornada que no ha arrancado aún — el instante
exacto en que aplica la regla), con el `home.events` de más abajo solo como último recurso si
`season` no está disponible. Antes de este cambio, mientras una jornada estaba `pending`, el
`end` de `home.events` a veces salía **idéntico al `start`** (no la fecha real de cierre) —
subestimaba el plazo disponible sin avisar.

## [Histórico] Calendario de jornadas: secuencial, sin fechas en la API (usuario, 2026-08-30)

Una jornada **no empieza hasta que termina la que está activa**, incluidas las aplazadas. No
hay solapamiento: no existe el caso de "J6 aplazada arrancando mientras J6 sigue viva". Por
tanto, para cualquier cálculo de plazo basta con la jornada activa que devuelve
`home.data.events[]` (o `activeEvents` en el endpoint de competición) — no hace falta un
calendario completo.

Dónde NO está el calendario, comprobado el 2026-08-30:

- `all-players` → `data.season.rounds`: las 40 jornadas, pero solo con
  `{id, name, short, status}`. **Sin fechas.**
- `all-players` → `data.activeEvents`: solo la jornada en curso, esa sí con `games[].date` y `end`.
- Ficha de jugador → `competition` es solo metadatos ({id, name, slug, sport, currency});
  `seasons[]` son temporadas históricas, no jornadas.

**Re-confirmado 2026-09-11, mismo resultado 12 días después:** el usuario describió un
desplegable "jornadas" en la app con la fecha de cada una visible — se intentó encontrar el
endpoint que lo alimenta probando `GET /api/v2/rounds` (con/sin `competition=1` o
`competition=la-liga` como query param — da `400 "Competition required"` o `400 "Invalid
competition"` según la combinación, nunca funciona), `GET /api/v2/rounds/{id}`, `GET
/api/v2/competitions/la-liga/rounds` (`400 "Invalid method"`), y pedir campos enriquecidos
(`fields=*,rounds(*,matches)`, `fields=*,rounds(id,name,short,start,end)`) contra
`/api/v2/competitions/la-liga` — ese último endpoint responde `200` pero ignora en silencio
cualquier `fields` no reconocido, siempre devuelve el mismo set fijo
(`id,name,slug,sport,currency,scores,social,config,news,threads,standings`), nunca `rounds`.
**Conclusión: sigue sin haber vía API conocida para las fechas de jornadas futuras.** El
desplegable de la app casi seguro llama a un endpoint no descubierto — la única vía fiable
para encontrarlo de verdad es inspeccionar el tráfico de red del navegador al abrirlo (Claude
in Chrome, o DevTools manual del usuario), no seguir adivinando URLs a ciegas.

Sí hay una mejora real de esta ronda de pruebas: `data.season.rounds[]` incluye **todas las
jornadas de la temporada completa**, no solo la activa, con `status` (`finished`/`pending`) y
`part` para las aplazadas — sirve para confirmar de forma fiable qué jornada viene después de
la activa (ej. confirmado 2026-09-11: "Jornada 6 (aplazada)" existe con `id: 5125, status:
pending`, justo tras J5) aunque siga sin dar la fecha exacta.

## Ingreso de puntos al cerrar jornada (usuario, 2026-08-30)

Al terminar una jornada se ingresa el saldo por puntos + bonus, **antes** de que empiece la
siguiente. Para el cálculo de riesgo de saldo negativo este ingreso se ignora a propósito
(`scripts/exposure.py`): es una previsión, y el objetivo es conocer el suelo garantizado.

## Racha diaria: canjear el premio (descubierto 2026-10-10)

- Progreso: `GET /account` → `data.account.dailyStreak` (0..5). Pasos = 5, premio = **250.000 €**
  (constantes del bundle web `cdn.biwenger.com/app/v631/es/app.js`: `steps=5`, `reward=25e4`).
- Ligas elegibles: `settings.bonusDailyStreak == true` y que no sea liga oficial (`iFL`). En
  esta cuenta solo la liga (1234567).
- Canje: **`POST /api/v2/account/dailyStreak/redeem`** con body `{"league": <leagueId>}`
  (sacado de `DailyStreakRedeemModalComponent` en `user-module.*.js`). Respuesta: el `user`
  de esa liga con el balance nuevo; la racha vuelve a 0.
- Cliente: `BiwengerClient.redeem_daily_streak(league_id=None)` / CLI `redeem-streak [leagueId]`.
- Es una escritura: el abono va al saldo de la liga. Probado el 2026-10-10: respuesta
  `{"status":200,"data":{...user de la liga..., "balance":1500000}}` (+250.000), racha → 0.
- Cualquier petición autenticada actualiza `account.lastAccess` (comprobado). **Que eso
  cuente para `dailyStreak` sin abrir la app está SIN comprobar**: hace falta un día en que
  el usuario no abra la app y ver si la racha sube igual.
- En el tablón, cada canje (propio o de un rival) aparece como bonus `dailyStreak` de
  250.000 €; no es un bonus diario.
- Automatizado en `~/.ojeador/scripts/watch.py` (sección E): canjea en cuanto
  `dailyStreak >= 5`. Ver la sección "Racha diaria" de `SKILL.md`.
