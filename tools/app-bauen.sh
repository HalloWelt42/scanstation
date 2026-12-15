#!/usr/bin/env bash
# Baut die Mac-App mit DMG: Dienst bündeln, Ladeseite zusammenstellen, App bauen.
# Ergebnis: app/src-tauri/target/release/bundle/dmg/Scanstation_<Fassung>_<Prozessor>.dmg
set -euo pipefail
cd "$(dirname "$0")/.."
[ -x node_modules/.bin/tauri ] || npm install --no-audit --no-fund
tools/dienst-buendeln.sh
# Ladeseite: eine Quelle für Symbol und Schrift, hier nur zusammengestellt
rm -rf build/laden && mkdir -p build/laden
cp app/laden/index.html build/laden/
cp scanstation/statisch/symbol-voll.svg build/laden/
cp node_modules/@fontsource/barlow/files/barlow-latin-500-normal.woff2 node_modules/@fontsource/barlow/files/barlow-latin-600-normal.woff2 build/laden/
# Pfade des bauenden Rechners (Heimordner, Arbeitskopie) nicht ins Programm schreiben
export RUSTFLAGS="${RUSTFLAGS:-} --remap-path-prefix=$PWD=/scanstation --remap-path-prefix=$HOME=/heim"
(cd app && cargo test --quiet --manifest-path src-tauri/Cargo.toml && ../node_modules/.bin/tauri build --bundles app)
# DMG direkt mit hdiutil: das Gestaltungsskript von Tauri steuert den Finder und scheitert, wenn er das Abbild festhält
BUNDLE=app/src-tauri/target/release/bundle
FASSUNG=$(python3 -c 'import json; print(json.load(open("version.json"))["version"])')
DMG="$BUNDLE/dmg/Scanstation_${FASSUNG}_$(uname -m).dmg"
rm -rf build/dmg && mkdir -p build/dmg "$BUNDLE/dmg"
cp -R "$BUNDLE/macos/Scanstation.app" build/dmg/
ln -s /Applications build/dmg/Programme
hdiutil create -quiet -volname Scanstation -srcfolder build/dmg -fs APFS -format UDZO -ov "$DMG"
echo "Fertig: $DMG ($(du -h "$DMG" | cut -f1))"
