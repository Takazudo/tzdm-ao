# tzdm-ao-3u board review · A5 phase B (routed, 4HP)

**HOLD.** The board is routed and passes DRC, but there are no physical samples. Every number below is measured on the committed `tzdm-ao-3u.kicad_pcb` by `test/check_board.py` (`test/board-report.json`) or by the scripts named in each section. Frame coordinates are in mm, measured from the panel's top-left corner as seen from the front.

## Layer use: AGND moved to In2, next to B

| Layer | Use |
| --- | --- |
| F (panel side) | Panel parts, lamps and their bridges and dividers, Kelvin pair, long vertical runs. 849.3 mm of track. |
| In1 | Signal and supply tracks (640.4 mm). VCC poured left of the jack axis (377.6 mm², 5 pieces) and VEE right of it (628.7 mm², 3 pieces), after routing. |
| In2 | Continuous AGND, AGND only: 1 piece, 1735.2 mm², 84 % of the card. Left unfilled between the J4 left pin column and the card edge (`route.py` `add_j4_plane_trim`), where only pin gaps remain. |
| B (rear) | ICs, summing and reference networks, J4. 857.9 mm of track. |

This differs from FIT.md's plan, which put AGND on L2 and power on L3. In2 is the plane next to B, and B is where the summing junctions, reference dividers and op-amp feedback loops sit. Putting AGND there gives those loops the 0.0994 mm 3313 prepreg reference, with no In1 track crossing between them and their return. In1 supply pours added after routing keep the 0.5 mm core between VCC/VEE and AGND as interplane capacitance. A plane on In1 during routing was tried and dropped: other nets broke it into 4–5 pieces (ROUTING.md, attempts 1–7).

## Summing junctions sit next to AGND except 5.54 mm of ATTEN_SJ and 5.95 mm of INV_SJ on F

- ATTEN_SJ is 31.85 mm (B 12.55, In1 13.76, F 5.54, 4 vias); the J4 re-route lengthened it from 22.45 mm all on B. SUM_SJ is 20.28 mm (B 11.48, In1 8.80, 2 vias). INV_SJ is 19.10 mm (B 13.15, F 5.95, 2 vias). B and In1 both lie next to the unbroken In2 AGND, B across the 0.0994 prepreg and In1 across the core. The F runs lie over the In1 supply pours, not over AGND. Two routes that kept the junctions off F left 4 connections open (ROUTING.md, attempts 12 and 13).
- No track runs on In2 (`layer_rules` in check_board.py fails on any non-AGND copper there, or on an In2 AGND plane under 80 % of the card or in more than one piece).
- AGND reaches In2 through 31 vias and the six J4 ground pins. AGND also has 59.9 mm of track (B 51.9, F 8.0), as short stubs from pads to those vias.

## Lamp and CLIP LED currents stay at least 0.50 from the summing junctions and references

The `lamp to sense` DRC rule requires 0.50 from 14 nets to SUM_SJ, ATTEN_SJ, INV_SJ, REF5 and REFN5. The 14 nets are the bridge nets (LIN/LCV/LOUT _P/_N), the U3 drive outputs (*_DRV), the sense resistors (*_SNS) and the CLIP LED (CLIP_N, CLIP_A). DRC passes with no exclusions. `check_board.py` measures every pair independently (`lamp_separation` in `test/board-report.json`). The smallest gaps are:

| Lamp-current net | Quiet net | Gap |
| --- | --- | --- |
| CLIP_N | REFN5 (U4 pins 7 and 6, pad to pad) | 0.25, fixed by the LM393 pinout, the only rule exemption |
| LIN_SNS | REF5 | 0.502 |
| LCV_SNS | REFN5 | 0.502 |
| CLIP_N | REFN5, all other copper | 0.51 |
| LCV_P | REFN5 | 0.582 |
| CLIP_N | REF5 | 0.59 |
| LIN_N | REF5 | 0.648 |

