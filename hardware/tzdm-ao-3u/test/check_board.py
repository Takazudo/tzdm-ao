#!/usr/bin/python3
"""Routed-board checks for tzdm-ao-3u, with negative mutation tests.

Run from the repository root with the KiCad 10 pcbnew interpreter, after
cad/gen/build.sh and cad/gen/fab.py:
    /usr/bin/python3 hardware/tzdm-ao-3u/test/check_board.py [--write]

1. kicad-cli DRC with schematic parity: 0 violations, 0 unconnected, 0 parity issues
2. layer rules: In2 carries AGND only and its fill is one piece; In1 fill per net;
   lamp and CLIP LED current copper at least 0.5 from the summing junctions and REF5/REFN5
   (measured, except U4's own adjacent pads), with the smallest gaps reported
3. BOM / CPL reconcile: every fitted netlist ref once in each, LCSC and MPN equal to the
   schematic fields and to the component inventory, CPL equal to the board placement
4. panel holes on part axes (reuses check_fit), card and panel envelopes
5. assembled stack: analytic body envelopes of the panel-side parts against the panel
   back, with the jack seat as datum
6. mutations, each of which must be rejected: missing part, wrong CPL rotation, removed
   track, shifted jack, moved panel hole, oversize panel-side body
Writes board-report.json with --write; exits 1 on any baseline failure or accepted mutation.
"""
import csv
import json
import os
import re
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
sys.path.insert(0, str(HERE))
import layout as L  # noqa: E402
import gen_board  # noqa: E402
import check_fit  # noqa: E402
import route  # noqa: E402

CAD = VAR / 'cad'
BOARD = CAD / 'tzdm-ao-3u.kicad_pcb'
PANEL = CAD / 'tzdm-ao-3u-panel.kicad_pcb'
FAB = CAD / 'fab'
BOM = FAB / 'tzdm-ao-3u-bom-jlcpcb.csv'
CPL = FAB / 'tzdm-ao-3u-cpl-jlcpcb.csv'
INVENTORY = REPO / '.claude/skills/component-spec-audit/references/inventory.json'
NOT_PARTS = re.compile(r'^(TP|MH)\d+$')

# Panel-side body heights above the card F face, mm (nominal, tolerance), from owner bundles:
# PJ-301CM depth 9.00 +/-0.15 (fact-hycw-pj301cm-146b-body), PTV09A body depth 6.0 +/-0.5
# (fact-ptv09a-4020f-b103-drawing-4), BAS16GW SOD123 1.15 (fact-bas16gw-qx-package),
# APHHS1005QWF/D 0.5 (fact-aphhs1005qwf-d-orderable-identity), APG1005SEC/E-T 0.2 (stack.py),
# RC0603 0.45 +/-0.10 (fact-rc0603fr-07100kl-dimensions), RT0805 0.50 +/-0.10 (fact-rt0805brd07101kl-dimensions),
# XL-1005UWC 0.4 (fact-xl-1005uwc-c20613596-polarity-land; tolerance unstated, 0.1 assumed).
# A22 panel-side soft-start: 0603 MLCC T 0.8 +/-0.1 (fact-cc0603krx7r9bb474-dimensions, fact-cl10b103kb8nnnc-dimensions).
# SOT-23 2.0: a PROJECT ASSUMPTION bound, not a manufacturer value; the AO3401A/AO3400A data sheets carry no outline
# (fact-ao3401a-package-land, fact-ao3400a-package-land), so the stack uses a deliberately high ceiling.
BODY_H = {'Jack_3.5mm_HOAUC_PJ301CM': (9.0, 0.15), 'PTV09A-4020F': (6.0, 0.5), 'SOD-123': (1.15, 0.0),
          'LED0402-XL-1005UWC': (0.4, 0.10), 'LED0402-Kingbright-Red': (0.2, 0.05),
          'R_0603_1608Metric': (0.45, 0.10), 'R_0805_2012Metric': (0.50, 0.10),
          'C_0603_1608Metric': (0.8, 0.10), 'SOT-23': (2.0, 0.0)}
