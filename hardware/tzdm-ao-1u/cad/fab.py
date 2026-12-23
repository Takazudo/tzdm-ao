"""Manufacturing and review outputs for tzdm-ao-1u into cad/fab/ (plain python3 + kicad-cli).

    python3 fab.py            # everything committed: gerbers, drill, BOM/CPL, assembly drawings, renders, GLBs
    python3 fab.py --step DIR # also STEP files (kept out of git; large)

Outputs are normalised (creation dates stripped or zeroed) so repeated runs on the same CAD give the same
bytes. Every GLB and PNG hash is recorded in fab/manifest.json with the hashes of the CAD it came from.
JLCPCB formats: BOM columns Comment, Designator, Footprint, LCSC Part #; CPL columns Designator, Mid X, Mid Y,
Layer, Rotation (KiCad footprint rotation; check against the JLC placement preview before ordering).
"""
from pathlib import Path
import argparse
import csv
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

CAD = Path(__file__).resolve().parent
FAB = CAD / 'fab'
PCB = CAD / 'tzdm-ao-1u.kicad_pcb'
PANEL = CAD / 'tzdm-ao-1u-panel.kicad_pcb'
SCH = CAD / 'tzdm-ao-1u.kicad_sch'
GERBER_LAYERS = 'F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts'
PANEL_LAYERS = 'F.Cu,B.Cu,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts'
ASSEMBLY = CAD.parents[1] / 'shared' / 'gen' / 'assembly_drawing.py'
KICAD_PYTHON = os.environ.get('KICAD_PYTHON', '/usr/bin/python3')


def run(*cmd):
    subprocess.run([str(c) for c in cmd], check=True, capture_output=True)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def strip_dates(path):
    text = path.read_text()
    text = re.sub(r'^.*TF\.CreationDate.*\n', '', text, flags=re.M)
    text = re.sub(r'^(; DRILL file .*?) date \S+', r'\1', text, flags=re.M)
    text = re.sub(r'^(G04 Created by KiCad.*?) date [^*]*', r'\1', text, flags=re.M)
    text = re.sub(r'"CreationDate": "[^"]*"', '"CreationDate": ""', text)
    text = re.sub(r'(<title>|<desc>)[^<]*date[^<]*(</title>|</desc>)', r'\1\2', text)
    text = re.sub(r' date [0-9T:\-+]+ ', ' ', text)
    path.write_text(text)


def strip_pdf_dates(path):
    """Zero the PDF info dates in place (same length, so the xref offsets stay valid)."""
    data = path.read_bytes()
    data = re.sub(rb'/(?:CreationDate|ModDate)\s*\(D:[^)]*\)', lambda m: re.sub(rb'\d', b'0', m.group(0)), data)
    path.write_bytes(data)


def strip_glb_dates(path):
    """KiCad writes a generated_at stamp into the GLB JSON chunk; zero it in place (same length)."""
    data = path.read_bytes()
    path.write_bytes(re.sub(rb'"generated_at":"[^"]*"', lambda m: re.sub(rb'\d', b'0', m.group(0)), data))


def netlist():
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / 'net.xml'
        run('kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadxml', '-o', out, SCH)
        root = ET.parse(out).getroot()
    comps = {}
    for c in root.find('components'):
        props = {p.get('name'): p.get('value') for p in c.iter('property')}
        if 'dnp' in props or 'exclude_from_board' in props or 'exclude_from_bom' in props:
            continue
        fields = {f.get('name'): (f.text or '') for f in c.iter('field')}
        comps[c.get('ref')] = dict(value=c.findtext('value'), footprint=c.findtext('footprint').split(':', 1)[1],
                                   lcsc=fields.get('LCSC', ''), mpn=fields.get('MPN', ''))
    return comps


def refkey(r):
    m = re.match(r'([A-Z]+)(\d+)', r)
    return (m.group(1), int(m.group(2)))


def bom(comps):
    groups = {}
    for ref, c in comps.items():
        groups.setdefault((c['value'], c['footprint'], c['lcsc']), []).append(ref)
    rows = sorted(((v, ','.join(sorted(r, key=refkey)), fp, lc) for (v, fp, lc), r in groups.items()),
                  key=lambda row: refkey(row[1].split(',')[0]))
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator='\n')
    w.writerow(['Comment', 'Designator', 'Footprint', 'LCSC Part #'])
    w.writerows(rows)
    (FAB / 'tzdm-ao-1u-bom.csv').write_text(buf.getvalue())
    return len(rows), sum(len(r[1].split(',')) for r in rows)


def cpl(comps):
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / 'pos.csv'
        run('kicad-cli', 'pcb', 'export', 'pos', '--side', 'both', '--format', 'csv', '--units', 'mm', '-o', out, PCB)
        rows = list(csv.DictReader(out.read_text().splitlines()))
    lines = []
    for r in rows:
        ref = r['Ref']
        if ref not in comps:
            continue
        side = 'Top' if r['Side'].lower() == 'top' else 'Bottom'
        lines.append((ref, f"{float(r['PosX']):.4f}mm", f"{float(r['PosY']):.4f}mm", side, f"{float(r['Rot']) % 360:g}"))
    lines.sort(key=lambda row: refkey(row[0]))
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator='\n')
    w.writerow(['Designator', 'Mid X', 'Mid Y', 'Layer', 'Rotation'])
    w.writerows(lines)
    (FAB / 'tzdm-ao-1u-cpl.csv').write_text(buf.getvalue())
    return len(lines)


