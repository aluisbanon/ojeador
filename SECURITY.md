# Seguridad y privacidad

## Avisar de un problema de seguridad

Si encuentras una vulnerabilidad (algo que pueda filtrar credenciales o tokens, ejecutar
órdenes en una cuenta sin permiso o saltarse el modo prudente), **no abras un issue
público**: usa [«Report a vulnerability»](../../security/advisories/new) en la pestaña
*Security* del repositorio.

## Qué datos maneja El Ojeador

- Todo se guarda en tu Mac, en `~/.ojeador/` (o `$OJEADOR_HOME`). El proyecto no tiene
  servidores, ni analítica, ni telemetría.
- Las credenciales de Biwenger y Telegram van al Llavero de macOS (servicios
  `ojeador-*`). Alternativa para Macs sin sesión gráfica: `~/.ojeador/state/secrets.env`
  con permisos 600 (si tiene permisos más abiertos, se ignora).
- El token de sesión de Biwenger se guarda en `~/.ojeador/skill/.token_cache.json`
  (permisos 600).
- El token opcional de Claude para las tareas automáticas va al Llavero como
  `ojeador-claude-token`. Los comandos que lanza Claude no heredan esa credencial.
- Claude no puede leer las claves aunque quiera: tiene prohibido abrir `skill/.env`,
  `state/secrets.env`, `.token_cache.json`, `~/.ssh`, `~/Library` y otras carpetas con
  credenciales, y solo puede escribir `state/plan-latest.json`.
- Lo que preguntas lo procesa Claude (Anthropic) con tu cuenta. Los avisos de Telegram pasan
  por los servidores de Telegram. El bot solo atiende a tu chat_id.

## Al informar de un fallo

No pegues logs ni ficheros de `~/.ojeador/data` o `state` sin revisarlos: contienen datos
de tu liga y de otros participantes. Borra nombres, ids y cifras de otras personas.

## Dependencias

Las de Python están fijadas con versión exacta y huella (`pip --require-hashes`): no se
instala nada distinto de lo revisado.
