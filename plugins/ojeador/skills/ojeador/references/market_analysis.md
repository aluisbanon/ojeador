# Metodología de análisis de mercado

Usado por los flujos "Análisis de mercado" y "Predicción de fichajes" de `SKILL.md`. El precio
en Biwenger reacciona al rendimiento reciente con retraso e imperfectamente — eso es lo que
crea oportunidades. El objetivo de este análisis es detectar dónde precio y rendimiento real
están desalineados, en cualquiera de las dos direcciones.

## Señal principal: divergencia precio/rendimiento

Compara dos series para cada jugador relevante:

- **Rendimiento**: puntos de las últimas jornadas (forma reciente, ver
  `player_scoring.md`).
- **Precio**: evolución del precio en el mismo periodo.

De ahí salen los cuatro cuadrantes que importan:

| Rendimiento reciente | Precio         | Lectura                                  |
|-----------------------|----------------|-------------------------------------------|
| Alto                   | Aún no ha subido (o subió poco) | **Infravalorado — comprar antes de que el mercado reaccione** |
| Bajo                   | Aún alto (no ha bajado)          | **Sobrevalorado — vender antes de que caiga** |
| Alto                   | Ya subió mucho                   | Precio ya refleja el rendimiento — sin margen de plusvalía, valorar solo por puntos |
| Bajo                   | Ya bajó                          | Posible oportunidad de rebote si el bajón fue puntual (lesión ya superada, calendario que mejora) — no comprar solo por precio bajo, verificar causa |

No basta con "precio bajo" o "precio alto" en solitario — sin comparar contra el rendimiento
real, un precio bajo puede estar justificado (jugador que realmente rinde poco) y sería un
error de compra.

## Momentum de precio

Además del nivel, mira la dirección: ¿el precio lleva varios días subiendo o bajando de forma
sostenida, o es un movimiento puntual de un día? Un movimiento sostenido de varios días
confirma que el mercado (los demás entrenadores) ya está reaccionando — para "comprar antes
de que suba" ese margen se reduce cuanto más tiempo lleve subiendo ya.

## Puntos/precio como filtro de oportunidad

Calcula puntos totales (o de forma reciente) entre precio (en millones) para comparar
jugadores de precios muy distintos en igualdad de condiciones. Útil para encontrar
"gangas" — jugadores baratos con puntos/millón alto que aún no han sido fichados por la
mayoría de la liga (si tienes visibilidad de las plantillas rivales, cotéjalo).

## Reglas de mercado específicas de esta liga

Confirmadas por el usuario (2026-08-13):

- **Todo** fichaje del mercado — incluidos los jugadores "libres"/sin dueño, no solo traspasos
  entre managers — se resuelve por **puja a sobre cerrado con cierre diario a las 07:00**. El
  precio que se ve listado en el mercado en cualquier momento del día **no es el precio real de
  compra** — es solo el precio base; el coste real es la puja más alta que se presente antes
  del cierre. Por tanto, cuando recomiendes "comprar antes de que suba de precio", ten en
  cuenta que "comprar" no es instantáneo al precio mostrado: hay que calcular una puja que
  compita con la de otros managers antes del corte. Ver `bid_budget_estimation.md` para el
  método completo (caja estimada de cada rival + prima por necesidad).
- Presupuesto inicial de la liga: 20M€ para todos, repartido al crearse en plantilla aleatoria
  + resto en caja.

Cláusulas de rescisión: **desactivadas en esta liga** (`clause: "disabled"`, verificado vía
API — ver `api_reference.md`) — no las menciones como opción. Cesiones también desactivadas
(`loans: "disabled"`). Límites de fichajes por jornada y el detalle exacto de la fórmula de
puntuación (más allá de que usa un preset `scoreID: 1` con el modificador
`superPicaExtraPoints` activado) siguen sin confirmar del todo (ver `SKILL.md`, sección
"Contexto de esta liga") — si tu recomendación depende de uno de esos puntos concretos y no lo
tienes verificado, dilo antes de dar el consejo.

## Ventanas de compra-barata / venta-cara

Los mejores momentos para comprar barato suelen coincidir con:

- **Vuelta de lesión (precio aún deprimido, vuelta ya prevista)** — ver metodología completa
  abajo, es la ventana más valiosa y la que más se pasa por alto.
- Cambio de rol reciente (suplente pasa a titular) que el precio aún no refleja.
- Racha de calendario duro que ya termina (precio bajó por el calendario, no por el jugador).

### Vuelta de lesión: el precio sube ANTES de que el jugador vuelva a jugar

Añadido 2026-09-30, a petición del usuario tras perder una oportunidad real con Militão
(DEF, Real Madrid). El precio de un lesionado no se queda plano hasta que vuelve a jugar --
**el mercado empieza a recuperarlo en cuanto anticipa la vuelta**, con el jugador todavía
sin sumar un solo punto. Esperar a verlo puntuar otra vez es esperar a que la plusvalía ya
se haya esfumado.

**Caso real medido:** Militão, `status: "injured"` casi todo septiembre, **0 puntos en toda
la temporada**. Su precio:

```
11-sep  1.170.000€  (suelo)
20-sep  1.470.000€  (status cambia a "doubt" -- aquí ya se ha perdido lo más barato)
30-sep  2.900.000€  (+1.730.000€, +148%, en 19 días -- CERO puntos jugados en todo el tramo)
```

La subida no fue de golpe: empezó suave (+10-30k/día) la primera semana, y se **aceleró**
(+130-150k/día) justo cuando el estado pasó de `injured` a `doubt` (duda, vuelta inminente).
Ese primer tramo suave, con el jugador todavía al precio más bajo, era la ventana real de
compra -- para el 20-sep, cuando el cambio de estado lo hace obvio para todo el mundo, ya se
ha perdido más de la mitad de la subida.

