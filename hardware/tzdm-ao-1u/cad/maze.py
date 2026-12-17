"""Grid maze finisher for the connections freerouting leaves open (KiCad python; numpy + PIL).

For each net whose copper still falls into more than one island, an A* search on a 0.05 mm grid over the
routing layers F.Cu, In2.Cu and B.Cu (L2 In1.Cu is the AGND plane and never carries tracks) joins the
smallest island to the rest. Obstacles are every other-net item rasterised through KiCad's own
TransformShapeToPolygon, inflated by the pair clearance + half the new track width + a grid margin, so the
result passes DRC by construction; vias also keep the hole-to-hole and pad rules and never land in a pad.
When an island is walled in, the blocking nets of the cheapest path are ripped up and re-joined (bounded).
"""
from heapq import heappop, heappush
from math import hypot

import numpy as np
from PIL import Image, ImageDraw
import pcbnew

import layout as L

RES = 0.05                      # mm per cell
MARGIN = 0.06                   # grid quantisation allowance added to every clearance (mm)
LAYERS = [pcbnew.F_Cu, pcbnew.In2_Cu, pcbnew.B_Cu]
VIA_D, VIA_HOLE = 0.45, 0.20
VIA_COST = 40.0                 # in cells (2 mm)
POWER = {'/AO/AGND', '/AO/VCC', '/AO/VEE', '/AO/POS_RAW', '/AO/NEG_RAW', '/AO/POS_D', '/AO/NEG_D'}


def mm(v):
    return pcbnew.FromMM(float(v))


class Grid:
    def __init__(self, board, net_class):
        self.b = board
        self.net_class = net_class
        (x0, x1), (y0, y1) = L.BOARD_X, L.BOARD_Y
        self.ox, self.oy = L.ORIGIN[0] + x0, L.ORIGIN[1] + y0
        self.w = int(round((x1 - x0) / RES)) + 1
        self.h = int(round((y1 - y0) / RES)) + 1

    def clearance(self, a, b):
        ca, cb = self.net_class(a), self.net_class(b)
        return 0.20 if 'Sense' in (ca, cb) or 'Power' in (ca, cb) else 0.15

    def width(self, net):
        return {'Power': 0.25, 'Sense': 0.15}.get(self.net_class(net), 0.15)

    def to_px(self, v):
        return ((pcbnew.ToMM(v.x) - self.ox) / RES, (pcbnew.ToMM(v.y) - self.oy) / RES)

    def to_board(self, i, j):
        return pcbnew.VECTOR2I(mm(self.ox + i * RES), mm(self.oy + j * RES))

    def draw_poly(self, draw, poly):
        for k in range(poly.OutlineCount()):
            ol = poly.Outline(k)
            pts = [self.to_px(ol.CPoint(n)) for n in range(ol.PointCount())]
            if len(pts) >= 3:
                draw.polygon(pts, fill=1)

    def items(self):
        out = []
        for p in self.b.GetPads():
            out.append(p)
        for t in self.b.GetTracks():
            out.append(t)
        return out

    def mask(self, net, layer, extra, exclude=()):
        """Cells where a track centreline (half width `extra` - clearance part) of `net` may not go."""
        img = Image.new('1', (self.w, self.h), 0)
        d = ImageDraw.Draw(img)
        for it in self.items():
            if it.GetNetname() == net or it.m_Uuid.AsString() in exclude or not it.IsOnLayer(layer):
                continue
            poly = pcbnew.SHAPE_POLY_SET()
            inflate = self.clearance(net, it.GetNetname()) + extra + MARGIN
            it.TransformShapeToPolygon(poly, layer, mm(inflate), mm(0.005), pcbnew.ERROR_OUTSIDE)
            self.draw_poly(d, poly)
        m = np.array(img, dtype=bool)
        # board edge: 0.30 copper-to-edge
        e = int(np.ceil((0.30 + extra + MARGIN) / RES))
        m[:e, :] = m[-e:, :] = True
        m[:, :e] = m[:, -e:] = True
        return m

    def via_mask(self, net, exclude=()):
        """Cells where a via of `net` may not be centred."""
        r = VIA_D / 2
        m = np.zeros((self.h, self.w), dtype=bool)
        for ly in LAYERS:
            m |= self.mask(net, ly, r, exclude)
        img = Image.new('1', (self.w, self.h), 0)
        d = ImageDraw.Draw(img)
        for p in self.b.GetPads():   # no via in or touching any pad, any net; hole rules for drilled pads
            for ly in (pcbnew.F_Cu, pcbnew.B_Cu):
                if p.IsOnLayer(ly):
                    poly = pcbnew.SHAPE_POLY_SET()
                    p.TransformShapeToPolygon(poly, ly, mm(r + 0.05 + MARGIN), mm(0.005), pcbnew.ERROR_OUTSIDE)
                    self.draw_poly(d, poly)
            if p.HasHole():
                cx, cy = self.to_px(p.GetPosition())
                rr = (pcbnew.ToMM(max(p.GetDrillSize().x, p.GetDrillSize().y)) / 2 + VIA_HOLE / 2 + 0.45 + MARGIN) / RES
                d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=1)
        for t in self.b.GetTracks():
            if t.GetClass() == 'PCB_VIA' and t.m_Uuid.AsString() not in exclude:
                cx, cy = self.to_px(t.GetPosition())
                rr = (VIA_HOLE + 0.45 + MARGIN) / RES
                d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=1)
        return m | np.array(img, dtype=bool)

    def copper(self, items, layer):
        img = Image.new('1', (self.w, self.h), 0)
        d = ImageDraw.Draw(img)
        for it in items:
            if it.IsOnLayer(layer):
                poly = pcbnew.SHAPE_POLY_SET()
                it.TransformShapeToPolygon(poly, layer, 0, mm(0.005), pcbnew.ERROR_INSIDE)
                self.draw_poly(d, poly)
        return np.array(img, dtype=bool)


