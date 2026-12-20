#!/usr/bin/env python3
"""Model-based SPICE verification of the AO channel against project/a2/LIMITS.md.

Usage:
  python3 hardware/shared/sim/run.py --out DIR [--jobs 2] [--quick] [--gates g1,g2] [--record]

--quick runs a reduced deterministic subset (minutes) for CI smoke; summaries then say QUICK.
--record copies summaries, worst vectors and compressed worst waveforms into hardware/shared/sim/results/.
Exit status: 0 when every gate that ran is PASS, 1 when any gate FAILs, 3 when vendor models are missing.
NOT RUN gates never count as PASS.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import itertools
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, replace
from multiprocessing import Pool
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import bench  # noqa: E402
import benches  # noqa: E402
import circuit  # noqa: E402
import netlist  # noqa: E402
from circuit import Cond  # noqa: E402
from models import fetch  # noqa: E402

REPO = HERE.parents[2]
R01 = REPO / 'project/reference/ao/r01'
SEED = 2102

# Matched-array elements by function (nets they join) and the sign that raises |OUT| for sign=+1: inputs low,
# feedbacks high; REFN5 inverter input low and feedback high. Names are resolved from the derived netlist.
RATIO_SIGNS = {('IN_BUFFER', 'ATTEN_SJ'): -1, ('ATTEN_SJ', 'ATTEN_OUT'): 1, ('ATTEN_OUT', 'SUM_SJ'): -1,
               ('MANUAL_OFFSET', 'SUM_SJ'): -1, ('OFFSET_BUFFER', 'SUM_SJ'): -1, ('SUM_SJ', 'SUM_NEG'): 1,
               ('SUM_NEG', 'INV_SJ'): -1, ('INV_SJ', 'OUT_INTERNAL'): 1, ('REF5', 'REF_INV'): -1, ('REF_INV', 'REFN5'): 1}
REF_PAIR = (('REF5', 'REF_INV'), ('REF_INV', 'REFN5'))
OPAS = [f'U{u}{s}' for u in (1, 2, 3) for s in 'ABCD']
LKS_MAX = 1.0  # BAV199_LEAK and BAS16_LEAK: 1 = data-sheet maximum leakage (models/fit.py)
# Fixed reference designators the gates probe; model() checks each against the derived netlist.
LED_NETS = {'D9': ('lin_p', 'lin_n'), 'D14': ('lcv_p', 'lcv_n'), 'D19': ('lout_p', 'lout_n'), 'D20': ('clip_a', 'clip_n')}

_MODEL = None


def model():
    global _MODEL
    if _MODEL is None:
        comps, digest = netlist.load_verified()
        _MODEL = benches.Model(netlist.classify(comps))
        _MODEL.digest = digest
        leds = {e[1]: (e[2], e[3]) for e in _MODEL.elems if e[0] == 'LED'}
        if any(leds.get(k) != v for k, v in LED_NETS.items()):
            raise SystemExit(f'LED probes moved: {leds}')
        arrays = {e[1] for e in _MODEL.elems if e[0] == 'R' and e[5] == 'array'}
        if arrays != {rname(*k) for k in RATIO_SIGNS}:
            raise SystemExit('matched-array elements differ from RATIO_SIGNS; review the ratio corner')
    return _MODEL


def rname(a, b):
    """The single resistive element between nets a and b in the derived netlist (fail closed)."""
    a, b = netlist.node(a), netlist.node(b)
    hits = [e[1] for e in _MODEL.elems if e[0] == 'R' and {e[2], e[3]} == {a, b}]
    if len(hits) != 1:
        raise SystemExit(f'expected one resistor between {a} and {b}, found {hits}')
    return hits[0]


def package(name):
    return name.rsplit('_', 1)[0]


# ---------------------------------------------------------------- stimuli

def stimuli():
    """R01 grid in supplied order (rows 0-134), seven frozen cases (135-141), +-9 V cases (142-143)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'grid.csv'
        subprocess.run([sys.executable, '-I', str(R01 / 'screen.py'), '--csv', str(path)], check=True,
                       capture_output=True)
        rows = list(csv.reader(path.open()))[1:]
    cases = [tuple(map(float, r[:5])) for r in rows]
    frozen = json.loads((R01 / 'linear-oracle.json').read_text())['runs']
    if len(cases) != 135 or len(frozen) != 7:
        raise SystemExit('unexpected stimulus count')
    cases += [tuple(map(float, f)) for f in frozen]
    cases += [(1.0, 5.0 * s, 0.0, 4.0 * s, 9.0 * s) for s in (-1, 1)]
    out = []
    for i, (g, x, mv, cv, ideal) in enumerate(cases):
        if abs(g * x + mv + cv - ideal) > 1e-12:
            raise SystemExit(f'stimulus {i} ideal mismatch')
        out.append({'id': i, 'g': g, 'in': x, 'manual': mv, 'cv': cv, 'ideal': ideal,
                    'v_in': x, 'v_cv': cv, 'a': (g + 1) / 2, 'b': (mv + 5) / 10})
    return out


# ---------------------------------------------------------------- conditions and fixtures

def cond_from(d):
    keys = {f.name for f in Cond.__dataclass_fields__.values()}
    return Cond(**{k: v for k, v in d.items() if k in keys})


def array_dev(signs, s):
    """Data-sheet corner for matched arrays: element i at s*sign*0.05 % (relative tolerance) and s*sign*5 ppm/K
    (tracking); the package common part at s*0.05 % and s*5 ppm/K, the most the absolute 0.1 % / 10 ppm/K allow
    with the element terms at their limits. signs: element name -> +-1."""
    dev, tcr = {}, {}
    for n, sg in signs.items():
        dev[n] = s * sg * circuit.ARRAY_REL + s * (circuit.ARRAY_ABS - circuit.ARRAY_REL)
        tcr[n] = s * sg * circuit.ARRAY_REL_TCR + s * (circuit.ARRAY_ABS_TCR - circuit.ARRAY_REL_TCR)
    return dev, tcr


def ratio_signs(pairs=None):
    model()
    return {rname(*k): v for k, v in RATIO_SIGNS.items() if pairs is None or k in pairs}


def corner(sign):
    """Opposing array-matching extrema that push |OUT| up (sign=+1) or down (sign=-1), tracking TCR in the same
    sense, all amplifier offsets at +-100 uV, maximum clamp and bridge-diode leakage. Study corner, not a bound."""
    dev, tcr = array_dev(ratio_signs(), sign)
    vos = {u: sign * circuit.OPA_VOS_MAX for u in OPAS}
    return {'dev': dev, 'tcr': tcr, 'vos': vos, 'lks': LKS_MAX, 'ilk_sw': sign * 2e-9}


def mc_draw(rng):
    """Uniform draws: per array package the element matching and tracking terms, then the package common terms
    inside what the absolute tolerance and TCR leave; every general 1 % resistor; amplifier offsets; pots; switch
    resistance and leakage; clamp leakage; REF5050 initial error."""
    m = model()
    dev, tcr = {}, {}
    signs = ratio_signs()
    for pkg in sorted({package(n) for n in signs}):
        names = sorted(n for n in signs if package(n) == pkg)
        d = {n: rng.uniform(-circuit.ARRAY_REL, circuit.ARRAY_REL) for n in names}
        t = {n: rng.uniform(-circuit.ARRAY_REL_TCR, circuit.ARRAY_REL_TCR) for n in names}
        mp = rng.uniform(-circuit.ARRAY_ABS - min(d.values()), circuit.ARRAY_ABS - max(d.values()))
        tp = rng.uniform(-circuit.ARRAY_ABS_TCR - min(t.values()), circuit.ARRAY_ABS_TCR - max(t.values()))
        for n in names:
            dev[n], tcr[n] = d[n] + mp, t[n] + tp
    for e in sorted((e for e in m.elems if e[0] == 'R' and e[5] in ('general', 'precision')), key=lambda e: e[1]):
        dev[e[1]] = rng.uniform(-circuit.TOL[e[5]], circuit.TOL[e[5]])
    return {'dev': dev, 'tcr': tcr, 'vos': {u: rng.uniform(-1e-4, 1e-4) for u in OPAS},
            'pot': {'RV1': rng.uniform(8e3, 12e3), 'RV2': rng.uniform(8e3, 12e3)},
            'ron': rng.uniform(8.3, 25.0), 'lks': rng.uniform(0.0, LKS_MAX), 'ilk_sw': rng.uniform(-2e-9, 2e-9),
            'ref_err': rng.uniform(-1, 1) * 5.0 * circuit.REF_ACC}


_RAILS: dict = {}
_REFS: dict = {}


def rails_for(vp, vn, temp, icc=13e-3, iee=12e-3):
    key = (vp, vn, temp, round(icc, 4), round(iee, 4))
    if key not in _RAILS:
        # Soft-start FETs at maximum |VGS(th)| (largest on-state drop); the difference to typical is well below 1 mV.
        _RAILS[key] = benches.supply_dc(model(), Cond(vp=vp, vn=vn, temp=temp, fet_vth='max'), icc, iee)
    return _RAILS[key]


def refs_for(c: Cond, vcc, vee, ff_ohm=1e9):
    key = ref_key(c, vcc, vee, ff_ohm)
    if key not in _REFS:
        r = benches.reference_dc(model(), c, vcc, vee, ff_ohm)
        _REFS[key] = (r['r5'], r['rn5'], r)
    return _REFS[key]


def ref_corner_err(sign, vp, vn, temp):
    """REF5050 correction that places its output at the data-sheet bound 5 V x (1 +- (0.05 % + 3 ppm/K x |T-25|)).

    The bound is absolute, so the vendor model's own nominal deviation (+2.4 mV at 25 C) is removed rather than
    stacked on top of the bound; the stacked value is reported separately by the reference gate."""
    vcc, vee = rails_for(vp, vn, temp)
    r5_model = refs_for(Cond(vp=vp, vn=vn, temp=temp), vcc, vee)[0]
    return 5.0 * (1 + sign * (circuit.REF_ACC + circuit.REF_DRIFT * abs(temp - 25))) - r5_model


def refs_analytic(c: Cond, vcc, vee, nominal=None):
    """MC reference values: the vendor REF bench at the nominal parts for this operating case, plus the exact
    ideal-amplifier propagation of the drawn REF error, U1C/U1D offsets and REFN5 array values (checked against the full
    bench for one draw in every run, see ref-analytic-check.csv)."""
    nom = replace(c, dev={}, tcr={}, vos={}, ref_err=0.0, pot={'RV2': 1e4})
    r5n, rn5n = nominal or refs_for(nom, vcc, vee)[:2]
    rin, rfb = (rname(*k) for k in REF_PAIR)
    rv = lambda cc, ref: circuit.r_value(('R', ref, '', '', 1e4, 'array'), cc)
    ratio_n = rv(nom, rfb) / rv(nom, rin)
    ratio = rv(c, rfb) / rv(c, rin)
    # MC ref_err is drawn as the deviation from 5.000 V (data-sheet bound), replacing the model's own deviation
    r5 = 5.0 + c.ref_err - c.vos.get('U1C', 0.0)
    rn5 = rn5n * (r5 / r5n) * (ratio / ratio_n) - (1 + ratio) * c.vos.get('U1D', 0.0)
    return r5, rn5


def ref_key(c: Cond, vcc, vee, ff_ohm=1e9):
    rin, rfb = (rname(*k) for k in REF_PAIR)
    return (round(vcc, 4), round(vee, 4), c.temp, json.dumps([c.dev.get(rin, 0), c.dev.get(rfb, 0),
            c.tcr.get(rin), c.tcr.get(rfb), c.vos.get('U1C', 0), c.vos.get('U1D', 0), c.ref_err,
            c.pot.get('RV2', 1e4)]), ff_ohm)


def ref_task(t):
    cd, vcc, vee = t
    r5, rn5, _ = refs_for(cond_from(cd), vcc, vee)
    return r5, rn5


def attach_refs(pool, jobs, analytic=False):
    """Solve every distinct REF bench once in the parent's pool and pass the values to the batch jobs."""
    tasks, keys = {}, []
    for j in jobs:
        c = cond_from(j['cond'])
        vcc, vee = rails_for(c.vp, c.vn, c.temp)
        if analytic:
            c = replace(c, dev={}, tcr={}, vos={}, ref_err=0.0, pot={'RV2': 1e4})
        k = ref_key(c, vcc, vee)
        keys.append(k)
        tasks.setdefault(k, (asdict(c), vcc, vee))
    res = dict(zip(tasks, pmap(pool, ref_task, list(tasks.values()))))
    for j, k in zip(jobs, keys):
        r5, rn5 = res[k]
        if analytic:
            c = cond_from(j['cond'])
            vcc, vee = rails_for(c.vp, c.vn, c.temp)
            r5, rn5 = refs_analytic(c, vcc, vee, nominal=(r5, rn5))
        j['refs'] = (r5, rn5)
    return jobs


# ---------------------------------------------------------------- DC batches

DC_PROBES = ['v(out_tip)', 'v(out_internal)', 'v(out_amp)', 'v(in_buffer)', 'v(offset_buffer)', 'v(in_tip)',
             'v(offset_tip)', 'i(vsrcj1)', 'i(vsrcj2)', 'i(vccb)', 'i(veeb)', 'v(manual_offset)', 'v(atten_out)']


def dc_batch(job):
    """job: {'name', 'cond': dict, 'vectors': [...], 'variant'} -> rows with errors."""
    m = model()
    c = cond_from(job['cond'])
    vcc, vee = rails_for(c.vp, c.vn, c.temp)
    r5, rn5 = job['refs'] if 'refs' in job else refs_for(c, vcc, vee)[:2]
    vecs = job['vectors']
    probes = job.get('probes', DC_PROBES)

    def solve(vs):
        # A deck that aborts is split in halves (each restarting from zero stimulus); a single vector that still
        # aborts is returned as unsolved and reported NOT RUN, never dropped.
        try:
            res = benches.signal_sequence(m, c, vs, probes, rails=(vcc, vee), refs=(r5, rn5),
                                          variant=job.get('variant', 'dc'), hold=job.get('hold', 2e-3),
                                          tmax=job.get('tmax'))
            return [(v, r, len(vs) != len(vecs)) for v, r in zip(vs, res)]
        except RuntimeError as e:
            if len(vs) == 1:
                circuit.note_retry(f'unsolved vector {vs[0]["id"]} in {job["name"]}')
                return [(vs[0], None, True)]
            circuit.note_retry(f'split batch of {len(vs)} in {job["name"]}')
            h = len(vs) // 2
            return solve(vs[:h]) + solve(vs[h:])

    rows = []
    for v, r, split in solve(vecs):
        if r is None:
            rows.append({'batch': job['name'], **{k: v[k] for k in ('id', 'g', 'in', 'manual', 'cv', 'ideal')},
                         'vcc': vcc, 'vee': vee, 'ref5': r5, 'refn5': rn5, 'unsolved': 1})
            continue
        rows.append({'batch': job['name'], **{k: v[k] for k in ('id', 'g', 'in', 'manual', 'cv', 'ideal')},
                     'vcc': vcc, 'vee': vee, 'ref5': r5, 'refn5': rn5, **r,
                     'err_mV': (r['v(out_tip)'] - v['ideal']) * 1e3, 'split': int(split)})
    return rows


