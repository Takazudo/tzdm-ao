---
name: component-qingpu-wqp518ma
description: Resolve exact Qingpu WQP518MA (WQP-WQP518MA) evidence: identity, LCSC code, pins, package, limits, project nets and open checks. Use whenever WQP518MA or its role, footprint, substitution or bring-up is relevant.
---

# Exact component evidence owner

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. Keep each record aligned with its inventory line and direct-routing fixture. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A datasheet does not qualify procurement, physical fit or the circuit.

## Human component reference

- [rec-wqp518ma](/docs/components/records/wqp518ma/): Qingpu WQP518MA (3.5 mm mono panel jack, threaded bushing, 3 PCB terminals (THT))

See the [component catalog](/docs/components/catalog/) and [cross-component rules](/docs/components/integration/). The generated pages project only records selected in `circuit/publication/selection.json`; these JSON files remain the evidence source.

## Open review points

- Only a manufacturer-authored mirror drawing exists (LCSC host); identity, pinout and dimensions stay below primary authority. A21 (Takazudo/tzdm-ao#56) searched again on 2026-12-20: qingpu.com resolves only to an ICP-block page and no Qingpu-hosted drawing exists. The jacks stay unchanged by owner direction.
- The callouts are not proven blade sections; the held drills stay on HOLD until the hardware/coupons/wqp518ma-fit measurement (see hardware/shared/test/wqp518ma-geometry.md).
- LCSC is held blank on both boards (project decision 2026-12-18): C53058333 WQP-WQP518MA was stock 0 / pre-sale and is not adopted; JLCPCB rows are consignment only.
- The bundled WRL is a box centred on the bushing axis; the drawing puts the axis 6 mm from the top and 4.5 mm from the bottom.
