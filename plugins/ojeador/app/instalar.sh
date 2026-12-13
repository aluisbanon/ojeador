#!/bin/bash
# Instala o actualiza El Ojeador en ~/.ojeador (o en $OJEADOR_HOME).
# Copia el código del plugin y crea el entorno de Python. NUNCA toca tus datos:
# config.json, data/, state/, logs/ y prompts/lecciones.md se conservan al actualizar.
set -euo pipefail

PLUGIN="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="${OJEADOR_HOME:-$HOME/.ojeador}"

umask 077  # todo lo que se cree aquí, solo para tu usuario
echo "Instalando El Ojeador en $DEST"
mkdir -p "$DEST"/{data,state,logs}
chmod 700 "$DEST" "$DEST/state"

rsync -a --delete \
  --exclude 'config.json' --exclude 'data/' --exclude 'state/' --exclude 'logs/' \
  --exclude 'prompts/lecciones.md' --exclude 'skill/scripts/.venv/' \
  --exclude 'skill/.token_cache.json' --exclude 'skill/data/' --exclude 'skill/logs/' \
  --exclude 'skill/references/' --exclude 'skill/SKILL.md' --exclude '__pycache__/' \
  "$PLUGIN/app/" "$DEST/"

# Referencias de la skill, para el agente automático
mkdir -p "$DEST/skill/references"
rsync -a --delete "$PLUGIN/skills/ojeador/references/" "$DEST/skill/references/"
cp "$PLUGIN/skills/ojeador/SKILL.md" "$DEST/skill/SKILL.md"
cp "$PLUGIN/AVISO-LEGAL.md" "$DEST/AVISO-LEGAL.md"
# rsync -a copia los permisos de la carpeta del plugin (755): se vuelven a cerrar.
chmod 700 "$DEST" "$DEST/state" "$DEST/data" "$DEST/logs"

[ -f "$DEST/prompts/lecciones.md" ] || cp "$PLUGIN/app/prompts/lecciones.md" "$DEST/prompts/lecciones.md"
if [ ! -f "$DEST/config.json" ]; then
  cp "$PLUGIN/app/config.example.json" "$DEST/config.json"
  echo "Creado config.json (modo prudente: dry_run=true)"
fi
chmod 600 "$DEST/config.json"

# Python 3.10 o superior (el de macOS es 3.9: instala uno con `brew install python`)
PY=""
for c in python3.14 python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
    PY="$(command -v "$c")"; break
  fi
done
[ -n "$PY" ] || { echo "Necesitas Python 3.10 o superior: brew install python"; exit 1; }

VENV="$DEST/skill/scripts/.venv"
[ -x "$VENV/bin/python" ] || "$PY" -m venv "$VENV"
# Dependencias con versión fija y huella: no se instala nada que no sea exactamente eso
"$VENV/bin/python" -m pip install -q --disable-pip-version-check --require-hashes \
  --only-binary=:all: -r "$DEST/skill/scripts/requirements.txt"
chmod +x "$DEST"/scripts/*.sh "$DEST/scripts/bw" 2>/dev/null || true

echo "Listo. Siguiente paso: /ojeador:configurar"
