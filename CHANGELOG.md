# Cambios

## 1.0.0 · 2026-12-13

Primera versión pública.

- Plugin `ojeador` para Claude Code: análisis de mercado, pujas, rivales y alineación.
- También con ChatGPT: `./instalar.sh codex` instala la skill en Codex (las guías de los
  comandos se piden con palabras) con reglas que solo dejan pasar las consultas, y
  `configurar.py motor codex` hace que el modo automático y el chat de Telegram usen ChatGPT,
  sin internet, sin escritura y leyendo solo `~/.ojeador` dentro de tu carpeta personal.
- Seguridad (auditoría de la parte de ChatGPT): el cliente no envía rutas con `..` ni
  identificadores raros (una consulta podía acabar en otro endpoint con tu sesión); el plan no
  puede traer campos internos del ejecutor; Claude tampoco puede leer `~/.codex`; `bw` no mete
  la ruta de instalación dentro de código; las reglas de Codex, solo con rutas completas.
- Comandos `/ojeador:configurar`, `hoy`, `mercado`, `alineacion`, `telegram` y `automatico`.
- Bot de Telegram opcional y tareas automáticas con `launchd`.
- La primera vez con cada liga recorre el tablón entero desde el inicio, para que la caja de los
  rivales cuadre desde el primer día (comprobado con una liga real: idéntica al histórico
  recogido durante meses).
- El dinero y los jugadores con los que arrancó la liga se calculan con tu saldo inicial, sin
  preguntarlos, y la configuración avisa de las reglas de tu liga que no se han probado.
- Modo prudente por defecto: aviso legal obligatorio antes de cualquier orden, `dry_run`
  activo, tablón y chat desactivados, ritmo limitado y User-Agent propio.
- Seguridad (auditoría antes de publicar): el modelo solo puede escribir `state/plan-latest.json`;
  el bot de Telegram atiende únicamente a su dueño en chat privado; las aprobaciones comprueban
  que la acción no ha cambiado y lo automático nunca aprueba lo que pide `ok N`; sin datos de
  precio o de puja máxima no se puja ni se vende; nunca cambia de liga en silencio; carpeta de
  datos e histórico solo para tu usuario; el chat_id se saca sin abrir el token en el navegador.
- `/login` por Telegram retirado: las credenciales de Biwenger solo se guardan en el Mac, en el
  Llavero, con `/ojeador:configurar`.
- Token propio de Claude para las tareas automáticas (`claude setup-token`, opcional) y aviso 🔑
  si la sesión se cae.
- Límite de uso de la suscripción: aviso inmediato por Telegram, un único reintento cuando se
  reinicia el cupo y avisos que dicen la causa real y no se repiten cada hora.
- Telegram: cada puja y oferta muestra la diferencia con el valor de mercado (🟢/🔴, € y %),
  sin color si el precio es viejo o la oferta no cuadra con el plan.
- Ejecutor: de madrugada saca la foto completa del día (y la valida entera) antes de validar
  nada; acepta vender a un lesionado a ≤2% de su valor si ya se había decidido venderlo.
- Seguridad: Claude no puede leer claves ni credenciales, los botones distinguen alineaciones
  de ofertas y nunca se reutiliza un plan viejo.
- Skill: la caja y la puja máxima de los rivales salen de `verify_state.py` y `pujas.py`, no
  del método viejo de `teamValue`.
- Seguridad (auditoría del 2026-12-13): aceptar una venta grande pide confirmación según el
  importe real de la oferta; lo automático no aprueba propuestas de hace más de 24 h; `ok N`
  por texto enseña la acción y pide confirmarla con un botón; las alineaciones se enseñan
  con su formación, capitán y once.
