"""Report identity coverage independently from structural CAD parity."""
import hashlib
import json
from pathlib import Path
import sys

import verify

lib = verify.HERE.parent/'lib'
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
print(len(used), 'bundled model hashes matched, geometry unqualified')
print('HOLD external stock references', *sorted(stock), sep='\n')
inventory = verify.REPO/'.claude/skills/component-spec-audit/references/inventory.json'
lines = json.loads(inventory.read_text())['lines']
identities = {(line['manufacturer'], line['mpn']) for line in lines}
for v in verify.VARIANTS:
    parts = verify.bom(verify.read_bom(Path(sys.argv[1])/(v+'-bom.csv')))
    unknown = {k for k, (_, _, mpn, maker) in parts.items() if not maker or not mpn}
    absent = {k for k, (_, _, mpn, maker) in parts.items() if (maker, mpn) not in identities}
    print(v, len(parts), 'fitted', len(unknown), 'missing identity', len(absent), 'without inventory match')
    if unknown != {'R1','R2','C3','R7','R8',*(f'R{i}' for i in range(17,25))}:
        raise SystemExit('identity gap changed, review evidence')
if '--strict' in sys.argv:
    raise SystemExit('HOLD: unresolved exact identities and unqualified models')
