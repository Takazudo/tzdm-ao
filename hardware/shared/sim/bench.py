"""Partition the derived element list into simulation benches, by rule, failing closed.

ngspice cannot find an operating point for the whole board with the vendor macromodels
(REF5050 start-up latch and kV-scale internal nodes, OPAx197 false DC solutions; see
README). The board is therefore split at low-impedance nets that are driven by an
op-amp output or a supply: VCC, VEE, REF5, REFN5. Each bench is checked so that every
net it shares with excluded elements is either a cut net (driven by a fixture source),
a high-impedance boundary (the excluded pins are only amplifier/comparator inputs), or
an explicitly declared fixture net.
"""
from __future__ import annotations

# A20: soft-start FET source (pos_d/neg_d), drain (pos_soft/neg_soft), gate and Miller nodes belong to the supply entry.
SUPPLY_NETS = {'pos_raw', 'neg_raw', 'pos_d', 'neg_d', 'pos_soft', 'neg_soft', 'ss_gp', 'ss_gn', 'ss_mp', 'ss_mn'}
REF_NETS = {'ref_nr', 'ref_raw', 'ref_out', 'ref_inv'}
CUT = {'vcc', 'vee', 'ref5', 'refn5'}


def pins(e):
    """(net, kind) for every connection of an element; kind 'in' marks amplifier/comparator inputs."""
    k = e[0]
    if k in ('OPA', 'CMP'):
        _, _, p, n, vcc, vee, out = e
        return [(p, 'in'), (n, 'in'), (vcc, 'sup'), (vee, 'sup'), (out, 'out')]
    if k == 'TMUX':
        _, _, sup, chans = e
        r = [(sup[x], 'sup') for x in ('vdd', 'vss', 'gnd', 'pad')] + [(sup['ff'], 'ff')]
        for _, s, d, sel in chans:
            r += [(s, 'io'), (d, 'io'), (sel, 'in')]
        return r
    if k == 'JACK':
        return [(e[2], 'io'), (e[3], 'io')]
    if k == 'POWER':
        return [(e[2], 'io'), (e[3], 'io'), (e[4], 'io')]
    if k == 'POT':
        return [(e[2], 'io'), (e[3], 'io'), (e[4], 'io')]
    if k == 'REF':
        return [(x, 'io') for x in e[2:6]]
    if k == 'MOS':
        return [(x, 'io') for x in e[2:5]]
    if k == 'CLAMP2':
        return [(x, 'io') for x in e[2:5]]
    return [(e[2], 'io'), (e[3], 'io')]


def nets(e):
    return {n for n, _ in pins(e) if n}


def is_supply(e):
    ns = nets(e)
    return e[0] == 'POWER' or bool(ns & SUPPLY_NETS) or (e[0] == 'C' and ns <= {'vcc', 'vee', '0'})


def is_reference(e):
    if e[0] == 'REF' or (e[0] == 'OPA' and e[6] in ('ref5', 'refn5')):
        return True
    return bool(nets(e) & REF_NETS) and not is_supply(e)


def check(name, bench, elems, allowed_fixture=frozenset()):
    inside = {id(e) for e in bench}
    seen = set().union(*(nets(e) for e in bench))
    for e in elems:
        if id(e) in inside:
            continue
        for n, kind in pins(e):
            if not n or n == '0' or n not in seen or n in CUT or n in allowed_fixture:
                continue
            if kind == 'in':
                continue  # high-impedance boundary: input bias of the excluded amplifier is neglected
            raise SystemExit(f'{name} bench boundary not cut: net {n} shared with excluded {e[1]} ({kind})')


def signal(elems):
    """Everything except supply entry and reference generation. RV2/R5 stay (they load REF5/REFN5 sources)."""
    b = [e for e in elems if not is_reference(e) and not is_supply(e)]
    check('signal', b, elems)
    return b


def supply(elems):
    """J4 fixture, series Schottkys, soft-start FETs and gate networks, fusible elements and every capacitor between
    VCC, VEE and AGND."""
    b = [e for e in elems if is_supply(e)]
    check('supply', b, elems)
    return b


def reference(elems):
    """REF5050 and its buffers, plus the reference loads RV2 + wiper guard and R5. VCC/VEE are fixture sources."""
    def load(e):
        ns = nets(e)
        return (e[0] == 'POT' and ns >= {'ref5', 'refn5'}) or ns & {'manual_w'} and e[0] == 'R' or \
            (e[0] == 'R' and 'manual_g' in ns) or (e[0] == 'R' and ns == {'fault_n', 'ref5'})
    b = [e for e in elems if is_reference(e) or load(e)]
    # MANUAL_G is read only by an amplifier input (high-Z); FAULT_N's driver (TMUX FF) is a declared fixture.
    check('reference', b, elems, allowed_fixture=frozenset({'fault_n'}))
    return b


LAMP_NETS = {f'{t}_{s}' for t in ('lin', 'lcv', 'lout') for s in ('drv', 'sns', 'p', 'n')} | {'clip_n', 'clip_a'}


def is_lamp(e):
    if e[0] == 'CMP':
        return True
    if e[0] == 'OPA':
        return e[6] in LAMP_NETS
    ns = nets(e) - {'0', 'vcc'}
    return bool(ns) and ns <= LAMP_NETS


def signal_dc(elems):
    """Signal bench without magnitude-lamp drivers and CLIP comparator (their inputs are high-Z taps)."""
    b = [e for e in signal(elems) if not is_lamp(e)]
    check('signal-dc', b, elems)
    return b


def signal_nocmp(elems):
    """Signal bench with lamp drivers but without the CLIP comparator and its LED feed."""
    b = [e for e in signal(elems) if not (e[0] == 'CMP' or (nets(e) - {'0', 'vcc'}) <= {'clip_n', 'clip_a'})]
    check('signal-nocmp', b, elems)
    return b


BRIDGE_NETS = LAMP_NETS - {'clip_n', 'clip_a'}


def signal_clip(elems):
    """Signal bench with the CLIP comparator and its LED but without the three magnitude-lamp bridges.

    With the bridges fitted, the vendor OPAx197 models abort ("timestep too small") whenever an amplifier enters
    its rail clamp; the bridges only load amplifier outputs through 100 kOhm dividers."""
    def bridge(e):
        if e[0] == 'OPA':
            return e[6] in BRIDGE_NETS
        ns = nets(e) - {'0', 'vcc'}
        return bool(ns) and ns <= BRIDGE_NETS
    b = [e for e in signal(elems) if not bridge(e)]
    check('signal-clip', b, elems)
    return b
