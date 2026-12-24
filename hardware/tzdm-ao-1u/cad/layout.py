"""Single geometry source for the tzdm-ao-1u board, panel, width study and checks.

Front-view panel coordinates in mm: origin at the panel's top-left corner seen from
the front, X right, Y down. Z is depth into the case from the panel's rear face.
The KiCad board and panel use the same axes, shifted by ORIGIN, and both are
viewed from F (the panel-facing side of the board, the front of the panel).
"""
from math import cos, radians, sin
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CAD = Path(__file__).resolve().parent
LIB = ROOT / 'hardware/shared/lib/tzdm-ao.pretty'
ORIGIN = (100.0, 100.0)

# Intellijel "1U Technical Specifications" (fetched 2026-12-17, see test/width-study.md):
# 39.65 panel height, screws 3.0 from top/bottom edge (33.65 pitch), typical PCB height 22.5 between the rail lips.
PANEL_H = 39.65
# M3 slots, long side across the panel, top right and bottom left: logo and name use the other two corners.
# https://tzdm.zudolab.dev/docs/architecture/panels/
FIX_L, FIX_D = 10.28, 3.2
FIX_IN = (6.045, 3.0)        # slot centre from the side and from the edge
RAIL_OPENING = 22.5
# Doepfer A-100 table 1 face widths (the Intellijel page scales the Doepfer 3U system).
HP_WIDTH = {10: 50.5, 12: 60.6, 14: 70.8}
HP_PITCH = 5.08

# A2 (project/a2/FIT.md) study allowances kept unchanged.
BOARD_H = 21.6               # centred in the 22.5 opening: 0.45 per side
BOARD_INSET_X = 0.4          # board = face width - 0.8
EDGE_ALLOW = 0.30            # courtyard to board edge: 0.1 outline + 0.1 placement + 0.1 body
PAIR_ALLOW = 0.40            # 0.20 per facing part
KNOB_D = 10.0                # trial knob
PLUG_D = 8.0                 # trial plug barrel
NUT_D = 8.0                  # trial jack nut OD (WQP518MA panel hardware UNSOURCED)
SCREW_HEAD_D = 5.5           # trial rack screw head
SWEEP_ALLOW = 0.6            # combined diameter/registration allowance on front sweeps
FINGER_MIN = 6.0             # project trial: free gap between two knobs for a bare finger

HP = int(os.environ.get('AO1U_HP', '14'))   # override only to reproduce test/routing-attempts.md
PANEL_W = HP_WIDTH[HP]
# The committed placement and routing session were made with the potentiometer lugs at the wrong 5.3 from the shaft (the
# Bourns drawing gives 4.4). They are still replayed that way; route_board.correct_lugs then puts the lugs in their place
# and re-routes only what is in the way. A new --reroute should drop this.
POT_FP = 'PTV09A-4020F'
LUG_X, LUG_X_SESSION = 4.4, 5.3
LUG_W, LUG_W_SESSION = 2.3, 2.4   # pad width: 0.25 round the slot, so that U2 fits between the lugs of RV1
FIX = {'H1': (PANEL_W - FIX_IN[0], FIX_IN[1]), 'H2': (FIX_IN[0], PANEL_H - FIX_IN[1])}
BOARD_X = (BOARD_INSET_X, PANEL_W - BOARD_INSET_X)
BOARD_Y = ((PANEL_H - BOARD_H) / 2, (PANEL_H + BOARD_H) / 2)

# Panel-facing stations per width (front-view panel coordinates, KiCad rotation in degrees).
# 12HP is the phase-A placement that could not be routed over a continuous AGND plane (test/routing-attempts.md);
# 14HP is the same stacked topology with the width_study spare split, rounded to 0.05.
STATIONS_BY_HP = {
    12: {'J1': dict(role='IN', x=8.85, y=14.608, rot=90),
         'J2': dict(role='CV', x=8.85, y=25.042, rot=90),
         'RV1': dict(role='ATTEN', x=24.25, y=19.5, rot=0),
         'RV2': dict(role='OFFSET', x=40.75, y=19.5, rot=0),
         'J3': dict(role='OUT', x=54.65, y=19.5, rot=0)},
    14: {'J1': dict(role='IN', x=9.5, y=14.608, rot=90),
         'J2': dict(role='CV', x=9.5, y=25.042, rot=90),
         'RV1': dict(role='ATTEN', x=27.6, y=19.5, rot=0),
         'RV2': dict(role='OFFSET', x=47.6, y=19.5, rot=0),
         'J3': dict(role='OUT', x=64.2, y=19.5, rot=0)},
}
# Indicator LEDs on F, lit through panel bores (light guide trial Ø1.8 in Ø2.2 bores).
LEDS_BY_HP = {
    12: {'D9': dict(role='IN', x=16.75, y=11.6, rot=0),
         'D14': dict(role='CV', x=16.75, y=28.9, rot=0),
         'D19': dict(role='OUT', x=52.65, y=28.6, rot=0),
         'D20': dict(role='CLIP', x=56.65, y=28.6, rot=0)},
    14: {'D9': dict(role='IN', x=17.4, y=11.6, rot=0),
         'D14': dict(role='CV', x=17.4, y=28.9, rot=0),
         'D19': dict(role='OUT', x=62.2, y=28.6, rot=0),
         'D20': dict(role='CLIP', x=66.2, y=28.6, rot=0)},
}
# J4 Eurorack 2x5 pin header on the rear, rows vertical in the gap between the RV1 and RV2 tabs, pin 1 (-12 V, ribbon
# stripe) bottom-left; footprint origin = pin 1. The pin field is centred in the gap and on the board height.
J4_BY_HP = {12: dict(x=31.73, y=24.905, rot=0), 14: dict(x=36.33, y=24.905, rot=0)}

