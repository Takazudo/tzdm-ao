# tzdm-ao-1u mechanical report · A4 routed board (14HP)

Status: **HOLD**. The board is routed and DRC-clean, but nothing here is a physical fit result. All values are in mm. Z is depth from the panel's rear face, positive into the case. Reproduce everything with `hardware/tzdm-ao-1u/cad/build.sh`. Check with `/usr/bin/python3 hardware/tzdm-ao-1u/test/check_board.py`, which includes `check_fit.py`.

## Outputs

| Item | File |
| --- | --- |
| Shared geometry (one source for board, panel, study, checks) | `cad/layout.py` |
| Board, native KiCad, routed | `cad/tzdm-ao-1u.kicad_pcb` from `cad/gen_board.py` + `cad/route_board.py`. Rules are in `cad/tzdm-ao-1u.kicad_dru`. |
| Front panel as an FR-4 board | `cad/tzdm-ao-1u-panel.kicad_pcb` from `cad/gen_panel.py` |
| Dimensioned drawings | `cad/drawings/board-front.svg`, `board-rear.svg`, `panel-front.svg`, `panel-rear.svg`, `stack.svg` |
| Fab outputs (Gerbers, drill, BOM/CPL, assembly drawings, renders, GLBs, hashes) | `cad/fab/`, from `cad/fab.py` |
| 3D envelope assembly and checks | `cad/fab/3d/tzdm-ao-1u-assembly.glb` and `test/assembly3d.json`, from `cad/assembly3d.py` |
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
- The JST PH series is rated for 0.8–1.6 boards.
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

- The front carries 34 parts: the 5 panel THT parts, 4 indicator LEDs and 25 small SMT parts.
- The rear carries 63 parts: 56 SMT parts, 6 test pads and the J4 header.

Standard PCBA requires edge rails and fiducials and has a 70 × 70 minimum. Fiducials therefore go on the array rails, not the 1U card. See `manufacturability.md`.

THT parts:

| Part | Joints |
| --- | --- |
| J1–J3 WQP518MA | 3 × 3 |
| RV1–RV2 PTV09A | 2 × 5, including the retained tabs |
| J4 B3B-PH-K | 3 |

That is **22 THT joints**. All are soldered on the rear among SMT parts, except J4, whose joints are on the front.

- Every rear SMT courtyard is ≥ 0.60 from every front THT pad (measured minimum 0.605). That is a project screen, not an assembler rule.
- Wave soldering needs a pallet with that access. Otherwise expect selective or hand soldering: up to 22 hand joints.
- WQP518MA has only consignment JLC codes and LCSC stock 0 (owner bundle, 2026-12-17).
- PTV09A has LCSC stock 8 against 2 per board.
- Both feed the A2 "zero hand joints" target as unresolved.

## Placement and routing: 97 parts, 34 front and 63 rear, fully routed

`gen_board.py` places every fitted reference from the KiCad XML netlist exactly once. Each part carries its reference, value, `tzdm-ao:` footprint ID, `/sheet-uuid/symbol-uuid` path (first unit for multi-unit parts), schematic fields and pad nets. The placement order and the routing pipeline are in `cad/README.md`; the attempt log is in `routing-attempts.md`.

- KiCad DRC with schematic parity: **0 violations, 0 unconnected, 0 parity issues**.
- Panel parts and lights are fixed by `layout.py`. Light columns: each front LED keeps a 0.40 border free of other front parts.
- Routing statistics, plane coverage, Kelvin legs and decoupling distances are in `board-review.md`.

## Panel: 14HP, 1.6 FR-4, 13 holes, silk artwork only

- Outline 70.80 × 39.65. No copper anywhere, so copper/mask conflicts cannot arise.
- NPTH holes:
  - 4 × Ø3.2 at X 7.50 / 63.38, Y 3.00 / 36.65.
  - Ø6.6 jack bores at J1 (9.50, 14.608), J2 (9.50, 25.042) and J3 (64.20, 19.50).
  - Ø6.8 pot bores at RV1 (27.60, 19.50) and RV2 (47.60, 19.50).
  - Ø2.2 light bores at D9 (17.40, 11.60), D14 (17.40, 28.90), D19 (62.20, 28.60) and D20 (66.20, 28.60).
- Every panel hole centre coincides with its part axis to 0.0000 in the checker's measurement (tolerance 0.05). A 0.2 hole shift is rejected by `check_board.py`.
- Front silk:
  - lowercase "tzdm" and "ao"
  - ATTEN with − 0 +
  - OFFSET with −5 0 +5 at ±140° from 12 o'clock (PTV09A 280° mechanical travel)
  - jack labels IN, CV (offset CV) and OUT
  - LVL and CLIP under the OUT lights
  - "1u · 14hp"
  - nut rings and light-bore rings
