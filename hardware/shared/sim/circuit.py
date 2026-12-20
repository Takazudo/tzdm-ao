"""Build ngspice decks from the derived element list and run them.

All component values are resolved here from a condition dictionary, so a deck
is fully determined by (netlist digest, model hashes, condition). Values are
written literally; batched DC sweeps use `alter` on the same deck.
"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import netlist
from models.fetch import RECEIPTS, patched, verify

HERE = Path(__file__).resolve().parent
LIBS = [HERE / 'models' / 'fitted-diodes.lib', HERE / 'models' / 'tmux7412f-behavioral.lib']

# Tolerance classes. general: Yageo RC-L 1 % / 100 ppm/K; fusible: Kamaya FRC32C2B2R2JTP 5 %, +-1000 ppm/K
# (owner bundle fact-frc32c2b2r2jtp-tcr; default applied with + sign, the larger drop when hot).
# array: Vishay ACAS AT grade U (component-vishay-acas-at-arrays): absolute 0.1 % and 10 ppm/K for every element,
# relative 0.05 % and 5 ppm/K tracking to the array medial axis. An element is modelled as
# R0 (1 + m_pkg + d_i)(1 + (t_pkg + t_i)(T - 25)) with |d_i| <= ARRAY_REL, |t_i| <= ARRAY_REL_TCR and
# |m_pkg + d_i| <= ARRAY_ABS, |t_pkg + t_i| <= ARRAY_ABS_TCR (see run.array_dev).
TOL = {'array': 0.001, 'general': 0.01, 'precision': 0.001, 'fusible': 0.05}
TCR = {'array': 10e-6, 'general': 100e-6, 'precision': 25e-6, 'fusible': 1000e-6}
ARRAY_ABS, ARRAY_REL, ARRAY_ABS_TCR, ARRAY_REL_TCR = 0.001, 0.0005, 10e-6, 5e-6
CAPTOL = {'mlcc': 0.20, 'c0g': 0.25}
CAPTOL_K = 0.10  # every fitted MLCC is tolerance code K (owner bundles); 'max' capacitor model, no DC-bias derating
OPA_VOS_MAX = 100e-6     # SBOS737C 6.7, VS=+-18 V, 25 C max
OPA_VOS_DRIFT = 2.5e-6   # SBOS737C 6.7, VCM=(V+)-3 V max, per K
CMP_VOS_MAX = 2.5e-3     # SLCS005AH 5.5 LM393B 25 C max (4 mV over -40..85 C)
REF_ACC = 0.0005         # SBOS410O 6.5 high grade initial accuracy +-0.05 %
REF_DRIFT = 3e-6         # SBOS410O 6.5 high grade max ppm/K


def vendor_includes(noise=False):
    bad = verify()
    if bad:
        raise SystemExit('VENDOR MODELS MISSING: run python3 hardware/shared/sim/models/fetch.py\n' + '\n'.join(bad))
    return [patched(e, noise) for e in RECEIPTS["vendor"]]


@dataclass
class Cond:
    vp: float = 12.0
    vn: float = 12.0
    temp: float = 25.0
    rs_in: float = 100.0
    rs_cv: float = 100.0
    v_in: float = 0.0
    v_cv: float = 0.0
    a: float = 0.5          # RV1 electrical fraction from CCW (pin 1)
    b: float = 0.5          # RV2 electrical fraction from CCW (pin 1)
    rl: float = 10e3
    cl: float = 0.0
    ron: float = 8.3
    pot: dict = field(default_factory=lambda: {'RV1': 10e3, 'RV2': 10e3})
    dev: dict = field(default_factory=dict)      # ref -> fractional deviation of R
    tcr: dict = field(default_factory=dict)      # ref -> TCR override (1/K)
    cap: dict = field(default_factory=dict)      # ref -> factor
    vos: dict = field(default_factory=dict)      # amplifier section -> V
    ref_err: float = 0.0                         # added to REF5050 output (V)
    lks: float = 1.0                             # diode leakage scale (1 = data-sheet maximum, see fit.py)
    ilk_sw: float = 0.0                          # TMUX leakage (A)
    src: dict = field(default_factory=dict)      # fixture overrides: name -> spice source spec
    fixture: dict = field(default_factory=dict)  # J3 -> ('source', rs) to force the output jack
    rail_spec: dict = field(default_factory=dict)  # 'pos'/'neg' -> spice spec (default DC)
    rail_r: float = 0.0
    loop_break: str | None = None               # amplifier section whose IN- is broken for loop gain
    pot_ctl: dict = field(default_factory=dict)  # 'RV1'/'RV2' -> spice source spec of the fraction (0..1)
    extra: list = field(default_factory=list)    # bench fixture lines (cut-net sources, loads)
    cap_model: str = 'nominal'                   # 'nominal', 'bias' (typical DC-bias curve) or 'max' (C0 x 1.1)
    fet_vth: str = 'typ'                         # soft-start FET VGS(th) corner: 'min', 'typ' or 'max' (see FETS)


# Datasheet-fitted level-1 substitutes for the soft-start FETs (no AOS SPICE model was retrievable; the model URLs
# answered HTTP 404 on 2026-12-19). Owner bundles component-aos-ao3401a / -ao3400a, AOS Rev 3.1 data sheets:
# VTO spans the VGS(th) min/typ/max rows; KP gives the maximum RDS(on) at |VGS| 4.5 V and maximum |VTO|
# (1/(RDS (|VGS|-|VTO|))): AO3401A 60 mohm, 1.3 V -> 5.2 A/V^2; AO3400A 32 mohm, 1.45 V -> 10.2 A/V^2.
# Lumped Cgs = Ciss - Crss, Cgd = Crss, Cds = Coss - Crss (typical, |VDS| 15 V); body diode fitted to VSD 0.7 V at 1 A.
FETS = {
    'AO3401A': {'vth': {'min': -0.5, 'typ': -0.9, 'max': -1.3}, 'kp': 5.2, 'cgs': 590e-12, 'cgd': 55e-12, 'cds': 25e-12},
    'AO3400A': {'vth': {'min': 0.65, 'typ': 1.05, 'max': 1.45}, 'kp': 10.2, 'cgs': 580e-12, 'cgd': 50e-12, 'cds': 25e-12},
}


def fet_lines(e, c):
    _, ref, d, g, s, pol, part = e
    p = FETS[part]
    m = f'{part}_{c.fet_vth}'.upper()
    out = [f".model {m} {'PMOS' if pol == 'P' else 'NMOS'} (LEVEL=1 VTO={p['vth'][c.fet_vth]} KP={p['kp']} LAMBDA=0.01)",
           f'M{ref} {d} {g} {s} {s} {m}',
           # body diode: anode drain / cathode source (P), anode source / cathode drain (N)
           f'DB{ref} {d} {s} DBODY_SS' if pol == 'P' else f'DB{ref} {s} {d} DBODY_SS',
           f"CGS{ref} {g} {s} {p['cgs']:.3g}", f"CGD{ref} {g} {d} {p['cgd']:.3g}", f"CDS{ref} {d} {s} {p['cds']:.3g}"]
    return out


def bias_fit(points):
    """(n, V0) of f(V) = 1/(1+(V/V0)^n) by least squares on ln(1/f-1) = n ln V - n ln V0."""
    import math
    xs = [math.log(v) for v, _ in points]
    ys = [math.log(1 / f - 1) for _, f in points]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    n = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    return n, math.exp(mx - my / n)


def r_value(e, c: Cond):
    _, ref, _, _, nom, cls = e
    tcr = c.tcr.get(ref, TCR[cls])
    return nom * (1 + c.dev.get(ref, 0.0)) * (1 + tcr * (c.temp - 25.0))


def deck(elems, c: Cond, analysis: str, title='AO channel', ideal=False, nodeset: dict | None = None,
         noise=False) -> str:
    L = [f'* {title} — generated from KiCad XML by hardware/shared/sim/circuit.py']
    for inc in ([] if ideal else vendor_includes(noise)) + LIBS:
        L.append(f'.include "{inc}"')
    # Gear integration: with TI's 1 F internal capacitors trapezoidal LTE control collapses the step and, with a
    # relaxed chgtol, settles to wrong values; gear reproduces the small-step reference result (see README).
    # abstol 1e-10 A: the default 1e-12 lets the OPAx197 models chatter at ~10 ns steps on some vectors (stall);
    # node voltages change by <0.01 uV against the default on the quick DC batch (README, solver settings).
    L.append(f'.options temp={c.temp} method=gear abstol=1e-10')
    for e in elems:
        k = e[0]
        if k == 'R':
            L.append(f'R{e[1]} {e[2]} {e[3]} {r_value(e, c):.9g}')
        elif k == 'C':
            c0 = e[4] * c.cap.get(e[1], 1.0)
            bias = netlist.CAP_BIAS.get(e[1])
            if c.cap_model == 'bias' and bias:
                # Typical DC-bias curve (owner-bundle readings) as a differential capacitance C0/(1+(|V|/V0)^n),
                # least-squares fitted through the recorded points (smooth, so the integrator never sees a kink).
                n, v0 = bias_fit(bias)
                L.append(f"C{e[1]} {e[2]} {e[3]} C='{c0:.6g}/(1+pow((v({e[2]},{e[3]})*v({e[2]},{e[3]})+1e-6)/{v0 * v0:.6g},"
                         f"{n / 2:.6g}))'")
            elif c.cap_model == 'max' and e[5] == 'mlcc':
                L.append(f'C{e[1]} {e[2]} {e[3]} {c0 * (1 + CAPTOL_K):.6g}')
            else:
                L.append(f'C{e[1]} {e[2]} {e[3]} {c0:.6g}')
        elif k == 'POT':
            _, ref, ccw, w, cw, _ = e
            rt = c.pot.get(ref, 10e3)
            f = c.a if ref == 'RV1' else c.b
            ctl = c.pot_ctl.get(ref)
            if ctl:
                # Fraction as a control voltage so one transient can step through several settings.
                k = ref.lower()
                L.append(f'VCTL{ref} ctl_{k} 0 {ctl}')
                L.append(f'RCTL{ref} ctl_{k} 0 1e9')
                L.append(f'BPOT{ref}A {ccw} {w} I={{v({ccw},{w})/max({rt:.9g}*v(ctl_{k}),1e-3)}}')
                L.append(f'BPOT{ref}B {w} {cw} I={{v({w},{cw})/max({rt:.9g}*(1-v(ctl_{k})),1e-3)}}')
            else:
                L.append(f'RPOT{ref}A {ccw} {w} {max(rt * f, 1e-3):.9g}')
                L.append(f'RPOT{ref}B {w} {cw} {max(rt * (1 - f), 1e-3):.9g}')
        elif k == 'JACK':
            _, ref, t, s, kind = e
            fx = c.fixture.get(ref)
            if kind == 'source' or fx:
                rs = fx[1] if fx else (c.rs_in if ref == 'J1' else c.rs_cv)
                dc = c.v_in if ref == 'J1' else c.v_cv if ref == 'J2' else 0.0
                spec = c.src.get(ref, f'DC {dc}')
                L.append(f'VSRC{ref} src{ref.lower()} {s} {spec}')
                L.append(f'RSRC{ref} src{ref.lower()} {t} {max(rs, 1e-3):.9g}')
                if ref == 'J3':
                    L.append(f'RLOAD{ref} {t} {s} {c.rl:.9g}')
            else:
                L.append(f'RLOAD{ref} {t} {s} {c.rl:.9g}')
                if c.cl > 0:
                    L.append(f'CLOAD{ref} {t} {s} {c.cl:.6g}')
        elif k == 'POWER':
            _, ref, pos, gnd, neg = e
            ps = c.rail_spec.get('pos', f'DC {c.vp}')
            ns = c.rail_spec.get('neg', f'DC {c.vn}')
            if c.rail_r:
                L.append(f'VPOS rp_{ref} {gnd} {ps}')
                L.append(f'RPOS rp_{ref} {pos} {c.rail_r}')
                L.append(f'VNEG {gnd} rn_{ref} {ns}')
                L.append(f'RNEG rn_{ref} {neg} {c.rail_r}')
            else:
                L.append(f'VPOS {pos} {gnd} {ps}')
                L.append(f'VNEG {gnd} {neg} {ns}')
        elif k == 'D':
            L.append(f'D{e[1]} {e[2]} {e[3]} {e[4]}')
        elif k == 'CLAMP2':
            _, ref, a1, com, k2, m = e
            L.append(f'X{ref}A {a1} {com} {m} lks={c.lks}')
            L.append(f'X{ref}B {com} {k2} {m} lks={c.lks}')
        elif k == 'DL':
            L.append(f'X{e[1]} {e[2]} {e[3]} {e[4]} lks={c.lks}')
        elif k == 'LED':
            _, ref, a, kk, m = e
            L.append(f'VLED{ref} {a} led_{ref.lower()} DC 0')
            L.append(f'D{ref} led_{ref.lower()} {kk} {m}')
        elif k in ('OPA', 'CMP'):
            _, sec, p, n, vcc, vee, out = e
            s = sec.lower()
            vos = c.vos.get(sec, 0.0)
            L.append(f'VOS{sec} {p} vos_{s} DC {vos:.6g}')
            inn = n
            L.append(f'VIP{sec} {vcc} vcc_{s} DC 0')
            L.append(f'VIN{sec} vee_{s} {vee} DC 0')
            if c.loop_break == sec:
                # Middlebrook double injection at the amplifier output: VIO carries the voltage injection, IINJ the
                # current injection; the control block switches between them with alter.
                L.append(f'VIO{sec} out_{s} {out} DC 0 AC 1')
                L.append(f'IINJ 0 {out} DC 0 AC 0')
            else:
                L.append(f'VIO{sec} out_{s} {out} DC 0')
            if ideal and k == 'OPA':
                L.append(f'BID{sec} out_{s} 0 V={{min(max(2e3*(v(vos_{s})-v({inn})), v(vee_{s})+0.05), v(vcc_{s})-0.05)}}')
                L.append(f'RIDP{sec} vcc_{s} vee_{s} 10k')
            elif ideal:
                L.append(f'BID{sec} out_{s} vee_{s} I={{1e-3*(0.5+0.5*tanh((v({inn})-v(vos_{s}))/1e-3))*min(max(v(out_{s},vee_{s})/0.2,0),1)}}')
                L.append(f'RIDP{sec} vcc_{s} vee_{s} 10k')
            else:
                model = 'OPAx197' if k == 'OPA' else 'LM2903B'
                L.append(f'X{sec} vos_{s} {inn} vcc_{s} vee_{s} out_{s} {model}')
        elif k == 'REF':
            _, ref, vin, gnd, trim, vout = e
            L.append(f'VIP{ref} {vin} vin_{ref.lower()} DC 0')
            if ideal:
                L.append(f'BID{ref} vo_{ref.lower()} {gnd} V={{min(max(v(vin_{ref.lower()},{gnd})-0.2,0),5)}}')
                L.append(f'RIDQ{ref} vin_{ref.lower()} {gnd} 5k')
                L.append(f'RIDN{ref} {trim} {gnd} 1e9')
            else:
                L.append(f'X{ref} vin_{ref.lower()} temp_{ref.lower()} {gnd} {trim} vo_{ref.lower()} REF5050')
            L.append(f'RTEMP{ref} temp_{ref.lower()} {gnd} 1e12')
            L.append(f'VREFERR {vout} vo_{ref.lower()} DC {c.ref_err:.6g}')
        elif k == 'MOS':
            if not any(x.startswith('.model DBODY_SS ') for x in L):
                L.append('.model DBODY_SS D (IS=1e-12 N=1.0 RS=0.05)')
            for x in fet_lines(e, c):
                if not (x.startswith('.model') and x in L):
                    L.append(x)
        elif k == 'TMUX':
            _, ref, sup, chans = e
            flts = []
            for ch, s, d, sel in chans:
                f = f'flt_{ref.lower()}_{ch}'
                flts.append(f)
                L.append(f'X{ref}_{ch} {s} {d} {sel} {sup["vdd"]} {sup["vss"]} {sup["gnd"]} {f} TMUX7412F_CH '
                         f'ron={c.ron} ilk={c.ilk_sw}')
            L.append(f'VIP{ref} {sup["vdd"]} vdd_{ref.lower()} DC 0')
            L.append(f'X{ref}_CORE vdd_{ref.lower()} {sup["vss"]} {sup["gnd"]} {sup["ff"]} {" ".join(flts)} TMUX7412F_CORE')
        else:
            raise ValueError(f'unhandled element {e}')
    L.extend(c.extra)
    if nodeset:
        items = [f'v({k})={v:.6g}' for k, v in sorted(nodeset.items())]
        for i in range(0, len(items), 8):
            L.append('.nodeset ' + ' '.join(items[i:i + 8]))
    L.append(analysis)
    L.append('.end')
    return '\n'.join(L) + '\n'


SPICEINIT = 'set ngbehavior=psa\nset num_threads=1\nset noaskquit\n'


RETRIES = ['', '.options reltol=0.002', '.options gmin=1e-11 reltol=0.002 itl4=100']
RETRY_LOG: list = []


def note_retry(what: str, deck_text: str = ''):
    """Record a solver fallback (in-process list, and the shared log file named by AO_SIM_RETRY_LOG)."""
    RETRY_LOG.append(what)
    log = os.environ.get('AO_SIM_RETRY_LOG')
    if log:
        an = re.search(r'(?m)^(tran|ac|op|dc)\b.*$', deck_text)
        with open(log, 'a') as f:
            f.write(f'{what}\t{an.group(0) if an else "?"}\n')


def run(text: str, keep: Path | None = None, timeout=3600):
    """Run a deck; on a timestep/convergence abort retry with the RETRIES option ladder (logged)."""
    last = None
    for i, opt in enumerate(RETRIES):
        deck_text = text if not opt else text.replace('\n.control', f'\n{opt}\n.control', 1)
        try:
            out = _run(deck_text, keep, timeout)
            if i:
                note_retry(opt, deck_text)
            return out
        except RuntimeError as e:
            last = e
            if 'Timestep too small' not in str(e) and 'gmin' not in str(e) and 'source stepping' not in str(e):
                raise
    raise last


def _run(text: str, keep: Path | None = None, timeout=3600):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / '.spiceinit').write_text(SPICEINIT)
        (tmp / 'deck.cir').write_text(text)
        env = dict(os.environ, HOME=str(tmp))
        r = subprocess.run(['ngspice', '-b', 'deck.cir'], cwd=tmp, capture_output=True, text=True, timeout=timeout, env=env)
        out = r.stdout + r.stderr
        if keep:
            keep.write_text(text)
        files = {p.name: p.read_text() for p in tmp.glob('*.dat')}
    if r.returncode or re.search(r'(?m)^Error(?!: measure)|Timestep too small|simulation\(s\) aborted', out):
        raise RuntimeError('ngspice failed:\n' + out[-3000:])
    return out, files


def raw_last(text: str) -> dict:
    """Final-time values of every vector in an ngspice ASCII raw file."""
    lines = text.splitlines()
    n = int(next(ln for ln in lines if ln.startswith('No. Variables:')).split(':')[1])
    i = lines.index('Variables:')
    names = [lines[i + 1 + k].split('\t')[2] for k in range(n)]
    body = [ln for ln in lines[lines.index('Values:') + 1:] if ln.strip()]
    return dict(zip(names, (float(x.split()[-1]) for x in body[-n:])))


def tran_nodeset(text: str, tran: str, skip=()) -> dict:
    """Operating-point hint for every node, internal subcircuit nodes included: run the deck's circuit as a
    transient (the caller supplies stimuli that ramp from a solvable state to the wanted bias) and return the final
    node voltages for .nodeset. Used where ngspice's own op homotopy lands on a singular OPAx197 state."""
    body = re.sub(r'(?s)\.control.*?\.endc\n', '', text)
    body = re.sub(r'(?m)^\.nodeset.*\n', '', body)
    body = body.replace('\n.end\n', f'\n.control\nset filetype=ascii\n{tran}\nwrite prime.raw\n.endc\n.end\n')
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / '.spiceinit').write_text(SPICEINIT)
        (tmp / 'deck.cir').write_text(body)
        r = subprocess.run(['ngspice', '-b', 'deck.cir'], cwd=tmp, capture_output=True, text=True, timeout=3600,
                           env=dict(os.environ, HOME=str(tmp)))
        raw = tmp / 'prime.raw'
        if r.returncode or not raw.exists():
            raise RuntimeError('ngspice failed (nodeset priming):\n' + (r.stdout + r.stderr)[-2000:])
        vals = raw_last(raw.read_text())
    return {k[2:-1]: v for k, v in vals.items() if k.startswith('v(') and k[2:-1] not in skip}


NUM = re.compile(r'^\s*([\w#@\[\]().:,+-]+)\s*=\s*([-+0-9.eE]+)\s*$')


def parse_prints(out: str):
    """Parse blocks delimited by 'echo BEGIN <id>' / 'echo END' into {id: {name: value}}."""
    res, cur, key = {}, None, None
    for line in out.splitlines():
        if line.startswith('BEGIN '):
            key, cur = line.split(None, 1)[1].strip(), {}
        elif line.startswith('END') and cur is not None:
            res[key] = cur
            cur = None
        elif cur is not None:
            m = NUM.match(line)
            if m:
                cur[m.group(1).lower()] = float(m.group(2))
    return res
