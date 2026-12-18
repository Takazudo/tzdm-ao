#!/usr/bin/env python3
"""Generate the standalone WQP518MA terminal-fit coupon (KiCad 10.0.9 python only).

Run from the repository root with KiCad's interpreter:

    /usr/bin/python3 hardware/coupons/wqp518ma-fit/gen_coupon.py          # write
    /usr/bin/python3 hardware/coupons/wqp518ma-fit/gen_coupon.py --check  # rebuild in a temp dir, compare bytes
    /usr/bin/python3 hardware/coupons/wqp518ma-fit/gen_coupon.py --drc    # kicad-cli DRC, writes drc-result.json

The coupon is a bench artefact. It is not a production board, not in any
publication allowlist and never ordered by this repository.
"""
from __future__ import annotations

import argparse
import filecmp
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LIB = ROOT / 'hardware/shared/lib/tzdm-ao.pretty'
FP_NAME = 'Jack_3.5mm_QingPu_WQP518MA'
STEM = 'wqp518ma-fit'
NS = uuid.UUID('3c1f0c7e-51a8-4d55-a9d4-5a1f0e7b0a51')
OUTPUTS = (f'{STEM}.kicad_pcb', f'{STEM}.kicad_pro', f'{STEM}.kicad_dru', 'params.json', 'params.md')

# Barrel-axis frame of the shared footprint: pins on the x = 0 line, +y towards the tip pin.
# Distances from the Qingpu drawing PCB LAYOUT (TOP VIEW), PDF index 0: 4.92 / 3.38 / 6.48.
PIN_Y = {'S': -6.48, 'TN': -3.38, 'T': 4.92}
# PCB LAYOUT callouts (short x long, mm); long side drawn perpendicular to the pin row.
CALLOUT = {'S': (0.6, 1.3), 'TN': (0.6, 1.5), 'T': (0.5, 1.5)}
DRAWING_TOL = 0.15     # drawing title block general tolerance; applied to callouts only as a hypothesis
# JLCPCB capabilities page (read 2026-12-18): plated hole and plated slot +0.13/-0.08,
# hole position +/-0.075, 2-layer plated slot width >= 0.5 and length >= 2 x width.
FIN_PLUS, FIN_MINUS, POS_TOL = 0.13, 0.08, 0.075
RING = 0.35            # nominal annular ring of every alternative pad
BOARD_T = 0.8          # both production boards are 0.8 mm

# Site id -> {pin: ('round', D) | ('slot-tan', w, L) | ('slot-rad', w, L)}; None = library footprint as is.
SITES = [
    ('C0', 'current library footprint', None),
    ('R0', 'tight round: discriminates blade vs opening', {'S': ('round', 1.10), 'TN': ('round', 1.30), 'T': ('round', 1.30)}),
    ('R1', 'round >= nominal callout diagonal', {'S': ('round', 1.45), 'TN': ('round', 1.65), 'T': ('round', 1.60)}),
    ('R2', 'round R1 + 0.10', {'S': ('round', 1.55), 'TN': ('round', 1.75), 'T': ('round', 1.70)}),
    ('R3', 'round >= callout+0.15 diagonal', {'S': ('round', 1.65), 'TN': ('round', 1.85), 'T': ('round', 1.80)}),
    ('ST1', 'slot, tangential (as drawn), nominal fit', {'S': ('slot-tan', 0.90, 1.80), 'TN': ('slot-tan', 0.95, 1.90), 'T': ('slot-tan', 0.80, 1.80)}),
    ('ST2', 'slot, tangential (as drawn), +0.15 fit', {'S': ('slot-tan', 1.05, 2.10), 'TN': ('slot-tan', 1.05, 2.10), 'T': ('slot-tan', 0.95, 2.10)}),
    ('SR1', 'slot, radial (ST1 rotated 90)', {'S': ('slot-rad', 0.90, 1.80), 'TN': ('slot-rad', 0.95, 1.90), 'T': ('slot-rad', 0.80, 1.80)}),
    ('SR2', 'slot, radial (ST2 rotated 90)', {'S': ('slot-rad', 1.05, 2.10), 'TN': ('slot-rad', 1.05, 2.10), 'T': ('slot-rad', 0.95, 2.10)}),
]
COLS, PITCH_X, PITCH_Y, MARGIN_X, MARGIN_TOP = 3, 17.0, 26.0, 8.5, 15.0
BOARD_W = COLS * PITCH_X
BOARD_H = MARGIN_TOP + 3 * PITCH_Y - 1.0

