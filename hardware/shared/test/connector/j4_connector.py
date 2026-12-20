"""J4 Eurorack 10-pin power connector: pinout, mated-socket geometry, clearances and an offline fault matrix.

    python3 hardware/shared/test/connector/j4_connector.py            # print a summary
    python3 hardware/shared/test/connector/j4_connector.py --write    # rewrite j4-connector.json
    python3 hardware/shared/test/connector/j4_connector.py --check    # rebuild, compare, run the negative cases

Reads both native boards (.kicad_pcb, parsed as text: no pcbnew needed) and, when kicad-cli is on PATH, the
native schematic netlists. --check needs kicad-cli unless --no-schematic is given; the committed JSON always
records the schematic result, so a run without it cannot rewrite or pass that part.

Everything here is offline geometry and connectivity. Nothing is a physical fit result, and no energized
misconnection test is performed or prescribed: the fault matrix is pin-contact bookkeeping only.
Units mm. Board frame: KiCad absolute, x right and y down as seen from the front (the F side faces the panel).
Z here is height above the board REAR face, + away from the board (the side J4 and the socket are on).
"""
from pathlib import Path
import argparse
import copy
import itertools
import json
import math
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / 'hardware/shared/gen'))
try:
    import numpy  # noqa: F401
except ImportError:
    # CI runners lack numpy; model_geometry only needs it for mesh export, which this check never calls.
    import types
    sys.modules['numpy'] = types.ModuleType('numpy')
import model_geometry as G  # noqa: E402

OUT = HERE / 'j4-connector.json'
EPS = 1e-6

# Retained sources (working copies under .circuit-cache/sources/<source_id>/, git-ignored; hashes are the inspected bytes).
SOURCES = {
    'wurth-61201023021': dict(
        source_id='src-61201023021-ds', document='Wurth Elektronik WR-BHD Female IDC Connector with Strain Relief, 2.54 mm, '
        'order code 61201023021, data sheet revision 001.001 (2020-01-15), 6 pages',
        url='https://www.we-online.com/components/products/datasheet/61201023021.pdf',
        retrieved_via='https://docs.rs-online.com/c047/0900766b813627e4.pdf (RS-hosted copy of the Wurth-generated PDF; '
                      'the we-online.com host returned HTTP 403 to this environment on 2026-12-19)',
        sha256='261f22de9c40c0fbcee220d51adb132114c6bc2d45d9c75bbb358244b5105cde', retrieved='2026-12-19',
        locator='PDF index 0, page 1/6: Dimensions [mm] top, Open, Close and bottom views; Article Properties '
                '(Pins 10, Pl 10.16, L 17.38); title block general tolerance DIN ISO 2768-1m'),
    'doepfer-a100t': dict(
        source_id='src-doepfer-a100-bus', document='Doepfer A-100 Construction Details: bus (a100t_e.htm)',
        url='https://doepfer.de/a100_man/a100t_e.htm',
        sha256='fe61a443b436ea7181c48d502a6f03e41b7cf1b3d2b59a2f1bb9732fcb4b1ea7', retrieved='2026-12-19',
        locator='bus section: unboxed headers on modules; colored (red) wire marks -12 V and points to the bottom; '
                '10-pin version carries -12 V, GND, +12 V'),
    'doepfer-a100z': dict(
        source_id='src-doepfer-a100-accessories', document='Doepfer A-100 accessories (a100z_e.htm)',
        url='https://doepfer.de/a100z_e.htm',
        sha256='184952c34c3abddd5084dac62dd934e745c8bbad7e120f6d4e7e1311c9d562ae', retrieved='2026-12-19',
        locator='A-100BM10: connection cable between module and bus (10-to-16 pin), 20 cm length; bus board V6 note: '
                'nose to the right, red wire to the bottom, older cables may have the 16-pin nose reversed'),
}

# Wurth 61201023021 drawing (page 1). 'dimensioned' = printed dimension; 'general' = printed without its own tolerance,
# DIN ISO 2768-1m applies (+/-0.1 over 3-6 mm, +/-0.2 over 6-30 mm); 'scaled' = measured off the line work (a hold).
SOCKET = {
    'length': (17.38, 0.15, 'dimensioned', 'Open view L +/-0.15; Article Properties L 17.38'),
    'width': (6.0, 0.10, 'general', 'bottom view 6.0 body width'),
    'width_key': (7.0, 0.20, 'general', 'bottom view 7.0 over the polarising key (key protrudes on one long side)'),
    'key_length': (3.70, 0.15, 'dimensioned', 'bottom view 3.70 +/-0.15 key length, centred on the body length'),
    'body_h': (6.9, 0.20, 'general', 'Close view 6.9 body height, mating face to the cover seam'),
    'relief_h': (8.8, 0.50, 'scaled', 'Close view strain relief above the body, 8.8 scaled at 35.6 px/mm from the 3.35 and 2.3 '
                 'dimensions (600 dpi render); tolerance is a project hold'),
    'pitch': (2.54, 0.05, 'dimensioned', 'top view 2.54 +/-0.05 both directions'),
}
# Header and assembly values (XFCN PZ254V-12-10P drawing; KiCad board files; project trials marked as such).
# pin_above is the LCSC-mirror 6.0; the XFCN-hosted copy prints 6.1, pending bench fact fact-pz254v-12-10p-pin-above.
HEADER = dict(insulator=2.5, insulator_tol=0.2, pin_above=6.0, pin_above_tol=0.2, tail=3.0, tail_tol=0.2, contact=0.64)
ASSEMBLY = dict(
    board_t=0.8, board_t_tol=0.1,
    lateral_float=0.10,      # project trial: socket contact float on a 0.64 pin, either direction
    placement=0.10,          # project trial: header seating/drill registration
    trim_tol=0.30,           # project trial: hand trim of a pot tab, +/-
    trim_target=2.0,         # hardware/tzdm-ao-1u/cad/assembly3d.py pot_tab_trim
    bend=(10.0, 2.0),        # A2 trial cable-bend volume (12 worst), unchanged
    min_gap=0.30,            # project screen for the relocation scan
    hp_pitch=5.08,
)

