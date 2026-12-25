"""Write the per-variant BOM pages from the committed fab BOM/CPL CSVs and the component evidence.

python3 verification/bom_pages.py          # write doc/src/content/docs/project/<variant>/bom.mdx
python3 verification/bom_pages.py --check  # exit 1 if a committed page is stale or an input disagrees

Every fitted row is joined to exactly one inventory line by (board, reference designator); a row that maps to
no line, to two lines, or whose LCSC code, MPN or manufacturer disagrees with the line stops the run. The
off-board items come from the variant mechanical reports; each carries a quote that must still be in its report.
Mount type (SMT/THT), side and THT joints come from the native board (verification/board_facts.py); a BOM or CPL
row that disagrees with the board stops the run. Linked inputs are hashed against PINNED; --require-git exits 4
instead of skipping that comparison when the pinned commit is absent (shallow clone).
"""
from pathlib import Path
import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'verification'))
from board_facts import BOARDS, BoardError, board_parts, summarize  # noqa: E402
from pending import guard, pending  # noqa: E402
REQUIRE_GIT = False
INVENTORY = '.claude/skills/component-spec-audit/references/inventory.json'
CANDIDATES = '.claude/skills/component-spec-audit/references/candidates.json'
SELECTION = 'circuit/publication/selection.json'
SKILLS = '.claude/skills'
SOURCING = 'verification/sourcing/sourcing.json'
OUT = 'doc/src/content/docs/project/{variant}/bom.mdx'
# Inputs commit holding the current fab CSVs and sourcing (A22 #57: soft-start placed, A21 parts fitted): the CSVs and reports linked below are the ones hashed on each page.
PINNED = '05ad3ecc7f24e01fa01ed6749963b3f5ef4b781b'
REPO = f'https://github.com/Takazudo/tzdm-ao/blob/{PINNED}/'
REPO_TREE = REPO.replace('/blob/', '/tree/')

VARIANTS = {
    'tzdm-ao-1u': {
        'bom': 'hardware/tzdm-ao-1u/cad/fab/tzdm-ao-1u-bom.csv',
        'cpl': 'hardware/tzdm-ao-1u/cad/fab/tzdm-ao-1u-cpl.csv',
        'placement': 'hardware/tzdm-ao-1u/cad/placement.json',
        'mechanical': 'hardware/tzdm-ao-1u/test/mechanical.md',
        'format': 'Intellijel 1U, 14HP',
        'position': 1,
    },
    'tzdm-ao-3u': {
        'bom': 'hardware/tzdm-ao-3u/cad/fab/tzdm-ao-3u-bom-jlcpcb.csv',
        'cpl': 'hardware/tzdm-ao-3u/cad/fab/tzdm-ao-3u-cpl-jlcpcb.csv',
        'placement': 'hardware/tzdm-ao-3u/cad/route/placement.json',
        'mechanical': 'hardware/tzdm-ao-3u/cad/MECHANICAL.md',
        'format': 'Eurorack 3U, 4HP',
        'position': 1,
    },
}

