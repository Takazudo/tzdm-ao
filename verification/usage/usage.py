#!/usr/bin/env python3
"""Cut, rebuild and check the AO usage-v1 exports (tzdm-central catalog contract 1.0.0).

Stage 1 (extract) reads only Git blobs of the pinned source revision and writes source.json plus
byte copies of the native BOM and CPL. Stage 2 (build) reads only those retained files and writes
bom.json (the exact source BOM projection) and usage-v1.json. transform.json binds the stages.

  python3 verification/usage/usage.py                 # regenerate every snapshot in place
  python3 verification/usage/usage.py --check         # regenerate in memory and compare byte for byte
  python3 verification/usage/usage.py --check --require-git   # exit 4 when a pinned commit is absent
  python3 verification/usage/usage.py --check --require-current   # exit 1 when no snapshot matches the current fab BOM/CPL

--check also reports CURRENT or BEHIND for each variant: whether the newest snapshot's retained native BOM and
CPL equal the working-tree fab files. BEHIND means the board changed after the last export; cut a new revision.

Each snapshot is pinned to one source commit. Exports are immutable once cut: a new board revision is a
new snapshot (new revision path, new commit), and the older snapshots stay byte-identical.

--check always rebuilds every snapshot from its retained files. It re-extracts from Git as well when
the snapshot's commit object is present. When it is absent (shallow clone) the snapshot is reported
NOT ATTESTED: the retained-file rebuild alone does not prove the export matches its source commit.
"""
import argparse
import csv
import hashlib
import io
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPOSITORY = 'Takazudo/tzdm-ao'
SCRIPT = 'verification/usage/usage.py'
INVENTORY = '.claude/skills/component-spec-audit/references/inventory.json'
SHEET = 'hardware/shared/ao.kicad_sch'
SYMBOLS = 'hardware/shared/lib/tzdm-ao.kicad_sym'
FOOTPRINTS = 'hardware/shared/lib/tzdm-ao.pretty'
BUNDLE_FILES = ('manifest.json', 'sources.json', 'facts.json', 'coverage.json', 'routing.json')

NATIVE = {
    'tzdm-ao-1u': dict(bom='hardware/tzdm-ao-1u/cad/fab/tzdm-ao-1u-bom.csv',
                       cpl='hardware/tzdm-ao-1u/cad/fab/tzdm-ao-1u-cpl.csv'),
    'tzdm-ao-3u': dict(bom='hardware/tzdm-ao-3u/cad/fab/tzdm-ao-3u-bom-jlcpcb.csv',
                       cpl='hardware/tzdm-ao-3u/cad/fab/tzdm-ao-3u-cpl-jlcpcb.csv'),
}

