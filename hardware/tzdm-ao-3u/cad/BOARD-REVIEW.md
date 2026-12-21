# tzdm-ao-3u board review · A22 layout (routed, 4HP, soft-start placed)

**HOLD.** The board is routed and passes DRC, but there are no physical samples. Every number below is measured on the committed `tzdm-ao-3u.kicad_pcb` by `test/check_board.py` (`test/board-report.json`) or by the scripts named in each section. Frame coordinates are in mm, measured from the panel's top-left corner as seen from the front.

## Layer use: AGND moved to In2, next to B

| Layer | Use |
| --- | --- |
| F (panel side) | Panel parts, lamps and their bridges and dividers, the A22 soft-start (Q1, Q2, C27–C30, R31–R36), Kelvin pair, long vertical runs. 573.7 mm of track. |
| In1 | Signal and supply tracks (638.4 mm). VCC poured left of the jack axis (352.4 mm², 6 pieces) and VEE right of it (405.6 mm², 4 pieces), after routing. The In1 signal tracks cut each pour into islands, so FIXUPS put one stitch via in each large island (VCC 6, VEE 3) on a B-side rail track or a stub from a rail pad. |
| In2 | Continuous AGND, AGND only: 1 piece, 1729.9 mm², 83 % of the card. Left unfilled between the J4 left pin column and the card edge (`route.py` `add_j4_plane_trim`), where only pin gaps remain. |
| B (rear) | ICs, summing and reference networks, J4. 774.5 mm of track. |

A18 moved U1 (input buffers and the ±5 V reference buffers) to the right of J1 (X 15.15, Y 72), between the IN and OFFSET CV jacks. A22 keeps that B-side placement unchanged (`route/placement.json` B entries are identical) and adds the A20 soft-start on F. Both A16 end-stop zones beside J4 stay free of parts. The A22 images and before/after numbers are in `drawings/a22/` (`a22-metrics.json`, from `test/a18_metrics.py`); the A18 ones stay in `drawings/a18/`.

## Soft-start sits on F between the RV2 pins and J1, over the SS14s and fusible resistors

Q1 (AO3401A) and Q2 (AO3400A) and their gate networks fill the free F band between the RV2 pin row (Y 49.9) and the J1 courtyard (Y 55.4). They sit directly above the B-side SS14s (D1, D2) and fusible resistors (R1, R2), which they sit between electrically. Each gate network is packed at its FET's gate pad: C27/C29 at 2.28/3.79 mm, and C28 at 4.06 mm, pad centre to gate pin. POS_SOFT and NEG_SOFT are in the raw class: 0.30 mm track and 0.20 mm clearance in the DSN and in the dru `entry power track` and `power clearance` rules. They run 13.46 and 11.94 mm with 2 and 1 vias. Each drain pad gets a solid-connected F.Cu zone (`route.py` `FET_COPPER`). It fills only the copper left free by routing: POS_SOFT 8.1 mm², NEG_SOFT 5.2 mm². How that copper handles the 0.7 W, roughly 20 ms single pulse is **not analysed**. The panel-side stack check gives the 0603 MLCCs T 0.8 ±0.1 from their evidence. SOT-23 is a **2.0 mm project-assumption ceiling**, because the AO340xA data sheets carry no outline. The worst soft-start gap to the panel back is 6.85 mm.

This differs from FIT.md's plan, which put AGND on L2 and power on L3. In2 is the plane next to B, and B is where the summing junctions, reference dividers and op-amp feedback loops sit. Putting AGND there gives those loops the 0.0994 mm 3313 prepreg reference, with no In1 track crossing between them and their return. In1 supply pours added after routing keep the 0.5 mm core between VCC/VEE and AGND as interplane capacitance. A plane on In1 during routing was tried and dropped: other nets broke it into 4–5 pieces (ROUTING.md, attempts 1–7).

## Summing junctions sit next to AGND, none on F

- ATTEN_SJ is 18.90 mm (B 13.41, In1 5.49, 2 vias; A18 25.06 with 3.05 on F). SUM_SJ is 16.61 mm (B 10.82, In1 5.79, 2 vias; A18 16.71, all B). INV_SJ is 31.92 mm (B 23.72, In1 8.20, 2 vias; A18 19.86). B and In1 both lie next to the unbroken In2 AGND, B across the 0.0994 prepreg and In1 across the core. No summing junction has copper on F in this session.
- No track runs on In2 (`layer_rules` in check_board.py fails on any non-AGND copper there, or on an In2 AGND plane under 80 % of the card or in more than one piece).
- AGND reaches In2 through 38 vias and the six J4 ground pins. AGND also has 55.7 mm of track (B 46.8, F 8.9), as short stubs from pads to those vias.

