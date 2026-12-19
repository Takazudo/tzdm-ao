#!/usr/bin/python3
"""A18 layout images for the tzdm-ao-3u card (KiCad 10 pcbnew interpreter, Pillow).

    /usr/bin/python3 hardware/tzdm-ao-3u/test/a18_images.py BEFORE.kicad_pcb AFTER.kicad_pcb OUTDIR

Writes, all in the front-view frame (X right, Y down, rear layers NOT mirrored):
- layer-{top,in1,in2,bottom}.png: one copper layer of AFTER (zone fill, tracks, pads, vias);
- before-after-nets.png: BEFORE and AFTER side by side, all copper dimmed, the A18 target nets highlighted;
- before-after-u1-area.png: the same, cropped to the area that changed (Y 40-100).
Illustrations of the committed boards; the numbers are in a18-metrics.json.
"""
import sys
from pathlib import Path

import pcbnew
from PIL import Image, ImageDraw, ImageFont

ORIGIN = (100.0, 40.0)
CARD = (0.4, 10.25, 19.6, 118.25)
S = 24  # px per mm
PAD = 2.0  # mm margin
LAYERS = {'top': pcbnew.F_Cu, 'in1': pcbnew.In1_Cu, 'in2': pcbnew.In2_Cu, 'bottom': pcbnew.B_Cu}
LAYER_RGB = {pcbnew.F_Cu: (200, 52, 52), pcbnew.In1_Cu: (194, 160, 40), pcbnew.In2_Cu: (60, 150, 80),
             pcbnew.B_Cu: (60, 90, 200)}
HIGHLIGHT = {'IN_PROT': (230, 20, 20), 'CV_PROT': (255, 140, 0), 'REF5': (20, 90, 255), 'REFN5': (0, 190, 210),
             'REF_OUT': (0, 170, 60), 'IN_CLAMP': (200, 0, 200), 'CV_CLAMP': (140, 0, 200)}


def font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def fr(v):
    return pcbnew.ToMM(v.x) - ORIGIN[0], pcbnew.ToMM(v.y) - ORIGIN[1]


class Canvas:
    def __init__(self, y0=CARD[1] - PAD, y1=CARD[3] + PAD, title=''):
        self.x0, self.y0 = CARD[0] - PAD, y0
        self.head = 70
        self.title = title
        w = int((CARD[2] - CARD[0] + 2 * PAD) * S)
        h = int((y1 - y0) * S) + self.head
        self.img = Image.new('RGB', (w, h), (255, 255, 255))
        self.d = ImageDraw.Draw(self.img)

    def finish(self):
        self.d.rectangle([0, 0, self.img.width, self.head - 1], fill=(255, 255, 255))
        for i, line in enumerate(self.title.split('\n')):
            self.d.text((8, 6 + 24 * i), line, fill=(0, 0, 0), font=font(18))
        return self.img

    def p(self, x, y):
        return ((x - self.x0) * S, (y - self.y0) * S + self.head)

    def outline(self):
        self.d.rectangle([*self.p(CARD[0], CARD[1]), *self.p(CARD[2], CARD[3])], outline=(0, 0, 0), width=2)


def mix(rgb, a):
    return tuple(int(255 - (255 - c) * a) for c in rgb)


def draw_board(c, board, layer_ids, alpha=1.0, highlight=None):
    for z in board.Zones():
        if z.GetIsRuleArea():
            continue
        ly = z.GetLayer()
        if ly not in layer_ids:
            continue
        poly = z.GetFilledPolysList(ly)
        col = mix(LAYER_RGB[ly], 0.18 * alpha)
        for i in range(poly.OutlineCount()):
            o = poly.Outline(i)
            pts = [c.p(*fr(o.CPoint(k))) for k in range(o.PointCount())]
            if len(pts) > 2:
                c.d.polygon(pts, fill=col)
            for h in range(poly.HoleCount(i)):
                hp = poly.Hole(i, h)
                pts = [c.p(*fr(hp.CPoint(k))) for k in range(hp.PointCount())]
                if len(pts) > 2:
                    c.d.polygon(pts, fill=(255, 255, 255))
    later = []
    for t in board.GetTracks():
        net = t.GetNetname().replace('/AO/', '')
        hl = highlight and net in highlight
        if t.GetClass() == 'PCB_VIA':
            x, y = fr(t.GetPosition())
            r = pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)) / 2 * S
            col = highlight[net] if hl else mix((90, 90, 90), alpha)
            item = ('via', c.p(x, y), r, col)
        elif t.GetLayer() in layer_ids:
            col = highlight[net] if hl else mix(LAYER_RGB[t.GetLayer()], alpha)
            w = max(1, int(pcbnew.ToMM(t.GetWidth()) * S * (1.6 if hl else 1)))
            item = ('trk', c.p(*fr(t.GetStart())), c.p(*fr(t.GetEnd())), w, col)
        else:
            continue
        if hl:
            later.append(item)
        else:
            _draw(c, item)
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if not any(pad.IsOnLayer(ly) for ly in layer_ids):
                continue
            bb = pad.GetBoundingBox()
            a, b = c.p(*fr(bb.GetOrigin())), c.p(*fr(bb.GetEnd()))
            net = pad.GetNetname().replace('/AO/', '')
            col = highlight[net] if highlight and net in highlight else mix((120, 120, 120), alpha)
            c.d.rectangle([min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])], fill=col)
    for item in later:
        _draw(c, item)


