# Cómo investigar un endpoint desconocido con Claude in Chrome

Usado con éxito 4 veces (2026-09-11/12): calendario de jornadas con fechas reales, tablón
completo paginado, bloque `analysis` de un jugador, resultado real de una jornada por manager.
Mismo patrón cada vez — vale la pena seguirlo en vez de improvisar de cero.

## Cuándo usarlo

Cuando falta un dato que la app de Biwenger sí muestra en pantalla pero ningún endpoint ya
documentado en `api_reference.md` lo trae. No perder tiempo adivinando URLs a ciegas por
prueba y error (probado en esta skill, casi nunca funciona) — inspeccionar el tráfico real es
mucho más rápido.

## El prompt para la sesión de Chrome

Estructura que ha funcionado bien las 4 veces:

1. **Decir qué ya se tiene** (endpoints/campos ya confirmados) para que no pierda tiempo
   redescubriéndolo.
2. **Decir exactamente qué dato falta** y en qué pantalla/pestaña de la app se ve.
3. **Pedir que interactúe** con la UI (scroll, clic, cambiar de pestaña) para forzar la
   petición — muchos datos no viajan en la carga inicial, solo al interactuar.
4. **Pedir verificación cruzada**: repetir con un segundo caso (otro jugador, otra jornada)
   para confirmar que el endpoint es genérico y no algo específico de un caso.
5. **Pedir explícitamente** que NO haga las llamadas de verificación final — eso se hace desde
   aquí, con el cliente propio ya autenticado, en cuanto haya URL.

## Trucos técnicos que hay que incluir en el prompt (se han necesitado las 4 veces)

- **Subir el buffer de red antes de nada**: `performance.setResourceTimingBufferSize(10000)`.
  Con páginas cargadas de publicidad/analítica, el buffer por defecto (250 entradas) se llena
  enseguida y deja de registrar peticiones nuevas sin avisar — pasó de verdad y costó tiempo
  hasta detectarlo.
- **El monitor de red de la extensión puede perderse la petición real**, sobre todo si usa
  `XMLHttpRequest` en vez de `fetch`, o si ocurre muy pronto en la carga de la página. Pedir que
  use `performance.getEntriesByType('resource')` desde la consola como alternativa fiable.
- **Comprobar los dos dominios**: `biwenger.as.com/api/v2/...` (autenticado) y
  `cf.biwenger.com/api/v2/...` (público, sin cabeceras, detrás de Cloudflare). Un dato puede
  estar en cualquiera de los dos — no asumir cuál sin comprobarlo.
- La app funciona igual en `biwenger.as.com` que en la app instalada
  (`~/Applications/Chrome Apps.localized/Biwenger.app`) — es Chrome en modo app apuntando a la
  misma web, no una app nativa distinta. Sirve cualquiera de las dos para investigar.

## Después de recibir la respuesta: verificar, no copiar y pegar

Cada hallazgo se ha verificado con el cliente propio ya autenticado (`biwenger_client.py`)
antes de darlo por bueno e integrarlo — nunca fiarse del ejemplo de respuesta que trae la
sesión de Chrome sin más. Ha hecho falta más de una vez: el endpoint de picas
(`cf.biwenger.com/rounds/{competition}`) parecía sólido en el primer vistazo de Chrome pero
resultó ser inestable al repetir la llamada desde el cliente propio (ver aviso en
`api_reference.md`) — sin esa verificación se habría integrado un dato poco fiable.

## Endpoints encontrados así hasta ahora (referencia rápida, detalle completo en `api_reference.md`)

| Qué | Endpoint | Encontrado |
|---|---|---|
| Calendario con fechas reales | `GET /competitions/{slug}/season` | 2026-09-11 |
| Tablón completo (no solo la ventana de `/home`) | `GET /league/{id}/board?offset=&limit=` | 2026-09-11 |
| Compras/ventas/uso global de un jugador | Campo `analysis` en `get_player()` | 2026-09-11 |
| Resultado real de una jornada, todos los managers | `GET /rounds/league/{roundId}` | 2026-09-12 |
