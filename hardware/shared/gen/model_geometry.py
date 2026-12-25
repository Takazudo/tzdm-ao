"""Parametric part geometry, assembly builder and fit checks shared by tzdm-ao-1u and tzdm-ao-3u.

Run with KiCad's python (/usr/bin/python3: pcbnew + trimesh). The variant scripts
(hardware/tzdm-ao-1u/cad/assembly3d.py, hardware/tzdm-ao-3u/cad/gen/assembly3d.py) pass the board and panel
files in, so a rerouted or re-placed board is picked up by rerunning them.

Every modelled part is a list of features in its footprint frame (KiCad x right, y down, origin at the
footprint origin; h = height above the mounting face, away from the board on the part's own side; h < 0 is a
lead or tab going through the board). Each feature carries a fidelity label:

  derived   parametric from a dimensioned drawing (WORKFLOW.md Workflow D "derived"), inputs listed in MODELS
  envelope  an explicitly labelled bounding volume (courtyard x sourced height, or a project trial size)

Nothing here is vendor CAD and nothing is fit proof. Depth frame for the checks: Z from the panel's rear face,
positive into the case (the frame of test/mechanical.md and cad/MECHANICAL.md).
"""
from pathlib import Path
import copy
import hashlib
import json
import math
import re
import subprocess
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
LIB = ROOT / 'hardware/shared/lib/tzdm-ao.pretty'
EPS = 1e-6

# Retained source documents (hashes as recorded in the owner bundles' sources.json; working copies under
# .circuit-cache/sources/<id>/document.pdf, git-ignored). Dimensions below cite these by key.
SOURCES = {
    'ptv09': dict(source_id='src-ptv09a-4225f-b103-ds', document='Bourns PTV09 Series datasheet, rev 01/25',
                  sha256='411cdb6a62e61f9c5bc2df76ed64ee21d7bcfbee035c1ba36beff08c43f28558',
                  locator='PDF index 1 (printed page not numbered): Product Dimensions (Continued), PTV09A-4 '
                          '(Horizontal/Rear Mount, Bushingless) side and rear views; Shaft Styles F-Type table'),
    'hoauc': dict(source_id='src-hycw-pj301cm-146b-drawing', document='HOAUC drawing HYC-2610161150, PJ-301CM (LCSC mirror)',
                  sha256='11dd26fcf8772144fb2e8bfc59a616cdcbe0c14c4f26210f0fd56e4a5efd9532',
                  locator='PDF index 0, SHEET NO. 1 OF 1: side view, front views, bottom view, board openings, nut'),
    'xfcn': dict(source_id='src-pz254v-12-10p-drawing', document='XFCN drawing PZ254V-12-XX rev A1 (LCSC mirror)',
                 sha256='8a5b782aa1755a51939628299713db080bf6c9376f2494aa8942d31ff3f71a01',
                 locator='PDF index 0, SHEET 1/1: top, front and end views; dimension table row 2x05 (B 12.70); '
                         'P.C.B Hole Layout'),
    'kicad-hdr': dict(source_id='kicad-stock-footprint', document='KiCad stock PinHeader_2x05_P2.54mm_Vertical '
                      '(copied to hardware/shared/lib/tzdm-ao.pretty)', sha256=None,
                      locator='pad 1 at the origin, pad 2 at +2.54 x, rows down +y (family geometry)'),
    'apg': dict(source_id='src-apg1005sec-e-t-ds', document='Kingbright APG1005SEC/E-T DSAM9600 V.10A',
                sha256='19570994f99319c3b602ab3d854b1cb9e6c15a34aa69879e84d9a10594b8c03e',
                locator='PDF index 0, Page 1 / 4: PACKAGE DIMENSIONS (1.0 x 0.5, height 0.2)'),
    'xl1005': dict(source_id='src-xl-1005uwc-c20613596-ds', document='XINGLIGHT XL-1005UWC technical data sheet (LCSC-hosted mirror)',
                   sha256='c549ed712b822f6e83634539a541e8b5e0bdbc52afd1d487ed2f19af7d0b19a1', locator='package dimensions figure: 1.0 x 0.5 body, height 0.4'),
    'aphhs': dict(source_id='src-aphhs1005qwf-d-ds', document='Kingbright APHHS1005QWF/D DSAK0125 V.10B',
                  sha256='025c18fdb1abd9cb727a24a04f44af8f609b492e7a55c62679ee665bbd09765c',
                  locator='PDF index 0, Page 1 / 4: PACKAGE DIMENSIONS (1.0 x 0.5, height 0.5)'),
    'wurth': dict(source_id='src-61201023021-ds', document='Wurth Elektronik 61201023021 WR-BHD Female IDC Connector with '
                  'Strain Relief, 2.54 mm, rev 001.001 (2020-01-15)',
                  sha256='261f22de9c40c0fbcee220d51adb132114c6bc2d45d9c75bbb358244b5105cde',
                  locator='PDF index 0, page 1/6: top, Open, Close and bottom views; Article Properties L 17.38; '
                          'general tolerance DIN ISO 2768-1m'),
    'trial': dict(source_id='project-trial', document='A2 trial values (hardware/tzdm-ao-1u/cad/stack_drawing.py P, '
                  'hardware/tzdm-ao-3u/cad/gen/stack.py)', sha256=None, locator='not supplier-confirmed'),
}

