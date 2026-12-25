"""Route cad/tzdm-ao-1u.kicad_pcb: planes, scripted critical pre-routes, freerouting bulk, zone fill.

Run with the KiCad python after gen_board.py: /usr/bin/python3 route_board.py [--reroute]

The bulk routing comes from the committed Specctra session route/tzdm-ao-1u.ses, so a normal
build is deterministic. --reroute runs freerouting (single process, -mt 1) on a freshly exported
DSN and replaces the committed session. The DSN is rewritten before routing: the plane layer
(layout.PLANE_LAYER: In1.Cu for the 'a4' routing, In2.Cu for 'a10') becomes a power layer (the continuous
AGND plane, never used for tracks), the power/sense/signal classes
get their widths and clearances, the via becomes 0.45/0.20 and the boundary is pulled in so
freerouting keeps the 0.30 copper-to-edge rule.
"""
from math import cos, pi, sin
from pathlib import Path
import argparse
import fnmatch
import json
import re
import subprocess
import sys
import tempfile
import uuid

import pcbnew

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2] / 'shared/gen')]
import jack_pads  # noqa: E402
import layout as L  # noqa: E402
import maze  # noqa: E402
import silk  # noqa: E402

PCB = L.CAD / 'tzdm-ao-1u.kicad_pcb'
SES = L.CAD / 'route' / L.ROUTINGS[L.ROUTING]['ses']
PLACEMENT = L.CAD / 'placement.json'
LUG_FIX = L.CAD / 'route' / 'lug-correction.json'
JACK_FIX = L.CAD / 'route' / 'jack-correction.json'
FREEROUTING = '/opt/tools/freerouting-2.1.0.jar'
NS = uuid.UUID('6f4b8d0e-2c55-4c41-9a1f-0a0e1a401001')

POWER = ['/AO/AGND', '/AO/VCC', '/AO/VEE', '/AO/POS_RAW', '/AO/NEG_RAW', '/AO/POS_D', '/AO/NEG_D',
         '/AO/POS_SOFT', '/AO/NEG_SOFT']
SENSE = ['/AO/OUT_SENSE', '/AO/OUT_FB', '/AO/OUT_TIP', '/AO/REF*', '/AO/*_SJ', '/AO/*_TIP', '/AO/*_PROT',
         '/AO/*_CLAMP', '/AO/ATTEN_G', '/AO/MANUAL_G', '/AO/ATTEN_W', '/AO/MANUAL_W']
# router width/clearance in um; the DRC minima live in tzdm-ao-1u.kicad_dru
CLASS_RULES = dict(Power=(250, 200), Sense=(150, 200), Signal=(150, 150))
VIA = (450, 200)
EDGE_INSET = 0.15
CU = {'F.Cu': pcbnew.F_Cu, 'In1.Cu': pcbnew.In1_Cu, 'In2.Cu': pcbnew.In2_Cu, 'B.Cu': pcbnew.B_Cu}
PLANE = CU[L.PLANE_LAYER]
INNER = CU[L.INNER_SIGNAL_LAYER]
ROUTE_LAYERS = [pcbnew.F_Cu, INNER, pcbnew.B_Cu]


def mm(v):
    return pcbnew.FromMM(float(v))


def kpt(x, y):
    return pcbnew.VECTOR2I(mm(L.ORIGIN[0] + x), mm(L.ORIGIN[1] + y))


def net_class(name):
    if name in POWER:
        return 'Power'
    if any(fnmatch.fnmatch(name, p) for p in SENSE):
        return 'Sense'
    return 'Signal'


def add_zone(board, layer, net, outline, prio=0, clearance=0.20, thermal=True):
    z = pcbnew.ZONE(board)
    z.SetLayer(layer)
    z.SetNet(board.FindNet(net))
    z.SetAssignedPriority(prio)
    ol = z.Outline()
    ol.NewOutline()
    for x, y in outline:
        ol.Append(kpt(x, y))
    z.SetLocalClearance(mm(clearance))
    z.SetMinThickness(mm(0.20))
    z.SetThermalReliefGap(mm(0.25))
    z.SetThermalReliefSpokeWidth(mm(0.30))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL if thermal else pcbnew.ZONE_CONNECTION_FULL)
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    board.Add(z)
    return z


def board_rect(inset=0.0):
    (x0, x1), (y0, y1) = L.BOARD_X, L.BOARD_Y
    return [(x0 + inset, y0 + inset), (x1 - inset, y0 + inset), (x1 - inset, y1 - inset), (x0 + inset, y1 - inset)]


def add_planes(board):
    # continuous AGND reference under the whole card; no tracks are allowed on it.
    add_zone(board, PLANE, '/AO/AGND', board_rect(0.0), prio=0)


def add_pours(board):
    # Leftovers on the routing layers become AGND copper stitched to the plane by the router's AGND vias.
    for layer in ROUTE_LAYERS:
        add_zone(board, layer, '/AO/AGND', board_rect(0.0), prio=0, clearance=0.25)


def fet_copper(board, margin=0.8):
    """A22: a drain-net pour around each soft-start FET on its own side, above the AGND pour, so the SOT-23 drain
    lead has copper for the 0.7 W, ~20 ms start-up pulse (A20/A15). Full pad connection; it fills only what is free."""
    if not L.ROUTINGS[L.ROUTING].get('soft_start'):
        return []
    out = []
    for ref in ('Q1', 'Q2'):
        fp = board.FindFootprintByReference(ref)
        drain = next(p for p in fp.Pads() if p.GetNumber() == '3')
        layer = pcbnew.B_Cu if fp.IsFlipped() else pcbnew.F_Cu
        bb = fp.GetCourtyard(pcbnew.B_CrtYd if fp.IsFlipped() else pcbnew.F_CrtYd).BBox()
        x0, y0 = pcbnew.ToMM(bb.GetLeft()) - L.ORIGIN[0] - margin, pcbnew.ToMM(bb.GetTop()) - L.ORIGIN[1] - margin
        x1, y1 = pcbnew.ToMM(bb.GetRight()) - L.ORIGIN[0] + margin, pcbnew.ToMM(bb.GetBottom()) - L.ORIGIN[1] + margin
        (bx0, bx1), (by0, by1) = L.BOARD_X, L.BOARD_Y
        x0, y0, x1, y1 = max(x0, bx0), max(y0, by0), min(x1, bx1), min(y1, by1)
        z = add_zone(board, layer, drain.GetNetname(), [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], prio=1,
                     clearance=0.20, thermal=False)
        out.append((ref, drain.GetNetname(), board.GetLayerName(layer), round((x1 - x0) * (y1 - y0), 1)))
        del z
    return out


def _sense(name):
    return net_class(name) == 'Sense'


