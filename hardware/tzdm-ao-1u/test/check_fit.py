"""Fit checks for tzdm-ao-1u (placement phase). Run with the KiCad python from the repo root:

    /usr/bin/python3 hardware/tzdm-ao-1u/test/check_fit.py [--out DIR] [--no-negative]

Checks the committed board and panel against the native schematic netlist and the
shared geometry in cad/layout.py, runs KiCad DRC (courtyards, schematic parity) and
then proves the checks bite by rejecting four mutated copies. Unrouted connections
are expected in this phase: they are counted and reported, never hidden.
Exit 0 only when the real design passes and every mutation is rejected.
"""
from math import hypot
from pathlib import Path
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

import pcbnew

HERE = Path(__file__).resolve().parent
CAD = HERE.parent / 'cad'
sys.path.insert(0, str(CAD))
import layout as L  # noqa: E402

AXIS_TOL = 0.05          # panel hole centre vs part axis
THT_RELIEF = 0.60        # rear SMT courtyard vs front THT pad (matches gen_board.py)
# Rev A24, approved by the owner on 2026-12-24: the corrected lugs are 0.9 mm nearer to these three parts, so only LUG_RELIEF
# is left from their courtyard to the outline of the lug pad. Open: hand-solder the lugs of a real board before ordering.
LUG_EXCEPTIONS = {('U2', 'RV1.4'), ('U2', 'RV1.5'), ('D2', 'RV2.4'), ('R23', 'RV2.5')}
LUG_RELIEF = 0.20


def mm(v):
    return pcbnew.ToMM(v)


def front(x, y):
    return mm(x) - L.ORIGIN[0], mm(y) - L.ORIGIN[1]


def edges(board):
    """Outline extent from Edge.Cuts geometry (endpoints, not the stroked bounding box)."""
    xs, ys = [], []
    for d in board.GetDrawings():
        if d.GetLayer() == pcbnew.Edge_Cuts:
            for p in (d.GetStart(), d.GetEnd()):
                x, y = front(p.x, p.y)
                xs.append(x)
                ys.append(y)
    return min(xs), min(ys), max(xs), max(ys)


def netlist(sch, out):
    subprocess.run(['kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadxml', '-o', str(out), str(sch)],
                   check=True, capture_output=True)
    root = ET.parse(out).getroot()
    comps = {}
    for c in root.find('components'):
        comps[c.get('ref')] = dict(value=c.findtext('value'), footprint=c.findtext('footprint'),
                                   path=c.find('sheetpath').get('tstamps') + c.findtext('tstamps').split()[0])
    nets = {}
    for n in root.find('nets'):
        for node in n:
            nets[(node.get('ref'), node.get('pin'))] = n.get('name')
    return comps, nets


def drc(pcb, out, parity=True):
    cmd = ['kicad-cli', 'pcb', 'drc', '--severity-all', '--format', 'json', '-o', str(out)]
    if parity:
        cmd.append('--schematic-parity')
    subprocess.run(cmd + [str(pcb)], check=True, capture_output=True)
    return json.loads(Path(out).read_text())


