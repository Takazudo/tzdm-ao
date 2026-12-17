#!/usr/bin/env python3
"""Fetch the TI vendor models listed in receipts.json into the git-ignored cache and verify hashes.

The TI licence text grants no redistribution, so model files live only under
.circuit-cache/models/<id>/ (zip) and .../x/ (extracted). Exit 3 when a model
cannot be fetched or its hash differs; simulations then refuse to run.
"""
import hashlib
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
RECEIPTS = json.loads((HERE / 'receipts.json').read_text())
CACHE = REPO / RECEIPTS['cache']


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def path_of(entry):
    return CACHE / entry['id'] / 'x' / entry['file']


# Convergence patches. The noise generators (current source biasing a diode, read differentially) have zero
# DC/AC/transient output because both halves are identical, but they stall ngspice's operating-point homotopy.
# They are replaced by noiseless equivalents with the same zero output. Noise is therefore NOT represented.
PATCHES = {
    'SBOMA34': [(r'(?s)\.SUBCKT VNSE_OPAx197 1 2 PARAMS: FLW=0\.1 GLF=0\.1352 RNV=35\.8\n.*?\.ENDS  VNSE_OPAx197',
                 '.SUBCKT VNSE_OPAx197 1 2 PARAMS: FLW=0.1 GLF=0.1352 RNV=35.8\nVNOISELESS 1 2 0\n.ENDS  VNSE_OPAx197')],
    'SLIM175': [(r'(?m)^D(9|10|11|12) (\d+) 0 D(IN|VN)\s*$', r'RNOISELESS\1 \2 0 1E3'),
                (r'(?m)^I(27|28|29|30) 0 (\d+) \S+\s*$', r'* I\1 removed (noise bias)'),
                # Node 62 (Q23 collector / D16 anode, output current-limit clamp) floats when both are off and
                # stalls ngspice timestep control; 1 pF across D16 is a dynamic-only aid with no DC effect.
                (r'(?m)^D16 62 51 DD\s*$', 'D16 62 51 DD\nCCONV62 62 51 1P')],
    # ngspice treats a node named GND as global ground (PSpice does not): the LM2903B's GND (V-) pin would be
    # shorted to 0 V, which breaks split-supply use. Rename the identifier only.
    'SLCJ016': [(r'(?i)\bGND\b', 'VMINUS_PIN')],
}
PATCH_COUNTS = {'SBOMA34': [1], 'SLIM175': [4, 4, 1], 'SLCJ016': [13]}
# Noise-analysis copies keep every vendor noise generator. PSpice reads T_ABS=-273.15 on the OPAx197
# R_NOISELESS model as a noiseless resistor; ngspice ignores T_ABS (checked: a T_ABS divider shows full
# 4kTR noise), so the noise copy states it with ngspice's own model flag noisy=0.
NOISE_PATCHES = {
    'SBOMA34': [(r'(?m)^\.MODEL R_NOISELESS RES \(T_ABS=-273\.15\)\s*$', '.MODEL R_NOISELESS R (noisy=0)')],
    'SLIM175': [(r'(?m)^D16 62 51 DD\s*$', 'D16 62 51 DD\nCCONV62 62 51 1P')],
    'SLCJ016': [(r'(?i)\bGND\b', 'VMINUS_PIN')],
}
NOISE_PATCH_COUNTS = {'SBOMA34': [1], 'SLIM175': [1], 'SLCJ016': [13]}


def patched(entry, noise=False):
    """Write and return the convergence-patched (or, with noise=True, the noise-analysis) copy of a verified
    vendor model (cache only)."""
    import re
    src = path_of(entry)
    text = src.read_text(encoding='latin-1')
    patches, counts = (NOISE_PATCHES, NOISE_PATCH_COUNTS) if noise else (PATCHES, PATCH_COUNTS)
    for (pat, rep), want in zip(patches[entry['id']], counts[entry['id']]):
        text, n = re.subn(pat, rep, text)
        if n != want:
            raise SystemExit(f"{entry['id']}: convergence patch matched {n} times, expected {want}; review the model")
    out = src.with_suffix('.noise.lib' if noise else '.conv.lib')
    header = (f"* Patched copy of {entry['file']} (sha256 {entry['file_sha256']}); see "
              + ("NOISE_PATCHES in fetch.py (vendor noise kept, ngspice noiseless-resistor flag, node-62 aid, GND alias).\n"
                 if noise else "PATCHES in fetch.py (noise generators neutralised, convergence aids, ngspice GND alias).\n"))
    if not out.exists() or out.read_text(encoding='latin-1') != header + text:
        out.write_text(header + text, encoding='latin-1')
    return out


def verify():
    bad = []
    for e in RECEIPTS['vendor']:
        p = path_of(e)
        if not p.exists():
            bad.append(f"{e['id']}: missing {p}")
        elif sha(p) != e['file_sha256']:
            bad.append(f"{e['id']}: sha256 differs for {p}")
    return bad


def fetch():
    for e in RECEIPTS['vendor']:
        d = CACHE / e['id']
        d.mkdir(parents=True, exist_ok=True)
        z = d / f"{e['id']}.zip"
        if not z.exists() or sha(z) != e['zip_sha256']:
            req = urllib.request.Request(e['url'], headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=60) as r:
                z.write_bytes(r.read())
        if sha(z) != e['zip_sha256']:
            print(f"{e['id']}: downloaded zip sha256 {sha(z)} differs from receipt; TI may have revised the model."
                  ' Review the new model and update receipts.json deliberately.', file=sys.stderr)
            return 3
        with zipfile.ZipFile(z) as zf:
            for info in zf.infolist():
                if info.filename.startswith('/') or '..' in Path(info.filename).parts:
                    raise SystemExit(f'unsafe zip member {info.filename}')
            zf.extractall(d / 'x')
    bad = verify()
    for b in bad:
        print(b, file=sys.stderr)
    return 3 if bad else 0


if __name__ == '__main__':
    if '--verify' in sys.argv:
        bad = verify()
        print('\n'.join(bad) or 'vendor models present and verified')
        sys.exit(3 if bad else 0)
    sys.exit(fetch())