def cond_dict(**kw):
    d = asdict(Cond())
    d.update(kw)
    return d


def dc_jobs(all_vectors, quick):
    # The 'dc' bench omits the lamp bridges and CLIP comparators, so vectors whose ideal output exceeds +-9 V would saturate the
    # unclipped loop into the TMUX fault region; they run in R01 order with a 2 us step cap in ordered_jobs() instead.
    vectors = [v for v in all_vectors if abs(v['ideal']) <= 9]
    jobs = []
    if quick:
        keys = {(g, i, 0.0, 0.0) for g in (-1.0, 0.0, 1.0) for i in (-5.0, 5.0)} | {(0.0, 0.0, m, 0.0) for m in (-5.0, 0.0, 5.0)} \
            | {(0.0, 0.0, 0.0, cv) for cv in (-5.0, 5.0)}
        sel = [v for v in vectors if (v['g'], v['in'], v['manual'], v['cv']) in keys or v['id'] in (0, 26, 135, 142, 143)]
        jobs.append({'name': 'quick-nominal', 'cond': cond_dict(), 'vectors': sel})
        jobs.append({'name': 'quick-corner', 'cond': cond_dict(vp=11.4, vn=11.4, temp=50, rs_in=0, rs_cv=100,
                                                               pot={'RV1': 8e3, 'RV2': 8e3}, ron=25.0),
                     'vectors': sel})
        return jobs
    rails = [(11.4, 11.4), (11.4, 12.6), (12.6, 11.4), (12.6, 12.6), (12.0, 12.0)]
    for (vp, vn), t, (ri, rc), pot in itertools.product(rails, (0, 25, 50), ((0, 0), (100, 100), (0, 100), (100, 0)),
                                                         (8e3, 12e3)):
        jobs.append({'name': f'grid vp{vp} vn{vn} T{t} Rs{ri}/{rc} pot{pot:.0f} RL10k Ron25',
                     'cond': cond_dict(vp=vp, vn=vn, temp=t, rs_in=ri, rs_cv=rc, rl=1e4, ron=25.0,
                                       pot={'RV1': pot, 'RV2': pot}), 'vectors': vectors})
    for vp, vn in ((11.4, 12.0), (12.0, 11.4), (12.0, 12.6), (12.6, 12.0)):
        jobs.append({'name': f'grid vp{vp} vn{vn} T25 Rs100/100 pot10000 RL10k Ron25',
                     'cond': cond_dict(vp=vp, vn=vn, temp=25, rs_in=100, rs_cv=100, rl=1e4, ron=25.0), 'vectors': vectors})
    for rl, ron, pot in itertools.product((1e4, 1e5), (8.3, 25.0), (8e3, 1e4, 12e3)):
        jobs.append({'name': f'grid vp12 vn12 T25 Rs100/100 pot{pot:.0f} RL{rl:.0f} Ron{ron}',
                     'cond': cond_dict(rl=rl, ron=ron, pot={'RV1': pot, 'RV2': pot}), 'vectors': vectors})
    for ri, rc in ((1000, 1000), (1000, 0), (0, 1000)):
        jobs.append({'name': f'stress Rs{ri}/{rc} vp12 vn12 T25 RL10k Ron25', 'stress': True,
                     'cond': cond_dict(rs_in=ri, rs_cv=rc, ron=25.0), 'vectors': vectors})
    for s, t, (vp, vn), pot in itertools.product((1, -1), (0, 50), ((11.4, 11.4), (12.6, 12.6)), (8e3, 12e3)):
        jobs.append({'name': f'corner{"+" if s > 0 else "-"} vp{vp} vn{vn} T{t} Rs100/100 pot{pot:.0f} RL10k Ron25',
                     'cond': cond_dict(vp=vp, vn=vn, temp=t, rs_in=100, rs_cv=100, ron=25.0,
                                       pot={'RV1': pot, 'RV2': pot}, ref_err=ref_corner_err(s, vp, vn, t),
                                       **corner(s)), 'vectors': vectors})
    return jobs


def ordered_jobs(vectors, quick):
    """Every R01 vector (plus frozen and +-9 V cases) in supplied order, including over-range vectors.

    Runs on the 'dc' bench with a 2 us step cap. With the lamp bridges fitted, the vendor OPAx197 models abort
    ("timestep too small" in the output-current sense H_H1 of U3B/C/D) when OUT_AMP enters its rail clamp, under every
    solver option tried. The bridges and CLIP comparators only load op amp outputs through 100 kOhm dividers; the
    measured lamps-vs-dc difference of OUT_TIP is below 0.01 uV on in-range vectors (README).
    """
    conds = [('ordered nominal vp12 vn12 T25 Rs100/100', cond_dict())]
    if not quick:
        conds += [('ordered vp11.4 vn11.4 T50 Rs100/100 RL10k', cond_dict(vp=11.4, vn=11.4, temp=50, rl=1e4)),
                  ('ordered vp12.6 vn12.6 T0 Rs0/0 RL10k', cond_dict(vp=12.6, vn=12.6, temp=0, rs_in=0, rs_cv=0, rl=1e4))]
    vs = vectors if not quick else [v for v in vectors if v['id'] in (0, 26, 67, 108, 134, 142, 143)]
    return [{'name': n, 'cond': c, 'vectors': vs, 'variant': 'dc', 'tmax': 2e-6} for n, c in conds]


def mc_vector_ids(vectors):
    """g=+-1 at IN=+-5 (M=CV=0), manual endpoints (g=0), CV unity endpoints and the +-9 V cases."""
    keys = [(-1, 5, 0, 0), (-1, -5, 0, 0), (1, 5, 0, 0), (1, -5, 0, 0), (0, 0, 5, 0), (0, 0, -5, 0),
            (0, 0, 0, 5), (0, 0, 0, -5)]
    ids = []
    for k in keys:
        ids.append(next(v['id'] for v in vectors if (v['g'], v['in'], v['manual'], v['cv']) == k))
    ids += [v['id'] for v in vectors if abs(v['ideal']) == 9 and v['id'] >= 142]
    return ids


def mc_jobs(vectors, draws):
    rng = random.Random(SEED)
    ids = mc_vector_ids(vectors)
    sel = [v for v in vectors if v['id'] in ids]
    jobs = []
    for i in range(draws):
        d = mc_draw(rng)
        jobs.append({'name': f'mc{i:04d}', 'cond': cond_dict(rs_in=100, rs_cv=100, rl=1e4, **d), 'vectors': sel, 'mc': i})
    return jobs


# ---------------------------------------------------------------- reference

def reference_gate(quick):
    m = model()
    rows = []
    rails = [(11.4, 11.4), (12.6, 12.6), (11.4, 12.6), (12.6, 11.4), (12.0, 12.0)]
    temps = (0, 25, 50)
    signs = (1, -1)
    if quick:
        rails, temps, signs = [(12.0, 12.0)], (25,), (1,)
    for (vp, vn), t, s in itertools.product(rails, temps, signs):
        dev, tcr = array_dev(ratio_signs(REF_PAIR), s)
        c = Cond(vp=vp, vn=vn, temp=t, dev=dev, tcr=tcr,
                 vos={'U1C': s * circuit.OPA_VOS_MAX, 'U1D': -s * circuit.OPA_VOS_MAX},
                 ref_err=ref_corner_err(s, vp, vn, t), pot={'RV2': 8e3})
        vcc, vee = rails_for(vp, vn, t)
        for ff in (1e9, 70.0):
            r = benches.reference_dc(m, c, vcc, vee, ff)
            rows.append({'vp': vp, 'vn': vn, 'temp': t, 'corner': s, 'ff_ohm': ff, 'vcc': vcc, 'vee': vee,
                         'ref5': r['r5'], 'refn5': r['rn5'], 'err5_mV': (r['r5'] - 5) * 1e3,
                         'errn5_mV': (r['rn5'] + 5) * 1e3, 'icc_A': -r['icc'], 'iee_A': -r['iee'],
                         'model_offset_mV': (refs_for(Cond(vp=vp, vn=vn, temp=t), vcc, vee)[0] - 5) * 1e3})
    return rows


SOFT_RAMP = 25e-3  # A20: the soft-start stretches the rail ramp to about 10-21 ms (inrush gate); REF start uses 25 ms


def startup_task(t):
    vp, vn, temp, seq, ff = t[:5]
    vcc, vee = rails_for(vp, vn, temp)
    r, err = None, ''
    for ramp in (t[5], t[5] * 1.2) if len(t) > 5 else (1e-3, 3e-3):  # a slower ramp is the only fallback; ramp_s records it
        try:
            r = benches.reference_startup(model(), Cond(vp=vp, vn=vn, temp=temp), vcc, vee, seq=seq, ff_ohm=ff, ramp=ramp)
            break
        except RuntimeError as e:
            err = next((ln for ln in str(e).splitlines() if 'Timestep' in ln or 'rror' in ln), 'ngspice failed')[:200]
    if r is None:
        return {'vp': vp, 'vn': vn, 'temp': temp, 'seq': seq, 'ff_ohm': ff, 'error': err}
    rows = r.pop('_rows')
    return {'vp': vp, 'vn': vn, 'temp': temp, 'seq': seq, 'ff_ohm': ff, 'ramp_s': ramp, **r,
            '_wave': rows if (seq, vp, vn) == ('pos_first', 11.4, 11.4) and ff > 1e3 else None}


def startup_jobs(quick):
    if quick:
        return [(12.0, 12.0, 25, 'sym', 1e9), (12.0, 12.0, 25, 'pos_first', 1e9)]
    return [(vp, vn, t, seq, ff) for (vp, vn), t, seq, ff in itertools.product(
        ((11.4, 11.4), (12.6, 12.6), (11.4, 12.6), (12.6, 11.4)), (0, 50), ('sym', 'pos_first', 'neg_first'), (1e9, 70.0))] + \
        [(vp, vn, t, 'sym', ff, SOFT_RAMP) for (vp, vn), t, ff in itertools.product(((11.4, 11.4), (12.6, 12.6)), (0, 50), (1e9, 70.0))]


# ---------------------------------------------------------------- transient gates on the full signal bench

def tran_full(c: Cond, an, variant='full', vcc_vee=None, refs=None, keep=None):
    m = model()
    vcc, vee = vcc_vee or rails_for(c.vp, c.vn, c.temp)
    if refs is None:
        r5, rn5, _ = refs_for(c, vcc, vee)
    else:
        r5, rn5 = refs
    elems = {'full': m.sig, 'lamps': m.sig_nocmp, 'dc': m.sig_dc, 'clip': m.sig_clip}[variant]
    cc = replace(c, extra=c.extra + [f'VCCB vcc 0 DC {vcc:.9g}', f'VEEB 0 vee DC {vee:.9g}',
                                     f'VR5B ref5 0 DC {r5:.9g}', f'VRN5B refn5 0 DC {rn5:.9g}'])
    out, files = circuit.run(circuit.deck(elems, cc, an), keep=keep)
    return out, files, (vcc, vee, r5, rn5)


def rows_of(files, name):
    return benches.parse_wrdata(files[name], None)


def clip_job(job):
    """Ramp the ideal sum 0 -> +-12 V -> 0 at 1 V/ms (g=1, IN=CV=S/2, manual 0); find CLIP onset/release."""
    c = cond_from(job['cond'])
    pol = job['pol']
    # 1 V/ms on the sum: IN and CV each 0.5 V/ms to 6 V in 12 ms, back to 0 at 24 ms.
    src = benches.pwl([(0, 0), (1e-3, 0), (13e-3, 6 * pol), (25e-3, 0), (26e-3, 0)])
    c = replace(c, a=1.0, b=0.5, src={'J1': src, 'J2': src})
    an = ('.control\ntran 1u 26m 0 1u\n'
          'wrdata clip.dat v(out_internal) i(vledd20) v(out_tip)\n.endc')
    out, files, fx = tran_full(c, an, variant="clip")
    rows = benches.parse_wrdata(files['clip.dat'], None)
    on = [r for r in rows if abs(r[2]) >= 0.5e-3]
    res = {'name': job['name'], 'pol': pol, **{k: job['cond'][k] for k in ('vp', 'vn', 'temp')},
           'vos_cmp': job['cond']['vos'].get('U4A', 0)}
    if not on:
        res.update(onset_V=None, release_V=None, crossings=0)
        return res
    t_on = on[0][0]
    # LED current at >=0.5 mA first: OUT_INTERNAL there; release on the way down
    onset = on[0][1]
    after = [r for r in rows if r[0] > t_on]
    rel = next((r for r in after if abs(r[2]) < 0.5e-3 and r[0] > 13e-3), None)
    # count transitions of the 0.5 mA threshold
    state, cross = False, 0
    for r in rows:
        s = abs(r[2]) >= 0.5e-3
        if s != state:
            cross += 1
            state = s
    first_err = next((r for r in rows if r[0] < 13e-3 and abs(r[3] - (2 * pol * 0.5 * (r[0] - 1e-3) * 1e3 if r[0] > 1e-3 else 0)) > 0.1), None)
    res.update(onset_V=abs(onset), release_V=abs(rel[1]) if rel else None, crossings=cross,
               sink_at_onset_mA=abs(on[0][2]) * 1e3, jack_error_100mV_at_V=(abs(first_err[1]) if first_err else None))
    return res


