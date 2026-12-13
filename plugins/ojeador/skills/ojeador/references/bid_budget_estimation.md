# Metodología: estimar presupuesto de puja de los rivales (sobre cerrado)

En esta liga (la liga) **todos los fichajes de jugadores del mercado se deciden por puja a
sobre cerrado con cierre diario a las 07:00** — no solo los traspasos entre managers, también
los jugadores "libres" (sin dueño, puestos a la venta por la liga). Confirmado por el usuario
2026-08-13: aunque el jugador esté al precio de mercado y tú pujes ahora mismo, si otro manager
puja más alto en cualquier momento antes del corte de las 07:00, se lo lleva él — no es una
compra instantánea al precio listado. Esto invalida cualquier análisis que trate el "precio de
mercado" actual como el coste real de fichar a alguien; el coste real es la puja más alta que
se presente antes del próximo cierre.

## Suelo mínimo de la puja: distinto según libre o de manager (confirmado por el usuario 2026-09-11)

La API valida `amount` contra un rango `[mínimo, maximumBid]` y rechaza con `400 "Invalid
amount"` si te sales — confirmado en vivo el 2026-09-11 (ver `api_reference.md`, sección de
`POST /api/v2/offers`). El **mínimo** de ese rango es distinto según el tipo de jugador:

- **Jugador de otro manager**: el mínimo es **el valor de mercado del jugador ESE DÍA**
  (`price` actual, el que fluctúa a diario), **no** necesariamente el precio que el manager
  vendedor haya puesto como pedido. Si el vendedor pide más que el valor de mercado actual,
  puedes igualmente ofertar **por el valor de mercado actual** (el mínimo real más bajo que
  la API aceptará) — el vendedor decide si acepta esa oferta más baja que su pedido, pero la
  API no te obliga a igualar su pedido, solo el valor de mercado.
- **Jugador libre (sin dueño)**: se lista **al precio de mercado del momento en que se
  publica**, y ese precio **queda fijo** mientras el jugador siga listado — hasta un máximo
  de **48h (dos cortes de las 07:00)**, tras lo cual desaparece del mercado si nadie se lo
  lleva. El valor de mercado real del jugador **sigue moviéndose día a día** aunque el precio
  del listado no cambie, así que puede darse un desfase real:
  - Si su valor está **bajando** mientras sigue listado, acabas pagando **más** de lo que vale
    ese jugador en ese momento si pujas al precio del listado.
  - Si su valor está **subiendo**, el listado se queda **barato** respecto a su valor real —
    una oportunidad, no un suelo artificial.

**Consecuencia práctica para calcular una puja:** antes de fijar el importe, hay que mirar
**dos precios distintos** del mismo jugador — el de su listado (`sales[].price`, el suelo real
de la API para libres) y su valor de mercado vivo (`player.price` vía `GET /player/{id}`, que
para uno de otro manager es el suelo real) — no asumir que son el mismo número. Ver
`api_reference.md` para el mensaje de error real observado y la fórmula exacta del rango.

## Qué pasa si nadie puja (oferta del mercado, no venta automática)

Confirmado por el usuario 2026-08-13 (y corregido el mismo día — ver más abajo): si al cierre
de las 07:00 **ningún manager** ha pujado por un jugador puesto a la venta, el propio mercado
(el motor del juego, no un rival) **ofrece** una cantidad de entre **-5% y +5% del valor actual
del jugador**. Es una oferta, no una venta forzosa: **el manager vendedor decide si la acepta
o no** — puede rechazarla y dejar el jugador en venta esperando una oferta mejor (de otro
manager o del mercado en un cierre posterior). En la práctica esto significa que:

- Poner un jugador a la venta no es una apuesta a ciegas: en el peor de los casos (nadie de la
  liga lo quiere) tienes garantizado al menos **recibir una oferta** cercana al valor de
  mercado (±5%) al día siguiente — pero sigue siendo tu decisión aceptarla. No asumas el
  ingreso como hecho hasta que el usuario confirme que aceptó esa oferta.
- Para jugadores de precio bajo o poco atractivos para el resto de la liga (suplentes,
  lesionados de larga duración, sin apenas producción), lo razonable casi siempre es aceptar
  esa oferta del mercado si el objetivo es liberar la plaza en la plantilla — pero indícalo
  como una recomendación de "acepta la oferta si te llega", no como si la venta ya estuviera
  hecha.
- Para jugadores que sí interesan a otros managers, esta oferta del mercado actúa como un
  **suelo orientativo** (rara vez van a ofrecerte menos de ~95% del valor listado si nadie más
  puja), pero una puja real de un rival interesado puede superarla ampliamente — no asumas que
  el resultado va a ser justo ese ±5% si el jugador tiene demanda real en la liga.
- Al calcular la caja futura de un rival (o la tuya propia) tras poner algo en venta, puedes
  usar el valor de mercado actual del jugador como una aproximación razonable del ingreso
  **si se acepta la oferta**, pero deja explícito que depende de esa decisión del manager, no
  es automático.

Como no puedes ver las pujas reales de tus rivales, el valor de este análisis es **acotar su
capacidad máxima plausible y su probabilidad de pujar fuerte**, no adivinar su intención exacta.
Presenta siempre el resultado como una estimación con su rango de incertidumbre, nunca como un
hecho.

## Reglas económicas confirmadas de la liga

- **Presupuesto inicial: 20.000.000€ para todos los managers.**
- Al crearse la liga, cada manager recibió una **plantilla inicial aleatoria** (no elegida) que
  consumió parte de ese presupuesto. El efectivo de salida de cada uno es:
  `caja_inicial(manager) = 20.000.000 − valor_de_su_plantilla_aleatoria_inicial`.
  Ese reparto no fue necesariamente igual para todos — dos managers con la misma plantilla
  inicial de 20 jugadores pueden tener valores de plantilla distintos, y por tanto caja inicial
  distinta.
- **Ingresos por jornada**: cada manager recibe un importe en efectivo tras cada jornada
  jugada. Visible en el tablón de la liga (ver abajo).
