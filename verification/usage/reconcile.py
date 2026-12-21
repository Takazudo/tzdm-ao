#!/usr/bin/python3
"""Independent reconciliation of the AO usage BOM projections (second code path).

Written separately from usage.py and sharing no code with it. For each snapshot (pinned commit) and
variant it rebuilds the reference sets from five native views of that commit and compares them with
the committed bom.json / usage-v1.json:

  native BOM CSV, native CPL CSV, KiCad XML netlist exported from the variant schematic with
  kicad-cli, footprints of the variant board read through pcbnew, inventory.json placements.

Needs KiCad 10 (kicad-cli and the pcbnew module, i.e. /usr/bin/python3).
  /usr/bin/python3 verification/usage/reconcile.py          # write reconciliation.json files
  /usr/bin/python3 verification/usage/reconcile.py --check  # recompute and compare

A snapshot whose commit is absent from the object store (shallow clone) is reported NOT ATTESTED and
the run exits 4 (not run), never 0: a skip is not attestation.
"""
import csv
import hashlib
import json
import subprocess
import sys
import tarfile
import tempfile
import xml.etree.ElementTree as ET
from io import BytesIO
from pathlib import Path

import pcbnew

REPO = Path(__file__).resolve().parents[2]
FILES = {
    'tzdm-ao-1u': ('tzdm-ao-1u-bom.csv', 'tzdm-ao-1u-cpl.csv', 'tzdm-ao-1u.kicad_sch', 'tzdm-ao-1u.kicad_pcb'),
    'tzdm-ao-3u': ('tzdm-ao-3u-bom-jlcpcb.csv', 'tzdm-ao-3u-cpl-jlcpcb.csv', 'tzdm-ao-3u.kicad_sch',
                   'tzdm-ao-3u.kicad_pcb'),
}
# pinned commit -> usage directory per variant
SNAPSHOTS = {
    '87fd1db394203742eb94a089134e1973b212f10a': {'tzdm-ao-1u': 'hardware/tzdm-ao-1u/usage/main/a4/default',
                                                 'tzdm-ao-3u': 'hardware/tzdm-ao-3u/usage/card/a5-r1/default'},
    '8f7ac59d96e021e764a4136b7a5143e1267ed2dd': {'tzdm-ao-1u': 'hardware/tzdm-ao-1u/usage/main/a10/default',
                                                 'tzdm-ao-3u': 'hardware/tzdm-ao-3u/usage/card/a5-r2/default'},
    '7c3a1df1e626075ba38f662a31588cefcc2e9bf5': {'tzdm-ao-1u': 'hardware/tzdm-ao-1u/usage/main/a18/default',
                                                 'tzdm-ao-3u': 'hardware/tzdm-ao-3u/usage/card/a18/default'},
    '01bdb45ed586695bf8d2ffc18ae2e8621368980f': {'tzdm-ao-1u': 'hardware/tzdm-ao-1u/usage/main/a22/default',
                                                 'tzdm-ao-3u': 'hardware/tzdm-ao-3u/usage/card/a22/default'},
}


def digest(b):
    return hashlib.sha256(b).hexdigest()


def present(pin):
    return subprocess.run(['git', '-C', str(REPO), 'cat-file', '-e', pin + '^{commit}'], capture_output=True).returncode == 0


def unpack(dest, pin):
    tar = subprocess.run(['git', '-C', str(REPO), 'archive', '--format=tar', pin, 'hardware',
                          '.claude/skills/component-spec-audit/references/inventory.json'],
                         check=True, capture_output=True).stdout
    with tarfile.open(fileobj=BytesIO(tar)) as t:
        t.extractall(dest, filter='data')


def ordered(refs):
    def key(r):
        head = r.rstrip('0123456789')
        return (head, int(r[len(head):]) if r[len(head):] else -1)
    return sorted(refs, key=key)