def check(board_path, panel_path, sch, work):
    fails, info = [], {}
    comps, nets = netlist(sch, work / 'net.xml')
    board = pcbnew.LoadBoard(str(board_path))
    seen = {}
    for fp in board.GetFootprints():
        seen.setdefault(fp.GetReference(), []).append(fp)
    # placement completeness, identity and nets
    for ref, c in sorted(comps.items()):
        fps = seen.get(ref, [])
        if len(fps) != 1:
            fails.append(f'placement: {ref} placed {len(fps)} times')
            continue
        fp = fps[0]
        lib = f'{fp.GetFPID().GetLibNickname()}:{fp.GetFPID().GetLibItemName()}'
        if lib != c['footprint']:
            fails.append(f'footprint: {ref} is {lib}, schematic {c["footprint"]}')
        if fp.GetValue() != c['value']:
            fails.append(f'value: {ref} is {fp.GetValue()}, schematic {c["value"]}')
        if fp.GetPath().AsString() != c['path']:
            fails.append(f'path: {ref} {fp.GetPath().AsString()} != {c["path"]}')
        for pad in fp.Pads():
            want = nets.get((ref, pad.GetNumber()))
            if want and pad.GetNetname() != want:
                fails.append(f'net: {ref}.{pad.GetNumber()} on {pad.GetNetname()}, schematic {want}')
    for ref in sorted(set(seen) - set(comps)):
        fails.append(f'placement: {ref} on board but not in the schematic')
    info['footprints'] = sum(len(v) for v in seen.values())
    info['front'] = sum(1 for v in seen.values() for f in v if not f.IsFlipped())
    info['rear'] = sum(1 for v in seen.values() for f in v if f.IsFlipped())
    info['tht'] = sorted(r for r, v in seen.items() for f in v if f.GetAttributes() & pcbnew.FP_THROUGH_HOLE)

    # board outline inside the rail envelope and the face width
    x0, y0, x1, y1 = edges(board)
    rail0, rail1 = (L.PANEL_H - L.RAIL_OPENING) / 2, (L.PANEL_H + L.RAIL_OPENING) / 2
    info['board_outline'] = [round(v, 3) for v in (x0, y0, x1, y1)]
    info['rail_margin'] = round(min(y0 - rail0, rail1 - y1), 3)
    info['face_margin'] = round(min(x0, L.PANEL_W - x1), 3)
    if info['rail_margin'] < 0.40:
        fails.append(f'rail: board edge {info["rail_margin"]} mm from the rail-lip opening (< 0.40)')
    if info['face_margin'] < 0.30:
        fails.append(f'face: board {info["face_margin"]} mm inside the face edge (< 0.30)')

    # courtyards inside the board with the A2 edge allowance
    for fp in board.GetFootprints():
        lay = pcbnew.B_CrtYd if fp.IsFlipped() else pcbnew.F_CrtYd
        cy = fp.GetCourtyard(lay).BBox()
        a, b = front(cy.GetLeft(), cy.GetTop())
        c, d = front(cy.GetRight(), cy.GetBottom())
        e = min(a - x0, b - y0, x1 - c, y1 - d)
        if e < L.EDGE_ALLOW - 0.05 - 1e-6:   # 0.05 = courtyard line half-width included in KiCad's bbox
            fails.append(f'edge: {fp.GetReference()} courtyard {e:.3f} mm from the board edge')

    # rear SMT clear of front THT pads (lead tails / solder side), front SMT clear of rear THT pads
    tht = [(fp, p) for fp in board.GetFootprints() if fp.GetAttributes() & pcbnew.FP_THROUGH_HOLE for p in fp.Pads()]
    worst = 99.0
    for fp in board.GetFootprints():
        if fp.GetAttributes() & pcbnew.FP_THROUGH_HOLE:
            continue
        lay = pcbnew.B_CrtYd if fp.IsFlipped() else pcbnew.F_CrtYd
        cy = fp.GetCourtyard(lay).BBox()
        a, b = front(cy.GetLeft(), cy.GetTop())
        c, d = front(cy.GetRight(), cy.GetBottom())
        for tfp, pad in tht:
            if tfp.IsFlipped() == fp.IsFlipped():
                continue
            px, py = front(pad.GetPosition().x, pad.GetPosition().y)
            r = max(mm(pad.GetSize(pcbnew.F_Cu).x), mm(pad.GetSize(pcbnew.F_Cu).y)) / 2
            gap = hypot(max(a - px, 0, px - c), max(b - py, 0, py - d)) - r
            name = f'{tfp.GetReference()}.{pad.GetNumber()}'
            if (fp.GetReference(), name) in LUG_EXCEPTIONS:
                w, h = mm(pad.GetSize(pcbnew.F_Cu).x) / 2, mm(pad.GetSize(pcbnew.F_Cu).y) / 2
                gap = hypot(max(a - px - w, 0, px - w - c), max(b - py - h, 0, py - h - d))
                info.setdefault('tht_exceptions', {})[f'{fp.GetReference()} {name}'] = round(gap, 3)
                if gap < LUG_RELIEF - 1e-6:
                    fails.append(f'tht: {fp.GetReference()} courtyard {gap:.3f} mm from {name} (exception limit {LUG_RELIEF})')
                continue
            worst = min(worst, gap)
            if gap < THT_RELIEF - 0.05 - 1e-6:
                fails.append(f'tht: {fp.GetReference()} courtyard {gap:.3f} mm from {name}')
    info['tht_relief_min'] = round(worst, 3)

    # panel: outline, holes inside, hole/axis coincidence
    panel = pcbnew.LoadBoard(str(panel_path))
    px0, py0, px1, py1 = edges(panel)
    pw, ph = px1 - px0, py1 - py0
    info['panel'] = [round(pw, 3), round(ph, 3)]
    if abs(pw - L.PANEL_W) > 0.01 or abs(ph - L.PANEL_H) > 0.01:
        fails.append(f'panel: outline {pw:.2f} x {ph:.2f}, expected {L.PANEL_W} x {L.PANEL_H}')
    holes = {fp.GetReference(): fp for fp in panel.GetFootprints()}
    for ref, role, x, y, d in L.panel_holes():
        fp = holes.get(ref)
        if fp is None:
            fails.append(f'panel: hole {ref} ({role}) missing')
            continue
        hx, hy = front(fp.GetPosition().x, fp.GetPosition().y)
        drill = list(fp.Pads())[0].GetDrillSize()
        hw, hh = mm(drill.x) / 2, mm(drill.y) / 2
        if ref in L.FIX and max(abs(hx - x), abs(hy - y), abs(2 * hw - L.FIX_L), abs(2 * hh - L.FIX_D)) > 0.01:
            fails.append(f'panel: screw slot {ref} is {2 * hw:.2f} x {2 * hh:.2f} at {hx:.2f}, {hy:.2f}')
        if min(hx - hw, hy - hh, L.PANEL_W - hx - hw, L.PANEL_H - hy - hh) < 0.5:
            fails.append(f'panel: hole {ref} web to the panel edge below 0.5 mm')
        part = ref.split('_', 1)[1] if '_' in ref else None
        if part:
            fps = seen.get(part, [])
            if len(fps) != 1:
                continue
            fx, fy = front(fps[0].GetPosition().x, fps[0].GetPosition().y)
            off = hypot(fx - hx, fy - hy)
            info.setdefault('axis_offsets', {})[ref] = round(off, 4)
            if off > AXIS_TOL:
                fails.append(f'axis: {part} is {off:.3f} mm from panel hole {ref}')

    # KiCad DRC: courtyards, parity; unrouted reported only
    rep = drc(board_path, work / 'board-drc.json')
    viol = [v for v in rep['violations'] if v['severity'] in ('error', 'warning')]
    info['drc_violations'] = len(viol)
    info['drc_types'] = sorted({v['type'] for v in viol})
    info['unconnected'] = len(rep.get('unconnected_items', []))
    info['parity'] = len(rep.get('schematic_parity', []))
    for v in viol:
        fails.append(f'drc: {v["type"]} {[i["description"] for i in v["items"]]}')
    for v in rep.get('schematic_parity', []):
        fails.append(f'parity: {v["description"]} {[i["description"] for i in v["items"]]}')
    prep = drc(panel_path, work / 'panel-drc.json', parity=False)
    info['panel_drc_violations'] = len(prep['violations'])
    for v in prep['violations']:
        fails.append(f'panel drc: {v["type"]}')
    return fails, info