- **El tablón de la liga solo muestra la puja ganadora** de cada operación cerrada — es decir,
  el importe que pagó el comprador, no las pujas perdedoras de los demás. Esto es exactamente
  el dato que necesitas para reconstruir gasto de un rival, pero no te da ninguna información
  sobre cuánto más (o menos) podría haber pujado.
- El endpoint de liga confirma (`settings.balance: "hidden"` en la respuesta de
  `/api/v2/account`, ver `api_reference.md`) que **el saldo en efectivo de los rivales no es
  visible directamente** — de ahí que haga falta reconstruirlo con lo de arriba en vez de
  leerlo.

## Fórmula de caja estimada por rival

```
caja_estimada(rival) = caja_inicial(rival)
                       + Σ ingresos_de_jornada(rival)      [tablón]
                       − Σ pujas_ganadas_como_comprador(rival)  [tablón]
                       + Σ ventas_propias(rival)            [tablón, si se distingue del punto anterior]
```

### ⚠️ Doble conteo: excluir transacciones anteriores al snapshot base (2026-08-21)

**El error más grave detectado hasta ahora.** El `teamValue` que se usa como base **ya refleja
todas las compras/ventas anteriores al momento del snapshot**. Si además se suman esas mismas
transacciones en el flujo del tablón, se cuentan dos veces. Caso real: Rival C aparecía
con **-2.027.388€** (supuestamente penalizado por negativo) cuando en realidad tenía
**+672.712€** — su compra de 2.700.100€ del 14-ago 07:06 (anterior al snapshot) se estaba
restando dos veces. El usuario lo detectó porque en la app su equipo no salía "tachado".

```
caja = (20.000.000 − teamValue_base/(1+DERIVA))
       + Σ transacciones con  fecha > CUTOFF          <-- ¡sólo posteriores al snapshot!
       + Σ bonus de jornada (campo real de roundFinished)
```

con **CUTOFF = 1786701065** para el snapshot base del 2026-08-14 usado aquí.

**Validación triple (todas correctas):** caja propia calculada 122.880€ vs 122.900€ real
(error 20€); Rival C positivo ✔; Rival D negativo ✔.

### ⚠️ Traspasos directos entre managers: registrar SIEMPRE los dos lados (2026-08-28)

Una entrada `transfer` del tablón puede ser de dos tipos muy distintos y hay que tratarlos
distinto al construir el ledger:

- **Venta al mercado/sistema** (`content[].to` es `null`): solo hay un lado real, el vendedor
  cobra `amount`. Una sola entrada en el ledger basta.
- **Traspaso directo entre dos managers** (`content[].to` es un manager real, no `null`): hay
  **dos lados** y el ledger necesita **dos entradas**, una por cada uno: el vendedor (`from`)
  cobra `+amount` (tipo `transfer`), y el comprador (`to`) **paga `-amount`** — usar un tipo
  distinto como `transfer_buy` para no confundirlo con una venta, y restarlo en el cálculo de
  flujo igual que una entrada `market`.

**Caso real que rompió el cálculo:** el 2026-08-28 se detectó que Rival D daba
MISMATCH en la reconciliación de `teamSize` (15 + compras − ventas = 11, pero el real era 12).
La causa: el 2026-08-21 (fecha 1787679367) Mi Equipo vendió el jugador 12734
directamente a Rival D por 230.000€ — esa venta sí quedó registrada por mi lado
(vendedor, +230.000€), pero el lado de Rival D como comprador **nunca se guardó**,
así que su caja salía sobreestimada en exactamente esos 230.000€. Se recuperó el dato
cruzando snapshots antiguos guardados en `/private/tmp/home_*.json` (la única forma posible,
ya que la ventana rodante de `GET /home` ya no lo mostraba) y se añadió la entrada que
faltaba, quedando `teamSize` calculado = real (12 = 12) y la caja corregida a la baja en
230.000€.

**Regla general:** cada vez que aparezca una entrada `transfer` con `to` no nulo en el
tablón, comprobar inmediatamente que se registran AMBOS lados en el ledger antes de seguir —
no asumir que el lado comprador se captura automáticamente. Si en algún momento se pierde la
ventana del tablón antes de registrar ambos lados, la reconciliación de `teamSize` es la
única forma de detectar el agujero después.

### ⚠️ El reparto inicial SÍ fue de 15 para todos — corregido un diagnóstico erróneo (2026-08-30)

El 2026-08-29 se detectaron dos MISMATCH (Rival B y Rival C) y se concluyó, sin
verificarlo del todo, que esos dos managers habían empezado con 14 jugadores en vez de 15. Esa
conclusión **era incorrecta** — el verdadero problema era que la comparación se hizo contra un
snapshot de `league.standings` **desactualizado** (tomado antes de que esos managers cerraran
compras que ya estaban en el ledger), no contra un fallo real de reparto inicial.

**Cómo se descubrió y se corrigió (2026-08-30):** el endpoint de un rival
(`GET /api/v2/user/{rivalId}`) expone **fecha y precio exacto de compra por jugador** en el
campo `owner` de cada jugador de su plantilla actual — **si se pide con el `fields` completo**
(el mismo que se usa para el propio equipo:
`*,lineup(type,playersID,captain),players(*,fitness,team,owner),market(*,-userID),offers,-trophies`).
Pedirlo con solo `players` (sin más) devuelve únicamente el `id`, sin `owner` — de ahí que antes
pareciera que ese dato no estaba disponible para rivales. **No es cierto**: `settings.balance:
"hidden"` solo oculta el saldo en efectivo agregado, no el precio/fecha de compra por jugador.

Con esto se pudo verificar, jugador a jugador, que **el 100% de las compras registradas en el
ledger para los 8 rivales coinciden exactamente** (con un desfase de 1-2 segundos entre la
marca de tiempo del tablón y la de `owner.date`, hay que comparar con tolerancia de ±5s, no con
igualdad exacta) con lo que cada rival tiene realmente en plantilla — cero compras sin
registrar. Y recalculando `inicial_derivado = teamSize_real − compras − ventas` con datos
frescos (no el snapshot viejo), **los 9 managers, sin excepción, dan exactamente 15** — el
reparto inicial sí fue uniforme. Se revierte la excepción de 14 documentada el día anterior.