def reconcile(tree, variant, pin, usage_dir):
    bom_name, cpl_name, sch_name, pcb_name = FILES[variant]
    cad = tree / 'hardware' / variant / 'cad'
    findings = []

    def expect(cond, text):
        if not cond:
            findings.append(text)

    # 1. native BOM CSV: designators per grouped line
    bom_csv = (cad / 'fab' / bom_name).read_bytes()
    bom_refs = {}
    for line in csv.reader(bom_csv.decode('utf-8').splitlines()[1:]):
        for ref in line[1].split(','):
            expect(ref not in bom_refs, f'native BOM lists {ref} twice')
            bom_refs[ref] = line[2]
    # 2. native CPL CSV
    cpl_csv = (cad / 'fab' / cpl_name).read_bytes()
    cpl = {row['Designator']: row['Layer'] for row in csv.DictReader(cpl_csv.decode('utf-8').splitlines())}
    # 3. KiCad XML netlist of the schematic
    xml_path = tree / f'{variant}.xml'
    subprocess.run(['kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadxml', '-o', str(xml_path),
                    str(cad / sch_name)], check=True, capture_output=True)
    xml = {}
    for comp in ET.parse(xml_path).getroot().iter('comp'):
        props = {p.get('name'): p.get('value') for p in comp.findall('property')}
        fields = {f.get('name'): (f.text or '') for f in comp.iter('field')}
        xml[comp.get('ref')] = dict(mpn=fields.get('MPN', ''), mfr=fields.get('Manufacturer', ''),
                                    fp=comp.findtext('footprint').split(':')[-1],
                                    in_bom='exclude_from_bom' not in props, dnp='dnp' in props)
    # 4. board footprints through pcbnew
    board = pcbnew.LoadBoard(str(cad / pcb_name))
    pcb = {}
    for fp in board.GetFootprints():
        pcb[fp.GetReference()] = dict(fp=fp.GetFPID().GetLibItemName().wx_str(),
                                      side='top' if fp.GetLayer() == pcbnew.F_Cu else 'bottom',
                                      in_bom=not (fp.IsExcludedFromBOM() or fp.IsBoardOnly()), dnp=fp.IsDNP(),
                                      mpn=fp.GetFieldText('MPN') if fp.HasField('MPN') else '')
    # 5. inventory placements
    inv = json.loads((tree / '.claude/skills/component-spec-audit/references/inventory.json').read_text())
    placed = {}
    for ln in inv['lines']:
        for p in ln['placements']:
            if p['board'] == variant:
                expect(p['refdes'] not in placed, f'inventory places {p["refdes"]} twice')
                placed[p['refdes']] = dict(mpn=ln['mpn'], mfr=ln['manufacturer'], package=ln['package'],
                                           resolved=ln['identity_state'] == 'VERIFIED', dnp=p['dnp'] or ln['dnp'])
    # committed outputs under test
    out = REPO / usage_dir
    rows = json.loads((out / 'bom.json').read_bytes())
    export = json.loads((out / 'usage-v1.json').read_bytes())
    proj = {r['refdes']: r for r in rows}
    expect(len(proj) == len(rows), 'projection repeats a reference')
    expect(export['bom']['sha256'] == digest((out / 'bom.json').read_bytes()), 'export BOM hash differs from bom.json')
    expect(export['commit'] == pin, f'export commit {export["commit"][:7]} is not the pinned {pin[:7]}')
    expect(export['bom']['url'].endswith('/' + str((cad / 'fab' / bom_name).relative_to(tree))), 'export BOM URL path')
    for name, data in ((bom_name, bom_csv), (cpl_name, cpl_csv)):
        expect((out / 'native' / name).read_bytes() == data, f'retained native/{name} differs from {pin[:7]}')

    fitted = {
        'native_bom': set(bom_refs),
        'native_cpl': set(cpl),
        'schematic_xml': {r for r, c in xml.items() if c['in_bom'] and not c['dnp']},
        'board_pcbnew': {r for r, c in pcb.items() if c['in_bom'] and not c['dnp']},
        'inventory': {r for r, c in placed.items() if not c['dnp']},
        'projection': {r for r, c in proj.items() if not c['dnp']},
    }
    dnp = {
        'schematic_xml': {r for r, c in xml.items() if c['in_bom'] and c['dnp']},
        'board_pcbnew': {r for r, c in pcb.items() if c['in_bom'] and c['dnp']},
        'inventory': {r for r, c in placed.items() if c['dnp']},
        'projection': {r for r, c in proj.items() if c['dnp']},
    }
    excluded = {
        'schematic_xml': {r for r, c in xml.items() if not c['in_bom']},
        'board_pcbnew': {r for r, c in pcb.items() if not c['in_bom']},
    }
    base = fitted['projection']
    for view, refs in fitted.items():
        expect(refs == base, f'{view} fitted set differs: missing {ordered(base - refs)} extra {ordered(refs - base)}')
    for view, refs in dnp.items():
        expect(refs == dnp['projection'], f'{view} DNP set differs from projection')

    unresolved = 0
    for ref in ordered(proj):
        r, x, p, i = proj[ref], xml.get(ref), pcb.get(ref), placed.get(ref)
        if not (x and p and i):
            continue
        expect(x['fp'] == p['fp'] == bom_refs.get(ref), f'{ref} footprint XML {x["fp"]} board {p["fp"]} BOM {bom_refs.get(ref)}')
        expect(p['side'] == cpl.get(ref, '').lower(), f'{ref} side board {p["side"]} CPL {cpl.get(ref)}')
        expect(x['mpn'] == i['mpn'] and x['mfr'] == i['mfr'], f'{ref} schematic identity differs from inventory')
        if i['resolved']:
            expect((r['manufacturer'], r['mpn'], r['package']) == (i['mfr'], i['mpn'], i['package']),
                   f'{ref} projection identity differs from inventory/schematic')
        else:
            unresolved += 1
            expect(r['manufacturer'] is None and r['mpn'] is None and r['package'] is None,
                   f'{ref} unresolved identity not null in projection')
    pl = {p['refdes']: p for p in export['placements']}
    for ref in ordered(pl):
        expect(pcb.get(ref, {}).get('side') == pl[ref]['side'], f'{ref} export side differs from board')
        expect(pl[ref]['dnp'] == proj.get(ref, {}).get('dnp'), f'{ref} export DNP differs from projection')

    return dict(
        variant=variant, commit=pin, tool='kicad-cli ' + subprocess.run(['kicad-cli', 'version'], capture_output=True,
                                                                         text=True).stdout.strip(),
        projection_sha256=export['bom']['sha256'],
        native=dict(bom_sha256=digest(bom_csv), cpl_sha256=digest(cpl_csv)),
        fitted_counts={k: len(v) for k, v in fitted.items()},
        dnp_counts={k: len(v) for k, v in dnp.items()},
        excluded_from_bom={k: ordered(v) for k, v in excluded.items()},
        unresolved_identity_sites=unresolved,
        side_counts={s: sum(1 for r in base if pcb[r]['side'] == s) for s in ('top', 'bottom')} if not findings else {},
        findings=findings, verdict='MATCH' if not findings else 'MISMATCH')


