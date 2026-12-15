"""Read a clean pinned OSC tree and a fresh KiCad 10 XML export. Never execute source code."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

args = argparse.ArgumentParser()
args.add_argument('osc', type=Path)
args.add_argument('xml', type=Path)
opt = args.parse_args()
root = opt.osc.resolve()
src = json.loads((Path(__file__).resolve().parent.parent / 'reference/ao/r01/upstream.json').read_text())


def git(*args):
    return subprocess.check_output(['git', '-C', root, *args]).decode().strip()


assert git('rev-parse', 'HEAD') == src['commit'] and not git('status', '--porcelain')
for f in src['files']:
    assert hashlib.sha256((root / f['path']).read_bytes()).hexdigest() == f['sha256']
    assert git('rev-parse', 'HEAD:' + f['path']) == f['gitBlob']

native = ET.parse(opt.xml)
nets = {(n.get('ref'), n.get('pin')): net.get('name')
        for net in native.findall('./nets/net') for n in net.findall('node')}
tokens = json.loads((root / 'design/reports/board-net-tokens.json').read_text())
partition = {}
for board in ('core', 'jack-right', 'control'):
    s = (root / f'schematic/boards/osc-{board}.net').read_text()
    for net in s.split('\n\t\t(net\n')[1:]:
        key = re.search(r'\(name "([^"]+)"', net)[1]
        for pin in re.findall(r'\(ref "([^"]+)"\)\s*\(pin "([^"]+)"', net):
            partition[pin] = tokens.get(key, key)
footprints, symbols = set(), set()
digest = hashlib.sha256()
for k in range(1, 7):
    name = f'A0{k}'
    path = '/' + name + '/'
    components = {c.get('ref'): c for c in native.findall('./components/comp')
                  if c.find('sheetpath').get('names') == path}
    assert len(components) == 90
    suffix = '_tssop' if k == 4 else ''
    assert f'"{name}"' in (root / 'schematic/zudo-osc-hole-field.kicad_sch').read_text()
    assert all(c.find('property[@name="Sheetfile"]').get('value').endswith('offset'+suffix+'.kicad_sch')
               for c in components.values())
    values = [c.findtext('value') for c in components.values()]
    assert values.count('TMUX7412FRRPR') == 2
    assert values.count('OPA4197IPWR') == (3 if k == 4 else 1)
    assert values.count('OPA4197IDR') == (0 if k == 4 else 2)
    for c in components.values():
        footprints.add(c.findtext('footprint').split(':')[1])
        symbols.add(c.find('libsource').get('part'))
    pins = {p: v for p, v in nets.items() if p[0] in components and not v.startswith('unconnected-')}
    mismatch = [(p, v, partition.get(p)) for p, v in pins.items() if partition.get(p) != v]
    assert not mismatch, mismatch[:5]
    for (ref, pin), net in sorted(pins.items()):
        digest.update(f'{ref}.{pin} {net}\n'.encode())
    print(name, len(components), 'references,', len(pins), 'connected pins agree')
print('Connected AO pins SHA256', digest.hexdigest())
lib = (root / 'symbols/zudo-osc-hole-field.kicad_sym').read_text()
assert all(f'(symbol "{s}"' in lib for s in symbols)
print(len(symbols), 'library symbols,', len(footprints), 'footprints')
for fp in sorted(footprints):
    body = (root / 'footprints/kicad/zudo-osc-hole-field.pretty' / (fp + '.kicad_mod')).read_text()
    models = re.findall(r'\(model "([^"]+)"', body)
    def available(base):
        return bool(models) and all(Path(m.replace('$' + '{KIPRJMOD}', str(root/base))).is_file() for m in models)
    print(fp, 'models', len(models), 'master', available('schematic'), 'board', available('boards/osc-core'))
