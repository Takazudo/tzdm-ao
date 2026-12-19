"""Routed copper path from a decoupling capacitor to the IC supply pin it serves, for any AO board.

Run with KiCad's Python from the repository root:

    /usr/bin/python3 hardware/shared/test/routed_paths.py BOARD.kicad_pcb [--json OUT.json]

A path follows only tracks, arcs and vias of the pads' net, never zone fill: the explicit supply route that
carries the high-frequency current loop. Nodes are track ends, via centres and pads. Two items join where an
end lies inside a pad or via on a shared copper layer, or on another track's centreline within half its width
(T-junction). Each decoupler is a capacitor whose schematic `Role` field reads "<IC> VCC|VEE decoupling"; it is
paired with that IC's pin on the same rail (the closest by path when the IC has two). Reported per decoupler: path length
(mm), layer changes (vias) and the straight pad-to-pin distance. Also C3 (REF5050 input bulk) to U6.2.
Lengths in mm.
"""
from __future__ import annotations

import argparse
import heapq
import json
import math
import re
import sys
from pathlib import Path

import pcbnew

RAILS = ('/AO/VCC', '/AO/VEE')
AGND = '/AO/AGND'
EXTRA = [('C3', 'U6', '2')]  # REF5050 VIN bulk capacitor (REF5050AIDGKR pin 2 = VIN)


def mm(v):
    return pcbnew.ToMM(v)


def pt(p):
    return (mm(p.x), mm(p.y))


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def on_segment(p, a, b, tol):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return dist(p, a) <= tol, 0.0
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2))
    q = (ax + t * dx, ay + t * dy)
    return dist(p, q) <= tol, t


class Graph:
    def __init__(self, board, net):
        self.adj: dict = {}
        self.tracks = []  # (start, end, layer, width_mm)
        self.vias = []  # (centre, radius_mm, layer set)
        self.pads = {}  # (ref, num) -> pad
        for t in board.GetTracks():
            if t.GetNetname() != net:
                continue
            if t.Type() == pcbnew.PCB_VIA_T:
                layers = {lid for lid in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu)
                          if t.IsOnLayer(lid)}
                self.vias.append((pt(t.GetPosition()), mm(t.GetWidth(pcbnew.F_Cu)) / 2, layers, t))
            else:
                length = mm(t.GetLength())
                a, b = pt(t.GetStart()), pt(t.GetEnd())
                self.tracks.append((a, b, t.GetLayer(), mm(t.GetWidth()), length))
        for fp in board.GetFootprints():
            for p in fp.Pads():
                if p.GetNetname() == net:
                    self.pads[(fp.GetReference(), p.GetNumber())] = p
        # nodes: ('t', i, 0|1) track ends, ('v', i), ('p', ref, num)
        for i, (a, b, layer, w, length) in enumerate(self.tracks):
            self.edge(('t', i, 0), ('t', i, 1), length, 0)
        for i, (a, b, layer, w, _) in enumerate(self.tracks):
            for end, p in ((0, a), (1, b)):
                node = ('t', i, end)
                for j, (c, r, layers, _) in enumerate(self.vias):
                    if layer in layers and dist(p, c) <= r + 1e-3:
                        self.edge(node, ('v', j), 0, 0)
                for key, pad in self.pads.items():
                    if pad.IsOnLayer(layer) and pad.HitTest(pcbnew.VECTOR2I(pcbnew.FromMM(p[0]), pcbnew.FromMM(p[1]))):
                        self.edge(node, ('p',) + key, dist(p, pt(pad.GetPosition())), 0)
                for k, (c, d, layer2, w2, length2) in enumerate(self.tracks):
                    if k == i or layer2 != layer:
                        continue
                    hit, t = on_segment(p, c, d, w2 / 2 + 1e-3)
                    if hit:
                        # join at the projection: split the other track's length
                        self.edge(node, ('t', k, 0), t * length2, 0)
                        self.edge(node, ('t', k, 1), (1 - t) * length2, 0)
        for j, (c, r, layers, via) in enumerate(self.vias):
            for key, pad in self.pads.items():
                if pad.HitTest(pcbnew.VECTOR2I(pcbnew.FromMM(c[0]), pcbnew.FromMM(c[1]))):
                    self.edge(('v', j), ('p',) + key, dist(c, pt(pad.GetPosition())), 0)
            self.via_nodes = None

    def edge(self, a, b, w, vias):
        self.adj.setdefault(a, []).append((b, w))
        self.adj.setdefault(b, []).append((a, w))

    def shortest(self, src, dst):
        """Shortest path length and number of vias traversed (layer changes)."""
        best = {src: (0.0, 0)}
        heap = [(0.0, 0, src)]
        while heap:
            d, nv, node = heapq.heappop(heap)
            if node == dst:
                return d, nv
            if best.get(node, (math.inf,))[0] < d:
                continue
            for nxt, w in self.adj.get(node, ()):
                n2 = nv + (1 if nxt[0] == 'v' and node[0] != 'v' else 0)
                if d + w < best.get(nxt, (math.inf,))[0]:
                    best[nxt] = (d + w, n2)
                    heapq.heappush(heap, (d + w, n2, nxt))
        return None, None