VARIANTS = {
    'tzdm-ao-1u': dict(board=ROOT / 'hardware/tzdm-ao-1u/cad/tzdm-ao-1u.kicad_pcb',
                       sch=ROOT / 'hardware/tzdm-ao-1u/cad/tzdm-ao-1u.kicad_sch',
                       panel=(100.0, 100.0, 170.8, 139.65), hp=14,
                       socket_bounds=(100.0, 108.575, 170.8, 131.075), seat_z=9.0, pot_tab_trim=2.0, seat_tol=0.15,
                       opening='Intellijel 1U rail opening 22.5; the card (21.6) is 0.45 inside each lip'),
    'tzdm-ao-3u': dict(board=ROOT / 'hardware/tzdm-ao-3u/cad/tzdm-ao-3u.kicad_pcb',
                       sch=ROOT / 'hardware/tzdm-ao-3u/cad/tzdm-ao-3u.kicad_sch',
                       panel=(100.0, 40.0, 120.0, 168.5), hp=4,
                       socket_bounds=(100.0, 50.25, 120.0, 158.25), seat_z=9.0, pot_tab_trim=None, seat_tol=0.30,
                       opening='Eurorack 3U: 4HP panel 20.00 actual on a 20.32 pitch'),
}

EXPECTED_PINS = {**{n: 'NEG_RAW' for n in ('1', '2')}, **{str(n): 'AGND' for n in range(3, 9)},
                 **{n: 'POS_RAW' for n in ('9', '10')}}
# SS14 D_SMA: pad 1 cathode, pad 2 anode. D1 in series in +12 V, D2 in series in -12 V.
EXPECTED_DIODES = {'D1': {'1': 'POS_D', '2': 'POS_RAW'}, 'D2': {'1': 'NEG_RAW', '2': 'NEG_D'},
                   'R1': {'1': 'POS_D', '2': 'VCC'}, 'R2': {'1': 'NEG_D', '2': 'VEE'}}
# A20 (#55) put the soft-start FETs Q1/Q2 between the SS14s and R1/R2 in the schematic. The boards keep the pre-A20
# entry until A22 (#57) places Q1/Q2, so the schematic expectation differs from the board one for R1/R2 only.
EXPECTED_SCH = {**EXPECTED_DIODES, 'R1': {'1': 'POS_SOFT', '2': 'VCC'}, 'R2': {'1': 'NEG_SOFT', '2': 'VEE'},
                'Q1': {'1': 'SS_GP', '2': 'POS_D', '3': 'POS_SOFT'}, 'Q2': {'1': 'SS_GN', '2': 'NEG_D', '3': 'NEG_SOFT'}}


def r(v, n=3):
    return None if v is None else round(v + 0.0, n)


def leaf(net):
    return net.rsplit('/', 1)[-1] if net else net


# --- native board -------------------------------------------------------------------------------------------

def read_board(path):
    tree = G.sexpr(Path(path).read_text())
    parts, edges, silk = [], [], []
    for node in tree[1:]:
        if not isinstance(node, list) or not node:
            continue
        if node[0] == 'footprint':
            at = G._child(node, 'at')
            x, y = float(at[1]), float(at[2])
            rot = float(at[3]) if len(at) > 3 else 0.0
            layer = G._child(node, 'layer')[1]
            ref = next((p[2] for p in node if isinstance(p, list) and p[:2] == ['property', 'Reference']), '?')
            pads = {}
            for p in node:
                if not (isinstance(p, list) and p and p[0] == 'pad'):
                    continue
                pa, size, net = G._child(p, 'at'), G._child(p, 'size'), G._child(p, 'net')
                lx, ly = float(pa[1]), float(pa[2])
                prot = float(pa[3]) if len(pa) > 3 else 0.0
                a = math.radians(rot)
                c, s = round(math.cos(a), 12), round(math.sin(a), 12)
                bx, by = x + lx * c + ly * s, y - lx * s + ly * c
                sx, sy = float(size[1]), float(size[2])
                if round(prot) % 180 == 90:  # pad angle in the file is absolute
                    sx, sy = sy, sx
                pads[p[1]] = dict(x=bx, y=by, sx=sx, sy=sy, kind=p[2], net=leaf(net[-1]) if net else None)
            parts.append(dict(ref=ref, fp=node[1].split(':', 1)[-1], x=x, y=y, rot=rot, side='B' if layer == 'B.Cu' else 'F',
                              pads=pads))
        elif node[0] == 'gr_line' and G._child(node, 'layer')[1] == 'Edge.Cuts':
            s, e = G._child(node, 'start'), G._child(node, 'end')
            edges += [(float(s[1]), float(s[2])), (float(e[1]), float(e[2]))]
        elif node[0] == 'gr_text' and G._child(node, 'layer')[1] in ('B.SilkS', 'F.SilkS'):
            at = G._child(node, 'at')
            silk.append(dict(text=node[1], layer=G._child(node, 'layer')[1], x=float(at[1]), y=float(at[2])))
    xs, ys = zip(*edges)
    return dict(parts=parts, outline=(min(xs), min(ys), max(xs), max(ys)), silk=silk)


def part(board, ref):
    return next(p for p in board['parts'] if p['ref'] == ref)


def sch_netlist(sch):
    """{ref: {pin: net leaf}} from kicad-cli's XML export of the native schematic, or None without kicad-cli."""
    if not shutil.which('kicad-cli'):
        return None
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / 'net.xml'
        subprocess.run(['kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadxml', '-o', str(out), str(sch)],
                       check=True, capture_output=True)
        root = ET.parse(out).getroot()
    nets = {}
    for n in root.iter('net'):
        for node in n.iter('node'):
            nets.setdefault(node.get('ref'), {})[node.get('pin')] = leaf(n.get('name'))
    return nets


