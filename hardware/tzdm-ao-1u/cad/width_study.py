"""1U width decision study for tzdm-ao-1u.

Uses the exact courtyards of the shared footprints (PTV09A-4020F, WQP518MA, LED0402)
with the unchanged A2 allowances. Part 1 is an exhaustive search over rotations,
row/stack assignment and left-to-right order of the five panel parts, giving the
smallest board width any rectangular-courtyard arrangement can use. Part 2 measures
the concrete candidate layouts (A2 straight row and the stacked-jack layout used by
the board) at 10, 12 and 14 HP, including front-of-panel sweeps.

Usage: python3 width_study.py [--json OUT.json] [--md OUT.md]
"""
from itertools import permutations, product
from math import hypot
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import layout as L  # noqa: E402

POT = L.parse_courtyard('PTV09A-4020F')
JACK = L.parse_courtyard('Jack_3.5mm_QingPu_WQP518MA')
LED = L.parse_courtyard('LED0402-Kingbright-White')
H_AVAIL = L.BOARD_H - 2 * L.EDGE_ALLOW
# widths that pass mechanically but could not be routed (evidence: test/routing-attempts.md)
ROUTING_FAILED = {12: 'five freerouting runs over the In1 AGND plane stalled at 17-50 open connections; the final locality placer cannot fit all parts (D5/D17/D18 unplaced at 0.20-0.30 mm gaps); see test/routing-attempts.md'}


def extents(rect, deg):
    r = L.place_rect(rect, 0, 0, deg)
    return r[2] - r[0], r[3] - r[1]


def min_board_width(edge=L.EDGE_ALLOW, pair=L.PAIR_ALLOW):
    """Exhaustive left-justified packing; returns min courtyard-limited board width."""
    h_avail = L.BOARD_H - 2 * edge
    parts = ['P', 'P', 'J', 'J', 'J']
    best = None
    for rots in product((0, 90), repeat=5):
        dims = [extents(POT if p == 'P' else JACK, r) for p, r in zip(parts, rots)]
        for align in product((0, 1), repeat=5):
            def conflict(i, j):
                if align[i] != align[j]:
                    return dims[i][1] + dims[j][1] + pair > h_avail + 1e-9
                return True
            for order in permutations(range(5)):
                right = {}
                for i in order:
                    x = edge
                    for j, xr in right.items():
                        if conflict(i, j):
                            x = max(x, xr + pair)
                    right[i] = x + dims[i][0]
                width = max(right.values()) + edge
                if best is None or width < best[0] - 1e-9:
                    best = (width, rots, align, order)
    width, rots, align, order = best
    return dict(min_board_width=round(width, 3), rotations=list(rots), stack=list(align),
                order=list(order), parts=parts, available_height=round(h_avail, 3))


def layout_for(hp, kind):
    """Concrete layouts. 'stack' = IN/CV stacked rotated + 2 pots + OUT; 'row' = A2 straight row."""
    w = L.HP_WIDTH[hp]
    bx0, bx1 = L.BOARD_INSET_X, w - L.BOARD_INSET_X
    by0, by1 = L.BOARD_Y
    if kind == 'stack':
        if hp in L.STATIONS_BY_HP:
            st = {k: dict(v) for k, v in L.STATIONS_BY_HP[hp].items()}
            leds = {k: dict(v) for k, v in L.LEDS_BY_HP[hp].items()}
        else:
            # same topology; spare distributed in the same proportions as the 12HP board
            need = 2 * L.EDGE_ALLOW + 3 * L.PAIR_ALLOW + 13.9 + 13.5 + 13.5 + 9.5
            spare = (bx1 - bx0) - need
            shares = [0.5, 2.0, 2.6, 2.0, 0.5]
            k = spare / sum(shares)
            s = [k * v for v in shares]
            x1 = bx0 + L.EDGE_ALLOW + s[0] + 7.65
            xa = x1 + 6.25 + L.PAIR_ALLOW + s[1] + 6.75
            xo = xa + 13.5 + L.PAIR_ALLOW + s[2]
            xj = xo + 6.75 + L.PAIR_ALLOW + s[3] + 4.75
            st = {k2: dict(v) for k2, v in L.STATIONS_BY_HP[12].items()}
            for ref, x in (('J1', x1), ('J2', x1), ('RV1', xa), ('RV2', xo), ('J3', xj)):
                st[ref]['x'] = x
            leds = {k2: dict(v) for k2, v in L.LEDS_BY_HP[12].items()}
            leds['D9']['x'] = leds['D14']['x'] = x1 + 7.9
            leds['D19']['x'], leds['D20']['x'] = xj - 2.0, xj + 2.0
        return w, st, leds
    if kind == 'row':
        # A2 FIT.md stations (10HP: A2 stagger) (pots Y 18.3, jacks Y 18.8, unrotated, lights 9.4 below jacks)
        xs = {10: [7.7, 19.4, 29, 37, 45], 12: [7.65, 21.85, 34.1, 44.4, 54.7], 14: [9, 25, 40, 52, 64]}[hp]
        refs = ['RV1', 'RV2', 'J1', 'J2', 'J3']
        st = {r: dict(role=r, x=x, y=18.3 if r.startswith('RV') else 18.8, rot=0) for r, x in zip(refs, xs)}
        if hp == 10:  # A2 10HP stagger from project/a2/fit.py
            for r, y in zip(refs, (15.6, 21.8, 17, 21.5, 17)):
                st[r]['y'] = y
        return w, st, {}
    raise ValueError(kind)


