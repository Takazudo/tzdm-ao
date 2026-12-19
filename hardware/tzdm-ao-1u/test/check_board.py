"""Routed-board release checks for tzdm-ao-1u. Run with the KiCad python from the repo root:

    /usr/bin/python3 hardware/tzdm-ao-1u/test/check_board.py [--out FILE] [--no-negative]

On top of check_fit.check (placement, footprints, nets, rail/face envelope, panel holes vs part axes,
KiCad DRC with schematic parity) this asserts the routed state: zero unrouted connections, no
tracks on the AGND plane layer (layout.PLANE_LAYER of the selected routing: In1 for 'a4', In2 for 'a10'),
one continuous filled AGND plane on that layer, every zone filled, the Kelvin
topology of OUT_TIP (drive and sense legs meet only at the J3 tip pad, by geometric copper contact),
the committed fab BOM/CPL against the netlist, the component-spec inventory and the board, placement.json against the board
(the 3D envelope model is built from it) and the 3D envelope checks of cad/assembly3d.py.
It also asserts that no silk text sits under a part body (inside any courtyard on its side) and that the
J4 pinout is on J4's side within silk.J4_PINOUT_REACH of its courtyard. It then rejects nine mutated
copies: missing part, wrong CPL rotation, removed track, shifted jack, moved panel hole, a via and a track
joining the two Kelvin legs mid-segment, the J4 pinout moved under the RV2 body, and a signal track on the
AGND plane layer. Exit 0 only when the
design passes and every mutation is rejected.
"""
from math import hypot
from pathlib import Path
import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

import pcbnew

HERE = Path(__file__).resolve().parent
CAD = HERE.parent / 'cad'
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(CAD))
import check_fit as F  # noqa: E402
import layout as L  # noqa: E402
import silk as S  # noqa: E402

BOARD = 'tzdm-ao-1u'
INVENTORY = ROOT / '.claude/skills/component-spec-audit/references/inventory.json'
PLANE_MIN_FRACTION = 0.80     # plane-layer AGND fill area / board area
CU = {'In1.Cu': pcbnew.In1_Cu, 'In2.Cu': pcbnew.In2_Cu}
PLANE = CU[L.PLANE_LAYER]
INNER = CU[L.INNER_SIGNAL_LAYER]
POS_TOL = 0.001               # CPL / placement.json vs board, mm
CRITICAL_NETS = ['/AO/OUT_TIP', '/AO/OUT_SENSE', '/AO/OUT_FB', '/AO/OUT_DRV', '/AO/SUM_SJ', '/AO/INV_SJ',
                 '/AO/ATTEN_SJ', '/AO/REF5', '/AO/REFN5', '/AO/REF_OUT', '/AO/VCC', '/AO/VEE']


def mm(v):
    return pcbnew.ToMM(v)


def schematic(sch, work):
    out = work / 'net-fields.xml'
    subprocess.run(['kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadxml', '-o', str(out), str(sch)],
                   check=True, capture_output=True)
    root = ET.parse(out).getroot()
    comps = {}
    for c in root.find('components'):
        props = {p.get('name') for p in c.iter('property')}
        fields = {f.get('name'): (f.text or '') for f in c.iter('field')}
        comps[c.get('ref')] = dict(value=c.findtext('value'), footprint=c.findtext('footprint').split(':', 1)[1],
                                   lcsc=fields.get('LCSC', ''), role=fields.get('Role', ''),
                                   bom='exclude_from_bom' not in props and 'dnp' not in props)
    nets = {}
    for n in root.find('nets'):
        for node in n:
            nets[(node.get('ref'), node.get('pin'))] = n.get('name')
    return comps, nets


def routed(board, fails, info):
    for t in board.GetTracks():
        if t.GetClass() != 'PCB_VIA' and t.GetLayer() == PLANE:
            fails.append(f'plane: track on {L.PLANE_LAYER} ({t.GetNetname()})')
            break
    bb = board.GetBoardEdgesBoundingBox()
    area = mm(bb.GetWidth()) * mm(bb.GetHeight())
    plane = None
    for z in board.Zones():
        if not z.IsFilled():
            fails.append(f'zone: {z.GetNetname()} not filled')
        for lay in z.GetLayerSet().Seq():
            polys = z.GetFilledPolysList(lay)
            if lay == PLANE:
                if plane is not None:
                    fails.append(f'plane: more than one zone on {L.PLANE_LAYER}')
                plane = (z.GetNetname(), polys.OutlineCount(), polys.Area() / 1e12)
    if plane is None:
        fails.append(f'plane: no {L.PLANE_LAYER} zone')
    else:
        net, outlines, a = plane
        info['plane'] = dict(layer=L.PLANE_LAYER, net=net, outlines=outlines, area_mm2=round(a, 1), fraction=round(a / area, 3))
        if net != '/AO/AGND' or outlines != 1 or a / area < PLANE_MIN_FRACTION:
            fails.append(f'plane: {L.PLANE_LAYER} {net} {outlines} outlines, {a / area:.2f} of the board')


