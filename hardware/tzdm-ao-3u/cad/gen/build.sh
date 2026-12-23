#!/usr/bin/env bash
# Regenerate every tzdm-ao-3u CAD output from the repository root.
#   bash hardware/tzdm-ao-3u/cad/gen/build.sh
# Needs KiCad 10.0.9 (kicad-cli, pcbnew in /usr/bin/python3). The routing comes from the
# committed freerouting sessions in cad/route/ (made by route.sh); this script refuses to
# apply them when the placement or rules changed since they were made.
set -euo pipefail
V=hardware/tzdm-ao-3u
R="$V/cad/route"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
python3 -I "$V/test/width_study.py"
/usr/bin/python3 "$V/cad/gen/gen_board.py" --out "$T/placed.kicad_pcb" --report "$R/placement.json"
/usr/bin/python3 "$V/cad/gen/route.py" prep "$T/placed.kicad_pcb" "$T/pre.kicad_pcb" "$T/pass1.dsn"
python3 -I "$V/cad/gen/route_manifest.py" check "$R" "$T/pass1.dsn"
mapfile -t SES < <(python3 -I "$V/cad/gen/route_manifest.py" sessions "$R")
/usr/bin/python3 "$V/cad/gen/route.py" finish "$T/pre.kicad_pcb" "$V/cad/tzdm-ao-3u.kicad_pcb" "${SES[@]}"
/usr/bin/python3 "$V/cad/gen/gen_panel.py"
python3 -I "$V/cad/gen/stack.py" >/dev/null
D="$V/cad/drawings"
mkdir -p "$D"
kicad-cli pcb export svg --mode-single --fit-page-to-board --exclude-drawing-sheet \
  --layers Edge.Cuts,F.Fab,F.CrtYd,Dwgs.User -o "$D/card-front.svg" "$V/cad/tzdm-ao-3u.kicad_pcb" >/dev/null
kicad-cli pcb export svg --mode-single --fit-page-to-board --exclude-drawing-sheet --mirror \
  --layers Edge.Cuts,B.Fab,B.CrtYd,Dwgs.User -o "$D/card-rear.svg" "$V/cad/tzdm-ao-3u.kicad_pcb" >/dev/null
kicad-cli pcb export svg --mode-single --fit-page-to-board --exclude-drawing-sheet \
  --layers Edge.Cuts,Dwgs.User -o "$D/panel-dimensions.svg" "$V/cad/tzdm-ao-3u-panel.kicad_pcb" >/dev/null
# KiCad stamps the export time into <title>; drop it so the drawings are reproducible.
sed -i -E "s#(<title>SVG Image created as [^ ]+) date [^<]*#\1#" "$D"/card-front.svg "$D"/card-rear.svg "$D"/panel-dimensions.svg
/usr/bin/python3 "$V/cad/gen/panel_files.py"
/usr/bin/python3 "$V/cad/gen/assembly3d.py" >/dev/null   # cad/assembly/ and test/assembly3d.json
echo "board, drawings and assembly preview regenerated"