def pinout(board, sch):
    j4 = part(board, 'J4')
    fails = []
    pcb = {n: p['net'] for n, p in sorted(j4['pads'].items(), key=lambda kv: int(kv[0]))}
    for n, want in EXPECTED_PINS.items():
        if pcb.get(n) != want:
            fails.append(f'J4.{n} on the board is {pcb.get(n)}, expected {want}')
    for ref, pins in EXPECTED_DIODES.items():
        for n, want in pins.items():
            got = part(board, ref)['pads'][n]['net']
            if got != want:
                fails.append(f'{ref}.{n} on the board is {got}, expected {want}')
    sch_rows = None
    if sch is not None:
        sch_rows = {n: sch.get('J4', {}).get(n) for n in pcb}
        for n, want in EXPECTED_PINS.items():
            if sch_rows.get(n) != want:
                fails.append(f'J4.{n} in the schematic is {sch_rows.get(n)}, expected {want}')
        for ref, pins in EXPECTED_SCH.items():
            for n, want in pins.items():
                if sch.get(ref, {}).get(n) != want:
                    fails.append(f'{ref}.{n} in the schematic is {sch.get(ref, {}).get(n)}, expected {want}')
    p = j4['pads']
    stripe_down = p['1']['y'] > p['9']['y'] + EPS and p['2']['y'] > p['10']['y'] + EPS
    if not stripe_down:
        fails.append('J4 pins 1/2 (-12 V, red stripe) are not below pins 9/10 in the front view')
    marks = [dict(text=s['text'].replace('\n', ' / '), layer=s['layer'], at=[r(s['x']), r(s['y'])],
                  distance_to_pin1=r(math.hypot(s['x'] - p['1']['x'], s['y'] - p['1']['y'])))
             for s in board['silk'] if s['layer'] == 'B.SilkS' and
             min(math.hypot(s['x'] - q['x'], s['y'] - q['y']) for q in p.values()) < 12.0]
    marks.sort(key=lambda m: m['distance_to_pin1'])
    stripe_word = any('STRIPE' in m['text'].upper() or 'RED' in m['text'].upper() for m in marks)
    return dict(pcb=pcb, schematic=sch_rows, schematic_checked=sch is not None, stripe_down=stripe_down,
                pin1=[r(p['1']['x']), r(p['1']['y'])], pin9=[r(p['9']['x']), r(p['9']['y'])],
                rear_silk_near_j4=marks, stripe_word_on_board=stripe_word, fails=fails)


# --- mated socket envelope ------------------------------------------------------------------------------------

def frame(j4):
    """Pin-field centre, unit vector along the rows (pin 1 -> pin 9) and across (pin 1 -> pin 2)."""
    p = j4['pads']
    cx = sum(q['x'] for q in p.values()) / len(p)
    cy = sum(q['y'] for q in p.values()) / len(p)
    lx, ly = p['9']['x'] - p['1']['x'], p['9']['y'] - p['1']['y']
    wx, wy = p['2']['x'] - p['1']['x'], p['2']['y'] - p['1']['y']
    ln, wn = math.hypot(lx, ly), math.hypot(wx, wy)
    return (cx, cy), (lx / ln, ly / ln), (wx / wn, wy / wn)


def rect(c, u, w, a0, a1, b0, b1):
    """Axis-aligned rect spanning a0..a1 along u and b0..b1 along w from c (u, w are board axes here)."""
    xs = [c[0] + a * u[0] + b * w[0] for a in (a0, a1) for b in (b0, b1)]
    ys = [c[1] + a * u[1] + b * w[1] for a in (a0, a1) for b in (b0, b1)]
    return ['rect', min(xs), min(ys), max(xs), max(ys)]


def socket_shapes(c, u, w, key_side, worst=False):
    """Body and key rects of the mated socket. key_side -1 = toward the pin-1 column, +1 = toward the pin-2 column."""
    L, Ltol = SOCKET['length'][:2]
    W, Wtol = SOCKET['width'][:2]
    K, Ktol = SOCKET['width_key'][:2]
    KL, KLtol = SOCKET['key_length'][:2]
    grow = ASSEMBLY['lateral_float'] + ASSEMBLY['placement'] if worst else 0.0
    hl = L / 2 + (Ltol + grow if worst else 0.0)
    hw = W / 2 + (Wtol / 2 + grow if worst else 0.0)
    # key face from the pin-field centre: 7.0 over the key minus the far half of the body (contacts centred, assumed)
    kf = (K + Ktol if worst else K) - (W / 2 - (Wtol / 2 if worst else 0.0)) + grow
    hk = KL / 2 + (KLtol + grow if worst else 0.0)
    body = rect(c, u, w, -hl, hl, -hw, hw)
    key = rect(c, u, w, -hk, hk, *sorted((key_side * hw, key_side * kf)))
    return body, key, kf


def heights(worst=False):
    """Z above the board rear: socket mating face, cover, strain-relief top."""
    ins = HEADER['insulator'] - (HEADER['insulator_tol'] if worst else 0.0)
    face = ins
    body = ins + SOCKET['body_h'][0] + (HEADER['insulator_tol'] * 2 + SOCKET['body_h'][1] if worst else 0.0)
    top = body + SOCKET['relief_h'][0] + (SOCKET['relief_h'][1] if worst else 0.0)
    return face, body, top


