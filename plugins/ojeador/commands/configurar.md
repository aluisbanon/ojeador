---
description: Instala y configura El Ojeador (cuenta de Biwenger, liga, aviso legal)
argument-hint: "[opcional: el nombre de tu liga]"
---

Usa la skill `ojeador`. Configura El Ojeador paso a paso, en este orden y sin saltarte ninguno:

1. **Instalar o actualizar.** Ejecuta `bash "${CLAUDE_PLUGIN_ROOT}/app/instalar.sh"`. Copia el código a
   `~/.ojeador` sin tocar los datos que ya hubiera. Si `${CLAUDE_PLUGIN_ROOT}` no está definido, busca
   `app/instalar.sh` dentro de la carpeta de este plugin en `~/.claude/plugins/`.
2. **Ver qué falta.** `python3 ~/.ojeador/scripts/configurar.py estado`.
3. **Aviso legal.** Enséñale un resumen claro de `~/.ojeador/AVISO-LEGAL.md` (no oficial, usa su propia
   cuenta bajo su responsabilidad, debe revisar las condiciones de Biwenger, sin garantías, sus datos se
   quedan en su Mac, modo prudente por defecto) y dile dónde leerlo entero. Pregúntale explícitamente si lo
   acepta. **Solo si dice que sí**, ejecuta `configurar.py aceptar`. Si no acepta, El Ojeador funcionará
   solo para consultar: díselo y sigue.
4. **Credenciales de Biwenger.** Tú nunca debes ver ni escribir su contraseña. Pídele que ejecute él
   estos dos comandos escribiéndolos con `!` delante (macOS le pedirá el valor sin mostrarlo):
   `! security add-generic-password -U -a "$USER" -s ojeador-biwenger-email -w`
   `! security add-generic-password -U -a "$USER" -s ojeador-biwenger-password -w`
5. **Elegir liga.** `configurar.py ligas`, enséñale sus ligas y, con la que elija, `configurar.py liga <id>`.
   Tarda un poco la primera vez: se baja el historial entero de la liga para calcular la caja de los rivales.
   El dinero y los jugadores con los que arrancó la liga se calculan solos con su saldo inicial; no hace falta
   preguntarlos (`configurar.py presupuesto <euros> <jugadores>` queda solo por si ese cálculo no se puede hacer).
   Si `reglas_sin_probar` trae algo, díselo tal cual: El Ojeador se ha probado en una liga con las reglas
   normales y con las suyas algo puede no salir bien; si lo usa igualmente y ve algo raro (o va todo bien),
   que lo cuente en GitHub (sección «Ligas con otras reglas» del README). No es motivo para no seguir.
6. **Nombre.** Pregúntale cómo quiere que le llame y guárdalo con `configurar.py nombre "<nombre>"`.
7. **Comprobar.** `configurar.py estado` otra vez, y un primer vistazo: `~/.ojeador/scripts/bw team`.

Al terminar, explícale en 3-4 líneas cómo se usa: preguntar en lenguaje normal («¿a quién ficho?»,
«¿qué once pongo?»), `/ojeador:hoy` para el parte del día, y que **está en modo prudente**: propone,
pero no toca su cuenta sin su OK. Telegram (`/ojeador:telegram`) y las tareas automáticas
(`/ojeador:automatico`) son opcionales. Si usa ChatGPT en vez de Claude, díselo también: el modo automático y
el chat de Telegram pueden ir con ChatGPT (`configurar.py motor codex`).

Contexto que ha dado la persona: $ARGUMENTS
