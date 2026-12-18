"""Online: snapshot JLCPCB/LCSC listings for every inventory line into observations.json.

Run from the repository root:  python3 verification/sourcing/fetch.py
Pages are saved under .circuit-cache/sources/sourcing/<date>/ (git-ignored); observations.json keeps only
the identity/stock fields read from them plus the SHA-256 of the inspected bytes. Listings are distributor
identity evidence only. A C-number is recorded only when the listing's model string equals the line MPN.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INV = ROOT / '.claude/skills/component-spec-audit/references/inventory.json'
OUT = Path(__file__).with_name('observations.json')
SEARCH = 'https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList'
# Extra search keywords for lines without a verified listing; the MPN itself is always searched.
EXTRA = {
    'line-aphhs1005qwf-d': ['APHHS1005QWF', 'APHHS1005QWF-D'],
    'line-bas16gw-qx': ['BAS16GW-Q', 'BAS16GW'],
    'line-wqp518ma': ['WQP-WQP518MA'],
}


def curl(args: list[str], dest: Path) -> bytes:
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['curl', '-fsSL', '-m', '60', '--max-redirs', '10', '-D', str(dest) + '.headers', '-o', str(dest), *args], check=True)
    time.sleep(1)
    return dest.read_bytes()


def objects(text: str, start: str):
    dec = json.JSONDecoder()
    for m in re.finditer(start, text):
        try:
            yield dec.raw_decode(text, m.start() if start.startswith(r'\{') else m.end() - 1)[0]
        except ValueError:
            continue


def jlcpcb(code: str, cache: Path) -> dict:
    url = f'https://jlcpcb.com/partdetail/{code}'
    raw = curl([url], cache / f'jlcpcb-{code}.html')
    text = raw.decode('utf-8', 'replace').replace('\\"', '"')
    rec: dict = {}
    for obj in objects(text, r'\{"component(?:Code|ModelEn)"'):
        if obj.get('componentCode') == code and 'componentLibraryType' in obj:
            for k, v in obj.items():
                if rec.get(k) in (None, '$undefined') and not isinstance(v, (dict, list)):
                    rec[k] = v
    return {'url': url, 'sha256': hashlib.sha256(raw).hexdigest(), 'model': rec.get('componentModelEn'),
            'brand': rec.get('componentBrandEn'), 'package': rec.get('componentSpecificationEn'),
            'library': rec.get('componentLibraryType'), 'preferred': rec.get('preferredComponentFlag') is True,
            'assembly_mode': rec.get('assemblyMode'), 'stock': rec.get('overseasStockCount')}


def lcsc(code: str, cache: Path) -> dict:
    url = f'https://www.lcsc.com/product-detail/{code}.html'
    raw = curl([url], cache / f'lcsc-{code}.html')
    text = raw.decode('utf-8', 'replace')
    title = re.search(r'<title[^>]*>([^<]*)</title>', text)
    obj = next((o for o in objects(text, r'"webData":\{') if o.get('productCode') == code), {})
    return {'url': url, 'sha256': hashlib.sha256(raw).hexdigest(), 'title': title.group(1).strip() if title else '',
            'model': obj.get('productModel'), 'brand': obj.get('brandNameEn'), 'package': obj.get('encapStandard'),
            'stock': obj.get('stockNumber'), 'pre_order': obj.get('isPreSale')}


def search(keyword: str, cache: Path) -> dict:
    body = json.dumps({'keyword': keyword, 'currentPage': 1, 'pageSize': 25})
    name = re.sub(r'[^A-Za-z0-9]+', '_', keyword)
    raw = curl(['-X', 'POST', '-H', 'Content-Type: application/json', '-d', body, SEARCH], cache / f'search-{name}.json')
    rows = ((json.loads(raw).get('data') or {}).get('componentPageInfo') or {}).get('list') or []
    return {'keyword': keyword, 'sha256': hashlib.sha256(raw).hexdigest(),
            'rows': [{'code': r.get('componentCode'), 'model': r.get('componentModelEn'), 'brand': r.get('componentBrandEn'),
                      'package': r.get('componentSpecificationEn'), 'library': r.get('componentLibraryType'),
                      'stock': r.get('stockCount')} for r in rows]}


def main() -> int:
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    cache = ROOT / '.circuit-cache/sources/sourcing' / now.date().isoformat()
    lines = json.loads(INV.read_text())['lines']
    obs = {'schema_version': 1, 'retrieved_utc': now.isoformat(), 'search_endpoint': SEARCH,
           'note': 'Distributor identity and dated stock observations only; not performance evidence, allocation or an order.',
           'lines': {}}
    for line in lines:
        if not line['placements']:
            continue
        entry: dict = {'mpn': line['mpn'], 'lcsc': line['lcsc']}
        if line['lcsc']:
            entry['jlcpcb'] = jlcpcb(line['lcsc'], cache)
            entry['lcsc_page'] = lcsc(line['lcsc'], cache)
            for side in ('jlcpcb', 'lcsc_page'):
                if entry[side]['model'] != line['mpn']:
                    raise SystemExit(f"{line['line_id']}: {side} model {entry[side]['model']!r} != MPN {line['mpn']!r}")
        else:
            entry['searches'] = [search(k, cache) for k in [line['mpn'], *EXTRA.get(line['line_id'], [])]]
        obs['lines'][line['line_id']] = entry
        print(line['line_id'], entry.get('jlcpcb', {}).get('stock', 'search'), flush=True)
    OUT.write_text(json.dumps(obs, indent=1, ensure_ascii=False) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