SEAT_DATUM = 'Jack_3.5mm_HOAUC_PJ301CM'  # jack bodies clamp to the panel back: designed contact
MIN_GAP = 0.5   # every other panel-side body to the panel back
CRITICAL = ['OUT_TIP', 'OUT_SENSE', 'OUT_DRV', 'OUT_FB', 'OUT_AMP', 'SUM_SJ', 'ATTEN_SJ', 'INV_SJ', 'REF5',
            'REFN5', 'REF_OUT', 'REF_INV', 'IN_PROT', 'CV_PROT', 'IN_CLAMP', 'CV_CLAMP', 'IN_TIP', 'OFFSET_TIP',
            'ATTEN_G', 'MANUAL_G', 'VCC', 'VEE', 'AGND', 'LIN_DRV', 'LCV_DRV', 'LOUT_DRV']


def fr(v):
    return pcbnew.ToMM(v.x) - L.ORIGIN[0], pcbnew.ToMM(v.y) - L.ORIGIN[1]


def drc(board_path):
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / 'drc.json'
        subprocess.run(['kicad-cli', 'pcb', 'drc', '--format', 'json', '--severity-all', '--schematic-parity',
                        '-o', str(out), str(board_path)], check=True, capture_output=True)
        d = json.loads(out.read_text())
    types = {}
    for v in d['violations']:
        types[v['type']] = types.get(v['type'], 0) + 1
    excl = sum(1 for v in d['violations'] if v.get('excluded'))
    return {'violations': types, 'unconnected': len(d.get('unconnected_items', [])),
            'parity': len(d.get('schematic_parity', [])), 'excluded': excl}


def board_stats(board):
    stats = {'nets': {}, 'via_count': 0, 'track_length_mm': 0.0, 'layers': {}}
    for t in board.GetTracks():
        n = t.GetNetname().replace('/AO/', '')
        s = stats['nets'].setdefault(n, {'length_mm': 0.0, 'vias': 0, 'layers': {}})
        if t.GetClass() == 'PCB_VIA':
            stats['via_count'] += 1
            s['vias'] += 1
            continue
        ln = pcbnew.ToMM(t.GetLength())
        ly = board.GetLayerName(t.GetLayer())
        s['length_mm'] += ln
        s['layers'][ly] = s['layers'].get(ly, 0) + ln
        stats['track_length_mm'] += ln
        stats['layers'][ly] = stats['layers'].get(ly, 0) + ln
    for s in stats['nets'].values():
        s['length_mm'] = round(s['length_mm'], 2)
        s['layers'] = {k: round(v, 2) for k, v in sorted(s['layers'].items())}
    stats['track_length_mm'] = round(stats['track_length_mm'], 1)
    stats['layers'] = {k: round(v, 1) for k, v in sorted(stats['layers'].items())}
    zones = []
    for z in board.Zones():
        if z.GetIsRuleArea():
            continue
        fill = z.GetFilledPolysList(z.GetLayer())
        zones.append({'net': z.GetNetname().replace('/AO/', ''), 'layer': board.GetLayerName(z.GetLayer()),
                      'pieces': fill.OutlineCount(), 'filled_mm2': round(fill.Area() / 1e12, 1)})
    stats['zones'] = sorted(zones, key=lambda z: (z['layer'], z['net']))
    stats['critical'] = {n: stats['nets'].get(n, {'length_mm': 0.0, 'vias': 0}) for n in CRITICAL}
    return stats


