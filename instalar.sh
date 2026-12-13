#!/bin/bash
# Instala El Ojeador para usarlo con ChatGPT en Codex (la app de escritorio o la terminal).
# En Claude Code no hace falta: usa el plugin (/plugin marketplace add … y /plugin install …).
#
#   ./instalar.sh codex       instala o actualiza El Ojeador para Codex
#   ./instalar.sh quitar      quita la skill y las reglas de Codex (tus datos de ~/.ojeador se quedan)
#
# Qué hace `codex`:
#   1. Instala o actualiza el programa en ~/.ojeador (o en $OJEADOR_HOME). Tus datos no se tocan.
#   2. Copia la skill a ${CODEX_HOME:-~/.codex}/skills/ojeador, con las guías de configurar,
#      el parte de hoy, el mercado, la alineación, Telegram y el modo automático.
#   3. Crea ${CODEX_HOME:-~/.codex}/rules/ojeador.rules: deja ejecutar sin preguntar SOLO las
#      consultas de El Ojeador (necesitan internet y tu Llavero, que el sandbox de Codex bloquea).
#      Todo lo que cambie tu cuenta de Biwenger o tus ficheros te lo seguirá preguntando Codex.
# Para actualizar: `git pull` y vuelve a ejecutar `./instalar.sh codex`.
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")" && pwd)"
PLUGIN="$RAIZ/plugins/ojeador"
DEST="${OJEADOR_HOME:-$HOME/.ojeador}"
CODEX_DIR="${CODEX_HOME:-$HOME/.codex}"
SKILL="$CODEX_DIR/skills/ojeador"
REGLAS="$CODEX_DIR/rules/ojeador.rules"

case "${1:-}" in
  codex) ;;
  quitar)
    rm -rf "$SKILL" "$REGLAS"
    echo "Quitadas la skill ($SKILL) y las reglas ($REGLAS). Tus datos de $DEST siguen ahí."
    exit 0 ;;
  *) sed -n '2,15p' "$0"; exit 1 ;;
esac

command -v python3 >/dev/null || { echo "Necesitas python3 (viene con las herramientas de Xcode)."; exit 1; }
command -v codex >/dev/null || echo "Aviso: no encuentro el comando codex. Instálalo antes de usarlo (npm install -g @openai/codex) o usa la app de Codex."