# Parameters: name -> (value mm, source key, locator detail, status). status 'dimensioned' = a printed
# dimension; 'scaled' = measured off the drawing's line work (not a dimension: a hold); 'family' = generic
# library geometry; 'trial' = project assumption.
PARAMS = {
    'ptv09a': {
        'body_w': (10.0, 'ptv09', 'rear view, 10.0 body width', 'dimensioned'),
        'axis_to_top': (5.5, 'ptv09', 'rear view, 5.5 shaft axis to body top', 'dimensioned'),
        'axis_to_bottom': (5.5, 'ptv09', 'rear view line work, body bottom ~5.5 below the axis (undimensioned)', 'scaled'),
        'housing_depth': (6.8, 'ptv09', 'side view, 6.8 from the L datum (rear seating face) to the housing front', 'dimensioned'),
        'front_feature': (1.2, 'ptv09', 'side view, 1.2 lugs ahead of the housing front (1.1 plate); lateral extent scaled', 'dimensioned'),
        'front_feature_half': (4.25, 'ptv09', 'side view line work, front plate/lug half-height (undimensioned)', 'scaled'),
        'shaft_d': (6.0, 'ptv09', 'F-Type shaft 6.0 +0.0/-0.1', 'dimensioned'),
        'shaft_L': (25.0, 'ptv09', 'side view L +/-0.5 from the L datum; F-Type table L = 25', 'dimensioned'),
        'shaft_L_tol': (0.5, 'ptv09', 'L +/-0.5', 'dimensioned'),
        'flat_len': (12.0, 'ptv09', 'F-Type table F = 12 for L = 25', 'dimensioned'),
        'flat_keep': (4.5, 'ptv09', 'F-Type 4.5 across the flat', 'dimensioned'),
        'rear_projection': (3.8, 'ptv09', 'side view, 3.8 behind the L datum (tab tip; terminal tips scale shorter)', 'dimensioned'),
        'tab_w_total': (11.4, 'ptv09', 'rear view, 11.4 across the tabs', 'dimensioned'),
        'terminal_row': (7.0, 'ptv09', 'side view, 7.0 from the axis to the terminal row', 'dimensioned'),
    },
    'pj301cm': {
        'front_w': (9.0, 'hoauc', 'front view, 9.00 +/-0.15', 'dimensioned'),
        'axis_to_top': (5.7, 'hoauc', 'front views, 10.50 +/-0.20 less 4.80 (tip side)', 'dimensioned'),
        'axis_to_bottom': (4.8, 'hoauc', 'front view with the step, 4.80 from the axis to the body edge on the sleeve side', 'dimensioned'),
        'depth': (9.0, 'hoauc', 'side view, 9.00 +/-0.15', 'dimensioned'),
        'collar': (1.0, 'hoauc', 'bottom view, 10.00 +/-0.15 less 9.00: a step in front of the body; the panel lies on it', 'dimensioned'),
        'step_w': (7.9, 'hoauc', 'front view with the step, 7.90 +/-0.15', 'dimensioned'),
        'step_l': (6.2, 'hoauc', 'front view with the step, 6.20 +/-0.15 along the terminals', 'dimensioned'),
        'bushing': (5.6, 'hoauc', 'side view, 5.60 +/-0.15 from the body to the end of the thread', 'dimensioned'),
        'thread_d': (6.0, 'hoauc', 'side view, thread dia 6.00', 'dimensioned'),
        'tol': (0.15, 'hoauc', 'side and front views, +/-0.15 on width and depth; +/-0.20 on 10.50', 'dimensioned'),
        'terminal_len': (3.3, 'hoauc', 'side view, 12.30 +/-0.20 less 9.00 behind the body', 'dimensioned'),
        'sleeve_tab_w': (0.8, 'hoauc', 'rear view, sleeve terminal 0.80 wide', 'dimensioned'),
        'sleeve_tab_drop': (1.6, 'hoauc', 'side view: middle of the sleeve terminal 8.00 + 2.75 - 4.50 from the axis, half of its 0.30, '
                                          'less 4.80', 'dimensioned'),
    },
    'pz254v-12-10p': {
        'length': (12.7, 'xfcn', 'table row 2x05, B = 12.70 +/-0.35', 'dimensioned'),
        'width': (5.0, 'xfcn', 'top view, 5.0', 'dimensioned'),
        'insulator': (2.5, 'xfcn', 'front view, insulator 2.50', 'dimensioned'),
        'pin_above': (6.0, 'xfcn', 'end view, 6.0 +/-0.20 above the insulator', 'dimensioned'),
        'tail': (3.0, 'xfcn', 'end view, 3.0 +/-0.20 below the insulator', 'dimensioned'),
        'contact': (0.64, 'xfcn', '0.64 x 0.64 contact', 'dimensioned'),
    },
    'idc-socket': {
        'length': (17.38, 'wurth', 'Open view L +/-0.15 (Article Properties L 17.38)', 'dimensioned'),
        'width': (6.0, 'wurth', 'bottom view 6.0 body width (ISO 2768-m +/-0.1)', 'dimensioned'),
        'key_w': (1.0, 'wurth', 'bottom view 7.0 over the key minus the 6.0 body; one long side, set by the cable crimp', 'dimensioned'),
        'key_len': (3.70, 'wurth', 'bottom view key 3.70 +/-0.15, centred on the length', 'dimensioned'),
        'body_h': (6.9, 'wurth', 'Close view 6.9 body height from the mating face (ISO 2768-m +/-0.2)', 'dimensioned'),
        'mated': (18.2, 'wurth', 'mated top above the board rear: insulator 2.5 + body 6.9 + strain relief 8.8 scaled from the '
                  'Close view', 'scaled'),
        'mated_tol': (0.9, 'wurth', 'insulator 0.2 + body 0.2 + 0.5 hold on the scaled strain relief', 'scaled'),
        'bend': (10.0, 'trial', 'A2 trial cable bend volume 10 (12 worst), kept from the earlier harness envelope', 'trial'),
        'bend_tol': (2.0, 'trial', 'A2 trial', 'trial'),
    },
    'led-white': {'l': (1.0, 'xl1005', '1.0', 'dimensioned'), 'w': (0.5, 'xl1005', '0.5', 'dimensioned'),
                  'h': (0.4, 'xl1005', 'height 0.4', 'dimensioned')},
    'led-red': {'l': (1.0, 'apg', '1.0', 'dimensioned'), 'w': (0.5, 'apg', '0.5', 'dimensioned'),
                'h': (0.2, 'apg', 'height 0.2', 'dimensioned')},
    'hardware': {
        'washer': (0.5, 'trial', 'seller table 0.45 to 0.5, https://ja.aliexpress.com/item/32918722399.html, 6x9x0.5, chosen by the owner', 'trial'),
        'washer_d': (9.0, 'trial', 'seller table 8.91 to 8.96, same washer', 'trial'),
        'nut': (1.9, 'hoauc', 'nut figure, 1.90', 'dimensioned'),
        'nut_d': (8.0, 'hoauc', 'nut figure, dia 8.00', 'dimensioned'),
        'standoff_d': (6.35, 'trial', '3U M3 hex 5.5 AF = 6.35 across corners (trial)', 'trial'),
    },
}

# Envelope heights for parts without a drawing-derived model: footprint -> (height, source). Courtyard x height.
ENVELOPE_HEIGHT = {
    'C_0603_1608Metric': (0.95, 'Samsung/Murata 0603 1 uF X5R max thickness class 0.9 +0.05'),
    'R_0603_1608Metric': (0.55, 'Yageo RC0603 0.45 +0.10'),
    'R_0805_2012Metric': (0.60, 'YAGEO RT0805 0.50 +/-0.10 (fact-rt0805brd07101kl-dimensions)'),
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
    'TestPoint_Pad_D1.5mm': (0.05, 'bare pad'),
}

# Model registry: footprint -> model record. 'fidelity' is the WORKFLOW Workflow D class of the whole model.
MODELS = {
    'PTV09A-4020F': dict(model_id='geom-ptv09a-4225f-b103', record_id='rec-ptv09a-4225f-b103',
                         mpn='PTV09A-4225F-B103', params='ptv09a', fidelity='derived', sources=['ptv09']),
    'Jack_3.5mm_HOAUC_PJ301CM': dict(model_id='geom-hycw-pj301cm-146b', record_id='rec-hycw-pj301cm-146b', mpn='HYCW-PJ301CM-146B',
                                       params='pj301cm', fidelity='derived', sources=['hoauc', 'trial']),
    'PinHeader_2x05_P2.54mm_Vertical': dict(model_id='geom-pz254v-12-10p-idc', record_id='rec-pz254v-12-10p',
                                             mpn='PZ254V-12-10P + Wurth 61201023021 IDC socket envelope',
                                             params='pz254v-12-10p', fidelity='derived',
                                             sources=['xfcn', 'kicad-hdr', 'wurth', 'trial']),
    'LED0402-XL-1005UWC': dict(model_id='geom-xl-1005uwc', record_id='rec-xl-1005uwc-c20613596',
                               mpn='XL-1005UWC', params='led-white', fidelity='derived', sources=['xl1005']),
    'LED0402-Kingbright-Red': dict(model_id='geom-apg1005sec-e-t', record_id='rec-apg1005sec-e-t',
                                   mpn='APG1005SEC/E-T', params='led-red', fidelity='derived', sources=['apg']),
}


def pv(group, name):
    return PARAMS[group][name][0]


def feat(name, shape, h0, h1, fid, through=False, group=None, ztol=0.0, note=''):
    return dict(name=name, shape=list(shape), h0=h0, h1=h1, fid=fid, through=through, group=group, ztol=ztol,
                note=note)


def sexpr(text):
    """Balanced s-expression tree of a KiCad file: nested lists of atoms (quoted strings unquoted)."""
    stack = [[]]
    for tok in re.findall(r'"(?:[^"\\]|\\.)*"|[()]|[^\s()"]+', text):
        if tok == '(':
            stack.append([])
        elif tok == ')':
            node = stack.pop()
            stack[-1].append(node)
        else:
            stack[-1].append(tok[1:-1] if tok.startswith('"') else tok)
    return stack[0][0]


def _items(fp):
    return [g for g in sexpr((LIB / f'{fp}.kicad_mod').read_text())[1:] if isinstance(g, list)]


def _child(g, key):
    return next((c for c in g if isinstance(c, list) and c and c[0] == key), None)


def pads_of(fp):
    """{pad number: (x, y, sx, sy)} of a library footprint, in its own frame (unrotated pads only)."""
    out, seen = {}, set()
    for g in _items(fp):
        if g[0] == 'pad':
            at, size = _child(g, 'at'), _child(g, 'size')
            if g[1] in seen:
                out.pop(g[1], None)   # repeated numbers (thermal sub-pads) are ambiguous: not used
                continue
            seen.add(g[1])
            out[g[1]] = (float(at[1]), float(at[2]), float(size[1]), float(size[2]))
    return out


