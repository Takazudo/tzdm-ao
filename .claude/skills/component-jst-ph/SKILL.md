---
name: component-jst-ph
description: Resolve exact JST PH (B3B-PH-K-S(LF)(SN), PHR-3, SPH-002T-P0.5S) evidence: identity, LCSC code, pins, package, limits, project nets and open checks. Use whenever B3B-PH-K-S(LF)(SN), PHR-3, SPH-002T-P0.5S or its role, footprint, substitution or bring-up is relevant.
---

# Exact component evidence owner

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. Keep each record aligned with its inventory line and direct-routing fixture. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A datasheet does not qualify procurement, physical fit or the circuit.

## Human component reference

- [rec-b3b-ph-k-s](/docs/components/records/b3b-ph-k-s/): JST B3B-PH-K-S(LF)(SN) (PH 3-circuit top-entry through-hole header)
- [rec-phr-3](/docs/components/records/phr-3/): JST PHR-3 (PH 3-circuit crimp housing (external harness))
- [rec-sph-002t-p0-5s](/docs/components/records/sph-002t-p0-5s/): JST SPH-002T-P0.5S (PH crimp contact, AWG 30-24 (external harness))

See the [component catalog](/docs/components/catalog/) and [cross-component rules](/docs/components/integration/). The generated pages project only records selected in `circuit/publication/selection.json`; these JSON files remain the evidence source.

## Open review points

- PHR-3 and SPH-002T-P0.5S are external harness parts (mounting external), not fitted PCB lines.
- The harness pin assignment to the bus board is not defined anywhere in this repository.
