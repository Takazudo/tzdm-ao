#!/usr/bin/env python3
"""A15 deterministic corner studies on the derived model (issue #37). Augments run.py; never relabels its gates.

Usage:
  python3 hardware/shared/sim/a15.py --out DIR [--jobs 2] [--studies gain,clip,inrush,faults] [--record]

Studies (each writes CSVs into DIR and a row set into DIR/a15-summary.json):
  gain    run.py's opposing array corner extended with every general (1 %) resistor of the signal path at its adverse
          tolerance, found by one-at-a-time sensitivity at the recorded worst condition, then re-run over the corner
          conditions; plus the same with the candidate 0.1 % / 25 ppm/K terminations.
  clip    CLIP onset with R28/R29 (clip divider) at opposing tolerance, LM393B offset at the full-temperature
          maximum, both polarities, unequal rails; present 1 % parts and candidate 0.1 % / 25 ppm/K parts.
  inrush  J4 rise with ribbon/supply series R-L, unequal and missing rails, reconnection after a dropout and the
          REF5050 start-up current, with the typical DC-bias capacitance model.
  faults  powered fault rows run.py leaves NOT RUN where the powered models support them: missing ATTEN/OFFSET wiper,
          open Kelvin sense, one rail at 0 V (grounded) on the signal bench.
--record copies the CSVs and the summary into hardware/shared/sim/results/a15/.
Exit status: 0 always when the studies ran (these are REPORT studies; verdicts are in the summary), 2 on a setup error.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import shutil
import sys
import time
from dataclasses import asdict, replace
from multiprocessing import Pool
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import benches  # noqa: E402
import circuit  # noqa: E402
import run  # noqa: E402
from circuit import Cond  # noqa: E402

RESULTS = HERE / 'results' / 'a15'

# ---------------------------------------------------------------- A14 candidate models (deck substitution)

# OPA4991 candidate for U3 (A14 config A). TI publishes the OPAx991 family macromodel as OPA2991 (SBOMB49 Rev. B); the
# model text has no redistribution grant, so it is fetched into the git-ignored cache and verified by hash.
OPA2991 = {'id': 'SBOMB49', 'url': 'https://www.ti.com/lit/zip/SBOMB49', 'title': 'OPA2991 PSpice Model (Rev. B)',
           'zip_sha256': '52ee8d475ac133a224b4f8a782453aab9c13d9a54c639417df09a453e3ff4674', 'file': 'opa2991.lib',
           'file_sha256': '6d3a35a37112e04b5ccbd67e70a3c04fe3e859b97f9dcff1d0c6d34a95e507ea',
           'model_version': 'OPA2991 Rev. B, GWL architecture, 2021-06-11; data sheet SBOS969 (OPA4991 shares it)'}
MARK_U3 = '* A15 candidate: U3 = OPA4991 (OPA2991 macromodel)'
MARK_LED = '* A15 candidate: white lamp LED at a bounding VF of 3.3 V at 0.53 mA'
# Bounding LED model for XL-1005UWC C20613596: its data sheet tabulates VF 2.6-3.3 V at 20 mA only (A14 evidence
# xl1005uwc, sha256 c549ed71...). An InGaN LED's VF falls with current, so 3.3 V at the 0.53 mA operating point is a
# pessimistic bound for driver headroom; N=6 gives a soft knee like the fitted Kingbright curve.
LED_BOUND = '.model D_LED_BOUND33 D (IS={is_:.4g} N=6 RS=10)'.format(is_=0.53e-3 / math.exp(3.3 / (6 * 0.025852)))


def opa2991_lib(noise=False):
    import hashlib
    import re
    import urllib.request
    import zipfile
    d = run.fetch.CACHE / OPA2991['id']
    z, f = d / 'model.zip', d / 'x' / OPA2991['file']
    if not f.exists():
        d.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(OPA2991['url'], headers={'User-Agent': 'Mozilla/5.0'})
        z.write_bytes(urllib.request.urlopen(req, timeout=60).read())
        if hashlib.sha256(z.read_bytes()).hexdigest() != OPA2991['zip_sha256']:
            raise SystemExit('OPA2991 model zip hash differs from the receipt')
        with zipfile.ZipFile(z) as zz:
            zz.extract(OPA2991['file'], d / 'x')
    if hashlib.sha256(f.read_bytes()).hexdigest() != OPA2991['file_sha256']:
        raise SystemExit('OPA2991 model file hash differs from the receipt')
    text = f.read_text(encoding='latin-1')
    if noise:
        text, n = re.subn(r'(?m)^\.model R_NOISELESS RES\(T_ABS=-273\.15\)\s*$', '.model R_NOISELESS R (noisy=0)', text)
    else:
        # Same neutralisation as fetch.PATCHES for OPAx197: the voltage-noise generator has zero output but stalls
        # the operating point; replaced by a 0 V source.
        text, n = re.subn(r'(?s)\.SUBCKT VNSE_0  1 2\n.*?\.ENDS', '.SUBCKT VNSE_0  1 2\nVNOISELESS 1 2 0\n.ENDS', text)
    if n != 1:
        raise SystemExit(f'OPA2991 patch matched {n} times, expected 1')
    out = f.with_suffix('.noise.lib' if noise else '.conv.lib')
    out.write_text(f"* Patched copy of {OPA2991['file']} (sha256 {OPA2991['file_sha256']}), see a15.py\n" + text, encoding='latin-1')
    return out


_DECK = circuit.deck


def _candidate_deck(elems, c, analysis, *a, **kw):
    text = _DECK(elems, c, analysis, *a, **kw)
    if MARK_U3 in c.extra:
        import re
        lib = opa2991_lib(noise=kw.get('noise', False))
        text, n = re.subn(r'(?m)^(XU3[ABCD] .*) OPAx197$', r'\1 OPA2991', text)
        if n == 0 and 'XU3' in text:
            raise SystemExit('U3 candidate marker set but no U3 section found')
        text = text.replace('\n.options', f'\n.include "{lib}"\n.options', 1)
    if MARK_LED in c.extra:
        text, n = __import__('re').subn(r'(?m)^(DD(9|14|19) \S+ \S+) D_APHHS1005QWF_D$', r'\1 D_LED_BOUND33', text)
        text = text.replace('\n.options', f'\n{LED_BOUND}\n.options', 1)
    return text


circuit.deck = _candidate_deck

# Candidate-model decks that stall in deep overload are reported as NOT RUN after this many seconds instead of the
# one-hour default; a timeout is never retried or relabelled.
CAND_TIMEOUT = 1200
_base_run = circuit.run


def _candidate_run(text, keep=None, timeout=3600):
    if MARK_U3 in text or MARK_LED in text:
        timeout = min(timeout, CAND_TIMEOUT)
    return _base_run(text, keep, timeout)


circuit.run = _candidate_run
GAIN_LIMIT = 0.005
# Candidate for the clip divider and the input terminations (issue #37): YAGEO RT0603BRD07100KL, 0.1 %, +-25 ppm/K.
# Spec sheet https://yageogroup.com/component-documentation/download/specsheet/RT0603BRD07100KL (generated and
# retrieved 2026-12-19, sha256 8c80e4bdf6afef9dab1883a180ff681b599145654855a11d7310cf8294327a73) and series data
# sheet https://yageogroup.com/content/datasheet/asset/file/pyu-rt_1-to-0-01_rohs_l V17 (sha256
# 00a9148c2958122200e8a93292e389392a795adcfe40562d6ca4f690d1e5d7d1).
RT_TOL, RT_TCR = 0.001, 25e-6
# LM393B SLCS005AH (retrieved 2026-12-19, sha256 8d2053d8de92f1e87b74dd27cb561f11f3a15b1ac32d8be17921f6858f8b0213),
# section 5.5: VIO +-2.5 mV at 25 C, +-4 mV at -40..85 C.
CMP_VOS_FULL = 4e-3
CMP_IB_MAX, CMP_IB_TYP = 50e-9, 3.5e-9  # section 5.5 IB: -3.5 nA typ, -50 nA max at -40..85 C (out of each input)
# REF5050AIDGKR is the standard grade (owner bundle fact-ref5050aidgkr-accuracy-drift): 0.1 % initial, 8 ppm/K max.
# circuit.py carries the high-grade 0.05 % / 3 ppm/K values; the studies below use the fitted grade.
REF_ACC_STD, REF_DRIFT_STD = 0.001, 8e-6


def opa_vos(t):
    """OPA4197 offset bound at temperature t: 25 C maximum plus the maximum drift (circuit.OPA_VOS_DRIFT)."""
    return circuit.OPA_VOS_MAX + circuit.OPA_VOS_DRIFT * abs(t - 25)


class std_ref:
    """Parent-side context: run.ref_corner_err() places REF5050 at the standard-grade bound."""
    def __enter__(self):
        self.old = circuit.REF_ACC, circuit.REF_DRIFT
        circuit.REF_ACC, circuit.REF_DRIFT = REF_ACC_STD, REF_DRIFT_STD

    def __exit__(self, *a):
        circuit.REF_ACC, circuit.REF_DRIFT = self.old


def write_csv(path, rows):
    keys = []
    for r in rows:
        for k in r:
            if k not in keys and not k.startswith('_'):
                keys.append(k)
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction='ignore')
        w.writeheader()
        for r in rows:
            w.writerow({k: (f'{v:.9g}' if isinstance(v, float) else v) for k, v in r.items() if not k.startswith('_')})


def pmap(pool, fn, jobs):
    return pool.map(fn, jobs, chunksize=1) if pool else [fn(j) for j in jobs]


def general_signal_resistors():
    m = run.model()
    sig = {e[1] for e in m.sig_dc if e[0] == 'R' and e[5] == 'general'}
    return sorted(sig, key=lambda r: int(r[1:]))


# ---------------------------------------------------------------- gain

GAIN_KEYS = [(-1.0, 5.0), (-1.0, -5.0), (1.0, 5.0), (1.0, -5.0), (0.0, 5.0), (0.0, -5.0)]
CV_KEYS = [5.0, -5.0]


def gain_vectors():
    vs = run.stimuli()
    sel = [v for v in vs if (v['g'], v['in']) in GAIN_KEYS and v['manual'] == 0 and v['cv'] == 0]
    sel += [v for v in vs if v['g'] == 0 and v['in'] == 0 and v['manual'] == 0 and v['cv'] in CV_KEYS]
    seen, out = set(), []
    for v in sel:
        k = (v['g'], v['in'], v['cv'])
        if k not in seen:
            seen.add(k)
            out.append(v)
    if len(out) != 8:
        raise SystemExit(f'gain vectors: expected 8, found {len(out)}')
    return out


def gains_of(rows):
    rb = {(r['g'], r['in'], r['cv']): r['v(out_tip)'] for r in rows if 'v(out_tip)' in r}
    out = {}
    for g in (-1.0, 1.0, 0.0):
        out[f'g{g:+.0f}'] = (rb[(g, 5.0, 0.0)] - rb[(g, -5.0, 0.0)]) / 10
    out['cv'] = (rb[(0.0, 0.0, 5.0)] - rb[(0.0, 0.0, -5.0)]) / 10
    err = {k: abs(v - {'g-1': -1, 'g+1': 1, 'g+0': 0, 'cv': 1}[k]) for k, v in out.items()}
    return out, err


def gain_job(job):
    rows = run.dc_batch(job)
    if any(r.get('unsolved') for r in rows):
        return {'name': job['name'], 'unsolved': 1}
    g, err = gains_of(rows)
    worst = max(('g-1', 'g+1', 'cv'), key=lambda k: err[k])
    return {'name': job['name'], **{f'gain_{k}': v for k, v in g.items()}, **{f'err_{k}': v for k, v in err.items()},
            'worst_kind': worst, 'worst_err': err[worst], 'margin_ppm': (GAIN_LIMIT - err[worst]) * 1e6,
            'status': 'PASS' if err[worst] <= GAIN_LIMIT and err['g+0'] <= GAIN_LIMIT else 'FAIL'}


def corner_cond(s, vp, vn, t, pot, extra_dev=None, extra_tcr=None, ron=25.0, rs=100.0):
    cd = run.cond_dict(vp=vp, vn=vn, temp=t, rs_in=rs, rs_cv=rs, ron=ron, rl=1e4, pot={'RV1': pot, 'RV2': pot},
                       ref_err=run.ref_corner_err(s, vp, vn, t), **run.corner(s))
    cd['dev'] = {**cd['dev'], **(extra_dev or {})}
    cd['tcr'] = {**cd['tcr'], **(extra_tcr or {})}
    return cd


def gain_study(pool, out: Path, quick=False):
    vecs = gain_vectors()
    worst = dict(s=-1, vp=11.4, vn=11.4, t=50, pot=8e3)  # recorded worst (results/gates.csv, gain row)
    base = {'name': 'recorded worst corner (reproduction)', 'cond': corner_cond(**worst), 'vectors': vecs}
    # One-at-a-time sensitivity of every general signal-path resistor at +-1 % about the recorded worst corner.
    sens_jobs = [base]
    names = general_signal_resistors()
    # The fitted input terminations (precision class since A18) get their own sensitivity, for their adverse sign only.
    terms = [r for r in ('R7', 'R9') if r in {e[1] for e in run.model().sig_dc if e[0] == 'R'}]
    for r in names + [t for t in terms if t not in names]:
        for d in (-0.01, 0.01):
            sens_jobs.append({'name': f'sens {r} {d:+.0%}', 'res': r, 'd': d,
                              'cond': corner_cond(**worst, extra_dev={r: d}), 'vectors': vecs})
    sens_jobs = run.attach_refs(pool, sens_jobs)
    sens = pmap(pool, gain_job, sens_jobs)
    b = sens[0]
    rows = [{**b, 'study': 'reproduction'}]
    adverse = {}
    for j, r in zip(sens_jobs[1:], sens[1:]):
        rows.append({**r, 'study': 'sensitivity', 'resistor': j['res'], 'dev': j['d'],
                     'd_err_g-1_ppm': (r['err_g-1'] - b['err_g-1']) * 1e6, 'd_err_g+1_ppm': (r['err_g+1'] - b['err_g+1']) * 1e6,
                     'd_err_cv_ppm': (r['err_cv'] - b['err_cv']) * 1e6})
    # Adverse sign per resistor: the deviation that raises the worst-kind error most (ties -> no deviation).
    for r in names + [t for t in terms if t not in names]:
        cands = [x for x in rows if x.get('resistor') == r]
        best = max(cands, key=lambda x: x['worst_err'])
        if best['worst_err'] - b['worst_err'] > 1e-9:
            adverse[r] = best['dev']
    write_csv(out / 'a15-gain-sensitivity.csv', rows)
    # Re-run the corner conditions of run.py (corner- and corner+, 0/50 C, 11.4/12.6 V, pot 8k/12k) with the
    # adverse general set, then with the RT0603BRD07100KL candidate on the input terminations.
    term_adv = {k: adverse.pop(k) for k in terms if k in adverse and k not in names}
    conds = [(s, vp, vp, t, pot) for s in (-1, 1) for t in (0, 50) for vp in (11.4, 12.6) for pot in (8e3, 12e3)]
    if quick:
        conds = [(-1, 11.4, 11.4, 50, 8e3), (1, 12.6, 12.6, 0, 12e3)]
    jobs = []
    for s, vp, vn, t, pot in conds:
        tag = f'corner{"+" if s > 0 else "-"} vp{vp} vn{vn} T{t} pot{pot:.0f}'
        # corner+ uses the opposite adverse sign (it pushes |gain| up)
        sgn = 1 if s < 0 else -1
        adv = {k: v * sgn for k, v in adverse.items()}
        jobs.append({'name': f'{tag} | array corner only', 'set': 'array', 'cond': corner_cond(s, vp, vn, t, pot), 'vectors': vecs})
        jobs.append({'name': f'{tag} | + general 1 % adverse', 'set': 'general1', 'cond': corner_cond(s, vp, vn, t, pot, adv), 'vectors': vecs})
        # A18: R7/R9 are the fitted RT0805BRD07101KL (101 kohm nominal in the netlist); put them at their 0.1 % limit
        # and 25 ppm/K in the adverse direction on top of the general adverse set.
        tadv = {k: math.copysign(RT_TOL, v * sgn) for k, v in term_adv.items()}
        tcr = {k: RT_TCR * (1 if (tadv[k] > 0) == (t > 25) else -1) for k in tadv}
        jobs.append({'name': f'{tag} | + general adverse, fitted R7/R9 101k 0.1 % 25 ppm/K adverse', 'set': 'rt_terms',
                     'cond': corner_cond(s, vp, vn, t, pot, {**adv, **tadv}, tcr), 'vectors': vecs})
    jobs = run.attach_refs(pool, jobs)
    res = pmap(pool, gain_job, jobs)
    crows = [{**r, 'study': 'corner', 'set': j['set'], 'adverse': json.dumps(adverse)} for j, r in zip(jobs, res)]
    write_csv(out / 'a15-gain-corners.csv', crows)
    summ = []
    for st in ('array', 'general1', 'rt_terms'):
        sel = [r for r in crows if r['set'] == st and not r.get('unsolved')]
        w = max(sel, key=lambda r: r['worst_err'])
        summ.append({'study': 'gain', 'case': st, 'limit': GAIN_LIMIT, 'worst_err': w['worst_err'],
                     'margin_ppm': w['margin_ppm'], 'vector': f"{w['worst_kind']} | {w['name']}", 'status': w['status'],
                     'unsolved': sum(1 for r in crows if r['set'] == st and r.get('unsolved'))})
    summ.append({'study': 'gain', 'case': 'reproduction', 'limit': GAIN_LIMIT, 'worst_err': b['worst_err'],
                 'margin_ppm': b['margin_ppm'], 'vector': f"{b['worst_kind']} | {b['name']}", 'status': b['status']})
    return summ, {**adverse, **{f'{k} (fitted, 0.1 % limit)': v for k, v in term_adv.items()}}


# ---------------------------------------------------------------- clip

def clip_study(pool, out: Path, quick=False):
    """run.clip_job on the 'clip' bench with the divider at opposing tolerance and the comparator Vos at +-4 mV."""
    rows_in = []
    rails = [(11.4, 12.6), (12.6, 11.4), (12.0, 12.0)] if not quick else [(12.0, 12.0)]
    for parts, tol, tcr in (('RC0603FR 1 % 100 ppm/K (present)', 0.01, 100e-6), ('RT0603BRD07100KL 0.1 % 25 ppm/K', RT_TOL, RT_TCR)):
        for pol in (1, -1):
            for vp, vn in rails:
                for t in ((0, 50) if not quick else (50,)):
                    for sense in (1, -1):  # +1: trip pushed above nominal, -1: below
                        # Trip |OUT| = |REF| (R28+R29)/R29: R28 high and R29 low raise it.
                        d28, d29 = sense * tol, -sense * tol
                        hot = t > 25
                        tc28 = tcr * (sense if hot else -sense)
                        tc29 = -tc28
                        vos = sense * CMP_VOS_FULL * (1 if pol > 0 else -1)
                        # Extra input bias beyond the model's typical value, out of both comparator pins into
                        # CLIP_HALF: lowers the positive trip and raises the negative trip magnitude.
                        ib = 2 * (CMP_IB_MAX - CMP_IB_TYP) if (pol > 0) == (sense < 0) else 0.0
                        with std_ref():
                            rerr = run.ref_corner_err(sense, vp, vn, t)
                        cd = run.cond_dict(vp=vp, vn=vn, temp=t, vos={'U4A': vos, 'U4B': vos, 'U1C': -sense * opa_vos(t),
                                                                     'U1D': sense * opa_vos(t)},
                                           dev={'R28': d28, 'R29': d29}, tcr={'R28': tc28, 'R29': tc29}, ref_err=rerr,
                                           extra=[f'IBX 0 clip_half DC {ib:.6g}'] if ib else [])
                        rows_in.append({'name': f'{parts} pol{pol:+d} vp{vp} vn{vn} T{t} trip{"high" if sense > 0 else "low"}',
                                        'cond': cd, 'pol': pol, 'parts': parts})
    res = pmap(pool, safe_clip, rows_in)
    rows = []
    for j, r in zip(rows_in, res):
        on = r.get('onset_V')
        ok = on is not None and 9.90 <= on <= 10.10 and r.get('crossings') == 2 and \
            r.get('release_V') is not None and abs(r['release_V'] - on) <= 0.1 and r.get('sink_at_onset_mA', 0) >= 0.5
        rows.append({**r, 'parts': j['parts'], 'status': 'PASS' if ok else ('NOT RUN' if r.get('error') else 'FAIL')})
    write_csv(out / 'a15-clip.csv', rows)
    summ = []
    for p in {j['parts'] for j in rows_in}:
        sel = [r for r in rows if r['parts'] == p and r.get('onset_V') is not None]
        lo = min(sel, key=lambda r: r['onset_V'])
        hi = max(sel, key=lambda r: r['onset_V'])
        summ.append({'study': 'clip', 'case': p, 'limit': '9.90-10.10 V', 'onset_min_V': lo['onset_V'], 'onset_max_V': hi['onset_V'],
                     'vector': f"min {lo['name']}; max {hi['name']}",
                     'status': 'PASS' if all(r['status'] == 'PASS' for r in rows if r['parts'] == p) else 'FAIL',
                     'not_run': sum(1 for r in rows if r['parts'] == p and r['status'] == 'NOT RUN')})
    return summ


def safe_clip(job):
    try:
        return run.clip_job(job)
    except Exception as e:  # noqa: BLE001 - reported as NOT RUN, never dropped
        return {'name': job['name'], 'pol': job['pol'], 'error': str(e)[-300:]}


# ---------------------------------------------------------------- inrush and supply

def supply_deck(c: Cond, an, l_h=0.0, r_ohm=0.0):
    """Supply bench deck with a series R-L per rail between the J4 source and POS_RAW/NEG_RAW (ribbon and PSU)."""
    m = run.model()
    text = circuit.deck(m.sup, replace(c, rail_r=max(r_ohm, 1e-3)), an)
    if l_h > 0:
        lines = []
        for ln in text.splitlines():
            if ln.startswith('RPOS '):
                _, a, b, v = ln.split()
                lines += [f'RPOS {a} lpos {v}', f'LPOS lpos {b} {l_h:.6g}']
            elif ln.startswith('RNEG '):
                _, a, b, v = ln.split()
                lines += [f'RNEG {a} lneg {v}', f'LNEG lneg {b} {l_h:.6g}']
            else:
                lines.append(ln)
        text = '\n'.join(lines) + '\n'
    return text


LOAD = ('BLP vcc 0 I={{{icc:.6g}*min(max(v(vcc)/11.6,0),1)}}', 'BLN 0 vee I={{{iee:.6g}*min(max(-v(vee)/11.6,0),1)}}')


def inrush_job(job):
    icc, iee = job.get('icc', 0.026), job.get('iee', 0.025)
    c = Cond(vp=12.6, vn=12.6, cap_model=job.get('cap_model', 'bias'),
             rail_spec={'pos': job['pos'], 'neg': job['neg']},
             extra=[LOAD[0].format(icc=icc), LOAD[1].format(iee=iee)])
    stop = job.get('stop', 0.12)
    an = ('.options abstol=1e-6\n' if c.cap_model == 'bias' else '') + \
        f'.control\ntran {job["step"]:.3g} {stop:.3g} 0 {job["tmax"]:.3g}\n' \
        'meas tran ipk max i(vpos)\nmeas tran ipmin min i(vpos)\nmeas tran ink max i(vneg)\nmeas tran inmin min i(vneg)\n' \
        f'meas tran ip100 find i(vpos) at={stop - 0.02:.3g}\nmeas tran in100 find i(vneg) at={stop - 0.02:.3g}\n' \
        'meas tran vccmax max v(vcc)\nmeas tran vccmin min v(vcc)\nmeas tran veemax max v(vee)\nmeas tran veemin min v(vee)\n.endc'
    try:
        o, _ = circuit.run(supply_deck(c, an, job.get('l', 0.0), job.get('r', 0.0)))
    except RuntimeError as e:
        return {'name': job['name'], 'status': 'NOT RUN', 'error': str(e)[-200:]}
    r = benches.meas(o)
    row = {'name': job['name'], 'l_uH': job.get('l', 0) * 1e6, 'r_ohm': job.get('r', 0), 'cap_model': c.cap_model,
           'peak_pos_mA': max(abs(r['ipk']), abs(r['ipmin'])) * 1e3, 'peak_neg_mA': max(abs(r['ink']), abs(r['inmin'])) * 1e3,
           'pos_late_mA': abs(r['ip100']) * 1e3, 'neg_late_mA': abs(r['in100']) * 1e3,
           'vcc_max_V': r['vccmax'], 'vcc_min_V': r['vccmin'], 'vee_max_V': r['veemax'], 'vee_min_V': r['veemin']}
    row['status'] = 'PASS' if max(row['peak_pos_mA'], row['peak_neg_mA']) <= 150 and \
        max(row['pos_late_mA'], row['neg_late_mA']) < 40 else 'FAIL'
    return row


def inrush_study(pool, out: Path, quick=False):
    pwl = benches.pwl
    jobs = []
    rises = (1e-6, 1e-4, 1e-3) if not quick else (1e-6, 1e-3)
    imp = [(0, 0), (0.3e-6, 0.1), (1e-6, 0.3), (2e-6, 0.5)] if not quick else [(0, 0), (1e-6, 0.3)]
    for rise in rises:
        for (l, r), cm in __import__('itertools').product(imp, ('bias', 'max')):
            ramp = pwl([(0, 0), (rise, 12.6)])
            jobs.append({'name': f'rise {rise:g} s, series {l * 1e6:g} uH / {r:g} ohm, {cm} capacitance', 'pos': ramp,
                         'neg': ramp, 'l': l, 'r': r, 'cap_model': cm, 'step': rise / 100, 'tmax': max(rise / 50, 1e-7)})
    # Unequal rails: one rail 50 ms late, or never; 1 ms ramps with ribbon 1 uH / 0.3 ohm.
    on = pwl([(0, 0), (1e-3, 12.6)])
    late = pwl([(0, 0), (50e-3, 0), (51e-3, 12.6)])
    for nm, p, n in (('positive first, negative 50 ms late', on, late), ('negative first, positive 50 ms late', late, on),
                     ('positive only (negative grounded)', on, 'DC 0'), ('negative only (positive grounded)', 'DC 0', on)):
        jobs.append({'name': f'{nm}, 1 ms ramp, 1 uH / 0.3 ohm', 'pos': p, 'neg': n, 'l': 1e-6, 'r': 0.3, 'step': 1e-5,
                     'tmax': 2e-5, 'stop': 0.2})
    # The PSU-side rise needed to pass with ribbon impedance (2 ms / 5 ms ramps, typical bias and C0 x 1.1).
    for rise, cm in __import__('itertools').product((1.5e-3, 2e-3, 5e-3), ('bias', 'max')):
        ramp = pwl([(0, 0), (rise, 12.6)])
        jobs.append({'name': f'rise {rise:g} s, series 1 uH / 0.3 ohm, {cm} capacitance', 'pos': ramp, 'neg': ramp, 'l': 1e-6,
                     'r': 0.3, 'cap_model': cm, 'step': rise / 100, 'tmax': rise / 50})
    # Reconnection: steady, J4 opens (sources to 0 V through the series path) for d, then a 1 us hot edge.
    for d in (1e-3, 10e-3, 100e-3):
        t0 = 30e-3
        rc = pwl([(0, 0), (1e-3, 12.6), (t0, 12.6), (t0 + 1e-6, 0), (t0 + d, 0), (t0 + d + 1e-6, 12.6)])
        jobs.append({'name': f'dropout {d * 1e3:g} ms then 1 us reconnect, 1 uH / 0.3 ohm', 'pos': rc, 'neg': rc,
                     'l': 1e-6, 'r': 0.3, 'step': 1e-6, 'tmax': 1e-6, 'stop': t0 + d + 0.12})
    rows = pmap(pool, inrush_job, jobs)
    write_csv(out / 'a15-inrush.csv', rows)
    ok = [r for r in rows if r.get('status') != 'NOT RUN']
    w = max(ok, key=lambda r: max(r['peak_pos_mA'], r['peak_neg_mA']))
    summ = [{'study': 'inrush', 'case': 'all supply cases (typical DC-bias and C0 x 1.1 capacitance)', 'limit': '150 mA peak, <40 mA late',
             'worst_peak_mA': max(w['peak_pos_mA'], w['peak_neg_mA']), 'vector': w['name'],
             'status': 'FAIL' if any(r.get('status') == 'FAIL' for r in rows) else 'PASS',
             'not_run': sum(1 for r in rows if r.get('status') == 'NOT RUN'),
             'pass_rows': [r['name'] for r in rows if r.get('status') == 'PASS']}]
    # REF5050 + U1C/U1D start-up current (reference bench, ideal 1 ms rails from 3 V): the part the inrush gate omits.
    m = run.model()
    vcc, vee = run.rails_for(12.6, 12.6, 25)
    st = benches.reference_startup(m, Cond(vp=12.6, vn=12.6, temp=25), vcc, vee, seq='sym', ramp=1e-3, delay=0)
    summ.append({'study': 'inrush', 'case': 'reference start-up current (REF5050, U1C/U1D, C3/C4/C5) from 3 V, 1 ms ramp',
                 'limit': 'adds to the supply-bench peak', 'ref_inrush_vcc_mA': st['inrush_vcc_A'] * 1e3,
                 'ref_inrush_vee_mA': st['inrush_vee_A'] * 1e3, 'status': 'REPORT'})
    return summ


# ---------------------------------------------------------------- faults (powered)

def fault_case(job):
    m = run.model()
    c = run.cond_from(job['cond'])
    vcc, vee = job.get('rails') or run.rails_for(c.vp, c.vn, c.temp)
    r5, rn5 = job.get('refs') or run.refs_for(c, vcc, vee)[:2]
    elems = {'dc': m.sig_dc, 'clip': m.sig_clip}[job.get('variant', 'dc')]
    # Open a connection by renaming one element terminal onto a floating node held by 1 Gohm (fail closed if absent).
    mod, hit = [], 0
    for e in elems:
        if e[0] == job['elem'][0] and e[1] == job['elem'][1]:
            e = tuple(job['elem'][2] if (i in (2, 3, 4) and x == job['elem'][3]) else x for i, x in enumerate(e))
            hit += 1
        mod.append(e)
    if job['elem'][1] and hit != 1:
        raise SystemExit(f"fault {job['name']}: element {job['elem'][:2]} not found once")
    probes = ['v(out_tip)', 'v(out_amp)', 'v(out_internal)', 'v(atten_out)', 'v(manual_offset)', 'i(vccb)', 'i(veeb)']
    vecs = job['vectors']
    cc = replace(c, extra=c.extra + ([f'RFLOAT {job["elem"][2]} 0 1e9'] if job['elem'][1] else []))
    m2 = benches.Model.__new__(benches.Model)
    m2.sig_dc = m2.sig_clip = m2.sig = m2.sig_nocmp = mod
    try:
        res = benches.signal_sequence(m2, cc, vecs, probes, rails=(vcc, vee), refs=(r5, rn5), variant=job.get('variant', 'dc'))
    except RuntimeError as e:
        return [{'name': job['name'], 'status': 'NOT RUN', 'error': str(e)[-200:]}]
    rows = []
    for v, r in zip(vecs, res):
        rows.append({'name': job['name'], 'g': v['g'], 'in': v['in'], 'manual': v['manual'], 'cv': v['cv'], 'ideal': v['ideal'],
                     'out_tip_V': r['v(out_tip)'], 'out_amp_V': r['v(out_amp)'], 'out_internal_V': r['v(out_internal)'],
                     'icc_mA': -r['i(vccb)'] * 1e3, 'iee_mA': -r['i(veeb)'] * 1e3, 'status': 'REPORT'})
    return rows


def safe_fault(job):
    try:
        return run.fault_job(job)
    except Exception as e:  # noqa: BLE001
        return {'name': job['name'], 'status': 'NOT RUN', 'error': str(e)[-200:]}


def fault_study(pool, out: Path, quick=False):
    vs = run.stimuli()
    pick = [v for v in vs if (v['g'], v['in'], v['manual'], v['cv']) in
            {(1.0, 5.0, 0.0, 0.0), (1.0, -5.0, 0.0, 0.0), (-1.0, 5.0, 0.0, 0.0), (0.0, 0.0, 5.0, 0.0), (0.0, 0.0, -5.0, 0.0)}]
    seen, vecs = set(), []
    for v in pick:
        k = (v['g'], v['in'], v['manual'])
        if k not in seen:
            seen.add(k)
            vecs.append(v)
    base = run.cond_dict()
    jobs = [{'name': 'healthy reference', 'cond': base, 'elem': ('R', None, None, None), 'vectors': vecs}]
    # Missing wiper: RV1/RV2 wiper lifted (the pot element's wiper terminal moved to a floating node).
    for pot, w in (('RV1', 'atten_w'), ('RV2', 'manual_w')):
        jobs.append({'name': f'{pot} wiper open', 'cond': base, 'elem': ('POT', pot, f'float_{w}', w), 'vectors': vecs})
    # Open Kelvin sense: the R17 sense resistor lifted at OUT_SENSE (U3A then closes through R18 1 Mohm).
    jobs.append({'name': 'Kelvin sense open (R17 at OUT_SENSE)', 'cond': base, 'elem': ('R', 'R17', 'float_sense', 'out_sense'),
                 'vectors': vecs})
    # One rail at 0 V (grounded supply) on the signal bench: REF5050 needs VCC, U1D needs VEE, so the missing rail's
    # reference fixture is set to 0 V (approximation stated in the summary).
    m = run.model()
    vcc, vee = run.rails_for(12.0, 12.0, 25)
    r5, rn5 = run.refs_for(Cond(), vcc, vee)[:2]
    jobs.append({'name': 'negative rail at 0 V (VEE = 0, REFN5 fixture 0 V)', 'cond': base, 'elem': ('R', None, None, None),
                 'vectors': vecs, 'rails': (vcc, 1e-6), 'refs': (r5, 0.0)})
    jobs.append({'name': 'positive rail at 0 V (VCC = 0, REF5 and REFN5 fixtures 0 V)', 'cond': base, 'elem': ('R', None, None, None),
                 'vectors': vecs, 'rails': (1e-6, vee), 'refs': (0.0, 0.0)})
    plain = [j for j in jobs if 'refs' not in j]
    run.attach_refs(pool, plain)
    rows = run.flatten(pmap(pool, fault_case, jobs))
    # Output jack forced to the opposite polarity through 1 kohm while +-5 V is commanded (run.fault_job, J3).
    opp = [{'name': f'J3 forced {f:+.0f} V via 1k, output commanded {h:+.0f} V', 'jack': 'J3', 'force': f, 'healthy_in': h,
            'cond': run.cond_dict(vp=vp, vn=vp)} for f, h in ((-10.0, 5.0), (10.0, -5.0)) for vp in (11.4, 12.6)]
    for r in pmap(pool, safe_fault, opp):
        rows.append({**r, 'status': r.get('status', 'REPORT')})
    # Normalise to the healthy reference
    ref = {(r['g'], r['in'], r['manual']): r['out_tip_V'] for r in rows if r['name'] == 'healthy reference' and 'out_tip_V' in r}
    for r in rows:
        if 'out_tip_V' in r and (r['g'], r['in'], r['manual']) in ref:
            r['shift_vs_healthy_mV'] = (r['out_tip_V'] - ref[(r['g'], r['in'], r['manual'])]) * 1e3
    write_csv(out / 'a15-faults.csv', rows)
    summ = []
    for nm in sorted({r['name'] for r in rows} - {'healthy reference'}):
        sel = [r for r in rows if r['name'] == nm]
        if any(r['status'] == 'NOT RUN' for r in sel):
            summ.append({'study': 'faults', 'case': nm, 'status': 'NOT RUN', 'note': sel[0].get('error', '')})
            continue
        if nm.startswith('J3 forced'):
            r = sel[0]
            summ.append({'study': 'faults', 'case': nm, 'status': 'REPORT', 'tip_current_mA': r['tip_current_uA'] / 1e3,
                         'icc_mA': r['icc_A'] * 1e3, 'iee_mA': r['iee_A'] * 1e3, 'fault_n_V': r['fault_n_V']})
            continue
        w = max(sel, key=lambda r: abs(r['shift_vs_healthy_mV']))
        summ.append({'study': 'faults', 'case': nm, 'status': 'REPORT', 'max_out_tip_shift_mV': w['shift_vs_healthy_mV'],
                     'vector': f"g={w['g']} IN={w['in']} M={w['manual']}", 'max_rail_mA': max(max(r['icc_mA'], r['iee_mA']) for r in sel),
                     'max_abs_out_amp_V': max(abs(r['out_amp_V']) for r in sel)})
    return summ


def ref_task(task):
    """One run.reference_gate() row with an explicit REF error and OPA4197 offsets including drift."""
    vp, vn, t, sg, ff, rerr = task
    dev, tcr = run.array_dev(run.ratio_signs(run.REF_PAIR), sg)
    c = Cond(vp=vp, vn=vn, temp=t, dev=dev, tcr=tcr, vos={'U1C': sg * opa_vos(t), 'U1D': -sg * opa_vos(t)},
             ref_err=rerr, pot={'RV2': 8e3})
    vcc, vee = run.rails_for(vp, vn, t)
    r = benches.reference_dc(run.model(), c, vcc, vee, ff)
    return {'vp': vp, 'vn': vn, 'temp': t, 'corner': sg, 'ff_ohm': ff, 'ref_err_V': rerr, 'ref5': r['r5'], 'refn5': r['rn5'],
            'err5_mV': (r['r5'] - 5) * 1e3, 'errn5_mV': (r['rn5'] + 5) * 1e3}


def reference_study(pool, out: Path, quick=False):
    """run.reference_gate() and the manual-offset endpoints with the standard-grade REF5050 bound and OPA4197
    offset including its maximum drift (both understated by circuit.py's constants)."""
    tasks = []
    rails = [(11.4, 11.4), (12.6, 12.6), (11.4, 12.6), (12.6, 11.4), (12.0, 12.0)] if not quick else [(12.0, 12.0)]
    for (vp, vn), t, sg in __import__('itertools').product(rails, (0, 25, 50) if not quick else (50,), (1, -1)):
        with std_ref():
            rerr = run.ref_corner_err(sg, vp, vn, t)
        for ff in (1e9, 70.0):
            tasks.append((vp, vn, t, sg, ff, rerr))
    rows = pmap(pool, ref_task, tasks)
    for r in rows:
        r['worst_mV'] = max(abs(r['err5_mV']), abs(r['errn5_mV']))
        r['status'] = 'PASS' if r['worst_mV'] <= 12 else 'FAIL'
    write_csv(out / 'a15-reference.csv', rows)
    w = max(rows, key=lambda r: r['worst_mV'])
    summ = [{'study': 'reference', 'case': 'REF5/REFN5 accuracy, standard-grade REF5050 (0.1 % + 8 ppm/K), OPA Vos incl. drift',
             'limit': '12 mV', 'worst_mV': w['worst_mV'], 'vector': f"vp{w['vp']} vn{w['vn']} T{w['temp']} corner{w['corner']} FF {w['ff_ohm']}",
             'status': 'PASS' if w['worst_mV'] <= 12 else 'FAIL'}]
    # Manual offset endpoints and centre at the same reference bound, array corner and offsets (run.py corner jobs).
    vs = run.stimuli()
    vecs = []
    for mv in (-5.0, 0.0, 5.0):
        vecs.append(next(v for v in vs if (v['g'], v['in'], v['manual'], v['cv']) == (0.0, 0.0, mv, 0.0)))
    jobs = []
    for s, t, (vp, vn), pot in __import__('itertools').product((1, -1), (0, 50), ((11.4, 11.4), (12.6, 12.6)), (8e3, 12e3)):
        with std_ref():
            cd = corner_cond(s, vp, vn, t, pot)
        cd['vos'] = {u: s * opa_vos(t) for u in run.OPAS}
        jobs.append({'name': f'corner{"+" if s > 0 else "-"} vp{vp} vn{vn} T{t} pot{pot:.0f} std-grade REF, Vos+drift',
                     'cond': cd, 'vectors': vecs})
    jobs = run.attach_refs(pool, jobs)
    mrows = run.flatten(pmap(pool, run.dc_batch, jobs))
    write_csv(out / 'a15-manual.csv', mrows)
    ends = [r for r in mrows if r['manual'] != 0 and not r.get('unsolved')]
    cen = [r for r in mrows if r['manual'] == 0 and not r.get('unsolved')]
    we, wc = max(ends, key=lambda r: abs(r['err_mV'])), max(cen, key=lambda r: abs(r['err_mV']))
    summ.append({'study': 'reference', 'case': 'manual offset endpoints / centre at the same bounds', 'limit': '35 / 15 mV',
                 'worst_mV': f"{abs(we['err_mV']):.2f} / {abs(wc['err_mV']):.2f}", 'vector': f"M={we['manual']} | {we['batch']}",
                 'status': 'PASS' if abs(we['err_mV']) <= 35 and abs(wc['err_mV']) <= 15 else 'FAIL',
                 'unsolved': sum(1 for r in mrows if r.get('unsolved'))})
    return summ


# ---------------------------------------------------------------- soft-start feasibility (REPORT; not adopted)

# Datasheet-fitted level-1 substitutes for two JLCPCB Basic-library MOSFETs (no vendor SPICE model was retrievable:
# the AOS model URLs answer HTTP 404 on 2026-12-19). Sources, retrieved 2026-12-19:
#   AO3401A Rev 3.1 Dec 2023 https://www.aosmd.com/res/datasheets/AO3401A.pdf
#     sha256 0d8e3261ae280e007b5837fff60c55142f2d92af71edc4d02aee6f7a760a785c
#   AO3400A Rev 3.1 Jul 2023 https://www.aosmd.com/res/datasheets/AO3400A.pdf
#     sha256 9c60d0b6c1ddc7609a4b788a91181468d8ffe6c3e9ba425c3d8ffc5ba88c5033
# VTO spans the VGS(th) min/typ/max rows; KP gives the maximum RDS(on) at |VGS| 4.5 V and maximum |VTO|
# (1/(RDS (|VGS|-|VTO|))): AO3401A 60 mohm, 1.3 V -> 5.2 A/V^2; AO3400A 32 mohm, 1.45 V -> 10.2 A/V^2.
# Lumped Cgs = Ciss - Crss, Cgd = Crss, Cds = Coss - Crss (typical, VDS 15 V); body diode fitted to VSD 0.7 V at 1 A.
# Both parts are VGS +-12 V absolute maximum, so the gate network divides the rail to about 6.3 V.
FET_PARTS = {
    'AO3401A': {'vth': (-0.5, -0.9, -1.3), 'kp': 5.2, 'cgs': 590e-12, 'cgd': 55e-12, 'cds': 25e-12},
    'AO3400A': {'vth': (0.65, 1.05, 1.45), 'kp': 10.2, 'cgs': 580e-12, 'cgd': 50e-12, 'cds': 25e-12},
}


# Gate networks: 'generic' is limiter.py's network (tuned for |VTO| 2 V); 'retuned' keeps the capacitive divider at the
# J4 edge (12.6 V x CGD / (CGS + CGD) = 0.26 V) below the 0.5 V minimum VGS(th) and sets dV/dt = Ig / CGD.
NETWORKS = {'generic': dict(cgs='220n', cgd='22n', rg='100k'), 'retuned': dict(cgs='470n', cgd='10n', rg='220k')}


def softstart_lines(vth_idx, net='retuned'):
    p, n = FET_PARTS['AO3401A'], FET_PARTS['AO3400A']
    g = NETWORKS[net]
    return [
        f".model PSS PMOS (LEVEL=1 VTO={p['vth'][vth_idx]} KP={p['kp']} LAMBDA=0.01)",
        f".model NSS NMOS (LEVEL=1 VTO={n['vth'][vth_idx]} KP={n['kp']} LAMBDA=0.01)",
        '.model DBODY D (IS=1e-12 N=1.0 RS=0.05)',
        # Positive rail (P-channel after the SS14): drain pos_l -> fusible -> VCC. Body diode anode drain, cathode source.
        'MPS pos_l gp pos_d pos_d PSS', 'DBP pos_l pos_d DBODY',
        f"CPGS gp pos_d {p['cgs']:.3g}", f"CPGD gp pos_l {p['cgd']:.3g}", f"CPDS pos_l pos_d {p['cds']:.3g}",
        f"CGSP gp pos_d {g['cgs']}", f"CGDP gp mp {g['cgd']}", 'RGDP mp pos_l 10k', f"RGP gp 0 {g['rg']}", f"RGSP gp pos_d {g['rg']}",
        # Negative rail (N-channel): source at the SS14 anode side neg_d, drain neg_l -> fusible -> VEE.
        'MNS neg_l gn neg_d neg_d NSS', 'DBN neg_d neg_l DBODY',
        f"CNGS gn neg_d {n['cgs']:.3g}", f"CNGD gn neg_l {n['cgd']:.3g}", f"CNDS neg_l neg_d {n['cds']:.3g}",
        f"CGSN gn neg_d {g['cgs']}", f"CGDN gn mn {g['cgd']}", 'RGDN mn neg_l 10k', f"RGN gn 0 {g['rg']}", f"RGSN gn neg_d {g['rg']}",
    ]


def softstart_job(job):
    import limiter
    m = run.model()
    rise, cm, vi = job['rise'], job['cap_model'], job['vth_idx']
    elems = limiter._with_limiter(m.sup)
    ramp = benches.pwl([(0, 0), (rise, 12.6)])
    c = Cond(vp=12.6, vn=12.6, cap_model=cm, rail_spec={'pos': ramp, 'neg': ramp},
             extra=[LOAD[0].format(icc=0.026), LOAD[1].format(iee=0.025)] + softstart_lines(vi, job['net']))
    an = ('.options abstol=1e-6\n' if cm == 'bias' else '') + \
        f'.control\ntran {rise / 100:.3g} 0.15 0 {max(rise / 50, 1e-7):.3g}\n' \
        'meas tran ipk max i(vpos)\nmeas tran ipmin min i(vpos)\nmeas tran ink max i(vneg)\nmeas tran inmin min i(vneg)\n' \
        'meas tran ip100 find i(vpos) at=0.1\nmeas tran in100 find i(vneg) at=0.1\n' \
        'let pp = (v(pos_d)-v(pos_l))*(-i(vpos))\nlet pn = (v(neg_l)-v(neg_d))*(-i(vneg))\n' \
        'meas tran ppk max pp\nmeas tran pnk max pn\nmeas tran ep integ pp from=0 to=0.1\nmeas tran en integ pn from=0 to=0.1\n' \
        'let vgp = v(gp)-v(pos_d)\nlet vgn = v(gn)-v(neg_d)\n' \
        'meas tran vgsp min vgp\nmeas tran vgsn max vgn\nmeas tran vgspx max vgp\nmeas tran vgsnx min vgn\n' \
        'meas tran t95 when v(vcc)=10.9 cross=1\nmeas tran t95n when v(vee)=-10.9 cross=1\n.endc'
    try:
        o, _ = circuit.run(circuit.deck(elems, c, an))
    except RuntimeError as e:
        return {'name': job['name'], 'status': 'NOT RUN', 'error': str(e)[-200:]}
    r = benches.meas(o)
    row = {'name': job['name'], 'network': job['net'], 'rise_s': rise, 'cap_model': cm, 'vth': ('min', 'typ', 'max')[vi],
           'peak_pos_mA': max(abs(r['ipk']), abs(r['ipmin'])) * 1e3, 'peak_neg_mA': max(abs(r['ink']), abs(r['inmin'])) * 1e3,
           'pos_100ms_mA': abs(r['ip100']) * 1e3, 'neg_100ms_mA': abs(r['in100']) * 1e3,
           'fet_peak_power_W': max(r['ppk'], r['pnk']), 'fet_energy_mJ': max(r['ep'], r['en']) * 1e3,
           'vgs_extreme_V': max(abs(r['vgsp']), abs(r['vgsn']), abs(r['vgspx']), abs(r['vgsnx'])),
           'ramp_to_10v9_ms': max(r.get('t95', float('nan')), r.get('t95n', float('nan'))) * 1e3}
    row['status'] = 'PASS' if max(row['peak_pos_mA'], row['peak_neg_mA']) <= 150 and \
        max(row['pos_100ms_mA'], row['neg_100ms_mA']) < 40 and row['vgs_extreme_V'] < 12 else 'FAIL'
    return row


def softstart_drop(vi, net='retuned'):
    import limiter
    m = run.model()
    elems = limiter._with_limiter(m.sup)
    c = Cond(vp=11.4, vn=11.4, temp=50, dev={e[1]: 0.05 for e in elems if e[0] == 'R' and e[5] == 'fusible'},
             extra=['ILP vcc 0 DC 0.04', 'ILN 0 vee DC 0.04'] + softstart_lines(vi, net))
    o, _ = circuit.run(circuit.deck(elems, c, '.control\nop\necho BEGIN x\nprint v(vcc) v(vee)\necho END\n.endc'))
    x = circuit.parse_prints(o)['x']
    return max(11.4 - x['v(vcc)'], 11.4 + x['v(vee)'])


def softstart_study(pool, out: Path, quick=False):
    import itertools
    import limiter
    jobs = []
    for net, rise, cm, vi in itertools.product(NETWORKS, (1e-6, 1e-4, 1e-3, 1e-2) if not quick else (1e-6,), ('bias', 'max'), (0, 1, 2)):
        jobs.append({'name': f'{net} gate network, rise {rise:g} s, {cm} capacitance, VGS(th) {("min", "typ", "max")[vi]}',
                     'rise': rise, 'cap_model': cm, 'vth_idx': vi, 'net': net})
    rows = pmap(pool, softstart_job, jobs)
    drops = {('min', 'typ', 'max')[vi]: softstart_drop(vi) for vi in (0, 1, 2)}
    base = limiter.steady_drop(run.model().sup, 'series')
    for r in rows:
        r['drop_40mA_V'] = drops[r['vth']]
    write_csv(out / 'a15-softstart.csv', rows)
    summ = []
    for net in NETWORKS:
        sel = [r for r in rows if r['network'] == net]
        ok = [r for r in sel if r.get('status') != 'NOT RUN']
        w = max(ok, key=lambda r: max(r['peak_pos_mA'], r['peak_neg_mA']))
        summ.append({'study': 'softstart', 'case': f'AO3401A (+12 V) / AO3400A (-12 V), {net} gate network {NETWORKS[net]}, '
                     'datasheet-fitted level-1', 'limit': '150 mA peak, <40 mA at 100 ms, |VGS| < 12 V, drop budget',
                     'worst_peak_mA': max(w['peak_pos_mA'], w['peak_neg_mA']), 'vector': w['name'],
                     'max_fet_energy_mJ': max(r['fet_energy_mJ'] for r in ok), 'max_fet_peak_power_W': max(r['fet_peak_power_W'] for r in ok),
                     'max_vgs_V': max(r['vgs_extreme_V'] for r in ok), 'max_ramp_ms': max(r['ramp_to_10v9_ms'] for r in ok),
                     'drop_40mA_V': max(drops.values()), 'present_drop_40mA_V': base, 'drop_budget_V': limiter.BUDGET_V,
                     'rows_pass': sum(1 for r in sel if r['status'] == 'PASS'), 'rows': len(sel),
                     'status': 'REPORT', 'not_run': sum(1 for r in sel if r.get('status') == 'NOT RUN')})
    return summ


# ---------------------------------------------------------------- A14 candidate qualification

def opa4991_vos(t):
    """SBOS969 6.7 (A14 evidence opa4991): +-830 uV max at 25 C, +-850 uV max over -40..125 C."""
    return 830e-6 if t == 25 else 850e-6


def cand_cond(mark, **kw):
    cd = run.cond_dict(**kw)
    cd['extra'] = cd.get('extra', []) + [mark]
    return cd


def _safe(fn, job):
    try:
        return fn(job)
    except Exception as e:  # noqa: BLE001 - reported as NOT RUN, never dropped
        return {'name': job['name'], 'status': 'NOT RUN', 'error': str(e)[-300:]}


def safe(fn):
    import functools
    return functools.partial(_safe, fn)


safe_lamp, safe_step, safe_over, safe_noise, safe_short, safe_batch = (
    safe(run.lamp_job), safe(run.step_job), safe(run.overload_job), safe(run.noise_job), safe(run.short_job), safe(run.dc_batch))


def candidates_study(pool, out: Path, quick=False):
    """A14 candidates (issue #37 manager note): OPA4991 at U3 (config A) on the gates U3 touches; a bounding white-LED
    VF for XL-1005UWC on the lamp gate. Diodes, OPA4197IDR and the AC1210 resistor are closed by data-sheet comparison
    in the README (no model change)."""
    import itertools
    summ, rows = [], {}
    U3 = MARK_U3
    # DC accuracy with U3 = OPA4991 at its offset bound, run.py's opposing corner, every |S| <= 9 V vector.
    vecs = [v for v in run.stimuli() if abs(v['ideal']) <= 9]
    jobs = []
    for sg, t, vp in itertools.product((1, -1), (0, 50), (11.4, 12.6)):
        cd = corner_cond(sg, vp, vp, t, 8e3)
        cd['vos'].update({u: sg * opa4991_vos(t) for u in ('U3A', 'U3B', 'U3C', 'U3D')})
        cd['extra'] = [U3]
        jobs.append({'name': f'U3=OPA4991 corner{"+" if sg > 0 else "-"} vp{vp} vn{vp} T{t}', 'cond': cd, 'vectors': vecs})
    if quick:
        jobs = jobs[:1]
    jobs = run.attach_refs(pool, jobs)
    dc = run.flatten(pmap(pool, safe_batch, jobs))
    write_csv(out / 'a15-cand-u3-dc.csv', dc)
    ok = [r for r in dc if 'err_mV' in r]
    w = max(ok, key=lambda r: abs(r['err_mV']))
    nr = sum(1 for r in dc if r.get('unsolved') or r.get('status') == 'NOT RUN')
    summ.append({'study': 'candidates', 'case': 'U3 = OPA4991: combined loaded error |S| <= 9 V at corner +- (Vos 850 uV)',
                 'limit': '100 mV', 'worst_mV': abs(w['err_mV']), 'vector': f"id {w['id']} | {w['batch']}",
                 'status': 'PASS' if abs(w['err_mV']) <= 100 and not nr else ('FAIL' if abs(w['err_mV']) > 100 else 'NOT RUN'),
                 'not_run': nr})
    g, err = gains_of([r for r in ok if r['batch'] == w['batch']]) if all(
        any((r['g'], r['in'], r['cv']) == k for r in ok if r['batch'] == w['batch']) for k in
        ((-1.0, 5.0, 0.0), (-1.0, -5.0, 0.0))) else ({}, {})
    # Lamps
    ljobs = []
    for t, sg in itertools.product((0, 25, 50) if not quick else (25,), (1, -1)):
        dev = {run.rname(f'{x}_SNS', 'AGND'): sg * 0.01 for x in ('LIN', 'LCV', 'LOUT')}
        dev.update({run.rname(top, f'{x}_HALF'): -sg * 0.01 for top, x in
                    (('IN_BUFFER', 'LIN'), ('OFFSET_BUFFER', 'LCV'), ('OUT_INTERNAL', 'LOUT'))})
        for mark, tag in ((U3, 'U3=OPA4991'), (MARK_LED, 'LED VF bound 3.3 V'), (None, 'baseline')):
            cd = run.cond_dict(temp=t, dev=dev, lks=run.LKS_MAX, vp=11.4, vn=11.4)
            if mark:
                cd['extra'] = [mark]
            ljobs.append({'name': f'{tag} lamps T{t} corner{sg:+d} vp11.4', 'cond': cd, 'tag': tag})
    lrows = run.flatten(pmap(pool, safe_lamp, ljobs))
    write_csv(out / 'a15-cand-lamps.csv', lrows)
    for tag in ('U3=OPA4991', 'LED VF bound 3.3 V', 'baseline'):
        sel = [r for r in lrows if r['name'].startswith(tag)]
        if any(r.get('status') == 'NOT RUN' for r in sel):
            summ.append({'study': 'candidates', 'case': f'{tag}: lamps', 'status': 'NOT RUN'})
            continue
        ev = run.lamp_eval(sel)
        drv = max(abs(r.get('v(out_internal)', 0)) for r in sel)
        summ.append({'study': 'candidates', 'case': f'{tag}: lamp currents at 11.4 V rails', 'limit': '0.40-0.65 mA, <=15 %, <=10 uA, monotonic',
                     'worst': ev['worst'], 'vector': ev['vector'], 'status': ev['status']})
    # Step, overload, short, noise with U3 = OPA4991
    sj = [{'name': f'U3=OPA4991 step RL{rl:.0f} CL{cl:g} pol{p:+d}', 'pol': p, 'cond': cand_cond(U3, rl=rl, cl=cl)}
          for (rl, cl), p in itertools.product([(1e4, 0.0), (1e4, 2.2e-9), (1e5, 2.2e-9)] + ([] if quick else [(1e4, 10e-9)]), (1, -1))]
    srows = pmap(pool, safe_step, sj)
    write_csv(out / 'a15-cand-step.csv', srows)
    main = [r for r in srows if 'overshoot_pct' in r and 'CL1e-08' not in r['name']]
    st = [r for r in srows if 'CL1e-08' in r['name'] and 'late_pp_mV' in r]
    summ.append({'study': 'candidates', 'case': 'U3 = OPA4991: step 0 -> +-5 V', 'limit': '<=15 %, 1 % in 100 us; 10 nF no oscillation',
                 'worst': f"{max(r['overshoot_pct'] for r in main):.2f} %, {max(r['settle_1pct_us'] for r in main):.1f} us"
                          + (f"; 10 nF late {max(r['late_pp_mV'] for r in st):.3f} mV p-p" if st else ''),
                 'status': 'PASS' if all(r['overshoot_pct'] <= 15 and r['settle_1pct_us'] <= 100 for r in main) and len(main) == len(
                     [j for j in sj if 'CL1e-08' not in j['name']]) and all(r['late_pp_mV'] < 1 for r in st) else 'FAIL',
                 'not_run': sum(1 for r in srows if r.get('status') == 'NOT RUN')})
    oj = [{'name': f'U3=OPA4991 ov vp{vp} vn{vp} RL{rl:.0f} CL{cl:g} pol{p:+d} tgt{tg:+d}', 'pol': p, 'target': tg,
           'cond': cand_cond(U3, vp=vp, vn=vp, rl=rl, cl=cl)}
          for vp, (rl, cl), p, same in itertools.product((11.4, 12.6) if not quick else (12.0,), [(1e4, 2.2e-9), (1e5, 2.2e-9)],
                                                         (1, -1), (True, False)) for tg in [2 * p if same else -2 * p]]
    orows = pmap(pool, safe_over, oj)
    for r in orows:
        r.pop('_wave', None)
    write_csv(out / 'a15-cand-overload.csv', orows)
    ok = [r for r in orows if 'recovery_us' in r]
    summ.append({'study': 'candidates', 'case': 'U3 = OPA4991: overload +-15 V -> +-2 V', 'limit': '20 mV in <=1 ms, hold 10 ms, CLIP',
                 'worst': f"{max(r['recovery_us'] for r in ok):.1f} us; tip {min(r['overload_tip_V'] for r in ok):.3f} / {max(r['overload_tip_V'] for r in ok):.3f} V",
                 'status': 'FAIL' if not all(r['recovery_us'] <= 1000 and r['held_ms_after'] >= 10 and
                                             r['clip_led_mA_during'] >= 0.5 for r in ok) else
                           ('NOT RUN' if len(ok) < len(oj) else 'PASS'),
                 'not_run': len(oj) - len(ok)})
    sh = run.flatten(pmap(pool, safe_short, [{'name': 'U3=OPA4991 short vp12.6 vn12.6', 'cond': cand_cond(U3, vp=12.6, vn=12.6)}]))
    write_csv(out / 'a15-cand-short.csv', sh)
    if sh and 'icc_A' in sh[0]:
        summ.append({'study': 'candidates', 'case': 'U3 = OPA4991: output jack short', 'limit': '<=60 mA per rail',
                     'worst': f"{max(max(r['icc_A'], r['iee_A']) for r in sh) * 1e3:.2f} mA, amp {max(abs(r['amp_current_mA']) for r in sh):.2f} mA, "
                              f"R15+R16 {max(r['r25_r26_W'] for r in sh) * 1e3:.1f} mW",
                     'status': 'PASS' if max(max(r['icc_A'], r['iee_A']) for r in sh) <= 0.060 else 'FAIL'})
    nj = [{'name': f'U3=OPA4991 noise g{2 * ga - 1:+g} RL1e4 T50', 'cond': cand_cond(U3, rs_in=0, rs_cv=0, a=ga, b=0.5, rl=1e4, temp=50)}
          for ga in ((0.0, 0.5, 1.0) if not quick else (0.5,))]
    nrows = pmap(pool, safe_noise, nj)
    write_csv(out / 'a15-cand-noise.csv', nrows)
    okn = [r for r in nrows if 'signal_uVrms' in r]
    if okn:
        summ.append({'study': 'candidates', 'case': 'U3 = OPA4991: output noise 20 Hz-20 kHz (signal bench, vendor noise)',
                     'limit': '100 uVrms', 'worst': f"{max(r['signal_uVrms'] for r in okn):.2f} uVrms",
                     'status': 'PASS' if max(r['signal_uVrms'] for r in okn) <= 100 and len(okn) == len(nj) else 'NOT RUN'})
    # Loop stability of U3A-U3D with the candidate model
    fb = {'U3A': 'out_fb', 'U3B': 'lin_sns', 'U3C': 'lcv_sns', 'U3D': 'lout_sns'}
    stj = []
    for sec in fb:
        loads = [(1e4, 0.0), (1e4, 2.2e-9), (1e5, 0.0)] if sec == 'U3A' else [(1e4, 2.2e-9)]
        biases = [0] if sec == 'U3A' else ([-5, -1, 1, 5] if not quick else [5])
        for (rl, cl), vin in itertools.product(loads, biases):
            stj.append({'name': f'U3=OPA4991 {sec} RL{rl:.0f} CL{cl:g} bias{vin:+g}', 'sec': sec, 'fbnet': fb[sec], 'bias': vin,
                        'ref_bias': 0, 'cond': cand_cond(U3, rl=rl, cl=cl, a=1.0), 'stress': False})
    strows = pmap(pool, run.safe_stability, stj)
    write_csv(out / 'a15-cand-stability.csv', strows)
    ran = [r for r in strows if not r.get('error') and r.get('pm_deg') is not None]
    if ran:
        wpm = min(ran, key=lambda r: r['pm_deg'])
        gms = [r for r in ran if r.get('gm_db') is not None]
        summ.append({'study': 'candidates', 'case': 'U3 = OPA4991: loop stability U3A-U3D', 'limit': 'PM >= 50 deg, GM >= 8 dB',
                     'worst': f"PM {wpm['pm_deg']:.1f} deg ({wpm['name']})" + (f", GM {min(r['gm_db'] for r in gms):.1f} dB" if gms else ''),
                     'status': 'PASS' if len(ran) == len(stj) and all(r['pm_deg'] >= 50 and (r.get('gm_db') is None or r['gm_db'] >= 8) for r in ran)
                     else ('NOT RUN' if len(ran) < len(stj) and all(r['pm_deg'] >= 50 for r in ran) else 'FAIL'),
                     'not_run': len(stj) - len(ran)})
    return summ


STUDIES = {'candidates': candidates_study, 'softstart': softstart_study, 'reference': reference_study, 'gain': gain_study, 'clip': clip_study, 'inrush': inrush_study, 'faults': fault_study}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True, type=Path)
    ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('--studies', default=','.join(STUDIES))
    ap.add_argument('--quick', action='store_true')
    ap.add_argument('--record', action='store_true')
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    import os
    os.environ['AO_SIM_RETRY_LOG'] = str(a.out / 'a15-retries.log')
    run.model()
    pool = Pool(a.jobs) if a.jobs > 1 else None
    summary = {'netlist_connectivity_sha256': run.model().digest, 'mode': 'QUICK' if a.quick else 'FULL',
               'scripts_sha256': {p.name: __import__('hashlib').sha256(p.read_bytes()).hexdigest()
                                  for p in sorted(HERE.glob('*.py'))}, 'rows': {}}
    path = a.out / 'a15-summary.json'
    if path.exists():
        summary['rows'] = json.loads(path.read_text()).get('rows', {})
    for name in a.studies.split(','):
        t0 = time.time()
        res = STUDIES[name](pool, a.out, a.quick)
        if name == 'gain':
            res, adverse = res
            summary['gain_adverse_general'] = adverse
        summary['rows'][name] = {'seconds': round(time.time() - t0, 1), 'rows': res}
        path.write_text(json.dumps(summary, indent=1, default=str) + '\n')
        print(name, json.dumps(res, default=str)[:2000], flush=True)
    if a.record:
        RESULTS.mkdir(parents=True, exist_ok=True)
        for p in a.out.glob('a15-*'):
            shutil.copy(p, RESULTS / p.name)
    return 0


if __name__ == '__main__':
    sys.exit(main())
