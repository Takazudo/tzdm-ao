# tzdm-ao-3u board review · A18 layout (routed, 4HP)

**HOLD.** The board is routed and passes DRC, but there are no physical samples. Every number below is measured on the committed `tzdm-ao-3u.kicad_pcb` by `test/check_board.py` (`test/board-report.json`) or by the scripts named in each section. Frame coordinates are in mm, measured from the panel's top-left corner as seen from the front.

## Layer use: AGND moved to In2, next to B

| Layer | Use |
| --- | --- |
| F (panel side) | Panel parts, lamps and their bridges and dividers, Kelvin pair, long vertical runs. 571.0 mm of track. |
| In1 | Signal and supply tracks (584.2 mm). VCC poured left of the jack axis (305.0 mm², 2 pieces) and VEE right of it (425.4 mm², 4 pieces), after routing. This session routes VCC on B only, so three FIXUPS vias stitch the VCC pour to C3, C15 and C21. |
| In2 | Continuous AGND, AGND only: 1 piece, 1745.8 mm², 84 % of the card. Left unfilled between the J4 left pin column and the card edge (`route.py` `add_j4_plane_trim`), where only pin gaps remain. |
| B (rear) | ICs, summing and reference networks, J4. 792.0 mm of track. |

A18 moved U1 (input buffers and the ±5 V reference buffers) from the top of the card (Y 14) to the right of J1 (X 15.15, Y 72), between the IN and OFFSET CV jacks. The pin-1 TSSOP-14 courtyard fits there turned 90°. The supply group stays beside J4 and U2 stays at Y 41.5. Both A16 end-stop zones beside J4 are kept free of parts. The A18 images and before/after numbers are in `drawings/a18/` (`a18-metrics.json`, from `test/a18_metrics.py`).

This differs from FIT.md's plan, which put AGND on L2 and power on L3. In2 is the plane next to B, and B is where the summing junctions, reference dividers and op-amp feedback loops sit. Putting AGND there gives those loops the 0.0994 mm 3313 prepreg reference, with no In1 track crossing between them and their return. In1 supply pours added after routing keep the 0.5 mm core between VCC/VEE and AGND as interplane capacitance. A plane on In1 during routing was tried and dropped: other nets broke it into 4–5 pieces (ROUTING.md, attempts 1–7).

## Summing junctions sit next to AGND except 3.05 mm of ATTEN_SJ on F

- ATTEN_SJ is 25.06 mm (B 13.44, In1 8.57, F 3.05, 3 vias; 31.85 before A18). SUM_SJ is 16.71 mm, all on B (20.28 before). INV_SJ is 19.86 mm (B 10.72, In1 9.14, 4 vias; 19.10 before, of which 5.95 on F). B and In1 both lie next to the unbroken In2 AGND, B across the 0.0994 prepreg and In1 across the core. The F runs lie over the In1 supply pours, not over AGND. Two routes that kept the junctions off F left 4 connections open (ROUTING.md, attempts 12 and 13).
- No track runs on In2 (`layer_rules` in check_board.py fails on any non-AGND copper there, or on an In2 AGND plane under 80 % of the card or in more than one piece).
- AGND reaches In2 through 34 vias and the six J4 ground pins. AGND also has 61.2 mm of track (B 53.7, F 7.5), as short stubs from pads to those vias.

## Lamp and CLIP LED currents stay at least 0.50 from the summing junctions and references

The `lamp to sense` DRC rule requires 0.50 from 14 nets to SUM_SJ, ATTEN_SJ, INV_SJ, REF5 and REFN5. The 14 nets are the bridge nets (LIN/LCV/LOUT _P/_N), the U3 drive outputs (*_DRV), the sense resistors (*_SNS) and the CLIP LED (CLIP_N, CLIP_A). DRC passes with no exclusions. `check_board.py` measures every pair independently (`lamp_separation` in `test/board-report.json`). The smallest gaps are:

| Lamp-current net | Quiet net | Gap |
| --- | --- | --- |
| CLIP_N | REFN5 (U4 pins 7 and 6, pad to pad) | 0.25, fixed by the LM393 pinout, the only rule exemption |
| LCV_DRV | REF5 | 0.502 |
| LIN_SNS | REF5 | 0.506 |
| CLIP_N | REFN5, all other copper | 0.51 |
| CLIP_A | REF5 | 0.54 |
| CLIP_N | REF5 | 0.545 |
| LIN_N | REFN5 | 0.565 |

