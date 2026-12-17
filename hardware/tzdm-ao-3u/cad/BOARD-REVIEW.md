# tzdm-ao-3u board review · A5 phase B (routed, 4HP)

**HOLD.** The board is routed and passes DRC, but there are no physical samples. Every number below is measured on the committed `tzdm-ao-3u.kicad_pcb` by `test/check_board.py` (`test/board-report.json`) or by the scripts named in each section. Frame coordinates are in mm, measured from the panel's top-left corner as seen from the front.

## Layer use: AGND moved to In2, next to B

| Layer | Use |
| --- | --- |
| F (panel side) | Panel parts, lamps and their bridges and dividers, Kelvin pair, long vertical runs. 893.5 mm of track. |
| In1 | Signal and supply tracks (533.0 mm). VCC poured left of the jack axis and VEE right of it, after routing. |
| In2 | Continuous AGND, AGND only: 1 piece, 1766.2 mm², 85 % of the card. |
| B (rear) | ICs, summing and reference networks. 793.5 mm of track. |

This differs from FIT.md's plan, which put AGND on L2 and power on L3. In2 is the plane next to B, and B is where the summing junctions, reference dividers and op-amp feedback loops sit. Putting AGND there gives those loops the 0.0994 mm 3313 prepreg reference, with no In1 track crossing between them and their return. In1 supply pours added after routing keep the 0.5 mm core between VCC/VEE and AGND as interplane capacitance. A plane on In1 during routing was tried and dropped: other nets broke it into 4–5 pieces (ROUTING.md, attempts 1–7).

## Return paths are continuous for the summing and reference loops

- SUM_SJ is 19.06 mm, all on B, with no vias. ATTEN_SJ is 20.55 mm (B 19.41, 2 vias). INV_SJ is 23.58 mm (B 18.05, In1 5.54, 4 vias). Every B segment lies over the unbroken In2 AGND.
- No track runs on In2 (`layer_rules` in check_board.py fails on any non-AGND copper there, or on an In2 AGND plane under 80 % of the card or in more than one piece).
- AGND reaches In2 through 27 vias. AGND also has 56.1 mm of track (B 50.3, F 5.8), as short stubs from pads to those vias.
- Lamp currents stay away from the high-impedance nodes. The `lamp to sense` rule (0.50 mm from LIN/LCV/LOUT to SUM_SJ, ATTEN_SJ, INV_SJ, REF5, REFN5) passes DRC with no exclusions. The lamp bridges and dividers (D5–D8, D10–D13, D15–D18, R19–R27) are on F, so their loops never share B with the summing network.

## Decoupling capacitors are within 1.75–4.45 mm of their supply pins

Measured from the capacitor's supply pad centre to the IC supply pin centre, with the distance from the capacitor's AGND pad to the nearest AGND via:

| Cap → pin | Rail | Pad to pin | AGND via |
| --- | --- | --- | --- |
| C7 / C9 → U1.4 | VCC | 2.04 / 4.23 | 2.54 / 1.46 |
| C8 / C10 → U1.11 | VEE | 2.04 / 4.23 | 0.99 / 0.84 |
| C11 / C13 → U2.4 | VCC | 2.04 / 3.11 | 0.97 / 0.88 |
| C12 / C14 → U2.11 | VEE | 2.04 / 4.45 | 0.91 / 1.27 |
| C15 / C17 → U3.4 | VCC | 2.04 / 4.23 | 2.71 / 1.02 |
| C16 / C18 → U3.11 | VEE | 2.04 / 4.23 | 1.17 / 1.98 |
| C19 → U4.8, C20 → U4.4 | VCC, VEE | 2.25, 1.98 | 0.95, 1.27 |
| C21 → U5.11, C22 → U5.2 | VCC, VEE | 1.81, 1.75 | 3.42, 0.93 |
| C3 → U6.2 | VCC | 2.77 | 3.66 |

The first capacitor of each quad op-amp pair is 2.04 from its pin. Four AGND returns are longer than 2.5 mm to their via: C7, C15, C21 and C3. Adding a via beside each of those pads is the first change for a later revision.

## OUT sense loop is Kelvin: the legs meet only at the J3 tip pad

