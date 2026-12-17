#!/usr/bin/env python3
"""Manufacturing outputs for the tzdm-ao-3u card and panel into cad/fab/ (deterministic).

    python3 -I hardware/tzdm-ao-3u/cad/gen/fab.py [--out DIR]

Gerbers and drills for card and panel, JLCPCB-format BOM and CPL (top + bottom) for
the card, assembly drawings (SVG + PDF), PNG renders, and STEP/GLB exports with a
SHA-256 manifest. KiCad stamps dates into Gerber/drill/SVG/STEP headers; those lines
are removed so a rebuild is byte-identical. The LCSC column is copied from the
schematic LCSC field only: a blank means the schematic has no LCSC code (consigned or
to be sourced), never a guess.
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
CAD = HERE.parent
VAR = CAD.parent
BOARD = CAD / 'tzdm-ao-3u.kicad_pcb'
PANEL = CAD / 'tzdm-ao-3u-panel.kicad_pcb'
SCH = CAD / 'tzdm-ao-3u.kicad_sch'
CARD_LAYERS = 'F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts'
PANEL_LAYERS = 'F.Cu,B.Cu,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts'
# Parts that are not populated by the assembler: bare test pads and board-only holes.
NOT_PARTS = re.compile(r'^(TP|MH)\d+$')


def run(*args):
    subprocess.run([str(a) for a in args], check=True, capture_output=True)


def strip_dates(path):
    t = path.read_text(errors='replace')
    t = re.sub(r'^%TF\.CreationDate,.*\n', '', t, flags=re.M)
    t = re.sub(r'^G04 #@! TF\.CreationDate,.*\n', '', t, flags=re.M)
    t = re.sub(r'^(; DRILL file .*?) date \S+$', r'\1', t, flags=re.M)
    t = re.sub(r'^(\s*)"CreationDate": "[^"]*"', r'\1"CreationDate": ""', t, flags=re.M)
    t = re.sub(r'^G04 Created by KiCad.*\n', '', t, flags=re.M)
    t = re.sub(r'^; ?#@! TF\.CreationDate,.*\n', '', t, flags=re.M)
    t = re.sub(r'^;DRILL file .*\n', '', t, flags=re.M)
    t = re.sub(r'^; FORMAT=.*\n', lambda m: m.group(0), t, flags=re.M)
    t = re.sub(r'(<title>SVG Image created as [^ ]+) date [^<]*', r'\1', t)
    t = re.sub(r"FILE_NAME\s*\(.*?\);", "FILE_NAME('tzdm-ao-3u','',(''),(''),'','','');", t, flags=re.S)
    path.write_text(t)


def strip_pdf_dates(path):
    """Zero the PDF date digits in place (same length, so the xref offsets stay valid)."""
    b = path.read_bytes()
    b = re.sub(rb'\(D:[0-9:+\-\']+\)', lambda m: re.sub(rb'[0-9]', b'0', m.group(0)), b)
    path.write_bytes(b)


def netlist(tmp):
    p = Path(tmp) / 'net.xml'
    run('kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadxml', '-o', p, SCH)
    comps = {}
    for c in ET.parse(p).getroot().find('components'):
        f = {x.get('name'): (x.text or '').strip() for x in c.find('fields')}
        comps[c.get('ref')] = {'value': c.findtext('value'), 'footprint': c.findtext('footprint'), **f}
    return comps


def gerbers(board, layers, out):
    out.mkdir(parents=True, exist_ok=True)
    run('kicad-cli', 'pcb', 'export', 'gerbers', '--no-x2', '--no-netlist', '-l', layers, '-o', str(out) + '/', board)
    run('kicad-cli', 'pcb', 'export', 'drill', '--format', 'excellon', '--excellon-separate-th',
        '--generate-map', '--map-format', 'gerberx2', '-o', str(out) + '/', board)
    for f in sorted(out.iterdir()):
        strip_dates(f)


def ref_key(r):
    m = re.match(r'([A-Z]+)(\d+)', r)
    return (m.group(1), int(m.group(2))) if m else (r, 0)


def bom_cpl(comps, tmp, out):
    pos = Path(tmp) / 'pos.csv'
    run('kicad-cli', 'pcb', 'export', 'pos', '--format', 'csv', '--units', 'mm', '--side', 'both',
        '--use-drill-file-origin', '-o', pos, BOARD)
    rows = list(csv.DictReader(pos.open()))
    placed = {r['Ref']: r for r in rows}
    groups = {}
    for ref in sorted(comps, key=ref_key):
        if NOT_PARTS.match(ref):
            continue
        c = comps[ref]
        key = (c['value'], c['footprint'].split(':')[1], c.get('LCSC', ''), c.get('MPN', ''), c.get('Manufacturer', ''))
        groups.setdefault(key, []).append(ref)
    with (out / 'tzdm-ao-3u-bom-jlcpcb.csv').open('w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['Comment', 'Designator', 'Footprint', 'LCSC Part #', 'MPN', 'Manufacturer', 'Qty', 'Side', 'Mount'])
        for key in sorted(groups, key=lambda k: ref_key(groups[k][0])):
            refs = groups[key]
            sides = sorted({placed[r]['Side'] for r in refs if r in placed})
            tht = any(comps[r]['footprint'].split(':')[1].startswith(('Jack', 'PTV09', 'JST')) for r in refs)
            w.writerow([key[0], ','.join(refs), key[1], key[2], key[3], key[4], len(refs), '+'.join(sides),
                        'THT' if tht else 'SMD'])
    with (out / 'tzdm-ao-3u-cpl-jlcpcb.csv').open('w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['Designator', 'Mid X', 'Mid Y', 'Layer', 'Rotation'])
        for ref in sorted(placed, key=ref_key):
            if NOT_PARTS.match(ref):
                continue
            r = placed[ref]
            w.writerow([ref, f"{float(r['PosX']):.4f}mm", f"{float(r['PosY']):.4f}mm",
                        'Top' if r['Side'] == 'top' else 'Bottom', f"{float(r['Rot']) % 360:.1f}"])


def drawings(out):
    d = out / 'assembly'
    d.mkdir(parents=True, exist_ok=True)
    common = ['--mode-single', '--fit-page-to-board', '--exclude-drawing-sheet']
    jobs = [
        ('card-assembly-front', BOARD, 'Edge.Cuts,F.Fab,F.SilkS', []),
        ('card-assembly-rear', BOARD, 'Edge.Cuts,B.Fab,B.SilkS', ['--mirror']),
        ('card-copper-front', BOARD, 'Edge.Cuts,F.Cu', []),
        ('card-copper-in1', BOARD, 'Edge.Cuts,In1.Cu', []),
        ('card-copper-in2', BOARD, 'Edge.Cuts,In2.Cu', []),
        ('card-copper-rear', BOARD, 'Edge.Cuts,B.Cu', ['--mirror']),
        ('panel-front', PANEL, 'Edge.Cuts,F.SilkS,F.Mask,Dwgs.User', []),
        ('panel-rear', PANEL, 'Edge.Cuts,B.SilkS,B.Mask', ['--mirror']),
    ]
    for name, src, layers, extra in jobs:
        svg = d / f'{name}.svg'
        run('kicad-cli', 'pcb', 'export', 'svg', *common, *extra, '--layers', layers, '-o', svg, src)
        strip_dates(svg)
    run('kicad-cli', 'pcb', 'export', 'pdf', '--mode-separate', '--layers', 'F.Fab,B.Fab',
        '--common-layers', 'Edge.Cuts', '--include-border-title', '-o', str(d) + '/', BOARD)
    for f in d.glob('*.pdf'):
        strip_pdf_dates(f)


def renders(out):
    d = out / 'render'
    d.mkdir(parents=True, exist_ok=True)
    views = [('front', 'top', ''), ('rear', 'bottom', ''), ('edge', 'left', ''),
             ('iso', 'top', '-50,0,35')]
    for src, tag in ((BOARD, 'card'), (PANEL, 'panel')):
        for name, side, rot in views:
            args = ['kicad-cli', 'pcb', 'render', '--side', side, '-w', '600', '-h', '1600',
                    '--quality', 'basic', '--background', 'opaque', '-o', d / f'{tag}-{name}.png']
            if rot:
                args += ['--rotate', rot, '-w', '1200', '-h', '1200']
            run(*args, src)


def export_3d(kind, dst, src):
    """kicad-cli exits 2 when a footprint's 3D model file is absent (this machine has no
    KiCad 3D library). Accept that case only, and return the parts left without a model."""
    p = subprocess.run(['kicad-cli', 'pcb', 'export', kind, '--force', '--subst-models', '--include-tracks',
                        '--include-zones', '-o', str(dst), str(src)], capture_output=True, text=True)
    text = p.stdout + p.stderr
    missing = sorted(set(re.findall(r'Could not add 3D model for (\S+?)\.', text)))
    if p.returncode != 0 and not (p.returncode == 2 and missing and dst.exists()):
        raise SystemExit(f'{kind} export failed: {text[-400:]}')
    return missing


def three_d(out, keep):
    d = keep
    d.mkdir(parents=True, exist_ok=True)
    man = {}
    for src, tag in ((BOARD, 'card'), (PANEL, 'panel')):
        step = d / f'tzdm-ao-3u-{tag}.step'
        glb = d / f'tzdm-ao-3u-{tag}.glb'
        missing = export_3d('step', step, src)
        strip_dates(step)
        export_3d('glb', glb, src)
        man[tag] = {
            'parts_without_3d_model': missing,
            'source': src.name, 'source_sha256': hashlib.sha256(src.read_bytes()).hexdigest(),
            'step': step.name, 'step_sha256': hashlib.sha256(step.read_bytes()).hexdigest(),
            'step_bytes': step.stat().st_size,
            'glb': glb.name, 'glb_sha256': hashlib.sha256(glb.read_bytes()).hexdigest(),
            'glb_bytes': glb.stat().st_size,
        }
    return man


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(CAD / 'fab'))
    ap.add_argument('--three-d', default='/tmp/tzdm-ao-3u-3d', help='STEP/GLB output (not committed)')
    ap.add_argument('--skip-render', action='store_true')
    a = ap.parse_args(argv)
    out = Path(a.out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        comps = netlist(tmp)
        gerbers(BOARD, CARD_LAYERS, out / 'card-gerber')
        gerbers(PANEL, PANEL_LAYERS, out / 'panel-gerber')
        bom_cpl(comps, tmp, out)
    drawings(out)
    if not a.skip_render:
        renders(out)
    man = three_d(out, Path(a.three_d))
    # GLBs under 5 MB are committed beside the manifest; larger ones and all STEP files stay
    # in --three-d. KiCad's 3D exports are not byte-reproducible, so a rebuild changes their
    # hashes; source_sha256 is what ties them to the board.
    for tag, m in man.items():
        m['glb_committed'] = m['glb_bytes'] < 5_000_000
        if m['glb_committed']:
            (out / '3d').mkdir(exist_ok=True)
            shutil.copy(Path(a.three_d) / m['glb'], out / '3d' / m['glb'])
    (out / '3d-manifest.json').write_text(json.dumps(man, indent=1, sort_keys=True) + '\n')
    print(json.dumps(man, indent=1))


if __name__ == '__main__':
    main()
