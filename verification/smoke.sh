#!/usr/bin/env bash
# Compare the public site with doc/dist, built from the same commit. TRIES overrides the retries.
set -euo pipefail
site=https://tzdm-ao.zudolab.dev
page=$(mktemp)
trap 'rm -f "$page"' EXIT
compare() {
  local route file code
  for route in / /docs/project/ /docs/components/ /docs/project/tzdm-ao-{1u,3u}/ /favicon.svg /viewer/tzdm-ao-{1u,3u}/ /viewer/boot.js /viewer/scene.js /viewer/tzdm-ao-3u/tzdm-ao-3u-panel-viewer.glb; do
    file=doc/dist$route
    if [[ -d "$file" ]]; then file+=index.html; fi
    curl -fsS --max-time 20 -o "$page" "$site$route" || { echo "no answer: $route"; return 1; }
    cmp -s "$page" "$file" || { echo "differs from the build: $route"; return 1; }
  done
  for route in /docs/claude/ /files/private /missing /viewer/tzdm-ao-1u/stray.glb; do
    code=$(curl -sS --max-time 20 -o /dev/null -w '%{http_code}' "$site$route") || return 1
    [[ $code == 404 ]] || { echo "expected 404, got $code: $route"; return 1; }
  done
  [[ "$(curl -fsSL --max-time 20 -o /dev/null -w '%{url_effective}' "$site/docs/project")" == "$site/docs/project/" ]] ||
    { echo 'no slash redirect'; return 1; }
}
# The edge can serve the previous version for a short time after an upload.
for ((try = 1; try <= ${TRIES:-12}; try++)); do
  if compare; then echo "PASS $site matches the build"; exit 0; fi
  sleep "${WAIT:-10}"
done
echo "FAIL $site does not match the build"
exit 1