def rear_obstacles(board, cfg, trimmed):
    """Rear-side solid volumes: THT leads of front parts past the rear face, rear SMT bodies. [(ref, name, shape, z0, z1)]"""
    t = ASSEMBLY['board_t']
    out = []
    for p in board['parts']:
        if p['ref'] == 'J4':
            continue
        fl = G.model_features(p['fp']) if p['fp'] in G.MODELS else None
        if isinstance(fl, tuple):
            fl = fl[0]
        if p['side'] == 'F' and fl:
            for f in fl:
                if not f['through']:
                    continue
                past = -f['h0'] - t
                if trimmed is not None and p['fp'] == 'PTV09A-4020F' and f['name'] in ('lead-4', 'lead-5'):
                    past = min(past, trimmed)
                if past <= EPS:
                    continue
                shape = G.xform_shape(f['shape'], p['x'], p['y'], p['rot'], False)
                out.append((p['ref'], f['name'], shape, 0.0, past))
        elif p['side'] == 'B' and p['fp'] in G.ENVELOPE_HEIGHT:
            h = G.ENVELOPE_HEIGHT[p['fp']][0]
            shape = G.xform_shape(['rect', *G.courtyard_of(p['fp'])], p['x'], p['y'], p['rot'], True)
            out.append((p['ref'], 'body', shape, 0.0, h))
    return out


def front_obstacles(board):
    """Front-side bodies the J4 tails could reach: drawing-derived bodies, envelopes and light columns."""
    out = []
    for p in board['parts']:
        if p['side'] != 'F':
            continue
        fl = G.model_features(p['fp']) if p['fp'] in G.MODELS else None
        if isinstance(fl, tuple):
            fl = fl[0]
        if fl:
            for f in fl:
                if f['through'] or f['h0'] > 3.0:
                    continue
                out.append((p['ref'], f['name'], G.xform_shape(f['shape'], p['x'], p['y'], p['rot'], False)))
            if p['fp'].startswith('LED'):
                out.append((p['ref'], 'light-column', ['circle', p['x'], p['y'], 1.8 + 0.8]))
        elif p['fp'] in G.ENVELOPE_HEIGHT:
            out.append((p['ref'], 'smt', G.xform_shape(['rect', *G.courtyard_of(p['fp'])], p['x'], p['y'], p['rot'], False)))
    return out


def fit(board, cfg):
    j4 = part(board, 'J4')
    c, u, w = frame(j4)
    out = dict(pin_field_centre=[r(c[0]), r(c[1])], rows_axis=[r(u[0]), r(u[1])], pin2_side=[r(w[0]), r(w[1])])
    face, body_top, relief_top = heights()
    wface, wbody, wrelief = heights(worst=True)
    out['z_above_rear'] = dict(mating_face=r(face), mating_face_worst_low=r(wface), cover=r(body_top),
                               cover_worst=r(wbody), strain_relief_top=r(relief_top), strain_relief_top_worst=r(wrelief))
    seat, t, st = cfg['seat_z'], ASSEMBLY['board_t'], cfg['seat_tol']
    bend, bend_tol = ASSEMBLY['bend']
    rear = seat + t
    out['depth_from_panel_rear'] = dict(
        board_rear=r(rear),
        socket_no_relief=r(rear + body_top), socket_no_relief_worst=r(rear + ASSEMBLY['board_t_tol'] + st + wbody),
        socket_with_relief=r(rear + relief_top), socket_with_relief_worst=r(rear + ASSEMBLY['board_t_tol'] + st + wrelief),
        installed_with_relief=r(rear + relief_top + bend),
        installed_with_relief_worst=r(rear + ASSEMBLY['board_t_tol'] + st + wrelief + bend + bend_tol),
        note='seat tolerance as in each variant stack (1U 0.15, 3U 0.30); bend volume is the unchanged A2 trial')
    out['insertion'] = dict(pin_above_insulator=HEADER['pin_above'], pin_above_tol=HEADER['pin_above_tol'],
                            note='The socket seats on the 2.5 insulator; contact wipe point is not on the drawing (NEEDS BENCH).')
    px0, py0, px1, py1 = cfg['panel']
    ox0, oy0, ox1, oy1 = board['outline']
    cases = {}
    for name, side in (('key-toward-pin1-column', -1), ('key-toward-pin2-column', +1)):
        row = {}
        for worst in (False, True):
            body, key, kf = socket_shapes(c, u, w, side, worst)
            env = ['rect', min(body[1], key[1]), min(body[2], key[2]), max(body[3], key[3]), max(body[4], key[4])]
            tag = 'worst' if worst else 'nominal'
            row[tag] = dict(key_face_from_centre=r(kf), envelope=[r(v) for v in env[1:]],
                            beyond_panel_face=dict(left=r(px0 - env[1]), right=r(env[3] - px1), top=r(py0 - env[2]),
                                                   bottom=r(env[4] - py1)),
                            beyond_card=dict(left=r(ox0 - env[1]), right=r(env[3] - ox1), top=r(oy0 - env[2]),
                                             bottom=r(env[4] - oy1)))
            hits = []
            zlo = wface if worst else face
            for trimmed in ((None, cfg['pot_tab_trim']) if cfg['pot_tab_trim'] else (None,)):
                obs = rear_obstacles(board, cfg, trimmed)
                for ref, fname, shape, z0, z1 in obs:
                    ztop = z1 + (ASSEMBLY['board_t_tol'] + (ASSEMBLY['trim_tol'] if trimmed and fname in ('lead-4', 'lead-5')
                                                            else 0.0) if worst else 0.0)
                    for part_name, s in (('body', body), ('key', key)):
                        gap = G.clearance(s, shape)
                        if gap < ASSEMBLY['min_gap'] and ztop > zlo + EPS:
                            hits.append(dict(trim=trimmed, socket=part_name, obstacle=f'{ref}.{fname}', plan_gap=r(gap),
                                             obstacle_top=r(ztop), socket_face=r(zlo), z_overlap=r(ztop - zlo)))
            row[tag]['rear_conflicts'] = sorted(hits, key=lambda h: (str(h['trim']), h['obstacle'], h['socket']))
        cases[name] = row
    out['orientations'] = cases
    if cfg['pot_tab_trim']:
        tip = G.PARAMS['ptv09a']['rear_projection'][0] - t
        tt, bt = ASSEMBLY['trim_tol'], ASSEMBLY['board_t_tol']
        tgt = cfg['pot_tab_trim']
        out['tab_trim'] = dict(
            untrimmed_tip_past_rear=r(tip), untrimmed_overlap_nominal=r(tip - face), untrimmed_overlap_worst=r(tip + bt - wface),
            target=tgt, margin_nominal=r(face - tgt), margin_worst=r(wface - (tgt + tt + bt)),
            max_target_for_zero_worst_margin=r(wface - tt - bt), recommended_max_target=r(wface - tt - bt - ASSEMBLY['min_gap']),
            note='Only the 1.0 polarising key reaches the RV1.5 / RV2.4 tabs in plan; the 6.0 socket body clears their pads. '
                 'Trim tolerance +/-0.3 is a project trial.')
    # nonconductive end stops: blocks at both socket ends limit a row slip below one pitch (2.54)
    L, Ltol = SOCKET['length'][:2]
    stop_gap = 0.25
    inner = L / 2 + Ltol + stop_gap
    stop_len = 1.2
    zones = []
    smt = [o for o in rear_obstacles(board, cfg, cfg['pot_tab_trim'])]
    for end, sgn in (('pin-1 end', -1), ('pin-9 end', +1)):
        a0, a1 = sorted((sgn * inner, sgn * (inner + stop_len)))
        z = rect(c, u, w, a0, a1, -HEADER['contact'] * 0 - 2.5, 2.5)
        inside = board['outline'][0] - EPS <= z[1] and z[3] <= board['outline'][2] + EPS and \
            board['outline'][1] - EPS <= z[2] and z[4] <= board['outline'][3] + EPS
        zones.append(dict(end=end, zone=[r(v) for v in z[1:]], on_card=inside,
                          occupied_by=sorted({o[0] for o in smt if G.clearance(z, o[2]) < 0})))
    out['end_stops'] = dict(
        concept='two nonconductive blocks, 5.0 wide (the header insulator width), 1.2 long, at least 2.5 + 3.0 high, '
                'with their inner faces 0.25 beyond the worst socket length: a row slip is limited to '
                f'{r(2 * stop_gap + 2 * Ltol)} < 2.54, column slips are not stopped',
        max_row_slip=r(2 * stop_gap + 2 * Ltol), zones=zones)
    if cfg['hp'] == 4:
        slack = cfg['hp'] * ASSEMBLY['hp_pitch'] - (px1 - px0)
        o = cases['key-toward-pin1-column']
        out['adjacent_module'] = dict(
            panel_width=r(px1 - px0), hp_allotment=r(cfg['hp'] * ASSEMBLY['hp_pitch']), slack_total=r(slack),
            outward_key_beyond_panel_face=o['nominal']['beyond_panel_face']['left'],
            outward_key_beyond_panel_face_worst=o['worst']['beyond_panel_face']['left'],
            intrusion_into_neighbour_allotment_min=r(max(0.0, o['nominal']['beyond_panel_face']['left'] - slack)),
            intrusion_into_neighbour_allotment_worst=r(o['worst']['beyond_panel_face']['left']),
            body_beyond_panel_face_worst=r(px0 - (frame(j4)[0][0] - (SOCKET['width'][0] / 2 + SOCKET['width'][1] / 2 +
                                                                       ASSEMBLY['lateral_float'] + ASSEMBLY['placement']))),
            depth_band_from_panel_rear=[out['depth_from_panel_rear']['board_rear'] + face,
                                        r(out['depth_from_panel_rear']['board_rear'] + body_top)],
            note='The neighbour gap is 0 to the full slack depending on how both panels sit in their slots; the key '
                 'side is set by the cable crimp, not by this board.')
    return out