**Cómo detectarlo, en cada revisión de mercado (no solo cuando se pregunte por un jugador
concreto):**

1. Filtra jugadores con `status` en `injured` o `doubt` (via `all-players` o `bw player`).
2. De esos, mira `priceIncrement`: si lleva **varios días positivo pese a 0 puntos
   recientes**, es la señal -- el mercado está anticipando la vuelta, no reaccionando a
   rendimiento (no puede, no ha jugado). Es un patrón distinto al momentum normal de L10
   (que sí depende de puntos).
3. Cuanto más flojo sea todavía el incremento diario (los primeros +10-30k/día de arriba,
   no los +140k/día de después), más queda de la subida por delante -- ahí está el margen
   real. Si ya lleva semanas acelerando fuerte, la mayor parte del recorrido ya pasó.
4. Confirma con una búsqueda web rápida la fecha de vuelta prevista y la gravedad real de la
   lesión (mismo criterio que con las subidas fuertes de L1b) -- el campo `statusInfo` da el
   diagnóstico pero no la fecha exacta de vuelta.

**Por qué esto NO es lo mismo que el flipping rechazado en L9:** L9 midió y descartó comprar
**calderilla barata y estancada** esperando que alguien pague más porque sí (techo real
medido: +4%, y "barato" ahí normalmente significa "no juega y no va a revalorizarse"). Esto
es distinto: un jugador de calidad demostrada (`pointsLastSeason` alto, titular habitual)
temporalmente hundido por una lesión CON catalizador real y verificable (la vuelta al
campo) que ya está moviendo el precio antes incluso de que juegue. No es especular con
calderilla -- es comprar algo bueno mientras el motivo de que esté barato tiene fecha de
caducidad conocida.

**El objetivo no tiene que ser ficharlo para tu once.** Si genera plusvalía real y no lo
necesitas, vale igual como jugada de caja (L7: la caja de hoy financia el fichaje mejor de
mañana) -- no hace falta que encaje en tu plantilla para que merezca la pena.

Los mejores momentos para vender caro suelen coincidir con:

- Pico de precio tras una racha que estadísticamente es difícil de sostener (ver
  consistencia en `player_scoring.md` — una racha con puntos muy por encima de su varianza
  habitual es más frágil).
- Calendario que se complica en las próximas jornadas justo después de una buena racha.

Señala estas ventanas cuando las detectes, no solo el estado actual — es más accionable decir
"venderlo ahora, antes de que le toquen los tres rivales más duros de la liga" que solo
"está sobrevalorado".

## Suelo desfasado: comprar un libre cuyo precio de listado se quedó atrás de su valor real

Añadido 2026-09-25, a petición del usuario. Es el mismo mecanismo que L12 (`bid_budget_estimation.md`,
"dinero extra a un clic") pero visto desde el lado de COMPRA en vez de venta: el suelo de un
jugador libre **se fija en el momento de publicarse y no se mueve** mientras siga listado (hasta
48h / 2 cortes), pero su **valor real sigue moviéndose cada día**. Si sigue subiendo mientras
el suelo no se mueve, comprarlo al suelo es comprar por debajo de lo que vale HOY, con la
plusvalía ya asegurada en el momento de la compra — antes incluso de contar con que siga
subiendo después.

**Cómo detectarlo (repetible cada vez que se revise el mercado):**

1. `GET /market` → `data.sales[]` filtrando por `user: null` (libres).
2. Para cada uno, compara `sales[].price` (el suelo, fijo) contra `player.price` en vivo
   (`all-players` o `GET /player/{id}`) del mismo jugador.
3. `gap = valor_vivo - suelo`. Solo cuenta si `gap > 0` **y** `priceIncrement` sigue siendo
   positivo (que siga subiendo, no que subiera y ya haya girado — ver L10).
4. Cuantos más días lleve listado sin venderse Y subiendo, mayor el gap acumulado — pero el
   listado desaparece a las 48h si nadie se lo lleva, así que la ventana es corta.

**Caso real que lo confirmó (2026-09-25):** de 10 jugadores libres en el mercado, **Yamal** era
el único con gap positivo real: listado el 24-sep a 23.110.000€, valor vivo ya en 23.280.000€
(+170.000€, +0,7%, subiendo +170k/día) — comprarlo al suelo ya sería comprarlo un 0,7% por
debajo de su valor de hoy, y ese margen crece cada día que siga sin venderse. Los demás listados
ese mismo día (De Frutos, Izei) tenían gap **negativo** porque su valor había BAJADO desde el
listado — comprarlos al suelo habría sido pagar de más, no una ganga. El resto, listados esa
misma mañana, tenían gap 0 (el suelo todavía coincide con el valor del día).

**Ojo con el filtro de dirección:** un gap positivo con `priceIncrement` ya negativo (el jugador
giró después de listarse) no es una ganga que vaya a crecer — es una foto fija que puede
achicarse o desaparecer. Aplica siempre el mismo criterio de L10 (mira el incremento de HOY,
no solo el gap acumulado) antes de recomendar la compra.

**Relación con L12 (dinero a un clic):** son las dos caras del mismo fenómeno de precio-fijo-
en-el-listado — L12 mide cuándo un RIVAL puede convertir plantilla en caja al instante
(porque su venta lleva un tiempo congelada), esto mide cuándo TÚ puedes comprar por debajo del
valor real (porque el suelo de un libre lleva un tiempo congelado). Revisa ambos a la vez en
cualquier análisis de mercado — cuestan la misma consulta a `market.sales[]`.
