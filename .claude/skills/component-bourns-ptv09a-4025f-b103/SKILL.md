---
name: component-bourns-ptv09a-4025f-b103
description: Resolve the Bourns PTV09A-4025F-B103 10 kOhm linear 25 mm shaft potentiometer (LCSC C7262626) for RV1/RV2: identity, shaft, land, ratings and open panel checks. Use whenever PTV09A-4025F-B103, C7262626 or an RV1/RV2 shaft change is relevant.
---

# Exact component evidence owner (retired)

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. This record is retired: the owner rule of 2026-12-24 asks for a centre click on a control with its zero in the middle, so PTV09A-4225F-B103 (`line-ptv09a-4225f-b103`) took RV1 and RV2. It stays as the REJECTED candidate `candidate-ptv09a-4025f-b103` in `candidates.json`, with no placement. It has the same body, land and pins and is the fallback when the click part cannot be bought. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A data sheet does not qualify procurement, physical fit or the circuit.

## Record

- rec-ptv09a-4025f-b103: Bourns PTV09A-4025F-B103 (PTV09A-4 horizontal/rear mount, 25 mm F shaft), LCSC C7262626: panel potentiometer (RV1, RV2).

## Open review points

- Same Bourns PTV09 data sheet bytes as the retired PTV09A-4020F-B103; only the shaft (25 mm, 12 mm flat) differs.
- Knob seat and panel protrusion (14.4 mm nominal) remain NEEDS BENCH per A16.
- Fitted from A17 (Takazudo/tzdm-ao#39) to A22; its pin-map nets are those of that time.
