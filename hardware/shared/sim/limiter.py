"""Inrush-limiter feasibility study on the derived supply bench (REPORT only; nothing here is a part selection).

Budget (project/a2/CORE.md, LIMITS.md): each rail draws <= 40 mA steady and the entry may drop at most the SS14
allocation 0.45 V plus 40 mA x 2.2 ohm, so the low filtered rail stays at 11.4 - 0.45 - 0.088 = 10.862 V.
Three circuit-level limiters are evaluated against the 150 mA inrush limit at the J4 rise times of the inrush gate:

  series  larger series resistance in place of the 2.2 ohm fusible element (bisection for the smallest R that passes);
  softfet a P-channel (positive rail) / N-channel (negative rail) MOSFET after the SS14 with a gate RC and a
          gate-drain (Miller) capacitor that sets dV/dt, i.e. C_load x dV/dt <= 150 mA independent of the J4 rise;
  bjt     a two-transistor current limit needs a sense drop of VBE at the limit current, so its drop is reported
          analytically (no transistor is chosen).

MOSFETs are GENERIC level-1 models (|VTO| 2 V, KP 2 A/V^2, i.e. about 0.13 ohm at |VGS| 6 V) with lumped external
capacitors; they demonstrate the mechanism and its numbers, not a component.
"""
from __future__ import annotations

import math
from dataclasses import replace

import benches
import circuit
from circuit import Cond

BUDGET_V = 0.45 + 0.040 * 2.2
VBE_LIMIT = 0.6  # typical small-signal silicon VBE at the limit current; study assumption, no part chosen

SOFTFET = [
    '.model PSOFT PMOS (LEVEL=1 VTO=-2 KP=2 LAMBDA=0.01 CGSO=0 CGDO=0)',
    '.model NSOFT NMOS (LEVEL=1 VTO=2 KP=2 LAMBDA=0.01 CGSO=0 CGDO=0)',
    # Positive rail: source at the SS14 cathode, drain to the fusible element; gate held near the source by CGS at
    # the J4 edge, then pulled toward AGND by RG; CGD (with 10 kohm so the J4 edge cannot pass through it into the
    # load) sets the drain dV/dt; RGS sets |VGS| about 6 V when on.
    'MPS pos_l gp pos_d pos_d PSOFT',
    'CGSP gp pos_d 220n', 'CGDP gp mp 22n', 'RGDP mp pos_l 10k', 'RGP gp 0 100k', 'RGSP gp pos_d 100k',
    'MNS neg_l gn neg_d neg_d NSOFT',
    'CGSN gn neg_d 220n', 'CGDN gn mn 22n', 'RGDN mn neg_l 10k', 'RGN gn 0 100k', 'RGSN gn neg_d 100k',
]


def _with_limiter(elems):
    """Supply elements with the fusible element moved behind a new node (pos_l / neg_l) for the soft-start FET."""
    out = []
    for e in elems:
        if e[0] == 'R' and e[5] == 'fusible':
            a, b = e[2], e[3]
            a = {'pos_d': 'pos_l', 'neg_d': 'neg_l'}.get(a, a)
            b = {'pos_d': 'pos_l', 'neg_d': 'neg_l'}.get(b, b)
            e = (e[0], e[1], a, b, e[4], e[5])
        out.append(e)
    if sum(1 for e in out if e[0] == 'R' and e[5] == 'fusible' and {'pos_l', 'neg_l'} & {e[2], e[3]}) != 2:
        raise SystemExit('limiter study: expected one fusible element per rail after the SS14')
    return out