def islands(board, net):
    """Connected copper islands of a net (pads, tracks, vias), by KiCad's own geometric contact test."""
    items = [p for p in board.GetPads() if p.GetNetname() == net]
    items += [t for t in board.GetTracks() if t.GetNetname() == net]
    parent = list(range(len(items)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    layers = [pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu]
    for i, a in enumerate(items):
        for j in range(i + 1, len(items)):
            b = items[j]
            for ly in layers:
                if a.IsOnLayer(ly) and b.IsOnLayer(ly) and \
                        a.GetEffectiveShape(ly).Collide(b.GetEffectiveShape(ly), 0):
                    parent[find(i)] = find(j)
                    break
    groups = {}
    for i, it in enumerate(items):
        groups.setdefault(find(i), []).append(it)
    return sorted(groups.values(), key=lambda g: (len(g), min(pcbnew.ToMM(x.GetPosition().x) for x in g)))


def astar(grid, blocked, via_blocked, src, dst):
    """src/dst: per-layer boolean arrays. Returns a list of (layer_index, i, j) or None."""
    h, w = grid.h, grid.w
    tj, ti = np.nonzero(np.any(np.stack(dst), axis=0))
    if len(ti) == 0:
        return None
    bx0, bx1, by0, by1 = ti.min(), ti.max(), tj.min(), tj.max()

    def heur(i, j):
        dx = max(bx0 - i, 0, i - bx1)
        dy = max(by0 - j, 0, j - by1)
        return max(dx, dy) + 0.4142 * min(dx, dy)
    INF = float('inf')
    cost = np.full((len(LAYERS), h, w), INF, dtype=np.float32)
    prev = {}
    heap = []
    for li in range(len(LAYERS)):
        jj, ii = np.nonzero(src[li] & ~blocked[li])
        for j, i in zip(jj.tolist(), ii.tolist()):
            cost[li, j, i] = 0
            heappush(heap, (heur(i, j), 0.0, li, i, j))
    steps = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
             (1, 1, 1.4142), (1, -1, 1.4142), (-1, 1, 1.4142), (-1, -1, 1.4142)]
    pops = 0
    while heap:
        f, g, li, i, j = heappop(heap)
        if g > cost[li, j, i]:
            continue
        pops += 1
        if pops > 3_000_000:
            return None
        if dst[li][j, i]:
            path = [(li, i, j)]
            while (li, i, j) in prev:
                li, i, j = prev[(li, i, j)]
                path.append((li, i, j))
            return path[::-1]
        for di, dj, c in steps:
            ni, nj = i + di, j + dj
            if 0 <= ni < w and 0 <= nj < h and not blocked[li][nj, ni]:
                ng = g + c
                if ng < cost[li, nj, ni]:
                    cost[li, nj, ni] = ng
                    prev[(li, ni, nj)] = (li, i, j)
                    heappush(heap, (ng + heur(ni, nj), ng, li, ni, nj))
        if not via_blocked[j, i]:
            for nl in range(len(LAYERS)):
                if nl != li and not blocked[nl][j, i]:
                    ng = g + VIA_COST
                    if ng < cost[nl, j, i]:
                        cost[nl, j, i] = ng
                        prev[(nl, i, j)] = (li, i, j)
                        heappush(heap, (ng + heur(i, j), ng, nl, i, j))
    return None


def commit(grid, board, net, path, width):
    """Turn a cell path into straight segments and vias on the board."""
    netinfo = board.FindNet(net)
    added = []
    run = [path[0]]

    def flush(run):
        if len(run) < 2:
            return
        pts = [run[0]]
        for k in range(1, len(run) - 1):
            a, b, c = pts[-1], run[k], run[k + 1]
            d1 = (b[1] - a[1], b[2] - a[2])
            d2 = (c[1] - b[1], c[2] - b[2])
            if d1[0] * d2[1] - d1[1] * d2[0] != 0 or d1[0] * d2[0] + d1[1] * d2[1] < 0:
                pts.append(b)
        pts.append(run[-1])
        for a, b in zip(pts, pts[1:]):
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(grid.to_board(a[1], a[2]))
            t.SetEnd(grid.to_board(b[1], b[2]))
            t.SetWidth(mm(width))
            t.SetLayer(LAYERS[a[0]])
            t.SetNet(netinfo)
            board.Add(t)
            added.append(t)
    for cell in path[1:]:
        if cell[0] != run[-1][0]:
            flush(run)
            v = pcbnew.PCB_VIA(board)
            v.SetPosition(grid.to_board(cell[1], cell[2]))
            v.SetWidth(mm(VIA_D))
            v.SetDrill(mm(VIA_HOLE))
            v.SetNet(netinfo)
            board.Add(v)
            added.append(v)
            run = [cell]
        else:
            run.append(cell)
    flush(run)
    return added


def join(board, grid, net, exclude=()):
    """Join the smallest island of `net` to the others. Returns added items or None."""
    groups = islands(board, net)
    if len(groups) < 2:
        return []
    width = grid.width(net)
    src_items, dst_items = groups[0], [it for g in groups[1:] for it in g]
    blocked = [grid.mask(net, ly, width / 2, exclude) for ly in LAYERS]
    vb = grid.via_mask(net, exclude)
    src = [grid.copper(src_items, ly) for ly in LAYERS]
    dst = [grid.copper(dst_items, ly) for ly in LAYERS]
    path = astar(grid, blocked, vb, src, dst)
    if path is None:
        return None
    return commit(grid, board, net, path, width)


def open_nets(board):
    names = sorted({p.GetNetname() for p in board.GetPads()
                    if p.GetNetname() and not p.GetNetname().startswith('unconnected') and p.GetNetname() != '/AO/AGND'})
    return [n for n in names if len(islands(board, n)) > 1]


def finish(board, net_class, max_rounds=40):
    """Join every open net; when a net is walled in, rip up the other nets along a free path and retry."""
    grid = Grid(board, net_class)
    log = []
    for _ in range(max_rounds):
        nets = open_nets(board)
        if not nets:
            break
        progress = False
        for net in nets:
            while len(islands(board, net)) > 1:
                added = join(board, grid, net)
                if added is None:
                    break
                log.append(('joined', net, len(added)))
                progress = True
        if progress:
            continue
        # rip-up: route the first stuck net ignoring other signal nets, remove what that path crosses
        net = nets[0]
        others = [t for t in board.GetTracks() if t.GetNetname() not in (net,) and not t.IsLocked()
                  and t.GetNetname() not in POWER]
        added = join(board, grid, net, exclude={t.m_Uuid.AsString() for t in others})
        if added is None:
            log.append(('stuck', net, 0))
            break
        victims = set()
        for it in added:
            for ly in LAYERS:
                if not it.IsOnLayer(ly):
                    continue
                for t in others:
                    if t.IsOnLayer(ly) and t.GetEffectiveShape(ly).Collide(
                            it.GetEffectiveShape(ly), mm(grid.clearance(net, t.GetNetname()) + 0.01)):
                        victims.add(t.GetNetname())
        for t in list(board.GetTracks()):
            if t.GetNetname() in victims and not t.IsLocked():
                board.Remove(t)
        log.append(('ripped', net, sorted(victims)))
    return log, open_nets(board)
