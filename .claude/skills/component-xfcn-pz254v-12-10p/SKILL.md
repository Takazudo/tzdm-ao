---
name: component-xfcn-pz254v-12-10p
description: Resolve exact XFCN PZ254V-12-10P (LCSC C492422) Eurorack 10-pin unboxed pin header evidence: identity, bus pinout, land, limits, project nets and open checks. Use whenever PZ254V-12-10P, the J4 power header, the Eurorack bus cable or a power-connector substitution is relevant.
---

# Exact component evidence owner

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. Keep each record aligned with its inventory line and direct-routing fixture. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A datasheet does not qualify procurement, physical fit or the circuit.

## Human component reference

- [rec-pz254v-12-10p](/docs/components/records/pz254v-12-10p/): XFCN PZ254V-12-10P (2x5 2.54 mm unboxed pin header, J4 on both variants)

See the [component catalog](/docs/components/catalog/) and [cross-component rules](/docs/components/integration/). The generated pages project only records selected in `circuit/publication/selection.json`; these JSON files remain the evidence source.

## Open review points

- Only the LCSC-hosted mirror of the XFCN drawing (revision A1, 2024-06-04) was inspected; no XFCN-hosted copy exists in the evidence.
- Pins 1-2 carry -12 V by the Doepfer 10-pin bus figure and the red-stripe convention. The header has no key: the stripe is aligned by the board marking, and a reversed cable is blocked by D1/D2.
- D1/D2 block only a fully reversed cable. A socket shifted by one row joins a rail to AGND through J4 copper ahead of D1/D2; see the fault matrix in `hardware/shared/test/connector/j4-connector.json` and the J4 verification page. Install the cable with power off only.
- The socket envelope is the Wurth 61201023021 (component-wurth-wr-bhd-idc-socket). Its key sits beyond the 3U panel face when it faces the pin-1 column, and over the 1U RV1/RV2 tab ends unless they are cut to 1.6 mm or shorter.
- The 3.0 mm tails come through to the panel side of the board; check their clearance to the jack and pot bodies on a real board.
- It replaced the JST PH 3-pin header (component-jst-ph, now a superseded candidate), which no Eurorack bus cable mates. A shrouded 2x5 box header (XFCN BH254VS-10P) was tried first and rejected: neither card has a 20.4 mm run free of pot and jack pins for its body.