def gerbers(pcb, out, layers):
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    run('kicad-cli', 'pcb', 'export', 'gerbers', '--no-x2', '--subtract-soldermask', '-l', layers, '-o', out, pcb)
    run('kicad-cli', 'pcb', 'export', 'drill', '--excellon-separate-th', '--excellon-units', 'mm',
        '--generate-map', '--map-format', 'gerberx2', '-o', str(out) + '/', pcb)
    for f in sorted(out.iterdir()):
        strip_dates(f)
    return sorted(f.name for f in out.iterdir())


def drawings():
    d = FAB / 'assembly'
    d.mkdir(exist_ok=True)
    # tzdm-ao-1u-assembly-{top,bottom}.{svg,pdf}: drawing-only boards from the shared generator (KiCad python).
    run(KICAD_PYTHON, ASSEMBLY, 'tzdm-ao-1u', '--out', d)
    copper = d / 'tzdm-ao-1u-copper-layers.pdf'
    run('kicad-cli', 'pcb', 'export', 'pdf', '--mode-separate', '-l', 'F.Cu,In1.Cu,In2.Cu,B.Cu', '--cl', 'Edge.Cuts', '-o', d / 'copper', PCB)
    if copper.exists():
        copper.unlink()
    for pdf in (d / 'copper').glob('*.pdf'):
        strip_pdf_dates(pdf)
    return sorted(p.name for p in d.rglob('*') if p.is_file())


def same_image(a, b, max_pixels=200):
    """The 3D renderer is not bit-stable (a few pixels differ by 1 between runs)."""
    import numpy as np
    from PIL import Image
    x = np.asarray(Image.open(a).convert('RGB'), dtype=int)
    y = np.asarray(Image.open(b).convert('RGB'), dtype=int)
    if x.shape != y.shape:
        return False
    d = np.abs(x - y)
    return d.max() <= 2 and (d > 0).sum() <= max_pixels


def renders():
    d = FAB / 'renders'
    d.mkdir(exist_ok=True)
    views = {'board-front': ('top', PCB), 'board-rear': ('bottom', PCB),
             'panel-front': ('top', PANEL), 'panel-rear': ('bottom', PANEL)}
    with tempfile.TemporaryDirectory() as tmp:
        for name, (side, pcb) in views.items():
            new = Path(tmp) / f'{name}.png'
            run('kicad-cli', 'pcb', 'render', '--side', side, '--quality', 'basic', '--background', 'opaque',
                '--zoom', '2', '-w', '1600', '-h', '560', '-o', new, pcb)
            old = d / f'{name}.png'
            if not (old.exists() and same_image(old, new)):   # keep the committed bytes when only noise differs
                shutil.copy(new, old)
    return {n: sha(d / f'{n}.png') for n in views}


def glbs(step_dir=None):
    d = FAB / '3d'
    d.mkdir(exist_ok=True)
    out = {}
    for name, pcb in (('tzdm-ao-1u-board', PCB), ('tzdm-ao-1u-panel', PANEL)):
        glb = d / f'{name}.glb'
        # --no-components: the shared WRL envelopes are not readable by the GLB/STEP exporter (exit 2); the
        # component envelopes are in 3d/tzdm-ao-1u-assembly.glb. Tracks/zones are left out to stay under ~5 MB.
        if pcb == PANEL:            # metal and print as they will look, not KiCad's circuit board
            run(KICAD_PYTHON, CAD / 'panel_files.py')
        else:
            run('kicad-cli', 'pcb', 'export', 'glb', '-f', '--no-components', '--include-pads',
            '--include-silkscreen', '--include-soldermask', '-o', glb, pcb)
            strip_glb_dates(glb)
        out[glb.name] = dict(sha256=sha(glb), bytes=glb.stat().st_size, source=pcb.name, source_sha256=sha(pcb))
        if step_dir:
            step = Path(step_dir) / f'{name}.step'
            run('kicad-cli', 'pcb', 'export', 'step', '-f', '--no-components', '-o', step, pcb)
            out[step.name] = dict(sha256=sha(step), bytes=step.stat().st_size, source=pcb.name,
                                  source_sha256=sha(pcb), committed=False)
    asm = d / 'tzdm-ao-1u-assembly.glb'
    if asm.exists():
        geom = CAD.parents[1] / 'shared' / 'gen' / 'model_geometry.py'   # written the same way by assembly3d.py
        out[asm.name] = dict(sha256=sha(asm), bytes=asm.stat().st_size, source='assembly3d.py',
                             source_sha256=sha(CAD / 'assembly3d.py'), geometry='model_geometry.py',
                             geometry_sha256=sha(geom), board_sha256=sha(PCB), panel_sha256=sha(PANEL))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--step', help='also export STEP files into this directory (not committed)')
    a = ap.parse_args()
    FAB.mkdir(exist_ok=True)
    comps = netlist()
    lines, parts = bom(comps)
    placed = cpl(comps)
    man = dict(board=PCB.name, board_sha256=sha(PCB), panel=PANEL.name, panel_sha256=sha(PANEL),
               bom_lines=lines, bom_parts=parts, cpl_rows=placed,
               gerbers=gerbers(PCB, FAB / 'gerber', GERBER_LAYERS),
               panel_gerbers=gerbers(PANEL, FAB / 'panel-gerber', PANEL_LAYERS),
               assembly=drawings(), renders=renders(), models=glbs(a.step))
    (FAB / 'manifest.json').write_text(json.dumps(man, indent=1, sort_keys=True) + '\n')
    print(f'fab: BOM {lines} lines / {parts} parts, CPL {placed} rows, {len(man["gerbers"])} board files')


if __name__ == '__main__':
    main()
