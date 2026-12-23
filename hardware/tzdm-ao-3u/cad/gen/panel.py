"""Names and signal path printed on the panel. The positions come from layout.py; panel_art.py draws the rest."""
from __future__ import annotations

import layout as L
import panel_art as A

KNOBS, JACKS = {'RV1': 'ATTEN', 'RV2': 'OFFSET'}, {'J1': 'IN', 'J2': 'CV', 'J3': 'OUT'}
LAMPS = {'D9': {}, 'D14': {}, 'D19': dict(name='OUT', dx=-1.9, dy=3.3), 'D20': dict(name='CLIP', red=True, dx=1.9, dy=3.3)}
LANE = 1.7                                          # IN rises at the right side into ATTEN, the sum runs down at the left side to OUT
Y = {ref: y for ref, (_, y) in L.STATIONS.items()}
PANEL = A.Panel(
    'ao', L.PANEL_W, L.PANEL_H,
    [A.Part(r, 'knob', *L.STATIONS[r], name, L.POT_HOLE, bipolar=True, dy=7.3) for r, name in KNOBS.items()]
    + [A.Part('H3', 'post', *L.STANDOFF, bore=L.PANEL_STANDOFF_HOLE)]
    + [A.Part(r, 'out' if r == 'J3' else 'in', *L.STATIONS[r], name, L.JACK_HOLE) for r, name in JACKS.items()]
    + [A.Part(r, 'lamp', *L.LEDS[r], bore=L.LED_HOLE, **face) for r, face in LAMPS.items()],
    [['J1', (L.PANEL_W - LANE, Y['J1']), (L.PANEL_W - LANE, Y['RV1']), 'RV1'], ['RV1', (LANE, Y['RV1']), (LANE, Y['J3']), 'J3']])
