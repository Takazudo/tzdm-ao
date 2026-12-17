"""Assembled 3D stack of tzdm-ao-1u (board + part envelopes + front panel) and its collision checks.

    python3 assembly3d.py [--out fab/3d/tzdm-ao-1u-assembly.glb] [--json ../test/assembly3d.json]

kicad-cli GLB exports carry no component bodies on this host (no KiCad stock 3D library; the shared WRL
envelopes are not read by the STEP/GLB exporter), so the assembly uses analytic envelopes: each part is its
courtyard rectangle extruded to its body height (heights below, with their sources), jacks and pots also get
their bushing/shaft cylinders through the panel. The board and panel themselves are kicad-cli GLBs with copper,
mask and silk. Checks: front envelopes vs the panel rear plane, panel-passing cylinders vs their bores, light
columns, rear envelope (bare depth). Units mm in the report; the GLB is in metres like KiCad's.
"""
from pathlib import Path
import argparse
import json
import subprocess
import sys
import tempfile

import numpy as np
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parent))
import layout as L  # noqa: E402
import stack_drawing as S  # noqa: E402

# body height above the mounting face (mm) and source
HEIGHT = {
    'C_0603_1608Metric': (0.95, 'Samsung/Murata 0603 1 uF X5R max thickness class 0.9 +0.05'),
    'R_0603_1608Metric': (0.55, 'Yageo RC0603 0.45 +0.10'),
    'C_1206_3216Metric': (1.80, '1206 10 uF 50 V class max 1.8'),
    'R_1206_3216Metric': (0.70, '1206 thick-film resistor 0.55 +0.15'),
    'R_1210_3225Metric': (0.70, '1210 thick-film resistor 0.55 +0.15'),
    'D_SMA': (2.44, 'DO-214AC max height'),
    'SOD-123': (1.35, 'SOD-123 max (shared WRL 1.3)'),
    'SOT-23': (1.12, 'SOT-23 max (shared WRL 1.1)'),
    'TSSOP-14_4.4x5mm_P0.65mm': (1.20, 'TSSOP max 1.2'),
    'TSSOP-8_4.4x3mm_P0.65mm': (1.20, 'TSSOP max 1.2'),
    'MSOP-8_3x3mm_P0.65mm': (1.10, 'MSOP-8 (DGK) max 1.1'),
    'TI_RRP0016A': (0.80, 'TI RRP0016A max 0.8 (shared WRL)'),
    'R_Array_Convex_4x0612': (0.60, 'convex 0612 array max class 0.6'),
    'R_Array_Convex_2x0606': (0.60, 'convex 0606 array max class 0.6'),
    'LED0402-Kingbright-White': (0.50, 'shared WRL 0.5'),
    'LED0402-Kingbright-Red': (0.50, 'shared WRL 0.2; 0.5 used as envelope'),
    'TestPoint_Pad_D1.5mm': (0.05, 'bare pad'),
    'JST_PH_B3B-PH-K_1x03_P2.00mm_Vertical': (S.P['ph_header'][0], S.P['ph_header'][2]),
    'Jack_3.5mm_QingPu_WQP518MA': (S.P['jack_body'][0], S.P['jack_body'][2]),
    'PTV09A-4020F': (S.P['pot_body'][0] + S.P['pot_body'][1], 'PTV09A body depth 6.0 +0.5 (worst)'),
}
PANEL_REAR = S.P['jack_body'][0]      # board front face to panel rear face
MIN_FRONT_GAP = 0.5                   # required air between a front envelope and the panel rear (project screen)


def kicad_glb(pcb, out):
    subprocess.run(['kicad-cli', 'pcb', 'export', 'glb', '-f', '--no-components', '--include-pads',
                    '--include-soldermask', '-o', str(out), str(pcb)],
                   check=True, capture_output=True)
    return trimesh.load(str(out), force='scene')


def envelopes():
    placement = json.loads((L.CAD / 'placement.json').read_text())
    out = []
    for ref in sorted(placement):
        p = placement[ref]
        name = p['fp']
        h, src = HEIGHT[name]
        rect = L.place_rect(L.parse_courtyard(name, 'F.CrtYd'), p['x'], p['y'], p['rot'], back=p['side'] == 'B')
        out.append(dict(ref=ref, fp=name, side=p['side'], rect=[round(v, 3) for v in rect], h=h, src=src))
    return out


def box(rect, z0, z1):
    x0, y0, x1, y1 = rect
    m = trimesh.creation.box(extents=[x1 - x0, z1 - z0, y1 - y0])
    m.apply_translation([(x0 + x1) / 2, (z0 + z1) / 2, (y0 + y1) / 2])
    return m


def cylinder(x, y, d, z0, z1):
    m = trimesh.creation.cylinder(radius=d / 2, height=z1 - z0, sections=48)
    m.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))
    m.apply_translation([x, (z0 + z1) / 2, y])
    return m


