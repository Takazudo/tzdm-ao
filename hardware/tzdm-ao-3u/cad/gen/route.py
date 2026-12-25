#!/usr/bin/python3
"""Routing stages for the tzdm-ao-3u card (KiCad 10 pcbnew interpreter).

    route.py prep   PLACED PRE DSN   planes, pre-routes, DSN with net classes
    route.py finish PRE OUT SES...   import the freerouting session(s), add FIXUPS, pours, fill, normalise

Layer use: F signals (panel parts, lamp bridges, Kelvin pair), In1 signals and supply
tracks with VCC (left of the jack axis) / VEE (right) pours filling the rest, In2
continuous AGND (adjacent to B, which carries the summing and reference loops; AGND
is the only net allowed on In2, so the plane stays whole), B signals. freerouting runs between the two stages
(route.sh); its session file is committed so the build is reproducible without it.
"""
import re
import sys
import tempfile
from pathlib import Path

import pcbnew

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / 'shared/gen')]
import jack_pads  # noqa: E402
import layout as L  # noqa: E402
from kutil import mm, pt, frame, normalize  # noqa: E402
from gen_board import STACKUP  # noqa: E402
from preroutes import PREROUTES, VIA  # noqa: E402

N = '/AO/'
POWER = ['VCC', 'VEE']
RAW = ['POS_RAW', 'NEG_RAW', 'POS_D', 'NEG_D', 'POS_SOFT', 'NEG_SOFT']  # A22: soft-start FET drains carry the rail current too
# High-impedance nodes (summing junctions, 10 M wiper bias, clamp inputs, reference noise
# filter) keep 0.2; low-impedance references and the output sense loop keep 0.15.
SENSE = ['SUM_SJ', 'ATTEN_SJ', 'INV_SJ', 'ATTEN_G', 'MANUAL_G', 'IN_CLAMP', 'CV_CLAMP', 'REF_NR']
REFCORE = ['REF5', 'REFN5']  # with the summing junctions, kept 0.5 from lamp current loops
REFS = ['REF_OUT', 'REF_RAW', 'REF_INV', 'OUT_SENSE', 'OUT_FB', 'OUT_TIP']
LAMP = ['LIN_P', 'LIN_N', 'LCV_P', 'LCV_N', 'LOUT_P', 'LOUT_N']
# The rest of each lamp current loop (U3 drive output, sense resistor) and the CLIP LED
# loop (LM393 open collector, 22.1 k anode feed). Same 0.5 separation as the bridges, but
# routed at signal width: they leave TSSOP pins next to other U3 outputs.
LAMP_DRIVE = ['LIN_DRV', 'LCV_DRV', 'LOUT_DRV', 'LIN_SNS', 'LCV_SNS', 'LOUT_SNS', 'CLIP_N', 'CLIP_A']
LAMP_SEPARATION = 0.5  # lamp and lamp-drive copper to SENSE summing junctions and REFCORE
SIGNAL_LAYERS = 'F.Cu In1.Cu B.Cu'  # In2 is AGND only
POURS = True
SPLIT_X = L.AXIS_X          # In1 split between VCC (left, frame) and VEE (right)
SPLIT_GAP = 0.5
ZONE_CLEAR = 0.2
EDGE_PULL = 0.35            # zone outline inside the card edge (edge rule 0.3)
EDGE_RULE = 0.3             # kicad_dru "board edge copper"
MIN_CLASS_CLEARANCE = 0.12  # signal class, the smallest clearance in dsn_classes


def zone(board, net, layer, poly, priority=0, thermal=True):
    z = pcbnew.ZONE(board)
    z.SetLayer(layer)
    z.SetNet(board.FindNet(net))
    z.SetAssignedPriority(priority)
    z.SetLocalClearance(mm(ZONE_CLEAR))
    z.SetMinThickness(mm(0.2))
    z.SetThermalReliefGap(mm(0.25))
    z.SetThermalReliefSpokeWidth(mm(0.3))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL if thermal else pcbnew.ZONE_CONNECTION_FULL)
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    o = z.Outline()
    o.NewOutline()
    for x, y in poly:
        o.Append(pt(x, y))
    board.Add(z)
    return z