# Off-board items named in the mechanical reports. `record` is a published record slug or None (unrecorded).
OFF_BOARD = [
    {'item': 'Eurorack 10-to-16 pin IDC ribbon power cable (2.54 mm, red stripe)', 'qty': '1', 'method': 'External harness',
     'record': None, 'status': 'Reference cable Doepfer A-100BM10 (20 cm) with a Wurth 61201023021 socket envelope, candidate records in component-wurth-wr-bhd-idc-socket; fit and length open. Install with the power off',
     'quote': {'tzdm-ao-1u': 'mated 10-pin IDC socket', 'tzdm-ao-3u': 'mated 10-pin IDC socket'}},
    {'item': 'Front panel, 1.5 mm black anodised aluminium with white print', 'qty': '1', 'method': 'Separate fabrication',
     'record': None, 'status': 'Generated panel data; panel maker, print method and file format open',
     'quote': {'tzdm-ao-1u': 'a 1.5 black anodised aluminium panel', 'tzdm-ao-3u': 'in 1.5 black anodised aluminium'},
     'source': {'tzdm-ao-1u': 'hardware/tzdm-ao-1u/cad/README.md', 'tzdm-ao-3u': 'hardware/tzdm-ao-3u/cad/MECHANICAL.md'}},
    {'item': 'Knob for the PTV09A 25 mm F shaft (12 mm flat)', 'qty': '2', 'method': 'Hand-fit',
     'record': None, 'status': 'Unrecorded: no part chosen',
     'quote': {'tzdm-ao-1u': 'Knob on the 7.0 flat', 'tzdm-ao-3u': 'the Ø10 knob has 4.86 per side'}},
    {'item': 'Jack nut (M6, 8.0 x 1.9 mm), and washer 6 x 9 x 0.5 mm', 'qty': '3 + 3', 'method': 'Hand-fit',
     'record': None, 'status': 'Nut: on the HOAUC drawing, whether it comes with parts soldered by JLCPCB is not known. Washer: SUS304, see the panel style guide of tzdm-central',
     'quote': {'tzdm-ao-1u': 'nut 1.9 by the HOAUC drawing', 'tzdm-ao-3u': 'jack thread pitch'}},
    {'item': 'Light guide, Ø1.8 in a Ø2.2 bore', 'qty': '4', 'method': 'Hand-fit',
     'record': None, 'status': 'Unrecorded: part, retention and colour open',
     'quote': {'tzdm-ao-1u': 'Light guides are not in the BOM', 'tzdm-ao-3u': 'light-guide parts'}},
    {'item': 'Panel mounting screw (M3, Ø5.5 head assumed)', 'qty': '2 slots', 'method': 'Rack hardware',
     'record': None, 'status': 'Unrecorded',
     'quote': {'tzdm-ao-1u': 'Front screw heads (Ø5.5 trial)'}},
    {'item': 'Panel mounting screw M3 × 6 oval head (Doepfer A-100)', 'qty': '2 slots', 'method': 'Rack hardware',
     'record': None, 'status': 'Unrecorded',
     'quote': {'tzdm-ao-3u': 'M3×6 oval-head screws'}},
    {'item': 'M3 hex standoff, 10.0 mm, with its screws, at MH1', 'qty': '1', 'method': 'Hand-fit',
     'record': None, 'status': 'Unrecorded: standoff and M3 head size unsourced',
     'quote': {'tzdm-ao-3u': 'An M3 hex standoff, 10.0 mm long'}},
]


def rel(path):
    return (ROOT / path)


def sha(path):
    return hashlib.sha256(rel(path).read_bytes()).hexdigest()


def linked_sha(path):
    """Hash of a file the page links at PINNED; the linked blob must hold the same bytes."""
    digest = sha(path)
    probe = subprocess.run(['git', '-C', str(ROOT), 'cat-file', '-e', f'{PINNED}^{{commit}}'], capture_output=True)
    if probe.returncode != 0:
        if REQUIRE_GIT:
            print(f'bom_pages: NOT ATTESTED: pinned commit {PINNED[:7]} absent (shallow clone?)', file=sys.stderr)
            sys.exit(4)
        # Without --require-git a shallow checkout cannot compare the linked blob; full clones enforce the match.
        return digest
    blob = subprocess.run(['git', '-C', str(ROOT), 'show', f'{PINNED}:{path}'], capture_output=True, check=True).stdout
    if hashlib.sha256(blob).hexdigest() != digest:
        fail(f'{path} differs from the linked copy at {PINNED[:7]}; update PINNED')
    return digest


def fail(message):
    sys.exit(f'bom_pages: {message}')


def natural(ref):
    m = re.fullmatch(r'([A-Z]+)(\d+)', ref)
    if not m:
        fail(f'unexpected reference designator {ref!r}')
    return m.group(1), int(m.group(2))


def compress(refs):
    """R1, R2, R3, R5 -> R1–R3, R5 (runs of three or more collapse)."""
    refs = sorted(refs, key=natural)
    out, run = [], []
    for ref in refs + [None]:
        if run and ref is not None:
            p, n = natural(run[-1])
            q, m = natural(ref)
            if p == q and m == n + 1:
                run.append(ref)
                continue
        if run:
            out.append(f'{run[0]}–{run[-1]}' if len(run) >= 3 else ', '.join(run))
        run = [ref] if ref is not None else []
    return ', '.join(out)


def cell(text):
    text = str(text)
    if re.search(r'[{}<>`]', text):
        fail(f'unsafe characters for MDX in {text!r}')
    return text.replace('|', '\\|').replace('*', '\\*').replace('_', '\\_')