def build(out_glb):
    env = envelopes()
    t = L.BOARD_T
    rep = dict(panel_rear_above_board_front=PANEL_REAR, envelopes=len(env))
    # front envelopes vs panel rear (jacks are the spacers and seat on it by design)
    front = [e for e in env if e['side'] == 'F' and not e['fp'].startswith('Jack')]
    worst = min(front, key=lambda e: PANEL_REAR - e['h'])
    rep['front_gap_min'] = round(PANEL_REAR - worst['h'], 3)
    rep['front_gap_worst_part'] = worst['ref']
    rep['front_tallest_smt'] = max((e['h'], e['ref']) for e in front if not e['fp'].startswith('PTV'))
    rear = [e for e in env if e['side'] == 'B']
    rep['rear_tallest'] = max((e['h'], e['ref']) for e in rear)
    rep['rear_tallest_smt'] = max((e['h'], e['ref']) for e in rear if not e['fp'].startswith('JST'))
    rep['bare_depth_from_panel_rear'] = round(PANEL_REAR + t + max(rep['rear_tallest'][0], S.P['jack_tail'][0] - t), 3)
    # panel-passing features vs bores (radial, nominal, before position tolerance)
    bores = {h[0]: h for h in L.panel_holes()}
    rad = {}
    for ref, s in L.STATIONS.items():
        _, _, bx, by, bd = bores['B_' + ref]
        feat = 6.0 + (0.15 if ref.startswith('J') else 0.0)
        rad[ref] = round((bd - feat) / 2 - ((s['x'] - bx) ** 2 + (s['y'] - by) ** 2) ** 0.5, 3)
    rep['bore_radial_nominal'] = rad
    # light columns: no other front envelope inside an LED column (LED rect + 0.4) below the panel
    hits = []
    for ref in L.LEDS:
        led = next(e for e in env if e['ref'] == ref)
        col = (led['rect'][0] - 0.4, led['rect'][1] - 0.4, led['rect'][2] + 0.4, led['rect'][3] + 0.4)
        for e in env:
            if e['side'] == 'F' and e['ref'] != ref and L.rect_gap(col, e['rect']) < 0:
                hits.append((ref, e['ref']))
    rep['light_column_intrusions'] = hits
    rep['pass'] = rep['front_gap_min'] >= MIN_FRONT_GAP and not hits and min(rad.values()) > 0
    if out_glb:
        with tempfile.TemporaryDirectory() as d:
            scene = trimesh.Scene()
            board = kicad_glb(L.CAD / 'tzdm-ao-1u.kicad_pcb', Path(d) / 'b.glb')
            panel = kicad_glb(L.CAD / 'tzdm-ao-1u-panel.kicad_pcb', Path(d) / 'p.glb')
            # KiCad GLB: metres, Y up from the board's bottom face; F side faces +Y
            for g in board.dump():
                scene.add_geometry(g, geom_name='board')
            off = (t + PANEL_REAR) / 1000.0
            for g in panel.dump():
                g.apply_translation([0, off, 0])
                scene.add_geometry(g, geom_name='panel')
            colours = {'F': [200, 200, 200, 255], 'B': [120, 120, 140, 255]}
            for e in env:
                x0, y0, x1, y1 = (v + o for v, o in zip(e['rect'], (L.ORIGIN[0], L.ORIGIN[1]) * 2))
                if e['side'] == 'F':
                    m = box((x0, y0, x1, y1), t, t + e['h'])
                else:
                    m = box((x0, y0, x1, y1), -e['h'], 0)
                m.apply_scale(0.001)
                m.visual.vertex_colors = np.tile(colours[e["side"]], (len(m.vertices), 1))
                scene.add_geometry(m, geom_name=e['ref'])
            for ref, s in L.STATIONS.items():
                x, y = s['x'] + L.ORIGIN[0], s['y'] + L.ORIGIN[1]
                if ref.startswith('J'):
                    c = cylinder(x, y, 6.0, t + PANEL_REAR, t + PANEL_REAR + S.P['jack_bushing'][0])
                else:
                    c = cylinder(x, y, 6.0, t + S.P['pot_body'][0], t + S.P['pot_shaft'][0])
                c.apply_scale(0.001)
                c.visual.vertex_colors = np.tile([90, 90, 90, 255], (len(c.vertices), 1))
                scene.add_geometry(c, geom_name=ref + '-axis')
            Path(out_glb).parent.mkdir(parents=True, exist_ok=True)
            data = scene.export(file_type='glb')
            Path(out_glb).write_bytes(data)
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(L.CAD / 'fab' / '3d' / 'tzdm-ao-1u-assembly.glb'))
    ap.add_argument('--json', default=str(L.CAD.parent / 'test' / 'assembly3d.json'))
    a = ap.parse_args()
    rep = build(a.out)
    Path(a.json).write_text(json.dumps(rep, indent=1, sort_keys=True) + '\n')
    print(json.dumps({k: v for k, v in rep.items() if k != 'bore_radial_nominal'}))
    return 0 if rep['pass'] else 1


if __name__ == '__main__':
    sys.exit(main())
