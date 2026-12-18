#!/usr/bin/python3
"""Assembly drawing gate for both variants (KiCad python: run with /usr/bin/python3 from the repo root).

    /usr/bin/python3 verification/assembly_drawings.py              check both variants
    /usr/bin/python3 verification/assembly_drawings.py --self-test  prove that broken drawings are rejected

For each variant it regenerates the drawings twice with hardware/shared/gen/assembly_drawing.py and requires
the two builds and the committed fab/assembly files to be byte-identical, so the geometry checked below is the
geometry of the committed SVG and PDF. Then, on the drawing-only KiCad board of each side, using KiCad's own
text bounding boxes:

- coverage: the reference labels (layer User.1) are exactly the CPL rows of that side, each once;
- association: a label with a leader (User.2) starts at the label and ends on a dot at that part's centre, mapped
  through the side's view transform (mirrored for the bottom); a label without a leader is inside or beside its
  own part and clearly nearer to it than to any other part on that side;
- no overlap or clipping: labels and notes do not overlap each other, labels clear every drawn line, pad and
  circle, leaders cross no other label and pass no other dot, everything stays on the page;
- polarity: every part with a cathode, tip or pin-1 pad has that pad filled at its own position.
"""
from pathlib import Path
import csv
import math
import re
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'hardware' / 'shared' / 'gen'))
import assembly_drawing as A  # noqa: E402
import pcbnew  # noqa: E402

PAGE_MARGIN = 3.0


def mm(v):
    return pcbnew.ToMM(v)


def drawing(path):
    """Read one drawing-only board: texts by layer with KiCad's bounding boxes, leaders, dots and drawn geometry."""
    board = pcbnew.LoadBoard(str(path))
    texts, segments, circles, filled = [], [], [], []
    names = {pcbnew.Dwgs_User: 'Dwgs.User', pcbnew.User_1: 'User.1', pcbnew.User_2: 'User.2', pcbnew.User_3: 'User.3'}
    for item in board.GetDrawings():
        layer = names.get(item.GetLayer(), item.GetLayerName())
        if isinstance(item, pcbnew.PCB_TEXT):
            b = item.GetBoundingBox()
            texts.append(dict(text=item.GetText(), layer=layer,
                              box=(mm(b.GetLeft()), mm(b.GetTop()), mm(b.GetRight()), mm(b.GetBottom()))))
        elif isinstance(item, pcbnew.PCB_SHAPE):
            t = item.GetShape()
            if t == pcbnew.SHAPE_T_SEGMENT:
                s, e = item.GetStart(), item.GetEnd()
                segments.append((layer, (mm(s.x), mm(s.y)), (mm(e.x), mm(e.y))))
            elif t == pcbnew.SHAPE_T_CIRCLE:
                c = item.GetCenter()
                circles.append((layer, (mm(c.x), mm(c.y)), mm(item.GetRadius()), item.IsSolidFill()))
            elif t == pcbnew.SHAPE_T_POLY:
                pts = item.GetPolyShape().Outline(0)
                q = [(mm(pts.CPoint(i).x), mm(pts.CPoint(i).y)) for i in range(pts.PointCount())]
                if item.IsSolidFill():
                    filled.append((layer, A.box_of(q)))
                else:
                    segments += [(layer, a, b) for a, b in zip(q, q[1:] + q[:1])]
    return dict(texts=texts, segments=segments, circles=circles, filled=filled)


def circle_hits_box(c, r, box):
    """True when the circle outline passes through the box (a box wholly inside or outside the circle is clear)."""
    nx, ny = min(max(c[0], box[0]), box[2]), min(max(c[1], box[1]), box[3])
    if math.hypot(nx - c[0], ny - c[1]) > r:
        return False
    far = max(math.hypot(x - c[0], y - c[1]) for x in (box[0], box[2]) for y in (box[1], box[3]))
    return far >= r


