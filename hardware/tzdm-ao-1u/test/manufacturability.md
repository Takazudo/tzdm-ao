# tzdm-ao-1u JLCPCB manufacturability review

**Fabrication is within JLC's standard four-layer limits. Assembly is blocked by 3 BOM lines held with no LCSC code, 2 lines listed at stock 0, 22 THT joints and the 70 × 70 Standard-PCBA minimum.** Nothing was uploaded or quoted.

Capabilities source: the JLCPCB PCB capabilities and assembly capabilities pages, fetched 2026-12-17 and recorded in `mechanical.md` (page SHA-256 `51fb615c…aae6` and `4842fdb9…14df`). They were not re-fetched for this review. The stackup is JLC04081H-3313, 0.8 mm, 4 layers, from the pinned 2026-11-17 impedance-selector record (`mechanical.md`). Board numbers come from `cad/tzdm-ao-1u.kicad_pcb` and `cad/fab/`.

## Board fabrication passes every listed minimum

| Item | JLC (2026-12-17) | Board | Margin |
| --- | --- | --- | --- |
| Track / space, multilayer 1 oz | 0.09 / 0.09 | 0.15 / 0.15 (signal), 0.20 (sense, power) | ≥ 0.06 |
| Via hole / diameter | 0.15 min, 0.2 preferred; diameter ≥ hole + 0.1; 0.2–0.25 holes under 0.45 cost extra | 0.20 / 0.45 (139 vias) | at the no-surcharge limit |
| Via annular ring | (0.45 − 0.20) / 2 = 0.125 | 0.125 | 0 |
| PTH annular ring | 0.15 min, 0.20 recommended | ≥ 0.30 (J4 0.35) | +0.10 |
| PTH drills | | 1.0, 1.22, 1.42, 1.43; RV1/RV2 tab slots 1.8 × 2.2 | slots are plated, see below |
| Hole to hole | 0.45 | DRC rule 0.45, clean | |
| PTH to track / via hole to track | 0.28 / 0.20 | DRC rules 0.28 / 0.20, clean | |
| Copper to routed edge | ≥ 0.20 | 0.30 rule, plus a 0.15 router inset | +0.10 |
| Silk text | ≥ 1.0 high, 0.15 stroke; pad to silk 0.15 | 1.0 / 0.15; DRC silk clearance 0.15; `--subtract-soldermask` on export | 0 |
| Thickness | 0.8 ± 0.1 | 0.8 | |
| Outline | | 70.05 × 21.65 (Edge.Cuts bounding box including line width) | |

- The PTV09A tab holes are plated oblong slots, 1.8 × 2.2, from the shared footprint. JLC routes plated slots of at least 0.5 width, so the 1.8 slot is in range. Slot tolerance is looser than for a round drill.
- Fab files: Gerber RS-274X without X2 attributes (`--no-x2`), separate PTH/NPTH Excellon in mm, drill maps and a job file, all in `cad/fab/gerber/`. The panel has its own set in `cad/fab/panel-gerber/`, with NPTH only and no copper.

## Assembly needs two-sided Standard PCBA, an array and THT work

