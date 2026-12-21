---
name: component-samsung-cl-mlcc
description: Resolve the exact Samsung Electro-Mechanics MLCCs fitted on tzdm-ao (CL31A106KBHNNNE C13585, CL10A105KB8NNNC C15849, CL31B475KBHNNNE C51205, CL10B103KB8NNNC C1589, CL10C102JB8NNNC C163508) with their DC-bias effective-capacitance evidence. Use whenever one of these MPNs, a capacitor rating, bias derating or substitution is relevant.
---

# Samsung CL-series MLCCs

Run the central validator, read every local JSON record, and cite fact and source IDs with
conditions and locators. Route only by exact manufacturer plus complete MPN or LCSC code; never
substitute a nearby value, a same-package part or a same-name listing from another vendor.
Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; typical curves never become limits.
Keep this owner aligned with its `manifest.json`, `sources.json`, `facts.json`, `coverage.json`,
`routing.json`, `interactions.json` and `pin-map.json`, its inventory lines and direct-routing cases.

Placements and pin-map nets come from the regenerated `hardware/shared/ao.kicad_sch` (both
variants share it). Stock and library type are dated distributor observations, not verdicts.

## Human component reference

- [CL31A106KBHNNNE](/docs/components/records/cl31a106kbhnnne/)
- [CL10A105KB8NNNC](/docs/components/records/cl10a105kb8nnnc/)
- [CL31B475KBHNNNE](/docs/components/records/cl31b475kbhnnne/)
- [CL10B103KB8NNNC](/docs/components/records/cl10b103kb8nnnc/) (A20 soft-start Miller capacitor C28/C30)
- [CL10C102JB8NNNC](/docs/components/records/cl10c102jb8nnnc/) (C6 output loop compensation, C0G; fitted in the 2026-12-21 BOM review)

See the [component catalog](/docs/components/catalog/) and
[cross-component rules](/docs/components/integration/). These pages are generated from this
bundle's JSON files and add nothing to them.
