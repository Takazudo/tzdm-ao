#!/usr/bin/env python3
"""Build the project-local AO symbol/footprint/model library from pinned inputs.

Inputs: a clean read-only checkout of Takazudo/zudo-osc-hole-field at the A2 pin,
a checkout of Takazudo/tzdm-central that holds the pinned commit (the shared jack)
and the KiCad 10.0.9 stock libraries. The jack's 3D model is drawn by model_geometry.py. Output is committed so clean checkouts do
not need either input; `--check` rebuilds in memory and rejects drift.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import model_geometry  # noqa: E402

LIB = HERE.parent / 'lib'
NAME = 'tzdm-ao'
OSC_COMMIT = 'd999b9294e7f78d4cff384ba3511597bba7894d7'
CENTRAL_COMMIT = '70f7b1be24107650977f50a60f91b6d41b603843'
KICAD_VERSION = '10.0.9'
OSC_SYM = 'symbols/zudo-osc-hole-field.kicad_sym'
OSC_FP = 'footprints/kicad/zudo-osc-hole-field.pretty'
OSC_3D = 'footprints/kicad/zudo-osc-hole-field.3dshapes'
JACK_FP = 'Jack_3.5mm_HOAUC_PJ301CM'

# (new symbol name, source, source symbol name, property overrides)
SYMBOLS = [
    ('PJ301CM', 'central', 'PJ301CM', {'Footprint': f'{NAME}:{JACK_FP}'}),
    # A18 (#40): XINGLIGHT XL-1005UWC replaces APHHS1005QWF/D; same pin 1 cathode, so the Kingbright white symbol is reused.
    ('XL-1005UWC', 'osc', 'Kingbright_White_0402', {'Footprint': f'{NAME}:LED0402-XL-1005UWC', '_pin_type': 'passive', 'Value': 'XL-1005UWC', 'MPN': 'XL-1005UWC', 'Manufacturer': 'XINGLIGHT', 'LCSC': 'C20613596', 'Datasheet': '', 'Description': 'White LED 0402, pin 1 cathode'}),
    ('APG1005SEC-E-T', 'osc', 'Kingbright_Red_0402', {'Footprint': f'{NAME}:LED0402-Kingbright-Red', '_pin_type': 'passive'}),
    ('TMUX7412FRRPR', 'osc', 'TMUX7412FRRPR', {'Footprint': f'{NAME}:TI_RRP0016A', 'LCSC': ''}),
    # A17 (#39) chose the 25 mm F shaft on the same PTV09A-4 body and land. A24: digit 2 is the version with a centre
    # click, because both controls have their zero in the middle (https://tzdm.zudolab.dev/docs/architecture/rules/).
    ('PTV09A-4225F-B103', 'osc', 'PTV09A-4020F-B103', {'Footprint': f'{NAME}:PTV09A-4020F', 'LCSC': '',
                                                       'Value': 'PTV09A-4225F-B103', 'MPN': 'PTV09A-4225F-B103'}),
    # A22 (#57): Diodes Inc. 1N4148W-7-F (LCSC C83528, DS30086) replaces Semtech 1N4148W C81598 on the same two-pin
    # SOD-123 diode symbol; the cathode band is pin 1, as before.
    ('1N4148W-7-F', 'osc', 'BAS16GW_QX', {'Footprint': f'{NAME}:SOD-123', 'Value': '1N4148W-7-F', 'MPN': '1N4148W-7-F',
                                          'Manufacturer': 'Diodes Incorporated', 'LCSC': 'C83528',
                                          'Datasheet': 'https://www.diodes.com/assets/Datasheets/ds30086.pdf',
                                          'Description': 'Switching diode, SOD-123, pin 1 cathode'}),
    # Diodes Inc. DS30232 shows the same series pair as BAV99: pin 1 A1, pin 2 K2, pin 3 K1/A2.
    ('BAV199-7-F', 'stock', 'Diode:BAV99', {'Footprint': f'{NAME}:SOT-23', 'Value': 'BAV199-7-F',
                                            'Description': 'Diodes Inc. BAV199-7-F low-leakage series diode pair, SOT23',
                                            '_pin_names': {'1': 'A1', '2': 'K2', '3': 'K1A2'}}),
    # A20 (#55): soft-start pass FETs. Stock AO3400A/AO3401A symbols inherit, so the GSD base symbols are copied;
    # AOS data sheets (Rev 3.1) show SOT23 pin 1 (dot) G, pin 2 S, pin 3 D.
    ('AO3401A', 'stock', 'Transistor_FET:Q_PMOS_GSD', {'Footprint': f'{NAME}:SOT-23', 'Value': 'AO3401A', 'MPN': 'AO3401A',
                                                       'Manufacturer': 'Alpha & Omega Semiconductor', 'LCSC': 'C15127',
                                                       'Datasheet': 'https://www.aosmd.com/res/datasheets/AO3401A.pdf',
                                                       'Description': '30 V P-channel MOSFET, SOT-23, pin 1 G, 2 S, 3 D'}),
    ('AO3400A', 'stock', 'Transistor_FET:Q_NMOS_GSD', {'Footprint': f'{NAME}:SOT-23', 'Value': 'AO3400A', 'MPN': 'AO3400A',
                                                       'Manufacturer': 'Alpha & Omega Semiconductor', 'LCSC': 'C20917',
                                                       'Datasheet': 'https://www.aosmd.com/res/datasheets/AO3400A.pdf',
                                                       'Description': '30 V N-channel MOSFET, SOT-23, pin 1 G, 2 S, 3 D'}),
    ('OPA4197IPWR', 'osc', 'OPA4197IPWR', {'Footprint': f'{NAME}:TSSOP-14_4.4x5mm_P0.65mm', 'LCSC': ''}),
    # Same die and pin numbering as the D (SOIC-8) symbols; only the package changes.
    ('REF5050AIDGKR', 'osc', 'REF5050AIDR', {'Footprint': f'{NAME}:MSOP-8_3x3mm_P0.65mm', 'MPN': 'REF5050AIDGKR', 'Value': 'REF5050AIDGKR', 'LCSC': ''}),
    ('LM393BIPWR', 'osc', 'LM393BIDR', {'Footprint': f'{NAME}:TSSOP-8_4.4x3mm_P0.65mm', 'MPN': 'LM393BIPWR', 'Value': 'LM393BIPWR'}),
    ('R', 'stock', 'Device:R', {}),
    ('C', 'stock', 'Device:C', {}),
    ('R_Pack02_Split', 'stock', 'Device:R_Pack02_Split', {}),
    ('R_Pack04_Split', 'stock', 'Device:R_Pack04_Split', {}),
    ('D_Schottky', 'stock', 'Device:D_Schottky', {}),
    ('Conn_02x05_Odd_Even', 'stock', 'Connector_Generic:Conn_02x05_Odd_Even', {}),
    ('TestPoint', 'stock', 'Connector:TestPoint', {}),
    ('PWR_FLAG', 'stock', 'power:PWR_FLAG', {}),
]

# Derived footprint edits (old text, new text, reason); each must apply exactly once.
FOOTPRINT_EDITS = {
    'PTV09A-4020F': [
        ('(pad "4" thru_hole circle (at -5.3 0) (size 2.4 2.4) (drill 1.8)',
         '(pad "4" thru_hole oval (at -4.4 0) (size 2.3 2.8) (drill oval 1.8 2.2)',
         'Bourns PTV09A-4 PCB layout: mounting-tab hole 1.8 x 2.2 slot, centres 8.8 apart (10.6 over the outer edges), long axis along the pin row normal'),
        ('(pad "5" thru_hole circle (at 5.3 0) (size 2.4 2.4) (drill 1.8)',
         '(pad "5" thru_hole oval (at 4.4 0) (size 2.3 2.8) (drill oval 1.8 2.2)',
         'Bourns PTV09A-4 PCB layout: mounting-tab hole 1.8 x 2.2 slot, centres 8.8 apart'),
    ],
    'LED0402-XL-1005UWC': [
        ('(pad "1" smd rect (at -0.475 0) (size 0.65 0.5)', '(pad "1" smd rect (at -0.4 0) (size 0.3 0.55)',
         'XINGLIGHT XL-1005UWC recommended land: 2 x 0.30 x 0.55 pads, centres 0.8 apart, 0.5 gap; pad 1 cathode'),
        ('(pad "2" smd rect (at 0.475 0) (size 0.65 0.5)', '(pad "2" smd rect (at 0.4 0) (size 0.3 0.55)',
         'XINGLIGHT XL-1005UWC recommended land, pad 2 anode'),
        ('(fp_text value "LED0402-Kingbright-White"', '(fp_text value "LED0402-XL-1005UWC"', 'value text follows the footprint name'),
    ],
    'PinHeader_2x05_P2.54mm_Vertical': [
        ('(start -1.77 -1.77)\n\t\t(end 4.32 11.93)',
         '(start -1.48 -1.52)\n\t\t(end 4.02 11.68)',
         'XFCN PZ254V-12-XX drawing: insulator 5.0 x 12.7 about the pin field, courtyard = body + 0.25'),
    ],
}

# (new footprint name, source, source path relative to its root)
FOOTPRINTS = [
    ('TI_RRP0016A', 'osc', 'TI_RRP0016A'),
    ('PTV09A-4020F', 'osc', 'PTV09A-4020F'),
    (JACK_FP, 'central', JACK_FP),
    ('LED0402-XL-1005UWC', 'osc', 'LED0402-Kingbright-White'),
    ('LED0402-Kingbright-Red', 'osc', 'LED0402-Kingbright-Red'),
    ('TSSOP-14_4.4x5mm_P0.65mm', 'osc', 'TSSOP-14_4.4x5mm_P0.65mm'),
    ('SOD-123', 'osc', 'SOD-123'),
    ('SOT-23', 'osc', 'SOT-23'),
    ('R_0603_1608Metric', 'stock', 'Resistor_SMD.pretty/R_0603_1608Metric'),
    ('R_0805_2012Metric', 'stock', 'Resistor_SMD.pretty/R_0805_2012Metric'),
    ('C_0603_1608Metric', 'stock', 'Capacitor_SMD.pretty/C_0603_1608Metric'),
    ('TSSOP-8_4.4x3mm_P0.65mm', 'stock', 'Package_SO.pretty/TSSOP-8_4.4x3mm_P0.65mm'),
    # A22 (#57): OPA4197IDR (TI D0014A, SOIC-14) package trial for U1-U3; same pin numbering as the PW package.
    ('SOIC-14_3.9x8.7mm_P1.27mm', 'stock', 'Package_SO.pretty/SOIC-14_3.9x8.7mm_P1.27mm'),
    ('MSOP-8_3x3mm_P0.65mm', 'stock', 'Package_SO.pretty/MSOP-8_3x3mm_P0.65mm'),
    ('D_SMA', 'stock', 'Diode_SMD.pretty/D_SMA'),
    ('PinHeader_2x05_P2.54mm_Vertical', 'stock', 'Connector_PinHeader_2.54mm.pretty/PinHeader_2x05_P2.54mm_Vertical'),
    ('R_1206_3216Metric', 'stock', 'Resistor_SMD.pretty/R_1206_3216Metric'),
    ('R_1210_3225Metric', 'stock', 'Resistor_SMD.pretty/R_1210_3225Metric'),
    ('R_Array_Convex_2x0606', 'stock', 'Resistor_SMD.pretty/R_Array_Convex_2x0606'),
    ('R_Array_Convex_4x0612', 'stock', 'Resistor_SMD.pretty/R_Array_Convex_4x0612'),
    ('C_1206_3216Metric', 'stock', 'Capacitor_SMD.pretty/C_1206_3216Metric'),
    ('TestPoint_Pad_D1.5mm', 'stock', 'TestPoint.pretty/TestPoint_Pad_D1.5mm'),
]


def block(text: str, head: str) -> str:
    i = text.find(head)
    if i < 0:
        raise KeyError(head)
    depth = 0
    for j in range(i, len(text)):
        if text[j] == '(':
            depth += 1
        elif text[j] == ')':
            depth -= 1
            if depth == 0:
                return text[i:j + 1]
    raise ValueError(f'unbalanced {head}')


def set_prop(sym: str, name: str, value: str) -> str:
    pat = re.compile(r'\(property "' + re.escape(name) + r'" "(?:\\.|[^"\\])*"')
    if pat.search(sym):
        return pat.sub(lambda _: f'(property "{name}" {json.dumps(value)}', sym, count=1)
    # Insert a hidden property after the first property.
    k = sym.find('(property ')
    return sym[:k] + f'(property "{name}" {json.dumps(value)} (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n\t\t' + sym[k:]


def rename_symbol(sym: str, old: str, new: str) -> str:
    sym = sym.replace(f'(symbol "{old}"', f'(symbol "{new}"', 1)
    return re.sub(r'\(symbol "' + re.escape(old) + r'_(\d+)_(\d+)"', lambda m: f'(symbol "{new}_{m[1]}_{m[2]}"', sym)


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def show(repo: Path, path: str) -> bytes:
    return subprocess.run(['git', '-C', str(repo), 'show', f'{CENTRAL_COMMIT}:{path}'], capture_output=True, check=True).stdout


def build(osc: Path, stock: Path, central: Path) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    receipts = {'osc_commit': OSC_COMMIT, 'central_commit': CENTRAL_COMMIT, 'kicad': KICAD_VERSION, 'symbols': [], 'footprints': [], 'models': []}
    osc_sym = (osc / OSC_SYM).read_text()
    syms = []
    for new, src, old, props in SYMBOLS:
        if src == 'osc':
            text, digest = osc_sym, sha(osc / OSC_SYM)
            base = old
        elif src == 'central':
            data = show(central, f'catalog/symbols/{old}.kicad_sym')
            text, digest, base = data.decode(), hashlib.sha256(data).hexdigest(), old
        else:
            lib, base = old.split(':')
            path = stock / 'symbols' / f'{lib}.kicad_sym'
            text, digest = path.read_text(), sha(path)
        body = block(text, f'(symbol "{base}"')
        if '(extends' in body:
            raise ValueError(f'{old}: inherited symbol')
        body = rename_symbol(body, base, new)
        for k, v in props.items():
            if k == '_pin_names':
                for num, name in v.items():
                    body = re.sub(r'(\(pin \w+ \w+(?:(?!\(pin ).)*?\(name ")[^"]*("(?:(?!\(pin ).)*?\(number "' + num + r'")',
                                  lambda m: m[1] + name + m[2], body, flags=re.S)
            elif k == '_pin_type':
                # Upstream LED pins are 'unspecified'; diodes are passive for ERC.
                body = body.replace('(pin unspecified ', f'(pin {v} ')
            else:
                body = set_prop(body, k, v)
        syms.append(body.replace('\t', '  '))
        receipts['symbols'].append({'symbol': new, 'from': f'{src}:{old}', 'source_file_sha256': digest})
    out[f'{NAME}.kicad_sym'] = ('(kicad_symbol_lib\n  (version 20241209)\n  (generator "tzdm_ao_library")\n  (generator_version "10.0")\n  '
                               + '\n  '.join(s.replace('\n', '\n  ') for s in syms) + '\n)\n').encode()
    models = set()
    for new, src, rel in FOOTPRINTS:
        if src == 'central':
            data = show(central, f'catalog/footprints/{rel}.kicad_mod')
        else:
            data = ((osc / OSC_FP) if src == 'osc' else (stock / 'footprints')).joinpath(f'{rel}.kicad_mod').read_bytes()
        text = data.decode()
        old_name = re.search(r'\(footprint "([^"]+)"', text)[1]
        text = text.replace(f'(footprint "{old_name}"', f'(footprint "{new}"', 1)
        if src == 'osc':
            def repl(m):
                models.add(m[1])
                return f'(model "${{KIPRJMOD}}/../../shared/lib/{NAME}.3dshapes/{m[1]}"'
            text = re.sub(r'\(model "\$\{KIPRJMOD\}/\.\./\.\./footprints/kicad/zudo-osc-hole-field\.3dshapes/([^"]+)"', repl, text)
        for old_text, new_text, _reason in FOOTPRINT_EDITS.get(new, []):
            if text.count(old_text) != 1:
                raise ValueError(f'{new}: derived edit does not apply once')
            text = text.replace(old_text, new_text)
        text = text.replace('/tzdm-central.3dshapes/', f'/{NAME}.3dshapes/')
        refs = re.findall(r'\(model "([^"]+)"', text)
        out[f'{NAME}.pretty/{new}.kicad_mod'] = text.encode()
        entry = {'footprint': new, 'from': f'{src}:{rel}', 'source_sha256': hashlib.sha256(data).hexdigest(), 'models': refs}
        if new in FOOTPRINT_EDITS:
            entry['derived'] = [r for _, _, r in FOOTPRINT_EDITS[new]]
        receipts['footprints'].append(entry)
    for m in sorted(models):
        p = osc / OSC_3D / m
        out[f'{NAME}.3dshapes/{m}'] = p.read_bytes()
        receipts['models'].append({'model': m, 'sha256': sha(p)})
    drawn = model_geometry.jack_wrl().encode()
    out[f'{NAME}.3dshapes/{JACK_FP}.wrl'] = drawn
    receipts['models'].append({'model': f'{JACK_FP}.wrl', 'sha256': hashlib.sha256(drawn).hexdigest()})
    out['library-receipts.json'] = (json.dumps(receipts, indent=2) + '\n').encode()
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--osc', required=True, type=Path)
    ap.add_argument('--central', required=True, type=Path)
    ap.add_argument('--stock', default=Path('/usr/share/kicad'), type=Path)
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    files = build(a.osc, a.stock, a.central)
    if a.check:
        bad = [k for k, v in files.items() if not (LIB / k).exists() or (LIB / k).read_bytes() != v]
        extra = [str(p.relative_to(LIB)) for p in LIB.rglob('*') if p.is_file() and str(p.relative_to(LIB)) not in files]
        for k in bad + extra:
            print('DRIFT', k)
        return 1 if bad or extra else 0
    for k, v in files.items():
        (LIB / k).parent.mkdir(parents=True, exist_ok=True)
        (LIB / k).write_bytes(v)
    print(f'{len(files)} library files written')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