The previous route covered only the bridge nets. On it, CLIP_N ran 0.20 from REF5, LCV_DRV 0.24 and LCV_SNS 0.47. The CLIP_N and REFN5 stubs at U4 leave their pads off centre so the copper beyond the pads keeps 0.51 (ROUTING.md). The lamp bridges and dividers (D5–D8, D10–D13, D15–D18, R19–R27) are on F, so their loops never share B with the summing network.

## Decoupling capacitors are within 1.75–4.45 mm of their supply pins

Measured by `check_board.py` (`decoupling` in `test/board-report.json`): the capacitor's supply pad centre to the IC supply pin centre, and the capacitor's AGND pad centre to the nearest AGND via.

| Cap → pin | Rail | Pad to pin | AGND via |
| --- | --- | --- | --- |
| C7 / C9 → U1.4 | VCC | 2.04 / 4.23 | 2.62 / 1.38 |
| C8 / C10 → U1.11 | VEE | 2.04 / 4.23 | 0.75 / 0.75 |
| C11 / C13 → U2.4 | VCC | 2.04 / 3.11 | 1.33 / 0.86 |
| C12 / C14 → U2.11 | VEE | 2.04 / 4.45 | 0.85 / 1.17 |
| C15 / C17 → U3.4 | VCC | 2.04 / 4.23 | 0.95 / 0.96 |
| C16 / C18 → U3.11 | VEE | 2.04 / 4.23 | 1.24 / 1.67 |
| C19 → U4.8, C20 → U4.4 | VCC, VEE | 1.98, 1.98 | 1.00, 1.11 |
| C21 → U5.11, C22 → U5.2 | VCC, VEE | 1.81, 1.75 | 0.75, 1.05 |
| C3 → U6.2 | VCC | 2.77 | 1.34 |

The first capacitor of each quad op-amp pair is 2.04 from its pin. The J4 re-route left C8, C10 and C21 2.6–3.4 mm from a via, so `route.py FIXUPS` adds a via beside each. C7 is the longest return at 2.62: the clearance search found no spot beside it clear of the CV_CLAMP sense track.

## OUT sense loop is Kelvin: the legs meet only at the J3 tip pad

- The OUT_TIP drive leg (U5 S3, pin 9) and sense leg (U5 S4, pin 4) are separate 0.25 mm pre-routes. Each goes B stub, via, F, into the J3 tip pad, 0.7 mm apart along the J3 pads, and they join only at that pad. OUT_TIP totals 37.7 mm (F 32.0, B 5.7, 2 vias). The router added no OUT_TIP copper.
- OUT_SENSE is 24.10 mm (F 16.82, B 4.03, In1 3.25, 3 vias). OUT_FB is 40.86 (In1 25.51, B 15.34, 4 vias). OUT_DRV is 14.39, all on B with no vias.

## Long reference and protected-input runs are open risks

| Net | Length | Layers | Before the J4 re-route |
| --- | --- | --- | --- |
| IN_PROT | 99.3 | F 57.34, B 27.12, In1 14.87; 4 vias | 91.6 |
| CV_PROT | 105.5 | F 70.88, B 19.27, In1 15.39; 6 vias | 94.2 |
| REF5 | 118.0 | F 54.22, In1 51.61, B 12.18; 6 vias | 122.6 |
| REFN5 | 109.4 | In1 79.24, F 16.06, B 14.14; 4 vias | 125.6 |
| REF_OUT | 79.8 | F 47.94, B 31.82; 2 vias | 82.4 |

Re-routing for J4 did not shorten them as a group: REF5 and REFN5 got shorter, IN_PROT and CV_PROT longer. The lengths are set by placement: U1 is at the top, the jacks and U5 are near the bottom, and RV2 takes REF5/REFN5 at Y 42. No router setting changes that.

U1 (input buffers) stays at the top because no other band fits a TSSOP-14 courtyard. The protected inputs therefore run from the jack area near Y 64–84 up to Y 14 on F. On F they sit over In1, a supply pour, not over AGND, and they have no guard tracks. IN_PROT and CV_PROT come after the protection network, so they are driven by the source through the series resistor. Expect pickup from the lamp drive runs (LIN_DRV 43.1 mm: F 40.5, B 2.6). The 0.5 mm lamp rule does not cover IN_PROT and CV_PROT. Measure the noise floor at TP outputs on the first sample. The variant-local fix is to move U1 next to U5, which needs a smaller buffer package or a shared schematic change (proposed to the manager).

