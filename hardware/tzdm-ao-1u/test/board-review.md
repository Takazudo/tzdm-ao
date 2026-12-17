# tzdm-ao-1u board review · return paths, grounding, decoupling, sense loops

Scope: the committed routed 14HP board, `cad/tzdm-ao-1u.kicad_pcb`. All numbers are measured from the CAD by `test/check_board.py` (`check-board.json`, `design.info`) or by the KiCad python API. Lengths are in mm. Nothing here is a bench result (HOLD).

## The routed board is complete and DRC-clean

- KiCad DRC `--severity-all --schematic-parity`: 0 violations, 0 unconnected, 0 parity.
- 906 track segments, 1735.8 mm in total: F.Cu 399.2, In2.Cu 408.3, B.Cu 928.3, In1.Cu 0.
- 118 vias, all 0.45 / 0.20 mm. One router via (OFFSET_BUFFER) is moved 0.05 by `route_board.py` to keep the 0.45 hole-to-hole rule, which the Specctra via clearance does not enforce.
- Track widths: 679 × 0.15 (signal and sense), 178 × 0.25 (power), 45 × 0.30 (Kelvin drive and fanout), 4 × 0.20 (Kelvin sense).

## In1 is one unbroken AGND plane covering 86 % of the board

- In1.Cu carries no tracks: In1 is a `power` layer in the Specctra export, and `check_board.py` fails on any In1 track.
- The filled In1 zone is a single polygon of 1308.6 mm² on a 1512 mm² board (0.863 of the outline bounding box). Only via and THT antipads perforate it; no slot or split crosses it.
- 39 vias fan the AGND SMD pads (ICs, decouplers, references) out to In1 before routing. Each AGND decoupler pad has a via 0.80 from its pad centre.
- AGND also pours on F (969.8 mm², 7 islands), In2 (1068.3 mm², 9 islands) and B (376.2 mm², 27 islands). DRC reports no unconnected copper, so every island is tied to AGND.
- These pours are secondary copper. Two custom rules in `tzdm-ao-1u.kicad_dru` say so: THT AGND pads do not connect to them (`zone_connection none`), and SMD AGND pads need one resolved spoke (`min_resolved_spokes 1`). Every AGND THT pad reaches In1 through its barrel, and every AGND SMD pad has its own fanout via to In1. Without these rules the re-routed board showed four `starved_thermal` errors on the F/In2/B pours (RV1.1, J1.S, U5.3).

## B.Cu signals reference the fragmented In2 pour, not the In1 plane

This is the main return-path weakness. Most routing is on B (928.3 mm, 53 %), and all six ICs are on the rear. In the JLC04081H-3313 stackup the layer next to B is In2, 0.0994 mm away. In1 is behind the 0.5 mm core.

- Return current under a B track therefore flows in the In2 AGND pour where it exists. In2 carries 408 mm of tracks, so that pour has nine islands with gaps.
- Where In2 is cut, the return couples through the core to In1, a looser path with a larger loop.
- F.Cu traces sit 0.0994 above In1 and have the tight return.
- Proposal: make **In2** the continuous AGND plane and route on In1 instead. This needs a re-route (`route_board.py --reroute`, about 10 minutes). It would put the solid plane next to the rear ICs and their summing nodes.

## Kelvin output: drive and sense meet only at the J3 tip pad

`check_board.py` builds the OUT_TIP copper islands from KiCad's geometric contact test on every shared layer, so a T-junction or a via landing mid-segment counts. Contact inside the J3 tip pad is the only permitted junction. The check confirms that U5.4 (sense) and U5.9 (drive) land in different islands and that both reach the pad. Two mutations, a via and a track bridging the legs mid-segment, are rejected. The previous endpoint-only check accepted both.

| Leg | Pin | Width | Length | Layers | Estimated resistance (In2 0.5 oz, 15.2 µm) |
| --- | --- | --- | --- | --- | --- |
| drive | U5.9 | 0.30 | 63.17 | B stub, then In2 | 0.24 Ω |
| sense | U5.4 | 0.20 | 65.39 | B stub, then In2 | 0.37 Ω |

- The two legs run as a pair in adjacent bottom-edge lanes on In2, 0.5 apart: 117.9/120.5 → 129.5/130.0 → J3.
- That keeps the loop between them small, at about 0.5 × 40 mm², while the J3 tip is 44.79 mm from U5.
- The drive-leg resistance sits inside the sense loop, so it is corrected. At 10 mA it drops 2.4 mV.
- The sense leg carries only the switch and op-amp input currents.
- OUT_SENSE (U5.5 → R17 → U3 feedback) is 50.08 long with 2 vias (B 31.1, In2 19.0). It is a low-current, high-impedance return and passes over the In1 plane for its In2 part.

