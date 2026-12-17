"""Read-only release surface check, including hydration, search, and LLM outputs."""
from html.parser import HTMLParser
from pathlib import Path
import json
import re
import sys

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

root = Path('doc/dist')
icons = {'favicon.svg','favicon.ico','favicon-16x16.png','favicon-32x32.png'}
routes = """project project/next-actions project/how-we-work project/tzdm-ao-1u
project/tzdm-ao-3u project/tzdm-ao-1u/bom project/tzdm-ao-3u/bom architecture architecture/overview research research/a3-passive-selection
decisions verification components components/catalog components/records components/integration""".split()
# Exact generated record routes: one per selected record, and the catalog must be populated.
selection = json.loads(Path('circuit/publication/selection.json').read_text())
records = sorted(p.name for p in Path('doc/src/content/docs/components/records').iterdir() if p.is_dir())
if not records or len(records) != selection['expect']['records'] or len(records) != len(selection['recordIds']):
    sys.exit(f"Record pages {len(records)} disagree with selection {selection['expect']['records']}")
routes += [f'components/records/{slug}' for slug in records]
expected = icons | {'404.html','index.html','__zfb/routes.json','llms.txt','llms-full.txt',
                    'search-index.json','robots.txt','theme-packs/index.json',
                    'theme-packs/graphite/meta.json','theme-packs/graphite/pack.css'}
expected.update(f'docs/{route}/index.html' for route in routes)
for folder in [Path('doc/public'),root]:
    for path in folder.rglob('*'):
        if path.is_symlink():
            sys.exit(f"Link in {folder}")
        if path.is_dir():
            continue
        name = path.relative_to(folder).as_posix()
        if folder != root:
            if name not in icons or path.read_bytes() != (root/name).read_bytes():
                sys.exit(f"Unexpected public asset {name}")
            continue
        if name in expected:
            expected.remove(name)
        elif not re.fullmatch(r'assets/(islands[-.\w]*|styles)-[a-z0-9]{8}\.(js|mjs|wasm|css)',name):
            sys.exit(f"Unexpected output {name}")
        data = path.read_bytes()
        if re.search(rb'AO_PRIVATE_CANARY|/workspace/|/Users/|/home/(?!runner/\.cargo/)|ghp_[a-zA-Z0-9]{30}|PRIVATE KEY|Each record page links',data):
            sys.exit(f"Denied bytes in {name}")
        if path.suffix in {'.html','.json','.txt'} and re.search(rb'/docs/claude/|/files/|\.kicad_pcb|\.glb\b|@[\w.-]+\.(?:com|dev)\b',data):
            sys.exit(f"Unpublished resource in {name}")
        if name.endswith('index.html'):
            page = Page()
            page.feed(data.decode())
            if page.canonical != 'https://tzdm-ao.zudolab.dev/'+name.removesuffix('index.html'):
                sys.exit(f"Invalid canonical {name}")
if expected:
    sys.exit(f"Missing {expected}")
print("Checked all assets, canonical routes, IDs and denied bytes")
