---
name: component-murata-grm188r71h104ka93d
description: Resolve the exact Murata GRM188R71H104KA93D 100 nF 50 V X7R 0603 decoupling capacitor (LCSC C77055) and its open source gap. Use whenever this MPN, LCSC ID, rating or DC-bias behaviour is relevant.
---

# Murata GRM188R71H104KA93D (retired)

This record is retired: A22 (Takazudo/tzdm-ao#57) replaced it at C7, C8, C11, C12, C15, C16, C19-C22 with YAGEO CC0603KRX7R9BB104 C14663 (line-cc0603krx7r9bb104, component-yageo-cc0603krx7r9bb104). It is kept as the REJECTED candidate `candidate-grm188r71h104ka93d` in `candidates.json`, with no inventory line, placement or board use.

Run the central validator, read every local JSON record, and cite fact and source IDs with
conditions and locators. Route only by exact manufacturer plus complete MPN or LCSC code; never
substitute a nearby value, a same-package part or a same-name listing from another vendor.
Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; typical curves never become limits.
Keep this owner aligned with its `manifest.json`, `sources.json`, `facts.json`, `coverage.json`,
`routing.json`, `interactions.json` and `pin-map.json`, its inventory lines and direct-routing cases.

Placements and pin-map nets come from the regenerated `hardware/shared/ao.kicad_sch` (both
variants share it). Stock and library type are dated distributor observations, not verdicts.

## Human component reference

- rec-grm188r71h104ka93d: Murata GRM188R71H104KA93D (C0603) (retired; no generated page)

See the [component catalog](/docs/components/catalog/) and
[cross-component rules](/docs/components/integration/). These pages are generated from this
bundle's JSON files and add nothing to them.

## Open review points

- A21 (Takazudo/tzdm-ao#56) resolved the identity from Murata's own product data (pim.murata.com): GRM188R71H104KA93# with package code D, 0.1 uF, +/-10%, 50 Vdc, X7R, 1.6 x 0.8 x 0.8 mm. Murata no longer serves a per-part spec PDF.
- Murata lists the part as planned for discontinuation ("Please use alternative") and names only GRM155R71H104KE14#, a 0402 part. A22 fitted the same-land replacement YAGEO CC0603KRX7R9BB104 C14663 (component-yageo-cc0603krx7r9bb104).
- Murata's typical C-DC bias data gives about -3.0 % at 11.5 V and -3.8 % at 12.6 V; it is simulated typical data, so effective capacitance stays NEEDS BENCH.
