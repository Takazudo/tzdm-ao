"""Package meshes for the 3D previews, made from the KiCad official 3D library (tag 10.0.9).

    /usr/bin/python3 hardware/shared/gen/package_meshes.py           # fetch (pinned), convert, write meshes + receipts
    /usr/bin/python3 hardware/shared/gen/package_meshes.py --check   # offline: committed meshes match manifest and receipts

The STEP files are fetched by tag and checked against the SHA-256 below into .circuit-cache/ (not committed). Each one
is tessellated by kicad-cli on a temporary one-footprint board, moved to the footprint frame (origin = footprint origin,
y = 0 at the seating plane (mounting face), +y away from the board; x and z = KiCad x and y) and merged into one vertex-coloured mesh.
The meshes are generic package models (fidelity "family"): they show what the part looks like, they do not prove the
exact part. model_geometry.py places them in the assembly GLBs for display only; every fit check keeps the courtyard
envelope.
"""
from pathlib import Path
import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import urllib.request

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LIB = ROOT / 'hardware' / 'shared' / 'lib' / 'tzdm-ao.pretty'
OUT = ROOT / 'hardware' / 'shared' / 'models' / 'kicad-packages'
MANIFEST = OUT / 'manifest.json'
RECEIPTS = ROOT / 'circuit' / 'cad-receipts'
CACHE = ROOT / '.circuit-cache' / 'kicad-packages3d-10.0.9'
TAG = '10.0.9'
URL = 'https://gitlab.com/kicad/libraries/kicad-packages3D/-/raw/{tag}/{path}'

# footprint -> (library path, STEP sha256, note on how the library package relates to the fitted part)
PACKAGES = {
    'C_0603_1608Metric': ('Capacitor_SMD.3dshapes/C_0603_1608Metric.step',
                          '4857b3dc717675bf1fb22edda622ac3b3ae03cf44d81eefaf3fa3ba3a86d84c1', 'generic 0603 chip capacitor'),
    'C_1206_3216Metric': ('Capacitor_SMD.3dshapes/C_1206_3216Metric.step',
                          '11e948c72c90e2b6322436b72745f40ff4e8ba0da64fb2a0df943dfa61e89c1a', 'generic 1206 chip capacitor'),
    'R_0603_1608Metric': ('Resistor_SMD.3dshapes/R_0603_1608Metric.step',
                          '1875571c326d0d9e96f36b4efeb8094068ef7619f0a449c781caf0b49c2e5861', 'generic 0603 chip resistor'),
    'R_0805_2012Metric': ('Resistor_SMD.3dshapes/R_0805_2012Metric.step',
                          'ded342cdb394fb45395227beaaa75cc390613cf2581b29cd6d22c12abd6103b2', 'generic 0805 chip resistor'),
    'R_1206_3216Metric': ('Resistor_SMD.3dshapes/R_1206_3216Metric.step',
                          'f5d1ea5c47935091292bd1c6c698e0df88d3d4bbf92bf66b4c97e49df5be9ebc', 'generic 1206 chip resistor'),
    'R_1210_3225Metric': ('Resistor_SMD.3dshapes/R_1210_3225Metric.step',
                          '44b152a107ee844595f54f1205cd4e0e37cebb9635affbe45f530daada41d245', 'generic 1210 chip resistor'),
    'R_Array_Convex_4x0612': ('Resistor_SMD.3dshapes/R_Array_Convex_4x0603.step',
                              'bec072c4d44e4c5ff693e18ede4078c7e66e7a670d53b00a20edd2c0aecdf3c2', 'KiCad has no 4x0612 model; its 4x0603 convex array has the same 3.2 x 1.6 body '
                                  'and 0.8 pitch as the Vishay ACAS 0612 array'),
    'R_Array_Convex_2x0606': ('Resistor_SMD.3dshapes/R_Array_Convex_2x0603.step',
                              'bf30192984daebe8e40811f383639fa1a6a64c139b9cc52b6237c0aa643c013b', 'KiCad has no 2x0606 model; its 2x0603 convex array has the same 1.6 x 1.6 body '
                                  'and 0.8 pitch as the Vishay ACAS 0606 array'),
    'D_SMA': ('Diode_SMD.3dshapes/D_SMA.step',
              '1cfddd4e3b1bf22b8fc6ee3258c2aade882ed7b85b528e23b9db42437775a1db', 'generic SMA (DO-214AC)'),
    'SOD-123': ('Diode_SMD.3dshapes/D_SOD-123.step', 'b3dc4065573abc72e3d5b4cca0e908f72a24205a41b6284b1f75ccacbe99adf8', 'generic SOD-123'),
    'SOT-23': ('Package_TO_SOT_SMD.3dshapes/SOT-23.step', 'dd5d1711204e1d8d26cd11490923bd84340820baa69538c385a4300ec2539bc0', 'generic SOT-23-3'),
    'TSSOP-14_4.4x5mm_P0.65mm': ('Package_SO.3dshapes/TSSOP-14_4.4x5mm_P0.65mm.step', '19b9b2166b135541d1becff84430790f016da306c8a8b90f925b2e66d0bbaee5', 'generic TSSOP-14 (PW)'),
    'TSSOP-8_4.4x3mm_P0.65mm': ('Package_SO.3dshapes/TSSOP-8_4.4x3mm_P0.65mm.step', '2299fb3b85d686800712b24f5411cd4896ad7de29f3aab656d6dc1006211629b', 'generic TSSOP-8 (PW)'),
    'MSOP-8_3x3mm_P0.65mm': ('Package_SO.3dshapes/MSOP-8_3x3mm_P0.65mm.step', '847c4c5023fe1603fbd36900a5dcc4bd3901ba473f71d42c9a469f0236eaadf3', 'generic MSOP-8 (DGK)'),
    'TI_RRP0016A': ('Package_DFN_QFN.3dshapes/QFN-16-1EP_4x4mm_P0.65mm_EP2.5x2.5mm.step',
                    '3c723730b2db4946dd25b21e3b82366e58658982db93224fa06e336eb69482e2', 'KiCad has no RRP0016A model; generic 4 x 4 mm 16-pin 0.65 pitch QFN with a 2.5 mm pad '
                        '(TI RRP is a 0.8 mm max WQFN with a 2.6 mm pad)'),
}

