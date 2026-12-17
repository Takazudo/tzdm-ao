"""Bench runners: supply entry, reference and signal benches, with batched transient DC.

DC values are taken from transients, never from `op` alone: with the OPAx197 vendor model ngspice's
operating point can converge to a wrong state (tens of mV in a three-stage chain) that the transient
then relaxes away. Every batch starts from the operating point at zero stimulus and steps through
vectors with linear ramps; each vector is held and the last part of the hold is averaged.
"""
from __future__ import annotations

import math
import re
from dataclasses import replace
from pathlib import Path

import bench
import circuit
from circuit import Cond

RAMP = 500e-6  # slow linear transitions between vectors keep the step count low (settling checked in README)


def pwl(points):
    return 'PWL(' + ' '.join(f'{t:.9g} {v:.9g}' for t, v in points) + ')'


def seq_pwl(values, hold, start=0.0, first=None):
    """Piecewise-linear sequence: value i is held on [i*hold+RAMP, (i+1)*hold]."""
    pts = [(0.0, first if first is not None else start)]
    prev = pts[0][1]
    for i, v in enumerate(values):
        t0 = i * hold
        pts.append((t0 + 1e-9 if i == 0 else t0, prev))
        pts.append((t0 + RAMP, v))
        prev = v
    pts.append((len(values) * hold, prev))
    # drop duplicate times
    out = []
    for t, v in pts:
        if out and t <= out[-1][0]:
            t = out[-1][0] + 1e-12
        out.append((t, v))
    return pwl(out)


class Model:
    def __init__(self, elems):
        self.elems = elems
        self.sig = bench.signal(elems)
        self.ref = bench.reference(elems)
        self.sup = bench.supply(elems)
        self.sig_dc = bench.signal_dc(elems)
        self.sig_nocmp = bench.signal_nocmp(elems)
        self.sig_clip = bench.signal_clip(elems)


def parse_wrdata(text, names):
    rows = []
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        try:
            vals = [float(x) for x in parts]
        except ValueError:
            continue
        # wrdata writes "time value" pairs per vector
        rows.append([vals[0]] + vals[1::2])
    return rows


def window_means(rows, hold, n, frac=0.25):
    """Time-weighted mean of each column over the last `frac` of every hold window."""
    import bisect
    times = [r[0] for r in rows]
    res = []
    for i in range(n):
        t1 = (i + 1) * hold
        t0 = t1 - frac * hold
        lo = bisect.bisect_left(times, t0)
        hi = bisect.bisect_right(times, t1 + 1e-12)
        seg = rows[lo:hi]
        if len(seg) < 2:
            res.append(None)
            continue
        acc = [0.0] * (len(seg[0]) - 1)
        tot = 0.0
        for p, q in zip(seg, seg[1:]):
            dt = q[0] - p[0]
            tot += dt
            for k in range(len(acc)):
                acc[k] += (p[k + 1] + q[k + 1]) / 2 * dt
        res.append([x / tot for x in acc])
    return res


def signal_sequence(m: Model, c: Cond, vectors, probes, hold=2e-3, frac=0.25, keep=None, rails=None, refs=None,
                    variant='dc', tmax=None):
    """vectors: list of dicts with v_in, v_cv, a, b. Returns list of {probe: mean}.

    rails=(vcc, vee_magnitude), refs=(ref5, refn5) are the fixture values at the cut nets.
    """
    vcc, vee = rails
    r5, rn5 = refs
    n = len(vectors)
    seqs = {k: [v[k] for v in vectors] for k in ('v_in', 'v_cv', 'a', 'b')}
    cc = replace(c, v_in=0.0, v_cv=0.0, a=0.5, b=0.5,
                 src={**c.src, 'J1': seq_pwl(seqs['v_in'], hold), 'J2': seq_pwl(seqs['v_cv'], hold)},
                 pot_ctl={'RV1': seq_pwl(seqs['a'], hold, first=0.5), 'RV2': seq_pwl(seqs['b'], hold, first=0.5)},
                 extra=c.extra + [f'VCCB vcc 0 DC {vcc:.9g}', f'VEEB 0 vee DC {vee:.9g}',
                                  f'VR5B ref5 0 DC {r5:.9g}', f'VRN5B refn5 0 DC {rn5:.9g}'])
    tstop = n * hold
    names = list(probes)
    # Bridge drivers slew open-loop through the diode dead zone; they need a short maximum step.
    if tmax is None:
        tmax = hold / 20 if variant == 'dc' else 2e-6
    an = (f'.control\ntran {min(hold / 200, tmax):.6g} {tstop:.9g} 0 {tmax:.6g}\n'
          f'wrdata out.dat {" ".join(names)}\n.endc')
    elems = {'dc': m.sig_dc, 'lamps': m.sig_nocmp, 'full': m.sig, 'clip': m.sig_clip}[variant]
    try:
        out, files = circuit.run(circuit.deck(elems, cc, an), keep=keep)
    except RuntimeError as e:
        if 'Timestep too small' not in str(e) or tmax <= 2e-6:
            raise
        # Saturating vectors (|ideal| > 10 V) drive the TMUX ESD diodes hard; a 2 us step cap converges.
        an = an.replace(f'0 {tmax:.6g}\n', '0 2e-06\n', 1)
        circuit.note_retry('tmax=2e-6', an)
        out, files = circuit.run(circuit.deck(elems, cc, an), keep=keep)
    rows = parse_wrdata(files['out.dat'], names)
    means = window_means(rows, hold, n, frac)
    return [dict(zip(names, x)) if x else None for x in means]


