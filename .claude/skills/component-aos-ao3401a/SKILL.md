---
name: component-aos-ao3401a
description: Resolve the exact Alpha & Omega Semiconductor AO3401A P-channel SOT-23 MOSFET (LCSC C15127) used as the +12 V soft-start pass FET Q1: identity, pins, limits, SOA readings and open layout checks. Use whenever AO3401A, C15127 or the +12 V soft-start is relevant.
---

# Exact component evidence owner (fitted draft line)

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. A20 (Takazudo/tzdm-ao#55) adopted this record as inventory line `line-ao3401a` at Q1 on both tzdm-ao-1u and tzdm-ao-3u, the +12 V soft-start pass FET after the SS14. The adoption is a draft design selection: it is not placed (A22), assembled, measured or qualified. Preserve `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or a same-name part from another vendor (JLCPCB also lists UMW, BORN and GOODWORK parts named AO3401A).

## Record

- rec-ao3401a: Alpha & Omega Semiconductor AO3401A (SOT-23), LCSC C15127: +12 V soft-start pass FET (Q1).

## Open review points

- The data sheet has no package outline; the land is the reused KiCad IPC SOT-23.
- SOA and transient thermal figures are chart readings for 1 in2 of 2 oz copper; the simulation model is a datasheet-fitted level-1 substitute (no AOS SPICE model was retrievable).
- Placement, copper and thermal path belong to A22 (Takazudo/tzdm-ao#57); inrush at power-up needs a bench check.
- Vendor bytes are stored in Takazudo/circuit-dev-resources at `alpha-and-omega/ao3401a/ao3401a-datasheet-rev-3.1-2023-12.pdf`.

## Human component reference

- [AO3401A](/docs/components/records/ao3401a/)

See the [component catalog](/docs/components/catalog/) and
[cross-component rules](/docs/components/integration/). These pages are generated from this
bundle's JSON files and add nothing to them.