**Regla para el futuro: ante cualquier MISMATCH de `teamSize`, antes de concluir nada (ni
"falta una entrada" ni "el inicial era distinto"), volver a auditar con este método** —
consulta directa al endpoint del rival con el `fields` completo, comparando jugador a jugador
contra el ledger — en vez de aceptar una explicación no verificada. Es la única vía que da
certeza total sobre las compras; las ventas solo se pueden confirmar vía tablón (un jugador
vendido desaparece de la plantilla del rival sin dejar rastro propio), pero si el
`inicial_derivado` da 15 limpio para los 9 managers a la vez, es una señal estadística muy
fuerte de que también las ventas registradas están completas.

### Segunda vía de validación: reconciliar `teamSize` (2026-08-22)

Además de contrastar la caja calculada contra la caja real propia, se puede validar la
**integridad del ledger de un rival concreto** reconstruyendo su `teamSize` solo a partir de
las transacciones registradas: `teamSize_esperado = 15 (reparto inicial, uniforme para los 9 managers — ver arriba) + compras
− ventas`
(contando solo las entradas con `user_id` = ese rival). Si el resultado no coincide con el
`teamSize` real que da `league.standings`, hay entradas perdidas o duplicadas en el ledger
para ese manager en concreto — es una señal de alarma independiente de si la cifra de caja
"parece" razonable. Verificado con Rival B (2026-08-22): 15 + 4 compras − 5 ventas = 14,
coincide exacto con el `teamSize` real de la API. Usar esto como chequeo rápido antes de dar
por buena la caja de un rival, sobre todo si tiene mucha actividad reciente.

**Cómo calibrar CUTOFF y DERIVA al empezar de cero:** usar la caja real propia
(`team.balance`, dato exacto) como ancla y ajustar hasta que el cálculo la reproduzca; luego
contrastar contra cualquier señal externa disponible (equipos "tachados" en la app = empezaron
en negativo). Nunca dar por bueno el modelo sin al menos una validación cruzada.

### Ledger persistente (obligatorio) — y ya no depende solo de no perderse ninguna ventana

`GET /home` sólo devuelve una ventana de ~8 entradas del tablón: **las transacciones antiguas
desaparecen de esa respuesta**. Hay que ir acumulándolas en `data/ledger.json` (dentro de la
skill) fusionando cada snapshot nuevo, o los cálculos se corrompen en silencio según avanza la
temporada. Formato: `entries` con clave `tipo|fecha|jugador|userId` (idempotente) y `bonuses`
con clave `roundId|userId`.

**Corrección importante (2026-09-11): las transacciones antiguas SÍ son recuperables por API,
solo no por `/home`.** Encontrado inspeccionando el tráfico real de la web (Claude in Chrome):
`GET /league/{leagueId}/board?offset=N&limit=M` pagina el tablón COMPLETO de la liga, sin el
límite de ventana de `/home` — verificado que llega hasta antes del inicio de la Jornada 1
(creación de la liga) sin cortes. Ver `api_reference.md` para el detalle del endpoint.
`ledger_harvester.py --full` hace un backfill completo con esto y fusiona con
`merge_board()` (mismo formato de item que `/home`, no hace falta tocar esa función). Ya no
hace falta fiarse al 100% de que el harvester horario no se pierda ninguna ventana — se puede
re-auditar el histórico entero cuando se quiera con `--full` (es de solo lectura, seguro de
correr las veces que haga falta).

**Validación real tras el primer backfill completo (2026-09-11):** 278 entradas recorridas en
10 páginas, de las cuales el harvester incremental ya tenía 276 — solo 2 nuevas. Pero el propio
backfill destapó un bug de datos ya existente: una venta real duplicada en el ledger de
Mi Equipo (jugador 24326, mismo importe, dos entradas con fechas separadas por 4,4
horas — fuera de la ventana de deduplicación de 15 minutos de `_duplicate()`, así que se coló
sin detectar). Se detectó con la reconciliación de `teamSize` (ver más abajo) y se corrigió a
mano. **Lección: tras cualquier backfill grande, repetir la reconciliación de `teamSize` de los
9 managers antes de dar el ledger por bueno** — es la única señal que detecta este tipo de
duplicado con fechas muy separadas.

### Factor de corrección de deriva, calibrado 2026-08-20 (¡usar siempre!)

El atajo `20M − teamValue` falla porque el `teamValue` del snapshot **ya incluye la
revalorización acumulada** de la plantilla desde que se creó la liga — no es el valor original
del reparto inicial. Calibrado con un caso real de caja conocida (Mi Equipo, 2026-08-20):

```
valor_plantilla_original ≈ teamValue_snapshot / (1 + DERIVA)
caja_inicial_corregida    = 20.000.000 − valor_plantilla_original
caja_estimada             = caja_inicial_corregida + flujo_neto_tablón + Σ bonus_de_jornada
```

con **DERIVA = 0.0342** para snapshots del 2026-08-14 (la plantilla se había revalorizado un
3,42% respecto al reparto inicial). Validación: da 122.880€ frente a una caja real de
122.900€ (error de 20€), mientras que el atajo sin corregir daba −380.100€ (desviación de
503.000€, subestimando sistemáticamente).

**Ojo:** `DERIVA` depende de la fecha del snapshot de `teamValue` usado como base — si se usa
un snapshot más tardío, la deriva acumulada es mayor. Recalibrar siempre que se pueda con un
caso de caja real conocida (la del propio usuario, vía `team.balance`), comparando el
resultado del cálculo contra el dato real y ajustando el factor.

**Bonus de jornada:** desde 2026-08-20 el tablón incluye entradas `roundFinished` con el
desglose exacto por manager (`results[].points`, `results[].bonus`, `reason.bonusPoint` /
`reason.bonusFixed`) — usar ese dato real en vez de estimar la fórmula, es exacto y cubre a
todos los rivales de golpe.

