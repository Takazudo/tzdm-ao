# tzdm-ao-3u mechanical report · A5 phase B (routed, 4HP)

**HOLD.** Routed and DRC-clean (see [route/ROUTING.md](route/ROUTING.md) and [BOARD-REVIEW.md](BOARD-REVIEW.md)), but there are no physical samples. Every margin below comes from the committed scripts, in mm. The frame is the panel front view, with X to the right and Y down from the panel's top-left corner. Z is measured from the panel back, positive into the case. Regenerate everything with `bash hardware/tzdm-ao-3u/cad/gen/build.sh` and check it with `/usr/bin/python3 hardware/tzdm-ao-3u/test/check_fit.py` and `test/check_board.py`.

## Width: 4HP, 19.20 card, regular outline (3HP fitted but did not route)

[test/width-study.md](../test/width-study.md) has the full per-side margin table. 2HP fails with the shared parts. The PTV09A body (10.0) is −0.20 per side inside the 9.80 face. The pot courtyard is −2.15 per side even on a card as wide as the face. The Ø10 knob is −0.22 per side to the 10.16 pitch. The A2 slim and perpendicular alternatives stay rejected, with the margins from FIT.md (2P jack courtyard −0.25, 2S pot edge −0.25).

3HP (14.25 card) passed every mechanical check, but only with the ±0.10 precision outline, and it did not route. Ten documented freerouting attempts left at least 5 connections open ([route/ROUTING.md](route/ROUTING.md)). The precision outline would also have needed a board of at least 50 × 50 with three tooling holes, which only an array could provide. The variant therefore steps to 4HP, the A5 width ceiling. 4HP passes every check at the regular ±0.20. Its worst margin is the card inside the face: +0.05 per side at ±0.20 and +0.15 at ±0.10. `check_fit.py` now uses the regular tolerance.

Sources: Doepfer A-100 mechanical page (panel height 128.5, 2HP 9.80, 4HP 20.00, 2 mm aluminium, M3×6 oval-head screws, hole pitch on the 5.08 grid). Elby Designs Eurosynth mechanical specification (3HP actual 14.90, maximum PCB height 110; the height limit still applies). JLCPCB PCB capabilities read 2026-12-17 (re-read 21:12 UTC for phase B; see BOARD-REVIEW.md): outline ±0.10 precision / ±0.20 regular, thickness ±0.1 below 1.0 mm and ±10 % above, copper to routed edge ≥0.2, multilayer trace/space 0.09, via 0.15/0.25, annular ring 0.15 minimum.

## Card and stack-up

- Card: 19.20 × 108.00, X 0.40–19.60, Y 10.25–118.25. That leaves 1.00 per end inside the 110 rail opening and 0.05 per side inside the 20.00 face after 0.05 face loss, 0.20 regular outline and 0.10 alignment.
- Stack-up: 4-layer 0.8 mm JLC04081H-3313 (F 35 µm, 3313 prepreg 0.0994, In1 15.2 µm, 0.5 core, In2, 3313, B), ENIG. The parameters come from the pinned zudo-led-block A7 record of the JLC impedance template, compression thickness 0.7992. The order form's default for 4L 0.8 mm is JLC04081H-7628, so the stack-up must be selected explicitly. The core εr (4.5) is a placeholder.
- Why 0.8 mm 4-layer: every mm of card adds to rear depth, and an inner layer can be a continuous AGND under the summing and Kelvin loops. Phase B puts it on In2, next to B (BOARD-REVIEW.md, layer use). 1.0 mm would add 0.2 depth and stiffness. 1.6 mm would add 0.8 depth and move the jack lead projection. Neither is needed for the 108 mm card, which the standoff supports.
- Design rules: `tzdm-ao-3u.kicad_dru`. JLC minimums plus margin, and power, sense and lamp rules written as net-name conditions. The net classes cannot go in the `.kicad_pro`, because that file belongs to `hardware/shared/gen/generate.py` and `a3.sh` checks it for drift.

## Placement: F side carries the panel parts and lamp networks

| Side | Parts | Content |
| --- | --- | --- |
| F (panel side) | 30 (25 SMD, 5 THT) | RV1, RV2, J1–J3 at the stations. Lamps D9, D14, D19, D20. Bridges D5–D8, D10–D13 and D15–D18, and lamp dividers R19–R27, beside their lamps. This keeps LED loops off the B side. |
| B (rear) | 67 (66 SMD incl. 6 test pads, J4 THT) | All ICs, the remaining passives and power entry. J4 is an XFCN PZ254V-12-10P unboxed 2×5 header in the left strip beside J1, rows along Y: pins 9/10 (+12 V) at frame Y 55.1, pins 1/2 (−12 V, red stripe) at Y 65.26, pin column X 2.0 / 4.54. |
| Board only | MH1 | Ø3.2 NPTH at (10.00, 31.45) for an M3 × 9.0 hex standoff, with a Ø6.6 keepout on both sides. |