def courtyard_of(fp):
    """Bounding rectangle of the F.CrtYd lines, rectangles and polygons of a library footprint."""
    xs, ys = [], []
    for g in _items(fp):
        if g[0] not in ('fp_line', 'fp_rect', 'fp_poly', 'fp_circle') or (_child(g, 'layer') or [None, None])[1] != 'F.CrtYd':
            continue
        if g[0] == 'fp_circle':
            c, e = _child(g, 'center'), _child(g, 'end')
            r = math.hypot(float(e[1]) - float(c[1]), float(e[2]) - float(c[2]))
            xs += [float(c[1]) - r, float(c[1]) + r]
            ys += [float(c[2]) - r, float(c[2]) + r]
            continue
        pts = [c for c in g if isinstance(c, list) and c[0] in ('start', 'end')]
        pts += [q for c in g if isinstance(c, list) and c[0] == 'pts' for q in c[1:] if q[0] == 'xy']
        for q in pts:
            xs.append(float(q[1]))
            ys.append(float(q[2]))
    if not xs:
        raise SystemExit(f'{fp}: no F.CrtYd graphics')
    return (min(xs), min(ys), max(xs), max(ys))


def jack_body(v=pv):
    """The jack without its terminals, in the part frame."""
    g = 'pj301cm'
    w = v(g, 'front_w') / 2
    d, c, b = v(g, 'depth'), v(g, 'collar'), v(g, 'bushing')
    return [feat('body', ('rect', -w, -v(g, 'axis_to_bottom'), w, v(g, 'axis_to_top')), 0, d, 'derived'),
            feat('collar', ('rect', -v(g, 'step_w') / 2, -v(g, 'step_l') / 2, v(g, 'step_w') / 2, v(g, 'step_l') / 2), d, d + c, 'derived',
                 note='step of 7.9 x 6.2, wider than the panel hole'),
            feat('thread', ('circle', 0, 0, v(g, 'thread_d')), d + c, d + b, 'derived'),
            feat('sleeve-tab', ('rect', -v(g, 'sleeve_tab_w') / 2, -v(g, 'axis_to_bottom') - v(g, 'sleeve_tab_drop'),
                                v(g, 'sleeve_tab_w') / 2, -v(g, 'axis_to_bottom')), 0, v(g, 'sleeve_tab_drop'), 'derived',
                 note='tab leaving the body bottom; its bend to the board is not dimensioned')]


def jack_wrl():
    """KiCad VRML model (0.1 inch units, x right, y up, z out of the board) of the jack without its terminals."""
    k, out = 1 / 2.54, ['#VRML V2.0 utf8', '# Generated by hardware/shared/gen/model_geometry.py from the manufacturer drawing; not vendor CAD']
    for f in jack_body():
        ring = outline(f['shape'])
        n = len(ring)
        points = [(x * k, -y * k, h * k) for h in (f['h0'], f['h1']) for x, y in ring]
        faces = [q for i in range(n) for q in ((i, (i + 1) % n, n + (i + 1) % n), (i, n + (i + 1) % n, n + i))]
        faces += [q for i in range(1, n - 1) for q in ((0, i + 1, i), (n, n + i, n + i + 1))]
        rgb = ' '.join(f'{c / 255:.3f}' for c in colour({'fp': 'Jack'}, f)[:3])
        out.append(f'Shape {{ appearance Appearance {{ material Material {{ diffuseColor {rgb} }} }}\n geometry IndexedFaceSet {{ solid FALSE\n'
                   f'  coord Coordinate {{ point [ {", ".join(" ".join(f"{q:.5f}" for q in p) for p in points)} ] }}\n'
                   f'  coordIndex [ {", ".join(f"{i}, {j}, {m}, -1" for i, j, m in faces)} ] }} }}')
    return '\n'.join(out) + '\n'


def model_features(fp, params=None):
    """Features of a drawing-derived model in its footprint frame, or None if the footprint has no model."""
    P = copy.deepcopy(PARAMS) if params is None else params

    def v(g, n):
        return P[g][n][0]
    if fp == 'PTV09A-4020F':
        g = 'ptv09a'
        w, top, bot = v(g, 'body_w') / 2, v(g, 'axis_to_top'), v(g, 'axis_to_bottom')
        hd, ff, L = v(g, 'housing_depth'), v(g, 'front_feature'), v(g, 'shaft_L')
        pads = pads_of(fp)
        f = [feat('housing', ('rect', -w, -top, w, bot), 0, hd, 'derived'),
             feat('front-plate', ('rect', -w, -v(g, 'front_feature_half'), w, v(g, 'front_feature_half')), hd, hd + ff,
                  'derived', note='lateral extent scaled from line work (hold)'),
             feat('shaft', ('circle', 0, 0, v(g, 'shaft_d')), hd + ff, L - v(g, 'flat_len'), 'derived'),
             feat('shaft-flat', ('dshaft', 0, 0, v(g, 'shaft_d'), v(g, 'flat_keep')), L - v(g, 'flat_len'), L, 'derived',
                  note='flat orientation illustrative (follows the wiper position)')]
        for n, (x, y, sx, sy) in sorted(pads.items()):
            f.append(feat(f'lead-{n}', ('rect', x - sx / 2, y - sy / 2, x + sx / 2, y + sy / 2), -v(g, 'rear_projection'), 0,
                          'envelope', through=True, note='pad copper x 3.8 rear projection (tab tip) envelope'))
        return f
    if fp == 'Jack_3.5mm_HOAUC_PJ301CM':
        g = 'pj301cm'
        d, c = v(g, 'depth'), v(g, 'collar')
        f = jack_body(v)
        for n, (x, y, sx, sy) in sorted(pads_of(fp).items()):
            f.append(feat(f'terminal-{n}', ('rect', x - sx / 2, y - sy / 2, x + sx / 2, y + sy / 2), -v(g, 'terminal_len'), 0,
                          'envelope', through=True, note='pad copper x 3.3 terminal length envelope'))
        hw = 'hardware'
        z0 = d + c  # panel rear plane in the part frame: the panel lies on the step
        return f, (z0, v(hw, 'washer'), v(hw, 'nut'), v(hw, 'nut_d'), v(hw, 'washer_d'))
    if fp == 'PinHeader_2x05_P2.54mm_Vertical':
        # Pad 1 at the origin, pad 2 at +2.54 x, rows down +y; the insulator is centred on the pin field.
        g = 'pz254v-12-10p'
        pads = pads_of(fp)
        xs, ys = [q[0] for q in pads.values()], [q[1] for q in pads.values()]
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        hw, hl, ins = v(g, 'width') / 2, v(g, 'length') / 2, v(g, 'insulator')
        c = v(g, 'contact') / 2
        f = [feat('insulator', ('rect', cx - hw, cy - hl, cx + hw, cy + hl), 0, ins, 'derived', ztol=0.2)]
        for n, (x, y, _, _) in sorted(pads.items(), key=lambda kv: int(kv[0])):
            f.append(feat(f'pin-{n}', ('rect', x - c, y - c, x + c, y + c), ins, ins + v(g, 'pin_above'), 'derived'))
            f.append(feat(f'tail-{n}', ('rect', x - c, y - c, x + c, y + c), -v(g, 'tail'), 0, 'derived', through=True,
                          note='3.0 tail below the insulator; part of it is inside the board'))
        h = 'idc-socket'
        sw, sl = v(h, 'width') / 2, v(h, 'length') / 2
        kw, kl = v(h, 'key_w'), v(h, 'key_len') / 2
        f.append(feat('idc-mated', ('rect', cx - sw, cy - sl, cx + sw, cy + sl), ins, v(h, 'mated'), 'envelope', group='harness',
                      ztol=v(h, 'mated_tol'), note='Wurth 61201023021 socket with strain relief; strain-relief height scaled'))
        for side, x0, x1 in (('pin1', cx - sw - kw, cx - sw), ('pin2', cx + sw, cx + sw + kw)):
            f.append(feat(f'idc-key-{side}', ('rect', x0, cy - kl, x1, cy + kl), ins, ins + v(h, 'body_h'), 'envelope',
                          group='harness', ztol=0.2, note=f'polarising key toward the {side} column: a cable has one, '
                          'on the side its crimp sets; both are drawn'))
        f.append(feat('cable-bend', ('rect', cx - sw, cy - sl, cx + sw, cy + sl), v(h, 'mated'), v(h, 'mated') + v(h, 'bend'),
                      'envelope', group='harness', ztol=v(h, 'mated_tol') + v(h, 'bend_tol'), note='A2 trial bend volume'))
        return f
    if fp in ('LED0402-XL-1005UWC', 'LED0402-Kingbright-Red'):
        g = 'led-red' if 'Red' in fp else 'led-white'
        l, w = v(g, 'l') / 2, v(g, 'w') / 2
        return [feat('body', ('rect', -l, -w, l, w), 0, v(g, 'h'), 'derived')]
    return None