# A22: panel-side (F) drain copper for the soft-start FETs. Each AO340xA takes a single ~20 ms pulse of
# about 0.7 W at plug-in (A20, hardware/shared/sim/a15.py); the fill adds drain-pad copper in the free
# band around Q1 and Q2 without moving any routed track (zone clearance and island removal apply).
FET_COPPER = [('POS_SOFT', (6.3, 50.1, 12.3, 54.9)), ('NEG_SOFT', (12.7, 50.1, 18.7, 54.9))]


def add_fet_copper(board):
    for net, (x0, y0, x1, y1) in FET_COPPER:
        zone(board, N + net, pcbnew.F_Cu, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], thermal=False)


def check_fet_copper(board):
    """The fixed FET_COPPER rectangles must still hold each FET's F-side drain pad and fill; island removal
    would otherwise delete the pour silently if packing moved Q1/Q2."""
    for net, _ in FET_COPPER:
        pads = [p for p in board.GetPads() if p.GetNetname() == N + net and p.IsOnLayer(pcbnew.F_Cu)
                and p.GetParentFootprint().GetReference() in ('Q1', 'Q2')]
        zones = [z for z in board.Zones() if z.GetNetname() == N + net and z.GetLayer() == pcbnew.F_Cu]
        assert pads and len(zones) == 1, f'{net}: {len(pads)} F-side Q1/Q2 pads, {len(zones)} FET zones'
        for p in pads:
            assert zones[0].Outline().Contains(p.GetPosition()), f'{net} drain pad is outside FET_COPPER'
        assert zones[0].GetFilledArea() > 0, f'{net} FET copper did not fill'


def card_poly(x0=None, x1=None):
    a = L.CARD_X0 + EDGE_PULL if x0 is None else x0
    b = L.CARD_X0 + L.CARD_W - EDGE_PULL if x1 is None else x1
    y0, y1 = L.CARD_Y0 + EDGE_PULL, L.CARD_Y0 + L.CARD_H - EDGE_PULL
    return [(a, y0), (b, y0), (b, y1), (a, y1)]


def add_planes(board):
    """In2 solid AGND, the only net allowed on In2."""
    zone(board, N + 'AGND', pcbnew.In2_Cu, card_poly())


def add_power_pours(board):
    """After routing: In1 leftover area poured VCC left / VEE right of the jack axis. VCC
    and VEE are fully connected by tracks; the pours only add copper and capacitance."""
    zone(board, N + 'VCC', pcbnew.In1_Cu, card_poly(x1=SPLIT_X - SPLIT_GAP / 2))
    zone(board, N + 'VEE', pcbnew.In1_Cu, card_poly(x0=SPLIT_X + SPLIT_GAP / 2))


