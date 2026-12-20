"""Reduced loaded screen from verified native exports. No device qualification."""
import csv
import hashlib
import itertools
import json
import math
from pathlib import Path
import re
import subprocess
import sys

import verify
import spec  # noqa: E402  (path set by verify)

ROOT = verify.REPO
R01 = ROOT / 'project/reference/ao/r01'


def resistors(out):
    expected = verify.expected()
    for name in verify.VARIANTS:
        errors = verify.check(out, name, *expected)
        if errors:
            raise ValueError(errors)
    _, comps = verify.netlist(out / (verify.VARIANTS[0]+'.xml'))
    values = {}
    # Index i is the i-th resistive element in spec order (discrete R or array unit).
    spec.build()
    if len(spec.SLOTS) != 46:  # 40 channel elements + 6 soft-start resistors (A20, appended after the reduction's 28)
        raise ValueError('resistive element count changed, review the reduction')
    for i, (ref, _, _) in enumerate(spec.SLOTS[:28], 1):
        value = comps[ref][2].split()[0]
        number, unit = re.fullmatch(r'([0-9.]+)([kM]?)', value).groups()
        values[i] = float(number) * {'': 1, 'k': 1e3, 'M': 1e6}[unit]
    return values


def solve(r, case, pos, neg, rin, rcv, load, ron, pot):
    g, x, manual, cv, ideal = case
    hi, lo = pos-.45-.04*r[1]-.5, -neg+.45+.04*r[2]+.5

    def clip(v):
        return min(hi, max(lo, v))

    def tap(f, high, low, series, bias):
        return (low+(high-low)*f)*bias/(bias+series+pot*f*(1-f))

    signal = x*r[9]/(rin+ron+r[9])
    offset = cv*r[11]/(rcv+ron+r[11])
    w = tap((g+1)/2, signal, 0, r[13], r[14])
    atten = clip(w+(w-signal)*r[18]/r[17])
    bias = tap((manual+5)/10, 5, -5*r[8]/r[7], r[15], r[16])
    summer = clip(-r[22]*(atten/r[19]+bias/r[20]+offset/r[21]))
    internal = clip(-summer*r[24]/r[23])
    # Two parallel DC drive paths including the local return via sense.
    sense = r[27]+ron
    drive = r[25]+r[26]+ron
    rout = 1/(1/drive+1/(sense+r[28]))
    tip = internal/(1+sense/(sense+r[28])*rout/load)
    amp = clip(tip*(1+rout/load))
    tip = amp/(1+rout/load)
    return internal, amp, tip, abs(tip-ideal)*1000


def recovery(out, r):
    # Behavioral 50 kHz closed-loop driver followed by the loaded RC.
    # Exact two-pole step response sampled at two resolutions.
    worst = {}
    with (out/'recovery.csv').open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow('pos neg sign return_V load ohm_switch pF step_ns pre_V overload_tip_V final_V settle_us'.split())
        for pos, neg, sign, target, load, ron, pf in itertools.product(
                (11.4,12,12.6), (11.4,12,12.6), (-1,1), (-2,2),
                (1e4,1e5), (8.3,25), (0,100,1000,2200,10000)):
            args = pos, neg, 100, 100, load, ron, 10000
            pre, _, start, _ = solve(r, (1,5*sign,5*sign,5*sign,15*sign), *args)
            end = solve(r, (1,target,0,0,target), *args)[2]
            a = 1/(2*math.pi*50000)
            b = pf*1e-12/(1/load+1/(r[25]+r[26]+ron)+1/(r[28]+r[27]+ron))

            def response(t):
                decay = (a*math.exp(-t/a)-(b*math.exp(-t/b) if b else 0))/(a-b)
                return end+(start-end)*decay

            for ns in (100,50):
                # Monotone response: bracket first in-band sample after 100 ms overload.
                left, right = 0, 1000000//ns
                while right-left > 1:
                    mid = (right+left)//2
                    if abs(response(mid*ns*1e-9)-target) <= .020:
                        right = mid
                    else:
                        left = mid
                if abs(response(right*ns*1e-9)-target) > .020 or abs(end-target) > .020:
                    raise ValueError('recovery exceeds 1 ms or leaves band')
                row = pos,neg,sign,target,load,ron,pf,ns,pre,start,end,right*ns/1000
                writer.writerow(row)
                key = 'stress' if pf == 10000 else 'nominal'
                worst[key] = max(worst.get(key, 0), row[-1])
    print('Behavioral recovery us', worst)


def main(out):
    r = resistors(out)
    grid = out/'grid.csv'
    subprocess.run([sys.executable, str(R01/'screen.py'), '--csv', str(grid)], check=True)
    with grid.open() as stream:
        cases = [tuple(map(float, row[:-1])) for row in list(csv.reader(stream))[1:]]
    frozen = json.loads((R01/'linear-oracle.json').read_text())['runs']
    if len(cases) != 135 or len(frozen) != 7:
        raise ValueError('unexpected stimulus count')
    cases += frozen + [(1,5*s,0,4*s,9*s) for s in (-1,1)]
    worst = {}
    with (out/'loaded.csv').open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow('id gain in manual cv ideal pos neg Rs_in Rs_cv load Ron pot internal amp tip error_mV group'.split())
        for i, case in enumerate(cases):
            for args in itertools.product((11.4,12,12.6), (11.4,12,12.6), (0,100,1000),
                                          (0,100,1000), (1e4,1e5), (8.3,25), (8000,10000,12000)):
                result = solve(r, case, *args)
                group = 'stress' if 1000 in args[2:4] else 'accepted-source'
                if abs(case[-1]) <= 9:
                    worst[group] = max(worst.get(group, 0), result[-1])
                writer.writerow([i,*case,*args,*result,group])
    print('Worst loaded mV within ±9 V', worst)
    recovery(out, r)
    for path in [Path(__file__), ROOT/'hardware/shared/ao.kicad_sch', *sorted(out.glob('*.xml'))]:
        print(hashlib.sha256(path.read_bytes()).hexdigest(), path.name)
    if worst['accepted-source'] > 100:
        raise SystemExit('loaded error exceeds 100 mV')


if __name__ == '__main__':
    main(Path(sys.argv[1]))
