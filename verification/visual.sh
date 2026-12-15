#!/usr/bin/env bash
set -euo pipefail
WRANGLER_SEND_METRICS=false node_modules/.bin/wrangler dev --config verification/wrangler.json --local --port 8881 &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
curl -fsS --retry-connrefused --retry 6 http://127.0.0.1:8881/ -o /dev/null
kill -0 "$server"
node verification/browser.mjs http://127.0.0.1:8881 "$@"