def measure(hp, kind):
    w, st, leds = layout_for(hp, kind)
    bx0, bx1 = L.BOARD_INSET_X, w - L.BOARD_INSET_X
    by0, by1 = L.BOARD_Y
    rects = {}
    for ref, s in st.items():
        rects[ref] = L.place_rect(POT if ref.startswith('RV') else JACK, s['x'], s['y'], s['rot'])
    for ref, s in leds.items():
        rects[ref] = L.place_rect(LED, s['x'], s['y'], s['rot'])
    edge_x = min(min(r[0] - bx0, bx1 - r[2]) for r in rects.values())
    edge_y = min(min(r[1] - by0, by1 - r[3]) for r in rects.values())
    keys = sorted(rects)
    pair = min(L.rect_gap(rects[a], rects[b]) for i, a in enumerate(keys) for b in keys[i + 1:])
    worst_pair = min(((L.rect_gap(rects[a], rects[b]), a, b) for i, a in enumerate(keys) for b in keys[i + 1:]))
    # front: knobs on pots, plug barrels on jacks, nuts on jacks, screw heads, bores
    disc = {}
    for ref, s in st.items():
        disc[ref] = (s['x'], s['y'], L.KNOB_D if ref.startswith('RV') else L.PLUG_D)
    sweeps = []
    for i, a in enumerate(sorted(disc)):
        for b in sorted(disc)[i + 1:]:
            (xa, ya, da), (xb, yb, db) = disc[a], disc[b]
            sweeps.append((hypot(xa - xb, ya - yb) - (da + db) / 2 - L.SWEEP_ALLOW, a, b))
    sweep = min(sweeps)
    knob_pair = min(s for s in sweeps if s[1].startswith('RV') and s[2].startswith('RV'))
    knob_free = knob_pair[0] + L.SWEEP_ALLOW
    fix_x = (L.FIX_X0, L.FIX_X0 + L.HP_PITCH * (hp - 3))
    screws = [(x, y) for x in fix_x for y in L.FIX_Y]
    screw = min(hypot(dx - sx, dy - sy) - dd / 2 - L.SCREW_HEAD_D / 2
                for (dx, dy, dd) in disc.values() for sx, sy in screws)
    bores = []
    for ref, s in leds.items():
        for oref, (ox, oy, od) in disc.items():
            nut = L.NUT_D if oref.startswith('J') else L.KNOB_D
            bores.append(hypot(s['x'] - ox, s['y'] - oy) - nut / 2 - L.LED_BORE_D / 2)
    bore = min(bores) if bores else None
    face_x = min(min(s['x'] - d / 2, w - s['x'] - d / 2) for s, (_, _, d) in zip(st.values(), disc.values()))
    rail = (L.RAIL_OPENING - L.BOARD_H) / 2
    res = dict(hp=hp, kind=kind, face_w=w, board_w=round(bx1 - bx0, 3), edge_x=round(edge_x, 3),
               edge_y=round(edge_y, 3), pair=round(pair, 3), worst_pair=f'{worst_pair[1]}/{worst_pair[2]}',
               sweep=round(sweep[0], 3), worst_sweep=f'{sweep[1]}/{sweep[2]}', knob_free=round(knob_free, 3),
               screw=round(screw, 3), led_bore=None if bore is None else round(bore, 3),
               face_x=round(face_x, 3), rail_per_side=round(rail, 3))
    res['edge_x_res'] = round(edge_x - L.EDGE_ALLOW, 3)
    res['edge_y_res'] = round(edge_y - L.EDGE_ALLOW, 3)
    res['pair_res'] = round(pair - L.PAIR_ALLOW, 3)
    res['finger_res'] = round(knob_free - L.FINGER_MIN, 3)
    checks = [res['edge_x_res'], res['edge_y_res'], res['pair_res'], res['sweep'], res['screw'], res['finger_res']]
    if bore is not None:
        checks.append(res['led_bore'])
    res['worst_residual'] = round(min(checks), 3)
    res['verdict'] = 'pass' if min(checks) >= 0 else 'fail'
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--json')
    ap.add_argument('--md')
    a = ap.parse_args()
    pack = min_board_width()
    bare = min_board_width(0.0, 0.0)
    rows = []
    for hp in (10, 12, 14):
        for kind in ('row', 'stack'):
            rows.append(measure(hp, kind))
    avail = {hp: round(L.HP_WIDTH[hp] - 2 * L.BOARD_INSET_X, 3) for hp in (10, 12, 14)}
    bound = {hp: round(avail[hp] - pack['min_board_width'], 3) for hp in (10, 12, 14)}
    passing = sorted(r['hp'] for r in rows if r['verdict'] == 'pass' and bound[r['hp']] >= 0)
    mechanical = passing[0] if passing else None
    # routing gate (phase B): the mechanically smallest width must also route over a continuous AGND plane
    selected = next((hp for hp in passing if hp not in ROUTING_FAILED), None)
    out = dict(pot_courtyard=POT, jack_courtyard=JACK, led_courtyard=LED,
               allowances=dict(edge=L.EDGE_ALLOW, pair=L.PAIR_ALLOW, sweep=L.SWEEP_ALLOW, finger=L.FINGER_MIN,
                               knob=L.KNOB_D, plug=L.PLUG_D, nut=L.NUT_D, screw_head=L.SCREW_HEAD_D),
               packing=pack, packing_bare_courtyards=bare, available_board_width=avail, packing_margin=bound, rows=rows, mechanical_hp=mechanical,
               routing_failed={str(k): v for k, v in ROUTING_FAILED.items()}, selected_hp=selected)
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + '\n')
    hdr = ('| HP | layout | face | board | edge X | edge Y | pair (worst) | front sweep (worst) | knob gap | '
           'screw head | LED bore | worst residual | result |')
    lines = [hdr, '|' + ' --- |' * 13]
    for r in rows:
        lines.append(f"| {r['hp']} | {r['kind']} | {r['face_w']:.2f} | {r['board_w']:.2f} | {r['edge_x']:+.2f} | "
                     f"{r['edge_y']:+.2f} | {r['pair']:+.2f} ({r['worst_pair']}) | {r['sweep']:+.2f} ({r['worst_sweep']}) | "
                     f"{r['knob_free']:.2f} | {r['screw']:+.2f} | "
                     f"{'n/a' if r['led_bore'] is None else format(r['led_bore'], '+.2f')} | {r['worst_residual']:+.2f} | {r['verdict']} |")
    table = '\n'.join(lines)
    print(f"exhaustive minimum board width {pack['min_board_width']} mm (height {pack['available_height']} after edges); "
          f"bare courtyards with no allowance {bare['min_board_width']} mm")
    for hp in (10, 12, 14):
        print(f'  {hp}HP board {avail[hp]} -> packing margin {bound[hp]:+.3f}')
    print(table)
    print('mechanically smallest', mechanical, '; routing failed', sorted(ROUTING_FAILED), '; selected', selected)
    if a.md:
        Path(a.md).write_text(table + '\n')
    return 0 if selected == L.HP else 1


if __name__ == '__main__':
    sys.exit(main())