DRU = """(version 1)
# wqp518ma-fit coupon rules: 2-layer 0.8 mm 1 oz, values with margin above the JLCPCB
# capabilities page read 2026-12-18 (2-layer plated slot >= 0.5, PTH ring 0.25 recommended,
# pad hole-to-hole 0.45, PTH to track 0.28, copper to routed edge >= 0.2).
(rule "clearance" (constraint clearance (min 0.2mm)))
(rule "edge" (constraint edge_clearance (min 0.5mm)))
(rule "ring" (constraint annular_width (min 0.25mm)))
(rule "hole to hole" (constraint hole_to_hole (min 0.5mm)))
(rule "hole size" (constraint hole_size (min 0.5mm)))
(rule "hole clearance" (constraint hole_clearance (min 0.28mm)))
(rule "silk text" (constraint text_height (min 1.0mm)) (constraint text_thickness (min 0.15mm)))
"""

PRO = {"meta": {"filename": f"{STEM}.kicad_pro", "version": 3}, "sheets": [], "text_variables": {},
       "erc": {"erc_exclusions": []}}


# ---------------------------------------------------------------- geometry (pure python)

def blade_margin(hole, a, b):
    """Per-side radial clearance of a centred a x b blade (b tangential) in a hole; negative = interference."""
    kind = hole[0]
    if kind == 'round':
        return hole[1] / 2 - math.hypot(a, b) / 2
    w, length = hole[1], hole[2]
    h = (length - w) / 2
    # Blade half extents along / across the slot axis.
    along, across = (b / 2, a / 2) if kind == 'slot-tan' else (a / 2, b / 2)
    if across > w / 2:
        return w / 2 - across if along <= h else w / 2 - math.hypot(max(0.0, along - h), across)
    return w / 2 - math.hypot(max(0.0, along - h), across)


def scaled(hole, d):
    return (hole[0], hole[1] + d) if hole[0] == 'round' else (hole[0], hole[1] + d, hole[2] + d)


def pad_extent(hole, shape_size):
    """(x half, y half) of the copper pad in the footprint frame."""
    return shape_size[0] / 2, shape_size[1] / 2


def pad_for(pin, hole):
    """Pad shape, copper size (x, y), drill size (x, y) and drill kind in the footprint frame."""
    if hole[0] == 'round':
        d = hole[1]
        size = (round(d + 2 * RING, 3),) * 2
        return ('rect' if pin == 'S' else 'circle'), size, (d, d), 'round'
    w, length = hole[1], hole[2]
    dx, dy = (length, w) if hole[0] == 'slot-tan' else (w, length)
    size = (round(dx + 2 * RING, 3), round(dy + 2 * RING, 3))
    return ('rect' if pin == 'S' else 'oval'), size, (dx, dy), 'oblong'


def library_pads():
    text = (LIB / f'{FP_NAME}.kicad_mod').read_text()
    pads = {}
    for m in re.finditer(r'\(pad "(\w+)" thru_hole (\w+) \(at ([-\d.]+) ([-\d.]+)\) \(size ([\d.]+) ([\d.]+)\) \(drill ([\d.]+)\)', text):
        name, shape, x, y, sx, sy, d = m.groups()
        pads[name] = {'shape': shape, 'at': (float(x), float(y)), 'size': (float(sx), float(sy)), 'drill': (float(d), float(d)), 'kind': 'round'}
    if set(pads) != set(PIN_Y):
        sys.exit(f'library pads {sorted(pads)} differ from {sorted(PIN_Y)}')
    return pads


