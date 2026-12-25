"""Generate cad/tzdm-ao-1u.kicad_pcb deterministically (placement only, no routing).

Run with the KiCad python: /usr/bin/python3 gen_board.py [--netlist NET.xml]
Without --netlist the KiCad XML netlist is exported from the project schematic with
kicad-cli into a temporary directory. Every fitted symbol becomes exactly one
footprint with its schematic UUID path, value, footprint ID and pad nets.
"""
from math import hypot
from pathlib import Path
import argparse
import json
import re
import subprocess
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET

import pcbnew

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2] / 'shared/gen')]
import jack_pads  # noqa: E402
import layout as L  # noqa: E402
import silk  # noqa: E402
from kicad_helpers import stamp  # noqa: E402

PROJECT = L.CAD / 'tzdm-ao-1u.kicad_pro'
SCH = L.CAD / 'tzdm-ao-1u.kicad_sch'
PCB = L.CAD / 'tzdm-ao-1u.kicad_pcb'
PLACEMENT = L.CAD / 'placement.json'
NS = uuid.UUID('6f4b8d0e-2c55-4c41-9a1f-0a0e1a401000')

POWER = {'/AO/AGND', '/AO/VCC', '/AO/VEE', '/AO/POS_RAW', '/AO/NEG_RAW', '/AO/POS_D', '/AO/NEG_D',
         '/AO/POS_SOFT', '/AO/NEG_SOFT'}
SENSE_PATTERNS = ['/AO/OUT_SENSE', '/AO/OUT_FB', '/AO/OUT_TIP', '/AO/REF*', '/AO/*_SJ', '/AO/*_TIP',
                  '/AO/*_PROT', '/AO/*_CLAMP', '/AO/ATTEN_G', '/AO/MANUAL_G', '/AO/ATTEN_W', '/AO/MANUAL_W']
SS_SIDES = ('B', 'F')  # A22: the power entry may use the front strips above and below J4
GATE_REACH = 4.5       # A22: soft-start gate-network part centre within this of its target pin (mm)
SMT_GAP = 0.30          # courtyard-to-courtyard (routing channels between parts)
THT_RELIEF = 0.60       # rear keepout radius beyond a front THT pad (lead tail, fillet, assembler access)
GRID = 0.25
DEBUG = None
REFINE_SWEEPS = 4
PINOUT_SLACK = 0.15     # J4 pinout silk window margin per side beyond the text box (silk grid is 0.25)
WINDOW = 3.0            # refinement search radius around the current position (mm)
FRONT_COST = 1.0        # mm of wirelength a part must save to sit on the front (panel side) instead of the rear
# IC packing targets per width: input/reference op-amp behind the jacks, the switch between the jacks and
# ATTEN, the summer between the pots, the output/light op-amp and the comparator next to OUT, the reference by J4.
ANCHORS = {12: {'U5': (24.25, 16.0), 'U1': (20.5, 22.0), 'U2': (36.0, 22.0), 'U3': (48.0, 16.5),
                'U4': (52.0, 25.0), 'U6': (44.0, 12.5)},
           14: {'U5': (20.5, 16.0), 'U1': (11.5, 19.8), 'U2': (37.6, 23.0), 'U3': (57.0, 15.0),
                'U4': (57.5, 25.5), 'U6': (29.5, 11.5)}}
POWER_ENTRY = [('D2', ('J4', '/AO/NEG_RAW')), ('D1', ('J4', '/AO/POS_RAW')), ('R2', ('D2', '/AO/NEG_D')),
               ('R1', ('D1', '/AO/POS_D')), ('C2', ('R2', '/AO/VEE')), ('C1', ('R1', '/AO/VCC'))]
# A22 (issue #57): the A20 soft-start FET sits between its SS14 diode and its fusible resistor, and each gate network
# (hold, Miller, series, pull-on, divider) is placed and locked at its FET's gate pin straight after the chain.
POWER_ENTRY_SS = [('D2', ('J4', '/AO/NEG_RAW')), ('D1', ('J4', '/AO/POS_RAW')), ('Q2', ('D2', '/AO/NEG_D')),
                  ('Q1', ('D1', '/AO/POS_D')), ('R2', ('Q2', '/AO/NEG_SOFT')), ('R1', ('Q1', '/AO/POS_SOFT')),
                  ('C2', ('R2', '/AO/VEE')), ('C1', ('R1', '/AO/VCC'))]
SOFT_START = [('C27', ('Q1', '1')), ('C28', ('Q1', '1')), ('R31', ('C28', '2')), ('R32', ('Q1', '1')),
              ('R33', ('Q1', '1')), ('C29', ('Q2', '1')), ('C30', ('Q2', '1')), ('R34', ('C30', '2')),
              ('R35', ('Q2', '1')), ('R36', ('Q2', '1'))]
# Summing-junction networks, compensation caps and the Kelvin sense parts, each with the IC pins it serves.
CRITICAL = [
    ('RN2', [('U2', '2'), ('U2', '13')]), ('RN3', [('U2', '9')]),
    ('C23', [('U2', '1'), ('U2', '2')]), ('C24', [('U2', '8'), ('U2', '9')]), ('C25', [('U2', '13'), ('U2', '14')]),
    ('RN1', [('U1', '13'), ('U1', '14')]), ('C26', [('U1', '13'), ('U1', '14')]),
    ('R17', [('U3', '2')]), ('C6', [('U3', '1'), ('U3', '2')]), ('R18', [('U3', '1'), ('U3', '2')]),
]


_IO = []
_KEEP = []


def load_fp(name):
    """FootprintLoad through one retained plugin (pcbnew.FootprintLoad drops its plugin between calls)."""
    if not _IO:
        _IO.append(pcbnew.PCB_IO_KICAD_SEXPR())
    fp = _IO[0].FootprintLoad(str(L.LIB), name)
    if name == L.POT_FP:
        for p in fp.Pads():
            if p.GetNumber() in '45':
                at = p.GetFPRelativePosition()
                assert abs(at.x) == mm(L.LUG_X), at
                p.SetFPRelativePosition(pcbnew.VECTOR2I(mm(L.LUG_X_SESSION) * (1 if at.x > 0 else -1), at.y))
                p.SetSize(pcbnew.VECTOR2I(mm(L.LUG_W_SESSION), p.GetSize().y))
    if name == jack_pads.FP:
        jack_pads.change(fp, to_session=True)
    return fp


def mm(v):
    return pcbnew.FromMM(float(v))


def kpt(x, y):
    return pcbnew.VECTOR2I(mm(L.ORIGIN[0] + x), mm(L.ORIGIN[1] + y))


def export_netlist(out):
    subprocess.run(['kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadxml', '-o', str(out), str(SCH)],
                   check=True, capture_output=True)