BOARD_T = 0.8
SEAT_OFFSET = 0.085


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fetch(path, want):
    dst = CACHE / path
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(URL.format(tag=TAG, path=path), headers={'User-Agent': 'tzdm-ao-package-meshes'})
        dst.write_bytes(urllib.request.urlopen(req, timeout=60).read())
    got = sha(dst.read_bytes())
    if want and got != want:
        raise SystemExit(f'{path}: sha256 {got} differs from the pinned {want}')
    return dst, got


def one_footprint_board(fp, step, out):
    text = (LIB / f'{fp}.kicad_mod').read_text()
    text, n = re.subn(r'\(model "[^"]*"', f'(model "{step}"', text, count=1)
    if n != 1:
        raise SystemExit(f'{fp}: footprint has no model reference')
    text = text.replace('(footprint "', '(footprint "tzdm-ao:', 1)
    text = re.sub(r'\(layer "F\.Cu"\)', '(layer "F.Cu")\n (at 0 0)', text, count=1)
    out.write_text(f'''(kicad_pcb (version 20260206) (generator "package_meshes") (general (thickness {BOARD_T})) (paper "A4")
 (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user))
 {text}
 (gr_rect (start -8 -8) (end 8 8) (layer "Edge.Cuts") (stroke (width 0.1) (type solid)))
)
''')


def kicad_scene(pcb, glb, *flags):
    import trimesh
    subprocess.run(['kicad-cli', 'pcb', 'export', 'glb', '-f', *flags, '-o', str(glb), str(pcb)],
                   check=True, capture_output=True)
    return trimesh.load(str(glb), force='scene')


def colour_of(geom):
    import numpy as np
    v = geom.visual
    mat = getattr(v, 'material', None)
    c = getattr(mat, 'baseColorFactor', None)
    if c is None:
        c = getattr(mat, 'main_color', None)
    c = np.array([200, 200, 200, 255] if c is None else c, dtype=float)
    if c.max() <= 1.0:
        c = c * 255
    return np.round(c).astype(np.uint8)


def convert(fp, step):
    """Tessellate one STEP on a temporary board and return a merged mesh in the footprint frame (mm)."""
    import numpy as np
    import trimesh
    with tempfile.TemporaryDirectory() as d:
        pcb = Path(d) / 'p.kicad_pcb'
        one_footprint_board(fp, step, pcb)
        top = kicad_scene(pcb, Path(d) / 'b.glb', '--board-only').bounds[1][1]
        scene = kicad_scene(pcb, Path(d) / 'm.glb', '--no-board-body')
    parts = []
    for g in scene.dump():
        m = trimesh.Trimesh(vertices=g.vertices, faces=g.faces, process=False)
        m.visual.vertex_colors = np.tile(colour_of(g), (len(m.vertices), 1))
        parts.append(m)
    mesh = trimesh.util.concatenate(parts)
    mesh.apply_translation([0, -top, 0])
    mesh.apply_scale(1000.0)
    # kicad-cli seats a model SEAT_OFFSET above the bare board body (outer copper and mask); the STEP seating plane
    # (z = 0, lead bottoms) is the lowest point of every package here, so it becomes y = 0, the mounting face.
    seat = float(mesh.bounds[0][1])
    if abs(seat - SEAT_OFFSET) > 0.002:
        raise SystemExit(f'{fp}: lowest point {seat:.4f} mm above the board body, expected the seating plane at {SEAT_OFFSET}')
    mesh.apply_translation([0, -SEAT_OFFSET, 0])
    mesh.vertices = np.round(mesh.vertices, 4)
    return mesh, round(float(top) * 1000, 4)


