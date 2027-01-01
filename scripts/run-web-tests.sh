#!/usr/bin/env bash
set -euo pipefail

src="${CHROMIUM_DIR:-/data/blink/chromium}/src"
out="${CHROMIUM_OUT:-out/Default}"
shift || true

cd "$src"
python3 third_party/blink/tools/run_web_tests.py \
  --target="$out" \
  --additional-driver-flag=--enable-blink-features=EventSourceExtended \
  "$@"
