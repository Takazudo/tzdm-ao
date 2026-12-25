#!/usr/bin/env python3
"""Derive the AO SPICE netlist from the native KiCad XML exports of both variants.

Topology is never transcribed: every element comes from a component and its
pin-to-net map in `kicad-cli sch export netlist --format kicadxml`. Each
reference is mapped to a model by its library symbol (and value class for
passives). Unknown symbols or value classes fail closed. Fixtures (sources,
loads, rails) are attached only at the jack and power connector pins.
"""
from __future__ import annotations

import hashlib
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
VARIANTS = ('tzdm-ao-1u', 'tzdm-ao-3u')
GROUND = 'AGND'

# Symbols that carry no electrical model (ERC flags and test pads).
NO_MODEL = {'PWR_FLAG', 'TestPoint'}

# Pin functions from manufacturer pin tables (TI SBOS737C OPA4197 PW, SLCS005AH LM393B PW,
# SBOS410O REF5050 DGK, SCDS404B TMUX7412F RRP; Diodes DS30232 BAV199 SOT23; DS30086 1N4148W-7-F SOD123; Kingbright 0402).
OPA4_SECTIONS = {'A': ('1', '2', '3'), 'B': ('7', '6', '5'), 'C': ('8', '9', '10'), 'D': ('14', '13', '12')}
OPA4_SUPPLY = ('4', '11')
LM393_SECTIONS = {'A': ('1', '2', '3'), 'B': ('7', '6', '5')}
LM393_SUPPLY = ('8', '4')
TMUX_CHANNELS = {'1': ('1', '16', '15'), '2': ('12', '13', '14'), '3': ('9', '8', '7'), '4': ('4', '5', '6')}
TMUX_SUPPLY = {'vdd': '11', 'vss': '2', 'gnd': '3', 'ff': '10', 'pad': '17'}
REF5050_PINS = {'vin': '2', 'temp': '3', 'gnd': '4', 'trim': '5', 'vout': '6', 'dnc': ('1', '7', '8')}

# Jacks are identified by reference and their Role field; anything else fails closed.
JACK_FIXTURE = {'J1': ('J1 IN', 'source'), 'J2': ('J2 OFFSET CV', 'source'), 'J3': ('J3 OUT', 'load')}
# Eurorack 10-pin bus: 1-2 -12 V, 3-8 GND, 9-10 +12 V (Doepfer A-100).
POWER_FIXTURE = {'J4': {'1': 'NEG_RAW', '2': 'NEG_RAW', **{str(n): 'AGND' for n in range(3, 9)}, '9': 'POS_RAW', '10': 'POS_RAW'}}


@dataclass
class Comp:
    ref: str
    symbol: str
    value: str
    mpn: str
    role: str
    part: str
    pins: dict = field(default_factory=dict)


def export(outdir: Path) -> dict[str, Path]:
    paths = {}
    for name in VARIANTS:
        sch = REPO / 'hardware' / name / 'cad' / f'{name}.kicad_sch'
        out = outdir / f'{name}.xml'
        r = subprocess.run(['kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadxml', '-o', str(out), str(sch)],
                           capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f'kicad-cli failed for {name}: {r.stdout}{r.stderr}')
        paths[name] = out
    return paths


def parse(path: Path) -> dict[str, Comp]:
    root = ET.parse(path).getroot()
    comps = {}
    for c in root.iter('comp'):
        f = {x.get('name'): (x.text or '') for x in c.iter('field')}
        lib = c.find('libsource')
        comps[c.get('ref')] = Comp(c.get('ref'), lib.get('part'), c.findtext('value') or '', f.get('MPN', ''),
                                   f.get('Role', ''), f.get('Part', ''))
    for net in root.iter('net'):
        name = net.get('name').rsplit('/', 1)[-1]
        for node in net.iter('node'):
            ref, pin = node.get('ref'), node.get('pin')
            if ref not in comps:
                raise ValueError(f'net {name} names unknown component {ref}')
            if pin in comps[ref].pins:
                raise ValueError(f'duplicate pin {ref}.{pin}')
            comps[ref].pins[pin] = None if name.startswith('unconnected-') else name
    return comps