# Routing architecture (test/routing-attempts.md, issue #24). 'a4': the continuous AGND plane on In1, tracks on
# F/In2/B. 'a10': the plane on In2, next to the rear ICs across the 0.0994 prepreg, tracks on F/In1/B, and the
# precision parts placed before the power-entry chain. Each has its own committed routing session.
ROUTINGS = {'a4': dict(plane='In1.Cu', inner='In2.Cu', critical_first=False, ses='tzdm-ao-1u.ses'),
            # wide_refine: extra (window mm, sweeps) refinement passes after the 3 mm one; negotiated: the maze
            # finisher's rip-up crosses other nets at a growing cost and removes only the copper it hits
            'a10': dict(plane='In2.Cu', inner='In1.Cu', critical_first=True, ses='tzdm-ao-1u-a10.ses', negotiated=True,
                        wide_refine=[(8.0, 2), (3.0, 2)]),
            # the 'a4' placement and routing with the inner layers exchanged: the committed 'a4' session is replayed
            # with its In2 wires on In1, so the plane moves to In2 with no re-route (every via is a through via)
            'a10-plane': dict(plane='In2.Cu', inner='In1.Cu', critical_first=False, ses='tzdm-ao-1u.ses',
                              ses_layers={'In2.Cu': 'In1.Cu'}),
            # A18 (issue #40): a10 plus decoupler placement groups. decouple='group': each 100 nF capacitor (and C3 at
            # the REF5050 input) sits on its IC's side, its rail pad facing the supply pin, joined by a scripted straight
            # stub before freerouting; 'under': the capacitor on the opposite side over the pin, joined through one via.
            # sense_lane: OUT_SENSE pre-routed on the inner layer along the top edge. sw_en_bridge: the switch enable pins
            # joined under U5 on the inner layer. ref_group: the REF5050 output network locked at U6.
            'a18': dict(plane='In2.Cu', inner='In1.Cu', critical_first=True, ses='tzdm-ao-1u-a18.ses', negotiated=True,
                        wide_refine=[(8.0, 2), (3.0, 2)], decouple='group', sense_lane=True, sw_en_bridge=True,
                        ref_group=True),
            'a18-under': dict(plane='In2.Cu', inner='In1.Cu', critical_first=True, ses='tzdm-ao-1u-a18-under.ses',
                              negotiated=True, wide_refine=[(8.0, 2), (3.0, 2)], decouple='under', sense_lane=True,
                              sw_en_bridge=True)}
# A22 (issue #57): a18 plus the A20 soft-start. soft_start: each FET sits in the power chain between its SS14 and
# its fusible resistor, with its gate network locked within GATE_REACH of the gate on the FET's side (power entry may
# use either side). extra_critical: the jack-protection series and termination parts locked at their U5 pins.
# big_early: test pads, then the large leftovers before the 0603s. late_place: a part the greedy pass strands is
# placed against the refined state. gnd_via: both sides kept clear at the U5.3 ground via, which agnd_first fans out
# before its neighbours claim the room.
A22 = dict(ROUTINGS['a18'], soft_start=True, late_place=True, big_early=True, agnd_first=('U5',), gnd_via=[('U5', '3')],
           extra_critical=[('R9', [('U5', '13')]), ('R10', [('U5', '13')]), ('R7', [('U5', '16')]),
                           ('R8', [('U5', '16')])], u2_vee_stub=True)
ROUTINGS['a22'] = dict(A22, ses='tzdm-ao-1u-a22.ses')
# production 'a22'; 'a18' replays only at edd48e0 (before the soft-start), 'a4' and 'a10-plane' only at fb64025 (JST
# J4 placement), 'a10' only at 750362a (A17 lands)
ROUTING = os.environ.get('AO1U_ROUTING', 'a22')
PLANE_LAYER = ROUTINGS[ROUTING]['plane']          # AGND only, never tracks
INNER_SIGNAL_LAYER = ROUTINGS[ROUTING]['inner']   # the inner routing layer; carries the Kelvin legs
STATIONS = STATIONS_BY_HP[HP]
LEDS = LEDS_BY_HP[HP]
J4 = J4_BY_HP[HP]
LED_BORE_D = 2.2
LIGHT_GUIDE_D = 1.8
POT_BORE_D = 6.8              # Ø6 +0/-0.1 shaft, 0.4 radial
JACK_BORE_D = 7.0             # Ø6±0.15 thread; the washer in front hides the rest: https://tzdm.zudolab.dev/docs/architecture/panels/

