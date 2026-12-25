#!/usr/bin/env python3
"""tzdm-ao-3u width decision study. Reads the shared footprints, writes width-study.md/json.

    python3 -I hardware/tzdm-ao-3u/test/width_study.py [--check]

Per-side margins in mm, negative = failure. Budgets: outline tolerance (JLCPCB
CNC precision 0.10 / regular 0.20), placement 0.10, body reserve 0.10, face
loss 0.05, panel-to-card alignment 0.10. --check fails if the committed report differs.
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / 'cad/gen'))
import layout as L  # noqa: E402

LIB = REPO / 'hardware/shared/lib/tzdm-ao.pretty'


def courtyard(name):
    text = (LIB / f'{name}.kicad_mod').read_text()
    xs, ys = [], []
    for m in re.finditer(r'\(fp_line \(start ([-\d.]+) ([-\d.]+)\) \(end ([-\d.]+) ([-\d.]+)\) \(layer "F\.CrtYd"\)', text):
        a, b, c, d = map(float, m.groups())
        xs += [a, c]; ys += [b, d]
    return max(xs) - min(xs), max(ys) - min(ys)


def pad_span_x(name):
    text = (LIB / f'{name}.kicad_mod').read_text()
    lo, hi = 1e9, -1e9
    for m in re.finditer(r'\(pad "[^"]*" thru_hole \w+ \(at ([-\d.]+) [-\d.]+\) \(size ([-\d.]+) [-\d.]+\)', text):
        x, s = map(float, m.groups())
        lo, hi = min(lo, x - s / 2), max(hi, x + s / 2)
    return hi - lo


POT = 'PTV09A-4020F'
JACK = 'Jack_3.5mm_HOAUC_PJ301CM'
POT_CY = courtyard(POT)
JACK_CY = courtyard(JACK)
POT_PADS = pad_span_x(POT)
# Owner-bundle drawing facts (fact-ptv09a-4020f-b103-drawing-4, fact-hycw-pj301cm-146b-body).
POT_BODY, POT_TABS, JACK_BODY, JACK_TOL = 10.0, 11.4, 9.0, 0.15
EDGE_COPPER = 0.30  # tzdm-ao-3u.kicad_dru edge_clearance (JLC >= 0.2 plus margin)
KNOB, PLUG, NUT, HEAD = 10.0, 8.0, 8.0, 5.5

# Doepfer A-100 Table 1 (2HP 9.80, 4HP 20.00); 3HP 14.90 per Elby Designs mechanical spec.
CANDIDATES = [
    ('2HP current parts, card = face - 0.8', 2, 9.80, 9.00),
    ('2HP current parts, card = face', 2, 9.80, 9.80),
    ('3HP card 14.20 (A2 baseline)', 3, 14.90, 14.20),
    ('3HP card 14.25', 3, 14.90, 14.25),
    ('3HP card 14.30', 3, 14.90, 14.30),
    ('4HP card 19.20', 4, 20.00, 19.20),
]

# Routing outcome per HP with the shared schematic (cad/route/ROUTING.md). 3HP: best of ten
# documented freerouting attempts left 5 connections open, so it is not a buildable width.
ROUTED = {2: False, 3: False, 4: True}


def margins(hp, w, card, tol):
    pitch = hp * L.HP_PITCH
    fix_x = w / 2 if hp == 2 else L.FIX['H2'][0]
    m = {
        'pot courtyard to card edge': (card - POT_CY[0]) / 2 - tol - L.PLACEMENT_TOL - L.BODY_RESERVE,
        'pot tab pad copper to edge rule': (card - POT_PADS) / 2 - tol - L.PLACEMENT_TOL - EDGE_COPPER,
        'pot body (10.0) inside face': (w - POT_BODY) / 2 - L.ALIGN_TOL,
        'pot tabs (11.4) inside card': (card - POT_TABS) / 2 - tol - L.PLACEMENT_TOL,
        'jack courtyard to card edge': (card - JACK_CY[0]) / 2 - tol - L.PLACEMENT_TOL - L.BODY_RESERVE,
        'jack body (9.0+0.15) inside face': (w - JACK_BODY - 2 * JACK_TOL) / 2 - L.ALIGN_TOL,
        'card inside face': (w - card) / 2 - L.FACE_LOSS - tol - L.ALIGN_TOL,
        'nut Ø8 inside face': (w - NUT) / 2 - L.ALIGN_TOL,
        'knob Ø10 to pitch boundary': (pitch - KNOB) / 2 - 0.30,
        'plug Ø8 to pitch boundary': (pitch - PLUG) / 2 - 0.30,
        'screw head Ø5.5 to face edge': min(fix_x, w - fix_x) - HEAD / 2 - L.ALIGN_TOL,
    }
    return {k: round(v, 3) + 0.0 for k, v in m.items()}


def front_sweep():
    """Vertical free gap between neighbouring knob/plug circles (same at every width)."""
    order = list(L.STATIONS.items())
    out = []
    for (a, (_, ya)), (b, (_, yb)) in zip(order, order[1:]):
        ra = (KNOB if a.startswith('RV') else PLUG) / 2
        rb = (KNOB if b.startswith('RV') else PLUG) / 2
        out.append((f'{a}-{b}', round(yb - ya - ra - rb - 0.6, 3)))
    return out


def study():
    rows = []
    for label, hp, w, card in CANDIDATES:
        prec = margins(hp, w, card, L.OUTLINE_TOL_PRECISION)
        reg = margins(hp, w, card, L.OUTLINE_TOL_REGULAR)
        rows.append({'candidate': label, 'hp': hp, 'face': w, 'card': card,
                     'precision': prec, 'regular': reg,
                     'pass_precision': min(prec.values()) >= 0, 'pass_regular': min(reg.values()) >= 0,
                     'worst_precision': min(prec.items(), key=lambda kv: kv[1]),
                     'worst_regular': min(reg.items(), key=lambda kv: kv[1])})
    # Smallest HP that passes at the precision outline and routes; within it, the card with
    # the largest worst-case margin.
    hp = min(r['hp'] for r in rows if r['pass_precision'] and ROUTED[r['hp']])
    selected = max((r for r in rows if r['hp'] == hp and r['pass_precision']),
                   key=lambda r: r['worst_precision'][1])
    assert selected['card'] == L.CARD_W and selected['face'] == L.PANEL_W, 'layout.py disagrees with study'
    return {'footprints': {'pot_courtyard': POT_CY, 'pot_pad_span_x': POT_PADS, 'jack_courtyard': JACK_CY},
            'rows': rows, 'front_sweep': front_sweep(), 'selected': selected['candidate']}


A2_ALTERNATIVES = [
    ('2P slim parallel: Piher PT6KV + PJ398SM', 'jack courtyard 9.5 on 9.0 card: −0.25/side; 9.5 card gives 0 courtyard and 0.15 face',
     'FIT.md "2P slim parallel"'),
    ('2P alternate jack: CUI MJ-3507 (9.0 body, 10.5 lugs)', 'body 9.0 on 9.0 card: 0 housing margin; M6×0.5 thread 4.0 leaves 0.2 after 1.6+0.3+1.9',
     'FIT.md "Alternate 2P through-hole jack"'),
    ('2S perpendicular: PT6KH + XKB PJ-320A', 'pot edge at X=10.05 vs 9.80 face: −0.25; Ø5.6 bore leaves 0.10 web',
     'FIT.md "2S perpendicular"'),
]


def markdown(r):
    keys = list(r['rows'][0]['precision'])
    out = ['# tzdm-ao-3u width study', '',
           'Generated by `width_study.py` from the shared footprints and `cad/gen/layout.py`. '
           'Per-side margins in mm after the stated budget; negative fails. '
           'Precision = JLCPCB CNC outline ±0.10 (order option), regular = ±0.20.', '',
           f"Footprint courtyards: pot {r['footprints']['pot_courtyard'][0]:.2f} × {r['footprints']['pot_courtyard'][1]:.2f}, "
           f"pot THT pad span {r['footprints']['pot_pad_span_x']:.2f}, jack {r['footprints']['jack_courtyard'][0]:.2f} × "
           f"{r['footprints']['jack_courtyard'][1]:.2f}.", '',
           '| Check | ' + ' | '.join(f"{x['candidate']}" for x in r['rows']) + ' |',
           '| --- |' + ' --- |' * len(r['rows'])]
    for k in keys:
        out.append(f'| {k} | ' + ' | '.join(f"{x['precision'][k]:+.3f} / {x['regular'][k]:+.3f}" for x in r['rows']) + ' |')
    out.append('| **Result (precision / regular)** | ' + ' | '.join(
        f"{'PASS' if x['pass_precision'] else 'FAIL'} / {'PASS' if x['pass_regular'] else 'FAIL'}" for x in r['rows']) + ' |')
    out += ['', f"**Selected: {r['selected']}.** 2HP fails on the pot body and both courtyards with the shared parts. "
            '3HP passes every check only with the precision outline (±0.10); at the regular ±0.20 the best 3HP card '
            'is −0.025 per side. 3HP 14.25 was the phase-A selection, but it did not route: ten documented '
            'freerouting attempts left at best 5 open connections (cad/route/ROUTING.md). 4HP 19.20 passes every '
            'check at both tolerances, so the regular ±0.20 outline is enough and no precision option is needed.', '',
            'Worst check per candidate (precision): ' + '; '.join(
                f"{x['candidate']}: {x['worst_precision'][0]} {x['worst_precision'][1]:+.3f}" for x in r['rows']) + '.', '',
            '## Front sweep, all widths', '',
            'Free vertical gap between neighbouring Ø10 knob / Ø8 plug circles after 0.6 allowance: ' +
            ', '.join(f'{a} {b:+.2f}' for a, b in r['front_sweep']) + '.', '',
            '## 2HP alternatives already measured by A2 (retained, not re-opened)', '',
            '| Alternative | Failure | Source |', '| --- | --- | --- |']
    out += [f'| {a} | {b} | {c} |' for a, b, c in A2_ALTERNATIVES]
    out += ['', 'A further narrow vertical threaded jack (Switchcraft 35RAPC2AVN4) was looked up; its drawing is '
            'behind a supplier login (SOURCE UNAVAILABLE), so no dimension is claimed. Any 2HP route needs a '
            'different pot and jack in the shared schematic: the current PTV09A body (10.0) is wider than the '
            '2HP face (9.80) before any tolerance.', '']
    return '\n'.join(out)


def main():
    r = study()
    md = markdown(r)
    js = json.dumps(r, indent=1, ensure_ascii=False) + '\n'
    if '--check' in sys.argv:
        ok = (HERE / 'width-study.md').read_text() == md and (HERE / 'width-study.json').read_text() == js
        print('width study', 'matches' if ok else 'DRIFT')
        return 0 if ok else 1
    (HERE / 'width-study.md').write_text(md)
    (HERE / 'width-study.json').write_text(js)
    print('selected', r['selected'])
    for x in r['rows']:
        print(f"{x['candidate']:40} {'PASS' if x['pass_precision'] else 'FAIL'}/{'PASS' if x['pass_regular'] else 'FAIL'}"
              f"  worst {x['worst_precision']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
