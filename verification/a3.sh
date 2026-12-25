#!/usr/bin/env bash
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
out=${1:-$(mktemp -d)}
gen=hardware/shared/gen
sha256sum -c verification/ao.sha256
python3 verification/check.py
python3 "$gen/generate.py" --check
if [[ -n "${OSC:-}" ]]; then
  test "$(git -C "$OSC" rev-parse HEAD)" = d999b9294e7f78d4cff384ba3511597bba7894d7
  test -z "$(git -C "$OSC" status --porcelain)"
  python3 project/reference/ao/r01/screen.py --upstream "$OSC"
  python3 "$gen/library.py" --check --osc "$OSC" --central "${CENTRAL:?set CENTRAL to a tzdm-central checkout}" --stock "${KICAD_SHARE:-/usr/share/kicad}"
else
  echo 'SKIP upstream rebuild (set OSC, CENTRAL and KICAD_SHARE)'
fi
python3 "$gen/verify.py" --out "$out" --mutate
python3 "$gen/evidence.py" "$out"
python3 "$gen/loaded.py" "$out"
python3 hardware/shared/test/connector/j4_connector.py --check
python3 "$gen/package_meshes.py" --check
python3 hardware/shared/test/test_a15_corners.py