Stations: RV1 Y 20, RV2 42, J1 64, J2 84, J3 104, all on X 10.00. Lamps sit 9.4 below each jack. The OUT and CLIP lamps are split ±2.0, up from A2's ±1.9: at ±1.9 the lamp guide cleared D17 by only 0.05. KiCad courtyards measure 2.405 pot-to-edge, including the courtyard stroke, after the budget. Lamp guides clear neighbouring bodies by ≥0.15.

Assembly: JLCPCB Standard PCBA is required. It is the only two-sided service, and it needs a 70 × 70 minimum, rails and fiducials. A 5 × 1 array with 2 mm gaps and 5 mm rails is 114.0 × 118. Fiducials go on the rails. There are 6 THT parts with 29 PTH joints (pots 2 × 5 including tabs, jacks 3 × 3, J4 10). JLC lists THT as wave-soldered, but B carries SMD on the wave side. Expect selective soldering or a pallet, or 29 hand joints if THT is declined.

## Panel: 4HP, 2.0 black anodised aluminium, white print

`tzdm-ao-3u-panel.kicad_pcb` is one panel, not an array. It is 20.00 × 128.50 in 2.0 black anodised aluminium, with white print on the front. The design follows the [style of all tzdm panels](https://tzdm.zudolab.dev/docs/architecture/panels/). No panel has been made; the panel maker, the print method and the file format are open.

- Holes: pot Ø6.80, jack Ø6.80 (6.60 goes negative under the worst axis error), lamp Ø2.20, standoff screw Ø3.40.
- Two slots 5.7 × 3.2 for the M3 screws at (16.495, 3.0) top right and (3.505, 125.5) bottom left, with 0.65 of metal beside them.
- Print: names, the logo, and lines round the parts and along the signal path. All positions come from `gen/layout.py`; `gen/panel.py` holds the names. Nothing is printed on the rear.
- Jack nuts: black for IN and CV, red for OUT.
- The axis check finds every panel bore centred on its part to 0.000 (limit 0.05).

## Tolerance and depth stack (`test/depth-stack.json`, `drawings/stack.svg`)

| Item | Nominal | Worst |
| --- | --- | --- |
| Card F face Z (9.0 jack seat ±0.3) | 9.0 | 9.3 |
| Card B face Z | 9.8 | 10.2 |
| THT lead tips (3.5 terminal) | 12.5 | 12.9 |
| Bare electronics including the J4 header (2.5 insulator + 6.0 pins, ±0.2) | 18.3 | 18.9 |
| Installed with a mated 10-pin IDC socket and bend volume (Würth 61201023021 with strain relief 18.2/19.1, scaled; bend trial 10/12) | 38.0 | 41.3 |
| Pot shaft beyond panel front (L 20 ±0.5) | 9.0 | 8.1 |
| Jack thread beyond panel front (4.5 ±0.15) | 2.5 | 2.25 |
| Thread spare after 0.3 washer and 1.8 nut (assumed) | 0.4 | 0.05 |
| Light guide length, white / red lamp (0.5 / 0.2 high) | 10.5 / 10.8 | 10.9 / 11.2 |
| Radial: pot shaft in Ø6.8 | 0.40 | 0.15 |
| Radial: jack thread in Ø6.8 | 0.40 | 0.075 |
| Radial: Ø1.8 guide in Ø2.2 | 0.20 | 0.05 |
| Radial: M3 in Ø3.4 | 0.20 | 0.05 |

The worst radial values include 0.1 bore undersize and the card-to-panel axis error (0.2 for pot and jack, 0.1 for guide and screw).

Board-to-panel support: the three jack nuts clamp the jack bodies (9.0 depth) against the panel back. The bushingless PTV09A pots carry no panel load. An M3 hex standoff, 9.0 mm long, at Y 31.45 between the pots takes knob push and pull loads. Its length must equal the jack seat: a longer standoff lifts the jacks off the panel. Its front screw head (assumed Ø5.5, 28.7–34.2) covers printed lines but no name. Neighbour clearance: the Ø10 knob has 4.86 per side to the 20.32 pitch boundary (after 0.30), the Ø8 plug barrel 5.86. Front sweep after 0.6 allowance: 11.4–12.4 between neighbouring knob and plug circles.

Rails: no Doepfer source gives rail lip dimensions. A2's 0.15 lip uncertainty is covered by the 1.00 per end. Check with screws seated and rear rails present.

## 3D assembly preview: every check passes, with holds (`cad/assembly/`, `test/assembly3d.json`)

`/usr/bin/python3 hardware/tzdm-ao-3u/cad/gen/assembly3d.py` builds `cad/assembly/tzdm-ao-3u-assembly.glb` (card, panel and part models) and `cad/assembly/manifest.json` from the card and panel files it is given (`--board`, `--panel`). `--check` rebuilds in a temp directory and requires byte equality. The outputs live outside `cad/fab/` because `gen/fab.py` replaces that directory as a whole. `gen/build.sh` runs it last. The geometry and checks are shared with 1U in `hardware/shared/gen/model_geometry.py`; receipts are in `circuit/cad-receipts/geom-*.receipt.json`.

- **Drawing-derived:** PTV09A housing, front plate and D-shaft; WQP518MA body, collar, M6 bushing and sleeve tab; the PZ254V-12-10P insulator, pins and tails; the 0402 LEDs. Their dimensions and sources are listed in `hardware/tzdm-ao-1u/test/mechanical.md`.
- **Labelled envelopes:** every other part (courtyard × sourced or class height), through-card leads, the MH1 M3 standoff (Ø6.35 across corners, 9.0), trial jack nuts and washers, the mated 10-pin IDC socket (Würth 61201023021 outline, key drawn on both sides, strain-relief height scaled) and the trial bend volume.

| Check | Result |
| --- | --- |
| Body collisions part vs part, vs card, vs panel | none |
| Panel axes (pots, jacks, LEDs) | 0.000 offset (limit 0.05) |
| Bore radial, nominal / worst | 0.40 / 0.075 jacks, 0.40 / 0.15 pots |
| Light guide column (Ø1.8 trial, centred in the bore) | D9, D14 clear by 0.45. D19 and D20 overlap the **courtyard envelopes** of D16/D17 by up to 0.15; the bodies are not modelled, so this is a hold, not a collision |
| J4 mated socket | no rear body within 1.0 at socket height; R2 lies under the socket outline at board level. The 6.0 body overhangs the card edge by 0.13 and stays 0.27 inside the panel face. A key on the pin-1 column side projects 0.73 (1.18 worst) beyond the panel face into the neighbour's space at 12.3–19.2 behind the panel (`hardware/shared/test/connector/j4-connector.json`). J4 tails reach 2.2 in front of the card face, clear of the J1 body |
| Pot shaft beyond the panel front, nominal / worst | 14.00 / 13.10; knob engagement 7.0 |
| Jack bushing beyond the panel front | 3.5; thread past the trial nut 1.40 / 0.70 |
| Pot body front to the panel rear | **1.00 / 0.20** (6.8 + 1.2 housing, assumed ±0.5: hold) |
| Depth, bare / installed | 18.3 / 38.0 nominal, 18.9 / 41.3 worst (equal to the stack above) |

Negative cases, each rejected: jack shifted 0.3, pot shifted 0.5, LED shifted 0.3, panel moved 1.5 towards the card, a body in a light column, a rear body beside the J4 socket, an SMD under a pot, a pot shaft 6 mm shorter.

Holds:

- **PTV09A depth.** The drawing's side view gives 6.8 + 1.2 lugs from the seating face. `check_board.py` and `stack.py` use the vertical "6.0 ± 0.5" as the depth (pot front 3.0 behind the panel). The model leaves 1.0 to the panel rear.
- **Jack thread.** `stack.py` counts 4.5 − 2.0 = 2.5 of thread in front of the panel. The drawing puts the 1.0 collar inside the 2.0 panel, so 3.5 projects, and the spare past the nut is 1.0 larger than the table above. That is conservative, but the stack needs review.
- Scaled or trial: PTV09A body bottom, front-plate height and lead tips; WQP518MA nut, washer and terminal sections; IDC socket strain-relief height (scaled) and the real cable's socket; bend volume; standoff size. The PZ254V drawing is an LCSC-hosted mirror, so its dimensions are NEEDS BENCH.
- The front M3 screw, knobs and light guides are not modelled.

## Open before release

- The shared WRL models are still not usable for fit (the pot WRL is a box centred on the board plane, the jack WRL a box on the bushing axis), and stock STEP models are not installed, so 64 card parts export without a model (`fab/3d-manifest.json`). The assembly preview above uses drawing-derived geometry instead; it is a check aid, not fit proof.
- Not yet sourced: SS14 (SMA) body height (rear depth assumes 2.5), WQP518MA nut, washer and thread pitch, M3 head size, standoff and light-guide parts.
- The Bourns 1.8 × 2.2 recommended tab slot must run along Y. Run along X, the pad span grows to 13.4. That was negative at 3HP; at 4HP it has margin, but the Y slot is kept.