# Copper added by hand after the committed sessions are imported: connections the router
# left open, and extra return vias (same format as PREROUTES; measured on the routed board,
# checked by DRC). They belong to the sessions in cad/route/: re-running route.sh means
# re-measuring them.
FIXUPS = [
    # Decoupling: a direct 0.25 mm supply track from each first decoupler pad to its IC supply pin, entering the
    # pin straight from its outer end (the router's own connection stays), so each loop is the shortest DRC-clean path.
    # Re-measured on the A22 session (cad/route/pass1.ses, attempt 24 run 1); the B-side placement is the A18 one.
    # C16 has none: on this session its straight track would pass 0.1 from U3's LOUT_HALF track (router path 2.21).
    ('VCC', 'B', 0.25, [('pad', 'C7', '1'), (15.15, 75.9), ('pad', 'U1', '4')]),
    ('VEE', 'B', 0.25, [('pad', 'C8', '2'), (15.15, 68.1), ('pad', 'U1', '11')]),
    ('VCC', 'B', 0.25, [('pad', 'C11', '1'), (9.9, 45.4), ('pad', 'U2', '4')]),
    ('VEE', 'B', 0.25, [('pad', 'C12', '2'), (9.9, 37.6), ('pad', 'U2', '11')]),
    ('VCC', 'B', 0.25, [('pad', 'C15', '1'), (6.0, 114.0), ('pad', 'U3', '4')]),
    ('VEE', 'B', 0.25, [('pad', 'C20', '2'), (13.425, 102.9), ('pad', 'U4', '4')]),
    ('VCC', 'B', 0.25, [('pad', 'C3', '1'), (4.225, 76.975), ('pad', 'U6', '2')]),
    ('VCC', 'B', 0.25, [('pad', 'C19', '1'), ('pad', 'U4', '8')]),
    ('VCC', 'B', 0.25, [('pad', 'C21', '1'), ('pad', 'U5', '11')]),
    ('VEE', 'B', 0.25, [('pad', 'C22', '2'), ('pad', 'U5', '2')]),
    # The router joins REFN5 in the middle of the U4 pin-6 stub; finish's stub cleanup then drops both. Restore the
    # stub (as in PREROUTES) and the router's own path, ending on the stub end so KiCad sees no mid-track T-join.
    ('REFN5', 'B', 0.15, [('pad', 'U4', '6', -0.135, 0), ('pad', 'U4', '6', -0.135, -1.35)]),
    ('REFN5', 'B', 0.15, [(16.469, 93.288), (14.81, 93.288), (14.213, 93.885), (14.213, 94.514),
                          ('pad', 'U4', '6', -0.135, -1.35)]),
    # AGND return vias beside C7 and C16, whose nearest AGND via was 2.61 / 3.18 mm away on this session (spots from
    # a clearance search on the routed board, then checked by DRC). C15 (2.62) and C11 (2.53) have no spot whose
    # track clears the neighbouring VCC/OUT_MID copper.
    ('AGND', 'B', 0.25, [('pad', 'C7', '2'), (15.925, 77.5), ('via', 15.925, 77.5)]),
    ('AGND', 'B', 0.25, [('pad', 'C16', '1'), (15.4, 114.775), ('via', 15.4, 114.775)]),
    # In1 pour stitching: the In1 signal tracks cut the VCC (left) and VEE (right) pours into islands that island
    # removal would delete. One via per large island, on a B-side rail track (or a stub from a rail pad) inside it.
    ('VCC', 'B', 0.25, [('pad', 'C21', '1'), (7.225, 93.475), ('via', 7.225, 93.475)]),
    ('VCC', 'B', 0.25, [('pad', 'R1', '2'), (7.4, 56.162), ('via', 7.4, 56.162)]),
    ('VCC', 'B', 0.25, [('via', 5.811, 114.172)]),
    ('VCC', 'B', 0.25, [('via', 8.605, 87.117)]),
    ('VCC', 'B', 0.25, [('via', 4.361, 101.114)]),
    ('VCC', 'B', 0.25, [('via', 8.195, 74.317)]),
    ('VEE', 'B', 0.25, [('via', 14.487, 82.2)]),
    ('VEE', 'B', 0.25, [('via', 12.539, 61.809)]),
    ('VEE', 'B', 0.25, [('via', 13.925, 37.563)]),
]

# Around the lugs of RV2 at their real place, see correct_lugs.
LUG_FIXUPS = [
    ('ATTEN_SJ', 'B', 0.15, [(5.3, 40.077), (5.023, 40.077), (2.825, 42.275), (2.674, 42.275)]),
    ('ATTEN_SJ', 'B', 0.15, [(5.312, 43.702), (6.298, 43.702), (7.25, 42.75), ('via', 7.25, 42.75)]),
    ('ATTEN_SJ', 'In1', 0.15, [(7.25, 42.75), (7.517, 42.483), (7.517, 42.23)]),
    ('IN_BUFFER', 'B', 0.15, [(6.687, 39.45), (6.75, 39.513), (6.75, 40.0), ('via', 6.75, 40.0)]),
    ('IN_BUFFER', 'F', 0.15, [(6.75, 40.0), (5.2, 40.0), (4.1, 41.1), (4.1, 43.87), (3.492, 44.478)]),
    ('IN_BUFFER', 'F', 0.15, [(13.062, 27.562), (13.062, 40.2), (12.79, 40.472), (12.79, 44.25), ('via', 12.79, 44.25)]),
    ('IN_BUFFER', 'In1', 0.15, [(12.79, 44.25), (12.352, 44.688), (10.683, 44.688)]),
    ('ATTEN_G', 'In1', 0.15, [(11.488, 41.909), (14.15, 44.571), (15.583, 44.571)]),
]