# Ruta completa y real: las reglas no pueden llevar rutas relativas (otra carpeta podría tener su
# propio ./ojeador/scripts/bw y Codex lo ejecutaría fuera del sandbox). Auditoría 2026-12-13.
mkdir -p "$DEST"
DEST="$(cd "$DEST" && pwd -P)"
case "$DEST" in /*) ;; *) echo "No pude resolver la carpeta de instalación: $DEST"; exit 1 ;; esac
export OJEADOR_HOME="$DEST"

# 1. El programa
bash "$PLUGIN/app/instalar.sh"

# 2. La skill, con las guías que en Claude Code son comandos con barra. En la copia de Codex,
# ~/.ojeador pasa a ser la ruta completa: las reglas solo reconocen rutas completas (una regla con
# «~» la cumpliría también un fichero llamado así dentro de la carpeta del proyecto).
DEST_SED="$(printf '%s' "$DEST" | sed 's/[&|\\]/\\&/g')"
rm -rf "$SKILL"
mkdir -p "$SKILL/references/guias"
sed "s|~/\.ojeador|$DEST_SED|g" "$PLUGIN/skills/ojeador/SKILL.md" > "$SKILL/SKILL.md"
cp -R "$PLUGIN/skills/ojeador/references/." "$SKILL/references/"
for g in "$PLUGIN"/commands/*.md; do
  # ${CLAUDE_PLUGIN_ROOT} no existe en Codex: el paso de instalar ya lo ha hecho este script.
  sed -e "s|bash \"\${CLAUDE_PLUGIN_ROOT}/app/instalar.sh\"|./instalar.sh codex (ya hecho)|g" \
      -e 's|/ojeador:\([a-z]*\)|la guía \1|g' -e "s|~/\.ojeador|$DEST_SED|g" \
      "$g" > "$SKILL/references/guias/$(basename "$g")"
done
cat >> "$SKILL/SKILL.md" <<EOF

## En Codex (ChatGPT)

Esta copia de la skill es para Codex. Diferencias con Claude Code:

- **No hay comandos con barra.** Cuando la persona pida una de estas cosas, lee la guía y síguela
  igual que si fuera el comando: «configura El Ojeador» → \`references/guias/configurar.md\`;
  «el parte de hoy» → \`hoy.md\`; «mira el mercado» → \`mercado.md\`; «qué once pongo» →
  \`alineacion.md\`; «conecta Telegram» → \`telegram.md\`; «modo automático» → \`automatico.md\`.
  En esas guías, \`\$ARGUMENTS\` es lo que haya dicho la persona.
- **El programa ya está instalado** en \`$DEST\` (lo hizo \`./instalar.sh codex\`): sáltate el paso
  de instalar de la guía de configurar.
- **Rutas completas, sin \`cd\` ni \`~\`** (también donde las referencias digan \`~/.ojeador\` o
  \`cd …\`). Las reglas de Codex solo reconocen así las consultas:
  \`$DEST/scripts/bw squad\`, \`$DEST/skill/scripts/.venv/bin/python $DEST/scripts/verify_state.py\`,
  \`$DEST/skill/scripts/.venv/bin/python $DEST/skill/scripts/biwenger_client.py market\`, etc.
  Las consultas necesitan internet y el Llavero: si Codex las bloquea, pide permiso para
  ejecutarlas fuera del sandbox.
- **Lo que cambia su cuenta** (pujar, vender, alineación, mensajes) o escribe en \`$DEST\`:
  primero confirma con la persona los parámetros exactos, como siempre, y Codex le pedirá además
  su permiso para ejecutarlo.
- **Contraseñas:** donde una guía diga que escriba un comando con \`!\` delante, en Codex no
  existe: que lo pegue ella misma en la app Terminal. Tú nunca debes ver su contraseña.
EOF

# 3. Reglas: solo consultas (nada que cambie la cuenta) y solo con rutas completas.
mkdir -p "$(dirname "$REGLAS")"
PYV="$DEST/skill/scripts/.venv/bin/python"
CLI="$DEST/skill/scripts/biwenger_client.py"
regla() {  # regla <token>... → prefix_rule con decisión allow
  local partes=() t
  for t in "$@"; do t="${t//\\/\\\\}"; t="${t//\"/\\\"}"; partes+=("\"$t\""); done
  local IFS=,
  printf 'prefix_rule(pattern = [%s], decision = "allow")\n' "${partes[*]}"
}
{
  echo "# El Ojeador: consultas que Codex puede ejecutar sin preguntar (solo lectura)."
  echo "# Lo crea ./instalar.sh codex y lo quita ./instalar.sh quitar. Nada de aquí puja, vende ni"
  echo "# cambia tu alineación: eso Codex te lo pregunta siempre."
  for base in "$DEST"; do
    regla "$base/scripts/bw"
    for s in exposure.py mercado.py review.py scoreboard.py squad.py metricas.py pujas.py; do
      regla "$base/scripts/$s"
      regla python3 "$base/scripts/$s"
    done
    regla python3 "$base/scripts/configurar.py" estado
    regla python3 "$base/scripts/configurar.py" ligas
    regla "$base/skill/scripts/.venv/bin/python" "$base/scripts/verify_state.py"
    for c in account league home season board round-league team market market-evolution all-players \
             player owners owners-ids owner-history report finances offers-history lined-up \
             round-stats laliga-standings real-team past-season board-mine chat-inbox; do
      regla "$base/skill/scripts/.venv/bin/python" "$base/skill/scripts/biwenger_client.py" "$c"
    done
  done
} > "$REGLAS"
chmod 600 "$REGLAS"

cat <<EOF

✅ El Ojeador listo para Codex.
   · Programa: $DEST
   · Skill:    $SKILL
   · Reglas:   $REGLAS (solo consultas)

Abre Codex y pídeselo con naturalidad: «configura El Ojeador».
Después: «¿a quién ficho?», «¿qué once pongo?», «dame el parte de hoy».

¿Quieres también el modo automático y el chat de Telegram con ChatGPT? Tras configurarlo:
   python3 $DEST/scripts/configurar.py motor codex
EOF