# --- board reading and transforms ---------------------------------------------------------------------------

def kicad_xform(lx, ly, x, y, rot, flipped):
    """Footprint-local point to board coordinates (KiCad: flip mirrors local y, then rotate CCW on screen)."""
    if flipped:
        ly = -ly
    a = math.radians(rot)
    c, s = round(math.cos(a), 12), round(math.sin(a), 12)
    return (x + lx * c + ly * s, y - lx * s + ly * c)


def xform_shape(shape, x, y, rot, flipped):
    kind = shape[0]
    if kind == 'rect':
        pts = [kicad_xform(px, py, x, y, rot, flipped) for px in (shape[1], shape[3]) for py in (shape[2], shape[4])]
        xs, ys = zip(*pts)
        return ['rect', min(xs), min(ys), max(xs), max(ys)]
    cx, cy = kicad_xform(shape[1], shape[2], x, y, rot, flipped)
    out = [kind, cx, cy, *shape[3:]]
    if kind == 'dshaft':
        out.append((rot + (180 if flipped else 0)) % 360)
    return out


def read_board(path):
    import pcbnew  # KiCad python
    b = pcbnew.LoadBoard(str(path))
    parts = []
    for fp in b.GetFootprints():
        name = fp.GetFPID().GetLibItemName().wx_str()
        pos = fp.GetPosition()
        pads = {p.GetNumber(): (p.GetPosition().x / 1e6, p.GetPosition().y / 1e6) for p in fp.Pads()}
        parts.append(dict(ref=fp.GetReference(), fp=name, x=pos.x / 1e6, y=pos.y / 1e6, rot=fp.GetOrientationDegrees(),
                          flipped=fp.IsFlipped(), side='B' if fp.IsFlipped() else 'F', pads=pads))
    bb = b.GetBoardEdgesBoundingBox()
    outline = (bb.GetX() / 1e6, bb.GetY() / 1e6, (bb.GetX() + bb.GetWidth()) / 1e6, (bb.GetY() + bb.GetHeight()) / 1e6)
    return sorted(parts, key=lambda p: natural(p['ref'])), outline


def read_panel_holes(path):
    import pcbnew
    b = pcbnew.LoadBoard(str(path))
    holes = []
    for fp in b.GetFootprints():
        for p in fp.Pads():
            ds = p.GetDrillSize()
            if ds.x <= 0:
                continue
            holes.append(dict(fp=fp.GetReference() or fp.GetFPID().GetLibItemName().wx_str(), x=p.GetPosition().x / 1e6,
                              y=p.GetPosition().y / 1e6, d=min(ds.x, ds.y) / 1e6, slot=ds.x != ds.y))
    return sorted(holes, key=lambda h: (round(h['x'], 4), round(h['y'], 4)))


def natural(ref):
    m = re.match(r'([A-Z]+)(\d+)', ref)
    return (m.group(1), int(m.group(2))) if m else (ref, 0)


# --- assembly -----------------------------------------------------------------------------------------------

def assemble(cfg, board_path, panel_path):
    """Place every footprint's model (or envelope) on the board. cfg: variant constants (see the variant script)."""
    parts, outline = read_board(board_path)
    out = []
    problems = []
    for p in parts:
        lib = pads_of(p['fp']) if (LIB / f"{p['fp']}.kicad_mod").exists() else {}
        for n, (lx, ly, _, _) in lib.items():
            if n not in p['pads']:
                continue
            bx, by = kicad_xform(lx, ly, p['x'], p['y'], p['rot'], p['flipped'])
            ex, ey = p['pads'][n]
            if abs(bx - ex) > 1e-3 or abs(by - ey) > 1e-3:
                problems.append(f"{p['ref']} pad {n}: transform gives ({bx:.4f},{by:.4f}), board has ({ex:.4f},{ey:.4f})")
        hw = None
        if p['fp'] in MODELS:
            fl = model_features(p['fp'])
            if isinstance(fl, tuple):
                fl, hw = fl
            model = MODELS[p['fp']]['model_id']
        elif p['fp'] in cfg.get('extra_models', {}):
            fl, model = cfg['extra_models'][p['fp']](p), 'envelope-' + p['fp']
        elif p['fp'] in ENVELOPE_HEIGHT:
            h, _ = ENVELOPE_HEIGHT[p['fp']]
            fl = [feat('body', ['rect', *courtyard_of(p['fp'])], 0, h, 'envelope', note='courtyard x sourced height')
                  | {'courtyard': True}]
            model = 'envelope-' + p['fp']
        else:
            raise SystemExit(f"{p['ref']}: footprint {p['fp']} has neither a model nor an envelope height")
        feats = []
        for f in fl:
            g = dict(f)
            g['shape'] = xform_shape(f['shape'], p['x'], p['y'], p['rot'], p['flipped'])
            g['group'] = f['group'] or ('front' if p['side'] == 'F' else 'rear')
            if p['fp'].startswith('PinHeader_2x05') and f['name'].startswith('pin-') and 'header_ztol' in cfg:
                g['ztol'] = cfg['header_ztol']
            if p['fp'] == 'PTV09A-4020F' and f['name'] in ('lead-4', 'lead-5') and 'pot_tab_trim' in cfg:
                g['h0'] = max(f['h0'], -(cfg['board_t'] + cfg['pot_tab_trim']))
                g['note'] = f"mounting tab trimmed to {cfg['pot_tab_trim']} past the card rear (assembly step)"
            feats.append(g)
        if hw:  # panel hardware stacked on the jack bushing, in front of the panel: trial envelopes
            z0, washer, nut, nut_d, washer_d = hw
            wide = xform_shape(['circle', 0, 0, washer_d], p['x'], p['y'], p['rot'], p['flipped'])
            ax = xform_shape(['circle', 0, 0, nut_d], p['x'], p['y'], p['rot'], p['flipped'])
            feats.append(dict(feat('washer', wide, None, None, 'envelope', group='hardware', note='6 x 9 x 0.5, seller table'),
                              zrange=('panel-front', 0.0, washer)))
            feats.append(dict(feat('nut', ax, None, None, 'envelope', group='hardware', note='trial 1.8 x dia 8, UNSOURCED'),
                              zrange=('panel-front', washer, washer + nut)))
        out.append(dict(ref=p['ref'], fp=p['fp'], side=p['side'], x=p['x'], y=p['y'], rot=p['rot'], flipped=p['flipped'],
                        model=model, features=feats))
    if problems:
        raise SystemExit('footprint transform disagrees with the board:\n  ' + '\n  '.join(problems))
    return dict(cfg={k: v for k, v in cfg.items() if k != 'extra_models'}, parts=out, outline=outline,
                holes=read_panel_holes(panel_path), board=str(board_path), panel=str(panel_path))