def mutated_tree(root):
    """Copy what the board needs (project, schematic, shared sheet and library) into root."""
    dst = root / 'hardware'
    shutil.copytree(L.ROOT / 'hardware/shared/lib', dst / 'shared/lib')
    shutil.copy(L.ROOT / 'hardware/shared/ao.kicad_sch', dst / 'shared/ao.kicad_sch')
    (dst / 'tzdm-ao-1u/cad').mkdir(parents=True)
    for f in CAD.iterdir():
        if f.suffix in ('.kicad_pcb', '.kicad_pro', '.kicad_sch', '.kicad_dru') or f.name in ('fp-lib-table', 'sym-lib-table'):
            shutil.copy(f, dst / 'tzdm-ao-1u/cad' / f.name)
    return dst / 'tzdm-ao-1u/cad'


def mutate(cad, kind):
    path = cad / 'tzdm-ao-1u.kicad_pcb'
    b = pcbnew.LoadBoard(str(path))
    fps = {fp.GetReference(): fp for fp in b.GetFootprints()}
    if kind == 'missing part':
        b.Remove(fps['J2'])
    elif kind == 'wrong footprint':
        fps['C1'].SetFPID(pcbnew.LIB_ID('tzdm-ao', 'C_0603_1608Metric'))
    elif kind == 'shifted jack':
        p = fps['J3'].GetPosition()
        fps['J3'].SetPosition(pcbnew.VECTOR2I(p.x + pcbnew.FromMM(0.3), p.y))
    elif kind == 'overlapping courtyard':
        fps['C8'].SetPosition(fps['C7'].GetPosition())
    pcbnew.SaveBoard(str(path), b)
    return path