def _poly(item, layer):
    ps = pcbnew.SHAPE_POLY_SET()
    item.TransformShapeToPolygon(ps, layer, 0, pcbnew.FromMM(0.001), pcbnew.ERROR_INSIDE)
    return ps


def kelvin(board, fails, info):
    """OUT_TIP copper split at the J3 tip pad: U5.4 (sense) and U5.9 (drive) must land in different islands.

    Islands are built from KiCad's geometric contact test on every shared copper layer, so T-junctions
    and vias landing mid-segment join items. Two items touching each other only inside the J3 tip pad
    copper do not join: the pad is the one permitted junction.
    """
    net = '/AO/OUT_TIP'
    tip = next(p for p in board.GetPads() if p.GetNetname() == net and
               p.GetParentFootprint().GetReference() == 'J3' and p.GetNumber() == 'T')
    items = [t for t in board.GetTracks() if t.GetNetname() == net]
    items += [p for p in board.GetPads() if p.GetNetname() == net and p is not tip and
              not (p.GetParentFootprint().GetReference() == 'J3' and p.GetNumber() == 'T')]
    keys = [f'{x.GetParentFootprint().GetReference()}.{x.GetNumber()}' if x.GetClass() == 'PAD' else None for x in items]
    cu = [pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu]
    parent = list(range(len(items)))

    def find(n):
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    def joined(a, b, ly):
        sa, sb = a.GetEffectiveShape(ly), b.GetEffectiveShape(ly)
        if not sa.Collide(sb, 0):
            return False
        if not (tip.IsOnLayer(ly) and tip.GetEffectiveShape(ly).Collide(sa, 0) and tip.GetEffectiveShape(ly).Collide(sb, 0)):
            return True
        pa, pb, pt = _poly(a, ly), _poly(b, ly), _poly(tip, ly)
        pa.BooleanSubtract(pt)
        pb.BooleanSubtract(pt)
        pa.BooleanIntersection(pb)
        return pa.Area() > 1e-6 * 1e12   # more than 1e-6 mm2 of shared copper outside the tip pad

    for i, a in enumerate(items):
        for j in range(i + 1, len(items)):
            if any(items[i].IsOnLayer(ly) and items[j].IsOnLayer(ly) and joined(a, items[j], ly) for ly in cu):
                parent[find(i)] = find(j)
    sense, drive = find(keys.index('U5.4')), find(keys.index('U5.9'))
    lengths = {}
    for leg, root in (('sense', sense), ('drive', drive)):
        lengths[leg] = round(sum(mm(t.GetLength()) for i, t in enumerate(items)
                                 if t.GetClass() == 'PCB_TRACK' and find(i) == root), 2)
    info['kelvin_legs_mm'] = lengths
    if sense == drive:
        fails.append('kelvin: OUT_TIP sense (U5.4) and drive (U5.9) join away from the J3 tip pad')
    for leg, root in (('sense', sense), ('drive', drive)):
        if not any(find(i) == root and any(x.IsOnLayer(ly) and tip.IsOnLayer(ly) and
                                           tip.GetEffectiveShape(ly).Collide(x.GetEffectiveShape(ly), 0) for ly in cu)
                   for i, x in enumerate(items)):
            fails.append(f'kelvin: {leg} leg does not reach the J3 tip pad')


