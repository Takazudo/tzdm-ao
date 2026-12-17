#!/usr/bin/env bash
# Regenerate every committed tzdm-ao-1u placement-phase output from cad/layout.py.
# KiCad python (/usr/bin/python3, pcbnew) for the board and panel; plain python3 elsewhere.
set -euo pipefail
cd "$(dirname "$0")"
KPY=${KICAD_PYTHON:-/usr/bin/python3}
mkdir -p drawings ../test
python3 width_study.py --json ../test/width-study.json --md ../test/width-study-table.md
"$KPY" gen_board.py
"$KPY" gen_panel.py
python3 stack_drawing.py drawings/stack.svg --json ../test/stack.json
svg() {  # svg <pcb> <out> <layers> [extra args]
  kicad-cli pcb export svg --black-and-white --mode-single --page-size-mode 1 --exclude-drawing-sheet --drill-shape-opt 2 \
    -l "$3" "${@:4}" -o "$2" "$1" >/dev/null
  sed -i -E 's/ date [0-9T:-]+ / /' "$2"   # keep exports byte-stable
}
svg tzdm-ao-1u.kicad_pcb drawings/board-front.svg "Edge.Cuts,Dwgs.User,F.Fab,F.Courtyard,User.1"
svg tzdm-ao-1u.kicad_pcb drawings/board-rear.svg "Edge.Cuts,B.Fab,B.Courtyard,B.SilkS" --mirror
svg tzdm-ao-1u-panel.kicad_pcb drawings/panel-front.svg "Edge.Cuts,F.SilkS,F.Mask,Dwgs.User"
svg tzdm-ao-1u-panel.kicad_pcb drawings/panel-rear.svg "Edge.Cuts,B.SilkS,B.Mask" --mirror
echo "build ok"
