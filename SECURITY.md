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
  `state/secrets.env`, `.token_cache.json`, `~/.ssh`, `~/.codex`, `~/Library` y otras carpetas con
  credenciales, y solo puede escribir `state/plan-latest.json`.
- Con ChatGPT (Codex) en el modo automático o el chat de Telegram, Codex corre con un perfil
  de permisos propio: dentro de tu carpeta personal solo puede leer `~/.ojeador` (sin
  `.token_cache.json`, `skill/.env` ni `state/secrets.env`), sin internet y sin escribir nada.
  Tampoco tiene conectores de ChatGPT, navegador, control del ordenador, plugins ni búsqueda
  web. El Ojeador le saca antes los datos y guarda él el plan, que pasa por los mismos límites.
  Antes de cada uso se comprueba con señuelos que tu versión de Codex respeta ese perfil (ni lee
  tu carpeta ni las claves, ni conecta, ni escribe); si no, no se usa. Si su respuesta llevara
  una credencial tuya, se descarta entera.
- En Codex interactivo, `./instalar.sh codex` crea `~/.codex/rules/ojeador.rules` para que solo
  las consultas de El Ojeador se ejecuten sin preguntar. Lo que cambia tu cuenta o tus ficheros
  te lo pregunta Codex. `./instalar.sh quitar` borra esas reglas.
- Lo que preguntas lo procesa Claude (Anthropic) o ChatGPT (OpenAI), el que uses, con tu cuenta. Los avisos de Telegram pasan
  por los servidores de Telegram. El bot solo atiende a tu chat_id.

## Al informar de un fallo

No pegues logs ni ficheros de `~/.ojeador/data` o `state` sin revisarlos: contienen datos
de tu liga y de otros participantes. Borra nombres, ids y cifras de otras personas.

## Dependencias

Las de Python están fijadas con versión exacta y huella (`pip --require-hashes`): no se
instala nada distinto de lo revisado.