def silkscreen(board, fails, info):
    """No silk text under a part body (any courtyard on its side), and the J4 pinout beside J4 on J4's side."""
    texts = [d for d in board.GetDrawings() if d.GetClass() == 'PCB_TEXT']
    texts += [fp.Reference() for fp in board.GetFootprints() if fp.Reference().IsVisible()]
    court = {ly: [(fp.GetReference(), fp.GetCourtyard(cy)) for fp in board.GetFootprints()]
             for ly, cy in ((pcbnew.F_SilkS, pcbnew.F_CrtYd), (pcbnew.B_SilkS, pcbnew.B_CrtYd))}
    under = []
    for t in texts:
        if t.GetLayer() not in court:
            continue
        rect = pcbnew.SHAPE_RECT(t.GetBoundingBox())
        for ref, cy in court[t.GetLayer()]:
            if cy.OutlineCount() and cy.Collide(rect, 0):
                under.append(f'{t.GetText()!r} on {pcbnew.LayerName(t.GetLayer())} under {ref}')
    for u in under:
        fails.append(f'silk: {u}')
    info['silk_texts_checked'] = len(texts)
    j4 = board.FindFootprintByReference('J4')
    side = pcbnew.B_SilkS if j4.IsFlipped() else pcbnew.F_SilkS
    jc = j4.GetCourtyard(pcbnew.B_CrtYd if j4.IsFlipped() else pcbnew.F_CrtYd)
    pin = [t for t in texts if t.GetText() == S.J4_PINOUT]
    if len(pin) != 1:
        fails.append(f'silk: {len(pin)} J4 pinout texts')
        return
    t = pin[0]
    gap = None
    if t.GetLayer() != side:
        fails.append(f'silk: J4 pinout on {pcbnew.LayerName(t.GetLayer())}, J4 sits on {pcbnew.LayerName(side)}')
    else:
        rect = pcbnew.SHAPE_RECT(t.GetBoundingBox())
        gap = 0.0 if jc.Collide(rect, 0) else next(
            (k / 100 for k in range(1, 1001) if jc.Collide(rect, pcbnew.FromMM(k / 100))), None)
        if gap is None or gap > S.J4_PINOUT_REACH:
            fails.append(f'silk: J4 pinout {gap} mm from the J4 courtyard (limit {S.J4_PINOUT_REACH})')
    p = t.GetPosition()
    info['j4_pinout'] = dict(layer=pcbnew.LayerName(t.GetLayer()), gap_to_j4_courtyard_mm=gap,
                             at=[round(mm(p.x) - L.ORIGIN[0], 3), round(mm(p.y) - L.ORIGIN[1], 3)])


def measure(board, comps, nets, info):
    by_net = {}
    for t in board.GetTracks():
        d = by_net.setdefault(t.GetNetname(), dict(length_mm=0.0, vias=0))
        if t.GetClass() == 'PCB_VIA':
            d['vias'] += 1
        else:
            d['length_mm'] += mm(t.GetLength())
    info['critical_nets'] = {n: dict(length_mm=round(by_net.get(n, {}).get('length_mm', 0), 2),
                                     vias=by_net.get(n, {}).get('vias', 0)) for n in CRITICAL_NETS}
    agnd_vias = [t.GetPosition() for t in board.GetTracks() if t.GetClass() == 'PCB_VIA' and t.GetNetname() == '/AO/AGND']
    info['agnd_vias'] = len(agnd_vias)
    pads = {(fp.GetReference(), p.GetNumber()): p for fp in board.GetFootprints() for p in fp.Pads()}
    dec = {}
    for ref, c in sorted(comps.items()):
        m = re.match(r'(U\d) (VCC|VEE) (decoupling|local)', c['role'])
        if not m:
            continue
        rail = '/AO/' + m.group(2)
        ic = [pads[k] for k in sorted(pads) if k[0] == m.group(1) and pads[k].GetNetname() == rail]
        mine = [p for k, p in pads.items() if k[0] == ref]
        rp = [p for p in mine if p.GetNetname() == rail]
        gp = [p for p in mine if p.GetNetname() == '/AO/AGND']
        d_ic = min(mm((a.GetPosition() - b.GetPosition()).EuclideanNorm()) for a in rp for b in ic) if rp and ic else None
        d_via = min(mm((g.GetPosition() - v).EuclideanNorm()) for g in gp for v in agnd_vias) if gp and agnd_vias else None
        dec[ref] = dict(ic=m.group(1), rail=m.group(2), kind=m.group(3), pad_to_ic_pin_mm=round(d_ic, 2) if d_ic else None,
                        gnd_pad_to_agnd_via_mm=round(d_via, 2) if d_via else None)
    info['decoupling'] = dec