# Around the pads of J1 to J3 at their real place, see correct_jacks.
JACK_FIXUPS = [
    ('LCV_HALF', 'In1', 0.15, [(3.054, 87.84), (3.25, 87.75), (3.4, 87.6), (7.25, 87.6), (9.45, 89.8),
                              (11.85, 89.8), (12.1, 89.55), (12.341, 89.554)]),
    ('LCV_SNS', 'B', 0.15, [(9.158, 106.541), (9.1, 106.75), (8.65, 107.2), (8.65, 109.3), (11.9, 112.55),
                              (12.0, 112.55), (12.174, 112.7)]),
    ('LIN_HALF', 'In1', 0.15, [(8.559, 110.0), (8.75, 109.95), (10.35, 109.95), (18.7, 101.6), (18.7, 97.1),
                              (18.6, 97.0), (18.517, 96.826)]),
    ('POS_SOFT', 'In1', 0.3, [(7.881, 61.264), (8.1, 61.3), (8.75, 61.95), (10.55, 61.95), (11.45, 61.05),
                              (11.45, 59.05), (11.4, 59.0), (11.4, 58.3), (11.407, 58.085)]),
    ('REF5', 'In1', 0.15, [(6.805, 96.289), (6.9, 96.4), (6.95, 96.4), (7.4, 96.85), (7.4, 97.4), (8.9, 98.9),
                              (10.95, 98.9), (11.55, 99.5), (11.778, 99.671)]),
    ('REF_OUT', 'B', 0.15, [(4.725, 68.25), (5.1, 67.85), (7.9, 67.85), (8.6, 67.15), (10.5, 67.15), (11.4, 68.05),
                              (14.1, 68.05), (14.4, 68.35), (14.5, 68.405)]),
    ('SW_EN', 'B', 0.15, [(8.399, 97.042), (8.5, 96.85), (9.4, 95.95), (9.4, 95.4), (9.575, 95.15)]),
    ('VCC', 'B', 0.25, [(8.605, 87.117), (8.8, 87.1), (13.8, 87.1), (14.15, 87.45), (14.307, 87.5)]),
]


def add_preroutes(board, items=PREROUTES):
    layers = {'F': pcbnew.F_Cu, 'B': pcbnew.B_Cu, 'In1': pcbnew.In1_Cu}
    fps = {f.GetReference(): f for f in board.GetFootprints()}

    def resolve(p):
        if p[0] == 'pad':
            pad = next(x for x in fps[p[1]].Pads() if x.GetNumber() == p[2])
            x, y = frame(pad.GetPosition())
            return (x + p[3], y + p[4]) if len(p) == 5 else (x, y)
        return p
    for net, layer, width, pts in items:
        p = pts[0]  # a pad-relative first point is where the stub joins its pad
        if p[0] == 'pad' and len(p) == 5:
            pad = next(x for x in fps[p[1]].Pads() if x.GetNumber() == p[2])
            assert pad.HitTest(pt(*resolve(p))), f'{net}: {p} is off the pad'
        pts = [resolve(p) for p in pts]
        ni = board.FindNet(N + net)
        for a, b in zip(pts, pts[1:]):
            if a[0] == 'via' or b[0] == 'via':
                continue
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(pt(*a)); t.SetEnd(pt(*b))
            t.SetLayer(layers[layer]); t.SetWidth(mm(width)); t.SetNet(ni); t.SetLocked(True)
            board.Add(t)
        for p in pts:
            if p[0] == 'via':
                v = pcbnew.PCB_VIA(board)
                v.SetPosition(pt(p[1], p[2])); v.SetWidth(mm(VIA[0])); v.SetDrill(mm(VIA[1]))
                v.SetNet(ni); v.SetLocked(True)
                board.Add(v)


def um(v):
    return str(round(v * 1000, 1)).rstrip('0').rstrip('.')


