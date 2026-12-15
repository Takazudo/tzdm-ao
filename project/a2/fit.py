"""A2 envelope CAD in mm. Generate OpenSCAD and dimensioned orthographic projections together."""
from pathlib import Path
from math import hypot
import sys

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
# Panel width, centres (front, from left/top). Side alternative uses same y stations.
rows = {
    '2P': (9.8, [20, 42, 64, 84, 104]),
    '2S': (9.8, [20, 42, 64, 84, 104]),
    '3P': (14.9, [20, 42, 64, 84, 104]),
    '4P': (20, [20, 42, 64, 84, 104]),
    '10': (50.5, [7.7, 19.4, 29, 37, 45]),
    '12': (60.6, [7.65, 21.85, 34.1, 44.4, 54.7]),
    '14': (70.8, [9, 25, 40, 52, 64]),
}
ink, gray, white = '#163346', '#8297a3', '#f7fafb'
panel, board, pot, jack, led, plug, power = '#dfe7eb','#188273','#da9046','#334c61','#ffe758','#b7cad3','#b74459'
svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1840" height="1400" viewBox="0 0 1840 1400">',
       '<rect width="1840" height="1400" fill="white"/>']


def label(x, y, text, size=15, color=ink):
    svg.append(f'<text x="{x}" y="{y}" font-family="DejaVu Sans,sans-serif" font-size="{size}" fill="{color}">{text}</text>')


def project(shapes, left, top, view, w):
    # sort boxes by nearest face, only a pictorial projection of the same solids
    axis = 0 if view == 'edge' else 2
    for xyz, lengths, color, cylinder in sorted(shapes, key=lambda s: s[0][axis], reverse=view == 'front'):
        x, y, z = xyz
        a, b, c = lengths
        if view == 'edge':
            x, a = z + 23, c
        if view == 'rear':
            x = w-x-a
        scale = 4
        art = f'fill="{color}" stroke="{ink}" stroke-width="0.75"'
        if cylinder and view != 'edge':
            svg.append(f'<circle cx="{left+scale*(x+a/2)}" cy="{top+scale*(y+b/2)}" r="{a*scale/2}" {art}/>')
        else:
            svg.append(f'<rect x="{left+scale*x}" y="{top+scale*y}" width="{scale*a}" height="{scale*b}" {art}/>')