def table(head, rows):
    lines = ['| ' + ' | '.join(head) + ' |', '|' + '|'.join('---' for _ in head) + '|']
    lines += ['| ' + ' | '.join(row) + ' |' for row in rows]
    return '\n'.join(lines)


def load_evidence():
    inventory = json.loads(rel(INVENTORY).read_text())
    selection = json.loads(rel(SELECTION).read_text())
    published = set(selection['recordIds'])
    records = {}  # line_id -> record manifest entry
    candidates = []
    # The BOM pages list rejected candidates only; REFERENCE candidates (external cable parts) are off-board items.
    status = {c['candidate_id']: c['status'] for c in json.loads(rel(CANDIDATES).read_text())['candidates']}
    for manifest in sorted(rel(SKILLS).glob('component-*/manifest.json')):
        data = json.loads(manifest.read_text())
        for record in data['records']:
            record = dict(record, skill=data['skill'])
            if record.get('line_id'):
                if record['line_id'] in records:
                    fail(f"two records for {record['line_id']}")
                records[record['line_id']] = record
            elif record.get('candidate_id') and status.get(record['candidate_id']) == 'REJECTED':
                candidates.append(record)
    lines = {}
    for line in inventory['lines']:
        record = records.get(line['line_id'])
        if not record:
            fail(f"no owner record for {line['line_id']}")
        line = dict(line, record=record, published=record['record_id'] in published)
        lines[line['line_id']] = line
    return lines, candidates


def candidate_rows(candidates):
    rows = []
    for record in sorted(candidates, key=lambda r: r['record_id']):
        facts = json.loads(rel(f"{SKILLS}/{record['skill']}/facts.json").read_text())
        facts = facts['facts'] if isinstance(facts, dict) else facts
        reason = [f['value'] for f in facts if f['record_id'] == record['record_id'] and f['fact_id'].endswith('-rejection')]
        if len(reason) != 1:
            fail(f"candidate {record['record_id']} has no single rejection fact")
        rows.append([cell(record['mpn']), cell(record['manufacturer']), cell(record['lcsc'] or 'not verified'),
                     cell(record['package']), cell(re.sub(r' \(line-[^)]*\)', '', reason[0].split('. ')[0])),
                     f"[Owner bundle]({REPO_TREE}{SKILLS}/{record['skill']}) (not published as a record page)"])
    return rows


def read_board(variant, conf, lines):
    by_ref = {}
    for line in lines.values():
        for placement in line['placements']:
            if placement['board'] == variant:
                key = placement['refdes']
                if key in by_ref:
                    fail(f'{variant} {key} is placed by two inventory lines')
                by_ref[key] = (line['line_id'], placement['dnp'])
    held = pending(lambda path: rel(path).read_text()).get(variant, set())
    try:
        on_board = set(board_parts(rel(BOARDS[variant]).read_text()))
    except BoardError as e:
        fail(f'{variant} board: {e}')
    for problem in guard(variant, held, on_board, by_ref):
        fail(problem)
    by_ref = {r: v for r, v in by_ref.items() if r not in held}
    sides = {}
    with rel(conf['cpl']).open(newline='') as f:
        for row in csv.DictReader(f):
            sides[row['Designator']] = row['Layer'].lower()
    rows, seen = [], set()
    with rel(conf['bom']).open(newline='') as f:
        for row in csv.DictReader(f):
            refs = [r.strip() for r in row['Designator'].split(',')]
            ids = {by_ref.get(r, (None, None))[0] for r in refs}
            if None in ids or len(ids) != 1:
                fail(f'{variant} BOM row {row["Designator"]} maps to {sorted(map(str, ids))}')
            line = lines[ids.pop()]
            if (row['LCSC Part #'] or '') != (line['lcsc'] or ''):
                fail(f"{variant} {row['Designator']} LCSC {row['LCSC Part #']!r} != inventory {line['lcsc']!r}")
            for column, field in (('MPN', 'mpn'), ('Manufacturer', 'manufacturer')):
                if column in row and row[column] != line[field]:
                    fail(f'{variant} {row["Designator"]} {column} {row[column]!r} != inventory {line[field]!r}')
            missing = [r for r in refs if r not in sides]
            if missing:
                fail(f'{variant} {missing} not in CPL')
            seen.update(refs)
            rows.append({'refs': refs, 'value': row['Comment'], 'line': line,
                         'dnp': [r for r in refs if by_ref[r][1]],
                         'sides': {r: sides[r] for r in refs}})
    extra = set(by_ref) - seen
    if extra:
        fail(f'{variant} inventory placements missing from the BOM: {sorted(extra, key=natural)}')
    if set(sides) != seen:
        fail(f'{variant} CPL and BOM disagree: {sorted(set(sides) ^ seen)}')
    try:
        board = board_parts(rel(BOARDS[variant]).read_text())
    except BoardError as e:
        fail(f'{variant} board: {e}')
    fitted = {ref for ref in seen if not by_ref[ref][1]}
    if set(board) != fitted:
        fail(f'{variant} board and fitted BOM placements differ: {sorted(set(board) ^ fitted, key=natural)}')
    for r in rows:
        if r['dnp']:
            fail(f"{variant} {r['dnp']}: DNP rows need an explicit mount rule before they can be published")
        for ref in r['refs']:
            if board[ref]['side'] != r['sides'][ref]:
                fail(f"{variant} {ref}: CPL side {r['sides'][ref]} != board {board[ref]['side']}")
        kinds = {board[ref]['mount'] for ref in r['refs']}
        if len(kinds) != 1:
            fail(f"{variant} BOM row {r['refs']} mixes mount types {sorted(kinds)}")
        r['mount'] = kinds.pop()
        r['joints'] = sum(board[ref]['tht_joints'] for ref in r['refs'])
    placement = json.loads(rel(conf['placement']).read_text())
    flat = placement if 'back' not in placement else {**placement['back'], **placement['front']}
    pads = sorted((r for r in flat if r.startswith('TP')), key=natural)
    return rows, pads, summarize(board)


