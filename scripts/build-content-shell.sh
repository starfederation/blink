#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
src="${CHROMIUM_DIR:-/data/blink/chromium}/src"
out="${CHROMIUM_OUT:-out/Default}"

if [ ! -d "$src" ]; then
  echo "Chromium checkout missing at $src. Run: nix develop -c sync-chromium.sh" >&2
  exit 1
fi

cd "$src"
if [ ! -f "$out/args.gn" ]; then
  "buildtools/linux64/gn" gen "$out" --args='is_debug=false is_component_build=false symbol_level=0 target_cpu="x64"'
fi
ninja -C "$out" content_shell
