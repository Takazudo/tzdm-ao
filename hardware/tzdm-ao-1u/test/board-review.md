# tzdm-ao-1u board review · return paths, grounding, decoupling, sense loops

Scope: the committed routed 14HP board, `cad/tzdm-ao-1u.kicad_pcb`, routing `a10`, after J4 became the Eurorack 10-pin header (PZ254V-12-10P). All numbers are measured from the CAD by `test/check_board.py` (`check-board.json`) or by `test/measure_routing.py` (`routing-compare.json`, `routing-compare.md`). Lengths are in mm. "Before" is the a10 board with the JST PH J4 at fb64025. Nothing here is a bench result (HOLD).

## The routed board is complete and DRC-clean

- KiCad DRC `--severity-all --schematic-parity`: 0 violations, 0 unconnected, 0 parity.
- 972 track segments, 1808.1 mm in total (before 921, 1669.8): F.Cu 479.3, In1.Cu 558.3, B.Cu 770.5, In2.Cu 0.
- 139 vias (before 120), all 0.45 / 0.20 mm. No router via needed the hole-to-hole nudge. `route_board.py` dropped three LOUT_SNS segments that the router's best snapshot left over a LOUT_HALF via, and the maze finisher re-joined LOUT_SNS.
- Track widths: 734 × 0.15 (signal and sense), 189 × 0.25 (power), 45 × 0.30 (Kelvin drive and fanout), 4 × 0.20 (Kelvin sense).

## The J4 change moved 70 parts and cost return-path quality

The 2×5 header sits between the RV1 and RV2 mounting tabs, where the JST header's neighbours were. The placer re-packed 70 parts around it (`cad/placement.json`), and the board was re-routed (`routing-attempts.md`). Compared with before:

- Signal length with AGND across the thin prepreg fell from 79.1 % to 71.3 %. F fell from 67.6 % to 57.5 %, In1 from 66.9 % to 53.5 %; B held at 93.3 % (94.4 %).
- Protected inputs and references lost plane cover: IN_PROT 29 % (78 %), CV_PROT 60 % (83 %), REF5 68 % (88 %), REFN5 64 % (82 %), REF_OUT 71 % (89 %), OUT_DRV 44 % (83 %).
- 100 nF decouplers within 2.1 of their supply pin: 1 of 10 (6 of 10). Mean 2.74 (1.94), worst C12 at 4.81 (3.39).
- Gains: ATTEN_SJ 12.56 (20.87) with no F copper, INV_SJ 11.81 (15.17), CV_PROT 17.99 (33.14), REF_OUT 20.60 (28.77).

None of these breaks a rule or a check. A placement pass that restores the decoupler and reference positions around the new J4 is the follow-up.

## In2 is one unbroken AGND plane next to the rear ICs, covering 84 % of the board

- In2.Cu carries no tracks: In2 is a `power` layer in the Specctra export, and `check_board.py` fails on any track on it (the `track on plane` mutation proves it).
- The filled In2 zone is a single polygon of 1271.9 mm² on a 1512 mm² board (0.839 of the outline bounding box; before 1307.9, 0.862). Only via and THT antipads perforate it; the ten J4 antipads are new.
- All six ICs, the summing networks and the feedback parts are on B. In the JLC04081H-3313 stackup In2 is 0.0994 mm from B: 93.3 % of B signal length has AGND directly behind it.
- 39 vias fan the AGND SMD pads out to the plane before routing. Every AGND decoupler pad has a via within 1.1 of its pad centre.
- AGND also pours on F (882.8 mm², 13 islands), In1 (943.8 mm², 11 islands) and B (321.5 mm², 20 islands). DRC reports no unconnected copper.
- These pours are secondary copper. Two rules in `tzdm-ao-1u.kicad_dru` say so: THT AGND pads do not connect to them (`zone_connection none`), and SMD AGND pads need one resolved spoke (`min_resolved_spokes 1`). Both rules exempt In2.

## F.Cu tracks have no solid plane behind them

