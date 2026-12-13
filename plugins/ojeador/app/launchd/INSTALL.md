# Tareas automáticas (launchd, macOS)

Las instala `/ojeador:automatico` (o `~/.ojeador/scripts/automatico.sh instalar`).
Se generan desde estas plantillas `.plist.tpl` con tus rutas y se cargan en tu sesión.

| Tarea | Cuándo | Qué hace |
|---|---|---|
| `com.ojeador.daily` | 13:00 | **Fase 1:** analiza con Claude o ChatGPT (según `agent.motor`), simula el plan y te lo manda por Telegram. Nunca toca la cuenta. |
| `com.ojeador.execute` | cada 15 min | **Fase 2:** solo en modo automático (`dry_run=false`), ejecuta lo propuesto antes del arranque de la jornada. En modo prudente solo te recuerda lo pendiente. |
| `com.ojeador.telegram` | siempre | Bot de Telegram: `estado`, `plan`, `ok N`, `no N`, `pausa`, `sigue`, `ficha X`, `puja X` y preguntas libres. |
| `com.ojeador.morning` | 07:30 | Informe del cierre de mercado, sin usar el modelo. |
| `com.ojeador.watch` | cada hora | Avisos de ofertas, pujas, lesiones y mensajes nuevos. |
| `com.ojeador.verify` | cada hora | Comprueba que las cuentas de la liga cuadran. |
| `com.ojeador.relist` | cada 3 h | Renueva tus jugadores en venta (solo en modo automático). |
| `com.ojeador.autofill` | antes de cada jornada | Rellena huecos del once con suplentes (solo en modo automático). |
| `com.ojeador.ledgerharvester` | cada 30 min | Guarda el historial del tablón de la liga en tu Mac. |

Freno de emergencia en cualquier momento: manda `pausa` por Telegram o
`touch ~/.ojeador/state/PAUSE`. Para quitarlas todas: `automatico.sh quitar`.

El Mac tiene que estar encendido y con tu sesión iniciada a esas horas.
