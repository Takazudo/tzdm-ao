---
name: component-bourns-ptv09a-4225f-b103
description: Resolve the Bourns PTV09A-4225F-B103 10 kOhm linear center-detent potentiometer candidate (LCSC C5440403) for RV1/RV2: identity, detent, land, ratings, centre-error budget and open checks. Use whenever PTV09A-4225F-B103, C5440403 or a center-detent RV1/RV2 change is relevant.
---

# Exact component evidence owner (audited candidate)

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. This record is an audited **candidate** (`candidate-ptv09a-4225f-b103` in `candidates.json`): it has no inventory line, no placement and no schematic, generator or board use. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A data sheet does not qualify procurement, physical fit or the circuit.

## Record

- rec-ptv09a-4225f-b103: Bourns PTV09A-4225F-B103 (PTV09A-4 horizontal/rear mount, center detent, 25 mm F shaft), LCSC C5440403: center-detent panel potentiometer candidate (RV1, RV2).

## Open review points

- Same Bourns PTV09 data sheet bytes as the fitted PTV09A-4025F-B103; only the detent option code (2 = center) differs, so the land, shaft and nets are unchanged.
- The data sheet gives detent torque but not the detent position relative to the resistance centre. Each 1 % of travel off centre is 0.02 V/V of gain (RV1) and 100 mV of offset (RV2); the marked-centre limits need the detent within about 2.4 % of travel. NEEDS BENCH on samples.
- Stock 0 at JLCPCB on 2026-12-20. Owner decision 2026-12-20: keep as a candidate and decide after the bench measurement; trims are not added.