- The OUT_TIP drive leg (U5 S3, pin 9) and sense leg (U5 S4, pin 4) are separate 0.25 mm pre-routes. Each goes B stub, via, F, into the J3 tip pad, 0.7 mm apart along the J3 pads, and they join only at that pad. OUT_TIP totals 37.7 mm (F 32.0, B 5.7, 2 vias). The router added no OUT_TIP copper.
- OUT_SENSE is 23.47 mm (B 7.11, In1 16.37, 2 vias). OUT_FB is 18.11 and OUT_DRV 16.69, both all on B with no vias.

## Long reference and protected-input runs are open risks

| Net | Length | Layers |
| --- | --- | --- |
| IN_PROT | 92.9 | F 73.0, B 13.9, In1 6.0; 4 vias |
| CV_PROT | 99.5 | F 73.9, B 12.4, In1 13.2; 5 vias |
| REF5 | 112.7 | In1 68.9, F 35.5, B 8.3; 6 vias |
| REFN5 | 119.4 | F 56.8, In1 49.6, B 13.0; 7 vias |
| REF_OUT | 77.3 | F 52.9, B 17.4, In1 7.0; 4 vias |

U1 (input buffers) stays at the top because no other band fits a TSSOP-14 courtyard. The protected inputs therefore run from the jack area near Y 64–84 up to Y 14 on F. On F they sit over In1, a supply pour, not over AGND, and they have no guard tracks. IN_PROT and CV_PROT come after the protection network, so they are driven by the source through the series resistor. Expect pickup from the lamp drive runs (LIN_DRV 43.7 mm, mostly F). The 0.5 mm lamp rule does not cover IN_PROT and CV_PROT. Measure the noise floor at TP outputs on the first sample. The variant-local fix is to move U1 next to U5, which needs a smaller buffer package or a shared schematic change (proposed to the manager).

## Silkscreen passes DRC

`tzdm ao-3u` and the revision `A5-r1` are on B (visible in the case). J4 has `-12` under pin 1 (NEG_RAW, X 8.0) and `+12` under pin 3 (POS_RAW, X 12.75), each in line with its pin and about 8 mm below the pin row (the nearest free silk). 71 reference designators fit on silk. Every part is on the Fab-layer assembly drawings in `fab/assembly/`. Polarity marks come from the footprints. Silk DRC (`--severity-all`) is clean.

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
- BOM: 32 lines, 91 placed parts. CPL: 91 rows (top 30, bottom 61). TP1–TP6 and MH1 are not assembled. **24 parts have no LCSC code in the shared schematic**: C6, D5–D19 (BAS16GW bridges and white lamps), J1–J3 (WQP518MA), R1, R2 (fusible), R6, RN2, RN3. The BOM leaves those cells blank rather than inventing codes (proposal to the manager).
- Hand-solder or selective-solder joints: 22 THT (RV1, RV2 2 × 5 including tabs; J1–J3 3 × 3; J4 3). B carries SMD on the wave side, so THT cannot be wave-soldered. Plan for selective soldering, a pallet, or 22 hand joints.
- Mechanical operations: the card has one NPTH (MH1 Ø3.2). The panel is a separate 2-layer FR-4 order (no copper, black mask, white silk) with NPTH bores and two 3.2 × 4.2 slots. JLC lists the minimum non-plated slot as 1.0 and non-plated slot tolerance as ±0.2.

## Fabrication files are regenerated by `gen/fab.py`

`fab/` holds Gerbers and drill files for the card and the panel (creation dates stripped), the JLCPCB BOM and CPL (deterministic), Fab and copper SVGs plus F/B Fab PDFs, raytraced PNG renders, `3d-manifest.json` and the panel GLB. Card and panel STEP and the card GLB (5.2 MB, over the 5 MB commit limit) go to `/tmp/tzdm-ao-3u-3d` and are recorded by hash. 64 card parts have no 3D model, because the KiCad 3D library is not installed on the build machine. The manifest lists them. Renders and 3D files are illustrations, not fit evidence. Fit evidence is `test/check_fit.py` plus the analytic stack in `test/check_board.py`.
