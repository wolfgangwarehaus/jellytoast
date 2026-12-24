#!/usr/bin/env bash
# Compile the phone UI's shaders (jellytoast/quick/qml/shaders/*.frag) into
# the .qsb files Qt Quick loads, for every backend Qt may pick: GLSL ES
# (phones), desktop GLSL, HLSL (Windows), MSL (macOS). Commit the .qsb next
# to its source — packages ship it, nothing compiles at install time.
#
#   dev/build_shaders.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
QSB="${QSB:-$ROOT/.venv/bin/pyside6-qsb}"
cd "$ROOT/jellytoast/quick/qml/shaders"
for src in *.frag *.vert; do
    [ -e "$src" ] || continue
    "$QSB" --glsl "100 es,300 es,120,150" --hlsl 50 --msl 12 -o "$src.qsb" "$src"
    echo "built $src.qsb"
done
# What they were built from: tests/test_quick_shaders.py holds the sources to
# it. (Not the .qsb's own bytes: each Qt version writes those differently.)
sha256sum -- *.frag *.vert 2>/dev/null > sources.sha256 || true