# One entry per source commit. The central contract pins the BOM URL and commit to a revision that precedes
# the export commit. board/revision follow each variant's recorded label. A snapshot whose transform.json was
# written by an earlier version of this script pins that version (sha256 and a commit holding the blob);
# script=None means the current file (for a new snapshot until it is committed; then pin it). Pinned snapshots are never re-cut. label, when set, is checked in the board file at the commit.
SNAPSHOTS = [
    # Merged board commit of both variants: 1U silk "rev A4" (cad/silk.py REVISION), 3U title
    # block and silk "A5-r1" on the "tzdm-ao-3u card" (cad/gen/gen_board.py REVISION).
    dict(commit='87fd1db394203742eb94a089134e1973b212f10a',
         script=dict(sha256='c64ce131d5cecc559254599cbc5e9d07a0ccfe79d798b851a3a1e728084df08b',
                     commit='8255ea568c6042fc542ed02286146db74ffbb822'),
         variants=[dict(variant='tzdm-ao-1u', board='main', revision='a4', population='default'),
                   dict(variant='tzdm-ao-3u', board='card', revision='a5-r1', population='default')]),
    # Revision-label commit after the A10 1U reroute (#30) and the LCSC additions (#29): 1U silk "rev A10",
    # 3U title block and silk "A5-r2" (same copper as A5-r1, changed LCSC fields and assembly BOM).
    dict(commit='8f7ac59d96e021e764a4136b7a5143e1267ed2dd',
         script=dict(sha256='7cd1cc31a7e6de560acf2900d98aea3069a6658d8fad48532b293660e22f0a2b',
                     commit='cab2bda5394a748e4bd5ad68ba9cab48525919fc'),
         variants=[dict(variant='tzdm-ao-1u', board='main', revision='a10', population='default',
                        label=('hardware/tzdm-ao-1u/cad/tzdm-ao-1u.kicad_pcb', '(gr_text "rev A10"')),
                   dict(variant='tzdm-ao-3u', board='card', revision='a5-r2', population='default',
                        label=('hardware/tzdm-ao-3u/cad/tzdm-ao-3u.kicad_pcb', '(rev "A5-r2")'))]),
    # A19 merge of the A18 layout (#40) and revision labels (#41, PR #51): 1U silk "rev A18", 3U title block and
    # silk "A18" (U1 beside the jacks, re-routed; fitted R7/R9, R15/R16, R28/R29, 1N4148W bridges, XL-1005UWC lamps).
    dict(commit='7c3a1df1e626075ba38f662a31588cefcc2e9bf5',
         script=dict(sha256='9faeec9c0a4b813dbcc3cf87a7a332852319a279881fae2f66e48593e7fbd8d4',
                     commit='b901c2b553c2fdae7edb80b4349ef6b8c02cb6e2'),
         variants=[dict(variant='tzdm-ao-1u', board='main', revision='a18', population='default',
                        label=('hardware/tzdm-ao-1u/cad/tzdm-ao-1u.kicad_pcb', '(gr_text "rev A18"')),
                   dict(variant='tzdm-ao-3u', board='card', revision='a18', population='default',
                        label=('hardware/tzdm-ao-3u/cad/tzdm-ao-3u.kicad_pcb', '(rev "A18")'))]),
    # A23 merge of the A22 integration (#57, PR #65): 1U silk "rev A22", 3U title block and silk "A22" (A20 soft-start
    # Q1/Q2 per rail, A21 fits CC0603KRX7R9BB104 and 1N4148W-7-F, 1U re-pack and re-route, 3U soft-start on the panel side).
    dict(commit='01bdb45ed586695bf8d2ffc18ae2e8621368980f',
         script=dict(sha256='2211bcf5e387d90f9bf8ba0c6d6958f24b7091ccb93b138961b7eb8f21541d8d',
                     commit='bd3eba732af4ecd7e783e4a319ea8b7a720f173f'),
         variants=[dict(variant='tzdm-ao-1u', board='main', revision='a22', population='default',
                        label=('hardware/tzdm-ao-1u/cad/tzdm-ao-1u.kicad_pcb', '(gr_text "rev A22"')),
                   dict(variant='tzdm-ao-3u', board='card', revision='a22', population='default',
                        label=('hardware/tzdm-ao-3u/cad/tzdm-ao-3u.kicad_pcb', '(rev "A22")'))]),
]


def snapshot_variants():
    for snap in SNAPSHOTS:
        for v in snap['variants']:
            yield snap, dict(v, commit=snap['commit'], **NATIVE[v['variant']])


def sha(data):
    return hashlib.sha256(data).hexdigest()


def dump(obj):
    return (json.dumps(obj, indent=2, ensure_ascii=False) + '\n').encode('utf-8')


def out_dir(v):
    return Path('hardware', v['variant'], 'usage', v['board'], v['revision'], v['population'])


def refkey(ref):
    m = re.fullmatch(r'([A-Z]+)(\d+)([A-Z]?)', ref)
    if not m:
        raise SystemExit(f'unexpected reference {ref!r}')
    return m.group(1), int(m.group(2)), m.group(3)


class Git:
    def __init__(self, commit):
        self.commit = commit
        self.read = {}

    def available(self, commit=None):
        return subprocess.run(['git', '-C', str(ROOT), 'cat-file', '-e', (commit or self.commit) + '^{commit}'],
                              capture_output=True).returncode == 0

    def blob(self, path):
        data = subprocess.run(['git', '-C', str(ROOT), 'show', f'{self.commit}:{path}'],
                              capture_output=True, check=True).stdout
        self.read[path] = sha(data)
        return data

    def json(self, path):
        return json.loads(self.blob(path))

    def date(self):
        return subprocess.run(['git', '-C', str(ROOT), 'show', '-s', '--format=%cs', self.commit],
                              capture_output=True, text=True, check=True).stdout.strip()


