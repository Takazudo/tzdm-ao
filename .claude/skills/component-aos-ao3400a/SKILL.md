---
name: component-aos-ao3400a
description: Resolve the exact Alpha & Omega Semiconductor AO3400A N-channel SOT-23 MOSFET (LCSC C20917) used as the -12 V soft-start pass FET Q2: identity, pins, limits, SOA readings and open layout checks. Use whenever AO3400A, C20917 or the -12 V soft-start is relevant.
---

# Exact component evidence owner (fitted draft line)

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. A20 (Takazudo/tzdm-ao#55) adopted this record as inventory line `line-ao3400a` at Q2 on both tzdm-ao-1u and tzdm-ao-3u, the -12 V soft-start pass FET after the SS14. The adoption is a draft design selection: it is not placed (A22), assembled, measured or qualified. Preserve `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or a same-name part from another vendor (JLCPCB also lists UMW, BORN and GOODWORK parts named AO3400A).

## Record

- rec-ao3400a: Alpha & Omega Semiconductor AO3400A (SOT-23), LCSC C20917: -12 V soft-start pass FET (Q2).

## Open review points

- The data sheet has no package outline; the land is the reused KiCad IPC SOT-23.
- SOA and transient thermal figures are chart readings for 1 in2 of 2 oz copper; the simulation model is a datasheet-fitted level-1 substitute (no AOS SPICE model was retrievable).
- Placement, copper and thermal path belong to A22 (Takazudo/tzdm-ao#57); inrush at power-up needs a bench check.
- Vendor bytes are stored in Takazudo/circuit-dev-resources at `alpha-and-omega/ao3400a/ao3400a-datasheet-rev-3.1-2023-07.pdf`.

## Human component reference

- [AO3400A](/docs/components/records/ao3400a/)

See the [component catalog](/docs/components/catalog/) and
[cross-component rules](/docs/components/integration/). These pages are generated from this
bundle's JSON files and add nothing to them.