def zrange(f, part, asm):
    """Depth interval (Z from the panel rear, + into the case) of a placed feature."""
    c = asm['cfg']
    seat, t, pt = c['seat_z'], c['board_t'], c['panel_t']
    if 'zrange' in f:
        _, a, b = f['zrange']
        return (-pt - b, -pt - a)
    if part['side'] == 'F':
        return (seat - f['h1'], seat - f['h0'])
    return (seat + t + f['h0'], seat + t + f['h1'])


def radius(shape):
    return shape[3] / 2


def clearance(a, b):
    """Signed planar clearance of two shapes (negative = overlap). D-shafts count as their full circle."""
    ka, kb = a[0], b[0]
    if ka != 'rect' and kb != 'rect':
        return math.hypot(a[1] - b[1], a[2] - b[2]) - radius(a) - radius(b)
    if ka != 'rect':
        a, b = b, a
    if b[0] == 'rect':
        dx = max(a[1] - b[3], b[1] - a[3])
        dy = max(a[2] - b[4], b[2] - a[4])
        if dx > 0 or dy > 0:
            return math.hypot(max(dx, 0), max(dy, 0))
        return max(dx, dy)
    cx, cy, r = b[1], b[2], radius(b)
    dx = max(a[1] - cx, cx - a[3])
    dy = max(a[2] - cy, cy - a[4])
    if dx > 0 or dy > 0:
        return math.hypot(max(dx, 0), max(dy, 0)) - r
    return max(dx, dy) - r


def shape_centre(s):
    return ((s[1] + s[3]) / 2, (s[2] + s[4]) / 2) if s[0] == 'rect' else (s[1], s[2])


def flat(asm):
    for p in asm['parts']:
        for f in p['features']:
            yield p, f


def nearest_hole(asm, x, y):
    return min(asm['holes'], key=lambda h: math.hypot(h['x'] - x, h['y'] - y))


