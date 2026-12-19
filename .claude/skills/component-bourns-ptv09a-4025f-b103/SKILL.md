---
name: component-bourns-ptv09a-4025f-b103
description: Resolve the Bourns PTV09A-4025F-B103 10 kOhm linear 25 mm shaft potentiometer candidate (LCSC C7262626) for RV1/RV2: identity, shaft, land, ratings and open panel checks. Use whenever PTV09A-4025F-B103, C7262626 or an RV1/RV2 shaft change is relevant.
---

# Exact component evidence owner (audited candidate)

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. This record is an audited **candidate** (`candidate-ptv09a-4025f-b103` in `candidates.json`): it has no inventory line, no placement and no schematic, generator or board use. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A data sheet does not qualify procurement, physical fit or the circuit.

## Record

- rec-ptv09a-4025f-b103: Bourns PTV09A-4025F-B103 (PTV09A-4 horizontal/rear mount, 25 mm F shaft), LCSC C7262626: panel potentiometer candidate (RV1, RV2).

## Open review points

- Same Bourns PTV09 data sheet bytes as the fitted PTV09A-4020F-B103; only the shaft (25 mm, 12 mm flat) differs.
- Knob seat and panel protrusion (14.4 mm nominal) remain NEEDS BENCH per A16.
- Adoption is decided in A17 (Takazudo/tzdm-ao#39); the pin-map nets are the intended mapping of the replaced part, not a verified placement.