def overload_job(job):
    """+-15 V commanded for 100 ms, then same-sign or opposite 2 V; recovery to 20 mV, CLIP during overload."""
    c = cond_from(job['cond'])
    pol, tgt = job['pol'], job['target']
    t1 = 0.1
    # Overload by all three terms: g=1 IN=5, manual=+5 (b=1), CV=5 (sum 15). Then IN = target, CV 0, manual 0,
    # released over 10 us (a 1 us release aborts the vendor models; recovery is timed from t1 regardless).
    vin = benches.pwl([(0, 0), (1e-3, 5 * pol), (t1, 5 * pol), (t1 + 10e-6, tgt), (t1 + 15e-3, tgt)])
    vcv = benches.pwl([(0, 0), (1e-3, 5 * pol), (t1, 5 * pol), (t1 + 10e-6, 0), (t1 + 15e-3, 0)])
    bman = benches.pwl([(0, 0.5), (1e-3, 0.5 + 0.5 * pol), (t1, 0.5 + 0.5 * pol), (t1 + 10e-6, 0.5), (t1 + 15e-3, 0.5)])
    c = replace(c, a=1.0, src={'J1': vin, 'J2': vcv}, pot_ctl={'RV2': bman})
    stop = t1 + 12e-3
    an = (f'.control\ntran 1u {stop:.6g} 0 {job.get("tmax", 2e-6):.3g}\n'
          f'wrdata ov.dat v(out_tip) v(out_amp) v(out_internal) i(vledd20) i(vccb) i(veeb)\n.endc')
    out, files, fx = tran_full(c, an, variant="clip")
    rows = benches.parse_wrdata(files['ov.dat'], None)
    pre = [r for r in rows if t1 - 10e-3 <= r[0] <= t1]
    post = [r for r in rows if r[0] >= t1]
    # Target at the loaded tip: ideal generator sum (LIMITS uses loaded jack voltage for DC accuracy).
    bad = [r for r in post if abs(r[1] - tgt) > 0.020]
    t_rec = (bad[-1][0] - t1) if bad else 0.0
    held = (stop - t1 - t_rec) if bad else stop - t1
    res = {'name': job['name'], 'pol': pol, 'target': tgt, **{k: job['cond'][k] for k in ('vp', 'vn', 'rl', 'cl')},
           'overload_tip_V': sum(r[1] for r in pre) / len(pre), 'overload_amp_V': sum(r[2] for r in pre) / len(pre),
           'clip_led_mA_during': min(abs(r[4]) for r in pre) * 1e3,
           'recovery_us': t_rec * 1e6, 'held_ms_after': held * 1e3, 'final_V': post[-1][1],
           'icc_A': -sum(r[5] for r in pre) / len(pre), 'iee_A': -sum(r[6] for r in pre) / len(pre),
           'tmax': job.get('tmax', 2e-6)}
    if job.get('wave'):
        res['_wave'] = [r for r in rows if r[0] >= t1 - 0.5e-3]
    return res


def step_job(job):
    c = cond_from(job['cond'])
    s = job['pol']
    amp = job.get('amp', 5.0)
    src = benches.pwl([(0, 0), (100e-6, 0), (101e-6, amp * s), (job.get('stop', 600e-6), amp * s)])
    c = replace(c, a=1.0, src={'J1': src})
    an = (f'.control\ntran 10n {job.get("stop", 600e-6):.6g} 0 {job.get("tmax", 50e-9):.3g}\n'
          'wrdata st.dat v(out_tip) v(srcj1)\n.endc')
    out, files, fx = tran_full(c, an, variant='dc')
    rows = benches.parse_wrdata(files['st.dat'], None)
    pre = rows[0][1]
    final = sum(r[1] for r in rows if r[0] > rows[-1][0] - 50e-6) / max(1, sum(1 for r in rows if r[0] > rows[-1][0] - 50e-6))
    span = final - pre
    peak = max((r[1] - pre) * math.copysign(1, span) for r in rows if r[0] >= 101e-6)
    over = (peak - abs(span)) / abs(span) * 100
    outside = [r for r in rows if r[0] >= 101e-6 and abs(r[1] - final) > 0.01 * abs(span)]
    settle = (outside[-1][0] - 101e-6) if outside else 0.0
    late = [r[1] for r in rows if r[0] > rows[-1][0] - 100e-6]
    pp = max(late) - min(late)
    res = {'name': job['name'], 'pol': s, **{k: job['cond'][k] for k in ('rl', 'cl')}, 'overshoot_pct': over,
           'settle_1pct_us': settle * 1e6, 'final_V': final, 'late_pp_mV': pp * 1e3, 'tmax': job.get('tmax', 50e-9)}
    if job.get('wave'):
        res['_wave'] = rows
    return res


def lamp_job(job):
    c = cond_from(job['cond'])
    levels = (-5, -2.5, -1, 0, 1, 2.5, 5)
    vecs = []
    for lv in levels:
        vecs.append({'id': f'IN{lv}', 'v_in': lv, 'v_cv': 0, 'a': 0.5, 'b': 0.5})
    for lv in levels:
        vecs.append({'id': f'CV{lv}', 'v_in': 0, 'v_cv': lv, 'a': 0.5, 'b': 0.5})
    m = model()
    vcc, vee = rails_for(c.vp, c.vn, c.temp)
    r5, rn5, _ = refs_for(c, vcc, vee)
    probes = ['i(vledd9)', 'i(vledd14)', 'i(vledd19)', 'v(out_tip)', 'v(out_internal)', 'v(in_buffer)',
              'v(offset_buffer)', 'i(vccb)', 'i(veeb)']
    res = benches.signal_sequence(m, c, vecs, probes, rails=(vcc, vee), refs=(r5, rn5), variant='lamps')
    out = []
    for v, r in zip(vecs, res):
        out.append({'name': job['name'], 'vector': v['id'], **r})
    return out


BRIDGES = {'U3B': ('lin', 'in_buffer'), 'U3C': ('lcv', 'offset_buffer'), 'U3D': ('lout', 'out_internal')}


def stability_job(job):
    """Loop gain at the inverting input of one amplifier section (L/C break keeps the DC bias)."""
    m = model()
    c = cond_from(job['cond'])
    sec = job['sec']
    c = replace(c, loop_break=sec)
    vcc, vee = rails_for(c.vp, c.vn, c.temp)
    r5, rn5, _ = refs_for(c, vcc, vee)
    elems = m.sig_dc if sec.startswith(('U1A', 'U1B', 'U2', 'U3A')) else m.ref
    bridge_src = None
    if sec in BRIDGES:
        # Reduced loop bench: the driver, its diode bridge, LED, sense resistor and half divider, with the divider
        # top (an op amp output in the full circuit) as an ideal source. The full lamp bench has no DC solution in
        # ngspice (singular OPAx197 internals); this reduction keeps every element inside the bridge loop.
        t, bridge_src = BRIDGES[sec]
        ns = {f'{t}_{x}' for x in ('drv', 'sns', 'p', 'n', 'half')}
        elems = [e for e in m.sig if (bench.nets(e) - {'0', 'vcc', 'vee'})
                 and (bench.nets(e) - {'0', 'vcc', 'vee'}) <= ns | {bridge_src}
                 and not (e[0] == 'OPA' and e[6] == bridge_src)]
        c = replace(c, extra=c.extra + [f"VDRV {bridge_src} 0 DC {job['bias']:.6g}"])
    prime = (bridge_src, 'VDRV', job['bias']) if bridge_src else None
    if elems is m.ref:
        # REF5050 replaced by an ideal source at REF_RAW (the REF5050 and its NR capacitor removed). At the real
        # 5 V bias ngspice's op homotopy finds no solution for the U1C/U1D pair; the transient-primed hint below
        # supplies one. 0 V bias rows are kept as the earlier (output-stage quiescent point) comparison.
        elems = [e for e in m.ref if e[0] != 'REF' and not (e[0] == 'C' and 'ref_nr' in (e[2], e[3]))]
        rb = job.get('ref_bias', 0.0)
        c = replace(c, extra=c.extra + [f'VREFFIX ref_raw 0 DC {rb:.6g}'])
        prime = ('ref_raw', 'VREFFIX', rb) if rb else None
    extra = [f'VCCB vcc 0 DC {vcc:.9g}', f'VEEB 0 vee DC {vee:.9g}']
    if sec not in ('U1C', 'U1D') and not bridge_src:
        extra += [f'VR5B ref5 0 DC {r5:.9g}', f'VRN5B refn5 0 DC {rn5:.9g}']
    elif not bridge_src:
        extra += ['RFFX fault_n 0 1e9']
    c = replace(c, extra=c.extra + extra)
    s = sec.lower()
    amp = next(e for e in elems if e[0] == 'OPA' and e[1] == sec)
    out_net, inn_net = amp[6], amp[3]
    # Middlebrook: Tv from voltage injection, Ti from current injection, T = (Tv*Ti - 1)/(Tv + Ti + 2).
    an = ('.control\nop\n'
          f'echo BEGIN opchk\nprint v(vos_{s}) v({inn_net}) v({out_net})\necho END\n'
          'ac dec 50 1 100meg\n'
          f'let tv = -v(out_{s})/v({out_net})\n'
          f'alter @vio{s}[acmag]=0\nalter @iinj[acmag]=1\n'
          'ac dec 50 1 100meg\n'
          f'let ti = -i(vio{s})/(1+i(vio{s}))\n'
          'let tvv = ac1.tv\n'
          'let lg = (tvv*ti-1)/(tvv+ti+2)\n'
          'wrdata lg.dat real(lg) imag(lg)\n.endc')
    nodeset = None
    if bridge_src:
        # DC hint for the bridge loop (otherwise ngspice finds no operating point at +5 V): driver output one LED
        # plus two diode drops beyond the sense node.
        h = job['bias'] / 2
        nodeset = {f'{t}_half': h, f'{t}_sns': h, f'{t}_drv': h + math.copysign(3.9, h)}
    rb = job.get('ref_bias', 0.0) if elems is not m.sig_dc and not bridge_src else 0.0

    def plausible(out):
        # Fail closed on a false DC solution: a linear closed loop has its inputs within a millivolt, and a biased
        # REF pair must sit at +-REF_RAW.
        chk = circuit.parse_prints(out).get('opchk', {})
        vals = [chk.get(f'v(vos_{s})'), chk.get(f'v({inn_net})'), chk.get(f'v({out_net})')]
        if None in vals or abs(vals[0] - vals[1]) > 1e-3 or abs(vals[2]) > max(vcc, vee):
            return False, chk
        if rb and (abs(chk.get('v(ref5)', 0) - rb) > 0.1 or abs(chk.get('v(refn5)', 0) + rb) > 0.1):
            return False, chk
        return True, chk

    if rb:
        an = an.replace(f'print v(vos_{s}) v({inn_net}) v({out_net})', f'print v(vos_{s}) v({inn_net}) v({out_net}) v(ref5) v(refn5)')
    hint = 'nets'
    try:
        out, files = circuit.run(circuit.deck(elems, c, an, nodeset=nodeset))
        ok, chk = plausible(out)
    except RuntimeError:
        if not prime:
            raise
        ok, chk = False, {}
    if not ok and prime:
        # ngspice's op homotopy lands on a singular or false OPAx197 state at some biases. Prime every node (internal
        # model nodes included) from a transient that ramps the bias source (bridge divider input, or REF_RAW) from
        # 0 V, then solve the same operating point from that hint; plausible() still rejects a false solution.
        node, src, val = prime
        ramp = replace(c, extra=[x for x in c.extra if not x.startswith(src + ' ')]
                       + [f"{src} {node} 0 PWL(0 0 2m {val:.6g} 5m {val:.6g})"])
        full = circuit.tran_nodeset(circuit.deck(elems, ramp, an), 'tran 1u 5m 0 2u', skip=(node, 'vcc', 'vee'))
        out, files = circuit.run(circuit.deck(elems, c, an, nodeset=full))
        ok, chk = plausible(out)
        hint = 'transient'
    if not ok:
        raise RuntimeError(f'implausible operating point {chk}')
    pts = []
    for line in files['lg.dat'].splitlines():
        p = line.split()
        try:
            f, re_, _, im = float(p[0]), float(p[1]), float(p[2]), float(p[3])
        except (ValueError, IndexError):
            continue
        pts.append((f, complex(re_, im)))
    return {'name': job['name'], 'sec': sec, 'op_hint': hint, **margins(pts)}


def margins(pts):
    ph0 = None
    prev = None
    res = {'pm_deg': None, 'fc_hz': None, 'gm_db': None, 'f180_hz': None, 'dc_gain_db': None}
    unwrapped = []
    for f, z in pts:
        ph = math.degrees(math.atan2(z.imag, z.real))
        if ph0 is not None:
            while ph - ph0 > 180:
                ph -= 360
            while ph - ph0 < -180:
                ph += 360
        ph0 = ph
        unwrapped.append((f, 20 * math.log10(abs(z) + 1e-300), ph))
    if not unwrapped:
        return res
    res['dc_gain_db'] = unwrapped[0][1]
    # normalise so the low-frequency phase is near 0 (negative feedback)
    offset = round(unwrapped[0][2] / 360) * 360
    unwrapped = [(f, g, p - offset) for f, g, p in unwrapped]
    for (f1, g1, p1), (f2, g2, p2) in zip(unwrapped, unwrapped[1:]):
        if res['fc_hz'] is None and g1 >= 0 > g2:
            k = g1 / (g1 - g2)
            res['fc_hz'] = f1 * (f2 / f1) ** k
            res['pm_deg'] = 180 + p1 + (p2 - p1) * k
        if res['f180_hz'] is None and p1 > -180 >= p2:
            k = (p1 + 180) / (p1 - p2)
            res['f180_hz'] = f1 * (f2 / f1) ** k
            res['gm_db'] = -(g1 + (g2 - g1) * k)
    res['min_phase_deg'] = min(p for _, g, p in unwrapped if g >= 0) + 180 if any(g >= 0 for _, g, _ in unwrapped) else None
    return res


def freq_job(job):
    m = model()
    c = cond_from(job['cond'])
    vcc, vee = rails_for(c.vp, c.vn, c.temp)
    r5, rn5, _ = refs_for(c, vcc, vee)
    port = job['port']
    src = {**c.src, port: 'DC 0 AC 1'}
    c = replace(c, src=src, extra=c.extra + [f'VCCB vcc 0 DC {vcc:.9g}', f'VEEB 0 vee DC {vee:.9g}',
                                              f'VR5B ref5 0 DC {r5:.9g}', f'VRN5B refn5 0 DC {rn5:.9g}'])
    an = '.control\nop\nac dec 50 10 1meg\nwrdata fr.dat v(out_tip)\n.endc'
    out, files = circuit.run(circuit.deck(m.sig_dc, c, an))
    pts = []
    for line in files['fr.dat'].splitlines():
        p = line.split()
        try:
            pts.append((float(p[0]), abs(complex(float(p[1]), float(p[2])))))  # wrdata complex: f re im
        except (ValueError, IndexError):
            continue
    dc = pts[0][1]
    band = [20 * math.log10(a / dc) for f, a in pts if f <= 20e3]
    f3 = next((f for f, a in pts if a < dc / math.sqrt(2)), None)
    return {'name': job['name'], 'port': port, 'g': job['cond']['a'] * 2 - 1, **{k: job['cond'][k] for k in ('rl', 'cl')},
            'gain_10Hz': dc, 'dev_max_dB_to_20k': max(band), 'dev_min_dB_to_20k': min(band), 'f_3dB_Hz': f3 or '>1e6'}