The previous route covered only the bridge nets. On it, CLIP_N ran 0.20 from REF5, LCV_DRV 0.24 and LCV_SNS 0.47. The CLIP_N and REFN5 stubs at U4 leave their pads off centre so the copper beyond the pads keeps 0.51 (ROUTING.md). The lamp bridges and dividers (D5–D8, D10–D13, D15–D18, R19–R27) are on F, so their loops never share B with the summing network.

## Decoupling capacitors are within 1.75–4.45 mm of their supply pins; the explicit supply routes average 2.06 mm

Measured by `check_board.py` (`decoupling` in `test/board-report.json`): the capacitor's supply pad centre to the IC supply pin centre, and the capacitor's AGND pad centre to the nearest AGND via. The routed column is `hardware/shared/test/routed_paths.py`: the shortest track and via path from the capacitor pad to the pin, zone fill excluded.

| Cap → pin | Rail | Pad to pin | Routed path | AGND via |
| --- | --- | --- | --- | --- |
| C7 / C9 → U1.4 | VCC | 2.04 / 3.72 | 2.13 | 0.83 / 0.92 |
| C8 / C10 → U1.11 | VEE | 2.04 / 3.72 | 2.13 | 1.65 / 0.89 |
| C11 / C13 → U2.4 | VCC | 2.04 / 3.11 | 2.13 | 1.27 / 0.87 |
| C12 / C14 → U2.11 | VEE | 2.04 / 4.45 | 2.13 | 0.86 / 1.57 |
| C15 / C17 → U3.4 | VCC | 2.04 / 4.23 | 2.17 | 2.15 / 2.96 |
| C16 / C18 → U3.11 | VEE | 2.04 / 4.23 | 2.13 | 0.82 / 1.34 |
| C19 → U4.8, C20 → U4.4 | VCC, VEE | 2.25, 2.03 | 2.25, 1.95 (1 via) | 1.26, 0.87 |
| C21 → U5.11, C22 → U5.2 | VCC, VEE | 1.81, 1.75 | 1.81, 1.75 | 1.21, 1.15 |
| C3 → U6.2 | VCC | 2.85 | 3.03 | 1.53 |

The mean of the ten first decouplers is 2.06 mm (2.11 before A18); three are within 2.1 mm and all ten within 5 mm. C20's shortest path takes one via. `route.py FIXUPS` adds a direct 0.25 mm track from each first decoupler to its pin, entering the pin from its outer end, so the loop does not depend on the router's dog-leg. FIXUPS also adds AGND vias beside C7, C16 and C21, which were 2.6–4.6 mm from one on this session. C17 stays at 2.96: the clearance search found no free spot. The straight line from a TSSOP decoupler to its pin crosses the neighbouring pin (the capacitor sits one pitch off the pin), so 2.04 is not reachable without moving the capacitors, which needs a new session.

## OUT sense loop is Kelvin: the legs meet only at the J3 tip pad

- The OUT_TIP drive leg (U5 S3, pin 9) and sense leg (U5 S4, pin 4) are separate 0.25 mm pre-routes. Each goes B stub, via, F, into the J3 tip pad, 0.7 mm apart along the J3 pads, and they join only at that pad. OUT_TIP totals 37.7 mm (F 32.0, B 5.7, 2 vias). The router added no OUT_TIP copper.
- OUT_SENSE is 31.01 mm (In1 26.98, B 4.02, 2 vias; 24.10 before A18). OUT_FB is 19.60 (In1 11.69, B 7.91, 2 vias; 40.86 before). OUT_DRV is 15.29, all on B with no vias.

## Protected inputs are short after A18; the reference runs stay long

| Net | Length | Layers | Before A18 |
| --- | --- | --- | --- |
| IN_PROT | 29.2 | In1 20.48, B 8.72; 4 vias | 99.3 |
| CV_PROT | 27.3 | F 9.62, B 9.04, In1 8.65; 3 vias | 105.5 |
| REF5 | 106.0 | In1 48.81, F 37.24, B 19.96; 4 vias | 118.0 |
| REFN5 | 91.9 | In1 55.87, B 22.23, F 13.82; 3 vias | 109.4 |
| REF_OUT | 27.8 | B 27.78; no via | 79.8 |

With U1 beside the jacks, IN_PROT and CV_PROT run about 20 mm from U5 instead of the length of the card, and REF_OUT runs about 10 mm from U6. Their length within 1 mm of lamp-current copper (same layer, or F facing In1) fell from 15.4 to 10.8 mm (IN_PROT) and from 6.4 to 1.1 mm (CV_PROT); for REF5 it is 23.4 mm (24.2 before). The low-impedance buffer outputs now carry the long runs: IN_BUFFER 63.0 mm to RV1 at the top and OFFSET_BUFFER 65.3 mm to U2.