**⚠️ Corrección importante 2026-09-12: NO faltaba el dato, había un bug de lectura.** El
párrafo anterior (escrito 2026-09-11) decía que `--full` no recuperaba `roundFinished` de J3/
J4/J6 — **eso era un error de análisis, no un hueco real de datos.** `merge_board()` tuvo un
cambio de esquema entre distintos momentos: las entradas antiguas (J1/J2/J1-aplazada) guardan
`"round": "Jornada 1"` (nombre, string) + un campo `"round_id"` aparte (int); las entradas más
nuevas (J3/J4/J6) guardaban `"round": 4902` (el id numérico directo) **sin** `"round_id"`. El
análisis que concluyó "solo J1/J2/J1-aplazada están capturadas" filtraba con
`if 'round_id' in v`, que descartaba en silencio las entradas del esquema nuevo — **el dato de
J3/J4/J6 estaba en `ledger.json` todo este tiempo**, solo mal indexado para esa lectura
concreta. Corregido 2026-09-12: `merge_board()` ahora escribe siempre el mismo esquema
(`round` = nombre, `round_id` = int), y las 27 entradas antiguas con esquema nuevo se
normalizaron a mano una vez. **Lección: cualquier análisis puntual sobre `ledger.json` debe
comprobar los dos nombres de campo posibles antes de concluir que falta un dato — o mejor,
re-normalizar el fichero primero.**

### Fórmula real del bono de jornada — corregida con el desglose completo (2026-09-12)

La fórmula de abajo (500k + 50k/punto) **es solo la base**, no el bono completo — hay hasta
otros dos componentes que se suman cuando aplican, encontrados inspeccionando con Claude in
Chrome el endpoint `GET /rounds/league/{roundId}` (ver `api_reference.md`), que da el
desglose real por manager en `lineup.bonuses`:

```
bono_manager = bonusFixed (500.000€, siempre)
             + bonusPoint (50.000€ × puntos de esa jornada, siempre)
             + bonusIdealLineup (300.000€, SOLO si aplica -- criterio exacto sin confirmar,
               probablemente tener la alineación "ideal" de esa jornada según algún ranking)
             + bonusRoundMVP (500.000€, SOLO si aplica -- probablemente el "Super Pica" del As)
```

Y una cuarta condición que ANULA todo lo anterior: si `lineup.count` es `false` (visto en 2
casos reales: Rival D J2 con 20 pts, Rival H J6 con 6 pts), **el bono es 0€
completo**, sin importar los puntos — parece penalizar algo relacionado con la alineación de
esa jornada (no guardada a tiempo, inválida, o similar; sin confirmar la causa exacta), aunque
los puntos sí cuentan para el total de liga.

Validado con las 54 entradas reales disponibles ahora (9 managers × 6 jornadas: J1, J2,
J1-aplazada, J3, J4, J6): la fórmula base explica 46/54 exactas; las 8 restantes se explican
todas por `bonusIdealLineup`/`bonusRoundMVP` (+300k, +500k, o ambos +800k -- caso real:
Mi Equipo J4, 73 pts, bono real 4.950.000€ vs 4.150.000€ de la fórmula base) o por
`count: false` (bono 0€ pese a tener puntos). Con esto, **100% de las entradas quedan
explicadas** — ya no hay ninguna excepción sin resolver.

**Para el detalle completo por manager** (no solo el total), llamar
`biwenger_client.py round-league <roundId>` en vez de fiarse de la fórmula — da el desglose
exacto `lineup.bonuses` además de los puntos, el once usado y el capitán de esa jornada para
cada manager de la liga de una sola llamada. Útil también para rellenar retroactivamente
cualquier jornada que el harvester se hubiera perdido en su momento.

`scripts/round_bonus.py` (comando `bono` en Telegram) sigue usando solo la fórmula base para
proyectar el bono de la jornada EN CURSO con los puntos ya confirmados -- no puede saber de
antemano si aplicará `bonusIdealLineup`/`bonusRoundMVP`/`count:false` hasta que la jornada
cierre del todo, así que su proyección es un suelo mínimo conservador, no la cifra final exacta.

**⚠️ Bug real corregido 2026-09-12: usaba el once EN VIVO, no el bloqueado en el kickoff.**
`round_bonus.py` leía `team.lineup.playersID` (el objeto en vivo, que Biwenger va actualizando
según compras/ventas posteriores al inicio de la jornada) en vez del once real congelado en el
kickoff. Caso real que lo destapó: tras vender a Bright Ede (DEF) y Barja (MED) la misma noche
que empezó J5 (a propósito, plan de "flip" ya documentado en `market_flipping.md`), el objeto
en vivo mostraba a Copete (nuevo DEF) rellenando el hueco de Ede, pero **ningún reemplazo para
el de Barja — mostraba `None`**, interpretado erróneamente como un hueco vacío real con -4
puntos de penalización. **Falso**: un jugador vendido DESPUÉS del kickoff sigue puntuando con
normalidad para esa ronda ya bloqueada, la venta no le quita el resultado de su partido.
Corregido: ahora usa `round-league {roundId}` → mi entrada en `standings[].lineup.players`
(el snapshot congelado del kickoff, con `count: true/false` como señal real de validez) en vez
de `team.lineup`. Regla general: **para el once real de una ronda que ya empezó, usar siempre
`round-league`, nunca `team.lineup`** — este último representa "mi plantilla en este momento
proyectada sobre huecos", no lo que se congeló para puntuar.

**Precisión residual sin resolver:** reproduciendo el total real de J4 (73 puntos confirmados
por `lineup.points`) sumando los informes individuales de `get_player()` para cada titular del
once congelado (con el capitán duplicado), solo se llega a 70 -- **quedan 3 puntos sin
explicar**, probablemente de la misma familia de problema que la inestabilidad de picas vista
en `cf.biwenger.com/rounds/{competition}` (ver más arriba): algún modificador de liga/picas que
`get_player()` tampoco aplica del todo. No investigado a fondo por ahora. Consecuencia
práctica: la proyección en vivo de `round_bonus.py` puede quedarse ligeramente CORTA respecto
al resultado final, nunca pasarse -- sigue siendo válida como suelo mínimo, no como cifra
exacta.