## Lamp and CLIP LED currents stay at least 0.50 from the summing junctions and references

The `lamp to sense` DRC rule requires 0.50 from 14 nets to SUM_SJ, ATTEN_SJ, INV_SJ, REF5 and REFN5. The 14 nets are the bridge nets (LIN/LCV/LOUT _P/_N), the U3 drive outputs (*_DRV), the sense resistors (*_SNS) and the CLIP LED (CLIP_N, CLIP_A). DRC passes with no exclusions. `check_board.py` measures every pair independently (`lamp_separation` in `test/board-report.json`). The smallest gaps are:

| Lamp-current net | Quiet net | Gap |
| --- | --- | --- |
| CLIP_N | REFN5 (U4 pins 7 and 6, pad to pad) | 0.25, fixed by the LM393 pinout, the only rule exemption |
| CLIP_N | REFN5, all other copper | 0.51 (the pre-routed U4 stubs, as in A18) |
| LCV_SNS | REF5 | 0.543 |
| LIN_DRV | REF5 | 0.582 |
| LIN_SNS | REFN5 | 0.676 |
| LIN_N | REFN5 | 0.717 |
| LCV_DRV | REF5 | 0.728 |

Length within 1 mm of lamp-current copper (same layer, or F facing In1): REF5 14.3 mm (A18 23.4), REFN5 13.5 mm (A18 12.1), so 27.8 mm for the pair against 35.5. Of REFN5, 1.85 mm is the pre-routed U4 pin-6 stub beside CLIP_N, which A18 also has. The other 6.4 mm is an In1 run at Y 71.3 under the D9 lamp's LIN_N/LIN_SNS. OUT_SENSE 14.6 mm (A18 11.8), IN_PROT 12.8 (10.8), CV_PROT 3.7 (1.1), OUT_FB 2.6 (9.1).

The previous route covered only the bridge nets. On it, CLIP_N ran 0.20 from REF5, LCV_DRV 0.24 and LCV_SNS 0.47. The CLIP_N and REFN5 stubs at U4 leave their pads off centre so the copper beyond the pads keeps 0.51 (ROUTING.md). The lamp bridges and dividers (D5–D8, D10–D13, D15–D18, R19–R27) are on F, so their loops never share B with the summing network.

## Decoupling capacitors are within 1.75–4.45 mm of their supply pins; the explicit supply routes average 2.06 mm

Measured by `check_board.py` (`decoupling` in `test/board-report.json`): the capacitor's supply pad centre to the IC supply pin centre, and the capacitor's AGND pad centre to the nearest AGND via. The routed column is `hardware/shared/test/routed_paths.py`: the shortest track and via path from the capacitor pad to the pin, zone fill excluded.

| Cap → pin | Rail | Pad to pin | Routed path | AGND via |
| --- | --- | --- | --- | --- |
| C7 / C9 → U1.4 | VCC | 2.04 / 3.72 | 2.13 | 0.75 / 0.86 |
| C8 / C10 → U1.11 | VEE | 2.04 / 3.72 | 2.13 | 0.88 / 0.99 |
| C11 / C13 → U2.4 | VCC | 2.04 / 3.11 | 2.14 | 2.53 / 0.87 |
| C12 / C14 → U2.11 | VEE | 2.04 / 4.45 | 2.13 | 1.21 / 1.26 |
| C15 / C17 → U3.4 | VCC | 2.04 / 4.23 | 2.13 | 2.62 / 0.92 |
| C16 / C18 → U3.11 | VEE | 2.04 / 4.23 | 2.21 | 0.75 / 1.60 |
| C19 → U4.8, C20 → U4.4 | VCC, VEE | 2.25, 2.03 | 2.25, 2.10 | 0.97, 0.87 |
| C21 → U5.11, C22 → U5.2 | VCC, VEE | 1.81, 1.75 | 1.70, 1.68 (1 via) | 0.96, 0.91 |
| C3 → U6.2 | VCC | 2.85 | 3.03 | 1.01 |