def read_netlist(path):
    root = ET.parse(path).getroot()
    comps = {}
    for c in root.find('components'):
        fields = {f.get('name'): (f.text or '') for f in c.iter('field')}
        sheet = c.find('sheetpath').get('tstamps')
        stamps = c.findtext('tstamps').split()
        comps[c.get('ref')] = dict(value=c.findtext('value'), footprint=c.findtext('footprint'),
                                   path=sheet + stamps[0], sheetname=c.find('sheetpath').get('names'),
                                   sheetfile=fields.get('Sheetfile', ''), role=fields.get('Role', ''), fields=fields,
                                   dnp=any(p.get('name') == 'dnp' for p in c.iter('property')),
                                   excluded=any(p.get('name') == 'exclude_from_board' for p in c.iter('property')))
    nets = {}
    for n in root.find('nets'):
        for node in n:
            nets[(node.get('ref'), node.get('pin'))] = n.get('name')
    return comps, nets


def local_bbox(board, name, deg, back, cache={}):
    """Courtyard bbox (mm) of a footprint placed at the origin, from KiCad's own geometry."""
    key = (name, deg, back)
    if key not in cache:
        fp = load_fp(name)
        if not _KEEP:
            _KEEP.append(pcbnew.BOARD())
        _KEEP[0].Add(fp)
        fp.SetPosition(pcbnew.VECTOR2I(0, 0))
        if back:
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        fp.SetOrientationDegrees(deg)
        fp.BuildCourtyardCaches()
        bb = fp.GetCourtyard(pcbnew.B_CrtYd if back else pcbnew.F_CrtYd).BBox()
        pads = [(p.GetNumber(), pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y),
                 max(pcbnew.ToMM(p.GetSize(pcbnew.F_Cu).x), pcbnew.ToMM(p.GetSize(pcbnew.F_Cu).y)))
                for p in fp.Pads()]
        cache[key] = ((pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop()),
                       pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom())), pads)
    return cache[key]


def pad_rects(name, deg, back, cache={}):
    """Copper pad rectangles (num, cx, cy, half-w, half-h) of a footprint at the origin; rotations are multiples of 90."""
    key = (name, deg, back)
    if key not in cache:
        fp = load_fp(name)
        if not _KEEP:
            _KEEP.append(pcbnew.BOARD())
        _KEEP[0].Add(fp)
        fp.SetPosition(pcbnew.VECTOR2I(0, 0))
        if back:
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        fp.SetOrientationDegrees(deg)
        out = []
        for p in fp.Pads():
            if not p.GetNumber():
                continue
            bb = p.GetBoundingBox()
            out.append((p.GetNumber(), pcbnew.ToMM(bb.GetCenter().x), pcbnew.ToMM(bb.GetCenter().y),
                        pcbnew.ToMM(bb.GetWidth()) / 2, pcbnew.ToMM(bb.GetHeight()) / 2))
        cache[key] = out
    return cache[key]


def seg_rect_gap(a, b, r):
    """Smallest distance between segment a-b and rectangle r = (cx, cy, hw, hh), sampled every 0.02 mm."""
    n = max(1, int(hypot(b[0] - a[0], b[1] - a[1]) / 0.02))
    best = 1e9
    for k in range(n + 1):
        x, y = a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n
        best = min(best, hypot(max(abs(x - r[0]) - r[2], 0), max(abs(y - r[1]) - r[3], 0)))
    return best


# A18 decoupler groups: each 100 nF capacitor serves one IC supply pin; C3 is the REF5050 VIN bulk capacitor.
STUB_W = 0.30           # scripted supply stub width (power class minimum 0.25)
STUB_CLEAR = 0.20 + STUB_W / 2 + 0.02   # power-class clearance from the stub centreline to other-net copper
VIA_R = 0.225
GROUP_EXTRA = [('C3', 'U6', '2')]
# REF5050 output network, placed and locked right after the groups: C5 (output), R6 (damping), C4 (noise reduction)
REF_GROUP = [('C5', ('U6', '6')), ('R6', ('U6', '6')), ('C4', ('U6', '5'))]


def pin_axis(pin, ic_xy):
    """Outward unit vector and pin tip of an IC pad rect (cx, cy, hw, hh) away from the IC centre."""
    _, cx, cy, hw, hh = pin
    if hw >= hh:
        s = 1 if cx >= ic_xy[0] else -1
        return (s, 0), (cx + s * hw, cy)
    s = 1 if cy >= ic_xy[1] else -1
    return (0, s), (cx, cy + s * hh)


