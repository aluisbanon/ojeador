# Metodología de scoring de jugadores

Usado por los flujos "Comparar jugadores", "Predicción de fichajes" y "Alineación óptima" de
`SKILL.md`. El objetivo no es producir un único número mágico, sino dejar explícita la
justificación detrás de cada variable, porque el usuario prioriza el **equilibrio entre
puntos a corto plazo y valor de mercado** — no solo "quién puntúa más esta jornada".

## Variables a considerar

1. **Forma reciente** — media de puntos en las últimas 3-5 jornadas, comparada con su media
   de temporada. Un jugador por encima de su propia media está "caliente"; por debajo, en
   bache. Pesa más que la media histórica pura porque predice mejor la próxima jornada.

2. **Consistencia** — varianza de puntos jornada a jornada, no solo la media. Un jugador que
   saca 6-7-8-6-7 es más fiable para alineación que uno que saca 15-0-12-0-14 con la misma
   media, aunque el segundo pueda tener más techo para especular en el mercado. Indica cuál
   de los dos perfiles encaja con lo que pide el usuario (¿quiere fiabilidad para esta
   jornada o techo para revalorizar?).

   **Antes de comparar medias, comprueba cuántas jornadas jugó de verdad cada uno --
   corrección real del usuario, 2026-10-02.** Caso real: se trató a Francho y Belaid como
   intercambiables por tener la misma media3 (2,0), pero Francho jugó **5 de las últimas 6
   jornadas** (2 puntos cada vez, suelo muy fiable) y Belaid solo **1 de las últimas 4** --
   su "media" estaba calculada sobre un solo partido real, no sobre una racha. `reports[]`
   solo trae las jornadas con datos; cuenta cuántas hay sobre cuántas posibles (jornadas
   jugadas por el EQUIPO en ese tramo, no solo las del propio jugador) antes de dar una
   media por buena -- una media de 2,0 en 5 de 6 no es la misma apuesta que una de 2,0 en
   1 de 4, aunque el número final coincida. El segundo caso además es una señal de que el
   jugador no está asegurando minutos en su equipo real, que es un problema distinto y más
   grave que la varianza de puntos.

3. **Precio y puntos/millón** — el precio en sí importa menos que el rendimiento por unidad
   de presupuesto. Un jugador caro que rinde en proporción no es mejor fichaje que uno barato
   con puntos/millón más alto, aunque saque menos puntos absolutos — esto es clave para el
   equilibrio puntos+mercado que prioriza el usuario.

4. **Próximos rivales** — dificultad de los próximos 3-4 partidos (rival fuerte/débil, local/
   visitante). Un jugador en forma con calendario duro por delante pesa distinto que uno en
   forma con calendario favorable. Si no tienes el calendario, pídelo o navega a por él antes
   de dar una recomendación fuerte basada en este factor.

5. **Rol y minutos** — titularidad confirmada vs duda vs suplente. Un jugador con puntos altos
   pero minutos irregulares (rotaciones, banquillo) es más arriesgado para alineación aunque
   pueda ser una buena apuesta de mercado a precio bajo. Distingue explícitamente estos dos
   casos en la recomendación.

6. **Estado físico** — lesión, sanción, vuelta de lesión reciente (los primeros partidos tras
   volver suelen rendir por debajo de su nivel habitual). Un jugador realmente de baja
   (`injured`/sancionado, no va a jugar) es un filtro de exclusión duro: no entra en el once
   pase lo que pase su scoring en las demás variables.

   **`status: doubt` es distinto: no es exclusión automática, es preferencia por la
   alternativa viable si existe (L24, `lecciones.md`).** Antes de capitanear o alinear a un
   jugador en duda, comprueba si hay otro para ese puesto que esté disponible de verdad **y**
   con minutos/puntos reales recientes -- un sano que no juega no cuenta como alternativa. Si
   no hay ninguna alternativa así, inclúyelo: mejor un bueno en duda que un hueco vacío o un
   sano que en la práctica no suma. Y para capitán en concreto, decide con la hora del primer
   partido de **toda la jornada**, no con la del partido propio del candidato (ver L4).

7. **Sentimiento de mercado global (`analysis`, encontrado 2026-09-11)** — `get_player()` ya
   trae `data.analysis`: `{purchases, sales, owned, ranking: {global, position, lastSeason}}`.
   Es una señal real, distinta de todo lo demás en esta lista: agregada de **toda la base de
   usuarios de Biwenger**, no de la liga (9 managers, muestra demasiado pequeña para sacar
   tendencia). Mapeo de campos, confirmado inspeccionando el tráfico real de la app:
   - `purchases` = "Compras %" — % de usuarios que han pujado por él en las últimas 24h.
   - `sales` = "Ventas %" — % de **ligas** en las que su dueño lo ha puesto en venta en 24h
     (ojo: mide ligas, no usuarios — inconsistencia real de la propia API de Biwenger, no un
     error de lectura).
   - `owned` = "Uso %" — % de ligas en las que al menos un equipo lo tiene en plantilla. Un
     `owned` muy alto (90%+) con puntos flojos es una señal de que el mercado ya lo tiene
     sobrevalorado por fama, no por rendimiento actual — úsalo para matizar el efecto
     "jugador estrella" de `market_flipping.md`, no solo para justificarlo a ciegas.
   - `ranking.global` / `ranking.position` / `ranking.lastSeason` — posición en el ranking
     general, dentro de su misma posición, y de la temporada anterior. Útil sobre todo para
     `lastSeason` cuando un jugador aún no tiene datos reales de esta temporada (ver regla de
     `pointsLastSeason` más abajo, es el mismo caso).
   - **Cruce obligatorio con la regla de "subida fuerte = buscar información real" de
     `market_analysis.md`**: un `purchases` alto (mucha gente comprándolo ya) es una versión
     más precisa y cuantificada de "subida de precio marcada" — dispara la misma obligación de
     verificar con una búsqueda web antes de recomendar, no te quedes solo con el porcentaje.