REF5 and REFN5 still run from U1 to RV2 (Y 42) and U4 (Y 97). They are buffered references, but they are long and partly on F over the In1 pours. The 0.5 mm lamp rule covers them. Measure the noise floor at the TP outputs on the first sample.

## Silkscreen passes DRC

`tzdm ao-3u` and the revision `A5-r2` are on B (visible in the case). J4 has `-12` below pin 1 (NEG_RAW, bottom row, X 1.75 Y 68.36, the text nearest pin 1), `RED STRIPE` beside it (X 9.75 Y 66.76) for the cable's -12 V stripe, and `+12` above pin 9 (POS_RAW, top row, X 2.25 Y 52.5). 68 reference designators fit on silk. Every placed part is labelled on the assembly drawings `fab/assembly/tzdm-ao-3u-assembly-{top,bottom}.{svg,pdf}` (30 top, 61 bottom; generated by `hardware/shared/gen/assembly_drawing.py`, checked by `verification/assembly_drawings.py`). Polarity marks come from the footprints. Silk DRC (`--severity-all`) is clean.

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
- Assembly: parts on both sides (F 30, B 67), so it is JLCPCB **Standard PCBA**. A 5 × 1 array with 2 mm gaps and 5 mm rails is 114.0 × 118.0. Rail fiducials and tooling holes follow the page: 5 mm edges, 2 mm holes, 1 mm fiducials 3.85 from the panel edge.
- BOM: 34 lines, 91 placed parts. CPL: 91 rows (top 30, bottom 61). TP1–TP6 and MH1 are not assembled. **3 parts have no LCSC code in the shared schematic**: J1–J3 (WQP518MA), held blank by project decision and consigned; the BOM leaves the cells blank rather than inventing codes. A17 replaced BAS16GW-QX at D5–D8, D10–D13 and D15–D18 with 1N4148W C81598; A18 replaced APHHS1005QWF/D at D9, D14 and D19 with XL-1005UWC C20613596 (bench hold on visibility at 0.53 mA) and fitted RT0805BRD07101KL C7302896 at R7/R9. C6 (C2181873), R1/R2 (C4148360), R6 (C137771) and RN2/RN3 (C1731054) carry distributor-identity codes verified 2026-12-18; R1/R2 and RN2/RN3 had stock 0 that day (`verification/sourcing/sourcing.md`).
- Hand-solder or selective-solder joints: 29 THT (RV1, RV2 2 × 5 including tabs; J1–J3 3 × 3; J4 10). B carries SMD on the wave side, so THT cannot be wave-soldered. Plan for selective soldering, a pallet, or 29 hand joints.
- Mechanical operations: the card has one NPTH (MH1 Ø3.2). The panel is a separate 2-layer FR-4 order (no copper, black mask, white silk) with NPTH bores and two 3.2 × 4.2 slots. JLC lists the minimum non-plated slot as 1.0 and non-plated slot tolerance as ±0.2.

## Fabrication files are regenerated by `gen/fab.py`

`fab/` holds Gerbers and drill files for the card and the panel (creation dates stripped), the JLCPCB BOM and CPL, Fab and copper SVGs plus F/B Fab PDFs, PNG renders (front, rear, edge and iso for card and panel), `3d-manifest.json`, and two viewer GLBs. Every committed file is the output of the last `fab.py` run. `fab.py` builds into a scratch directory beside `fab/` and replaces `fab/` only after every step has succeeded.

- Byte-reproducible across runs: Gerbers, drill files, BOM, CPL, SVGs, PDFs, and the front and rear PNGs.
- Not byte-reproducible: KiCad's edge and iso renders differ by a few anti-aliased pixels between runs (up to 5104 pixels, at most 29/255 per channel). The GLBs also differ byte-wise between runs.
- Viewer GLBs (`fab/3d/*-viewer.glb`): board body, parts, outer pads, solder mask and silkscreen. The card is 3,590,120 bytes and the panel 212,108 bytes. The manifest records each file's SHA-256 and the SHA-256 of the board it came from (`source_sha256`). The tracks and pours are what pushed the full card GLB to 5.1 MB.
- Not committed: both full-copper GLBs (the card one is 5,330,628 bytes) and both STEP files. They go to `/tmp/tzdm-ao-3u-3d` and are recorded by hash. 64 card parts have no 3D model, because the KiCad 3D library is not installed on the build machine. The manifest lists them. Renders and 3D files are illustrations, not fit evidence. Fit evidence is `test/check_fit.py` plus the analytic stack in `test/check_board.py`.