def plan(board, comps, nets):
    """Deterministic placement plan: fixed panel parts, then greedy rear packing by connectivity."""
    placed = {}
    for ref, s in L.STATIONS.items():
        placed[ref] = dict(x=s['x'], y=s['y'], rot=s['rot'], side='F')
    for ref, s in L.LEDS.items():
        placed[ref] = dict(x=s['x'], y=s['y'], rot=s['rot'], side='F')
    placed['J4'] = dict(x=L.J4['x'], y=L.J4['y'], rot=L.J4['rot'], side='B')

    def geom(ref):
        p = placed[ref]
        bbox, pads = local_bbox(board, L.footprint_name(comps[ref]['footprint']), p['rot'], p['side'] == 'B')
        rect = (p['x'] + bbox[0], p['y'] + bbox[1], p['x'] + bbox[2], p['y'] + bbox[3])
        return rect, [(n, p['x'] + x, p['y'] + y, d) for n, x, y, d in pads]

    lo_x, hi_x = L.BOARD_X[0] + L.EDGE_ALLOW, L.BOARD_X[1] - L.EDGE_ALLOW
    lo_y, hi_y = L.BOARD_Y[0] + L.EDGE_ALLOW, L.BOARD_Y[1] - L.EDGE_ALLOW
    rear_rects = [geom('J4')[0]]
    tht_keep = []
    for ref in list(L.STATIONS):
        for n, x, y, d in geom(ref)[1]:
            tht_keep.append((x, y, d / 2 + THT_RELIEF))
    front_rects = [geom(r)[0] for r in placed if placed[r]['side'] == 'F']
    for n, x, y, d in geom('J4')[1]:
        tht_keep.append((x, y, d / 2 + THT_RELIEF))

    pad_pos = {}
    for ref in placed:
        for n, x, y, d in geom(ref)[1]:
            pad_pos[(ref, n)] = (x, y)

    smt = sorted(r for r in comps if r not in placed)
    ic_order = ['U5', 'U1', 'U2', 'U3', 'U4', 'U6']
    rest = [r for r in smt if r not in ic_order]

    def target(ref):
        role = comps[ref]['role']
        m = re.match(r'(U\d) (VCC|VEE) (decoupling|local)', role)
        if m and m.group(1) in placed:
            u, rail = m.group(1), '/AO/' + m.group(2)
            pins = [pad_pos[k] for k, net in nets.items() if k[0] == u and net == rail and k in pad_pos]
            if pins:
                return pins[0], 3.0
        pts = []
        for (r, pin), net in nets.items():
            if r != ref or net in POWER or net.startswith('unconnected'):
                continue
            for (r2, p2), n2 in nets.items():
                if n2 == net and r2 != ref and (r2, p2) in pad_pos:
                    pts.append(pad_pos[(r2, p2)])
        if not pts:
            for (r, pin), net in nets.items():
                if r == ref and net in ('/AO/POS_RAW', '/AO/NEG_RAW', '/AO/POS_D', '/AO/NEG_D'):
                    pts.append(pad_pos[('J4', '2')])
        if not pts:
            return ((lo_x + hi_x) / 2, (lo_y + hi_y) / 2), 0.0
        return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)), 0.0

    def links(ref):
        mine = {net for (r, _), net in nets.items() if r == ref and net not in POWER}
        return sum(1 for (r, _), net in nets.items() if r in placed and net in mine)

    anchors = L.ROUTINGS[L.ROUTING].get('anchors', ANCHORS[L.HP])
    power_entry = POWER_ENTRY_SS if L.ROUTINGS[L.ROUTING].get('soft_start') else POWER_ENTRY
    soft_start = SOFT_START if L.ROUTINGS[L.ROUTING].get('soft_start') else []
    critical = CRITICAL + L.ROUTINGS[L.ROUTING].get('extra_critical', [])

    front_keep = [(x, y, d / 2 + THT_RELIEF) for n, x, y, d in geom('J4')[1]]
    for ref in L.LEDS:
        r = geom(ref)[0]
        # light column above each LED stays clear of other front parts
        front_rects.append((r[0] - 0.4, r[1] - 0.4, r[2] + 0.4, r[3] + 0.4))

    def put(ref, tgt, rots, sides=('B', 'F'), maxdist=None, skip=0, defer=False):
        """Place ref at the nearest legal grid point to tgt. With maxdist, give up (return False) beyond it; skip
        passes over that many legal spots first (cluster search). defer (leftover parts only, with late_place): a
        part with no spot is placed after the refinement instead of stopping the run."""
        name = L.footprint_name(comps[ref]['footprint'])
        tx, ty = tgt
        nx = int((hi_x - lo_x) / GRID) + 1
        ny = int((hi_y - lo_y) / GRID) + 1
        cands = sorted((hypot(lo_x + i * GRID - tx, lo_y + j * GRID - ty), lo_x + i * GRID, lo_y + j * GRID)
                       for i in range(nx) for j in range(ny))
        for side in sides:
            rects = rear_rects if side == 'B' else front_rects
            keep = tht_keep if side == 'B' else front_keep
            best = None
            for dist, x, y in cands:
                if maxdist is not None and dist > maxdist:
                    break
                for rot in rots:
                    bbox, pads = local_bbox(board, name, rot, side == 'B')
                    rect = (x + bbox[0], y + bbox[1], x + bbox[2], y + bbox[3])
                    if rect[0] < lo_x or rect[2] > hi_x or rect[1] < lo_y or rect[3] > hi_y:
                        continue
                    if any(L.rect_gap(rect, o) < SMT_GAP for o in rects):
                        continue
                    if any(hypot(max(rect[0] - cx, 0, cx - rect[2]), max(rect[1] - cy, 0, cy - rect[3])) < r
                           for cx, cy, r in keep):
                        continue
                    if skip:
                        skip -= 1
                        continue
                    best = (dist, x, y, rot, rect, pads)
                    break
                if best:
                    break
            if best:
                _, x, y, rot, rect, pads = best
                placed[ref] = dict(x=round(x, 3), y=round(y, 3), rot=rot, side=side)
                rects.append(rect)
                rect_of[ref] = (side, rect)
                for n, px, py, d in pads:
                    pad_pos[(ref, n)] = (x + px, y + py)
                return True
        if maxdist is not None:
            return False
        if defer and L.ROUTINGS[L.ROUTING].get('late_place'):
            print(f'{ref}: no position in the greedy pass; placed after the refinement')
            late.append((ref, tgt, rots, sides))
            return
        if DEBUG:
            Path(DEBUG).write_text(json.dumps(dict(placed=placed, rear=rear_rects, front=front_rects, keep=tht_keep)))
        raise SystemExit(f'no position for {ref}')

    rect_of = {}
    late = []
    base = {'B': list(rear_rects), 'F': list(front_rects)}
    for ref in ic_order:
        put(ref, anchors[ref], L.ROUTINGS[L.ROUTING].get('ic_rot', {}).get(ref, (0, 90, 180, 270)))
    for ref, pin in L.ROUTINGS[L.ROUTING].get('gnd_via', ()):
        # A22: keep both sides clear at the AGND fanout via just beyond this pin tip (route_board.fanout_agnd)
        up = placed[ref]
        rp = {n: (up['x'] + x, up['y'] + y, hw, hh)
              for n, x, y, hw, hh in pad_rects(L.footprint_name(comps[ref]['footprint']), up['rot'], up['side'] == 'B')}
        (o, T) = pin_axis((pin,) + rp[pin], (up['x'], up['y']))
        v = (T[0] + o[0] * (VIA_R + 0.10), T[1] + o[1] * (VIA_R + 0.10))
        for rects, sd in ((rear_rects, 'B'), (front_rects, 'F')):
            blk = stub_blocks([(v, v)])
            rects.extend(blk)
            base[sd].extend(blk)

    def place_critical():
        # precision parts hug the IC pins they load before anything else claims the space
        for ref, pins in critical:
            pts = [pad_pos[p] for p in pins]
            rest.remove(ref)
            put(ref, (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)), (0, 90, 180, 270))
    # a rear silk window for the J4 pinout, as close to J4 as the ICs leave room: no courtyard may cover it
    win = pinout_window(board, rear_rects + [r for s2, r in rect_of.values() if s2 == 'B'], tht_keep,
                        lo_x, hi_x, lo_y, hi_y)
    rear_rects.append(win)
    base['B'].append(win)

    def place_power():
        # power entry chain beside J4: polarity diodes, (A22) soft-start FETs, fusible resistors, bulk capacitors,
        # each on its upstream pad
        def snapshot():
            return dict(placed), dict(pad_pos), dict(rect_of), list(rear_rects), list(front_rects)

        def restore(state):
            for d, v in zip((placed, pad_pos, rect_of), state[:3]):
                d.clear()
                d.update(v)
            rear_rects[:], front_rects[:] = state[3], state[4]

        for ref, (src, net) in power_entry:
            pin = sorted(k for k, n in nets.items() if k[0] == src and n == net)[0]
            rest.remove(ref)
            if ref not in ('Q1', 'Q2') or not soft_start:
                put(ref, pad_pos[pin], (0, 90, 180, 270), sides=SS_SIDES if soft_start else ('B',))
                continue
            # the FET's gate network lands within GATE_REACH of its targets, or the FET takes its next legal spot
            group = [r for r, p in soft_start if p[0] == ref]
            group_parts = [(r, p) for r, p in soft_start if p[0] == ref or p[0] in group]
            before = snapshot()
            sx, sy = pad_pos[pin]
            spots = sorted((hypot(i * 0.5, j * 0.5), sx + i * 0.5, sy + j * 0.5)
                           for i in range(-80, 81) for j in range(-30, 31))
            for k, (_, x, y) in enumerate(spots):
                # the FET and its whole network share one side; the front is the fallback at each spot
                if put(ref, (x, y), (0, 90, 180, 270), sides=SS_SIDES, maxdist=0.3) and all(
                        put(r, pad_pos[p], (0, 90, 180, 270), sides=(placed[ref]['side'],), maxdist=GATE_REACH)
                        for r, p in group_parts):
                    break
                restore(before)
            else:
                if DEBUG:
                    Path(DEBUG).write_text(json.dumps(dict(placed=placed, rear=rear_rects, front=front_rects, keep=tht_keep)))
                raise SystemExit(f'{ref}: no spot with its gate network within {GATE_REACH} mm')
            for r, _ in group_parts:
                rest.remove(r)
            print(f'{ref} at ({placed[ref]["x"]}, {placed[ref]["y"]}), {k} spots skipped; gate network at ' +
                  ', '.join(f'{r} ({placed[r]["x"]}, {placed[r]["y"]})' for r, _ in group_parts))

    if L.ROUTINGS[L.ROUTING].get('power_first'):
        place_power()
    n_rear, n_front = len(rear_rects), len(front_rects)
    grouped = place_decouplers(board, comps, nets, placed, pad_pos, rect_of, rear_rects, front_rects, tht_keep,
                               front_keep, rest, lo_x, hi_x, lo_y, hi_y)
    if L.ROUTINGS[L.ROUTING].get('ref_group'):
        # the REF5050 output network stays at U6 (its output capacitor belongs at the device), ahead of the parts
        # the decoupler groups would otherwise push it behind
        for ref, pin in REF_GROUP:
            rest.remove(ref)
            put(ref, pad_pos[pin], (0, 90, 180, 270))
            grouped.append(ref)
    if L.ROUTINGS[L.ROUTING].get('sw_en_bridge'):
        # keep both sides clear at the two vias of route_board.sw_en_bridge (U5 SW_EN pins 6/7 and 14/15)
        up = placed['U5']
        rp = {n: (up['x'] + x, up['y'] + y, hw, hh)
              for n, x, y, hw, hh in pad_rects(L.footprint_name(comps['U5']['footprint']), up['rot'], up['side'] == 'B')}
        for a, b in (('6', '7'), ('14', '15')):
            mx, my = (rp[a][0] + rp[b][0]) / 2, (rp[a][1] + rp[b][1]) / 2
            dx, dy = mx - up['x'], my - up['y']
            if abs(dx) > abs(dy):
                v = (mx + (1 if dx > 0 else -1) * (rp[a][2] + 0.475), my)
            else:
                v = (mx, my + (1 if dy > 0 else -1) * (rp[a][3] + 0.475))
            for rects in (rear_rects, front_rects):
                rects.extend(stub_blocks([(v, v)]))
    # the refinement checks legality against `base`: it must see the stub and via keepouts too
    base['B'].extend(rear_rects[n_rear:])
    base['F'].extend(front_rects[n_front:])
    if L.ROUTINGS[L.ROUTING]['critical_first']:
        place_critical()
    if not L.ROUTINGS[L.ROUTING].get('power_first'):
        place_power()
    if not L.ROUTINGS[L.ROUTING]['critical_first']:
        place_critical()
    if L.ROUTINGS[L.ROUTING].get('big_early'):
        # A22: the rear-only, fixed-rotation test pads first, then the large leftovers
        for ref in sorted((r for r in rest if r.startswith('TP')), key=lambda r: int(r[2:])):
            rest.remove(ref)
            put(ref, target(ref)[0], (0,), sides=('B',), defer=True)
        # the large leftovers (SOD-123 bridges and the like) before the small ones, so the 0603s fill the gaps
        def big(ref):
            b, _ = local_bbox(board, L.footprint_name(comps[ref]['footprint']), 0, True)
            return (b[2] - b[0]) * (b[3] - b[1])
        for ref in sorted((r for r in rest if big(r) > 9 and not r.startswith('TP')
                           and not re.match(r'U\d (VCC|VEE) (decoupling|local)', comps[r]['role'])),
                          key=lambda r: (-round(big(r), 1), -links(r), r)):
            rest.remove(ref)
            put(ref, target(ref)[0], (0, 90, 180, 270), defer=True)
    # local decoupling next: 100 nF first, then 1 uF, each at its IC supply pin
    decs = sorted((r for r in rest if re.match(r'U\d (VCC|VEE) (decoupling|local)', comps[r]['role'])),
                  key=lambda r: ('local' in comps[r]['role'], int(r[1:])))
    for ref in decs:
        rest.remove(ref)
        put(ref, target(ref)[0], (0, 90, 180, 270), defer=True)
    for ref in sorted((r for r in rest if r.startswith('TP')), key=lambda r: int(r[2:])):
        rest.remove(ref)
        put(ref, target(ref)[0], (0,), sides=('B',), defer=True)

    def area(ref):
        b, _ = local_bbox(board, L.footprint_name(comps[ref]['footprint']), 0, True)
        return round((b[2] - b[0]) * (b[3] - b[1]), 1)
    while rest:
        rest.sort(key=lambda r: (-area(r) if area(r) > 9 else 0, -links(r), r))
        ref = rest.pop(0)
        tgt, _ = target(ref)
        put(ref, tgt, (0, 90, 180, 270), defer=True)
    locked = (set(ic_order) | {r for r, _ in critical} | {r for r, _ in power_entry} | {r for r, _ in soft_start}
              | set(grouped))
    is_legal = lambda ref, side, rect: legal(rect, side, rect_of, base, ref, tht_keep, front_keep,  # noqa: E731
                                             lo_x, hi_x, lo_y, hi_y)
    refine(placed, rect_of, base, pad_pos, comps, nets, locked, is_legal)
    for window, sweeps in L.ROUTINGS[L.ROUTING].get('wide_refine', ()):
        refine(placed, rect_of, base, pad_pos, comps, nets, locked, is_legal, sweeps=sweeps, window=window)
    if late:
        # the refinement pulls parts onto their nets and opens gaps the greedy pass could not see
        for ref, tgt, rots, sides in late:
            spot = late_spot(board, L.footprint_name(comps[ref]['footprint']), ref, tgt, rots, sides, is_legal,
                             lo_x, hi_x, lo_y, hi_y)
            if spot is None:
                if DEBUG:
                    Path(DEBUG).write_text(json.dumps(dict(placed=placed, rear=rear_rects, front=front_rects, keep=tht_keep)))
                raise SystemExit(f'no position for {ref}, also after the refinement')
            side, rot, x, y, rect, pads = spot
            placed[ref] = dict(x=x, y=y, rot=rot, side=side)
            rect_of[ref] = (side, rect)
            for n, px, py, d in pads:
                pad_pos[(ref, n)] = (x + px, y + py)
            print(f'{ref}: late placement {side} ({x}, {y}) rot {rot}')
        refine(placed, rect_of, base, pad_pos, comps, nets, locked, is_legal, sweeps=1, window=WINDOW)
    if DEBUG:
        Path(DEBUG).write_text(json.dumps(dict(placed=placed, rear=rear_rects, front=front_rects, keep=tht_keep)))
    front_rects = base['F'] + [r for s2, r in rect_of.values() if s2 == 'F']
    return placed, front_rects