def decouplers(board):
    out = []
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        role = next((f.GetText() for f in fp.GetFields() if f.GetName() == 'Role'), '')
        m = re.fullmatch(r'(U\d+) (VCC|VEE) decoupling', role)
        if not ref.startswith('C') or not m:
            continue
        nets = {p.GetNumber(): p.GetNetname() for p in fp.Pads()}
        rail = [(n, net) for n, net in nets.items() if net == f'/AO/{m.group(2)}']
        if len(rail) != 1 or AGND not in nets.values():
            raise SystemExit(f'{ref}: role {role!r} but pads {nets}')
        out.append((ref, rail[0][0], rail[0][1], m.group(1)))
    return sorted(out, key=lambda r: int(r[0][1:]))


def supply_pins(board, net, ic):
    pins = [(ic, p.GetNumber(), p) for p in board.FindFootprintByReference(ic).Pads() if p.GetNetname() == net]
    if not pins:
        raise SystemExit(f'{ic} has no pin on {net}')
    return pins


def measure(path):
    board = pcbnew.LoadBoard(str(path))
    graphs = {}
    rows = []
    for ref, pad, net, ic in decouplers(board):
        g = graphs.setdefault(net, Graph(board, net))
        cpad = g.pads[(ref, pad)]
        best = None
        for uref, upin, upad in supply_pins(board, net, ic):
            length, vias = g.shortest(('p', ref, pad), ('p', uref, upin))
            straight = dist(pt(cpad.GetPosition()), pt(upad.GetPosition()))
            cand = (length if length is not None else math.inf, straight, uref, upin, vias)
            if best is None or cand[:2] < best[:2]:
                best = cand
        length, straight, uref, upin, vias = best
        rows.append({'cap': ref, 'cap_pad': pad, 'net': net, 'ic_pin': f'{uref}.{upin}',
                     'routed_mm': None if length == math.inf else round(length, 2), 'vias': vias,
                     'straight_mm': round(straight, 2), 'cap_side': 'top' if cpad.IsOnLayer(pcbnew.F_Cu) else 'bottom'})
    extra = []
    for ref, uref, upin in EXTRA:
        fp = board.FindFootprintByReference(ref)
        if fp is None:
            continue
        for p in fp.Pads():
            u = board.FindFootprintByReference(uref).FindPadByNumber(upin)
            if p.GetNetname() and p.GetNetname() == u.GetNetname():
                g = graphs.setdefault(p.GetNetname(), Graph(board, p.GetNetname()))
                length, vias = g.shortest(('p', ref, p.GetNumber()), ('p', uref, upin))
                extra.append({'cap': ref, 'cap_pad': p.GetNumber(), 'net': p.GetNetname(), 'ic_pin': f'{uref}.{upin}',
                              'routed_mm': None if length is None else round(length, 2), 'vias': vias,
                              'straight_mm': round(dist(pt(p.GetPosition()), pt(u.GetPosition())), 2)})
    routed = [r['routed_mm'] for r in rows if r['routed_mm'] is not None]
    summary = {'decouplers': len(rows), 'routed': len(routed),
               'mean_routed_mm': round(sum(routed) / len(routed), 2) if routed else None,
               'within_2_1_mm': sum(1 for v in routed if v <= 2.1), 'within_5_mm': sum(1 for v in routed if v <= 5.0),
               'unrouted_or_plane_only': [r['cap'] for r in rows if r['routed_mm'] is None]}
    return {'board': str(path), 'method': 'shortest track/via path on the rail net, zone fill excluded',
            'decouplers': rows, 'extra': extra, 'summary': summary}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('board')
    ap.add_argument('--json')
    a = ap.parse_args()
    result = measure(Path(a.board))
    text = json.dumps(result, indent=1) + '\n'
    if a.json:
        Path(a.json).write_text(text)
    for r in result['decouplers'] + result['extra']:
        print(f"{r['cap']}.{r['cap_pad']} -> {r['ic_pin']:7} {r['net']:9} routed {r['routed_mm']} mm, vias {r['vias']}, "
              f"straight {r['straight_mm']} mm")
    print(json.dumps(result['summary']))


if __name__ == '__main__':
    sys.exit(main())