class Fanout:
    """Scripted short track + via from an SMD pad, placed clear of every other-net item already on the board."""

    VIA_D, VIA_HOLE = VIA[0] / 1000, VIA[1] / 1000

    def __init__(self, board):
        self.b = board
        (x0, x1), (y0, y1) = L.BOARD_X, L.BOARD_Y
        self.box = (x0, y0, x1, y1)
        self.pads = list(board.GetPads())

    @staticmethod
    def _cl(a, b):
        return 0.20 if (_sense(a) or _sense(b) or a in POWER or b in POWER) else 0.15

    def clear(self, net, layers, via=None, seg=None, width=0.30, avoid=()):
        """True when a via (centre) or a track (seg) on `layers` keeps every rule from other-net copper.

        avoid: UUIDs of same-net pads, tracks and vias that must still be kept clear (the other Kelvin leg)."""
        r = self.VIA_D / 2
        if via is not None:
            x, y = pcbnew.ToMM(via.x) - L.ORIGIN[0], pcbnew.ToMM(via.y) - L.ORIGIN[1]
            x0, y0, x1, y1 = self.box
            if min(x - x0, x1 - x, y - y0, y1 - y) < r + 0.30 + 0.05:
                return False
            shape = pcbnew.SHAPE_CIRCLE(via, mm(r))
        else:
            shape = pcbnew.SHAPE_SEGMENT(seg[0], seg[1], mm(width))
        for p in self.pads:
            other = p.GetNetname() != net or p.m_Uuid.AsString() in avoid
            if p.HasHole():
                hole = pcbnew.ToMM(max(p.GetDrillSize().x, p.GetDrillSize().y)) / 2
                if via is not None:
                    d = pcbnew.ToMM((p.GetPosition() - via).EuclideanNorm())
                    if d < hole + self.VIA_HOLE / 2 + 0.45 + 0.05 or (other and d < hole + r + 0.28 + 0.05):
                        return False
                elif other and p.GetEffectiveHoleShape().Collide(shape, mm(0.28 + 0.05)):
                    return False
            if not other:
                continue
            for ly in layers:
                if p.IsOnLayer(ly) and p.GetEffectiveShape(ly).Collide(shape, mm(self._cl(net, p.GetNetname()) + 0.05)):
                    return False
        for t in self.b.GetTracks():
            same = t.GetNetname() == net and t.m_Uuid.AsString() not in avoid
            if t.GetClass() == 'PCB_VIA':
                if via is not None:
                    d = pcbnew.ToMM((t.GetPosition() - via).EuclideanNorm())
                    if d < self.VIA_HOLE + 0.45 + 0.05:
                        return False
                elif not same and shape.Collide(pcbnew.SHAPE_CIRCLE(t.GetPosition(), mm(self.VIA_HOLE / 2)), mm(0.20 + 0.05)):
                    return False
            if same:
                continue
            for ly in layers:
                if t.IsOnLayer(ly) and t.GetEffectiveShape(ly).Collide(shape, mm(self._cl(net, t.GetNetname()) + 0.05)):
                    return False
        return True

    def track(self, net, layer, a, b, width):
        t = pcbnew.PCB_TRACK(self.b)
        t.SetStart(a)
        t.SetEnd(b)
        t.SetWidth(mm(width))
        t.SetLayer(layer)
        t.SetNet(self.b.FindNet(net))
        t.SetLocked(True)
        self.b.Add(t)
        return t

    def via(self, net, pos):
        v = pcbnew.PCB_VIA(self.b)
        v.SetPosition(pos)
        v.SetWidth(mm(self.VIA_D))
        v.SetDrill(mm(self.VIA_HOLE))
        v.SetNet(self.b.FindNet(net))
        v.SetLocked(True)
        self.b.Add(v)
        return v

    def add(self, pad, width=0.30, prefer=None, avoid=()):
        """Track + via from pad; returns (via position, track, via) or None. prefer = (ux, uy) favoured direction."""
        net = pad.GetNetname()
        layer = pcbnew.B_Cu if pad.IsOnLayer(pcbnew.B_Cu) else pcbnew.F_Cu
        c = pad.GetPosition()
        fc = pad.GetParentFootprint().GetPosition()
        bb = pad.GetBoundingBox()
        half = pcbnew.ToMM(max(bb.GetWidth(), bb.GetHeight())) / 2
        r = self.VIA_D / 2
        cands = []
        for k in range(16):
            a = 2 * pi * k / 16
            ux, uy = round(cos(a), 6), round(sin(a), 6)
            out = ux * pcbnew.ToMM(c.x - fc.x) + uy * pcbnew.ToMM(c.y - fc.y)
            pref = prefer is not None and ux * prefer[0] + uy * prefer[1] > 0.7
            for step in range(16):
                d = r + 0.10 + step * 0.10 + (half if step else min(half, 0.6))
                cands.append((d - 0.3 * (out > 0.05) - 0.05 * (k % 4 == 0) - 1.0 * pref, k, d, ux, uy))
        all_cu = ROUTE_LAYERS
        for _, k, d, ux, uy in sorted(cands):
            pos = pcbnew.VECTOR2I(c.x + mm(d * ux), c.y + mm(d * uy))
            if pad.GetEffectiveShape(layer).Collide(pcbnew.SHAPE_CIRCLE(pos, mm(r)), 0):
                continue  # never a via in the pad
            if not self.clear(net, all_cu, via=pos, avoid=avoid):
                continue
            if not self.clear(net, [layer], seg=(c, pos), width=width, avoid=avoid):
                continue
            return pos, self.track(net, layer, c, pos, width), self.via(net, pos)
        return None


def fanout_agnd(board):
    f = Fanout(board)
    net = '/AO/AGND'
    report, failed = [], []
    first = L.ROUTINGS[L.ROUTING].get('agnd_first', ())   # A22: the U5 ground via before its neighbours claim the room
    for fp in sorted(board.GetFootprints(), key=lambda f: (f.GetReference() not in first, f.GetReference())):
        for pad in sorted(fp.Pads(), key=lambda p: p.GetNumber()):
            if pad.GetNetname() != net or pad.HasHole() or not pad.GetNumber():
                continue
            if fp.GetReference() == 'U5' and pad.GetNumber() == '17':
                # exposed pad: tied to the AGND pin 3 inside the footprint, which carries the via
                f.track(net, pcbnew.B_Cu, fp.FindPadByNumber('3').GetPosition(), pad.GetPosition(), 0.25)
                continue
            pos = f.add(pad)
            pos = pos and pos[0]
            (report if pos is not None else failed).append((fp.GetReference(), pad.GetNumber()))
    return report, failed


# Kelvin output: separate drive and sense legs from the J3 tip pad (the only junction of OUT_TIP) to the
# two switch pins, run on the inner routing layer (INNER, beside the AGND plane) along the first clear lane from the bottom edge. (pin, width)
KELVIN = [('4', 0.20), ('9', 0.30)]  # sense leg (left pin) takes the lower lane, drive leg passes above it
LANES = [round(L.BOARD_Y[1] - 0.6 - 0.05 * k, 2) for k in range(0, 360)]  # bottom edge first: least blocking