def fab(board, comps, fab_dir, fails, info):
    inv = json.loads(INVENTORY.read_text())
    inv_lcsc = {}
    for line in inv['lines']:
        for p in line.get('placements', []):
            if p['board'] == BOARD and not p.get('dnp'):
                inv_lcsc[p['refdes']] = line.get('lcsc') or ''
    want = {r for r, c in comps.items() if c['bom']}
    bom_refs = {}
    with open(fab_dir / f'{BOARD}-bom.csv', newline='') as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        for ref in row['Designator'].split(','):
            if ref in bom_refs:
                fails.append(f'bom: {ref} listed twice')
            bom_refs[ref] = row
    for ref in sorted(want - set(bom_refs)):
        fails.append(f'bom: {ref} missing')
    for ref in sorted(set(bom_refs) - want):
        fails.append(f'bom: {ref} not a BOM part in the schematic')
    for ref in sorted(want & set(bom_refs)):
        row, c = bom_refs[ref], comps[ref]
        if row['Comment'] != c['value'] or row['Footprint'] != c['footprint'] or row['LCSC Part #'] != c['lcsc']:
            fails.append(f'bom: {ref} row {row} differs from the schematic')
        if ref not in inv_lcsc:
            fails.append(f'bom: {ref} has no {BOARD} placement in the component inventory')
        elif inv_lcsc[ref] != c['lcsc']:
            fails.append(f'bom: {ref} LCSC {c["lcsc"]!r} differs from the inventory {inv_lcsc[ref]!r}')
    info['bom_lines'] = len(rows)
    info['bom_parts'] = len(bom_refs)
    info['bom_without_lcsc'] = sorted({r['Comment'] for r in rows if not r['LCSC Part #']})
    fps = {fp.GetReference(): fp for fp in board.GetFootprints()}
    with open(fab_dir / f'{BOARD}-cpl.csv', newline='') as f:
        cpl = list(csv.DictReader(f))
    seen = set()
    for row in cpl:
        ref = row['Designator']
        seen.add(ref)
        fp = fps.get(ref)
        if fp is None:
            fails.append(f'cpl: {ref} not on the board')
            continue
        p = fp.GetPosition()
        x, y = float(row['Mid X'].removesuffix('mm')), float(row['Mid Y'].removesuffix('mm'))
        if abs(x - mm(p.x)) > POS_TOL or abs(y + mm(p.y)) > POS_TOL:
            fails.append(f'cpl: {ref} at ({x}, {y}), board ({mm(p.x):.4f}, {-mm(p.y):.4f})')
        if abs((float(row['Rotation']) - fp.GetOrientationDegrees()) % 360) > 1e-6 and \
                abs((float(row['Rotation']) - fp.GetOrientationDegrees()) % 360 - 360) > 1e-6:
            fails.append(f'cpl: {ref} rotation {row["Rotation"]}, board {fp.GetOrientationDegrees():g}')
        if row['Layer'] != ('Bottom' if fp.IsFlipped() else 'Top'):
            fails.append(f'cpl: {ref} layer {row["Layer"]} differs from the board')
    for ref in sorted(want - seen):
        fails.append(f'cpl: {ref} missing')
    info['cpl_rows'] = len(cpl)


def placement(board, cad, fails):
    pl = json.loads((cad / 'placement.json').read_text())
    fps = {fp.GetReference(): fp for fp in board.GetFootprints()}
    for ref, p in sorted(pl.items()):
        fp = fps.get(ref)
        if fp is None:
            fails.append(f'placement.json: {ref} not on the board')
            continue
        x, y = F.front(fp.GetPosition().x, fp.GetPosition().y)
        if hypot(x - p['x'], y - p['y']) > POS_TOL or p['side'] != ('B' if fp.IsFlipped() else 'F'):
            fails.append(f'placement.json: {ref} ({p["x"]}, {p["y"]}, {p["side"]}) differs from the board ({x:.3f}, {y:.3f})')
    for ref in sorted(set(fps) - set(pl)):
        fails.append(f'placement.json: {ref} missing')


def check(cad, panel, work, fab_dir):
    pcb, sch = cad / f'{BOARD}.kicad_pcb', cad / f'{BOARD}.kicad_sch'
    fails, info = F.check(pcb, panel, sch, work)
    if info.get('unconnected'):
        fails.append(f'unrouted: {info["unconnected"]} unconnected items')
    comps, nets = schematic(sch, work)
    board = pcbnew.LoadBoard(str(pcb))
    routed(board, fails, info)
    kelvin(board, fails, info)
    silkscreen(board, fails, info)
    measure(board, comps, nets, info)
    fab(board, comps, fab_dir, fails, info)
    placement(board, cad, fails)
    return fails, info


