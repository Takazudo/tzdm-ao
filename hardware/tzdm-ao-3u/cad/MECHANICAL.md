# tzdm-ao-3u mechanical report · A5 phase A (placement, not routed)

**HOLD.** Placement and panel study only: there are no tracks, zones or physical samples. Every margin below comes from the committed scripts, in mm. The frame is the panel front view, with X to the right and Y down from the panel's top-left corner. Z is measured from the panel back, positive into the case. Regenerate everything with `bash hardware/tzdm-ao-3u/cad/gen/build.sh` and check it with `/usr/bin/python3 hardware/tzdm-ao-3u/test/check_fit.py`.

## Width: 3HP, 14.25 card, precision outline required

[test/width-study.md](../test/width-study.md) has the full per-side margin table. 2HP fails with the shared parts. The PTV09A body (10.0) is −0.20 per side inside the 9.80 face. The pot courtyard is −2.15 per side even on a card as wide as the face. The Ø10 knob is −0.22 per side to the 10.16 pitch. The A2 slim and perpendicular alternatives stay rejected, with the margins from FIT.md (2P jack courtyard −0.25, 2S pot edge −0.25). 3HP passes every check only with JLCPCB's ±0.10 precision CNC outline. At the regular ±0.20 the best card (14.25) is −0.025 per side, so the order must specify precision routing. 4HP (19.20 card) passes at both tolerances and remains the fallback.

Sources: Doepfer A-100 mechanical page (panel height 128.5, 2HP 9.80, 4HP 20.00, 2 mm aluminium, M3×6 oval-head screws, hole pitch on the 5.08 grid). Elby Designs Eurosynth mechanical specification (3HP actual 14.90, maximum PCB height 110). JLCPCB PCB capabilities read 2026-12-17: outline ±0.10 precision / ±0.20 regular, thickness ±0.1 below 1.0 mm and ±10 % above, copper to routed edge ≥0.2, multilayer trace/space 0.09, via 0.15/0.25, annular ring 0.15 minimum.

## Card and stack-up

- Card: 14.25 × 108.00, X 0.325–14.575, Y 10.25–118.25. That leaves 1.00 per end inside the 110 rail opening and 0.075 per side inside the face after 0.05 face loss, 0.10 outline and 0.10 alignment.
- Stack-up: 4-layer 0.8 mm JLC04081H-3313 (F 35 µm, 3313 prepreg 0.0994, In1 15.2 µm, 0.5 core, In2, 3313, B), ENIG. The parameters come from the pinned zudo-led-block A7 record of the JLC impedance template, compression thickness 0.7992. The order form's default for 4L 0.8 mm is JLC04081H-7628, so the stack-up must be selected explicitly. The core εr (4.5) is a placeholder.
- Why 0.8 mm 4-layer: every mm of card adds to rear depth, and L2 can be a continuous AGND under the summing and Kelvin loops (FIT routing plan). 1.0 mm would add 0.2 depth and stiffness. 1.6 mm would add 0.8 depth and move the jack lead projection. Neither is needed for the 108 mm card, which the standoff supports.
- Design rules: `tzdm-ao-3u.kicad_dru`. JLC minimums plus margin, and power, sense and lamp rules written as net-name conditions. The net classes cannot go in the `.kicad_pro`, because that file belongs to `hardware/shared/gen/generate.py` and `a3.sh` checks it for drift.

## Placement: F side carries the panel parts and lamp bridges

| Side | Parts | Content |
| --- | --- | --- |
| F (panel side) | 21 (16 SMD, 5 THT) | RV1, RV2, J1–J3 at the stations. Lamps D9, D14, D19, D20. Bridges D5–D8, D10–D13 and D15–D18 beside their lamps, keeping LED loops off the B side. |
| B (rear) | 76 (75 SMD incl. 6 test pads, J4 THT) | All ICs, passives and power entry. J4 B3B-PH-K top entry at pin row Y 53.6. |
| Board only | MH1 | Ø3.2 NPTH at (7.45, 31.45) for an M3 × 9.0 hex standoff, with a Ø6.6 keepout on both sides. |

Stations: RV1 Y 20, RV2 42, J1 64, J2 84, J3 104, all on X 7.45. Lamps sit 9.4 below each jack. The OUT and CLIP lamps are split ±2.0, up from A2's ±1.9: at ±1.9 the lamp guide cleared D17 by only 0.05. KiCad courtyards measure 0.03 pot-to-edge, including the courtyard stroke, after a 0.30 budget. Lamp guides clear neighbouring bodies by ≥0.15.

