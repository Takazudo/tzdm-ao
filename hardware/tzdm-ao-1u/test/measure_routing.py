"""Measure the routed copper of an AO board and emit JSON, so two boards are compared by the same code.

Run with the KiCad python from the repo root:

    /usr/bin/python3 hardware/tzdm-ao-1u/test/measure_routing.py BOARD.kicad_pcb [--out FILE.json] [--drc]
    /usr/bin/python3 hardware/tzdm-ao-1u/test/measure_routing.py --compare A.json B.json [--md OUT.md]

It reads only the board file (part roles come from the footprint `Role` fields), so it works on the 1U and
3U boards and on any candidate. Lengths in mm, areas in mm2. Metrics:
- totals: track length per layer, segments, vias, track widths
- planes: per copper layer, the filled AGND outlines (pieces), area, fraction of the board, tracks on it
- return reference: for each copper layer, the share of non-AGND track length that has filled AGND copper
  directly behind it on the neighbour across the thin 0.0994 prepreg (F-In1, In2-B), sampled every 0.1 mm;
  the same per critical net
- critical nets: length per layer and vias (summing junctions, feedback, Kelvin, references, rails)
- Kelvin: the OUT_TIP sense (U5.4) and drive (U5.9) islands, split only at the J3 tip pad (test/check_board.py)
- precision parts: centre-to-centre distance to their IC and the shortest pad-to-pin distance on a shared net
- decoupling: rail pad to the nearest IC supply pin, AGND pad to the nearest AGND via
"""
from pathlib import Path
import argparse
import json
import re
import subprocess
import sys
import tempfile

import pcbnew

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'cad'))

AGND = '/AO/AGND'
CU = {'F.Cu': pcbnew.F_Cu, 'In1.Cu': pcbnew.In1_Cu, 'In2.Cu': pcbnew.In2_Cu, 'B.Cu': pcbnew.B_Cu}
# JLC04081H-3313: F | 0.0994 | In1 | 0.5 core | In2 | 0.0994 | B. The tight return of a track is the layer
# across the thin prepreg; the core neighbour is listed second.
NEIGHBOURS = {'F.Cu': ['In1.Cu'], 'In1.Cu': ['F.Cu', 'In2.Cu'], 'In2.Cu': ['B.Cu', 'In1.Cu'], 'B.Cu': ['In2.Cu']}
STEP = 0.1
CRITICAL_NETS = ['/AO/ATTEN_SJ', '/AO/INV_SJ', '/AO/SUM_SJ', '/AO/OUT_FB', '/AO/OUT_SENSE', '/AO/OUT_TIP',
                 '/AO/OUT_DRV', '/AO/REF5', '/AO/REFN5', '/AO/REF_OUT', '/AO/IN_PROT', '/AO/CV_PROT',
                 '/AO/VCC', '/AO/VEE']
# (part, IC, IC pins it serves): the summing networks, compensation capacitors and output feedback parts
PRECISION = [('RN2', 'U2', ['2', '13']), ('RN3', 'U2', ['9']), ('C23', 'U2', ['1', '2']), ('C24', 'U2', ['8', '9']),
             ('C25', 'U2', ['13', '14']), ('RN1', 'U1', ['13', '14']), ('C26', 'U1', ['13', '14']),
             ('R17', 'U3', ['2']), ('R18', 'U3', ['1', '2']), ('C6', 'U3', ['1', '2'])]


def mm(v):
    return pcbnew.ToMM(v)


def r2(v):
    return None if v is None else round(v, 2)


def agnd_fill(board):
    fill = {}
    for z in board.Zones():
        if z.GetNetname() != AGND:
            continue
        for ly in z.GetLayerSet().Seq():
            name = pcbnew.LayerName(ly)
            if name in CU:
                ps = fill.setdefault(name, pcbnew.SHAPE_POLY_SET())
                ps.Append(z.GetFilledPolysList(ly))
    return fill


def board_area(board):
    bb = board.GetBoardEdgesBoundingBox()
    return mm(bb.GetWidth()) * mm(bb.GetHeight())


