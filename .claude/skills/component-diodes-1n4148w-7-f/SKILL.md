---
name: component-diodes-1n4148w-7-f
description: Resolve the Diodes Incorporated 1N4148W-7-F SOD-123 switching diode (LCSC C83528), the A21 same-land replacement candidate for the mirror-only Semtech 1N4148W in the AO indicator bridges. Use whenever 1N4148W-7-F, C83528 or the 1N4148W bridge replacement is relevant.
---

# Exact component evidence owner (audited candidate)

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. A21 (Takazudo/tzdm-ao#56) audited this record as candidate `candidate-1n4148w-7-f`, replacing `line-1n4148w` (Semtech Electronics 1N4148W C81598, whose data sheet exists only as an LCSC mirror). It has no inventory line or placement; the fit is deferred to the A22 board regeneration. Preserve `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A data sheet does not qualify procurement, physical fit or the circuit.

## Record

- rec-diodes-1n4148w-7-f-c83528: Diodes Incorporated 1N4148W-7-F (SOD123), LCSC C83528: indicator bridge switching diode candidate for D5-D8, D10-D13, D15-D18.

## Open review points

- The guaranteed VF, IR and CT rows equal the fitted Semtech rows; VF has no guarantee below 1 mA, so bridge behaviour near 0.5 mA stays with A15 and the bench.
- JLCPCB lists C83528 as Extended (the Semtech part is Basic), so the swap adds one Extended line per order.
- The project SOD-123 land is 0.25 mm wider than Diodes' suggested pad and its centres sit 0.075 mm further out; worst-case leads land fully on it.
- Never a substitute for the BAV199-7-F input clamps D3/D4 (leakage budget).
