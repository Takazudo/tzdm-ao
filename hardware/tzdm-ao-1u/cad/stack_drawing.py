"""Depth/tolerance stack for tzdm-ao-1u and its edge-view drawing (SVG).

Usage: python3 stack_drawing.py OUT.svg [--json OUT.json]
Z is depth from the panel's rear face (positive into the case). Values marked
'trial' or 'assumed' are not supplier-confirmed; the source column says which.
"""
from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import layout as L  # noqa: E402

# name: (nominal, tolerance, source)
P = {
    'panel_t': (L.PANEL_T, 0.10, '1.5 mm aluminium sheet, anodised; ±0.10 is a trial value until the panel maker is chosen'),
    'jack_body': (9.0, 0.15, 'HOAUC PJ-301CM drawing: body depth 9.00 +/-0.15 (NEEDS BENCH)'),
    'jack_bushing': (5.6, 0.15, 'HOAUC PJ-301CM drawing: 5.60 +/-0.15 from the body to the end of the thread, thread M6 4.6 long in front of the step'),
    'jack_collar': (1.0, 0.15, 'HOAUC PJ-301CM drawing: step of 7.9 x 6.2 in front of the body; the panel lies on it'),
    'jack_tail': (3.3, 0.20, 'HOAUC PJ-301CM drawing: terminal end 12.30 +/-0.20 from the body front, 3.3 behind the body'),
    'washer': (0.5, 0.05, '6 x 9 x 0.5, seller table 0.45 to 0.5; https://ja.aliexpress.com/item/32918722399.html'),
    'nut': (1.9, 0.10, 'HOAUC PJ-301CM drawing: nut 1.90 high; tolerance is a trial'),
    'pot_body': (6.0, 0.5, 'Bourns PTV09A drawing 4: depth 6.0 ±0.5 from the seating plane'),
    'pot_shaft': (20.0, 0.5, 'Bourns PTV09A-4020F: shaft L=20 from the seating plane (A2 reads ±0.5)'),
    'pot_flat': (7.0, 0.0, 'Bourns PTV09A F-shaft flat length 7'),
    'board_t': (L.BOARD_T, 0.10, 'JLC04081H-3313 0.8 mm four-layer, ±0.1 finished'),
    'led_h': (0.5, 0.05, 'LED0402 shared model height 0.5 (white); supplier drawing not checked here'),
    'rear_smt': (2.5, 0.0, 'assumed envelope: SMA 2.3 class is the tallest rear SMT'),
    'ph_header': (8.5, 0.2, 'XFCN PZ254V-12-10P insulator 2.5 + pins 6.0 +/-0.20 (fact-pz254v-12-10p-body)'),
    'ph_mated': (18.2, 0.9, 'Wurth 61201023021 mated top: insulator 2.5 + body 6.9 + strain relief 8.8 scaled '
                             '(src-61201023021-ds; hardware/shared/test/connector/j4-connector.json)'),
    'bend': (10.0, 2.0, 'A2 trial cable bend/strain volume 10 (12 worst)'),
    'knob_gap': (0.5, 0.0, 'A2 requirement: knob skirt gap >= 0.5'),
}