## `pointsLastSeason` vs. puntos reales de esta temporada (regla del usuario, 2026-08-19)

`pointsLastSeason` es solo un prior de referencia para cuando un jugador todavía no tiene
partidos jugados esta temporada — en cuanto exista dato real de esta temporada (`get_player`
→ `reports[]`, puntos por partido), **ese dato manda, no el histórico**. La temporada empieza
de cero para todos; no sigas citando el total del año pasado como si fuera la señal principal
una vez que ya hay actuaciones reales de 2026/27 que consultar. Usa el histórico solo como
contexto/prior para jugadores que aún no han debutado esta temporada.

## De DÓNDE se saca la forma reciente: `reports[].points["1"]` (2026-09-17)

**Este es el paso donde es fácil equivocarse en silencio y sacar todo ceros.** Ocurrió de
verdad el 2026-09-17 calculando la racha de la plantilla entera.

`GET /player/{slug}` devuelve `reports[]`, una entrada por partido en el que el jugador
participó. Cada entrada trae `points` **no como número, sino como diccionario indexado por
`scoreID`**:

```json
{"points": {"1": 16, "2": 21, "3": 13, "5": 19, "6": 18, "7": 20, "8": 18}, "events": [...]}
```

la liga usa el preset **`scoreID: 1`** (confirmado en `api_reference.md`), así que el
número que cuenta es **`report["points"]["1"]`**. Si lees el objeto entero, otra clave, o
asumes que `points` es un entero, los cálculos salen mal o a cero sin dar ningún error.

Consecuencias prácticas al calcular la racha:

- `reports[]` viene **en orden cronológico** y **solo incluye partidos jugados**: una jornada
  sin entrada es una jornada sin jugar, que para ti son **0 puntos reales**, no un dato que
  falte. No la excluyas del promedio como si no hubiera pasado.
- Métrica recomendada: **media de las últimas 3 jornadas jugadas**, con la de 5 como apoyo y
  mirando la dispersión (un 19 aislado entre ceros no es racha, es ruido).
- `all-players` trae `points` (total de temporada) y `pointsLastSeason`, pero **no el
  desglose por jornada**: para la racha hay que ir jugador a jugador con `player <slug>`.
- Cruza siempre con `status` y `fitness`: un jugador con `fitness` todo `injured` puntúa
  **0 garantizado**, no "poco". Y un jugador `ok` que simplemente no aparece en `reports[]`
  desde hace jornadas tampoco está jugando — es igual de inútil aunque no esté lesionado.

Ejemplo real (Raphinha, 2026-09-17): `16 13 16 13 10 19` → media de 3 = **14,0**, regular y
sin caídas a cero. Frente a Boyé `-- 2 9 23 2 2` → media de 3 = 9,0 pero sostenida por un
solo 23: mismo orden de magnitud en la media, perfil completamente distinto.

## Cómo ponderar según lo que pida el usuario

No hay una fórmula única correcta — el peso relativo depende de la pregunta:

- **Para alineación de la próxima jornada**: prioriza forma reciente, consistencia, próximo
  rival (uno solo) y confirmación de titularidad. El precio ya pagado es irrelevante aquí
  (coste hundido) salvo que compita por un hueco con otro jugador del mismo presupuesto.
- **Para fichaje/comparativa a medio plazo**: prioriza puntos/millón, calendario de varias
  jornadas y consolidación del rol. La forma de la última jornada pesa menos que una
  tendencia de 4-5 partidos.
- **Para decisión de venta**: mira si la forma reciente está por debajo de la media (señal de
  que el precio de mercado puede no sostenerse) combinado con calendario complicado próximo.

Explica siempre qué variables pesaron más en la recomendación concreta — el usuario debe
poder verificar el razonamiento, no solo confiar en una conclusión.

## Cuando falten datos

Si no tienes el historial de puntos, el calendario o el estado físico de un jugador (porque
no hay navegador y el usuario no lo ha pegado), no rellenes el hueco con una suposición
genérica ("seguro que juega bien"). Dilo explícitamente: "no tengo su calendario de las
próximas jornadas, así que esta comparación no lo tiene en cuenta" — y pide el dato si es
determinante para la decisión.
