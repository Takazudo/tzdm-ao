#!/usr/bin/env python3
"""A15 closed-form corner arithmetic (issue #37). Pure Python, no simulator: the CI regression tests import it.

  python3 hardware/shared/sim/a15_analytic.py          # print every table as JSON

Every input is a cited data-sheet or LIMITS.md value; nothing here replaces the model-based runs in a15.py/run.py.
"""
from __future__ import annotations

import json
import sys

# project/a2/LIMITS.md, Clip onset gate and "What the A2 arithmetic establishes".
CLIP_LO, CLIP_HI = 9.90, 10.10
REF_ALLOC = 12e-3          # REF5/REFN5 within 12 mV (Reference gate)
GAIN_LIMIT = 0.005         # Gain and CV row
A2_RATIO_ALLOC_MV = 35.04  # opposing ratio allocation, r = 1.0005/0.9995
A2_OTHER_ALLOC_MV = 20 + 12 + 6 + 10 + 10   # source/switch/wiper, reference, offsets, leakage, residual
A2_TOTAL_LIMIT_MV = 100.0

# LM393B, SLCS005AH section 5.5 (LM393B table): VIO +-4 mV and IB -50 nA max over -40..85 C.
LM393B_VOS_FULL = 4e-3
LM393B_IB_MAX = 50e-9
# Divider parts (clip divider R28/R29). Present: YAGEO RC0603FR-07100KL, 1 %, +-100 ppm/K (owner bundle
# component-yageo-rc-l-resistors). Candidate: YAGEO RT0603BRD07100KL, 0.1 %, +-25 ppm/K (spec sheet retrieved
# 2026-12-19, sha256 8c80e4bdf6afef9dab1883a180ff681b599145654855a11d7310cf8294327a73).
DIVIDERS = {'RC0603FR-07100KL': (0.01, 100e-6), 'RT0603BRD07100KL': (0.001, 25e-6)}
DT = 25.0  # LIMITS temperatures 0/25/50 C: 25 K from the 25 C reference

# Vishay ACAS AT grade U (owner bundle component-vishay-acas-at-arrays): relative tolerance 0.05 %, relative TCR
# (tracking to the medial axis) 5 ppm/K, relative drift 0.05 % after 1000 h at P70.
ACAS_REL, ACAS_REL_TCR, ACAS_REL_DRIFT = 0.0005, 5e-6, 0.0005


def clip_window(mpn, ref_err=REF_ALLOC, vos=LM393B_VOS_FULL, ib_total=2 * LM393B_IB_MAX, r=100e3):
    """Lowest and highest |OUT_INTERNAL| at which a CLIP comparator trips, either polarity.

    Trip: |OUT| = (|REF| + Vos - Ib Rth) (R28 + R29) / R29 for the positive side, and with Ib adding for the
    negative side (both comparator inputs on CLIP_HALF source current into it: LM393B PNP inputs). Opposing
    tolerance and opposing TCR over 25 K. ib_total = 2 x IB max bounds both comparator pins.
    """
    tol, tcr = DIVIDERS[mpn]
    d = tol + tcr * DT
    k_hi = ((1 + d) + (1 - d)) / (1 - d)
    k_lo = ((1 - d) + (1 + d)) / (1 + d)
    rth = r * (1 - d) * r * (1 + d) / (2 * r)
    hi = (5.0 + ref_err + vos + ib_total * rth) * k_hi
    lo = (5.0 - ref_err - vos - ib_total * rth) * k_lo
    return lo, hi


def clip_status(mpn, **kw):
    lo, hi = clip_window(mpn, **kw)
    return 'PASS' if CLIP_LO <= lo and hi <= CLIP_HI else 'FAIL'


def a2_ratio_term_mv(r):
    """LIMITS.md opposing-ratio contribution 5(r^3-1) + 10(r^2-1) in mV for a +-9 V full-scale sum."""
    return (5 * (r ** 3 - 1) + 10 * (r ** 2 - 1)) * 1e3


def ratio(dev):
    return (1 + dev) / (1 - dev)


