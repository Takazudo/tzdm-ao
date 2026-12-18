#!/usr/bin/python3
"""Assembly drawings for the tzdm-ao boards, derived from the routed board and the schematic netlist.

    /usr/bin/python3 hardware/shared/gen/assembly_drawing.py tzdm-ao-1u [--out DIR] [--keep DIR]
    /usr/bin/python3 hardware/shared/gen/assembly_drawing.py tzdm-ao-3u [--out DIR] [--keep DIR]

For each side the script writes a drawing-only KiCad board (never the production board) and plots it with
kicad-cli to `<prefix>-assembly-{top,bottom}.{svg,pdf}`:

- Dwgs.User: the board outline, holes, and each part on that side: its fab body outline (courtyard when the
  footprint has no fab graphics) and pad outlines. Polarity is drawn as a filled pad: the cathode pad (schematic
  pin named K) of a two-pin diode or LED, the tip pad of a jack, otherwise pad 1 of a part with three or more pads.
- User.1: one reference label per CPL part on that side, never anything else. A label sits inside the part body
  when it fits clear of every pad, other bodies and other labels; otherwise it is an external callout.
- User.2: callout leaders (label edge to a dot on the part, normally its centre).
- User.3: title, scale bar, key and the reference/value/rotation table.

The bottom view is mirrored left to right (seen from the bottom side); text is never mirrored. Positions,
rotations and values come from the board and the netlist only. The KiCad PCB written here contains no UUIDs and
no dates, and PDF dates are zeroed, so two runs on the same inputs give the same bytes.
`verification/assembly_drawings.py` checks coverage, label geometry and reproducibility.
"""
from pathlib import Path
import argparse
import csv
import hashlib
import math
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

import pcbnew

ROOT = Path(__file__).resolve().parents[3]
VARIANTS = {
    'tzdm-ao-1u': dict(
        cad='hardware/tzdm-ao-1u/cad', pcb='tzdm-ao-1u.kicad_pcb', sch='tzdm-ao-1u.kicad_sch',
        cpl='fab/tzdm-ao-1u-cpl.csv', out='fab/assembly',
        paper='A4', page=(297.0, 210.0), scale=3.0, axis='h', board_at=(None, 44.0),
        table=(12.0, 136.0, 285.0, 200.0)),
    'tzdm-ao-3u': dict(
        cad='hardware/tzdm-ao-3u/cad', pcb='tzdm-ao-3u.kicad_pcb', sch='tzdm-ao-3u.kicad_sch',
        cpl='fab/tzdm-ao-3u-cpl-jlcpcb.csv', out='fab/assembly', rotate=True,
        paper='A3', page=(420.0, 297.0), scale=3.6, axis='h', board_at=(None, 52.0),
        table=(12.0, 160.0, 408.0, 287.0)),
}
SIDES = {'top': ('F', 'Top'), 'bottom': ('B', 'Bottom')}
LABEL_H = 1.5          # reference label height, mm on paper
LABEL_T = 0.2
TEXT_H = 1.3           # table and notes
TEXT_T = 0.16
LINE_W = 0.12
EDGE_W = 0.3
LEADER_W = 0.1
DOT_R = 0.35
GAP = 0.9              # minimum gap between callout labels along the band
BAND = 7.0             # board edge to callout band
MARGIN = 8.0           # paper edge to anything drawn
BESIDE = 0.5           # gap between a body and a label placed beside it
BESIDE_CLEAR = 1.0     # ...and at least twice as far from every other body
AVOID_ROUNDS = 12       # layout rounds that try moving on-board labels before demoting them
LOCAL_REACH = (3.0, 4.5, 6.0, 8.0, 10.0)  # local callout distances tried, paper mm
DOT_CLEAR = 0.6        # a leader keeps this far from every other leader dot


def mm(v):
    return pcbnew.ToMM(v)


def refkey(ref):
    m = re.match(r'([A-Z]+)(\d+)', ref)
    return (m.group(1), int(m.group(2))) if m else (ref, 0)


def fmt(v):
    s = f'{v:.4f}'.rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def quote(text):
    return '"' + text.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n') + '"'


# ---------------------------------------------------------------- board geometry (board mm)

def arc_points(start, mid, end, steps=16):
    (x1, y1), (x2, y2), (x3, y3) = start, mid, end
    d = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(d) < 1e-12:
        return [start, end]
    ux = ((x1 ** 2 + y1 ** 2) * (y2 - y3) + (x2 ** 2 + y2 ** 2) * (y3 - y1) + (x3 ** 2 + y3 ** 2) * (y1 - y2)) / d
    uy = ((x1 ** 2 + y1 ** 2) * (x3 - x2) + (x2 ** 2 + y2 ** 2) * (x1 - x3) + (x3 ** 2 + y3 ** 2) * (x2 - x1)) / d
    r = math.hypot(x1 - ux, y1 - uy)
    a1, a2, a3 = (math.atan2(y - uy, x - ux) for x, y in (start, mid, end))

    def ccw(a, b):
        return (b - a) % (2 * math.pi)
    sweep = ccw(a1, a3)
    if ccw(a1, a2) > sweep:          # the mid point says the arc runs the other way
        sweep -= 2 * math.pi
    return [(ux + r * math.cos(a1 + sweep * i / steps), uy + r * math.sin(a1 + sweep * i / steps)) for i in range(steps + 1)]


