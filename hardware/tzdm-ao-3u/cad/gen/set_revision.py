#!/usr/bin/env python3
"""Stamp gen_board.REVISION into the committed card and placement report, touching nothing else.

    python3 -I hardware/tzdm-ao-3u/cad/gen/set_revision.py

A full gen/build.sh refills the copper zones with slightly different fill polygons, so a revision-only
change patches the three text occurrences instead: the title-block (rev ...), the B.SilkS revision
gr_text and the Dwgs.User card caption, plus the silk-report key in route/placement.json. Each must
occur exactly once; gen_board.py writes the same text at the same place on a full build.
"""
import re
import sys
from pathlib import Path

GEN = Path(__file__).resolve().parent
CAD = GEN.parent
BOARD = CAD / 'tzdm-ao-3u.kicad_pcb'
REPORT = CAD / 'route' / 'placement.json'
LABEL = r'A\d+(?:-r\d+)?'


def main():
    new = re.search(r"^REVISION = '([^']+)'$", (GEN / 'gen_board.py').read_text(), re.M).group(1)
    board = BOARD.read_text()
    patterns = [
        (r'(\n\t\t\(rev ")' + LABEL + r'("\))', 1),
        (r'(\n\t\(gr_text ")' + LABEL + r'("\n\t\t\(at [^\n]+\n\t\t\(layer "B\.SilkS"\))', 1),
        (r'(\n\t\(gr_text "tzdm-ao-3u card  [^"\n]*  )' + LABEL + r'("\n\t\t\(at [^\n]+\n\t\t\(layer "Dwgs\.User"\))', 1),
    ]
    for pat, want in patterns:
        board, n = re.subn(pat, lambda m: m.group(1) + new + m.group(2), board)
        if n != want:
            sys.exit(f'{BOARD.name}: {n} matches for {pat!r}')
    BOARD.write_text(board)
    report = REPORT.read_text()
    report, n = re.subn(r'(\n   ")' + LABEL + r'(": ")', lambda m: m.group(1) + new + m.group(2), report)
    if n != 1:
        sys.exit(f'{REPORT.name}: {n} revision marks')
    REPORT.write_text(report)
    print(f'revision {new} stamped')


if __name__ == '__main__':
    main()
