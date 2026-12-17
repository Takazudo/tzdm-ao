"""Bind fitted BOM identities to the component inventory and owner records.

Non-strict mode fails on any contradiction between the exported BOM, the
netlist LCSC fields, the inventory and the owner records, and lists the
remaining qualification gaps. --strict also fails while any gap remains.
"""
import copy
import hashlib
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import verify

lib = verify.HERE.parent/'lib'
SKILLS = verify.REPO/'.claude/skills'
INVENTORY = SKILLS/'component-spec-audit/references/inventory.json'


def model_gaps():
    receipt = json.loads((lib/'library-receipts.json').read_text())
    if receipt['osc_commit'] != 'd999b9294e7f78d4cff384ba3511597bba7894d7' or receipt['kicad'] != '10.0.9':
        raise SystemExit('wrong source pins')
    models = {m['model']: m['sha256'] for m in receipt['models']}
    for name, digest in models.items():
        if hashlib.sha256((lib/'tzdm-ao.3dshapes'/name).read_bytes()).hexdigest() != digest:
            raise SystemExit(f'model drift {name}')
    stock = set()
    used = set()
    for fp in receipt['footprints']:
        text = (lib/'tzdm-ao.pretty'/(fp['footprint']+'.kicad_mod')).read_text()
        for path in fp['models']:
            if f'(model "{path}"' not in text:
                raise SystemExit(f'model reference drift {path}')
            if path.startswith('${KICAD10_3DMODEL_DIR}/'):
                stock.add(path)
            else:
                used.add(Path(path).name)
    if used != set(models):
        raise SystemExit('local model receipt mismatch')
    print(len(used), 'bundled model hashes matched')
    return [f'model geometry unqualified: {m}' for m in sorted(used)] + \
           [f'model outside a pinned model root: {m}' for m in sorted(stock)]


def lcsc_fields(path):
    return {c.get('ref'): c.findtext('fields/field[@name="LCSC"]') or ''
            for c in ET.parse(path).getroot().iter('comp')}


def load(out):
    boms = {v: verify.bom(verify.read_bom(out/(v+'-bom.csv'))) for v in verify.VARIANTS}
    lcsc = {v: lcsc_fields(out/(v+'.xml')) for v in verify.VARIANTS}
    lines = json.loads(INVENTORY.read_text())['lines']
    records = {}
    for manifest in SKILLS.glob('component-*/manifest.json'):
        for record in json.loads(manifest.read_text())['records']:
            records.setdefault(record['line_id'], []).append((manifest.parent.name, record))
    return boms, lcsc, lines, records


def audit(boms, lcsc, lines, records):
    """Return (errors, identity gaps) for one snapshot of the evidence."""
    errors, gaps = [], []
    keyed = {}
    for line in lines:
        keyed.setdefault((line['manufacturer'], line['mpn']), []).append(line)
        rec = [r for skill, r in records.get(line['line_id'], ())
               if skill == line['owner_skill'] and r['kind'] in ('standalone', 'parent')]
        if len(rec) != 1:
            errors.append(f"{line['line_id']}: {len(rec)} owner records in {line['owner_skill']}")
        elif any(rec[0][k] != line[k] for k in ('mpn', 'manufacturer', 'lcsc')):
            errors.append(f"{line['line_id']}: owner record identity differs from inventory")
        if line['identity_state'] != 'VERIFIED' or line['source_state'] != 'AVAILABLE':
            gaps.append(f"{line['line_id']}: identity {line['identity_state']}, source {line['source_state']}")
        for _, r in records.get(line['line_id'], ()):
            if 'identity' in r['open_domains']:
                gaps.append(f"{r['record_id']}: identity coverage OPEN")
    for key, hits in keyed.items():
        if len(hits) > 1:
            errors.append(f'{key}: {len(hits)} inventory lines')
    for v, parts in boms.items():
        claimed = {}
        for line in lines:
            refs = [p['refdes'] for p in line['placements'] if p['board'] == v and not p.get('dnp', False)]
            for ref in refs:
                if ref in claimed:
                    errors.append(f'{v} {ref}: placed by {claimed[ref]} and {line["line_id"]}')
                claimed[ref] = line['line_id']
            bom_refs = {k for k, (_, _, mpn, maker) in parts.items() if (maker, mpn) == (line['manufacturer'], line['mpn'])}
            if sorted(refs) != sorted(bom_refs):
                errors.append(f"{v} {line['line_id']}: placements {sorted(set(refs) ^ bom_refs)} disagree with BOM")
            for ref in bom_refs:
                if lcsc[v].get(ref, '') != line['lcsc']:
                    errors.append(f"{v} {ref}: LCSC field {lcsc[v].get(ref, '')!r} != inventory {line['lcsc']!r}")
        stray = set(claimed) - set(parts)
        if stray:
            errors.append(f'{v}: inventory placements not fitted in BOM {sorted(stray)}')
        for ref, (_, _, mpn, maker) in sorted(parts.items()):
            if not mpn or not maker:
                gaps.append(f'{v} {ref}: missing manufacturer or MPN')
            elif (maker, mpn) not in keyed:
                gaps.append(f'{v} {ref}: {maker} {mpn} has no inventory line')
    return errors, gaps


def self_test(snapshot):
    boms, lcsc, lines, records = snapshot
    ref, line = next((p['refdes'], l) for l in lines for p in l['placements'] if p['board'] == verify.VARIANTS[0])
    v = verify.VARIANTS[0]

    def mutated(fn):
        s = copy.deepcopy(snapshot)
        fn(*s)
        return s

    def set_part(index, value):
        def fn(b, *_):
            row = list(b[v][ref])
            row[index] = value
            b[v][ref] = tuple(row)
        return fn

    def lcsc_off(b, l, *_):
        l[v][ref] = 'C999999999'

    def duplicate(b, l, ls, r):
        other = next(x for x in ls if x['line_id'] != line['line_id'])
        other['placements'].append({'board': v, 'refdes': ref, 'dnp': False})

    def drop(b, l, ls, r):
        hit = next(x for x in ls if x['line_id'] == line['line_id'])
        hit['placements'] = [p for p in hit['placements'] if (p['board'], p['refdes']) != (v, ref)]

    cases = {
        'missing MPN': set_part(2, ''),
        'wrong manufacturer': set_part(3, 'Wrong Maker'),
        'duplicate placement': duplicate,
        'placement missing from inventory': drop,
        'LCSC mismatch': lcsc_off,
    }
    for name, fn in cases.items():
        if not audit(*mutated(fn))[0]:
            raise SystemExit(f'self-test: {name} was accepted')
    print(len(cases), 'identity mutations rejected')


def main():
    out = Path(sys.argv[1])
    gaps = model_gaps()
    snapshot = load(out)
    errors, identity = audit(*snapshot)
    if errors:
        raise SystemExit('identity contradiction:\n' + '\n'.join(errors))
    self_test(snapshot)
    for v, parts in snapshot[0].items():
        bound = sum(1 for g in identity if g.startswith(v+' '))
        print(v, len(parts), 'fitted', len(parts) - bound, 'bound to inventory', bound, 'unbound')
    gaps = identity + gaps
    print('GAP', *gaps, sep='\n') if gaps else print('no identity or model gaps')
    if '--strict' in sys.argv and gaps:
        raise SystemExit(f'HOLD: {len(identity)} identity gaps, {len(gaps) - len(identity)} model gaps')


main()
