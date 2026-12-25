"""Names and signal path printed on the panel. The positions come from layout.py; panel_art.py draws the rest."""
from __future__ import annotations

import layout as L
import panel_art as A

FACE = {'J1': dict(kind='in', name='IN', dy=-5.6), 'J2': dict(kind='in', name='CV', dy=5.6), 'J3': dict(kind='out', name='OUT', dy=-5.6),
        'RV1': dict(kind='knob', name='ATTEN', bipolar=True, dy=7.9), 'RV2': dict(kind='knob', name='OFFSET', bipolar=True, dy=7.9),
        'D9': {}, 'D14': {}, 'D19': dict(name='LVL', dx=-1.2, dy=3.3), 'D20': dict(name='CLIP', red=True, dx=1.0, dy=3.3)}
AT = {ref: (s['x'], s['y']) for ref, s in (L.STATIONS | L.LEDS).items()}
BORE = {'D': L.LED_BORE_D, 'J': L.JACK_BORE_D, 'R': L.POT_BORE_D}
(IN_X, IN_Y), (_, CV_Y), (LAMP_X, _) = AT['J1'], AT['J2'], AT['D9']
MID, TOP, FOOT = AT['RV1'][1], 9.0, 32.6            # knob axis, and the lanes above and below the knobs
GAP, SUM = (AT['RV1'][0] + AT['RV2'][0]) / 2, AT['J3'][0] - 7.8     # between the knobs, and where the three signals join
PANEL = A.Panel(
    'ao', L.PANEL_W, L.PANEL_H,
    [A.Part(ref, **({'kind': 'lamp'} | face), x=AT[ref][0], y=AT[ref][1], bore=BORE[ref[0]]) for ref, face in FACE.items()],
    [['J1', (LAMP_X, IN_Y), (LAMP_X + 4.9, MID), 'RV1'], ['RV1', (GAP, MID), (GAP, TOP), (SUM, TOP), (SUM, MID), 'J3'],
     ['J2', (LAMP_X, CV_Y), (LAMP_X + 7.6, FOOT), (SUM, FOOT), (SUM, MID)], ['RV2', (SUM, MID)]], foot_line=True)
