---
description: Instala o quita las tareas automáticas y explica el modo prudente y el automático
argument-hint: "[instalar | quitar | estado | activar | desactivar]"
---

Usa la skill `ojeador`. Según lo que pida ($ARGUMENTS):

- **instalar / quitar / estado:** `bash ~/.ojeador/scripts/automatico.sh <instalar|quitar|estado>`.
  Antes de instalar, explica qué hace cada tarea (`~/.ojeador/launchd/INSTALL.md`) y que el Mac debe
  estar encendido con la sesión iniciada.
- **activar (modo automático):** es decir, que El Ojeador ejecute solo lo que decida, sin pedir permiso.
  Antes de tocar nada:
  1. Comprueba con `python3 ~/.ojeador/scripts/configurar.py estado` que el aviso legal está aceptado.
     Si no, no se puede activar.
  2. Recuérdale con claridad: actuará en su cuenta y en su nombre, bajo su responsabilidad; puede
     equivocarse; algunos servicios no permiten automatismos y podrían limitar su cuenta.
  3. Enséñale los límites de `guardrails` en `~/.ojeador/config.json` (tope por puja, gasto diario,
     acciones por pasada, acciones permitidas) y pregúntale si quiere cambiar alguno.
  4. Solo si confirma de forma explícita, pon `guardrails.dry_run` a `false`.
- **motor (Claude o ChatGPT):** el modo automático y el chat de Telegram usan Claude Code por
  defecto. Para usar ChatGPT (Codex): `python3 ~/.ojeador/scripts/configurar.py motor codex` (y
  `motor claude` para volver). Con Codex, El Ojeador saca antes los datos y ChatGPT solo los lee:
  sin internet, sin poder escribir y, dentro de su carpeta personal, solo con acceso a `~/.ojeador`.
- **desactivar:** pon `guardrails.dry_run` a `true`. Freno inmediato: `touch ~/.ojeador/state/PAUSE`
  o `pausa` por Telegram.
