#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
rev="$(tr -d '[:space:]' < "${CHROMIUM_REVISION_FILE:-$root/chromium_revision.txt}")"
base="${CHROMIUM_DIR:-/data/blink/chromium}"
src="$base/src"

mkdir -p "$base"
ln -sfn "$base" "$root/chromium"

if [ ! -e "$src/.git" ]; then
  mkdir -p "$src"
  git -C "$src" init -q
  git -C "$src" remote add origin https://chromium.googlesource.com/chromium/src.git
fi

if ! git -C "$src" cat-file -e "${rev}^{commit}" 2>/dev/null; then
  git -C "$src" fetch --depth=1 origin "$rev"
fi

git -C "$src" checkout --detach "$rev"

cd "$base"
if [ ! -f .gclient ]; then
  gclient config --name src https://chromium.googlesource.com/chromium/src.git --unmanaged
fi

gclient sync --revision "src@$rev" --no-history --shallow --force
