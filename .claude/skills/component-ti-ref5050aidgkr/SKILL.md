---
name: component-ti-ref5050aidgkr
description: Resolve exact Texas Instruments REF5050AIDGKR evidence: identity, LCSC code, pins, package, limits, project nets and open checks. Use whenever REF5050AIDGKR or its role, footprint, substitution or bring-up is relevant.
---

# Exact component evidence owner

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. Keep each record aligned with its inventory line and direct-routing fixture. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A datasheet does not qualify procurement, physical fit or the circuit.

## Human component reference

- [rec-ref5050aidgkr](/docs/components/records/ref5050aidgkr/): Texas Instruments REF5050AIDGKR (VSSOP-8 (DGK))

See the [component catalog](/docs/components/catalog/) and [cross-component rules](/docs/components/integration/). The generated pages project only records selected in `circuit/publication/selection.json`; these JSON files remain the evidence source.

## Open review points

- DGK pin map verified identical to SOIC (Figure 5-1); the library symbol borrowed from REF5050AIDR is valid.
- Output stability depends on the E1 10 uF capacitor ESR and bias capacitance.
