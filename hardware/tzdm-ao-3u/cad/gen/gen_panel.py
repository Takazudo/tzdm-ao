#!/usr/bin/python3
"""Generate cad/tzdm-ao-3u-panel.kicad_pcb: the front panel (width from layout.py) as a KiCad board.

Run from the repository root with the KiCad 10 pcbnew interpreter:
    /usr/bin/python3 hardware/tzdm-ao-3u/cad/gen/gen_panel.py [--out PATH]

One panel, not a manufacturing array. The panel is black anodised aluminium with white print. Every opening is an NPTH hole
or slot; F.SilkS is the print, drawn by hardware/shared/panel/panel_art.py from panel.py. The copper and mask layers of the
file are not used.
Hole centres come from layout.py, the same source as the card placement.
"""
import argparse
import sys
import tempfile
from pathlib import Path

import pcbnew

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / 'shared/panel')]
import layout as L  # noqa: E402
import panel_art as A  # noqa: E402
from kutil import dim, npth_footprint, normalize, rect, text  # noqa: E402
from panel import PANEL  # noqa: E402

OUT = HERE.parent / 'tzdm-ao-3u-panel.kicad_pcb'
# The black mask only makes KiCad's pictures look like the anodised metal.
STACKUP = '''		(stackup
			(layer "F.SilkS" (type "Top Silk Screen") (color "White"))
			(layer "F.Paste" (type "Top Solder Paste"))
			(layer "F.Mask" (type "Top Solder Mask") (color "Black") (thickness 0.01))
			(layer "F.Cu" (type "copper") (thickness 0.035))
			(layer "dielectric 1" (type "core") (color "Black") (thickness 1.91) (material "Aluminium") (epsilon_r 1) (loss_tangent 0))
			(layer "B.Cu" (type "copper") (thickness 0.035))
			(layer "B.Mask" (type "Bottom Solder Mask") (color "Black") (thickness 0.01))
			(layer "B.Paste" (type "Bottom Solder Paste"))
			(layer "B.SilkS" (type "Bottom Silk Screen") (color "White"))
			(copper_finish "None")
			(dielectric_constraints no)
		)
'''


def build():
    if faults := A.check(PANEL):
        raise SystemExit('FAIL panel print: ' + '; '.join(faults))
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(2)
    ds = board.GetDesignSettings()
    ds.SetBoardThickness(pcbnew.FromMM(L.PANEL_T))
    ds.SetAuxOrigin(pcbnew.VECTOR2I(pcbnew.FromMM(L.ORIGIN[0]), pcbnew.FromMM(L.ORIGIN[1])))
    ds.SetGridOrigin(pcbnew.VECTOR2I(pcbnew.FromMM(L.ORIGIN[0]), pcbnew.FromMM(L.ORIGIN[1])))
    tb = board.GetTitleBlock()
    tb.SetTitle('tzdm-ao-3u front panel')
    tb.SetRevision('A23')
    tb.SetComment(0, f'{L.HP}HP {L.PANEL_W:.2f} x {L.PANEL_H:.2f}, {L.PANEL_T} mm black anodised aluminium, white print. HOLD.')

    rect(board, 0, 0, L.PANEL_W, L.PANEL_H, pcbnew.Edge_Cuts, 0.05)

    for ref, at in L.FIX.items():
        npth_footprint(board, ref, 'M3 screw slot', at, L.FIX_SLOT_W, slot=(L.FIX_SLOT_L, L.FIX_SLOT_W))
    npth_footprint(board, 'H3', 'M3 standoff screw', L.STANDOFF, L.PANEL_STANDOFF_HOLE)
    for ref, c in L.STATIONS.items():
        d = L.POT_HOLE if ref.startswith('RV') else L.JACK_HOLE
        npth_footprint(board, 'P' + ref, f'{ref} bore', c, d)
    for ref, c in L.LEDS.items():
        npth_footprint(board, 'L' + ref, f'{ref} light guide bore', c, L.LED_HOLE)

    A.print_on(board, PANEL, L.ORIGIN)
    cx = L.AXIS_X

    # Drawing dimensions (User.Drawings), frame origin = panel top-left.
    W, H = L.PANEL_W, L.PANEL_H
    dim(board, (0, 0), (W, 0), -4, orthogonal='h')
    dim(board, (0, 0), (0, H), 5, orthogonal='v')
    dim(board, (0, 0), L.FIX['H1'], -7.5, orthogonal='h')
    dim(board, (0, 0), (cx, 20), -10.5, orthogonal='h')
    points = sorted(list(L.FIX.values()) + list(L.STATIONS.values()) + [L.STANDOFF]
                    + list(L.LEDS.values())[:3], key=lambda p: p[1])
    for i, (x, y) in enumerate(points):
        dim(board, (W, 0), (W, y), -(3 + 2.2 * i), orthogonal='v')
    dim(board, L.LEDS['D19'], L.LEDS['D20'], 4, orthogonal='h')
    text(board, 'holes: pot 6.80, jack 6.80, lamp 2.20, standoff 3.40, screw slot 5.70 x 3.20',
         (W + 30, H / 2), pcbnew.Dwgs_User, size=1.0, thick=0.1, angle=90)
    return board


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(OUT))
    a = ap.parse_args(argv)
    board = build()
    with tempfile.TemporaryDirectory() as tmp:
        save = Path(tmp) / 'panel.kicad_pcb'
        pcbnew.SaveBoard(str(save), board)
        normalize(save, STACKUP)
        Path(a.out).write_text(save.read_text())
    print('panel written', a.out)


if __name__ == '__main__':
    main()