def main():
    check = '--check' in sys.argv[1:]
    failed, absent = False, []
    for pin, cases in SNAPSHOTS.items():
        if not present(pin):
            absent.append(pin)
            for variant, usage_dir in cases.items():
                print(f'{variant} {usage_dir}: NOT ATTESTED, commit {pin[:7]} absent (shallow clone?)')
            continue
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            unpack(tree, pin)
            for variant, usage_dir in cases.items():
                rep = reconcile(tree, variant, pin, usage_dir)
                data = (json.dumps(rep, indent=2) + '\n').encode()
                target = REPO / usage_dir / 'reconciliation.json'
                if check:
                    same = target.exists() and target.read_bytes() == data
                    failed |= not same
                    print(f'{variant} {usage_dir} @ {pin[:7]}: {rep["verdict"]}, '
                          f'committed reconciliation {"matches" if same else "DIFFERS"}')
                else:
                    target.write_bytes(data)
                    print(f'{variant} {usage_dir} @ {pin[:7]}: {rep["verdict"]} {rep["fitted_counts"]} dnp {rep["dnp_counts"]}')
                failed |= rep['verdict'] != 'MATCH'
                for f in rep['findings']:
                    print('  ', f)
    sys.exit(1 if failed else 4 if absent else 0)


if __name__ == '__main__':
    main()
