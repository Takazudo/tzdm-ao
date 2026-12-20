---
name: component-yageo-cc0603-c0g
description: Resolve the exact YAGEO CC0603 capacitors on tzdm-ao - CC0603JRNPO9BN100 (10 pF) and CC0603JRNPO9BN220 (22 pF) C0G feedback compensation, and CC0603KRX7R9BB474 (470 nF X7R, soft-start gate hold, A20). Use whenever these MPNs, LCSC C106245, C105620 or C513577, their rating, dielectric or a substitution is relevant.
---

# YAGEO CC0603 C0G compensation capacitors

Run the central validator, read every local JSON record, and cite fact and source IDs with
conditions and locators. Route only by exact manufacturer plus complete MPN or LCSC code; never
substitute a nearby value, tolerance, voltage or packing code. Preserve `SOURCE UNAVAILABLE`,
`UNSOURCED` and `NEEDS BENCH`; the simulated curves on pages 2-4 of each sheet are typical only.
Keep this owner aligned with its JSON files, its inventory lines and direct-routing cases.

Placements and pin-map nets come from the regenerated `hardware/shared/ao.kicad_sch` (both
variants share it). Stock is a dated distributor observation, not a verdict.

## Human component reference

- [CC0603JRNPO9BN100](/docs/components/records/cc0603jrnpo9bn100/)
- [CC0603JRNPO9BN220](/docs/components/records/cc0603jrnpo9bn220/)
- [CC0603KRX7R9BB474](/docs/components/records/cc0603krx7r9bb474/) (A20 soft-start C27/C29; X7R, no DC-bias curve retained)

See the [component catalog](/docs/components/catalog/) and
[cross-component rules](/docs/components/integration/). These pages are generated from this
bundle's JSON files and add nothing to them.

## Open review points

- The YAGEO CC-series family data sheet (ordering-code decode, C0G ppm window) was not retrieved;
  the part sheets are generated on request and may change bytes on a later download.