Sin verificar todavía en una jornada realmente en curso hasta el cierre completo -- primera
prueba real en curso con J5 (2026-09-12).

### Corrección confirmada 2026-08-17: el atajo tiene deriva real, usar el ledger completo

El atajo de abajo (`20M − teamValue`) **asume que caja+teamValue se mantiene constante en
20M**, pero eso se rompe en cuanto un jugador que mantienes en plantilla sube o baja de precio
sin que haya habido ninguna operación — su valor cambia, tu caja no. Verificado con datos
reales: reconstruyendo la caja de los 8 rivales con el ledger completo del tablón (todas las
entradas `market`/`transfer` desde el primer cierre de la liga) y comparándolo contra el
atajo, las diferencias fueron de **hasta 755.000€** en un rival concreto (Rival G), y
en otro caso (Rival D) la diferencia cambió la conclusión: el atajo decía que NO le
llegaba la caja para pujar por un jugador de 8.55M€, y con el ledger real **sí le llegaba**.
**Por defecto, para cualquier decisión de puja real, reconstruir con el ledger completo, no
solo el atajo** — el atajo solo vale como primera aproximación rápida o cuando no se dispone
de suficiente historial del tablón.

Método: para cada rival, coger el `teamValue` más antiguo capturado (idealmente de antes de su
primera operación visible en el tablón) como base, calcular `caja_inicial = 20M −
teamValue_base`, y sumar el flujo neto real de todas las entradas del tablón donde aparece
(`+amount` en `transfer` donde es `from`, `-amount` en `market`/`transfer` donde es `to`).
Ojo: el tablón en vivo (`GET /home`) solo devuelve una ventana reciente (~8-10 entradas) — para
tener el histórico completo hace falta ir guardando snapshots según avanza la sesión, no se
puede reconstruir todo desde una sola llamada tardía.

### Atajo práctico mientras la liga sigue en pretemporada / sin traspasos cerrados

Si todavía **no se ha cerrado ningún traspaso entre managers en toda la liga** (compruébalo:
`home.board` sin entradas de tipo compra/venta resuelta, o pregúntale al usuario), entonces el
`teamValue` de cada rival en `/api/v2/league` (standings) **todavía es su plantilla aleatoria
inicial sin tocar** — con lo que:

```
caja_estimada_ahora_mismo(rival) ≈ 20.000.000 − teamValue(rival)   [dato de standings, en vivo por API]
```

Esto deja de ser válido en cuanto ese rival cierre su primer traspaso — a partir de ahí, usa la
fórmula completa con el tablón. Como referencia de calibración: el propio usuario, a
2026-08-13, tiene ~15M de valor de plantilla + ~5M de caja ≈ 20M — coherente con el
presupuesto inicial, lo cual confirma que el modelo es correcto mientras no haya movimientos.

## Cómo construirlo con lo que tengas disponible

- Fuente principal: el **tablón de la liga** (`home.board` por API, o navegador/pegado en modo
  manual). Reconstruye operación a operación: cada entrada de compra resuelta te da comprador +
  jugador + importe pagado; cada entrada de ingreso de jornada te da manager + importe recibido.
  El formato exacto de estas entradas en el JSON de la API aún no se ha observado (la liga
  llevaba 0 traspasos cerrados a 2026-08-13) — la primera vez que aparezca una, documenta su
  forma real en `api_reference.md` en la sección de tablón.
- Si te falta parte del historial (log incompleto, o solo tienes datos desde cierta fecha),
  dilo explícitamente y marca el resultado como **cota mínima o máxima**, no como cifra exacta.

## Cómo usarlo para calibrar tu propia puja

1. Identifica qué rivales podrían competir de verdad por el jugador en cuestión (caja estimada
   ≥ rango de precio esperado).
2. Cruza con necesidad real (`rival_profiling.md`): un rival con caja pero sin hueco en esa
   posición puja con menos convicción que uno que la necesita de verdad.
3. La puja que importa no es el precio actual del jugador, sino **la puja más alta que se
   vaya a presentar antes del cierre de las 07:00**. Estima esa cifra como:
   ```
   puja_rival_esperada ≈ valoración_del_jugador_para_ese_rival + prima_por_necesidad
   ```
   donde la prima por necesidad crece con: (a) cuántos rivales más también lo necesitan (más
   competencia → prima más alta), (b) si les cubre una carencia urgente (lesión de su titular
   en esa posición) frente a un simple "estaría bien tenerlo", y (c) cuánta caja les sobra por
   encima de lo que necesitan guardar para otras jornadas — un rival con caja de sobra se puede
   permitir pagar más de prima sin dolerle.