- F sits 0.0994 above In1, which carries 558.3 mm of tracks. Its AGND pour is in 11 pieces, so 57.5 % of F signal length has AGND behind it.
- F carries the panel-side parts and 468.3 mm of signal: lamp drive, REF5 29.9, REF_OUT 17.3, CV_PROT 16.1, VCC 23.3 and VEE 46.7. In1 tracks reference F's pour (53.5 %) and, across the 0.5 core, the In2 plane (94.4 %).

## Kelvin output: drive and sense meet only at the J3 tip pad

`check_board.py` builds the OUT_TIP copper islands from KiCad's geometric contact test on every shared layer, so a T-junction or a via landing mid-segment counts. Contact inside the J3 tip pad is the only permitted junction. U5.4 (sense) and U5.9 (drive) land in different islands and both reach the pad. Two mutations, a via and a track bridging the legs mid-segment, are rejected.

| Leg | Pin | Width | Length (before) | Layers | Estimated resistance (inner 0.5 oz, 15.2 µm) |
| --- | --- | --- | --- | --- | --- |
| drive | U5.9 | 0.30 | 63.17 (63.36) | B stub, then In1 | 0.24 Ω |
| sense | U5.4 | 0.20 | 65.39 (65.39) | B stub, then In1 | 0.37 Ω |

- The legs are pre-routed as a pair in adjacent bottom-edge lanes on In1, 0.5 apart. The loop between them stays about 0.5 × 40 mm².
- The drive-leg resistance sits inside the sense loop, so it is corrected. At 10 mA it drops 2.4 mV. The sense leg carries only the switch and op-amp input currents.
- OUT_SENSE (U5.5 → R17 → U3 feedback) is 61.16 long with 8 vias (In1 41.8, B 15.5, F 3.9; before 47.18 with 2 vias). AGND sits across the thin prepreg for 66.9 % of its length (46.8 %).

## Summing junctions: all three on B or In1 over the plane, SUM_SJ longer

| Net | Pads | Track (before) | Vias (before) | Over tight AGND (before) | Network to IC centre (before) |
| --- | --- | --- | --- | --- | --- |
| ATTEN_SJ | U2.2, RN2.2/8, C23.1 | 12.56 (20.87): B 8.8, In1 3.8 | 2 (2) | 71 % (72 %) | RN2–U2 5.85 (4.75) |
| INV_SJ | U2.13, RN2.4/6, C25.1 | 11.81 (15.17): B | 0 (0) | 99 % (100 %) | RN2–U2 5.85 (4.75) |
| SUM_SJ | U2.9, RN3.4/6/7/8, C24.1 | 16.08 (10.99): B | 0 (0) | 100 % (100 %) | RN3–U2 5.49 (6.37) |
| OUT_FB | U3.2, R17.2, R18.2, C6.2 | 15.03 (13.80): B 12.1, F 2.9 | 2 (0) | 86 % (100 %) | unchanged parts |

- The three summing junctions total 40.5 (before 47.0), with no copper on F.
- Compensation capacitors moved out: C24 7.91 from U2 (5.39) with its pad 5.45 from U2.8, C25 7.42 (4.81). C23 5.30 (5.22) and C26 5.84 are unchanged.
- No guard ring is drawn. The SJ tracks are 0.15 wide with 0.20 sense clearance.

## One of ten 100 nF decouplers is within 2.1 of its supply pin; C12 is the worst at 4.81

Distance from the capacitor's rail pad to the nearest IC supply pin (plan view; a front capacitor sits on the opposite side of the rear IC), and from its AGND pad to the nearest AGND via. Before in brackets.