def late_spot(board, name, ref, tgt, rots, sides, is_legal, lo_x, hi_x, lo_y, hi_y):
    """Nearest legal (side, rot, x, y, rect, pads) to tgt against the refined placement, on the part's allowed sides
    in order at each point."""
    cands = sorted((hypot(lo_x + i * GRID - tgt[0], lo_y + j * GRID - tgt[1]), lo_x + i * GRID, lo_y + j * GRID)
                   for i in range(int((hi_x - lo_x) / GRID) + 1) for j in range(int((hi_y - lo_y) / GRID) + 1))
    for _, x, y in cands:
        x, y = round(x, 3), round(y, 3)
        for side in sides:
            for rot in rots:
                bbox, pads = local_bbox(board, name, rot, side == 'B')
                rect = (x + bbox[0], y + bbox[1], x + bbox[2], y + bbox[3])
                if is_legal(ref, side, rect):
                    return side, rot, x, y, rect, pads
    return None


def place_decouplers(board, comps, nets, placed, pad_pos, rect_of, rear_rects, front_rects, tht_keep, front_keep,
                     rest, lo_x, hi_x, lo_y, hi_y):
    """A18 placement groups: each 100 nF decoupler (and C3) at the legal spot with the shortest scripted stub to its
    IC supply pin. 'group': same side as the IC, rail pad facing the pin tip, straight stub clear of the IC's other
    pins. 'under': opposite side, joined through one via just beyond the pin tip. Returns the placed references."""
    mode = L.ROUTINGS[L.ROUTING].get('decouple')
    if not mode:
        return []
    jobs = []
    for ref in sorted(comps, key=lambda r: int(r[1:]) if r[1:].isdigit() else 0):
        m = re.fullmatch(r'(U\d) (VCC|VEE) decoupling', comps[ref]['role'])
        if ref.startswith('C') and m:
            rail = '/AO/' + m.group(2)
            pins = sorted(k[1] for k, n in nets.items() if k[0] == m.group(1) and n == rail)
            jobs.append((ref, m.group(1), pins[0], rail))
    for ref, u, pin in GROUP_EXTRA:
        jobs.append((ref, u, pin, nets[(u, pin)]))
    done = []
    for ref, u, pin, rail in jobs:
        up = placed[u]
        ic_pads = {n: (n, up['x'] + x, up['y'] + y, hw, hh)
                   for n, x, y, hw, hh in pad_rects(L.footprint_name(comps[u]['footprint']), up['rot'], up['side'] == 'B')}
        P = ic_pads[pin]
        o, T = pin_axis(P, (up['x'], up['y']))
        others = [r for n, r in ic_pads.items() if nets.get((u, n)) != rail]
        other = 'under' if mode == 'group' else 'group'
        # within 4 mm in the chosen arrangement, then the other one, then both within 6 mm
        for how, reach in ((mode, 80), (other, 80), (mode, 120), (other, 120)):
            best = group_spot(board, comps, nets, ref, rail, how, up, P, T, o, others, rear_rects, front_rects,
                              tht_keep, front_keep, lo_x, hi_x, lo_y, hi_y, reach)
            if best:
                break
        if best is None:
            print(f'decoupler group: no stub position for {ref} at {u}.{pin}; left to the general placer')
            continue
        cost, rot, x, y, rect, side, path, V = best
        rects = rear_rects if side == 'B' else front_rects
        rects.extend(stub_blocks(path))
        if V is not None:   # the via also blocks the IC side
            (rear_rects if side == 'F' else front_rects).extend(stub_blocks([(V, V)]))
        name = L.footprint_name(comps[ref]['footprint'])
        placed[ref] = dict(x=x, y=y, rot=rot, side=side)
        rects.append(rect)
        rect_of[ref] = (side, rect)
        _, pads = local_bbox(board, name, rot, side == 'B')
        for n, px, py, d in pads:
            pad_pos[(ref, n)] = (x + px, y + py)
        rest.remove(ref)
        done.append(ref)
        print(f'decoupler group {ref} -> {u}.{pin} ({how}, {side}): stub {cost:.2f} mm')
    return done