def site_pads(spec):
    lib = library_pads()
    if spec is None:
        return lib
    out = {}
    for pin, hole in spec.items():
        shape, size, drill, kind = pad_for(pin, hole)
        out[pin] = {'shape': shape, 'at': (0.0, PIN_Y[pin]), 'size': size, 'drill': drill, 'kind': kind}
    return out


def hole_of(pad, pin):
    dx, dy = pad['drill']
    if pad['kind'] == 'round':
        return ('round', dx)
    return ('slot-tan', dy, dx) if dx > dy else ('slot-rad', dx, dy)


def table():
    rows, problems = [], []
    for sid, desc, spec in SITES:
        pads = site_pads(spec)
        order = sorted(pads, key=lambda p: pads[p]['at'][1])
        for pin in ('S', 'TN', 'T'):
            pad = pads[pin]
            hole = hole_of(pad, pin)
            a, b = CALLOUT[pin]
            ring_nom = min((pad['size'][i] - pad['drill'][i]) / 2 for i in (0, 1))
            ring_worst = round(ring_nom - FIN_PLUS / 2 - POS_TOL, 3)
            row = {
                'site': sid, 'pin': pin, 'hole': hole[0],
                'drill': '%.2f' % hole[1] if hole[0] == 'round' else '%.2f x %.2f' % (hole[1], hole[2]),
                'pad': '%s %.2f x %.2f' % (pad['shape'], *pad['size']),
                'fin_min': '%.2f' % (hole[1] - FIN_MINUS) if hole[0] == 'round' else '%.2f x %.2f' % (hole[1] - FIN_MINUS, hole[2] - FIN_MINUS),
                'diag_nom': round(math.hypot(a, b), 3),
                'diag_tol': round(math.hypot(a + DRAWING_TOL, b + DRAWING_TOL), 3),
                'c_nom_nom': round(blade_margin(hole, a, b), 3),
                'c_min_nom': round(blade_margin(scaled(hole, -FIN_MINUS), a, b), 3),
                'c_min_tol': round(blade_margin(scaled(hole, -FIN_MINUS), a + DRAWING_TOL, b + DRAWING_TOL), 3),
                'ring_nom': round(ring_nom, 3), 'ring_worst': ring_worst,
            }
            rows.append(row)
            if ring_worst < 0.15:
                problems.append(f'{sid} {pin}: worst-case ring {ring_worst} < 0.15')
            if hole[0] != 'round' and (hole[1] < 0.5 or hole[2] < 2 * hole[1] - 1e-9):
                problems.append(f'{sid} {pin}: slot {hole[1:]} below fab minimum')
        for p, q in zip(order, order[1:]):
            gap_cu = (pads[q]['at'][1] - pads[q]['size'][1] / 2) - (pads[p]['at'][1] + pads[p]['size'][1] / 2)
            gap_hole = (pads[q]['at'][1] - pads[q]['drill'][1] / 2) - (pads[p]['at'][1] + pads[p]['drill'][1] / 2)
            rows.append({'site': sid, 'pair': f'{p}-{q}', 'copper_gap': round(gap_cu, 3), 'hole_gap': round(gap_hole, 3)})
            if gap_cu < 0.3 - 1e-9 or gap_hole < 0.5:
                problems.append(f'{sid} {p}-{q}: copper gap {gap_cu:.3f} or hole gap {gap_hole:.3f} too small')
    return rows, problems


# ---------------------------------------------------------------- board (pcbnew)

