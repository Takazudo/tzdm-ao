# tzdm-ao-1u mechanical report · A4 routed board (14HP)

Status: **HOLD**. The board is routed and DRC-clean, but nothing here is a physical fit result. All values are in mm. Z is depth from the panel's rear face, positive into the case. Reproduce everything with `hardware/tzdm-ao-1u/cad/build.sh`. Check with `/usr/bin/python3 hardware/tzdm-ao-1u/test/check_board.py`, which includes `check_fit.py`.

## Outputs

| Item | File |
| --- | --- |
| Shared geometry (one source for board, panel, study, checks) | `cad/layout.py` |
| Board, native KiCad, routed | `cad/tzdm-ao-1u.kicad_pcb` from `cad/gen_board.py` + `cad/route_board.py`. Rules are in `cad/tzdm-ao-1u.kicad_dru`. |
| Front panel, black anodised aluminium | `cad/tzdm-ao-1u-panel.kicad_pcb` from `cad/gen_panel.py` and `cad/panel.py` |
| Dimensioned drawings | `cad/drawings/board-front.svg`, `board-rear.svg`, `panel-front.svg`, `panel-dimensions.svg`, `stack.svg` |
| Fab outputs (Gerbers, drill, BOM/CPL, assembly drawings, renders, GLBs, hashes) | `cad/fab/`, from `cad/fab.py` |
| 3D assembly (drawing-derived parts and labelled envelopes) and its checks | `cad/fab/3d/tzdm-ao-1u-assembly.glb` and `test/assembly3d.json`, from `cad/assembly3d.py` |
| Width decision | `test/width-study.md` (mechanical) and `test/routing-attempts.md` (routing) |
| Checks with negative tests | `test/check_board.py` → `test/check-board.json`; `test/check_fit.py` → `test/check-fit.json` |

## Board: four layers, 0.8 mm, JLC04081H-3313

- Outline 70.00 × 21.60 at panel X 0.40–70.40 and Y 9.025–30.625.
- That leaves 0.45 to each rail lip of the 22.5 opening and 0.40 to each face edge.
- Stackup JLC04081H-3313: 35 / 15.2 / 15.2 / 35 µm copper, 0.0994 3313 prepreg each side of a 0.5 core, 0.799 compressed. The values come from the pinned zudo-led-block A7 record (`engineering/a7/verification/fab/optical-fr4.json`, read from the JLC impedance selector API on 2026-11-17). The 2026-12-17 static JLC impedance page lists only 1.6 mm stacks, so the 0.8 mm template was not re-read today.
- Finished thickness is 0.8 ±0.1 (JLC capabilities page).

Why 0.8 four-layer:

- Each 0.8 of board removes 0.8 of rear depth.
- The jack tails (3.5 from the seating plane) still clear the rear face by 2.7, enough for a fillet.
- The J4 header tails are 3.0 long, so they still protrude 2.2 past the front face of a 0.8 board.
- A continuous AGND plane under the precision loops is the A2 plan. A2 put it on L2 (In1); A10 moved it to L3 (In2), next to the rear ICs and summing nodes across the 0.0994 prepreg. In2 carries no tracks and fills 86 % of the board as one polygon (`board-review.md`).

Alternatives:

- **1.6 mm four-layer (JLC04161H-7628 family, listed on the 2026-12-17 page):** stiffer but 0.8 deeper.
- **1.0 mm:** a middle choice if 0.8 shows wave warp.

The 70.0 × 21.6 card hangs from three jack nuts and carries two 2 kgcm pot stop loads. That stiffness question NEEDS BENCH.

## JLCPCB capabilities, checked 2026-12-17

PCB capabilities page SHA-256 `51fb615c…aae6`, assembly page `4842fdb9…14df`:

