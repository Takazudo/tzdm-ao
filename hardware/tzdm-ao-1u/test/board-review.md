# tzdm-ao-1u board review · return paths, grounding, decoupling, sense loops

Scope: the committed routed 14HP board, `cad/tzdm-ao-1u.kicad_pcb`, routing `a10` (issue #24). All numbers are measured from the CAD by `test/check_board.py` (`check-board.json`) or by `test/measure_routing.py` (`routing-compare.json`, `routing-compare.md`). Lengths are in mm. "Before" is the A4 board (routing `a4`, still reproducible with `AO1U_ROUTING=a4`). Nothing here is a bench result (HOLD).

## The routed board is complete and DRC-clean

- KiCad DRC `--severity-all --schematic-parity`: 0 violations, 0 unconnected, 0 parity.
- 921 track segments, 1669.8 mm in total (before 906, 1735.8): F.Cu 445.7, In1.Cu 482.6, B.Cu 741.5, In2.Cu 0.
- 120 vias (before 118), all 0.45 / 0.20 mm. No router via needed the hole-to-hole nudge.
- Track widths: 654 × 0.15 (signal and sense), 218 × 0.25 (power), 45 × 0.30 (Kelvin drive and fanout), 4 × 0.20 (Kelvin sense).

## In2 is one unbroken AGND plane next to the rear ICs, covering 86 % of the board

- In2.Cu carries no tracks: In2 is a `power` layer in the Specctra export, and `check_board.py` fails on any track on it (the `track on plane` mutation proves it).
- The filled In2 zone is a single polygon of 1307.9 mm² on a 1512 mm² board (0.862 of the outline bounding box). Only via and THT antipads perforate it.
- All six ICs, the summing networks and the feedback parts are on B. In the JLC04081H-3313 stackup In2 is 0.0994 mm from B, so B tracks now return in a solid plane: 94.4 % of B signal length has AGND directly behind it (before 76.4 %, over a nine-piece In2 pour).
- Across all layers 79.1 % of signal length has AGND across the thin prepreg (before 68.1 %).
- 39 vias fan the AGND SMD pads out to the plane before routing. Each AGND decoupler pad has a via within 0.80 of its pad centre.
- AGND also pours on F (969.7 mm², 7 islands), In1 (1000.1 mm², 10 islands) and B (523.4 mm², 19 islands; before 376.2, 27). DRC reports no unconnected copper.
- These pours are secondary copper. Two rules in `tzdm-ao-1u.kicad_dru` say so: THT AGND pads do not connect to them (`zone_connection none`), and SMD AGND pads need one resolved spoke (`min_resolved_spokes 1`). Both rules now exempt In2 instead of In1.

## The cost: F.Cu tracks lost their solid plane

- F sits 0.0994 above In1, which now carries 482.6 mm of tracks. Its AGND pour is in 10 pieces, so 67.6 % of F signal length has AGND behind it (before 93.4 % over the In1 plane).
- F carries the panel-side parts and 433.7 mm of signal: lamp drive, CV_PROT 23.0, VCC 43.8, VEE 39.9 and 11.9 of ATTEN_SJ. In1 tracks reference F's pour (66.9 %) and, across the 0.5 core, the In2 plane (94.9 %).
- Net effect: the B side, which holds 44 % of the signal copper and every precision node, gained the tight return; the F side lost it.

## Kelvin output: drive and sense meet only at the J3 tip pad

`check_board.py` builds the OUT_TIP copper islands from KiCad's geometric contact test on every shared layer, so a T-junction or a via landing mid-segment counts. Contact inside the J3 tip pad is the only permitted junction. U5.4 (sense) and U5.9 (drive) land in different islands and both reach the pad. Two mutations, a via and a track bridging the legs mid-segment, are rejected.

| Leg | Pin | Width | Length (before) | Layers | Estimated resistance (inner 0.5 oz, 15.2 µm) |
| --- | --- | --- | --- | --- | --- |
| drive | U5.9 | 0.30 | 63.36 (63.17) | B stub, then In1 | 0.24 Ω |
| sense | U5.4 | 0.20 | 65.39 (65.39) | B stub, then In1 | 0.37 Ω |

- The legs run as a pair in adjacent bottom-edge lanes on In1, 0.5 apart, the same lanes as before on the other inner layer. The loop between them stays about 0.5 × 40 mm².
- The drive-leg resistance sits inside the sense loop, so it is corrected. At 10 mA it drops 2.4 mV. The sense leg carries only the switch and op-amp input currents.
- OUT_SENSE (U5.5 → R17 → U3 feedback) is 47.18 long with 2 vias (B 3.2, In1 44.0; before 50.08, B 31.1 / In2 19.0). On In1 it is 0.5 above the In2 plane; across the thin prepreg it has F's pour behind it for 46.8 % of its length (before 67.6 %).

## Summing junctions: INV_SJ and SUM_SJ halved, ATTEN_SJ longer

The placer now puts the precision parts at their IC pins before the power-entry chain, then runs an 8 mm refinement window. RN2 and RN3 moved 6.3 and 6.2 closer to U2.

| Net | Pads | Track (before) | Vias (before) | Over tight AGND (before) | Network to IC centre (before) |
| --- | --- | --- | --- | --- | --- |
| ATTEN_SJ | U2.2, RN2.2/8, C23.1 | 20.87 (13.83): B 8.9, F 11.9 | 2 (0) | 72 % (56 %) | RN2–U2 4.75 (11.07) |
| INV_SJ | U2.13, RN2.4/6, C25.1 | 15.17 (24.91): B | 0 (2) | 100 % (84 %) | RN2–U2 4.75 (11.07) |
| SUM_SJ | U2.9, RN3.4/6/7/8, C24.1 | 10.99 (21.29): B | 0 (0) | 100 % (89 %) | RN3–U2 6.37 (12.54) |
| OUT_FB | U3.2, R17.2, R18.2, C6.2 | 13.80 (17.58): B | 0 (0) | 100 % (100 %) | R17/R18–U3 7.0/7.4, C6 4.9 (unchanged) |

- The three summing junctions total 47.0 (before 60.0). INV_SJ and SUM_SJ now run entirely on B over the In2 plane.
- ATTEN_SJ is the regression: 7.0 longer with 11.9 on F and 2 vias. Its F part runs over In1's AGND pour, not a plane. Forcing the junctions onto B was tried and rejected (`routing-attempts.md`, a10 t3/t4).
- Compensation capacitors: C23 unchanged (5.22 from U2), C25 4.81 (5.48), C24 5.39 (5.15) with its pad 4.60 from U2.8 (2.29). C26 is 5.84 from U1, unchanged.
- No guard ring is drawn. The SJ tracks are 0.15 wide with 0.20 sense clearance.

## Six of ten 100 nF decouplers are within 2.1 of their supply pin; C12 is still the worst at 3.39

Distance from the capacitor's rail pad to the nearest IC supply pin (plan view; a front capacitor sits on the opposite side of the rear IC), and from its AGND pad to the nearest AGND via. Changes from A4 are in brackets.

| Cap | IC | Rail | Kind | Pad to IC pin | AGND pad to via |
| --- | --- | --- | --- | --- | --- |
| C22 | U5 | VEE | 100 nF (front, under the pin) | 0.10 | 0.80 |
| C16 | U3 | VEE | 100 nF | 1.55 | 0.80 |
| C15 | U3 | VCC | 100 nF | 1.57 | 0.80 |
| C21 | U5 | VCC | 100 nF | 1.85 | 0.80 |
| C19 | U4 | VCC | 100 nF | 1.95 | 0.80 |
| C11 | U2 | VCC | 100 nF | 2.01 | 0.80 |
| C7 | U1 | VCC | 100 nF | 2.14 | 0.80 |
| C20 | U4 | VEE | 100 nF | 2.14 (2.03) | 0.80 |
| C8 | U1 | VEE | 100 nF | 2.69 | 0.80 |
| C12 | U2 | VEE | 100 nF | **3.39** | 0.36 |
| C13 / C14 | U2 | VCC / VEE | 1 µF local | 4.06 (4.12) / 4.43 (4.13) | 0.80 / 0.80 |
| C9 / C10 | U1 | VCC / VEE | 1 µF local | 3.46 / 3.29 | 0.80 |
| C17 / C18 | U3 | VCC / VEE | 1 µF local | 2.78 / 2.99 (2.60) | 0.80 / 0.36 |

- The 100 nF mean is 1.94 (1.93). C20 crossed the 2.1 mark by 0.04; C14 and C18 moved 0.3–0.4 further out to make room for RN2/RN3.
- U2's VEE capacitor C12 at 3.39 is still the weakest 100 nF part: the TSSOP VEE pin faces the bottom edge, and C12 and C11 sit on the front under U2.
- Rails: VCC 148.4 mm with 8 vias and VEE 118.5 mm with 10 vias (before 182.6/5 and 132.6/8), 0.25 wide, from the C1/C2 bulk capacitors beside J4.

## REF5 and REFN5 now run mostly over the plane

| Net | Length (before) | Vias (before) | Over tight AGND (before) |
| --- | --- | --- | --- |
| REF5 | 55.72 (62.00): B 28.9, In1 26.8 | 1 (2) | 88 % (40 %) |
| REFN5 | 66.92 (57.45): B 51.8, In1 15.2 | 1 (2) | 82 % (23 %) |
| REF_OUT | 28.77 (16.98): B 25.9, F 2.9 | 1 (2) | 89 % (27 %) |

They carry DC reference current only (the 10k RV2, the U4 thresholds and the 0.05 % network). REFN5 and REF_OUT grew by 9.5 and 11.8 but now sit over the In2 plane for most of their length.

## Adoption judgment: a10 replaces a4

Kept: zero unrouted, zero DRC and parity, one continuous AGND plane (on In2, ≥ 80 %), the Kelvin topology, all nine negative mutations rejected, `check_fit.py` PASS, mechanical envelope and panel axes unchanged (only rear and front SMD parts moved), the J4 pinout window at the same place.

Gained: a solid plane 0.0994 behind every rear IC, summing node and B track; INV_SJ −9.7 and SUM_SJ −10.3 with 2 fewer vias; OUT_FB −3.8; RN2/RN3 6 mm closer to U2; REF5, REFN5, REF_OUT and VCC over AGND for 82–91 % of their length instead of 23–58 % (VEE unchanged at 75 %); 66 mm less copper.

Lost: ATTEN_SJ +7.0 with 11.9 on F and 2 vias (its AGND coverage still rises, 56 % → 72 %); F tracks lose their tight plane (93 % → 68 %); REF_OUT +11.8 and REFN5 +9.5; C24's pad 2.3 further from U2.8; C20 0.11 further; 2 more vias. None of these breaks a rule; the ATTEN_SJ length is the one to watch on the first sample.

## 3U: remaining reference and protected-input routing risks (read-only)

Measured on `hardware/tzdm-ao-3u/cad/tzdm-ao-3u.kicad_pcb` with the same script (`routing-compare.json`, `boards.3u`); the 3U board is unchanged.

- The 3U card already has its plane on In2 (1 piece, 85 %). B tracks have AGND behind them for 92.8 % of their length, but F (838 mm, 38 % of the signal copper) and In1 (631 mm) have none across the thin prepreg: In1 holds VCC/VEE pours, not AGND. Over the whole card only 30.3 % of signal length has AGND across the thin prepreg.
- Protected inputs: IN_PROT 91.6 mm (F 73.3; 3.7 % over tight AGND, 6 vias) and CV_PROT 94.2 mm (F 68.6; 26.3 %). Both run past the lamp drive and have no guard; the 0.50 lamp rule does not cover them.
- References: REF5 122.6 (6.1 %), REFN5 125.6 (8.3 %), REF_OUT 82.4 (33 %), mostly on In1 and F.
- Kelvin, SJs and decoupling are in better shape than 1U: legs 16.8/20.9, all 100 nF within 2.04, ATTEN_SJ 22.5 all on B over the plane, INV_SJ 24.6 with 7.6 on F.
- These are placement-set (U1 at the top, jacks and U5 at the bottom), as `cad/BOARD-REVIEW.md` says. A general 3U reroute stays out of scope.