def planes(board, fill):
    area = board_area(board)
    tracks = {n: 0.0 for n in CU}
    for t in board.GetTracks():
        if t.GetClass() == 'PCB_TRACK':
            tracks[pcbnew.LayerName(t.GetLayer())] += mm(t.GetLength())
    out = {}
    for name in CU:
        ps = fill.get(name)
        pieces, a, largest = 0, 0.0, 0.0
        if ps is not None:
            ps.Simplify()
            pieces = ps.OutlineCount()
            a = ps.Area() / 1e12
            for k in range(pieces):
                one = pcbnew.SHAPE_POLY_SET()
                one.AddOutline(ps.Outline(k))
                for h in range(ps.HoleCount(k)):
                    one.AddHole(ps.Hole(k, h))
                largest = max(largest, one.Area() / 1e12)
        out[name] = dict(agnd_pieces=pieces, agnd_area_mm2=round(a, 1), agnd_fraction=round(a / area, 3),
                         largest_piece_fraction=round(largest / area, 3), track_mm=round(tracks[name], 1))
    return out


def samples(t):
    a, b = t.GetStart(), t.GetEnd()
    n = max(1, int(mm((b - a).EuclideanNorm()) / STEP))
    for k in range(n):
        f = (k + 0.5) / n
        yield pcbnew.VECTOR2I(int(a.x + (b.x - a.x) * f), int(a.y + (b.y - a.y) * f))


def return_reference(board, fill):
    """Share of non-AGND track length with filled AGND on the thin-prepreg neighbour (and on any neighbour)."""
    per_layer = {n: [0.0, 0.0, 0.0] for n in CU}   # total, over tight AGND, over any-neighbour AGND
    per_net = {}
    for t in board.GetTracks():
        if t.GetClass() != 'PCB_TRACK' or t.GetNetname() == AGND:
            continue
        name = pcbnew.LayerName(t.GetLayer())
        nb = NEIGHBOURS[name]
        pts = list(samples(t))
        seg = mm(t.GetLength()) / len(pts)
        tight = sum(seg for p in pts if nb[0] in fill and fill[nb[0]].Contains(p))
        anyn = sum(seg for p in pts if any(n in fill and fill[n].Contains(p) for n in nb))
        acc = per_layer[name]
        acc[0] += mm(t.GetLength())
        acc[1] += tight
        acc[2] += anyn
        if t.GetNetname() in CRITICAL_NETS:
            d = per_net.setdefault(t.GetNetname(), [0.0, 0.0])
            d[0] += mm(t.GetLength())
            d[1] += tight
    tot = [sum(v[i] for v in per_layer.values()) for i in range(3)]
    return dict(
        layers={n: dict(signal_mm=round(v[0], 1), tight_agnd_fraction=round(v[1] / v[0], 3) if v[0] else None,
                        any_agnd_fraction=round(v[2] / v[0], 3) if v[0] else None) for n, v in per_layer.items()},
        all_signal=dict(signal_mm=round(tot[0], 1), tight_agnd_fraction=round(tot[1] / tot[0], 3) if tot[0] else None,
                        any_agnd_fraction=round(tot[2] / tot[0], 3) if tot[0] else None),
        critical_tight_agnd_fraction={n: round(v[1] / v[0], 3) for n, v in sorted(per_net.items()) if v[0]})


def totals(board):
    tracks = [t for t in board.GetTracks() if t.GetClass() == 'PCB_TRACK']
    vias = [t for t in board.GetTracks() if t.GetClass() == 'PCB_VIA']
    widths = {}
    for t in tracks:
        w = f'{mm(t.GetWidth()):.2f}'
        widths[w] = widths.get(w, 0) + 1
    return dict(segments=len(tracks), length_mm=round(sum(mm(t.GetLength()) for t in tracks), 1), vias=len(vias),
                agnd_vias=sum(1 for v in vias if v.GetNetname() == AGND), widths=dict(sorted(widths.items())))


def critical(board):
    out = {}
    for net in CRITICAL_NETS:
        d = dict(length_mm=0.0, vias=0, layers={})
        for t in board.GetTracks():
            if t.GetNetname() != net:
                continue
            if t.GetClass() == 'PCB_VIA':
                d['vias'] += 1
            else:
                ly = pcbnew.LayerName(t.GetLayer())
                d['layers'][ly] = d['layers'].get(ly, 0.0) + mm(t.GetLength())
                d['length_mm'] += mm(t.GetLength())
        d['length_mm'] = round(d['length_mm'], 2)
        d['layers'] = {k: round(v, 2) for k, v in sorted(d['layers'].items())}
        out[net] = d
    return out