def shape_paths(shape):
    """Board-mm geometry of a PCB_SHAPE: ('line', pts) open polyline, ('poly', pts) closed, ('circle', c, r)."""
    t = shape.GetShape()
    pt = lambda v: (mm(v.x), mm(v.y))
    if t == pcbnew.SHAPE_T_SEGMENT:
        return [('line', [pt(shape.GetStart()), pt(shape.GetEnd())])]
    if t == pcbnew.SHAPE_T_RECTANGLE:
        return [('poly', [pt(c) for c in shape.GetRectCorners()])]
    if t == pcbnew.SHAPE_T_CIRCLE:
        return [('circle', pt(shape.GetCenter()), mm(shape.GetRadius()))]
    if t == pcbnew.SHAPE_T_ARC:
        return [('line', arc_points(pt(shape.GetStart()), pt(shape.GetArcMid()), pt(shape.GetEnd())))]
    if t == pcbnew.SHAPE_T_POLY:
        out = []
        polys = shape.GetPolyShape()
        for i in range(polys.OutlineCount()):
            line = polys.Outline(i)
            out.append(('poly', [pt(line.CPoint(j)) for j in range(line.PointCount())]))
        return out
    raise SystemExit(f'unsupported shape type {t}')


def pad_outline(pad, layer):
    polys = pad.GetEffectivePolygon(layer, pcbnew.ERROR_INSIDE)
    out = []
    for i in range(polys.OutlineCount()):
        line = polys.Outline(i)
        out.append([(mm(line.CPoint(j).x), mm(line.CPoint(j).y)) for j in range(line.PointCount())])
    return out


def pin_names(sch):
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / 'net.xml'
        subprocess.run(['kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadxml', '-o', str(out), str(sch)],
                       check=True, capture_output=True)
        root = ET.parse(out).getroot()
    names = {}
    for net in root.find('nets'):
        for node in net.findall('node'):
            function = node.get('pinfunction') or ''
            # KiCad writes "<pin name>_<pin number>" when the pin has a name.
            name = function[:-(len(node.get('pin')) + 1)] if function.endswith('_' + node.get('pin')) else function
            names[(node.get('ref'), node.get('pin'))] = name
    return names


def read_cpl(path):
    rows = {}
    for row in csv.DictReader(path.open()):
        rows[row['Designator']] = row
    return rows


def collect(variant, cpl_path=None):
    cfg = VARIANTS[variant]
    cad = ROOT / cfg['cad']
    cpl_path = Path(cpl_path) if cpl_path else cad / cfg['cpl']
    board = pcbnew.LoadBoard(str(cad / cfg['pcb']))
    names = pin_names(cad / cfg['sch'])
    cpl = read_cpl(cpl_path)
    edges = []
    for item in board.GetDrawings():
        if isinstance(item, pcbnew.PCB_SHAPE) and item.GetLayer() == pcbnew.Edge_Cuts:
            edges += shape_paths(item)
    bb = board.GetBoardEdgesBoundingBox()
    box = (mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom()))
    parts, holes = [], []
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        side = 'F' if fp.GetLayer() == pcbnew.F_Cu else 'B'
        fab, crt = (pcbnew.F_Fab, pcbnew.F_CrtYd) if side == 'F' else (pcbnew.B_Fab, pcbnew.B_CrtYd)
        copper = pcbnew.F_Cu if side == 'F' else pcbnew.B_Cu
        body = [p for g in fp.GraphicalItems() if isinstance(g, pcbnew.PCB_SHAPE) and g.GetLayer() == fab for p in shape_paths(g)]
        if not body:
            body = [p for g in fp.GraphicalItems() if isinstance(g, pcbnew.PCB_SHAPE) and g.GetLayer() == crt for p in shape_paths(g)]
        pads = []
        numbered = [p for p in fp.Pads() if p.GetNumber()]
        names_here = {p.GetNumber(): names.get((ref, p.GetNumber()), '') for p in numbered}
        cathodes = [n for n, v in names_here.items() if v == 'K']
        if len(numbered) == 2 and len(cathodes) == 1:
            marked, mark = {cathodes[0]}, 'cathode'
        elif any(v.startswith('Tip') for v in names_here.values()):
            marked, mark = {n for n, v in names_here.items() if v == 'Tip'}, 'tip'
        elif len(numbered) >= 3 and '1' in names_here:
            marked, mark = {'1'}, 'pin 1'
        else:
            marked, mark = set(), ''
        for pad in fp.Pads():
            if not pad.IsOnLayer(copper) and pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH:
                continue
            layer = copper if pad.IsOnLayer(copper) else pcbnew.F_Cu
            drill = mm(pad.GetDrillSize().x) / 2 if pad.GetDrillSize().x else 0
            if pad.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH) and drill:
                holes.append(((mm(pad.GetPosition().x), mm(pad.GetPosition().y)), drill))
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                continue
            pads.append(dict(number=pad.GetNumber(), filled=pad.GetNumber() in marked and bool(pad.GetNumber()),
                             outline=pad_outline(pad, layer)))
        pos = fp.GetPosition()
        attrs = fp.GetAttributes()
        parts.append(dict(ref=ref, side=side, value=fp.GetValue(), body=body, pads=pads, mark=mark,
                          centre=(mm(pos.x), mm(pos.y)),
                          rotation=fp.GetOrientationDegrees(),
                          placed=ref in cpl, cpl_side=cpl.get(ref, {}).get('Layer'),
                          cpl_rotation=cpl.get(ref, {}).get('Rotation'),
                          tht=bool(attrs & pcbnew.FP_THROUGH_HOLE)))
    for ref, row in cpl.items():
        part = next((p for p in parts if p['ref'] == ref), None)
        if part is None or {'Top': 'F', 'Bottom': 'B'}[row['Layer']] != part['side']:
            raise SystemExit(f'{variant}: CPL {ref} on {row["Layer"]} has no footprint on that side of the board')
    return dict(cfg=cfg, cad=cad, box=box, edges=edges, parts=parts, holes=holes,
                board_sha=hashlib.sha256((cad / cfg['pcb']).read_bytes()).hexdigest(),
                cpl_sha=hashlib.sha256(cpl_path.read_bytes()).hexdigest())