- Multilayer 1 oz track/space 0.09/0.09. The rules allow 0.10; the routed board uses ≥ 0.15 track and ≥ 0.15 clearance.
- Via hole 0.15 minimum, 0.2 preferred. Via diameter ≥ hole + 0.1. A 0.2/0.25 hole with diameter under 0.45 costs extra.
- Multilayer PTH annular ring 0.15 minimum, 0.20 recommended.
- Pad hole-to-hole 0.45. PTH to track 0.28. Via hole to track 0.2.
- Copper to routed edge ≥ 0.2; the project uses 0.30.
- Silk text ≥ 1.0 high, 0.15 stroke. Pad to silk 0.15.
- Panel tooling: 5 mm rails, Ø2 tooling holes, Ø1 fiducials 3.85 from the panel edge.

These are entered as project minima in `cad/tzdm-ao-1u.kicad_dru`, a KiCad custom-rules file that DRC reads.

The power, signal and sense classes are net-name rules in the same file. They are not native net classes, because the shared generator owns `tzdm-ao-1u.kicad_pro` byte for byte. A negative test confirmed all three rules fire:

- a 0.20 VCC track is flagged by "class power"
- a 0.12 REF5 track by "class sense"
- a 0.08 signal track by "signal default"

| Class | Clearance | Track min / opt | Nets |
| --- | --- | --- | --- |
| Signal (default) | 0.10 rule minimum | 0.10 / 0.20 | All others |
| Power | 0.20 | 0.25 / 0.50 | AGND, VCC, VEE, POS_RAW, NEG_RAW, POS_D, NEG_D |
| Sense | 0.20 | 0.15 / 0.20 | OUT_SENSE, OUT_FB, OUT_TIP, all REF*, all `*_SJ`, all `*_TIP`, `*_PROT`, `*_CLAMP`, ATTEN/MANUAL `_G` and `_W` |

## Assembly needs JLC Standard PCBA, two sides, THT soldered among rear SMT

The assembly page lists Economic as one side only. This board needs both sides:

- The front carries 36 parts: the 5 panel THT parts, 4 indicator LEDs and 27 small SMT parts.
- The rear carries 61 parts: 54 SMT parts, 6 test pads and the J4 header.

Standard PCBA requires edge rails and fiducials and has a 70 × 70 minimum. Fiducials therefore go on the array rails, not the 1U card. See `manufacturability.md`.

THT parts:

| Part | Joints |
| --- | --- |
| J1–J3 HYCW-PJ301CM-146B | 3 × 3 |
| RV1–RV2 PTV09A | 2 × 5, including the retained tabs |
| J4 PZ254V-12-10P | 10 |

That is **29 THT joints**. All are soldered on the rear among SMT parts, except J4, whose joints are on the front.

- Every rear SMT courtyard is ≥ 0.60 from every front THT pad (measured minimum 0.600). That is a project screen, not an assembler rule.
- Wave soldering needs a pallet with that access. Otherwise expect selective or hand soldering: up to 22 hand joints.
- HYCW-PJ301CM-146B is an Extended part at JLCPCB with 150 in stock (2026-12-25).
- PTV09A has LCSC stock 8 against 2 per board.
- Both feed the A2 "zero hand joints" target as unresolved.

## Placement and routing: 97 parts, 36 front and 61 rear, fully routed

`gen_board.py` places every fitted reference from the KiCad XML netlist exactly once. Each part carries its reference, value, `tzdm-ao:` footprint ID, `/sheet-uuid/symbol-uuid` path (first unit for multi-unit parts), schematic fields and pad nets. The placement order and the routing pipeline are in `cad/README.md`; the attempt log is in `routing-attempts.md`.

- KiCad DRC with schematic parity: **0 violations, 0 unconnected, 0 parity issues**.
- Panel parts and lights are fixed by `layout.py`. Light columns: each front LED keeps a 0.40 border free of other front parts.
- Routing statistics, plane coverage, Kelvin legs and decoupling distances are in `board-review.md`.

## Panel: 14HP, 1.5 black anodised aluminium, white print

