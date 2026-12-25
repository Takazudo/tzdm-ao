"""Count reconciliation per variant: schematic, board, BOM, CPL, fab manifest, inventory and panel agree.

    python3 verification/reconcile.py              check both variants
    python3 verification/reconcile.py --self-test  prove that mutated inputs are rejected

Text-only and offline (no KiCad); the pcbnew-based check_board.py scripts go deeper but need KiCad.
"""
from pathlib import Path
import csv
import io
import json
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pending import PENDING, guard, pending  # noqa: E402

VARIANTS = {
    'tzdm-ao-1u': {
        'sch': 'hardware/tzdm-ao-1u/cad/tzdm-ao-1u.kicad_sch',
        'pcb': 'hardware/tzdm-ao-1u/cad/tzdm-ao-1u.kicad_pcb',
        'panel': 'hardware/tzdm-ao-1u/cad/tzdm-ao-1u-panel.kicad_pcb',
        'bom': 'hardware/tzdm-ao-1u/cad/fab/tzdm-ao-1u-bom.csv',
        'cpl': 'hardware/tzdm-ao-1u/cad/fab/tzdm-ao-1u-cpl.csv',
        'manifest': 'hardware/tzdm-ao-1u/cad/fab/manifest.json',
        'bore': r'^(?:B_|L_)(.+)$',
    },
    'tzdm-ao-3u': {
        'sch': 'hardware/tzdm-ao-3u/cad/tzdm-ao-3u.kicad_sch',
        'pcb': 'hardware/tzdm-ao-3u/cad/tzdm-ao-3u.kicad_pcb',
        'panel': 'hardware/tzdm-ao-3u/cad/tzdm-ao-3u-panel.kicad_pcb',
        'bom': 'hardware/tzdm-ao-3u/cad/fab/tzdm-ao-3u-bom-jlcpcb.csv',
        'cpl': 'hardware/tzdm-ao-3u/cad/fab/tzdm-ao-3u-cpl-jlcpcb.csv',
        'manifest': None,
        'bore': r'^(?:P|L)(.+)$',
    },
}
SHARED = 'hardware/shared/ao.kicad_sch'
INVENTORY = '.claude/skills/component-spec-audit/references/inventory.json'
# Parts that must pass through, or shine through, the panel.
PANEL_PART = re.compile(r'Jack_|PTV09A|LED')


def blocks(text, head):
    """Yield each balanced s-expression that starts with `head` (strings may hold parentheses)."""
    for match in re.finditer(re.escape(head), text):
        depth, i, quoted = 0, match.start(), False
        while True:
            c = text[i]
            if quoted:
                if c == '\\':
                    i += 1
                elif c == '"':
                    quoted = False
            elif c == '"':
                quoted = True
            elif c == '(':
                depth += 1
            elif c == ')':
                depth -= 1
                if depth == 0:
                    yield text[match.start():i + 1]
                    break
            i += 1


def prop(block, name):
    m = re.search(r'\(property "%s" "((?:[^"\\]|\\.)*)"' % re.escape(name), block)
    return m.group(1) if m else None


def schematic(read, variant):
    root = re.search(r'\(uuid "([^"]+)"\)', read(VARIANTS[variant]['sch'])).group(1)
    parts = {}
    for block in blocks(read(SHARED), '(symbol (lib_id '):
        paths = re.findall(r'\(path "/([^/"]+)/[^"]*" \(reference "([^"]+)"\)', block)
        refs = [ref for owner, ref in paths if owner == root]
        if len(refs) != 1:
            raise SystemExit(f"{variant}: a shared symbol has {len(refs)} instances for this project")
        ref = refs[0]
        if ref.startswith('#'):
            continue
        flags = dict(re.findall(r'\((in_bom|on_board|dnp) (yes|no)\)', block))
        parts[ref] = {'bom': flags.get('in_bom') == 'yes' and flags.get('dnp') != 'yes',
                      'board': flags.get('on_board') == 'yes', 'lcsc': prop(block, 'LCSC') or ''}
    return parts