def layer_rules(board, stats):
    fail = []
    for t in board.GetTracks():
        if t.GetClass() != 'PCB_VIA' and t.GetLayer() == pcbnew.In2_Cu and t.GetNetname() != '/AO/AGND':
            fail.append(f'layer: {t.GetNetname()} track on In2 (AGND plane layer)')
    in2 = [z for z in stats['zones'] if z['layer'] == 'In2.Cu']
    if len(in2) != 1 or in2[0]['net'] != 'AGND' or in2[0]['pieces'] != 1:
        fail.append(f'layer: In2 must be one AGND fill, got {in2}')
    card = L.CARD_W * L.CARD_H
    if in2 and in2[0]['filled_mm2'] < 0.8 * card:
        fail.append(f'layer: In2 AGND fill {in2[0]["filled_mm2"]} mm2 < 80 % of card')
    return fail


LAMP_NETS = route.LAMP + route.LAMP_DRIVE
QUIET = ['SUM_SJ', 'ATTEN_SJ', 'INV_SJ'] + route.REFCORE      # kicad_dru "lamp to sense"
QUIET_ALL = route.SENSE + route.REFCORE                       # router class_class set


def gap(a, b, layer, limit):
    """Copper gap between two items on one layer in mm, or None when over limit."""
    sa, sb = a.GetEffectiveShape(layer), b.GetEffectiveShape(layer)
    hi = pcbnew.FromMM(limit)
    if not sa.Collide(sb, hi):
        return None
    lo = 0
    while hi - lo > 100:
        m = (lo + hi) // 2
        if sa.Collide(sb, m):
            hi = m
        else:
            lo = m
    return hi / 1e6


def lamp_separation(board, limit=2.0):
    """Smallest gap per (lamp-current net, quiet net) pair on any copper layer."""
    def items(nets):
        out = [t for t in board.GetTracks() if t.GetNetname()[4:] in nets]
        return out + [p for f in board.GetFootprints() for p in f.Pads() if p.GetNetname()[4:] in nets]
    lamp, quiet = items(LAMP_NETS), items(QUIET_ALL)
    best = {}
    for a in lamp:
        for b in quiet:
            u4 = all(isinstance(x, pcbnew.PAD) and x.GetParentFootprint().GetReference() == 'U4' for x in (a, b))
            for layer in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.B_Cu):
                if not (a.IsOnLayer(layer) and b.IsOnLayer(layer)):
                    continue
                g = gap(a, b, layer, limit)
                if g is None:
                    continue
                key = (a.GetNetname()[4:], b.GetNetname()[4:], 'U4 pads' if u4 else 'copper')
                best[key] = min(best.get(key, g), g)
    fail = [f'lamp separation: {k[0]} to {k[1]} {v:.3f} mm < {route.LAMP_SEPARATION}'
            for k, v in best.items() if k[2] == 'copper' and k[1] in QUIET and v < route.LAMP_SEPARATION - 1e-4]
    rows = sorted(({'lamp': k[0], 'quiet': k[1], 'where': k[2], 'gap_mm': round(v, 3)} for k, v in best.items()),
                  key=lambda r: r['gap_mm'])
    return fail, {'limit_mm': route.LAMP_SEPARATION, 'quiet_rule_nets': QUIET, 'pairs_within_2mm': rows}


