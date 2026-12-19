"""Offline A14 procurement study: ranked BOM, cost scenarios and op-amp configurations.

python3 verification/sourcing/cost.py          # write cost.json and cost.md
python3 verification/sourcing/cost.py --check  # exit 1 if either is stale or an input disagrees

Inputs: sourcing.json (current per-line quantities, mounts and joints, itself checked against the
native boards by sourcing.py), the native boards (SMT pad count per placement), catalog.json (dated
JLCPCB catalogue rows, published assembly fees and TI lifecycle, written by catalog_fetch.py),
policy.json (authored roles, candidates, verdicts, op-amp offset gains and scenario assumptions) and
the owner-bundle manifests and sources (datasheet evidence per line).

Every cost carries a basis: "confirmed" (published fee or stocked catalogue tier on the snapshot
date), "listed, not stocked" (catalogue price with stock below the purchase quantity), "conditional"
(published fee whose trigger is not stated) or "unavailable". Unavailable items are counted and named,
never summed as zero. Nothing here is a quotation, allocation, order or adoption.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).parent
sys.path.insert(0, str(ROOT / 'verification'))
from board_facts import BOARDS, board_parts, footprint_blocks  # noqa: E402

SOURCING, CATALOG, POLICY = HERE / 'sourcing.json', HERE / 'catalog.json', HERE / 'policy.json'
OUT_JSON, OUT_MD = HERE / 'cost.json', HERE / 'cost.md'
SKILLS = ROOT / '.claude/skills'
VARIANTS = ('tzdm-ao-1u', 'tzdm-ao-3u')
OPAMP_LINE = 'line-opa4197ipwr'
TI_FAMILY = {'OPA4197IPWR': 'OPA4197', 'OPA4197IDR': 'OPA4197', 'OPA4991IPWR': 'OPA4991', 'LM393BIPWR': 'LM393B',
             'REF5050AIDGKR': 'REF5050', 'TMUX7412FRRPR': 'TMUX7412F'}


def fail(msg: str):
    sys.exit(f'cost: {msg}')


def load(path: Path) -> dict:
    return json.loads(path.read_text())


# ---------------------------------------------------------------- published fees

def money(text: str) -> float:
    m = re.search(r'\$([\d.]+)', text)
    if not m:
        fail(f'no price in fee cell {text!r}')
    return float(m.group(1))


def tiers_of(text: str) -> list[tuple[int, int, float]]:
    """'1–10,000 joints: $0.0164/joint / 10,001–30,000 ...' -> [(1, 10000, 0.0164), ...]."""
    out = []
    for lo, hi, p in re.findall(r'([\d,]+)\s*[–-]\s*([\d,]+)[^$]*\$([\d.]+)', text):
        out.append((int(lo.replace(',', '')), int(hi.replace(',', '')), float(p)))
    if not out:
        fail(f'no tiers in fee cell {text!r}')
    return out


def tier(tiers: list[tuple[int, int, float]], n: int) -> float:
    for lo, hi, p in tiers:
        if lo <= n <= hi:
            return p
    return tiers[-1][2]


def fees(cat: dict) -> dict:
    table = {row[0]: row for row in cat['fees']['table'][1:]}
    std = {k: v[2] for k, v in table.items()}

    def cell(prefix: str) -> str:
        hits = [v for k, v in std.items() if k == prefix or k.startswith(prefix + ' / ')]
        if len(hits) != 1:
            fail(f'fee row {prefix!r} not found once in the published table')
        return hits[0]
    setup = cell('Setup fee')
    if 'Double-side' not in setup:
        fail('double-side setup fee missing')
    fixture = cell('Fixture (Standard Rigid PCB)')
    fixture_tiers = [(int(a), int(b), float(p)) for a, b, p in re.findall(r'(\d+)[–-]([\d,]+) pcs: \d+ fixtures → \$([\d.]+)', fixture.replace(',', ''))]
    packing = re.findall(r'\$([\d.]+)', cell('Packing'))
    return {
        'setup_double': money(setup.split('/Single-side')[1]),
        'panel_double_per_extra_design': money(cell('Panel').split('Single-side')[1]),
        'stencil_double': money(cell('Stencil').split('Single-side assembly')[1]),
        'smt_joint': tiers_of(cell('SMT Assembly')),
        'manual_joint': tiers_of(cell('Manual Assembly')),
        'hand_labour': money(cell('Hand-soldering Labor')),
        'feeder_loading': money(cell('Feeder Loading')),
        'xray': tiers_of(cell('X-ray Inspection')),
        'single_board_minimum': money(cell('Single board assembly surcharge')),
        'packing_base': float(packing[0]), 'packing_per_cm2': float(packing[1]),
        'fixture': fixture_tiers,
        'economic_assembly_types': cat['capabilities']['rows']['Assembly Types']['economic'],
        'standard_min_size': cat['capabilities']['rows']['Single PCB Size:']['standard'],
    }


# ---------------------------------------------------------------- catalogue

def catalogue_rows(cat: dict) -> dict[str, dict]:
    rows = {}
    for s in cat['searches'].values():
        for r in s['rows']:
            if r['code'] and r['code'] not in rows:
                rows[r['code']] = {**r, 'search_sha256': s['sha256'], 'keyword': s['keyword']}
    return rows


def unit_price(row: dict, qty: int) -> float:
    for lo, hi, p in row['tiers_usd']:
        if qty >= lo and (hi == -1 or qty <= hi):
            return p
    return row['tiers_usd'][-1][2]


def buy(row: dict | None, need: int) -> dict:
    if row is None:
        return {'basis': 'unavailable', 'need': need, 'cost': None}
    qty = max(need + (row['loss_number'] or 0), row['min_purchase'] or 1)
    p = unit_price(row, qty)
    stocked = (row['stock'] or 0) >= qty
    return {'basis': 'confirmed' if stocked else 'listed, not stocked', 'need': need, 'purchase': qty, 'unit': p,
            'cost': round(qty * p, 4), 'stock': row['stock']}


# ---------------------------------------------------------------- design facts

def smt_pads() -> dict[str, int]:
    out = {}
    for v in VARIANTS:
        text = (ROOT / BOARDS[v]).read_text()
        parts = board_parts(text)
        n = 0
        for block in footprint_blocks(text):
            ref = re.search(r'\(property "Reference" "([^"]+)"', block).group(1)
            if ref in parts and parts[ref]['mount'] == 'SMT':
                n += len(re.findall(r'\(pad "[^"]*" smd', block))
        out[v] = n
    return out


def datasheet_evidence(line: dict) -> dict:
    man = load(SKILLS / line['owner_skill'] / 'manifest.json')
    srcs = {s['source_id']: s for s in load(SKILLS / line['owner_skill'] / 'sources.json')['sources']}
    ids = [i for r in man['records'] if r.get('line_id') == line['line_id'] for i in r['source_ids']]
    prim = [srcs[i] for i in ids if i in srcs and srcs[i]['authority_class'] == 'MANUFACTURER_PRIMARY']
    return {'owner_skill': line['owner_skill'], 'source_state': line['source_state'],
            'manufacturer_sources': [{'source_id': s['source_id'], 'title': s['document_title'], 'availability': s['availability'],
                                      'sha256': s['sha256']} for s in prim]}


# ---------------------------------------------------------------- BOM variants

def current_items(src: dict) -> list[dict]:
    items = []
    for ln in src['lines']:
        items.append({'line_id': ln['line_id'], 'mpn': ln['mpn'], 'manufacturer': ln['manufacturer'], 'lcsc': ln['lcsc'] or None,
                      'qty': ln['qty_per_board'], 'mount': ln['mount'], 'joints': ln['joints_per_placement'],
                      'refs': ln['refs']['tzdm-ao-1u']})
    return items


def with_opamps(items: list[dict], config: dict, parts: dict) -> list[dict]:
    out = [i for i in items if i['line_id'] != OPAMP_LINE]
    base = next(i for i in items if i['line_id'] == OPAMP_LINE)
    for mpn in sorted(set(config.values())):
        refs = [u for u, m in sorted(config.items()) if m == mpn]
        out.append({**base, 'line_id': f'{OPAMP_LINE}:{mpn}', 'mpn': mpn, 'lcsc': parts[mpn]['lcsc'], 'qty': len(refs), 'refs': refs})
    return out


def proposed(items: list[dict], policy: dict) -> list[dict]:
    """Recommended same-land substitutions; the op-amp line is left for with_opamps."""
    out = []
    for i in items:
        cands = [c for c in policy['lines'].get(i['line_id'], {}).get('candidates', [])
                 if c['recommended'] and not c['footprint_change'] and i['line_id'] != OPAMP_LINE]
        if cands:
            c = cands[0]
            out.append({**i, 'mpn': c['mpn'], 'manufacturer': c['manufacturer'], 'lcsc': c['lcsc'], 'replaces': i['mpn']})
        else:
            out.append(i)
    return out


# ---------------------------------------------------------------- scenario costing

def order_cost(items: list[dict], formats: dict[str, int], rows: dict, f: dict, scen: dict, pads: dict, tag: str) -> dict:
    """One Standard PCBA order. formats: {variant: target boards}; more than one variant = multi-design array."""
    panels = {v: math.ceil(n / scen['panel'][v]['per_panel']) for v, n in formats.items()}
    built = {v: panels[v] * scen['panel'][v]['per_panel'] for v in formats}
    boards = sum(built.values())
    lines, known, listed, unavailable = [], 0.0, 0.0, []
    for i in items:
        b = buy(rows.get(i['lcsc']) if i['lcsc'] else None, i['qty'] * boards)
        b.update({'mpn': i['mpn'], 'lcsc': i['lcsc']})
        lines.append(b)
        if b['basis'] == 'confirmed':
            known += b['cost']
        elif b['basis'] == 'listed, not stocked':
            listed += b['cost']
            unavailable.append(f"{i['mpn']} (stock {b['stock']} < purchase {b['purchase']}; listed ${b['cost']:.2f})")
        else:
            unavailable.append(f"{i['mpn']} (no JLCPCB listing; {i['qty'] * boards} pcs)")
    smt_joints = sum(pads[v] * built[v] for v in formats)
    tht_joints = sum(i['qty'] * i['joints'] for i in items if i['mount'] == 'THT') * boards
    smt_lines = sum(1 for i in items if i['mount'] == 'SMT')
    designs = len(formats)
    fee_rows = [
        ('Setup, double-side Standard PCBA', f['setup_double'], 'confirmed'),
        ('Panel fee for extra designs in one array', f['panel_double_per_extra_design'] * (designs - 1), 'confirmed'),
        ('Stencil, double-side', f['stencil_double'], 'confirmed'),
        (f'Feeder loading, {smt_lines} SMT lines', f['feeder_loading'] * smt_lines, 'confirmed'),
        (f'SMT joints, {smt_joints}', round(smt_joints * tier(f['smt_joint'], smt_joints), 4), 'confirmed'),
    ]
    per_array = [pads[v] * scen['panel'][v]['per_panel'] * tier(f['smt_joint'], smt_joints) for v in formats]
    surcharge = sum(max(0.0, f['single_board_minimum'] - a) * panels[v] for a, v in zip(per_array, formats))
    fee_rows += [
        ('Single-board SMT minimum', round(surcharge, 4), 'confirmed'),
        (f'Manual THT joints, {tht_joints}', round(tht_joints * tier(f['manual_joint'], tht_joints), 4), 'confirmed'),
        ('Hand-soldering labour', f['hand_labour'], 'confirmed'),
        (f"X-ray, {scen['qfn_per_board'] * boards} leadless parts", round(scen['qfn_per_board'] * boards * tier(f['xray'], scen['qfn_per_board'] * boards), 4), 'confirmed'),
    ]
    area = sum(panels[v] * scen['panel'][v]['size_mm'][0] * scen['panel'][v]['size_mm'][1] / 100 for v in formats)
    fee_rows.append(('Packing', round(f['packing_base'] + f['packing_per_cm2'] * area, 4), 'confirmed'))
    fixture = tier(f['fixture'], boards)
    fees_known = sum(c for _, c, _ in fee_rows)
    return {'tag': tag, 'formats': formats, 'panels': panels, 'boards_built': built, 'components': lines,
            'components_confirmed': round(known, 2), 'components_listed_not_stocked': round(listed, 2),
            'fees': [{'item': n, 'usd': round(c, 2), 'basis': b} for n, c, b in fee_rows],
            'fees_confirmed': round(fees_known, 2), 'fixture_conditional': fixture,
            'known_total': round(known + fees_known, 2), 'upper_known_total': round(known + listed + fees_known + fixture, 2),
            'per_target_board_known': round((known + fees_known) / sum(formats.values()), 2),
            'unavailable': unavailable + [f'{n}: {why}' for n, why in scen['unavailable'] if designs > 1 or 'Multi-design' not in n]}


def scenarios(boms: dict, rows: dict, f: dict, scen: dict, pads: dict) -> list[dict]:
    out = []
    for name, items in boms.items():
        for n in scen['boards_per_format']:
            for v in VARIANTS:
                out.append(order_cost(items, {v: n}, rows, f, scen, pads, f'{name} / {v} / {n}'))
            out.append(order_cost(items, {v: n for v in VARIANTS}, rows, f, scen, pads, f'{name} / combined / {n}'))
    return out


# ---------------------------------------------------------------- op-amp study

def opamp_study(policy: dict, rows: dict) -> list[dict]:
    op = policy['opamp_study']
    t = op['temperature_c']
    out = []
    for name, cfg in op['configs'].items():
        sig = ref = iq = 0.0
        for u, mpn in cfg.items():
            p = op['parts'][mpn]
            vos = p['vos_uv_full'] if p['vos_uv_full'] is not None else p['vos_uv_25c'] + p['vos_drift_uv_per_c'] * (t - 25)
            sig += op['positions'][u]['signal_offset_gain'] * vos / 1000
            ref += op['positions'][u]['reference_offset_gain'] * vos / 1000
            iq += 4 * p['iq_ma_max']
        cost = {}
        for n in (5, 25):
            total = 0.0
            for mpn in set(cfg.values()):
                q = sum(1 for m in cfg.values() if m == mpn) * n * 2
                total += buy(rows.get(op['parts'][mpn]['lcsc']), q)['cost']
            cost[n] = round(total / (2 * n), 2)
        soic = any(op['parts'][m]['package'] == 'SOIC-14' for m in cfg.values())
        within = sig <= op['allocation_mv']
        out.append({'config': name, 'positions': cfg, 'signal_offset_mv': round(sig, 3), 'reference_offset_mv': round(ref, 3),
                    'within_allocation': within, 'iq_ma_per_rail': round(iq, 2), 'footprint_change': soic,
                    'opamp_cost_per_board_usd': cost,
                    'verdict': ('REJECT: exceeds the 6 mV amplifier allocation' if not within else
                                'ENGINEERING: footprint migration gated by A18' if soic and 'OPA4991IPWR' not in cfg.values() else
                                'ENGINEERING: footprint migration (A18) plus OPA4991 U3 checks (A15)' if soic else
                                'ENGINEERING: OPA4991 U3 checks gated by A15' if 'OPA4991IPWR' in cfg.values() else 'current design')})
    return out


# ---------------------------------------------------------------- ranked BOM

def ranked(src: dict, rows: dict, cat: dict, policy: dict) -> list[dict]:
    out = []
    for ln in src['lines']:
        row = rows.get(ln['lcsc']) if ln['lcsc'] else None
        pol = policy['lines'].get(ln['line_id'], {})
        need5, need25 = ln['qty_per_board'] * 10, ln['qty_per_board'] * 50
        b5, b25 = buy(row, need5), buy(row, need25)
        if row is None or b5['basis'] != 'confirmed':
            tier_ = 0
        elif b25['basis'] != 'confirmed':
            tier_ = 1
        else:
            tier_ = 2 if row['library'] == 'expand' else 3
        fam = TI_FAMILY.get(ln['mpn'])
        life = ({'status': cat['lifecycle'][fam]['status'], 'basis': cat['lifecycle'][fam]['url']} if fam
                else pol.get('lifecycle', {'status': 'not checked', 'basis': 'no manufacturer lifecycle source retrieved'}))
        cands = pol.get('candidates', [])
        out.append({
            'line_id': ln['line_id'], 'mpn': ln['mpn'], 'manufacturer': ln['manufacturer'], 'refs': ln['refs']['tzdm-ao-1u'],
            'qty_per_board': ln['qty_per_board'], 'mount': ln['mount'], 'role': pol.get('role'),
            'package': row['package'] if row else None, 'lcsc': ln['lcsc'] or None,
            'identity': ('catalogue model equals MPN' if row and row['model'] == ln['mpn'] else 'no catalogue row for the exact MPN') + f"; inventory {ln['identity_state']}",
            'datasheet': datasheet_evidence(ln), 'library': {'base': 'Basic', 'expand': 'Extended'}.get(row['library']) if row else None,
            'stock': row['stock'] if row else None, 'moq': row['min_purchase'] if row else None,
            'attrition': row['loss_number'] if row else None, 'tiers_usd': row['tiers_usd'] if row else [],
            'route_5': b5['basis'], 'route_25': b25['basis'],
            'cost_per_board_5': round(b5['cost'] / 10, 4) if b5['cost'] is not None else None,
            'lifecycle': life, 'action': pol.get('action', 'keep'), 'note': pol.get('note'),
            'candidates': [{k: c[k] for k in ('mpn', 'manufacturer', 'lcsc', 'positions', 'footprint_change', 'verdict', 'requires', 'recommended')}
                           | {'catalogue': [{'code': code, **{k: rows[code][k] for k in ('model', 'stock', 'library', 'min_purchase', 'loss_number')}}
                                          for code in re.findall(r'C\d+', c['lcsc'] or '') if code in rows]}
                           for c in cands],
            'tier': tier_,
        })
    out.sort(key=lambda r: (r['tier'], -(r['cost_per_board_5'] or 0), r['mpn']))
    for n, r in enumerate(out, 1):
        r['rank'] = n
    return out


# ---------------------------------------------------------------- report

TIER_TEXT = {0: 'no stocked route at 5 per format', 1: 'stock short at 25 per format', 2: 'stocked, Extended', 3: 'stocked, Basic'}


def usd(x) -> str:
    return '—' if x is None else f'${x:,.2f}'


def render(data: dict) -> str:
    f = data['fees']
    L = ['# A14 procurement study', '',
         f"Generated by `verification/sourcing/cost.py` from `catalog.json` (catalogue snapshot {data['catalogue_utc']}, "
         f"JLCPCB fee page last updated {data['fee_page_updated']}), `policy.json`, `sourcing.json` and the native boards. "
         'Planning quantities only; nothing here is a quotation, allocation, order or adoption. `--check` fails when this file '
         'or `cost.json` no longer matches its inputs.', '',
         '## Both boards need two-sided Standard PCBA in arrays', '',
         f"Economic PCBA offers \"{f['economic_assembly_types']}\" only. Standard PCBA accepts single boards of {f['standard_min_size']} and needs rails and "
         f"fiducials, so each card is built in an array. SMT pads per board: {data['smt_pads']['tzdm-ao-1u']} (1U), {data['smt_pads']['tzdm-ao-3u']} (3U).", '',
         '| Published Standard PCBA fee | USD |', '| --- | --- |',
         f"| Setup, double-side | {usd(f['setup_double'])} |", f"| Extra design in one array | {usd(f['panel_double_per_extra_design'])} |",
         f"| Stencil, double-side | {usd(f['stencil_double'])} |", f"| Feeder loading per unique part (Basic or Extended) | {usd(f['feeder_loading'])} |",
         f"| Manual assembly per joint (first tier) | ${f['manual_joint'][0][2]} |", f"| Hand-soldering labour per order | {usd(f['hand_labour'])} |",
         f"| X-ray per leadless part (1-10 / 11-50) | ${f['xray'][0][2]} / ${f['xray'][1][2]} |", '',
         'Feeder loading applies to Basic and Extended parts alike in Standard PCBA, so moving a stocked part to the Basic library '
         'saves only its unit-price difference, not a per-line fee.', '',
         '## Cost scenarios', '',
         '"Known" adds stocked catalogue tiers and published fees. "Upper" also adds listed prices of unstocked parts and the conditional fixture fee. '
         'Neither includes the unavailable items listed under each row; they are not zero.', '',
         '| BOM | Order | Boards built | Components (stocked) | Fees | Known total | Known per target board | Upper known total | Unavailable items |',
         '| --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    for s in data['scenarios']:
        L.append(f"| {s['tag'].split(' / ')[0]} | {' / '.join(s['tag'].split(' / ')[1:])} per format | "
                 f"{', '.join(f'{k[-2:].upper()} {v}' for k, v in s['boards_built'].items())} | {usd(s['components_confirmed'])} | "
                 f"{usd(s['fees_confirmed'])} | {usd(s['known_total'])} | {usd(s['per_target_board_known'])} | {usd(s['upper_known_total'])} | "
                 f"{len(s['unavailable'])} |")
    L += ['', 'Unavailable items per order (current BOM, combined, 5 per format):', '']
    s0 = next(s for s in data['scenarios'] if s['tag'] == 'current / combined / 5')
    L += [f'- {u}' for u in s0['unavailable']]
    L += ['', 'Unavailable items per order (proposed BOM, combined, 5 per format):', '']
    s1 = next(s for s in data['scenarios'] if s['tag'] == 'proposed / combined / 5')
    L += [f'- {u}' for u in s1['unavailable']]
    L += ['', 'Combined procurement assumes one multi-design array, which does not exist yet; its PCB charges are unavailable. '
          'Conditional fee: ' + '; '.join(f'{a} ({b})' for a, b in data['assumptions']['conditional']) + '.', '',
          'Fee interpretations: ' + ' '.join(data['assumptions']['fee_interpretations']), '',
          'Excluded: ' + ', '.join(data['assumptions']['exclusions']) + '.', '',
          '## Op-amp configurations', '',
          f"Signal offset is the worst-case sum of each amplifier's maximum offset at {data['opamp_basis']['temperature_c']} °C times its noise gain "
          f"({data['opamp_basis']['offset_gain_basis']}) against the {data['opamp_basis']['allocation_mv']} mV allocation. Cost is per board, buying both formats together.", '',
          '| Config | U1 | U2 | U3 | Signal offset mV | Reference offset mV | Iq per rail mA | Op-amp cost per board (5 / 25) | Verdict |',
          '| --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    for o in data['opamp_study']:
        p = o['positions']
        L.append(f"| {o['config']} | {p['U1']} | {p['U2']} | {p['U3']} | {o['signal_offset_mv']} | {o['reference_offset_mv']} | {o['iq_ma_per_rail']} | "
                 f"{usd(o['opamp_cost_per_board_usd']['5'] if '5' in o['opamp_cost_per_board_usd'] else o['opamp_cost_per_board_usd'][5])} / "
                 f"{usd(o['opamp_cost_per_board_usd']['25'] if '25' in o['opamp_cost_per_board_usd'] else o['opamp_cost_per_board_usd'][25])} | {o['verdict']} |")
    L += ['', '## Ranked BOM', '',
          'Ranked by sourcing tier (no stocked route at 5 per format, stock short at 25 per format, stocked Extended, stocked Basic), then by component cost per board at 5 per format. '
          'Stock is a dated observation, never an allocation.', '',
          '| # | MPN | Refs | Qty | LCSC | Library | Stock | MOQ / attrition | Per board (5) | Tier | Lifecycle | Action | Recommended candidate |',
          '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    for r in data['ranked_bom']:
        rec = next((c for c in r['candidates'] if c['recommended']), None)
        L.append(f"| {r['rank']} | {r['mpn']} | {', '.join(r['refs'])} | {r['qty_per_board']} | {r['lcsc'] or '—'} | {r['library'] or '—'} | "
                 f"{'—' if r['stock'] is None else r['stock']} | {'—' if r['moq'] is None else r['moq']} / {'—' if r['attrition'] is None else r['attrition']} | "
                 f"{usd(r['cost_per_board_5'])} | {TIER_TEXT[r['tier']]} | {r['lifecycle']['status'].split(' (')[0]} | {r['action']} | "
                 f"{(rec['mpn'] + ' ' + (rec['lcsc'] or '')) if rec else '—'} |")
    L += ['', '## Candidate verdicts', '']
    for r in data['ranked_bom']:
        if not (r['candidates'] or r['note']):
            continue
        L.append(f"### {r['mpn']} ({', '.join(r['refs'])})")
        L.append('')
        if r['note']:
            L += [r['note'], '']
        for c in r['candidates']:
            st = '; '.join(f"{k['code']} {k['model']} stock {k['stock']}, {'Basic' if k['library'] == 'base' else 'Extended'}, MOQ {k['min_purchase']}"
                           for k in c['catalogue']) or 'no catalogue row'
            L.append(f"- **{c['mpn']}** ({c['manufacturer']}; {st}): {c['verdict']}")
            for k, v in c['requires'].items():
                L.append(f'  - {k}: {v}')
        L.append('')
    return '\n'.join(L).rstrip() + '\n'


def build() -> tuple[dict, str]:
    src, cat, policy = load(SOURCING), load(CATALOG), load(POLICY)
    rows = catalogue_rows(cat)
    for ln in src['lines']:
        if ln['lcsc'] and ln['lcsc'] not in rows:
            fail(f"{ln['mpn']}: LCSC {ln['lcsc']} has no row in catalog.json; rerun catalog_fetch.py")
        if ln['lcsc'] and rows[ln['lcsc']]['model'] != ln['mpn']:
            fail(f"{ln['mpn']}: catalogue model {rows[ln['lcsc']]['model']} differs")
    for lid, pol in policy['lines'].items():
        if lid not in {ln['line_id'] for ln in src['lines']}:
            fail(f'policy line {lid} is not a current BOM line')
        for c in pol['candidates']:
            for code in re.findall(r'C\d+', c['lcsc'] or ''):
                if code not in rows:
                    fail(f"candidate {c['mpn']} {code} has no catalogue row")
            for e in c.get('evidence', []):
                if e not in policy['evidence']:
                    fail(f'candidate {c["mpn"]} cites unknown evidence {e}')
    op = policy['opamp_study']
    for mpn, p in op['parts'].items():
        if rows.get(p['lcsc'], {}).get('model') != mpn:
            fail(f'op-amp {mpn} {p["lcsc"]} catalogue identity mismatch')
    f = fees(cat)
    pads = smt_pads()
    base = current_items(src)
    if next(i for i in base if i['line_id'] == OPAMP_LINE)['qty'] != len(op['configs']['Baseline']):
        fail('op-amp position count differs from the BOM')
    boms = {'current': base, 'proposed': with_opamps(proposed(base, policy), op['configs']['Baseline'], op['parts']),
            'proposed+SOIC': with_opamps(proposed(base, policy), op['configs']['D'], op['parts'])}
    data = {'schema_version': 1, 'generator': 'verification/sourcing/cost.py', 'catalogue_utc': cat['retrieved_utc'],
            'fee_page_updated': cat['fees']['last_updated'], 'fee_page_sha256': cat['fees']['sha256'],
            'status': policy['status'], 'fees': f, 'smt_pads': pads,
            'boms': {k: [{'mpn': i['mpn'], 'lcsc': i['lcsc'], 'qty': i['qty'], **({'replaces': i['replaces']} if 'replaces' in i else {})} for i in v]
                     for k, v in boms.items()},
            'scenarios': scenarios(boms, rows, f, policy['scenarios'], pads),
            'opamp_basis': {k: op[k] for k in ('offset_gain_basis', 'allocation_mv', 'allocation_basis', 'temperature_c')},
            'opamp_study': opamp_study(policy, rows),
            'ranked_bom': ranked(src, rows, cat, policy),
            'assumptions': {k: policy['scenarios'][k] for k in ('exclusions', 'unavailable', 'conditional', 'fee_interpretations', 'panel')}}
    data = json.loads(json.dumps(data))
    return data, render(data)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    data, md = build()
    text = json.dumps(data, indent=1, ensure_ascii=False) + '\n'
    if a.check:
        stale = [p.name for p, t in ((OUT_JSON, text), (OUT_MD, md)) if not p.exists() or p.read_text() != t]
        if stale:
            print(f'cost: stale {", ".join(stale)}; run python3 verification/sourcing/cost.py', file=sys.stderr)
            return 1
        print(f"cost: OK ({len(data['ranked_bom'])} lines, {len(data['scenarios'])} scenarios, {len(data['opamp_study'])} op-amp configs)")
        return 0
    OUT_JSON.write_text(text)
    OUT_MD.write_text(md)
    print(f'cost: wrote {OUT_JSON.relative_to(ROOT)} and {OUT_MD.relative_to(ROOT)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
