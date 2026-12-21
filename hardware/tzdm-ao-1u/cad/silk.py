"""Silkscreen finishing for the tzdm-ao-1u board (KiCad python, called by route_board.py).

Reference designators are shown on the silk of the side their part sits on wherever a 1.0 mm / 0.15 mm
text (the JLCPCB minimum) fits clear of every pad, every other silk item, every courtyard on that side
(no text under a part body) and the board edge; parts whose designator does not fit keep it hidden and
are covered by the assembly drawings in fab/. The footprints already carry the pin-1, cathode and
polarity marks. Board branding, revision and the J4 pinout are added; the pinout goes on the rear (the
side J4 and its cable sit on, visible with the module installed) within J4_PINOUT_REACH of J4's courtyard.
"""
import pcbnew

import layout as L

TEXT_H, TEXT_W = 1.0, 0.15
PAD_GAP = 0.20      # silk to pad (JLC 0.15 + 0.05)
SILK_GAP = 0.10
EDGE_GAP = 0.30
# board revision silk: the adopted a22 routing is A22 (#57), a18 is A18 (#40/#41), a10 stays A10; 'a4' and 'a10-plane' keep the A4 label
# so they reproduce their committed boards byte for byte
REVISION = {'a22': 'A22', 'a18': 'A18', 'a18-under': 'A18', 'a10': 'A10'}.get(L.ROUTING, 'A4')
J4_PINOUT_REACH = 3.0   # mm from the J4 courtyard; check_board.py asserts the same bound
J4_PINOUT = '+12\nGND\n-12 STRIPE'   # stacked top to bottom like the rows: 9-10 +12 V, 3-8 GND, 1-2 -12 V (ribbon stripe)


def mm(v):
    return pcbnew.FromMM(float(v))


def kpt(x, y):
    return pcbnew.VECTOR2I(mm(L.ORIGIN[0] + x), mm(L.ORIGIN[1] + y))


def _box(item):
    b = item.GetBoundingBox()
    return (b.GetLeft(), b.GetTop(), b.GetRight(), b.GetBottom())


def _hit(a, b, gap):
    g = mm(gap)
    return not (a[2] + g <= b[0] or b[2] + g <= a[0] or a[3] + g <= b[1] or b[3] + g <= a[1])


class Silk:
    def __init__(self, board):
        self.b = board
        (x0, x1), (y0, y1) = L.BOARD_X, L.BOARD_Y
        self.edge = (mm(L.ORIGIN[0] + x0 + EDGE_GAP), mm(L.ORIGIN[1] + y0 + EDGE_GAP),
                     mm(L.ORIGIN[0] + x1 - EDGE_GAP), mm(L.ORIGIN[1] + y1 - EDGE_GAP))
        self.pads = {s: [] for s in ('F', 'B')}
        for p in board.GetPads():
            for side, cu in (('F', pcbnew.F_Cu), ('B', pcbnew.B_Cu)):
                if p.IsOnLayer(cu):
                    self.pads[side].append(p.GetEffectiveShape(cu))
        self.silk = {'F': [], 'B': []}
        for fp in board.GetFootprints():
            for g in fp.GraphicalItems():
                for side, ly in (('F', pcbnew.F_SilkS), ('B', pcbnew.B_SilkS)):
                    if g.GetLayer() == ly:
                        self.silk[side].append(_box(g))
        self.limit = None
        self.court = {'F': [], 'B': []}
        for fp in board.GetFootprints():
            for side, ly in (('F', pcbnew.F_CrtYd), ('B', pcbnew.B_CrtYd)):
                cy = fp.GetCourtyard(ly)
                if cy.OutlineCount():
                    self.court[side].append(cy)

    def fits(self, box, side):
        e = self.edge
        if box[0] < e[0] or box[1] < e[1] or box[2] > e[2] or box[3] > e[3]:
            return False
        rect = pcbnew.SHAPE_RECT(pcbnew.BOX2I(pcbnew.VECTOR2I(box[0], box[1]),
                                              pcbnew.VECTOR2L(box[2] - box[0], box[3] - box[1])))
        if any(s.Collide(rect, mm(PAD_GAP)) for s in self.pads[side]):
            return False
        if any(cy.Collide(rect, 0) for cy in self.court[side]):
            return False   # never under a part body
        return not any(_hit(box, o, SILK_GAP) for o in self.silk[side])

    def place(self, text, side, cands):
        """Try candidate (x, y, angle) positions in board units; keep the first that fits."""
        for x, y, ang in cands:
            text.SetTextAngleDegrees(ang)
            text.SetPosition(pcbnew.VECTOR2I(int(x), int(y)))
            box = _box(text)
            if self.fits(box, side) and (self.limit is None or self.limit(box)):
                self.silk[side].append(box)
                return True
        return False

    def references(self):
        shown, hidden = [], []
        fps = sorted(self.b.GetFootprints(), key=lambda f: (-f.GetCourtyard(
            pcbnew.B_CrtYd if f.IsFlipped() else pcbnew.F_CrtYd).Area(), f.GetReference()))
        for fp in fps:
            side = 'B' if fp.IsFlipped() else 'F'
            ref = fp.Reference()
            ref.SetLayer(pcbnew.B_SilkS if side == 'B' else pcbnew.F_SilkS)
            ref.SetMirrored(side == 'B')
            ref.SetTextSize(pcbnew.VECTOR2I(mm(TEXT_H), mm(TEXT_H)))
            ref.SetTextThickness(mm(TEXT_W))
            ref.SetKeepUpright(False)
            cy = fp.GetCourtyard(pcbnew.B_CrtYd if side == 'B' else pcbnew.F_CrtYd).BBox()
            cx, cyy = cy.GetCenter().x, cy.GetCenter().y
            h = mm(TEXT_H / 2 + 0.25)
            cands = [(cx, cyy, 0), (cx, cyy, 90),
                     (cx, cy.GetTop() - h, 0), (cx, cy.GetBottom() + h, 0),
                     (cy.GetLeft() - h, cyy, 90), (cy.GetRight() + h, cyy, 90)]
            for k in range(1, 9):   # then a widening ring, up to 2 mm from the courtyard
                d = mm(0.25 * k)
                for ang in (0, 90):
                    cands += [(cx, cy.GetTop() - h - d, ang), (cx, cy.GetBottom() + h + d, ang),
                              (cy.GetLeft() - h - d, cyy, ang), (cy.GetRight() + h + d, cyy, ang),
                              (cx - d, cy.GetTop() - h, ang), (cx + d, cy.GetTop() - h, ang),
                              (cx - d, cy.GetBottom() + h, ang), (cx + d, cy.GetBottom() + h, ang)]
            ref.SetVisible(True)
            if self.place(ref, side, cands):
                shown.append(fp.GetReference())
            else:
                ref.SetVisible(False)
                hidden.append(fp.GetReference())
        return shown, hidden

    def label(self, text, side, cands, size=TEXT_H, bold=False):
        t = pcbnew.PCB_TEXT(self.b)
        t.SetText(text)
        t.SetLayer(pcbnew.B_SilkS if side == 'B' else pcbnew.F_SilkS)
        t.SetMirrored(side == 'B')
        t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
        t.SetTextThickness(mm(max(TEXT_W, size * 0.15)))
        t.SetBold(bold)
        if self.place(t, side, [(mm(L.ORIGIN[0] + x), mm(L.ORIGIN[1] + y), a) for x, y, a in cands]):
            self.b.Add(t)
            return True
        return False


