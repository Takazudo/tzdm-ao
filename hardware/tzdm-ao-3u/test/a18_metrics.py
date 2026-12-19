#!/usr/bin/python3
"""A18 layout metrics for a routed tzdm-ao-3u card (KiCad 10 pcbnew interpreter).

    /usr/bin/python3 hardware/tzdm-ao-3u/test/a18_metrics.py BOARD.kicad_pcb [--json OUT.json]

One methodology for every candidate and for the before/after comparison:
- decoupling: hardware/shared/test/routed_paths.py (explicit track/via path, zone fill excluded) plus
  check_board.decoupling() (AGND pad to nearest AGND via);
- lengths: routed track length and vias per net (check_board.board_stats);
- planes: filled area and piece count per zone;
- indicator coupling: for each quiet net, the routed length lying within COUPLE_MM (edge to edge) of
  lamp-current copper (route.LAMP + LAMP_DRIVE) on the same layer, or on the facing layer across the
  0.0994 mm F/In1 prepreg (no plane between them). In1/B have the In2 AGND plane between them and
  are not counted. Sampled every STEP_MM along each quiet track.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import pcbnew

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'cad/gen'))
sys.path.insert(0, str(REPO / 'hardware/shared/test'))
import check_board  # noqa: E402
import route  # noqa: E402
import routed_paths  # noqa: E402

LENGTH_NETS = ['IN_PROT', 'CV_PROT', 'IN_CLAMP', 'CV_CLAMP', 'IN_TIP', 'OFFSET_TIP', 'REF5', 'REFN5', 'REF_OUT',
               'REF_INV', 'REF_RAW', 'REF_NR', 'IN_BUFFER', 'OFFSET_BUFFER', 'OUT_INTERNAL', 'ATTEN_SJ', 'SUM_SJ',
               'INV_SJ', 'ATTEN_G', 'MANUAL_G', 'OUT_SENSE', 'OUT_FB', 'OUT_TIP', 'OUT_DRV', 'POS_RAW', 'NEG_RAW',
               'LIN_DRV', 'LCV_DRV', 'LOUT_DRV']
QUIET = ['IN_PROT', 'CV_PROT', 'IN_CLAMP', 'CV_CLAMP'] + route.SENSE[:5] + route.REFCORE + \
    ['REF_OUT', 'REF_INV', 'REF_NR', 'OUT_SENSE', 'OUT_FB']
QUIET = list(dict.fromkeys(QUIET))
LAMP = route.LAMP + route.LAMP_DRIVE
COUPLE_MM = 1.0
STEP_MM = 0.25
FACING = {pcbnew.F_Cu: (pcbnew.F_Cu, pcbnew.In1_Cu), pcbnew.In1_Cu: (pcbnew.In1_Cu, pcbnew.F_Cu),
          pcbnew.B_Cu: (pcbnew.B_Cu,)}


def short(n):
    return n.replace('/AO/', '')


def coupling(board):
    lamp = {}
    for t in board.GetTracks():
        if short(t.GetNetname()) in LAMP and t.GetClass() == 'PCB_TRACK':
            lamp.setdefault(t.GetLayer(), []).append(t.GetEffectiveShape(t.GetLayer()))
    for f in board.GetFootprints():
        for p in f.Pads():
            if short(p.GetNetname()) in LAMP:
                for ly in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.B_Cu):
                    if p.IsOnLayer(ly):
                        lamp.setdefault(ly, []).append(p.GetEffectiveShape(ly))
    out = {}
    for t in board.GetTracks():
        n = short(t.GetNetname())
        if n not in QUIET or t.GetClass() != 'PCB_TRACK':
            continue
        a, b = t.GetStart(), t.GetEnd()
        ln = pcbnew.ToMM(t.GetLength())
        k = max(1, int(math.ceil(ln / STEP_MM)))
        half = t.GetWidth() // 2
        others = [o for ly in FACING[t.GetLayer()] for o in lamp.get(ly, [])]
        near = 0
        for i in range(k):
            f = (i + 0.5) / k
            c = pcbnew.VECTOR2I(int(a.x + f * (b.x - a.x)), int(a.y + f * (b.y - a.y)))
            probe = pcbnew.SHAPE_CIRCLE(c, max(half, 1))
            for o in others:
                if o.Collide(probe, pcbnew.FromMM(COUPLE_MM)):
                    near += 1
                    break
        out[n] = out.get(n, 0.0) + ln * near / k
    return {n: round(v, 2) for n, v in sorted(out.items()) if v > 0}


def measure(path):
    board = pcbnew.LoadBoard(str(path))
    rp = routed_paths.measure(Path(path))
    stats = check_board.board_stats(board)
    dec = check_board.decoupling(board)
    paths = rp['decouplers']
    lens = [r['routed_mm'] for r in paths if r['routed_mm'] is not None]
    nets = {n: stats['nets'].get(n, {'length_mm': 0.0, 'vias': 0}) for n in LENGTH_NETS}
    return {
        'board': str(path),
        'decoupling_paths': [{k: r[k] for k in ('cap', 'cap_pad', 'ic_pin', 'net', 'routed_mm', 'vias',
                                                   'straight_mm')} for r in paths + rp['extra']],
        'decoupling_summary': {'mean_routed_mm': round(sum(lens) / len(lens), 2), 'count': len(lens),
                               'within_2_1_mm': sum(v <= 2.1 for v in lens),
                               'within_5_mm': sum(v <= 5 for v in lens),
                               'vias': sum(r['vias'] for r in paths)},
        'agnd_return_via_mm': {k: v['agnd_pad_to_via_mm'] for k, v in dec.items() if 'agnd_pad_to_via_mm' in v},
        'nets': {n: {'length_mm': v['length_mm'], 'vias': v['vias']} for n, v in nets.items()},
        'zones': stats['zones'],
        'totals': {'track_length_mm': stats['track_length_mm'], 'vias': stats['via_count'],
                   'layers': stats['layers']},
        'lamp_coupled_mm': {'within_mm': COUPLE_MM, 'layers': 'same layer, or F/In1 facing',
                            'nets': coupling(board)},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('board')
    ap.add_argument('--json')
    a = ap.parse_args()
    m = measure(a.board)
    text = json.dumps(m, indent=1) + '\n'
    if a.json:
        Path(a.json).write_text(text)
    print(json.dumps(m['decoupling_summary']))
    print(' '.join(f"{n}={v['length_mm']}/{v['vias']}v" for n, v in m['nets'].items()))
    print('zones', [(z['layer'], z['net'], z['pieces'], z['filled_mm2']) for z in m['zones']])
    print('agnd vias', m['agnd_return_via_mm'])
    print('coupled', m['lamp_coupled_mm']['nets'])


if __name__ == '__main__':
    main()
