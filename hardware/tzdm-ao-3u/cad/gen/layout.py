"""Single geometry source for the tzdm-ao-3u card, panel, study and checks.

Frame: millimetres, X right and Y down from the panel's top-left corner as seen
from the front. The KiCad board origin is ORIGIN, so KiCad = ORIGIN + frame.
The card's F side faces the panel; viewing KiCad from the top is the front view.
"""

ORIGIN = (100.0, 40.0)

# Doepfer A-100 mechanical page: 128.5 mm panel height, 2 mm Al reference panel.
# Doepfer A-100 Table 1: 4HP panel 20.00 actual width. 3HP (14.90, Elby Designs) fits
# mechanically but did not route (cad/route/ROUTING.md), so the card steps to 4HP.
HP_PITCH = 5.08
HP = 4
PANEL_W = 20.00
PANEL_H = 128.5
PANEL_T = 1.5  # black anodised aluminium: https://tzdm.zudolab.dev/docs/architecture/panels/

# Card: 108 tall centred (Elby: max PCB height 110), width chosen by test/width_study.py.
CARD_W = 19.20
CARD_H = 108.0
CARD_X0 = (PANEL_W - CARD_W) / 2
CARD_Y0 = (PANEL_H - CARD_H) / 2
CARD_T = 0.8
CARD_SEAT_Z = 10.0  # panel back to card F face: jack body 9.0 and its step 1.0; the panel lies on the step

AXIS_X = PANEL_W / 2

# A2 stations (FIT.md): ATTEN, manual OFFSET, IN, OFFSET CV, OUT.
STATIONS = {
    'RV1': (AXIS_X, 20.0),
    'RV2': (AXIS_X, 42.0),
    'J1': (AXIS_X, 64.0),
    'J2': (AXIS_X, 84.0),
    'J3': (AXIS_X, 104.0),
}
LED_DROP = 9.4
LEDS = {
    'D9': (AXIS_X, 64.0 + LED_DROP),    # IN magnitude, white
    'D14': (AXIS_X, 84.0 + LED_DROP),   # OFFSET CV magnitude, white
    'D19': (AXIS_X - 2.0, 104.0 + LED_DROP),  # OUT magnitude, white
    'D20': (AXIS_X + 2.0, 104.0 + LED_DROP),  # CLIP, red
}

# Mounting lugs of the potentiometers, from the shaft to the centre of the slot. The committed routing session was made
# with the slots at LUG_X_SESSION. route.py finish moves them to LUG_X, where the Bourns drawing has them.
POT_FP = 'PTV09A-4020F'
LUG_X, LUG_X_SESSION = 4.4, 5.3
LUG_W, LUG_W_SESSION = 2.3, 2.4   # pad width

# Board-only support: M3 hex standoff between the two pot courtyards.
STANDOFF = (AXIS_X, 31.45)  # head 28.7-34.2 clears ATTEN label and OFFSET "0"
STANDOFF_HOLE = 3.2
PANEL_STANDOFF_HOLE = 3.4  # panel clearance for the front M3 screw
STANDOFF_KEEPOUT = 6.6  # hex 5.5 AF = 6.35 across corners, plus 0.25

# J4 Eurorack 2x5 power header on the B side, pin rows along Y in the left strip beside J1:
# the only run that clears the pot/jack pins on the rear and the panel-side parts for its
# 3.0 mm tails. Pin 1 (-12 V, ribbon stripe) at the bottom. J4_PADS = frame of the pad grid's
# top-left pad centre.
J4_PADS = (CARD_X0 + 1.6, CARD_Y0 + 44.85)   # x: body courtyard (pad - 1.48) on the card, pin-2 holes clear of J1
J4_ROWS_Y = (J4_PADS[1], J4_PADS[1] + 4 * 2.54)   # pins 9-10 (+12 V) top, 1-2 (-12 V) bottom
J4_PIN1 = (J4_PADS[0], J4_ROWS_Y[1])
# A16 nonconductive end-stop zones (hardware/shared/test/connector/j4-connector.json, end_stops): 5.0 wide on
# the header axis, 1.2 long, inner face 9.09 from the socket centre (17.38 / 2 + 0.15 length tolerance + 0.25 gap).
# The placer keeps B-side parts out of both so the end stops stay possible.
J4_AXIS = (J4_PADS[0] + 1.27, (J4_ROWS_Y[0] + J4_ROWS_Y[1]) / 2)
J4_END_STOPS = [[J4_AXIS[0] - 2.5, J4_AXIS[1] + s * 9.09 - (1.2 if s < 0 else 0),
                 J4_AXIS[0] + 2.5, J4_AXIS[1] + s * 9.09 + (1.2 if s > 0 else 0)] for s in (1, -1)]

# Panel holes.
POT_HOLE = 6.8    # Bourns 6.0 +0/-0.1 shaft
JACK_HOLE = 7.0   # WQP518MA 6.0 thread, tolerance 0.15; the washer in front hides the rest: https://tzdm.zudolab.dev/docs/architecture/panels/
LED_HOLE = 2.2    # trial 1.8 light guide
# M3 slots, long side across the panel, top right and bottom left: logo and name use the other two corners.
# https://tzdm.zudolab.dev/docs/architecture/panels/
FIX_SLOT_L, FIX_SLOT_W = 5.2, 3.2
FIX = {'H1': (PANEL_W - 3.505, 3.0), 'H2': (3.505, PANEL_H - 3.0)}

# Tolerances used by the width study and checks.
OUTLINE_TOL_PRECISION = 0.10  # JLCPCB CNC outline, precision option
OUTLINE_TOL_REGULAR = 0.20    # JLCPCB CNC outline, regular
PLACEMENT_TOL = 0.10
BODY_RESERVE = 0.10
FACE_LOSS = 0.05
ALIGN_TOL = 0.10
AXIS_TOL = 0.05  # panel-hole to part-axis coincidence limit in the checks


def k(x, y):
    """Frame to KiCad absolute millimetres."""
    return ORIGIN[0] + x, ORIGIN[1] + y
