"""Mutation tests for the board-derived assembly evidence (board_facts, sourcing report, BOM pages).

python3 verification/test_assembly_evidence.py

Each case changes one input in memory (never on disk) and requires the generators to stop or the committed
report to become stale: connector replacement, SMT/THT classification, joint counts, MPN, footprint and mount
mismatches, board DNP flags, and hand edits of the generated reports. Needs full Git history (sourcing reads its baseline).
"""
from __future__ import annotations

import contextlib
import io
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'verification'))
sys.path.insert(0, str(ROOT / 'verification' / 'sourcing'))

import board_facts  # noqa: E402
import bom_pages  # noqa: E402
import sourcing  # noqa: E402

BOARD_1U = board_facts.BOARDS['tzdm-ao-1u']
BOARD_3U = board_facts.BOARDS['tzdm-ao-3u']
BOM_3U = 'hardware/tzdm-ao-3u/cad/fab/tzdm-ao-3u-bom-jlcpcb.csv'


def block_of(text: str, ref: str) -> str:
    for block in board_facts.footprint_blocks(text):
        if f'(property "Reference" "{ref}"' in block:
            return block
    raise AssertionError(f'{ref} not on board')


def drop_pads(block: str, count: int) -> str:
    """Remove the last `count` plated through-hole pads from a footprint block."""
    for _ in range(count):
        starts = [m.start() for m in re.finditer(r'\n\t\t\(pad "[^"]*" thru_hole', block)]
        start = starts[-1]
        depth, i = 0, start + 3
        while True:
            depth += {'(': 1, ')': -1}.get(block[i], 0)
            if depth == 0:
                break
            i += 1
        block = block[:start] + block[i + 1:]
    return block


class Overlay:
    """Serve mutated text for chosen repository paths at the working tree (rev None)."""

    def __init__(self, changes: dict[str, str]):
        self.changes = changes

    @contextlib.contextmanager
    def sourcing(self):
        real = sourcing.read
        sourcing._BOARDS.clear()
        sourcing.read = lambda path, rev: self.changes[path] if rev is None and path in self.changes else real(path, rev)
        try:
            yield
        finally:
            sourcing.read = real
            sourcing._BOARDS.clear()

    @contextlib.contextmanager
    def bom_pages(self):
        real = bom_pages.rel
        tmp = tempfile.TemporaryDirectory()

        def rel(path):
            if str(path) in self.changes:
                p = Path(tmp.name) / str(path)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(self.changes[str(path)])
                return p
            return real(path)
        bom_pages.rel = rel
        try:
            yield
        finally:
            bom_pages.rel = real
            tmp.cleanup()


def stops(fn) -> str:
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        try:
            fn()
        except SystemExit as e:
            return str(e.code)
        except board_facts.BoardError as e:
            return f'BoardError: {e}'
    raise AssertionError('expected the generator to stop')


def render_pages():
    lines, candidates = bom_pages.load_evidence()
    boards = {v: bom_pages.read_board(v, c, lines) for v, c in bom_pages.VARIANTS.items()}
    return {v: bom_pages.render(v, c, lines, candidates, boards) for v, c in bom_pages.VARIANTS.items()}


class BoardFacts(unittest.TestCase):
    def test_current_baseline(self):
        for variant, front, rear in (('tzdm-ao-1u', 30, 67), ('tzdm-ao-3u', 37, 60)):
            parts = board_facts.board_parts((ROOT / board_facts.BOARDS[variant]).read_text())
            s = board_facts.summarize(parts)
            self.assertEqual((s['placements'], s['smt'], s['tht'], s['tht_joints']), (103, 97, 6, 29), variant)
            self.assertEqual((s['smt_top'], s['smt_bottom']), (front, rear), variant)
            self.assertEqual((parts['J4']['mount'], parts['J4']['side'], parts['J4']['tht_joints']), ('THT', 'bottom', 10))

    def test_tht_footprint_marked_smd_is_rejected(self):
        text = (ROOT / BOARD_1U).read_text()
        block = block_of(text, 'J4')
        bad = text.replace(block, block.replace('(attr through_hole', '(attr smd', 1))
        self.assertIn('plated through-hole pads', stops(lambda: board_facts.board_parts(bad)))

    def test_smd_footprint_marked_tht_is_rejected(self):
        text = (ROOT / BOARD_1U).read_text()
        block = block_of(text, 'C3')
        bad = text.replace(block, block.replace('(attr smd', '(attr through_hole', 1))
        self.assertIn('no plated through-hole pad', stops(lambda: board_facts.board_parts(bad)))