def build(out: Path):
    import pcbnew

    count = [0]

    def stamp(item):
        count[0] += 1
        item.SetUuid(pcbnew.KIID(str(uuid.uuid5(NS, f'item-{count[0]}'))))
        return item

    def mm(v):
        return pcbnew.FromMM(float(v))

    def pt(x, y):
        return pcbnew.VECTOR2I(mm(x), mm(y))

    board = pcbnew.BOARD()
    board.SetCopperLayerCount(2)
    ds = board.GetDesignSettings()
    ds.SetBoardThickness(mm(BOARD_T))

    def line(layer, a, b, width):
        s = stamp(pcbnew.PCB_SHAPE(board))
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetLayer(layer)
        s.SetWidth(mm(width))
        s.SetStart(pt(*a))
        s.SetEnd(pt(*b))
        board.Add(s)

    def text(layer, s, x, y, h=1.0, mirror=False, bold=False):
        t = stamp(pcbnew.PCB_TEXT(board))
        t.SetText(s)
        t.SetLayer(layer)
        t.SetTextSize(pcbnew.VECTOR2I(mm(h), mm(h)))
        t.SetTextThickness(mm(0.2 if bold else 0.15))
        t.SetPosition(pt(x, y))
        if mirror:
            t.SetMirrored(True)
        board.Add(t)

    corners = [(0, 0), (BOARD_W, 0), (BOARD_W, BOARD_H), (0, BOARD_H)]
    for a, b in zip(corners, corners[1:] + corners[:1]):
        line(pcbnew.Edge_Cuts, a, b, 0.1)

    cx = BOARD_W / 2
    text(pcbnew.F_SilkS, 'WQP518MA FIT COUPON - NOT PRODUCTION', cx, 3.0, 1.2, bold=True)
    text(pcbnew.F_SilkS, '0.8mm 2L  holes = finished  axis frame: T +y', cx, 5.2, 1.0)
    text(pcbnew.B_SilkS, 'WQP518MA FIT COUPON (SOLDER SIDE)', cx, 3.0, 1.2, mirror=True, bold=True)

    nets = {}

    def net(name):
        if name not in nets:
            n = pcbnew.NETINFO_ITEM(board, name)
            board.Add(n)
            nets[name] = n
        return nets[name]

    lib = str(LIB)
    for i, (sid, desc, spec) in enumerate(SITES):
        col, row = i % COLS, i // COLS
        x = MARGIN_X + col * PITCH_X
        y = MARGIN_TOP + 8.0 + row * PITCH_Y
        fp = pcbnew.FootprintLoad(lib, FP_NAME)
        stamp(fp)
        fp.SetReference(sid)
        fp.Reference().SetVisible(False)
        fp.Value().SetVisible(False)
        for item in fp.GraphicalItems():
            stamp(item)
        stamp(fp.Reference())
        stamp(fp.Value())
        for pad in sorted(fp.Pads(), key=lambda p: p.GetNumber()):
            stamp(pad)
            pin = pad.GetNumber()
            if spec is not None:
                shape, size, drill, kind = pad_for(pin, spec[pin])
                pad.SetShape(pcbnew.PAD_SHAPE_RECTANGLE if shape == 'rect' else
                             pcbnew.PAD_SHAPE_OVAL if shape == 'oval' else pcbnew.PAD_SHAPE_CIRCLE)
                pad.SetSize(pcbnew.VECTOR2I(mm(size[0]), mm(size[1])))
                pad.SetDrillShape(pcbnew.PAD_DRILL_SHAPE_OBLONG if kind == 'oblong' else pcbnew.PAD_DRILL_SHAPE_CIRCLE)
                pad.SetDrillSize(pcbnew.VECTOR2I(mm(drill[0]), mm(drill[1])))
            pad.SetNet(net(f'{sid}-{pin}'))
        fp.SetPosition(pt(x, y))
        board.Add(fp)
        # Front: site id above the courtyard, three parameter lines below it.
        text(pcbnew.F_SilkS, sid, x, y - 9.2, 1.5, bold=True)
        pads = site_pads(spec)
        for k, pin in enumerate(('T', 'TN', 'S')):
            h = hole_of(pads[pin], pin)
            dim = '%.2f' % h[1] if h[0] == 'round' else '%.2fx%.2f%s' % (h[1], h[2], 't' if h[0] == 'slot-tan' else 'r')
            text(pcbnew.F_SilkS, f'{pin} {dim}', x, y + 7.6 + k * 1.5, 1.0)
        # Back: mirrored id and terminal names beside each hole.
        text(pcbnew.B_SilkS, sid, x, y - 9.2, 1.5, mirror=True, bold=True)
        for pin in ('S', 'TN', 'T'):
            p = pads[pin]
            off = p['size'][0] / 2 + 1.6
            text(pcbnew.B_SilkS, pin, x - off, y + PIN_Y[pin], 1.0, mirror=True)

    tmp = out / f'{STEM}.kicad_pcb'
    pcbnew.SaveBoard(str(tmp), board)
    normalize(tmp)
    (out / f'{STEM}.kicad_pro').write_text(json.dumps(PRO, indent=2) + '\n')
    (out / f'{STEM}.kicad_dru').write_text(DRU)