# ---------------------------------------------------------------- text metrics (KiCad stroke font)

_MEASURE = pcbnew.BOARD()
_SIZES = {}


def text_size(text, height, thickness):
    """Width and height in mm of a horizontal KiCad stroke-font text, as KiCad itself measures it."""
    key = (text, height, thickness)
    if key not in _SIZES:
        t = pcbnew.PCB_TEXT(_MEASURE)
        t.SetText(text)
        t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(height), pcbnew.FromMM(height)))
        t.SetTextThickness(pcbnew.FromMM(thickness))
        t.SetLayer(pcbnew.Dwgs_User)
        b = t.GetBoundingBox()
        _SIZES[key] = (mm(b.GetWidth()), mm(b.GetHeight()))
    return _SIZES[key]


# ---------------------------------------------------------------- drawing model (paper mm)

class Sheet:
    def __init__(self, paper, page):
        self.paper, self.page, self.items = paper, page, []

    def line(self, pts, layer='Dwgs.User', width=LINE_W):
        for a, b in zip(pts, pts[1:]):
            if math.dist(a, b) > 1e-6:
                self.items.append(f'\t(gr_line (start {fmt(a[0])} {fmt(a[1])}) (end {fmt(b[0])} {fmt(b[1])})'
                                  f' (stroke (width {fmt(width)}) (type solid)) (layer "{layer}"))')

    def poly(self, pts, filled=False, layer='Dwgs.User', width=LINE_W):
        if len(pts) < 2:
            return
        if not filled:
            self.line(list(pts) + [pts[0]], layer, width)
            return
        xy = ' '.join(f'(xy {fmt(x)} {fmt(y)})' for x, y in pts)
        self.items.append(f'\t(gr_poly (pts {xy}) (stroke (width {fmt(width)}) (type solid)) (fill yes) (layer "{layer}"))')

    def circle(self, c, r, filled=False, layer='Dwgs.User', width=LINE_W):
        self.items.append(f'\t(gr_circle (center {fmt(c[0])} {fmt(c[1])}) (end {fmt(c[0] + r)} {fmt(c[1])})'
                          f' (stroke (width {fmt(width)}) (type solid)) (fill {"yes" if filled else "no"}) (layer "{layer}"))')

    def text(self, s, at, layer='User.3', h=TEXT_H, t=TEXT_T, angle=0, justify='left'):
        just = '' if justify == 'center' else f' (justify {justify})'
        self.items.append(f'\t(gr_text {quote(s)} (at {fmt(at[0])} {fmt(at[1])} {fmt(angle)}) (layer "{layer}")'
                          f' (effects (font (size {fmt(h)} {fmt(h)}) (thickness {fmt(t)})){just}))')

    def pcb(self):
        page = f'(paper "{self.paper}")'
        layers = ''.join(f'\t\t({n} "{name}" user)\n' for n, name in
                         ((17, 'Dwgs.User'), (19, 'Cmts.User'), (25, 'Edge.Cuts'), (39, 'User.1'), (41, 'User.2'), (43, 'User.3')))
        return ('(kicad_pcb\n\t(version 20260206)\n\t(generator "assembly_drawing")\n\t(generator_version "10.0")\n'
                f'\t(general\n\t\t(thickness 1.6)\n\t)\n\t{page}\n\t(layers\n\t\t(0 "F.Cu" signal)\n\t\t(2 "B.Cu" signal)\n'
                f'{layers}\t)\n\t(setup\n\t\t(pad_to_mask_clearance 0)\n\t)\n\t(net 0 "")\n'
                + '\n'.join(self.items) + '\n)\n')


def box_of(points):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def overlap(a, b, pad=0.0):
    return a[0] < b[2] + pad and b[0] < a[2] + pad and a[1] < b[3] + pad and b[1] < a[3] + pad


def inside(a, b):
    return a[0] >= b[0] and a[1] >= b[1] and a[2] <= b[2] and a[3] <= b[3]


