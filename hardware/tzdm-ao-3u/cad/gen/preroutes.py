"""Scripted pre-routes for the tzdm-ao-3u card, shared by the placer (as keep-outs) and
route.py (as locked copper). Frame coordinates (layout.py)."""
import layout as L

VIA = (0.45, 0.2)  # pad, drill: annular 0.125 (JLC multilayer via: 0.15 hole / 0.25 pad minimum)
KEEP_GAP = 0.15    # placer keep-out around pre-routed copper

AX = L.AXIS_X  # U5 and J3 sit on the jack axis, so the pre-routes are written relative to it
# Scripted pre-routes, frame coordinates: (net, layer, width, [points]). The two OUT_TIP
# branches leave the J3 tip pad separately, so the switch's sense leg (S4, pin 4) sees
# the tip voltage and not the drive leg's I*R (S3, pin 9). Filled in by measurement.
PREROUTES = [
    # Drive leg: U5 S3 (pin 9) -> B stub -> via -> F, down the left of the J3 pads -> tip pad.
    ('OUT_TIP', 'B', 0.25, [('pad', 'U5', '9'), (AX - 2.5, 94.7), (AX - 2.5, 96.45), (AX - 3.15, 97.1)]),
    ('OUT_TIP', 'F', 0.25, [('via', AX - 3.15, 97.1), (AX - 3.15, 97.1), (AX - 3.15, 106.6), (AX - 1.45, 108.3), (AX, 108.92)]),
    # Sense leg: U5 S4 (pin 4) -> B stub -> via -> F, 0.7 beside the drive leg into the same pad.
    ('OUT_TIP', 'B', 0.25, [('pad', 'U5', '4'), (AX + 2.2, 94.65), (AX + 2.2, 96.4)]),
    ('OUT_TIP', 'F', 0.25, [('via', AX + 2.2, 96.4), (AX + 2.2, 96.4), (AX + 1.75, 95.95), (AX - 2, 95.95), (AX - 2.45, 96.4),
                            (AX - 2.45, 106.4), (AX - 1, 107.85), (AX, 108.92)]),
    # The four select inputs are one net: tie the adjacent pairs at the package edge.
    ('SW_EN', 'B', 0.2, [('pad', 'U5', '6'), ('pad', 'U5', '7')]),
    ('SW_EN', 'B', 0.2, [('pad', 'U5', '14'), ('pad', 'U5', '15')]),
    # LM393 (U4) puts CLIP_N (pin 7) beside REFN5 (pin 6): the pads are 0.25 apart and no
    # track can leave either pin centre 0.5 from the other. Both stubs leave their pad
    # 0.135 off centre, on the side away from the neighbour, so the copper beyond the two
    # pads stays 0.5 apart. CLIP_N ties the collectors (pins 7 and 1) under the body, more
    # than 0.5 from the REF5 pin 3; REFN5 leaves the package edge and the router goes on.
    ('CLIP_N', 'B', 0.15, [('pad', 'U4', '7', 0.135, 0), ('pad', 'U4', '7', 0.135, 4.413),
                           ('pad', 'U4', '1', 0, -0.798), ('pad', 'U4', '1')]),
    ('REFN5', 'B', 0.15, [('pad', 'U4', '6', -0.135, 0), ('pad', 'U4', '6', -0.135, -1.35)]),
]


def owners(pts):
    """Parts whose pads a pre-route starts, ends or bends on."""
    return {p[1] for p in pts if p[0] == 'pad'}


def resolve(p, pad_xy):
    """('pad', ref, num[, dx, dy]) -> frame point (pad centre plus a frame offset)."""
    if p[0] != 'pad':
        return p
    x, y = pad_xy(p[1], p[2])
    return (x + p[3], y + p[4]) if len(p) == 5 else (x, y)


def rect_minus(r, c):
    """Parts of box r outside box c, as up to four boxes."""
    if r[2] <= c[0] or r[0] >= c[2] or r[3] <= c[1] or r[1] >= c[3]:
        return [r]
    out = []
    if r[1] < c[1]:
        out.append([r[0], r[1], r[2], c[1]])
    if r[3] > c[3]:
        out.append([r[0], c[3], r[2], r[3]])
    y0, y1 = max(r[1], c[1]), min(r[3], c[3])
    if r[0] < c[0]:
        out.append([r[0], y0, c[0], y1])
    if r[2] > c[2]:
        out.append([c[2], y0, r[2], y1])
    return out


def keepouts(side):
    """Boxes [x0, y0, x1, y1] the placer must keep courtyards out of on side 'F' or 'B',
    for vias and for pre-routes that touch no pad (those are placed with their part; see
    part_keepouts)."""
    out = []
    for _net, layer, width, pts in PREROUTES:
        for p in pts:
            if p[0] == 'via':
                r = VIA[0] / 2 + KEEP_GAP
                out.append([p[1] - r, p[2] - r, p[1] + r, p[2] + r])
        if layer != side or owners(pts):
            continue
        out += _seg_boxes([p for p in pts if p[0] != 'via'], width)
    return out


def _seg_boxes(xy, width):
    h = width / 2 + KEEP_GAP
    return [[min(ax, bx) - h, min(ay, by) - h, max(ax, bx) + h, max(ay, by) + h]
            for (ax, ay), (bx, by) in zip(xy, xy[1:])]


def part_keepouts(ref, side, courtyard, pad_xy):
    """Keep-outs for the pre-routes that touch a pad of ref, once ref is placed: the parts of
    each segment box that lie outside ref's own courtyard (the stubs run past it)."""
    out = []
    for _net, layer, width, pts in PREROUTES:
        if layer != side or ref not in owners(pts):
            continue
        assert owners(pts) == {ref}, f'pre-route touches pads of several parts: {pts}'
        xy = [resolve(p, pad_xy) for p in pts if p[0] != 'via']
        for box in _seg_boxes(xy, width):
            out += rect_minus(box, courtyard)
    return out
