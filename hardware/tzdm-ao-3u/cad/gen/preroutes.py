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
]


def keepouts(side):
    """Boxes [x0, y0, x1, y1] the placer must keep courtyards out of on side 'F' or 'B'.
    Segments that start or end on a pad sit inside that part's own courtyard and are skipped."""
    out = []
    for _net, layer, width, pts in PREROUTES:
        for p in pts:
            if p[0] == 'via':
                r = VIA[0] / 2 + KEEP_GAP
                out.append([p[1] - r, p[2] - r, p[1] + r, p[2] + r])
        if layer != side:
            continue
        xy = [p for p in pts if p[0] not in ('via', 'pad')]
        if len(xy) != len([p for p in pts if p[0] != 'via']):
            continue
        h = width / 2 + KEEP_GAP
        for (ax, ay), (bx, by) in zip(xy, xy[1:]):
            out.append([min(ax, bx) - h, min(ay, by) - h, max(ax, bx) + h, max(ay, by) + h])
    return out