- Outline 70.80 × 39.65, thickness 1.5. The design follows the [style of all tzdm panels](https://tzdm.zudolab.dev/docs/architecture/panels/).
- Openings:
  - Two slots 10.28 × 3.2 for M3 at (64.755, 3.0) top right and (6.045, 36.65) bottom left, with 0.90 of metal beside them.
  - Ø7.0 jack bores at J1 (9.50, 14.608), J2 (9.50, 25.042) and J3 (64.20, 19.50).
  - Ø6.8 pot bores at RV1 (27.60, 19.50) and RV2 (47.60, 19.50).
  - Ø2.2 light bores at D9 (17.40, 11.60), D14 (17.40, 28.90), D19 (62.20, 28.60) and D20 (66.20, 28.60).
- Every panel hole centre coincides with its part axis to 0.0000 in the checker's measurement (tolerance 0.05). A 0.2 hole shift is rejected by `check_board.py`.
- Print: names, the logo, and lines round the parts and along the signal path. All positions come from `cad/layout.py`; `cad/panel.py` holds the names. Nothing is printed on the rear.
- Jack nuts: black for IN and CV, red for OUT.
- Panel DRC: 0 violations. The library-link checks are set to ignore because the holes are generated NPTH footprints with no library. The black mask in the KiCad file only makes its pictures look like the metal.

No panel has been made. Panel maker, print method, tolerances and file format are open.

## Depth and tolerance stack

From `cad/stack_drawing.py`, also drawn in `cad/drawings/stack.svg`.

| Quantity | Nominal | Worst | Basis |
| --- | --- | --- | --- |
| Board front face | 10.0 | ±0.15 | Jack body 9.0 and its step 1.0 (7.9 × 6.2, wider than the hole); the panel lies on the step (HOAUC PJ-301CM drawing, NEEDS BENCH) |
| Thread past nut (M6, 4.6 thread in front of the step) | 0.70 | 0.30 | Panel 1.5±0.1 (tolerance is a trial), washer 6 × 9 × 0.5 from a seller table, nut 1.9 by the HOAUC drawing, its tolerance ±0.1 is a trial |
| Nut start past the step | 2.00 | 1.75 | The nut lands fully on thread |
| Pot body to panel rear | 4.00 | 3.35 | PTV09A depth 6.0±0.5 |
| Pot shaft free in front of panel | 8.50 | 7.75 | L = 20±0.5 from the seating plane. Knob on the 7.0 flat leaves ≥ 0.5 skirt gap. |
| Light guide, flush face | 11.00 | | LED top Z 9.5 to the front face; Ø1.8 guide in a Ø2.2 bore |
| Light bore radial clearance | 0.20 | 0.05 | 0.10 alignment + 0.05 radius loss (A2) |
| Jack bore radial | | 0.275 | Ø7.0 −0.1 vs Ø6.15, 0.10 axis error |
| Pot bore radial | | 0.15 | Ø6.8 −0.1 vs Ø6.0, 0.20 axis error |
| Jack tail past board rear | 2.70 | | Terminal 3.5 from the seating plane |
| Bare electronics depth | **19.3** | **19.75** | J4 header 8.5 (2.5 insulator + 6.0 pins, ±0.2) on the rear face; rear SMT envelope ≤ 2.5 |
| Installed (mated 10-pin IDC socket + bend) | **39.0** | **42.15** | Würth 61201023021 socket with strain relief: 2.5 insulator + 6.9 body + 8.8 relief (scaled) = 18.2 (19.1); bend 10/12 is a trial |

Light guides are not in the BOM: the part, retention, bleed baffles and colour are open. Without guides the LEDs sit 9.5 behind a 1.5 bore, which NEEDS BENCH for visibility.

Rails and screws:

- Front: no part enters the rail-lip zone behind the panel; the board is 0.45 inside each lip.
- Front screw heads (Ø5.5 trial) clear every knob, plug and nut by more than 5 at either end of their slots.

Neighbours:

- The board is 0.40 inside each face edge. Panel-part and light courtyards are ≥ 0.80 inside the board edge in X; all other courtyards are ≥ 0.30.
- J1/J2 plug barrels (Ø8) are 5.50 from the left face edge; the J3 barrel is 2.60 from the right.
- Oversized neighbouring knobs or angled plugs are not covered.

Support: the board is carried by the three jack nuts clamping the panel against the jack bodies. The pots are bushingless and have no panel fixing. Their stop torque (2 kgcm) passes through the pot pins and the board into the jacks. A standoff does not fit inside the rail opening. This NEEDS BENCH.

Rear power: J4 is an XFCN PZ254V-12-10P unboxed 2×5 header on the rear, between the RV1 and RV2 mounting tabs. Pin 1 is at panel X 36.33, Y 24.905; its rows run up to pins 9/10 at Y 14.745.

- Eurorack 10-pin bus: pins 1–2 NEG_RAW (−12 V, red stripe, at the bottom), 3–8 AGND, 9–10 POS_RAW.
- The cable leaves straight back: the Würth 61201023021 reference socket (17.38 × 6.0 body, 1.0 × 3.70 key on one long side) reaches 18.2 above the rear with its strain relief (scaled), then a 10 bend volume.
- The header is unshrouded, so the socket can be fitted reversed or offset. D1/D2 block a reversed cable; a socket shifted by a row shorts bus rails through J4 copper ahead of D1/D2. See the offline fault matrix in `hardware/shared/test/connector/j4-connector.json`.
- The 6.0 socket body clears the RV1/RV2 tab pads by 0.5 (0.25 worst). The polarising key, on whichever side the cable crimp puts it, overlaps the RV1.5 or RV2.4 tab in plan, so the tabs are cut after soldering. At the 2.0 cut the worst-case margin below the socket face is −0.1 with an assumed ±0.3 cut; `j4-connector.json` recommends a cut of at most 1.6.

## 3D: drawing-derived assembly passes every check, with holds

`cad/assembly3d.py` builds `fab/3d/tzdm-ao-1u-assembly.glb` and `test/assembly3d.json` from the board and panel files it is given (`--board`, `--panel`; defaults are the committed files), so a rerouted board is picked up by rerunning it. The part geometry, its sources and every check live in `hardware/shared/gen/model_geometry.py`, shared with 3U. `--check` rebuilds in a temp directory, requires byte equality with the committed GLB, report and manifest entry, re-runs the negative cases and checks the receipts. Run it with `/usr/bin/python3` (pcbnew and trimesh). `check_board.py` runs the same build.

Fidelity per part (receipts in `circuit/cad-receipts/geom-*.receipt.json`; none is vendor CAD and none is fit proof):

| Part | Fidelity | Dimensional source | What is modelled |
| --- | --- | --- | --- |
| RV1, RV2 PTV09A-4225F-B103 (25 mm F shaft, 12 mm flat) | derived | Bourns PTV09 01/25, PDF index 1, PTV09A-4 side and rear views, F-type table | Housing 10.0 wide, axis 5.5 below its top, 6.8 deep; 1.2 front plate/lugs; Ø6 shaft to L = 25 with a 12 mm flat to 4.5 |
| J1–J3 HYCW-PJ301CM-146B | derived | HOAUC drawing HYC-2610161150, PJ-301CM (LCSC mirror), PDF index 0 | Body 9 × 10.5 (axis 5.7 from the top, 4.8 from the bottom), 9 deep; step 7.9 × 6.2 × 1.0; M6 thread to 5.6; sleeve tab 0.8 × 1.6 |
| J4 PZ254V-12-10P | derived | XFCN PZ254V-12-XX drawing rev A1 (LCSC mirror) | Insulator 12.7 × 5.0 × 2.5; 0.64 pins 6.0 above it and 3.0 tails below the seating face |
| D9, D14, D19 XL-1005UWC; D20 APG1005SEC/E-T | derived | XINGLIGHT XL-1005UWC data sheet (LCSC mirror) / Kingbright DSAM9600 V.10A, package dimensions | 1.0 × 0.5 × 0.4 (white), × 0.2 (red) |
| Mated 10-pin IDC socket and cable bend | envelope | Würth 61201023021 rev 001.001: 17.38 ± 0.15 × 6.0 body, key 1.0 × 3.70 drawn on both sides, body 6.9; strain relief 8.8 scaled, mated top 18.2 (19.1); bend 10 (12) trial | Box over the header |
| Jack nuts and washers | envelope | Nut: A2 trial 1.8 × Ø8, UNSOURCED. Washer 6 × 9 × 0.5: seller table | Rings in front of the panel |
| Through-board leads (pots, jacks) | envelope | Pad copper × the drawn lead length (3.8, 3.5); RV1/RV2 tabs cut to 2.0 past the rear face | Boxes through the board |
| All other parts | envelope | Courtyard × `ENVELOPE_HEIGHT` (sourced or class maximum) | Boxes |

The footprint-to-board transform (B side mirrors local y, then the KiCad rotation) is checked against every board pad position at build time. Results (`test/assembly3d.json`):

| Check | Result |
| --- | --- |
| Body collisions part vs part, vs board, vs panel | none; closest depth-overlapping pair D7 to RV1 housing 0.175 |
| Panel axes (pots, jacks, LEDs to their bores) | 0.000 offset everywhere (limit 0.05) |
| Bore radial clearance, nominal / worst | jacks 0.50 / 0.275, pots 0.40 / 0.15 |
| LED to light bore | 0.000 offset; Ø1.8 guide column (9.6 long, 9.8 for the red LED) clear of every body by ≥ 0.77 |
| J4 mated socket | no rear body within 1.0 of the IDC socket outline at socket height (after the RV1/RV2 tab cut); TP3 lies under the outline at board level (reach it with the cable off); socket inside the board outline |
| Pot shaft beyond the panel front, nominal / worst | 13.50 / 12.75; flat starts 1.50 / 0.75 in front of the panel; knob engagement 12.0 |
| Jack thread beyond the panel front | 3.0; thread past the trial nut 0.70 / 0.20; the step reaches 0.85 over the edge of its hole and the washer covers it by 0.50, both with the thread at the side of the hole |
| Pot body front to the panel rear | 2.00 nominal, 1.35 worst with an assumed ±0.5 |
| Depth, bare / installed | 19.3 / 39.0 nominal, 19.75 / 42.15 worst (equal to the stack above) |

Negative cases, each rejected: jack shifted 0.3, pot shifted 0.5, LED shifted 0.3, panel moved 1.5 towards the board, a body in a light column, a rear body beside the J4 socket, an SMD under a pot, a pot shaft 6 mm shorter.

Holds:

- **PTV09A depth.** The drawing's side view dimensions 6.8 from the L datum (the seating face) to the housing front, plus 1.2 lugs. The "6.0 ± 0.5" on the same view is the vertical height of the rear step, not a depth. The stack above and `fact-ptv09a-4020f-b103-drawing-4` read it as the depth (pot front 4.0 behind the panel). The model uses 6.8 + 1.2, which leaves 2.0. The owner fact and `stack_drawing.py` need review.
- Scaled from line work, not dimensioned: the PTV09A body bottom (5.5 below the axis), its front plate/lug height and its terminal tip projection.
- The bend of the jack sleeve tab and the pitch of its thread are not on the drawing.
- The IDC socket outline is the Würth drawing; its strain-relief height is scaled and the real cable's socket is unchecked. The bend volume is a trial. The PZ254V drawing is an LCSC-hosted mirror, so its dimensions are NEEDS BENCH.
- Light guides, knobs and plug barrels are not modelled.

`kicad-cli` still places no component bodies here (no KiCad stock 3D library, and the shared WRLs are not dimensionally faithful), so the board in the GLB is a bare export with pads and mask. The panel is drawn by the panel generator: black metal and white print.