def assembly3d(work):
    """cad/assembly3d.py needs pcbnew and trimesh (KiCad python); run it without writing the GLB."""
    out = work / 'assembly3d.json'
    r = subprocess.run([sys.executable, '-c', 'import sys, json; sys.path.insert(0, sys.argv[1]); import assembly3d as A; '
                        'open(sys.argv[2], "w").write(json.dumps(A.build(None)))', str(CAD), str(out)],
                       capture_output=True, text=True)
    if r.returncode:
        return [f'3d: assembly3d failed {r.stderr[-400:]}'], {}
    rep = json.loads(out.read_text())
    fails = [] if rep['pass'] else [f'3d: envelope check failed {rep}']
    return fails, {k: rep[k] for k in ('front_gap_min', 'front_gap_worst_part', 'bare_depth_from_panel_rear',
                                       'light_column_intrusions', 'envelopes')}


def mutated_tree(root):
    cad = F.mutated_tree(root)
    shutil.copy(CAD / 'placement.json', cad / 'placement.json')
    shutil.copy(CAD / f'{BOARD}-panel.kicad_pcb', cad / f'{BOARD}-panel.kicad_pcb')
    shutil.copytree(CAD / 'fab', cad / 'fab', ignore=shutil.ignore_patterns('3d', 'renders', 'assembly', '*gerber'))
    return cad


def mutate(cad, kind):
    if kind == 'wrong cpl rotation':
        path = cad / 'fab' / f'{BOARD}-cpl.csv'
        rows = path.read_text().splitlines()
        for i, line in enumerate(rows):
            if line.startswith('U5,'):
                parts = line.split(',')
                parts[-1] = f'{(float(parts[-1]) + 90) % 360:g}'
                rows[i] = ','.join(parts)
        path.write_text('\n'.join(rows) + '\n')
        return
    path = cad / (f'{BOARD}-panel.kicad_pcb' if kind == 'moved panel hole' else f'{BOARD}.kicad_pcb')
    b = pcbnew.LoadBoard(str(path))
    fps = {fp.GetReference(): fp for fp in b.GetFootprints()}
    if kind == 'missing part':
        b.Remove(fps['C24'])
    elif kind == 'removed track':
        t = next(t for t in b.GetTracks() if t.GetClass() != 'PCB_VIA' and t.GetNetname() == '/AO/OUT_FB')
        b.Remove(t)
    elif kind in ('kelvin via bridge', 'kelvin track bridge'):
        # join the sense and drive lanes in the middle of their longest parallel inner-layer runs (no shared endpoint)
        lane = {}
        for t in b.GetTracks():
            if t.GetClass() == 'PCB_TRACK' and t.GetNetname() == '/AO/OUT_TIP' and t.GetLayer() == INNER \
                    and t.GetStart().y == t.GetEnd().y:
                w = round(mm(t.GetWidth()), 2)
                if t.GetLength() > lane.get(w, (0, None))[0]:
                    lane[w] = (t.GetLength(), t)
        s, d = lane[0.2][1], lane[0.3][1]
        x = (max(min(s.GetStart().x, s.GetEnd().x), min(d.GetStart().x, d.GetEnd().x)) +
             min(max(s.GetStart().x, s.GetEnd().x), max(d.GetStart().x, d.GetEnd().x))) // 2
        if kind == 'kelvin via bridge':
            # a via on each lane, mid-segment, joined on B.Cu: the legs meet through vias away from the tip pad
            # (the lanes need not be adjacent: since A18 the drive leg can take a lane well above the sense leg)
            ends = []
            for lane in (s, d):
                v = pcbnew.PCB_VIA(b)
                v.SetPosition(pcbnew.VECTOR2I(x, lane.GetStart().y))
                v.SetWidth(pcbnew.FromMM(0.45))
                v.SetDrill(pcbnew.FromMM(0.20))
                v.SetNet(s.GetNet())
                b.Add(v)
                ends.append(v.GetPosition())
            t = pcbnew.PCB_TRACK(b)
            t.SetStart(ends[0])
            t.SetEnd(ends[1])
            t.SetWidth(pcbnew.FromMM(0.15))
            t.SetLayer(pcbnew.B_Cu)
            t.SetNet(s.GetNet())
            b.Add(t)
        else:
            t = pcbnew.PCB_TRACK(b)
            t.SetStart(pcbnew.VECTOR2I(x, s.GetStart().y))
            t.SetEnd(pcbnew.VECTOR2I(x, d.GetStart().y))
            t.SetWidth(pcbnew.FromMM(0.15))
            t.SetLayer(INNER)
            t.SetNet(s.GetNet())
            b.Add(t)
    elif kind == 'track on plane':
        # a signal track dropped onto the AGND plane layer across the middle of the board
        t = pcbnew.PCB_TRACK(b)
        t.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(L.ORIGIN[0] + 20.0), pcbnew.FromMM(L.ORIGIN[1] + 19.5)))
        t.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(L.ORIGIN[0] + 50.0), pcbnew.FromMM(L.ORIGIN[1] + 19.5)))
        t.SetWidth(pcbnew.FromMM(0.15))
        t.SetLayer(PLANE)
        t.SetNet(b.FindNet('/AO/REF5'))
        b.Add(t)
    elif kind == 'silk under body':
        # the J4 pinout dropped onto the front silk at RV2's centre, under the pot body
        t = next(d for d in b.GetDrawings() if d.GetClass() == 'PCB_TEXT' and d.GetText() == S.J4_PINOUT)
        t.SetLayer(pcbnew.F_SilkS)
        t.SetMirrored(False)
        t.SetPosition(fps['RV2'].GetPosition())
    elif kind == 'shifted jack':
        p = fps['J3'].GetPosition()
        fps['J3'].SetPosition(pcbnew.VECTOR2I(p.x + pcbnew.FromMM(0.3), p.y))
    elif kind == 'moved panel hole':
        p = fps['B_RV2'].GetPosition()
        fps['B_RV2'].SetPosition(pcbnew.VECTOR2I(p.x, p.y + pcbnew.FromMM(0.2)))
    pcbnew.SaveBoard(str(path), b)