def top_level(t):
    items, depth, start, i, n = [], 0, None, 0, len(t)
    while i < n:
        ch = t[i]
        if ch == '"':
            i += 1
            while t[i] != '"':
                i += 2 if t[i] == '\\' else 1
        elif ch == '(':
            depth += 1
            if depth == 2:
                start = i
        elif ch == ')':
            if depth == 2:
                items.append(t[start:i + 1])
            depth -= 1
        i += 1
    return items


ORDERED = ('net', 'footprint', 'gr_', 'dimension', 'zone', 'segment', 'via', 'group')


def normalize(path: Path):
    """Sort drawable items by content and renumber UUIDs in file order for byte reproducibility."""
    t = path.read_text()
    items = top_level(t)
    head = [x for x in items if not x[1:].startswith(ORDERED)]
    body = [x for x in items if x[1:].startswith(ORDERED)]
    strip = re.compile(r'\(uuid "[0-9a-f-]{36}"\)')
    body.sort(key=lambda x: (ORDERED.index(next(k for k in ORDERED if x[1:].startswith(k))), strip.sub('', x)))
    t = '(kicad_pcb\n\t' + '\n\t'.join(head + body) + '\n)\n'
    count = [0]

    def sub(_m):
        count[0] += 1
        return f'(uuid "{uuid.uuid5(NS, "u" + str(count[0]))}")'
    path.write_text(strip.sub(sub, t))


def write_params(out: Path):
    rows, problems = table()
    if problems:
        sys.exit('coupon geometry check failed:\n  ' + '\n  '.join(problems))
    lib_sha = hashlib.sha256((LIB / f'{FP_NAME}.kicad_mod').read_bytes()).hexdigest()
    doc = {
        'generator': 'hardware/coupons/wqp518ma-fit/gen_coupon.py',
        'library_footprint_sha256': lib_sha,
        'board_thickness_mm': BOARD_T,
        'assumptions': {
            'finished_hole_tolerance_mm': [-FIN_MINUS, FIN_PLUS],
            'hole_position_tolerance_mm': POS_TOL,
            'fab_source': 'jlcpcb.com/capabilities/pcb-capabilities read 2026-12-18 (Drilling: hole size, slot, position tolerance; PTH annular ring)',
            'callout_blade_hypothesis': 'callouts treated as blade cross-section (short x long, long tangential); unproven, see README',
            'drawing_general_tolerance_mm': DRAWING_TOL,
        },
        'sites': [{'site': s, 'purpose': d, 'spec': spec} for s, d, spec in SITES],
        'rows': rows,
    }
    (out / 'params.json').write_text(json.dumps(doc, indent=1) + '\n')
    lines = ['<!-- generated by gen_coupon.py; do not edit -->', '',
             '| Site | Pin | Hole | Drill (mm) | Finished min | Pad | c nom/nom | c finmin/nom | c finmin/+0.15 | Ring nom | Ring worst |',
             '| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |']
    for r in rows:
        if 'pin' in r:
            lines.append(f"| {r['site']} | {r['pin']} | {r['hole']} | {r['drill']} | {r['fin_min']} | {r['pad']} | "
                         f"{r['c_nom_nom']:+.3f} | {r['c_min_nom']:+.3f} | {r['c_min_tol']:+.3f} | {r['ring_nom']:.3f} | {r['ring_worst']:.3f} |")
    lines += ['', '| Site | Pads | Copper gap | Hole gap |', '| --- | --- | ---: | ---: |']
    for r in rows:
        if 'pair' in r:
            lines.append(f"| {r['site']} | {r['pair']} | {r['copper_gap']:.3f} | {r['hole_gap']:.3f} |")
    (out / 'params.md').write_text('\n'.join(lines) + '\n')


