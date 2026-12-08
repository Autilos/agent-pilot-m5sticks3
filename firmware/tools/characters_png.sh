#!/bin/zsh
# Render the cat and the dog (same headers as the firmware) to PNG: tools/characters_png.sh [dir]  (macOS: sips)
set -e
cd "${0:A:h}"
DIR="${1:-../../docs/characters}"
mkdir -p "$DIR"
c++ -std=c++17 -O1 -o /tmp/agentpilot_characters characters_png.cpp
/tmp/agentpilot_characters "$DIR"
for f in "$DIR"/*.ppm; do sips -s format png "$f" --out "${f%.ppm}.png" >/dev/null && rm "$f"; done
ls "$DIR"