class SourcingReport(unittest.TestCase):
    def test_committed_report_is_current(self):
        report, md = sourcing.build()
        self.assertEqual(sourcing.OUT_MD.read_text(), md)
        for v in report['variants'].values():
            self.assertEqual((v['after']['tht_joints'], v['before']['tht_joints']), (29, 22))
            # J4 from the connector change; A17 (#39) and A18 (#40: D9/D14/D19, R7/R9) replacements; A22 (#57): the
            # C14663 decouplers, the 1N4148W-7-F bridges and the A20 soft-start (C27-C30, Q1/Q2, R31-R36); the 2026-12-21 BOM review: C6.
            self.assertEqual([c['ref'] for c in v['changed_since_baseline']],
                             ['C6', 'C7', 'C8', 'C11', 'C12', 'C15', 'C16', 'C19', 'C20', 'C21', 'C22', 'C27', 'C28', 'C29',
                              'C30', 'D5', 'D6', 'D7', 'D8', 'D9', 'D10', 'D11', 'D12', 'D13', 'D14', 'D15', 'D16',
                              'D17', 'D18', 'D19', 'J1', 'J2', 'J3', 'J4', 'Q1', 'Q2', 'R7', 'R9', 'R15', 'R16', 'R28', 'R29', 'R31',
                              'R32', 'R33', 'R34', 'R35', 'R36', 'RV1', 'RV2'])

    def test_changed_joint_count_makes_report_stale(self):
        changes = {}
        for board in (BOARD_1U, BOARD_3U):
            text = (ROOT / board).read_text()
            block = block_of(text, 'J4')
            changes[board] = text.replace(block, drop_pads(block, 1))
        with Overlay(changes).sourcing():
            report, md = sourcing.build()
        self.assertEqual(report['variants']['tzdm-ao-1u']['after']['tht_joints'], 28)
        self.assertNotEqual(md, sourcing.OUT_MD.read_text())

    def test_joint_count_differing_between_variants_is_rejected(self):
        text = (ROOT / BOARD_1U).read_text()
        block = block_of(text, 'J4')
        with Overlay({BOARD_1U: text.replace(block, drop_pads(block, 1))}).sourcing():
            self.assertIn('placements disagree on mount or joints', stops(sourcing.build))

    def test_connector_replacement_needs_matching_bom(self):
        text = (ROOT / BOARD_3U).read_text()
        block = block_of(text, 'J4')
        swapped = block.replace('"tzdm-ao:PinHeader_2x05_P2.54mm_Vertical"', '"tzdm-ao:JST_PH_B3B-PH-K_1x03_P2.00mm_Vertical"', 1)
        with Overlay({BOARD_3U: text.replace(block, swapped)}).sourcing():
            self.assertIn('BOM footprint PinHeader_2x05_P2.54mm_Vertical != board JST_PH', stops(sourcing.build))

    def test_mismatched_mpn_is_rejected(self):
        bom = (ROOT / BOM_3U).read_text()
        with Overlay({BOM_3U: bom.replace(',PZ254V-12-10P,XFCN,', ',B3B-PH-K-S(LF)(SN),XFCN,', 1)}).sourcing():
            self.assertIn("BOM MPN 'B3B-PH-K-S(LF)(SN)' != inventory 'PZ254V-12-10P'", stops(sourcing.build))

    def test_mount_column_disagreeing_with_board_is_rejected(self):
        bom = (ROOT / BOM_3U).read_text()
        with Overlay({BOM_3U: bom.replace(',XFCN,1,bottom,THT', ',XFCN,1,bottom,SMD', 1)}).sourcing():
            self.assertIn('BOM mount SMD != board THT', stops(sourcing.build))

    def test_hand_edited_report_fails_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            edited = Path(tmp) / 'sourcing.md'
            edited.write_text(sourcing.OUT_MD.read_text().replace('22 → 29', '22 → 22'))
            real, sourcing.OUT_MD = sourcing.OUT_MD, edited
            argv, sys.argv = sys.argv, ['sourcing.py', '--check']
            try:
                self.assertIn('stale: sourcing.md', stops(sourcing.main))
            finally:
                sourcing.OUT_MD, sys.argv = real, argv


class BomPages(unittest.TestCase):
    def test_committed_pages_are_current_and_classify_j4_as_tht(self):
        pages = render_pages()
        for variant, text in pages.items():
            self.assertEqual((ROOT / bom_pages.OUT.format(variant=variant)).read_text(), text)
            self.assertRegex(text, r'\| J4 \| 1 \|.*\| C492422 \| THT bottom \|')
            self.assertIn('| THT solder joints (plated through-hole pads) | 29 |', text)

    def test_smt_tht_reclassification_changes_page(self):
        text = (ROOT / BOARD_1U).read_text()
        block = block_of(text, 'J4')
        with Overlay({BOARD_1U: text.replace(block, drop_pads(block, 3))}).bom_pages():
            pages = render_pages()
        self.assertIn('| THT solder joints (plated through-hole pads) | 26 |', pages['tzdm-ao-1u'])

    def test_board_dnp_without_inventory_dnp_is_rejected(self):
        text = (ROOT / BOARD_1U).read_text()
        block = block_of(text, 'C3')
        with Overlay({BOARD_1U: text.replace(block, block.replace('(attr smd', '(attr smd dnp', 1))}).bom_pages():
            self.assertIn('board and fitted BOM placements differ: [\'C3\']', stops(render_pages))

    def test_cpl_side_disagreeing_with_board_is_rejected(self):
        cpl = bom_pages.VARIANTS['tzdm-ao-1u']['cpl']
        rows = (ROOT / cpl).read_text().splitlines()
        rows = [r.replace(',Bottom,', ',Top,') if r.startswith('J4,') else r for r in rows]
        with Overlay({cpl: '\n'.join(rows) + '\n'}).bom_pages():
            self.assertIn('J4: CPL side top != board bottom', stops(render_pages))


if __name__ == '__main__':
    unittest.main(verbosity=2)