def board(read, path):
    parts = {}
    for block in blocks(read(path), '(footprint "'):
        ref = prop(block, 'Reference')
        attr = re.search(r'\n\t\t\(attr ([^)]*)\)', block)
        attr = attr.group(1).split() if attr else []
        layer = re.search(r'\(layer "([FB])\.Cu"\)', block).group(1)
        name = re.match(r'\(footprint "([^"]+)"', block).group(1)
        if ref in parts:
            raise SystemExit(f"{path}: duplicate reference {ref}")
        parts[ref] = {'layer': layer, 'bom': 'exclude_from_bom' not in attr, 'pos': 'exclude_from_pos_files' not in attr,
                      'only': 'board_only' in attr, 'fp': name, 'smd': 'smd' in attr}
    return parts


BOM_HEADERS = (['Comment', 'Designator', 'Footprint', 'LCSC Part #'],
               ['Comment', 'Designator', 'Footprint', 'LCSC Part #', 'MPN', 'Manufacturer', 'Qty', 'Side', 'Mount'])
CPL_HEADER = ['Designator', 'Mid X', 'Mid Y', 'Layer', 'Rotation']
MM = re.compile(r'^-?\d+(?:\.\d+)?mm$')
NUMBER = re.compile(r'^-?\d+(?:\.\d+)?$')


def table(read, path, headers):
    """Parse a CSV strictly: a known header and exactly that many cells on every row; no dictionary yet."""
    rows = list(csv.reader(io.StringIO(read(path))))
    if not rows or rows[0] not in headers:
        raise SystemExit(f"{path}: unexpected header {rows[0] if rows else 'none'}")
    header = rows[0]
    for number, row in enumerate(rows[1:], start=2):
        if len(row) != len(header):
            raise SystemExit(f"{path}: malformed row {number}: {len(row)} columns, header has {len(header)}: {row}")
    return [dict(zip(header, row)) for row in rows[1:]]


def bom(read, path):
    """Return (rows, problems); duplicates and blank designators are rejected before any lookup is built."""
    rows, problems, seen = table(read, path, BOM_HEADERS), [], set()
    for row in rows:
        row['refs'] = [r.strip() for r in row['Designator'].split(',')]
        if any(not r for r in row['refs']):
            raise SystemExit(f"{path}: blank designator in {row['Designator']!r}")
        for ref in row['refs']:
            if ref in seen:
                raise SystemExit(f"{path}: {ref} on two lines")
            seen.add(ref)
        if 'Qty' in row:
            if not re.fullmatch(r'[1-9]\d*', row['Qty']):
                raise SystemExit(f"{path}: malformed Qty {row['Qty']!r} on {row['Designator']}")
            if int(row['Qty']) != len(row['refs']):
                problems.append(f"{path}: Qty {row['Qty']} disagrees with {len(row['refs'])} designators on {row['Designator']}")
    return rows, problems


def cpl(read, path):
    rows, parts = table(read, path, [CPL_HEADER]), {}
    for number, row in enumerate(rows, start=2):
        ref = row['Designator'].strip()
        if not ref:
            raise SystemExit(f"{path}: blank designator on row {number}")
        if not (MM.match(row['Mid X']) and MM.match(row['Mid Y']) and row['Layer'] in ('Top', 'Bottom')
                and NUMBER.match(row['Rotation'])):
            raise SystemExit(f"{path}: malformed CPL row {number}: {list(row.values())}")
        if ref in parts:
            raise SystemExit(f"{path}: {ref} on two CPL rows ({parts[ref]['row']} and {number})")
        parts[ref] = {'layer': row['Layer'], 'row': number}
    return parts