def check_side(variant, side, data, d):
    cfg = data['cfg']
    letter, layer_name = A.SIDES[side]
    P, board_rect = A.transform(cfg, data['box'], side)
    problems = []
    cpl = {r for r, row in A.read_cpl(data['cad'] / cfg['cpl']).items() if row['Layer'] == layer_name}
    parts = {p['ref']: p for p in data['parts'] if p['side'] == letter}

    labels = [t for t in d['texts'] if t['layer'] == 'User.1']
    names = [t['text'] for t in labels]
    for ref in sorted(set(names)):
        if names.count(ref) > 1:
            problems.append(f'{ref} labelled {names.count(ref)} times')
    if set(names) != cpl:
        problems.append(f'labels vs CPL {layer_name}: missing {sorted(cpl - set(names), key=A.refkey)}, '
                        f'extra {sorted(set(names) - cpl, key=A.refkey)}')

    # Body boxes on paper from the footprint geometry (fab outline, or courtyard, plus pads).
    bodies = {}
    for ref, p in parts.items():
        pts = []
        for b in p['body']:
            if b[0] == 'circle':
                c, r = P(b[1]), b[2] * cfg['scale']
                pts += [(c[0] - r, c[1] - r), (c[0] + r, c[1] + r)]
            else:
                pts += [P(v) for v in b[1]]
        for pad in p['pads']:
            for outline in pad['outline']:
                pts += [P(v) for v in outline]
        bodies[ref] = A.box_of(pts) if pts else P(p['centre']) * 2

    leaders = [(a, b) for layer, a, b in d['segments'] if layer == 'User.2']
    dots = [c for layer, c, r, solid in d['circles'] if layer == 'User.2' and solid]
    drawn = [(a, b) for layer, a, b in d['segments'] if layer == 'Dwgs.User']
    rings = [(c, r) for layer, c, r, solid in d['circles'] if layer == 'Dwgs.User']
    pads = [box for layer, box in d['filled'] if layer == 'Dwgs.User']
    pw, ph = cfg['page']

    used = set()
    for t in labels:
        ref, box = t['text'], t['box']
        if not (box[0] >= PAGE_MARGIN and box[1] >= PAGE_MARGIN and box[2] <= pw - PAGE_MARGIN and box[3] <= ph - PAGE_MARGIN):
            problems.append(f'{ref} label clipped by the page edge at {tuple(round(v, 2) for v in box)}')
        tight = (box[0] + 0.05, box[1] + 0.05, box[2] - 0.05, box[3] - 0.05)
        if any(A.segment_hits_box(a, b, tight) for a, b in drawn):
            problems.append(f'{ref} label touches a drawn outline or pad')
        if any(circle_hits_box(c, r, tight) for c, r in rings):
            problems.append(f'{ref} label touches a drawn circle')
        if any(A.overlap(tight, b) for b in pads):
            problems.append(f'{ref} label covers a filled pad')
        if ref not in parts:
            continue
        mine = [i for i, (a, b) in enumerate(leaders) if A.box_gap((a[0], a[1], a[0], a[1]), box) <= 0.6]
        if len(mine) > 1:
            problems.append(f'{ref} label has {len(mine)} leaders')
        if mine:
            i = mine[0]
            used.add(i)
            a, b = leaders[i]
            own = bodies[ref]
            if not (own[0] + 0.1 <= b[0] <= own[2] - 0.1 and own[1] + 0.1 <= b[1] <= own[3] - 0.1):
                problems.append(f'{ref} leader ends at {tuple(round(v, 2) for v in b)}, off its part '
                                f'{tuple(round(v, 2) for v in own)}')
            elif any(A.inside((b[0], b[1], b[0], b[1]), o) for other, o in bodies.items() if other != ref):
                problems.append(f'{ref} leader ends where another part overlaps it')
            if not any(math.dist(b, c) < 0.05 for c in dots):
                problems.append(f'{ref} leader has no dot at its end')
            for o in labels:
                if o is not t and A.segment_hits_box(a, b, o['box'], 0.1):
                    problems.append(f'{ref} leader crosses the {o["text"]} label')
            for c in dots:
                if math.dist(c, b) > 0.05 and A.point_segment_distance(c, a, b) < 0.5:
                    problems.append(f'{ref} leader passes another leader dot at {tuple(round(v, 2) for v in c)}')
        else:
            own = A.box_gap(box, bodies[ref])
            for other, b in bodies.items():
                g = A.box_gap(box, b)
                if other != ref and (g <= own + 0.15 or g < 1.5 * own):
                    problems.append(f'{ref} label is {own:.2f} mm from its part but {g:.2f} mm from {other}')
    for i, (a, b) in enumerate(leaders):
        if i not in used:
            problems.append(f'leader at {tuple(round(v, 2) for v in a)} belongs to no label')

    texts = [t for t in d['texts'] if t['layer'] in ('User.1', 'User.3')]
    for i, t in enumerate(texts):
        for o in texts[i + 1:]:
            if A.overlap(t['box'], o['box'], -0.02):
                problems.append(f'text {t["text"][:20]!r} overlaps {o["text"][:20]!r}')

    for ref, p in parts.items():
        if ref not in cpl or not p['mark']:
            continue
        want = [pad for pad in p['pads'] if pad['filled']]
        if not want:
            problems.append(f'{ref}: no {p["mark"]} pad marked')
        for pad in want:
            box = A.box_of([P(v) for o in pad['outline'] for v in o])
            if not any(max(abs(f[0] - box[0]), abs(f[1] - box[1]), abs(f[2] - box[2]), abs(f[3] - box[3])) < 0.05
                       for f in pads):
                problems.append(f'{ref}: {p["mark"]} pad {pad["number"]} is not drawn filled at its position')
    return problems, len(labels)