def spread(items, low, high):
    """1D label packing: keep order, keep each label near its anchor, no overlap, stay in [low, high].

    items: (desired centre, width). Returns centres. Adjacent clusters are merged until none overlap."""
    clusters = []   # [start index, end index, centre]
    for i, (want, width) in enumerate(items):
        clusters.append([i, i, want])
        while len(clusters) > 1:
            a, b = clusters[-2], clusters[-1]
            if centre_span(items, a)[1] + GAP <= centre_span(items, b)[0]:
                break
            total = sum(items[k][1] + GAP for k in range(a[0], b[1] + 1)) - GAP
            wants = [items[k][0] for k in range(a[0], b[1] + 1)]
            mid = (min(wants) + max(wants)) / 2
            mid = sum(wants) / len(wants) if total < (max(wants) - min(wants)) else mid
            clusters[-2:] = [[a[0], b[1], mid]]
    total = sum(w + GAP for _, w in items) - GAP
    if total > high - low:
        raise SystemExit(f'callout band too short: {total:.1f} mm of labels for {high - low:.1f} mm')
    centres = []
    for c in clusters:
        lo, hi = centre_span(items, c)
        shift = max(0.0, low - lo) - max(0.0, hi - high)
        x = lo + shift
        for k in range(c[0], c[1] + 1):
            centres.append(x + items[k][1] / 2)
            x += items[k][1] + GAP
    # Clamping one cluster can push it into its neighbour: sweep forward then backward.
    for i in range(1, len(centres)):
        need = centres[i - 1] + (items[i - 1][1] + items[i][1]) / 2 + GAP
        centres[i] = max(centres[i], need)
    for i in range(len(centres) - 1, -1, -1):
        limit = high - items[i][1] / 2 if i == len(centres) - 1 else centres[i + 1] - (items[i][1] + items[i + 1][1]) / 2 - GAP
        centres[i] = min(centres[i], limit)
    return centres


def centre_span(items, c):
    total = sum(items[k][1] + GAP for k in range(c[0], c[1] + 1)) - GAP
    return c[2] - total / 2, c[2] + total / 2


def transform(cfg, box, side):
    """Board mm to paper mm for one side, and the board rectangle on paper. The bottom view is mirrored in board X;
    rotated cards turn 90 deg counter-clockwise (board top to the left)."""
    k = cfg['scale']
    x0, y0, x1, y1 = box
    rotate = cfg.get('rotate', False)
    bw, bh = ((y1 - y0) * k, (x1 - x0) * k) if rotate else ((x1 - x0) * k, (y1 - y0) * k)
    pw, ph = cfg['page']
    ox = cfg['board_at'][0] if cfg['board_at'][0] is not None else (pw - bw) / 2
    oy = cfg['board_at'][1] if cfg['board_at'][1] is not None else (ph - bh) / 2
    mirror = side == 'bottom'

    def P(p):
        x, y = p
        if rotate:
            return (ox + k * (y - y0), oy + k * ((x - x0) if mirror else (x1 - x)))
        return (ox + k * ((x1 - x) if mirror else (x - x0)), oy + k * (y - y0))
    return P, (ox, oy, ox + bw, oy + bh)