def check(read):
    inventory = json.loads(read(INVENTORY))
    waiting = pending(read)
    summary = []
    for variant, files in VARIANTS.items():
        sch = schematic(read, variant)
        pcb = board(read, files['pcb'])
        held = waiting.get(variant, set())
        bom_rows, problems = bom(read, files['bom'])
        bom_parts = {ref: row for row in bom_rows for ref in row['refs']}
        lines = len(bom_rows)
        positions = cpl(read, files['cpl'])
        placed = {}
        for line in inventory['lines']:
            for p in line.get('placements', []):
                if p['board'] == variant and not p.get('dnp') and not line.get('dnp'):
                    if p['refdes'] in placed:
                        problems.append(f"inventory places {p['refdes']} twice")
                    placed[p['refdes']] = line
        problems += guard(variant, held, pcb, set(sch) & set(placed))
        sch = {r: p for r, p in sch.items() if r not in held}
        placed = {r: l for r, l in placed.items() if r not in held}

        def same(label, left, right):
            if set(left) != set(right):
                problems.append(f"{label}: only left {sorted(set(left) - set(right))}, only right {sorted(set(right) - set(left))}")

        same('schematic on-board parts vs board footprints', [r for r, p in sch.items() if p['board']], [r for r, p in pcb.items() if not p['only']])
        same('schematic BOM parts vs board BOM footprints', [r for r, p in sch.items() if p['bom'] and p['board']], [r for r, p in pcb.items() if p['bom']])
        same('board BOM footprints vs BOM CSV', [r for r, p in pcb.items() if p['bom']], bom_parts)
        same('board placed footprints vs CPL', [r for r, p in pcb.items() if p['pos']], positions)
        same('BOM CSV vs inventory placements', bom_parts, placed)
        for ref, position in positions.items():
            if ref in pcb and {'Top': 'F', 'Bottom': 'B'}[position['layer']] != pcb[ref]['layer']:
                problems.append(f"CPL layer of {ref} is {position['layer']}, board has {pcb[ref]['layer']}")
        holds = []
        for row in bom_rows:
            refs, lcsc = row['refs'], row['LCSC Part #']
            owners = {placed[r]['line_id'] for r in refs if r in placed}
            if len(owners) > 1:
                problems.append(f"BOM line {row['Designator']} mixes inventory lines {sorted(owners)}")
            elif owners:
                line = placed[next(r for r in refs if r in placed)]
                expected = sorted(r for r, l in placed.items() if l is line)
                if sorted(refs) != expected:
                    problems.append(f"BOM line {row['Designator']} disagrees with inventory line {line['line_id']} placements {','.join(expected)}")
                for column, key in (('MPN', 'mpn'), ('Manufacturer', 'manufacturer')):
                    if column in row and row[column] != line.get(key, ''):
                        problems.append(f"BOM line {row['Designator']}: {column} {row[column]!r}, inventory {line.get(key, '')!r}")
            if 'Side' in row:
                sides = '+'.join(sorted({'top' if pcb[r]['layer'] == 'F' else 'bottom' for r in refs if r in pcb}))
                if row['Side'] != sides:
                    problems.append(f"BOM line {row['Designator']}: side {row['Side']!r}, board gives {sides!r}")
            if 'Mount' in row:
                mounts = '+'.join(sorted({'SMD' if pcb[r]['smd'] else 'THT' for r in refs if r in pcb}))
                if row['Mount'] != mounts:
                    problems.append(f"BOM line {row['Designator']}: mount {row['Mount']!r}, board gives {mounts!r}")
            for ref in refs:
                # Exact comparison, blank included: a blank code is a sourcing hold only when all three sources agree on it.
                if ref in placed and lcsc != (placed[ref].get('lcsc') or ''):
                    problems.append(f"{ref}: BOM LCSC {lcsc!r}, inventory {placed[ref].get('lcsc') or ''!r}")
                if ref in sch and lcsc != sch[ref]['lcsc']:
                    problems.append(f"{ref}: BOM LCSC {lcsc!r}, schematic {sch[ref]['lcsc']!r}")
                if not lcsc:
                    holds.append(ref)
        if files['manifest']:
            manifest = json.loads(read(files['manifest']))
            for key, value in (('bom_lines', lines), ('bom_parts', len(bom_parts)), ('cpl_rows', len(positions))):
                if manifest.get(key) != value:
                    problems.append(f"fab manifest {key} {manifest.get(key)}, files give {value}")
        bores = {}
        for ref in board(read, files['panel']):
            m = re.match(files['bore'], ref)
            if m and not ref.startswith('H'):
                bores[m.group(1)] = ref
        same('panel bores vs panel-mounted and lamp parts', bores, [r for r, p in pcb.items() if PANEL_PART.search(p['fp']) and p['layer'] == 'F'])
        if problems:
            raise SystemExit(f"FAIL {variant}:\n  " + '\n  '.join(problems))
        summary.append(f"{variant}: {len(sch)} schematic parts, {len(pcb)} footprints, {len(bom_parts)} BOM parts on {lines} lines, "
                       f"{len(positions)} CPL rows, {len(placed)} inventory placements, {len(bores)} panel bores; "
                       f"sourcing holds (LCSC blank in schematic, BOM and inventory): {', '.join(holds) or 'none'}; "
                       f"PENDING layout ({PENDING}): {', '.join(sorted(held)) or 'none'}")
    return summary


def disk(path):
    return Path(path).read_text()


