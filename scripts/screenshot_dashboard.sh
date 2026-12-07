#!/usr/bin/env bash
# Start the dashboard, take a full-page screenshot with headless Chrome, stop it.
# Usage: scripts/screenshot_dashboard.sh [python] [chrome]
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${1:-python}"
CHROME="${2:-google-chrome}"
OUT="docs/figures/dashboard.png"
"$PY" dashboard/app.py > logs/dashboard_screenshot.log 2>&1 &
PID=$!
trap 'kill $PID 2>/dev/null || true' EXIT
for _ in $(seq 1 60); do
  curl -s -o /dev/null http://127.0.0.1:8050 && break
  sleep 1
done
TARGET="$OUT"
if [[ "$CHROME" == *.exe ]]; then TARGET="$(wslpath -w "$PWD")\\docs\\figures\\dashboard.png"; fi
"$CHROME" --headless=new --disable-gpu --hide-scrollbars --window-size=1360,3300 \
  --virtual-time-budget=20000 --screenshot="$TARGET" http://localhost:8050 >/dev/null 2>&1
echo "wrote $OUT"
"$PY" scripts/crop_dashboard.py >/dev/null