def receipt(fp, entry):
    path, _, note = PACKAGES[fp]
    return {
        'receipt_version': 1,
        'identity': dict(asset_id=f'mesh-{fp.lower()}', record_id=None, manufacturer=None, mpn=None, package=fp,
                         variant_notes=f'KiCad library package model for display ({note}); not the exact part'),
        'acquisition': dict(provider=f'KiCad official 3D library {TAG}', library_release_tag=TAG,
                            source_url=URL.format(tag=TAG, path=path), acquired_on='2026-12-21',
                            original_filenames=[Path(path).name], sha256={f'KiCad {TAG} packages3D {path}': entry['step_sha256']}),
        'representation': dict(files=[f'hardware/shared/models/kicad-packages/{fp}.glb'],
                               formats=['glb (vertex-coloured triangle mesh)', 'step (external, not committed)'],
                               units='mm (footprint frame: x = KiCad x, z = KiCad y, y = height above the mounting face)',
                               original_paths=[path]),
        'fidelity': {'class': 'family',
                     'reason': 'Generic KiCad library package model. It shows the package shape on the 3D pages; '
                               'it is not proven for the fitted part, and every fit check uses the courtyard envelope.',
                     'evidence': [note, f'STEP bounds after conversion {entry["bounds_mm"]}']},
        'derivation': dict(derived=True, input_sha256={path: entry['step_sha256']},
                           tool='hardware/shared/gen/package_meshes.py (kicad-cli pcb export glb on a one-footprint board)',
                           tool_version='kicad-cli 10.0.9', parameters=dict(board_top_mm=entry['board_top_mm']),
                           output_sha256={f'{fp}.glb': entry['glb_sha256']}),
        'cad_use': dict(symbol=None, footprint=f'tzdm-ao:{fp}', model_path=None,
                        transform=dict(offset=['0', '0', '0'], rotation=['0', '0', '0'], scale=['1', '1', '1']),
                        seating_plane='y = 0 at the mounting face; placement as model_geometry.kicad_xform'),
        'checks': dict(performed=['STEP sha256 pinned to the KiCad tag', 'no geometry below the mounting face'],
                       remaining_physical_checks=['none claimed; display only']),
        'publication': dict(preview_selected=False, download_published=False,
                            permitted_scope='shown inside the variant assembly GLBs on the 3D viewer pages, labelled '
                                            'as KiCad library package models'),
        'licence': 'KiCad libraries licence (CC-BY-SA 4.0 with the KiCad exception for generated design files): '
                   'https://www.kicad.org/libraries/license/',
    }


def dump(obj):
    return json.dumps(obj, indent=1, sort_keys=True) + '\n'


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = dict(source=f'KiCad official 3D library {TAG}', licence='https://www.kicad.org/libraries/license/',
                    packages={})
    for fp, (path, want, note) in sorted(PACKAGES.items()):
        step, got = fetch(path, want)
        mesh, top = convert(fp, step)
        data = mesh.export(file_type='glb')
        (OUT / f'{fp}.glb').write_bytes(data)
        entry = dict(step=path, step_sha256=got, glb_sha256=sha(data), board_top_mm=top, note=note,
                     bounds_mm=[[round(float(v), 3) + 0.0 for v in row] for row in mesh.bounds])
        manifest['packages'][fp] = entry
        (RECEIPTS / f'mesh-{fp.lower()}.receipt.json').write_text(json.dumps(receipt(fp, entry), indent=2) + '\n')
        print(f'{fp}: {len(data)} bytes, bounds {entry["bounds_mm"]}')
    MANIFEST.write_text(dump(manifest))


def check():
    problems = []
    m = json.loads(MANIFEST.read_text())
    if sorted(m['packages']) != sorted(PACKAGES):
        problems.append('manifest packages differ from PACKAGES')
    for fp, e in m['packages'].items():
        path, want, _ = PACKAGES.get(fp, (None, None, None))
        if e['step'] != path or (want and e['step_sha256'] != want):
            problems.append(f'{fp}: STEP path or pin differs from PACKAGES')
        f = OUT / f'{fp}.glb'
        if not f.exists() or sha(f.read_bytes()) != e['glb_sha256']:
            problems.append(f'{fp}.glb missing or differs from the manifest')
        r = RECEIPTS / f'mesh-{fp.lower()}.receipt.json'
        if not r.exists() or r.read_text() != json.dumps(receipt(fp, e), indent=2) + '\n':
            problems.append(f'{r.name} is stale')
    extra = sorted(p.name for p in OUT.glob('*.glb') if p.stem not in PACKAGES)
    problems += [f'unexpected mesh {n}' for n in extra]
    print(json.dumps(dict(pass_=not problems, problems=problems)))
    return 1 if problems else 0


def load(fp):
    """Committed mesh for a footprint, or None."""
    import trimesh
    f = OUT / f'{fp}.glb'
    if fp not in PACKAGES or not f.exists():
        return None
    return trimesh.load(str(f), force='mesh', process=False)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    sys.exit(check() if a.check else build())