## Summing junctions are not short: RN2 and RN3 sit 11–13 mm from U2

This misses the "short guarded summing junction" target and is an open item.

| Net | Pads | Track | Vias | Network to IC centre |
| --- | --- | --- | --- | --- |
| ATTEN_SJ | U2.2, RN2.2/8, C23.1 | 13.8 (B) | 0 | RN2–U2 11.1 |
| INV_SJ | U2.13, RN2.4/6, C25.1 | 24.9 (B 21.4, F 3.5) | 2 | RN2–U2 11.1 |
| SUM_SJ | U2.9, RN3.4/6/7/8, C24.1 | 21.3 (B) | 0 | RN3–U2 12.5 |
| OUT_FB | U3.2, R17.2, R18.2, C6.2 | 17.6 (B) | 0 | R17/R18–U3 7.0/7.4, C6 4.9 |

- The compensation capacitors C23–C25 are 5.2–5.5 from U2, and C26 is 5.8 from U1. The 0.05 % networks are the far parts.
- Cause: U2 sits between the pots. The rear between and under RV1/RV2 is taken by the pot pin and tab reliefs, and the J4 power-entry chain and the J4 pinout silk window sit above U2, so the 3.2 × 1.6 arrays had no legal site nearer.
- No guard ring is drawn. The SJ tracks are 0.15 wide with 0.20 sense clearance. They sit next to AGND pour on B where it exists, with In2 copper as the next layer.
- A tested alternative placed the critical parts before the power-entry chain: RN2 4.8 and RN3 6.2 from U2. Freerouting then stalled at 3–5 open connections. The grid finisher closed two, but its rip-up path crashed the KiCad 10 python bindings, so that variant is not committed (next action).

## Seven of ten 100 nF decouplers are within 2.1 of their supply pin; C12 is the worst at 3.39

Distance from the capacitor's rail pad to the nearest IC supply pin (in plan view; a front capacitor sits on the opposite side of the rear IC), and from its AGND pad to its fanout via:

| Cap | IC | Rail | Kind | Pad to IC pin | AGND pad to via |
| --- | --- | --- | --- | --- | --- |
| C22 | U5 | VEE | 100 nF (front, under the pin) | 0.10 | 0.80 |
| C21 | U5 | VCC | 100 nF | 1.85 | 0.80 |
| C16 | U3 | VEE | 100 nF | 1.55 | 0.80 |
| C15 | U3 | VCC | 100 nF | 1.57 | 0.80 |
| C19 | U4 | VCC | 100 nF | 1.95 | 0.80 |
| C11 | U2 | VCC | 100 nF | 2.01 | 0.80 |
| C20 | U4 | VEE | 100 nF | 2.03 | 0.80 |
| C7 | U1 | VCC | 100 nF | 2.14 | 0.80 |
| C8 | U1 | VEE | 100 nF | 2.69 | 0.80 |
| C12 | U2 | VEE | 100 nF | **3.39** | 0.80 |
| C13 / C14 | U2 | VCC / VEE | 1 µF local | 4.12 / 4.13 | 0.80 / 1.00 |
| C9 / C10 | U1 | VCC / VEE | 1 µF local | 3.46 / 3.29 | 0.80 |
| C17 / C18 | U3 | VCC / VEE | 1 µF local | 2.78 / 2.60 | 0.80 |

- U2's VEE capacitor C12 at 3.39 is the weakest 100 nF part: the TSSOP VEE pin faces the bottom edge, and C12 and C11 sit on the front under U2.
- All AGND sides go straight to In1 through a dedicated via, so the loop is set by the rail-side distance.
- Rails: VCC 182.6 mm with 5 vias and VEE 132.6 mm with 8 vias, 0.25 wide, from the C1/C2 bulk capacitors beside J4.

## REF5 and REFN5 run long to RV2 and U4 but stay on the sense class

REF5 is 62.0 mm with 2 vias, and REFN5 57.5 mm with 2 vias. Both are 0.15 tracks with 0.20 clearance. They feed the OFFSET pot RV2 (front THT), the U4 comparator thresholds, U1 and RN1. They carry DC reference current only: the 10k RV2 and the 0.05 % network. U6 REF_OUT to C5/R6/U1 is 17.0 mm with 2 vias.