- **Two sides.** The front has 36 parts: 5 panel THT, 4 LEDs, 27 SMT. The rear has 61: 54 SMT, 6 test pads and J4. Economic PCBA is one side only, so this needs Standard PCBA.
- **Size.** Standard PCBA has a 70 × 70 minimum and needs rails and fiducials. The 70.0 × 21.6 card needs an array with rails, for example 1 × 3 with 5 mm rails (A2 planned 2 × 3 at 12HP). Fiducials go on the rails. The card itself has none.
- **BOM.** 34 lines and 91 placed parts in `cad/fab/tzdm-ao-1u-bom.csv`; the 6 test pads are bare copper and are excluded from the BOM. The LCSC codes are copied from the schematic only. `check_board.py` checks every code against the component inventory.
- **1 BOM line has no LCSC code** in the schematic or the inventory, held blank by project decision (no substitution): `WQP518MA` (J1–J3), consigned before an assembly order. A17 replaced `BAS16GW-QX` with 1N4148W C81598 at D5–D8, D10–D13 and D15–D18; A18 replaced `APHHS1005QWF/D` at D9/D14/D19 with XL-1005UWC C20613596. Four lines that were blank now carry distributor-identity LCSC codes verified on 2026-12-18 (`verification/sourcing/`): `1.2 1%` R6 C137771, `100k 0.05% x4` RN2/RN3 C1731054, `1n 50V C0G` C6 C2181873, `2.2 5% fusible` R1/R2 C4148360. RN2/RN3 and R1/R2 had stock 0 on that date. No codes were invented; unresolved placements per board went from 24 to 18 (`verification/sourcing/sourcing.md`).
- **CPL.** 91 rows in `cad/fab/tzdm-ao-1u-cpl.csv`: KiCad footprint centre, mm, Y up, Top/Bottom, and KiCad rotation. `check_board.py` cross-checks every row against the board. JLC's rotation convention differs per package from KiCad's for some footprints (SOD-123, SOT-23, TSSOP pin-1 origin). The placement preview must be checked before ordering: this review cannot see JLC's library orientation.
- **THT.** 29 joints: J1–J3 3 × 3, RV1/RV2 2 × 5 including the tabs, J4 10.
  - All 29 are hand or selective joints. 19 of them sit on the rear among SMT parts, and every rear SMT courtyard is ≥ 0.60 from a front THT pad.
  - J4 is a rear part whose 10 joints are soldered on the front.
  - After soldering, cut the RV1/RV2 mounting tabs to 2.0 past the rear face: the J4 IDC socket seats 2.5 above it, 0.3 beside the tabs.
  - WQP518MA has no adopted LCSC code (the WQP-WQP518MA listing C53058333 had stock 0 on 2026-12-18), and PTV09A has 8 against 2 per board (`verification/sourcing/sourcing.md`, 2026-12-18).
- **Assembly drawings.** `cad/fab/assembly/tzdm-ao-1u-assembly-{top,bottom}.{svg,pdf}` are drawn by `hardware/shared/gen/assembly_drawing.py` from drawing-only copies (the production silkscreen is untouched): fab bodies and pads at 3:1, the bottom mirrored, one reference label per CPL part (36 top, 55 bottom) inside or beside the part or on a leader, filled cathode/tip/pin-1 pads, and a reference/value/rotation table. `verification/assembly_drawings.py` checks coverage, label geometry and reproducibility. Silkscreen refdes that would sit under a part body (inside any courtyard on its side) or collide with pads or other silk stay hidden on the board (73 of 97 parts); `check_board.py` fails on any silk text inside a courtyard.
- **Polarity and pinout.** The footprint silk carries pin-1 and polarity marks for the diodes, LEDs, ICs and J4. The J4 pinout (`+12` / `GND` / `-12 STRIPE`, stacked top to bottom like the pins) is on the rear silk, the side J4 and its cable sit on, at (45.15, 15.33), 0.19 from the J4 courtyard. The placer reserves that window before the power-entry chain. `check_board.py` requires the pinout on J4's side within 3.0 of its courtyard. The rear silk carries "rev A10" and "tzdm ao-1u" at 1.0 mm.

## The panel is 2.0 mm black anodised aluminium

70.80 × 39.65, nine round holes (3 × Ø6.6, 2 × Ø6.8, 4 × Ø2.2) and two screw slots 10.28 × 3.2, white print on the front only. The slots leave 0.90 of metal beside them. The KiCad file and Gerbers hold the shapes; the panel maker, the print method and the file format are open. See [Open before a panel is ordered](https://tzdm.zudolab.dev/docs/architecture/panels/#open-before-a-panel-is-ordered).