def self_test():
    failures = []

    def run(changes):
        def read(p):
            text = disk(p)
            if p not in changes:
                return text
            changed = changes[p](text)
            if changed == text:
                raise RuntimeError(f"the mutation of {p} changed nothing")
            return changed
        return check(read)

    def expect(label, path, change, reason=None):
        changes = path if isinstance(path, dict) else {path: change}
        try:
            run(changes)
        except SystemExit as error:
            message = str(error)
            if reason and reason not in message:
                failures.append(label)
                print(f"FAIL {label} was rejected for another reason (wanted {reason!r}): {message.splitlines()[-1].strip()}")
                return
            print(f"PASS rejects {label}: {message.splitlines()[-1].strip()}")
            return
        except Exception as error:
            failures.append(label)
            print(f"FAIL {label} crashed instead of being rejected: {type(error).__name__}: {error}")
            return
        failures.append(label)
        print(f"FAIL {label} was not rejected")

    def accept(label, changes, needle):
        try:
            summary = run(changes)
        except (SystemExit, Exception) as error:
            failures.append(label)
            print(f"FAIL {label} was rejected: {str(error).splitlines()[-1].strip()}")
            return
        if not any(needle in line for line in summary):
            failures.append(label)
            print(f"FAIL {label}: summary does not report {needle!r}")
            return
        print(f"PASS accepts {label}")

    def append_copy(ref, edit=lambda line: line):
        def change(text):
            row = next(l for l in text.splitlines() if l.startswith(ref + ','))
            return text.rstrip('\n') + '\n' + edit(row) + '\n'
        return change

    def sub(pattern, repl, count=1):
        return lambda t: re.sub(pattern, repl, t, count=count, flags=re.M)

    v1, v3 = VARIANTS['tzdm-ao-1u'], VARIANTS['tzdm-ao-3u']
    expect('a BOM line dropped', v1['bom'], lambda t: '\n'.join(t.splitlines()[:-1]) + '\n')
    expect('a CPL row dropped', v3['cpl'], lambda t: '\n'.join(l for l in t.splitlines() if not l.startswith('R5,')) + '\n')
    expect('a CPL side flipped', v1['cpl'], lambda t: re.sub(r'^(C1,[^\n]*),Bottom,', r'\1,Top,', t, flags=re.M))
    expect('a wrong BOM LCSC code', v3['bom'], lambda t: t.replace('C13585', 'C99999', 1))
    expect('a stale fab manifest count', v1['manifest'], sub(r'"bom_parts": (\d+)', lambda m: f'"bom_parts": {int(m.group(1)) - 1}'))
    expect('an inventory placement removed', INVENTORY, lambda t: t.replace('"refdes": "R4"', '"refdes": "R4X"', 1))
    expect('a missing panel bore', v3['panel'], lambda t: t.replace('"Reference" "PJ2"', '"Reference" "HX2"'))
    # Issue #23 regressions: dictionaries used to swallow duplicates and blank supplier cells were never compared.
    for name, v in (('1U', v1), ('3U', v3)):
        expect(f'{name} an identical duplicate C1 CPL row', v['cpl'], append_copy('C1'), 'C1 on two CPL rows')
        expect(f'{name} a conflicting duplicate C1 CPL row', v['cpl'], append_copy('C1', lambda l: l.replace('Bottom', 'Top')), 'C1 on two CPL rows')
        expect(f'{name} C999999999 in the J1-J3 BOM LCSC cell', v['bom'], sub(r'^(PJ301CM,"J1,J2,J3",Jack_3\.5mm_HOAUC_PJ301CM,)C56407603', r'\1C999999999'), "J1: BOM LCSC 'C999999999'")
        expect(f'{name} a CPL row with a missing column', v['cpl'], sub(r'^(C2,[^,\n]*,[^,\n]*,[^,\n]*),[^\n]*$', r'\1'), 'columns')
        expect(f'{name} a CPL row with an extra column', v['cpl'], sub(r'^(C2,[^\n]*)$', r'\1,x'), 'columns')
        expect(f'{name} a CPL row with a non-numeric coordinate', v['cpl'], sub(r'^(C2,)[^,\n]*', r'\1abcmm'), 'malformed')
        expect(f'{name} a CPL row with an unknown side', v['cpl'], sub(r'^(C2,[^,\n]*,[^,\n]*),Bottom', r'\1,Inner'), 'malformed')
        expect(f'{name} a CPL row with a blank designator', v['cpl'], sub(r'^C2,', ','), 'blank designator')
        expect(f'{name} a BOM row with a blank designator in a group', v['bom'], sub(r'"C1,C2,C5"', '"C1,,C2,C5"'), 'blank designator')
        expect(f'{name} a BOM row with a missing column', v['bom'], sub(r'^(4\.7u 50V X7R,C3,C_1206_3216Metric),[^\n]*$', r'\1'), 'columns')
        expect(f'{name} a duplicate BOM row', v['bom'], append_copy('4.7u 50V X7R'), 'on two lines')
        expect(f'{name} a BOM group split across two lines', v['bom'], lambda t: t.replace('"C1,C2,C5"', '"C1,C2"', 1)
               + next(l for l in t.splitlines() if l.startswith('10u 50V X5R,')).replace('"C1,C2,C5"', 'C5') + '\n', 'inventory line')
        expect(f'{name} two inventory lines merged into one BOM line', v['bom'], lambda t: t.replace('"C1,C2,C5"', '"C1,C2,C3,C5"', 1)
               .replace('4.7u 50V X7R,C3,', '4.7u 50V X7R,C99,', 1), 'inventory line')
    expect('3U a Qty that disagrees with the designators', v3['bom'], sub(r'^(4\.7u 50V X7R,C3,[^\n]*?,Samsung Electro-Mechanics),1,', r'\1,2,'), 'Qty')
    expect('3U a non-integer Qty', v3['bom'], sub(r'^(4\.7u 50V X7R,C3,[^\n]*?,Samsung Electro-Mechanics),1,', r'\1,one,'), 'Qty')
    expect('3U a BOM MPN that disagrees with the inventory', v3['bom'], lambda t: t.replace(',CL31B475KBHNNNE,', ',CL31B475KBHNNNX,', 1), 'MPN')
    expect('3U a BOM manufacturer that disagrees with the inventory', v3['bom'], lambda t: t.replace('CL10C102JB8NNNC,Samsung Electro-Mechanics,', 'CL10C102JB8NNNC,Samsung,', 1), 'Manufacturer')
    expect('3U a BOM side that disagrees with the board', v3['bom'], sub(r'^(4\.7u 50V X7R,C3,[^\n]*),bottom,SMD', r'\1,top,SMD'), 'side')
    expect('another inventory code than in the BOM and schematic', INVENTORY,
           lambda t: t.replace('"mpn": "HYCW-PJ301CM-146B",\n      "manufacturer": "HOAUC",\n      "lcsc": "C56407603"',
                               '"mpn": "HYCW-PJ301CM-146B",\n      "manufacturer": "HOAUC",\n      "lcsc": "C1"', 1), 'J1')
    expect('another schematic code than in the BOM and inventory', SHARED,
           lambda t: re.sub(r'(\(property "Reference" "J1"[^\n]*\n(?:[^\n]*\n)*?\s*\(property "LCSC" )"C56407603"', r'\1"C1"', t, count=1), 'J1')
    # A blank code is a valid sourcing hold only when schematic, BOM and inventory are all blank together.
    accept('C3 held blank in schematic, both BOMs and the inventory', {
        INVENTORY: lambda t: t.replace('"lcsc": "C51205"', '"lcsc": ""', 1),
        SHARED: lambda t: t.replace('(property "LCSC" "C51205"', '(property "LCSC" ""', 1),
        v1['bom']: lambda t: t.replace(',C3,C_1206_3216Metric,C51205', ',C3,C_1206_3216Metric,', 1),
        v3['bom']: lambda t: t.replace(',C3,C_1206_3216Metric,C51205,', ',C3,C_1206_3216Metric,,', 1),
    }, 'C3')
    def pend(ref):
        def change(text):
            data = json.loads(text)
            data['boards']['tzdm-ao-3u'] = sorted(set(data['boards']['tzdm-ao-3u']) | {ref})
            return json.dumps(data, indent=2) + '\n'
        return change

    expect('a pending-layout reference that is already on the board', PENDING, pend('C1'), 'already on the board')
    expect('a pending-layout reference unknown to the schematic', PENDING, pend('C990'), 'not in the schematic or inventory')
    if failures:
        raise SystemExit(f"Self-test: {len(failures)} case(s) failed: " + '; '.join(failures))

if __name__ == '__main__':
    if sys.argv[1:] == ['--self-test']:
        self_test()
    else:
        for line in check(disk):
            print('PASS ' + line)