def kelvin(board):
    try:
        import check_board as CB
    except Exception as e:   # noqa: BLE001
        return dict(error=str(e))
    fails, info = [], {}
    try:
        CB.kelvin(board, fails, info)
    except (StopIteration, ValueError) as e:
        return dict(error=f'no Kelvin pads: {e!r}')
    return dict(legs_mm=info.get('kelvin_legs_mm'), meet_only_at_j3_tip=not fails, findings=fails)


def precision(board):
    fps = {fp.GetReference(): fp for fp in board.GetFootprints()}
    out = {}
    for ref, ic, pins in PRECISION:
        if ref not in fps or ic not in fps:
            continue
        a, u = fps[ref], fps[ic]
        cc = mm((a.GetPosition() - u.GetPosition()).EuclideanNorm())
        pin_d = []
        for pin in pins:
            p = u.FindPadByNumber(pin)
            near = [mm((q.GetPosition() - p.GetPosition()).EuclideanNorm()) for q in a.Pads()
                    if q.GetNetname() == p.GetNetname()]
            if near:
                pin_d.append(min(near))
        out[ref] = dict(ic=ic, centre_mm=r2(cc), pad_to_pin_mm=r2(max(pin_d)) if pin_d else None,
                        side='B' if a.IsFlipped() else 'F')
    return out


def decoupling(board):
    pads = {(fp.GetReference(), p.GetNumber()): p for fp in board.GetFootprints() for p in fp.Pads()}
    agnd_vias = [t.GetPosition() for t in board.GetTracks() if t.GetClass() == 'PCB_VIA' and t.GetNetname() == AGND]
    out = {}
    for fp in sorted(board.GetFootprints(), key=lambda f: (re.sub(r'\d', '', f.GetReference()),
                                                           int(re.sub(r'\D', '', f.GetReference()) or 0))):
        role = fp.GetFieldText('Role') if fp.HasField('Role') else ''
        m = re.match(r'(U\d) (VCC|VEE) (decoupling|local)', role)
        if not m:
            continue
        rail = '/AO/' + m.group(2)
        ic = [p for k, p in pads.items() if k[0] == m.group(1) and p.GetNetname() == rail]
        rp = [p for p in fp.Pads() if p.GetNetname() == rail]
        gp = [p for p in fp.Pads() if p.GetNetname() == AGND]
        d_ic = min((mm((a.GetPosition() - b.GetPosition()).EuclideanNorm()) for a in rp for b in ic), default=None)
        d_via = min((mm((g.GetPosition() - v).EuclideanNorm()) for g in gp for v in agnd_vias), default=None)
        out[fp.GetReference()] = dict(ic=m.group(1), rail=m.group(2), kind=m.group(3), pad_to_ic_pin_mm=r2(d_ic),
                                      gnd_pad_to_agnd_via_mm=r2(d_via), side='B' if fp.IsFlipped() else 'F')
    return out


def drc(pcb):
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / 'drc.json'
        subprocess.run(['kicad-cli', 'pcb', 'drc', '--severity-all', '--format', 'json', '-o', str(out), str(pcb)],
                       check=True, capture_output=True)
        rep = json.loads(out.read_text())
    types = {}
    for v in rep.get('violations', []):
        types[v['type']] = types.get(v['type'], 0) + 1
    return dict(violations=len(rep.get('violations', [])), unconnected=len(rep.get('unconnected_items', [])),
                violation_types=dict(sorted(types.items())))


def measure(pcb, with_drc=False):
    board = pcbnew.LoadBoard(str(pcb))
    fill = agnd_fill(board)
    res = dict(board=Path(pcb).name, totals=totals(board), planes=planes(board, fill),
               return_reference=return_reference(board, fill), critical_nets=critical(board), kelvin=kelvin(board),
               precision_parts=precision(board), decoupling=decoupling(board))
    hundred = [v['pad_to_ic_pin_mm'] for v in res['decoupling'].values() if v['kind'] == 'decoupling'
               and v['pad_to_ic_pin_mm'] is not None]
    if hundred:
        res['decoupling_summary'] = dict(n_100nF=len(hundred), worst_100nF_mm=max(hundred),
                                         mean_100nF_mm=round(sum(hundred) / len(hundred), 2),
                                         within_2_1mm=sum(1 for v in hundred if v <= 2.1))
    if with_drc:
        res['drc'] = drc(pcb)
    return res


