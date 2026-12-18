#!/usr/bin/env bash
set -euo pipefail
site=https://tzdm-ao.zudolab.dev
for route in / /docs/project/ /docs/components/ /docs/project/tzdm-ao-{1u,3u}/ /favicon.svg /viewer/tzdm-ao-{1u,3u}/ /viewer/boot.js /viewer/scene.js /viewer/tzdm-ao-3u/tzdm-ao-3u-panel-viewer.glb; do
  file=doc/dist$route
  if [[ -d "$file" ]]; then file+=index.html; fi
  curl -fsS --retry 3 "$site$route" | cmp - "$file"
done
for route in /docs/claude/ /files/private /missing /viewer/tzdm-ao-1u/stray.glb; do
  test "$(curl -sS -o /dev/null -w '%{http_code}' "$site$route")" = 404
done
test "$(curl -fsSL -o /dev/null -w '%{url_effective}' "$site/docs/project")" = "$site/docs/project/"