def check_variant(variant, mutate=None):
    """Build twice, compare bytes with each other and with the committed files, then check the geometry."""
    data = A.collect(variant)
    out_dir = data['cad'] / data['cfg']['out']
    problems, counts = [], {}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        A.build(variant, tmp / 'a', keep=tmp / 'boards')
        A.build(variant, tmp / 'b')
        if mutate is None:
            for f in sorted((tmp / 'a').iterdir()):
                if f.read_bytes() != (tmp / 'b' / f.name).read_bytes():
                    problems.append(f'{f.name}: two builds differ')
                committed = out_dir / f.name
                if not committed.exists():
                    problems.append(f'{committed.relative_to(ROOT)} is missing')
                elif committed.read_bytes() != f.read_bytes():
                    problems.append(f'{committed.relative_to(ROOT)} is stale: regenerate with fab')
        for side in A.SIDES:
            board = tmp / 'boards' / f'{variant}-assembly-{side}.kicad_pcb'
            if mutate and mutate[0] == side:
                board.write_text(mutate[1](board.read_text()))
            found, n = check_side(variant, side, data, drawing(board))
            problems += [f'{side}: {p}' for p in found]
            counts[side] = n
    return problems, counts


def label_line(text, ref):
    return re.search(r'\t\(gr_text "%s" [^\n]*\(layer "User\.1"\)[^\n]*\n' % re.escape(ref), text).group(0)


def self_test():
    variant = 'tzdm-ao-1u'
    failures = []

    def expect(label, side, change, reason):
        problems, _ = check_variant(variant, (side, change))
        if any(reason in p for p in problems):
            print(f'PASS rejects {label}: {next(p for p in problems if reason in p)}')
        else:
            failures.append(label)
            print(f'FAIL {label} not rejected for {reason!r}: {problems[:3]}')

    def move_label(ref, to_ref):
        def change(t):
            line, target = label_line(t, ref), label_line(t, to_ref)
            at = re.search(r'\(at [^)]*\)', target).group(0)
            return t.replace(line, re.sub(r'\(at [^)]*\)', at, line))
        return change

    def shift_label(ref, dx):
        def change(t):
            line = label_line(t, ref)
            m = re.search(r'\(at (\S+) (\S+) (\S+)\)', line)
            return t.replace(line, line.replace(m.group(0), f'(at {float(m.group(1)) + dx} {m.group(2)} {m.group(3)})'))
        return change

    expect('a missing label', 'top', lambda t: t.replace(label_line(t, 'J1'), ''), 'missing [\'J1\']')
    expect('a duplicated label', 'bottom', lambda t: t.replace(label_line(t, 'U2'), label_line(t, 'U2') * 2), 'U2 labelled 2 times')
    expect('a bottom part labelled on the top drawing', 'top', lambda t: t.replace('(gr_text "J1" ', '(gr_text "U1" ', 1), "extra ['U1']")
    expect('two labels on top of each other', 'bottom', move_label('C1', 'C3'), 'overlaps')
    expect('a label pushed off the page', 'top', shift_label('J1', 400), 'clipped by the page edge')
    expect('a label moved next to another part', 'bottom', shift_label('U3', 25), 'mm from its part but')
    expect('a polarity mark removed', 'top', lambda t: t.replace('(fill yes) (layer "Dwgs.User")', '(fill no) (layer "Dwgs.User")'),
           'is not drawn filled')
    expect('a leader moved off its part', 'bottom', lambda t: re.sub(r'(\(gr_line \(start [^)]*\) \(end )(\S+)( [^)]*\)[^\n]*"User\.2")',
                                                    lambda m: m.group(1) + str(float(m.group(2)) + 9) + m.group(3), t, count=1),
           'off its part')
    def unmirror(t):
        # Flip the bottom view back about the page centre line: the board as seen from the top, not the bottom.
        cx = A.VARIANTS[variant]['page'][0] / 2
        return re.sub(r'\((xy|start|end|center|at) (\S+) ', lambda m: f'({m.group(1)} {2 * cx - float(m.group(2)):.4f} ', t)
    expect('a bottom view that is not mirrored', 'bottom', unmirror, 'is not drawn filled')
    if failures:
        raise SystemExit(f'Self-test: {len(failures)} case(s) failed: ' + '; '.join(failures))


def main():
    if sys.argv[1:] == ['--self-test']:
        self_test()
        return
    bad = False
    for variant in A.VARIANTS:
        problems, counts = check_variant(variant)
        cpl = list(csv.DictReader((ROOT / A.VARIANTS[variant]['cad'] / A.VARIANTS[variant]['cpl']).open()))
        if problems:
            bad = True
            print(f'FAIL {variant}:\n  ' + '\n  '.join(problems))
        else:
            print(f'PASS {variant}: {counts["top"]} top + {counts["bottom"]} bottom labels = {len(cpl)} CPL rows; '
                  'builds byte-identical to each other and to fab/assembly; no overlap, clipping or misplaced labels; '
                  'polarity pads filled')
    if bad:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
