#!/usr/bin/env python3
"""Depth and tolerance stack for tzdm-ao-3u; writes cad/drawings/stack.svg and test/depth-stack.json.

    python3 -I hardware/tzdm-ao-3u/cad/gen/stack.py [--check]

Z is mm from the panel back, positive into the case; the panel front is at -PANEL_T.
Each entry is (nominal, worst) with the worst case taken in the direction that hurts.
Values marked 'assumed' have no retained source and must be confirmed on samples.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VAR = HERE.parents[1]
sys.path.insert(0, str(HERE))
import layout as L  # noqa: E402

T_PANEL = (L.PANEL_T, 0.10)   # 1.5 aluminium sheet; the tolerance is a trial value until the panel maker is chosen
SEAT = (L.CARD_SEAT_Z, 0.30)  # jack body 9.0 and step 1.0, +/-0.15 (HOAUC drawing) plus seating, A2 allowance
T_CARD = (L.CARD_T, 0.10)     # JLCPCB < 1.0 mm: +/-0.1
PH_H = 8.5                    # PZ254V-12-10P insulator 2.5 + pins 6.0 (fact-pz254v-12-10p-body)
PH_ALLOW = 0.2                # pin length tolerance +/-0.20 (XFCN drawing)
MATE, MATE_W = 18.2, 19.1     # Wurth 61201023021 mated top: 2.5 + 6.9 + 8.8 scaled strain relief (src-61201023021-ds)
BEND, BEND_W = 10.0, 12.0     # A2 cable bend / strain relief volume
LEAD = 2.5                    # jack terminal 3.3 minus 0.8 card
REAR_SMD = 2.5                # assumed: SS14 SMA body height is not in the owner bundle
SHAFT, SHAFT_TOL = 20.0, 0.5  # PTV09A-4020F shaft length datum
THREAD, THREAD_TOL = 4.6, 0.15  # in front of the step, so from the panel back
NUT, NUT_TOL, WASHER = 1.9, 0.10, 0.5  # nut 1.90 by the HOAUC drawing, tolerance a trial; washer 6 x 9 x 0.5: https://ja.aliexpress.com/item/32918722399.html
LED_H = {'white APHHS1005QWF/D': 0.5, 'red APG1005SEC/E-T': 0.2}


def stack():
    tp, tpt = T_PANEL
    z, zt = SEAT
    c, ct = T_CARD
    rows = {
        'panel front Z': (-tp, -(tp + tpt)),
        'card F face Z': (z, z + zt),
        'card B face Z': (z + c, z + zt + c + ct),
        'THT lead tips Z': (z + c + LEAD, z + zt + c + ct + LEAD),
        'rear SMD top Z (assumed 2.5)': (z + c + REAR_SMD, z + zt + c + ct + REAR_SMD),
        'bare electronics incl. J4 header Z': (z + c + PH_H, z + zt + c + ct + PH_H + PH_ALLOW),
        'installed incl. mated IDC socket and bend Z': (z + c + MATE + BEND, z + zt + c + ct + MATE_W + BEND_W),
    }
    front = {
        'pot shaft beyond panel front': (SHAFT - z - tp, SHAFT - SHAFT_TOL - (z + zt) - (tp + tpt)),
        'pot D-flat length (F type)': (7.0, 7.0),
        'jack thread beyond panel front': (THREAD - tp, THREAD - THREAD_TOL - (tp + tpt)),
        'jack thread spare after washer and nut': (THREAD - tp - WASHER - NUT,
                                                   THREAD - THREAD_TOL - (tp + tpt) - WASHER - (NUT + NUT_TOL)),
    }
    for name, h in LED_H.items():
        front[f'light guide length to {name} top'] = (z + tp - h, z + zt + tp + tpt - h)
    radial = {
        'pot shaft 6.0+0/-0.1 in 6.80 bore': ((L.POT_HOLE - 6.0) / 2, (L.POT_HOLE - 0.1 - 6.0) / 2 - 0.2),
        'jack thread 6.0+/-0.15 in 7.00 bore': ((L.JACK_HOLE - 6.0) / 2, (L.JACK_HOLE - 0.1 - 6.15) / 2 - 0.2),
        'light guide 1.8 in 2.20 bore': ((L.LED_HOLE - 1.8) / 2, (L.LED_HOLE - 0.1 - 1.8) / 2 - 0.1),
        'M3 screw 3.0 in 3.40 panel hole': ((L.PANEL_STANDOFF_HOLE - 3.0) / 2, (L.PANEL_STANDOFF_HOLE - 0.1 - 3.0) / 2 - 0.1),
    }
    r = lambda d: {k: [round(a, 3), round(b, 3)] for k, (a, b) in d.items()}  # noqa: E731
    return {'z_mm_nominal_worst': r(rows), 'front_mm_nominal_worst': r(front),
            'radial_clearance_mm_nominal_worst': r(radial),
            'notes': ['worst radial includes 0.1 bore undersize and card/part axis error (0.2 pot/jack, 0.1 guide/screw)',
                      'standoff M3 hex 10.0 mm must equal the jack seat; a longer standoff lifts the jacks off the panel',
                      'REAR_SMD and nut are assumptions without a retained source; washer from a seller table']}


def svg(s):
    k = 6.0
    ox, oy = 60, 40
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="560" height="900" viewBox="0 0 560 900" font-family="DejaVu Sans, sans-serif" font-size="11">',
           '<rect width="560" height="900" fill="white"/>',
           '<text x="20" y="22" font-size="14">tzdm-ao-3u edge view, Z from panel back (mm), nominal</text>']

    def box(z0, z1, y0, y1, fill, label=None):
        out.append(f'<rect x="{ox + (z0 + 12) * k:.1f}" y="{oy + y0 * k * 0.6:.1f}" width="{(z1 - z0) * k:.1f}" '
                   f'height="{(y1 - y0) * k * 0.6:.1f}" fill="{fill}" stroke="#163346" stroke-width="0.6"/>')
        if label:
            out.append(f'<text x="{ox + (z1 + 12) * k + 4:.1f}" y="{oy + (y0 + y1) / 2 * k * 0.6 + 4:.1f}">{label}</text>')

    z = L.CARD_SEAT_Z
    box(-L.PANEL_T, 0, 0, L.PANEL_H, '#dfe7eb', 'panel 1.5 aluminium')
    box(z, z + L.CARD_T, L.CARD_Y0, L.CARD_Y0 + L.CARD_H, '#188273')
    for ref, (_, y) in L.STATIONS.items():
        if ref.startswith('RV'):
            box(z - 6.8, z, y - 5, y + 5, '#da9046')
            box(z - SHAFT, z - 6.8, y - 3, y + 3, '#da9046', f'{ref} shaft')
        else:
            box(1.0, z, y - 4.5, y + 6, '#334c61')
            box(0, 1.0, y - 3, y + 3, '#5b7485')
            box(-L.PANEL_T - (THREAD - L.PANEL_T), 0, y - 3, y + 3, '#8297a3', f'{ref}')
            box(-L.PANEL_T - WASHER - NUT, -L.PANEL_T, y - 4, y + 4, '#b7cad3')
    sx, sy = L.STANDOFF
    box(0, z, sy - 2.75, sy + 2.75, '#bbbbbb', 'M3 standoff 10.0')
    py = (L.J4_ROWS_Y[0] + L.J4_ROWS_Y[1]) / 2
    box(z + L.CARD_T, z + L.CARD_T + PH_H, py - 6.35, py + 6.35, '#b74459', 'J4 2x5')
    box(z + L.CARD_T + PH_H, z + L.CARD_T + MATE + BEND, py - 7.7, py + 7.7, '#f0c0c8', 'IDC socket + bend')
    y = 640
    out.append(f'<text x="20" y="{y}" font-size="12">Depth (nominal / worst)</text>')
    for i, (name, (nom, worst)) in enumerate(list(s['z_mm_nominal_worst'].items()) + list(s['front_mm_nominal_worst'].items())):
        out.append(f'<text x="20" y="{y + 16 * (i + 1)}">{name}: {nom:.2f} / {worst:.2f}</text>')
    out.append('</svg>')
    return '\n'.join(out) + '\n'


def main():
    s = stack()
    js = json.dumps(s, indent=1) + '\n'
    sv = svg(s)
    dj, ds = VAR / 'test/depth-stack.json', VAR / 'cad/drawings/stack.svg'
    if '--check' in sys.argv:
        ok = dj.read_text() == js and ds.read_text() == sv
        print('stack', 'matches' if ok else 'DRIFT')
        return 0 if ok else 1
    ds.parent.mkdir(exist_ok=True)
    dj.write_text(js)
    ds.write_text(sv)
    print(js)
    return 0


if __name__ == '__main__':
    sys.exit(main())