def kelvin_out_tip(board):
    f = Fanout(board)
    net = '/AO/OUT_TIP'
    u5 = board.FindFootprintByReference('U5')
    tip = board.FindFootprintByReference('J3').FindPadByNumber('T').GetPosition()
    tx, ty = pcbnew.ToMM(tip.x) - L.ORIGIN[0], pcbnew.ToMM(tip.y) - L.ORIGIN[1]
    legs, first = [], []
    for n, (pin, width) in enumerate(KELVIN):
        pad = u5.FindPadByNumber(pin)
        side = 1 if pcbnew.ToMM(pad.GetPosition().x - u5.GetPosition().x) > 0 else -1
        # the second leg's fanout keeps clear of every item of the first leg (its pad, stub, via and lane)
        avoid = {x.m_Uuid.AsString() for x in first}
        got = f.add(pad, width=width, prefer=(side, 0), avoid=avoid)
        assert got is not None, f'Kelvin leg U5.{pin}: no via position'
        via = got[0]
        vx, vy = pcbnew.ToMM(via.x) - L.ORIGIN[0], pcbnew.ToMM(via.y) - L.ORIGIN[1]
        found = None
        for lane in LANES:
            for dx in sorted((k * 0.25 for k in range(-16, 17)), key=lambda v: (abs(v), v)):
                head = [via, kpt(vx + dx, vy + abs(dx)), kpt(vx + dx, lane)]
                # leg 0 meets the tip pad at 45 degrees, leg 1 horizontally: the legs share no copper off the pad
                tail = ([kpt(tx - abs(ty - lane), lane), tip] if n == 0 else
                        [kpt(tx - 3.0 - abs(ty - lane), lane), kpt(tx - 3.0, ty), tip])
                pts = head + tail
                segs = [(a, b) for a, b in zip(pts, pts[1:]) if a != b]
                a, b = segs[-1]
                k = 1.0 - mm(1.4) / max((b - a).EuclideanNorm(), 1)
                segs[-1] = (a, pcbnew.VECTOR2I(int(a.x + (b.x - a.x) * k), int(a.y + (b.y - a.y) * k)))  # pad entry
                if all(f.clear(net, [INNER], seg=sg, width=width, avoid=avoid) for sg in segs):
                    found = pts
                    break
            if found:
                break
        if not found:
            raise SystemExit(f'Kelvin leg U5.{pin}: no clear inner-layer path')
        first += [pad, got[1], got[2]]
        for a, b in zip(found, found[1:]):
            if a != b:
                first.append(f.track(net, INNER, a, b, width))
        legs.append((pin, round(sum(pcbnew.ToMM((b - a).EuclideanNorm()) for a, b in zip(found, found[1:])), 2)))
    return legs


GROUP_EXTRA = [('C3', 'U6', '2')]   # gen_board.GROUP_EXTRA: the REF5050 VIN bulk capacitor
STUB_W = 0.30


def _role(fp):
    return next((f.GetText() for f in fp.GetFields() if f.GetName() == 'Role'), '')