The mean of the ten first decouplers is 2.06 mm (A18 2.06); three are within 2.1 mm and all ten within 5 mm. `route.py FIXUPS` adds a direct 0.25 mm track from each first decoupler to its pin, entering the pin from its outer end. C16 is the exception: on this session that track would pass 0.1 mm from U3's LOUT_HALF track, so C16 keeps the router's 2.21 mm path. FIXUPS also adds AGND vias beside C7 and C16, which were 2.61 and 3.18 mm from one. **Accepted regressions:** C15 at 2.62 mm (A18 2.15) and C11 at 2.53 mm (A18 1.27). The clearance search finds no via spot within 1.8 mm of either. The nearest candidates, 2.40 mm from C15 and 1.63 mm from C11, need a stub that crosses R15's OUT_MID pad or a VCC track. The straight line from a TSSOP decoupler to its pin crosses the neighbouring pin (the capacitor sits one pitch off the pin), so 2.04 is not reachable without moving the capacitors.

## OUT sense loop is Kelvin: the legs meet only at the J3 tip pad

- The OUT_TIP drive leg (U5 S3, pin 9) and sense leg (U5 S4, pin 4) are separate 0.25 mm pre-routes. Each goes B stub, via, F, into the J3 tip pad, 0.7 mm apart along the J3 pads, and they join only at that pad. OUT_TIP totals 37.7 mm (F 32.0, B 5.7, 2 vias). The router added no OUT_TIP copper.
- OUT_SENSE is 25.11 mm (F 11.79, In1 8.73, B 4.59, 3 vias; A18 31.01, In1 26.98 and B 4.02). The F part lies over the In1 supply pours, not over AGND. OUT_FB is 18.31 (B 15.72, In1 2.59, 2 vias; A18 19.60). OUT_DRV is 15.02, all on B with no vias.

## Protected inputs stay short in A22; the clamp nodes are mixed and the reference runs stay long

| Net | Length | Layers | A18 |
| --- | --- | --- | --- |
| IN_PROT | 28.0 | In1 12.28, F 8.40, B 7.35; 4 vias | 29.2 |
| CV_PROT | 26.5 | In1 15.23, B 11.25; 3 vias | 27.3 |
| IN_CLAMP | 9.0 | B 8.99; no via | 11.1 |
| CV_CLAMP | 14.3 | B 7.90, In1 6.39; 2 vias | 8.5 |
| REF5 | 90.9 | F 50.75, B 20.43, In1 19.72; 6 vias | 106.0 |
| REFN5 | 92.8 | In1 58.85, B 19.92, F 14.04; 5 vias | 91.9 |
| REF_OUT | 27.9 | B 27.87; no via | 27.8 |

CV_CLAMP is 5.8 mm longer than A18 and now crosses to In1 (6.39 mm, 2 vias). Of eight A22 sessions, none kept both clamp nodes at or under A18 while also meeting the four acceptance lengths (ROUTING.md, attempt 24). IN_BUFFER is 72.8 mm and OFFSET_BUFFER 69.2 mm; these low-impedance buffer outputs carry the long runs.

REF5 and REFN5 still run from U1 to RV2 (Y 42) and U4 (Y 97). They are buffered references, but they are long and partly on F over the In1 pours. The 0.5 mm lamp rule covers them. Measure the noise floor at the TP outputs on the first sample.

## Silkscreen passes DRC

`tzdm ao-3u` and the revision `A22` are on B (visible in the case). J4 has `-12` below pin 1 (NEG_RAW, bottom row, X 1.75 Y 68.36, the text nearest pin 1), `RED STRIPE` beside it (X 9.75 Y 66.76) for the cable's -12 V stripe, and `+12` above pin 9 (POS_RAW, top row, X 2.25 Y 52.5). 76 reference designators fit on silk. Every placed part is labelled on the assembly drawings `fab/assembly/tzdm-ao-3u-assembly-{top,bottom}.{svg,pdf}` (42 top, 61 bottom; generated by `hardware/shared/gen/assembly_drawing.py`, checked by `verification/assembly_drawings.py`). Polarity marks come from the footprints. Silk DRC (`--severity-all`) is clean.

## JLCPCB manufacturability: a standard 4-layer order plus explicit stack-up and Standard PCBA

Capability pages fetched 2026-12-17 21:12 UTC (`jlcpcb.com/capabilities/pcb-capabilities` and `.../pcb-assembly-capabilities`). Project values are on the right.

| JLC capability | Value | Board |
| --- | --- | --- |
| Multilayer track / space, 1 oz | 0.09 / 0.09 | 0.12 / 0.12 minimum (dru) |
| Via hole / diameter, multilayer | 0.15 / 0.25 (0.2 hole preferred) | 0.20 / 0.45 |
| Via hole to track | 0.2 | 0.2 (dru `hole clearance`) |
| PTH to track | 0.28 (0.35 recommended) | 0.3 (dru `pth hole to copper`, added this phase) |
| Inner PTH hole to copper | 0.3 | 0.3 |
| PTH annular ring, multilayer 1 oz | 0.15 minimum, 0.20 recommended | 0.15 minimum (dru) |
| Copper to routed edge | 0.2 | 0.3 |
| Routed outline tolerance | ±0.2 regular, ±0.1 high precision (needs ≥50 × 50 and 3 tooling holes) | 4HP passes at ±0.2, so no precision option is needed |
| Pad to silkscreen | 0.15 | KiCad silk DRC clean |
| Through-hole tolerance | +0.13 / −0.08 | Panel bores are NPTH; see MECHANICAL.md |