Assembly: JLCPCB Standard PCBA is required. It is the only two-sided service, and it needs a 70 × 70 minimum, rails and fiducials. A 5 × 1 array with 2 mm gaps and 5 mm rails is 89.25 × 118. Fiducials go on the rails. There are 6 THT parts with 22 PTH joints (pots 2 × 5 including tabs, jacks 3 × 3, J4 3). JLC lists THT as wave-soldered, but B carries SMD on the wave side. Expect selective soldering or a pallet, or 22 hand joints if THT is declined.

## Panel: 3HP FR-4, all openings are NPTH

`tzdm-ao-3u-panel.kicad_pcb` is one panel, not an array. It is 14.90 × 128.50 in 1.6 FR-4, with black mask, white front silk and no copper.

- Holes: pot Ø6.80, jack Ø6.80 (6.60 goes negative under the worst axis error), lamp Ø2.20, standoff screw Ø3.40. Fixing slots are 3.20 × 4.20 at (7.5, 3.0) and (7.5, 125.5), on the Doepfer grid with ±0.5 horizontal float.
- Front silk: "tzdm ao". ATTEN scale − 0 +, OFFSET scale −5 0 +5 (ticks at ±140° and ±70°). Jack labels IN, CV, OUT. Lamp rings, with OUT and CLIP under the split pair.
- Rear silk: identification and TOP marker.
- The axis check finds every panel bore centred on its part to 0.000 (limit 0.05).

## Tolerance and depth stack (`test/depth-stack.json`, `drawings/stack.svg`)

| Item | Nominal | Worst |
| --- | --- | --- |
| Card F face Z (9.0 jack seat ±0.3) | 9.0 | 9.3 |
| Card B face Z | 9.8 | 10.2 |
| THT lead tips (3.5 terminal) | 12.5 | 12.9 |
| Bare electronics including PH header (6.0, +0.5 allowance) | 15.8 | 16.7 |
| Installed with mated PHR-3 and bend volume (A2 8/10, worst 8.5/12) | 27.8 | 30.7 |
| Pot shaft beyond panel front (L 20 ±0.5) | 9.4 | 8.44 |
| Jack thread beyond panel front (4.5 ±0.15) | 2.9 | 2.59 |
| Thread spare after 0.3 washer and 1.8 nut (assumed) | 0.8 | 0.39 |
| Same spare on a 2.0 Doepfer aluminium panel | 0.4 | 0.05 |
| Light guide length, white / red lamp (0.5 / 0.2 high) | 10.1 / 10.4 | 10.56 / 10.86 |
| Radial: pot shaft in Ø6.8 | 0.40 | 0.15 |
| Radial: jack thread in Ø6.8 | 0.40 | 0.075 |
| Radial: Ø1.8 guide in Ø2.2 | 0.20 | 0.05 |
| Radial: M3 in Ø3.4 | 0.20 | 0.05 |

The worst radial values include 0.1 bore undersize and the card-to-panel axis error (0.2 for pot and jack, 0.1 for guide and screw).

Board-to-panel support: the three jack nuts clamp the jack bodies (9.0 depth) against the panel back. The bushingless PTV09A pots carry no panel load. An M3 hex standoff, 9.0 mm long, at Y 31.45 between the pots takes knob push and pull loads. Its length must equal the jack seat: a longer standoff lifts the jacks off the panel. Its front screw head (assumed Ø5.5, 28.7–34.2) clears the ATTEN title and the OFFSET "0" by about 0.2. Neighbour clearance: the Ø10 knob has 2.32 per side to the 15.24 pitch boundary, the Ø8 plug barrel 3.32. Front sweep after 0.6 allowance: 11.4–12.4 between neighbouring knob and plug circles.

Rails: no Doepfer source gives rail lip dimensions. A2's 0.15 lip uncertainty is covered by the 1.00 per end. Check with screws seated and rear rails present.

## Open before routing or release

- The 3D models are not usable for fit. The pot WRL is a box centred on the board plane, so it pokes through B. The jack WRL is a box on the bushing axis. Stock STEP models (`KICAD10_3DMODEL_DIR`) are not installed, so the STEP export holds bare boards only.
- Not yet sourced: SS14 (SMA) body height (rear depth assumes 2.5), WQP518MA nut, washer and thread pitch, M3 head size, standoff and light-guide parts.
- The Bourns 1.8 × 2.2 recommended tab slot must run along Y. Run along X, the pad span grows to 13.4 and the 3HP pad-to-edge margin goes negative.
