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
sys.path.insert(0, str(HERE))
import layout as L  # noqa: E402
from kutil import mm, pt, frame, dim, npth_footprint, normalize, text  # noqa: E402

CAD = HERE.parent
REPO = CAD.parents[2]
LIB = REPO / 'hardware/shared/lib/tzdm-ao.pretty'
SCH = CAD / 'tzdm-ao-3u.kicad_sch'
OUT = CAD / 'tzdm-ao-3u.kicad_pcb'

FRONT = {**L.STATIONS, **L.LEDS}

# B-side packing order: anchor, then satellites. Targets are frame coordinates.
GROUPS = [
    ('U1', (L.AXIS_X, 14.0), ['C7', 'C8', 'C9', 'C10', 'RN1', 'C26']),
    ('U6', (L.AXIS_X, 16.0), ['C3', 'C4', 'C5', 'R6', 'TP4', 'TP5']),
    ('U2', (L.AXIS_X, 41.5), ['C11', 'C12', 'C13', 'C14', 'RN2', 'RN3', 'C23', 'C24', 'C25',
                             'R11', 'R12', 'R13', 'R14', 'TP6']),
    (None, (L.AXIS_X, 53.6), ['D1', 'D2', 'R1', 'R2', 'C1', 'C2', 'TP1', 'TP2', 'TP3']),
    ('U3', (L.AXIS_X, 114.0), ['C15', 'C16', 'C17', 'C18', 'C6', 'R15', 'R16', 'R17', 'R18']),
    ('U5', (2.5, 86.0), ['C21', 'C22', 'R3', 'R4', 'R5', 'R7', 'R8', 'R9', 'R10', 'D3', 'D4']),
    ('U4', (12.0, 104.0), ['C19', 'C20', 'R28', 'R29', 'R30']),
    (None, (L.AXIS_X, 80.0), ['R19', 'R20', 'R21']),
    (None, (L.AXIS_X, 95.0), ['R22', 'R23', 'R24']),
    (None, (L.AXIS_X, 108.0), ['R25', 'R26', 'R27']),
    # Lamp bridges sit beside their lamp on the panel side, keeping LED current loops
    # off the B side where the summing and Kelvin loops live.
    (None, L.LEDS['D9'], ['D5', 'D6', 'D7', 'D8'], 'F'),
    (None, L.LEDS['D14'], ['D10', 'D11', 'D12', 'D13'], 'F'),
    (None, (L.AXIS_X, 115.5), ['D15', 'D16', 'D17', 'D18'], 'F'),
]
# Tight panel-side fit for the OUT bridge around the OUT and CLIP lamps: (target, rotations).
HINTS = {
    'D15': ((1.8, 112.7), (90, 270)),
    'D16': ((13.1, 112.7), (90, 270)),
    'D17': ((L.AXIS_X, 112.0), (90, 270)),
    'D18': ((L.AXIS_X, 116.5), (0, 180)),
}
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
    tb.SetRevision('A5-placement')
    tb.SetComment(0, 'Placement only, not routed. HOLD.')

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
        j4.SetPosition(pt(*L.J4_PIN1))
        # Flip mirrors pad offsets in X about the anchor; put the pad row centred on the axis.
        xs = [frame(p.GetPosition())[0] for p in j4.Pads()]
        j4.Move(pt(L.AXIS_X - (min(xs) + max(xs)) / 2, 0) - pt(0, 0))
        add(j4)
        report['back']['J4'] = [round(frame(j4.GetPosition())[0], 4), round(frame(j4.GetPosition())[1], 4), 0]
        placed_b.append(rect_of(j4, pcbnew.B_CrtYd))

    npth_footprint(board, 'MH1', 'M3 hex standoff 9.0 mm (board only)', L.STANDOFF,
                   L.STANDOFF_HOLE, keepout=L.STANDOFF_KEEPOUT)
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

    def pack(ref, target, side='B'):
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
        cands = sorted(((abs(y - target[1]) + 0.35 * abs(x - target[0]) + 0.01 * i, x, y, rot, r)
                        for x in gx for y in gy for i, (rot, r) in enumerate(options)))
        for _, x, y, rot, r in cands:
            box = [r[0] + x, r[1] + y, r[2] + x, r[3] + y]
            if box[0] < lim[0] or box[1] < lim[1] or box[2] > lim[2] or box[3] > lim[3]:
                continue
            if any(overlaps(box, o) for o in placed) or any(overlaps(box, o, 0) for o in tht_keep):
                continue
            fp.SetOrientationDegrees(rot)
            fp.SetPosition(pt(x, y))
            placed.append(box)
            add(fp)
            report['back' if back else 'front'][ref] = [round(x, 4), round(y, 4), rot]
            return (x, y)
        print(json.dumps(report))
        raise SystemExit(f'packer: no room for {ref}')

    for anchor, target, sats, *side in GROUPS:
        side = side[0] if side else 'B'
        if anchor and anchor in fps:
            target = pack(anchor, target, side)
        for ref in sats:
            if ref in fps:
                pack(ref, target, side)

    missing = [r for r in fps if r not in report['front'] and r not in report['back']]
    for ref in missing:  # mutation paths only; normal runs place everything
        pack(ref, (L.AXIS_X, 60))

    if mutate and mutate.get('overlap'):
        a, b = mutate['overlap']
        fps[b].SetPosition(fps[a].GetPosition())

    annotate(board)
    return board, report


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
    text(board, f'tzdm-ao-3u card  {L.CARD_W:.2f} x {L.CARD_H:.2f}  0.8 mm 4L  placement only (HOLD)',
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
        save = Path(tmp) / 'board.kicad_pcb'
        pcbnew.SaveBoard(str(save), board)
        normalize(save, STACKUP)
        Path(a.out).write_text(save.read_text())
    if a.report:
        Path(a.report).write_text(json.dumps(report, indent=1, sort_keys=True) + '\n')
    print('front', len(report['front']), 'back', len(report['back']))


if __name__ == '__main__':
    main()