def zin_job(job):
    """Incremental input impedance from DC (+-1, +-5 V) and |Z| at 1 kHz."""
    m = model()
    c = cond_from(job['cond'])
    vcc, vee = rails_for(c.vp, c.vn, c.temp)
    r5, rn5, _ = refs_for(c, vcc, vee)
    port = job['port']
    if job.get('off'):
        # Off state: board powered, all TMUX channels commanded off by holding SW_EN at 0 V (fixture source).
        c = replace(c, extra=c.extra + ['VSWOFF sw_en 0 DC 0'])
    key = 'v_in' if port == 'J1' else 'v_cv'
    vecs = [{'id': v, 'v_in': 0, 'v_cv': 0, 'a': 0.5, 'b': 0.5, key: v} for v in (-5, -1, 1, 5)]
    tip, cur = ('v(in_tip)', 'i(vsrcj1)') if port == 'J1' else ('v(offset_tip)', 'i(vsrcj2)')
    res = benches.signal_sequence(m, c, vecs, [tip, cur], rails=(vcc, vee), refs=(r5, rn5))
    z1 = (res[2][tip] - res[1][tip]) / (-(res[2][cur] - res[1][cur]))
    z5 = (res[3][tip] - res[0][tip]) / (-(res[3][cur] - res[0][cur]))
    cc = replace(c, src={**c.src, port: 'DC 0 AC 1'}, extra=c.extra + [
        f'VCCB vcc 0 DC {vcc:.9g}', f'VEEB 0 vee DC {vee:.9g}', f'VR5B ref5 0 DC {r5:.9g}', f'VRN5B refn5 0 DC {rn5:.9g}'])
    an = f'.control\nop\nac lin 1 1k 1k\nwrdata z.dat {tip} {cur}\n.endc'
    out, files = circuit.run(circuit.deck(m.sig_dc, cc, an))
    p = [float(x) for x in files['z.dat'].split()[:6]]  # wrdata complex: f re im f re im
    v = complex(p[1], p[2])
    i = complex(p[4], p[5])
    z1k = abs(v / -i)
    return {'name': job['name'], 'port': port, 'temp': c.temp, 'lks': c.lks, 'off': int(bool(job.get('off'))),
            'z_dc_1V_ohm': z1, 'z_dc_5V_ohm': z5, 'z_1kHz_ohm': z1k}


def fix_lines(vcc, vee, r5=None, rn5=None, ac_vcc=False):
    out = [f'VCCB vcc 0 DC {vcc:.9g}' + (' AC 1' if ac_vcc else ''), f'VEEB 0 vee DC {vee:.9g}']
    if r5 is not None:
        out += [f'VR5B ref5 0 DC {r5:.9g}', f'VRN5B refn5 0 DC {rn5:.9g}']
    return out


def noise_job(job):
    """Output noise 20 Hz-20 kHz at OUT_TIP, inputs grounded (0 ohm), manual at the electrical centre: signal bench
    with every vendor noise generator active and ideal (noiseless) REF5/REFN5 fixtures."""
    m = model()
    c = cond_from(job['cond'])
    vcc, vee = rails_for(c.vp, c.vn, c.temp)
    r5, rn5, _ = refs_for(c, vcc, vee)
    c = replace(c, src={**c.src, 'J1': 'DC 0 AC 1'}, extra=c.extra + fix_lines(vcc, vee, r5, rn5))
    an = ('.control\nop\nnoise v(out_tip) vsrcj1 dec 50 20 20k\nsetplot noise2\necho BEGIN n\nprint onoise_total\n'
          'echo END\nsetplot noise1\nwrdata ns.dat onoise_spectrum\n.endc')
    out, files = circuit.run(circuit.deck(m.sig_dc, c, an, noise=True))
    tot = circuit.parse_prints(out)['n']['onoise_total']
    spec = [tuple(map(float, ln.split()[:2])) for ln in files['ns.dat'].splitlines() if ln.strip()]
    dens = {f: next(v for ff, v in spec if ff >= f) for f in (20, 100, 1000, 10000)}
    return {'name': job['name'], 'g': 2 * c.a - 1, 'signal_uVrms': tot * 1e6,
            **{f'density_{f}Hz_nV': v * 1e9 for f, v in dens.items()}}


def ref_noise_job(job):
    """Reference-path noise 20 Hz-20 kHz at MANUAL_G (the manual buffer input) with the REF5050, U1C/U1D, RN1, RV2
    and the wiper guard; vendor noise generators active. The bench starts from a transient-primed powered state."""
    m = model()
    c = cond_from(job['cond'])
    vcc, vee = rails_for(c.vp, c.vn, c.temp)
    c = replace(c, extra=c.extra + fix_lines(vcc, vee, ac_vcc=True) + ['RFFX fault_n 0 1e9'])
    an = ('.options gmin=1e-11\n.control\nop\necho BEGIN o\nprint v(ref5) v(refn5)\necho END\n'
          'noise v(manual_g) vccb dec 50 20 20k\nsetplot noise2\necho BEGIN n\nprint onoise_total\necho END\n.endc')
    # The hint comes from the convergence-patched models (the noise copies' REF5050 has no transient initial point
    # at 50 C); both copies share every node outside the noise generators.
    hint = circuit.tran_nodeset(circuit.deck(m.ref, c, an), 'tran 100u 0.4 0 1m', skip=('vcc', 'vee'))
    out, _ = circuit.run(circuit.deck(m.ref, c, an, noise=True, nodeset=hint))
    pr = circuit.parse_prints(out)
    if abs(pr['o']['v(ref5)'] - 5) > 0.05:
        raise RuntimeError(f"reference noise bench not in its powered state: {pr['o']}")
    return {'name': job['name'], 'b': c.b, 'ref_uVrms_at_manual_g': pr['n']['onoise_total'] * 1e6}


def thd_job(job):
    """1 kHz, 9 V peak at OUT_TIP (g=+1, IN 5 V and CV 4 V peak in phase, manual 0): THD+N from a least-squares
    fundamental fit over five periods after 3 ms, both full-band and limited to 20 kHz; crest deviation for flat tops."""
    import numpy as np
    c = cond_from(job['cond'])
    c = replace(c, a=1.0, b=0.5, src={'J1': 'SIN(0 5 1k)', 'J2': 'SIN(0 4 1k)'})
    an = ('.options reltol=1e-4\n.control\ntran 0.2u 8m 0 0.5u\nlinearize v(out_tip) v(srcj1)\n'
          'wrdata th.dat v(out_tip) v(srcj1)\n.endc')
    variant = job.get('variant', 'full')
    out, files, fx = tran_full(c, an, variant=variant)
    rows = np.array(benches.parse_wrdata(files['th.dat'], None))
    sel = rows[(rows[:, 0] >= 3e-3 - 1e-12) & (rows[:, 0] < 8e-3 - 1e-12)]
    t = sel[:, 0]
    res = {'name': job['name'], 'variant': variant, **{k: job['cond'][k] for k in ('rl', 'cl', 'vp', 'vn')}}
    for label, col in (('out', 1), ('src', 2)):
        y = sel[:, col]
        A = np.column_stack([np.sin(2e3 * np.pi * t), np.cos(2e3 * np.pi * t), np.ones_like(t)])
        coef, *_ = np.linalg.lstsq(A, y, rcond=None)
        fit = A @ coef
        r = y - fit
        amp = math.hypot(coef[0], coef[1])
        spec = np.fft.rfft(r)
        f = np.fft.rfftfreq(len(r), t[1] - t[0])
        band = spec[(f >= 20) & (f <= 20e3)]
        res[f'{label}_amp_V'] = amp
        res[f'{label}_thdn_full_pct'] = float(np.sqrt(np.mean(r ** 2)) / (amp / math.sqrt(2)) * 100)
        res[f'{label}_thdn_20k_pct'] = float(np.sqrt(2 * np.sum(np.abs(band) ** 2)) / len(r) / (amp / math.sqrt(2)) * 100)
        crest = np.abs(fit - coef[2]) >= 0.95 * amp
        res[f'{label}_crest_dev_mV'] = float(np.max(np.abs(r[crest])) * 1e3)
        if label == 'out':
            mags = np.abs(np.fft.rfft(y)) * 2 / len(y)
            for h in (2, 3, 5):
                res[f'h{h}_dBc'] = float(20 * math.log10(mags[np.argmin(np.abs(f - h * 1e3))] / amp + 1e-30))
    return res


def fault_job(job):
    """Force one jack through 1 kOhm with the board powered (fixture rails) and report tip current and the healthy
    channel shift. Unpowered rails cannot be represented with the cut-net benches (NOT RUN)."""
    m = model()
    c = cond_from(job['cond'])
    vcc, vee = rails_for(c.vp, c.vn, c.temp)
    r5, rn5, _ = refs_for(c, vcc, vee)
    jack, force = job['jack'], job['force']
    fixture = {'J3': ('source', 1000.0)} if jack == 'J3' else {}
    rs = {'rs_in': 1000.0} if jack == 'J1' else {'rs_cv': 1000.0} if jack == 'J2' else {}
    c = replace(c, fixture=fixture, **rs)
    base = {'id': 'base', 'v_in': job['healthy_in'], 'v_cv': 0, 'a': 1.0, 'b': 0.5}
    vecs = [dict(base), dict(base)]
    if jack == 'J1':
        vecs[1]['v_in'] = force
    elif jack == 'J2':
        vecs[1]['v_cv'] = force
    if jack == 'J3':
        c = replace(c, src={**c.src, 'J3': benches.seq_pwl([0.0, force], 2e-3)})
    probes = ['v(in_tip)', 'v(offset_tip)', 'v(out_tip)', 'v(in_buffer)', 'v(offset_buffer)', 'v(fault_n)',
              'i(vsrcj1)', 'i(vsrcj2)', 'i(vccb)', 'i(veeb)', 'v(out_internal)']
    if jack == 'J3':
        probes.append('i(vsrcj3)')
    res = benches.signal_sequence(m, c, vecs, probes, rails=(vcc, vee), refs=(r5, rn5))
    a, b = res
    out = {'name': job['name'], 'jack': jack, 'force_V': force, 'fault_n_V': b['v(fault_n)'],
           'tip_current_uA': {'J1': -b['i(vsrcj1)'], 'J2': -b['i(vsrcj2)'], 'J3': -b.get('i(vsrcj3)', 0)}[jack] * 1e6,
           'in_buffer_shift_mV': (b['v(in_buffer)'] - a['v(in_buffer)']) * 1e3 if jack != 'J1' else None,
           'cv_buffer_shift_mV': (b['v(offset_buffer)'] - a['v(offset_buffer)']) * 1e3 if jack != 'J2' else None,
           'icc_A': -b['i(vccb)'], 'iee_A': -b['i(veeb)']}
    return out


def short_job(job):
    """Output jack shorted (0.01 ohm) at full commanded swing; steady rail current."""
    m = model()
    c = cond_from(job['cond'])
    vcc, vee = rails_for(c.vp, c.vn, c.temp)
    r5, rn5, _ = refs_for(c, vcc, vee)
    c = replace(c, rl=0.01)
    vecs = [{'id': s, 'v_in': 5 * s, 'v_cv': 5 * s, 'a': 1.0, 'b': 0.5 + 0.5 * s} for s in (1, -1)]
    res = benches.signal_sequence(m, c, vecs, ['i(vccb)', 'i(veeb)', 'v(out_amp)', 'v(out_drv)', 'v(out_tip)',
                                               'i(viou3a)'], rails=(vcc, vee), refs=(r5, rn5))
    return [{'name': job['name'], 'pol': v['id'], 'icc_A': -r['i(vccb)'], 'iee_A': -r['i(veeb)'],
             'out_amp_V': r['v(out_amp)'], 'amp_current_mA': r['i(viou3a)'] * 1e3,
             'r25_r26_W': (r['v(out_amp)'] - r['v(out_drv)']) ** 2 / 998} for v, r in zip(vecs, res)]


INRUSH_RISES = (1e-6, 1e-4, 1e-3, 2e-3, 5e-3, 1e-2)
FET_VTH = ('min', 'typ', 'max')
# Entry-drop budget (project/a2/CORE.md, LIMITS.md): SS14 allocation 0.45 V plus 40 mA x 2.2 ohm.
BUDGET_V = 0.45 + 0.040 * 2.2
# AOS AO3401A/AO3400A Rev 3.1, Figures 10/11 (owner bundles, fact-*-soa): single-pulse ZthJA at 100 ms read as 0.2 x
# RthJA 125 C/W, and single-pulse power at 100 ms read as 5 W (chart readings, 1 in2 2 oz copper, conservative side).
ZTH_100MS = 0.2 * 125
P_SINGLE_100MS = 5.0
TJ_MAX = 150.0


def soft_nets():
    """(source, gate, drain) of each soft-start FET from the derived netlist, keyed by polarity."""
    fets = {e[5]: (e[4], e[3], e[2]) for e in model().sup if e[0] == 'MOS'}
    if set(fets) != {'P', 'N'}:
        raise SystemExit(f'expected one P and one N soft-start FET in the supply bench, found {fets}')
    return fets


