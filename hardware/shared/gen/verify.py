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
import re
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
    if r.returncode:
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
            key = node.get('ref'), node.get('pin')
            if key in got:
                raise ValueError(f'duplicate XML pin {key}')
            got[key] = n
    comps = {c.get('ref'): (c.findtext('fields/field[@name="MPN"]') or '', c.findtext('footprint') or '', c.findtext('value') or '')
             for c in root.iter('comp')}
    return got, comps


def bom(rows):
    seen = {}
    for refs, value, fp, mpn, mfr, qty, dnp in rows:
        names = []
        for ref in refs.split(','):
            if '-' not in ref:
                names.append(ref)
                continue
            match = re.fullmatch(r'([A-Z]+)(\d+)-\1(\d+)', ref)
            if not match or int(match[2]) >= int(match[3]):
                raise ValueError(f'invalid range {ref}')
            names.extend(match[1]+str(i) for i in range(int(match[2]), int(match[3])+1))
        if dnp or len(names) != int(qty):
            raise ValueError(f'quantity or population mismatch {refs}')
        for ref in names:
            if ref in seen:
                raise ValueError(f'duplicate {ref}')
            seen[ref] = value, fp, mpn, mfr
    expected = {designator(p, spec.INSTANCE): (p.value, p.footprint, p.attributes['MPN'],
                p.attributes['Manufacturer']) for p in spec.build().parts if p.in_bom}
    if seen != expected:
        raise ValueError(f'BOM mismatch {sorted(k for k in seen.keys() | expected.keys() if seen.get(k) != expected.get(k))}')
    return seen


def read_bom(path):
    with path.open(newline='') as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader) != ['Reference','Value','Footprint','MPN','Manufacturer','QUANTITY','DNP']:
            raise ValueError('unexpected BOM header')
        return list(reader)


def check(out: Path, name: str, exp_pins, exp_meta) -> list[str]:
    errs = []
    erc = json.loads((out / f'{name}-erc.json').read_text())
    n = sum(len(s['violations']) for s in erc['sheets'])
    if n:
        errs.append(f'{name}: {n} ERC violations')
    rows = read_bom(out / f'{name}-bom.csv')
    actual = bom(rows)
    missing = sorted(k for k, fields in actual.items() if not all(fields))
    if missing:
        print(name, 'HOLD missing identity', *missing)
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
        a, b, pin_a, pin_b = {
            'net-inversion': ('SUM_NEG', 'OUT_INTERNAL', '8', '14'),
            'swapped-pin': ('ATTEN_G', 'ATTEN_SJ', '3', '2'),
        }[kind]
        s = s.replace(f'(label "{a}"', '(label "TMP_SWAP"', 1)
        s = s.replace(f'(label "{b}"', f'(label "{a}"', 1)
        s = s.replace('(label "TMP_SWAP"', f'(label "{b}"', 1)
        sheet.write_text(s)
        o = out / f'mutant-{kind}'
        o.mkdir(parents=True, exist_ok=True)
        errors = run(t, o)
        for v in VARIANTS:
            pins = netlist(out / f'{v}.xml')[0]
            pins['U2', pin_a], pins['U2', pin_b] = b, a
            if netlist(o / f'{v}.xml')[0] != pins:
                raise ValueError(f'{v}: wrong mutation {kind}')
            for pin, old, new in [(pin_a, a, b), (pin_b, b, a)]:
                if f'{v}: U2.{pin} on {new}, expected {old}' not in errors:
                    raise ValueError(f'{v}: missing diagnostic for {kind}')
        return errors


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', type=Path, default=None)
    ap.add_argument('--mutate', action='store_true')
    a = ap.parse_args()
    out = a.out or Path(tempfile.mkdtemp(prefix='ao-verify-'))
    out.mkdir(parents=True, exist_ok=True)
    if kicad('version').stdout.strip() != '10.0.9':
        raise SystemExit('requires KiCad CLI 10.0.9')
    errs = run(REPO, out)
    for e in errs:
        print('FAIL', e)
    if errs:
        return 1
    exp_pins, _ = expected()
    print(f'PASS: 2 variants, 0 ERC violations, {sum(1 for k in exp_pins if not k[0].startswith("#"))} pins match spec, variants identical; outputs in {out}')
    if a.mutate:
        for v in VARIANTS:
            rows = read_bom(out / f'{v}-bom.csv')
            corrupt = [rows[1:], rows + rows[:1]]
            for i in range(7):
                corrupt.append([rows[0][:i] + ['999'] + rows[0][i+1:]] + rows[1:])
            for bad in corrupt:
                try:
                    bom(bad)
                except ValueError:
                    continue
                raise ValueError('corrupt BOM accepted')
        for kind in ('net-inversion', 'swapped-pin'):
            m = mutate(kind, out)
            if not m:
                print(f'FAIL: mutation {kind} was not detected')
                return 1
            print(f'PASS: mutation {kind} rejected ({len(m)} findings, first: {m[0]})')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