def group_spot(board, comps, nets, ref, rail, how, up, P, T, o, others, rear_rects, front_rects, tht_keep, front_keep,
               lo_x, hi_x, lo_y, hi_y, reach=80):
    side = up['side'] if how == 'group' else ('F' if up['side'] == 'B' else 'B')
    V = (T[0] + o[0] * (0.20 + VIA_R + 0.03), T[1] + o[1] * (0.20 + VIA_R + 0.03)) if how == 'under' else None
    name = L.footprint_name(comps[ref]['footprint'])
    rects = rear_rects if side == 'B' else front_rects
    keep = tht_keep if side == 'B' else front_keep
    cands = []
    for rot in (0, 90, 180, 270):
        bbox, _ = local_bbox(board, name, rot, side == 'B')
        pads = pad_rects(name, rot, side == 'B')
        rp = next(p for p in pads if nets.get((ref, p[0])) == rail)
        gp = next(p for p in pads if p[0] != rp[0])
        for i in range(-reach, reach + 1):
            for j in range(-reach, reach + 1):
                x, y = round(P[1] + i * 0.05 - rp[1], 3), round(P[2] + j * 0.05 - rp[2], 3)
                R = (x + rp[1], y + rp[2])
                cost = hypot(T[0] - P[1], T[1] - P[2]) + hypot(R[0] - T[0], R[1] - T[1]) if V is None else (
                    hypot(V[0] - P[1], V[1] - P[2]) + hypot(R[0] - V[0], R[1] - V[1]))
                cands.append((round(cost, 4), rot, x, y, bbox, R, (gp[0], x + gp[1], y + gp[2], gp[3], gp[4]),
                              (rp[0], R[0], R[1], rp[3], rp[4])))
    cands.sort(key=lambda c: c[:4])
    for cost, rot, x, y, bbox, R, G, RP in cands:
        rect = (x + bbox[0], y + bbox[1], x + bbox[2], y + bbox[3])
        if rect[0] < lo_x or rect[2] > hi_x or rect[1] < lo_y or rect[3] > hi_y:
            continue
        if any(L.rect_gap(rect, o2) < SMT_GAP for o2 in rects):
            continue
        if any(hypot(max(rect[0] - cx, 0, cx - rect[2]), max(rect[1] - cy, 0, cy - rect[3])) < r
               for cx, cy, r in keep):
            continue
        if V is None:
            path = [(R, T)]
            if any(seg_rect_gap(a, b, r2[1:]) < STUB_CLEAR for a, b in path for r2 in others + [G]):
                continue
        else:
            if seg_rect_gap(V, V, RP[1:]) < VIA_R + 0.01 or seg_rect_gap(V, R, G[1:]) < STUB_CLEAR \
                    or seg_rect_gap(V, V, G[1:]) < VIA_R + 0.20:
                continue
        # copper the scripted stub will occupy: later parts keep their courtyards off it (and off the via)
        path = [(R, T)] if V is None else [(R, V), (V, V)]
        # THT pads are on every copper layer: the stub and via stay outside their rear keepout circles
        if any(seg_rect_gap(a, b, (cx, cy, 0, 0)) < r + (VIA_R if a == b else STUB_W / 2)
               for a, b in path for cx, cy, r in tht_keep):
            continue
        return (cost, rot, x, y, rect, side, path, V)
    return None