def _draw(c, item):
    if item[0] == 'via':
        _, (x, y), r, col = item
        c.d.ellipse([x - r, y - r, x + r, y + r], fill=col)
    else:
        _, a, b, w, col = item
        c.d.line([a, b], fill=col, width=w)
        r = w / 2
        for x, y in (a, b):
            c.d.ellipse([x - r, y - r, x + r, y + r], fill=col)


def refs(c, board, names, side_b=True):
    f = font(16)
    for fp in board.GetFootprints():
        if fp.GetReference() in names:
            bb = fp.GetCourtyard(pcbnew.B_CrtYd if fp.IsFlipped() else pcbnew.F_CrtYd).BBox()
            a, b = c.p(*fr(bb.GetOrigin())), c.p(*fr(bb.GetEnd()))
            c.d.rectangle([a, b], outline=(0, 0, 0), width=2)
            c.d.text((a[0] + 3, a[1] + 2), fp.GetReference(), fill=(0, 0, 0), font=f)


def legend(c):
    f = font(15)
    y = c.img.height - 22 * (len(HIGHLIGHT) + 1)
    c.d.rectangle([4, y - 6, 120, c.img.height - 4], fill=(255, 255, 255), outline=(0, 0, 0))
    for i, (n, col) in enumerate(HIGHLIGHT.items()):
        c.d.rectangle([8, y + 22 * i, 26, y + 22 * i + 14], fill=col)
        c.d.text((32, y + 22 * i - 2), n, fill=(0, 0, 0), font=f)


def side_by_side(a, b, gap=20):
    img = Image.new('RGB', (a.width + b.width + gap, max(a.height, b.height)), (255, 255, 255))
    img.paste(a, (0, 0))
    img.paste(b, (a.width + gap, 0))
    return img


def net_lengths(board, nets):
    out = {n: 0.0 for n in nets}
    for t in board.GetTracks():
        n = t.GetNetname().replace('/AO/', '')
        if n in out and t.GetClass() != 'PCB_VIA':
            out[n] += pcbnew.ToMM(t.GetLength())
    return out


def main():
    before, after, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    ba, bb = pcbnew.LoadBoard(before), pcbnew.LoadBoard(after)
    for name, ly in LAYERS.items():
        c = Canvas(title=f'A18 after\n{bb.GetLayerName(ly)} (front view)')
        draw_board(c, bb, [ly])
        c.outline()
        c.finish().save(out / f'layer-{name}.png', optimize=True)
    allcu = list(LAYERS.values())
    for fname, y0, y1 in (('before-after-nets.png', CARD[1] - PAD, CARD[3] + PAD), ('before-after-u1-area.png', 40, 100)):
        imgs = []
        for tag, board in (('before', ba), ('after', bb)):
            ln = net_lengths(board, ['IN_PROT', 'CV_PROT', 'REF_OUT'])
            c = Canvas(y0, y1, title=f'{tag}: IN_PROT {ln["IN_PROT"]:.1f} mm\n'
                                      f'CV_PROT {ln["CV_PROT"]:.1f}, REF_OUT {ln["REF_OUT"]:.1f} mm')
            draw_board(c, board, allcu, alpha=0.25, highlight=HIGHLIGHT)
            refs(c, board, {'U1', 'U5', 'U6', 'U2', 'U4', 'J4'})
            c.outline()
            legend(c)
            imgs.append(c.finish())
        side_by_side(*imgs).save(out / fname, optimize=True)


if __name__ == '__main__':
    main()