ROWS = [('Total track length', ('totals', 'length_mm')), ('Vias', ('totals', 'vias')),
        ('AGND vias', ('totals', 'agnd_vias'))]


def _get(d, path):
    for k in path:
        if d is None:
            return None
        d = d.get(k)
    return d


def compare(a, b, md=None):
    rows = list(ROWS)
    for n in CRITICAL_NETS:
        rows.append((f'{n[4:]} length', ('critical_nets', n, 'length_mm')))
        rows.append((f'{n[4:]} vias', ('critical_nets', n, 'vias')))
    for ly in CU:
        rows.append((f'{ly} AGND pieces', ('planes', ly, 'agnd_pieces')))
        rows.append((f'{ly} AGND fraction', ('planes', ly, 'agnd_fraction')))
        rows.append((f'{ly} tracks', ('planes', ly, 'track_mm')))
        rows.append((f'{ly} signal over tight AGND', ('return_reference', 'layers', ly, 'tight_agnd_fraction')))
    rows.append(('All signal over tight AGND', ('return_reference', 'all_signal', 'tight_agnd_fraction')))
    for n in CRITICAL_NETS:
        rows.append((f'{n[4:]} over tight AGND', ('return_reference', 'critical_tight_agnd_fraction', n)))
    rows += [('Kelvin sense leg', ('kelvin', 'legs_mm', 'sense')), ('Kelvin drive leg', ('kelvin', 'legs_mm', 'drive')),
             ('Kelvin meets only at J3 tip', ('kelvin', 'meet_only_at_j3_tip'))]
    for ref, _, _ in PRECISION:
        rows.append((f'{ref} centre to IC', ('precision_parts', ref, 'centre_mm')))
        rows.append((f'{ref} pad to IC pin', ('precision_parts', ref, 'pad_to_pin_mm')))
    rows += [('Worst 100 nF pad to pin', ('decoupling_summary', 'worst_100nF_mm')),
             ('Mean 100 nF pad to pin', ('decoupling_summary', 'mean_100nF_mm')),
             ('100 nF within 2.1', ('decoupling_summary', 'within_2_1mm'))]
    for ref in sorted(set(a.get('decoupling', {})) | set(b.get('decoupling', {})), key=lambda r: int(r[1:])):
        rows.append((f'{ref} pad to pin', ('decoupling', ref, 'pad_to_ic_pin_mm')))
    rows += [('DRC violations', ('drc', 'violations')), ('DRC unconnected', ('drc', 'unconnected'))]
    table = []
    for label, path in rows:
        va, vb = _get(a, path), _get(b, path)
        if va is None and vb is None:
            continue
        delta = round(vb - va, 3) if isinstance(va, (int, float)) and isinstance(vb, (int, float)) \
            and not isinstance(va, bool) else None
        table.append(dict(metric=label, a=va, b=vb, delta=delta))
    if md:
        lines = [f'| Metric | {a["board"]} (A) | {b["board"]} (B) | B − A |', '| --- | --- | --- | --- |']
        lines += [f'| {r["metric"]} | {r["a"]} | {r["b"]} | {"" if r["delta"] is None else r["delta"]} |' for r in table]
        Path(md).write_text('\n'.join(lines) + '\n')
    return table


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pcb', nargs='?')
    ap.add_argument('--out')
    ap.add_argument('--drc', action='store_true', help='also run KiCad DRC (no schematic parity)')
    ap.add_argument('--compare', nargs=2, metavar=('A', 'B'))
    ap.add_argument('--md', help='with --compare: write a markdown table here')
    a = ap.parse_args()
    if a.compare:
        ja, jb = (json.loads(Path(p).read_text()) for p in a.compare)
        table = compare(ja, jb, a.md)
        text = json.dumps(table, indent=1)
    else:
        text = json.dumps(measure(a.pcb, a.drc), indent=1, sort_keys=True)
    if a.out:
        Path(a.out).write_text(text + '\n')
    else:
        print(text)


if __name__ == '__main__':
    main()