def stub_blocks(path, half=STUB_W / 2):
    out = []
    for a, b in path:
        n = max(1, int(hypot(b[0] - a[0], b[1] - a[1]) / 0.2))
        h = VIA_R if a == b else half
        for k in range(n + 1):
            x, y = a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n
            out.append((x - h, y - h, x + h, y + h))
    return out


def pinout_window(board, rects, keep, lo_x, hi_x, lo_y, hi_y):
    """Nearest rear rectangle to J4 (rect_gap, then centre distance) that holds the J4 pinout silk text."""
    w, h = silk.text_size(board, silk.J4_PINOUT)
    j4 = rects[0]
    jc = ((j4[0] + j4[2]) / 2, (j4[1] + j4[3]) / 2)
    best = None
    for rot in (0, 90):
        ww, hh = (w, h) if rot == 0 else (h, w)
        ww, hh = ww + 2 * PINOUT_SLACK, hh + 2 * PINOUT_SLACK
        nx, ny = int((hi_x - lo_x - ww) / GRID) + 1, int((hi_y - lo_y - hh) / GRID) + 1
        for i in range(nx):
            for j in range(ny):
                r = (lo_x + i * GRID, lo_y + j * GRID, lo_x + i * GRID + ww, lo_y + j * GRID + hh)
                key = (round(max(L.rect_gap(r, j4), 0), 3),
                       round(hypot((r[0] + r[2]) / 2 - jc[0], (r[1] + r[3]) / 2 - jc[1]), 3), rot, r)
                if best is not None and key >= best:
                    continue
                if any(L.rect_gap(r, o) < SMT_GAP for o in rects):
                    continue
                if any(hypot(max(r[0] - cx, 0, cx - r[2]), max(r[1] - cy, 0, cy - r[3])) < rad for cx, cy, rad in keep):
                    continue
                best = key
    if best is None or best[0] > silk.J4_PINOUT_REACH:
        raise SystemExit(f'no J4 pinout window within {silk.J4_PINOUT_REACH} mm of J4')
    print(f'J4 pinout window {[round(v, 3) for v in best[3]]}, {best[0]} mm from J4')
    return best[3]


def legal(rect, side, rect_of, base, me, tht_keep, front_keep, lo_x, hi_x, lo_y, hi_y):
    if rect[0] < lo_x or rect[2] > hi_x or rect[1] < lo_y or rect[3] > hi_y:
        return False
    if any(L.rect_gap(rect, o) < SMT_GAP for o in base[side]):
        return False
    if any(s2 == side and r2 != me and L.rect_gap(rect, o) < SMT_GAP for r2, (s2, o) in rect_of.items()):
        return False
    keep = tht_keep if side == 'B' else front_keep
    return not any(hypot(max(rect[0] - cx, 0, cx - rect[2]), max(rect[1] - cy, 0, cy - rect[3])) < r
                   for cx, cy, r in keep)


