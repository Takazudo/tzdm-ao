"""Assembled 3D preview of tzdm-ao-3u (card + panel + part models) and its fit checks.

    /usr/bin/python3 hardware/tzdm-ao-3u/cad/gen/assembly3d.py [--board B] [--panel P]
    /usr/bin/python3 hardware/tzdm-ao-3u/cad/gen/assembly3d.py --check   # rebuild in a temp dir and compare

Writes cad/assembly/tzdm-ao-3u-assembly.glb, cad/assembly/manifest.json (hashes and the ref -> side map the
viewer build checks node names against) and test/assembly3d.json. It lives outside cad/fab/ because gen/fab.py
replaces that directory as a whole. Geometry, fidelity labels and checks: hardware/shared/gen/model_geometry.py.
"""
from pathlib import Path
import argparse
import hashlib
import json
import sys
import tempfile

HERE = Path(__file__).resolve().parent
CAD = HERE.parent
sys.path[:0] = [str(CAD.parents[1] / 'shared' / 'gen'), str(CAD.parents[1] / 'shared' / 'panel')]
sys.path.insert(0, str(HERE))
import model_geometry as G  # noqa: E402
import layout as L  # noqa: E402
import panel_art as A  # noqa: E402
from panel import PANEL as FACE  # noqa: E402

OUT = CAD / 'assembly'
GLB = OUT / 'tzdm-ao-3u-assembly.glb'
MANIFEST = OUT / 'manifest.json'
REPORT = CAD.parent / 'test' / 'assembly3d.json'


def standoff(part):
    """MH1: M3 hex standoff between card and panel (MECHANICAL.md), a trial envelope over its across-corners size."""
    d = G.pv('hardware', 'standoff_d')
    return [G.feat('standoff', ('circle', 0, 0, d), 0, L.CARD_SEAT_Z, 'envelope',
                   note='trial M3 x 9.0 hex standoff, 5.5 AF; part not sourced')]


CFG = dict(
    variant='tzdm-ao-3u',
    seat_z=L.CARD_SEAT_Z,
    board_t=L.CARD_T,
    panel_t=L.PANEL_T,
    axis_tol=L.AXIS_TOL,
    bore_undersize=0.1,
    axis_err=dict(jack=0.2, pot=0.2),          # MECHANICAL.md: card-to-panel axis error 0.2 for pot and jack
    feature_tol=dict(jack=0.15, pot=0.0),
    tol=dict(seat=0.30, board_t=0.10, panel_t=0.10, washer=0.05, nut=0.10, bushing=0.15, collar=0.15),  # gen/stack.py
    header_ztol=0.2,                            # gen/stack.py PH_ALLOW (pin length tolerance)
    knob_gap=0.5,
    min_front_gap=0.5,
    pot_body_tol=0.5,
    j4_grip=1.0,
    light_guide_d=1.8,      # trial light guide (layout LIGHT_GUIDE_D / gen/stack.py), centred in the bore
    glb_limit=5_000_000,
    extra_models={'MH1': standoff},
    holds=[
        'PTV09A housing depth: the drawing side view gives 6.8 from the L datum to the housing front plus 1.2 lugs; '
        'check_board.py and stack.py use "depth 6.0 +/-0.5" (a vertical dimension on the drawing). The model uses 6.8 + 1.2.',
        'PTV09A body bottom, front plate/lug lateral extent and the terminal tip projection are scaled, not dimensioned.',
        'WQP518MA terminal sections and sleeve-tab bend not dimensioned (A7 hold); nut, washer and thread pitch UNSOURCED.',
        'gen/stack.py counts the jack thread beyond the panel front as 4.5 - 2.0 = 2.5; the drawing puts the 1.0 collar '
        'inside the 2.0 panel, so the model gives 3.5 and 1.0 more spare past the nut. Conservative, but the stack needs review.',
        'Mated socket: Wurth 61201023021 drawing outline (17.38 x 6.0, key 1.0 x 3.70 on either side) with the strain-relief '
        'height scaled (18.2 above the rear); the real cable socket and its key side are unchecked. Cable bend volume and the '
        'M3 standoff are trials or envelopes. See hardware/shared/test/connector/j4-connector.json.',
        'Passive, diode and IC bodies are courtyard envelopes; light guides, knobs, the front M3 screw and plugs are not modelled.',
    ],
)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build(out_glb, board, panel):
    asm = G.assemble(dict(CFG), board, panel)
    rep = G.check(asm)
    rep['self_test'] = G.self_test(asm)
    if not all(v['rejected'] for v in rep['self_test'].values()):
        rep['fails'].append('self-test: a negative case was not rejected')
        rep['pass'] = False
    rep['models'] = G.summary(asm, rep)
    rep['inputs'] = dict(board_sha256=sha(board), panel_sha256=sha(panel), geometry_sha256=sha(G.__file__),
                         source_sha256=sha(__file__))
    parts = {p['ref']: dict(side=p['side'], fp=p['fp']) for p in asm['parts']}
    if out_glb:
        G.write_glb(asm, out_glb, lambda lift: A.meshes(FACE, lift, origin=L.ORIGIN), A.nut_colours(FACE))
    return rep, parts


def manifest(glb, board, panel, parts):
    return dict(assembly=dict(glb='assembly/' + Path(glb).name, sha256=sha(glb), bytes=Path(glb).stat().st_size,
                              source='gen/assembly3d.py', source_sha256=sha(__file__), geometry='model_geometry.py',
                              geometry_sha256=sha(G.__file__), board_sha256=sha(board), panel_sha256=sha(panel)),
                parts=parts)


def dump(obj):
    return json.dumps(obj, indent=1, sort_keys=True) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--board', default=str(CAD / 'tzdm-ao-3u.kicad_pcb'))
    ap.add_argument('--panel', default=str(CAD / 'tzdm-ao-3u-panel.kicad_pcb'))
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    if a.check:
        problems = G.write_receipts(G.ROOT / 'circuit' / 'cad-receipts', check_only=True)
        with tempfile.TemporaryDirectory() as d:
            glb = Path(d) / GLB.name
            rep, parts = build(glb, a.board, a.panel)
            if glb.read_bytes() != GLB.read_bytes():
                problems.append(f'{GLB.name} differs from a fresh build')
            if dump(rep) != REPORT.read_text():
                problems.append(f'{REPORT.name} differs from a fresh build')
            fresh = manifest(glb, a.board, a.panel, parts)
            fresh['assembly']['glb'] = 'assembly/' + GLB.name
            if dump(fresh) != MANIFEST.read_text():
                problems.append('assembly/manifest.json differs from a fresh build')
        problems += rep['fails']
        print(json.dumps(dict(pass_=not problems, problems=problems,
                              self_test={k: v['rejected'] for k, v in rep['self_test'].items()})))
        return 1 if problems else 0
    rep, parts = build(GLB, a.board, a.panel)
    REPORT.write_text(dump(rep))
    MANIFEST.write_text(dump(manifest(GLB, a.board, a.panel, parts)))
    print(json.dumps(dict(pass_=rep['pass'], fails=rep['fails'], depth=rep['depth'])))
    return 0 if rep['pass'] else 1


if __name__ == '__main__':
    sys.exit(main())