# --- relocation scan (A18 input) ----------------------------------------------------------------------------

def scan(board, cfg, step=0.25):
    """Positions of the J4 pin field where both key orientations clear every UNTRIMMED rear THT lead (0.3 screen), the
    tails clear every fixed front body and light column, the pads clear other THT pads and the socket stays on the card.
    Rows as placed and turned 90 degrees; worst-case and nominal socket geometry. Movable SMT parts are only counted."""
    j4 = part(board, 'J4')
    c0, u0, w0 = frame(j4)
    allrear = rear_obstacles(board, cfg, None)
    # board-support standoffs (NPTH): 6.6 keepout on both sides (3U MECHANICAL.md, MH1 M3 hex standoff and rear screw)
    mh = [(p['ref'], 'standoff-keepout', ['circle', q['x'], q['y'], 6.6]) for p in board['parts'] for q in p['pads'].values()
          if q['kind'] == 'np_thru_hole']
    rear = [o for o in allrear if o[1] != 'body'] + [(m[0], m[1], m[2], 0.0, 99.0) for m in mh]
    smt = [o for o in allrear if o[1] == 'body']
    front = [o for o in front_obstacles(board) if o[1] != 'smt'] + mh
    front_smt = [o for o in front_obstacles(board) if o[1] == 'smt']
    ox0, oy0, ox1, oy1 = board['outline']
    rel = [(q['x'] - c0[0], q['y'] - c0[1]) for q in j4['pads'].values()]
    other_pads = [q for p in board['parts'] if p['ref'] != 'J4' for q in p['pads'].values() if q['kind'] == 'thru_hole']
    half_tail = HEADER['contact'] / 2
    gap_min = ASSEMBLY['min_gap']
    out = dict(step=step, screen=gap_min, current=[r(c0[0]), r(c0[1])], cases={})
    for turn in (0, 90):
        if turn:
            u, w = (-u0[1], u0[0]), (-w0[1], w0[0])
            pads = [(-dy, dx) for dx, dy in rel]
        else:
            u, w, pads = u0, w0, rel
        for worst in (True, False):
            feasible = []
            for i in range(int(round((ox1 - ox0) / step)) + 1):
                for j in range(int(round((oy1 - oy0) / step)) + 1):
                    if not (ox0 + 0.0 <= ox0 + i * step <= ox1 and oy0 <= oy0 + j * step <= oy1):
                        continue
                    c = (ox0 + i * step, oy0 + j * step)
                    envs = []
                    for side in (-1, 1):
                        body, key, _ = socket_shapes(c, u, w, side, worst=worst)
                        envs += [body, key]
                    bx0, by0, bx1, by1 = cfg['socket_bounds']
                    if any(s[1] < bx0 - EPS or s[3] > bx1 + EPS or s[2] < by0 - EPS or s[4] > by1 + EPS for s in envs):
                        continue
                    if any(G.clearance(s, o[2]) < gap_min for s in envs for o in rear):
                        continue
                    tails = [['rect', c[0] + dx - half_tail, c[1] + dy - half_tail, c[0] + dx + half_tail, c[1] + dy + half_tail]
                             for dx, dy in pads]
                    if any(G.clearance(tl, o[2]) < gap_min for tl in tails for o in front):
                        continue
                    if any(math.hypot(c[0] + dx - q['x'], c[1] + dy - q['y']) - 0.85 - max(q['sx'], q['sy']) / 2 < gap_min
                           for dx, dy in pads for q in other_pads):
                        continue
                    n_smt = len({o[0] for o in smt for s in envs if G.clearance(s, o[2]) < 0} |
                                {o[0] for o in front_smt for tl in tails if G.clearance(tl, o[2]) < 0})
                    feasible.append((c, n_smt))
            row = dict(feasible_count=len(feasible))
            if feasible:
                best = min(feasible, key=lambda f: (f[1], math.hypot(f[0][0] - c0[0], f[0][1] - c0[1])))
                row['fewest_smt_moves'] = dict(centre=[r(best[0][0]), r(best[0][1])], smt_parts_displaced=best[1])
                xs, ys = [f[0][0] for f in feasible], [f[0][1] for f in feasible]
                row['bbox'] = [r(min(xs)), r(min(ys)), r(max(xs)), r(max(ys))]
            out['cases'][f"rows-{'as-placed' if not turn else 'turned-90'}-{'worst' if worst else 'nominal'}"] = row
    return out


