"""AO channel: the single maintained circuit source for tzdm-ao-1u and tzdm-ao-3u.

Implements the A2 common core accepted for A3 (project/a2/CORE.md, #3). Every
pin of every unit is listed; None is a deliberate no-connect.
"""
from __future__ import annotations

from core import Family, Instance, Part

LIB = 'tzdm-ao'
FP = {
    'R0603': f'{LIB}:R_0603_1608Metric', 'C0603': f'{LIB}:C_0603_1608Metric', 'C1206': f'{LIB}:C_1206_3216Metric',
    'R0805': f'{LIB}:R_0805_2012Metric', 'R1206': f'{LIB}:R_1206_3216Metric', 'R1210': f'{LIB}:R_1210_3225Metric', 'RA0606': f'{LIB}:R_Array_Convex_2x0606',
    'RA0612': f'{LIB}:R_Array_Convex_4x0612', 'SMA': f'{LIB}:D_SMA', 'HDR2x5': f'{LIB}:PinHeader_2x05_P2.54mm_Vertical',
    'TP': f'{LIB}:TestPoint_Pad_D1.5mm', 'SOT23': f'{LIB}:SOT-23',
}

# Orderable identities (value, footprint, MPN, manufacturer, LCSC). Evidence, rejected
# candidates and verdicts live in the owner bundles; an empty LCSC is "not verified on
# the LCSC listing", never a wildcard.
PARTS = {
    'R100K_1': ('100k 1%', 'R0603', 'RC0603FR-07100KL', 'YAGEO', 'C14675'),
    'R10K_1': ('10k 1%', 'R0603', 'RC0603FR-0710KL', 'YAGEO', 'C98220'),
    'R1K_1': ('1k 1%', 'R0603', 'RC0603FR-071KL', 'YAGEO', 'C22548'),
    'R10M_1': ('10M 1%', 'R0603', 'RC0603FR-0710ML', 'YAGEO', 'C114606'),
    'R1M_1': ('1M 1%', 'R0603', 'RC0603FR-071ML', 'YAGEO', 'C105578'),
    'R100_1': ('100 1%', 'R0603', 'RC0603FR-07100RL', 'YAGEO', 'C105588'),
    'R4K7_1': ('4.7k 1%', 'R0603', 'RC0603FR-074K7L', 'YAGEO', 'C99782'),
    'R22K1_1': ('22.1k 1%', 'R0603', 'RC0603FR-0722K1L', 'YAGEO', 'C137768'),
    'R1R2_1': ('1.2 1%', 'R0603', 'RC0603FR-071R2L', 'YAGEO', 'C137771'),
    'R2R2_FUSE': ('2.2 5% fusible', 'R1206', 'FRC32C2B2R2JTP', 'Kamaya Electric', 'C4148360'),
    'R499_1210': ('499 1% 1210', 'R1210', 'AC1210FR-07499RL', 'YAGEO', 'C230259'),
    # A17 (#39): A15 CLIP corner needs 0.1 % 25 ppm/K for the half divider (project/a2/A15-NOTES.md).
    'R100K_01': ('100k 0.1%', 'R0603', 'RT0603BRD07100KL', 'YAGEO', 'C122538'),
    # A18 (#40): A15 gain row needs 101k 0.1 % 25 ppm/K terminations; no stocked 0603 part, so 0805.
    'R101K_01': ('101k 0.1%', 'R0805', 'RT0805BRD07101KL', 'YAGEO', 'C7302896'),
    # A20 (#55): soft-start gate network (A15 'retuned' values, hardware/shared/sim/a15.py NETWORKS).
    'R220K_1': ('220k 1%', 'R0603', 'RC0603FR-07220KL', 'YAGEO', 'C123420'),
    'C470N_X7R': ('470n 50V X7R', 'C0603', 'CC0603KRX7R9BB474', 'YAGEO', 'C513577'),
    'C10N_X7R': ('10n 50V X7R', 'C0603', 'CL10B103KB8NNNC', 'Samsung Electro-Mechanics', 'C1589'),
    # A22 (#57): A21 (#56) replacement for Murata GRM188R71H104KA93D C77055 (planned discontinuation); same 0603 land.
    'C100N': ('100n 50V X7R', 'C0603', 'CC0603KRX7R9BB104', 'YAGEO', 'C14663'),
    'C1U': ('1u 50V X5R', 'C0603', 'CL10A105KB8NNNC', 'Samsung Electro-Mechanics', 'C15849'),
    'C4U7': ('4.7u 50V X7R', 'C1206', 'CL31B475KBHNNNE', 'Samsung Electro-Mechanics', 'C51205'),
    'C10U': ('10u 50V X5R', 'C1206', 'CL31A106KBHNNNE', 'Samsung Electro-Mechanics', 'C13585'),
    # BOM review 2026-12-21: Samsung CL10C102JB8NNNC C163508 replaces KEMET C0603C102J5GACTU C2181873 (JLCPCB minimum
    # purchase 179); same 1 nF 50 V C0G +/-5 % rows and 0603 land.
    'C1N_C0G': ('1n 50V C0G', 'C0603', 'CL10C102JB8NNNC', 'Samsung Electro-Mechanics', 'C163508'),
    'C10P_C0G': ('10p 50V C0G', 'C0603', 'CC0603JRNPO9BN100', 'YAGEO', 'C106245'),
    'C22P_C0G': ('22p 50V C0G', 'C0603', 'CC0603JRNPO9BN220', 'YAGEO', 'C105620'),
    'SS14': ('SS14', 'SMA', 'SS14-E3/61T', 'Vishay', 'C47460'),
}

