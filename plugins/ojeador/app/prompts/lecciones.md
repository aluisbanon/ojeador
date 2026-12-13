# Lecciones aprendidas

Reglas que El Ojeador ha ido aprendiendo en TU liga, con fecha y motivo. El agente las lee
en cada pase y las respeta como órdenes. Empiezan vacías: se añaden cuando corriges una
decisión (por Telegram o con `scripts/prefs.py nota "..."`), o a mano.

Formato recomendado:

    ## L1 · Título corto (AAAA-MM-DD)
    Qué pasó, qué se decidió y cómo aplicarlo la próxima vez.

## Reglas de partida

Vienen con El Ojeador: salieron de una temporada real de uso. Puedes cambiarlas o
borrarlas; las nuevas que añadas van debajo, a partir de L8.

- **L1** — el margen de una puja depende de para qué sirve el jugador: relleno que no
  juega → suelo + unos miles. Para un jugador que va a puntuar **no hay prima "normal"**:
  medido en dos cortes consecutivos fue +0,0% cinco veces y +14,3% al día siguiente. La
  señal no es el histórico sino **si algún rival necesita esa posición y tiene
  `puja_maxima` para pagarla** — míralo en `verify_state` antes de fijar el importe.
- **L2 (maestra)** — *"no se vende a nadie si no se ha fichado"*. Listar es gratis y da
  margen de maniobra; la venta solo se cierra **después** de ganar la puja. Nunca pagues
  algo irreversible para financiar algo incierto.
- **L3** — empezar cada sesión auditando qué pasó con las decisiones anteriores.
- **L4** — el capitán es el de **mejor racha reciente**, **no se hereda entre jornadas**
  (cada jornada arranca sin capitán, incluidas las extra por aplazamiento) y conviene
  **decidirlo a última hora**: puede aparecer uno mejor o lesionarse el previsto. El once
  en cambio se puede ajustar desde que arranca la jornada anterior y reenviarlo con el
  mismo capitán es gratis.
- **L5** — cómo leer la racha de verdad (ver abajo y `player_scoring.md`).
- **L6** — el saldo negativo solo vale como puente de un intercambio ya montado, con
  oferta viva que sobreviva al momento del cargo y un −5% de colchón.
- **L7** — mínimo 2 porteros y 12 cuerpos en plantilla, siempre.