def text_size(board, text, size=TEXT_H):
    """(width, height) in mm of the silk bounding box `label` would use for `text` at 0 degrees."""
    t = pcbnew.PCB_TEXT(board)
    t.SetText(text)
    t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
    t.SetTextThickness(mm(max(TEXT_W, size * 0.15)))
    b = t.GetBoundingBox()
    return pcbnew.ToMM(b.GetWidth()), pcbnew.ToMM(b.GetHeight())


def grid(x0, x1, y0, y1, step=0.25):
    pts = []
    y = y0
    while y <= y1 + 1e-9:
        x = x0
        while x <= x1 + 1e-9:
            pts.append((round(x, 3), round(y, 3), 0))
            x += step
        y += step
    return pts


def finish(board):
    s = Silk(board)
    labels = {}
    (bx0, bx1), (by0, by1) = L.BOARD_X, L.BOARD_Y
    j4 = board.FindFootprintByReference('J4')
    jside = 'B' if j4.IsFlipped() else 'F'
    jc = j4.GetCourtyard(pcbnew.B_CrtYd if j4.IsFlipped() else pcbnew.F_CrtYd)
    # J4 pinout on J4's own side, nearest first, never further than J4_PINOUT_REACH from its courtyard
    jb = jc.BBox()
    jx0, jy0 = pcbnew.ToMM(jb.GetLeft()) - L.ORIGIN[0], pcbnew.ToMM(jb.GetTop()) - L.ORIGIN[1]
    jx1, jy1 = pcbnew.ToMM(jb.GetRight()) - L.ORIGIN[0], pcbnew.ToMM(jb.GetBottom()) - L.ORIGIN[1]
    jx, jy = (jx0 + jx1) / 2, (jy0 + jy1) / 2
    pts = grid(bx0 + 1, bx1 - 1, by0 + 0.8, by1 - 0.8)
    near = sorted(pts + [(x, y, 90) for x, y, _ in pts], key=lambda p: ((p[0] - jx) ** 2 + (p[1] - jy) ** 2, p[2], p[0], p[1]))
    reach = mm(J4_PINOUT_REACH)
    s.limit = lambda box: jc.Collide(pcbnew.SHAPE_RECT(pcbnew.BOX2I(pcbnew.VECTOR2I(box[0], box[1]),
                                                                     pcbnew.VECTOR2L(box[2] - box[0], box[3] - box[1]))), reach)
    labels['J4 pinout'] = s.label(J4_PINOUT, jside, near) and jside
    s.limit = None
    assert labels['J4 pinout'], 'J4 pinout does not fit next to J4'
    for name, text, size in (('brand', 'tzdm ao-1u', 1.5), ('revision', f'rev {REVISION}', 1.0)):
        cands = sorted(grid(bx0 + 3, bx1 - 3, by0 + 1.2, by1 - 1.2),
                       key=lambda p: (abs(p[1] - (by0 + by1) / 2), abs(p[0] - (bx0 + bx1) / 2)))
        tries = [('B', size), ('B', 1.2), ('B', 1.0), ('F', size), ('F', 1.0)]
        labels[name] = next((f'{side} {sz}' for side, sz in tries
                             if sz <= size and s.label(text, side, cands, size=sz, bold=name == 'brand')), False)
    shown, hidden = s.references()
    return dict(labels=labels, shown=shown, hidden=hidden)
