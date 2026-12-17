# tzdm-ao-1u board review · return paths, grounding, decoupling, sense loops

Scope: the committed routed 14HP board, `cad/tzdm-ao-1u.kicad_pcb`. All numbers are measured from the CAD by `test/check_board.py` (`check-board.json`, `design.info`) or by the KiCad python API. Lengths are in mm. Nothing here is a bench result (HOLD).

## The routed board is complete and DRC-clean

- KiCad DRC `--severity-all --schematic-parity`: 0 violations, 0 unconnected, 0 parity.
- 923 track segments, 1788.8 mm in total: F.Cu 449.0, In2.Cu 451.0, B.Cu 888.8, In1.Cu 0.
- 123 vias, all 0.45 / 0.20 mm.
- Track widths: 684 × 0.15 (signal and sense), 190 × 0.25 (power), 45 × 0.30 (Kelvin drive and fanout), 4 × 0.20 (Kelvin sense).

## In1 is one unbroken AGND plane covering 86 % of the board

- In1.Cu carries no tracks: In1 is a `power` layer in the Specctra export, and `check_board.py` fails on any In1 track.
- The filled In1 zone is a single polygon of 1305.6 mm² on a 1512 mm² board (0.861). Only via and THT antipads perforate it; no slot or split crosses it.
- 39 vias fan the AGND SMD pads (ICs, decouplers, references) out to In1 before routing. Each AGND decoupler pad has a via 0.80 from its pad centre.
- AGND also pours on F (989.6 mm², 11 islands), In2 (1030.9 mm², 4 islands) and B (470.0 mm², 28 islands). DRC reports no unconnected copper, so every island is tied to AGND.

## B.Cu signals reference the fragmented In2 pour, not the In1 plane

This is the main return-path weakness. Most routing is on B (888.8 mm, 50 %), and all six ICs are on the rear. In the JLC04081H-3313 stackup the layer next to B is In2, 0.0994 mm away. In1 is behind the 0.5 mm core.

- Return current under a B track therefore flows in the In2 AGND pour where it exists. In2 carries 451 mm of tracks, so that pour has four islands with gaps.
- Where In2 is cut, the return couples through the core to In1, a looser path with a larger loop.
- F.Cu traces sit 0.0994 above In1 and have the tight return.
- Proposal: make **In2** the continuous AGND plane and route on In1 instead. This needs a re-route (`route_board.py --reroute`, about 10 minutes). It would put the solid plane next to the rear ICs and their summing nodes.

## Kelvin output: drive and sense meet only at the J3 tip pad

`check_board.py` splits the OUT_TIP copper at the J3 tip pad. It confirms that U5.4 (sense) and U5.9 (drive) land in different islands and that both reach the pad.

| Leg | Pin | Width | Length | Layers | Estimated resistance (In2 0.5 oz, 15.2 µm) |
| --- | --- | --- | --- | --- | --- |
| drive | U5.9 | 0.30 | 63.36 | B stub, then In2 | 0.24 Ω |
| sense | U5.4 | 0.20 | 65.39 | B stub, then In2 | 0.37 Ω |

- The two legs run as a pair in adjacent bottom-edge lanes on In2, 0.5 apart: 117.9/120.6 → 129.5/130.0 → J3.
- That keeps the loop between them small, at about 0.5 × 40 mm², while the J3 tip is 43.75 mm from U5.
- The drive-leg resistance sits inside the sense loop, so it is corrected. At 10 mA it drops 2.4 mV.
- The sense leg carries only the switch and op-amp input currents.
- OUT_SENSE (U5.5 → R17 → U3 feedback) is 50.35 long with 2 vias (B 23.8, In2 26.5). It is a low-current, high-impedance return and passes over the In1 plane for its In2 part.

## Summing junctions are not short: RN2 and RN3 sit 11–15 mm from U2

This misses the "short guarded summing junction" target and is an open item.