- Rear silk: identity and the J4 pinout (1 NEG, 2 AGND, 3 POS).
- Panel DRC: 0 violations. The library-link checks are set to ignore because the holes are generated NPTH footprints with no library.

The panel KiCad file is the single part, not a manufacturing array.

## Depth and tolerance stack

From `cad/stack_drawing.py`, also drawn in `cad/drawings/stack.svg`.

| Quantity | Nominal | Worst | Basis |
| --- | --- | --- | --- |
| Board front face | 9.0 | ±0.15 | Jack body depth 9 seated on the panel rear (WQP518MA fact, NEEDS BENCH) |
| Thread past nut (M6, 4.5 thread after a 1.0 collar) | 1.80 | 1.40 | Panel 1.6±0.1, washer 0.3 and nut 1.8±0.1 are trials; WQP nut and washer UNSOURCED |
| Nut start past collar | 0.90 | 0.65 | The nut lands fully on thread |
| Pot body to panel rear | 3.00 | 2.35 | PTV09A depth 6.0±0.5 |
| Pot shaft free in front of panel | 9.40 | 8.65 | L = 20±0.5 from the seating plane. Knob on the 7.0 flat leaves ≥ 0.5 skirt gap. |
| Light guide, flush face | 10.10 | | LED top Z 8.5 to the front face; Ø1.8 guide in a Ø2.2 bore |
| Light bore radial clearance | 0.20 | 0.05 | 0.10 alignment + 0.05 radius loss (A2) |
| Jack bore radial | | 0.075 | Ø6.6 −0.1 vs Ø6.15, 0.10 axis error |
| Pot bore radial | | 0.15 | Ø6.8 −0.1 vs Ø6.0, 0.20 axis error |
| Jack tail past board rear | 2.70 | | Terminal 3.5 from the seating plane |
| Bare electronics depth | **15.8** | **16.15** | PH header 6.0 on the rear face; rear SMT envelope ≤ 2.5 |
| Installed (mated PHR-3 + bend) | **27.8** | **30.55** | Mated 8.0/8.5 and bend 10/12 are A2 trials |

Light guides are not in the BOM: the part, retention, bleed baffles and colour are open. Without guides the LEDs sit 8.5 behind a 1.6 bore, which NEEDS BENCH for visibility.

Rails and screws:

- Front: no part enters the rail-lip zone behind the panel; the board is 0.45 inside each lip.
- Front screw heads (Ø5.5 trial) clear every knob, plug and nut by ≥ 5.03 at 14HP.

Neighbours:

- The board is 0.40 inside each face edge. Panel-part and light courtyards are ≥ 0.80 inside the board edge in X; all other courtyards are ≥ 0.30.
- J1/J2 plug barrels (Ø8) are 5.50 from the left face edge; the J3 barrel is 2.60 from the right.
- Oversized neighbouring knobs or angled plugs are not covered.

Support: the board is carried by the three jack nuts clamping the panel against the jack bodies. The pots are bushingless and have no panel fixing. Their stop torque (2 kgcm) passes through the pot pins and the board into the jacks. A standoff does not fit inside the rail opening. This NEEDS BENCH.

Rear power: J4 B3B-PH-K is top-entry on the rear at panel X 37.6, Y 12.95.

- Pin 1 NEG_RAW, 2 AGND, 3 POS_RAW.
- The cable leaves straight back: 8.0 mated, then a 10 bend volume.
- Strain relief, harness and keying follow A2 FIT.md and remain open.

## 3D: envelope assembly passes; KiCad model bodies unavailable

`cad/assembly3d.py` builds the assembly from the board and panel GLBs (bare boards from `kicad-cli`) plus one analytic envelope per part. Each envelope is the part's courtyard extruded to its source height; the height table and sources are in the script. Results are in `test/assembly3d.json`:

| Check | Result |
| --- | --- |
| Envelopes | 97 |
| Panel rear above the board front face | 9.0 |
| Smallest front gap to the panel rear (≥ 0.5 required) | 2.5 (RV1 body 6.5 worst) |
| Tallest front SMT | 1.35 (D8, SOD-123) |
| Tallest rear part / rear SMT | 6.0 (J4) / 2.44 (D2, SMA) |
| Bare depth from the panel rear | 15.8 |
| Bore radial clearance, nominal | jacks 0.225, pots 0.40 |
| Front parts intruding into a light column | none |

`kicad-cli pcb export glb/step` cannot place component bodies on this host. There is no KiCad stock 3D library, and the shared WRL models make the exporter fail. So `fab/3d/tzdm-ao-1u-board.glb` and `-panel.glb` are bare boards (pads, mask, silk; no tracks, to stay under 5 MB), and STEP files are only written with `fab.py --step DIR`. The shared PTV09A and WQP518MA WRLs are also dimensionally wrong: the PTV09A has no shaft, and the WQP518MA has no bushing and is centred ±5.25. So the depth stack above is computed from the owner-bundle facts, not from the models.