| Cap | IC | Rail | Kind | Pad to IC pin | AGND pad to via |
| --- | --- | --- | --- | --- | --- |
| C22 | U5 | VEE | 100 nF (front, under the pin) | 0.09 (0.10) | 0.80 |
| C21 | U5 | VCC | 100 nF | 2.13 (1.85) | 0.90 |
| C16 | U3 | VEE | 100 nF | 2.14 (1.55) | 0.80 |
| C20 | U4 | VEE | 100 nF | 2.14 (2.14) | 0.80 |
| C7 | U1 | VCC | 100 nF | 2.14 (2.14) | 0.80 |
| C11 | U2 | VCC | 100 nF | 2.34 (2.01) | 0.80 |
| C8 | U1 | VEE | 100 nF (front) | 2.66 (2.69) | 0.80 |
| C15 | U3 | VCC | 100 nF | **4.33** (1.57) | 0.80 |
| C19 | U4 | VCC | 100 nF | **4.66** (1.95) | 0.80 |
| C12 | U2 | VEE | 100 nF | **4.81** (3.39) | 0.80 (0.36) |
| C13 / C14 | U2 | VCC / VEE | 1 µF local | 3.66 (4.06) / 5.42 (4.43) | 0.80 / 0.80 |
| C9 / C10 | U1 | VCC / VEE | 1 µF local | 3.46 / 3.29 | 0.80 / 1.10 |
| C17 / C18 | U3 | VCC / VEE | 1 µF local | 5.59 (2.78) / 2.20 (2.99) | 0.80 / 0.80 |

- The 100 nF mean is 2.74 (1.94). C15, C19 and C12 are the ones to move in a placement pass.
- Rails: VCC 163.2 mm with 7 vias and VEE 115.7 mm with 7 vias (before 148.4/8 and 118.5/10), 0.25 wide, from the C1/C2 bulk capacitors.

## REF5 and REFN5 run over the plane for about two thirds of their length

| Net | Length (before) | Vias (before) | Over tight AGND (before) |
| --- | --- | --- | --- |
| REF5 | 68.21 (55.72): B 38.3, F 29.9 | 4 (1) | 68 % (88 %) |
| REFN5 | 60.82 (66.92): In1 41.3, B 19.5 | 2 (1) | 64 % (82 %) |
| REF_OUT | 20.60 (28.77): F 17.3, B 3.3 | 2 (1) | 71 % (89 %) |

They carry DC reference current only (the 10k RV2, the U4 thresholds and the 0.05 % network).

## Adoption judgment: the J4 board replaces the JST board

Kept: zero unrouted, zero DRC and parity, one continuous AGND plane (on In2, ≥ 80 %), the Kelvin topology, all negative mutations rejected, `check_fit.py` PASS, the mechanical envelope and panel axes, the J4 pinout window within 3 mm of J4.

Lost: return-path cover on F and In1, decoupler distances (1 of 10 within 2.1), REF5 and OUT_SENSE length and vias. Gained: shorter ATTEN_SJ, INV_SJ, CV_PROT and REF_OUT. The losses come from the re-pack, not from J4 itself, and are the first thing to recover in the next placement pass.

## 3U: remaining reference and protected-input routing risks (read-only)

Measured on `hardware/tzdm-ao-3u/cad/tzdm-ao-3u.kicad_pcb` with the same script (`routing-compare.json`, `boards.3u`), after its J4 re-route.

- The 3U card has its plane on In2 (1 piece, 83 %). B tracks have AGND behind them for 93.0 % of their length, but F (841 mm, 37 % of the signal copper) and In1 (640 mm) have none across the thin prepreg: In1 holds VCC/VEE pours, not AGND. Over the whole card 32.8 % of signal length has AGND across the thin prepreg.
- Protected inputs: IN_PROT 99.3 mm (F 57.3; 26 % over tight AGND, 4 vias) and CV_PROT 105.5 mm (F 70.9; 16 %, 6 vias). Both run past the lamp drive and have no guard; the 0.50 lamp rule does not cover them.
- References: REF5 118.0 (8.5 %), REFN5 109.4 (11.4 %), REF_OUT 79.8 (39 %), mostly on In1 and F.
- Kelvin and decoupling are in better shape than 1U: legs 16.8/20.9, all 100 nF within 2.04. ATTEN_SJ is 31.9 with 5.5 on F and 4 vias, INV_SJ 19.1 with 6.0 on F.
- These are placement-set (U1 at the top, jacks and U5 at the bottom), as `cad/BOARD-REVIEW.md` says. A general 3U reroute stays out of scope.
