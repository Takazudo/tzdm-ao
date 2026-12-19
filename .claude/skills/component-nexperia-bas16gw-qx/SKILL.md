---
name: component-nexperia-bas16gw-qx
description: Resolve exact Nexperia BAS16GW-QX evidence: identity, LCSC code, pins, package, limits, project nets and open checks. Use whenever BAS16GW-QX or its role, footprint, substitution or bring-up is relevant.
---

# Exact component evidence owner (retired)

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. This record is retired: A17 (Takazudo/tzdm-ao#39) replaced it with 1N4148W (line-1n4148w, component-st-semtech-1n4148w) because it has no JLCPCB/LCSC listing for the exact OPN. It is kept as the REJECTED candidate `candidate-bas16gw-qx` in `candidates.json`, with no inventory line, placement or board use. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A datasheet does not qualify procurement, physical fit or the circuit.

## Human component reference

- rec-bas16gw-qx: Nexperia BAS16GW-QX (SOD123) (retired; no generated page)

See the [component catalog](/docs/components/catalog/) and [cross-component rules](/docs/components/integration/). The generated pages project only records selected in `circuit/publication/selection.json`; these JSON files remain the evidence source.

## Open review points

- Package is SOD123 (not SOT323); the SOD-123 footprint is correct.
- The exact OPN is not stocked by LCSC/JLCPCB (searched 2026-12-17 and 2026-12-18). LCSC is held blank by project decision 2026-12-18: BAS16GWX (C179340) is not substituted; adopting it would need its own record and evidence.
