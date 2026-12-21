"""Mutation tests for the A14 procurement study (cost.py).

python3 verification/sourcing/test_cost.py

Each mutation edits one in-memory input and must be rejected, or must change the regenerated report
so that --check would see it as stale. Committed files are never written.
"""
from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import cost  # noqa: E402


class Inputs:
    """Context manager that serves mutated copies of the JSON inputs to cost.build()."""

    def __init__(self, **mutators):
        self.mutators = mutators

    def __enter__(self):
        self.real = cost.load
        names = {cost.SOURCING: 'sourcing', cost.CATALOG: 'catalog', cost.POLICY: 'policy'}

        def load(path):
            data = copy.deepcopy(self.real(path))
            fn = self.mutators.get(names.get(path))
            if fn:
                fn(data)
            return data
        cost.load = load
        return self

    def __exit__(self, *exc):
        cost.load = self.real


def rows_with(cat, code):
    return [r for s in cat['searches'].values() for r in s['rows'] if r['code'] == code]


class CostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.md = cost.build()

    def test_committed_report_is_current(self):
        self.assertEqual(cost.OUT_MD.read_text(), self.md)
        self.assertEqual(json.loads(cost.OUT_JSON.read_text()), self.data)

    def test_every_bom_line_is_ranked_once(self):
        src = json.loads(cost.SOURCING.read_text())
        self.assertEqual(sorted(r['line_id'] for r in self.data['ranked_bom']), sorted(ln['line_id'] for ln in src['lines']))

    def test_price_change_makes_report_stale(self):
        def bump(cat):
            for r in rows_with(cat, 'C2057327'):
                r['tiers_usd'] = [[t[0], t[1], round(t[2] * 2, 4)] for t in r['tiers_usd']]
        with Inputs(catalog=bump):
            _, md = cost.build()
        self.assertNotEqual(md, self.md)

    def test_catalogue_identity_mismatch_is_rejected(self):
        def rename(cat):
            for r in rows_with(cat, 'C14675'):
                r['model'] = 'RC0603FR-07100KX'
        with Inputs(catalog=rename), self.assertRaises(SystemExit):
            cost.build()

    def test_missing_catalogue_row_is_rejected(self):
        def drop(cat):
            for s in cat['searches'].values():
                s['rows'] = [r for r in s['rows'] if r['code'] != 'C83528']
        with Inputs(catalog=drop), self.assertRaisesRegex(SystemExit, 'LCSC C83528 has no row in catalog.json'):
            cost.build()

    def test_changed_fee_table_is_rejected(self):
        def drop(cat):
            cat['fees']['table'] = [r for r in cat['fees']['table'] if r[0] != 'Setup fee']
        with Inputs(catalog=drop), self.assertRaises(SystemExit):
            cost.build()

    def test_unknown_evidence_is_rejected(self):
        def bad(pol):
            pol['lines']['line-1n4148w-7-f']['candidates'][0]['evidence'] = ['nope']
        with Inputs(policy=bad), self.assertRaisesRegex(SystemExit, 'cites unknown evidence nope'):
            cost.build()

    def test_policy_for_retired_line_is_rejected(self):
        def bad(pol):
            pol['lines']['line-b3b-ph-k-s'] = {'candidates': []}
        with Inputs(policy=bad), self.assertRaises(SystemExit):
            cost.build()

    def test_replaced_connector_changes_assembly_cost(self):
        def three_pin(src):
            for ln in src['lines']:
                if ln['line_id'] == 'line-pz254v-12-10p':
                    ln['joints_per_placement'] = 3
        with Inputs(sourcing=three_pin):
            data, _ = cost.build()
        tag = 'current / tzdm-ao-1u / 5'
        before = next(s for s in self.data['scenarios'] if s['tag'] == tag)
        after = next(s for s in data['scenarios'] if s['tag'] == tag)
        self.assertLess(after['fees_confirmed'], before['fees_confirmed'])

    def test_unstocked_and_unlisted_parts_are_not_counted_as_zero(self):
        s = next(s for s in self.data['scenarios'] if s['tag'] == 'current / combined / 5')
        joined = ' '.join(s['unavailable'])
        for mpn in ('WQP518MA', 'ACASA1003U1003P1AT', 'FRC32C2B2R2JTP'):
            self.assertIn(mpn, joined)
        self.assertIn('PCB fabrication', joined)
        for line in s['components']:
            if line['basis'] == 'unavailable':
                self.assertIsNone(line['cost'])

    def test_buy_applies_moq_attrition_and_stock(self):
        row = {'tiers_usd': [[1, 9, 1.0], [10, -1, 0.5]], 'loss_number': 2, 'min_purchase': 20, 'stock': 15}
        b = cost.buy(row, 5)
        self.assertEqual((b['purchase'], b['unit'], b['basis']), (20, 0.5, 'listed, not stocked'))
        row['stock'] = 100
        self.assertEqual(cost.buy(row, 30)['purchase'], 32)
        self.assertEqual(cost.buy(None, 4)['basis'], 'unavailable')

    def test_opamp_verdicts(self):
        v = {o['config']: o for o in self.data['opamp_study']}
        self.assertTrue(v['A']['within_allocation'])
        self.assertFalse(v['B']['within_allocation'])
        self.assertFalse(v['C']['within_allocation'])
        self.assertEqual(v['D']['signal_offset_mv'], v['Baseline']['signal_offset_mv'])
        self.assertTrue(v['D']['footprint_change'])

    def test_research_page_quotes_current_figures(self):
        # Dollar signs are escaped in the MDX so the site's math parser leaves them alone.
        page = (cost.ROOT / 'doc/src/content/docs/research/a14-sourcing-cost.mdx').read_text().replace('\\$', '$')
        for s in self.data['scenarios']:
            bom, order, n = s['tag'].split(' / ')
            if order == 'combined' or n == '5':
                self.assertIn(f"${s['known_total']:,.2f}", page, s['tag'])
                self.assertIn(f"${s['per_target_board_known']:,.2f}", page, s['tag'])
        for o in self.data['opamp_study']:
            c = o['opamp_cost_per_board_usd']
            self.assertIn(f"${c['5']:,.2f} / ${c['25']:,.2f}", page, o['config'])

    def test_offset_gain_change_is_seen(self):
        def gain(pol):
            pol['opamp_study']['positions']['U2']['signal_offset_gain'] = 1
        with Inputs(policy=gain):
            data, _ = cost.build()
        b = {o['config']: o for o in data['opamp_study']}['B']
        self.assertTrue(b['within_allocation'])


if __name__ == '__main__':
    unittest.main(verbosity=1)