label(30, 43, 'tzdm AO   /   section study     •     nominal mm', 27)
label(30, 75, 'P   parallel       S   side       Orange   control       Slate   jack       Yellow   light       Red   mated power + bend reserve       Green   PCB', 16)
label(30, 101, 'Top row   3U      /      Lower rows   1U      •      4 px/mm      •      Back of panel = 0      •      Envelope assumptions and holds in FIT.md', 15)
report = []
for index, (code, (w, stations)) in enumerate(rows.items()):
    u = code.isnumeric()
    slim, side = code.startswith('2'), code == '2S'
    h, bh = (39.65, 21.6) if u else (128.5, 108)
    bw = 14.2 if code == '3P' else w-.8
    inset = (w-bw)/2
    edge = (h-bh)/2
    ypot = 18.3
    pts = [(a, ypot if i < 2 else 18.8) if u else (w/2, a) for i, a in enumerate(stations)]
    if side:
        # Different H adjust and jack axis heights above the same board face.
        pts[:2] = [(2.4+4.5,y) for x,y in pts[:2]]
    if code == '10':
        pts = [(7.7, 15.6), (19.4, 21.8), (29, 17), (37, 21.5), (45, 17)]
    shapes = []
    holes = []

    def box(x, y, z, a, b, c, color):
        shapes.append(((x, y, z), (a, b, c), color, False))

    def disc(x, y, z, d, c, color):
        shapes.append(((x-d/2, y-d/2, z), (d, d, c), color, True))

    box(0, 0, -1.5, w, h, 1.5, panel)
    for x in ([7.5, 7.5+5.08*(int(code)-3)] if u else [w/2 if slim else 7.5]):
        for y in [3, h-3]:
            holes.append((x, y, 3.2))
            disc(x, y, -3.5, 5.5, 2, gray)
    if side:
        box(1.6, edge, 1, .8, bh, 34, board)
        box(2.4, 49, 25.4, 4.8, 7.9, 9.6, power)
        box(3, 49, 35, 3, 7.9, 10, power)
    else:
        box(inset, edge, 9, bw, bh, .8, board)
        px, py = (12.5, 10.4) if u else (w/2-2.25, 28.7)
        a, b = (7.9, 4.5) if u else (4.5, 7.9)
        box(px, py, 9.8, a, b, 8, power)
        box(px+.5, py+.5, 17.8, a-1, b-1, 10, power)
    courtyards = []
    for i, (x, y) in enumerate(pts):
        if i < 2:
            d = 5 if slim else 6
            holes.append((x, y, d+(.6 if side else .8)))
            if side:
                box(2.4, y-3.15, 2, 7.65, 6.3, 3.5, pot)
            else:
                a = 6.3 if slim else 10
                box(x-a/2, y-a/2, 5 if slim else 2.2, a, a, 4 if slim else 6.8, pot)
            disc(x, y, -5 if slim else -11, d, (7 if side else 10) if slim else 13.2, pot)
            if not slim:
                disc(x, y, -13, 10, 10, pot)
            courtyards.append((x, y if slim else y+1.425, 7.2 if slim else 13.5, 7.2 if slim else 13.35))
        else:
            holes.append((x, y, 5.6 if side else 6.6))
            if side:
                box(2.4, y-3.05, 0, 5, 6.1, 12.2, jack)
                disc(x, y, -2, 5, 2, gray)
            else:
                box(x-4.5, y-4.5, 0, 9, 10.5, 9, jack)
                disc(x, y, -4.5, 6, 4.5, gray)
                disc(x, y, -3.3, 8, 1.8, gray)
            disc(x, y, -22, 8, 20 if side else 17.5, plug)
            courtyards.append((x, y if side else y-.7, 6.6 if side else 9.5, 6.6 if side else 13.9))
            for dx in ([-1.9, 1.9] if i == 4 else [0]):
                ly = y+9.4
                holes.append((x+dx, ly, 2.2))
                disc(x+dx, ly, -1.6, 1.8, 2.6 if side else 10.6, led)
    # Rectangular courtyard separation on at least one axis (negative = overlap).
    separations = []
    for i, (x,y,a,b) in enumerate(courtyards):
        for xx,yy,aa,bb in courtyards[:i]:
            separations.append(max(abs(x-xx)-(a+aa)/2, abs(y-yy)-(b+bb)/2))
    controls = min(hypot(x-X,y-Y) - ((5 if slim else 10) if i < 2 else 8)/2
                   - ((5 if slim else 10) if j < 2 else 8)/2
                   for i,(x,y) in enumerate(pts) for j,(X,Y) in enumerate(pts[:i]))
    xc = min(min(x-inset,w-inset-x)-a/2 for x,y,a,b in courtyards)
    yc = min(min(y-edge,h-edge-y)-b/2 for x,y,a,b in courtyards)
    if side:
        xc = min(2.4-1.8, w-2.4-7.65)
    gap = min(separations)
    zmax = max(o[2]+s[2] for o,s,_,_ in shapes)
    report.append(f'{code:3} width {w:5.2f}  x {xc:+5.2f}  y {yc:+5.2f}  pair {gap:+5.2f}  sweep {controls:+5.2f}  mated+bend {zmax:4.1f}')
    if code in ('3P','12','14','4P'):
        assert min(xc-.30, yc-.30, gap-.40, controls-.60) > 0
    if code == '10':
        assert gap < 0
    if slim:
        assert xc < 0
    # OpenSCAD: explicit panel cuts, hardware proxies and mated keepouts.
    def vec(v):
        return '['+','.join(f'{n:.4f}' for n in v)+']'
    lines = ['// AO '+code+' envelope only. X right, Y down, Z into rack.', '$fn=40;']
    for k, (origin, size, color, cyl) in enumerate(shapes):
        x,y,z = origin
        a,b,c = size
        if k == 0:
            lines.append('difference() {')
        shape = (f'translate({vec((x+a/2,y+b/2,z))}) cylinder(d={a},h={c});' if cyl
                 else f'translate({vec(origin)}) cube({vec(size)});')
        lines.append(f'color("{color}") '+shape)
        if k == 0:
            lines.extend(f'translate({vec((x,y,-2))}) cylinder(d={d},h=3);' for x,y,d in holes)
            lines.append('}')
    (OUT/(code+'.scad')).write_text('\n'.join(lines)+'\n')
    left, top = ((24+index*455, 189) if not u else (28, 818+(index-4)*191))
    label(left,top-46 if not u else top+25,code+'   •   '+str(w)+' × '+str(h),18)
    if u:
        label(left,top+57,'Pair gap   '+f'{gap:+.2f} mm')
        label(left,top+84,'Depth   '+str(zmax)+' mm')
    for view, offset in zip(['front','edge','rear'],[290,680,1070] if u else [0,90,370]):
        label(left+offset, top-12, view,13)
        project(shapes, left+offset, top, view, w)
svg.append('</svg>')
(OUT/'views.svg').write_text('\n'.join(svg)+'\n')
print('\n'.join(report))
