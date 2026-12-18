# WQP518MA footprint geometry: hold, coupon ready to measure

Refs [#21](https://github.com/Takazudo/tzdm-ao/issues/21) (A7). This report checks the shared `tzdm-ao:Jack_3.5mm_QingPu_WQP518MA` footprint and its six placements against the Qingpu drawing. Checked 2026-12-18 against base `24bbe31`. Nothing was ordered or fabricated, and no production file was changed.

## Drawing copies verified: both hashes match, neither copy is manufacturer-hosted

| Copy | URL | Bytes | SHA-256 (inspected) | What the PDF itself claims |
| --- | --- | --- | --- | --- |
| LCSC C53058333 | `https://datasheet.lcsc.com/datasheet/pdf/7a6a35ad61f85bdb7f245bd6401824f6.pdf?productCode=C53058333` | 63 304, `%PDF-`, `application/pdf`, HTTP 200, Last-Modified 2025-11-26 | `579fcc1a49665b088530ecf4569badcfba5dd953afc1cc4f673ae54ff53f4eef` (matches) | Title block: WENZHOU QINGPU ELECTRONICS CO., LTD; MODEL NO WQP-WQP518MA; TYPE PHONE JACK; UNIT MM; TOLERANCE ±0.15; ANGLES ±1.5°; SCALE 3:1; VER 1; PAGE 1 OF 1. The DESIGNER, CHECK and APPROVED fields are blank. The PDF was produced by "Any DWG to PDF Converter", created 2019-08-02 and modified 2023-11-06. It is vector line art with no extractable text. |
| Tayda | `https://www.taydaelectronics.com/datasheets/files/w-qp-518ma_drawings.pdf` | 123 826, `%PDF-`, `application/pdf`, HTTP 200, Last-Modified 2025-04-23 | `e268002a622e9818141dc0177840efea94fb2e2a6ab6d57e5646d2efe549afe7` (matches) | A raster recomposition made in Serif Affinity Photo 1.9.2 (PDF Creator field), created 2021-08-12. It has the same views and the same dimensions, rearranged, but **no title block**: no manufacturer name, model number, tolerance or revision appears on the page. Only the file name names the part. |

**Authority.** The LCSC copy is a manufacturer-authored drawing served by a distributor. It is a mirror (`MANUFACTURER_MIRROR`), not manufacturer-primary, because no Qingpu-hosted copy has been found. The Tayda copy is a distributor derivative of the same drawing. It does not identify itself, so it can only corroborate the LCSC copy's numbers; it cannot add authority. Both copies have one physical page, index 0. The printed label is "PAGE 1 OF 1" on the LCSC copy and absent on the Tayda copy. The working copies are under `.circuit-cache/sources/src-wqp518ma-drawing-{lcsc,tayda}/` (git-ignored).

## The three callouts are not proven terminal sections

The callouts are 0.5X1.5, 0.6X1.5 and 0.6X1.3. They appear only under **PCB LAYOUT (TOP VIEW)**, PDF index 0 (LCSC copy, right-hand figure). Each is a leader to a small rectangle centred on a terminal position. The drawing never says *hole*, *slot*, *terminal* or *recommended*, and no tolerance applies to the callouts specifically.

| Callout | Pin (leader) | Position in the PCB LAYOUT | Rectangle as drawn (measured at 600 dpi, 75.6 px/mm from the 4.92 dimension) | Verdict |
| --- | --- | --- | --- | --- |
| 0.5X1.5 | ③ tip, pad T | 4.92 from the axis line, alone on its side | 0.50 × 1.49; long side perpendicular to the pin row | **Ambiguous; leans towards a PCB opening/land.** The side view (PDF index 0, middle figure) draws terminal ③ about 0.25 mm thick along the pin row. That is scaled from an undimensioned line, which is weak evidence, but it is half the callout's 0.5. |
| 0.6X1.5 | ② tip-normal, pad TN | 3.38 from the axis on the other side | 0.58 × 1.49; long side perpendicular to the pin row | **Ambiguous; leans towards an opening.** The side view draws terminal ② about 0.25 mm thick (scaled, undimensioned). |
| 0.6X1.3 | ① sleeve, pad S | 6.48 (3.38 + "3.1000") | 0.58 × 1.30; long side perpendicular to the pin row | **Not the terminal's width at the body.** The front view (PDF index 0, left figure) **dimensions** the sleeve tab leaving the body bottom as **0.8** wide (tangential) and **1.5** below the body, where the callout gives 1.3 tangential. The lead then bends back (side view), so its section at the board plane is not dimensioned anywhere. |

The drawing therefore does not establish a guaranteed maximum blade geometry. Read literally, the callouts are a board-pattern annotation, and its dimensioned views contradict the "blade = callout" reading for pin ①. A rectangular 0.5 × 1.5 plated hole cannot be fabricated as drawn: JLCPCB does not make plated rectangles without rounded corners, and its 2-layer plated slots must be at least 0.5 wide and 2 × as long as wide. The drawing also does not prove the "opening" reading. No figure gives the terminals' cross-section at the seating plane.

## The footprint matches the drawing frame exactly; hole fit is unproven

**Mapping to the footprint frame.** In the PCB LAYOUT, all three terminals sit on one line (the vertical centre line) through the horizontal axis line. Pin ③ is 4.92 on one side; pins ② and ① are 3.38 and 6.48 on the other. The side view agrees: 8.3 = 4.92 + 3.38 between ③ and ②, and 3.1000 from ② to the end of the bent ① lead. The front view puts the bushing axis 6 from the top and 4.5 from the bottom, with ① leaving the bottom face. The footprint's barrel-axis frame matches this exactly:

- origin on the bushing axis;
- pads on x = 0: S (①) at y = −6.48, TN (②) at −3.38, T (③) at +4.92;
- the callout rectangles' long side is the footprint's x direction, *tangential*.

**Placements.** `hardware/shared/test/check_jack_footprint.py` checks all six placements. Every pad is at its library offset rotated by the footprint angle, with zero offset across the pin row. The library footprint is `hardware/shared/lib/tzdm-ao.pretty/Jack_3.5mm_QingPu_WQP518MA.kicad_mod`, imported unchanged from the OSC library (`hardware/shared/gen/library.py`, no `FOOTPRINT_EDITS`); its description reads "PJ398SM shared footprint per Thonk … Verify fit on coupon".

| Board | Ref | Origin (mm) | Rot | S (net) | TN | T (net) |
| --- | --- | --- | --- | --- | --- | --- |
| 1U | J1 | 109.5, 114.608 | 90 | 103.02, 114.608 (/AO/AGND) | 106.12, 114.608 (unconnected) | 114.42, 114.608 (/AO/IN_TIP) |
| 1U | J2 | 109.5, 125.042 | 90 | 103.02, 125.042 (/AO/AGND) | 106.12, 125.042 | 114.42, 125.042 (/AO/OFFSET_TIP) |
| 1U | J3 | 164.2, 119.5 | 0 | 164.2, 113.02 (/AO/AGND) | 164.2, 116.12 | 164.2, 124.42 (/AO/OUT_TIP) |
| 3U | J1 | 110, 104 | 0 | 110, 97.52 (/AO/AGND) | 110, 100.62 | 110, 108.92 (/AO/IN_TIP) |
| 3U | J2 | 110, 124 | 0 | 110, 117.52 (/AO/AGND) | 110, 120.62 | 110, 128.92 (/AO/OFFSET_TIP) |
| 3U | J3 | 110, 144 | 0 | 110, 137.52 (/AO/AGND) | 110, 140.62 | 110, 148.92 (/AO/OUT_TIP) |

All six are on F.Cu, with the same pads as the library:

- S: rect 1.93 × 1.83, round drill 1.22;
- TN: circle 2.13, round drill 1.42;
- T: circle 2.13, round drill 1.43.

## The current round drills fit only if the callouts are not blade sections

If the callouts were blade sections, the held drills would interfere at nominal size: by 0.076 mm (T), 0.098 (TN) and 0.106 (S) per side. A 1.5 mm-wide blade cannot pass a Ø1.43 hole at all. If the callouts are openings, the drawing does not give the blade size, and the held drills may fit. The coupon `hardware/coupons/wqp518ma-fit/` settles it on the bench. It has:

- C0, the held footprint;
- R0, tight round holes;
- R1–R3, larger round holes;
- ST1/ST2, tangential slots;
- SR1/SR2, radial slots.

The full parameter table is in `params.md`. KiCad 10.0.9 DRC reports 0 violations and 0 unconnected. The coupon regenerates byte-identically.

**Recommendation: hold.** Do not change the production drills now; no authoritative evidence proves a specific correction. The deciding measurement is the per-terminal maximum cross-section diagonal *d_max* (width × thickness, 0.3 and 0.8 mm below the seating face), on at least 5 jacks from the fitted lot, together with the C0 insertion grade.

- Keep Ø1.22 / 1.42 / 1.43 if d_max ≤ 1.04 (S), 1.24 (TN) and 1.25 (T), and C0 seats flat by finger pressure.
- Otherwise switch to the smallest coupon site that meets the rule, in this order: R1 (1.45 / 1.65 / 1.60), R2 (1.55 / 1.75 / 1.70), R3 (1.65 / 1.85 / 1.80), then ST2.

Either correction is a separate coordinated change that regenerates and re-verifies both boards.

## The check rejects all ten negative mutations

`python3 hardware/shared/test/check_jack_footprint.py` (last result: `check-jack-footprint.json`) passes on the library, all six placements, the pin map and the coupon (C0 is the held geometry; SR1/SR2 are detected as radial). It rejects all ten mutations:

- T drill 1.43 → 1.30, in the library and on 1U J1;
- a radial slot, in the library TN and on 3U J2 T;
- S/T pad names swapped;
- TN moved 0.2 mm;
- S/T nets swapped on 1U J3;
- a pad rotated 90° relative to its footprint;
- a footprint flipped to B.Cu;
- TN pushed off the axis line.

## Remaining risks

- Terminal positions are drawing nominals ±0.15 on a mirror drawing; real terminal positions are unmeasured (worksheet A).
- A jack sold as PJ398SM-compatible from another lot may differ.
- Panel nut and panel hole are still unsourced (`fact-wqp518ma-panel-hardware`). This coupon does not test panel alignment.
- The coupon is 2-layer; production is 4-layer 0.8 mm. The hole tolerance is the same on the fab page, but the plated barrel and thermal behaviour during soldering differ slightly.