def drc():
    """kicad-cli DRC on a temp copy (kicad-cli rewrites project files beside the board).

    Writes drc-result.json (no dates or absolute paths) and proves the .kicad_dru is
    active: a copy whose ring rule is raised to 0.40 mm must report annular_width errors.
    """
    result = {'kicad_cli': subprocess.run(['kicad-cli', 'version'], capture_output=True, text=True).stdout.strip(),
              'command': 'kicad-cli pcb drc --severity-all --exit-code-violations --format json'}
    for label, edit in (('coupon', None), ('rules-active probe (ring min 0.40)', ('(min 0.25mm)', '(min 0.40mm)'))):
        with tempfile.TemporaryDirectory(prefix='wqp518ma-drc-') as d:
            d = Path(d)
            for n in OUTPUTS[:3]:
                shutil.copy(HERE / n, d / n)
            if edit:
                dru = d / f'{STEM}.kicad_dru'
                dru.write_text(dru.read_text().replace(*edit))
            p = subprocess.run(['kicad-cli', 'pcb', 'drc', '--severity-all', '--exit-code-violations', '--format', 'json',
                                '-o', str(d / 'drc.json'), str(d / f'{STEM}.kicad_pcb')], capture_output=True, text=True)
            rep = json.loads((d / 'drc.json').read_text())
        types = {}
        for v in rep['violations']:
            types[v['type']] = types.get(v['type'], 0) + 1
        result[label] = {'exit': p.returncode, 'violations': len(rep['violations']),
                         'unconnected': len(rep['unconnected_items']), 'by_type': dict(sorted(types.items()))}
    clean = result['coupon']['exit'] == 0 and result['coupon']['violations'] == 0 and result['coupon']['unconnected'] == 0
    probe = result['rules-active probe (ring min 0.40)']['by_type'].get('annular_width', 0) > 0
    result['verdict'] = 'PASS' if clean and probe else 'FAIL'
    (HERE / 'drc-result.json').write_text(json.dumps(result, indent=1) + '\n')
    print(json.dumps(result, indent=1))
    return 0 if result['verdict'] == 'PASS' else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--drc', action='store_true', help='run kicad-cli DRC on a temp copy and write drc-result.json')
    ap.add_argument('--check', action='store_true', help='rebuild in a temp dir and compare with the committed files')
    args = ap.parse_args()
    if args.drc:
        sys.exit(drc())
    if args.check:
        with tempfile.TemporaryDirectory(prefix='wqp518ma-fit-') as d:
            d = Path(d)
            write_params(d)
            build(d)
            bad = [n for n in OUTPUTS if not (HERE / n).exists() or not filecmp.cmp(d / n, HERE / n, shallow=False)]
        if bad:
            sys.exit(f'drift: {bad}')
        print('PASS coupon outputs reproduce byte for byte:', ', '.join(OUTPUTS))
        return
    write_params(HERE)
    build(HERE)
    for n in OUTPUTS:
        print(hashlib.sha256((HERE / n).read_bytes()).hexdigest(), n)


if __name__ == '__main__':
    main()