def run_self(*args):
    """Each LoadBoard runs in a fresh KiCad python process (repeated loads in one process are unstable)."""
    r = subprocess.run([sys.executable, __file__, *map(str, args)], capture_output=True, text=True)
    if r.returncode not in (0, 1):
        raise SystemExit(f'subprocess failed: {args}\n{r.stderr[-2000:]}')
    return r


def main():
    if len(sys.argv) > 1 and sys.argv[1] == '--single':
        board, panel, sch, out = sys.argv[2:6]
        with tempfile.TemporaryDirectory() as d:
            fails, info = check(Path(board), Path(panel), Path(sch), Path(d))
        Path(out).write_text(json.dumps(dict(fails=fails, info=info)))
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
        run_self('--single', CAD / 'tzdm-ao-1u.kicad_pcb', CAD / 'tzdm-ao-1u-panel.kicad_pcb',
                 CAD / 'tzdm-ao-1u.kicad_sch', work / 'design.json')
        res = json.loads((work / 'design.json').read_text())
        fails, info = res['fails'], res['info']
        report['design'] = res
        print(f'design: {"PASS" if not fails else "FAIL"}  {json.dumps(info, sort_keys=True)}')
        for f in fails:
            print('  ', f)
        ok = not fails
        if not a.no_negative:
            report['negative'] = {}
            expect = {'missing part': 'placement', 'wrong footprint': 'footprint', 'shifted jack': 'axis',
                      'overlapping courtyard': 'drc: courtyards_overlap'}
            for kind, tag in expect.items():
                root = work / kind.replace(' ', '-')
                cad = mutated_tree(root)
                run_self('--mutate', cad, kind)
                run_self('--single', cad / 'tzdm-ao-1u.kicad_pcb', CAD / 'tzdm-ao-1u-panel.kicad_pcb',
                         cad / 'tzdm-ao-1u.kicad_sch', root / 'result.json')
                mf = json.loads((root / 'result.json').read_text())['fails']
                hit = [f for f in mf if f.startswith(tag)]
                rejected = bool(hit)
                report['negative'][kind] = dict(rejected=rejected, first=hit[:3], total=len(mf))
                print(f'negative {kind}: {"REJECTED" if rejected else "NOT REJECTED"} ({len(mf)} findings; {hit[:1]})')
                ok &= rejected
    if a.out:
        Path(a.out).write_text(json.dumps(report, indent=1, sort_keys=True) + '\n')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