def assembly(row):
    kind = row['mount']
    groups = {}
    for ref, side in row['sides'].items():
        groups.setdefault(side, []).append(ref)
    if len(groups) == 1:
        return f'{kind} {next(iter(groups))}'
    return f'{kind} ' + ', '.join(f'{side} ×{len(refs)}' for side, refs in sorted(groups.items(), key=lambda kv: kv[0] != 'top'))


def split_sides(row):
    groups = {}
    for ref, side in row['sides'].items():
        groups.setdefault(side, []).append(ref)
    return '; '.join(f'{side} {compress(refs)}' for side, refs in sorted(groups.items(), key=lambda kv: kv[0] != 'top'))


def record_link(line):
    slug = line['record']['record_id'].removeprefix('rec-')
    if not line['published']:
        return 'not published'
    return f'[{slug}](/docs/components/records/{slug}/)'


def order_code(line):
    if line['lcsc']:
        return line['lcsc']
    codes = [s['order_code'] for s in line.get('suppliers') or [] if s['supplier'] == 'LCSC']
    return ' or '.join(codes) if codes else 'not verified'


def render(variant, conf, lines, candidates, boards):
    rows, pads, counts = boards[variant]
    other = next(v for v in VARIANTS if v != variant)
    other_rows, _, _ = boards[other]
    other_lines = {r['line']['line_id'] for r in other_rows}
    other_sides = {ref: side for r in other_rows for ref, side in r['sides'].items()}
    parts = sum(len(r['refs']) for r in rows)
    specific = [r for r in rows if r['line']['line_id'] not in other_lines]
    shared = len(rows) - len(specific)
    side_count = {}
    for r in rows:
        for side in r['sides'].values():
            side_count[(r['mount'], side)] = side_count.get((r['mount'], side), 0) + 1
    joints = sum(r['joints'] for r in rows)
    if (parts, side_count.get(('SMT', 'top'), 0), side_count.get(('SMT', 'bottom'), 0), joints) != (
            counts['placements'], counts['smt_top'], counts['smt_bottom'], counts['tht_joints']):
        fail(f'{variant}: BOM-derived counts disagree with the board summary {counts}')
    moved = sorted((ref for r in rows for ref, side in r['sides'].items() if other_sides.get(ref) not in (None, side)), key=natural)
    no_code = [r for r in rows if not r['line']['lcsc']]
    unresolved = [r for r in rows if r['line']['identity_state'] != 'VERIFIED' or r['line']['source_state'] != 'AVAILABLE']
    dnp = [ref for r in rows for ref in r['dnp']]

    out = [
        '---',
        f'title: "{variant} BOM"',
        f'description: "Fitted parts, order codes, assembly side and evidence for {variant}, generated from the fab BOM and CPL."',
        f'sidebar_position: {conf["position"]}',
        '---',
        '',
        '{/* GENERATED by verification/bom_pages.py from the fab CSVs and the component evidence. Do not edit; run python3 verification/bom_pages.py. */}',
        '',
        f'**Unverified · physical hold.** This is the as-placed bill of materials of the routed [{variant}](/docs/project/{variant}/) board ({conf["format"]}). Nothing is ordered or bench-proven. Each row links to its generated evidence record; every record lists its placements on both boards.',
        '',
        f'## {parts} parts on {len(rows)} lines, ' + (f'all shared with {other}' if not specific else f'{shared} of them shared with {other}'),
        '',
        table(['Count', 'Value'], [
            ['Fitted parts (BOM and CPL rows agree)', str(parts)],
            ['SMT top (panel side) / bottom', f"{side_count.get(('SMT', 'top'), 0)} / {side_count.get(('SMT', 'bottom'), 0)}"],
            ['THT top / bottom', f"{side_count.get(('THT', 'top'), 0)} / {side_count.get(('THT', 'bottom'), 0)}"],
            ['THT solder joints (plated through-hole pads)', str(joints)],
            ['Lines without a verified LCSC code', str(len(no_code))],
            ['Lines with an open identity or source gap', str(len(unresolved))],
            ['DNP placements', str(len(dnp))],
            ['Test pads without a part', compress(pads) if pads else 'none'],
        ]),
        '',
        'Top is the panel side. Mount type, side and joints are read from the native board footprints. THT parts are soldered among bottom SMT parts, so expect selective or hand soldering; see the mechanical report linked below.',
        '',
        '## Fitted lines',
        '',
    ]
    fitted = []
    for r in rows:
        line = r['line']
        slug = line['record']['record_id'].removeprefix('rec-')
        part = f'[{cell(line["mpn"])}](/docs/components/records/{slug}/)' if line['published'] else cell(line['mpn'])
        fitted.append([
            cell(compress(r['refs'])), str(len(r['refs'])),
            cell(line['function']) if r['value'] in line['mpn'] else f'{cell(r["value"])}<br />{cell(line["function"])}',
            f'<span id="{slug}"></span>{part}<br />{cell(line["manufacturer"])}<br />{cell(line["package"])}',
            cell(order_code(line)), cell(assembly(r))])
    out += ['Each part number links to its evidence record.', '',
            table(['Ref', 'Qty', 'Value and function', 'Part, manufacturer, package', 'LCSC', 'Assembly'], fitted), '']
    split = [r for r in rows if len(set(r['sides'].values())) > 1]
    if split:
        out += ['Lines placed on both sides: ' + '. '.join(f"{cell(r['line']['mpn'])}: {split_sides(r)}" for r in split) + '.', '']

    if specific:
        out += [f'## {len(specific)} lines are specific to {variant}', '',
                ', '.join(cell(r['line']['mpn']) for r in specific), '']
    else:
        moved_text = (f' The same references sit on a different side on {other}: {compress(moved)}.' if moved else '')
        out += [f'## No line is specific to {variant}', '',
                f'Both variants place every line from the [shared schematic](/docs/architecture/overview/) with the same references.{moved_text}', '']

    if dnp:
        out += [f'## {len(dnp)} placements are DNP', '', compress(dnp), '']
    else:
        out += ['## No placement is DNP', '', 'The inventory marks none of this board\'s placements as do-not-populate.', '']

    out += [f'## {len(unresolved)} lines have open identity or source gaps; {len(no_code)} have no verified LCSC code', '']
    if unresolved:
        out += [table(['MPN', 'Ref', 'Identity', 'Source', 'Record'], [
            [cell(r['line']['mpn']), cell(compress(r['refs'])), cell(r['line']['identity_state']),
             cell(r['line']['source_state']), record_link(r['line'])] for r in unresolved]), '']
    if no_code:
        out += ['Order these by exact manufacturer part number, through global sourcing or consignment: '
                + ', '.join(f"[{cell(r['line']['mpn'])}](#{r['line']['record']['record_id'].removeprefix('rec-')})" for r in no_code) + '.', '']

    sourcing = json.loads(rel(SOURCING).read_text())
    stock0 = [l for l in sourcing['lines'] if l['assembly_class'] == 'unavailable' and l['refs'].get(variant)]
    for l in stock0:
        if l['line_id'] not in lines:
            fail(f"{SOURCING}: unknown line {l['line_id']}")
    if stock0:
        out += [f"These have an LCSC code but were not stocked on the sourcing snapshot of {sourcing['observed_utc'][:10]}; "
                'plan pre-order, global sourcing or consignment (see the [sourcing report]'
                f'(https://github.com/Takazudo/tzdm-ao/blob/main/{SOURCING.replace(".json", ".md")})): '
                + ', '.join(f"[{cell(l['mpn'])}](#{lines[l['line_id']]['record']['record_id'].removeprefix('rec-')}) "
                            f"({compress(l['refs'][variant])}, {l['stock_state']})" for l in stock0) + '.', '']

    off = []
    report = rel(conf['mechanical']).read_text()
    for item in OFF_BOARD:
        quote = item['quote'].get(variant)
        if not quote:
            continue
        source = item.get('source', {}).get(variant, conf['mechanical'])
        text = re.sub(r'\s+', ' ', rel(source).read_text())
        if quote not in text:
            fail(f'{variant}: {source} no longer says {quote!r}')
        record = f"[{item['record']}](/docs/components/records/{item['record']}/)" if item['record'] else 'unrecorded'
        code = order_code(next(l for l in lines.values() if l['record']['record_id'] == 'rec-' + item['record'])) if item['record'] else 'not verified'
        off.append([cell(item['item']), cell(item['qty']), cell(item['method']), cell(code), cell(item['status']), record])
    unrecorded = sum(1 for row in off if row[-1] == 'unrecorded')
    out += [f'## {len(off)} items are not on the board; {unrecorded} have no owner record', '',
            table(['Item', 'Qty', 'Assembly', 'LCSC', 'Status', 'Record'], off), '',
            f'Quantities and dimensions are the ones the [mechanical report]({REPO}{conf["mechanical"]}) uses. They are not orders.', '']

    out += [f'## {len(candidates)} rejected candidate keeps its evidence' if len(candidates) == 1
            else f'## {len(candidates)} rejected candidates keep their evidence', '',
            table(['MPN', 'Manufacturer', 'LCSC', 'Package', 'Disposition', 'Evidence'], candidate_rows(candidates)), '',
            'Passive candidates rejected during selection are on [A3 passive selection](/docs/research/a3-passive-selection/).', '']

    out += ['## Generated from the committed fab CSVs', '',
            table(['Input', 'SHA-256'], [
                [f'[{cell(Path(p).name)}]({REPO}{p})', f'`{linked_sha(p)[:16]}`'] for p in (conf['bom'], conf['cpl'], INVENTORY)]
                + [[f'[{cell(Path(SOURCING).name)}](https://github.com/Takazudo/tzdm-ao/blob/main/{SOURCING}) (current report)',
                    f'`{sha(SOURCING)[:16]}`']]), '',
            '`python3 verification/bom_pages.py --check` fails when this page no longer matches its inputs.', '']
    return '\n'.join(out)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true', help='fail if a committed page is stale')
    parser.add_argument('--require-git', action='store_true', help='exit 4 when the pinned commit is absent')
    args = parser.parse_args()
    global REQUIRE_GIT
    REQUIRE_GIT = args.require_git
    lines, candidates = load_evidence()
    boards = {variant: read_board(variant, conf, lines) for variant, conf in VARIANTS.items()}
    stale = []
    for variant, conf in VARIANTS.items():
        text = render(variant, conf, lines, candidates, boards)
        path = rel(OUT.format(variant=variant))
        if args.check:
            if not path.exists() or path.read_text() != text:
                stale.append(str(path.relative_to(ROOT)))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
    if stale:
        fail(f'stale: {", ".join(stale)}; run python3 verification/bom_pages.py')
    print('BOM pages ' + ('current' if args.check else 'written') + ': ' + ', '.join(VARIANTS))


if __name__ == '__main__':
    main()