# --- fault matrix --------------------------------------------------------------------------------------------

RAIL_V = {'-12V': -12.0, 'GND': 0.0, '+12V': 12.0, '+5V': 5.0, 'CV': None, 'GATE': None}


def socket_rails(n_pins):
    m = {1: '-12V', 2: '-12V', 3: 'GND', 4: 'GND', 5: 'GND', 6: 'GND', 7: 'GND', 8: 'GND', 9: '+12V', 10: '+12V',
         11: '+5V', 12: '+5V', 13: 'CV', 14: 'CV', 15: 'GATE', 16: 'GATE'}
    return {n: m[n] for n in range(1, n_pins + 1)}


def header_nets():
    return {(rw, cl): EXPECTED_PINS[str(2 * rw + cl + 1)] for rw in range(5) for cl in range(2)}


def insertion(n_pins, rotated, mirrored, dr, dc, nets=None):
    """Board net -> set of bus lines for one socket placement. Socket contact n sits at row (n-1)//2, column (n-1)%2.
    rotated: socket turned 180 degrees (stripe up). mirrored: cable crimped so contact 1 lands on the pin-2 column."""
    nets = nets or header_nets()
    rows = n_pins // 2
    rails = socket_rails(n_pins)
    got = {}
    for n, rail in rails.items():
        k, j = (n - 1) // 2, (n - 1) % 2
        if rotated:
            k, j = rows - 1 - k, 1 - j
        if mirrored:
            j = 1 - j
        rw, cl = k + dr, j + dc
        if (rw, cl) in nets:
            got.setdefault(nets[(rw, cl)], set()).add(rail)
    return got


def evaluate(got):
    """Classify one placement. Diodes: D1 anode POS_RAW -> VCC; D2 cathode NEG_RAW <- VEE (EXPECTED_DIODES)."""
    shorts = sorted('{}: {}'.format(net, ' + '.join(sorted(rails))) for net, rails in got.items() if len(rails) > 1)
    v = {net: (RAIL_V[next(iter(rails))] if len(rails) == 1 else 'short') for net, rails in got.items()}
    def volt(net):
        return v.get(net)
    gnd, pos, neg = volt('AGND'), volt('POS_RAW'), volt('NEG_RAW')
    notes, blocked = [], []
    cls = 'correct'
    if shorts:
        cls = 'bus-short'
        notes.append('bus lines joined through J4 copper ahead of D1/D2 and R1/R2: not blocked on this board')
    if gnd is None and 'AGND' not in got:
        notes.append('AGND open: the module ground is set only through jack sleeves and patch cables')
        cls = cls if cls != 'correct' else 'ground-open'
    elif isinstance(gnd, float) and gnd != 0.0:
        notes.append(f'AGND driven to {gnd:+.0f} V: jack sleeves carry it to other modules through patch cables; not blocked')
        cls = cls if cls != 'correct' else 'ground-offset'
    elif 'AGND' in got and gnd is None:
        notes.append('AGND driven by a bus signal line (CV or GATE): not blocked')
        cls = cls if cls != 'correct' else 'ground-offset'
    ref = gnd if isinstance(gnd, float) else 0.0
    for net, diode, sense in (('POS_RAW', 'D1', +1), ('NEG_RAW', 'D2', -1)):
        val = volt(net)
        if net not in got:
            notes.append(f'{net} open: {"VCC" if sense > 0 else "VEE"} unpowered')
            cls = cls if cls not in ('correct',) else 'partial'
            continue
        if not isinstance(val, float):
            if val is None:
                notes.append(f'{net} on a bus signal line (CV or GATE): {diode} conducts only if that line goes '
                             f'{"above" if sense > 0 else "below"} AGND')
                cls = cls if cls not in ('correct',) else 'signal-on-rail'
            continue
        fwd = (val - ref) * sense
        if fwd > 0:
            if abs(val - ref) != 12.0:
                notes.append(f'{net} at {val - ref:+.0f} V from AGND: {diode} conducts')
                cls = cls if cls not in ('correct',) else 'wrong-voltage'
        else:
            blocked.append(f'{diode} reverse-biased {abs(val - ref):.0f} V' if fwd < 0 else f'{diode} at 0 V')
            if cls == 'correct':
                cls = 'blocked' if fwd < 0 else 'partial'
    if cls in ('blocked', 'partial') and isinstance(volt('POS_RAW'), float) and isinstance(volt('NEG_RAW'), float):
        span = volt('POS_RAW') - volt('NEG_RAW')
        if span < 0:
            notes.append(f'both rails reversed: D1 and D2 are in series reverse across {-span:.0f} V, so either can see up to '
                         f'{-span:.0f} V (SS14 VRRM 40 V, fact-ss14-e3-61t-limits); only diode leakage reaches the module')
    return dict(cls=cls, shorts=shorts, blocked_by=blocked, notes=notes,
                board=dict(sorted((k, ' + '.join(sorted(vs))) for k, vs in got.items())))