def layout(data, side):
    """Place every drawing element for one side; return the sheet plus a geometry record for the checks."""
    cfg = data['cfg']
    letter, cpl_layer = SIDES[side]
    P, board_rect = transform(cfg, data['box'], side)
    k, rotate, mirror = cfg['scale'], cfg.get('rotate', False), side == 'bottom'
    sheet = Sheet(cfg['paper'], cfg['page'])

    # Outline and holes.
    for e in data['edges']:
        if e[0] == 'circle':
            sheet.circle(P(e[1]), e[2] * k, width=EDGE_W)
        else:
            sheet.line([P(q) for q in e[1]] + ([P(e[1][0])] if e[0] == 'poly' else []), width=EDGE_W)
    hole_boxes = []
    for c, r in sorted(set(data['holes'])):
        sheet.circle(P(c), r * k)
        q = P(c)
        hole_boxes.append(('', (q[0] - r * k, q[1] - r * k, q[0] + r * k, q[1] + r * k)))

    parts = sorted((p for p in data['parts'] if p['side'] == letter), key=lambda p: refkey(p['ref']))
    geo = dict(side=side, mirror=mirror, rotate=rotate, scale=k, board=board_rect, page=cfg['page'], parts={}, labels={}, leaders={})
    pad_boxes, body_boxes, body_segments = [], {}, {}
    for p in parts:
        pts, segs = [], []
        for b in p['body']:
            if b[0] == 'circle':
                c, r = P(b[1]), b[2] * k
                sheet.circle(c, r)
                pts += [(c[0] - r, c[1] - r), (c[0] + r, c[1] + r)]
                ring = [(c[0] + r * math.cos(i * math.pi / 16), c[1] + r * math.sin(i * math.pi / 16)) for i in range(33)]
                segs += list(zip(ring, ring[1:]))
            else:
                q = [P(v) for v in b[1]]
                (sheet.poly if b[0] == 'poly' else sheet.line)(q)
                pts += q
                ring = q + [q[0]] if b[0] == 'poly' else q
                segs += list(zip(ring, ring[1:]))
        for pad in p['pads']:
            for outline in pad['outline']:
                q = [P(v) for v in outline]
                sheet.poly(q, filled=pad['filled'])
                pad_boxes.append((p['ref'], box_of(q)))
                pts += q
        body_segments[p['ref']] = segs
        body_boxes[p['ref']] = box_of(pts) if pts else (P(p['centre'])[0], P(p['centre'])[1]) * 2
        geo['parts'][p['ref']] = dict(box=body_boxes[p['ref']], centre=P(p['centre']), placed=p['placed'], mark=p['mark'],
                                      filled=sum(pad['filled'] for pad in p['pads']))

    # Reference labels: inside the body when it fits, else an external callout. A label that a leader would
    # cross is moved out to a callout as well, and the layout is redone until nothing changes.
    placed = [p for p in parts if p['placed']]
    forced, flipped, avoid = set(), set(), []
    rounds = 0
    while True:
        rounds += 1
        labels, leaders = {}, {}
        dots = {p['ref']: P(p['centre']) for p in placed}
        external = inline_labels(placed, body_boxes, body_segments, pad_boxes, hole_boxes, board_rect, forced, labels, leaders, dots,
                                 avoid)
        centre = ((board_rect[0] + board_rect[2]) / 2, (board_rect[1] + board_rect[3]) / 2)
        horizontal = cfg['axis'] == 'h'
        sides = ('above', 'below') if horizontal else ('left', 'right')
        groups = {where: [] for where in sides}
        for p in external:
            c = P(p['centre'])
            near = 0 if (c[1] < centre[1] if horizontal else c[0] < centre[0]) else 1
            groups[sides[1 - near if p['ref'] in flipped else near]].append(p)
        for where, group in groups.items():
            callouts(group, where, horizontal, board_rect, cfg['page'], P, labels, leaders, body_boxes)
        crossing = sorted((r, ref) for ref, g in labels.items() if g['inline']
                          for r, (a, b) in leaders.items() if r != ref and segment_hits_box(a, b, g['box'], 0.2))
        crossing += sorted((r, ref) for ref, g in labels.items() if g.get('local')
                           for r, (a, b) in leaders.items() if not labels[r]['inline']
                           and segments_cross(a, b, *leaders[ref]))
        crossing += sorted((r, ref) for r, (a, b) in leaders.items() for ref, (_, q) in leaders.items()
                           if r != ref and point_segment_distance(q, a, b) < DOT_CLEAR)
        if not crossing:
            break
        # First send the crossing leader to the other band; demote the crossed label only if that already failed.
        before = (len(flipped), len(forced), len(avoid))
        for r, ref in crossing:
            # Prefer moving the on-board label out of the leader's way (within or beside its body) while that helps.
            if rounds <= AVOID_ROUNDS and labels[ref]['inline'] and leaders[r] not in avoid and not labels[r]['inline']:
                avoid.append(leaders[r])
            elif r not in flipped:
                flipped.add(r)
            elif labels[ref]['inline']:
                forced.add(ref)
            elif labels[r]['inline']:
                forced.add(r)
            elif ref not in flipped:
                flipped.add(ref)
        if (len(flipped), len(forced), len(avoid)) == before:
            raise SystemExit(f'{side}: cannot place callouts without crossings: {crossing}')
    for ref, g in sorted(labels.items(), key=lambda kv: refkey(kv[0])):
        box = g['box']
        sheet.text(ref, ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), layer='User.1', h=LABEL_H, t=LABEL_T,
                   angle=g['angle'], justify='center')
        if ref in leaders:
            attach, anchor = leaders[ref]
            sheet.line([attach, anchor], layer='User.2', width=LEADER_W)
            sheet.circle(anchor, DOT_R, filled=True, layer='User.2', width=LEADER_W)
    geo['labels'], geo['leaders'] = labels, leaders

    notes(sheet, data, side, geo, placed)
    return sheet, geo


def segment_hits_box(a, b, box, pad=0.0):
    """True when segment a-b touches the box grown by pad (Liang-Barsky clip)."""
    x0, y0, x1, y1 = box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad
    dx, dy = b[0] - a[0], b[1] - a[1]
    lo, hi = 0.0, 1.0
    for p, q in ((-dx, a[0] - x0), (dx, x1 - a[0]), (-dy, a[1] - y0), (dy, y1 - a[1])):
        if abs(p) < 1e-12:
            if q < 0:
                return False
            continue
        t = q / p
        if p < 0:
            lo = max(lo, t)
        else:
            hi = min(hi, t)
        if lo > hi:
            return False
    return True


