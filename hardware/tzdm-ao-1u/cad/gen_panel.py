"""Generate cad/tzdm-ao-1u-panel.kicad_pcb: the Intellijel 1U front panel (width from layout.HP) as a KiCad board.

Run with the KiCad python: /usr/bin/python3 gen_panel.py
Holes are NPTH footprints at the same coordinates as the board's panel-facing parts
(layout.py). The panel is black anodised aluminium with white print: F.Silkscreen is the print, drawn by
hardware/shared/panel/panel_art.py from panel.py; the copper and mask layers are not used. Dimensions are on Dwgs.User for the drawing export.
"""
from pathlib import Path
import json
import sys

import pcbnew

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2] / 'shared/panel')]
import layout as L  # noqa: E402
import panel_art as A  # noqa: E402
from kicad_helpers import deterministic_uuids, dim, npth, outline, stamp  # noqa: E402
from panel import PANEL  # noqa: E402

PCB = L.CAD / 'tzdm-ao-1u-panel.kicad_pcb'
PRO = L.CAD / 'tzdm-ao-1u-panel.kicad_pro'


def build():
    if faults := A.check(PANEL):
        raise SystemExit('FAIL panel print: ' + '; '.join(faults))
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(2)
    board.GetDesignSettings().SetBoardThickness(pcbnew.FromMM(L.PANEL_T))
    outline(board, 0, 0, L.PANEL_W, L.PANEL_H)
    for ref, role, x, y, d in L.panel_holes():
        if ref in L.FIX:
            A.slot_on(board, ref, x, y, L.FIX_L, L.FIX_D, origin=L.ORIGIN)
        else:
            npth(board, ref, x, y, d, f'{role} Ø{d:.2f}')
    A.print_on(board, PANEL, L.ORIGIN)
    for item in [*board.GetDrawings(), *(f for f in board.GetFootprints() if f.GetReference() in L.FIX)]:
        stamp(item)

    # dimensions: X chain above the panel from the left edge, Y chain left of it from the top edge
    W, H = L.PANEL_W, L.PANEL_H
    dim(board, (0, H), (W, H), 5.0, 'x')
    dim(board, (W, 0), (W, H), 5.0, 'y')
    xs = sorted({round(v, 3) for v in [x for x, _ in L.FIX.values()] + [s['x'] for s in L.STATIONS.values()]
                 + [s['x'] for s in L.LEDS.values()]})
    for i, x in enumerate(xs):
        dim(board, (0, 0), (x, 0), -(2.5 + 1.6 * i), 'x', size=0.7)
    ys = sorted({round(v, 3) for v in [y for _, y in L.FIX.values()] + [s['y'] for s in L.STATIONS.values()]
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
