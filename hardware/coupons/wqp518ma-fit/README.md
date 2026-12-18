# WQP518MA terminal-fit coupon

Refs [#21](https://github.com/Takazudo/tzdm-ao/issues/21). A bench-only test board for the Qingpu WQP-WQP518MA 3.5 mm panel jack. It is **not** a production board. It is not in `circuit/publication/*.json`, `doc/public` or the viewer manifests, and this repository never orders it. The production footprint `tzdm-ao:Jack_3.5mm_QingPu_WQP518MA` is on **HOLD** until this coupon has been measured. The findings are in [`hardware/shared/test/wqp518ma-geometry.md`](../../shared/test/wqp518ma-geometry.md).

## Files

| File | What it is |
| --- | --- |
| `gen_coupon.py` | The single source (KiCad 10.0.9 python). It writes every file below except `README.md`. |
| `wqp518ma-fit.kicad_pcb` / `.kicad_pro` / `.kicad_dru` | The coupon: 51 × 92 mm, 2 layers, 0.8 mm thick (the same thickness as both production boards), nine jack sites. |
| `params.json` / `params.md` | The parameter table: the drills, the least-material finished holes, the pads, the computed clearances and the rings. |
| `drc-result.json` | The kicad-cli DRC summary, plus a probe that shows the `.kicad_dru` rules are applied. |

To regenerate and check, run these from the repository root:

```sh
/usr/bin/python3 hardware/coupons/wqp518ma-fit/gen_coupon.py          # write
/usr/bin/python3 hardware/coupons/wqp518ma-fit/gen_coupon.py --check  # rebuild in a temp dir; byte compare
/usr/bin/python3 hardware/coupons/wqp518ma-fit/gen_coupon.py --drc    # 0 violations, 0 unconnected expected
python3 hardware/shared/test/check_jack_footprint.py                 # C0 = held library geometry; SR* flagged radial
```

## Frame and sites

Every site uses the shared barrel-axis frame. The bushing axis is at the footprint origin. The pins lie on x = 0, with S at −6.48, TN at −3.38 and T at +4.92 mm (drawing pins 1, 2 and 3). The pad pitch never changes; only the holes and pads change. A slot is **tangential** (`t` on the silk) when its long axis is perpendicular to the pin row, which is how the drawing draws its callout rectangles. It is **radial** (`r`) when the long axis runs along the pin row.

| Site | Purpose | T | TN | S |
| --- | --- | --- | --- | --- |
| C0 | Current library footprint, unmodified | Ø1.43 | Ø1.42 | Ø1.22 (rect pad) |
| R0 | Tight round holes: a 0.5 × 1.5 blade cannot enter them | Ø1.30 | Ø1.30 | Ø1.10 |
| R1 | Round ≥ nominal callout diagonal (1.581 / 1.616 / 1.432) | Ø1.60 | Ø1.65 | Ø1.45 |
| R2 | R1 + 0.10 | Ø1.70 | Ø1.75 | Ø1.55 |
| R3 | Round ≥ diagonal of callout + 0.15 (1.773 / 1.812 / 1.632) | Ø1.80 | Ø1.85 | Ø1.65 |
| ST1 | Tangential slot that clears the nominal callout at the least-material finished size | 0.80 × 1.80 | 0.95 × 1.90 | 0.90 × 1.80 |
| ST2 | Tangential slot that clears callout + 0.15 at the least-material finished size | 0.95 × 2.10 | 1.05 × 2.10 | 1.05 × 2.10 |
| SR1 | ST1 turned 90°: tests a blade whose long side runs along the pin row | 0.80 × 1.80 | 0.95 × 1.90 | 0.90 × 1.80 |
| SR2 | ST2 turned 90° | 0.95 × 2.10 | 1.05 × 2.10 | 1.05 × 2.10 |

Each alternative pad is the hole plus a 0.35 mm ring. S keeps a rectangular pad as the pin-1 marker. The front silk shows the site ID and the T/TN/S hole sizes. The back (solder-side) silk shows the site ID and the S, TN and T names beside each hole. Each pad has its own net (`<site>-<pin>`) so that DRC checks every pair.

### Clearance arithmetic

In `params.md`, *c* is the clearance per side for a blade centred in the hole. A negative *c* means the blade interferes with the hole. *c* is computed for the blade hypothesis only: the callout is treated as the blade cross-section, short side × long side, with the long side tangential. [`wqp518ma-geometry.md`](../../shared/test/wqp518ma-geometry.md) explains why that hypothesis is **not** established. For a round hole of diameter D, c = D/2 − √(a² + b²)/2. For an obround slot w × L, c = w/2 minus the distance from the blade's worst corner to the slot's centre segment. The columns give:

- nominal drill against the nominal callout
- least-material finished hole (drill − 0.08) against the nominal callout
- least-material finished hole against callout + 0.15, the drawing's general tolerance, applied here only as a hypothesis

Under the blade hypothesis, the held C0 drills interfere by 0.08–0.11 mm per side even at nominal size. In that case the T and TN blades (1.5 wide) could not enter Ø1.43 / Ø1.42 at all. R0 makes that test sharper.

### Fabrication allowances (assumptions, with their source)

These figures come from the JLCPCB capabilities page, <https://jlcpcb.com/capabilities/pcb-capabilities>, read 2026-12-18 06:16 UTC. The working copy is `.circuit-cache/sources/jlcpcb-capabilities/page.html` (git-ignored), sha256 `dbbb51f8454029e27e0e0a1a3af34cdbdeaab4969a47290c3b8038087b45ff3a`, under the Drilling and Traces sections. This is a fab capability page, not a component source. The figures are assumptions for the arithmetic and must be rechecked at order time.

- Through-hole size tolerance is +0.13 / −0.08 mm, and plated slot tolerance is the same. KiCad drill values are finished sizes.
- Hole position tolerance is ±0.075 mm.
- A 2-layer plated slot must be at least 0.5 mm wide, and its length at least 2 × its width.
- PTH annular ring: 2-layer 1 oz, 0.25 recommended, 0.18 absolute minimum.
- Pad hole-to-hole spacing is 0.45. PTH to track is 0.28, with 0.35 recommended.

Worst-case ring = nominal ring − 0.13/2 − 0.075. That gives ≥ 0.165 mm on every coupon pad; the lowest is C0's S rect pad at 0.165 mm. The design-rule file enforces a 0.25 mm minimum ring at nominal size, 0.2 mm copper clearance, 0.5 mm hole-to-hole and 0.28 mm hole clearance. The closest pair is SR2 S–TN, at 0.30 mm copper and 1.00 mm hole to hole.

### Last DRC

`drc-result.json`, from KiCad 10.0.9: **0 violations, 0 unconnected**, with no exclusions. In the rules-active probe, a copy whose ring rule is raised to 0.40 mm reports 27 `annular_width` violations, which shows the `.kicad_dru` is applied. Two runs of the generator gave identical bytes for all five outputs.

## Physical test procedure

Use jacks from the lot that will actually be fitted. Record the supplier, the order or lot code and the date. A jack sold as PJ398SM-compatible is not evidence for a WQP518MA from a different lot. Use at least 5 jacks and one bare coupon. Do not solder until steps 1–4 are complete for every site.

1. **Measure the terminals** (worksheet A). On each jack, measure each of the three terminals with a 0–25 mm micrometer, or with calipers of 0.01 mm resolution. Take two readings:
   - the **width**, tangential to the pin row, perpendicular to the line through the three terminals;
   - the **thickness**, along the pin row.

   Measure at two heights: 0.3 mm and 0.8 mm below the body's rear seating face. Those are the depths that sit inside an 0.8 mm board. Record any burr, twist or taper. Then measure the **position** of each terminal: the distance from the edge of the Ø6 bushing to the near and far edges of the terminal, read as the jack lies on an optical comparator, or with calipers against a flat. From those readings, work out each centre's distance from the bushing axis. Compare them with 4.92 / 3.38 / 6.48. For S, note where the bent sleeve lead crosses the seating plane.
2. **Pin-gauge the holes** (worksheet B). Use a class ZZ pin-gauge set in 0.01 mm steps. For each round hole on the bare coupon, find the largest gauge that goes and the smallest that does not. That gives the actual finished diameter. For each slot, gauge the width and measure the length with gauges or a measuring microscope.
3. **Insertion** (worksheet C). Use a fresh jack at every site. Insert it with the body square to the coupon and grade the result:
   - **free**: it falls in under its own weight;
   - **slip**: it seats by finger pressure;
   - **press**: it needs force;
   - **no**: it will not seat flat.

   If a force gauge is available, record the peak force needed to seat the body flat. A seated body must sit flat with no gap, checked with a 0.05 mm feeler at the four corners. Record which terminal stops a site that does not seat.
4. **Wobble** (worksheet C). With the jack seated but unsoldered, hold the coupon. Push the bushing tip sideways in ±x and ±y. Measure the lateral travel at the thread end with a dial indicator, or with calipers against a fixed stop. Note whether the terminals or the body limit the movement.
5. **Solder and inspect** (worksheet D). Solder the C0 site and the smallest site that graded *slip* or better. Use the project's normal hand-solder process and record the iron temperature, the alloy and the flux. On the solder side, inspect at 10× or more:
   - wetting around the whole hole wall and lead;
   - barrel fill seen from the component side;
   - no lifted pads;
   - fillet shape.

   Then re-measure the bushing position against the coupon edge, to catch any tilt from soldering.
6. Photograph each site after steps 3 and 5. Keep the raw sheets. A later good result never overwrites an earlier failure. When a measurement becomes evidence, record it as a `BENCH_RECORD` source (provenance `BENCH-OBSERVED`), following Workflow F in `circuit/WORKFLOW.md`.

## Worksheets

**A. Terminals**, per jack (mm; give the instrument and its resolution):

| Jack # | Lot | Pin | Width @0.3 | Thick @0.3 | Width @0.8 | Thick @0.8 | Diagonal max | Centre from axis | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 |  | T (3) |  |  |  |  |  |  |  |
| 1 |  | TN (2) |  |  |  |  |  |  |  |
| 1 |  | S (1) |  |  |  |  |  |  |  |

**B. Coupon holes**, finished sizes measured on the bare coupon (mm):

| Site | T go/no-go | TN go/no-go | S go/no-go | Slot length T/TN/S | Board ID / fab |
| --- | --- | --- | --- | --- | --- |
| C0 … SR2 |  |  |  |  |  |

**C. Fit**, one row per site and jack:

| Site | Jack # | Grade (free/slip/press/no) | Peak force N | Seated flat (feeler) | Blocking pin | Wobble x / y mm |
| --- | --- | --- | --- | --- | --- | --- |

**D. Solder**:

| Site | Wetting 360° T/TN/S | Barrel fill | Defects | Bushing shift mm | Photo |
| --- | --- | --- | --- | --- | --- |

## The measurement that decides the production footprint

The decision rests on two numbers:

- **d_max**, the largest terminal cross-section diagonal √(width² + thickness²) measured on any sample, separately for T, TN and S, at 0.3 and 0.8 mm below the seating face;
- the measured terminal **width orientation**, tangential or radial.

The rule is a project choice and an assumption. Keep the held round drills if, for every pin, the least-material finished hole is at least d_max + 0.10 mm. That means d_max ≤ 1.04 mm for S, ≤ 1.24 for TN and ≤ 1.25 for T, and C0 must also grade *free* or *slip* on every sample. Otherwise, choose the smallest R site that satisfies the same rule. Use an ST site only if no round hole up to R3 does. Use SR sites only if the width was measured as radial. That change belongs to a separate coordinated footprint change that regenerates and re-verifies both boards.