def refine(placed, rect_of, base, pad_pos, comps, nets, ics, is_legal, sweeps=REFINE_SWEEPS, window=WINDOW):
    """Greedy wirelength refinement: each passive moves to the legal spot (both sides, four rotations) within
    WINDOW of its position or its neighbours' centroid that minimises the half-perimeter length of its signal
    nets (supply decouplers: distance to their IC supply pin). Deterministic order and ties."""
    net_pins = {}
    for (r, pin), net in nets.items():
        net_pins.setdefault(net, []).append((r, pin))
    pins_of = {}
    for (r, pin), net in nets.items():
        pins_of.setdefault(r, []).append((pin, net))
    board = pcbnew.BOARD()
    movable = sorted((r for r in rect_of if r not in ics), key=lambda r: (re.sub(r'\d', '', r), int(re.sub(r'\D', '', r))))

    def supply_pin(ref):
        m = re.match(r'(U\d) (VCC|VEE) (decoupling|local)', comps[ref]['role'])
        if not m:
            return None
        rail = '/AO/' + m.group(2)
        pins = sorted(k for k, n in nets.items() if k[0] == m.group(1) and n == rail)
        return rail, pad_pos[pins[0]]

    def cost(ref, side, padxy):
        c = 0.0
        for pin, net in pins_of[ref]:
            if net in POWER or net.startswith('unconnected') or pin not in padxy:
                continue
            pts = [pad_pos[k] for k in net_pins[net] if k[0] != ref and k in pad_pos] + [padxy[pin]]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            c += (max(xs) - min(xs)) + (max(ys) - min(ys))
        sp = supply_pin(ref)
        if sp:
            rail, (ix, iy) = sp
            c += 3.0 * min(hypot(x - ix, y - iy) for pin, (x, y) in padxy.items() if nets.get((ref, pin)) == rail)
        return c + (FRONT_COST if side == 'F' else 0.0)

    moved = 0
    for _ in range(sweeps):
        for ref in movable:
            if ref.startswith('TP'):
                continue
            p = placed[ref]
            name = L.footprint_name(comps[ref]['footprint'])
            cands = []
            nb = [pad_pos[k] for pin, net in pins_of[ref] if net not in POWER and not net.startswith('unconnected')
                  for k in net_pins[net] if k[0] != ref and k in pad_pos]
            sp = supply_pin(ref)
            if sp:
                nb = [sp[1]]
            centres = [(p['x'], p['y'])]
            if nb:
                cx = round(sum(q[0] for q in nb) / len(nb) / GRID) * GRID
                cy = round(sum(q[1] for q in nb) / len(nb) / GRID) * GRID
                centres.append((cx, cy))
            n = int(window / GRID)
            for side in ('B', 'F'):
                for rot in (0, 90, 180, 270):
                    bbox, pads = local_bbox(board, name, rot, side == 'B')
                    seen = set()
                    for (ox, oy) in centres:
                      for i in range(-n, n + 1):
                        for j in range(-n, n + 1):
                            x, y = round(ox + i * GRID, 3), round(oy + j * GRID, 3)
                            if (x, y) in seen:
                                continue
                            seen.add((x, y))
                            i2, j2 = round((x - p['x']) / GRID), round((y - p['y']) / GRID)
                            padxy = {n: (x + px, y + py) for n, px, py, d in pads}
                            cands.append((round(cost(ref, side, padxy), 4), side != p['side'], abs(i2) + abs(j2),
                                          side, rot, x, y, bbox, padxy))
            cands.sort(key=lambda c: c[:7])
            for c in cands:
                _, _, _, side, rot, x, y, bbox, padxy = c
                rect = (x + bbox[0], y + bbox[1], x + bbox[2], y + bbox[3])
                if is_legal(ref, side, rect):
                    if (side, rot, x, y) != (p['side'], p['rot'], p['x'], p['y']):
                        moved += 1
                    placed[ref] = dict(x=x, y=y, rot=rot, side=side)
                    rect_of[ref] = (side, rect)
                    for n, xy in padxy.items():
                        pad_pos[(ref, n)] = xy
                    break
    return moved


def build(netlist):
    comps, nets = read_netlist(netlist)
    fitted = {r: c for r, c in comps.items() if not c['dnp'] and not c['excluded']}
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(4)
    ds = board.GetDesignSettings()
    ds.SetBoardThickness(mm(L.BOARD_T))
    placed, _ = plan(board, fitted, nets)

    netitems = {}
    for name in sorted(set(nets.values())):
        ni = pcbnew.NETINFO_ITEM(board, name)
        board.Add(ni)
        netitems[name] = ni

    for ref in sorted(fitted, key=lambda r: (re.sub(r'\d', '', r), int(re.sub(r'\D', '', r)))):
        c = fitted[ref]
        name = L.footprint_name(c['footprint'])
        fp = load_fp(name)
        fp.SetFPID(pcbnew.LIB_ID('tzdm-ao', name))
        fp.SetUuid(pcbnew.KIID(str(uuid.uuid5(NS, 'footprint-' + ref))))
        fp.SetReference(ref)
        fp.SetValue(c['value'])
        fp.SetPath(pcbnew.KIID_PATH(c['path']))
        fp.SetSheetname(c['sheetname'])
        fp.SetSheetfile('ao.kicad_sch')
        board.Add(fp)
        p = placed[ref]
        fp.SetPosition(kpt(p['x'], p['y']))
        if p['side'] == 'B':
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        fp.SetOrientationDegrees(p['rot'])
        for pad in fp.Pads():
            net = nets.get((ref, pad.GetNumber()))
            if net:
                pad.SetNet(netitems[net])
        for fname, fval in sorted(c['fields'].items()):
            if fname in ('Footprint', 'Datasheet', 'Description', 'Value', 'Reference'):
                continue
            fp.SetField(fname, fval)
            fp.GetField(fname).SetVisible(False)
        refv = fp.Reference()
        refv.SetVisible(False)  # dense 1U card: designators live on the fab drawing and CPL
        refv.SetTextSize(pcbnew.VECTOR2I(mm(1.0), mm(1.0)))
        refv.SetTextThickness(mm(0.15))

    # Board outline
    x0, x1 = L.BOARD_X
    y0, y1 = L.BOARD_Y
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    for a, b in zip(corners, corners[1:] + corners[:1]):
        seg = pcbnew.PCB_SHAPE(board)
        seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
        seg.SetLayer(pcbnew.Edge_Cuts)
        seg.SetWidth(mm(0.05))
        seg.SetStart(kpt(*a))
        seg.SetEnd(kpt(*b))
        stamp(seg)
        board.Add(seg)

    # User-layer mechanical references: panel outline, rail-lip opening, panel bores.
    def rect(layer, xa, ya, xb, yb):
        r = pcbnew.PCB_SHAPE(board)
        r.SetShape(pcbnew.SHAPE_T_RECT)
        r.SetLayer(layer)
        r.SetWidth(mm(0.05))
        r.SetStart(kpt(xa, ya))
        r.SetEnd(kpt(xb, yb))
        stamp(r)
        board.Add(r)

    rect(pcbnew.User_1, 0, 0, L.PANEL_W, L.PANEL_H)
    ro = (L.PANEL_H - L.RAIL_OPENING) / 2
    rect(pcbnew.User_1, 0, ro, L.PANEL_W, L.PANEL_H - ro)
    # fabrication dimensions (Dwgs.User): outline, and every panel-facing axis from the board's left/top edge
    from kicad_helpers import dim
    dim(board, (x0, y1), (x1, y1), 4.0, 'x')
    dim(board, (x1, y0), (x1, y1), 4.0, 'y')
    axes = dict(L.STATIONS, **L.LEDS)
    for i, xv in enumerate(sorted({round(s['x'], 3) for s in axes.values()})):
        dim(board, (x0, y0), (xv, y0), -(2.0 + 1.5 * i), 'x', size=0.7)
    for i, yv in enumerate(sorted({round(s['y'], 3) for s in axes.values()})):
        dim(board, (x0, y0), (x0, yv), -(2.0 + 1.5 * i), 'y', size=0.7)
    jx, jy = placed['J4']['x'], placed['J4']['y']
    dim(board, (x0, y1), (jx, jy), 8.0, 'x', size=0.7)
    keep = PROJECT.read_bytes()     # SaveBoard rewrites the project file, which the shared generator owns
    pcbnew.SaveBoard(str(PCB), board)
    PROJECT.write_bytes(keep)
    postprocess()
    PLACEMENT.write_text(json.dumps({r: dict(placed[r], fp=L.footprint_name(fitted[r]['footprint'])) for r in sorted(placed)},
                                    indent=1, sort_keys=True) + '\n')
    return placed


