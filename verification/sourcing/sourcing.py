"""Offline sourcing report: per-line JLCPCB/LCSC status and per-variant assembly breakdown.

python3 verification/sourcing/sourcing.py          # write sourcing.json and sourcing.md
python3 verification/sourcing/sourcing.py --check  # exit 1 if either is stale or an input disagrees

Inputs: the inventory, each variant's fab BOM/CPL, the native board (side, mount type and plated
through-hole joints per placement, see verification/board_facts.py), the footprint library (whose
mount type must agree with the board) and observations.json (dated listing snapshot written by
fetch.py). The "before" counts read the BOM, board and inventory at BASELINE through git, so a
historical row keeps its historical part, footprint and joints. --check needs that commit: on a
shallow clone it exits 4 (NOT ATTESTED) instead of skipping. Stock is a dated observation, never
an allocation; a listing is distributor identity only.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).parent
sys.path.insert(0, str(ROOT / 'verification'))
from board_facts import BOARDS, BoardError, board_parts  # noqa: E402
from pending import guard, pending  # noqa: E402
INVENTORY = '.claude/skills/component-spec-audit/references/inventory.json'
FOOTPRINTS = 'hardware/shared/lib/tzdm-ao.pretty'
OBSERVATIONS = HERE / 'observations.json'
OUT_JSON, OUT_MD = HERE / 'sourcing.json', HERE / 'sourcing.md'
BASELINE = '24bbe31df1308f19af5a840051d8331b9d4eb35c'
VARIANTS = {
    'tzdm-ao-1u': ('hardware/tzdm-ao-1u/cad/fab/tzdm-ao-1u-bom.csv', 'hardware/tzdm-ao-1u/cad/fab/tzdm-ao-1u-cpl.csv'),
    'tzdm-ao-3u': ('hardware/tzdm-ao-3u/cad/fab/tzdm-ao-3u-bom-jlcpcb.csv', 'hardware/tzdm-ao-3u/cad/fab/tzdm-ao-3u-cpl-jlcpcb.csv'),
}
CLASSES = ('basic', 'extended', 'global-sourcing', 'consignment', 'unavailable', 'manual')
# Mechanical items the documents call for that have no inventory line or owner record. No MPN is
# chosen for any of them; quantities are only those the cited document states.
UNOWNED = [
    {'item': 'Knob for PTV09A 25 mm F shaft (12 mm flat)', 'per_board': {'tzdm-ao-1u': 2, 'tzdm-ao-3u': 2},
     'basis': 'one per RV1/RV2; hardware/tzdm-ao-1u/test/mechanical.md (Pot shaft row), width-study.md (Ø10 knob trial)'},
    {'item': 'Jack panel nut', 'per_board': {'tzdm-ao-1u': 3, 'tzdm-ao-3u': 3},
     'basis': 'one per J1-J3; nut is the board support (hardware/tzdm-ao-1u/test/mechanical.md, hardware/tzdm-ao-3u/cad/MECHANICAL.md); the HOAUC drawing shows it (M6, 8.0 x 1.9), whether it comes with parts soldered by JLCPCB is not known'},
    {'item': 'Jack washer', 'per_board': {'tzdm-ao-1u': 3, 'tzdm-ao-3u': 3},
     'basis': 'washer 6 x 9 x 0.5 mm, SUS304, chosen by the owner: https://ja.aliexpress.com/item/32918722399.html'},
    {'item': 'Light guide for 0402 lamp', 'per_board': {'tzdm-ao-1u': 4, 'tzdm-ao-3u': 4},
     'basis': 'one per D9/D14/D19/D20 bore; part, retention and colour open (hardware/tzdm-ao-1u/test/mechanical.md); guides are optional pending the visibility bench'},
    {'item': 'M3 x 10.0 mm hex standoff and screw (3U board support at MH1)', 'per_board': {'tzdm-ao-3u': 1},
     'basis': 'hardware/tzdm-ao-3u/cad/MECHANICAL.md, MH1 row and board-to-panel support paragraph'},
    {'item': 'Panel fixing screws', 'per_board': {},
     'basis': 'rack screws for each panel are named in the mechanical reports (Ø5.5 head trial) but no count or part is recorded'},
]


def fail(msg: str):
    sys.exit(f'sourcing: {msg}')


def read(path: str, rev: str | None) -> str:
    if rev is None:
        return (ROOT / path).read_text()
    return subprocess.run(['git', '-C', str(ROOT), 'show', f'{rev}:{path}'], capture_output=True, text=True, check=True).stdout


def library_mounts() -> dict[str, str]:
    info = {}
    for fp in (ROOT / FOOTPRINTS).glob('*.kicad_mod'):
        attr = re.search(r'\(attr ([a-z_ ]+)\)', fp.read_text())
        info[fp.stem] = 'THT' if attr and 'through_hole' in attr.group(1).split() else 'SMT'
    return info


_BOARDS: dict = {}


def board_at(variant: str, rev: str | None) -> dict[str, dict]:
    if (variant, rev) in _BOARDS:
        return _BOARDS[variant, rev]
    try:
        return _BOARDS.setdefault((variant, rev), board_parts(read(BOARDS[variant], rev)))
    except BoardError as e:
        fail(f'{variant} board{"" if rev is None else " at " + rev[:7]}: {e}')


def bom_rows(path: str, rev: str | None) -> dict[str, dict]:
    refs = {}
    for row in csv.DictReader(io.StringIO(read(path, rev))):
        for ref in row['Designator'].split(','):
            if ref.strip() in refs:
                fail(f'{path}: duplicate designator {ref}')
            refs[ref.strip()] = {'footprint': row['Footprint'].split(':')[-1], 'lcsc': row['LCSC Part #'].strip(),
                                 'mpn': (row.get('MPN') or '').strip(), 'mount': (row.get('Mount') or '').strip()}
    return refs


def check_board(variant: str, refs: dict, board: dict, where: str):
    """The BOM must list exactly the board's assembled placements with the board's footprint and mount."""
    if set(refs) != set(board):
        fail(f'{variant}{where}: BOM and board placements differ: {sorted(set(refs) ^ set(board))}')
    for ref, row in refs.items():
        if row['footprint'] != board[ref]['footprint']:
            fail(f"{variant}{where} {ref}: BOM footprint {row['footprint']} != board {board[ref]['footprint']}")
        if row['mount'] and {'SMD': 'SMT', 'THT': 'THT'}.get(row['mount']) != board[ref]['mount']:
            fail(f"{variant}{where} {ref}: BOM mount {row['mount']} != board {board[ref]['mount']}")


def consignment(row: dict) -> bool:
    """A JLCPCB Assembly customer-consignment entry (brand "JLCPCB Assembly", code C9900 plus at least six digits), not an LCSC listing."""
    return row.get('brand') == 'JLCPCB Assembly' or bool(re.fullmatch(r'C9900\d{6,}', row.get('code') or ''))


def classify(mount: str, qty: int, obs: dict) -> tuple[str, str, str]:
    """Return (assembly class, stock state, route) for one line on one board."""
    j = obs.get('jlcpcb')
    if j is None:
        listed = [r for q in obs.get('searches', []) for r in q['rows'] if r['model'] == obs['mpn'] and not consignment(r)]
        if listed:
            fail(f"{obs['mpn']}: exact listing {listed[0]['code']} found but no LCSC code recorded")
        if mount == 'THT':
            return 'manual', 'no listing', 'consignment for hand or THT soldering'
        return 'global-sourcing', 'no listing', 'JLCPCB global sourcing or consignment'
    stock = j['stock'] or 0
    state = 'stock 0' if stock == 0 else ('short' if stock < qty else 'in stock')
    if mount == 'THT' or j['assembly_mode'] == 'manualWeld':
        return 'manual', state, 'JLCPCB THT/manual soldering from stock' if state == 'in stock' else 'pre-order or consignment, then THT/manual soldering'
    if state != 'in stock':
        return 'unavailable', state, 'listed but not stocked on the snapshot date: pre-order, global sourcing or consignment'
    if j['library'] == 'base':
        return 'basic', state, 'JLCPCB standard assembly'
    return 'extended', state, 'JLCPCB extended-library assembly' + (' (preferred)' if j['preferred'] else '')


def counts(refs: dict, by_ref: dict, board: dict, lines: dict) -> dict:
    out = Counter()
    for ref, row in refs.items():
        mount, joints, lcsc = board[ref]['mount'], board[ref]['tht_joints'], row['lcsc']
        line = lines[by_ref[ref]]
        ok = bool(lcsc) and lcsc == line['lcsc']
        out['placements'] += 1
        out[f'{mount.lower()}_placements'] += 1
        out['verified_lcsc' if ok else 'unresolved'] += 1
        out[f"{'verified_lcsc' if ok else 'unresolved'}_{mount.lower()}"] += 1
        if mount == 'THT':
            out['tht_joints'] += joints
        out[f"{mount.lower()}_{board[ref]['side']}"] += 1
    keys = ('placements', 'smt_placements', 'tht_placements', 'smt_top', 'smt_bottom', 'tht_top', 'tht_bottom',
            'tht_joints', 'verified_lcsc', 'verified_lcsc_smt',
            'verified_lcsc_tht', 'unresolved', 'unresolved_smt', 'unresolved_tht')
    return {k: out[k] for k in keys}


def line_of(lines: dict, by_ref: dict, ref: str) -> str:
    return lines[by_ref[ref]]['mpn']


def build() -> tuple[dict, str]:
    inv = json.loads(read(INVENTORY, None))
    lines = {l['line_id']: l for l in inv['lines']}
    obs = json.loads(OBSERVATIONS.read_text())
    lib = library_mounts()
    if subprocess.run(['git', '-C', str(ROOT), 'cat-file', '-e', f'{BASELINE}^{{commit}}'], capture_output=True).returncode:
        print(f'sourcing: NOT ATTESTED: baseline commit {BASELINE[:7]} absent (shallow clone?); fetch full history', file=sys.stderr)
        sys.exit(4)
    base_inv = json.loads(read(INVENTORY, BASELINE))
    base_lines = {l['line_id']: l for l in base_inv['lines']}
    report = {'schema_version': 1, 'generator': 'verification/sourcing/sourcing.py', 'baseline_commit': BASELINE,
              'observed_utc': obs['retrieved_utc'], 'classes': list(CLASSES),
              'note': ('Counts derive from the committed fab BOM/CPL and the inventory. A verified LCSC placement has a BOM LCSC '
                       'code equal to its inventory line, which carries distributor identity evidence in its owner bundle. '
                       'Stock is a dated observation, not an allocation or order.'),
              'variants': {}, 'lines': [], 'unowned_mechanical': UNOWNED}
    per_line = defaultdict(dict)
    waiting = pending(lambda path: read(path, None))
    for variant, (bom, cpl) in VARIANTS.items():
        by_ref = {p['refdes']: l['line_id'] for l in inv['lines'] for p in l['placements'] if p['board'] == variant and not p['dnp']}
        refs = bom_rows(bom, None)
        board = board_at(variant, None)
        held = waiting.get(variant, set())
        for problem in guard(variant, held, set(board) | set(refs), by_ref):
            fail(problem)
        by_ref = {r: l for r, l in by_ref.items() if r not in held}
        check_board(variant, refs, board, '')
        cpl_refs = {r['Designator'] for r in csv.DictReader(io.StringIO(read(cpl, None)))}
        if set(refs) != set(by_ref):
            fail(f'{variant}: BOM and inventory placements differ: {sorted(set(refs) ^ set(by_ref))}')
        if not set(refs) <= cpl_refs:
            fail(f'{variant}: BOM refs missing from CPL: {sorted(set(refs) - cpl_refs)}')
        for ref, row in refs.items():
            line = lines[by_ref[ref]]
            if row['footprint'] not in lib:
                fail(f"{variant} {ref}: footprint {row['footprint']} not in {FOOTPRINTS}")
            if lib[row['footprint']] != board[ref]['mount']:
                fail(f"{variant} {ref}: library footprint {row['footprint']} is {lib[row['footprint']]}, board says {board[ref]['mount']}")
            if row['lcsc'] != line['lcsc']:
                fail(f"{variant} {ref}: BOM LCSC {row['lcsc']!r} != inventory {line['lcsc']!r}")
            if row['mpn'] and row['mpn'] != line['mpn']:
                fail(f"{variant} {ref}: BOM MPN {row['mpn']!r} != inventory {line['mpn']!r}")
            per_line[by_ref[ref]].setdefault(variant, []).append(ref)
        after = counts(refs, by_ref, board, lines)
        before_refs = bom_rows(bom, BASELINE)
        before_board = board_at(variant, BASELINE)
        check_board(variant, before_refs, before_board, f' at {BASELINE[:7]}')
        before_by_ref = {p['refdes']: l['line_id'] for l in base_inv['lines'] for p in l['placements']
                         if p['board'] == variant and not p['dnp']}
        if set(before_refs) != set(before_by_ref):
            fail(f'{variant}: baseline BOM and baseline inventory placements differ')
        before = counts(before_refs, before_by_ref, before_board, base_lines)
        changed = sorted((ref for ref in set(refs) | set(before_refs)
                          if ref not in refs or ref not in before_refs
                          or (before_board[ref]['footprint'], base_lines[before_by_ref[ref]]['mpn'])
                          != (board[ref]['footprint'], line_of(lines, by_ref, ref))),
                         key=lambda s: (re.sub(r'\d', '', s), int(re.sub(r'\D', '', s) or 0)))
        report['variants'][variant] = {'bom': bom, 'cpl': cpl, 'board': BOARDS[variant], 'before': before, 'after': after,
                                       'changed_since_baseline': [
                                           {'ref': ref,
                                            'before': (f"{base_lines[before_by_ref[ref]]['mpn']} ({before_board[ref]['mount']}, "
                                                       f"{before_board[ref]['tht_joints']} joints)") if ref in before_refs else None,
                                            'after': (f"{line_of(lines, by_ref, ref)} ({board[ref]['mount']}, "
                                                      f"{board[ref]['tht_joints']} joints)") if ref in refs else None}
                                           for ref in changed],
                                       'by_class': {}}
    for line_id, boards in per_line.items():
        line, o = lines[line_id], obs['lines'].get(line_id)
        if o is None or o['mpn'] != line['mpn'] or o['lcsc'] != line['lcsc']:
            fail(f'{line_id}: observations.json is stale for this line; rerun fetch.py')
        placed = [board_at(v, None)[ref] for v, rs in boards.items() for ref in rs]
        if len({(p['mount'], p['tht_joints']) for p in placed}) != 1:
            fail(f'{line_id}: placements disagree on mount or joints: {placed}')
        mount, joints = placed[0]['mount'], placed[0]['tht_joints']
        qty = max(len(r) for r in boards.values())
        cls, state, route = classify(mount, qty, o)
        entry = {'line_id': line_id, 'mpn': line['mpn'], 'manufacturer': line['manufacturer'], 'owner_skill': line['owner_skill'],
                 'lcsc': line['lcsc'], 'mount': mount, 'joints_per_placement': joints,
                 'refs': {v: sorted(r, key=lambda s: (re.sub(r'\d', '', s), int(re.sub(r'\D', '', s) or 0))) for v, r in sorted(boards.items())},
                 'qty_per_board': qty, 'assembly_class': cls, 'stock_state': state, 'route': route,
                 'identity_state': line['identity_state'], 'source_state': line['source_state']}
        if 'jlcpcb' in o:
            entry['jlcpcb'] = {k: o['jlcpcb'][k] for k in ('url', 'sha256', 'library', 'assembly_mode', 'stock')}
            entry['lcsc_page'] = {k: o['lcsc_page'][k] for k in ('url', 'sha256', 'stock', 'pre_order')}
        else:
            entry['searches'] = [{'keyword': q['keyword'], 'sha256': q['sha256'],
                                  'rows': [f"{r['code']} {r['model']} ({r['brand']}, stock {r['stock']})" for r in q['rows']]}
                                 for q in o['searches']]
        report['lines'].append(entry)
        for v, r in boards.items():
            bc = report['variants'][v]['by_class']
            bc[cls] = bc.get(cls, 0) + len(r)
    report['lines'].sort(key=lambda e: (e['lcsc'] != '', e['mount'], e['line_id']))
    for v in report['variants'].values():
        v['by_class'] = {c: v['by_class'].get(c, 0) for c in CLASSES}
    return report, markdown(report)


def markdown(r: dict) -> str:
    md = ['# AO sourcing report', '', f'Generated by `verification/sourcing/sourcing.py` from the fab BOM/CPL, the inventory and '
          f'`observations.json` (listing snapshot {r["observed_utc"]}). Before = BOM at `{r["baseline_commit"][:7]}`. '
          'Stock is a dated observation, not an allocation; listings are distributor identity only. '
          '`--check` fails when this file or `sourcing.json` no longer matches its inputs.', '',
          '## Per-variant counts', '',
          'Counts come from the native board: mount type from each footprint attribute, side from its copper layer and '
          'one THT joint per plated through-hole pad.', '',
          '| Variant | Placements | SMT / THT | SMT top / bottom | THT joints before → after | Verified LCSC before → after | Unresolved before → after (SMT, THT) |',
          '| --- | --- | --- | --- | --- | --- | --- |']
    for name, v in r['variants'].items():
        b, a = v['before'], v['after']
        md.append(f"| {name} | {a['placements']} | {a['smt_placements']} / {a['tht_placements']} | {a['smt_top']} / {a['smt_bottom']} | "
                  f"{b['tht_joints']} → {a['tht_joints']} | "
                  f"{b['verified_lcsc']} → {a['verified_lcsc']} | {b['unresolved']} ({b['unresolved_smt']}, {b['unresolved_tht']}) → "
                  f"{a['unresolved']} ({a['unresolved_smt']}, {a['unresolved_tht']}) |")
    md += ['', '| Variant | ' + ' | '.join(r['classes']) + ' |', '| --- |' + ' --- |' * len(r['classes'])]
    md += [f'| {n} | ' + ' | '.join(str(v['by_class'][c]) for c in r['classes']) + ' |' for n, v in r['variants'].items()]
    md += ['', f'## Placements changed since `{r["baseline_commit"][:7]}`', '',
           'Before is the part, mount and joints recorded at the baseline commit; it is history, not the current design.', '',
           '| Variant | Ref | Before | After |', '| --- | --- | --- | --- |']
    md += [f"| {n} | {c['ref']} | {c['before'] or '—'} | {c['after'] or '—'} |"
           for n, v in r['variants'].items() for c in v['changed_since_baseline']]
    md += ['', '## Lines needing more than standard assembly', '',
           '| MPN | Refs (per board) | LCSC | Mount | Class | Stock | Route |', '| --- | --- | --- | --- | --- | --- | --- |']
    for e in r['lines']:
        if e['assembly_class'] in ('basic', 'extended'):
            continue
        stock = e['jlcpcb']['stock'] if 'jlcpcb' in e else 'no listing'
        md.append(f"| {e['mpn']} | {', '.join(next(iter(e['refs'].values())))} | {e['lcsc'] or '—'} | {e['mount']} | "
                  f"{e['assembly_class']} | {stock} | {e['route']} |")
    md += ['', '## Unowned mechanical items', '', '| Item | Per board | Basis |', '| --- | --- | --- |']
    md += [f"| {u['item']} | {', '.join(f'{k}: {n}' for k, n in u['per_board'].items()) or 'not recorded'} | {u['basis']} |" for u in r['unowned_mechanical']]
    return '\n'.join(md) + '\n'


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    args = ap.parse_args()
    report, md = build()
    text = json.dumps(report, indent=1, ensure_ascii=False) + '\n'
    if args.check:
        stale = [p.name for p, t in ((OUT_JSON, text), (OUT_MD, md)) if not p.exists() or p.read_text() != t]
        if stale:
            fail(f'stale: {", ".join(stale)}; run python3 verification/sourcing/sourcing.py')
        print('sourcing: PASS ' + '; '.join(f"{n} verified {v['after']['verified_lcsc']}/{v['after']['placements']}, "
                                            f"THT joints {v['after']['tht_joints']}" for n, v in report['variants'].items()))
        return 0
    OUT_JSON.write_text(text)
    OUT_MD.write_text(md)
    print(f'wrote {OUT_JSON.relative_to(ROOT)} and {OUT_MD.relative_to(ROOT)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