def decoupling(board):
    """Each REF@IC.PIN decoupler from gen_board.GROUPS: its supply pad centre to the IC pin
    centre, and (for caps returned to AGND) the AGND pad centre to the nearest AGND via, in mm."""
    fps = {f.GetReference(): f for f in board.GetFootprints()}
    vias = [fr(v.GetPosition()) for v in board.GetTracks()
            if v.GetClass() == 'PCB_VIA' and v.GetNetname() == '/AO/AGND']
    out = {}
    for _anchor, _target, sats, *_ in gen_board.GROUPS:
        for s in sats:
            if '@' not in s or not s.startswith('C'):
                continue
            ref, pin = s.split('@')
            ic, num = pin.split('.')
            ip = next(p for p in fps[ic].Pads() if p.GetNumber() == num)
            cp = next(p for p in fps[ref].Pads() if p.GetNetname() == ip.GetNetname())
            other = next(p for p in fps[ref].Pads() if p.GetNumber() != cp.GetNumber())
            (ax, ay), (bx, by), (gx, gy) = fr(cp.GetPosition()), fr(ip.GetPosition()), fr(other.GetPosition())
            out[s] = {'rail': ip.GetNetname()[4:], 'return': other.GetNetname()[4:],
                      'pad_to_pin_mm': round(((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5, 2)}
            if other.GetNetname() == '/AO/AGND':
                out[s]['agnd_pad_to_via_mm'] = round(min(((gx - x) ** 2 + (gy - y) ** 2) ** 0.5 for x, y in vias), 2)
    return out


def inventory_map():
    d = json.loads(INVENTORY.read_text())
    m = {}
    for line in d['lines']:
        for p in line.get('placements', []):
            if p.get('board') == 'tzdm-ao-3u':
                m[p['refdes']] = {'mpn': line.get('mpn') or '', 'lcsc': line.get('lcsc') or '',
                                  'dnp': p.get('dnp', False)}
    return m


def reconcile(board, comps, bom_path, cpl_path):
    fail = []
    fitted = sorted(r for r in comps if not NOT_PARTS.match(r))
    bom = list(csv.DictReader(open(bom_path)))
    cpl = list(csv.DictReader(open(cpl_path)))
    seen = {}
    for row in bom:
        for r in row['Designator'].split(','):
            seen[r] = seen.get(r, 0) + 1
            c = comps.get(r)
            if c is None:
                fail.append(f'bom: unknown ref {r}')
                continue
            if row['LCSC Part #'] != c['fields'].get('LCSC', ''):
                fail.append(f'bom: {r} LCSC {row["LCSC Part #"]!r} != schematic {c["fields"].get("LCSC", "")!r}')
            if row['MPN'] != c['fields'].get('MPN', ''):
                fail.append(f'bom: {r} MPN mismatch')
        if int(row['Qty']) != len(row['Designator'].split(',')):
            fail.append(f'bom: qty mismatch in {row["Designator"]}')
    for r in fitted:
        if seen.get(r) != 1:
            fail.append(f'bom: {r} listed {seen.get(r, 0)} times')
    inv = inventory_map()
    for r in fitted:
        i = inv.get(r)
        f = comps[r]['fields']
        if i is None:
            fail.append(f'inventory: {r} has no tzdm-ao-3u placement')
        elif i['mpn'] != f.get('MPN', '') or i['lcsc'] != f.get('LCSC', ''):
            fail.append(f'inventory: {r} {i} != schematic MPN {f.get("MPN")!r} LCSC {f.get("LCSC")!r}')
    fps = {fp.GetReference(): fp for fp in board.GetFootprints()}
    cseen = {}
    for row in cpl:
        r = row['Designator']
        cseen[r] = cseen.get(r, 0) + 1
        fp = fps.get(r)
        if fp is None:
            fail.append(f'cpl: {r} not on board')
            continue
        x, y = fr(fp.GetPosition())
        cx, cy = float(row['Mid X'].rstrip('mm')), float(row['Mid Y'].rstrip('mm'))
        if abs(cx - x) > 0.005 or abs(cy + y) > 0.005:
            fail.append(f'cpl: {r} position ({cx}, {cy}) != board ({x:.4f}, {-y:.4f})')
        side = 'Bottom' if fp.IsFlipped() else 'Top'
        if row['Layer'] != side:
            fail.append(f'cpl: {r} layer {row["Layer"]} != {side}')
        rot = fp.GetOrientationDegrees() % 360  # KiCad's position file reports the placed angle
        if abs(((float(row['Rotation']) - rot) + 180) % 360 - 180) > 0.05:
            fail.append(f'cpl: {r} rotation {row["Rotation"]} != board {rot}')
    for r in fitted:
        if cseen.get(r) != 1:
            fail.append(f'cpl: {r} listed {cseen.get(r, 0)} times')
    return fail, {'bom_lines': len(bom), 'bom_parts': sum(seen.values()), 'cpl_rows': len(cpl),
                  'cpl_top': sum(1 for r in cpl if r['Layer'] == 'Top'),
                  'cpl_bottom': sum(1 for r in cpl if r['Layer'] == 'Bottom'),
                  'no_lcsc': sorted(r for r in fitted if not comps[r]['fields'].get('LCSC'))}


def stack(board, body_h=BODY_H):
    """Analytic Z check of the panel side: Z = 0 at the panel back, card F face at the jack seat."""
    fail, gaps = [], {}
    jack_h, jack_tol = body_h[SEAT_DATUM]
    seat_min = jack_h - jack_tol
    for fp in board.GetFootprints():
        if fp.IsFlipped() or fp.GetAttributes() & pcbnew.FP_BOARD_ONLY:
            continue
        name = fp.GetFPIDAsString().split(':')[1]
        if name not in body_h:
            fail.append(f'stack: no body height for panel-side {fp.GetReference()} ({name})')
            continue
        h, tol = body_h[name]
        if name == SEAT_DATUM:
            continue
        gap = seat_min - (h + tol)
        gaps[fp.GetReference()] = round(gap, 3)
        if gap < MIN_GAP:
            fail.append(f'stack: {fp.GetReference()} body top {gap:.2f} mm from the panel back (< {MIN_GAP})')
    return fail, {'seat_min_mm': seat_min, 'worst_gap_mm': min(gaps.values()) if gaps else None, 'gaps': gaps}


def baseline(board_path, panel_path, net, bom=BOM, cpl=CPL, body_h=BODY_H):
    comps, _ = gen_board.read_netlist(net)
    board = pcbnew.LoadBoard(str(board_path))
    fail, info = [], {}
    d = drc(board_path)
    info['drc'] = d
    if d['violations']:
        fail.append(f'drc violations: {d["violations"]}')
    if d['unconnected']:
        fail.append(f'drc unconnected: {d["unconnected"]}')
    if d['parity']:
        fail.append(f'drc parity: {d["parity"]}')
    if d['excluded']:
        fail.append(f'drc exclusions present: {d["excluded"]}')
    stats = board_stats(board)
    info['stats'] = stats
    fail += layer_rules(board, stats)
    f, info['lamp_separation'] = lamp_separation(board)
    info['decoupling'] = decoupling(board)
    fail += f
    f, info['bom_cpl'] = reconcile(board, comps, bom, cpl)
    fail += f
    fit_fail, fit_info = check_fit.check(board_path, panel_path, net)
    fail += [x for x in fit_fail if not x.startswith('drc')]
    info['fit'] = {k: fit_info[k] for k in ('placement', 'axis_error_mm', 'card_in_face_margin',
                                            'rail_margin_per_end', 'pot_courtyard_edge_margin',
                                            'lamp_guide_clearance')}
    f, info['stack'] = stack(board, body_h)
    fail += f
    return fail, info


def mirror_tree(tmp, name):
    cad = Path(tmp) / name / 'hardware/tzdm-ao-3u/cad'
    cad.mkdir(parents=True)
    os.symlink(REPO / 'hardware/shared', Path(tmp) / name / 'hardware/shared')
    for f in ('tzdm-ao-3u.kicad_pro', 'tzdm-ao-3u.kicad_sch', 'tzdm-ao-3u.kicad_dru', 'fp-lib-table',
              'sym-lib-table', 'tzdm-ao-3u.kicad_pcb', 'tzdm-ao-3u-panel.kicad_pcb'):
        shutil.copy(CAD / f, cad / f)
    shutil.copy(BOM, cad / BOM.name)
    shutil.copy(CPL, cad / CPL.name)
    return cad


def mutate(cad, kind):
    b = cad / 'tzdm-ao-3u.kicad_pcb'
    p = cad / 'tzdm-ao-3u-panel.kicad_pcb'
    body_h = BODY_H
    # pcbnew returns a bare SwigPyObject when a process loads a board it saved itself, so the
    # copper edits run in a child interpreter.
    if kind in ('missing part R7', 'removed track (longest SUM_SJ segment)', 'shifted jack J2 +0.20 mm X'):
        subprocess.run([sys.executable, __file__, '--edit-board', kind, str(b)], check=True)
    elif kind == 'panel hole PJ1 moved +0.20 mm Y':
        subprocess.run([sys.executable, __file__, '--edit-panel', kind, str(p)], check=True)
    elif kind == 'wrong rotation U2 in CPL':
        rows = list(csv.reader(open(cad / CPL.name)))
        for r in rows:
            if r[0] == 'U2':
                r[4] = f'{(float(r[4]) + 90) % 360:.1f}'
        with open(cad / CPL.name, 'w', newline='') as f:
            csv.writer(f, lineterminator='\n').writerows(rows)
    elif kind == 'oversize pot body (8.8 mm)':
        body_h = {**BODY_H, 'PTV09A-4020F': (8.8, 0.5)}
    return b, p, cad / BOM.name, cad / CPL.name, body_h


MUTATIONS = ['missing part R7', 'wrong rotation U2 in CPL', 'removed track (longest SUM_SJ segment)',
             'shifted jack J2 +0.20 mm X',
             'panel hole PJ1 moved +0.20 mm Y', 'oversize pot body (8.8 mm)']


def edit(kind, path):
    board = pcbnew.LoadBoard(path)
    if kind == 'missing part R7':
        board.Remove(next(f for f in board.GetFootprints() if f.GetReference() == 'R7'))
    elif kind == 'removed track (longest SUM_SJ segment)':
        t = max((t for t in board.GetTracks() if t.GetClass() == 'PCB_TRACK' and t.GetNetname() == '/AO/SUM_SJ'),
                key=lambda t: t.GetLength())
        board.Remove(t)
    elif kind == 'shifted jack J2 +0.20 mm X':
        j = next(f for f in board.GetFootprints() if f.GetReference() == 'J2')
        j.Move(pcbnew.VECTOR2I(pcbnew.FromMM(0.2), 0))
    elif kind == 'panel hole PJ1 moved +0.20 mm Y':
        h = next(f for f in board.GetFootprints() if f.GetReference() == 'PJ1')
        h.Move(pcbnew.VECTOR2I(0, pcbnew.FromMM(0.2)))
    pcbnew.SaveBoard(path, board)


def main():
    if sys.argv[1:2] in (['--edit-board'], ['--edit-panel']):
        edit(sys.argv[2], sys.argv[3])
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        net = Path(tmp) / 'net.xml'
        gen_board.export_netlist(net)
        # kicad-cli drc rewrites the .kicad_pro next to the board, so even the baseline runs on a copy.
        base = mirror_tree(tmp, 'base')
        fail, info = baseline(base / BOARD.name, base / PANEL.name, net, base / BOM.name, base / CPL.name)
        neg = {}
        for i, kind in enumerate(MUTATIONS):
            cad = mirror_tree(tmp, f'm{i}')
            b, p, bom, cpl, body_h = mutate(cad, kind)
            f, _ = baseline(b, p, net, bom, cpl, body_h)
            neg[kind] = f[:4]
    report = {'baseline_failures': fail, 'baseline': info,
              'mutations_rejected': {k: bool(v) for k, v in neg.items()}, 'mutation_findings': neg}
    text = json.dumps(report, indent=1, ensure_ascii=False, sort_keys=True)
    print(json.dumps({k: report[k] for k in ('baseline_failures', 'mutations_rejected', 'mutation_findings')},
                     indent=1, ensure_ascii=False))
    print('drc', info['drc'], 'vias', info['stats']['via_count'], 'track mm', info['stats']['track_length_mm'])
    if '--write' in sys.argv:
        (HERE / 'board-report.json').write_text(text + '\n')
    ok = not fail and all(neg.values())
    print('BOARD', 'PASS' if ok else 'FAIL')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