# The simulation sees a jack only as its contacts, so the make of the jack must not make recorded runs stale.
# They were recorded with the Qingpu jack of revision A24; the hash keeps that name.
RECORDED_JACK = {'PJ301CM': 'WQP518MA', 'HYCW-PJ301CM-146B': 'WQP518MA'}


def connectivity(comps: dict[str, Comp]):
    def name(s):
        return RECORDED_JACK.get(s, s)
    return sorted((c.ref, name(c.symbol), name(c.value), name(c.mpn), tuple(sorted(c.pins.items(), key=lambda kv: kv[0]))) for c in comps.values())


def load_verified(outdir: Path | None = None):
    """Export both variants, require identical connectivity, return (comps, sha256 of canonical connectivity)."""
    with tempfile.TemporaryDirectory() as tmp:
        paths = export(Path(outdir or tmp))
        parsed = {k: parse(v) for k, v in paths.items()}
    a, b = (connectivity(parsed[v]) for v in VARIANTS)
    if a != b:
        diff = sorted(set(map(str, a)) ^ set(map(str, b)))[:5]
        raise SystemExit(f'variant connectivity differs: {diff}')
    digest = hashlib.sha256(repr(a).encode()).hexdigest()
    return parsed[VARIANTS[0]], digest


VALUE_RE = re.compile(r'^([0-9.]+)([pnumkMR]?)')
SCALE = {'': 1, 'R': 1, 'p': 1e-12, 'n': 1e-9, 'u': 1e-6, 'm': 1e-3, 'k': 1e3, 'M': 1e6}


def number(value: str) -> float:
    m = VALUE_RE.match(value.strip())
    if not m:
        raise ValueError(f'cannot parse value {value!r}')
    return float(m.group(1)) * SCALE[m.group(2)]


# Resistor and capacitor identities: (MPN pattern, value pattern) -> class. Anything else fails closed.
# Yageo RC-L 1 % thick film (owner bundle component-yageo-rc-l-resistors); Kamaya FRC32C2B2R2JTP 2.2 ohm 5 %
# fusible (component-kamaya-frc32c2b2r2jtp).
R_CLASSES = (
    (r'RC0603FR-07[0-9RKM]+L', r'[0-9.]+[kM]? 1%', 'general'),
    (r'AC1210FR-07[0-9RKM]+L', r'[0-9.]+[kM]? 1% 1210', 'general'),
    (r'RT0(?:603|805)BRD07[0-9RKM]+L', r'[0-9.]+[kM]? 0\.1%', 'precision'),
    (r'FRC32C2B2R2JTP', r'2\.2 5% fusible', 'fusible'),
)
# Matched thin-film arrays (owner bundle component-vishay-acas-at-arrays, pin-map and facts
# fact-*-elements): symbol, MPN, value, nominal ohms, element pin pairs (element 1 first).
ARRAYS = {
    ('R_Pack02_Split', 'ACASN1002U1002P1AT'): ('10k 0.05% x2', 10e3, (('1', '4'), ('2', '3'))),
    ('R_Pack04_Split', 'ACASA1003U1003P1AT'): ('100k 0.05% x4', 100e3, (('1', '8'), ('2', '7'), ('3', '6'), ('4', '5'))),
}
# Capacitor MPN -> (value text, class, DC-bias points). DC-bias points are (V, C/C0) typical readings from the
# Samsung owner bundle (component-samsung-cl-mlcc facts *-dc-bias-*); None = no retained curve (nominal used).
C_PARTS = {
    'CL31A106KBHNNNE': ('10u 50V X5R', 'mlcc', ((5.0, 1 - 0.2724), (11.5, 1 - 0.6449), (12.6, 1 - 0.6804))),
    'CL10A105KB8NNNC': ('1u 50V X5R', 'mlcc', ((11.5, 1 - 0.6952), (12.6, 1 - 0.7264))),
    'CL31B475KBHNNNE': ('4.7u 50V X7R', 'mlcc', ((11.5, 1 - 0.1948), (12.6, 1 - 0.2254))),
    'CC0603KRX7R9BB104': ('100n 50V X7R', 'mlcc', None),
    'CL10C102JB8NNNC': ('1n 50V C0G', 'c0g', None),
    'CC0603JRNPO9BN100': ('10p 50V C0G', 'c0g', None),
    'CC0603JRNPO9BN220': ('22p 50V C0G', 'c0g', None),
    # A20 soft-start gate network. CL10B103KB8NNNC: Samsung typical DC bias (component-samsung-cl-mlcc
    # fact-cl10b103kb8nnnc-dc-bias-rail-max, plus 11.5 V from the same curve); CC0603KRX7R9BB474: no retained curve.
    'CL10B103KB8NNNC': ('10n 50V X7R', 'mlcc', ((11.5, 1 - 0.0230), (12.6, 1 - 0.0303))),
    'CC0603KRX7R9BB474': ('470n 50V X7R', 'mlcc', None),
}
# Soft-start MOSFETs (owner bundles component-aos-ao3401a / -ao3400a): symbol -> (polarity, model key). AOS SOT23
# drawing: pin 1 G, 2 S, 3 D. The model is the datasheet-fitted level-1 substitute in circuit.FETS.
FETS = {'AO3401A': 'P', 'AO3400A': 'N'}
# Filled by classify(): capacitor reference -> DC-bias points (used by the inrush bench only).
CAP_BIAS: dict = {}


