#!/usr/bin/env bash
# Regenerate every tzdm-ao-3u CAD output from the repository root.
#   bash hardware/tzdm-ao-3u/cad/gen/build.sh
# Needs KiCad 10.0.9 (kicad-cli, pcbnew in /usr/bin/python3).
set -euo pipefail
V=hardware/tzdm-ao-3u
python3 -I "$V/test/width_study.py"
/usr/bin/python3 "$V/cad/gen/gen_board.py"
/usr/bin/python3 "$V/cad/gen/gen_panel.py"
python3 -I "$V/cad/gen/stack.py" >/dev/null
D="$V/cad/drawings"
mkdir -p "$D"
kicad-cli pcb export svg --mode-single --fit-page-to-board --exclude-drawing-sheet \
  --layers Edge.Cuts,F.Fab,F.CrtYd,Dwgs.User -o "$D/card-front.svg" "$V/cad/tzdm-ao-3u.kicad_pcb" >/dev/null
kicad-cli pcb export svg --mode-single --fit-page-to-board --exclude-drawing-sheet --mirror \
  --layers Edge.Cuts,B.Fab,B.CrtYd,Dwgs.User -o "$D/card-rear.svg" "$V/cad/tzdm-ao-3u.kicad_pcb" >/dev/null
kicad-cli pcb export svg --mode-single --fit-page-to-board --exclude-drawing-sheet \
  --layers Edge.Cuts,F.SilkS,Dwgs.User -o "$D/panel-front.svg" "$V/cad/tzdm-ao-3u-panel.kicad_pcb" >/dev/null
# KiCad stamps the export time into <title>; drop it so the drawings are reproducible.
sed -i -E "s#(<title>SVG Image created as [^ ]+) date [^<]*#\1#" "$D"/card-front.svg "$D"/card-rear.svg "$D"/panel-front.svg
echo "drawings in $D"
