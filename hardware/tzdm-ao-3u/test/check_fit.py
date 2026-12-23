#!/usr/bin/python3
"""Fit and placement checks for tzdm-ao-3u, with negative mutation tests.

Run from the repository root with the KiCad 10 pcbnew interpreter:
    /usr/bin/python3 hardware/tzdm-ao-3u/test/check_fit.py [--write]

1. placement completeness against the native netlist (refs once, footprint, value, path, pad nets)
2. panel hole / part axis coincidence and bore sizes
3. courtyard collisions (own per-side check plus kicad-cli DRC with schematic parity)
4. card inside the rail envelope and the face budget; panel inside the HP slot
5. lamp guide clearance to neighbouring bodies and courtyard-to-edge budgets
6. mutated copies (missing part, wrong footprint, shifted jack, overlapping courtyard) must fail
Unrouted nets are expected in this phase and are reported, not hidden. --write stores
fit-report.json next to this script; the run fails if any baseline check fails or any
mutation passes.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pcbnew

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
VAR = HERE.parent
REPO = VAR.parents[1]
GEN = VAR / 'cad/gen'
sys.path.insert(0, str(GEN))
import layout as L  # noqa: E402
import gen_board  # noqa: E402

BOARD = VAR / 'cad/tzdm-ao-3u.kicad_pcb'
PANEL = VAR / 'cad/tzdm-ao-3u-panel.kicad_pcb'
RAIL_MAX_H = 110.0  # Elby Designs mechanical spec: max PCB height 110
COURTYARD_DRC = {'courtyards_overlap', 'pth_inside_courtyard', 'npth_inside_courtyard', 'malformed_courtyard',
                 'missing_courtyard'}


def fr(v):
    return pcbnew.ToMM(v.x) - L.ORIGIN[0], pcbnew.ToMM(v.y) - L.ORIGIN[1]


def bbox(b):
    (x0, y0), (x1, y1) = fr(b.GetOrigin()), fr(b.GetEnd())
    return [x0, y0, x1, y1]


def edge_bbox(board):
    """Outline extent at the line centre (the bounding box includes half the 0.05 stroke)."""
    x0, y0, x1, y1 = bbox(board.GetBoardEdgesBoundingBox())
    h = 0.025
    return [x0 + h, y0 + h, x1 - h, y1 - h]


def courtyards(board):
    out = []
    for fp in board.GetFootprints():
        fp.BuildCourtyardCaches()
        for layer, side in ((pcbnew.F_CrtYd, 'F'), (pcbnew.B_CrtYd, 'B')):
            poly = fp.GetCourtyard(layer)
            if poly.OutlineCount():
                out.append((fp.GetReference(), side, poly))
    return out


def fab_body(fp):
    boxes = [bbox(i.GetBoundingBox()) for i in fp.GraphicalItems()
             if i.GetLayer() in (pcbnew.F_Fab, pcbnew.B_Fab) and i.GetClass() == 'PCB_SHAPE']
    if not boxes:
        return None
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def circle_rect_gap(c, r, box):
    dx = max(box[0] - c[0], 0, c[0] - box[2])
    dy = max(box[1] - c[1], 0, c[1] - box[3])
    return (dx * dx + dy * dy) ** 0.5 - r


def run_drc(board_path):
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / 'drc.json'
        subprocess.run(['kicad-cli', 'pcb', 'drc', '--format', 'json', '--severity-all', '--schematic-parity',
                        '-o', str(out), str(board_path)], check=True, capture_output=True)
        d = json.loads(out.read_text())
    types = {}
    for v in d['violations']:
        types[v['type']] = types.get(v['type'], 0) + 1
    return {'violations': types, 'unconnected': len(d.get('unconnected_items', [])),
            'parity': len(d.get('schematic_parity', []))}


def check(board_path, panel_path, netlist):
    comps, padnets = gen_board.read_netlist(netlist)
    board = pcbnew.LoadBoard(str(board_path))
    panel = pcbnew.LoadBoard(str(panel_path))
    fail, info = [], {}

    # 1. completeness
    seen = {}
    for fp in board.GetFootprints():
        if fp.GetAttributes() & pcbnew.FP_BOARD_ONLY:
            continue
        seen.setdefault(fp.GetReference(), []).append(fp)
    for ref, c in comps.items():
        fps = seen.get(ref, [])
        if len(fps) != 1:
            fail.append(f'completeness: {ref} placed {len(fps)} times')
            continue
        fp = fps[0]
        if fp.GetFPIDAsString() != c['footprint']:
            fail.append(f'completeness: {ref} footprint {fp.GetFPIDAsString()} != {c["footprint"]}')
        if fp.GetValue() != c['value']:
            fail.append(f'completeness: {ref} value {fp.GetValue()} != {c["value"]}')
        if fp.GetPath().AsString() != c['path']:
            fail.append(f'completeness: {ref} path mismatch')
        for pad in fp.Pads():
            want = padnets.get((ref, pad.GetNumber()), '')
            if pad.GetNetname() != want:
                fail.append(f'completeness: {ref}.{pad.GetNumber()} net {pad.GetNetname()!r} != {want!r}')
    extra = sorted(set(seen) - set(comps))
    if extra:
        fail.append(f'completeness: unexpected footprints {extra}')
    by_ref = {r: f[0] for r, f in seen.items()}
    front = sorted(r for r, f in by_ref.items() if not f.IsFlipped())
    back = sorted(r for r, f in by_ref.items() if f.IsFlipped())
    tht = sorted(r for r, f in by_ref.items() if f.GetAttributes() & pcbnew.FP_THROUGH_HOLE)
    joints = sum(len([p for p in by_ref[r].Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH]) for r in tht)
    info['placement'] = {'netlist_refs': len(comps), 'placed': len(by_ref), 'front': len(front), 'back': len(back),
                         'front_refs': front, 'tht': tht, 'tht_joints': joints}

    # 2. panel holes vs axes
    holes = {}
    for fp in panel.GetFootprints():
        for pad in fp.Pads():
            holes[fp.GetReference()] = (fr(pad.GetPosition()), pcbnew.ToMM(pad.GetDrillSize().x),
                                        pcbnew.ToMM(pad.GetDrillSize().y))
    axes = {}
    expect = {**{r: (('P' + r), L.POT_HOLE if r.startswith('RV') else L.JACK_HOLE) for r in L.STATIONS},
              **{r: ('L' + r, L.LED_HOLE) for r in L.LEDS}, 'MH1': ('H3', L.PANEL_STANDOFF_HOLE)}
    board_only = {fp.GetReference(): fp for fp in board.GetFootprints() if fp.GetAttributes() & pcbnew.FP_BOARD_ONLY}
    for ref, (hole, dia) in expect.items():
        fp = by_ref.get(ref) or board_only.get(ref)
        if fp is None or hole not in holes:
            fail.append(f'axis: {ref} or panel {hole} missing')
            continue
        (hx, hy), dx, _ = holes[hole]
        ax, ay = fr(fp.GetPosition())
        err = ((hx - ax) ** 2 + (hy - ay) ** 2) ** 0.5
        axes[ref] = round(err, 4)
        if err > L.AXIS_TOL:
            fail.append(f'axis: {ref} {err:.3f} mm from panel {hole}')
        if abs(dx - dia) > 1e-6:
            fail.append(f'axis: panel {hole} bore {dx} != {dia}')
    info['axis_error_mm'] = axes
    for hole, at in L.FIX.items():
        want = (*at, L.FIX_SLOT_L, L.FIX_SLOT_W)
        (hx, hy), dx, dy = holes.get(hole, ((0, 0), 0, 0))
        if max(abs(a - b) for a, b in zip((hx, hy, dx, dy), want)) > 0.01:
            fail.append(f'panel: screw slot {hole} is {dx} x {dy} at {hx:.2f}, {hy:.2f}')

    # 3. courtyards (own check, per side, polygon intersection)
    cys = courtyards(board)
    overlaps = []
    for i, (ra, sa, pa) in enumerate(cys):
        for rb, sb, pb in cys[:i]:
            if sa != sb or ra == rb:
                continue
            inter = pcbnew.SHAPE_POLY_SET(pa)
            inter.BooleanIntersection(pb)
            if inter.OutlineCount() and inter.Area() > 1e-3 * 1e12:  # > 0.001 mm²
                overlaps.append(f'{ra}/{rb} {sa}')
    if overlaps:
        fail.append(f'courtyard overlap: {overlaps}')
    drc = run_drc(board_path)
    info['drc'] = drc
    bad = {k: v for k, v in drc['violations'].items()}
    if bad:
        fail.append(f'drc violations: {bad}')
    if drc['parity']:
        fail.append(f'drc schematic parity issues: {drc["parity"]}')

    # 4. envelopes
    e = edge_bbox(board)
    info['card_edge'] = [round(v, 3) + 0.0 for v in e]
    budget = L.FACE_LOSS + L.OUTLINE_TOL_REGULAR + L.ALIGN_TOL
    info['card_in_face_margin'] = round(min(e[0], L.PANEL_W - e[2]) - budget, 3)
    if info['card_in_face_margin'] < 0:
        fail.append('envelope: card exceeds face budget')
    if e[3] - e[1] > RAIL_MAX_H or e[1] < (L.PANEL_H - RAIL_MAX_H) / 2 or e[3] > (L.PANEL_H + RAIL_MAX_H) / 2:
        fail.append('envelope: card outside 110 mm rail opening')
    info['rail_margin_per_end'] = round(min(e[1] - (L.PANEL_H - RAIL_MAX_H) / 2, (L.PANEL_H + RAIL_MAX_H) / 2 - e[3]), 3)
    p = edge_bbox(panel)
    info['panel_edge'] = [round(v, 3) + 0.0 for v in p]
    slot = L.HP * L.HP_PITCH
    if abs(p[2] - p[0] - L.PANEL_W) > 1e-6 or abs(p[3] - p[1] - L.PANEL_H) > 1e-6 or p[2] - p[0] + 0.2 > slot:
        fail.append('envelope: panel size or HP slot')
    info['panel_slot_spare'] = round(slot - (p[2] - p[0]) - L.OUTLINE_TOL_REGULAR, 3)

    # 5. courtyard to edge, lamp guides
    edge_m = {}
    for ref, side, poly in cys:
        bb = poly.BBox()
        x0, y0, x1, y1 = bbox(bb)
        m = min(x0 - e[0], e[2] - x1, y0 - e[1], e[3] - y1)
        edge_m[ref] = min(edge_m.get(ref, 9e9), m)
        if m < -1e-6:
            fail.append(f'edge: {ref} courtyard outside card by {m:.3f}')
    pot_budget = L.OUTLINE_TOL_REGULAR + L.PLACEMENT_TOL + L.BODY_RESERVE
    info['pot_courtyard_edge_margin'] = round(min(edge_m['RV1'], edge_m['RV2']) - pot_budget, 3)
    if info['pot_courtyard_edge_margin'] < 0:
        fail.append('edge: pot courtyard budget')
    guide = {}
    for ref in L.LEDS:
        c = fr(by_ref[ref].GetPosition()) if ref in by_ref else L.LEDS[ref]
        gap = 9e9
        for other in front:
            if other == ref:
                continue
            body = fab_body(by_ref[other])
            if body:
                gap = min(gap, circle_rect_gap(c, 0.9, body))
        guide[ref] = round(gap, 3)
        if gap < 0.1:
            fail.append(f'lamp guide {ref} clearance {gap:.3f} < 0.10')
    info['lamp_guide_clearance'] = guide
    return fail, info


def mutated_copy(tmp, name, mutation, netlist):
    """Mirror the cad tree so KiCad resolves ${KIPRJMOD}/../../shared and the rules file."""
    cad = Path(tmp) / name / 'hardware/tzdm-ao-3u/cad'
    cad.mkdir(parents=True)
    os.symlink(REPO / 'hardware/shared', Path(tmp) / name / 'hardware/shared')
    for f in ('tzdm-ao-3u.kicad_pro', 'tzdm-ao-3u.kicad_sch', 'tzdm-ao-3u.kicad_dru', 'fp-lib-table', 'sym-lib-table'):
        shutil.copy(VAR / 'cad' / f, cad / f)
    out = cad / 'tzdm-ao-3u.kicad_pcb'
    gen_board.main(['--netlist', str(netlist), '--out', str(out), '--mutate', json.dumps(mutation)])
    return out


MUTATIONS = {
    'missing part R7': {'drop': ['R7']},
    'wrong footprint R7 (1206)': {'footprint': {'R7': 'R_1206_3216Metric'}},
    'shifted jack J2 +0.20 mm X': {'shift': {'J2': [0.2, 0.0]}},
    'overlapping courtyard C8 on C7': {'overlap': ['C7', 'C8']},
}


def main():
    with tempfile.TemporaryDirectory() as tmp:
        net = Path(tmp) / 'net.xml'
        gen_board.export_netlist(net)
        fail, info = check(BOARD, PANEL, net)
        neg = {}
        for name, m in MUTATIONS.items():
            path = mutated_copy(tmp, 'm%d' % len(neg), m, net)
            f, _ = check(path, PANEL, net)
            neg[name] = f[:3]
    report = {'baseline_failures': fail, 'baseline': info,
              'mutations_rejected': {k: bool(v) for k, v in neg.items()}, 'mutation_findings': neg}
    print(json.dumps(report, indent=1, ensure_ascii=False))
    if '--write' in sys.argv:
        (HERE / 'fit-report.json').write_text(json.dumps(report, indent=1, ensure_ascii=False) + '\n')
    ok = not fail and all(neg.values())
    print('FIT', 'PASS' if ok else 'FAIL', f"(unrouted connections reported: {info['drc']['unconnected']})")
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
