#!/usr/bin/env python3
"""A15 corner regression tests (issue #37). Pure Python except the connectivity check, which needs kicad-cli.

  python3 hardware/shared/test/test_a15_corners.py

Fails when the recorded A15 evidence no longer describes the current schematic (connectivity hash), when a
recorded verdict disagrees with the closed-form corner, or when the corrected gain-margin wording regresses.
"""
from __future__ import annotations

import csv
import json
import re
import shutil
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SIM = REPO / 'hardware/shared/sim'
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(REPO / 'hardware/shared/gen'))
sys.dont_write_bytecode = True

import a15_analytic as A  # noqa: E402

RESULTS = SIM / 'results'
A15 = RESULTS / 'a15' / 'a15-summary.json'


def clip_divider_mpns():
    """MPNs of the two clip divider resistors (the resistors joining OUT_INTERNAL-CLIP_HALF and CLIP_HALF-AGND)."""
    import spec
    fam = spec.build()
    found = {}
    for p in fam.parts:
        nets = set(p.pins.values())
        if p.prefix == 'R' and nets in ({'OUT_INTERNAL', 'CLIP_HALF'}, {'CLIP_HALF', 'AGND'}):
            found[p.key] = p.attributes['MPN']
    return found


class ClipCorner(unittest.TestCase):
    def test_present_one_percent_divider_misses_the_window(self):
        lo, hi = A.clip_window('RC0603FR-07100KL')
        self.assertLess(lo, A.CLIP_LO)
        self.assertGreater(hi, A.CLIP_HI)
        # Tolerance alone (opposing 1 %, no TCR, no reference or comparator error) already gives 10.101 V.
        self.assertAlmostEqual(5.0 * (1.01 + 0.99) / 0.99, 10.1010, places=4)

    def test_candidate_0p1_percent_divider_fits_the_window(self):
        lo, hi = A.clip_window('RT0603BRD07100KL')
        self.assertGreaterEqual(lo, A.CLIP_LO)
        self.assertLessEqual(hi, A.CLIP_HI)

    def test_mutation_wider_comparator_offset_breaks_the_candidate(self):
        # 30 mV at CLIP_HALF is beyond any data-sheet bound; the window must then fail (the test can fail).
        self.assertEqual(A.clip_status('RT0603BRD07100KL', vos=0.03), 'FAIL')

    def test_recorded_clip_verdict_matches_the_fitted_divider(self):
        mpns = set(clip_divider_mpns().values())
        self.assertEqual(len(mpns), 1, 'R28/R29 must be one identity')
        mpn = mpns.pop()
        self.assertIn(mpn, A.DIVIDERS, f'no closed-form corner for clip divider {mpn}; add its tolerance and TCR')
        rows = json.loads(A15.read_text())['rows']['clip']['rows']
        case = next((r for r in rows if r['case'].startswith(mpn[:6])), None)
        self.assertIsNotNone(case, f'recorded A15 clip study has no case for the fitted divider {mpn}; re-run a15.py')
        self.assertEqual(case['status'], A.clip_status(mpn))


