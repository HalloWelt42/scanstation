#!/usr/bin/env bash
# Bündelt den Dienst samt Python, Oberfläche, Schrift und Symbolen zu einem eigenständigen Ordner
# (build/dienst/scanstation-dienst), den die Mac-App als Ressource mitbringt. Aufruf aus tools/app-bauen.sh.
set -euo pipefail
cd "$(dirname "$0")/.."
W="$PWD"
[ -d node_modules/@fortawesome/fontawesome-free ] || npm install --no-audit --no-fund
FA=node_modules/@fortawesome/fontawesome-free
BA=node_modules/@fontsource/barlow/files
.venv/bin/pyinstaller --noconfirm --clean --log-level WARN --onedir --name scanstation-dienst \
  --distpath "$W/build/dienst" --workpath "$W/build/arbeit" --specpath "$W/build" \
  --collect-submodules scanstation --collect-submodules uvicorn --collect-submodules keyring \
  --add-data "$W/scanstation/statisch:scanstation/statisch" \
  --add-data "$W/version.json:." \
  --add-data "$W/$FA/css:$FA/css" --add-data "$W/$FA/webfonts:$FA/webfonts" \
  --add-data "$W/$BA:$BA" \
  "$W/app/dienst-einstieg.py"
echo "Gebündelt: build/dienst/scanstation-dienst ($(du -sh build/dienst/scanstation-dienst | cut -f1))"