def fault_matrix(nets=None):
    rows = []
    for n_pins, label in ((10, '10-pin socket (module end)'), (16, '16-pin socket (wrong cable end)')):
        socket_rows = n_pins // 2
        for rotated, mirrored in itertools.product((False, True), (False, True)):
            for dr in range(-(socket_rows - 1) - 1, 5 + 1):
                for dc in (-1, 0, 1):
                    got = insertion(n_pins, rotated, mirrored, dr, dc, nets)
                    if not got:
                        continue
                    k_rows = set(range(dr, dr + socket_rows)) & set(range(5))
                    # a socket that leaves header rows uncovered while overhanging is a realistic slip only by one row
                    overhang = max(0, -dr) + max(0, dr + socket_rows - 5) if n_pins == 10 else \
                        max(0, dr) + max(0, -(dr + socket_rows - 5))
                    if n_pins == 10 and abs(dr) > 2:
                        continue
                    if n_pins == 16 and not (-(socket_rows - 5) - 1 <= dr <= 1):
                        continue
                    e = evaluate(got)
                    if e['cls'] == 'correct' and dc != 0:
                        e['cls'] = 'correct-half-contacts'
                        e['notes'].append('one contact per rail pair; the socket overhangs the header by one column')
                    if e['cls'] == 'correct' and n_pins == 16:
                        e['notes'].append('the +5 V, CV and GATE rows of the 16-pin socket overhang the header unconnected')
                    rows.append(dict(socket=label, rotated_180=rotated, crimp_mirrored=mirrored, row_shift=dr,
                                     column_shift=dc, rows_engaged=len(k_rows), overhang_rows=overhang, **e))
    return rows


def summarise(rows):
    out = {}
    for rw in rows:
        key = (rw['socket'], rw['cls'])
        out[key] = out.get(key, 0) + 1
    return [dict(socket=k[0], cls=k[1], count=v) for k, v in sorted(out.items())]


# --- report ----------------------------------------------------------------------------------------------------

def build(use_sch=True):
    rep = dict(
        units='mm', purpose='J4 Eurorack 10-pin power connector: pinout, mated socket envelope, clearances, offline fault '
                            'matrix. Offline bookkeeping only: not a fit result, not an energized test.',
        sources=SOURCES, socket={k: dict(value=v[0], tol=v[1], status=v[2], locator=v[3]) for k, v in SOCKET.items()},
        header=HEADER, assembly=ASSEMBLY, variants={}, fails=[])
    for name, cfg in VARIANTS.items():
        board = read_board(cfg['board'])
        sch = sch_netlist(cfg['sch']) if use_sch else None
        pin = pinout(board, sch)
        rep['variants'][name] = dict(board=str(cfg['board'].relative_to(ROOT)), opening=cfg['opening'], pinout=pin,
                                     fit=fit(board, cfg), relocation_scan=scan(board, cfg))
        rep['fails'] += [f'{name}: {f}' for f in pin['fails']]
    rows = fault_matrix()
    rep['fault_matrix'] = dict(
        assumptions=['Header: rows 0-4 = pins 1-2, 3-4, 5-6, 7-8, 9-10; nets as EXPECTED_PINS on both boards.',
                     'Socket: contact n at row (n-1)//2, column (n-1)%2; 10-pin bus -12 V, GND x6, +12 V; 16-pin adds '
                     '+5 V, CV, GATE.',
                     'Shifts: 10-pin row shift -2..+2 and column shift -1..+1; 16-pin placements covering the header '
                     'plus one row either way. Rotated = turned 180 degrees (stripe up); crimp mirrored = contact 1 on the '
                     'pin-2 column (both columns carry the same net, so this changes only column-shift cases).',
                     'Bookkeeping only: no currents, no survival claim, no energized test performed or prescribed.'],
        summary=summarise(rows), rows=rows)
    good = [rw for rw in rows if rw['socket'].startswith('10') and not rw['rotated_180'] and rw['row_shift'] == 0 and
            rw['column_shift'] == 0]
    if not good or any(rw['cls'] != 'correct' for rw in good):
        rep['fails'].append('fault matrix: the aligned 10-pin insertion is not classified correct')
    rev = [rw for rw in rows if rw['socket'].startswith('10') and rw['rotated_180'] and rw['row_shift'] == 0 and
           rw['column_shift'] == 0]
    if any(rw['cls'] != 'blocked' for rw in rev):
        rep['fails'].append('fault matrix: the reversed aligned 10-pin insertion is not blocked by D1/D2')
    model = G.PARAMS['idc-socket']
    pairs = dict(length='length', width='width', key_len='key_length', body_h='body_h')
    for mk, sk in pairs.items():
        if abs(model[mk][0] - SOCKET[sk][0]) > 1e-9:
            rep['fails'].append(f'model_geometry idc-socket {mk} {model[mk][0]} disagrees with the analysis {SOCKET[sk][0]}')
    if abs(model['key_w'][0] - (SOCKET['width_key'][0] - SOCKET['width'][0])) > 1e-9:
        rep['fails'].append('model_geometry idc-socket key_w disagrees with the analysis key width')
    rep['pass'] = not rep['fails']
    return rep