def reference_dc(m: Model, c: Cond, vcc, vee, ff_ohm=1e9, settle=0.4, keep=None):
    """REF5050 vendor bench with ideal VCC/VEE; starts from the model's DC (off) state and runs until settled."""
    cc = replace(c, extra=c.extra + [f'VCCB vcc 0 DC {vcc:.9g}', f'VEEB 0 vee DC {vee:.9g}',
                                     f'RFFX fault_n 0 {ff_ohm:.6g}'])
    # gmin 1e-11 makes the REF5050 macromodel's operating point land in its powered state (default gmin finds
    # the unpowered latch and then needs ~1000x longer to start up); the settled values are unaffected.
    an = (f'.options gmin=1e-11\n.control\ntran 100u {settle:.6g} 0 1m\n'
          f'meas tran r5 avg v(ref5) from={settle * 0.9:.6g} to={settle:.6g}\n'
          f'meas tran rn5 avg v(refn5) from={settle * 0.9:.6g} to={settle:.6g}\n'
          f'meas tran icc avg i(vccb) from={settle * 0.9:.6g} to={settle:.6g}\n'
          f'meas tran iee avg i(veeb) from={settle * 0.9:.6g} to={settle:.6g}\n.endc')
    out, _ = circuit.run(circuit.deck(m.ref, cc, an), keep=keep)
    return meas(out)


START_V = 3.0  # REF5050 macromodel aborts below ~1.7 V input in ngspice 42; ramps start here (below its 5.2 V minimum)


def reference_startup(m: Model, c: Cond, vcc, vee, seq='sym', ramp=1e-3, delay=50e-3, stop=0.25, ff_ohm=1e9):
    """Ramp the rails (VCC from START_V, VEE from 0) symmetric or one rail `delay` later; returns the time both
    references enter and stay within 12 mV, and the extreme excursions."""
    dp = delay if seq == 'neg_first' else 0.0
    dn = delay if seq == 'pos_first' else 0.0
    p = pwl([(0, START_V)] + ([(dp, START_V)] if dp else []) + [(dp + ramp, vcc)])
    n = pwl([(0, 0.0)] + ([(dn, 0.0)] if dn else []) + [(dn + ramp, vee)])
    cc = replace(c, extra=c.extra + [f'VCCB vcc 0 {p}', f'VEEB 0 vee {n}', f'RFFX fault_n 0 {ff_ohm:.6g}'])
    # Cold start: NR, output and raw-output capacitors discharged (the 3 V operating point would otherwise
    # pre-charge NR and hide the slow NR-filter start).
    an = (f'.options gmin=1e-11\n.ic v(ref_nr)=0 v(ref_out)=0 v(ref_raw)=0\n.control\ntran 10u {stop:.6g} 0 100u\n'
          'wrdata st.dat v(ref5) v(refn5) i(vccb) i(veeb)\n.endc')
    out, files = circuit.run(circuit.deck(m.ref, cc, an))
    rows = parse_wrdata(files['st.dat'], None)
    t5, tn = 5.0 + c.ref_err, -(5.0 + c.ref_err)
    t_in = 0.0
    for r in rows:
        if abs(r[1] - t5) > 12e-3 or abs(r[2] - tn) > 12e-3:
            t_in = None
        elif t_in is None:
            t_in = r[0]
    return {'t_within_12mV_s': (t_in - max(dp, dn)) if t_in is not None else None, 'ref5_max_V': max(r[1] for r in rows),
            'ref5_min_V': min(r[1] for r in rows), 'refn5_min_V': min(r[2] for r in rows),
            'refn5_max_V': max(r[2] for r in rows), 'inrush_vcc_A': max(-r[3] for r in rows),
            'inrush_vee_A': max(-r[4] for r in rows), '_rows': rows}


def supply_dc(m: Model, c: Cond, icc, iee):
    """Rails after J4, SS14 and the fusible element at given DC load currents (A, both positive)."""
    cc = replace(c, extra=c.extra + [f'ILP vcc 0 DC {icc:.9g}', f'ILN 0 vee DC {iee:.9g}'])
    an = '.control\nop\necho BEGIN x\nprint v(vcc) v(vee)\necho END\n.endc'
    out, _ = circuit.run(circuit.deck(m.sup, cc, an))
    r = circuit.parse_prints(out)['x']
    return r['v(vcc)'], -r['v(vee)']


MEAS = re.compile(r'^(\w+)\s+=\s+([-+0-9.eE]+)')


def meas(out):
    res = {}
    for line in out.splitlines():
        m = MEAS.match(line.strip())
        if m:
            res[m.group(1).lower()] = float(m.group(2))
    return res
