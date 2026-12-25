#!/usr/bin/python3
"""Generate cad/tzdm-ao-3u.kicad_pcb deterministically from the native netlist.

Run with the KiCad 10 pcbnew interpreter from the repository root:
    /usr/bin/python3 hardware/tzdm-ao-3u/cad/gen/gen_board.py [--netlist X.xml] [--out PATH]

Placement only: no tracks, vias or zones. Panel-facing parts sit at the fixed
stations in layout.py; every other part goes on the B side through a greedy
courtyard packer with fixed group targets, so the result is reproducible.
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

import pcbnew

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / 'shared/gen')]
import jack_pads  # noqa: E402
import layout as L  # noqa: E402
from preroutes import keepouts, part_keepouts  # noqa: E402
from kutil import mm, pt, frame, dim, npth_footprint, normalize, text  # noqa: E402

CAD = HERE.parent
REPO = CAD.parents[2]
LIB = REPO / 'hardware/shared/lib/tzdm-ao.pretty'
SCH = CAD / 'tzdm-ao-3u.kicad_sch'
OUT = CAD / 'tzdm-ao-3u.kicad_pcb'

FRONT = {**L.STATIONS, **L.LEDS}

# B-side packing order: anchor, then satellites. Targets are frame coordinates.
GROUPS = [
    # Decouplers are written REF@IC.PIN: their target is that supply pad, so the
    # nearest free site wins. TSSOP-14 courtyards (6.0 x 7.7) do not fit the 5.9 axis
    # bands between jack pads, so U2 stays in the pot region; U1 fits turned 90 degrees
    # right of J1 (below). The clamp diodes and their 1k series resistors sit at U1, keeping
    # the high-impedance clamp nodes short; IN_PROT/CV_PROT from U5 are source-driven,
    # held by R7/R9 at the switch. U6 (MSOP-8) fits a side strip beside U1 and drives the
    # low-impedance 10 uF REF_OUT node.
    ('U5', (L.AXIS_X, 93.3), ['C21@U5.11', 'C22@U5.2', 'R7', 'R9', 'R3', 'R4', 'R5']),
    (None, (L.AXIS_X, 55.0), ['D1', 'D2', 'R1', 'R2', 'C1', 'C2', 'TP1', 'TP2', 'TP3']),
    ('U2', (L.AXIS_X, 41.5), ['C11@U2.4', 'C12@U2.11', 'C13@U2.4', 'C14@U2.11', 'RN2', 'RN3',
                             'C23', 'C24', 'C25', 'R11', 'R13', 'R12', 'R14']),
    # A18: U1 (input buffers, +/-5 V references) sits right of J1 between the IN and OFFSET CV
    # jacks, packed after the supply group and U2 so the supply stays beside J4. This keeps the
    # source-driven IN_PROT/CV_PROT runs from U5 and the REF_OUT feed from U6 short.
    ('U1', (L.AXIS_X + 5.2, 72.0), ['C7@U1.4', 'C8@U1.11', 'C9@U1.4', 'C10@U1.11',
                                   'D3@U1.3', 'R8@U1.3', 'D4@U1.5', 'R10@U1.5', 'RN1', 'C26']),
    ('U3', (L.AXIS_X, 114.0), ['C15@U3.4', 'C16@U3.11', 'C17@U3.4', 'C18@U3.11', 'C6', 'R15',
                               'R16', 'R17', 'R18']),
    ('U4', (L.AXIS_X + 5.6, 97.0), ['C19@U4.8', 'C20@U4.4', 'R28', 'R29', 'R30']),
    ('U6', (L.AXIS_X + 4.55, 73.0), ['C3@U6.2', 'C4', 'R6', 'C5']),
    # A22: the A20 soft-start (Q1/Q2 and their gate networks) goes on the panel side in the free band
    # between the RV2 pins and the J1 courtyard, above the B-side SS14s (D1, D2) and fusible resistors
    # (R1, R2) it sits between, so the B-side A18 placement is unchanged. Gate parts pack at the gate pad.
    ('Q1', (8.5, 52.5), ['C27@Q1.1', 'R33@Q1.1', 'R32@Q1.1', 'C28@Q1.1', 'R31@Q1.3'], 'F'),
    ('Q2', (15.0, 52.5), ['C29@Q2.1', 'R36@Q2.1', 'R35@Q2.1', 'C30@Q2.1', 'R34@Q2.3'], 'F'),
    (None, (L.AXIS_X, 32.0), ['TP4', 'TP5', 'TP6']),
    # Lamp bridges sit beside their lamp on the panel side, keeping LED current loops
    # off the B side where the summing and Kelvin loops live.
    (None, L.LEDS['D9'], ['D5', 'D6', 'D7', 'D8'], 'F'),
    (None, L.LEDS['D14'], ['D10', 'D11', 'D12', 'D13'], 'F'),
    (None, (L.AXIS_X, 115.5), ['D15', 'D16', 'D17', 'D18'], 'F'),
    # Lamp half-reference dividers and sense resistors join the bridges on the panel side;
    # only the U3 drive/sense/half nets cross to B.
    (None, L.LEDS['D9'], ['R21', 'R19', 'R20'], 'F'),
    (None, L.LEDS['D14'], ['R24', 'R22', 'R23'], 'F'),
    (None, (L.AXIS_X, 111.0), ['R27', 'R25', 'R26'], 'F'),
]
# Tight panel-side fit for the OUT bridge around the OUT and CLIP lamps: (target, rotations).
HINTS = {
    'D15': ((1.8, 112.7), (90, 270)),
    'D16': ((13.1, 112.7), (90, 270)),
    'D17': ((L.AXIS_X, 112.0), (90, 270)),
    'D18': ((L.AXIS_X, 116.5), (0, 180)),
    # FAULT_N pull-up beside U5 pin 10, left of the OUT_TIP drive stub's keep-out.
    'R5': ((4.9, 95.75), (0,)),
}
# U5 turned so its D4/D3 edge (pins 4-9: OUT_TIP, OUT_SENSE, OUT_DRV) faces J3 and U3,
# and its D1/D2 edge (IN_PROT, CV_PROT) faces U1.
# U4 keeps pins 5-8 facing U5: its CLIP_N / REFN5 stubs in preroutes.py are written for that.
FIXED_ROT = {'U5': 180, 'U4': 90}
REVISION = 'A25'
STEP = 0.25
GAP = 0.02
EDGE = 0.25      # B courtyard to card edge
THT_CLEAR = 0.35  # B courtyard to through-hole pad copper
FRONT_ROT = {'D9': 0, 'D14': 0, 'D19': 90, 'D20': 270}

STACKUP = '''		(stackup
			(layer "F.SilkS" (type "Top Silk Screen"))
			(layer "F.Paste" (type "Top Solder Paste"))
			(layer "F.Mask" (type "Top Solder Mask") (thickness 0))
			(layer "F.Cu" (type "copper") (thickness 0.035))
			(layer "dielectric 1" (type "prepreg") (color "FR4 natural") (thickness 0.0994) (material "3313") (epsilon_r 4.1) (loss_tangent 0.02))
			(layer "In1.Cu" (type "copper") (thickness 0.0152))
			(layer "dielectric 2" (type "core") (color "FR4 natural") (thickness 0.5) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
			(layer "In2.Cu" (type "copper") (thickness 0.0152))
			(layer "dielectric 3" (type "prepreg") (color "FR4 natural") (thickness 0.0994) (material "3313") (epsilon_r 4.1) (loss_tangent 0.02))
			(layer "B.Cu" (type "copper") (thickness 0.035))
			(layer "B.Mask" (type "Bottom Solder Mask") (thickness 0))
			(layer "B.Paste" (type "Bottom Solder Paste"))
			(layer "B.SilkS" (type "Bottom Silk Screen"))
			(copper_finish "ENIG")
			(dielectric_constraints no)
		)
'''


def export_netlist(path):
    subprocess.run(['kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadxml',
                    '-o', str(path), str(SCH)], check=True, capture_output=True)


def read_netlist(path):
    root = ET.parse(path).getroot()
    comps = {}
    for c in root.find('components'):
        sheet = c.find('sheetpath').get('tstamps')
        comps[c.get('ref')] = {
            'value': c.findtext('value'),
            'footprint': c.findtext('footprint'),
            'fields': {f.get('name'): (f.text or '') for f in c.find('fields')},
            'path': sheet + c.findtext('tstamps').split()[0],  # multi-unit: first unit's uuid
            'sheetname': c.find('sheetpath').get('names'),
            'props': {p.get('name'): p.get('value') for p in c.findall('property')},
        }
    pads = {}
    for n in root.find('nets'):
        for node in n.findall('node'):
            pads[(node.get('ref'), node.get('pin'))] = n.get('name')
    return comps, pads


def rect_of(fp, layer):
    fp.BuildCourtyardCaches()
    poly = fp.GetCourtyard(layer)
    if poly.OutlineCount():
        bb = poly.BBox()
    else:  # test pads carry no courtyard: pad extent plus 0.25
        bb = fp.GetBoundingBox(False)
        bb.Inflate(mm(0.25))
    x0, y0 = frame(bb.GetOrigin())
    x1, y1 = frame(bb.GetEnd())
    return [x0, y0, x1, y1]


def overlaps(a, b, gap=GAP):
    return not (a[2] + gap <= b[0] or b[2] + gap <= a[0] or a[3] + gap <= b[1] or b[3] + gap <= a[1])


def build(netlist, mutate=None):
    comps, padnets = read_netlist(netlist)
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(4)
    ds = board.GetDesignSettings()
    ds.SetBoardThickness(mm(L.CARD_T))
    ds.SetAuxOrigin(pt(0, 0))
    ds.SetGridOrigin(pt(0, 0))
    tb = board.GetTitleBlock()
    tb.SetTitle('tzdm-ao-3u card')
    tb.SetRevision(REVISION)
    tb.SetComment(0, 'Routed card; prototype release candidate, not yet built.')

    nets = {}
    for name in sorted(set(padnets.values())):
        ni = pcbnew.NETINFO_ITEM(board, name)
        board.Add(ni)
        nets[name] = ni

    # Edge.Cuts
    x0, y0 = L.CARD_X0, L.CARD_Y0
    x1, y1 = x0 + L.CARD_W, y0 + L.CARD_H
    for a, b in [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]:
        s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(pt(*a)); s.SetEnd(pt(*b))
        s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.05))
        board.Add(s)

    fps = {}
    for ref in sorted(comps, key=lambda r: (re.sub(r'\d', '', r), int(re.sub(r'\D', '', r) or 0))):
        c = comps[ref]
        lib, name = c['footprint'].split(':')
        if mutate and mutate.get('footprint', {}).get(ref):
            name = mutate['footprint'][ref]
        fp = pcbnew.FootprintLoad(str(LIB), name)
        if name == L.POT_FP:  # as in the routing session; route.py finish corrects them
            for p in fp.Pads():
                if p.GetNumber() in '45':
                    at = p.GetFPRelativePosition()
                    p.SetFPRelativePosition(pcbnew.VECTOR2I(mm(L.LUG_X_SESSION) * (1 if at.x > 0 else -1), at.y))
                    p.SetSize(pcbnew.VECTOR2I(mm(L.LUG_W_SESSION), p.GetSize().y))
        if name == jack_pads.FP:
            jack_pads.change(fp, to_session=True)
        fp.SetFPIDAsString(f'{lib}:{name}')
        fp.SetReference(ref)
        fp.SetValue(c['value'])
        for k, v in c['fields'].items():
            if k == 'Footprint':
                continue
            fp.SetField(k, v)
            fld = fp.GetField(k)
            fld.SetVisible(False)
            fld.SetLayer(pcbnew.F_Fab)
        fp.Reference().SetLayer(pcbnew.F_Fab)
        fp.Value().SetLayer(pcbnew.F_Fab)
        for item in fp.GraphicalItems():
            if item.GetLayer() == pcbnew.F_SilkS and item.GetClass() in ('PCB_TEXT', 'FP_TEXT'):
                item.SetLayer(pcbnew.F_Fab)
        fp.SetPath(pcbnew.KIID_PATH(c['path']))
        fp.SetSheetname(c['props'].get('Sheetname', ''))
        fp.SetSheetfile(c['props'].get('Sheetfile', ''))
        for pad in fp.Pads():
            net = padnets.get((ref, pad.GetNumber()))
            if net:
                pad.SetNet(nets[net])
        fps[ref] = fp

    if mutate and mutate.get('drop'):
        for ref in mutate['drop']:
            fps.pop(ref)

    placed_b = []
    placed_f = []
    tht_keep = []
    report = {'front': {}, 'back': {}}

    for ref in sorted(fps):
        board.Add(fps[ref])

    def add(fp):
        if fp.GetParent() is None:
            board.Add(fp)

    # Front: panel-facing parts at fixed stations.
    for ref, (x, y) in FRONT.items():
        if ref not in fps:
            continue
        fp = fps[ref]
        if mutate and ref in mutate.get('shift', {}):
            dx, dy = mutate['shift'][ref]
            x, y = x + dx, y + dy
        fp.SetPosition(pt(x, y))
        fp.SetOrientationDegrees(FRONT_ROT.get(ref, 0))
        add(fp)
        report['front'][ref] = [round(x, 4), round(y, 4), FRONT_ROT.get(ref, 0)]
        placed_f.append(rect_of(fp, pcbnew.F_CrtYd))

    j4 = fps.get('J4')
    if j4:
        j4.Flip(j4.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
        j4.SetOrientationDegrees(0)
        j4.SetPosition(pt(0, 0))
        # Put the pad grid's top-left centre on J4_PADS whatever the flip did to the offsets.
        xy = [frame(p.GetPosition()) for p in j4.Pads()]
        j4.Move(pt(L.J4_PADS[0] - min(x for x, _ in xy), L.J4_PADS[1] - min(y for _, y in xy)) - pt(0, 0))
        p1 = next(frame(p.GetPosition()) for p in j4.Pads() if p.GetNumber() == '1')
        if abs(p1[1] - L.J4_ROWS_Y[1]) > 1e-6:
            raise SystemExit(f'J4 pin 1 at {p1}: the -12 V row must be the bottom row')
        add(j4)
        report['back']['J4'] = [round(frame(j4.GetPosition())[0], 4), round(frame(j4.GetPosition())[1], 4), 0]
        placed_b.append(rect_of(j4, pcbnew.B_CrtYd))

    npth_footprint(board, 'MH1', 'M3 hex standoff 10.0 mm (board only)', L.STANDOFF,
                   L.STANDOFF_HOLE, keepout=L.STANDOFF_KEEPOUT)
    placed_b.extend(keepouts('B'))
    placed_b.extend(L.J4_END_STOPS)
    placed_f.extend(keepouts('F'))
    sx, sy = L.STANDOFF
    r = L.STANDOFF_KEEPOUT / 2
    placed_b.append([sx - r, sy - r, sx + r, sy + r])
    placed_f.append([sx - r, sy - r, sx + r, sy + r])

    for fp in list(board.GetFootprints()):
        for pad in fp.Pads():
            if pad.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH):
                bb = pad.GetBoundingBox()
                a = frame(bb.GetOrigin()); b = frame(bb.GetEnd())
                tht_keep.append([a[0] - THT_CLEAR, a[1] - THT_CLEAR, b[0] + THT_CLEAR, b[1] + THT_CLEAR])

    lim = [L.CARD_X0 + EDGE, L.CARD_Y0 + EDGE, L.CARD_X0 + L.CARD_W - EDGE, L.CARD_Y0 + L.CARD_H - EDGE]
    xs = [lim[0] + i * STEP for i in range(int((lim[2] - lim[0]) / STEP) + 1)]
    ys = [lim[1] + i * STEP for i in range(int((lim[3] - lim[1]) / STEP) + 1)]

    courts = {'B': [], 'F': []}  # courtyards packed so far, for pre-route stub checks

    def pad_xy(ref, num):
        return frame(next(p for p in fps[ref].Pads() if p.GetNumber() == num).GetPosition())

    def pack(ref, target, side='B', euclid=False):
        fp = fps[ref]
        back = side == 'B'
        placed = placed_b if back else placed_f
        layer = pcbnew.B_CrtYd if back else pcbnew.F_CrtYd
        if fp.IsFlipped() != back:
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
        two = len(fp.Pads()) <= 2
        rots = (0, 90) if two else (0, 90, 180, 270)
        if ref in HINTS:
            target, rots = HINTS[ref]
        if ref in FIXED_ROT:
            rots = (FIXED_ROT[ref],)
        options = []
        for rot in rots:
            fp.SetOrientationDegrees(rot)
            fp.SetPosition(pt(0, 0))
            r = rect_of(fp, layer)
            options.append((rot, r))
        gx, gy = xs, ys
        if ref in HINTS:  # fine local grid for the tight lamp-row fit
            gx = [round(target[0] + 0.01 * i, 3) for i in range(-200, 201)]
            gy = [round(target[1] + 0.01 * i, 3) for i in range(-200, 201)]
        def cost(x, y, r):
            if euclid:  # distance from the target pad to the nearer courtyard edge centre
                cx, cy = x + (r[0] + r[2]) / 2, y + (r[1] + r[3]) / 2
                return ((cx - target[0]) ** 2 + (cy - target[1]) ** 2) ** 0.5
            return abs(y - target[1]) + 0.35 * abs(x - target[0])
        cands = sorted(((cost(x, y, r) + 0.01 * i, x, y, rot, r)
                        for x in gx for y in gy for i, (rot, r) in enumerate(options)))
        for _, x, y, rot, r in cands:
            box = [r[0] + x, r[1] + y, r[2] + x, r[3] + y]
            if box[0] < lim[0] or box[1] < lim[1] or box[2] > lim[2] or box[3] > lim[3]:
                continue
            if any(overlaps(box, o) for o in placed) or any(overlaps(box, o, 0) for o in tht_keep):
                continue
            fp.SetOrientationDegrees(rot)
            fp.SetPosition(pt(x, y))
            # Stubs pre-routed from this part's pads must also clear what is already placed.
            stubs = part_keepouts(ref, side, box, pad_xy)
            if any(overlaps(s, o, 0) for s in stubs for o in courts[side]):
                continue
            placed.append(box)
            courts[side].append(box)
            add(fp)
            placed.extend(stubs)
            report['back' if back else 'front'][ref] = [round(x, 4), round(y, 4), rot]
            return (x, y)
        print(json.dumps(report))
        raise SystemExit(f'packer: no room for {ref}')

    for anchor, target, sats, *side in GROUPS:
        side = side[0] if side else 'B'
        if anchor and anchor in fps:
            target = pack(anchor, target, side)
        for ref in sats:
            pin = None
            if '@' in ref:
                ref, pin = ref.split('@')
            if ref not in fps:
                continue
            if pin:
                ic, num = pin.split('.')
                pad = next(p for p in fps[ic].Pads() if p.GetNumber() == num)
                pack(ref, frame(pad.GetPosition()), side, euclid=True)
            else:
                pack(ref, target, side)

    missing = [r for r in fps if r not in report['front'] and r not in report['back']]
    for ref in missing:  # mutation paths only; normal runs place everything
        pack(ref, (L.AXIS_X, 60))

    if mutate and mutate.get('overlap'):
        a, b = mutate['overlap']
        fps[b].SetPosition(fps[a].GetPosition())

    silk(board)
    annotate(board)
    return board, report


def _blockers(board, back):
    """Exposed copper and existing silk on one side, as frame rectangles."""
    side_cu = pcbnew.B_Cu if back else pcbnew.F_Cu
    side_silk = pcbnew.B_SilkS if back else pcbnew.F_SilkS
    pads, silks = [], []
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.IsOnLayer(side_cu) or pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                pads.append(bbox_frame(pad.GetBoundingBox()))
        for item in fp.GraphicalItems():
            if item.GetLayer() == side_silk:
                silks.append(bbox_frame(item.GetBoundingBox()))
    for d in board.GetDrawings():
        if d.GetLayer() == side_silk:
            silks.append(bbox_frame(d.GetBoundingBox()))
    return pads, silks


def bbox_frame(bb):
    a, b = frame(bb.GetOrigin()), frame(bb.GetEnd())
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])]


SILK_H = 0.8      # JLCPCB minimum legible height 0.8 at 0.15 stroke (recommended 1.0)
SILK_PAD = 0.15   # silk to exposed copper
SILK_EDGE = 0.25


def _fits(box, pads, silks):
    lim = [L.CARD_X0 + SILK_EDGE, L.CARD_Y0 + SILK_EDGE, L.CARD_X0 + L.CARD_W - SILK_EDGE,
           L.CARD_Y0 + L.CARD_H - SILK_EDGE]
    if box[0] < lim[0] or box[1] < lim[1] or box[2] > lim[2] or box[3] > lim[3]:
        return False
    return not any(overlaps(box, o, SILK_PAD) for o in pads) and not any(overlaps(box, o, 0.1) for o in silks)


def place_text(board, value, back, target, angles=(0, 90), radius=3.0, size=SILK_H, thick=0.15):
    """Put a silk text at the free site nearest to target that clears copper, silk and edge."""
    pads, silks = _blockers(board, back)
    layer = pcbnew.B_SilkS if back else pcbnew.F_SilkS
    t = text(board, value, target, layer, size=size, thick=thick, mirrored=back)
    n = int(radius / 0.25)
    sites = sorted(((dx * dx + dy * dy, i, dx * 0.25, dy * 0.25, ang) for i, ang in enumerate(angles)
                    for dx in range(-n, n + 1) for dy in range(-n, n + 1)))
    for _, _, dx, dy, ang in sites:
        t.SetTextAngleDegrees(ang)
        t.SetPosition(pt(target[0] + dx, target[1] + dy))
        if _fits(bbox_frame(t.GetBoundingBox()), pads, silks):
            return t
    board.Remove(t)
    return None


def silk(board):
    """Board marking, J4 pinout and reference designators where they fit; every part is
    also on the Fab-layer assembly drawing (cad/fab/assembly)."""
    placed = {}
    for value, target in (('tzdm ao-3u', (L.AXIS_X, 34.0)), (REVISION, (L.AXIS_X, 37.0))):
        # B (rear, visible in the case) first, then F (visible on the bare card).
        side = 'B' if place_text(board, value, True, target, angles=(90, 0), radius=25, size=1.0) else (
            'F' if place_text(board, value, False, target, angles=(0, 90), radius=25, size=1.0) else None)
        placed[value] = side
    j4 = next((f for f in board.GetFootprints() if f.GetReference() == 'J4'), None)
    if j4:
        # Cable polarity: the ribbon's red stripe is the -12 V wire on pins 1-2 (A16, j4-power-connector).
        # "-12" sits nearest pin 1, "RED STRIPE" next to it, "+12" above the top row.
        for num, label, dy, rad in (('1', '-12', 2.6, 7.0), ('1', 'RED STRIPE', 6.0, 10.0), ('9', '+12', -2.6, 7.0)):
            p = next(p for p in j4.Pads() if p.GetNumber() == num)
            x, y = frame(p.GetPosition())
            placed[f'J4.{num} {label}'] = place_text(board, label, True, (x, y + dy), angles=(90, 0),
                                                     radius=rad, size=0.8) is not None
    refs = []
    for fp in sorted(board.GetFootprints(), key=lambda f: f.GetReference()):
        if fp.GetAttributes() & pcbnew.FP_BOARD_ONLY:
            continue
        x, y = frame(fp.GetPosition())
        if place_text(board, fp.GetReference(), fp.IsFlipped(), (x, y), radius=2.5):
            refs.append(fp.GetReference())
    board.silk_report = {'marks': placed, 'refs_on_silk': refs}


def annotate(board):
    """Dimensions on User.Drawings for the exported drawing (frame = panel front, mm)."""
    x0, y0 = L.CARD_X0, L.CARD_Y0
    x1, y1 = x0 + L.CARD_W, y0 + L.CARD_H
    dim(board, (x0, y0), (x1, y0), -4, orthogonal='h')
    dim(board, (x0, y0), (x0, y1), -4, orthogonal='v')
    dim(board, (0, 0), (x0, y0), -8, orthogonal='h')
    dim(board, (0, 0), (x0, y0), 10, orthogonal='v')
    stations = sorted(list(L.STATIONS.values()) + [L.STANDOFF, L.J4_PIN1[::1]], key=lambda p: p[1])
    for i, (x, y) in enumerate(stations):
        dim(board, (x1, y0), (x1, y), 3 + 2.2 * i, orthogonal='v')
    dim(board, (x0, y1), (L.AXIS_X, y1), 3, orthogonal='h')
    text(board, f'tzdm-ao-3u card  {L.CARD_W:.2f} x {L.CARD_H:.2f}  0.8 mm 4L  {REVISION}',
         (x1 + 22, L.PANEL_H / 2), pcbnew.Dwgs_User, size=1.0, thick=0.1, angle=90)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--netlist')
    ap.add_argument('--out', default=str(OUT))
    ap.add_argument('--mutate', help='JSON mutation for negative tests')
    ap.add_argument('--report')
    a = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        net = Path(a.netlist) if a.netlist else Path(tmp) / 'net.xml'
        if not a.netlist:
            export_netlist(net)
        board, report = build(net, json.loads(a.mutate) if a.mutate else None)
        report['silk'] = getattr(board, 'silk_report', {})
        save = Path(tmp) / 'board.kicad_pcb'
        pcbnew.SaveBoard(str(save), board)
        normalize(save, STACKUP)
        Path(a.out).write_text(save.read_text())
    if a.report:
        Path(a.report).write_text(json.dumps(report, indent=1, sort_keys=True) + '\n')
    print('front', len(report['front']), 'back', len(report['back']))


if __name__ == '__main__':
    main()
