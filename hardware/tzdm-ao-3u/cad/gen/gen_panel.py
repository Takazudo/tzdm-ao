#!/usr/bin/python3
"""Generate cad/tzdm-ao-3u-panel.kicad_pcb: the front panel (width from layout.py) as a 1.6 mm FR-4 board.

Run from the repository root with the KiCad 10 pcbnew interpreter:
    /usr/bin/python3 hardware/tzdm-ao-3u/cad/gen/gen_panel.py [--out PATH]

One panel, not a manufacturing array. No copper: every opening is an NPTH hole or
slot, front artwork is white silk on the front mask, rear silk carries identification.
Hole centres come from layout.py, the same source as the card placement.
"""
import argparse
import math
import sys
import tempfile
from pathlib import Path

import pcbnew

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import layout as L  # noqa: E402
from kutil import circle, dim, npth_footprint, normalize, rect, segment, text  # noqa: E402

OUT = HERE.parent / 'tzdm-ao-3u-panel.kicad_pcb'
F, B = pcbnew.F_SilkS, pcbnew.B_SilkS
SILK_W = 0.15
KNOB_R = 5.0          # trial Ø10 knob
SWEEP = 140.0         # 280 degree mechanical travel, centred on 12 o'clock

STACKUP = '''		(stackup
			(layer "F.SilkS" (type "Top Silk Screen") (color "White"))
			(layer "F.Paste" (type "Top Solder Paste"))
			(layer "F.Mask" (type "Top Solder Mask") (color "Black") (thickness 0.01))
			(layer "F.Cu" (type "copper") (thickness 0.035))
			(layer "dielectric 1" (type "core") (color "FR4 natural") (thickness 1.51) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
			(layer "B.Cu" (type "copper") (thickness 0.035))
			(layer "B.Mask" (type "Bottom Solder Mask") (color "Black") (thickness 0.01))
			(layer "B.Paste" (type "Bottom Solder Paste"))
			(layer "B.SilkS" (type "Bottom Silk Screen") (color "White"))
			(copper_finish "None")
			(dielectric_constraints no)
		)
'''


def polar(c, r, deg):
    a = math.radians(deg)
    return c[0] + r * math.sin(a), c[1] - r * math.cos(a)


def scale(board, c, labels, title, title_y):
    """Ticks at -140/0/+140 degrees with the given three labels, plus a title."""
    for deg, label in zip((-SWEEP, 0, SWEEP), labels):
        segment(board, polar(c, KNOB_R + 0.5, deg), polar(c, KNOB_R + 1.2, deg), F, SILK_W)
        r = KNOB_R + (2.1 if len(label) == 1 or deg == 0 else 2.6)
        text(board, label, polar(c, r, deg), F, size=1.0, thick=0.15)
    for deg in (-70, 70):
        segment(board, polar(c, KNOB_R + 0.5, deg), polar(c, KNOB_R + 0.9, deg), F, SILK_W)
    text(board, title, (c[0], title_y), F, size=1.0, thick=0.15)


def build():
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(2)
    ds = board.GetDesignSettings()
    ds.SetBoardThickness(pcbnew.FromMM(L.PANEL_T))
    ds.SetAuxOrigin(pcbnew.VECTOR2I(pcbnew.FromMM(L.ORIGIN[0]), pcbnew.FromMM(L.ORIGIN[1])))
    ds.SetGridOrigin(pcbnew.VECTOR2I(pcbnew.FromMM(L.ORIGIN[0]), pcbnew.FromMM(L.ORIGIN[1])))
    tb = board.GetTitleBlock()
    tb.SetTitle('tzdm-ao-3u front panel')
    tb.SetRevision('A5')
    tb.SetComment(0, f'{L.HP}HP {L.PANEL_W:.2f} x {L.PANEL_H:.2f}, 1.6 mm FR-4, black mask, white silk, no copper. HOLD.')

    rect(board, 0, 0, L.PANEL_W, L.PANEL_H, pcbnew.Edge_Cuts, 0.05)

    for i, y in enumerate(L.FIX_Y):
        npth_footprint(board, f'H{i + 1}', 'M3 fixing slot', (L.FIX_X, y), L.FIX_SLOT_W,
                       slot=(L.FIX_SLOT_L, L.FIX_SLOT_W))
    npth_footprint(board, 'H3', 'M3 standoff screw', L.STANDOFF, L.PANEL_STANDOFF_HOLE)
    for ref, c in L.STATIONS.items():
        d = L.POT_HOLE if ref.startswith('RV') else L.JACK_HOLE
        npth_footprint(board, 'P' + ref, f'{ref} bore', c, d)
    for ref, c in L.LEDS.items():
        npth_footprint(board, 'L' + ref, f'{ref} light guide bore', c, L.LED_HOLE)

    cx = L.AXIS_X
    text(board, 'tzdm ao', (cx, 8.6), F, size=1.4, thick=0.2)
    scale(board, L.STATIONS['RV1'], ('\u2212', '0', '+'), 'ATTEN', 27.6)
    scale(board, L.STATIONS['RV2'], ('\u22125', '0', '+5'), 'OFFSET', 49.3)
    text(board, 'IN', (cx, 56.6), F)
    text(board, 'CV', (cx, 76.9), F)
    text(board, 'OUT', (cx, 96.9), F)
    lx, ly = L.LEDS['D19']
    rx, ry = L.LEDS['D20']
    text(board, 'OUT', (lx - 0.7, ly + 2.7), F, size=0.9, thick=0.15)
    text(board, 'CLIP', (rx + 0.9, ry + 2.7), F, size=0.9, thick=0.15)
    # Lamp rings mark each window as an indicator.
    for c in L.LEDS.values():
        circle(board, c, L.LED_HOLE + 0.8, F, SILK_W)

    # Rear identification, mirrored for reading from behind.
    text(board, 'tzdm-ao-3u panel A5  1.6 FR-4', (1.6, 70.0), B, size=1.0, thick=0.15,
         angle=90, mirrored=True)
    text(board, 'TOP', (cx, 14.0), B, size=1.0, thick=0.15, mirrored=True)

    # Drawing dimensions (User.Drawings), frame origin = panel top-left.
    W, H = L.PANEL_W, L.PANEL_H
    dim(board, (0, 0), (W, 0), -4, orthogonal='h')
    dim(board, (0, 0), (0, H), 5, orthogonal='v')
    dim(board, (0, 0), (L.FIX_X, L.FIX_Y[0]), -7.5, orthogonal='h')
    dim(board, (0, 0), (cx, 20), -10.5, orthogonal='h')
    points = sorted([(L.FIX_X, y) for y in L.FIX_Y] + list(L.STATIONS.values()) + [L.STANDOFF]
                    + list(L.LEDS.values())[:3], key=lambda p: p[1])
    for i, (x, y) in enumerate(points):
        dim(board, (W, 0), (W, y), -(3 + 2.2 * i), orthogonal='v')
    dim(board, L.LEDS['D19'], L.LEDS['D20'], 4, orthogonal='h')
    text(board, 'holes: pot 6.80, jack 6.80, lamp 2.20, standoff 3.40, fixing slot 3.20 x 4.20',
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