# Matched thin-film arrays: one package per critical ratio group (A2 0.05% opposing elements).
NETWORKS = {
    'RN10K_P': ('10k 0.05% x2', 'RA0606', 'ACASN1002U1002P1AT', 'Vishay Beyschlag', 'C1731904', 'R_Pack02_Split',
                ((1, '1', '4'), (2, '2', '3'))),
    'RN100K_P': ('100k 0.05% x4', 'RA0612', 'ACASA1003U1003P1AT', 'Vishay Beyschlag', 'C1731054', 'R_Pack04_Split',
                 ((1, '1', '8'), (2, '2', '7'), (3, '3', '6'), (4, '4', '5'))),
}

_ord: dict[str, int] = {}
_parts: list[Part] = []
_slot = [0]
# Resistive elements in creation order (discrete R or one array unit); loaded.py maps its
# fixed reduction onto this order instead of on reference numbers.
SLOTS: list[tuple[str, str, str]] = []
COLS, DX, DY, X0, Y0 = 16, 45.72, 33.02, 30.48, 30.48


def _place():
    n = _slot[0]
    _slot[0] += 1
    return X0 + (n % COLS) * DX, Y0 + (n // COLS) * DY


def _next(prefix: str) -> int:
    _ord[prefix] = _ord.get(prefix, 0) + 1
    return _ord[prefix]


# LCSC codes read from the supplier listing for the semiconductor and electromechanical
# owner records; MPNs absent here have no verified listing yet.
LCSC_BY_MPN = {
    'OPA4197IPWR': 'C2057327', 'LM393BIPWR': 'C2869777', 'REF5050AIDGKR': 'C194571',
    'TMUX7412FRRPR': 'C2982617', 'APG1005SEC/E-T': 'C5360599', 'PTV09A-4225F-B103': 'C5440403',
    'PZ254V-12-10P': 'C492422', 'BAV199-7-F': 'C155248', 'AO3401A': 'C15127', 'AO3400A': 'C20917',
}


def _attrs(role, mpn='', mfr='', lcsc='', **extra):
    lcsc = lcsc or LCSC_BY_MPN.get(mpn, '')
    return {'MPN': mpn, 'Manufacturer': mfr, 'LCSC': lcsc, 'Role': role, **extra}


def passive(kind: str, a: str, b: str, role: str) -> str:
    value, fp, mpn, mfr, lcsc = PARTS[kind]
    prefix = 'C' if kind.startswith('C') else 'R'
    n = _next(prefix)
    x, y = _place()
    _parts.append(Part(f'{prefix}{n}', f'{LIB}:{"C" if prefix == "C" else "R"}', prefix, n, 1, x, y,
                       {'1': a, '2': b}, value, FP[fp], attributes=_attrs(role, mpn, mfr, lcsc, Part=kind)))
    if prefix == 'R':
        SLOTS.append((f'R{n}', a, b))
    return f'{prefix}{n}'


def network(kind: str, elements: list[tuple[str, str]], role: str) -> str:
    """One matched array; element i spans the i-th (a, b) pair on its datasheet pin pair."""
    value, fp, mpn, mfr, lcsc, symbol, pins = NETWORKS[kind]
    if len(elements) != len(pins):
        raise ValueError(f'{kind}: every array element must be assigned')
    n = _next('RN')
    for (unit, pa, pb), (a, b) in zip(pins, elements):
        x, y = _place()
        _parts.append(Part(f'RN{n}.{unit}', f'{LIB}:{symbol}', 'RN', n, unit, x, y, {pa: a, pb: b}, value, FP[fp],
                           attributes=_attrs(role, mpn, mfr, lcsc, Part=kind)))
        SLOTS.append((f'RN{n}', a, b))
    return f'RN{n}'


def diode(sym: str, k: str, a: str, role: str, fp: str, mpn: str, mfr: str, value: str = '', lcsc: str = '') -> str:
    n = _next('D')
    x, y = _place()
    pins = {'1': k, '2': a}
    _parts.append(Part(f'D{n}', f'{LIB}:{sym}', 'D', n, 1, x, y, pins, value or mpn, fp, attributes=_attrs(role, mpn, mfr, lcsc)))
    return f'D{n}'


def ic(prefix, symbol, units: dict[int, dict[str, str | None]], role, mpn, mfr, fp):
    n = _next(prefix)
    keys = []
    for unit, pins in units.items():
        x, y = _place()
        key = f'{prefix}{n}.{unit}' if len(units) > 1 else f'{prefix}{n}'
        _parts.append(Part(key, f'{LIB}:{symbol}', prefix, n, unit, x, y, pins, mpn, fp, attributes=_attrs(role, mpn, mfr)))
        keys.append(key)
    return f'{prefix}{n}'


def single(prefix, symbol, pins, role, value, fp, mpn='', mfr='', in_bom=True, on_board=True, **extra):
    n = _next(prefix)
    x, y = _place()
    _parts.append(Part(f'{prefix}{n}', f'{LIB}:{symbol}', prefix, n, 1, x, y, pins, value, fp,
                       attributes=_attrs(role, mpn, mfr, **extra), in_bom=in_bom, on_board=on_board))
    return f'{prefix}{n}'


def opamp(out, inv, non):
    return (out, inv, non)


def quad(a, b, c, d):
    """OPA4197IPWR units 1-4 (A-D) and power unit 5; pins per TI SBOS737 TSSOP-14."""
    pins = {1: (1, 2, 3), 2: (7, 6, 5), 3: (8, 9, 10), 4: (14, 13, 12)}
    units = {}
    for u, (o, i, p) in pins.items():
        out, inv, non = (a, b, c, d)[u - 1]
        units[u] = {str(o): out, str(i): inv, str(p): non}
    units[5] = {'4': 'VCC', '11': 'VEE'}
    return units


def build() -> Family:
    _ord.clear(); _parts.clear(); _slot[0] = 0; SLOTS.clear()
    # Panel interface (A2 CORE.md port contract). Tip-normal contacts stay open: no normals.
    for net, role in (('IN_TIP', 'J1 IN'), ('OFFSET_TIP', 'J2 OFFSET CV'), ('OUT_TIP', 'J3 OUT')):
        single('J', 'PJ301CM', {'T': net, 'S': 'AGND', 'TN': None}, role, 'PJ301CM', f'{LIB}:Jack_3.5mm_HOAUC_PJ301CM', 'HYCW-PJ301CM-146B', 'HOAUC', lcsc='C56407603')
    # Doepfer A-100 10-pin bus: pins 1-2 -12 V (red stripe), 3-8 GND, 9-10 +12 V.
    single('J', 'Conn_02x05_Odd_Even', {'1': 'NEG_RAW', '2': 'NEG_RAW', **{str(n): 'AGND' for n in range(3, 9)}, '9': 'POS_RAW', '10': 'POS_RAW'},
           'J4 POWER, Eurorack 10-pin: 1-2 NEG_RAW / 3-8 AGND / 9-10 POS_RAW', 'PZ254V-12-10P', FP['HDR2x5'], 'PZ254V-12-10P', 'XFCN')
    # Pot mounting tabs 4/5 are mechanical only.
    single('RV', 'PTV09A-4225F-B103', {'1': 'AGND', '2': 'ATTEN_W', '3': 'IN_BUFFER', '4': None, '5': None}, 'RV1 ATTEN +/-', 'B103', f'{LIB}:PTV09A-4020F', 'PTV09A-4225F-B103', 'Bourns')
    single('RV', 'PTV09A-4225F-B103', {'1': 'REFN5', '2': 'MANUAL_W', '3': 'REF5', '4': None, '5': None}, 'RV2 OFFSET', 'B103', f'{LIB}:PTV09A-4020F', 'PTV09A-4225F-B103', 'Bourns')

    # Supply entry: series Schottky per rail, soft-start FET (appended below, A20), then fusible element and bulk.
    v, fp, mpn, mfr, lcsc = PARTS['SS14']
    diode('D_Schottky', 'POS_D', 'POS_RAW', 'positive rail polarity', FP[fp], mpn, mfr, v, lcsc)
    diode('D_Schottky', 'NEG_RAW', 'NEG_D', 'negative rail polarity', FP[fp], mpn, mfr, v, lcsc)
    passive('R2R2_FUSE', 'POS_SOFT', 'VCC', 'positive rail fusible series')
    passive('R2R2_FUSE', 'NEG_SOFT', 'VEE', 'negative rail fusible series')
    passive('C10U', 'VCC', 'AGND', 'VCC bulk')
    passive('C10U', 'AGND', 'VEE', 'VEE bulk')
    for net in ('VCC', 'VEE', 'AGND'):
        single('#FLG', 'PWR_FLAG', {'1': net}, f'{net} ERC power flag', 'PWR_FLAG', '', in_bom=False, on_board=False)

    # Quads: U1 inputs and references, U2 transfer, U3 output and lights; U4 CLIP.
    ic('U', 'OPA4197IPWR', quad(('IN_BUFFER', 'IN_BUFFER', 'IN_CLAMP'), ('OFFSET_BUFFER', 'OFFSET_BUFFER', 'CV_CLAMP'),
                               ('REF5', 'REF5', 'REF_OUT'), ('REFN5', 'REF_INV', 'AGND')),
       'input buffers and +/-5 V references', 'OPA4197IPWR', 'Texas Instruments', f'{LIB}:TSSOP-14_4.4x5mm_P0.65mm')
    ic('U', 'OPA4197IPWR', quad(('ATTEN_OUT', 'ATTEN_SJ', 'ATTEN_G'), ('MANUAL_OFFSET', 'MANUAL_OFFSET', 'MANUAL_G'),
                               ('SUM_NEG', 'SUM_SJ', 'AGND'), ('OUT_INTERNAL', 'INV_SJ', 'AGND')),
       'attenuverter, manual buffer, summer, sign restore', 'OPA4197IPWR', 'Texas Instruments', f'{LIB}:TSSOP-14_4.4x5mm_P0.65mm')
    ic('U', 'OPA4197IPWR', quad(('OUT_AMP', 'OUT_FB', 'OUT_INTERNAL'), ('LIN_DRV', 'LIN_SNS', 'LIN_HALF'),
                               ('LCV_DRV', 'LCV_SNS', 'LCV_HALF'), ('LOUT_DRV', 'LOUT_SNS', 'LOUT_HALF')),
       'output driver and magnitude lights', 'OPA4197IPWR', 'Texas Instruments', f'{LIB}:TSSOP-14_4.4x5mm_P0.65mm')
    ic('U', 'LM393BIPWR', {1: {'1': 'CLIP_N', '2': 'CLIP_HALF', '3': 'REF5'}, 2: {'7': 'CLIP_N', '6': 'REFN5', '5': 'CLIP_HALF'},
                           3: {'4': 'VEE', '8': 'VCC'}},
       'CLIP window comparator', 'LM393BIPWR', 'Texas Instruments', f'{LIB}:TSSOP-8_4.4x3mm_P0.65mm')

    # Input fault switch: S protected at the jacks, D toward the circuit.
    ic('U', 'TMUX7412FRRPR', {1: {'1': 'IN_TIP', '15': 'SW_EN', '16': 'IN_PROT'},
                              2: {'12': 'OFFSET_TIP', '14': 'SW_EN', '13': 'CV_PROT'},
                              3: {'9': 'OUT_TIP', '7': 'SW_EN', '8': 'OUT_DRV'},
                              4: {'4': 'OUT_TIP', '6': 'SW_EN', '5': 'OUT_SENSE'},
                              5: {'11': 'VCC', '2': 'VEE', '3': 'AGND', '10': 'FAULT_N', '17': 'AGND'}},
       'jack fault protection', 'TMUX7412FRRPR', 'Texas Instruments', f'{LIB}:TI_RRP0016A')
    passive('R10K_1', 'VCC', 'SW_EN', 'switch enable feed')
    passive('R100K_1', 'SW_EN', 'AGND', 'switch enable pull-down')
    passive('R1K_1', 'FAULT_N', 'REF5', 'fault flag pull-up to 5 V')

    # Standalone +5 V reference and buffered +/-5 V.
    ic('U', 'REF5050AIDGKR', {1: {'1': None, '2': 'VCC', '3': None, '4': 'AGND', '5': 'REF_NR', '6': 'REF_RAW', '7': None, '8': None}},
       'REF5 source', 'REF5050AIDGKR', 'Texas Instruments', f'{LIB}:MSOP-8_3x3mm_P0.65mm')
    passive('C4U7', 'VCC', 'AGND', 'reference input')
    passive('C1U', 'REF_NR', 'AGND', 'reference noise reduction')
    passive('R1R2_1', 'REF_RAW', 'REF_OUT', 'reference output damping')
    passive('C10U', 'REF_OUT', 'AGND', 'reference output')

    network('RN10K_P', [('REF5', 'REF_INV'), ('REF_INV', 'REFN5')], 'REFN5 inverter input and feedback')

    for prot, clamp, role in (('IN_PROT', 'IN_CLAMP', 'IN'), ('CV_PROT', 'CV_CLAMP', 'OFFSET CV')):
        passive('R101K_01', prot, 'AGND', f'{role} input termination')
        passive('R1K_1', prot, clamp, f'{role} clamp series')
        single('D', 'BAV199-7-F', {'1': 'VEE', '2': 'VCC', '3': clamp}, f'{role} rail clamp', 'BAV199-7-F', f'{LIB}:SOT-23', 'BAV199-7-F', 'Diodes Incorporated')

    passive('R1K_1', 'ATTEN_W', 'ATTEN_G', 'ATTEN wiper guard series')
    passive('R10M_1', 'ATTEN_G', 'AGND', 'ATTEN wiper loss bias')
    passive('R1K_1', 'MANUAL_W', 'MANUAL_G', 'OFFSET wiper guard series')
    passive('R10M_1', 'MANUAL_G', 'AGND', 'OFFSET wiper loss bias')
    # Each ratio pair shares one array: attenuverter and sign restore, then the summer.
    network('RN100K_P', [('IN_BUFFER', 'ATTEN_SJ'), ('ATTEN_SJ', 'ATTEN_OUT'), ('SUM_NEG', 'INV_SJ'), ('INV_SJ', 'OUT_INTERNAL')],
            'attenuverter input/feedback and sign restore input/feedback')
    network('RN100K_P', [('ATTEN_OUT', 'SUM_SJ'), ('MANUAL_OFFSET', 'SUM_SJ'), ('OFFSET_BUFFER', 'SUM_SJ'), ('SUM_SJ', 'SUM_NEG')],
            'summer ATTEN, manual and CV inputs and feedback')
    transfer = [('IN_BUFFER', 'ATTEN_SJ'), ('ATTEN_SJ', 'ATTEN_OUT'), ('ATTEN_OUT', 'SUM_SJ'), ('MANUAL_OFFSET', 'SUM_SJ'),
                ('OFFSET_BUFFER', 'SUM_SJ'), ('SUM_SJ', 'SUM_NEG'), ('SUM_NEG', 'INV_SJ'), ('INV_SJ', 'OUT_INTERNAL')]
    SLOTS[-8:] = sorted(SLOTS[-8:], key=lambda e: transfer.index(e[1:]))

    passive('R499_1210', 'OUT_AMP', 'OUT_MID', 'output isolation 1')
    passive('R499_1210', 'OUT_MID', 'OUT_DRV', 'output isolation 2')
    passive('R100_1', 'OUT_SENSE', 'OUT_FB', 'output Kelvin sense series')
    passive('R1M_1', 'OUT_AMP', 'OUT_FB', 'local feedback on sense loss')
    passive('C1N_C0G', 'OUT_AMP', 'OUT_FB', 'output loop compensation')

    # Magnitude lights: halved signal, diode bridge in feedback, LED across the bridge.
    for tag, src, role in (('LIN', 'IN_BUFFER', 'IN'), ('LCV', 'OFFSET_BUFFER', 'OFFSET CV'), ('LOUT', 'OUT_INTERNAL', 'OUT')):
        passive('R100K_1', src, f'{tag}_HALF', f'{role} light divider top')
        passive('R100K_1', f'{tag}_HALF', 'AGND', f'{role} light divider bottom')
        passive('R4K7_1', f'{tag}_SNS', 'AGND', f'{role} light current sense')
        for k, a in ((f'{tag}_P', f'{tag}_DRV'), (f'{tag}_P', f'{tag}_SNS'), (f'{tag}_DRV', f'{tag}_N'), (f'{tag}_SNS', f'{tag}_N')):
            diode('1N4148W-7-F', k, a, f'{role} light bridge', f'{LIB}:SOD-123', '1N4148W-7-F', 'Diodes Incorporated', lcsc='C83528')
        diode('XL-1005UWC', f'{tag}_N', f'{tag}_P', f'{role} magnitude light', f'{LIB}:LED0402-XL-1005UWC', 'XL-1005UWC', 'XINGLIGHT', lcsc='C20613596')

    passive('R100K_01', 'OUT_INTERNAL', 'CLIP_HALF', 'clip divider top')
    passive('R100K_01', 'CLIP_HALF', 'AGND', 'clip divider bottom')
    passive('R22K1_1', 'VCC', 'CLIP_A', 'CLIP light feed')
    diode('APG1005SEC-E-T', 'CLIP_N', 'CLIP_A', 'CLIP light', f'{LIB}:LED0402-Kingbright-Red', 'APG1005SEC/E-T', 'Kingbright')

    # Local decoupling: 100 nF per IC supply pin, 1 uF per quad rail.
    for u in ('U1', 'U2', 'U3'):
        passive('C100N', 'VCC', 'AGND', f'{u} VCC decoupling')
        passive('C100N', 'AGND', 'VEE', f'{u} VEE decoupling')
        passive('C1U', 'VCC', 'AGND', f'{u} VCC local')
        passive('C1U', 'AGND', 'VEE', f'{u} VEE local')
    for u in ('U4', 'U5'):
        passive('C100N', 'VCC', 'AGND', f'{u} VCC decoupling')
        passive('C100N', 'AGND', 'VEE', f'{u} VEE decoupling')

    # Feedback compensation from the schematic-derived loop analysis (hardware/shared/sim).
    passive('C10P_C0G', 'ATTEN_SJ', 'ATTEN_OUT', 'attenuverter feedback compensation')
    passive('C10P_C0G', 'SUM_SJ', 'SUM_NEG', 'summer feedback compensation')
    passive('C10P_C0G', 'INV_SJ', 'OUT_INTERNAL', 'sign restore feedback compensation')
    passive('C22P_C0G', 'REF_INV', 'REFN5', 'REFN5 inverter feedback compensation')

    # A20 (#55): gate-RC/Miller soft-start after each SS14, so C x dV/dt bounds the inrush at any J4 rise.
    # Appended last so every earlier reference designator stays put. Per rail: 470 nF G-S holds the gate at the J4
    # edge (12.6 V x 10 nF / 480 nF = 0.26 V, below the 0.5 V minimum |VGS(th)|), 220 kOhm G-AGND pulls it on,
    # 220 kOhm G-S sets |VGS| about 6.3 V (VGS limit +-12 V), 10 nF + 10 kOhm G-D sets the drain dV/dt.
    for pol, (q, sym, src, drn, g, m) in (('positive', ('AO3401A', 'AO3401A', 'POS_D', 'POS_SOFT', 'SS_GP', 'SS_MP')),
                                          ('negative', ('AO3400A', 'AO3400A', 'NEG_D', 'NEG_SOFT', 'SS_GN', 'SS_MN'))):
        single('Q', sym, {'1': g, '2': src, '3': drn}, f'{pol} rail soft-start pass FET', q, FP['SOT23'], q,
               'Alpha & Omega Semiconductor')
        passive('C470N_X7R', g, src, f'{pol} soft-start gate-source hold')
        passive('C10N_X7R', g, m, f'{pol} soft-start gate-drain (Miller) ramp')
        passive('R10K_1', m, drn, f'{pol} soft-start Miller series')
        passive('R220K_1', g, 'AGND', f'{pol} soft-start gate pull-on')
        passive('R220K_1', g, src, f'{pol} soft-start gate-source divider')

    for net in ('VCC', 'VEE', 'AGND', 'REF5', 'REFN5', 'OUT_INTERNAL'):
        single('TP', 'TestPoint', {'1': net}, f'{net} test pad', net, FP['TP'], in_bom=False)

    return Family('ao', tuple(_parts), paper='A1')


INSTANCE = Instance('ao', 'AO', 0)