def dsn_classes(text):
    """Replace KiCad's single default class with power / sense / lamp / signal classes."""
    nets = re.findall(r'\(net "?([^"\s()]+)"?\s*\n?\s*\(pins', text)
    m = re.search(r'\n\s*\(class [^\n]*\n(?:.*\n)*?\s*\)\n(?=\s*\)\s*\(wiring)', text)
    if not m:
        m = re.search(r'\(class kicad_default.*?\(rule.*?\)\s*\)\s*\)', text, re.S)
    assert m, 'no class block in DSN'

    def cls(name, members, width, clear, layers=SIGNAL_LAYERS):
        assert clear >= MIN_CLASS_CLEARANCE, 'dsn_structure boundary inset assumes MIN_CLASS_CLEARANCE'
        if not members:
            return ''
        q = ' '.join('"%s"' % n for n in members)
        return (f'\n    (class {name} {q}\n      (circuit (use_via "Via[0-3]_{um(VIA[0])}:{um(VIA[1])}_um") (use_layer {layers}))\n'
                f'      (rule (width {um(width)}) (clearance {um(clear)}))\n    )')
    groups = {'power': [], 'raw': [], 'ground': [], 'sense': [], 'refcore': [], 'refs': [], 'lamp': [], 'lampdrv': [],
              'signal': []}
    for n in nets:
        short = n[len(N):] if n.startswith(N) else n
        g = 'ground' if short == 'AGND' else 'raw' if short in RAW else 'power' if short in POWER else 'sense' if short in SENSE else 'refcore' if short in REFCORE else 'refs' if short in REFS else 'lamp' if short in LAMP else 'lampdrv' if short in LAMP_DRIVE else 'signal'
        groups[g].append(n)
    block = (cls('signal', groups['signal'], 0.15, 0.12) + cls('power', groups['power'], 0.25, 0.15, 'F.Cu In1.Cu B.Cu') +
             cls('raw', groups['raw'], 0.3, 0.2) +
             cls('ground', groups['ground'], 0.25, 0.15, 'F.Cu In2.Cu B.Cu') +
             cls('sense', groups['sense'], 0.15, 0.2) + cls('refcore', groups['refcore'], 0.15, 0.15) +
             cls('refs', groups['refs'], 0.15, 0.15) + cls('lamp', groups['lamp'], 0.2, 0.25) +
             cls('lampdrv', groups['lampdrv'], 0.15, 0.15))
    sep = um(LAMP_SEPARATION)
    block += ''.join(f'\n    (class_class (classes {a} {b}) (rule (clearance {sep})))'
                     for a in ('lamp', 'lampdrv') for b in ('sense', 'refcore'))
    return text[:m.start()] + block + '\n' + text[m.end():]


def via_padstack(text):
    name = f'Via[0-3]_{um(VIA[0])}:{um(VIA[1])}_um'
    ps = (f'    (padstack "{name}"\n' +
          ''.join(f'      (shape (circle {ly} {um(VIA[0])}))\n' for ly in ('F.Cu', 'In1.Cu', 'In2.Cu', 'B.Cu')) +
          '      (attach off)\n    )\n')
    text = re.sub(r'\(via "[^"]*"\)', f'(via "{name}")', text, count=1)
    return text.replace('  (library\n', '  (library\n' + ps, 1)


def dsn_structure(text):
    """Pull the routing boundary in so tracks keep the 0.3 copper-to-edge rule (freerouting
    holds class clearance to the boundary, and the smallest class clearance is 0.12)."""
    inset = round((EDGE_RULE - MIN_CLASS_CLEARANCE) * 1000)  # um
    x0, x1 = (L.ORIGIN[0] + L.CARD_X0) * 1000, (L.ORIGIN[0] + L.CARD_X0 + L.CARD_W) * 1000
    y0, y1 = -(L.ORIGIN[1] + L.CARD_Y0) * 1000, -(L.ORIGIN[1] + L.CARD_Y0 + L.CARD_H) * 1000
    a, b, c, d = x0 + inset, x1 - inset, y0 - inset, y1 + inset
    new = (f'(boundary\n      (path pcb 0  {b:.0f} {d:.0f}  {a:.0f} {d:.0f}  {a:.0f} {c:.0f}  {b:.0f} {c:.0f}\n'
           f'            {b:.0f} {d:.0f})\n    )')
    text, n = re.subn(r'\(boundary\s*\(path pcb 0[^)]*\)\s*\)', new, text, count=1)
    assert n == 1, 'boundary not found'
    return text