def r_class(c: Comp) -> str:
    for mpn, value, cls in R_CLASSES:
        if re.fullmatch(mpn, c.mpn):
            if not re.fullmatch(value, c.value):
                raise ValueError(f'{c.ref}: value {c.value!r} does not match MPN {c.mpn}')
            return cls
    raise ValueError(f'{c.ref}: unknown resistor identity {c.mpn!r} {c.value!r}')


def c_class(c: Comp) -> str:
    part = C_PARTS.get(c.mpn)
    if not part or part[0] != c.value:
        raise ValueError(f'{c.ref}: unknown capacitor identity {c.mpn!r} {c.value!r}')
    return part[1]


def node(net):
    if net is None:
        return None
    return '0' if net == GROUND else net.lower()


def classify(comps: dict[str, Comp]):
    """Return element description list; fail closed on unknown parts."""
    elems = []
    for ref in sorted(comps, key=lambda r: (re.sub(r'\d', '', r), int(re.sub(r'\D', '', r) or 0))):
        c = comps[ref]
        n = {p: node(net) for p, net in c.pins.items()}
        s = c.symbol
        if s in NO_MODEL:
            continue
        if s == 'R':
            elems.append(('R', ref, n['1'], n['2'], number(c.value), r_class(c)))
        elif (s, c.mpn) in ARRAYS:
            value, nom, pairs = ARRAYS[(s, c.mpn)]
            if c.value != value or set(c.pins) != {p for pr in pairs for p in pr}:
                raise ValueError(f'{ref}: array value or pin set differs from {c.mpn}')
            # One element per isolated array resistor, named <ref>_<element>; class 'array' carries the
            # package-level absolute tolerance and the per-element matching (see circuit.ARRAY).
            for i, (pa, pb) in enumerate(pairs, 1):
                if not n[pa] or not n[pb]:
                    raise ValueError(f'{ref}: array element {i} not connected')
                elems.append(('R', f'{ref}_{i}', n[pa], n[pb], nom, 'array'))
        elif s.startswith('R_Pack'):
            raise ValueError(f'{ref}: no model mapping for array {s!r} MPN {c.mpn!r}')
        elif s == 'C':
            elems.append(('C', ref, n['1'], n['2'], number(c.value), c_class(c)))
            if C_PARTS[c.mpn][2]:
                CAP_BIAS[ref] = C_PARTS[c.mpn][2]
        elif s == 'PTV09A-4225F-B103' and c.value == 'B103':
            if n.get('4') or n.get('5'):
                raise ValueError(f'{ref}: mechanical tab connected')
            elems.append(('POT', ref, n['1'], n['2'], n['3'], 10e3))
        elif s == 'PJ301CM':
            role, kind = JACK_FIXTURE.get(ref, (None, None))
            if role != c.role or n.get('TN') is not None:
                raise ValueError(f'{ref}: unexpected jack role {c.role!r} or connected normal')
            elems.append(('JACK', ref, n['T'], n['S'], kind))
        elif s == 'Conn_02x05_Odd_Even' and ref in POWER_FIXTURE:
            if {p: c.pins[p] for p in POWER_FIXTURE[ref]} != POWER_FIXTURE[ref]:
                raise ValueError(f'{ref}: power pinout differs from fixture')
            elems.append(('POWER', ref, n['9'], n['3'], n['1']))
        elif s == 'D_Schottky' and c.mpn == 'SS14-E3/61T':
            elems.append(('D', ref, n['2'], n['1'], 'D_SS14_TYP'))
        elif s == 'BAV199-7-F' and c.mpn == 'BAV199-7-F':
            # Diodes Inc. DS30232 internal schematic: pin 1 anode of D1, pin 3 D1 cathode / D2 anode, pin 2 D2 cathode.
            elems.append(('CLAMP2', ref, n['1'], n['3'], n['2'], 'BAV199_LEAK'))
        elif s == '1N4148W-7-F' and c.mpn == '1N4148W-7-F':
            # Diodes DS30086 VF/IR/CT/trr maxima equal the Semtech rows W1N4148W_LEAK was fitted to, so it is reused.
            elems.append(('DL', ref, n['2'], n['1'], 'W1N4148W_LEAK'))
        elif s == 'XL-1005UWC' and c.mpn == 'XL-1005UWC':
            elems.append(('LED', ref, n['2'], n['1'], 'D_XL1005UWC_BOUND33'))
        elif s == 'APG1005SEC-E-T' and c.mpn == 'APG1005SEC/E-T':
            elems.append(('LED', ref, n['2'], n['1'], 'D_APG1005SEC_E_T'))
        elif s in FETS and c.mpn == s:
            elems.append(('MOS', ref, n['3'], n['1'], n['2'], FETS[s], s))
        elif s == 'OPA4197IPWR':
            for sec, (o, i, p) in OPA4_SECTIONS.items():
                elems.append(('OPA', f'{ref}{sec}', n[p], n[i], n[OPA4_SUPPLY[0]], n[OPA4_SUPPLY[1]], n[o]))
        elif s == 'LM393BIPWR':
            for sec, (o, i, p) in LM393_SECTIONS.items():
                elems.append(('CMP', f'{ref}{sec}', n[p], n[i], n[LM393_SUPPLY[0]], n[LM393_SUPPLY[1]], n[o]))
        elif s == 'REF5050AIDGKR':
            if any(n.get(p) for p in REF5050_PINS['dnc']) or n.get(REF5050_PINS['temp']):
                raise ValueError(f'{ref}: DNC/TEMP pin connected; model mapping must be reviewed')
            elems.append(('REF', ref, n['2'], n['4'], n['5'], n['6']))
        elif s == 'TMUX7412FRRPR':
            sup = {k: n[p] for k, p in TMUX_SUPPLY.items()}
            if sup['pad'] != sup['gnd']:
                raise ValueError(f'{ref}: exposed pad not on GND; model mapping must be reviewed')
            chans = [(ch, n[sp], n[dp], n[selp]) for ch, (sp, dp, selp) in TMUX_CHANNELS.items()]
            elems.append(('TMUX', ref, sup, chans))
        else:
            raise ValueError(f'{ref}: no model mapping for symbol {s!r} value {c.value!r} MPN {c.mpn!r}')
    return elems


def nets_of(elems):
    out = set()
    for e in elems:
        for x in e[2:]:
            if isinstance(x, str) and not x.startswith('D_') and x not in ('source', 'load') and '_LEAK' not in x \
                    and x not in ('array', 'general', 'precision', 'fusible', 'c0g', 'mlcc', 'P', 'N') and x not in FETS:
                out.add(x)
    return out


if __name__ == '__main__':
    comps, digest = load_verified()
    elems = classify(comps)
    kinds = {}
    for e in elems:
        kinds[e[0]] = kinds.get(e[0], 0) + 1
    print('connectivity sha256', digest)
    print('elements', kinds)
