# Metodología: generar caja o puntos vía movimientos de mercado ("flips")

Marco de decisión explicado por el usuario 2026-09-11, para cuando fichar un jugador no es
(solo) una decisión de plantilla, sino una jugada deliberada para sacar rentabilidad del propio
mercado — comprar barato algo que sube, venderlo cuando conviene, o incluso quedarse
temporalmente en negativo a propósito porque el cálculo completo sigue saliendo positivo.

## DESCARTADO (2026-09-17): el goteo de calderilla

Se planteó automatizar un goteo de caja comprando jugadores baratos para revenderlos con
el margen del mercado. **Medido y descartado por el usuario.** Los números, por si vuelve
a surgir la idea:

- El mercado paga como máximo **+3,9%** sobre el valor (13 ofertas reales; mediana +2,1%).
  En un jugador de 150.000 € son 5.850 € por ciclo de días, ocupando una de las 5 plazas.
- **"Barato y subiendo" no existe**: de 10 jugadores de ≤600.000 €, suben 0 (7 días a
  +0,0%). Los que suben promedian 5,76M y 34 puntos — el precio sigue al rendimiento.
- El dinero está en **no vender barato lo bueno**: Boyé +5,4% en 3 días sobre 4,84M son
  +261.000 €, 45 veces un flip al suelo, sin operar.

Lo que sigue vigente de ahí: **no aceptar una oferta por debajo del valor de mercado**
(4 de 13 lo estaban), y aprovechar el margen cuando aparece sobre un jugador que ya tienes
y no necesitas. Lo descartado es *comprar* con el propósito de revender.

**Excepción autorizada por el usuario (2026-09-17)**: si hace falta para salir de saldo
negativo, se vende por debajo del valor. Es jerarquía, no empate — malvender al 96% cuesta
un 4%, arrancar la jornada en negativo cuesta la jornada entera. Antes de malvender, probar
lo gratis: cancelar una puja propia pendiente devuelve el dinero al instante.

Las jugadas de los ejemplos de abajo (valor real, puente en negativo) **siguen válidas**:
no es lo mismo comprar algo infravalorado que va a subir que comprar lo que no juega.

## Regla inmutable, por encima de todo lo demás

**Nunca, bajo ninguna circunstancia, se puede EMPEZAR una jornada con saldo negativo.** No es
un "hay que evitarlo si se puede" — es una condición dura. Si llega a pasar, no es un riesgo
asumido conscientemente: es que el cálculo previo estaba mal hecho o se tomó una acción que no
tocaba. Cualquier jugada de las de abajo se descarta sin excepción si no se puede garantizar
saldo positivo (o cero) en el instante exacto en que arranca la siguiente jornada.

Sí está permitido estar en negativo **entre jornadas** (mientras la actual ya empezó y la
siguiente no) — ver ejemplo 3. La condición dura es solo sobre el instante de arranque.

## Prioridad: puntos por delante de caja, salvo que la caja "gane" la comparación

Por defecto, se prioriza el impacto en puntos sobre el impacto económico. La excepción: si la
ganancia económica de una jugada **iguala o supera** el valor de los puntos que se sacrifican
por hacerla, entonces la caja pasa a justificar la decisión. No hay una tasa de cambio fija
puntos↔euros en esta liga — es una comparación caso a caso, no una fórmula mecánica; si hace
falta, se puede proponer una tasa de referencia más adelante, pero de momento no inventarla.

## Ejemplo 1 — Flip "gratis" (sin coste de plantilla)

Cuándo aplica: sobra caja y **todas las posiciones ya están bien cubiertas** — el jugador que
se ficha es prescindible desde el minuto uno, no hace falta para el once.

1. Fichar al mínimo posible un jugador cuyo precio esté subiendo.
2. Esperar (referencia: ~3 días) a que la subida se **estabilice** — esa estabilización es la
   señal de venta, no "aguantar indefinidamente esperando más subida".
3. Ponerlo en venta. Con la oferta automática del mercado (±5% si nadie puja) hay opción real
   de sacar un extra, aunque sea pequeño.

Es el caso de menor riesgo: no toca la alineación, no arriesga puntos, el único coste es la
caja inmovilizada mientras se mantiene.

## Ejemplo 2 — Flip que sí cuesta plantilla (hueco real en el once)

Cuándo aplica: para poder pujar por un jugador que sube, hace falta vender a varios, y en el
caso extremo el equipo se queda sin sustituto para completar el once (**−4 puntos** por hueco
vacío).

Antes de decidir, sumar todo en la misma cuenta:

```
neto = (plusvalía esperada del jugador fichado)
     + (puntos esperados que va a aportar ese jugador)
     − (coste económico de las ventas forzadas, si es pérdida real)
     − (puntos perdidos por huecos en el once, ej. −4 por posición vacía)
```

Si `neto` no es claramente positivo, no se hace — salvo la excepción de abajo.