def case(elems, rise, kind, icc, iee, r_series=2.2):
    c = Cond(vp=12.6, vn=12.6, cap_model='max',
             rail_spec={'pos': benches.pwl([(0, 0), (rise, 12.6)]), 'neg': benches.pwl([(0, 0), (rise, 12.6)])},
             dev={e[1]: r_series / 2.2 - 1 for e in elems if e[0] == 'R' and e[5] == 'fusible'},
             extra=[f'BLP vcc 0 I={{{icc:.6g}*min(max(v(vcc)/11.6,0),1)}}',
                    f'BLN 0 vee I={{{iee:.6g}*min(max(-v(vee)/11.6,0),1)}}'])
    if kind == 'softfet':
        elems = _with_limiter(elems)
        c = replace(c, extra=c.extra + SOFTFET)
    an = (f'.control\ntran {rise / 100:.3g} 0.12 0 {max(rise / 50, 1e-7):.3g}\n'
          'meas tran ipmin min i(vpos)\nmeas tran inmin min i(vneg)\nmeas tran ipk max i(vpos)\nmeas tran ink max i(vneg)\n'
          'meas tran ip100 find i(vpos) at=0.1\nmeas tran vcc100 find v(vcc) at=0.1\nmeas tran vee100 find v(vee) at=0.1\n'
          'meas tran t95 when v(vcc)=10.9 cross=1\n.endc')
    out, _ = circuit.run(circuit.deck(elems, c, an))
    r = benches.meas(out)
    peak = max(abs(r['ipmin']), abs(r['inmin']), abs(r['ipk']), abs(r['ink']))
    return {'kind': kind, 'rise_s': rise, 'r_series_ohm': r_series, 'peak_A': peak, 'i_100ms_A': abs(r['ip100']),
            'vcc_100ms_V': r['vcc100'], 'vee_100ms_V': -r['vee100'], 't_vcc_10v9_s': r.get('t95'),
            'pass': int(peak <= 0.150)}


def steady_drop(elems, kind, r_series=2.2, i_load=0.040, vp=11.4):
    """Entry drop J4 -> VCC at the 40 mA steady limit (DC operating point, 50 C, fusible at +5 %)."""
    c = Cond(vp=vp, vn=vp, temp=50, dev={e[1]: r_series * 1.05 / 2.2 - 1 for e in elems if e[0] == 'R' and e[5] == 'fusible'},
             extra=[f'ILP vcc 0 DC {i_load}', f'ILN 0 vee DC {i_load}'])
    if kind == 'softfet':
        elems = _with_limiter(elems)
        c = replace(c, extra=c.extra + SOFTFET)
    an = '.control\nop\necho BEGIN x\nprint v(vcc) v(vee)\necho END\n.endc'
    out, _ = circuit.run(circuit.deck(elems, c, an))
    x = circuit.parse_prints(out)['x']
    return max(vp - x['v(vcc)'], vp + x['v(vee)'])


def study(sup, rises, icc, iee, quick=False):
    rows = []
    base = steady_drop(sup, 'series')
    rows.append({'kind': 'present (SS14 + 2.2 ohm)', 'steady_drop_V': base, 'budget_V': BUDGET_V})
    for rise in rises:
        lo, hi = 2.2, 400.0
        if case(sup, rise, 'series', icc, iee, lo)['pass']:
            hi = lo
        else:
            for _ in range(4 if quick else 9):
                mid = math.sqrt(lo * hi)
                lo, hi = (lo, mid) if case(sup, rise, 'series', icc, iee, mid)['pass'] else (mid, hi)
        r = case(sup, rise, 'series', icc, iee, hi)
        r['steady_drop_V'] = steady_drop(sup, 'series', hi)
        r['budget_V'] = BUDGET_V
        rows.append(r)
    fet_drop = steady_drop(sup, 'softfet')
    for rise in rises:
        r = case(sup, rise, 'softfet', icc, iee)
        r['steady_drop_V'] = fet_drop
        r['budget_V'] = BUDGET_V
        rows.append(r)
    rs = VBE_LIMIT / 0.150
    rows.append({'kind': 'bjt (analytic)', 'r_series_ohm': rs, 'steady_drop_V': base + 0.040 * rs + 0.1,
                 'budget_V': BUDGET_V, 'note': f'sense {rs:.1f} ohm (VBE {VBE_LIMIT} V / 150 mA) plus ~0.1 V pass-transistor '
                 'saturation added to the present entry drop; base drive also comes out of the 40 mA budget'})
    return rows