4. Tu propia puja recomendada: supera la `puja_rival_esperada` de tu rival más peligroso con un
   margen razonable, aplicando la misma lógica de prima según **tu propia necesidad** del
   jugador — no hinches la puja más de lo necesario, cada euro por encima de lo que hiciera
   falta para ganar es dinero tirado (y aquí, al ser sobre cerrado, no hay forma de saber "por
   cuánto has ganado" para ajustar la próxima vez salvo por lo que el tablón revele después).
5. Nunca la des como cifra exacta segura: da una **puja recomendada + un rango**, y dilo con la
   incertidumbre explícita. Por ejemplo: "a Carlos le calculo ~8.4M de caja libre ahora mismo,
   así que salvo que le sobre presupuesto de más, difícilmente supera los 9M; yo pujaría
   9.5-10M para tener margen — recuerda que se resuelve al cierre de las 07:00, no ahora."
6. Si dos o más rivales podrían superarte de todas formas (mucha caja + necesidad real), dilo
   sin rodeos en vez de sugerir una puja con pocas opciones reales de ganar — mejor redirigir el
   presupuesto del usuario a un objetivo menos disputado.

## Riesgo confirmado: venta de última hora de un rival justo antes del cierre (2026-08-29)

**Caso real:** se pujó por Aubameyang (listado a 9,26M€, sin dueño) subiendo hasta 9,45M€ tras
confirmar que solo Victor Almendros Morón tenía techo de puja (`maximumBid`) por encima de esa
cifra (9,44M€) y el resto claramente por debajo (Rival B estimado en 9,33M€). Se perdió: se
lo llevó **Rival B por 10.142.000€**. Causa: unas horas antes del cierre (mismo día),
Rival B vendió un jugador que tenía en cartera por 4.303.100€ — venta no capturada por el
snapshot usado para el análisis (tomado antes de esa venta) — lo que le subió el techo real de
~9,33M€ a ~13,6M€, muy por encima de lo pujado.

**No es un fallo del modelo de `maximumBid`** (sigue siendo el límite duro correcto, verificado
que cuadra exacto una vez se incluye la venta) — es una limitación estructural: no hay forma de
ver los movimientos de un rival entre la última consulta propia y el cierre de las 07:00.

**Mitigación a aplicar en pujas importantes:** si el margen contra el rival más peligroso es
ajustado, **volver a comprobar el mercado justo antes del cierre** (o lo más tarde posible)
buscando ventas recientes de rivales con techo de puja cercano al tuyo — una venta de última
hora de alguien que antes no tenía margen suficiente es la señal de que se está preparando para
pujar fuerte. No garantiza detectarlo a tiempo (la venta puede ocurrir después de la última
comprobación), pero reduce la ventana de sorpresa.

## ⚠️ Límite real del método DERIVA: falla con plantillas muy concentradas (2026-09-15)

El método (una única `DERIVA` escalar, calibrada con la caja real propia, aplicada por igual a
`teamValue` de todos) **asume que todas las plantillas suben de valor al mismo ritmo
porcentual** — asunción que se rompe si un manager tiene uno o dos jugadores que concentran una
parte grande de su valor total y se revalorizan muy por encima de la media.

**Caso real que lo destapó:** tras fichar a Raphinha (subió de 19,58M a >20M en días), pasó a
ser el **39,4% de todo mi `teamValue`** — al recalibrar `DERIVA` con mi caja real como ancla,
salió inflada (2,49, un 249% de revalorización implícita) porque el cálculo no distingue "mi
plantilla subió mucho" de "Raphinha en particular subió mucho". Al intentar corregirlo
excluyendo a Raphinha del ancla, la nueva `DERIVA` (1,11) aplicada de vuelta a mi propio
`teamValue` completo dio una caja de **−7.891.232€, incompatible con mi caja real conocida
(+1.659.567€)** — la prueba de que el método no tiene arreglo simple: no hay un solo número de
recalibración que sirva a la vez para "mi equipo con un outlier" y "el resto de la liga sin
saber si ellos también tienen outliers".

**Rival E tiene el mismo problema, probablemente peor**: Budimir (11,84M) + Konaté
(5,09M) suman el **48% de su `teamValue`** — concentración muy alta en solo 2 jugadores,
revalorización casi seguro distinta a la media del resto de su plantilla.

**No hay snapshot histórico real del `teamValue` de los rivales desde el inicio de la liga**
(el primer snapshot diario guardado es del 2026-08-30, dos semanas después del `CUTOFF` usado
en la fórmula) — sin ese dato no hay forma de calcular esto con precisión real cuando hay
concentración alta, solo la aproximación de deriva uniforme, que sabemos que falla en estos
casos.

**Regla práctica a partir de ahora:** antes de dar una cifra de caja estimada de un rival como
si fuera fiable, comprobar rápido si tiene 1-2 jugadores que concentren una parte grande de su
`teamValue` (ej. >35-40%) — si es así, avisar explícitamente de que la estimación puede estar
significativamente sesgada en cualquier dirección, no dar el número con la confianza habitual.
Esto aplica también a mi propia caja estimada si alguna vez se necesitara sin el dato real
(`market.status.balance`) a mano — con Raphinha en plantilla, cualquier estimación mía vía
`teamValue` sería igual de poco fiable que la de un rival.

### ✅ SOLUCIÓN DEFINITIVA (2026-09-15): olvidar `teamValue` y `DERIVA` por completo

**Todo el enfoque basado en `teamValue` + `DERIVA` era innecesario y estaba mal.** El error de
raíz, detectado por el usuario al ver que Rival E salía con +12M cuando en la app estaba
en **−2,5M**: la fórmula restaba **solo el valor de los jugadores originales que el manager aún
conserva**, cuando el presupuesto de 20M se gastó en **los 15 jugadores del reparto inicial
completo**, incluidos los que ya vendió. En Rival E eso significaba restar 3,67M (sus 5
supervivientes) en vez de ~16M (su reparto completo) — un error de ~12M, exactamente la
magnitud de la discrepancia.

**La fórmula correcta no necesita `teamValue`, ni `DERIVA`, ni `CUTOFF`, ni NINGUNA estimación
— todo son datos reales obtenibles:**

```
caja(manager) = 20.000.000
              − Σ precio_el_13-ago de cada uno de sus 15 jugadores del reparto inicial
              + Σ flujo de TODA la temporada (ventas − compras del ledger, SIN cutoff)
              + Σ bonos de jornada
```

**Cómo obtener cada término (nada se estima):**

1. **Reconstruir el reparto inicial de 15** de cualquier manager, sin snapshots históricos:
   - jugadores que **aún conserva** del reparto = los de su plantilla actual cuyo `owner` NO
     trae `price` (vía `GET /user/{id}` con el `fields` completo);
   - jugadores del reparto que **ya vendió** = aquellos cuya **PRIMERA operación cronológica**
     en el ledger es una venta (`transfer`). **No vale con "vendió y nunca compró"**: si un
     manager vende un jugador del reparto y más tarde lo **vuelve a comprar**, ese filtro
     ingenuo lo descarta y la reconstrucción se queda en 14. Caso real: Rival C con
     Becerra (vendido 19-ago, recomprado después) — con el filtro ingenuo daban 14 y su caja
     salía 150.000€ optimista.
   - La suma de ambos grupos tiene que dar **exactamente 15**. Si no da 15, hay un fallo de
     datos o de lógica — investigarlo antes de dar la cifra por buena (ver más abajo).
2. **Valorar cada uno de esos 15 al precio de inicio de temporada**: `get_player(id)` →
   `prices[]` es el histórico diario `[[YYMMDD, precio], ...]`; coger el primer registro con
   `fecha >= 260813` (13-ago-2026, fecha de `owner.date` del reparto inicial).
3. **Flujo y bonos**: del ledger, **sin ningún `CUTOFF`** — el `CUTOFF = 1786701065` existía
   solo para no duplicar con el snapshot de `teamValue` del método viejo; sin `teamValue` ya no
   pinta nada y **excluía por error 9 transacciones reales del primer día de temporada**.

**Validación (2026-09-15), dos anclas independientes:**
- Mi caja calculada = **929.567€**, idéntica al euro a mi saldo real (`market.status.balance`).
  **Error: 0.**
- Rival E = **+139.400€** (positivo), coincidiendo con lo que el usuario veía en la app —
  y corrigiendo una cifra previa errónea de −2,5M que venía de un snapshot de plantillas
  desactualizado (ver abajo).
- Los valores del reparto inicial salen todos en **14,88M–15,05M** para los 9 managers (con la
  lógica ya corregida) — confirma que el reparto fue de valor prácticamente igual para todos, y
  sirve de chequeo de sanidad: si a alguien le sale muy fuera de ese rango, hay un error de
  reconstrucción.

**Cifras de referencia:** se calculan con tu liga; aquí no se publican las de ninguna real.

**Segundo chequeo de sanidad, independiente:** `15 + compras − ventas` (del ledger) debe dar el
`teamSize` real de `league.standings` para los 9. Si cuadra para todos pero la reconstrucción
del reparto no da 15, el fallo está en la lógica de reconstrucción (como el caso Becerra), no
en datos que falten.

**⚠️ Trampa real: el snapshot de plantillas caduca en minutos.** Usar una lista de plantillas
capturada hace un rato hace que un jugador vendido entre medias se cuente **dos veces** (como
"aún conservado" y como "vendido del reparto"), inflando su valor inicial y falseando la caja.
Caso real: Rival E dio 16 iniciales en vez de 15 porque el snapshot era de 2h antes de
que vendieran a Víctor García; con datos frescos pasó de −290.600€ a +139.400€. **Refrescar
SIEMPRE las plantillas justo antes de calcular, y comprobar que cada manager da exactamente 15.**

**Lección metodológica:** cuando un cálculo estimado contradiga lo que el usuario ve en la app,
la app tiene razón — usar esa discrepancia para encontrar el error estructural, no parchear el
modelo con factores de corrección. Tres intentos de parche fallaron (recalibrar `DERIVA`
excluyendo outliers, aplicarla solo a supervivientes, dar un rango de 1,5M de ancho) antes de
ver que el modelo entero sobraba y que **todos los datos necesarios ya estaban disponibles**.
Si la respuesta sale como un rango ancho, casi siempre significa que falta encontrar el dato
exacto, no que el dato no exista.

## La oferta automática NO se regenera sola en cada corte -- solo al liberarse

Confirmado empíricamente (2026-09-23 a 2026-09-25) con la oferta automática sobre Boyé
propio (listado, sin dueño interesado): la oferta que el motor genera cuando nadie puja
por un jugador tuyo **se queda fija** aunque pasen más cortes de las 07:00 sin que hagas
nada -- no se actualiza sola al valor del día, por mucho que el jugador siga subiendo (o
bajando) de precio.

**Caso real:** oferta de Boyé generada 22-sep 07:05 (4.960.800€). El corte del 23-sep
07:00 pasó de largo **sin tocarla** -- seguía igual, ya un 1,8% por debajo del valor real
del momento. Solo cambió cuando se **rechazó** (24-sep 00:03): en el siguiente corte
(24-sep 07:05) apareció una oferta nueva, recalculada sobre el valor de ESE momento
(5.219.400€, entonces un 2,1% por encima del valor). Repetido el mismo patrón el
25-sep: la nueva oferta tampoco se movió sola durante ~28h hasta rechazarla otra vez.

**Consecuencia práctica:** si quieres una oferta que refleje el valor actual de un
jugador que sube (o simplemente quieres "tirar de nuevo los dados" con el ±5%), **rechazar
la oferta vieja es la única forma de forzar que se genere una nueva** en el próximo
corte -- esperar sin rechazar no sirve de nada, la oferta se queda congelada
indefinidamente. Rechazar no cuesta nada y el jugador sigue listado, pero sí implica
quedarte sin ninguna oferta activa hasta el siguiente corte (~24h de margen si rechazas
justo después de una, mucho menos si rechazas justo antes) -- solo hazlo si no hay
urgencia real de vender ya mismo.

## Dinero extra "a un clic": jugadores listados por el rival que ya pasaron un corte

Añadido 2026-09-22, a petición del usuario, tras detectar el caso real de Rival A
(ver más abajo). El `maximumBid` estimado de un rival con el método del ledger (arriba) es
su techo **con su plantilla actual tal cual está ahora** — pero si tiene jugadores propios
**listados en venta**, puede transformar plantilla en caja **en cualquier momento**, no solo
en el corte de las 07:00, y eso sube su techo real de golpe.

**Por qué "ya pasaron un corte" importa:** una venta de un manager (no libre) se resuelve
cuando él acepta una oferta — no hay plazo fijo (ver "Contexto de esta liga" en `SKILL.md`).
Pero si nadie ha pujado por ese jugador, en cada corte de las 07:00 el motor del mercado le
ofrece automáticamente entre **-5% y +5%** de su valor (ver más arriba, "Qué pasa si nadie
puja"). Esa oferta **queda ahí, aceptable en cualquier momento posterior**, no caduca con el
corte que la generó. Así que: **un jugador listado por un rival desde antes del último corte
de las 07:00 significa que, con altísima probabilidad, ese rival ya tiene una oferta viva
esperando su aceptación** — dinero que puede materializar "ahora mismo", sin esperar a nada,
justo antes de que se resuelva tu puja importante.

**Cómo detectarlo:** `GET /market` (`data.sales[]`) lista TODOS los jugadores en venta de la
liga, con `user` (el manager vendedor, `null` si es libre) y `date` (cuándo se listó). Filtra
por el rival que te preocupa y compara `date` contra el corte de las 07:00 más reciente ya
pasado:

```
listado.date < último_corte_07:00_pasado  →  probable oferta ya viva, dinero "a un clic"
listado.date > último_corte_07:00_pasado  →  aún no ha pasado por el motor del mercado;
                                              lo hará en el PRÓXIMO corte — si ese corte
                                              coincide con el que resuelve tu propia puja,
                                              es una carrera, no una ventaja para ti
```

**Impacto en su techo de puja real, estimado:**

```
extra_caja_min ≈ precio_listado × 0.95      (suelo de la oferta automática, conservador)
extra_caja_max ≈ precio_listado × 1.05
maximumBid_potencial ≈ maximumBid_actual + extra_caja − 0.25 × precio_listado
                     ≈ maximumBid_actual + (0.70 a 0.80) × precio_listado   [regla rápida]
```

(la resta del 25% es porque al vender, su `teamValue` baja en el valor de ese jugador, y el
propio `maximumBid` depende de `teamValue` — ver fórmula real en `api_reference.md`).

**Caso real que lo confirmó (2026-09-22):** estudiando una puja por Rodri (suelo 13.660.000€,
libre), el cálculo con el método base decía que Rival A se quedaba corto por solo
846.668€ (12.813.332€ de techo). Pero tenía listado a un jugador de **10.930.000€ desde el
2026-09-21 09:17**, ya pasado por el corte del 22-sep — con el método de arriba, su techo
real potencial sube a **~20,5M€**, muy por encima del suelo de Rodri. La conclusión de "nadie
puede pujar" era **falsa** hasta que se comprobó esto: pasó de "puja segura sin competencia"
a "riesgo real concentrado en un rival concreto".

**Regla operativa:** antes de dar una puja por "sin competencia real" basándote solo en
`maximumBid` actual, **revisa siempre `market.sales[]` filtrado por cada rival cuyo techo
esté a menos del 100% de holgura** del precio que vas a pujar, y suma este dinero potencial.
Si el listado es de antes del último corte, trátalo como capacidad real, no hipotética.
Preséntalo siempre con su rango (min/max), nunca como una cifra exacta — sigue siendo una
estimación de lo que el rival PODRÍA hacer, no de lo que hará.

## Timing de listados como señal de intención (no solo de capacidad)

Añadido 2026-09-25, a petición del usuario. Las dos secciones anteriores ("dinero
extra a un clic" y la fórmula del ledger) responden a **si un rival PUEDE llegar** al
suelo de un objetivo. Esta responde a una pregunta distinta y complementaria: **¿está
intentándolo de verdad, o es casualidad que tenga capacidad?**

**Caso real que lo confirmó:** Yamal (libre, suelo 23,11M) apareció el 24-sep a las
07:05. Rival B, que hasta entonces no tenía nada fuera de lo normal listado,
publicó **3 jugadores de peso esa misma tarde (15:30, ~8h después)** y **2 más a la
mañana siguiente**, hasta llenar su cupo completo de 5 con ~25,3M de valor real. Su
techo sin vender nada (21,18M) seguía por debajo del suelo, pero la correlación
temporal (listados masivos justo tras la aparición del objetivo) es la prueba de que
no es gestión rutinaria: es una liquidación dirigida a financiar esa puja en concreto.

**Cómo usarlo, paso a paso, en cualquier puja por un objetivo que te importe (caro o
barato):**

1. Anota la fecha/hora exacta en que el objetivo apareció en el mercado
   (`sales[].date` en `market`).
2. Para cada rival con techo cerca o por debajo del suelo del objetivo, mira
   `sales[].date` de SUS listados propios. Un salto de actividad (varios listados de
   golpe, sobre todo de valor alto) **poco después** de la fecha del objetivo es la
   señal -- horas o el mismo día, no una coincidencia dentro de su ritmo normal de
   listados.
3. Si la señal aparece, **usa el techo POTENCIAL (con esas ventas) para juzgar si
   compite, no el techo actual sin vender** -- el rival probablemente ya sabe que le
   falta y está resolviéndolo activamente, así que jugar con el número de hoy
   subestima el riesgo.
4. Cruza con L12 (`## Dinero extra "a un clic"` más arriba): si algún listado del
   rival ya pasó un corte sin venderse, ese dinero puede estar disponible para él
   en el momento que quiera aceptar la oferta, no en un futuro incierto.
5. **No hace falta que sea una estrella.** La misma lógica aplica a un objetivo de
   500.000€: un rival que lista 2-3 jugadores el mismo día que aparece un libre
   barato que a él le encaja está haciendo la jugada a menor escala. Revisa esto
   siempre que el usuario pregunte "¿puede pujar fulano por X?", no solo en fichajes
   grandes.
6. Una insinuación de un rival ("puedo pujar por X") **no es un farol solo porque su
   número de hoy no llegue** -- compruébalo con este método antes de descartarla.

## Aviso importante

Esto es una estimación bajo incertidumbre por diseño — la puja a sobre cerrado con cierre diario
significa que estás acotando, no leyendo, a tus rivales, y que el precio que ves en el mercado
en cualquier momento del día **no es el precio real de cierre**. Presenta siempre la cifra como
un cálculo con sus supuestos explícitos (caja inicial estimada de cada rival, si el tablón está
completo, si ya hay traspasos cerrados que invalidan el atajo de `teamValue`). Si el cálculo
depende de un dato que no tienes confirmado, márcalo como no verificado antes de apoyar en él
una recomendación de puja importante — una puja mal calibrada por una estrella es cara de
corregir, y aquí además pierdes automáticamente si alguien puja un euro más antes del cierre.
