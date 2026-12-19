"""Generate cad/tzdm-ao-1u-panel.kicad_pcb: the Intellijel 1U front panel (width from layout.HP) as a 1.6 mm FR-4 board.

Run with the KiCad python: /usr/bin/python3 gen_panel.py
Holes are NPTH footprints at the same coordinates as the board's panel-facing parts
(layout.py). Front silkscreen carries the artwork; no copper is used, so copper/mask
conflicts cannot arise. Dimensions are on Dwgs.User for the drawing export.
"""
from math import cos, radians, sin
from pathlib import Path
import json
import sys

import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parent))
import layout as L  # noqa: E402
from kicad_helpers import circle, deterministic_uuids, dim, npth, outline, segment, text  # noqa: E402

PCB = L.CAD / 'tzdm-ao-1u-panel.kicad_pcb'
PRO = L.CAD / 'tzdm-ao-1u-panel.kicad_pro'
F, B = pcbnew.F_SilkS, pcbnew.B_SilkS
SCALE_R = 6.6          # scale text radius around the shaft (knob Ø10 trial covers r 5)
TICK = (5.4, 6.0)      # tick ring
TRAVEL = 140.0         # ± degrees from 12 o'clock; PTV09A 280° mechanical angle
LABEL = 1.2            # label text height


def scale(board, x, y, marks):
    for ang, label in marks:
        a = radians(ang)
        for r0, r1 in (TICK,):
            segment(board, F, (x + r0 * sin(a), y - r0 * cos(a)), (x + r1 * sin(a), y - r1 * cos(a)), 0.2)
        text(board, label, x + (SCALE_R + 0.9) * sin(a), y - (SCALE_R + 0.9) * cos(a), F, 1.0, 0.15)


def build():
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(2)
    board.GetDesignSettings().SetBoardThickness(pcbnew.FromMM(L.PANEL_T))
    outline(board, 0, 0, L.PANEL_W, L.PANEL_H)
    for ref, role, x, y, d in L.panel_holes():
        npth(board, ref, x, y, d, f'{role} Ø{d:.2f}')

    # front artwork
    text(board, 'tzdm', L.PANEL_W / 2 - 3.2, 3.2, F, 2.0, 0.3, bold=True)
    text(board, 'ao', L.PANEL_W / 2 + 4.2, 3.2, F, 2.0, 0.3)
    for ref, s in L.STATIONS.items():
        x, y = s['x'], s['y']
        if ref == 'RV1':
            text(board, 'ATTEN', x, 9.0, F, LABEL, 0.2)
            scale(board, x, y, [(-TRAVEL, '−'), (0, '0'), (TRAVEL, '+')])
        elif ref == 'RV2':
            text(board, 'OFFSET', x, 9.0, F, LABEL, 0.2)
            scale(board, x, y, [(-TRAVEL, '−5'), (0, '0'), (TRAVEL, '+5')])
        elif ref == 'J1':
            text(board, 'IN', x, 9.0, F, LABEL, 0.2)
        elif ref == 'J2':
            text(board, 'CV', x, y + 5.6, F, LABEL, 0.2)
        elif ref == 'J3':
            text(board, 'OUT', x, y - 5.6, F, LABEL, 0.2)
        if ref.startswith('J'):
            circle(board, F, (x, y), L.NUT_D + 1.0, 0.15)
    for ref, s in L.LEDS.items():
        circle(board, F, (s['x'], s['y']), L.LED_BORE_D + 0.8, 0.15)
    text(board, 'LVL', L.LEDS['D19']['x'], L.LEDS['D19']['y'] + 2.3, F, 1.0, 0.15)
    text(board, 'CLIP', L.LEDS['D20']['x'], L.LEDS['D20']['y'] + 2.3, F, 1.0, 0.15)
    text(board, f'1u · {L.HP}hp', L.PANEL_W / 2, L.PANEL_H - 3.0, F, 1.0, 0.15)

    # rear marking (mirrored, read from the back)
    text(board, 'tzdm-ao-1u panel A4 · 1.6 FR-4', L.PANEL_W / 2, 6.6, B, 1.0, 0.15, mirror=True)
    text(board, 'board J4: Eurorack 10-pin, red stripe (-12 V) down', L.PANEL_W / 2, 33.4, B, 1.0, 0.15, mirror=True)

    # dimensions: X chain above the panel from the left edge, Y chain left of it from the top edge
    W, H = L.PANEL_W, L.PANEL_H
    dim(board, (0, H), (W, H), 5.0, 'x')
    dim(board, (W, 0), (W, H), 5.0, 'y')
    xs = sorted({round(v, 3) for v in list(L.FIX_X) + [s['x'] for s in L.STATIONS.values()]
                 + [s['x'] for s in L.LEDS.values()]})
    for i, x in enumerate(xs):
        dim(board, (0, 0), (x, 0), -(2.5 + 1.6 * i), 'x', size=0.7)
    ys = sorted({round(v, 3) for v in list(L.FIX_Y) + [s['y'] for s in L.STATIONS.values()]
                 + [s['y'] for s in L.LEDS.values()]})
    for i, y in enumerate(ys):
        dim(board, (0, 0), (0, y), -(2.5 + 1.6 * i), 'y', size=0.7)
    pcbnew.SaveBoard(str(PCB), board)
    deterministic_uuids(PCB, 'a4-1u-panel')
    # panel holes are generated NPTH footprints with no library, so the library-link checks do not apply
    pro = dict(meta=dict(filename=PRO.name, version=3),
               board=dict(design_settings=dict(rules=dict(min_hole_to_hole=0.5, min_copper_edge_clearance=0.3,
                                                          min_text_height=1.0, min_text_thickness=0.15,
                                                          min_silk_clearance=0.15),
                                               rule_severities=dict(lib_footprint_issues='ignore', lib_footprint_mismatch='ignore'),
                                               meta=dict(version=2))))
    PRO.write_text(json.dumps(pro, indent=2, sort_keys=True) + '\n')
    print(f'panel {L.PANEL_W} x {L.PANEL_H}, {len(L.panel_holes())} holes')


if __name__ == '__main__':
    build()