def decoupler_stubs(board):
    """A18 placement groups: a locked straight stub from each decoupler's rail pad to its IC supply pin tip (same
    side), or pin tip -> via -> capacitor pad (capacitor on the other side). Any stub that would break a clearance
    is left to the router and reported."""
    if not L.ROUTINGS[L.ROUTING].get('decouple'):
        return [], []
    f = Fanout(board)
    jobs = []
    for fp in sorted(board.GetFootprints(), key=lambda x: x.GetReference()):
        m = re.fullmatch(r'(U\d) (VCC|VEE) decoupling', _role(fp))
        if fp.GetReference().startswith('C') and m:
            u = board.FindFootprintByReference(m.group(1))
            rail = '/AO/' + m.group(2)
            pin = sorted((p for p in u.Pads() if p.GetNetname() == rail), key=lambda p: p.GetNumber())[0]
            jobs.append((fp, u, pin, rail))
    for ref, uref, num in GROUP_EXTRA:
        u = board.FindFootprintByReference(uref)
        pin = u.FindPadByNumber(num)
        jobs.append((board.FindFootprintByReference(ref), u, pin, pin.GetNetname()))
    done, skipped = [], []
    for fp, u, pin, rail in jobs:
        cpad = next(p for p in fp.Pads() if p.GetNetname() == rail)
        bb = pin.GetBoundingBox()
        P, C = pin.GetPosition(), u.GetPosition()
        if bb.GetWidth() >= bb.GetHeight():
            s = 1 if P.x >= C.x else -1
            o, T = (s, 0), pcbnew.VECTOR2I(P.x + s * bb.GetWidth() // 2, P.y)
        else:
            s = 1 if P.y >= C.y else -1
            o, T = (0, s), pcbnew.VECTOR2I(P.x, P.y + s * bb.GetHeight() // 2)
        R = cpad.GetPosition()
        ic_layer = pcbnew.B_Cu if pin.IsOnLayer(pcbnew.B_Cu) else pcbnew.F_Cu
        cap_layer = pcbnew.B_Cu if cpad.IsOnLayer(pcbnew.B_Cu) else pcbnew.F_Cu
        if ic_layer == cap_layer:
            plan = [(ic_layer, P, T), (ic_layer, T, R)]
            via = None
        else:
            d = mm(0.20 + 0.225 + 0.03)
            via = pcbnew.VECTOR2I(T.x + o[0] * d, T.y + o[1] * d)
            plan = [(ic_layer, P, T), (ic_layer, T, via), (cap_layer, via, R)]
        net = rail
        ok = all(f.clear(net, [ly], seg=(a, b), width=STUB_W) for ly, a, b in plan if a != b)
        if via is not None:
            ok = ok and f.clear(net, ROUTE_LAYERS, via=via)
        if not ok:
            skipped.append(fp.GetReference())
            continue
        for ly, a, b in plan:
            if a != b:
                f.track(net, ly, a, b, STUB_W)
        if via is not None:
            f.via(net, via)
        length = sum(pcbnew.ToMM((b - a).EuclideanNorm()) for _, a, b in plan)
        done.append((fp.GetReference(), f'{u.GetReference()}.{pin.GetNumber()}', round(length, 2), int(via is not None)))
    return done, skipped


# OUT_SENSE: R17.1 (Kelvin sense series resistor at U3) to the switch pin U5.5, pre-routed on the inner routing layer
# along the first clear lane from the top edge, so the sense return crosses the card once beside the AGND plane.
TOP_LANES = [round(L.BOARD_Y[0] + 0.6 + 0.05 * k, 2) for k in range(0, 360)]


def sense_lane(board, net='/AO/OUT_SENSE', ends=(('U5', '5'), ('R17', '1')), width=0.20):
    if not L.ROUTINGS[L.ROUTING].get('sense_lane'):
        return None
    f = Fanout(board)
    vias, mine = [], []
    for ref, num in ends:
        pad = board.FindFootprintByReference(ref).FindPadByNumber(num)
        got = f.add(pad, width=width, prefer=(0, -1))
        assert got is not None, f'{net} {ref}.{num}: no via position'
        vias.append(got[0])
        mine += [got[1], got[2]]
    (ax, ay), (bx, by) = [(pcbnew.ToMM(v.x) - L.ORIGIN[0], pcbnew.ToMM(v.y) - L.ORIGIN[1]) for v in vias]
    for lane in TOP_LANES:
        if lane > min(ay, by):
            break
        sx = 1 if bx > ax else -1
        # 45-degree corners: leave each via straight up, turn onto the lane, drop onto the other via
        da, db = min(ay - lane, abs(bx - ax) / 2), min(by - lane, abs(bx - ax) / 2)
        pts = [vias[0], kpt(ax, lane + da), kpt(ax + sx * da, lane), kpt(bx - sx * db, lane), kpt(bx, lane + db), vias[1]]
        segs = [(a, b) for a, b in zip(pts, pts[1:]) if a != b]
        if all(f.clear(net, [INNER], seg=sg, width=width) for sg in segs):
            for a, b in segs:
                f.track(net, INNER, a, b, width)
            return round(sum(pcbnew.ToMM((b - a).EuclideanNorm()) for a, b in segs), 2), lane
    raise SystemExit(f'{net}: no clear inner-layer lane')


def sw_en_bridge(board, ref='U5', net='/AO/SW_EN', width=0.20):
    """SW_EN joins the switch enable pins on two opposite sides of the TMUX7412 (6/7 and 14/15) around the AGND
    exposed pad. Pre-route: bridge each adjacent pair on its own layer, drop a via just beyond the pair and join the
    two vias straight across under the package on the inner routing layer. Skipped (left to the router) if any
    piece would break a clearance."""
    if not L.ROUTINGS[L.ROUTING].get('sw_en_bridge'):
        return None
    f = Fanout(board)
    u = board.FindFootprintByReference(ref)
    c = u.GetPosition()
    pads = [p for p in u.Pads() if p.GetNetname() == net]
    pairs = {}
    for p in pads:
        d = p.GetPosition() - c
        key = ('x', 1 if d.x > 0 else -1) if abs(d.x) > abs(d.y) else ('y', 1 if d.y > 0 else -1)
        pairs.setdefault(key, []).append(p)
    if len(pairs) != 2 or any(len(v) != 2 for v in pairs.values()):
        return None
    layer = pcbnew.B_Cu if pads[0].IsOnLayer(pcbnew.B_Cu) else pcbnew.F_Cu
    plan, vias = [], []
    for (axis, s), (a, b) in sorted(pairs.items()):
        pa, pb = a.GetPosition(), b.GetPosition()
        mid = pcbnew.VECTOR2I((pa.x + pb.x) // 2, (pa.y + pb.y) // 2)
        bb = a.GetBoundingBox()
        half = (bb.GetWidth() if axis == 'x' else bb.GetHeight()) / 2
        d = int(half + mm(0.20 + 0.225 + 0.05))
        v = pcbnew.VECTOR2I(mid.x + s * d, mid.y) if axis == 'x' else pcbnew.VECTOR2I(mid.x, mid.y + s * d)
        plan += [(layer, pa, pb), (layer, mid, v)]
        vias.append(v)
    plan.append((INNER, vias[0], vias[1]))
    ok = all(f.clear(net, [ly], seg=(a, b), width=width) for ly, a, b in plan) and \
        all(f.clear(net, ROUTE_LAYERS, via=v) for v in vias)
    if not ok:
        return 'skipped'
    for ly, a, b in plan:
        f.track(net, ly, a, b, width)
    for v in vias:
        f.via(net, v)
    return round(sum(pcbnew.ToMM((b - a).EuclideanNorm()) for _, a, b in plan), 2)


def rewrite_dsn(text):
    m = re.search(r'\n    \(class kicad_default(.*?)\n      \(circuit', text, re.S)
    names = re.findall(r'"[^"]*"|\S+', m.group(1))
    groups = {}
    for n in names:
        groups.setdefault(net_class(n.strip('"')), []).append(n)
    via = 'Via[0-3]_%d:%d_um' % VIA
    out = ''
    for c, (w, cl) in CLASS_RULES.items():
        out += (f'\n    (class {c} ' + ' '.join(groups.get(c, [])) +
                f'\n      (circuit (use_via "{via}"))\n      (rule (width {w}) (clearance {cl}))\n    )')
    end = text.index('\n    )', text.index('(rule', m.end())) + 6
    text = text[:m.start()] + out + text[end:]
    text = re.sub(r'\(via "Via\[0-3\]_[^)]*\)', f'(via "{via}")', text, count=1)
    shapes = ''.join(f'\n      (shape (circle {ly} {VIA[0]} 0 0))' for ly in ('F.Cu', 'In1.Cu', 'In2.Cu', 'B.Cu'))
    text = re.sub(r'\(padstack "Via\[0-3\]_\d+:\d+_um"(.*?)\n    \)\n', '', text, flags=re.S)
    text = text.replace('  (library\n', f'  (library\n    (padstack "{via}"{shapes}\n      (attach off)\n    )\n', 1)
    text = re.sub(r'\(rule\s*\(width \d+\)\s*\(clearance \d+\)\s*\(clearance \d+ \(type smd_smd\)\)\s*\)',
                  '(rule (width 150) (clearance 150))', text, count=1)
    ln = re.escape(L.PLANE_LAYER)
    text = re.sub(rf'\(layer {ln}\s*\(type signal\)', f'(layer {L.PLANE_LAYER}\n      (type power)', text, count=1)
    assert f'(layer {L.PLANE_LAYER}\n      (type power)' in text
    # boundary pulled in by EDGE_INSET so router copper keeps the 0.30 edge rule
    (x0, x1), (y0, y1) = L.BOARD_X, L.BOARD_Y
    um = lambda v: round(v * 1000)  # noqa: E731
    X0, X1 = um(L.ORIGIN[0] + x0 + EDGE_INSET), um(L.ORIGIN[0] + x1 - EDGE_INSET)
    Y0, Y1 = -um(L.ORIGIN[1] + y0 + EDGE_INSET), -um(L.ORIGIN[1] + y1 - EDGE_INSET)
    text = re.sub(r'\(boundary\s*\(path pcb 0 [^)]*\)\s*\)',
                  f'(boundary\n      (path pcb 0  {X1} {Y1}  {X0} {Y1}  {X0} {Y0}  {X1} {Y0}  {X1} {Y1})\n    )',
                  text, count=1)
    return text


def export_dsn(board, dsn):
    assert pcbnew.ExportSpecctraDSN(board, str(dsn))
    dsn.write_text(rewrite_dsn(dsn.read_text()))


FR_SETTINGS = ('{"profile": {"allow_telemetry": false, "allow_contact": false}, "gui": {"enabled": false},'
               ' "router": {"max_threads": 1, "optimizer": {"enabled": false, "max_threads": 1}},'
               ' "usage_and_diagnostic_data": {"disable_analytics": true}}')


def freeroute(board, ses_out, seconds, pcb=PCB, keep=None):
    """freerouting 2.1.0 through route/FrDriver.java: one router thread, no telemetry, private settings dir."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        dsn = d / 'in.dsn'
        export_dsn(board, dsn)
        (d / 'freerouting').mkdir()
        (d / 'freerouting' / 'freerouting.json').write_text(FR_SETTINGS)
        subprocess.run(['javac', '-proc:none', '-cp', FREEROUTING, '-d', str(d), str(L.CAD / 'route' / 'FrDriver.java')],
                       check=True, capture_output=True)
        log = d / 'fr.log'
        with open(log, 'w') as fh:
            subprocess.run(['java', f'-Djava.io.tmpdir={d}', f'-Dfr.stop={seconds}', f'-Dfr.best={d / "best.ses"}', '-Xmx3g',
                            '-cp', f'{d}:{FREEROUTING}', 'FrDriver', '-de', str(dsn), '-do', str(d / 'out.ses'),
                            '-mt', '1', '--gui.enabled=false'],
                           cwd=d, stdout=fh, stderr=subprocess.STDOUT, check=True, timeout=seconds + 900)
        passes = re.findall(r'\((\d+) unrouted\)', log.read_text())
        print('freerouting passes, unrouted:', ' '.join(passes))
        ses_out.parent.mkdir(exist_ok=True)
        opens = {}
        for name in ('out.ses', 'best.ses'):
            if (d / name).exists():
                r = subprocess.run([sys.executable, __file__, '--pcb', str(pcb), '--count-open', str(d / name)],
                                   capture_output=True, text=True, check=True)
                opens[name] = int(r.stdout.split()[-1])
        if keep:
            Path(keep).mkdir(parents=True, exist_ok=True)
            for name in ('in.dsn', 'fr.log', 'out.ses', 'best.ses'):
                if (d / name).exists():
                    (Path(keep) / name).write_bytes((d / name).read_bytes())
        pick = min(opens, key=lambda k: (opens[k], k))
        print('open nets after import', opens, '-> using', pick)
        text = (d / pick).read_text()
        ses_out.write_text(re.sub(r'\(session \S+', '(session tzdm-ao-1u.ses', text, count=1))


def stamp_all(board):
    n = 0
    for t in sorted(board.GetTracks(), key=lambda t: (t.GetClass(), t.GetLayer(), t.GetStart().x, t.GetStart().y,
                                                       t.GetEnd().x, t.GetEnd().y, t.GetNetname())):
        n += 1
        t.SetUuid(pcbnew.KIID(str(uuid.uuid5(NS, 'track-%d' % n))))
    for i, z in enumerate(board.Zones()):
        z.SetUuid(pcbnew.KIID(str(uuid.uuid5(NS, 'zone-%d' % i))))
    for d in board.GetDrawings():
        if d.GetClass() == 'PCB_TEXT':
            p = d.GetPosition()
            d.SetUuid(pcbnew.KIID(str(uuid.uuid5(NS, f'text-{d.GetText()}-{d.GetLayer()}-{p.x}-{p.y}'))))


def _trim_overhang(t, items, step=0.02):
    """Pull the free end of track t back to its first contact with other same-net copper, walking in from that
    end; nothing touches the cut part, so connectivity is unchanged. Returns True when the track was cut."""
    def touches(p):
        cap = pcbnew.SHAPE_CIRCLE(p, max(1, t.GetWidth() // 2 - mm(0.01)))
        return any(o.m_Uuid.AsString() != t.m_Uuid.AsString() and o.GetNetCode() == t.GetNetCode() and
                   o.IsOnLayer(t.GetLayer()) and o.GetEffectiveShape(t.GetLayer()).Collide(cap, 0) for o in items)
    for a, b, setter in ((t.GetStart(), t.GetEnd(), t.SetEnd), (t.GetEnd(), t.GetStart(), t.SetStart)):
        if touches(b):
            continue
        n = int(pcbnew.ToMM((b - a).EuclideanNorm()) / step)
        for k in range(1, n):
            f = 1.0 - k / n
            p = pcbnew.VECTOR2I(int(a.x + (b.x - a.x) * f), int(a.y + (b.y - a.y) * f))
            if touches(p):
                setter(p)
                return True
    return False


def remove_covered(board):
    """Drop unlocked router segments lying wholly on a same-net, same-layer, at least as wide segment (a
    session can carry an overlapping partial duplicate; KiCad reports it as a dangling track)."""
    def on(p, s):
        a, b = s.GetStart(), s.GetEnd()
        ab = b - a
        L2 = ab.x * ab.x + ab.y * ab.y
        if L2 == 0:
            return False
        k = ((p.x - a.x) * ab.x + (p.y - a.y) * ab.y) / L2
        if k < -1e-9 or k > 1 + 1e-9:
            return False
        return abs((p.x - a.x) * ab.y - (p.y - a.y) * ab.x) / L2 ** 0.5 <= 1000   # 1 um off the centreline
    tracks = [t for t in board.GetTracks() if t.GetClass() == 'PCB_TRACK']
    gone = set()
    for t in tracks:
        if t.IsLocked():
            continue
        for o in tracks:
            if o is t or o.m_Uuid.AsString() in gone or o.GetNetCode() != t.GetNetCode() or o.GetLayer() != t.GetLayer():
                continue
            if o.GetWidth() >= t.GetWidth() and on(t.GetStart(), o) and on(t.GetEnd(), o):
                gone.add(t.m_Uuid.AsString())
                break
    for t in tracks:
        if t.m_Uuid.AsString() in gone:
            board.Remove(t)
            _REMOVED.append(t)
    return len(gone)


def remove_dangling(board, overlap=False):
    """Drop unlocked track ends that touch nothing (freerouting leftovers), repeatedly.

    overlap: an end also counts as joined when its round cap (half the width, less 0.01) overlaps same-net
    copper; the maze finisher's segments end on its 0.05 grid and join their target by copper overlap."""
    removed = 0
    seen = set()
    for t in list(board.GetTracks()):   # exact duplicates (a segment and its reverse) first
        if t.GetClass() != 'PCB_TRACK':
            continue
        a, b = (t.GetStart().x, t.GetStart().y), (t.GetEnd().x, t.GetEnd().y)
        key = (t.GetLayer(), t.GetNetCode(), min(a, b), max(a, b))
        if key in seen and not t.IsLocked():
            board.Remove(t)
            removed += 1
        seen.add(key)
    removed += remove_covered(board)
    while True:
        items = list(board.GetPads()) + list(board.GetTracks())
        gone = []
        for t in board.GetTracks():
            if t.GetClass() != 'PCB_TRACK' or t.IsLocked():
                continue
            for end in (t.GetStart(), t.GetEnd()):
                hit = False
                tid = t.m_Uuid.AsString()
                for o in items:
                    if o.m_Uuid.AsString() == tid or o.GetNetCode() != t.GetNetCode() or not o.IsOnLayer(t.GetLayer()):
                        continue
                    r = max(1, t.GetWidth() // 2 - mm(0.01)) if overlap else 1
                    if o.GetEffectiveShape(t.GetLayer()).Collide(pcbnew.SHAPE_CIRCLE(end, r), 0):
                        hit = True
                        break
                if not hit:
                    gone.append(t)
                    break
        vias = [v for v in board.GetTracks() if v.GetClass() == 'PCB_VIA' and not v.IsLocked()]
        for v in vias:
            touch = [o for o in items if o.m_Uuid.AsString() != v.m_Uuid.AsString() and o.GetNetCode() == v.GetNetCode() and o.GetClass() != 'PCB_VIA'
                     and any(o.IsOnLayer(ly) and o.GetEffectiveShape(ly).Collide(v.GetEffectiveShape(ly), 0)
                             for ly in ROUTE_LAYERS)]
            if len(touch) < 2 and v.GetNetname() != '/AO/AGND':
                gone.append(v)
        if overlap:   # keep any candidate whose removal would split its net
            cut, trimmed, dead = 0, 0, set()
            for t in gone:
                before = len(maze.islands(board, t.GetNetname()))
                if len(maze.islands(board, t.GetNetname(), skip={t.m_Uuid.AsString()})) > before:
                    if t.GetClass() == 'PCB_TRACK':   # a bridge with an overhanging free end; test against live copper only
                        live = [o for o in items if o.m_Uuid.AsString() not in dead]
                        if _trim_overhang(t, live):
                            trimmed += 1
                    continue
                dead.add(t.m_Uuid.AsString())
                board.Remove(t)
                cut += 1
            if not cut and not trimmed:
                return removed
            removed += cut
            continue
        if not gone:
            return removed
        for t in gone:
            board.Remove(t)
        removed += len(gone)


def _via_layers(board, via):
    """Copper layers on which a via meets a same-net track end, pad or filled zone; fewer than two = dangling."""
    pos, r, net = via.GetPosition(), via.GetWidth(pcbnew.F_Cu) // 2, via.GetNetCode()
    layers = set()
    for t in board.GetTracks():
        if t.GetClass() == 'PCB_TRACK' and t.GetNetCode() == net and \
                min((t.GetStart() - pos).EuclideanNorm(), (t.GetEnd() - pos).EuclideanNorm()) <= r:
            layers.add(t.GetLayer())
    for p in board.GetPads():
        if p.GetNetCode() == net and p.HitTest(pos):
            layers.update(ly for ly in p.GetLayerSet().CuStack() if via.IsOnLayer(ly))
    for z in board.Zones():
        if z.GetNetCode() == net and z.IsFilled():
            layers.update(ly for ly in z.GetLayerSet().CuStack() if via.IsOnLayer(ly) and z.HitTestFilledArea(ly, pos, r))
    return layers


def remove_spurs(board):
    """A22: spurs the negotiated finisher leaves with a free end (KiCad reports them as dangling tracks or vias): an
    unlocked track with a dangling end, or an unlocked via that meets copper on one layer only.
    Each is removed only when its net stays one island without it (track/pad islands) and KiCad's connectivity,
    zones included, reports no new unconnected item, repeatedly, so whole spurs go. Run after the zone fill, so zone
    contacts count."""
    gone = []
    for _ in range(20):
        board.BuildConnectivity()
        conn = board.GetConnectivity()
        cands = []
        for t in board.GetTracks():
            if t.IsLocked():
                continue
            if t.GetClass() == 'PCB_TRACK' and conn.TestTrackEndpointDangling(t, False):
                cands.append(t)
            elif t.GetClass() == 'PCB_VIA' and len(_via_layers(board, t)) <= 1:
                cands.append(t)
        changed = False
        for t in sorted(cands, key=lambda t: (t.GetNetname(), t.GetClass(), t.GetStart().x, t.GetStart().y)):
            net = t.GetNetname()
            before = len(maze.islands(board, net))
            board.BuildConnectivity()
            open_before = board.GetConnectivity().GetUnconnectedCount(False)
            board.Remove(t)
            board.BuildConnectivity()
            if (len(maze.islands(board, net)) > before
                    or board.GetConnectivity().GetUnconnectedCount(False) > open_before):
                board.Add(t)
                continue
            _REMOVED.append(t)
            gone.append((net, t.GetClass()[4:].lower(), round(pcbnew.ToMM(t.GetLength()), 3)))
            changed = True
        if not changed:
            break
    return gone


U2_VEE_STUB = [(0.0, 0.0), (0.0, 0.81), (0.9, 1.71), (0.9, 3.66), (0.15, 4.41), (0.025, 4.8125)]   # from U2.11, B.Cu
U2_AGND_LOOP = [(0.0, 0.0), (0.0, -1.09), (-1.15, -1.09), (-1.3, -0.94), (-1.3, 0.0)]           # from U2.10 to U2.12


def u2_vee_stub(board):
    """A22: C12 decouples U2.11 directly. U2.11 faces C12.2 (4.8 mm below) across the RV1 pins; the only corridor is
    the RV1.2-RV1.3 gap, which U2.10's own AGND fanout via blocks. So after routing: U2.10 joins U2.12's AGND via
    through the TSSOP body (on B, clear of U2.11's pad), its fanout via goes, U2.11's routed exit under the body to
    its F via is removed (U2.11 then reaches VEE through C12), and a locked 0.25 mm B stub runs U2.11 -> RV1 gap -> C12.2.
    Every geometric assumption is checked; the build stops if the placement no longer matches."""
    fp = board.FindFootprintByReference
    pads = {(r, n): p for r in ('U2', 'C12') for p in fp(r).Pads() for n in [p.GetNumber()]}
    p10, p11, p12, c2 = pads[('U2', '10')], pads[('U2', '11')], pads[('U2', '12')], pads[('C12', '2')]
    at = lambda p: (pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y))   # noqa: E731
    (x10, y10), (x11, y11), (x12, y12), (xc, yc) = at(p10), at(p11), at(p12), at(c2)
    if not (abs(x10 - x11 - 0.65) < 1e-3 and abs(x11 - x12 - 0.65) < 1e-3 and abs(y10 - y11) < 1e-3 and abs(y12 - y11) < 1e-3 and fp('U2').IsFlipped()
            and fp('C12').IsFlipped() and abs(xc - x11 - 0.025) < 1e-3 and abs(yc - y11 - 4.8125) < 1e-3
            and p11.GetNetname() == c2.GetNetname() == '/AO/VEE' and p10.GetNetname() == p12.GetNetname() == '/AO/AGND'):
        raise SystemExit('u2_vee_stub: U2/C12 placement changed; re-derive the stub')
    gone = []
    # U2.10's fanout via and its stub
    for t in list(board.GetTracks()):
        if t.GetNetname() != '/AO/AGND':
            continue
        if t.GetClass() == 'PCB_VIA' and abs(pcbnew.ToMM(t.GetPosition().x) - x10) < 1e-3 and \
                0 < pcbnew.ToMM(t.GetPosition().y) - y10 < 1.5:
            gone.append(t)
    assert len(gone) == 1, gone
    via = gone[0].GetPosition()
    gone += [t for t in board.GetTracks() if t.GetClass() == 'PCB_TRACK' and t.GetNetname() == '/AO/AGND'
             and via in (t.GetStart(), t.GetEnd())]
    # U2.11's routed exit under the TSSOP body to its F via (the via and the F side stay)
    inside = lambda v: -0.45 <= pcbnew.ToMM(v.x) - x11 <= 1.75 and -1.6 <= pcbnew.ToMM(v.y) - y11 <= 0.01  # noqa: E731
    chain = [t for t in board.GetTracks() if t.GetClass() == 'PCB_TRACK' and t.GetNetname() == '/AO/VEE'
             and t.GetLayer() == pcbnew.B_Cu and inside(t.GetStart()) and inside(t.GetEnd())]
    assert len(chain) == 3, [(pcbnew.ToMM(t.GetStart().x), pcbnew.ToMM(t.GetStart().y)) for t in chain]
    gone += chain
    for t in gone:
        board.Remove(t)
        _REMOVED.append(t)
    added = []
    for net, (ox, oy), pts in (('/AO/VEE', (x11, y11), U2_VEE_STUB), ('/AO/AGND', (x10, y10), U2_AGND_LOOP)):
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(pcbnew.VECTOR2I(mm(ox + ax), mm(oy + ay)))
            t.SetEnd(pcbnew.VECTOR2I(mm(ox + bx), mm(oy + by)))
            t.SetWidth(mm(0.25))
            t.SetLayer(pcbnew.B_Cu)
            t.SetNet(board.FindNet(net))
            t.SetLocked(True)
            board.Add(t)
            added.append(t)
    return dict(removed=[(t.GetNetname(), t.GetClass()[4:].lower()) for t in gone], added=len(added),
                vee_stub_mm=round(sum(pcbnew.ToMM(t.GetLength()) for t in added[:len(U2_VEE_STUB) - 1]), 2))


def remove_conflicts(board):
    """Drop unlocked router track segments that cross other-net copper within the class clearance (a stale
    best-snapshot can hold one); the maze finisher then re-joins what they leave open."""
    items = [t for t in board.GetTracks()] + list(board.GetPads())
    cut = []
    for t in board.GetTracks():
        if t.GetClass() != 'PCB_TRACK' or t.IsLocked():
            continue
        ly, bb = t.GetLayer(), t.GetBoundingBox()
        bb.Inflate(mm(0.5))
        for o in items:
            if o.GetNetCode() == t.GetNetCode() or not o.IsOnLayer(ly) or not bb.Intersects(o.GetBoundingBox()):
                continue
            clr = 0.20 if 'Signal' not in (net_class(t.GetNetname()), net_class(o.GetNetname())) else 0.15
            if o.GetEffectiveShape(ly).Collide(t.GetEffectiveShape(ly), mm(clr - 0.005)):
                cut.append(t)
                break
    for t in cut:
        board.Remove(t)
        _REMOVED.append(t)
    return [t.GetNetname() for t in cut]


def correct_lugs(board):
    """Move the potentiometer lugs from their place in the routing session to the real one. U2, D2 and R23 make room (0.2 from
    courtyard to lug), and route/lug-correction.json replaces the tracks and vias in the way."""
    fix = json.loads(LUG_FIX.read_text())
    lugs = 0
    for fp in board.GetFootprints():
        if fp.GetFPID().GetUniStringLibItemName() != L.POT_FP:
            continue
        for p in fp.Pads():
            if p.GetNumber() in '45':
                at = p.GetFPRelativePosition()
                p.SetFPRelativePosition(pcbnew.VECTOR2I(mm(L.LUG_X) * (1 if at.x > 0 else -1), at.y))
                p.SetSize(pcbnew.VECTOR2I(mm(L.LUG_W), p.GetSize().y))
                lugs += 1
    assert lugs == 4, lugs
    shift_parts(board, fix)
    return dict(replace_tracks(board, fix, LUG_FIX), moved=sorted(fix['shift']))


def correct_jacks(board):
    """Move the jack pads from their place in the routing session to the real one. R7, R16, R33 and C26 make room (0.55 from
    courtyard to pad), and route/jack-correction.json replaces the tracks and vias in the way."""
    jack_pads.correct(board)
    fix = json.loads(JACK_FIX.read_text())
    shift_parts(board, fix)
    return dict(replace_tracks(board, fix, JACK_FIX), moved=sorted(fix['shift']))


def shift_parts(board, fix):
    places = json.loads(PLACEMENT.read_text())
    for ref, (dx, dy) in fix['shift'].items():
        fp = board.FindFootprintByReference(ref)
        fp.Move(pcbnew.VECTOR2I(mm(dx), mm(dy)))
        places[ref]['x'] = round(pcbnew.ToMM(fp.GetPosition().x) - L.ORIGIN[0], 3)
        places[ref]['y'] = round(pcbnew.ToMM(fp.GetPosition().y) - L.ORIGIN[1], 3)
    PLACEMENT.write_text(json.dumps(places, indent=1, sort_keys=True) + '\n')


def replace_tracks(board, fix, path):
    at = lambda v: (round(pcbnew.ToMM(v.x), 4), round(pcbnew.ToMM(v.y), 4))   # noqa: E731
    have = {}
    for t in board.GetTracks():
        if t.GetClass() == 'PCB_VIA':
            key = (t.GetNetname(), 'via', *at(t.GetPosition()))
        else:
            a, b = sorted((at(t.GetStart()), at(t.GetEnd())))
            key = (t.GetNetname(), board.GetLayerName(t.GetLayer()), round(pcbnew.ToMM(t.GetWidth()), 4), *a, *b)
        have[key] = t
    for row in fix['remove']:
        t = have.get(tuple(row))
        if t is None:
            raise SystemExit(f'{row} is not on the board; the routing changed, derive route/{path.name} again')
        board.Remove(t)
        _REMOVED.append(t)
    for net, kind, *v in fix['add']:
        if kind == 'via':
            t = pcbnew.PCB_VIA(board)
            t.SetPosition(pcbnew.VECTOR2I(mm(v[0]), mm(v[1])))
            t.SetWidth(mm(0.45))
            t.SetDrill(mm(0.20))
        else:
            t = pcbnew.PCB_TRACK(board)
            t.SetWidth(mm(v[0]))
            t.SetStart(pcbnew.VECTOR2I(mm(v[1]), mm(v[2])))
            t.SetEnd(pcbnew.VECTOR2I(mm(v[3]), mm(v[4])))
            t.SetLayer(board.GetLayerID(kind))
        t.SetNet(board.FindNet(net))
        board.Add(t)
    return dict(removed=len(fix['remove']), added=len(fix['add']))


_REMOVED = []   # removed items stay referenced: letting SWIG collect them crashes later board calls


HOLE_TO_HOLE = 0.45     # JLC hole-to-hole minimum (tzdm-ao-1u.kicad_dru); the Specctra via clearance does not enforce it


def _drills(board, skip=None):
    sid = skip.m_Uuid.AsString() if skip is not None else None
    out = [(t.GetPosition(), pcbnew.ToMM(t.GetDrillValue()) / 2, t) for t in board.GetTracks()
           if t.GetClass() == 'PCB_VIA' and t.m_Uuid.AsString() != sid]
    return out + [(p.GetPosition(), pcbnew.ToMM(max(p.GetDrillSize().x, p.GetDrillSize().y)) / 2, p)
                  for p in board.GetPads() if p.HasHole()]


def _legal_move(board, via, to):
    """True when `via` moved to `to` (dragging its track ends) keeps hole-to-hole and every other-net clearance."""
    c = via.GetPosition()
    r = pcbnew.ToMM(via.GetDrillValue()) / 2
    if any(pcbnew.ToMM((to - q).EuclideanNorm()) - r - rq < HOLE_TO_HOLE + 0.005 for q, rq, _ in _drills(board, via)):
        return False
    net = via.GetNetname()
    shapes = [(ly, pcbnew.SHAPE_CIRCLE(to, mm(VIA[0] / 2000))) for ly in ROUTE_LAYERS]
    for t in board.GetTracks():
        if t.GetClass() == 'PCB_TRACK' and t.GetNetname() == net and c in (t.GetStart(), t.GetEnd()):
            a, b = (to, t.GetEnd()) if t.GetStart() == c else (t.GetStart(), to)
            shapes.append((t.GetLayer(), pcbnew.SHAPE_SEGMENT(a, b, t.GetWidth())))
    others = [x for x in list(board.GetTracks()) + list(board.GetPads()) if x.GetNetname() != net]
    for ly, sh in shapes:
        for o in others:
            cl = Fanout._cl(net, o.GetNetname())
            if o.IsOnLayer(ly) and o.GetEffectiveShape(ly).Collide(sh, mm(cl + 0.005)):
                return False
    return True


def fix_hole_to_hole(board):
    """Where two drills sit closer than HOLE_TO_HOLE, move one unlocked router via (dragging the track ends on it)
    the shortest legal distance: hole-to-hole and every other-net clearance must hold after the move."""
    moved = []
    while True:
        holes = _drills(board)
        bad = next(((a, b) for i, (pa, ra, a) in enumerate(holes) for pb, rb, b in holes[i + 1:]
                    if pcbnew.ToMM((pa - pb).EuclideanNorm()) - ra - rb < HOLE_TO_HOLE), None)
        if bad is None:
            return moved
        best = None
        for v in bad:
            if v.GetClass() != 'PCB_VIA' or v.IsLocked():
                continue
            c = v.GetPosition()
            for step in range(1, 31):
                d = 0.01 * step
                for k in range(16):
                    to = pcbnew.VECTOR2I(c.x + mm(d * cos(2 * pi * k / 16)), c.y + mm(d * sin(2 * pi * k / 16)))
                    if (best is None or d < best[0]) and _legal_move(board, v, to):
                        best = (d, v, to)
                        break
                if best is not None and best[0] <= d:
                    break
        assert best is not None, f'hole-to-hole: no legal via move for {[x.GetNetname() for x in bad]}'
        _, v, to = best
        c = v.GetPosition()
        for t in board.GetTracks():
            if t.GetClass() == 'PCB_TRACK' and t.GetNetCode() == v.GetNetCode():
                if t.GetStart() == c:
                    t.SetStart(to)
                if t.GetEnd() == c:
                    t.SetEnd(to)
        v.SetPosition(to)
        moved.append((v.GetNetname(), round(best[0], 2)))


def import_ses(board, ses):
    """Import a Specctra session; a routing with ses_layers replays it with those wire layers renamed."""
    remap = L.ROUTINGS[L.ROUTING].get('ses_layers')
    if not remap:
        return pcbnew.ImportSpecctraSES(board, str(ses))
    text = Path(ses).read_text()
    text = re.sub(r'\(path (\S+)', lambda m: f'(path {remap.get(m.group(1), m.group(1))}', text)
    with tempfile.TemporaryDirectory() as d:
        mapped = Path(d) / Path(ses).name
        mapped.write_text(text)
        return pcbnew.ImportSpecctraSES(board, str(mapped))


def prepare(board):
    add_planes(board)
    stubs, skipped = decoupler_stubs(board)
    bridge = sw_en_bridge(board)
    kel = kelvin_out_tip(board)
    lane = sense_lane(board)
    done, failed = fanout_agnd(board)
    assert not failed, failed
    if stubs or skipped or lane:
        print(f'decoupler stubs (cap, pin, mm, vias) {stubs}; left to the router {skipped}; OUT_SENSE lane {lane}; '
              f'SW_EN bridge {bridge}')
    return kel, done


def count_open(pcb, ses):
    board = pcbnew.LoadBoard(pcb)
    prepare(board)
    assert import_ses(board, ses)
    fix_hole_to_hole(board)
    remove_dangling(board)
    return len(maze.open_nets(board))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--reroute', action='store_true', help='run freerouting and replace route/tzdm-ao-1u.ses')
    ap.add_argument('--pcb', default=str(PCB))
    ap.add_argument('--ses', default=str(SES))
    ap.add_argument('--seconds', type=int, default=1800, help='freerouting stop time when it has not finished')
    ap.add_argument('--count-open', help=argparse.SUPPRESS)
    ap.add_argument('--dsn', help='only write the rewritten DSN here (router experiments)')
    ap.add_argument('--keep', help='with --reroute: keep the DSN, router log and both sessions in this directory')
    a = ap.parse_args()
    if a.count_open:
        print(count_open(a.pcb, a.count_open))
        return
    board = pcbnew.LoadBoard(a.pcb)
    assert not any(t for t in board.GetTracks()), 'route_board.py expects the placed, unrouted board'
    kel, done = prepare(board)
    print(f'Kelvin legs (pin, mm) {kel}; AGND fanout {len(done)} vias')
    if a.dsn:
        export_dsn(board, Path(a.dsn))
        return
    if a.reroute:
        assert not L.ROUTINGS[L.ROUTING].get('ses_layers'), f'{L.ROUTING} replays another routing\'s session'
        freeroute(board, Path(a.ses), a.seconds, a.pcb, a.keep)
    assert import_ses(board, a.ses)
    print('hole-to-hole vias nudged', fix_hole_to_hole(board))
    print('conflicting segments removed', remove_conflicts(board))
    print('dangling removed', remove_dangling(board))
    log, left = maze.finish(board, net_class, negotiated=L.ROUTINGS[L.ROUTING].get('negotiated', False))
    print('maze finisher', log)
    assert not left, f'still open: {left}'
    if L.ROUTINGS[L.ROUTING].get('negotiated'):
        print('dangling removed after the finisher', remove_dangling(board, overlap=True))   # stubs of partly ripped nets
        assert not maze.open_nets(board), maze.open_nets(board)
    print('FET drain copper', fet_copper(board))
    add_pours(board)
    print('silk', {k: v for k, v in silk.finish(board).items() if k != 'shown'})
    stamp_all(board)
    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())
    if L.ROUTINGS[L.ROUTING].get('soft_start'):
        cut = remove_spurs(board)
        print('finisher spurs removed', cut)
        if cut:
            filler.Fill(board.Zones())
    if L.ROUTINGS[L.ROUTING].get('u2_vee_stub'):
        print('U2/C12 VEE stub', u2_vee_stub(board))
        filler.Fill(board.Zones())
    print('potentiometer lugs corrected', correct_lugs(board))
    print('jack pads corrected', correct_jacks(board))
    filler.Fill(board.Zones())
    pro = Path(a.pcb).with_suffix('.kicad_pro')
    keep = pro.read_bytes() if pro.exists() else None   # SaveBoard rewrites the shared-generator-owned project
    pcbnew.SaveBoard(a.pcb, board)
    if keep is not None:
        pro.write_bytes(keep)
    tracks = [t for t in board.GetTracks() if t.GetClass() == 'PCB_TRACK']
    vias = [t for t in board.GetTracks() if t.GetClass() == 'PCB_VIA']
    print(f'routed: {len(tracks)} track segments, {sum(t.GetLength() for t in tracks) / 1e6:.1f} mm, {len(vias)} vias')


if __name__ == '__main__':
    main()