def check(asm):
    """All assembly checks. Returns the report; report['fails'] lists blocking findings, report['holds'] the rest."""
    c = asm['cfg']
    seat, t, pt = c['seat_z'], c['board_t'], c['panel_t']
    fails, holds = [], []
    rep = dict(units='mm; Z from the panel rear face, + into the case', board=Path(asm['board']).name,
               panel=Path(asm['panel']).name)
    feats = list(flat(asm))
    # 1. body collisions: component vs component (different parts, overlapping depth and plan)
    pairs, closest = [], {}
    for i, (pa, fa) in enumerate(feats):
        za = zrange(fa, pa, asm)
        for pb, fb in feats[i + 1:]:
            if pa['ref'] == pb['ref']:
                continue
            zb = zrange(fb, pb, asm)
            if min(za[1], zb[1]) - max(za[0], zb[0]) <= EPS:
                continue
            gap = clearance(fa['shape'], fb['shape'])
            key = tuple(sorted((pa['ref'], pb['ref'])))
            if key not in closest or gap < closest[key]:
                closest[key] = gap
            if gap < -EPS:
                pairs.append(f"{pa['ref']}.{fa['name']} x {pb['ref']}.{fb['name']} overlap {-gap:.3f}")
    rep['collisions_component'] = pairs
    fails += ['collision: ' + p for p in pairs]
    rep['closest_depth_overlapping_pairs'] = [[a, b, round(g, 3)] for (a, b), g in
                                              sorted(closest.items(), key=lambda kv: kv[1])[:8]]
    # 2. vs board: only through features may cross the board slab
    board_hits = []
    for p, f in feats:
        z = zrange(f, p, asm)
        if not f['through'] and min(z[1], seat + t) - max(z[0], seat) > EPS:
            board_hits.append(f"{p['ref']}.{f['name']}")
    rep['collisions_board'] = board_hits
    fails += ['board: ' + h for h in board_hits]
    # 3. vs panel: anything in the panel slab must be a round feature inside a bore
    panel_hits, radial = [], {}
    for p, f in feats:
        z = zrange(f, p, asm)
        if min(z[1], 0.0) - max(z[0], -pt) <= EPS:
            continue
        s = f['shape']
        if s[0] == 'rect':
            panel_hits.append(f"{p['ref']}.{f['name']} (not round) in the panel slab Z {z[0]:.2f}..{z[1]:.2f}")
            continue
        h = nearest_hole(asm, s[1], s[2])
        gap = h['d'] / 2 - radius(s) - math.hypot(h['x'] - s[1], h['y'] - s[2])
        radial[f"{p['ref']}.{f['name']}"] = round(gap, 3)
        if gap <= EPS:
            panel_hits.append(f"{p['ref']}.{f['name']} hits the panel bore edge ({gap:.3f})")
    rep['collisions_panel'] = panel_hits
    rep['bore_radial_nominal'] = radial
    fails += ['panel: ' + h for h in panel_hits]
    # 4. axis alignment of panel parts and LEDs
    axes, worst_radial = {}, {}
    for p in asm['parts']:
        kind = 'pot' if p['fp'].startswith('PTV') else 'jack' if p['fp'].startswith('Jack') else \
            'led' if p['fp'].startswith('LED') else None
        if not kind:
            continue
        ref_feat = next(f for n in ('shaft', 'thread', 'body') for f in p['features'] if f['name'] == n)
        cx, cy = shape_centre(ref_feat['shape'])
        h = nearest_hole(asm, cx, cy)
        off = math.hypot(h['x'] - cx, h['y'] - cy)
        axes[p['ref']] = dict(offset=round(off, 4), bore_d=round(h['d'], 3), bore=[round(h['x'], 3), round(h['y'], 3)])
        if off > c['axis_tol']:
            fails.append(f"axis: {p['ref']} is {off:.3f} from its panel bore centre (limit {c['axis_tol']})")
        if kind != 'led':
            feat_d = ref_feat['shape'][3] + c['feature_tol'][kind]
            worst = (h['d'] - c['bore_undersize']) / 2 - feat_d / 2 - off - c['axis_err'][kind]
            worst_radial[p['ref']] = round(worst, 3)
            if worst <= 0:
                fails.append(f"axis: {p['ref']} worst radial clearance {worst:.3f} <= 0")
    rep['panel_axes'] = axes
    rep['bore_radial_worst'] = worst_radial
    # 5. LEDs: light column = bore cylinder from the LED top to the panel rear must be free of other bodies
    leds = {}
    for p in asm['parts']:
        if not p['fp'].startswith('LED'):
            continue
        body = p['features'][0]
        cx, cy = shape_centre(body['shape'])
        h = nearest_hole(asm, cx, cy)
        z = zrange(body, p, asm)
        col = ['circle', h['x'], h['y'], c['light_guide_d']]   # trial guide in the bore; its own length is the column
        intr, court, gapmin = [], [], None
        for q, g in feats:
            if q['ref'] == p['ref']:
                continue
            zq = zrange(g, q, asm)
            if min(zq[1], z[0]) - max(zq[0], 0.0) <= EPS:
                continue
            gap = clearance(col, g['shape'])
            gapmin = gap if gapmin is None else min(gapmin, gap)
            if gap < -EPS:
                (court if g.get('courtyard') else intr).append(f"{q['ref']}.{g['name']} ({gap:.3f})")
        leds[p['ref']] = dict(offset_to_bore=round(math.hypot(h['x'] - cx, h['y'] - cy), 4), guide_d=c['light_guide_d'],
                              column_length=round(z[0], 3), column_clearance_min=None if gapmin is None else round(gapmin, 3),
                              intrusions=intr, courtyard_envelope_overlaps=court)
        fails += [f"led: {p['ref']} light column entered by {i}" for i in intr]
        holds += [f"led: {p['ref']} guide column overlaps the courtyard envelope of {i}; the body itself is not modelled"
                  for i in court]
    rep['leds'] = leds
    # 6. J4 access and mated plug clearance
    j4 = next((p for p in asm['parts'] if p['fp'].startswith('PinHeader_2x05')), None)
    if j4:
        plug = next(f for f in j4['features'] if f['name'] == 'idc-mated')
        zp = zrange(plug, j4, asm)
        grip = c['j4_grip']
        s = plug['shape']
        bend = next(f for f in j4['features'] if f['name'] == 'cable-bend')
        zone = (zp[0], zrange(bend, j4, asm)[1])   # where the plug is gripped and the cable leaves
        blockers, nearest = [], None
        for q, g in feats:
            if q['ref'] == j4['ref'] or q['side'] != 'B' and not g['through']:
                continue
            zq = zrange(g, q, asm)
            gap = clearance(s, g['shape'])
            if zq[1] > seat + t + EPS:
                nearest = (gap, q['ref']) if nearest is None or gap < nearest[0] else nearest
            if min(zq[1], zone[1]) - max(zq[0], zone[0]) <= EPS:
                continue
            if gap < grip - EPS:
                blockers.append(f"{q['ref']}.{g['name']} within {grip} of the plug outline at plug height (gap {gap:.3f})")
        inside = s[1] >= asm['outline'][0] - EPS and s[3] <= asm['outline'][2] + EPS and \
            s[2] >= asm['outline'][1] - EPS and s[4] <= asm['outline'][3] + EPS
        rep['j4'] = dict(plug_outline=[round(v, 3) for v in s[1:]], plug_z=[round(v, 3) for v in zp],
                         grip_margin=grip, grip_zone_z=[round(v, 3) for v in zone], blockers=blockers, plug_within_board_outline=inside,
                         nearest_rear_body=None if nearest is None else [nearest[1], round(nearest[0], 3)])
        fails += ['j4: ' + b for b in blockers]
    # 7. projections through the panel (nominal and worst)
    tol = c['tol']
    proj = {}
    for p in asm['parts']:
        if p['fp'].startswith('PTV'):
            tip = min(zrange(f, p, asm)[0] for f in p['features'])
            flat_start = zrange(next(f for f in p['features'] if f['name'] == 'shaft-flat'), p, asm)[1]
            free = -tip - pt
            free_w = free - pv('ptv09a', 'shaft_L_tol') - tol['seat'] - tol['panel_t']
            flat_front = -flat_start - pt
            flat_front_w = flat_front - pv('ptv09a', 'shaft_L_tol') - tol['seat'] - tol['panel_t']
            body_front = min(zrange(f, p, asm)[0] for f in p['features'] if f['name'] in ('housing', 'front-plate'))
            proj[p['ref']] = dict(shaft_beyond_panel_front=round(free, 3), shaft_beyond_panel_front_worst=round(free_w, 3),
                                  flat_start_beyond_panel_front=round(flat_front, 3),
                                  flat_start_beyond_panel_front_worst=round(flat_front_w, 3),
                                  knob_engagement_max=round(min(pv('ptv09a', 'flat_len'), free_w - c['knob_gap']), 3),
                                  body_front_to_panel_rear=round(body_front, 3),
                                  body_front_to_panel_rear_worst=round(body_front - tol['seat'] - c['pot_body_tol'], 3))
            if flat_front_w < -EPS:
                fails.append(f"projection: {p['ref']} flat starts behind the panel front at worst ({flat_front_w:.3f})")
            if free_w - c['knob_gap'] < pv('ptv09a', 'flat_len') - EPS:
                fails.append(f"projection: {p['ref']} free shaft {free_w:.3f} leaves less than the flat for the knob")
            if body_front < c['min_front_gap'] - EPS:
                fails.append(f"projection: {p['ref']} body front {body_front:.3f} closer than {c['min_front_gap']} to the panel rear")
            elif body_front - tol['seat'] - c['pot_body_tol'] < c['min_front_gap']:
                holds.append(f"{p['ref']}: body front {body_front:.2f} nominal, {body_front - tol['seat'] - c['pot_body_tol']:.2f} "
                             f"with the assumed +/-{c['pot_body_tol']} housing tolerance, below the {c['min_front_gap']} screen")
        if p['fp'].startswith('Jack'):
            th = next(f for f in p['features'] if f['name'] == 'thread')
            tip, start = zrange(th, p, asm)
            beyond = -tip - pt
            hw = PARAMS['hardware']
            spare = beyond - hw['washer'][0] - hw['nut'][0]
            spare_w = spare - tol['panel_t'] - tol['washer'] - tol['nut'] - tol['bushing'] - tol['seat']
            nut_on_thread = (pt + hw['washer'][0]) - (-start)
            proj[p['ref']] = dict(bushing_beyond_panel_front=round(beyond, 3),
                                  thread_start_z=round(start, 3), thread_spare_past_nut=round(spare, 3),
                                  thread_spare_past_nut_worst=round(spare_w, 3),
                                  nut_rear_past_thread_start=round(nut_on_thread, 3),
                                  nut_rear_past_thread_start_worst=round(nut_on_thread - tol['panel_t'] - tol['collar'] - tol['seat'], 3))
            if spare_w <= 0:
                fails.append(f"projection: {p['ref']} thread spare past the nut {spare_w:.3f} at worst")
            if nut_on_thread - tol['panel_t'] - tol['collar'] - tol['seat'] < 0:
                fails.append(f"projection: {p['ref']} nut would land behind the start of the thread at worst")
            seat_gap = zrange(next(f for f in p['features'] if f['name'] == 'collar'), p, asm)[0]
            proj[p['ref']]['step_front_to_panel_rear'] = round(seat_gap, 3)
            # The step carries the panel at its corners, also when the thread stands at the side of the hole.
            ax = shape_centre(th['shape'])
            d_hole = nearest_hole(asm, *ax)['d']
            lip = math.hypot(pv('pj301cm', 'step_w'), pv('pj301cm', 'step_l')) / 2 - d_hole / 2 - (d_hole - pv('pj301cm', 'thread_d')) / 2 - c['feature_tol']['jack']
            cover = hw['washer_d'][0] / 2 - d_hole / 2 - (d_hole - pv('pj301cm', 'thread_d')) / 2
            proj[p['ref']].update(step_beyond_hole_worst=round(lip, 3), washer_beyond_hole_worst=round(cover, 3))
            if lip < 0.5 - EPS:
                fails.append(f"seat: {p['ref']} step reaches only {lip:.3f} over the edge of its hole")
            if cover < 0.1 - EPS:
                fails.append(f"seat: {p['ref']} washer covers its hole by only {cover:.3f}")
            if abs(seat_gap) > EPS:
                fails.append(f"seat: {p['ref']} step is {seat_gap:.3f} from the panel rear (the panel must lie on it)")
    rep['projection'] = proj
    # 8. depth, nominal and worst (worst adds seat, board and the governing feature's own tolerance)
    def deepest(harness):
        rows = [(zrange(f, p, asm)[1], f.get('ztol', 0.0), f"{p['ref']}.{f['name']}") for p, f in feats
                if harness or f['group'] != 'harness']
        nominal = max(rows, key=lambda v: (v[0], v[1]))
        worst = max(rows, key=lambda v: (v[0] + v[1], v[0]))   # a lower feature with a larger tolerance can govern the worst case
        return nominal, worst
    (bare, bare_w), (inst, inst_w) = deepest(False), deepest(True)
    rear_smt = max(zrange(f, p, asm)[1] for p, f in feats if p['side'] == 'B' and p['fp'] in ENVELOPE_HEIGHT)
    add = tol['seat'] + tol['board_t']
    rep['depth'] = dict(bare=round(bare[0], 3), bare_worst=round(bare_w[0] + add + bare_w[1], 3), bare_governed_by=bare[2],
                        bare_worst_governed_by=bare_w[2],
                        installed=round(inst[0], 3), installed_worst=round(inst_w[0] + add + inst_w[1], 3),
                        installed_governed_by=inst[2], installed_worst_governed_by=inst_w[2], rear_smt_top=round(rear_smt, 3),
                        front_tip=round(min(zrange(f, p, asm)[0] for p, f in feats), 3))
    for k in ('bare', 'installed'):
        lim = c.get(f'max_{k}_depth')
        if lim is not None and rep['depth'][f'{k}_worst'] > lim + EPS:
            fails.append(f"depth: {k} worst {rep['depth'][k + '_worst']} exceeds {lim}")
    rep['fails'] = fails
    rep['holds'] = holds + c.get('holds', [])
    rep['pass'] = not fails
    return rep