STACKUP = '''    (stackup
      (layer "F.SilkS" (type "Top Silk Screen"))
      (layer "F.Paste" (type "Top Solder Paste"))
      (layer "F.Mask" (type "Top Solder Mask") (thickness 0.01))
      (layer "F.Cu" (type "copper") (thickness 0.035))
      (layer "dielectric 1" (type "prepreg") (thickness 0.0994) (material "FR4 3313") (epsilon_r 4.1) (loss_tangent 0.02))
      (layer "In1.Cu" (type "copper") (thickness 0.0152))
      (layer "dielectric 2" (type "core") (thickness 0.5) (material "FR4") (epsilon_r 4.6) (loss_tangent 0.02))
      (layer "In2.Cu" (type "copper") (thickness 0.0152))
      (layer "dielectric 3" (type "prepreg") (thickness 0.0994) (material "FR4 3313") (epsilon_r 4.1) (loss_tangent 0.02))
      (layer "B.Cu" (type "copper") (thickness 0.035))
      (layer "B.Mask" (type "Bottom Solder Mask") (thickness 0.01))
      (layer "B.Paste" (type "Bottom Solder Paste"))
      (layer "B.SilkS" (type "Bottom Silk Screen"))
      (copper_finish "ENIG")
      (dielectric_constraints no)
    )
'''


def postprocess():
    """Insert the JLC04081H-3313 stackup, name inner layers, make UUIDs and dates deterministic."""
    text = PCB.read_text()
    assert '(stackup' not in text
    assert text.count('\t(setup\n') == 1
    text = text.replace('\t(setup\n', '\t(setup\n' + STACKUP.replace('    ', '\t'), 1)
    counter = [0]

    def det(m):
        counter[0] += 1
        return f'(uuid "{uuid.uuid5(NS, "a4-1u-%d" % counter[0])}")'
    text = re.sub(r'\(uuid "[0-9a-f-]{36}"\)', det, text)
    PCB.write_text(text)


# JLCPCB PCB capabilities page (fetched 2026-12-17): multilayer 1 oz track/space 0.09/0.09 (rounded up
# to 0.10), via hole 0.15 min / 0.2 preferred with diameter >= hole + 0.1 (0.2-0.25 holes under 0.45 cost
# more), PTH annular 0.15 min / 0.20 recommended, pad hole-to-hole 0.45, PTH-to-track 0.28, copper to
# routed edge 0.2, via hole to track 0.2, silk text >= 1.0 high / 0.15 stroke, pad-to-silk 0.15. Values are project minima.
DRU = L.CAD / 'tzdm-ao-1u.kicad_dru'
# Net classes (power, signal, sense) are expressed as net-name rules here because the shared generator
# (hardware/shared/gen/generate.py) owns tzdm-ao-1u.kicad_pro byte-for-byte; see test/mechanical.md.
CLASSES = dict(Power=dict(clearance=0.20, track_opt=0.50, track_min=0.25, nets=sorted(POWER)),
               Sense=dict(clearance=0.20, track_opt=0.20, track_min=0.15, nets=SENSE_PATTERNS))


def write_rules():
    def cond(nets):
        return ' || '.join(f"A.NetName == '{n}'" for n in nets)
    r = ['(version 1)',
         '# JLCPCB capabilities, fetched 2026-12-17 (pcb-capabilities page); project minima at or above them',
         '(rule "jlc track width" (constraint track_width (min 0.10mm)))',
         '(rule "jlc clearance" (constraint clearance (min 0.10mm)))',
         '(rule "signal default" (condition "A.Type == \'Track\'") (constraint track_width (min 0.10mm) (opt 0.20mm)))',
         '(rule "jlc hole size" (constraint hole_size (min 0.20mm)))',
         '(rule "jlc via diameter" (condition "A.Type == \'Via\'") (constraint via_diameter (min 0.45mm)))',
         '(rule "jlc via annular" (condition "A.Type == \'Via\'") (constraint annular_width (min 0.125mm)))',
         '(rule "jlc pth annular" (condition "A.Type == \'Pad\' && A.Pad_Type == \'Through-hole\'") (constraint annular_width (min 0.15mm)))',
         '(rule "jlc hole to hole" (constraint hole_to_hole (min 0.45mm)))',
         '(rule "jlc via hole to copper" (constraint hole_clearance (min 0.20mm)))',
         '(rule "jlc pth to copper" (condition "A.Pad_Type == \'Through-hole\' || B.Pad_Type == \'Through-hole\'") (constraint hole_clearance (min 0.28mm)))',
         '(rule "jlc copper to edge" (constraint edge_clearance (min 0.30mm)))',
         '(rule "jlc silk clearance" (layer "?.Silkscreen") (constraint silk_clearance (min 0.15mm)))',
         '(rule "jlc silk text" (layer "?.Silkscreen") (constraint text_height (min 1.0mm)) (constraint text_thickness (min 0.15mm)))',
         # AGND pours on the routing layers are secondary copper: every AGND pad already reaches the plane (THT
         # barrel, or the dedicated fanout via of each SMD pad), so THT pads skip them and SMD pads need only one spoke
         '(rule "agnd secondary pours: tht pads" (condition "A.Pad_Type == \'Through-hole\' && B.Type == \'Zone\' '
         f'&& B.Layer != \'{L.PLANE_LAYER}\'") (constraint zone_connection none))',
         '(rule "agnd secondary pours: smd pads" (condition "A.Pad_Type == \'SMD\' && B.Type == \'Zone\' '
         f'&& B.Layer != \'{L.PLANE_LAYER}\'") (constraint min_resolved_spokes 1))']
    for name, c in CLASSES.items():
        r.append(f'(rule "class {name.lower()}" (condition "{cond(c["nets"])}") '
                 f'(constraint clearance (min {c["clearance"]:.2f}mm)) '
                 f'(constraint track_width (min {c["track_min"]:.2f}mm) (opt {c["track_opt"]:.2f}mm)))')
    DRU.write_text('\n'.join(r) + '\n')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--netlist')
    ap.add_argument('--debug', help='write the packing state (JSON) here')
    a = ap.parse_args()
    global DEBUG
    DEBUG = a.debug
    if a.netlist:
        placed = build(a.netlist)
    else:
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'net.xml'
            export_netlist(out)
            placed = build(out)
    write_rules()
    back = sum(1 for p in placed.values() if p['side'] == 'B')
    print(f'placed {len(placed)} footprints: {len(placed) - back} front, {back} rear')


if __name__ == '__main__':
    main()
