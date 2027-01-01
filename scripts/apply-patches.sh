#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
rev="$(tr -d '[:space:]' < "${CHROMIUM_REVISION_FILE:-$root/chromium_revision.txt}")"
src="${CHROMIUM_DIR:-/data/blink/chromium}/src"

if [ ! -d "$src" ]; then
  echo "Chromium checkout missing at $src. Run: sync-chromium.sh" >&2
  exit 1
fi

if [ "${1:-}" = "--clean" ]; then
  git -C "$src" checkout -q --detach "$rev"
  git -C "$src" reset -q --hard "$rev"
  git -C "$src" clean -fdq \
    third_party/blink/renderer/modules/eventsource \
    third_party/blink/web_tests/http/tests/eventsource
fi

shopt -s nullglob
for patch in "$root"/patches/*/*.patch; do
  echo "Applying $(basename "$patch")"
  git -C "$src" apply --check "$patch"
  git -C "$src" apply "$patch"
done
