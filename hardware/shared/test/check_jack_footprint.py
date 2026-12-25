#!/usr/bin/env python3
"""Check the shared jack footprint and its six board placements against the drawing frame.

Run from the repository root with any Python 3.10+ (no KiCad import needed):

    python3 hardware/shared/test/check_jack_footprint.py            # check, then run negative mutations
    python3 hardware/shared/test/check_jack_footprint.py --json OUT # also write a JSON result

Exit 0: the library footprint and all six instantiated J1/J2/J3 placements pass, and every negative
mutation is rejected. Exit 1 otherwise.

What it proves: pad identity S/TN/T <-> drawing pins 1/2/3, the barrel-axis frame
(collinear pads at -6.25 / -3.50 / +4.50 mm, tip on the opposite side), the hole
sizes and shapes, slot orientation (long axis tangential, as the drawing's board
openings are drawn), board placement transforms and nets. What it does not prove:
that a real terminal fits the drills. Try one real jack in the holes before a larger order.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
FP = 'Jack_3.5mm_HOAUC_PJ301CM'
LIB_FILE = ROOT / 'hardware/shared/lib/tzdm-ao.pretty' / f'{FP}.kicad_mod'
BOARDS = {
    'tzdm-ao-1u': ROOT / 'hardware/tzdm-ao-1u/cad/tzdm-ao-1u.kicad_pcb',
    'tzdm-ao-3u': ROOT / 'hardware/tzdm-ao-3u/cad/tzdm-ao-3u.kicad_pcb',
}
PIN_MAP = ROOT / '.claude/skills/component-hoauc-hycw-pj301cm-146b/pin-map.json'

# HOAUC drawing HYC-2610161150, PJ-301CM (LCSC copy sha256 11dd26fc...9532, PDF index 0, "SHEET NO. 1 OF 1"),
# board openings figure: pin 3 is 4.50 from the axis line on one side, pin 2 is 8.00 from pin 3 and pin 1 a further 2.75,
# all on one line through the axis. Circuit figure: 1 sleeve, 2 tip-normal switch, 3 tip.
DRAWING_PIN = {'S': 1, 'TN': 2, 'T': 3}
AXIS_Y = {'S': -6.25, 'TN': -3.5, 'T': 4.5}
# Production geometry of the shared footprint in tzdm-central: round drills as long as the drawing's openings
# (1.4 x 0.7 for T and TN, 1.2 x 0.7 for S). Not tried with a real jack.
HELD = {
    'S': {'shape': 'rect', 'size': (1.9, 1.7), 'drill': ('round', 1.2)},
    'TN': {'shape': 'circle', 'size': (2.0, 2.0), 'drill': ('round', 1.4)},
    'T': {'shape': 'circle', 'size': (2.0, 2.0), 'drill': ('round', 1.4)},
}
NET_T = {'J1': '/AO/IN_TIP', 'J2': '/AO/OFFSET_TIP', 'J3': '/AO/OUT_TIP'}
NET_S = '/AO/AGND'
TOL = 1e-6
POS_TOL = 0.0005


# ------------------------------------------------------------------ s-expressions

TOKEN = re.compile(r'\s*(?:(\()|(\))|"((?:\\.|[^"\\])*)"|([^\s()"]+))')


def parse(text):
    stack, cur = [], []
    pos = 0
    while True:
        m = TOKEN.match(text, pos)
        if not m or m.end() == pos:
            break
        pos = m.end()
        if m.group(1):
            stack.append(cur)
            cur = []
        elif m.group(2):
            done = cur
            cur = stack.pop()
            cur.append(done)
        elif m.group(3) is not None:
            cur.append(('str', m.group(3)))
        else:
            cur.append(m.group(4))
    if stack or len(cur) != 1:
        raise ValueError('unbalanced s-expression')
    return cur[0]


def val(x):
    return x[1] if isinstance(x, tuple) else x


def kids(node, head):
    return [c for c in node if isinstance(c, list) and c and c[0] == head]


def kid(node, head):
    k = kids(node, head)
    return k[0] if k else None


def pad_info(pad):
    """Pad as {name, kind, shape, at(local x, y), angle, size, drill(kind, d|w,l), net}."""
    at = kid(pad, 'at')
    size = kid(pad, 'size')
    drill = kid(pad, 'drill')
    dvals = [val(v) for v in drill[1:] if not isinstance(v, list)]
    if dvals and dvals[0] == 'oval':
        d = ('oval', float(dvals[1]), float(dvals[2]) if len(dvals) > 2 else float(dvals[1]))
    else:
        d = ('round', float(dvals[0]))
    net = kid(pad, 'net')
    netname = None
    if net:
        netname = val(net[-1]) if len(net) > 1 else None
    return {
        'name': val(pad[1]), 'kind': val(pad[2]), 'shape': val(pad[3]),
        'at': (float(at[1]), float(at[2])), 'angle': float(at[3]) if len(at) > 3 else 0.0,
        'size': (float(size[1]), float(size[2])), 'drill': d, 'net': netname,
    }


# ------------------------------------------------------------------ checks

def check_pads(pads, where, errors, local_angle=0.0, held=True):
    """Footprint-frame checks shared by the library and each placement."""
    names = sorted(p['name'] for p in pads)
    if names != sorted(AXIS_Y):
        errors.append(f'{where}: pads {names}, expected S/TN/T')
        return
    by = {p['name']: p for p in pads}
    for name, p in by.items():
        if p['kind'] != 'thru_hole':
            errors.append(f'{where} {name}: {p["kind"]}, expected thru_hole')
        x, y = p['at']
        if abs(x) > TOL or abs(y - AXIS_Y[name]) > TOL:
            errors.append(f'{where} {name}: at ({x}, {y}), expected (0, {AXIS_Y[name]}) in the barrel-axis frame '
                          f'(drawing pin {DRAWING_PIN[name]})')
        rel = (p['angle'] - local_angle) % 180
        d = p['drill']
        if d[0] == 'oval' and abs(d[1] - d[2]) > TOL:
            # Long axis in footprint frame: drill x is along footprint x when the relative pad angle is 0.
            long_along_x = (d[1] > d[2]) == (abs(rel) < 45 or abs(rel - 180) < 45)
            if not long_along_x:
                errors.append(f'{where} {name}: slot long axis radial (along the pin row); the drawing draws it tangential')
        if held:
            h = HELD[name]
            if p['shape'] != h['shape'] or any(abs(a - b) > TOL for a, b in zip(p['size'], h['size'])):
                errors.append(f'{where} {name}: pad {p["shape"]} {p["size"]}, held {h["shape"]} {h["size"]}')
            if d[0] != h['drill'][0] or abs(d[1] - h['drill'][1]) > TOL or (d[0] == 'oval' and abs(d[2] - d[1]) > TOL):
                errors.append(f'{where} {name}: drill {d}, held {h["drill"]}')
    # Frame: tip on the opposite side of the axis from sleeve and switch; switch between axis and sleeve.
    ys = {n: by[n]['at'][1] for n in by}
    if not (ys['T'] > 0 > ys['TN'] > ys['S']):
        errors.append(f'{where}: pad order along the pin row {ys} breaks T | axis | TN | S')


def library(text, errors):
    root = parse(text)
    if val(root[1]) != FP:
        errors.append(f'library: footprint name {val(root[1])}')
    pads = [pad_info(p) for p in kids(root, 'pad')]
    check_pads(pads, 'library', errors)
    return {p['name']: p for p in pads}


def rot(x, y, deg):
    a = math.radians(deg)
    return x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a)


def board(name, text, lib, errors):
    root = parse(text)
    found = {}
    for fp in kids(root, 'footprint'):
        if val(fp[1]) != f'tzdm-ao:{FP}':
            continue
        ref = None
        for prop in kids(fp, 'property'):
            if val(prop[1]) == 'Reference':
                ref = val(prop[2])
        at = kid(fp, 'at')
        fx, fy = float(at[1]), float(at[2])
        fa = float(at[3]) if len(at) > 3 else 0.0
        layer = val(kid(fp, 'layer')[1])
        where = f'{name} {ref}'
        if layer != 'F.Cu':
            errors.append(f'{where}: on {layer}; panel jacks must be on F.Cu')
        if fa % 90:
            errors.append(f'{where}: rotation {fa} is not a multiple of 90')
        pads = [pad_info(p) for p in kids(fp, 'pad')]
        check_pads(pads, where, errors, local_angle=fa)
        for p in pads:
            lp = lib.get(p['name'])
            if lp and (p['shape'], p['size'], p['drill']) != (lp['shape'], lp['size'], lp['drill']):
                errors.append(f'{where} {p["name"]}: differs from the library pad')
            if abs(((p['angle'] - fa) % 360)) > TOL and abs(((p['angle'] - fa) % 360) - 360) > TOL:
                errors.append(f'{where} {p["name"]}: pad angle {p["angle"]} not the footprint angle {fa}')
        by = {p['name']: p for p in pads}
        if set(by) == set(AXIS_Y):
            if by['S']['net'] != NET_S:
                errors.append(f'{where} S: net {by["S"]["net"]}, expected {NET_S}')
            if by['T']['net'] != NET_T.get(ref):
                errors.append(f'{where} T: net {by["T"]["net"]}, expected {NET_T.get(ref)}')
            if not (by['TN']['net'] or '').startswith('unconnected-'):
                errors.append(f'{where} TN: net {by["TN"]["net"]}, expected unconnected')
            world = {n: (fx + rot(*by[n]['at'], fa)[0], fy + rot(*by[n]['at'], fa)[1]) for n in by}
            for n, (wx, wy) in world.items():
                r = math.hypot(wx - fx, wy - fy)
                if abs(r - abs(AXIS_Y[n])) > POS_TOL:
                    errors.append(f'{where} {n}: {r:.4f} mm from the barrel axis, expected {abs(AXIS_Y[n])}')
            # Collinear through the axis, tip opposite.
            ux, uy = rot(0, 1, fa)
            for n, (wx, wy) in world.items():
                along = (wx - fx) * ux + (wy - fy) * uy
                across = -(wx - fx) * uy + (wy - fy) * ux
                if abs(across) > POS_TOL or abs(along - AXIS_Y[n]) > POS_TOL:
                    errors.append(f'{where} {n}: world offset along {along:.4f} across {across:.4f}, expected {AXIS_Y[n]} / 0')
            found[ref] = {'at': [fx, fy], 'rotation': fa,
                          'pads': {n: {'world': [round(world[n][0], 4), round(world[n][1], 4)], 'net': by[n]['net'],
                                       'drill': list(by[n]['drill'])} for n in sorted(by)}}
    if sorted(found) != ['J1', 'J2', 'J3']:
        errors.append(f'{name}: jack placements {sorted(found)}, expected J1 J2 J3')
    return found


def pin_map(errors):
    data = json.loads(PIN_MAP.read_text())
    pm = data['pin_maps'][0]
    if pm['footprint'] != FP:
        errors.append(f'pin-map: footprint {pm["footprint"]}')
    for p in pm['pins']:
        n = p['footprint_pad']
        if n not in DRAWING_PIN or f'drawing pin {DRAWING_PIN[n]}' not in p['function']:
            errors.append(f'pin-map: pad {n} function "{p["function"]}" disagrees with drawing pin {DRAWING_PIN.get(n)}')


def run(texts):
    errors = []
    lib = library(texts['library'], errors)
    placements = {name: board(name, texts[name], lib, errors) for name in BOARDS}
    return errors, placements


# ------------------------------------------------------------------ mutations

def sub1(text, old, new):
    if text.count(old) < 1:
        raise AssertionError(f'mutation anchor missing: {old!r}')
    return text.replace(old, new, 1)


def jack_block(text, ref):
    i = text.find(f'(property "Reference" "{ref}"')
    start = text.rfind(f'(footprint "tzdm-ao:{FP}"', 0, i)
    return start, text.find('\n\t)', i) + 3


def mutate_board(text, ref, fn):
    s, e = jack_block(text, ref)
    return text[:s] + fn(text[s:e]) + text[e:]


def swap_nets(block):
    t = block.replace('(net "/AO/AGND")', '(net "@@S@@")')
    t = re.sub(r'\(net "(/AO/\w+_TIP)"\)', r'(net "/AO/AGND")', t)
    return t.replace('(net "@@S@@")', '(net "/AO/OUT_TIP")')


MUTATIONS = [
    ('library T drill 1.4 -> 1.3', 'library',
     lambda t: sub1(t, '(at 0 4.5) (size 2.0 2.0) (drill 1.4)', '(at 0 4.5) (size 2.0 2.0) (drill 1.3)')),
    ('library TN drill round -> radial slot 0.9 x 1.8', 'library',
     lambda t: sub1(t, '(pad "TN" thru_hole circle (at 0 -3.5) (size 2.0 2.0) (drill 1.4)',
                    '(pad "TN" thru_hole oval (at 0 -3.5) (size 1.6 2.5) (drill oval 0.9 1.8)')),
    ('library S and T pad names swapped', 'library',
     lambda t: sub1(sub1(sub1(t, '(pad "S" ', '(pad "@@" '), '(pad "T" ', '(pad "S" '), '(pad "@@" ', '(pad "T" ')),
    ('library TN moved 0.2 mm', 'library',
     lambda t: sub1(t, '(at 0 -3.5)', '(at 0 -3.3)')),
    ('1U J1 T drill 1.4 -> 1.3 (placement only)', 'tzdm-ao-1u',
     lambda t: mutate_board(t, 'J1', lambda b: sub1(b, '(drill 1.4)', '(drill 1.3)'))),
    ('3U J2 T slot rotated radial', 'tzdm-ao-3u',
     lambda t: mutate_board(t, 'J2', lambda b: re.sub(r'\(drill 1\.4\)', '(drill oval 0.8 1.8)', b, count=1))),
    ('1U J3 S/T nets swapped (pin mapping)', 'tzdm-ao-1u',
     lambda t: mutate_board(t, 'J3', swap_nets)),
    ('3U J1 pad S rotated 90 relative to footprint', 'tzdm-ao-3u',
     lambda t: mutate_board(t, 'J1', lambda b: sub1(b, '(at 0 -6.25)', '(at 0 -6.25 90)'))),
    ('1U J2 footprint flipped to B.Cu', 'tzdm-ao-1u',
     lambda t: mutate_board(t, 'J2', lambda b: sub1(b, '(layer "F.Cu")', '(layer "B.Cu")'))),
    ('3U J3 TN pad shifted off the axis line', 'tzdm-ao-3u',
     lambda t: mutate_board(t, 'J3', lambda b: sub1(b, '(at 0 -3.5)', '(at 0.25 -3.5)'))),
]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--json', type=Path)
    args = ap.parse_args()
    texts = {'library': LIB_FILE.read_text()}
    texts.update({k: p.read_text() for k, p in BOARDS.items()})
    errors, placements = run(texts)
    pin_map(errors)
    for e in errors:
        print('FAIL', e)
    if not errors:
        for b, refs in placements.items():
            for ref, info in sorted(refs.items()):
                print(f'PASS {b} {ref} at {info["at"]} rot {info["rotation"]:g}: ' +
                      ', '.join(f'{n}{info["pads"][n]["world"]}' for n in ('S', 'TN', 'T')))
        print('PASS library footprint, pin map (S/TN/T = drawing pins 1/2/3) and drills S 1.2 / TN 1.4 / T 1.4 round')
    mutation_results = []
    for label, target, fn in MUTATIONS:
        mutated = dict(texts)
        mutated[target] = fn(texts[target])
        errs, _ = run(mutated)
        ok = bool(errs)
        mutation_results.append({'mutation': label, 'rejected': ok, 'first_error': errs[0] if errs else None})
        print(('PASS rejects ' if ok else 'FAIL accepts ') + label + (f': {errs[0]}' if errs else ''))
    failed = bool(errors) or not all(m['rejected'] for m in mutation_results)
    if args.json:
        args.json.write_text(json.dumps({'errors': errors, 'placements': placements,
                                         'mutations': mutation_results, 'result': 'FAIL' if failed else 'PASS'},
                                        indent=1) + '\n')
    print('RESULT', 'FAIL' if failed else 'PASS (geometry/mapping only; terminal fit remains HOLD / NEEDS BENCH)')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
