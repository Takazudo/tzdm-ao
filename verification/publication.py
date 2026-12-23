"""Read-only release surface check, including hydration, search, and LLM outputs."""
from html.parser import HTMLParser
from pathlib import Path
import hashlib
import json
import re
import shutil
import sys
import tempfile

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.canonical = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            if attrs['id'] in self.ids:
                sys.exit(f"Duplicate id {attrs['id']} in {path}")
            self.ids.add(attrs['id'])
        if tag == 'link' and attrs.get('rel') == 'canonical':
            self.canonical = attrs['href']

icons = {'favicon.svg','favicon.ico','favicon-16x16.png','favicon-32x32.png'}
panel_images = {f'img/{variant}/panel.svg': Path(f'hardware/{variant}/cad/drawings/panel-front.svg') for variant in ('tzdm-ao-1u', 'tzdm-ao-3u')}
site_images = {'img/social-card.png', *panel_images}
routes = """project project/next-actions project/how-we-work project/tzdm-ao-1u
project/tzdm-ao-3u project/tzdm-ao-1u/bom project/tzdm-ao-3u/bom architecture architecture/overview research research/a3-passive-selection research/a14-sourcing-cost research/a16-candidate-mechanics research/a21-part-identities
decisions verification verification/j4-power-connector verification/bench-procedures components components/catalog components/records components/integration""".split()
# Exact generated record routes: one per selected record, and the catalog must be populated.
selection = json.loads(Path('circuit/publication/selection.json').read_text())
records = sorted(p.name for p in Path('doc/src/content/docs/components/records').iterdir() if p.is_dir())
if not records or len(records) != selection['expect']['records'] or len(records) != len(selection['recordIds']):
    sys.exit(f"Record pages {len(records)} disagree with selection {selection['expect']['records']}")
routes += [f'components/records/{slug}' for slug in records]
VIEWERS = json.loads(Path('circuit/publication/viewers.json').read_text())

def sha256(data):
    return hashlib.sha256(data).hexdigest()

def viewer_files():
    """Exact viewer publication: path -> expected sha256 (None for built code and pages)."""
    files = {f'viewer/{name}': None for name in ('boot.js', 'scene.js', 'viewer.css', 'THREE-LICENSE.txt')}
    approved = {}
    for variant in VIEWERS['variants']:
        files[variant['route'] + 'index.html'] = None
        refs = set()
        for model in variant['models']:
            for item in model['files']:
                files[item['publish']] = item['sha256']
                refs.add(item['publish'].rsplit('/', 1)[1])
                refs.update(path.rsplit('/', 1)[1] for path in item['sources'].values())
        for render in variant['renders']:
            files[render['publish']] = render['sha256']
        approved[variant['route'] + 'index.html'] = sorted(refs, key=len, reverse=True)
    return files, approved

def check_viewer_sources():
    """Published models must stay byte-identical to the merged GLBs and agree with their fab manifests."""
    for variant in VIEWERS['variants']:
        for model in variant['models']:
            for item in model['files']:
                manifest = json.loads(Path(item.get('manifest', variant['manifest'])).read_text())
                data = Path(item['source']).read_bytes()
                entry = manifest
                for key in item['entry']:
                    entry = entry[key]
                if not sha256(data) == item['sha256'] == entry[item['fields']['sha256']]:
                    sys.exit(f"Viewer model {item['source']} disagrees with its pin or manifest")
                for field, source in item['sources'].items():
                    if sha256(Path(source).read_bytes()) != entry[field]:
                        sys.exit(f"Stale viewer model {item['source']}: {source} changed after export")