def dumps(rep):
    return json.dumps(rep, indent=1, sort_keys=True, default=lambda o: sorted(o) if isinstance(o, set) else str(o)) + '\n'


def negative_cases():
    """Each mutation must change the verdict or the recorded result."""
    out = {}
    baseline = dumps(build(use_sch=False))
    nets = header_nets()
    nets[(0, 0)] = 'AGND'
    out['J4.1 moved to AGND'] = any(rw['cls'] != 'correct' for rw in fault_matrix(nets)
                                    if rw['socket'].startswith('10') and not rw['rotated_180'] and rw['row_shift'] == 0
                                    and rw['column_shift'] == 0)
    board = read_board(VARIANTS['tzdm-ao-3u']['board'])
    b2 = copy.deepcopy(board)
    for q in part(b2, 'J4')['pads'].values():
        q['net'] = {'NEG_RAW': 'POS_RAW', 'POS_RAW': 'NEG_RAW'}.get(q['net'], q['net'])
    out['J4 rails swapped on 3U'] = bool(pinout(b2, None)['fails'])
    b3 = copy.deepcopy(board)
    for p in b3['parts']:
        if p['ref'] == 'D1':
            p['pads']['1']['net'], p['pads']['2']['net'] = p['pads']['2']['net'], p['pads']['1']['net']
    out['D1 reversed on 3U'] = bool(pinout(b3, None)['fails'])
    b4 = copy.deepcopy(board)
    for q in part(b4, 'J4')['pads'].values():
        q['x'] -= 0.5
    a = fit(board, VARIANTS['tzdm-ao-3u'])['adjacent_module']['outward_key_beyond_panel_face']
    b = fit(b4, VARIANTS['tzdm-ao-3u'])['adjacent_module']['outward_key_beyond_panel_face']
    out['3U J4 moved 0.5 toward the edge'] = b > a + 0.49
    b1 = read_board(VARIANTS['tzdm-ao-1u']['board'])
    f1 = fit(b1, VARIANTS['tzdm-ao-1u'])
    untrimmed = [h for o in f1['orientations'].values() for h in o['nominal']['rear_conflicts'] if h['trim'] is None]
    out['1U untrimmed pot tab under the key'] = any(h['obstacle'].startswith('RV') for h in untrimmed)
    saved = dict(SOCKET)
    SOCKET['width'] = (6.4, 0.0, 'trial', 'retired trial')
    try:
        out['stale socket width detected'] = dumps(build(use_sch=False)) != baseline
    finally:
        SOCKET.clear()
        SOCKET.update(saved)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--no-schematic', action='store_true', help='compare the board-derived part only (no kicad-cli)')
    a = ap.parse_args()
    use_sch = not a.no_schematic
    if use_sch and not shutil.which('kicad-cli'):
        raise SystemExit('FAIL: kicad-cli not on PATH (native schematic netlist needed); use --no-schematic to compare the '
                         'board-derived results only')
    rep = build(use_sch)
    if a.write:
        if not use_sch:
            raise SystemExit('FAIL: --write needs the schematic netlist')
        OUT.write_text(dumps(rep))
        print(f'wrote {OUT.relative_to(ROOT)}')
    if a.check:
        committed = json.loads(OUT.read_text())
        problems = []
        if use_sch:
            if dumps(rep) != OUT.read_text():
                problems.append(f'{OUT.relative_to(ROOT)} is stale: rerun with --write')
        else:
            rep_cmp = json.loads(dumps(rep))
            for name, v in committed['variants'].items():
                v['pinout']['schematic'] = None
                v['pinout']['schematic_checked'] = False
            if json.dumps(rep_cmp, sort_keys=True) != json.dumps(committed, sort_keys=True):
                problems.append(f'{OUT.relative_to(ROOT)} disagrees with the boards (schematic part not compared)')
        neg = negative_cases()
        for k, ok in neg.items():
            print(f"  negative case {'rejected' if ok else 'NOT rejected'}: {k}")
            if not ok:
                problems.append(f'negative case not rejected: {k}')
        problems += rep['fails']
        if problems:
            raise SystemExit('FAIL\n  ' + '\n  '.join(problems))
        print('PASS j4_connector --check' + ('' if use_sch else ' (schematic NOT RUN: --no-schematic)'))
        return
    for name, v in rep['variants'].items():
        f = v['fit']
        print(name, 'pinout fails:', v['pinout']['fails'] or 'none', '| stripe down:', v['pinout']['stripe_down'])
        for o, row in f['orientations'].items():
            print(f"  {o}: nominal beyond panel {row['nominal']['beyond_panel_face']}, conflicts "
                  f"{[(h['trim'], h['obstacle'], h['socket'], h['plan_gap'], h['z_overlap']) for h in row['nominal']['rear_conflicts']]}")
            print(f"  {o}: worst beyond panel {row['worst']['beyond_panel_face']}, conflicts "
                  f"{[(h['trim'], h['obstacle'], h['socket'], h['plan_gap'], h['z_overlap']) for h in row['worst']['rear_conflicts']]}")
        print('  depth', f['depth_from_panel_rear'])
        print('  adjacent', f.get('adjacent_module'))
        print('  scan', v['relocation_scan'])
    for s in rep['fault_matrix']['summary']:
        print(' ', s)
    print('fails', rep['fails'])


if __name__ == '__main__':
    main()
