---
name: component-bourns-ptv09a-4025f-b103
description: Resolve the Bourns PTV09A-4025F-B103 10 kOhm linear 25 mm shaft potentiometer (LCSC C7262626) for RV1/RV2: identity, shaft, land, ratings and open panel checks. Use whenever PTV09A-4025F-B103, C7262626 or an RV1/RV2 shaft change is relevant.
---

# Exact component evidence owner (fitted draft line)

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. A17 (Takazudo/tzdm-ao#39) adopted this record as inventory line `line-ptv09a-4025f-b103` at RV1, RV2 on both tzdm-ao-1u and tzdm-ao-3u, replacing PTV09A-4020F-B103. The adoption is a draft design selection: it is not assembled, measured or qualified. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A data sheet does not qualify procurement, physical fit or the circuit.

## Record

- rec-ptv09a-4025f-b103: Bourns PTV09A-4025F-B103 (PTV09A-4 horizontal/rear mount, 25 mm F shaft), LCSC C7262626: panel potentiometer (RV1, RV2).

## Open review points

- Same Bourns PTV09 data sheet bytes as the retired PTV09A-4020F-B103; only the shaft (25 mm, 12 mm flat) differs.
- Knob seat and panel protrusion (14.4 mm nominal) remain NEEDS BENCH per A16.
- Adopted in A17 (Takazudo/tzdm-ao#39); the pin-map nets follow the regenerated `hardware/shared/ao.kicad_sch`.