## Silkscreen passes DRC

`tzdm ao-3u` and the revision `A5-r2` are on B (visible in the case). J4 has `-12` 2.6 below pin 1 (NEG_RAW, bottom row, X 2.25 Y 67.86) and `+12` above pin 9 (POS_RAW, top row, X 2.25 Y 47.75, the nearest free silk above J4). 68 reference designators fit on silk. Every placed part is labelled on the assembly drawings `fab/assembly/tzdm-ao-3u-assembly-{top,bottom}.{svg,pdf}` (30 top, 61 bottom; generated by `hardware/shared/gen/assembly_drawing.py`, checked by `verification/assembly_drawings.py`). Polarity marks come from the footprints. Silk DRC (`--severity-all`) is clean.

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
- BOM: 33 lines, 91 placed parts. CPL: 91 rows (top 30, bottom 61). TP1–TP6 and MH1 are not assembled. **6 parts have no LCSC code in the shared schematic**: D9, D14, D19 (APHHS1005QWF/D white lamps) and J1–J3 (WQP518MA); A17 replaced BAS16GW-QX at D5–D8, D10–D13 and D15–D18 with 1N4148W C81598. Those two lines are held blank by project decision (no substitution) and need global sourcing or consignment; the BOM leaves the cells blank rather than inventing codes. C6 (C2181873), R1/R2 (C4148360), R6 (C137771) and RN2/RN3 (C1731054) carry distributor-identity codes verified 2026-12-18; R1/R2 and RN2/RN3 had stock 0 that day (`verification/sourcing/sourcing.md`).
- Hand-solder or selective-solder joints: 29 THT (RV1, RV2 2 × 5 including tabs; J1–J3 3 × 3; J4 10). B carries SMD on the wave side, so THT cannot be wave-soldered. Plan for selective soldering, a pallet, or 29 hand joints.
- Mechanical operations: the card has one NPTH (MH1 Ø3.2). The panel is a separate 2-layer FR-4 order (no copper, black mask, white silk) with NPTH bores and two 3.2 × 4.2 slots. JLC lists the minimum non-plated slot as 1.0 and non-plated slot tolerance as ±0.2.

## Fabrication files are regenerated by `gen/fab.py`

`fab/` holds Gerbers and drill files for the card and the panel (creation dates stripped), the JLCPCB BOM and CPL, Fab and copper SVGs plus F/B Fab PDFs, PNG renders (front, rear, edge and iso for card and panel), `3d-manifest.json`, and two viewer GLBs. Every committed file is the output of the last `fab.py` run. `fab.py` builds into a scratch directory beside `fab/` and replaces `fab/` only after every step has succeeded.

- Byte-reproducible across runs: Gerbers, drill files, BOM, CPL, SVGs, PDFs, and the front and rear PNGs.
- Not byte-reproducible: KiCad's edge and iso renders differ by a few anti-aliased pixels between runs (up to 5104 pixels, at most 29/255 per channel). The GLBs also differ byte-wise between runs.
- Viewer GLBs (`fab/3d/*-viewer.glb`): board body, parts, outer pads, solder mask and silkscreen. The card is 3,590,120 bytes and the panel 212,108 bytes. The manifest records each file's SHA-256 and the SHA-256 of the board it came from (`source_sha256`). The tracks and pours are what pushed the full card GLB to 5.1 MB.
- Not committed: both full-copper GLBs (the card one is 5,330,628 bytes) and both STEP files. They go to `/tmp/tzdm-ao-3u-3d` and are recorded by hash. 64 card parts have no 3D model, because the KiCad 3D library is not installed on the build machine. The manifest lists them. Renders and 3D files are illustrations, not fit evidence. Fit evidence is `test/check_fit.py` plus the analytic stack in `test/check_board.py`.
