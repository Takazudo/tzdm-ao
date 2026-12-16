#!/usr/bin/env python3
"""Native KiCad parity checks for both AO variants.

Exports ERC, netlist and BOM with kicad-cli, then requires: zero ERC violations,
every spec pin on its expected net (no-connects unconnected), identical
connectivity between variants, and a known reference/MPN/footprint set. With
--mutate it also proves the checker rejects a swapped pin and a net inversion.
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import spec  # noqa: E402
from core import designator  # noqa: E402

REPO = HERE.parents[2]
VARIANTS = ('tzdm-ao-1u', 'tzdm-ao-3u')


def expected():
    fam = spec.build()
    pins, meta = {}, {}
    for p in fam.parts:
        ref = designator(p, spec.INSTANCE)
        for num, net in p.pins.items():
            pins[(ref, num)] = net
        if p.on_board or p.in_bom:
            meta[ref] = (p.attributes.get('MPN', ''), p.footprint, p.value)
    return pins, meta


def kicad(*args):
    r = subprocess.run(['kicad-cli', *args], capture_output=True, text=True)
    if r.returncode not in (0, 5):
        raise SystemExit(f'kicad-cli {" ".join(args)} failed: {r.stdout}{r.stderr}')
    return r


def export(root: Path, out: Path, name: str):
    sch = root / 'hardware' / name / 'cad' / f'{name}.kicad_sch'
    kicad('sch', 'erc', '--severity-all', '--format', 'json', '-o', str(out / f'{name}-erc.json'), str(sch))
    kicad('sch', 'export', 'netlist', '--format', 'kicadxml', '-o', str(out / f'{name}.xml'), str(sch))
    kicad('sch', 'export', 'bom', '--fields', 'Reference,Value,Footprint,MPN,Manufacturer,${QUANTITY},${DNP}',
          '--group-by', 'Value,Footprint,MPN', '-o', str(out / f'{name}-bom.csv'), str(sch))


def netlist(path: Path):
    root = ET.parse(path).getroot()
    got = {}
    for net in root.iter('net'):
        name = net.get('name').rsplit('/', 1)[-1]
        nodes = list(net.iter('node'))
        for node in nodes:
            n = name if not name.startswith('unconnected-') else None
            got[(node.get('ref'), node.get('pin'))] = n
    comps = {c.get('ref'): (c.findtext('fields/field[@name="MPN"]') or '', c.findtext('footprint') or '', c.findtext('value') or '')
             for c in root.iter('comp')}
    return got, comps


def check(out: Path, name: str, exp_pins, exp_meta) -> list[str]:
    errs = []
    erc = json.loads((out / f'{name}-erc.json').read_text())
    n = sum(len(s['violations']) for s in erc['sheets'])
    if n:
        errs.append(f'{name}: {n} ERC violations')
    got, comps = netlist(out / f'{name}.xml')
    for key, net in sorted(exp_pins.items()):
        if key[0].startswith('#'):
            continue
        if key not in got:
            errs.append(f'{name}: missing pin {key}')
        elif got[key] != net:
            errs.append(f'{name}: {key[0]}.{key[1]} on {got[key]}, expected {net}')
    extra = {k for k in got if k not in exp_pins}
    errs += [f'{name}: unexpected pin {k}' for k in sorted(extra)]
    for ref, m in exp_meta.items():
        if ref.startswith('#'):
            continue
        if comps.get(ref) != m:
            errs.append(f'{name}: {ref} identity {comps.get(ref)} != {m}')
    return errs


def run(root: Path, out: Path) -> list[str]:
    exp_pins, exp_meta = expected()
    errs = []
    for v in VARIANTS:
        export(root, out, v)
        errs += check(out, v, exp_pins, exp_meta)
    a, _ = netlist(out / f'{VARIANTS[0]}.xml')
    b, _ = netlist(out / f'{VARIANTS[1]}.xml')
    if a != b:
        errs.append('variant connectivity differs')
    return errs


def mutate(kind: str, out: Path) -> list[str]:
    """Copy the repo hardware tree, corrupt the generated sheet, expect failure."""
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        shutil.copytree(REPO / 'hardware', t / 'hardware')
        sheet = t / 'hardware/shared/ao.kicad_sch'
        s = sheet.read_text()
        if kind == 'net-inversion':
            # Swap the summer's polarity-restoring nets: the inverter output becomes SUM_NEG.
            s = s.replace('(label "OUT_INTERNAL"', '(label "TMP_SWAP"', 1)
        elif kind == 'swapped-pin':
            # Exchange two labels on the attenuverter: + and - inputs.
            s = s.replace('(label "ATTEN_G"', '(label "TMP_G"').replace('(label "ATTEN_SJ"', '(label "ATTEN_G"').replace('(label "TMP_G"', '(label "ATTEN_SJ"')
        sheet.write_text(s)
        o = out / f'mutant-{kind}'
        o.mkdir(parents=True, exist_ok=True)
        return run(t, o)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', type=Path, default=None)
    ap.add_argument('--mutate', action='store_true')
    a = ap.parse_args()
    out = a.out or Path(tempfile.mkdtemp(prefix='ao-verify-'))
    out.mkdir(parents=True, exist_ok=True)
    errs = run(REPO, out)
    for e in errs:
        print('FAIL', e)
    if errs:
        return 1
    exp_pins, _ = expected()
    print(f'PASS: 2 variants, 0 ERC violations, {sum(1 for k in exp_pins if not k[0].startswith("#"))} pins match spec, variants identical; outputs in {out}')
    if a.mutate:
        for kind in ('net-inversion', 'swapped-pin'):
            m = mutate(kind, out)
            if not m:
                print(f'FAIL: mutation {kind} was not detected')
                return 1
            print(f'PASS: mutation {kind} rejected ({len(m)} findings, first: {m[0]})')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
