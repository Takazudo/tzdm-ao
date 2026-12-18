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
                      'only': 'board_only' in attr, 'fp': name}
    return parts


def bom(read, path):
    rows = list(csv.DictReader(io.StringIO(read(path))))
    parts = {}
    for row in rows:
        refs = [r.strip() for r in row['Designator'].split(',')]
        if 'Qty' in row and int(row['Qty']) != len(refs):
            raise SystemExit(f"{path}: Qty {row['Qty']} disagrees with {len(refs)} designators on {row['Designator']}")
        for ref in refs:
            if ref in parts:
                raise SystemExit(f"{path}: {ref} on two lines")
            parts[ref] = row['LCSC Part #']
    return len(rows), parts


def check(read):
    inventory = json.loads(read(INVENTORY))
    summary = []
    for variant, files in VARIANTS.items():
        problems = []
        sch = schematic(read, variant)
        pcb = board(read, files['pcb'])
        lines, bom_parts = bom(read, files['bom'])
        cpl = {row['Designator']: row['Layer'] for row in csv.DictReader(io.StringIO(read(files['cpl'])))}
        placed = {}
        for line in inventory['lines']:
            for p in line.get('placements', []):
                if p['board'] == variant and not p.get('dnp') and not line.get('dnp'):
                    if p['refdes'] in placed:
                        problems.append(f"inventory places {p['refdes']} twice")
                    placed[p['refdes']] = line.get('lcsc') or ''

        def same(label, left, right):
            if set(left) != set(right):
                problems.append(f"{label}: only left {sorted(set(left) - set(right))}, only right {sorted(set(right) - set(left))}")

        same('schematic on-board parts vs board footprints', [r for r, p in sch.items() if p['board']], [r for r, p in pcb.items() if not p['only']])
        same('schematic BOM parts vs board BOM footprints', [r for r, p in sch.items() if p['bom'] and p['board']], [r for r, p in pcb.items() if p['bom']])
        same('board BOM footprints vs BOM CSV', [r for r, p in pcb.items() if p['bom']], bom_parts)
        same('board placed footprints vs CPL', [r for r, p in pcb.items() if p['pos']], cpl)
        same('BOM CSV vs inventory placements', bom_parts, placed)
        for ref, layer in cpl.items():
            if ref in pcb and {'Top': 'F', 'Bottom': 'B'}.get(layer) != pcb[ref]['layer']:
                problems.append(f"CPL layer of {ref} is {layer}, board has {pcb[ref]['layer']}")
        for ref, lcsc in bom_parts.items():
            if ref in placed and placed[ref] and lcsc != placed[ref]:
                problems.append(f"{ref}: BOM LCSC {lcsc}, inventory {placed[ref]}")
            if sch.get(ref, {}).get('lcsc') and sch[ref]['lcsc'] != lcsc:
                problems.append(f"{ref}: BOM LCSC {lcsc}, schematic {sch[ref]['lcsc']}")
        if files['manifest']:
            manifest = json.loads(read(files['manifest']))
            for key, value in (('bom_lines', lines), ('bom_parts', len(bom_parts)), ('cpl_rows', len(cpl))):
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
                       f"{len(cpl)} CPL rows, {len(placed)} inventory placements, {len(bores)} panel bores")
    return summary


def disk(path):
    return Path(path).read_text()


def self_test():
    def expect(label, path, change):
        def read(p):
            text = disk(p)
            return change(text) if p == path else text
        try:
            check(read)
        except SystemExit as error:
            print(f"PASS rejects {label}: {str(error).splitlines()[-1].strip()}")
            return
        raise SystemExit(f"Self-test {label} was not rejected")
    v1, v3 = VARIANTS['tzdm-ao-1u'], VARIANTS['tzdm-ao-3u']
    expect('a BOM line dropped', v1['bom'], lambda t: '\n'.join(t.splitlines()[:-1]) + '\n')
    expect('a CPL row dropped', v3['cpl'], lambda t: '\n'.join(l for l in t.splitlines() if not l.startswith('R5,')) + '\n')
    expect('a CPL side flipped', v1['cpl'], lambda t: re.sub(r'^(C1,[^\n]*),Bottom,', r'\1,Top,', t, flags=re.M))
    expect('a wrong BOM LCSC code', v3['bom'], lambda t: t.replace('C13585', 'C99999', 1))
    expect('a stale fab manifest count', v1['manifest'], lambda t: t.replace('"bom_parts": 91', '"bom_parts": 90'))
    expect('an inventory placement removed', INVENTORY, lambda t: t.replace('"refdes": "R4"', '"refdes": "R4X"', 1))
    expect('a missing panel bore', v3['panel'], lambda t: t.replace('"Reference" "PJ2"', '"Reference" "HX2"'))


if __name__ == '__main__':
    if sys.argv[1:] == ['--self-test']:
        self_test()
    else:
        for line in check(disk):
            print('PASS ' + line)