def point_segment_distance(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def segments_cross(a, b, c, d):
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    o1, o2, o3, o4 = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    return o1 * o2 < 0 and o3 * o4 < 0


def box_gap(a, b):
    """Clear distance between two boxes (0 when they touch or overlap)."""
    dx = max(b[0] - a[2], a[0] - b[2], 0.0)
    dy = max(b[1] - a[3], a[1] - b[3], 0.0)
    return math.hypot(dx, dy)


def inline_labels(placed, body_boxes, body_segments, pad_boxes, hole_boxes, board_rect, forced, labels, leaders, dots,
                  avoid=()):
    """Label each part inside its body, else right beside it; return the parts that need a callout.

    A label inside a body must clear every pad, line, other body and label. A label beside a body sits on the
    board, clear of everything drawn, and much nearer its own body than any other, so it cannot be misread."""
    external = []
    segments = [(r, seg) for r, segs in body_segments.items() for seg in segs]
    order = sorted(placed, key=lambda p: (-(lambda b: (b[2] - b[0]) * (b[3] - b[1]))(body_boxes[p['ref']]), refkey(p['ref'])))
    for p in order:
        ref = p['ref']
        if ref in forced:
            continue
        w, h = text_size(ref, LABEL_H, LABEL_T)
        bx = body_boxes[ref]
        cx, cy = (bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2
        spots = [(angle, size, fx, fy) for angle, size in ((0, (w, h)), (90, (h, w)))
                 for fx, fy in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, -1), (-1, 1), (1, 1))]
        for angle, (tw, th), fx, fy in spots:
            x = cx + fx * max(0.0, (bx[2] - bx[0] - tw) / 2 - 0.4)
            y = cy + fy * max(0.0, (bx[3] - bx[1] - th) / 2 - 0.4)
            rect = (x - tw / 2, y - th / 2, x + tw / 2, y + th / 2)
            if not inside(rect, (bx[0] + 0.3, bx[1] + 0.3, bx[2] - 0.3, bx[3] - 0.3)):
                continue
            if any(segment_hits_box(a, b, rect, 0.2) for a, b in avoid):
                continue
            if any(overlap(rect, b, 0.25) for _, b in pad_boxes):
                continue
            if any(overlap(rect, b, 0.2) for r, b in body_boxes.items() if r != ref):
                continue
            if any(segment_hits_box(a, b, rect, 0.2) for a, b in body_segments[ref]):
                continue
            if any(overlap(rect, g['box'], 0.4) for g in labels.values()):
                continue
            labels[ref] = dict(box=rect, inline=True, angle=angle)
            break
    for p in order:
        ref = p['ref']
        if ref in labels or ref in forced:
            continue
        w, h = text_size(ref, LABEL_H, LABEL_T)
        bx = body_boxes[ref]
        cx, cy = (bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2
        g = BESIDE
        for rect in ((bx[0] - g - w, cy - h / 2, bx[0] - g, cy + h / 2), (bx[2] + g, cy - h / 2, bx[2] + g + w, cy + h / 2),
                     (cx - w / 2, bx[1] - g - h, cx + w / 2, bx[1] - g), (cx - w / 2, bx[3] + g, cx + w / 2, bx[3] + g + h)):
            if not inside(rect, (board_rect[0] + 0.5, board_rect[1] + 0.5, board_rect[2] - 0.5, board_rect[3] - 0.5)):
                continue
            if any(box_gap(rect, b) < BESIDE_CLEAR for r, b in body_boxes.items() if r != ref):
                continue
            if any(segment_hits_box(a, b, rect, 0.2) for a, b in avoid):
                continue
            if any(overlap(rect, b, 0.25) for _, b in pad_boxes + hole_boxes):
                continue
            if any(segment_hits_box(a, b, rect, 0.2) for _, (a, b) in segments):
                continue
            if any(overlap(rect, l['box'], 0.4) for l in labels.values()):
                continue
            labels[ref] = dict(box=rect, inline=True, angle=0, beside=True)
            break
    for p in order:
        if p['ref'] not in labels and p['ref'] not in forced:
            local_callout(p, body_boxes, body_segments, pad_boxes, hole_boxes, board_rect, labels, leaders, dots, avoid)
    for p in order:
        if p['ref'] not in labels:
            external.append(p)
    return external


def facing_side(rect, anchor):
    cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
    dx, dy = anchor[0] - cx, anchor[1] - cy
    if abs(dx) * (rect[3] - rect[1]) >= abs(dy) * (rect[2] - rect[0]):
        return (rect[2] + 0.3, cy) if dx > 0 else (rect[0] - 0.3, cy)
    return (cx, rect[3] + 0.3) if dy > 0 else (cx, rect[1] - 0.3)


def local_callout(p, body_boxes, body_segments, pad_boxes, hole_boxes, board_rect, labels, leaders, dots, avoid=()):
    """A label in free board space near the part with a short leader that crosses no other part, label or leader."""
    ref = p['ref']
    w, h = text_size(ref, LABEL_H, LABEL_T)
    anchor = dots[ref]
    inner = (board_rect[0] + 0.5, board_rect[1] + 0.5, board_rect[2] - 0.5, board_rect[3] - 0.5)
    segments = [seg for segs in body_segments.values() for seg in segs]
    for d in LOCAL_REACH:
        for angle in (180, 0, 150, 210, 30, 330, 120, 240, 60, 300, 90, 270):
            cx = anchor[0] + d * math.cos(math.radians(angle))
            cy = anchor[1] - d * math.sin(math.radians(angle))
            rect = (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
            if not inside(rect, inner):
                continue
            if any(overlap(rect, b, 0.3) for b in body_boxes.values()):
                continue
            if any(overlap(rect, b, 0.25) for _, b in pad_boxes + hole_boxes):
                continue
            if any(segment_hits_box(a, b, rect, 0.2) for a, b in segments):
                continue
            if any(overlap(rect, l['box'], 0.4) for l in labels.values()):
                continue
            attach = facing_side(rect, anchor)
            if any(segment_hits_box(attach, anchor, b, -0.1) for r, b in body_boxes.items() if r != ref):
                continue
            if any(segment_hits_box(attach, anchor, l['box'], 0.2) for l in labels.values()):
                continue
            if any(point_segment_distance(q, attach, anchor) < DOT_CLEAR for r, q in dots.items() if r != ref):
                continue
            if any(segments_cross(attach, anchor, a, b) for a, b in list(leaders.values()) + list(avoid)):
                continue
            if any(segment_hits_box(a, b, rect, 0.2) or point_segment_distance(anchor, a, b) < DOT_CLEAR for a, b in avoid):
                continue
            labels[ref] = dict(box=rect, inline=True, angle=0, local=True)
            leaders[ref] = (attach, anchor)
            return True
    return False


def callouts(group, where, horizontal, board_rect, page, P, labels, leaders, body_boxes):
    """Labels in one band beside the board, in anchor order; adjacent swaps that remove leader crossings are kept."""
    if not group:
        return
    axis = 0 if horizontal else 1
    group = sorted(group, key=lambda p: (P(p['centre'])[axis], refkey(p['ref'])))

    def place(order):
        sizes = [text_size(p['ref'], LABEL_H, LABEL_T) for p in order]
        low, high = (MARGIN, page[0] - MARGIN) if horizontal else (MARGIN + 18, page[1] - MARGIN)
        pos = spread([(P(p['centre'])[axis], s[axis]) for p, s in zip(order, sizes)], low, high)
        out = []
        for p, (w, h), c in zip(order, sizes, pos):
            if where == 'above':
                rect = (c - w / 2, board_rect[1] - BAND - h, c + w / 2, board_rect[1] - BAND)
                attach = (c, rect[3] + 0.3)
            elif where == 'below':
                rect = (c - w / 2, board_rect[3] + BAND, c + w / 2, board_rect[3] + BAND + h)
                attach = (c, rect[1] - 0.3)
            elif where == 'left':
                rect = (board_rect[0] - BAND - w, c - h / 2, board_rect[0] - BAND, c + h / 2)
                attach = (rect[2] + 0.3, c)
            else:
                rect = (board_rect[2] + BAND, c - h / 2, board_rect[2] + BAND + w, c + h / 2)
                attach = (rect[0] - 0.3, c)
            out.append((p, rect, attach, P(p['centre'])))
        return out

    def crossings(placed):
        cross = sum(segments_cross(a[2], a[3], b[2], b[3]) for i, a in enumerate(placed) for b in placed[i + 1:])
        near = sum(point_segment_distance(b[3], a[2], a[3]) < DOT_CLEAR for a in placed for b in placed if a is not b)
        return cross + near

    best = place(group)
    score = crossings(best)
    improved = True
    while improved and score:
        improved = False
        for i in range(len(group) - 1):
            trial = group[:i] + [group[i + 1], group[i]] + group[i + 2:]
            laid = place(trial)
            n = crossings(laid)
            if n < score:
                group, best, score, improved = trial, laid, n, True
    # A leader may end anywhere on its own body: slide the dot along the body when the straight line from the
    # centre would graze another part's dot.
    others = [q for _, q in leaders.values()]
    final = []
    for i, (p, rect, attach, anchor) in enumerate(best):
        b = body_boxes[p['ref']]
        rest = others + [x[3] for j, x in enumerate(best) if j != i] + [x[3] for x in final]
        span = (b[2] - b[0]) if horizontal else (b[3] - b[1])
        for f in (0.0, 0.3, -0.3, 0.42, -0.42):
            q = (anchor[0] + f * span, anchor[1]) if horizontal else (anchor[0], anchor[1] + f * span)
            if all(point_segment_distance(o, attach, q) >= DOT_CLEAR for o in rest):
                anchor = q
                break
        final.append((p, rect, attach, anchor))
        labels[p['ref']] = dict(box=rect, inline=False, angle=0)
        leaders[p['ref']] = (attach, anchor)


def notes(sheet, data, side, geo, placed):
    cfg = data['cfg']
    variant = cfg['pcb'].replace('.kicad_pcb', '')
    k = cfg['scale']
    view = 'TOP side (F), seen from the top' if side == 'top' else 'BOTTOM side (B), seen from the bottom: MIRRORED left to right'
    sheet.text(f'{variant} assembly drawing: {view}', (MARGIN, MARGIN + 2), h=2.5, t=0.3)
    sheet.text(f'{len(placed)} placed parts on this side (all CPL rows with Layer {SIDES[side][1]}). Scale {fmt(k)}:1, '
               f'dimensions in board mm. Source {cfg["pcb"]} sha256 {data["board_sha"][:12]}, '
               f'{Path(cfg["cpl"]).name} sha256 {data["cpl_sha"][:12]}.', (MARGIN, MARGIN + 6.5))
    sheet.text('Filled pad: cathode (K) of a diode or LED, tip (T) of a jack, otherwise pin 1. Outlines are the footprint '
               'fab bodies; a leader ends on a dot on its part. Bare test pads and holes carry no label.',
               (MARGIN, MARGIN + 9.5))
    # Scale bar: 10 board mm.
    bx = cfg['page'][0] - MARGIN - 10 * k
    by = MARGIN + 12.5
    sheet.line([(bx, by), (bx + 10 * k, by)], layer='User.3', width=0.25)
    for i in range(11):
        tick = 1.2 if i % 5 == 0 else 0.6
        sheet.line([(bx + i * k, by - tick), (bx + i * k, by)], layer='User.3', width=0.12)
    sheet.text('10 mm on the board', (bx, by + 2.2))
    r = geo['board']
    if geo['rotate']:
        orient = ('Card turned 90 deg counter-clockwise: card top (board Y min, U1 end) at the left, board +X points up'
                  if not geo['mirror'] else
                  'Card turned 90 deg: card top (board Y min, U1 end) at the left; mirrored, so board +X points down')
    else:
        orient = 'Board +X points right' if not geo['mirror'] else 'Mirrored: board +X points left'
    sheet.text(orient + '.', (r[0], r[3] + BAND + 7), h=1.2, t=0.15)

    # Reference, value and CPL rotation table.
    tx0, ty0, tx1, ty1 = cfg['table']
    rows = [(p['ref'], p['value'], p['cpl_rotation']) for p in sorted(placed, key=lambda p: refkey(p['ref']))]
    sheet.text('Ref    Value / rotation (CPL, deg)', (tx0, ty0))
    pitch = TEXT_H * 1.75
    per_col = max(1, int((ty1 - ty0 - pitch) // pitch))
    cols = math.ceil(len(rows) / per_col)
    per_col = math.ceil(len(rows) / cols)
    ref_w = max(text_size(r[0], TEXT_H, TEXT_T)[0] for r in rows) + 1.5
    widest = max(text_size(f'{v}  r{rot}', TEXT_H, TEXT_T)[0] for _, v, rot in rows)
    width = min((tx1 - tx0) / max(cols, 1), ref_w + widest + 6)
    for i, (ref, value, rot) in enumerate(rows):
        c, r = divmod(i, per_col)
        x, y = tx0 + c * width, ty0 + pitch * (r + 1)
        text = f'{value}  r{rot}'
        while text_size(text, TEXT_H, TEXT_T)[0] > width - ref_w - 1.5 and len(value) > 4:
            value = value[:-1]
            text = f'{value}~  r{rot}'
        sheet.text(ref, (x, y))
        sheet.text(text, (x + ref_w, y))
    geo['table'] = (tx0, ty0 - TEXT_H, tx1, ty0 + pitch * (min(per_col, len(rows)) + 1))


# ---------------------------------------------------------------- export

def strip_pdf_dates(path):
    data = path.read_bytes()
    data = re.sub(rb'/(?:CreationDate|ModDate)\s*\(D:[^)]*\)', lambda m: re.sub(rb'\d', b'0', m.group(0)), data)
    path.write_bytes(data)


def strip_svg(path):
    text = path.read_text()
    text = re.sub(r'(<title>SVG Image created as [^ <]+)[^<]*', r'\1', text)
    text = re.sub(r'(<desc>)[^<]*date[^<]*(</desc>)', r'\1\2', text)
    path.write_text(text)


LAYERS = 'Dwgs.User,User.1,User.2,User.3'


def export(pcb_file, out_svg, out_pdf):
    subprocess.run(['kicad-cli', 'pcb', 'export', 'svg', '--mode-single', '--black-and-white', '--page-size-mode', '0',
                    '--exclude-drawing-sheet', '-l', LAYERS, '-o', str(out_svg), str(pcb_file)], check=True, capture_output=True)
    strip_svg(out_svg)
    subprocess.run(['kicad-cli', 'pcb', 'export', 'pdf', '--mode-single', '--black-and-white', '-l', LAYERS,
                    '-o', str(out_pdf), str(pcb_file)], check=True, capture_output=True)
    strip_pdf_dates(out_pdf)


def build(variant, out=None, keep=None, cpl=None):
    """Write the four drawings into `out` (default: the variant's fab/assembly). Returns per-side geometry."""
    data = collect(variant, cpl)
    out = Path(out) if out else data['cad'] / data['cfg']['out']
    out.mkdir(parents=True, exist_ok=True)
    result = {}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(keep) if keep else Path(tmp)
        work.mkdir(parents=True, exist_ok=True)
        for side in SIDES:
            sheet, geo = layout(data, side)
            pcb = work / f'{variant}-assembly-{side}.kicad_pcb'
            pcb.write_text(sheet.pcb())
            export(pcb, out / f'{variant}-assembly-{side}.svg', out / f'{variant}-assembly-{side}.pdf')
            geo['pcb'] = str(pcb) if keep else None
            result[side] = geo
    return result


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('variant', choices=sorted(VARIANTS))
    ap.add_argument('--out', help='output directory (default: the variant fab/assembly)')
    ap.add_argument('--keep', help='also keep the drawing-only KiCad boards in this directory')
    ap.add_argument('--cpl', help='CPL to label from (default: the committed one)')
    a = ap.parse_args(argv)
    result = build(a.variant, a.out, a.keep, a.cpl)
    for side, geo in result.items():
        kinds = [('in body' if not g.get('beside') and not g.get('local') else 'beside' if g.get('beside') else 'local leader')
                 if g['inline'] else 'band callout' for g in geo['labels'].values()]
        print(f'{a.variant} {side}: {len(kinds)} labels, ' + ', '.join(f'{kinds.count(k)} {k}' for k in
                                                                    ('in body', 'beside', 'local leader', 'band callout')))

if __name__ == '__main__':
    sys.exit(main())