| Net | Pads | Track | Vias | Network to IC centre |
| --- | --- | --- | --- | --- |
| ATTEN_SJ | U2.2, RN2.2/8, C23.1 | 14.8 (B) | 0 | RN2–U2 11.1 |
| INV_SJ | U2.13, RN2.4/6, C25.1 | 25.0 (B 22.4, F 2.6) | 2 | RN2–U2 11.1 |
| SUM_SJ | U2.9, RN3.4/6/7/8, C24.1 | 21.7 (B 8.3, In2 13.3) | 2 | RN3–U2 15.3 |
| OUT_FB | U3.2, R17.2, R18.2, C6.2 | 13.9 (B) | 0 | R17/R18–U3 7.0/7.4, C6 4.9 |

- The compensation capacitors C23–C25 are 5.2–5.5 from U2, and C26 is 5.8 from U1. The 0.05 % networks are the far parts.
- Cause: U2 sits between the pots. The rear between and under RV1/RV2 is taken by the pot pin and tab reliefs, and the J4 power-entry chain sits above U2, so the 3.2 × 1.6 arrays had no legal site nearer.
- No guard ring is drawn. The SJ tracks are 0.15 wide with 0.20 sense clearance. They sit next to AGND pour on B where it exists, with In2 copper as the next layer.
- A tested alternative placed the critical parts before the power-entry chain: RN2 4.8 and RN3 6.2 from U2. Freerouting then stalled at 3–5 open connections. The grid finisher closed two, but its rip-up path crashed the KiCad 10 python bindings, so that variant is not committed (next action).

## Most 100 nF decouplers are within 2.1 of their supply pin; three are not

Distance from the capacitor's rail pad to the nearest IC supply pin, and from its AGND pad to its fanout via:

| Cap | IC | Rail | Kind | Pad to IC pin | AGND pad to via |
| --- | --- | --- | --- | --- | --- |
| C22 | U5 | VEE | 100 nF | 0.41 | 0.80 |
| C11 | U2 | VCC | 100 nF | 0.66 | 0.80 |
| C19 | U4 | VCC | 100 nF | 0.91 | 0.80 |
| C16 | U3 | VEE | 100 nF | 1.48 | 0.80 |
| C15 | U3 | VCC | 100 nF | 1.54 | 0.80 |
| C21 | U5 | VCC | 100 nF | 1.85 | 0.80 |
| C20 | U4 | VEE | 100 nF | 2.03 | 0.80 |
| C7 | U1 | VCC | 100 nF | 2.14 | 0.80 |
| C8 | U1 | VEE | 100 nF | 2.66 | 0.80 |
| C12 | U2 | VEE | 100 nF | **4.14** | 0.80 |
| C13 / C14 | U2 | VCC / VEE | 1 µF local | 2.01 / 4.25 | 0.80 |
| C9 / C10 | U1 | VCC / VEE | 1 µF local | 3.46 / 3.29 | 0.80 |
| C17 / C18 | U3 | VCC / VEE | 1 µF local | 2.46 / 2.40 | 0.80 |

- U2's VEE capacitor C12 at 4.14 is the weakest: the TSSOP VEE pin faces the bottom edge, where C14 and R12 already sit.
- All AGND sides go straight to In1 through a dedicated via, so the loop is set by the rail-side distance.
- Rails: VCC 152.9 mm with 7 vias and VEE 126.7 mm with 10 vias, 0.25 wide, from the C1/C2 bulk capacitors beside J4.

## REF5 and REFN5 run long to RV2 and U4 but stay on the sense class

REF5 is 62.2 mm with 2 vias, and REFN5 69.5 mm with 3 vias. Both are 0.15 tracks with 0.20 clearance. They feed the OFFSET pot RV2 (front THT), the U4 comparator thresholds, U1 and RN1. They carry DC reference current only: the 10k RV2 and the 0.05 % network. U6 REF_OUT to C5/R6/U1 is 16.1 mm with 1 via.