def check(root=Path('doc/dist'), public=Path('doc/public')):
    global path
    viewer, approved = viewer_files()
    assets = json.loads(Path('circuit/publication/assets.json').read_text())['assets']
    if {a['path'] for a in assets} != {'favicon.svg'} | site_images | {p for p in viewer if p.endswith('.glb')}:
        sys.exit("circuit/publication/assets.json disagrees with the viewer model allowlist")
    check_viewer_sources()
    published = icons | site_images | set(viewer)
    expected = icons | site_images | set(viewer) | {'404.html','index.html','__zfb/routes.json','llms.txt','llms-full.txt',
                        'search-index.json','robots.txt','theme-packs/index.json',
                        'theme-packs/graphite/meta.json','theme-packs/graphite/pack.css'}
    expected.update(f'docs/{route}/index.html' for route in routes)
    for folder in [public, root]:
        missing_public = set(published)
        for path in folder.rglob('*'):
            if path.is_symlink():
                sys.exit(f"Link in {folder}")
            if path.is_dir():
                continue
            name = path.relative_to(folder).as_posix()
            data = path.read_bytes()
            if name in panel_images and data != panel_images[name].read_bytes():
                sys.exit(f"{name} differs from {panel_images[name]}")
            if name in viewer and viewer[name] and sha256(data) != viewer[name]:
                sys.exit(f"Viewer asset {name} hash differs from circuit/publication/viewers.json")
            if folder != root:
                if name not in published or data != (root/name).read_bytes():
                    sys.exit(f"Unexpected public asset {name}")
                missing_public.discard(name)
                continue
            if name in expected:
                expected.remove(name)
            elif not re.fullmatch(r'assets/(islands[-.\w]*|styles)-[a-z0-9]{8}\.(js|mjs|wasm|css)',name):
                sys.exit(f"Unexpected output {name}")
            if re.search(rb'AO_PRIVATE_CANARY|/workspace/|/Users/|/home/(?!runner/\.cargo/)|ghp_[a-zA-Z0-9]{30}|PRIVATE KEY|Each record page links',data):
                sys.exit(f"Denied bytes in {name}")
            text = data
            for ref in approved.get(name, ()):
                text = text.replace(ref.encode(), b'')
            if path.suffix in {'.html','.json','.txt'} and re.search(rb'/docs/claude/|/files/|\.kicad_pcb|\.glb\b|@[\w.-]+\.(?:com|dev)\b',text):
                sys.exit(f"Unpublished resource in {name}")
            if name.endswith('index.html'):
                page = Page()
                page.feed(data.decode())
                if page.canonical != 'https://tzdm-ao.zudolab.dev/'+name.removesuffix('index.html'):
                    sys.exit(f"Invalid canonical {name}")
        if folder != root and missing_public:
            sys.exit(f"Missing public viewer assets {sorted(missing_public)}")
    if expected:
        sys.exit(f"Missing {expected}")

def self_test():
    """Negative tests: each mutation of a scratch copy of the built site must be rejected."""
    def expect(label, pattern, mutate):
        with tempfile.TemporaryDirectory(prefix='ao-publication-') as tmp:
            root, public = Path(tmp)/'dist', Path(tmp)/'public'
            shutil.copytree('doc/dist', root)
            shutil.copytree('doc/public', public)
            mutate(root, public)
            try:
                check(root, public)
            except SystemExit as error:
                if re.search(pattern, str(error)):
                    print(f"PASS rejects {label}: {error}")
                    return
                sys.exit(f"Self-test {label} failed for the wrong reason: {error}")
            sys.exit(f"Self-test {label} was not rejected")
    viewer, _ = viewer_files()
    glb = next(p for p in viewer if p.endswith('.glb'))
    def tamper(root, public):
        for folder in (root, public):
            data = bytearray((folder/glb).read_bytes()); data[-1] ^= 1; (folder/glb).write_bytes(bytes(data))
    def stray_public(root, public):
        (public/'viewer/stray.glb').write_bytes(b'glTF')
        (root/'viewer/stray.glb').write_bytes(b'glTF')
    def stray_output(root, public):
        (root/'viewer/stray.glb').write_bytes(b'glTF')
    def stray_ref(root, public):
        name = VIEWERS['variants'][0]['route'] + 'index.html'
        for folder in (root, public):
            (folder/name).write_bytes((folder/name).read_bytes().replace(b'</main>', b'<a href="other.glb">x</a></main>'))
    def page_ref(root, public):
        page = root/'docs/project/tzdm-ao-1u/index.html'
        page.write_bytes(page.read_bytes().replace(b'</article>', b'tzdm-ao-1u-board.glb</article>'))
    def missing(root, public):
        (public/glb).unlink(); (root/glb).unlink()
    expect('a tampered published model', r'hash differs', tamper)
    expect('an unlisted public model', r'Unexpected public asset viewer/stray\.glb', stray_public)
    expect('an unlisted built model', r'Unexpected output viewer/stray\.glb', stray_output)
    expect('an unapproved model reference in a viewer page', r'Unpublished resource', stray_ref)
    expect('a model reference outside the viewer pages', r'Unpublished resource in docs/project/tzdm-ao-1u/', page_ref)
    expect('a missing viewer model', r'Missing', missing)

if __name__ == '__main__':
    if sys.argv[1:] == ['--self-test']:
        self_test()
    else:
        check()
        print("Checked all assets, viewer models, canonical routes, IDs and denied bytes")
