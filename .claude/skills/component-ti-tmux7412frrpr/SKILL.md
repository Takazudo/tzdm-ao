---
name: component-ti-tmux7412frrpr
description: Resolve exact Texas Instruments TMUX7412FRRPR evidence: identity, LCSC code, pins, package, limits, project nets and open checks. Use whenever TMUX7412FRRPR or its role, footprint, substitution or bring-up is relevant.
---

# Exact component evidence owner

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. Keep each record aligned with its inventory line and direct-routing fixture. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A datasheet does not qualify procurement, physical fit or the circuit.

## Human component reference

- [rec-tmux7412frrpr](/docs/components/records/tmux7412frrpr/): Texas Instruments TMUX7412FRRPR (WQFN-16 (RRP) with exposed pad)

See the [component catalog](/docs/components/catalog/) and [cross-component rules](/docs/components/integration/). The generated pages project only records selected in `circuit/publication/selection.json`; these JSON files remain the evidence source.

## Open review points

- FF pin 10 pull-up (1 kOhm to REF5) matches SCDS404B Table 6-1; a REF5 fault toward VCC would exceed the 6 V VFF absolute maximum.
- RON at +/-12 V is not a guaranteed table; the +/-15 V table is the nearest guarantee.