def on_segment(p, t, tol=1000):
    """Point p within tol nm of the centreline of track t."""
    ax, ay, bx, by = t.GetStart().x, t.GetStart().y, t.GetEnd().x, t.GetEnd().y
    dx, dy = bx - ax, by - ay
    k = max(0.0, min(1.0, ((p.x - ax) * dx + (p.y - ay) * dy) / float(dx * dx + dy * dy or 1)))
    return ((ax + k * dx - p.x) ** 2 + (ay + k * dy - p.y) ** 2) ** 0.5 <= tol


_REMOVED = []   # removed items stay referenced: letting SWIG collect them crashes later board calls


def remove_dangling(board):
    """Drop router stubs: signal track segments with an end that touches no same-net copper, repeatedly.
    Pour nets (AGND, VCC, VEE) are skipped, since their tracks may end in a pour filled later."""
    pours = {N + 'AGND', N + 'VCC', N + 'VEE'}
    removed = 0
    seen = set()
    for t in list(board.GetTracks()):   # exact duplicates (a segment and its reverse) first
        if t.GetClass() != 'PCB_TRACK':
            continue
        a, b = (t.GetStart().x, t.GetStart().y), (t.GetEnd().x, t.GetEnd().y)
        key = (t.GetLayer(), t.GetNetCode(), min(a, b), max(a, b))
        if key in seen:
            board.Remove(t)
            _REMOVED.append(t)
            removed += 1
        seen.add(key)
    segs = [t for t in board.GetTracks() if t.GetClass() == 'PCB_TRACK']
    for t in segs:   # then segments lying wholly on another same-net segment (KiCad flags their ends as dangling)
        for o in segs:
            if o is not t and o.GetLayer() == t.GetLayer() and o.GetNetCode() == t.GetNetCode() and \
                    o.GetLength() > t.GetLength() and all(on_segment(p, o) for p in (t.GetStart(), t.GetEnd())):
                board.Remove(t)
                _REMOVED.append(t)
                removed += 1
                break
    while True:
        items = list(board.GetPads()) + list(board.GetTracks())
        gone = []
        for t in board.GetTracks():
            if t.GetClass() != 'PCB_TRACK' or t.GetNetname() in pours:
                continue
            tid = t.m_Uuid.AsString()
            for end in (t.GetStart(), t.GetEnd()):
                if not any(o.m_Uuid.AsString() != tid and o.GetNetCode() == t.GetNetCode() and o.IsOnLayer(t.GetLayer())
                           and o.GetEffectiveShape(t.GetLayer()).Collide(pcbnew.SHAPE_CIRCLE(end, 1), 0) for o in items):
                    gone.append(t)
                    break
        if not gone:
            return removed
        for t in gone:
            board.Remove(t)
            _REMOVED.append(t)
        removed += len(gone)


def add_j4_plane_trim(board):
    """In2 keepout from the card edge to J4's left pin column: the plane there is only the gaps
    between pins, cut off from the main plane by vias between the rows, so it is left unfilled."""
    x0, x1 = L.CARD_X0, L.J4_PADS[0]
    y0, y1 = L.J4_ROWS_Y[0] - 1.0, L.J4_ROWS_Y[1] + 1.0
    z = pcbnew.ZONE(board)
    z.SetIsRuleArea(True)
    z.SetLayer(pcbnew.In2_Cu)
    z.SetDoNotAllowZoneFills(True)
    z.SetDoNotAllowVias(False)
    z.SetDoNotAllowTracks(False)
    z.SetDoNotAllowPads(False)
    z.SetDoNotAllowFootprints(False)
    z.SetZoneName('J4 In2 trim')
    o = z.Outline()
    o.NewOutline()
    for x, y in [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]:
        o.Append(pt(x, y))
    board.Add(z)


def prep(placed, pre, dsn):
    board = pcbnew.LoadBoard(placed)
    ds = board.GetDesignSettings()
    add_planes(board)
    add_preroutes(board)
    pcbnew.SaveBoard(pre, board)
    pcbnew.ExportSpecctraDSN(board, dsn)
    t = Path(dsn).read_text()
    t = via_padstack(t)
    t = dsn_structure(t)
    t = dsn_classes(t)
    Path(dsn).write_text(t)


