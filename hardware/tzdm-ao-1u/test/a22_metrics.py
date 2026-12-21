"""A22 1U before/after metrics: bypass paths (hardware/shared/test/routed_paths.py) and routed copper
(measure_routing.py), on two board files, written as JSON and as the Markdown table in routing-attempts.md.

Run from the repository root with KiCad's Python:

    /usr/bin/python3 hardware/tzdm-ao-1u/test/a22_metrics.py BEFORE.kicad_pcb AFTER.kicad_pcb \
        --json hardware/tzdm-ao-1u/test/a22-metrics.json [--md OUT.md]

BEFORE is the A18 board (integration branch edd48e0), AFTER the A22 board.
"""
from pathlib import Path
import argparse
import json
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / 'hardware/shared/test'))
import measure_routing  # noqa: E402
import routed_paths  # noqa: E402

NETS = ['/AO/REF_OUT', '/AO/ATTEN_SJ', '/AO/INV_SJ', '/AO/SUM_SJ', '/AO/CV_PROT', '/AO/IN_PROT', '/AO/OUT_SENSE',
        '/AO/OUT_FB', '/AO/OUT_TIP', '/AO/OUT_DRV']


def one(pcb):
    paths = routed_paths.measure(Path(pcb))
    m = measure_routing.measure(str(pcb), with_drc=True)
    return {
        'decouplers': [{k: r[k] for k in ('cap', 'ic_pin', 'routed_mm', 'vias', 'straight_mm')} for r in paths['decouplers']],
        'c3_u6_2': {k: paths['extra'][0][k] for k in ('routed_mm', 'vias', 'straight_mm')} if paths['extra'] else None,
        'summary': paths['summary'],
        'nets': {n.split('/')[-1]: {'length_mm': m['critical_nets'][n]['length_mm'], 'vias': m['critical_nets'][n]['vias']}
                 for n in NETS},
        'tight_agnd_fraction': m['return_reference']['all_signal']['tight_agnd_fraction'],
        'plane': {k: m['planes']['In2.Cu'][k] for k in ('agnd_pieces', 'agnd_fraction', 'track_mm')},  # a18/a22 plane
        'copper': {k: m['totals'][k] for k in ('length_mm', 'vias')},
        'drc': m['drc'],
    }


def table(b, a):
    def cell(r):
        if r is None or r['routed_mm'] is None:
            return 'not on tracks'
        return f"{r['routed_mm']}" + (f" ({r['vias']} via{'s' if r['vias'] != 1 else ''})" if r['vias'] else '')
    rows = ['| Metric | A18 (before) | A22 (after) |', '| --- | --- | --- |']
    bd = {r['cap']: r for r in b['decouplers']}
    for r in a['decouplers']:
        rows.append(f"| {r['cap']}→{r['ic_pin']} | {cell(bd.get(r['cap']))} | {cell(r)} |")
    rows.append(f"| Decoupler path mean (routed) | {b['summary']['mean_routed_mm']} ({b['summary']['routed']}) | "
                f"{a['summary']['mean_routed_mm']} ({a['summary']['routed']}) |")
    rows.append(f"| Within 2.1 mm / within 5 mm | {b['summary']['within_2_1_mm']} / {b['summary']['within_5_mm']} | "
                f"{a['summary']['within_2_1_mm']} / {a['summary']['within_5_mm']} |")
    rows.append(f"| C3→U6.2 | {cell(b['c3_u6_2'])} | {cell(a['c3_u6_2'])} |")
    for n in a['nets']:
        f = lambda d: f"{d['length_mm']}" + (f" ({d['vias']} vias)" if d['vias'] else '')  # noqa: E731
        rows.append(f"| {n} | {f(b['nets'][n])} | {f(a['nets'][n])} |")
    rows.append(f"| Signal length over tight AGND | {b['tight_agnd_fraction']:.1%} | {a['tight_agnd_fraction']:.1%} |")
    rows.append(f"| In2 AGND plane | {b['plane']['agnd_pieces']} piece, {b['plane']['agnd_fraction']:.1%}, "
                f"{b['plane']['track_mm']} mm tracks | {a['plane']['agnd_pieces']} piece, {a['plane']['agnd_fraction']:.1%}, "
                f"{a['plane']['track_mm']} mm tracks |")
    rows.append(f"| Copper | {b['copper']['length_mm']} mm, {b['copper']['vias']} vias | "
                f"{a['copper']['length_mm']} mm, {a['copper']['vias']} vias |")
    rows.append(f"| DRC violations / unconnected | {b['drc']['violations']} / {b['drc']['unconnected']} | "
                f"{a['drc']['violations']} / {a['drc']['unconnected']} |")
    return '\n'.join(rows) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('before')
    ap.add_argument('after')
    ap.add_argument('--json')
    ap.add_argument('--md')
    a = ap.parse_args()
    res = {'comment': 'A22 1U before (A18 board at edd48e0) vs after (a22 routing). Bypass paths: '
                      'hardware/shared/test/routed_paths.py; copper: hardware/tzdm-ao-1u/test/measure_routing.py.',
           'before': one(a.before), 'after': one(a.after)}
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1) + '\n')
    md = table(res['before'], res['after'])
    if a.md:
        Path(a.md).write_text(md)
    print(md)


if __name__ == '__main__':
    main()