# --- negative cases ----------------------------------------------------------------------------------------

def move_part(asm, ref, dx, dy):
    for p in asm['parts']:
        if p['ref'] == ref:
            for f in p['features']:
                s = f['shape']
                s[1] += dx
                s[2] += dy
                if s[0] == 'rect':
                    s[3] += dx
                    s[4] += dy
            return
    raise KeyError(ref)


def first(asm, prefix):
    return next(p for p in asm['parts'] if p['fp'].startswith(prefix))


def mutations(asm):
    """name -> (mutated assembly, failure tag that must appear)."""
    out = {}
    m = copy.deepcopy(asm)
    move_part(m, first(m, 'Jack')['ref'], 0.3, 0.0)
    out['shifted jack 0.3'] = (m, 'axis:')
    m = copy.deepcopy(asm)
    m['cfg']['seat_z'] -= 1.5
    out['panel lowered 1.5 toward the board'] = (m, 'panel:')
    m = copy.deepcopy(asm)
    move_part(m, first(m, 'LED')['ref'], 0.0, 0.3)
    out['shifted LED 0.3'] = (m, 'axis:')
    m = copy.deepcopy(asm)
    led = first(m, 'LED')
    cx, cy = shape_centre(led['features'][0]['shape'])
    m['parts'].append(dict(ref='X1', fp='probe', side='F', features=[
        feat('probe', ['rect', cx + 0.6, cy - 0.3, cx + 1.4, cy + 0.3], 0, 1.0, 'envelope') | {'group': 'front'}]))
    out['part in a light column'] = (m, 'led:')
    m = copy.deepcopy(asm)
    j4 = first(m, 'PinHeader_2x05')
    s = next(f for f in j4['features'] if f['name'] == 'idc-mated')['shape']
    m['parts'].append(dict(ref='X2', fp='probe', side='B', features=[
        feat('probe', ['rect', s[3] + 0.2, s[2], s[3] + 1.2, s[4]], 0, 7.0, 'envelope') | {'group': 'rear'}]))
    out['rear part beside the J4 plug'] = (m, 'j4:')
    m = copy.deepcopy(asm)
    pot = first(m, 'PTV')
    for f in pot['features']:
        if f['name'] in ('shaft', 'shaft-flat'):
            f['h1'] -= 6.0
            f['h0'] = min(f['h0'], f['h1'])
    out['pot shaft 6 mm shorter'] = (m, 'projection:')
    m = copy.deepcopy(asm)
    pot = first(m, 'PTV')
    hx, hy = shape_centre(pot['features'][0]['shape'])
    m['parts'].append(dict(ref='X3', fp='probe', side='F', features=[
        feat('probe', ['rect', hx - 0.5, hy - 0.5, hx + 0.5, hy + 0.5], 0, 1.0, 'envelope') | {'group': 'front'}]))
    out['SMD under a pot body'] = (m, 'collision:')
    m = copy.deepcopy(asm)
    move_part(m, first(m, 'PTV')['ref'], 0.0, 0.5)
    out['shifted pot 0.5'] = (m, 'axis:')
    return out


def self_test(asm):
    results = {}
    for name, (m, tag) in mutations(asm).items():
        rep = check(m)
        hit = [f for f in rep['fails'] if f.startswith(tag)]
        results[name] = dict(rejected=bool(hit), expected=tag, first=hit[0] if hit else None)
    return results


# --- meshes and GLB ----------------------------------------------------------------------------------------

COLOURS = {
    ('derived', 'PTV'): [70, 92, 128, 255], ('derived', 'Jack'): [52, 52, 56, 255],
    ('derived', 'PinHeader_2x05'): [40, 40, 44, 255], ('derived', 'LED0402-XL-1005UWC'): [250, 250, 236, 255],
    ('derived', 'LED0402-Kingbright-Red'): [214, 40, 40, 255], ('derived', 'metal'): [188, 190, 194, 255],
    ('envelope', None): [214, 168, 96, 255], ('envelope', 'harness'): [230, 214, 170, 255],
    ('envelope', 'hardware'): [150, 152, 156, 255],
}


def prism(poly, y0, y1):
    """Convex polygon (x, z) extruded along +Y from y0 to y1 (KiCad GLB frame, mm)."""
    import trimesh
    n = len(poly)
    v = [(x, y0, z) for x, z in poly] + [(x, y1, z) for x, z in poly]
    f = []
    for i in range(n):
        j = (i + 1) % n
        f += [(i, j, n + j), (i, n + j, n + i)]
    for i in range(1, n - 1):
        f += [(0, i + 1, i), (n, n + i, n + i + 1)]
    m = trimesh.Trimesh(vertices=np.array(v), faces=np.array(f), process=False)
    trimesh.repair.fix_normals(m)
    return m


def outline(shape, sections=48):
    k = shape[0]
    if k == 'rect':
        return [(shape[1], shape[2]), (shape[3], shape[2]), (shape[3], shape[4]), (shape[1], shape[4])]
    cx, cy, r = shape[1], shape[2], shape[3] / 2
    pts = [(cx + r * math.cos(2 * math.pi * i / sections), cy + r * math.sin(2 * math.pi * i / sections))
           for i in range(sections)]
    if k == 'dshaft':
        keep = shape[4] - r   # chord at local -y (toward the top of the part), rotated with the footprint
        a = math.radians(shape[5] if len(shape) > 5 else 0)
        nx, ny = -math.sin(a), -math.cos(a)
        lim = keep
        out = []
        for i in range(sections):
            p, q = pts[i], pts[(i + 1) % sections]
            dp = (p[0] - cx) * nx + (p[1] - cy) * ny
            dq = (q[0] - cx) * nx + (q[1] - cy) * ny
            if dp <= lim:
                out.append(p)
            if (dp - lim) * (dq - lim) < 0:
                u = (lim - dp) / (dq - dp)
                out.append((p[0] + u * (q[0] - p[0]), p[1] + u * (q[1] - p[1])))
        pts = out
    return pts


def colour(part, f):
    if f['fid'] == 'envelope':
        return COLOURS[('envelope', f['group'] if f['group'] in ('harness', 'hardware') else None)]
    if f['name'] in ('collar', 'thread', 'shaft', 'shaft-flat') or f['name'].startswith(('pin-', 'tail-')):
        return COLOURS[('derived', 'metal')]
    for key in ('LED0402-XL-1005UWC', 'LED0402-Kingbright-Red', 'PTV', 'Jack', 'PinHeader_2x05'):
        if part['fp'].startswith(key):
            return COLOURS[('derived', key)]
    return COLOURS[('envelope', None)]


def feature_mesh(part, f, asm):
    c = asm['cfg']
    z0, z1 = zrange(f, part, asm)
    top = c['seat_z'] + c['board_t']          # GLB Y (mm) = top - Z
    m = prism(outline(f['shape']), top - z1, top - z0)
    m.visual.vertex_colors = np.tile(colour(part, f), (len(m.vertices), 1))
    m.apply_scale(0.001)
    return m


def node_name(part, f):
    return f"{part['ref']}~{f['name']}~{f['group']}~{f['fid']}"


def package_mesh(part, asm, cache):
    """KiCad library package mesh (package_meshes.py) placed like the footprint, or None. Display only: the fit
    checks keep the courtyard envelope this replaces in the GLB."""
    import package_meshes as PM
    if part['fp'] not in cache:
        cache[part['fp']] = PM.load(part['fp'])
    base = cache[part['fp']]
    if base is None:
        return None
    m = base.copy()
    v = np.array(m.vertices, dtype=float)
    lx, h, ly = v[:, 0], v[:, 1], v[:, 2]
    if part['flipped']:
        ly = -ly
    a = math.radians(part['rot'])
    c, s = round(math.cos(a), 12), round(math.sin(a), 12)
    x = part['x'] + lx * c + ly * s
    z = part['y'] - lx * s + ly * c
    y = asm['cfg']['board_t'] + h if part['side'] == 'F' else -h
    # B side negates both local y and height: two mirrors, so the face winding stays outward.
    m.vertices = np.column_stack([x, y, z]) / 1000.0
    return m