def inrush_case(rise, cap_model, icc, iee, vth='typ'):
    """Supply bench with the A20 soft-start: J4 rises linearly 0 -> 12.6 V in `rise`; downstream ICs as current sinks
    that scale with rail voltage up to the measured steady draw. The REF5050/U1C/U1D start-up current is not included
    (the A15 reference study reports it separately)."""
    m = model()
    (sp, gp, dp), (sn, gn, dn) = soft_nets()['P'], soft_nets()['N']
    c = Cond(vp=12.6, vn=12.6, cap_model=cap_model, fet_vth=vth,
             rail_spec={'pos': benches.pwl([(0, 0), (rise, 12.6)]), 'neg': benches.pwl([(0, 0), (rise, 12.6)])},
             extra=[f'BLP vcc 0 I={{{icc:.6g}*min(max(v(vcc)/11.6,0),1)}}',
                    f'BLN 0 vee I={{{iee:.6g}*min(max(-v(vee)/11.6,0),1)}}'])
    # abstol 1 uA: with the expression capacitors ('bias') ngspice's charge branches stall the step control at the
    # default/1e-10 abstol once the rails settle; every gated current here is >= 1 mA.
    an = (('.options abstol=1e-6\n' if cap_model == 'bias' else '')
          + f'.control\ntran {rise / 100:.3g} {max(0.15, 3 * rise):.3g} 0 {max(rise / 50, 1e-7):.3g}\n'
          'meas tran ipk max i(vpos)\nmeas tran ipmin min i(vpos)\nmeas tran ink max i(vneg)\nmeas tran inmin min i(vneg)\n'
          'meas tran ip100 find i(vpos) at=0.1\nmeas tran in100 find i(vneg) at=0.1\n'
          f'let pp = v({sp},{dp})*(-i(vpos))\nlet pn = v({dn},{sn})*(-i(vneg))\n'
          'meas tran ppk max pp\nmeas tran pnk max pn\nmeas tran ep integ pp from=0 to=0.1\nmeas tran en integ pn from=0 to=0.1\n'
          f'let vgp = v({gp},{sp})\nlet vgn = v({gn},{sn})\n'
          'meas tran vgsp min vgp\nmeas tran vgspx max vgp\nmeas tran vgsn max vgn\nmeas tran vgsnx min vgn\n'
          'meas tran t95 when v(vcc)=10.9 cross=1\nmeas tran t95n when v(vee)=-10.9 cross=1\n.endc')
    out, _ = circuit.run(circuit.deck(m.sup, c, an))
    r = benches.meas(out)
    row = {'rise_s': rise, 'cap_model': cap_model, 'vth': vth, 'peak_pos_A': max(abs(r['ipk']), abs(r['ipmin'])),
           'peak_neg_A': max(abs(r['ink']), abs(r['inmin'])),
           'pos_at_100ms_A': abs(r['ip100']), 'neg_at_100ms_A': abs(r['in100']),
           'fet_peak_power_W': max(r['ppk'], r['pnk']), 'fet_energy_mJ': max(r['ep'], r['en']) * 1e3,
           'vgs_extreme_V': max(abs(r['vgsp']), abs(r['vgspx']), abs(r['vgsn']), abs(r['vgsnx'])),
           'ramp_to_10v9_ms': max(r.get('t95', math.inf), r.get('t95n', math.inf)) * 1e3}
    # A rail that never crosses 10.9 V has no t95/t95n; the ramp is then inf and the row fails.
    row['pass'] = int(max(row['peak_pos_A'], row['peak_neg_A']) <= 0.150
                      and max(row['pos_at_100ms_A'], row['neg_at_100ms_A']) < 0.040
                      and math.isfinite(row['ramp_to_10v9_ms']))
    return row


def inrush_task(t):
    return inrush_case(*t)


def inrush_rows(pool, quick, icc=0.026, iee=0.025):
    """Peak per rail for each listed J4 rise time and soft-start VGS(th) corner, with the typical DC-bias capacitance
    ('bias') and with every MLCC at C0 x 1.1 and no bias derating ('max')."""
    rises = INRUSH_RISES if not quick else (1e-6, 1e-2)
    vths = FET_VTH if not quick else ('typ',)
    tasks = [(r, cm, icc, iee, v) for cm in ('bias', 'max') for r in rises for v in vths]
    return pmap(pool, inrush_task, tasks)


def entry_drop(vth, i_load=0.040, vp=11.4):
    """Entry drop J4 -> VCC/VEE at the 40 mA steady limit (DC operating point, 50 C, fusible at +5 %)."""
    m = model()
    c = Cond(vp=vp, vn=vp, temp=50, fet_vth=vth, dev={e[1]: 0.05 for e in m.sup if e[0] == 'R' and e[5] == 'fusible'},
             extra=[f'ILP vcc 0 DC {i_load}', f'ILN 0 vee DC {i_load}'])
    out, _ = circuit.run(circuit.deck(m.sup, c, '.control\nop\necho BEGIN x\nprint v(vcc) v(vee)\necho END\n.endc'))
    x = circuit.parse_prints(out)['x']
    return {'vth': vth, 'drop_pos_V': vp - x['v(vcc)'], 'drop_neg_V': vp + x['v(vee)']}


def reversal_rows():
    """J4 reversed (POS_RAW at -12.6 V, NEG_RAW at +12.6 V) into the supply bench with the IC load as resistors."""
    m = model()
    out = []
    for temp in (25, 50):
        c = Cond(vp=-12.6, vn=-12.6, temp=temp, extra=['RLP vcc 0 450', 'RLN 0 vee 450'])
        an = '.control\nop\necho BEGIN x\nprint v(vcc) v(vee) i(vpos) i(vneg)\necho END\n.endc'
        o, _ = circuit.run(circuit.deck(m.sup, c, an))
        r = circuit.parse_prints(o)['x']
        out.append({'temp': temp, 'vcc_V': r['v(vcc)'], 'vee_V': r['v(vee)'], 'i_pos_A': r['i(vpos)'], 'i_neg_A': r['i(vneg)']})
    return out


# ---------------------------------------------------------------- driver

def pmap(pool, fn, jobs):
    if pool is None:
        return [fn(j) for j in jobs]
    return pool.map(fn, jobs, chunksize=1)


def flatten(xs):
    out = []
    for x in xs:
        out.extend(x if isinstance(x, list) else [x])
    return out


def write_csv(path, rows):
    rows = [{k: v for k, v in r.items() if not k.startswith('_')} for r in rows]
    if not rows:
        path.write_text('')
        return
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with path.open('w', newline='') as f:
        w = csv.DictWriter(f, keys, lineterminator='\n')
        w.writeheader()
        for r in rows:
            w.writerow({k: (f'{v:.9g}' if isinstance(v, float) else v) for k, v in r.items()})


def solved(rows, label, gates):
    """Drop unsolved vectors from a gate's evidence and report them as their own NOT RUN row."""
    bad = [r for r in rows if r.get('unsolved')]
    if bad:
        gates.append(gate(f'{label}: vectors without a transient solution', 'as parent gate', '-',
                          '; '.join(f"id {r['id']} | {r['batch']}" for r in bad[:20]) + (' ...' if len(bad) > 20 else ''),
                          'NOT RUN', FID_SIG, f'{len(bad)} vectors; ngspice aborts even after batch splitting.'))
    return [r for r in rows if not r.get('unsolved')]


def gate(name, limit, worst, vector, status, fidelity, note=''):
    return {'gate': name, 'limit': limit, 'worst': worst, 'worst_vector': vector, 'status': status,
            'model_fidelity': fidelity, 'note': note}


FID_SIG = ('OPAx197 TI vendor PSpice (noise generators neutralised); TMUX7412F behavioural substitute; BAV199/1N4148W '
           'datasheet-fitted substitutes; ideal VCC/VEE/REF5/REFN5 fixture values from the supply and REF5050 benches')
FID_REF = 'REF5050 TI vendor PSpice (noise neutralised, node-62 aid); OPAx197 vendor; ideal VCC/VEE fixture'
FID_CMP = 'LM393B via TI LM2903B vendor PSpice; ' + FID_SIG
FID_SUP = ('SS14 and AO3401A/AO3400A datasheet-fitted substitutes (level-1 FETs, VGS(th) min/typ/max); downstream ICs as '
           'rail-scaled current sinks')


BIG = ('dc-grid.csv', 'mc.csv', 'ordered-grid.csv')


def record(out: Path):
    """Copy one run's summaries into results/ (large per-vector CSVs gzipped with a fixed mtime)."""
    rec = HERE / 'results'
    rec.mkdir(exist_ok=True)
    # Replace the previous recorded run (top-level files only; results/history/ keeps earlier baselines).
    for p in rec.iterdir():
        if p.is_file():
            p.unlink()
    for p in sorted(out.iterdir()):
        if p.name in BIG:
            with p.open('rb') as src, gzip.GzipFile(rec / (p.name + '.gz'), 'wb', mtime=0) as dst:
                shutil.copyfileobj(src, dst)
        elif p.suffix in ('.json', '.csv', '.gz', '.log'):
            shutil.copy(p, rec / p.name)