def a2_budget():
    """The A2 allocation with the fitted array's relative tolerance plus 25 K tracking, and with 1000 h drift."""
    rows = []
    for name, dev in (('A2 assumption 0.05 % incl. drift', 0.0005),
                      ('ACAS grade U at 0/50 C (0.05 % + 5 ppm/K x 25 K)', ACAS_REL + ACAS_REL_TCR * DT),
                      ('ACAS grade U at 0/50 C after 1000 h relative drift', ACAS_REL + ACAS_REL_TCR * DT + ACAS_REL_DRIFT)):
        term = a2_ratio_term_mv(ratio(dev))
        total = term + A2_OTHER_ALLOC_MV
        rows.append({'case': name, 'element_dev_pct': dev * 100, 'ratio_term_mV': term, 'total_mV': total,
                     'reserve_mV': A2_TOTAL_LIMIT_MV - total, 'closes': total <= A2_TOTAL_LIMIT_MV})
    return rows


def gain_stack(rs=100.0, ron=25.0, zin=100e3, dev=ACAS_REL + ACAS_REL_TCR * DT, stages=3):
    """Linear gain-error stack of the g = -1 path at the opposing array corner (unity-relative, V/V).

    Three ratio stages (attenuverter, summer, sign restore) each at r = (1+d)/(1-d), plus the source and switch loss
    into the input termination. Ignores amplifier gain, leakage and the output Kelvin path (the model run adds them).
    """
    ratio_err = 1 - (1 / ratio(dev)) ** stages
    loss = (rs + ron) / (zin + rs + ron)
    total = 1 - (1 - ratio_err) * (1 - loss)
    return {'ratio_err': ratio_err, 'loss': loss, 'total': total, 'margin_ppm': (GAIN_LIMIT - total) * 1e6}


def margin_ppm(worst_err, limit=GAIN_LIMIT):
    """Unity-relative margin in ppm (absolute V/V difference x 1e6)."""
    return (limit - worst_err) * 1e6


# Samsung MLCC DC-bias readings (typical, 25 C, owner bundle component-samsung-cl-mlcc facts *-dc-bias-*), K tolerance
# 10 %, X5R/X7R +-15 % over temperature. The typical curve is not a guaranteed minimum.
CAPS = {
    'C1/C2 VCC/VEE bulk (CL31A106KBHNNNE 10 uF X5R)': (10e-6, ((11.5, 0.6449), (12.6, 0.6804))),
    'C5 REF_OUT (CL31A106KBHNNNE 10 uF X5R)': (10e-6, ((5.0, 0.2724),)),
    'C3 REF5050 VIN (CL31B475KBHNNNE 4.7 uF X7R)': (4.7e-6, ((11.5, 0.1948), (12.6, 0.2254))),
    'C9/C10/C13/C14/C17/C18 quad local (CL10A105KB8NNNC 1 uF X5R)': (1e-6, ((11.5, 0.6952), (12.6, 0.7264))),
}
TOL_K, TCC = 0.10, 0.15
REF5050_CL = (1e-6, 50e-6)  # owner bundle fact-ref5050aidgkr-output-cap


def caps_under_bias():
    rows = []
    for name, (c0, pts) in CAPS.items():
        for v, drop in pts:
            typ = c0 * (1 - drop)
            rows.append({'part': name, 'bias_V': v, 'typical_uF': typ * 1e6,
                         'low_uF': typ * (1 - TOL_K) * (1 - TCC) * 1e6, 'high_uF': c0 * (1 + TOL_K) * 1e6})
    return rows


def c5_in_ref5050_range():
    r = next(x for x in caps_under_bias() if x['part'].startswith('C5'))
    return REF5050_CL[0] * 1e6 <= r['low_uF'] and r['high_uF'] <= REF5050_CL[1] * 1e6


def main():
    out = {
        'clip': {m: dict(zip(('lo_V', 'hi_V'), clip_window(m)), status=clip_status(m)) for m in DIVIDERS},
        'clip_single_pin_bias': {m: dict(zip(('lo_V', 'hi_V'), clip_window(m, ib_total=LM393B_IB_MAX))) for m in DIVIDERS},
        'a2_budget': a2_budget(),
        'gain_stack_grade_U': gain_stack(),
        'gain_stack_a2_assumption': gain_stack(dev=0.0005),
        'caps_under_bias': caps_under_bias(),
        'c5_in_ref5050_range': c5_in_ref5050_range(),
    }
    json.dump(out, sys.stdout, indent=1)
    print()


if __name__ == '__main__':
    main()