# Minimal S-expression reader for KiCad files: lists, bare atoms and quoted strings.
def sexpr(text):
    tokens = re.finditer(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+', text)
    stack = [[]]
    for t in tokens:
        s = t.group(0)
        if s == '(':
            stack.append([])
        elif s == ')':
            node = stack.pop()
            stack[-1].append(node)
        elif s.startswith('"'):
            stack[-1].append(('str', re.sub(r'\\(.)', r'\1', s[1:-1])))
        else:
            stack[-1].append(s)
    return stack[0]


def atom(x):
    return x[1] if isinstance(x, tuple) else x


def child(node, name):
    return [c for c in node if isinstance(c, list) and c and c[0] == name]


TOLERANCE_UNITS = {'pct': '%', 'mm': 'mm', 'ppm': 'ppm'}


def symbol_block(text, name):
    """Exact text of the top-level (symbol "name" ...) block of a .kicad_sym library."""
    m = re.search(r'\n(\s*)\(symbol "' + re.escape(name) + r'"\s', text)
    if not m:
        raise SystemExit(f'library symbol {name} missing')
    i, depth, in_str = m.start(1) + len(m.group(1)), 0, False
    j = i
    while j < len(text):
        ch = text[j]
        if in_str:
            if ch == '\\':
                j += 2
                continue
            if ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
            if depth == 0:
                return text[i:j + 1]
        j += 1
    raise SystemExit(f'unterminated symbol {name}')


def sheet_sites(text, project):
    """Placed symbols of the shared sheet for one project instance, keyed by reference."""
    sites = {}
    for node in sexpr(text)[0]:
        if not (isinstance(node, list) and node[0] == 'symbol' and child(node, 'lib_id')):
            continue
        props = {atom(p[1]): atom(p[2]) for p in child(node, 'property')}
        flags = {c[0]: c[1] for c in node if isinstance(c, list) and len(c) == 2 and c[0] in ('in_bom', 'dnp', 'on_board')}
        refs = [atom(r[1]) for inst in child(node, 'instances') for proj in child(inst, 'project')
                if atom(proj[1]) == project for path in child(proj, 'path') for r in child(path, 'reference')]
        if len(refs) != 1:
            raise SystemExit(f'{project}: symbol {props.get("Reference")} has {len(refs)} instance references')
        ref = refs[0]
        if ref.startswith('#'):
            continue
        site = dict(lib_id=atom(child(node, 'lib_id')[0][1]), footprint=props['Footprint'],
                    mpn=props.get('MPN', ''), manufacturer=props.get('Manufacturer', ''),
                    role=props.get('Role', ''), in_bom=flags['in_bom'] == 'yes', dnp=flags['dnp'] == 'yes')
        if ref in sites and sites[ref] != site:
            raise SystemExit(f'{project}: units of {ref} disagree')
        sites[ref] = site
    return sites


def fmt_value(value):
    if isinstance(value, dict):
        return ', '.join(f'{k}={v}' for k, v in value.items())
    return str(value)


def record_view(git, line, inventory_suppliers, commit_date):
    """Everything the export needs about one inventory line, from its owner bundle."""
    base = f'.claude/skills/{line["owner_skill"]}/'
    bundle = {f: git.json(base + f) for f in BUNDLE_FILES}
    recs = [r for r in bundle['manifest.json']['records'] if r['line_id'] == line['line_id']]
    if len(recs) != 1:
        raise SystemExit(f'{line["line_id"]}: {len(recs)} owner records')
    rec = recs[0]
    sources = {s['source_id']: s for s in bundle['sources.json']['sources']}
    src = [sources[i] for i in rec['source_ids']]
    facts = {f['fact_id']: f for f in bundle['facts.json']['facts']}
    passed = [facts[i] for i in rec['fact_ids'] if facts[i]['verdict'] == 'PASS - primary-source confirmed']

    def ratings():
        for cls in ('ABSOLUTE_MAXIMUM', 'RECOMMENDED_OPERATION'):
            rows = [f'{f["fact_id"]}: {fmt_value(f["value"])} {f["unit"]}' for f in passed if f['class'] == cls]
            if rows:
                return f'{cls}; ' + '; '.join(rows)
        return f'not stated in retained primary evidence ({line["owner_skill"]})'

    tol = [f'+/-{fmt_value(f["value"])} {f["unit"]} ({f["fact_id"]})'
           for f in passed if f['fact_id'].endswith(('-tolerance', '-tol'))]
    for f in passed:
        if isinstance(f['value'], dict):
            for key, val in f['value'].items():
                if key.startswith('tolerance'):
                    unit = TOLERANCE_UNITS.get(key.rsplit('_', 1)[-1], f['unit'])
                    tol.append(f'+/-{fmt_value(val)} {unit} ({f["fact_id"]}.{key})')
    tolerance = '; '.join(tol) \
        or f'not stated in retained primary evidence ({line["owner_skill"]})'
    primary = [s for s in src if s['authority_class'] == 'MANUFACTURER_PRIMARY' and s['availability'] == 'AVAILABLE']
    https = lambda u: u.startswith('https://') and ' ' not in u
    evidence = []
    for s in src:
        if s['availability'] == 'AVAILABLE' and https(s['authoritative_url']) and s['authoritative_url'] not in evidence:
            evidence.append(s['authoritative_url'])
    routes = [r for r in bundle['routing.json']['routes'] if r['record_id'] == rec['record_id']]
    aliases = sorted({a for r in routes for a in r['aliases'].get('mpn', []) if a != line['mpn']})
    supplier = dict(supplier='none recorded', orderCode='unassigned', sourcingDate=commit_date,
                    status='unverified', basis=f'no supplier in inventory line {line["line_id"]}; date of {git.commit[:7]}')
    codes = {line['lcsc']} - {''} | {s['order_code'] for s in inventory_suppliers if s['supplier'] == 'LCSC'}
    if len(codes) > 1:
        raise SystemExit(f'{line["line_id"]}: conflicting LCSC codes {sorted(codes)}')
    if codes:
        code = codes.pop()
        listing = [s for s in src if s['authority_class'] == 'DISTRIBUTOR_IDENTITY' and s['document_number'] == code]
        if len(listing) != 1:
            raise SystemExit(f'{line["line_id"]}: no single distributor listing for {code}')
        supplier = dict(supplier='LCSC', orderCode=code, sourcingDate=listing[0]['retrieval_date'],
                        status='verified' if listing[0]['availability'] == 'AVAILABLE' else 'unavailable',
                        basis=listing[0]['source_id'])
    view = dict(record_id=rec['record_id'], owner=line['owner_skill'], supplier=supplier)
    if line['identity_state'] == 'VERIFIED':
        if not primary or not evidence:
            raise SystemExit(f'{line["line_id"]}: verified identity without available primary source')
        ds = primary[0]
        view.update(aliases=aliases, ratings=ratings(), tolerance=tolerance, evidence=evidence,
                    datasheet=dict(url=ds['authoritative_url'], revision=f'{ds["document_number"]} {ds["revision"]}',
                                   date=ds['retrieval_date'], source_id=ds['source_id']))
    else:
        cov = [c for c in bundle['coverage.json']['coverage'] if c['record_id'] == rec['record_id'] and c['status'] == 'OPEN']
        missing = [s for s in src if s['availability'] != 'AVAILABLE' and https(s['authoritative_url'])]
        fallback = [s for s in src if s['availability'] == 'AVAILABLE' and https(s['authoritative_url'])
                    and s['authority_class'] != 'PROJECT_GENERATOR']
        pick = (missing or fallback)[0]
        view.update(source=pick['authoritative_url'], source_id=pick['source_id'],
                    reason=f'inventory identity_state {line["identity_state"]} ({line["line_id"]}, {line["owner_skill"]}); '
                           + '; '.join(f'OPEN {c["domain"]}: {c["reason"]}' for c in cov))
    return view


def extract(git, v):
    """Stage 1: Git blobs at the snapshot commit -> source.json and native byte copies."""
    git.read = {}
    bom_bytes, cpl_bytes = git.blob(v['bom']), git.blob(v['cpl'])
    if 'label' in v:
        path, text = v['label']
        if git.blob(path).decode('utf-8').count(text) != 1:
            raise SystemExit(f'{v["variant"]}: {path} at {git.commit[:7]} does not carry {text} once')
    inv = git.json(INVENTORY)
    sites = sheet_sites(git.blob(SHEET).decode('utf-8'), v['variant'])
    lib = git.blob(SYMBOLS).decode('utf-8')
    commit_date = git.date()
    by_ref = {}
    for line in inv['lines']:
        for p in line['placements']:
            if p['board'] == v['variant']:
                if p['refdes'] in by_ref:
                    raise SystemExit(f'{v["variant"]} {p["refdes"]}: two inventory lines')
                by_ref[p['refdes']] = (line, p)
    native = sorted((r for row in csv.DictReader(io.StringIO(bom_bytes.decode('utf-8')))
                     for r in row['Designator'].split(',')), key=refkey)
    side = {r['Designator']: r['Layer'].lower() for r in csv.DictReader(io.StringIO(cpl_bytes.decode('utf-8')))}
    bom_sites = sorted((r for r, s in sites.items() if s['in_bom']), key=refkey)
    if native != bom_sites or sorted(by_ref, key=refkey) != bom_sites or len(set(native)) != len(native):
        raise SystemExit(f'{v["variant"]}: native BOM, sheet and inventory reference sets differ')
    lines, symbols, footprints, out_sites = {}, {}, {}, []
    for ref in bom_sites:
        line, place = by_ref[ref]
        site = sites[ref]
        if (site['mpn'], site['manufacturer']) != (line['mpn'], line['manufacturer']):
            raise SystemExit(f'{v["variant"]} {ref}: sheet identity differs from inventory')
        lib_name = site['lib_id'].split(':', 1)[1]
        fp_name = site['footprint'].split(':', 1)[1]
        if site['lib_id'] not in symbols:
            symbols[site['lib_id']] = sha(symbol_block(lib, lib_name).encode('utf-8'))
        if site['footprint'] not in footprints:
            mod = git.blob(f'{FOOTPRINTS}/{fp_name}.kicad_mod').decode('utf-8')
            attr = re.search(r'\(attr ([a-z_]+)', mod).group(1)
            footprints[site['footprint']] = dict(sha256=sha(mod.encode('utf-8')), attr=attr)
        lid = line['line_id']
        if lid not in lines:
            lines[lid] = dict(manufacturer=line['manufacturer'], mpn=line['mpn'], package=line['package'],
                              identity_state=line['identity_state'], function=line['function'],
                              symbol=site['lib_id'], footprint=site['footprint'],
                              **record_view(git, line, line.get('suppliers', []), commit_date))
        if (lines[lid]['symbol'], lines[lid]['footprint']) != (site['lib_id'], site['footprint']):
            raise SystemExit(f'{lid}: placements use different symbols or footprints')
        out_sites.append(dict(refdes=ref, line_id=lid, role=site['role'], side=side[ref],
                              dnp=bool(place['dnp'] or line['dnp'] or site['dnp'])))
    source = dict(
        note='Extracted by verification/usage/usage.py from Git blobs of the pinned commit; input of the build stage.',
        repository=REPOSITORY, commit=git.commit, commit_date=commit_date,
        variant=v['variant'], board=v['board'], revision=v['revision'], population=v['population'],
        native=dict(bom=dict(path=v['bom'], sha256=sha(bom_bytes)), cpl=dict(path=v['cpl'], sha256=sha(cpl_bytes))),
        inputs=[dict(path=p, sha256=h) for p, h in sorted(git.read.items())],
        symbols=[dict(name=k, sha256=h) for k, h in sorted(symbols.items())],
        footprints=[dict(name=k, **d) for k, d in sorted(footprints.items())],
        lines=dict(sorted(lines.items())), sites=out_sites)
    return {'source.json': dump(source),
            'native/' + Path(v['bom']).name: bom_bytes,
            'native/' + Path(v['cpl']).name: cpl_bytes}


def build(files, v, script_sha):
    """Stage 2: source.json + native copies -> bom.json and usage-v1.json."""
    src = json.loads(files['source.json'])
    bom_bytes = files['native/' + Path(v['bom']).name]
    cpl_bytes = files['native/' + Path(v['cpl']).name]
    if sha(bom_bytes) != src['native']['bom']['sha256'] or sha(cpl_bytes) != src['native']['cpl']['sha256']:
        raise SystemExit(f'{v["variant"]}: retained native file differs from source.json')
    sym = {s['name']: s['sha256'] for s in src['symbols']}
    fps = {f['name']: f for f in src['footprints']}
    rows, placements, parts, unresolved = [], [], {}, {}
    for s in src['sites']:
        line = src['lines'][s['line_id']]
        pid = s['line_id'].removeprefix('line-')
        resolved = line['identity_state'] == 'VERIFIED'
        rows.append(dict(refdes=s['refdes'], manufacturer=line['manufacturer'] if resolved else None,
                         mpn=line['mpn'] if resolved else None, package=line['package'] if resolved else None,
                         dnp=s['dnp']))
        if resolved:
            parts[pid] = dict(id=pid, manufacturer=line['manufacturer'], mpn=line['mpn'], package=line['package'],
                              aliases=line['aliases'], normalizedValue=line['function'], ratings=line['ratings'],
                              tolerance=line['tolerance'],
                              datasheet={k: line['datasheet'][k] for k in ('url', 'revision', 'date')},
                              symbol=dict(name=line['symbol'], sha256=sym[line['symbol']]),
                              footprint=dict(name=line['footprint'], sha256=fps[line['footprint']]['sha256']),
                              evidence=line['evidence'])
        else:
            unresolved[pid] = dict(id=pid, source=line['source'], reason=line['reason'])
        sup = line['supplier']
        placements.append(dict(
            refdes=s['refdes'], part=pid, role=s['role'], quantity=1, dnp=s['dnp'], side=s['side'],
            assembly='machine' if fps[line['footprint']]['attr'] == 'smd' else 'hand',
            supplier=sup['supplier'], orderCode=sup['orderCode'], sourcingDate=sup['sourcingDate'],
            status=sup['status'], substitution='held', alternates=[], assembled=[], bench=[]))
    bom = dump(rows)
    export = dict(version='1.0.0', repository=src['repository'], variant=src['variant'], board=src['board'],
                  revision=src['revision'], population=src['population'], commit=src['commit'],
                  bom=dict(url=f'https://github.com/{src["repository"]}/blob/{src["commit"]}/{src["native"]["bom"]["path"]}',
                           sha256=sha(bom)),
                  parts=sorted(parts.values(), key=lambda p: p['id']),
                  unresolved=sorted(unresolved.values(), key=lambda p: p['id']),
                  placements=placements)
    out = {'bom.json': bom, 'usage-v1.json': dump(export)}
    proof = dict(
        note='Transformation proof: stage 1 reads the Git blobs listed in source.json at the commit; stage 2 '
             'reads only the retained files below. Rerun: python3 verification/usage/usage.py --check',
        script=dict(path=SCRIPT, sha256=script_sha),
        commit=src['commit'],
        retained={k: sha(files[k]) for k in sorted(files) if k == 'source.json' or k.startswith('native/')},
        outputs={k: sha(out[k]) for k in sorted(out)},
        counts=dict(placements=len(placements), dnp=sum(r['dnp'] for r in rows), parts=len(parts),
                    unresolved=len(unresolved), unresolved_sites=sum(r['mpn'] is None for r in rows)),
        projection='rows in refdes order; refdes from native BOM Designator, identity (manufacturer, mpn, '
                   'package) from the inventory line placing that refdes when identity_state is VERIFIED, '
                   'else null; dnp from inventory placement, inventory line and sheet dnp flag')
    out['transform.json'] = dump(proof)
    return out



def script_sha(snap, git):
    """Hash written into transform.json: the current script, or the pinned earlier version."""
    if snap['script'] is None:
        return sha((ROOT / SCRIPT).read_bytes()), 'current script'
    pin = snap['script']
    if not git.available(pin['commit']):
        return pin['sha256'], f'pinned script {pin["sha256"][:12]} (commit {pin["commit"][:7]} absent, NOT ATTESTED)'
    blob = subprocess.run(['git', '-C', str(ROOT), 'show', f'{pin["commit"]}:{SCRIPT}'],
                          capture_output=True, check=True).stdout
    if sha(blob) != pin['sha256']:
        raise SystemExit(f'{SCRIPT} at {pin["commit"][:7]} is not the pinned {pin["sha256"][:12]}')
    return pin['sha256'], f'pinned script {pin["sha256"][:12]} = {SCRIPT} at {pin["commit"][:7]}'


def generate_one(git, v, script):
    files = extract(git, v)
    files.update(build(files, v, script))
    return files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--require-git', action='store_true', help='exit 4 when a pinned commit is absent')
    ap.add_argument('--require-current', action='store_true', help='exit 1 when the newest snapshot predates the fab BOM/CPL')
    args = ap.parse_args()
    if not args.check:
        for snap, v in snapshot_variants():
            if snap['script'] is not None:   # cut by a pinned earlier script: immutable, never re-cut by this code
                print(f'kept {out_dir(v)} @ {snap["commit"][:7]} (pinned script {snap["script"]["commit"][:7]}; not re-cut)')
                continue
            git = Git(snap['commit'])
            if not git.available():
                raise SystemExit(f'commit {snap["commit"]} not in object store')
            files = generate_one(git, v, script_sha(snap, git)[0])
            for name, data in files.items():
                p = ROOT / out_dir(v) / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
            print(f'wrote {out_dir(v)} @ {snap["commit"][:7]}: export {sha(files["usage-v1.json"])} '
                  f'bom {sha(files["bom.json"])}')
        return
    bad, absent = [], []
    for snap, v in snapshot_variants():
        git = Git(snap['commit'])
        script, script_note = script_sha(snap, git)
        d = ROOT / out_dir(v)
        names = [p.relative_to(d).as_posix() for p in d.rglob('*')
                 if p.is_file() and p.name not in ('README.md', 'reconciliation.json')]
        committed = {n: (d / n).read_bytes() for n in names}
        retained = {k: committed[k] for k in committed if k == 'source.json' or k.startswith('native/')}
        if 'source.json' not in retained:
            bad.append(f'{out_dir(v)} (snapshot missing)')
            print(f'MISSING {out_dir(v)}')
            continue
        expect = dict(retained)
        expect.update(build(retained, v, script))
        full = git.available()
        if full:
            expect.update(extract(git, v))
            expect.update(build(expect, v, script))
        else:
            absent.append(snap['commit'])
        drift = [n for n in sorted(set(expect) | set(committed)) if expect.get(n) != committed.get(n)]
        bad += [f'{out_dir(v)}/{n}' for n in drift]
        tier = f'retained files and Git blobs at {snap["commit"][:7]}' if full else \
            f'retained files only; NOT ATTESTED: commit {snap["commit"][:7]} absent (shallow clone?), Git re-extraction skipped'
        print(f'{"DRIFT" if drift else "match"} {out_dir(v)}: {tier}; {script_note}')
    behind = []
    for variant, native in NATIVE.items():
        latest = [v for _, v in snapshot_variants() if v['variant'] == variant][-1]
        d = ROOT / out_dir(latest)
        same = all((d / 'native' / Path(native[k]).name).read_bytes() == (ROOT / native[k]).read_bytes() for k in ('bom', 'cpl'))
        if not same:
            behind.append(variant)
        print(f'{"CURRENT" if same else "BEHIND"} {variant}: newest snapshot {latest["board"]}/{latest["revision"]} @ '
              f'{latest["commit"][:7]} {"matches" if same else "does not match"} the working-tree fab BOM/CPL')
    if bad:
        print('usage export drift:', *bad, sep='\n  ')
        sys.exit(1)
    if behind and args.require_current:
        print(f'usage exports are behind the current board for {", ".join(behind)}; cut a new revision snapshot')
        sys.exit(1)
    if absent:
        print(f'usage exports match their retained files, but {len(set(absent))} pinned commit(s) are absent: '
              'a skip is not attestation; fetch full history to attest')
        sys.exit(4 if args.require_git else 0)
    print(f'usage exports match ({len(list(snapshot_variants()))} snapshots, all attested against Git)')


if __name__ == '__main__':
    main()
