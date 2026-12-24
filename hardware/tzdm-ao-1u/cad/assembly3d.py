"""Assembled 3D stack of tzdm-ao-1u (board + panel + part models) and its fit checks.

    /usr/bin/python3 assembly3d.py [--board B.kicad_pcb] [--panel P.kicad_pcb] [--out GLB] [--json JSON]
    /usr/bin/python3 assembly3d.py --check      # rebuild in a temp dir, compare with the committed outputs,
                                                 # run the negative cases and the receipt check
    /usr/bin/python3 assembly3d.py --receipts   # rewrite circuit/cad-receipts/geom-*.receipt.json

Needs KiCad's python (pcbnew reads the board and panel) and trimesh. The part geometry, its sources and fidelity
labels, the board/panel transforms and every check live in hardware/shared/gen/model_geometry.py; this file holds
only the 1U constants. Drawing-derived models: PTV09A, WQP518MA, PZ254V-12-10P, both LEDs. Everything else is a
labelled envelope (courtyard x sourced height); the mated IDC socket is the Wurth 61201023021 envelope (strain-relief
height scaled), and the cable bend and nuts are trial envelopes.
Units mm in the report; the GLB is in metres like KiCad's.
"""
from pathlib import Path
import argparse
import hashlib
import json
import sys
import tempfile

CAD = Path(__file__).resolve().parent
sys.path[:0] = [str(CAD.parents[1] / 'shared' / 'gen'), str(CAD.parents[1] / 'shared' / 'panel'), str(CAD)]
import model_geometry as G  # noqa: E402
import panel_art as A  # noqa: E402
from panel import PANEL as FACE  # noqa: E402

GLB = CAD / 'fab' / '3d' / 'tzdm-ao-1u-assembly.glb'
REPORT = CAD.parent / 'test' / 'assembly3d.json'
MANIFEST = CAD / 'fab' / 'manifest.json'
RECEIPTS = G.ROOT / 'circuit' / 'cad-receipts'

CFG = dict(
    variant='tzdm-ao-1u',
    seat_z=10.0,            # layout.BOARD_FRONT_Z: the panel lies on the step of the WQP518MA, 9.0 + 1.0
    board_t=0.8,            # layout.BOARD_T
    panel_t=1.5,            # layout.PANEL_T
    axis_tol=0.05,          # panel bore centre to part axis (check_board.py uses the same limit)
    bore_undersize=0.1,     # bore -0.1 (A2), as in stack_drawing.py
    axis_err=dict(jack=0.10, pot=0.20),
    feature_tol=dict(jack=0.15, pot=0.0),   # thread 6 +/-0.15; shaft 6.0 +0/-0.1
    # The washer is 0.45 to 0.5 thick, so 0.5 is the worst case.
    tol=dict(seat=0.15, board_t=0.10, panel_t=0.10, washer=0.0, nut=0.10, bushing=0.15, collar=0.15),
    header_ztol=0.2,
    pot_tab_trim=2.0,       # RV1/RV2 mounting tabs cut to 2.0 past the rear face: below the IDC socket seat (2.5) beside J4        # stack_drawing.py ph_header tolerance (PZ254V pin length +/-0.20)
    knob_gap=0.5,           # A2 knob skirt gap
    min_front_gap=0.5,      # project screen: air between a front body and the panel rear
    pot_body_tol=0.5,       # assumed: the drawing gives no tolerance on 6.8/1.2; +/-0.5 is its only depth tolerance
    j4_grip=1.0,            # project trial: free margin around the mated IDC socket outline for insertion and removal
    light_guide_d=1.8,      # layout.LIGHT_GUIDE_D trial guide, centred in the bore
    glb_limit=5_000_000,
    holds=[
        'PTV09A housing depth: the drawing side view gives 6.8 from the L datum to the housing front plus 1.2 lugs; '
        'stack.json uses fact-ptv09a-4020f-b103-drawing-4 "depth 6.0 +/-0.5", which on the drawing is a vertical '
        'dimension. The model uses 6.8 + 1.2 (pot front 2.0 behind the panel rear instead of 4.0). Owner fact needs review.',
        'PTV09A body bottom (5.5 below the axis), front plate/lug lateral extent and the terminal tip projection are '
        'scaled from line work, not dimensioned.',
        'WQP518MA terminal sections (A7 hold) and the sleeve-tab bend are not dimensioned: rear terminals are pad-copper envelopes.',
        'WQP518MA nut and thread pitch are UNSOURCED: the nut is an A2 trial envelope. Washer 6 x 9 x 0.5 from a seller table, not measured.',
        'Mated socket: Wurth 61201023021 drawing outline (17.38 x 6.0, key 1.0 x 3.70 on either side) with the strain-relief '
        'height scaled (18.2 above the rear); the real cable socket and its key side are unchecked; cable bend volume trial. '
        'See hardware/shared/test/connector/j4-connector.json.',
        'PZ254V-12-10P insulator centred on the stock KiCad pin field (family placement), dimensions from the XFCN drawing.',
        'Passive, diode and IC bodies are courtyard envelopes with sourced or class heights (ENVELOPE_HEIGHT), not models.',
        'Light guides, knobs and the plug barrels are not modelled; no fit is proven by this model.',
    ],
)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build(out_glb, board=CAD / 'tzdm-ao-1u.kicad_pcb', panel=CAD / 'tzdm-ao-1u-panel.kicad_pcb'):
    asm = G.assemble(dict(CFG), board, panel)
    rep = G.check(asm)
    rep['self_test'] = G.self_test(asm)
    if not all(v['rejected'] for v in rep['self_test'].values()):
        rep['fails'].append('self-test: a negative case was not rejected')
        rep['pass'] = False
    rep['models'] = G.summary(asm, rep)
    front = [(z0, p['ref']) for p, f in G.flat(asm) if p['side'] == 'F' and not f['through']
             for z0 in [G.zrange(f, p, asm)[0]] if z0 >= -G.EPS and not p['fp'].startswith('Jack')]
    gap = min(front)
    # keys kept for test/check_board.py
    rep.update(front_gap_min=round(gap[0], 3), front_gap_worst_part=gap[1], envelopes=len(asm['parts']),
               bare_depth_from_panel_rear=rep['depth']['bare'],
               light_column_intrusions=[[k, i] for k, v in rep['leds'].items() for i in v['intrusions']],
               inputs=dict(board_sha256=sha(board), panel_sha256=sha(panel),
                           geometry_sha256=sha(G.__file__), source_sha256=sha(__file__)))
    if out_glb:
        G.write_glb(asm, out_glb, lambda lift: A.meshes(FACE, lift), A.nut_colours(FACE))
    return rep