class GainCorner(unittest.TestCase):
    def recorded_gain_row(self):
        with (RESULTS / 'gates.csv').open() as f:
            return next(r for r in csv.DictReader(f) if r['gate'].startswith('Gain and CV unity'))

    def test_margin_is_unity_relative_ppm(self):
        self.assertAlmostEqual(A.margin_ppm(0.004999963), 0.037, places=6)

    def test_linear_stack_matches_model_order(self):
        s = A.gain_stack()
        # Arrays at grade U over 25 K plus 125 ohm into 100 kohm consume the limit to within 15 ppm.
        self.assertLess(s['margin_ppm'], 15)
        self.assertGreater(s['margin_ppm'], 0)
        # The A2 assumption (0.05 % including drift) leaves about 760 ppm.
        self.assertGreater(A.gain_stack(dev=0.0005)['margin_ppm'], 700)

    def test_gain_corner_passes_with_fitted_terminations_at_their_limit(self):
        # A15 recorded FAIL with 1 % R7/R9 (-5.44 ppm). A18 fitted RT0805BRD07101KL; rt_terms puts it at its 0.1 %
        # limit and 25 ppm/K on top of the general adverse set, and must pass.
        summary = json.loads(A15.read_text())
        rows = {r['case']: r for r in summary['rows']['gain']['rows']}
        self.assertEqual(rows['rt_terms']['status'], 'PASS')
        self.assertGreater(rows['rt_terms']['margin_ppm'], 0)
        self.assertLess(rows['rt_terms']['margin_ppm'], rows['general1']['margin_ppm'])
        self.assertEqual(rows['array']['status'], 'PASS')
        self.assertTrue({'R7 (fitted, 0.1 % limit)', 'R9 (fitted, 0.1 % limit)'} & set(summary['gain_adverse_general']))

    def test_a2_budget_does_not_close_with_grade_u(self):
        b = {r['case'][:12]: r for r in A.a2_budget()}
        self.assertAlmostEqual(b['A2 assumptio']['ratio_term_mV'], 35.04, places=1)
        grade_u = next(r for r in A.a2_budget() if r['case'].startswith('ACAS grade U at 0/50 C ('))
        self.assertAlmostEqual(grade_u['ratio_term_mV'], 43.8, places=1)
        self.assertFalse(grade_u['closes'])

    def test_no_37_ppm_wording(self):
        bad = re.compile(r'(?<![0-9.])37 ppm (inside|margin)')
        for p in [SIM / 'README.md', REPO / 'doc/src/content/docs/research/a3-passive-selection.mdx',
                  REPO / 'doc/src/content/docs/verification/index.mdx', REPO / 'project/a2/A15-NOTES.md']:
            self.assertIsNone(bad.search(p.read_text()), f'{p}: the gain margin is 0.037 ppm unity-relative')


class TmuxOrientation(unittest.TestCase):
    # TMUX7412F (owner bundle fact-tmux7412frrpr-pinout / -fault-mode): S1 1, D1 16, S2 12, D2 13, S3 9, D3 8, S4 4,
    # D4 5. Fault protection acts on the source pins, so every jack tip must land on an S pin and no D pin.
    S_PINS, D_PINS = {'1', '12', '9', '4'}, {'16', '13', '8', '5'}

    def tmux_pins(self):
        import spec
        pins = {}
        for p in spec.build().parts:
            if p.attributes.get('MPN') == 'TMUX7412FRRPR':
                pins.update(p.pins)
        return pins

    def test_jack_tips_meet_source_pins_only(self):
        pins = self.tmux_pins()
        tips = {'IN_TIP', 'OFFSET_TIP', 'OUT_TIP'}
        self.assertEqual({pins[k] for k in self.S_PINS}, tips | {'OUT_TIP'})
        self.assertFalse({pins[k] for k in self.D_PINS} & tips)
        self.assertEqual({pins[k] for k in self.D_PINS}, {'IN_PROT', 'CV_PROT', 'OUT_DRV', 'OUT_SENSE'})

    def test_mutation_swapped_channel_is_detected(self):
        pins = self.tmux_pins()
        pins['1'], pins['16'] = pins['16'], pins['1']
        self.assertTrue({pins[k] for k in self.D_PINS} & {'IN_TIP', 'OFFSET_TIP', 'OUT_TIP'})


class Capacitors(unittest.TestCase):
    def test_c5_stays_inside_the_ref5050_load_range(self):
        self.assertTrue(A.c5_in_ref5050_range())

    def test_bulk_effective_capacitance_is_far_below_nominal(self):
        c1 = [r for r in A.caps_under_bias() if r['part'].startswith('C1/C2') and r['bias_V'] == 12.6][0]
        self.assertLess(c1['typical_uF'], 3.3)


class Freshness(unittest.TestCase):
    def test_recorded_runs_describe_the_current_schematic(self):
        if not shutil.which('kicad-cli'):
            self.fail('kicad-cli is required to check the connectivity hash of the recorded evidence')
        import netlist
        _, digest = netlist.load_verified()
        rec = json.loads((RESULTS / 'summary.json').read_text())['netlist_connectivity_sha256']
        a15 = json.loads(A15.read_text())['netlist_connectivity_sha256']
        self.assertEqual(rec, digest, 'results/summary.json is stale: re-run hardware/shared/sim/run.py --record')
        self.assertEqual(a15, digest, 'results/a15 is stale: re-run hardware/shared/sim/a15.py --record')


if __name__ == '__main__':
    unittest.main(verbosity=2)
