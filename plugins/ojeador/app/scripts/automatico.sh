#!/bin/bash
# Instala, quita o enseña las tareas automáticas de El Ojeador (launchd, macOS).
#   automatico.sh instalar   genera los .plist desde launchd/*.tpl y los carga
#   automatico.sh quitar     los descarga y los borra
#   automatico.sh estado     cuáles están cargados
# Instalar las tareas NO activa el modo automático: con guardrails.dry_run=true (lo de
# serie) El Ojeador analiza, propone y avisa, pero solo ejecuta lo que apruebes con `ok N`.
set -euo pipefail
HOME_DM="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
AGENTS="$HOME/Library/LaunchAgents"
DOMINIO="gui/$(id -u)"

case "${1:-estado}" in
  instalar)
    mkdir -p "$AGENTS" "$HOME_DM/logs"
    for tpl in "$HOME_DM"/launchd/*.plist.tpl; do
      label="$(basename "$tpl" .plist.tpl)"
      dest="$AGENTS/$label.plist"
      sed -e "s|__OJEADOR_HOME__|$HOME_DM|g" -e "s|__HOME__|$HOME|g" "$tpl" > "$dest"
      plutil -lint -s "$dest"
      launchctl bootout "$DOMINIO/$label" 2>/dev/null || true
      launchctl bootstrap "$DOMINIO" "$dest"
      echo "cargado $label"
    done ;;
  quitar)
    for f in "$AGENTS"/com.ojeador.*.plist; do
      [ -e "$f" ] || continue
      label="$(basename "$f" .plist)"
      launchctl bootout "$DOMINIO/$label" 2>/dev/null || true
      rm -f "$f"
      echo "quitado $label"
    done ;;
  estado)
    launchctl list | grep com.ojeador || echo "No hay tareas de El Ojeador cargadas." ;;
  *) echo "uso: automatico.sh instalar|quitar|estado"; exit 1 ;;
esac