def run_self(*args):
    r = subprocess.run([sys.executable, __file__, *map(str, args)], capture_output=True, text=True)
    if r.returncode not in (0, 1):
        raise SystemExit(f'subprocess failed: {args}\n{r.stderr[-2000:]}')
    return r


def main():
    if len(sys.argv) > 1 and sys.argv[1] == '--single':
        cad, panel, out = map(Path, sys.argv[2:5])
        with tempfile.TemporaryDirectory() as d:
            fails, info = check(cad, panel, Path(d), cad / 'fab')
        out.write_text(json.dumps(dict(fails=fails, info=info)))
        return 0
    if len(sys.argv) > 1 and sys.argv[1] == '--mutate':
        mutate(Path(sys.argv[2]), sys.argv[3])
        return 0
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', help='write report JSON here')
    ap.add_argument('--no-negative', action='store_true')
    a = ap.parse_args()
    report = {}
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        run_self('--single', CAD, CAD / f'{BOARD}-panel.kicad_pcb', work / 'design.json')
        res = json.loads((work / 'design.json').read_text())
        f3, i3 = assembly3d(work)
        res['fails'] += f3
        res['info']['assembly3d'] = i3
        report['design'] = res
        fails = res['fails']
        print(f'design: {"PASS" if not fails else "FAIL"}  ' + json.dumps(
            {k: v for k, v in res['info'].items() if k not in ('decoupling', 'axis_offsets')}, sort_keys=True))
        for f in fails:
            print('  ', f)
        ok = not fails
        if not a.no_negative:
            report['negative'] = {}
            expect = {'missing part': 'placement', 'wrong cpl rotation': 'cpl', 'removed track': 'unrouted',
                      'shifted jack': 'axis', 'moved panel hole': 'axis', 'kelvin via bridge': 'kelvin',
                      'kelvin track bridge': 'kelvin', 'silk under body': 'silk', 'track on plane': 'plane'}
            for kind, tag in expect.items():
                root = work / kind.replace(' ', '-')
                cad = mutated_tree(root)
                run_self('--mutate', cad, kind)
                run_self('--single', cad, cad / f'{BOARD}-panel.kicad_pcb', root / 'result.json')
                mf = json.loads((root / 'result.json').read_text())['fails']
                hit = [f for f in mf if f.startswith(tag)]
                report['negative'][kind] = dict(rejected=bool(hit), first=hit[:3], total=len(mf))
                print(f'negative {kind}: {"REJECTED" if hit else "NOT REJECTED"} ({len(mf)} findings; {hit[:1]})')
                ok &= bool(hit)
    if a.out:
        Path(a.out).write_text(json.dumps(report, indent=1, sort_keys=True) + '\n')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