def stack():
    v = {k: x[0] for k, x in P.items()}
    t = {k: x[1] for k, x in P.items()}
    z = {}
    z['panel_front'] = -v['panel_t']
    z['board_front'] = v['jack_body'] + v['jack_collar']     # the panel lies on the step of the jack
    z['board_back'] = z['board_front'] + v['board_t']
    z['jack_bushing_tip'] = v['jack_collar'] - v['jack_bushing']
    z['nut_front'] = -(v['panel_t'] + v['washer'] + v['nut'])
    z['pot_body_front'] = z['board_front'] - v['pot_body']
    z['pot_shaft_tip'] = z['board_front'] - v['pot_shaft']
    z['led_top'] = z['board_front'] - v['led_h']
    z['jack_tail_end'] = z['board_front'] + v['jack_tail']
    z['rear_smt'] = z['board_back'] + v['rear_smt']
    z['ph_top'] = z['board_back'] + v['ph_header']
    z['ph_mated'] = z['board_back'] + v['ph_mated']
    z['installed'] = z['ph_mated'] + v['bend']
    r = {}
    # jack: thread past the nut; nut fully on the thread, which starts at the panel rear
    r['thread_past_nut'] = z['nut_front'] - z['jack_bushing_tip']
    r['thread_past_nut_worst'] = r['thread_past_nut'] - t['panel_t'] - t['washer'] - t['nut'] - t['jack_bushing']
    r['nut_clear_of_collar'] = v['panel_t'] + v['washer']
    r['nut_clear_of_collar_worst'] = r['nut_clear_of_collar'] - t['panel_t'] - t['jack_collar']
    # pot: body clear of the panel rear, shaft free length in front of the panel
    r['pot_body_to_panel'] = z['pot_body_front']
    r['pot_body_to_panel_worst'] = z['pot_body_front'] - t['pot_body'] - t['jack_body']
    r['shaft_free'] = -z['pot_shaft_tip'] - v['panel_t']
    r['shaft_free_worst'] = r['shaft_free'] - t['pot_shaft'] - t['jack_body'] - t['panel_t']
    r['knob_engagement_max'] = min(v['pot_flat'], r['shaft_free_worst'] - v['knob_gap'])
    # light path
    r['light_guide_len_flush'] = z['led_top'] + v['panel_t']
    r['bore_radial'] = (L.LED_BORE_D - L.LIGHT_GUIDE_D) / 2
    r['bore_radial_worst'] = r['bore_radial'] - 0.10 - 0.05
    r['jack_bore_radial_worst'] = (L.JACK_BORE_D - 0.1 - (6.0 + 0.15)) / 2 - 0.10
    r['pot_bore_radial_worst'] = (L.POT_BORE_D - 0.1 - 6.0) / 2 - 0.20
    # depth
    r['bare_depth'] = max(z['ph_top'], z['jack_tail_end'], z['rear_smt'])
    r['bare_depth_worst'] = r['bare_depth'] + t['jack_body'] + t['board_t'] + t['ph_header']
    r['installed_depth'] = z['installed']
    r['installed_depth_worst'] = (z['board_back'] + t['jack_body'] + t['board_t'] + v['ph_mated'] + t['ph_mated']
                                  + v['bend'] + t['bend'])
    r['jack_tail_past_board'] = z['jack_tail_end'] - z['board_back']
    return v, t, z, {k: round(x, 3) for k, x in r.items()}