**Excepción "jugador estrella":** si el jugador en cuestión es de un nivel claramente superior
(ejemplo dado por el usuario: un Mbappé — mejor jugador de la temporada pasada, o uno muy
fuerte de la actual), puede compensar sacrificar algo de puntos por su reputación/calidad
aunque el cálculo estricto no salga del todo redondo. **Esto no es una excusa genérica** — hay
que confirmarlo bien (rendimiento real reciente, no solo fama) antes de usarlo para saltarse el
cálculo, igual que con cualquier jugador cuyo precio sube fuerte (ver regla de
`market_analysis.md` de buscar información real antes de opinar).

## Ejemplo 3 — Vender lo que no juega para financiar lo que sube (caso real: Raphinha, 2026-09-11)

Patrón: vender un jugador cuyo precio está **bajando** y que **no está jugando ahora mismo**
(lesionado, sancionado, sin minutos), para financiar la puja por otro jugador que **sí está
subiendo fuerte** — aunque el sustituto temporal en esa posición tampoco vaya a jugar. La
plantilla queda temporalmente en negativo unos días (permitido, ver regla inmutable arriba: es
"entre jornadas", no "al arrancar una"), y antes de que empiece la siguiente jornada se vende
el jugador recién fichado (aprovechando lo que haya subido, o al menos la oferta automática del
mercado) para volver a positivo con un extra en el bolsillo.

La rentabilidad de esta jugada es "cobrar por estar unos días en negativo a propósito" — el
coste no es el hueco de plantilla (ya estaba cubierto con jugadores que no aportaban puntos de
todas formas), es puramente el riesgo de que la venta de salida no llegue a tiempo antes del
arranque de la siguiente jornada. Por eso el paso crítico es siempre confirmar el plazo real
hasta esa jornada (`exposure.py` / checklist de la skill) antes de comprometerse.

## Ejemplo 4 — Recordatorio final

Ninguna de las jugadas de arriba es válida si el resultado es empezar una jornada en negativo,
por ningún jugador ni ninguna cantidad. Si pasa, es un fallo de cálculo o una acción indebida,
no un riesgo asumido — hay que revisar qué se hizo mal, no justificarlo como mala suerte.

## Ejemplo 5 — Fichar barato para sustituir a un titular caro de la misma posición

Patrón propuesto por el usuario 2026-09-14 ("intercambiar"): pujar por un jugador libre muy
barato en una posición donde ya tienes cubierto el mínimo, y usarlo para sustituir en plantilla
a un titular más caro de esa misma posición, vendiendo a este último. El objetivo no es mejorar
el rendimiento (el barato casi siempre puntúa peor) — es liberar caja manteniendo el mismo
número de efectivos en esa posición.

**Asimetría real descubierta al aplicarlo (importante, no es simétrico entre posiciones):**

- **Si la posición YA cumple el mínimo estructural** (ej. 3 MED con margen) y solo sustituyes
  **uno** de los titulares por el barato, sigues cumpliendo el mínimo después — el intercambio
  funciona limpio. Caso real: con 3 MED (Turrientes + Facundo Bernal + Arda Güler), ganar
  Villares (580.000€) y vender solo a Facundo Bernal (el más caro) mantiene los 3 MED.
- **Si la posición YA está en el mínimo exacto o por debajo**, un intercambio 1-por-1 **no
  arregla nada** — sigues igual de corto. Caso real: con solo 2 DEF reales (Pablo Ramón +
  Rafita, mínimo necesario 3), ganar Dani Martínez y vender a Pablo Ramón deja de nuevo solo 2
  DEF, no 3. Para posiciones por debajo del mínimo hace falta **sumar neto** (fichar sin vender
  nada a cambio), no sustituir.

**Regla práctica:** antes de proponer este intercambio, contar cuántos efectivos reales
(excluyendo lesionados/sancionados) tiene esa posición ahora mismo. Si ya iguala o supera el
mínimo (3 DEF, 3 MED en esta liga), el intercambio 1-por-1 es válido. Si está en el mínimo
justo o por debajo, no vender nada de esa posición hasta haber sumado primero.

## Aviso: una oferta automática puede quedar desactualizada con una subida de precio rápida

Caso real 2026-09-14 (Boyé, delantero en plena racha, +100-160k€/día durante 10 días seguidos):
la oferta automática del mercado que llegó un día (4.438.900€) ya estaba **151.100€ por debajo**
del precio de mercado real al día siguiente. La oferta automática se calcula sobre el valor del
jugador en el momento en que se genera — si el precio sigue subiendo con fuerza después, la
oferta se queda vieja sin que nada avise de ello.

**Regla práctica:** antes de aceptar una oferta automática (`from: null`) sobre un jugador con
`priceIncrement` fuerte o sostenido varios días, comprobar el precio de mercado **en vivo**
(`get_player`) antes de decidir — si ya se ha alejado bastante de la oferta, puede compensar
esperar al siguiente corte a ver si llega una oferta mejor, en vez de aceptar la desactualizada.