def track_key(t):
    return (t.GetNetname(), t.GetLayer(), t.GetStart().x, t.GetStart().y, t.GetEnd().x, t.GetEnd().y)


def import_sessions(board, sessions):
    """Import the sessions in order (each adds its wiring). Scripted pre-routes stay locked."""
    keep = {track_key(t) for t in board.GetTracks()}
    for ses in sessions:
        # The importer drops unlocked tracks, so lock each session's wiring before the next.
        assert pcbnew.ImportSpecctraSES(board, ses), f'SES import failed: {ses}'
        for t in board.GetTracks():
            t.SetLocked(True)
    for t in board.GetTracks():
        if track_key(t) not in keep:
            t.SetLocked(False)


def correct_lugs(board):
    """Move the potentiometer lugs from their place in the routing session to the real one and drop the tracks and vias
    that are in the way there. LUG_FIXUPS joins them again."""
    lugs = []
    for fp in board.GetFootprints():
        if str(fp.GetFPID().GetLibItemName()) == L.POT_FP:
            for p in fp.Pads():
                if p.GetNumber() in '45':
                    at = p.GetFPRelativePosition()
                    p.SetFPRelativePosition(pcbnew.VECTOR2I(mm(L.LUG_X) * (1 if at.x > 0 else -1), at.y))
                    p.SetSize(pcbnew.VECTOR2I(mm(L.LUG_W), p.GetSize().y))
                    lugs.append(p)
    assert len(lugs) == 4, lugs
    return drop_blocked(board, lugs)


def drop_blocked(board, pads):
    cut = []
    for t in board.GetTracks():
        clear = 0.2 if t.GetNetname().removeprefix(N) in SENSE + RAW else 0.15
        if any(t.GetNetCode() != p.GetNetCode() and t.IsOnLayer(ly) and (p.GetEffectiveShape(ly).Collide(t.GetEffectiveShape(ly), mm(clear) - 10)
                                    or p.GetEffectiveHoleShape().Collide(t.GetEffectiveShape(ly), mm(0.3) - 10))
               for p in pads for ly in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.B_Cu)):
            cut.append(t)
    for t in cut:
        board.Remove(t)
    return cut


def correct_jacks(board):
    """Move the jack pads from their place in the routing session to the real one and drop the tracks and vias in the way
    there. JACK_FIXUPS joins them again."""
    return drop_blocked(board, jack_pads.correct(board))


def finish(pre, out, *sessions):
    """Import the sessions in order, fill zones, normalise."""
    board = pcbnew.LoadBoard(pre)
    import_sessions(board, sessions)
    remove_dangling(board)
    cut = [correct_lugs(board)]  # kept: letting SWIG collect removed items crashes later board calls
    add_preroutes(board, LUG_FIXUPS)
    remove_dangling(board)  # the ends that LUG_FIXUPS leaves behind
    cut.append(correct_jacks(board))
    remove_dangling(board)
    add_preroutes(board, JACK_FIXUPS)
    add_preroutes(board, FIXUPS)
    add_j4_plane_trim(board)
    if POURS:
        add_power_pours(board)
    add_fet_copper(board)
    for z in board.Zones():
        z.UnFill()
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    check_fet_copper(board)
    # SaveBoard also writes a .kicad_pro beside the board; save in a scratch dir so the
    # generated project file next to the real board stays untouched.
    with tempfile.TemporaryDirectory() as tmp:
        save = Path(tmp) / Path(out).name  # normalize() seeds the UUIDs from the file stem
        pcbnew.SaveBoard(str(save), board)
        normalize(save, STACKUP)
        Path(out).write_text(save.read_text())


def open_count(pre, *sessions):
    """KiCad's unconnected count after importing the sessions and filling In2, before FIXUPS."""
    board = pcbnew.LoadBoard(pre)
    import_sessions(board, sessions)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.BuildConnectivity()
    return board.GetConnectivity().GetUnconnectedCount(False)


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'open':
        print(open_count(sys.argv[2], *sys.argv[3:]))
    elif cmd == 'prep':
        prep(*sys.argv[2:5])
    elif cmd == 'finish':
        finish(sys.argv[2], sys.argv[3], *sys.argv[4:])