def svg(z, r, out):
    S = 11.0
    W, H = 1240, 1270
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
         'font-family="DejaVu Sans,sans-serif" font-size="12">', f'<rect width="{W}" height="{H}" fill="white"/>']
    ph = L.PANEL_H
    by0, by1 = L.BOARD_Y
    rail = (ph - L.RAIL_OPENING) / 2
    s.append('<text x="20" y="30" font-size="18" fill="#163346">tzdm-ao-1u · depth stack · Z from the panel rear face (mm) · '
             'nominal; worst cases below</text>')

    def section(oy, title, parts):
        ox = 40

        def X(zv):
            return ox + S * (zv + 23)

        def Y(yv):
            return oy + S * yv
        s.append(f'<text x="20" y="{oy - 14}" font-size="15" fill="#163346">{title}</text>')
        legend = []

        def box(z0, z1, y0, y1, fill, label=None):
            s.append(f'<rect x="{X(z0):.1f}" y="{Y(y0):.1f}" width="{S * (z1 - z0):.1f}" height="{S * (y1 - y0):.1f}" '
                     f'fill="{fill}" stroke="#163346" stroke-width="0.8"/>')
            if label:
                legend.append((fill, label))
        box(-P['panel_t'][0], 0, 0, ph, '#dfe7eb', 'panel 1.5 aluminium (Z -1.5..0)')
        box(0, 30, 0, rail, '#eeeeee', f'rail-lip zone, {rail:.3f} each edge (22.5 opening)')
        box(0, 30, ph - rail, ph, '#eeeeee')
        box(z['board_front'], z['board_back'], by0, by1, '#188273', 'board 0.8, front face Z 10.0')
        for p in parts:
            box(*p)
        for zv in sorted({0, z['board_front'], z['board_back'], z['ph_top'], z['installed'], z['pot_shaft_tip'],
                          z['nut_front'], z['jack_bushing_tip']}):
            s.append(f'<line x1="{X(zv):.1f}" y1="{Y(ph) + 6:.1f}" x2="{X(zv):.1f}" y2="{Y(ph) + 18:.1f}" stroke="#163346"/>')
        ticks = sorted({0, z['board_front'], z['ph_top'], z['installed'], z['pot_shaft_tip'], z['jack_bushing_tip']})
        for zv in ticks:
            s.append(f'<text x="{X(zv) - 10:.1f}" y="{Y(ph) + 32:.1f}">{zv:.1f}</text>')
        for i, (fill, label) in enumerate(legend):
            yy = oy + 18 * i
            s.append(f'<rect x="{X(31):.1f}" y="{yy - 10}" width="14" height="12" fill="{fill}" stroke="#163346"/>')
            s.append(f'<text x="{X(31) + 20:.1f}" y="{yy}">{label}</text>')
    y = L.STATIONS['J3']['y']
    yl = L.LEDS['D19']['y']
    section(80, 'A · section through J3 (OUT) and the OUT/CLIP lights', [
        (P['jack_collar'][0], z['board_front'], y - 5.7, y + 4.8, '#334c61', 'PJ-301CM body 9 (axis 5.7 below top)'),
        (0, P['jack_collar'][0], y - 3.1, y + 3.1, '#5b7485', 'step 1.0, 7.9 x 6.2: the panel lies on it'),
        (z['jack_bushing_tip'], 0, y - 3.0, y + 3.0, '#8297a3', 'M6 thread 4.6'),
        (-P['panel_t'][0] - P['washer'][0], -P['panel_t'][0], y - 4.5, y + 4.5, '#97aab3', 'washer 6 x 9 x 0.5'),
        (z['nut_front'], -P['panel_t'][0] - P['washer'][0], y - 4.0, y + 4.0, '#b7cad3', 'nut 1.9'),
        (-22, z['nut_front'], y - 4.0, y + 4.0, '#e9eef1', 'Ø8 plug barrel (trial)'),
        (-P['panel_t'][0], z['led_top'], yl - 0.9, yl + 0.9, '#ffe758', 'Ø1.8 light guide in Ø2.2 bore'),
        (z['board_front'], z['jack_tail_end'], y - 6.6, y - 6.2, '#334c61', None),
        (z['board_back'], z['rear_smt'], 21.0, 29.0, '#9fc8bf', 'rear SMT envelope 2.5'),
    ])
    yp = L.STATIONS['RV2']['y']
    yj = L.J4['y'] - 2 * 2.54   # J4 pin-field centre: pin 1 at the origin, rows up the board
    section(620, 'B · section through RV2 (OFFSET) and J4 power', [
        (z['pot_body_front'], z['board_front'], yp - 5.0, yp + 5.0, '#da9046', 'PTV09A body 6.0 ±0.5'),
        (z['pot_shaft_tip'], z['pot_body_front'], yp - 3.0, yp + 3.0, '#f2c58f', 'Ø6 shaft L 20 from seating plane'),
        (z['pot_shaft_tip'], z['pot_shaft_tip'] + 7.0, yp - 5.0, yp + 5.0, '#fbe3c4', 'Ø10 knob on 7 flat (trial)'),
        (z['board_back'], z['ph_top'], yj - 6.35, yj + 6.35, '#b74459', '2x5 pin header 8.5'),
        (z['ph_top'], z['ph_mated'], yj - 7.7, yj + 7.7, '#e7a0ab', 'mated IDC socket to 18.2 (Wurth envelope, relief scaled)'),
        (z['ph_mated'], z['installed'], yj - 7.2, yj + 7.2, '#f6d5da', 'cable bend / strain 10 (trial)'),
    ])
    lines = [f'bare electronics {r["bare_depth"]:.1f} (worst {r["bare_depth_worst"]:.1f}) · installed with mated IDC socket + bend '
             f'{r["installed_depth"]:.1f} (worst {r["installed_depth_worst"]:.1f})',
             f'thread past nut {r["thread_past_nut"]:.2f} (worst {r["thread_past_nut_worst"]:.2f}) · nut start past the step '
             f'{r["nut_clear_of_collar"]:.2f} (worst {r["nut_clear_of_collar_worst"]:.2f})',
             f'shaft free {r["shaft_free"]:.2f} (worst {r["shaft_free_worst"]:.2f}) · pot body to panel {r["pot_body_to_panel"]:.2f} '
             f'(worst {r["pot_body_to_panel_worst"]:.2f})',
             f'light guide {r["light_guide_len_flush"]:.2f} for a flush face · Ø2.2 bore radial {r["bore_radial"]:.2f} '
             f'(worst {r["bore_radial_worst"]:.2f}) · jack tail past board {r["jack_tail_past_board"]:.2f}']
    for i, line in enumerate(lines):
        s.append(f'<text x="20" y="{H - 90 + 20 * i}" font-size="13" fill="#163346">{line}</text>')
    s.append('</svg>')
    Path(out).write_text('\n'.join(s) + '\n')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('svg')
    ap.add_argument('--json')
    a = ap.parse_args()
    v, t, z, r = stack()
    svg(z, r, a.svg)
    if a.json:
        Path(a.json).write_text(json.dumps(dict(inputs={k: dict(nominal=x[0], tol=x[1], source=x[2]) for k, x in P.items()},
                                                z={k: round(x, 3) for k, x in z.items()}, results=r), indent=1) + '\n')
    for k, x in r.items():
        print(f'{k:28s} {x:8.3f}')


if __name__ == '__main__':
    main()
