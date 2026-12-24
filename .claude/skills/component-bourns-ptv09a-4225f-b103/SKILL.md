---
name: component-bourns-ptv09a-4225f-b103
description: Resolve the Bourns PTV09A-4225F-B103 10 kOhm linear 25 mm shaft potentiometer with a centre click (LCSC C5440403) at RV1/RV2: identity, click, shaft, land, ratings, centre-error budget and open checks. Use whenever PTV09A-4225F-B103, C5440403 or an RV1/RV2 change is relevant.
---

# Exact component evidence owner (fitted draft line)

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. Inventory line `line-ptv09a-4225f-b103` fits this part at RV1 (ATTEN) and RV2 (OFFSET) on both tzdm-ao-1u and tzdm-ao-3u. The owner rule of 2026-12-24 asks for it: a control with its zero in the middle has a centre click, any other control has none ([common rules](https://tzdm.zudolab.dev/docs/architecture/rules/)). The boards are not assembled, measured or qualified. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A data sheet does not qualify procurement, physical fit or the circuit.

## Record

- rec-ptv09a-4225f-b103: Bourns PTV09A-4225F-B103 (PTV09A-4 horizontal/rear mount, center detent, 25 mm F shaft), LCSC C5440403: panel potentiometer (RV1, RV2).

## Open review points

- The data sheet gives the click torque but not where the click sits against the middle of the resistance. Each 1 % of travel off centre is 0.02 V/V of gain (RV1) and 100 mV of offset (RV2); the marked-centre limits need the click within about 2.4 % of travel. NEEDS BENCH on samples.
- JLCPCB had none in stock on 2026-12-20 and 2026-12-24. PTV09A-4025F-B103 (`candidate-ptv09a-4025f-b103`) has the same body, land and pins without the click and fits the same board.
- The mounting slots are 10.6 mm over their outer edges, so their centres are 4.4 mm from the axis. Boards before revision A24 had them at 5.3 mm.