- Order: 4 layers, 0.8 mm, stack-up **JLC04081H-3313 selected explicitly** (the form defaults to -7628), ENIG, 1 oz outer layers.
- Assembly: parts on both sides (F 42, B 67), so it is JLCPCB **Standard PCBA**. A 5 × 1 array with 2 mm gaps and 5 mm rails is 114.0 × 118.0. Rail fiducials and tooling holes follow the page: 5 mm edges, 2 mm holes, 1 mm fiducials 3.85 from the panel edge.
- BOM: 39 lines, 103 placed parts. CPL: 103 rows (top 42, bottom 61). TP1–TP6 and MH1 are not assembled. **3 parts have no LCSC code in the shared schematic**: J1–J3 (WQP518MA), held blank by project decision and consigned; the BOM leaves the cells blank rather than inventing codes. A17 replaced BAS16GW-QX at D5–D8, D10–D13 and D15–D18 with 1N4148W C81598; A21/A22 replaced those with Diodes 1N4148W-7-F C83528 and the 100 nF decouplers with YAGEO CC0603KRX7R9BB104 C14663; A20/A22 added the soft-start AO3401A C15127, AO3400A C20917, CC0603KRX7R9BB474 C513577, CL10B103KB8NNNC C1589 and RC0603FR-07220KL C123420. A18 replaced APHHS1005QWF/D at D9, D14 and D19 with XL-1005UWC C20613596 (bench hold on visibility at 0.53 mA) and fitted RT0805BRD07101KL C7302896 at R7/R9. C6 (C2181873), R1/R2 (C4148360), R6 (C137771) and RN2/RN3 (C1731054) carry distributor-identity codes verified 2026-12-18; R1/R2 and RN2/RN3 had stock 0 that day (`verification/sourcing/sourcing.md`).
- Hand-solder or selective-solder joints: 29 THT (RV1, RV2 2 × 5 including tabs; J1–J3 3 × 3; J4 10). B carries SMD on the wave side, so THT cannot be wave-soldered. Plan for selective soldering, a pallet, or 29 hand joints.
- Mechanical operations: the card has one NPTH (MH1 Ø3.2). The panel is a separate 2-layer FR-4 order (no copper, black mask, white silk) with NPTH bores and two 3.2 × 4.2 slots. JLC lists the minimum non-plated slot as 1.0 and non-plated slot tolerance as ±0.2.

## Fabrication files are regenerated by `gen/fab.py`

`fab/` holds Gerbers and drill files for the card and the panel (creation dates stripped), the JLCPCB BOM and CPL, Fab and copper SVGs plus F/B Fab PDFs, PNG renders (front, rear, edge and iso for card and panel), `3d-manifest.json`, and two viewer GLBs. Every committed file is the output of the last `fab.py` run. `fab.py` builds into a scratch directory beside `fab/` and replaces `fab/` only after every step has succeeded.

- Byte-reproducible across runs: Gerbers, drill files, BOM, CPL, SVGs, PDFs, and the front and rear PNGs.
- Not byte-reproducible: KiCad's edge and iso renders differ by a few anti-aliased pixels between runs (up to 5104 pixels, at most 29/255 per channel). The GLBs also differ byte-wise between runs.
- Viewer GLBs (`fab/3d/*-viewer.glb`): board body, parts, outer pads, solder mask and silkscreen. The card is 4,593,296 bytes and the panel 212,108 bytes. The manifest records each file's SHA-256 and the SHA-256 of the board it came from (`source_sha256`). The tracks and pours are what pushed the full card GLB to 6.5 MB.
- Not committed: both full-copper GLBs (the card one is 6,541,292 bytes) and both STEP files. They go to `/tmp/tzdm-ao-3u-3d` and are recorded by hash. 3 card parts (RN1–RN3) have no 3D model on the A22 build machine (KiCad 10.0.9 with its 3D library). The manifest lists them. Renders and 3D files are illustrations, not fit evidence. Fit evidence is `test/check_fit.py` plus the analytic stack in `test/check_board.py`.