class guard:
    """Run one gate block; a crash becomes a NOT RUN row with the error instead of aborting every later gate."""

    def __init__(self, name, gates):
        self.name, self.gates = name, gates

    def __enter__(self):
        return self

    def __exit__(self, kind, exc, tb):
        if exc is None or not isinstance(exc, Exception):
            return False
        lines = [ln for ln in str(exc).splitlines() if re.search(r'rror|Timestep|singular|implausible', ln)]
        self.gates.append(gate(f'{self.name} gate block', 'as specified', '-', '-', 'NOT RUN', 'simulation aborted',
                               (lines[0] if lines else repr(exc))[:300]))
        print(f'gate block {self.name} aborted: {exc!r}'[:400], file=sys.stderr)
        return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('--quick', action='store_true')
    ap.add_argument('--gates', default='all')
    ap.add_argument('--mc', type=int, default=1000)
    ap.add_argument('--record', action='store_true')
    a = ap.parse_args()
    if fetch.verify():
        print('\n'.join(fetch.verify()), file=sys.stderr)
        print('Vendor models missing: run python3 hardware/shared/sim/models/fetch.py (network) first.', file=sys.stderr)
        return 3
    out = a.out
    out.mkdir(parents=True, exist_ok=True)
    (out / 'retries.log').write_text('')
    os.environ['AO_SIM_RETRY_LOG'] = str(out / 'retries.log')
    t0 = time.time()
    m = model()
    vectors = stimuli()
    want = set(a.gates.split(',')) if a.gates != 'all' else None

    def on(g):
        return want is None or g in want

    pool = Pool(a.jobs) if a.jobs > 1 else None
    gates = []
    data = {}
    worst_waves = {}
    # Bench supply/ref fixtures for nominal reporting
    if on('dc'):
        with guard('dc', gates):
            jobs = attach_refs(pool, dc_jobs(vectors, a.quick))
            rows = flatten(pmap(pool, dc_batch, jobs))
            stress_names = {j['name'] for j in jobs if j.get('stress')}
            write_csv(out / 'dc-grid.csv', rows)
            rows = solved(rows, 'DC grid', gates)
            data['dc'] = rows
            acc = [r for r in rows if r['batch'] not in stress_names and abs(r['ideal']) <= 9]
            w = max(acc, key=lambda r: abs(r['err_mV']))
            gates.append(gate('Combined loaded error |S|<=9 V, Rs 0/100 ohm', '<=100 mV', f"{abs(w['err_mV']):.2f} mV",
                              f"id {w['id']} g={w['g']} IN={w['in']} M={w['manual']} CV={w['cv']} | {w['batch']}",
                              'PASS' if abs(w['err_mV']) <= 100 else 'FAIL', FID_SIG,
                              'Includes +-9 V cases 142/143 and the seven frozen cases. Loads 100p..2.2n are DC-irrelevant.'))
            st = [r for r in rows if r['batch'] in stress_names and abs(r['ideal']) <= 9]
            if st:
                w2 = max(st, key=lambda r: abs(r['err_mV']))
                gates.append(gate('Rs 1 kOhm loaded error (report only)', 'report', f"{abs(w2['err_mV']):.2f} mV",
                                  f"id {w2['id']} | {w2['batch']}", 'REPORT', FID_SIG))
            # gain, CV unity, centre and manual endpoints from the same rows
            gain_rows, man_rows = [], []
            for b in sorted({r['batch'] for r in rows if r['batch'] not in stress_names}):
                rb = {(r['g'], r['in'], r['manual'], r['cv']): r for r in rows if r['batch'] == b}
                for g in (-1, -0.5, 0, 0.5, 1):
                    p, n = rb.get((g, 5.0, 0.0, 0.0)), rb.get((g, -5.0, 0.0, 0.0))
                    if p and n:
                        gain_rows.append({'batch': b, 'kind': 'gain', 'g': g,
                                          'measured': (p['v(out_tip)'] - n['v(out_tip)']) / 10})
                p, n = rb.get((0, 0.0, 0.0, 5.0)), rb.get((0, 0.0, 0.0, -5.0))
                if p and n:
                    gain_rows.append({'batch': b, 'kind': 'cv', 'g': 1.0, 'measured': (p['v(out_tip)'] - n['v(out_tip)']) / 10})
                for mv in (-5.0, 0.0, 5.0):
                    r = rb.get((0, 0.0, mv, 0.0))
                    if r:
                        man_rows.append({'batch': b, 'manual': mv, 'out_V': r['v(out_tip)'], 'err_mV': r['err_mV']})
            write_csv(out / 'gain.csv', gain_rows)
            write_csv(out / 'manual.csv', man_rows)
            if gain_rows:
                wg = max(gain_rows, key=lambda r: abs(r['measured'] - r['g']))
                cen = max((r for r in gain_rows if r['kind'] == 'gain' and r['g'] == 0), key=lambda r: abs(r['measured']))
                gates.append(gate('Gain and CV unity (electrical fractions)', '|gain-g|<=0.005 V/V, centre |gain|<=0.005',
                                  f"{abs(wg['measured'] - wg['g']):.5f} (centre {abs(cen['measured']):.5f})",
                                  f"{wg['kind']} g={wg['g']} | {wg['batch']}",
                                  'PASS' if abs(wg['measured'] - wg['g']) <= 0.005 and abs(cen['measured']) <= 0.005 else 'FAIL',
                                  FID_SIG, 'Physical end stops and marked centre need the bench (NOT RUN).'))
            if any(r['manual'] != 0 for r in man_rows) and any(r['manual'] == 0 for r in man_rows):
                we = max((r for r in man_rows if r['manual'] != 0), key=lambda r: abs(r['err_mV']))
                wc = max((r for r in man_rows if r['manual'] == 0), key=lambda r: abs(r['err_mV']))
                gates.append(gate('Manual offset endpoints / centre (inputs grounded via Rs)', '+-5 V within 35 mV, centre 15 mV',
                                  f"{abs(we['err_mV']):.2f} mV / {abs(wc['err_mV']):.2f} mV",
                                  f"M={we['manual']} | {we['batch']}",
                                  'PASS' if abs(we['err_mV']) <= 35 and abs(wc['err_mV']) <= 15 else 'FAIL', FID_SIG))
    if on('ordered'):
        with guard('ordered', gates):
            jobs = attach_refs(pool, ordered_jobs(vectors, a.quick))
            rows = flatten(pmap(pool, dc_batch, jobs))
            write_csv(out / 'ordered-grid.csv', rows)
            rows = solved(rows, 'R01 ordered', gates)
            data['ordered'] = rows
            acc = [r for r in rows if abs(r['ideal']) <= 9]
            sat = [r for r in rows if abs(r['ideal']) > 9]
            w = max(acc, key=lambda r: abs(r['err_mV']))
            bad = [r for r in sat if r['v(out_tip)'] * r['ideal'] <= 0 or abs(r['v(out_tip)']) < 9.0]
            gates.append(gate('R01 grid in supplied order incl. over-range vectors', '<=100 mV for |S|<=9 V; '
                              'over-range keeps polarity', f"{abs(w['err_mV']):.2f} mV; over-range min |OUT| "
                              f"{min(abs(r['v(out_tip)']) for r in sat):.3f} V, max {max(abs(r['v(out_tip)']) for r in sat):.3f} V",
                              f"id {w['id']} | {w['batch']}", 'PASS' if abs(w['err_mV']) <= 100 and not bad else 'FAIL', FID_SIG,
                              'Same 2 ms hold/last 25 % window as the DC grid; over-range rows are reported, not accuracy-gated.'))
    if on('mc'):
        with guard('mc', gates):
            jobs = attach_refs(pool, mc_jobs(vectors, 20 if a.quick else a.mc), analytic=True)
            chk = []
            for j in jobs[:2]:
                c = cond_from(j['cond'])
                vcc, vee = rails_for(c.vp, c.vn, c.temp)
                r5_model = refs_for(Cond(vp=c.vp, vn=c.vn, temp=c.temp), vcc, vee)[0]
                full = refs_for(replace(c, ref_err=c.ref_err - (r5_model - 5.0)), vcc, vee)
                chk.append({'draw': j['name'], 'ref5_bench': full[0], 'ref5_analytic': j['refs'][0],
                            'refn5_bench': full[1], 'refn5_analytic': j['refs'][1],
                            'max_diff_uV': max(abs(full[0] - j['refs'][0]), abs(full[1] - j['refs'][1])) * 1e6})
            write_csv(out / 'ref-analytic-check.csv', chk)
            rows = flatten(pmap(pool, dc_batch, jobs))
            write_csv(out / 'mc.csv', rows)
            rows = solved(rows, 'Monte Carlo', gates)
            acc = [r for r in rows if abs(r['ideal']) <= 9]
            w = max(acc, key=lambda r: abs(r['err_mV']))
            gates.append(gate(f'Monte Carlo seed {SEED}, {len(jobs)} draws, nominal case, {len(jobs[0]["vectors"])} vectors', '<=100 mV',
                              f"{abs(w['err_mV']):.2f} mV", f"id {w['id']} | {w['batch']}",
                              'PASS' if abs(w['err_mV']) <= 100 else 'FAIL', FID_SIG,
                              'Draw parameters are reproduced from the seed by mc_draw(); see README for the subset.'))
    if on('ref'):
        with guard('ref', gates):
            rows = reference_gate(a.quick)
            write_csv(out / 'reference.csv', rows)
            w = max(rows, key=lambda r: max(abs(r['err5_mV']), abs(r['errn5_mV'])))
            ww = max(abs(w['err5_mV']), abs(w['errn5_mV']))
            gates.append(gate('REF5/REFN5 loaded accuracy incl. FF sink (~5 mA via R5)', 'within 12 mV', f'{ww:.2f} mV',
                              f"vp{w['vp']} vn{w['vn']} T{w['temp']} corner{w['corner']} FF {w['ff_ohm']} ohm",
                              'PASS' if ww <= 12 else 'FAIL', FID_REF,
                          'REF5050 placed at the absolute data-sheet bound (0.05 % + 3 ppm/K); RN1 elements opposing '
                          '0.05 % matching + 5 ppm/K tracking, package 0.05 %/5 ppm/K; U1C/U1D +-100 uV.'))
            stk = max(max(abs(r['err5_mV']), abs(r['errn5_mV'])) + abs(r['model_offset_mV']) for r in rows)
            gates.append(gate('REF accuracy if the vendor model offset is stacked on the bound (report)', 'report',
                          f'{stk:.2f} mV', 'same corners', 'REPORT', FID_REF,
                          'Shows the sensitivity to treating the model nominal (+2.4 mV) as additional error.'))
            st = pmap(pool, startup_task, startup_jobs(a.quick))
            for r in st:
                if r.get('_wave'):
                    worst_waves['ref-startup-pos-first-11v4'] = (['t', 'v(ref5)', 'v(refn5)', 'i(vccb)', 'i(veeb)'], r['_wave'])
                r.pop('_wave', None)
            write_csv(out / 'reference-startup.csv', st)
            failed = [r for r in st if r.get('error')]
            st = [r for r in st if not r.get('error')]
            if failed:
                gates.append(gate('Reference start-up cases without a transient solution', 'as below', '-',
                                  '; '.join(f"vp{r['vp']} vn{r['vn']} T{r['temp']} {r['seq']} FF {r['ff_ohm']}" for r in failed),
                                  'NOT RUN', FID_REF, failed[0]['error']))
            ts = [r['t_within_12mV_s'] for r in st]
            wt = max(st, key=lambda r: r['t_within_12mV_s'] if r['t_within_12mV_s'] is not None else 1e9)
            gates.append(gate('REF start within 12 mV band (from last rail ramp end)', '<=100 ms',
                              f"{wt['t_within_12mV_s'] * 1e3:.1f} ms" if wt['t_within_12mV_s'] is not None else 'not reached',
                              f"vp{wt['vp']} vn{wt['vn']} T{wt['temp']} {wt['seq']} FF {wt['ff_ohm']} ohm",
                              'PASS' if all(t is not None and t <= 0.1 for t in ts) else 'FAIL', FID_REF,
                              f'VCC ramps from {benches.START_V} V (model aborts below ~1.7 V), 1 ms ramp, plus symmetric '
                              f'{SOFT_RAMP * 1e3:g} ms ramps for the A20 soft-start (1.2x slower ramp as the solver fallback, recorded in ramp_s); time counted from the end of the later rail ramp. '
                              f"Slowest soft-start case {max([(r['t_within_12mV_s'] or 0) for r in st if (r.get('ramp_s') or 0) >= SOFT_RAMP] or [0]) * 1e3:.1f} ms."))
            ex = max(st, key=lambda r: max(r['ref5_max_V'], -r['refn5_min_V']))
            exv = max(ex['ref5_max_V'], -ex['refn5_min_V'])
            gates.append(gate('Reference excursion incl. asymmetric sequencing (50 ms rail skew)', 'no excursion beyond +-5.3 V',
                              f'{exv:.4f} V', f"vp{ex['vp']} vn{ex['vn']} T{ex['temp']} {ex['seq']} FF {ex['ff_ohm']} ohm",
                              'PASS' if exv <= 5.3 else 'FAIL', FID_REF, f'Same {benches.START_V} V VCC start caveat.'))
    if on('clip'):
        with guard('clip', gates):
            jobs = []
            cases = [((11.4, 11.4), 0), ((12.6, 12.6), 50), ((11.4, 12.6), 25), ((12.6, 11.4), 25)] if not a.quick else [((12.0, 12.0), 25)]
            for ((vp, vn), t), s, pol in itertools.product(cases, (1, -1), (1, -1)):
                jobs.append({'name': f'clip vp{vp} vn{vn} T{t} vos{s:+d} pol{pol:+d}', 'pol': pol,
                             'cond': cond_dict(vp=vp, vn=vn, temp=t, vos={'U4A': s * circuit.CMP_VOS_MAX, 'U4B': s * circuit.CMP_VOS_MAX})})
            rows = pmap(pool, clip_job, jobs)
            write_csv(out / 'clip.csv', rows)
            bad = [r for r in rows if r['onset_V'] is None or not 9.90 <= r['onset_V'] <= 10.10 or r['release_V'] is None
                   or abs(r['onset_V'] - r['release_V']) > 0.1 or r['crossings'] != 2 or r['sink_at_onset_mA'] < 0.5]
            w = max(rows, key=lambda r: abs((r['onset_V'] or 0) - 10))
            gates.append(gate('Clip onset (pre-isolation OUT_INTERNAL)', '9.90-10.10 V, >=0.5 mA sink, release within 100 mV, no extra crossings',
                              f"onset {w['onset_V']:.4f} V, release {w['release_V']} V" if w['onset_V'] else 'no onset',
                              w['name'], 'PASS' if not bad else 'FAIL', FID_CMP,
                              'REF5/REFN5 fixture at nominal-corner REF bench values; LM393B Vos corners +-2.5 mV (25 C max).'))
    if on('overload'):
        with guard('overload', gates):
            jobs = []
            rails = [(11.4, 11.4), (12.6, 12.6), (11.4, 12.6), (12.6, 11.4)] if not a.quick else [(12.0, 12.0)]
            loads = [(1e4, 0.0), (1e4, 2.2e-9), (1e5, 2.2e-9)] if not a.quick else [(1e4, 2.2e-9)]
            for (vp, vn), (rl, cl), pol, same in itertools.product(rails, loads, (1, -1), (True, False)):
                tgt = 2 * pol if same else -2 * pol
                jobs.append({'name': f'ov vp{vp} vn{vn} RL{rl:.0f} CL{cl:g} pol{pol:+d} tgt{tgt:+d}', 'pol': pol, 'target': tgt,
                             'cond': cond_dict(vp=vp, vn=vn, rl=rl, cl=cl)})
            stress = []
            if not a.quick:
                for pol, same in itertools.product((1, -1), (True, False)):
                    tgt = 2 * pol if same else -2 * pol
                    stress.append({'name': f'ov-stress vp12 vn12 RL10000 CL1e-08 pol{pol:+d} tgt{tgt:+d}', 'pol': pol, 'target': tgt,
                                   'cond': cond_dict(rl=1e4, cl=10e-9), 'stress': True})
            rows = pmap(pool, overload_job, jobs + stress)
            main_rows = [r for r in rows if not r['name'].startswith('ov-stress')]
            w = max(main_rows, key=lambda r: r['recovery_us'])
            # half-step convergence check on the worst case
            chk = overload_job({**next(j for j in jobs if j['name'] == w['name']), 'tmax': 1e-6, 'wave': True})
            worst_waves['overload'] = chk.pop('_wave')
            rows.append({**chk, 'name': chk['name'] + ' [half-step check]'})
            write_csv(out / 'overload.csv', rows)
            ok = all(r['recovery_us'] <= 1000 and r['held_ms_after'] >= 10 and r['clip_led_mA_during'] >= 0.5 for r in main_rows)
            gates.append(gate('Overload +-15 V 100 ms -> +-2 V recovery', 'within 20 mV in <=1 ms, hold 10 ms, CLIP asserted',
                              f"{w['recovery_us']:.1f} us (half-step {chk['recovery_us']:.1f} us)", w['name'],
                              'PASS' if ok else 'FAIL', FID_CMP, f"Rail limits at tip {min(r['overload_tip_V'] for r in main_rows):.3f} / "
                              f"{max(r['overload_tip_V'] for r in main_rows):.3f} V; input clamps carry no current (overload is summed internally)."))
            st = [r for r in rows if r['name'].startswith('ov-stress')]
            if st:
                ws = max(st, key=lambda r: r['recovery_us'])
                gates.append(gate('Overload recovery at 10 nF (stress, report)', 'report', f"{ws['recovery_us']:.1f} us", ws['name'], 'REPORT', FID_CMP))
    if on('step'):
        with guard('step', gates):
            jobs = []
            loads = [(1e4, 0.0), (1e4, 100e-12), (1e4, 1e-9), (1e4, 2.2e-9), (1e5, 2.2e-9)] if not a.quick else [(1e4, 2.2e-9)]
            for (rl, cl), pol in itertools.product(loads, (1, -1)):
                jobs.append({'name': f'step RL{rl:.0f} CL{cl:g} pol{pol:+d}', 'pol': pol, 'cond': cond_dict(rl=rl, cl=cl)})
            stress = [] if a.quick else [{'name': f'step-stress RL10000 CL1e-08 pol{p:+d}', 'pol': p, 'cond': cond_dict(rl=1e4, cl=10e-9),
                                          'stop': 1.1e-3} for p in (1, -1)]
            rows = pmap(pool, step_job, jobs + stress)
            main_rows = [r for r in rows if not r['name'].startswith('step-stress')]
            w = max(main_rows, key=lambda r: (r['overshoot_pct'], r['settle_1pct_us']))
            chk = step_job({**next(j for j in jobs if j['name'] == w['name']), 'tmax': 25e-9, 'wave': True})
            worst_waves['step'] = chk.pop('_wave')
            rows.append({**chk, 'name': chk['name'] + ' [half-step check]'})
            write_csv(out / 'step.csv', rows)
            ok = all(r['overshoot_pct'] <= 15 and r['settle_1pct_us'] <= 100 for r in main_rows)
            gates.append(gate('Step 0 -> +-5 V (1 us rise), g=+1', '<=15 % overshoot, 1 % in 100 us',
                              f"{max(r['overshoot_pct'] for r in main_rows):.2f} %, {max(r['settle_1pct_us'] for r in main_rows):.1f} us",
                              w['name'], 'PASS' if ok else 'FAIL', FID_SIG))
            st = [r for r in rows if r['name'].startswith('step-stress')]
            if st:
                gates.append(gate('No sustained oscillation at 10 nF', 'late p-p ~0', f"{max(r['late_pp_mV'] for r in st):.3f} mV p-p (last 100 us)",
                                  max(st, key=lambda r: r['late_pp_mV'])['name'],
                                  'PASS' if max(r['late_pp_mV'] for r in st) < 1.0 else 'FAIL', FID_SIG))
    if on('stability'):
        with guard('stability', gates):
            jobs = []
            fb = {'U1A': 'in_buffer', 'U1B': 'offset_buffer', 'U1C': 'ref5', 'U1D': 'ref_inv', 'U2A': 'atten_sj',
                  'U2B': 'manual_offset', 'U2C': 'sum_sj', 'U2D': 'inv_sj', 'U3A': 'out_fb', 'U3B': 'lin_sns',
                  'U3C': 'lcv_sns', 'U3D': 'lout_sns'}
            for sec in OPAS:
                loads = [(1e4, 0.0), (1e4, 2.2e-9), (1e5, 0.0), (1e4, 10e-9)] if sec == 'U3A' else [(1e4, 2.2e-9)]
                biases = [(0, 0)]
                if sec in ('U1C', 'U1D'):
                    biases = [(0, 0), (0, 5.0)]
                if sec in ('U3B', 'U3C', 'U3D', 'U3A'):
                    biases = [(-5, 0), (-2.5, 0), (-1, 0), (1, 0), (2.5, 0), (5, 0)] if sec != 'U3A' else [(0, 0)]
                for (rl, cl), (vin, rb) in itertools.product(loads, biases):
                    jobs.append({'name': f'{sec} RL{rl:.0f} CL{cl:g} bias{vin:+g}' + (f' ref{rb:g}' if rb else ''),
                                 'sec': sec, 'fbnet': fb[sec], 'bias': vin, 'ref_bias': rb,
                                 'cond': cond_dict(rl=rl, cl=cl, a=1.0), 'stress': cl >= 10e-9})
            rows = []
            for r in pmap(pool, safe_stability, jobs):
                rows.append(r)
            write_csv(out / 'stability.csv', rows)
            main_rows = [r for r, j in zip(rows, jobs) if not j['stress']]
            notrun = [r for r in main_rows if r.get('error')]
            ran = [r for r in main_rows if not r.get('error')]
            bad = [r for r in ran if r.get('pm_deg') is None or r['pm_deg'] < 50 or (r.get('gm_db') is not None and r['gm_db'] < 8)]
            w = min(ran, key=lambda r: r['pm_deg'] if r.get('pm_deg') is not None else -1e9)
            wg = min((r for r in ran if r.get('gm_db') is not None), key=lambda r: r['gm_db'], default=None)
            pm = f"{w['pm_deg']:.1f} deg" if w.get('pm_deg') is not None else 'no 0 dB crossing'
            gates.append(gate('Loop stability, every amplifier loop (Middlebrook injection at the output)', 'PM>=50 deg, GM>=8 dB',
                              f"PM {pm} ({w['name']}); GM {wg['gm_db']:.1f} dB ({wg['name']})" if wg else f'PM {pm}',
                              w['name'], 'FAIL' if bad else 'PASS', FID_SIG,
                              f'{len(ran)} cases. Bridge drivers at +-1/+-2.5/+-5 V monitor input (dead zone at 0 V by design); '
                              'REF buffers at 0 V and at the 5 V REF_RAW bias (transient-primed operating point where '
                              'ngspice op fails; op_hint column).'))
            if notrun:
                gates.append(gate('Loop stability, cases without a DC operating point', 'PM>=50 deg, GM>=8 dB', '-',
                                  '; '.join(r['name'] for r in notrun), 'NOT RUN', FID_SIG,
                                  'ngspice finds no operating point for these loop benches; transient step/overload runs '
                                  'exercise the same loops.'))
            st = [r for r, j in zip(rows, jobs) if j['stress']]
            if st:
                gates.append(gate('Sense loop at 10 nF (stress, report)', 'report', f"PM {st[0].get('pm_deg')}", st[0]['name'], 'REPORT', FID_SIG))
    if on('freq'):
        with guard('freq', gates):
            jobs = []
            loads = [(1e4, 0.0), (1e4, 100e-12), (1e4, 1e-9), (1e4, 2.2e-9), (1e5, 2.2e-9)] if not a.quick else [(1e4, 2.2e-9)]
            for (rl, cl), (port, ga) in itertools.product(loads, (('J1', 1.0), ('J1', 0.0), ('J2', 0.5))):
                jobs.append({'name': f'freq {port} a{ga} RL{rl:.0f} CL{cl:g}', 'port': port, 'cond': cond_dict(rl=rl, cl=cl, a=ga)})
            rows = pmap(pool, freq_job, jobs)
            write_csv(out / 'freq.csv', rows)
            dev = max(max(abs(r['dev_max_dB_to_20k']), abs(r['dev_min_dB_to_20k'])) for r in rows)
            f3 = min((r['f_3dB_Hz'] if isinstance(r['f_3dB_Hz'], float) else 1e6) for r in rows)
            wr = max(rows, key=lambda r: max(abs(r['dev_max_dB_to_20k']), abs(r['dev_min_dB_to_20k'])))
            gates.append(gate('Frequency response 10 Hz-1 MHz, g=+-1 and CV', '+-0.5 dB to 20 kHz, -3 dB >= 50 kHz',
                              f'{dev:.3f} dB, f-3dB min {f3:.0f} Hz', wr['name'], 'PASS' if dev <= 0.5 and f3 >= 50e3 else 'FAIL',
                              FID_SIG, 'Small-signal AC at the zero-input operating point; 100 mV peak is within the linear range.'))
    if on('zin'):
        with guard('zin', gates):
            jobs = []
            for port, t, lks in itertools.product(('J1', 'J2'), ((0, 25, 50) if not a.quick else (25,)), (0.0, LKS_MAX)):
                jobs.append({'name': f'zin {port} T{t} lks{lks}', 'port': port, 'cond': cond_dict(temp=t, lks=lks, rs_in=0, rs_cv=0, ron=25.0)})
            for port in ('J1', 'J2'):
                jobs.append({'name': f'zin-off {port} T25', 'port': port, 'off': True, 'cond': cond_dict(rs_in=0, rs_cv=0)})
            rows = pmap(pool, zin_job, jobs)
            write_csv(out / 'zin.csv', rows)
            on_rows = [r for r in rows if not r['off']]
            dc = [x for r in on_rows for x in (r['z_dc_1V_ohm'], r['z_dc_5V_ohm'])]
            ac = [r['z_1kHz_ohm'] for r in on_rows]
            wd = min(on_rows, key=lambda r: min(r['z_dc_1V_ohm'], r['z_dc_5V_ohm']))
            gates.append(gate('Input impedance DC (incremental +-1, +-5 V)', '98-102 kOhm', f'{min(dc) / 1e3:.3f}-{max(dc) / 1e3:.3f} kOhm',
                              wd['name'], 'PASS' if all(98e3 <= z <= 102e3 for z in dc) else 'FAIL', FID_SIG,
                              'Clamp leakage at the fitted BAV199 maximum (lks 1) and at zero.'))
            gates.append(gate('Input impedance |Z| at 1 kHz', '95-105 kOhm', f'{min(ac) / 1e3:.3f}-{max(ac) / 1e3:.3f} kOhm', '-',
                              'PASS' if all(95e3 <= z <= 105e3 for z in ac) else 'FAIL', FID_SIG))
            off = [r for r in rows if r['off']]
            if off:
                gates.append(gate('Off-state input impedance (powered, switches commanded off via SW_EN = 0 V)', 'record (no limit)',
                                  f"DC {min(min(r['z_dc_1V_ohm'], r['z_dc_5V_ohm']) for r in off):.3g} ohm; 1 kHz "
                                  f"{min(r['z_1kHz_ohm'] for r in off) / 1e6:.2f} MOhm", '-', 'REPORT',
                                  'TMUX7412F behavioural substitute: off source = 10 pF + 1 pS + constant leakage; the DC '
                                  'figure is the substitute, not a data-sheet value',
                                  'Data sheet bounds instead: IS(OFF) +-2 nA max at +-10 V (-40..85 C, +-15 V table) gives '
                                  '>=5 GOhm. Unpowered off-state impedance is not modelled (see the isolation row).'))
    if on('lamps'):
        with guard('lamps', gates):
            jobs = []
            for t, s in itertools.product(((0, 25, 50) if not a.quick else (25,)), (1, -1)):
                dev = {rname(f'{x}_SNS', 'AGND'): s * 0.01 for x in ('LIN', 'LCV', 'LOUT')}
                dev.update({rname(top, f'{x}_HALF'): -s * 0.01 for top, x in
                            (('IN_BUFFER', 'LIN'), ('OFFSET_BUFFER', 'LCV'), ('OUT_INTERNAL', 'LOUT'))})
                jobs.append({'name': f'lamps T{t} corner{s:+d}', 'cond': cond_dict(temp=t, dev=dev, lks=LKS_MAX)})
            rows = flatten(pmap(pool, lamp_job, jobs))
            write_csv(out / 'lamps.csv', rows)
            res = lamp_eval(rows)
            gates.append(gate('Lamp currents, IN, CV and OUT monitors (OUT swept via CV at g=0)',
                              '5 V: 0.40-0.65 mA, mismatch <=15 %, zero <=10 uA, monotonic', res['worst'], res['vector'],
                              res['status'], FID_SIG + '; LED fitted to typical IF-VF curve',
                              'Brightness, bleed and lamp-switching coupling into jack DC need hardware (NOT RUN).'))
            data['lamps'] = rows
    if on('faults'):
        with guard('faults', gates):
            jobs = []
            for jack, force in itertools.product(('J1', 'J2', 'J3'), (-12.0, 0.0, 12.0)):
                jobs.append({'name': f'fault {jack} {force:+g} V via 1k', 'jack': jack, 'force': force, 'healthy_in': 2.0,
                             'cond': cond_dict(ron=25.0, lks=LKS_MAX)})
            rows = pmap(pool, fault_job, jobs)
            write_csv(out / 'faults.csv', rows)
            shifts = [abs(r[k]) for r in rows for k in ('in_buffer_shift_mV', 'cv_buffer_shift_mV') if r.get(k) is not None]
            w = max(rows, key=lambda r: max(abs(r.get('in_buffer_shift_mV') or 0), abs(r.get('cv_buffer_shift_mV') or 0)))
            gates.append(gate('Healthy input shift during other-jack forcing +-12 V via 1 kOhm (powered)', '<10 mV',
                              f'{max(shifts):.3f} mV', w['name'], 'PASS' if max(shifts) < 10 else 'FAIL',
                              FID_SIG + ' (TMUX fault behaviour is a behavioural substitute)'))
            sh = flatten(pmap(pool, short_job, [{'name': f'short vp{v} vn{v}', 'cond': cond_dict(vp=v, vn=v)} for v in (12.6,)]))
            write_csv(out / 'short.csv', sh)
            ws = max(sh, key=lambda r: max(r['icc_A'], r['iee_A']))
            gates.append(gate('Output jack short, steady rail current (fixture rails)', '<=60 mA per rail',
                              f"{max(ws['icc_A'], ws['iee_A']) * 1e3:.2f} mA", ws['name'] + f" pol {ws['pol']}",
                              'PASS' if max(ws['icc_A'], ws['iee_A']) <= 0.060 else 'FAIL', FID_SIG,
                              f"R25+R26 dissipation {ws['r25_r26_W'] * 1e3:.1f} mW. REF bench current added in the supply-current gate."))
            rev = reversal_rows()
            write_csv(out / 'reversal.csv', rev)
            gates.append(gate('Supply reversal at J4 (series Schottky blocks)', 'no rating violation (report)',
                              f"VCC {rev[-1]['vcc_V']:.3f} V, VEE {rev[-1]['vee_V']:.3f} V, I {max(abs(r['i_pos_A']) for r in rev) * 1e6:.1f} uA",
                              'T50', 'REPORT', FID_SUP, 'Downstream IC reverse behaviour not modelled; leakage is the fitted SS14 model.'))
            gates.append(gate('Unpowered isolation (rails grounded/floating, jack forced 0/+-12 V), rail loss, missing wiper, open sense, latch',
                              '<=10 uA per tip, floating rails <0.3 V, no latch', '-', '-', 'NOT RUN',
                              'no model represents the unpowered tip path: TI offers only an IBIS model for TMUX7412F and the '
                              'project substitute has no powered-off source leakage',
                              'Every tip meets the TMUX7412F source pin first (S1/S2 for IN/CV, S3/S4 for OUT), so the tip current '
                              'is the powered-off source leakage. SCDS404B section 7.6 lists IS(FA) Grounded and IS(FA) Floating '
                              'as +-125 uA typical at VS = +-60 V (-40..125 C), with no maximum and no curve versus VS. That '
                              'figure alone neither meets nor rules out 10 uA at +-12 V (a resistive scaling would give about '
                              '25 uA); bench measurement is required.'))
    if on('supply'):
        with guard('supply', gates):
            sup = supply_eval(pool, a.quick)
            write_csv(out / 'supply.csv', sup['rows'])
            gates.append(gate('Steady supply current per rail incl. lamps and CLIP LED', '<=40 mA', sup['worst'], sup['vector'],
                              sup['status'], FID_CMP + '; plus REF bench current'))
            inr = inrush_rows(pool, a.quick, max(r['icc_A'] for r in sup['rows']), max(r['iee_A'] for r in sup['rows']))
            write_csv(out / 'inrush.csv', inr)
            for cm, label in (('bias', 'typical DC-bias capacitance'), ('max', 'MLCC at C0 x 1.1, no bias derating')):
                listed = [r for r in inr if r['cap_model'] == cm]
                per = {}
                for r in listed:
                    per[r['rise_s']] = max(per.get(r['rise_s'], 0), r['peak_pos_A'], r['peak_neg_A'])
                wi = max(listed, key=lambda r: max(r['peak_pos_A'], r['peak_neg_A']))
                late = max(max(r['pos_at_100ms_A'], r['neg_at_100ms_A']) for r in listed)
                gates.append(gate(f'Inrush per rail vs J4 rise time, soft-start fitted ({label})', '<=150 mA, <40 mA within 100 ms',
                                  '; '.join(f"{k * 1e3:g} ms: {v * 1e3:.0f} mA" for k, v in sorted(per.items()))
                                  + f'; at 100 ms {late * 1e3:.1f} mA',
                                  f"worst {wi['rise_s'] * 1e3:g} ms rise, VGS(th) {wi['vth']}",
                                  'PASS' if all(r['pass'] for r in listed) else 'FAIL', FID_SUP,
                                  'Every listed J4 rise time at each soft-start VGS(th) corner (min/typ/max) is gated; LIMITS.md '
                                  'states no rise time. Cable inductance, PSU current limit and the REF start-up current are not '
                                  'in this bench (the A15 reference study reports the latter).'))
            ramp = max(r['ramp_to_10v9_ms'] for r in inr)
            gates.append(gate('Soft-start rail ramp, J4 start to |rail| 10.9 V (report)', 'report', f'{ramp:.1f} ms (longest)',
                              'all inrush rows', 'REPORT' if math.isfinite(ramp) else 'FAIL', FID_SUP,
                              'The REF start gate adds a 25 ms rail ramp case for this slower start.'))
            vgs = max(r['vgs_extreme_V'] for r in inr)
            gates.append(gate('Soft-start FET gate-source voltage', '|VGS| < 12 V (AO3401A/AO3400A absolute maximum)', f'{vgs:.2f} V',
                              'all inrush rows', 'PASS' if vgs < 12 else 'FAIL', FID_SUP))
            pk = max(inr, key=lambda r: r['fet_peak_power_W'])
            tj = 50 + pk['fet_peak_power_W'] * ZTH_100MS
            ok = pk['fet_peak_power_W'] <= P_SINGLE_100MS and tj <= TJ_MAX
            gates.append(gate('Soft-start FET SOA during the ramp (single pulse, 50 C ambient)',
                              f'peak power <= {P_SINGLE_100MS:g} W (Fig. 10 at 100 ms) and Tj <= {TJ_MAX:g} C',
                              f"{pk['fet_peak_power_W']:.3f} W peak, {max(r['fet_energy_mJ'] for r in inr):.2f} mJ max, Tj {tj:.1f} C",
                              f"rise {pk['rise_s'] * 1e3:g} ms, {pk['cap_model']} capacitance, VGS(th) {pk['vth']}",
                              'PASS' if ok else 'FAIL', FID_SUP + '; AOS Figures 10/11 chart readings',
                              f'Tj = 50 C + peak power x single-pulse ZthJA at 100 ms ({ZTH_100MS:g} C/W, read for 1 in2 2 oz copper); the '
                              'whole ramp is shorter than 100 ms, so this bounds the pulse. Board copper is set in A22 (NEEDS BENCH).'))
            drops = [entry_drop(v) for v in (FET_VTH if not a.quick else ('typ',))]
            write_csv(out / 'entry-drop.csv', drops)
            wd = max(drops, key=lambda r: max(r['drop_pos_V'], r['drop_neg_V']))
            dv = max(wd['drop_pos_V'], wd['drop_neg_V'])
            gates.append(gate('Entry drop J4 -> rail at 40 mA (SS14 + soft-start FET + fusible +5 %, 11.4 V, 50 C)',
                              f'<= {BUDGET_V:.3f} V (0.45 V + 40 mA x 2.2 ohm)', f'{dv:.3f} V', f"VGS(th) {wd['vth']}",
                              'PASS' if dv <= BUDGET_V else 'FAIL', FID_SUP))
            th = thermal_rows(sup)
            write_csv(out / 'thermal.csv', th)
            wt = max(th, key=lambda r: r['tj_C'])
            gates.append(gate('Thermal estimate at 50 C ambient', 'Tj <=105 C (estimate)', f"{wt['tj_C']:.1f} C", wt['part'],
                              'PASS' if wt['tj_C'] <= 105 else 'FAIL', 'data-sheet RthJA x simulated supply power (upper bound, output power not subtracted)',
                              'Case rise after 30 min needs a thermal model of the board (NOT RUN).'))
    if on('noise'):
        with guard('noise', gates):
            gs = (0.0, 0.5, 1.0)
            rls = (1e4,) if a.quick else (1e4, 1e5)
            temps = (25,) if a.quick else (25, 50)
            jobs = [{'name': f'noise g{2 * ga - 1:+g} RL{rl:.0f} T{t}', 'cond': cond_dict(rs_in=0, rs_cv=0, a=ga, b=0.5, rl=rl, temp=t)}
                    for ga, rl, t in itertools.product(gs, rls, temps)]
            rows = pmap(pool, noise_job, jobs)
            rn = {t: ref_noise_job({'name': f'ref noise T{t}', 'cond': cond_dict(b=0.5, temp=t)}) for t in temps}
            for r, j in zip(rows, jobs):
                rr = rn[j['cond']['temp']]['ref_uVrms_at_manual_g']
                r['ref_uVrms'] = rr
                r['total_uVrms'] = math.hypot(r['signal_uVrms'], rr)
            write_csv(out / 'noise.csv', rows)
            w = max(rows, key=lambda r: r['total_uVrms'])
            gates.append(gate('Noise 20 Hz-20 kHz unweighted, inputs grounded, centre manual, g=-1/0/+1', '<=100 uVrms',
                              f"{w['total_uVrms']:.2f} uVrms (signal {w['signal_uVrms']:.2f}, reference {w['ref_uVrms']:.2f})",
                              w['name'], 'PASS' if w['total_uVrms'] <= 100 else 'FAIL',
                              'OPAx197 and REF5050 TI vendor PSpice with their noise generators active (noise-analysis copies, '
                              'see fetch.NOISE_PATCHES); resistor thermal noise; TMUX7412F substitute noiseless apart from RON',
                              'Signal bench with ideal REF5/REFN5 plus the reference bench noise at MANUAL_G added in power '
                              '(unity, flat transfer to OUT_TIP per the frequency gate). Excludes pickup, lamp switching and '
                              'supply noise.'))
    if on('thd'):
        with guard('thd', gates):
            loads = [(1e4, 2.2e-9)] if a.quick else [(1e4, 0.0), (1e4, 2.2e-9), (1e5, 2.2e-9)]
            rails = [(12.0, 12.0)] if a.quick else [(11.4, 11.4), (12.6, 12.6)]
            jobs = [{'name': f'thd vp{vp} vn{vn} RL{rl:.0f} CL{cl:g}', 'cond': cond_dict(vp=vp, vn=vn, rl=rl, cl=cl)}
                    for (vp, vn), (rl, cl) in itertools.product(rails, loads)]
            rows = pmap(pool, thd_job, jobs)
            write_csv(out / 'thd.csv', rows)
            w = max(rows, key=lambda r: r['out_thdn_20k_pct'])
            wc = max(rows, key=lambda r: r['out_crest_dev_mV'])
            ok = all(r['out_thdn_20k_pct'] <= 0.2 and r['out_crest_dev_mV'] <= 18 for r in rows)
            gates.append(gate('THD+N 1 kHz 9 V peak at OUT_TIP (g=+1, IN 5 V + CV 4 V peak)', '<=0.2 % (20 Hz-20 kHz), no flat tops '
                              '(crest deviation <=18 mV = 0.2 % of 9 V)',
                              f"{w['out_thdn_20k_pct']:.2g} % (numerical floor {w['src_thdn_20k_pct']:.1g} %); crest {wc['out_crest_dev_mV']:.3f} mV; "
                              f"amplitude {min(r['out_amp_V'] for r in rows):.3f} V",
                              w['name'], 'PASS' if ok else 'FAIL', FID_CMP,
                              'Shows no clipping or flat tops at 9 V peak on the lowest rails. The macromodels are near-linear '
                              'in this range and the TMUX substitute has constant RON, so the THD figure is not a distortion '
                              'prediction; hardware analyser measurement remains required.'))
    if pool:
        pool.close()
        pool.join()
    summary = {
        'netlist_connectivity_sha256': m.digest,
        'vendor_models': [{k: e[k] for k in ('id', 'file', 'file_sha256', 'model_version')} for e in fetch.RECEIPTS['vendor']],
        'substitutes': [{k: e[k] for k in ('part', 'substitute', 'fidelity')} for e in fetch.RECEIPTS['unavailable']],
        'scripts_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(HERE.glob('*.py'))
                           + sorted((HERE / 'models').glob('*.lib'))},
        'ngspice': subprocess.run(['ngspice', '-v'], capture_output=True, text=True).stdout.split('\n')[1].strip(),
        'mode': 'QUICK' if a.quick else 'FULL',
        'solver_fallbacks': (out / 'retries.log').read_text().count('\n'),
        'gates': gates,
    }
    (out / 'summary.json').write_text(json.dumps(summary, indent=1, sort_keys=False) + '\n')
    write_csv(out / 'gates.csv', gates)
    for k, rows in worst_waves.items():
        head = None
        if isinstance(rows, tuple):
            head, rows = rows
        text = (','.join(head) + '\n' if head else '') + ''.join(','.join(f'{x:.9g}' for x in r) + '\n' for r in rows)
        with gzip.GzipFile(out / f'wave-{k}.csv.gz', 'wb', mtime=0) as f:
            f.write(text.encode())
    print(f'{"gate":70s} {"status":8s} worst')
    for g in gates:
        print(f"{g['gate'][:70]:70s} {g['status']:8s} {g['worst']}")
    print(f'elapsed {time.time() - t0:.0f} s')
    if a.record:
        record(out)
    return 1 if any(g['status'] == 'FAIL' for g in gates) else 0