def kicad_glb(pcb, out, silk=False):
    import trimesh
    args = ['kicad-cli', 'pcb', 'export', 'glb', '-f', '--no-components', '--include-pads', '--include-soldermask']
    if silk:
        args.append('--include-silkscreen')
    subprocess.run(args + ['-o', str(out), str(pcb)], check=True, capture_output=True)
    return trimesh.load(str(out), force='scene')


def write_glb(asm, out_glb, panel_meshes=None, nuts=None):
    """panel_meshes: metal and print of the finished panel in this frame (hardware/shared/panel), otherwise KiCad's export of
    the panel file. nuts: {reference: RGB} of the dress nuts."""
    import trimesh
    c = asm['cfg']
    scene = trimesh.Scene()
    with tempfile.TemporaryDirectory() as d:
        board = kicad_glb(asm['board'], Path(d) / 'b.glb')
        bb = board.bounds * 1000
        ob = asm['outline']
        if abs(bb[0][0] - ob[0]) > 0.2 or abs(bb[0][2] - ob[1]) > 0.2:
            raise SystemExit(f'board GLB is not in absolute KiCad coordinates: {bb[0]} vs {ob}')
        for g in board.dump():
            scene.add_geometry(g, geom_name='board')
        off = (c['board_t'] + c['seat_z']) / 1000.0
        for g in panel_meshes(c['board_t'] + c['seat_z']) if panel_meshes else kicad_glb(asm['panel'], Path(d) / 'p.glb', silk=c.get('panel_silk', False)).dump():
            if not panel_meshes:
                g.apply_translation([0, off, 0])
            scene.add_geometry(g, geom_name='panel')
    names = []
    cache = {}
    for p, f in flat(asm):
        mesh = package_mesh(p, asm, cache) if f.get('courtyard') else None
        name = node_name(p, f | {'fid': 'family'} if mesh is not None else f)
        if mesh is None:
            mesh = feature_mesh(p, f, asm)
            if f['name'] == 'nut' and p['ref'] in (nuts or {}):
                mesh.visual.vertex_colors = np.tile((*nuts[p['ref']], 255), (len(mesh.vertices), 1))
        scene.add_geometry(mesh, geom_name=name, node_name=name)
        names.append(name)
    if len(set(names)) != len(names):
        raise SystemExit('duplicate model node names')
    data = scene.export(file_type='glb')
    if len(data) >= c['glb_limit']:
        raise SystemExit(f'{out_glb}: {len(data)} bytes, over the {c["glb_limit"]} limit')
    Path(out_glb).parent.mkdir(parents=True, exist_ok=True)
    Path(out_glb).write_bytes(data)
    return names


# --- receipts ----------------------------------------------------------------------------------------------

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def model_digest(fp):
    """Hash of a model's features in its footprint frame (canonical JSON, 6 decimals)."""
    fl = model_features(fp)
    if isinstance(fl, tuple):
        fl = fl[0]
    canon = json.dumps([{k: (round(v, 6) if isinstance(v, float) else v) for k, v in f.items() if k != 'note'} |
                        {'shape': [round(x, 6) if isinstance(x, float) else x for x in f['shape']]} for f in fl],
                       sort_keys=True)
    return hashlib.sha256(canon.encode()).hexdigest()


def receipt(fp):
    m = MODELS[fp]
    fl = model_features(fp)
    fl = fl[0] if isinstance(fl, tuple) else fl
    g = m['params']
    params = {k: dict(value=v[0], source=v[1], locator=v[2], status=v[3]) for k, v in PARAMS[g].items()}
    if fp.startswith('PinHeader_2x05'):
        params |= {'idc-socket.' + k: dict(value=v[0], source=v[1], locator=v[2], status=v[3]) for k, v in PARAMS['idc-socket'].items()}
    if fp.startswith('Jack'):
        params |= {'hardware.' + k: dict(value=v[0], source=v[1], locator=v[2], status=v[3])
                   for k, v in PARAMS['hardware'].items() if k != 'standoff_d'}
    inputs = {SOURCES[s]['source_id']: SOURCES[s]['sha256'] for s in m['sources'] if SOURCES[s]['sha256']}
    inputs[f'hardware/shared/lib/tzdm-ao.pretty/{fp}.kicad_mod'] = sha(LIB / f'{fp}.kicad_mod')
    scaled = [k for k, v in params.items() if v['status'] in ('scaled', 'trial', 'family')]
    return {
        'receipt_version': 1,
        'identity': dict(asset_id=m['model_id'], record_id=m['record_id'], manufacturer=None, mpn=m['mpn'],
                         package=fp, variant_notes='Parametric assembly geometry for fit checks; not vendor CAD'),
        'acquisition': dict(provider='project-generated (hardware/shared/gen/model_geometry.py)', library_release_tag=None,
                            source_url=None, acquired_on=None, original_filenames=[],
                            sha256={}),
        'representation': dict(files=[], formats=['in-memory features, written into the variant assembly GLBs'],
                               units='mm (footprint frame: KiCad x right, y down, origin = footprint origin; '
                                     'h above the mounting face)',
                               original_paths=[]),
        'fidelity': dict(
            **{'class': 'derived'},
            reason=('Parametric primitives built from the dimensions listed under derivation.parameters. '
                    'Features marked envelope in the model are labelled bounding volumes, not part geometry. '
                    'Parameters with status scaled, family or trial are not printed dimensions and are holds: '
                    + (', '.join(scaled) if scaled else 'none') + '.'),
            evidence=[f"{SOURCES[s]['document']}: {SOURCES[s]['locator']}" for s in m['sources']]),
        'derivation': dict(derived=True, input_sha256=inputs, tool='hardware/shared/gen/model_geometry.py model_features()',
                           tool_version='sha256 of the tool is recorded per assembly in the variant manifests',
                           parameters=params,
                           output_sha256={'features (canonical JSON)': model_digest(fp)},
                           features=[dict(name=f['name'], fidelity=f['fid'], shape=f['shape'][0],
                                          h=[f['h0'], f['h1']], note=f['note']) for f in fl]),
        'cad_use': dict(symbol=None, footprint=f'tzdm-ao:{fp}', model_path=None,
                        transform=dict(offset=['0', '0', '0'], rotation=['0', '0', '0'], scale=['1', '1', '1']),
                        seating_plane='h = 0 is the footprint mounting face (board surface on the part side); '
                                      'placement = KiCad footprint transform (B side mirrors local y, then rotation), '
                                      'verified against every board pad position at build time'),
        'checks': dict(performed=['pad positions transformed from the library footprint equal the board pads (both variants)',
                                  'assembly checks in hardware/tzdm-ao-{1u,3u}/test/assembly3d.json'],
                       remaining_physical_checks=['sample measurement of every scaled/trial parameter',
                                                  'fit on the bench (no fit proof here)']),
        'publication': dict(preview_selected=False, download_published=False,
                            permitted_scope='project-authored geometry; no vendor file copied. Shown only inside the '
                                            'variant assembly GLBs on the 3D viewer pages, labelled by fidelity'),
        'licence': 'Project-authored parametric geometry (same terms as the repository). Dimensions read from the cited '
                   'manufacturer drawings, which are not redistributed.',
    }


def write_receipts(directory, check_only=False):
    problems = []
    for fp, m in sorted(MODELS.items()):
        path = Path(directory) / f"{m['model_id']}.receipt.json"
        text = json.dumps(receipt(fp), indent=2) + '\n'
        if check_only:
            if not path.exists() or path.read_text() != text:
                problems.append(f'{path.name} is stale; run the variant assembly3d.py --receipts')
        else:
            path.write_text(text)
    return problems


def summary(asm, rep):
    """Per-part fidelity table for the report JSON."""
    rows = {}
    for p in asm['parts']:
        fids = sorted({f['fid'] for f in p['features']})
        key = p['model']
        r = rows.setdefault(key, dict(refs=[], fidelity='+'.join(fids)))
        r['refs'].append(p['ref'])
    return rows