# Depth stack (Z from panel rear face, mm). See test/mechanical.md.
PANEL_T = 1.5                 # black anodised aluminium
BOARD_T = 0.8
BOARD_FRONT_Z = 10.0          # jack body 9.0 and its step 1.0; the panel lies on the step


def panel_holes():
    """(ref, role, x, y, diameter) for every panel hole, in panel coordinates. The width of a screw slot stands for its diameter."""
    holes = [(ref, 'fixing', x, y, FIX_D) for ref, (x, y) in FIX.items()]
    for ref, s in STATIONS.items():
        d = POT_BORE_D if ref.startswith('RV') else JACK_BORE_D
        holes.append((f'B_{ref}', s['role'], s['x'], s['y'], d))
    for ref, s in LEDS.items():
        holes.append((f'L_{ref}', s['role'] + ' light', s['x'], s['y'], LED_BORE_D))
    return holes


def footprint_name(fp):
    return fp.split(':', 1)[1]


def sexpr(text):
    """Balanced s-expression tree of a KiCad file: nested lists of atoms (quoted strings unquoted)."""
    stack = [[]]
    for tok in re.findall(r'"(?:[^"\\]|\\.)*"|[()]|[^\s()"]+', text):
        if tok == '(':
            stack.append([])
        elif tok == ')':
            node = stack.pop()
            stack[-1].append(node)
        else:
            stack[-1].append(tok[1:-1] if tok.startswith('"') else tok)
    return stack[0][0]


def parse_courtyard(name, layer='F.CrtYd'):
    """Bounding box of the courtyard graphics on `layer`, each graphic item read on its own."""
    xs, ys = [], []
    for g in sexpr((LIB / f'{name}.kicad_mod').read_text())[1:]:
        if not isinstance(g, list) or g[0] not in ('fp_line', 'fp_rect', 'fp_poly', 'fp_circle', 'fp_arc'):
            continue
        if not any(isinstance(c, list) and c[0] == 'layer' and c[1] == layer for c in g):
            continue
        pts = {}
        for c in g:
            if isinstance(c, list) and c[0] in ('start', 'mid', 'end', 'center'):
                pts[c[0]] = (float(c[1]), float(c[2]))
            if isinstance(c, list) and c[0] == 'pts':
                pts.update({('xy', i): (float(q[1]), float(q[2])) for i, q in enumerate(c[1:]) if q[0] == 'xy'})
        if g[0] == 'fp_circle':
            (cx, cy), (ex, ey) = pts['center'], pts['end']
            r = ((ex - cx) ** 2 + (ey - cy) ** 2) ** 0.5
            pts = {'a': (cx - r, cy - r), 'b': (cx + r, cy + r)}
        elif g[0] == 'fp_arc':
            raise ValueError(f'{name}: arc courtyard not supported')
        for x, y in pts.values():
            xs.append(x)
            ys.append(y)
    if not xs:
        raise ValueError(f'{name}: no courtyard')
    return min(xs), min(ys), max(xs), max(ys)


def parse_pads(name):
    text = (LIB / f'{name}.kicad_mod').read_text()
    pads = []
    for m in re.finditer(r'\(pad "([^"]*)" (\w+) (\w+) \(at ([-\d.]+) ([-\d.]+)(?: [-\d.]+)?\) \(size ([-\d.]+) ([-\d.]+)\)(?: \(drill ([-\d.]+)\))?', text):
        num, kind, shape, x, y, w, h, drill = m.groups()
        pads.append(dict(num=num, kind=kind, x=float(x), y=float(y), w=float(w), h=float(h),
                         drill=float(drill) if drill else None))
    return pads


def rot_pt(x, y, deg):
    """KiCad footprint rotation: +deg is counter-clockwise on screen (Y down)."""
    a = radians(deg)
    return x * cos(a) + y * sin(a), -x * sin(a) + y * cos(a)


def place_rect(rect, x, y, deg, back=False):
    x0, y0, x1, y1 = rect
    if back:
        x0, x1 = -x1, -x0
    pts = [rot_pt(px, py, deg) for px in (x0, x1) for py in (y0, y1)]
    return (x + min(p[0] for p in pts), y + min(p[1] for p in pts),
            x + max(p[0] for p in pts), y + max(p[1] for p in pts))


def place_pt(px, py, x, y, deg, back=False):
    if back:
        px = -px
    dx, dy = rot_pt(px, py, deg)
    return x + dx, y + dy


def rect_gap(a, b):
    """Separating-axis gap between two axis-aligned rectangles (negative = overlap)."""
    return max(b[0] - a[2], a[0] - b[2], b[1] - a[3], a[1] - b[3])