def safe_stability(job):
    try:
        return stability_job(job)
    except Exception as e:  # convergence of a loop-break case is reported, never hidden
        lines = [ln for ln in str(e).splitlines() if re.search(r'rror|implausible|Timestep|singular', ln)]
        return {'name': job['name'], 'sec': job['sec'], 'error': (lines[0] if lines else str(e).splitlines()[-1])[:200]}


def lamp_eval(rows):
    bad = []
    worst = {'i5': [], 'mm': [], 'zero': []}
    for name in sorted({r['name'] for r in rows}):
        rb = {r['vector']: r for r in rows if r['name'] == name}
        # At g=0 (a=0.5) and manual 0, OUT_INTERNAL equals CV, so the CV sweep also sweeps the OUT monitor.
        for mon, probe, sweep in (('IN', 'i(vledd9)', 'IN'), ('CV', 'i(vledd14)', 'CV'), ('OUT', 'i(vledd19)', 'CV')):
            cur = {lv: abs(rb[f'{sweep}{lv}'][probe]) for lv in (-5, -2.5, -1, 0, 1, 2.5, 5)}
            for lv in (5, -5):
                worst['i5'].append((cur[lv], f'{name} {mon}{lv}'))
                if not 0.40e-3 <= cur[lv] <= 0.65e-3:
                    bad.append(f'{name} {mon}{lv} {cur[lv]:.3e}')
            mm = abs(cur[5] - cur[-5]) / ((cur[5] + cur[-5]) / 2)
            worst['mm'].append((mm, f'{name} {mon}'))
            if mm > 0.15:
                bad.append(f'{name} {mon} mismatch {mm:.3f}')
            worst['zero'].append((cur[0], f'{name} {mon}0'))
            if cur[0] > 10e-6:
                bad.append(f'{name} {mon}0 {cur[0]:.3e}')
            seq = [cur[x] for x in (0, 1, 2.5, 5)]
            seqn = [cur[x] for x in (0, -1, -2.5, -5)]
            if any(b <= a for a, b in zip(seq, seq[1:])) or any(b <= a for a, b in zip(seqn, seqn[1:])):
                bad.append(f'{name} {mon} not monotonic')
    lo = min(worst['i5'])
    hi = max(worst['i5'])
    mm = max(worst['mm'])
    z = max(worst['zero'])
    return {'status': 'FAIL' if bad else 'PASS',
            'worst': f'5 V {lo[0] * 1e3:.3f}-{hi[0] * 1e3:.3f} mA, mismatch {mm[0] * 100:.2f} %, zero {z[0] * 1e6:.3f} uA',
            'vector': '; '.join(bad[:3]) or f'{lo[1]} / {mm[1]}'}


