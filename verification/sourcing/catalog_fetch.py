"""Online: dated JLCPCB catalogue and assembly-fee snapshot for the A14 cost study.

Run from the repository root:  python3 verification/sourcing/catalog_fetch.py
Writes verification/sourcing/catalog.json. Raw responses go to .circuit-cache/sources/a14/<date>/
(git-ignored); catalog.json keeps the parsed fields plus the SHA-256 of every inspected response.

Read-only public requests only: the JLCPCB parts-search endpoint already used by fetch.py and the
public "PCB Assembly Cost" help article. No cart, quote, upload or order endpoint is touched.
A catalogue row is distributor identity, dated stock and list price; it is not performance evidence,
an allocation or a quotation.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INV = ROOT / '.claude/skills/component-spec-audit/references/inventory.json'
OUT = Path(__file__).with_name('catalog.json')
SEARCH = 'https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList'
FEES_URL = 'https://jlcpcb.com/help/article/40-pcb-assembly-price'
CAPS_URL = 'https://jlcpcb.com/capabilities/pcb-assembly-capabilities'
# Manufacturer lifecycle status read from the public TI product folder (meta "status").
TI_PRODUCTS = ['OPA4197', 'OPA4991', 'TMUX7412F', 'REF5050', 'LM393B']
# Candidate searches for the A14 investigations. Keywords only; nothing here is adopted.
CANDIDATE_KEYWORDS = [
    # 1 indicator bridge diodes (SOD-123 land kept)
    'BAS16GWX', 'BAS16GW', '1N4148W', '1N4148WS', 'BAS316',
    # 2 white 0402 lamps
    'XL-1005UWC', 'APHHS1005QWF',
    # 3 precision 100k networks and discrete precision resistors
    'ACASA1003', 'ACASN1003', 'MORNTA1003QT5', 'RM2012B-104/104-NWXL10', 'LT5400',
    'RT0603BRD07100KL', 'RT0603BRB07100KL', 'RT0603WRD07100KL', 'RT0603WRB07100KL', 'RT0603WRC07100KL',
    # 4 fusible series element and fuse-plus-resistor alternative
    'FRC32C2B', 'fuse resistor', '0466.250NRHF', '0466.500NRHF', 'RC1206FR-072R2L',
    # 5 panel potentiometer
    'PTV09A-4020U-B103', 'PTV09A-4025F-B103', 'PTV09A-4015F-B103', 'PTV09A-4030F-B103', 'RK09K1110',
    # 6 3.5 mm jack
    'WQP-WQP518MA', 'PJ398SM', 'PJ398',
    # 7 output isolation resistor
    'AC1210FR-07499RL', 'FRC1210F4990TS', '1210W2F4990T5E',
    # 8 bypass and other Basic-library passives
    'CC0603KRX7R9BB104', 'CL10B104KB8NNNC', '0603CG100J500NT', '0603CG220J500NT', '0603CG102J500NT',
    '0603WAF1003T5E', '0603WAF1002T5E', '0603WAF1001T5E', '0603WAF1005T5E', '0603WAF1004T5E', '0603WAF1000T5E',
    '0603WAF4701T5E', '0603WAF2212T5E', 'SS14',
    # op-amp study
    'OPA4197IDR', 'OPA4991IPWR', 'OPA4991IDR',
]


def curl(args: list[str], dest: Path) -> bytes:
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(4):
        r = subprocess.run(['curl', '-fsSL', '-m', '60', '--max-redirs', '10', '-o', str(dest), *args])
        if r.returncode == 0:
            time.sleep(1)
            return dest.read_bytes()
        time.sleep(2 ** attempt)
    raise SystemExit(f'catalog_fetch: {args[-1]} failed')


def row(r: dict) -> dict:
    tiers = sorted((t['startNumber'], t['endNumber'], t['productPrice']) for t in (r.get('componentPrices') or []))
    return {'code': r.get('componentCode'), 'model': r.get('componentModelEn'), 'brand': r.get('componentBrandEn'),
            'package': r.get('componentSpecificationEn'), 'library': r.get('componentLibraryType'),
            'preferred': r.get('preferredComponentFlag') is True, 'stock': r.get('stockCount'),
            'min_purchase': r.get('minPurchaseNum'), 'loss_number': r.get('lossNumber'),
            'least_patch': r.get('leastPatchNumber'), 'reel': r.get('encapsulationNumber'),
            'describe': r.get('describe') or r.get('erpComponentName'), 'type': r.get('componentTypeEn'),
            'datasheet': r.get('dataManualUrl') or r.get('dataManualOfficialLink'),
            'tiers_usd': [list(t) for t in tiers]}


def search(keyword: str, cache: Path) -> dict:
    body = json.dumps({'keyword': keyword, 'currentPage': 1, 'pageSize': 25})
    name = re.sub(r'[^A-Za-z0-9]+', '_', keyword)
    raw = curl(['-X', 'POST', '-H', 'Content-Type: application/json', '-d', body, SEARCH], cache / f'search-{name}.json')
    rows = ((json.loads(raw).get('data') or {}).get('componentPageInfo') or {}).get('list') or []
    return {'keyword': keyword, 'sha256': hashlib.sha256(raw).hexdigest(), 'rows': [row(r) for r in rows]}


def table(page: str) -> list[list[str]]:
    out = []
    for tb in re.findall(r'<table.*?</table>', page, flags=re.S):
        for tr in re.findall(r'<tr.*?</tr>', tb, flags=re.S):
            cells = [html.unescape(re.sub(r'<(?!br)[^>]+>', '', c)).replace('<br>', ' / ').strip()
                     for c in re.findall(r'<t[dh].*?</t[dh]>', tr, flags=re.S)]
            out.append([re.sub(r'\s+', ' ', c) for c in cells])
        break
    return out


def fees(cache: Path) -> dict:
    raw = curl([FEES_URL], cache / 'jlcpcb-pcb-assembly-price.html')
    page = raw.decode('utf-8', 'replace')
    upd = re.search(r'Last updated on ([A-Z][a-z]{2} \d{1,2}, \d{4})', page)
    rows = table(page)
    if not rows or rows[0][:3] != ['Fee Item', 'Economic PCBA', 'Standard PCBA']:
        raise SystemExit('catalog_fetch: assembly fee table layout changed; inspect the page')
    caps_raw = curl([CAPS_URL], cache / 'jlcpcb-pcb-assembly-capabilities.html')
    caps = html.unescape(re.sub(r'<[^>]+>', '|', re.sub(r'<script.*?</script>', '', caps_raw.decode('utf-8', 'replace'), flags=re.S)))
    caps = re.sub(r'(\s*\|\s*)+', '|', caps)
    want = {}
    for key in ('Assembly Types', 'PCB Layer', 'Thickness', 'Single PCB Size:', 'PCB Panel Size:', 'Order Volume', 'Edge Rails', 'Fiducials', 'Minimum Package'):
        m = re.search(r'\|' + re.escape(key) + r'\|([^|]*)\|([^|]*)\|', caps)
        if m:
            want[key] = {'economic': m.group(1), 'standard': m.group(2)}
    sizes = re.findall(r'Single PCB Size:\|([^|]*)\|PCB Panel Size:\|([^|]*)\|', caps)
    if len(sizes) >= 2:
        want['Single PCB Size:'] = {'economic': sizes[0][0], 'standard': sizes[1][0]}
        want['PCB Panel Size:'] = {'economic': sizes[0][1], 'standard': sizes[1][1]}
    return {'fees': {'url': FEES_URL, 'sha256': hashlib.sha256(raw).hexdigest(), 'last_updated': upd.group(1) if upd else None,
                     'table': rows},
            'capabilities': {'url': CAPS_URL, 'sha256': hashlib.sha256(caps_raw).hexdigest(), 'rows': want}}


def lifecycle(cache: Path) -> dict:
    out = {}
    for p in TI_PRODUCTS:
        url = f'https://www.ti.com/product/{p}'
        raw = curl(['-A', 'Mozilla/5.0', url], cache / f'ti-{p}.html')
        m = re.search(r'"status" content="([A-Z ]+)"', raw.decode('utf-8', 'replace'))
        out[p] = {'url': url, 'sha256': hashlib.sha256(raw).hexdigest(), 'status': m.group(1) if m else None}
    return out


def main() -> int:
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    cache = ROOT / '.circuit-cache/sources/a14' / now.date().isoformat()
    lines = [ln for ln in json.loads(INV.read_text())['lines'] if ln['placements']]
    keywords = list(dict.fromkeys([ln['mpn'] for ln in lines] + CANDIDATE_KEYWORDS))
    out = {'schema_version': 1, 'retrieved_utc': now.isoformat(), 'search_endpoint': SEARCH,
           'note': 'Dated public catalogue rows and published assembly fees; not performance evidence, allocation, quotation or order.',
           **fees(cache), 'lifecycle': lifecycle(cache), 'searches': {}}
    for k in keywords:
        out['searches'][k] = search(k, cache)
        print(k, len(out['searches'][k]['rows']), flush=True)
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
