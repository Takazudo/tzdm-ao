# tzdm-ao-1u width study · A4

**14HP selected.** 12HP is the mechanically smallest width that passes, but it did not route over a continuous inner AGND plane (`routing-attempts.md`). 10HP is impossible for these exact footprints in any rotation or stagger. Reproduce from `hardware/tzdm-ao-1u/cad`: `python3 width_study.py --json ../test/width-study.json --md ../test/width-study-table.md` (also run by `build.sh`). Every value below is in mm.

## Intellijel publishes the panel, fixing grid and typical board height, but not the rail lip

Source: [Intellijel 1U Technical Specifications](https://intellijel.com/support/1u-technical-specifications/), fetched 2026-12-17 15:24 UTC. Page HTML SHA-256 `9796edb353a6ccb16f89c72dfe0ac2d2dad9e64ea03764dec7d5506641f10378`. The values are in two images and not in the page text:

- `1U-HOLES-01-01.png`, SHA-256 `752e0837048234b56a3d3bea55c9dbd064c7991201646eb864b9c90e22c3a9e1`: 39.65 panel height, 33.65 fixing pitch, holes 3.0 from the top edge, Ø3.2 ×4, first hole 7.5 from the left edge.
- `1U-vs.-3U-01.png`, SHA-256 `c0cb7ca3b64db13891f10b9753325b53adde50c5c893aaee72579d4107ea9a82`: 1U row 44.45, panel 39.65 and "typical PCB" 22.5. The 22.5 dimension runs between the rail lips. The lip profile, lip depth and rail extrusion are not dimensioned.

The page says the 1U system scales the Doepfer 3U system. It gives no HP width table, so face widths come from Doepfer A-100 table 1: 10HP 50.50, 12HP 60.60 and 14HP 70.80. The page also gives no second-hole X position. A2's `7.5 + 5.08·(HP−3)` grid gives 53.22 at 12HP. Both points stay HOLD until checked against a real rail and strip.

Board height is 21.6, centred in the 22.5 opening with 0.45 per side. That matches A2. With the panel-coordinate rail lips at 8.575 and 31.075, the board spans Y 9.025–30.625. Behind the panel, no part may enter the lip zone, so every courtyard must sit inside the board.

## Allowances are A2's, unchanged

- Courtyard to board edge ≥ 0.30 (0.1 outline + 0.1 placement + 0.1 body).
- Courtyard pairs ≥ 0.40 apart (0.20 per facing part).
- Board inset 0.40 from each face edge.
- Front sweeps use a Ø10 knob and a Ø8 plug barrel, less a 0.6 combined allowance.
- Rack screw heads are Ø5.5 at the fixing holes.
- New project trial: knob-to-knob free gap ≥ 6.0 for bare-finger adjustment. This is a trial and NEEDS BENCH.
- Courtyards are parsed from the shared footprints: PTV09A-4020F 13.50 × 13.35 with pins down, PJ-301CM jack 9.50 × 13.30 with S up (13.90 with the first jack, which the studies used), LED0402 2.10 × 1.25.

## No layout fits 10HP: the exhaustive packing needs 51.9

`width_study.py` enumerates every rotation (0/90) of the two pots and three jacks, every top/bottom stack assignment and every left-to-right order: 32 × 32 × 120 left-justified packings. Two parts can share an X span only if their heights stack within the board.

- Rotated jack pairs stack: 9.5 + 9.5 + 0.4 ≤ 21.0.
- A pot and any jack never stack: 13.35 + 9.5 + 0.4 = 23.25 > 21.0. They don't stack even in the full 22.5 opening.
- Two pots never stack.

So the smallest arrangement is two pots side by side, one stacked jack pair and one single jack.

| Bound | Needs | 10HP (board 49.70) | 12HP (59.80) | 14HP (70.00) |
| --- | --- | --- | --- | --- |
| With A2 allowances | 51.90 | **−2.20** | +7.90 | +18.10 |
| Bare courtyards, no allowance | 50.10 | **−0.40** | +17.70 | +19.90 |
| 10HP board widened to the full 50.50 face | 51.90 | **−1.40** | | |

10HP fails on courtyards alone, before any tolerance. Making it work would need smaller parts, tab trimming (excluded by A2) or a second board.

## Measured layouts: only 12HP and 14HP pass

Residual = measured − allowance. A layout passes when every residual is ≥ 0: edge X/Y, pair, sweep, screw head, finger gap and LED bore. "row" is A2's straight row. For 10HP it is A2's stagger from `project/a2/fit.py`. "stack" is the committed board's topology:

- IN over CV, both rotated, at X 8.85.
- ATTEN at X 24.25 and OFFSET at X 40.75, both on Y 19.5.
- OUT unrotated at X 54.65.
- IN/CV lights at X 16.75. OUT-level and CLIP lights under OUT, ±2.0 apart.

| HP | layout | face | board | edge X | edge Y | pair (worst) | front sweep (worst) | knob gap | screw head | LED bore | worst residual | result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | row | 50.50 | 49.70 | +0.35 | +0.33 | -1.90 (J1/RV2) | +0.58 (J1/J2) | 3.24 | +4.85 | n/a | -2.76 | fail |
| 10 | stack | 50.50 | 49.70 | +0.14 | +0.83 | -0.46 (RV1/RV2) | +1.64 (J3/RV2) | 3.04 | +4.88 | +3.17 | -2.96 | fail |
| 12 | row | 60.60 | 59.80 | +0.50 | +2.12 | +0.70 (RV1/RV2) | +1.70 (J1/J2) | 4.20 | +7.55 | n/a | -1.80 | fail |
| 12 | stack | 60.60 | 59.80 | +0.80 | +0.83 | +0.55 (D14/RV1) | +1.83 (J1/J2) | 6.50 | +4.94 | +3.35 | +0.15 | pass |
| 14 | row | 70.80 | 70.00 | +1.65 | +2.12 | +2.50 (J1/J2) | +3.40 (J1/J2) | 6.00 | +7.62 | n/a | +0.00 | pass |
| 14 | stack | 70.80 | 70.00 | +1.45 | +0.83 | +0.60 (D14/J2) | +1.83 (J1/J2) | 10.00 | +5.03 | +3.35 | +0.20 | pass |

Failure margins of the rejected configurations:

- **10HP stack**: pots overlap by 0.46 and the pair residual is −0.86. The worst residual, −2.96, is the 3.04 knob gap against the 6.0 finger trial.
- **10HP A2 stagger**: J1 and RV2 courtyards overlap by 1.90, residual −2.30. The worst residual, −2.76, is the 3.24 knob gap against the 6.0 finger trial.
- **12HP A2 straight row**: courtyards clear (pair +0.70, residual +0.30), but the knob gap is only 4.20, failing the finger trial by 1.80. A2 already flagged this row for finger checks.

The 12HP straight row reproduces A2's figures: X 0.50, pair +0.70, sweep 1.70 after allowance. The 10HP stagger matches too: X 0.35, Y 0.33, pair −1.90.

## 12HP passes mechanically, at an assumed 6.0 finger gap

The 12HP stack layout's binding margins are:

- LED-to-pot courtyard pair: +0.15 residual (D14 vs RV1).
- Board Y edge: +0.53.
- Front plug barrels, IN/CV: +1.83 after allowance.
- Knob free gap: 6.50.

The finger gap is a trial value and NEEDS BENCH with real knobs.

## 12HP failed routing; the committed board is 14HP

- At 12HP the rear SMT courtyards total 753.5 mm² on a 1291.7 mm² board. On top of that come six THT keepouts and the J4 header, plus 20 small front passives between the panel parts.
- Five freerouting runs over the In1 AGND plane stalled at 17–50 open connections. The final locality placer cannot fit all parts at 12HP. `width_study.py` records this in `routing_failed`, so `selected_hp` is 14.
- 14HP passes the same mechanical checks: worst residual +0.20 stacked, +0.00 for the A2 row. The binding margin is the D14/J2 courtyard pair at +0.60, and the knob free gap is 10.00. The committed 14HP board routes with 0 DRC violations, 0 unconnected and 0 parity issues.