SIG_OPAS = [u for u in ('U1A', 'U1B', 'U2A', 'U2B', 'U2C', 'U2D', 'U3A', 'U3B', 'U3C', 'U3D')]


def supply_eval(pool, quick):
    """Worst steady draw: all lamps lit and CLIP on (overload), plus the REF bench at the same rails."""
    rows = []
    m = model()
    for vp, t in ((12.6, 0), (12.6, 50), (11.4, 25)) if not quick else ((12.0, 25),):
        c = Cond(vp=vp, vn=vp, temp=t, rl=1e4)
        vcc, vee = rails_for(vp, vp, t)
        r5, rn5, rr = refs_for(c, vcc, vee)
        vecs = [{'id': f'ovl{s:+d}', 'v_in': 5 * s, 'v_cv': 5 * s, 'a': 1.0, 'b': 0.5 + 0.5 * s} for s in (1, -1)]
        vecs += [{'id': f'nine{s:+d}', 'v_in': 5 * s, 'v_cv': 4 * s, 'a': 1.0, 'b': 0.5} for s in (1, -1)]
        probes = (['i(vccb)', 'i(veeb)', 'i(vledd20)', 'i(vledd9)', 'i(vledd14)', 'i(vledd19)']
                  + [f'i(vio{s.lower()})' for s in SIG_OPAS] + [f'i(vip{s.lower()})' for s in SIG_OPAS]
                  + [f'i(vin{s.lower()})' for s in SIG_OPAS] + ['i(vipu4a)', 'i(vipu4b)', 'i(vinu4a)', 'i(vinu4b)', 'i(vipu5)'])
        try:
            res = benches.signal_sequence(m, c, vecs, probes, rails=(vcc, vee), refs=(r5, rn5), variant='full')
        except RuntimeError:
            # The four-vector deck can abort when the bridges pass through their dead zone between vectors; each
            # vector then runs alone from zero stimulus (logged).
            circuit.note_retry(f'supply vp{vp} T{t}: vectors run singly')
            res = [benches.signal_sequence(m, c, [v], probes, rails=(vcc, vee), refs=(r5, rn5), variant='full')[0]
                   for v in vecs]
        for v, r in zip(vecs, res):
            icc = -r['i(vccb)'] - rr['icc']
            iee = -r['i(veeb)'] - rr['iee']
            rows.append({'vp': vp, 'temp': t, 'vector': v['id'], 'vcc': vcc, 'vee': vee, 'icc_A': icc, 'iee_A': iee,
                         'signal_icc_A': -r['i(vccb)'], 'ref_icc_A': -rr['icc'], 'ref_iee_A': -rr['iee'],
                         **{k: r[k] for k in r}})
    w = max(rows, key=lambda r: max(r['icc_A'], r['iee_A']))
    status = 'PASS' if max(w['icc_A'], w['iee_A']) <= 0.040 else 'FAIL'
    return {'rows': rows, 'worst': f"{max(w['icc_A'], w['iee_A']) * 1e3:.2f} mA", 'vector': f"vp{w['vp']} T{w['temp']} {w['vector']}",
            'status': status}


THETA = {'OPA4197 (PW)': 92.6, 'LM393B (PW)': 200.6, 'REF5050 (DGK)': 160.9, 'TMUX7412F (RRP)': 42.8}


def thermal_rows(sup):
    rows = []
    top = max(r['vp'] for r in sup['rows'])
    for r in sup['rows']:
        if r['vp'] != top:
            continue
        vcc, vee = r['vcc'], r['vee']
        # Upper bound: total supply power into the U3 quad (output power delivered to loads is not subtracted).
        p = 0.0
        for s in [x for x in OPAS if x.startswith('U3')]:
            ip = r[f'i(vip{s.lower()})']
            ineg = r[f'i(vin{s.lower()})']
            p += vcc * ip + vee * ineg
        rows.append({'part': f"U3 OPA4197 {r['vector']} T{r['temp']}", 'p_W': p, 'theta': THETA['OPA4197 (PW)'],
                     'tj_C': 50 + p * THETA['OPA4197 (PW)']})
        pc = vcc * (r['i(vipu4a)'] + r['i(vipu4b)']) + vee * (r['i(vinu4a)'] + r['i(vinu4b)'])
        rows.append({'part': f"U4 LM393B {r['vector']} T{r['temp']}", 'p_W': pc, 'theta': THETA['LM393B (PW)'],
                     'tj_C': 50 + pc * THETA['LM393B (PW)']})
    return rows


if __name__ == '__main__':
    sys.exit(main())