def manifest_entry(glb, board, panel):
    return dict(sha256=sha(glb), bytes=Path(glb).stat().st_size, source='assembly3d.py', source_sha256=sha(__file__),
                geometry='model_geometry.py', geometry_sha256=sha(G.__file__), board_sha256=sha(board), panel_sha256=sha(panel))


def dump(rep):
    return json.dumps(rep, indent=1, sort_keys=True) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--board', default=str(CAD / 'tzdm-ao-1u.kicad_pcb'))
    ap.add_argument('--panel', default=str(CAD / 'tzdm-ao-1u-panel.kicad_pcb'))
    ap.add_argument('--out', default=str(GLB))
    ap.add_argument('--json', default=str(REPORT))
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--receipts', action='store_true')
    a = ap.parse_args()
    if a.receipts:
        G.write_receipts(RECEIPTS)
        return 0
    if a.check:
        problems = G.write_receipts(RECEIPTS, check_only=True)
        with tempfile.TemporaryDirectory() as d:
            rep = build(Path(d) / 'a.glb', a.board, a.panel)
            if (Path(d) / 'a.glb').read_bytes() != GLB.read_bytes():
                problems.append(f'{GLB.name} differs from a fresh build')
            if dump(rep) != REPORT.read_text():
                problems.append(f'{REPORT.name} differs from a fresh build')
        if json.loads(MANIFEST.read_text())['models'].get(GLB.name) != manifest_entry(GLB, a.board, a.panel):
            problems.append('fab/manifest.json assembly entry is stale')
        problems += rep['fails']
        print(json.dumps(dict(pass_=not problems, problems=problems, self_test={k: v['rejected'] for k, v in rep['self_test'].items()})))
        return 1 if problems else 0
    rep = build(a.out, a.board, a.panel)
    Path(a.json).write_text(dump(rep))
    if Path(a.out) == GLB:
        man = json.loads(MANIFEST.read_text())
        man['models'][GLB.name] = manifest_entry(GLB, a.board, a.panel)
        MANIFEST.write_text(json.dumps(man, indent=1, sort_keys=True) + '\n')
    print(json.dumps(dict(pass_=rep['pass'], fails=rep['fails'], depth=rep['depth'], front_gap_min=rep['front_gap_min'])))
    return 0 if rep['pass'] else 1


if __name__ == '__main__':
    sys.exit(main())
